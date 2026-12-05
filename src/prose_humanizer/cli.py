"""Unified CLI entrypoint (`python -m prose_humanizer` / `prose-humanize`).

v1.0 + v2.0 + v2.1 + v3.0 subcommands (18 top-level):
  1.  `ingest-turnitin`  — Ingest Turnitin PDF (4 formats), JSON, or Markdown report
  2.  `detect`           — Run Mode B offline risk detector (zero_ml default or capped hybrid)
  3.  `plan`             — Build Mode A/B rewrite plan with SHA-256 locks & sentinels
  4.  `verify`           — Verify & rank candidate rewrites against a plan (D1-D10 gates)
  5.  `verify-span`      — Verify a single original vs candidate span file (D1-D10 gates)
  6.  `apply`            — Atomically patch verified rewrites & emit SHA-256 audit receipt
  7.  `mcp-serve`        — Run standalone offline JSON-RPC 2.0 stdio MCP server (21 tools)
  8.  `humanize`         — End-to-end closed-loop eradication on text or `.tex`/`.md`/`.txt`/`.docx`
  9.  `grammar`          — Offline academic grammar, mechanics, spelling & style checker (+ `--fix`)
  10. `similarity`       — Offline k-shingle originality/similarity checker vs references/Turnitin
  11. `batch`            — Parallel batch runner (`humanize`, `detect`, `grammar`, `similarity`)
  12. `history`          — Query, inspect, pin, or delete local SQLite history entries
  13. `providers`        — List built-in offline, local LLM, and cloud LLM providers
  14. `serve`            — Launch the local Academic Humanizer Web Studio (`http://127.0.0.1:8765`)
  15. `rewrite-sentence` — Targeted single-sentence rewrite with 1-3 verified alternatives
  16. `handoff-prepare`  — Zero-API Agent-Handoff prompt freezer with SHA-256 clean locks
  17. `handoff-verify`   — Restore sentinels & verify pasted external LLM handoff output
  18. `harness`          — v3.0 event-driven contract harness (`start|next|submit|audit|status|apply|validate-contracts`)
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

from prose_humanizer import __version__
from prose_humanizer.batch import run_batch
from prose_humanizer.contracts_loader import validate_contracts
from prose_humanizer.detector import detect_document
from prose_humanizer.grammar_and_similarity import (
    apply_grammar_fixes,
    check_grammar_and_style,
    check_similarity,
)
from prose_humanizer.harness import HumanizerHarness
from prose_humanizer.history import HistoryStore
from prose_humanizer.invariants import verify_span_invariants
from prose_humanizer.io_utils import (
    atomic_write_json,
    atomic_write_text,
    configure_utf8_stdio,
    read_json,
    read_text_utf8,
)
from prose_humanizer.mcp_server import run_stdio_server
from prose_humanizer.planner_and_patcher import (
    apply_verified_patches,
    create_rewrite_plan,
    verify_plan_candidates,
)
from prose_humanizer.providers import list_providers
from prose_humanizer.rewriter import (
    PURPOSE_PRESETS,
    READABILITY_PRESETS,
    STRENGTH_PRESETS,
    humanize_document,
    humanize_text,
    prepare_handoff_packet,
    rewrite_single_sentence,
    verify_handoff_output,
)
from prose_humanizer.turnitin_ingest import ingest_turnitin_report


def _parse_freeze_terms(raw_values: list[str] | None) -> list[str]:
    """Parse repeated or comma-separated `--freeze-terms` CLI arguments cleanly."""
    terms: list[str] = []
    seen: set[str] = set()
    for entry in raw_values or []:
        for part in str(entry).split(","):
            tok = part.strip()
            if tok and tok not in seen:
                seen.add(tok)
                terms.append(tok)
    return terms


def _emit_json(payload: Any, out_path: str | None = None) -> None:
    if out_path:
        atomic_write_json(out_path, payload)
    sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _read_text_arg(input_path: str) -> str:
    if input_path == "-":
        return sys.stdin.read()
    p = Path(input_path)
    if not p.is_file():
        raise FileNotFoundError(f"Input file not found: {p}")
    return read_text_utf8(p)


# ---------------------------------------------------------------------------
# v1.0 Command Handlers (100% preserved)
# ---------------------------------------------------------------------------

def _cmd_ingest_turnitin(args: argparse.Namespace) -> int:
    result = ingest_turnitin_report(args.report_path, source_path=args.source)
    _emit_json(result, args.out)
    return 0 if result.get("status") == "OK" else 2


def _cmd_detect(args: argparse.Namespace) -> int:
    if args.input_path == "-":
        raw_text = sys.stdin.read()
        result = detect_document(
            text=raw_text,
            mode=args.mode,
            hf_cache=args.hf_cache,
            python_ml=args.python_ml,
            threshold=args.threshold,
        )
    else:
        p = Path(args.input_path)
        if not p.is_file():
            sys.stderr.write(f"ERROR: Input file not found: {p}\n")
            return 2
        result = detect_document(
            source_path=p,
            mode=args.mode,
            hf_cache=args.hf_cache,
            python_ml=args.python_ml,
            threshold=args.threshold,
        )
    _emit_json(result, args.out)
    return 0


def _cmd_plan(args: argparse.Namespace) -> int:
    freeze_terms = _parse_freeze_terms(getattr(args, "freeze_terms", None))
    result = create_rewrite_plan(
        source_path=args.source_path,
        turnitin_path=args.turnitin,
        mode=args.mode,
        threshold=args.threshold,
        hf_cache=args.hf_cache,
        python_ml=args.python_ml,
        voice_policy=args.voice_policy,
        extra_protected_terms=freeze_terms or None,
    )
    _emit_json(result, args.out)
    return 0 if result.get("status") == "OK" else 2


def _cmd_verify(args: argparse.Namespace) -> int:
    plan = read_json(args.plan)
    candidates = read_json(args.candidates)
    result = verify_plan_candidates(plan, candidates, voice_policy=args.voice_policy)
    _emit_json(result, args.out)
    return 0 if result.get("ok") else 1


def _cmd_verify_span(args: argparse.Namespace) -> int:
    orig_text = read_text_utf8(args.original)
    cand_text = read_text_utf8(args.candidate)
    sentinel_map: dict[str, str] | None = None
    ctx_before = ""
    ctx_after = ""
    voice_policy = args.voice_policy

    if args.locked_json:
        locked = read_json(args.locked_json)
        if isinstance(locked, dict):
            sentinel_map = locked.get("sentinel_map")
            raw_before = (
                locked.get("context_before_locked_readonly")
                or locked.get("context_before_white")
                or locked.get("context_before")
                or ""
            )
            raw_after = (
                locked.get("context_after_locked_readonly")
                or locked.get("context_after_white")
                or locked.get("context_after")
                or ""
            )
            ctx_before = " ".join(raw_before) if isinstance(raw_before, list) else str(raw_before)
            ctx_after = " ".join(raw_after) if isinstance(raw_after, list) else str(raw_after)
            if locked.get("voice_policy"):
                voice_policy = locked["voice_policy"]

    freeze_terms = _parse_freeze_terms(getattr(args, "freeze_terms", None))
    result = verify_span_invariants(
        original=orig_text,
        candidate=cand_text,
        sentinel_map=sentinel_map,
        voice_policy=voice_policy,
        context_before=ctx_before,
        context_after=ctx_after,
        extra_protected_terms=freeze_terms or None,
    )
    _emit_json(result, args.out)
    return 0 if result.get("passed") else 1


def _cmd_apply(args: argparse.Namespace) -> int:
    plan = read_json(args.plan)
    verified = read_json(args.verified)
    receipt = apply_verified_patches(
        source_path=args.source,
        plan=plan,
        verify_report=verified,
        out_path=args.out,
        receipt_path=args.receipt,
        allow_partial=args.allow_partial,
    )
    sys.stdout.write(json.dumps(receipt, indent=2, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    return 0 if receipt.get("ok") else 1


def _cmd_mcp_serve(_args: argparse.Namespace) -> int:
    run_stdio_server()
    return 0


# ---------------------------------------------------------------------------
# v2.0 Command Handlers
# ---------------------------------------------------------------------------

def _cmd_humanize(args: argparse.Namespace) -> int:
    locked_sents: list[str] | None = None
    if args.locked_file:
        raw_lk = read_text_utf8(args.locked_file)
        locked_sents = [ln.strip() for ln in raw_lk.splitlines() if ln.strip()]

    freeze_terms = _parse_freeze_terms(getattr(args, "freeze_terms", None))
    common_kwargs: dict[str, Any] = {
        "provider": args.provider,
        "model": args.model,
        "base_url": args.base_url,
        "api_key": args.api_key,
        "readability": args.readability,
        "purpose": args.purpose,
        "strength": args.strength,
        "voice_policy": args.voice_policy,
        "protected_terms": freeze_terms or None,
        "mode": args.mode,
        "threshold": args.threshold,
        "target_score": args.target_score,
        "candidates_per_pass": args.candidates_per_pass,
        "max_passes": args.max_passes,
    }

    if args.input_path != "-" and args.out:
        p = Path(args.input_path)
        if not p.is_file():
            sys.stderr.write(f"ERROR: Input file not found: {p}\n")
            return 2
        result = humanize_document(
            source_path=p,
            out_path=args.out,
            turnitin_path=args.turnitin,
            receipt_path=args.receipt,
            hf_cache=args.hf_cache,
            python_ml=args.python_ml,
            **common_kwargs,
        )
        _emit_json(result, args.json_out)
        if args.save_history and result.get("ok"):
            store = HistoryStore(db_path=args.db)
            store.save_entry(
                title=f"Humanize {p.name}",
                tool="humanize",
                input_text=str(p),
                output_text=str(args.out),
                metadata={
                    "provider": result.get("provider"),
                    "model": result.get("model"),
                    "risk_delta": result.get("risk_delta"),
                    "eradicated_spans": result.get("eradicated_spans"),
                    "total_flagged_spans": result.get("total_flagged_spans"),
                },
            )
        return 0 if result.get("ok") else 1

    # Text mode (`-` or file without `--out` atomic patch destination)
    raw_text = _read_text_arg(args.input_path)
    turnitin_map = None
    if args.turnitin:
        turnitin_map = ingest_turnitin_report(args.turnitin)
    result = humanize_text(
        raw_text,
        locked_sentences=locked_sents,
        turnitin_map=turnitin_map,
        **common_kwargs,
    )
    if args.out:
        atomic_write_text(args.out, result["humanized_text"])
    _emit_json(result, args.json_out)
    if args.save_history and result.get("ok"):
        store = HistoryStore(db_path=args.db)
        store.save_entry(
            title=args.title or "CLI Humanize",
            tool="humanize",
            input_text=raw_text,
            output_text=result["humanized_text"],
            metadata={
                "provider": result.get("provider"),
                "model": result.get("model"),
                "risk_delta": result.get("risk_delta"),
                "settings": result.get("settings"),
            },
        )
    return 0 if result.get("ok") else 1


def _cmd_grammar(args: argparse.Namespace) -> int:
    raw_text = _read_text_arg(args.input_path)
    if getattr(args, "fix", False):
        issue_ids = _parse_freeze_terms(getattr(args, "issue_ids", None)) or None
        result = apply_grammar_fixes(
            raw_text,
            issue_ids=issue_ids,
            voice_policy=args.voice_policy,
            spelling_preference=args.spelling,
        )
        if args.out:
            out_p = Path(args.out)
            if out_p.suffix.lower() == ".json":
                atomic_write_json(out_p, result)
            else:
                atomic_write_text(out_p, str(result.get("fixed_text", raw_text)))
        if getattr(args, "json_out", None):
            atomic_write_json(args.json_out, result)
        sys.stdout.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
        sys.stdout.flush()
        return 0 if result.get("ok") else 1

    result = check_grammar_and_style(
        raw_text,
        voice_policy=args.voice_policy,
        spelling_preference=args.spelling,
    )
    _emit_json(result, args.out)
    return 0 if result.get("ok") else 1


def _cmd_rewrite_sentence(args: argparse.Namespace) -> int:
    raw_text = _read_text_arg(args.input_path)
    locked_sents: list[str] | None = None
    if args.locked_file:
        locked_sents = [ln.strip() for ln in read_text_utf8(args.locked_file).splitlines() if ln.strip()]
    freeze_terms = _parse_freeze_terms(getattr(args, "freeze_terms", None))
    result = rewrite_single_sentence(
        raw_text,
        sentence_index=args.sentence_index,
        sentence_text=args.sentence_text,
        provider=args.provider,
        model=args.model,
        base_url=args.base_url,
        api_key=args.api_key,
        readability=args.readability,
        purpose=args.purpose,
        strength=args.strength,
        voice_policy=args.voice_policy,
        protected_terms=freeze_terms or None,
        locked_sentences=locked_sents,
        n_alternatives=args.n_alternatives,
    )
    if args.text_out and result.get("ok"):
        atomic_write_text(args.text_out, str(result.get("updated_text", raw_text)))
    _emit_json(result, args.out)
    return 0 if result.get("ok") else 1


def _cmd_handoff_prepare(args: argparse.Namespace) -> int:
    raw_text = _read_text_arg(args.input_path)
    locked_sents: list[str] | None = None
    if args.locked_file:
        locked_sents = [ln.strip() for ln in read_text_utf8(args.locked_file).splitlines() if ln.strip()]
    turnitin_map = ingest_turnitin_report(args.turnitin) if args.turnitin else None
    freeze_terms = _parse_freeze_terms(getattr(args, "freeze_terms", None))
    result = prepare_handoff_packet(
        raw_text,
        readability=args.readability,
        purpose=args.purpose,
        strength=args.strength,
        voice_policy=args.voice_policy,
        protected_terms=freeze_terms or None,
        locked_sentences=locked_sents,
        turnitin_map=turnitin_map,
        mode=args.mode,
        threshold=args.threshold,
    )
    if args.prompt_out:
        atomic_write_text(args.prompt_out, str(result.get("ready_to_paste_prompt", "")))
    _emit_json(result, args.out)
    return 0 if result.get("ok") else 1


def _cmd_handoff_verify(args: argparse.Namespace) -> int:
    packet = read_json(args.packet)
    response_text = _read_text_arg(args.response)
    result = verify_handoff_output(packet, response_text)
    if args.text_out:
        atomic_write_text(args.text_out, str(result.get("humanized_text", "")))
    _emit_json(result, args.out)
    return 0 if result.get("ok") else 1


def _cmd_similarity(args: argparse.Namespace) -> int:
    raw_text = _read_text_arg(args.input_path)
    references: list[dict[str, str]] = []
    for idx, rp in enumerate(args.ref or [], start=1):
        p = Path(rp)
        if not p.is_file():
            sys.stderr.write(f"ERROR: Reference file not found: {p}\n")
            return 2
        references.append({
            "id": f"ref_{idx}",
            "title": p.name,
            "text": read_text_utf8(p),
        })
    turnitin_map = ingest_turnitin_report(args.turnitin) if args.turnitin else None
    result = check_similarity(
        raw_text,
        references=references or None,
        turnitin_map=turnitin_map,
        shingle_size=args.shingle_size,
    )
    _emit_json(result, args.out)
    return 0


def _cmd_batch(args: argparse.Namespace) -> int:
    if args.batch_json == "-":
        payload = json.loads(sys.stdin.read())
    else:
        payload = read_json(args.batch_json)

    if isinstance(payload, list):
        items = payload
        op = args.operation
        defaults: dict[str, Any] = {}
    elif isinstance(payload, dict):
        items = payload.get("items", [])
        op = args.operation or payload.get("operation", "humanize")
        defaults = dict(payload.get("defaults") or {})
    else:
        raise ValueError("Batch input must be a JSON list or an object with an 'items' list.")

    if args.provider:
        defaults["provider"] = args.provider
    if args.model:
        defaults["model"] = args.model
    if args.strength:
        defaults["strength"] = args.strength

    result = run_batch(
        items,
        operation=op or "humanize",
        defaults=defaults,
        max_workers=args.max_workers,
    )
    _emit_json(result, args.out)
    return 0 if result.get("ok") else 1


def _cmd_history(args: argparse.Namespace) -> int:
    store = HistoryStore(db_path=args.db)
    if args.get:
        entry = store.get_entry(args.get)
        if entry is None:
            sys.stderr.write(f"ERROR: History entry not found: {args.get}\n")
            return 2
        _emit_json(entry, args.out)
        return 0
    if args.pin:
        ok = store.set_pinned(args.pin, True)
        _emit_json({"ok": ok, "id": args.pin, "pinned": True}, args.out)
        return 0 if ok else 2
    if args.unpin:
        ok = store.set_pinned(args.unpin, False)
        _emit_json({"ok": ok, "id": args.unpin, "pinned": False}, args.out)
        return 0 if ok else 2
    if args.delete:
        ok = store.delete_entry(args.delete)
        _emit_json({"ok": ok, "id": args.delete, "deleted": ok}, args.out)
        return 0 if ok else 2

    entries = store.list_entries(
        query=args.query or "",
        tool=args.tool,
        pinned_only=bool(args.pinned_only),
        limit=args.limit,
    )
    _emit_json({"count": len(entries), "entries": entries}, args.out)
    return 0


def _cmd_providers(args: argparse.Namespace) -> int:
    provs = list_providers()
    _emit_json({"providers": provs}, args.out)
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    # Lazy import so CLI stays fully operational independent of web_server module loading
    from prose_humanizer.web_server import serve_studio

    serve_studio(
        host=args.host,
        port=args.port,
        db_path=args.db,
        open_browser=bool(args.open_browser),
    )
    return 0


# ---------------------------------------------------------------------------
# v3.0 Event-Driven Harness Command Handlers (`prose-humanize harness ...`)
# ---------------------------------------------------------------------------

def _cmd_harness_start(args: argparse.Namespace) -> int:
    harness = HumanizerHarness(session_dir=args.session_dir)
    locked_sents: list[str] | None = None
    if args.locked_file:
        locked_sents = [ln.strip() for ln in read_text_utf8(args.locked_file).splitlines() if ln.strip()]
    freeze_terms = _parse_freeze_terms(getattr(args, "freeze_terms", None))

    if args.text is not None:
        src_arg: str | Path = args.text
        is_file = False
    elif args.is_file:
        src_arg = Path(args.input_path)
        is_file = True
    else:
        src_arg = _read_text_arg(args.input_path)
        is_file = False

    result = harness.start_session(
        src_arg,
        is_file=is_file,
        turnitin_path=args.turnitin,
        readability=args.readability,
        purpose=args.purpose,
        strength=args.strength,
        voice_policy=args.voice_policy,
        protected_terms=freeze_terms or None,
        locked_sentences=locked_sents,
        mode=args.mode,
        threshold=args.threshold,
        target_score=args.target_score,
        candidates_per_pass=args.candidates_per_pass,
        max_passes=args.max_passes,
        session_dir=args.session_dir,
        single_sentence_mode=bool(args.single_sentence),
        sentence_index=args.sentence_index,
        sentence_text=args.sentence_text,
    )
    _emit_json(result, args.out)
    return 0 if result.get("ok") else 2


def _cmd_harness_next(args: argparse.Namespace) -> int:
    harness = HumanizerHarness(session_dir=args.session_dir)
    result = harness.next_span(
        args.session_id,
        session_dir=args.session_dir,
        span_id=args.span_id,
    )
    _emit_json(result, args.out)
    return 0 if result.get("ok") else 2


def _cmd_harness_submit(args: argparse.Namespace) -> int:
    harness = HumanizerHarness(session_dir=args.session_dir)
    cands: list[Any] = []
    if args.candidates_json:
        loaded = read_json(args.candidates_json)
        if isinstance(loaded, list):
            cands.extend(loaded)
        elif isinstance(loaded, dict) and isinstance(loaded.get("candidates"), list):
            cands.extend(loaded["candidates"])
        elif isinstance(loaded, str):
            cands.append(loaded)
        else:
            raise ValueError("--candidates-json must contain a list of strings/objects or {'candidates': [...]}.")
    if args.candidate_file:
        cands.append(read_text_utf8(args.candidate_file))
    for c_inline in args.candidate or []:
        cands.append(c_inline)
    if not cands:
        raise ValueError("Provide --candidate, --candidate-file, or --candidates-json.")

    result = harness.submit_candidate(
        args.session_id,
        args.span_id,
        cands if len(cands) > 1 else cands[0],
        session_dir=args.session_dir,
        actor=args.actor,
    )
    _emit_json(result, args.out)
    return 0 if result.get("ok") else 1


def _cmd_harness_audit(args: argparse.Namespace) -> int:
    harness = HumanizerHarness(session_dir=args.session_dir)
    result = harness.record_audit(
        args.session_id,
        role=args.role,
        verdict=args.verdict,
        notes=args.notes or "",
        span_id=args.span_id,
        session_dir=args.session_dir,
        actor=args.actor,
    )
    _emit_json(result, args.out)
    return 0 if result.get("ok") else 2


def _cmd_harness_status(args: argparse.Namespace) -> int:
    harness = HumanizerHarness(session_dir=args.session_dir)
    result = harness.get_status(args.session_id, session_dir=args.session_dir)
    _emit_json(result, args.out)
    return 0 if result.get("ok") else 2


def _cmd_harness_apply(args: argparse.Namespace) -> int:
    harness = HumanizerHarness(session_dir=args.session_dir)
    result = harness.apply_and_certify(
        args.session_id,
        out_path=args.out_file,
        receipt_path=args.receipt,
        require_audit=bool(args.require_audit),
        session_dir=args.session_dir,
    )
    _emit_json(result, args.out)
    return 0 if result.get("ok") else 2


def _cmd_harness_validate_contracts(args: argparse.Namespace) -> int:
    result = validate_contracts(
        contracts_dir=args.contracts_dir,
        check_bundled_parity=not bool(args.skip_parity),
    )
    _emit_json(result, args.out)
    return 0 if result.get("ok") else 2


# ---------------------------------------------------------------------------
# Argument Parser Builder
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="prose-humanize",
        description="Standalone offline & event-driven LLM Research Harness CLI (`prose_humanizer` v3.0).",
    )
    parser.add_argument("--version", action="version", version=f"prose_humanizer {__version__}")
    sub = parser.add_subparsers(dest="subcommand", required=True)

    # 1. ingest-turnitin
    p_ing = sub.add_parser("ingest-turnitin", help="Ingest Turnitin PDF (4 formats), JSON, or Markdown report.")
    p_ing.add_argument("report_path", help="Path to Turnitin PDF, JSON, or Markdown flag report.")
    p_ing.add_argument("--out", required=True, help="Output path for turnitin_map.json.")
    p_ing.add_argument("--source", default=None, help="Optional source manuscript (.tex/.md/.docx/.txt) for alignment.")
    p_ing.set_defaults(func=_cmd_ingest_turnitin)

    # 2. detect
    p_det = sub.add_parser("detect", help="Run Mode B offline risk detector (zero_ml default or capped hybrid).")
    p_det.add_argument("input_path", help="Path to manuscript/text file or '-' to read from stdin.")
    p_det.add_argument("--mode", choices=["zero_ml", "hybrid"], default="zero_ml")
    p_det.add_argument("--threshold", type=float, default=0.42)
    p_det.add_argument("--hf-cache", default=None, help="Offline HuggingFace cache directory.")
    p_det.add_argument("--python-ml", default=None, help="Optional Python executable with torch/transformers.")
    p_det.add_argument("--out", default=None, help="Optional output path for detect_report.json.")
    p_det.set_defaults(func=_cmd_detect)

    # 3. plan
    p_plan = sub.add_parser("plan", help="Build Mode A (with --turnitin) or Mode B rewrite plan with locks & sentinels.")
    p_plan.add_argument("source_path", help="Source manuscript path (.tex, .md, .docx, .txt).")
    p_plan.add_argument("--turnitin", default=None, help="Optional Turnitin PDF or turnitin_map.json (Mode A).")
    p_plan.add_argument("--mode", choices=["zero_ml", "hybrid"], default="zero_ml")
    p_plan.add_argument("--threshold", type=float, default=0.42)
    p_plan.add_argument("--hf-cache", default=None)
    p_plan.add_argument("--python-ml", default=None)
    p_plan.add_argument("--voice-policy", choices=["third_person_strict", "first_person_allowed"], default="third_person_strict")
    p_plan.add_argument("--freeze-terms", "--protect-term", dest="freeze_terms", action="append", default=[], help="Custom protected terms to freeze verbatim (comma-separated or repeatable).")
    p_plan.add_argument("--out", default=None, help="Output path for rewrite_plan.json.")
    p_plan.set_defaults(func=_cmd_plan)

    # 4. verify
    p_ver = sub.add_parser("verify", help="Verify & rank candidate rewrites against a rewrite_plan.json (D1-D10 gates).")
    p_ver.add_argument("--plan", required=True, help="Path to rewrite_plan.json.")
    p_ver.add_argument("--candidates", required=True, help="Path to candidates.json.")
    p_ver.add_argument("--voice-policy", choices=["third_person_strict", "first_person_allowed"], default=None)
    p_ver.add_argument("--out", default=None, help="Optional output path for verify_report.json.")
    p_ver.set_defaults(func=_cmd_verify)

    # 5. verify-span
    p_vs = sub.add_parser("verify-span", help="Verify a single original vs candidate span file against D1-D10 gates.")
    p_vs.add_argument("--original", required=True, help="Path to original span text file.")
    p_vs.add_argument("--candidate", required=True, help="Path to candidate rewrite text file.")
    p_vs.add_argument("--locked-json", default=None, help="Optional packet/sentinel lock JSON.")
    p_vs.add_argument("--voice-policy", choices=["third_person_strict", "first_person_allowed"], default="third_person_strict")
    p_vs.add_argument("--freeze-terms", "--protect-term", dest="freeze_terms", action="append", default=[], help="Custom protected terms enforced verbatim under D3 (comma-separated or repeatable).")
    p_vs.add_argument("--out", default=None, help="Optional JSON output path.")
    p_vs.set_defaults(func=_cmd_verify_span)

    # 6. apply
    p_app = sub.add_parser("apply", help="Atomically patch verified rewrites into source manuscript & verify locks.")
    p_app.add_argument("--source", required=True, help="Original source manuscript path.")
    p_app.add_argument("--plan", required=True, help="Path to rewrite_plan.json.")
    p_app.add_argument("--verified", required=True, help="Path to verify_report.json.")
    p_app.add_argument("--out", required=True, help="Destination patched file path.")
    p_app.add_argument("--receipt", default=None, help="Optional SHA-256 audit receipt JSON path.")
    p_app.add_argument("--allow-partial", action="store_true", help="Apply passing spans even if some spans failed.")
    p_app.set_defaults(func=_cmd_apply)

    # 7. mcp-serve
    p_mcp = sub.add_parser("mcp-serve", help="Run standalone offline JSON-RPC 2.0 stdio MCP server.")
    p_mcp.set_defaults(func=_cmd_mcp_serve)

    # 8. humanize (v2.0)
    p_hum = sub.add_parser("humanize", help="Run closed-loop flagged-phrase eradication on text or .tex/.md/.txt/.docx.")
    p_hum.add_argument("input_path", help="Source document path or '-' to read raw text from stdin.")
    p_hum.add_argument("--out", default=None, help="Destination patched file path (enables atomic multi-format document patching).")
    p_hum.add_argument("--turnitin", default=None, help="Optional Turnitin PDF/JSON/MD flag report (Mode A).")
    p_hum.add_argument("--receipt", default=None, help="Optional SHA-256 audit receipt JSON path.")
    p_hum.add_argument("--json-out", default=None, help="Optional path to write full JSON humanization report.")
    p_hum.add_argument("--locked-file", default=None, help="Optional newline-separated file of locked sentences (text mode).")
    p_hum.add_argument("--freeze-terms", "--protect-term", dest="freeze_terms", action="append", default=[], help="Custom protected terms to freeze verbatim (comma-separated or repeatable).")
    p_hum.add_argument("--provider", default="deterministic_offline", help="Rewrite provider (deterministic_offline, ollama, openai_compat, gemini, openai, anthropic).")
    p_hum.add_argument("--model", default=None, help="Optional provider model override.")
    p_hum.add_argument("--base-url", default=None, help="Optional provider base URL override.")
    p_hum.add_argument("--api-key", default=None, help="Optional session-only API key (prefer environment variables).")
    p_hum.add_argument("--readability", choices=sorted(READABILITY_PRESETS.keys()), default="university")
    p_hum.add_argument("--purpose", choices=sorted(PURPOSE_PRESETS.keys()), default="academic")
    p_hum.add_argument("--strength", choices=sorted(STRENGTH_PRESETS.keys()), default="enhanced")
    p_hum.add_argument("--voice-policy", choices=["third_person_strict", "first_person_allowed"], default="third_person_strict")
    p_hum.add_argument("--mode", choices=["zero_ml", "hybrid"], default="zero_ml")
    p_hum.add_argument("--threshold", type=float, default=0.42)
    p_hum.add_argument("--target-score", type=float, default=35.0)
    p_hum.add_argument("--candidates-per-pass", type=int, default=2)
    p_hum.add_argument("--max-passes", type=int, default=2)
    p_hum.add_argument("--hf-cache", default=None)
    p_hum.add_argument("--python-ml", default=None)
    p_hum.add_argument("--save-history", action="store_true", help="Save run summary to local SQLite history.")
    p_hum.add_argument("--title", default=None, help="Optional history entry title.")
    p_hum.add_argument("--db", default=None, help="Optional custom SQLite history DB path.")
    p_hum.set_defaults(func=_cmd_humanize)

    # 9. grammar (v2.0 + v2.1 --fix)
    p_gr = sub.add_parser("grammar", help="Run offline academic grammar, mechanics, spelling & style checker (and optional --fix).")
    p_gr.add_argument("input_path", help="Path to text/LaTeX/Markdown file or '-' for stdin.")
    p_gr.add_argument("--voice-policy", choices=["third_person_strict", "first_person_allowed"], default="third_person_strict")
    p_gr.add_argument("--spelling", choices=["auto", "us", "uk"], default="auto")
    p_gr.add_argument("--fix", action="store_true", help="Apply deterministic sentinel-safe auto-fixes via apply_grammar_fixes().")
    p_gr.add_argument("--issue-ids", action="append", default=[], help="Optional issue IDs to fix (comma-separated or repeatable).")
    p_gr.add_argument("--out", default=None, help="Output path (.json writes full report; non-.json with --fix writes fixed text).")
    p_gr.add_argument("--json-out", default=None, help="Optional path to write full JSON fix report alongside text --out.")
    p_gr.set_defaults(func=_cmd_grammar)

    # 10. similarity (v2.0)
    p_sim = sub.add_parser("similarity", help="Compute offline k-shingle similarity against references or a Turnitin map.")
    p_sim.add_argument("input_path", help="Path to draft file or '-' for stdin.")
    p_sim.add_argument("--ref", action="append", default=[], help="Reference document path (repeatable).")
    p_sim.add_argument("--turnitin", default=None, help="Optional Turnitin similarity report/map.")
    p_sim.add_argument("--shingle-size", type=int, default=5)
    p_sim.add_argument("--out", default=None, help="Optional output path for JSON similarity report.")
    p_sim.set_defaults(func=_cmd_similarity)

    # 11. batch (v2.0)
    p_bat = sub.add_parser("batch", help="Run parallel batch humanize/detect/grammar/similarity from a JSON file or stdin.")
    p_bat.add_argument("batch_json", help="Path to batch items JSON file or '-' for stdin.")
    p_bat.add_argument("--operation", choices=["humanize", "detect", "grammar", "similarity"], default="humanize")
    p_bat.add_argument("--provider", default=None, help="Optional default provider override.")
    p_bat.add_argument("--model", default=None, help="Optional default model override.")
    p_bat.add_argument("--strength", choices=sorted(STRENGTH_PRESETS.keys()), default=None)
    p_bat.add_argument("--max-workers", type=int, default=4)
    p_bat.add_argument("--out", default=None, help="Optional output path for JSON batch report.")
    p_bat.set_defaults(func=_cmd_batch)

    # 12. history (v2.0)
    p_his = sub.add_parser("history", help="List, search, inspect, pin, or delete local SQLite history entries.")
    p_his.add_argument("--db", default=None, help="Optional custom SQLite DB path (defaults to ~/.prose_humanizer/history.db).")
    p_his.add_argument("--query", default="", help="Substring search across title, input, and output.")
    p_his.add_argument("--tool", default=None, help="Filter by tool name (e.g., humanize, detect, grammar).")
    p_his.add_argument("--pinned-only", action="store_true")
    p_his.add_argument("--limit", type=int, default=50)
    p_his.add_argument("--get", default=None, help="Fetch a single history entry by ID.")
    p_his.add_argument("--pin", default=None, help="Pin a history entry by ID.")
    p_his.add_argument("--unpin", default=None, help="Unpin a history entry by ID.")
    p_his.add_argument("--delete", default=None, help="Delete a history entry by ID.")
    p_his.add_argument("--out", default=None, help="Optional output path for JSON output.")
    p_his.set_defaults(func=_cmd_history)

    # 13. providers (v2.0)
    p_prov = sub.add_parser("providers", help="List built-in offline, local LLM, and cloud LLM rewrite providers.")
    p_prov.add_argument("--out", default=None, help="Optional output path for JSON output.")
    p_prov.set_defaults(func=_cmd_providers)

    # 14. serve (v2.0)
    p_srv = sub.add_parser("serve", help="Launch the local zero-dependency Academic Humanizer Web Studio.")
    p_srv.add_argument("--host", default="127.0.0.1", help="Bind host (default 127.0.0.1 for localhost security).")
    p_srv.add_argument("--port", type=int, default=8765, help="Bind port (default 8765).")
    p_srv.add_argument("--db", default=None, help="Optional custom SQLite history DB path.")
    p_srv.add_argument("--open-browser", action="store_true", help="Automatically open the Web Studio in default browser.")
    p_srv.set_defaults(func=_cmd_serve)

    # 15. rewrite-sentence (v2.1)
    p_rs = sub.add_parser("rewrite-sentence", help="Targeted single-sentence rewrite returning 1-3 verified alternatives.")
    p_rs.add_argument("input_path", help="Path to text/LaTeX file or '-' for stdin.")
    p_rs.add_argument("--sentence-index", type=int, default=None, help="0-based index of the sentence to rewrite.")
    p_rs.add_argument("--sentence-text", default=None, help="Exact (or fuzzy) text of the sentence to rewrite.")
    p_rs.add_argument("--provider", default="deterministic_offline")
    p_rs.add_argument("--model", default=None)
    p_rs.add_argument("--base-url", default=None)
    p_rs.add_argument("--api-key", default=None)
    p_rs.add_argument("--readability", choices=sorted(READABILITY_PRESETS.keys()), default="university")
    p_rs.add_argument("--purpose", choices=sorted(PURPOSE_PRESETS.keys()), default="academic")
    p_rs.add_argument("--strength", choices=sorted(STRENGTH_PRESETS.keys()), default="enhanced")
    p_rs.add_argument("--voice-policy", choices=["third_person_strict", "first_person_allowed"], default="third_person_strict")
    p_rs.add_argument("--freeze-terms", "--protect-term", dest="freeze_terms", action="append", default=[])
    p_rs.add_argument("--locked-file", default=None)
    p_rs.add_argument("--n-alternatives", type=int, default=3)
    p_rs.add_argument("--text-out", default=None, help="Optional path to write updated full text with top alternative applied.")
    p_rs.add_argument("--out", default=None, help="Optional output path for JSON report.")
    p_rs.set_defaults(func=_cmd_rewrite_sentence)

    # 16. handoff-prepare (v2.1 Zero-API Agent-Handoff)
    p_hp = sub.add_parser("handoff-prepare", help="Prepare a Zero-API Agent-Handoff frozen prompt packet.")
    p_hp.add_argument("input_path", help="Path to text/LaTeX file or '-' for stdin.")
    p_hp.add_argument("--readability", choices=sorted(READABILITY_PRESETS.keys()), default="university")
    p_hp.add_argument("--purpose", choices=sorted(PURPOSE_PRESETS.keys()), default="academic")
    p_hp.add_argument("--strength", choices=sorted(STRENGTH_PRESETS.keys()), default="enhanced")
    p_hp.add_argument("--voice-policy", choices=["third_person_strict", "first_person_allowed"], default="third_person_strict")
    p_hp.add_argument("--freeze-terms", "--protect-term", dest="freeze_terms", action="append", default=[])
    p_hp.add_argument("--locked-file", default=None)
    p_hp.add_argument("--turnitin", default=None)
    p_hp.add_argument("--mode", choices=["zero_ml", "hybrid"], default="zero_ml")
    p_hp.add_argument("--threshold", type=float, default=0.42)
    p_hp.add_argument("--prompt-out", default=None, help="Optional path to write the ready-to-paste prompt text.")
    p_hp.add_argument("--out", default=None, help="Optional path to write the handoff packet JSON.")
    p_hp.set_defaults(func=_cmd_handoff_prepare)

    # 17. handoff-verify (v2.1 Zero-API Agent-Handoff)
    p_hv = sub.add_parser("handoff-verify", help="Restore sentinels and verify pasted external LLM Agent-Handoff output.")
    p_hv.add_argument("--packet", required=True, help="Path to handoff packet JSON produced by handoff-prepare.")
    p_hv.add_argument("--response", required=True, help="Path to LLM response text file or '-' for stdin.")
    p_hv.add_argument("--text-out", default=None, help="Optional path to write verified humanized text.")
    p_hv.add_argument("--out", default=None, help="Optional path to write verification report JSON.")
    p_hv.set_defaults(func=_cmd_handoff_verify)

    # 18. harness (v3.0 Event-Driven Contract Harness)
    p_har = sub.add_parser(
        "harness",
        help="Event-driven TOML-contract LLM humanization harness (start|next|submit|audit|status|apply|validate-contracts).",
    )
    h_sub = p_har.add_subparsers(dest="harness_action", required=True)

    # 18a. harness start
    p_hs = h_sub.add_parser("start", help="Start a persistent harness session (on_intake + on_lock_and_freeze).")
    p_hs.add_argument("input_path", nargs="?", default="-", help="Source path or '-' for stdin (ignored if --text set).")
    p_hs.add_argument("--text", default=None, help="Optional inline raw text instead of input_path.")
    p_hs.add_argument("--is-file", action="store_true", help="Treat input_path as a multi-format document (.tex/.md/.docx/.txt).")
    p_hs.add_argument("--turnitin", default=None, help="Optional Turnitin PDF/JSON/MD flag report (Mode A).")
    p_hs.add_argument("--readability", choices=sorted(READABILITY_PRESETS.keys()), default="university")
    p_hs.add_argument("--purpose", choices=sorted(PURPOSE_PRESETS.keys()), default="academic")
    p_hs.add_argument("--strength", choices=sorted(STRENGTH_PRESETS.keys()), default="enhanced")
    p_hs.add_argument("--voice-policy", choices=["third_person_strict", "first_person_allowed"], default="third_person_strict")
    p_hs.add_argument("--freeze-terms", "--protect-term", dest="freeze_terms", action="append", default=[])
    p_hs.add_argument("--locked-file", default=None, help="Optional newline-separated file of SHA-256 locked sentences.")
    p_hs.add_argument("--mode", choices=["zero_ml", "hybrid"], default="zero_ml")
    p_hs.add_argument("--threshold", type=float, default=None)
    p_hs.add_argument("--target-score", type=float, default=None)
    p_hs.add_argument("--candidates-per-pass", type=int, default=None)
    p_hs.add_argument("--max-passes", type=int, default=None)
    p_hs.add_argument("--single-sentence", action="store_true", help="Enable targeted single-sentence mode.")
    p_hs.add_argument("--sentence-index", type=int, default=None)
    p_hs.add_argument("--sentence-text", default=None)
    p_hs.add_argument("--session-dir", default=None, help="Session state root directory (default .prose_harness).")
    p_hs.add_argument("--out", default=None, help="Optional JSON output path.")
    p_hs.set_defaults(func=_cmd_harness_start)

    # 18b. harness next
    p_hn = h_sub.add_parser("next", help="Fetch next pending/retry span directive (fires on_before_rewrite).")
    p_hn.add_argument("session_id", help="Harness session ID.")
    p_hn.add_argument("--span-id", default=None, help="Optional specific span_id for parallel swarm workers.")
    p_hn.add_argument("--session-dir", default=None)
    p_hn.add_argument("--out", default=None)
    p_hn.set_defaults(func=_cmd_harness_next)

    # 18c. harness submit
    p_hsub = h_sub.add_parser("submit", help="Submit candidate rewrite(s) to fail-closed D1-D10 + preset gate.")
    p_hsub.add_argument("session_id", help="Harness session ID.")
    p_hsub.add_argument("--span-id", required=True, help="Target span_id (e.g., SPAN_001).")
    p_hsub.add_argument("--candidate", action="append", default=[], help="Inline candidate text (repeatable).")
    p_hsub.add_argument("--candidate-file", default=None, help="Path to a text file containing one candidate.")
    p_hsub.add_argument("--candidates-json", default=None, help="Path to JSON list of candidate strings/objects.")
    p_hsub.add_argument("--actor", default="llm", help="Submitting actor identity.")
    p_hsub.add_argument("--session-dir", default=None)
    p_hsub.add_argument("--out", default=None)
    p_hsub.set_defaults(func=_cmd_harness_submit)

    # 18d. harness audit
    p_haud = h_sub.add_parser("audit", help="Record an independent auditor verdict (enforces zero_self_approval).")
    p_haud.add_argument("session_id", help="Harness session ID.")
    p_haud.add_argument("--role", required=True, help="Auditor role (semantic-critic, voice-editor, blind-auditor).")
    p_haud.add_argument("--verdict", required=True, choices=["PASS", "REJECT", "pass", "reject"])
    p_haud.add_argument("--notes", default="", help="Audit rationale/notes.")
    p_haud.add_argument("--span-id", default=None, help="Optional specific span_id audited.")
    p_haud.add_argument("--actor", default=None, help="Optional explicit auditor actor ID.")
    p_haud.add_argument("--session-dir", default=None)
    p_haud.add_argument("--out", default=None)
    p_haud.set_defaults(func=_cmd_harness_audit)

    # 18e. harness status
    p_hst = h_sub.add_parser("status", help="Inspect harness session state, per-span status, and event trail.")
    p_hst.add_argument("session_id", help="Harness session ID.")
    p_hst.add_argument("--session-dir", default=None)
    p_hst.add_argument("--out", default=None)
    p_hst.set_defaults(func=_cmd_harness_status)

    # 18f. harness apply
    p_hap = h_sub.add_parser("apply", help="Run pre-write lock guard, reassemble, write atomically, and certify receipt.")
    p_hap.add_argument("session_id", help="Harness session ID.")
    p_hap.add_argument("--out-file", default=None, help="Optional destination path for patched output file.")
    p_hap.add_argument("--receipt", default=None, help="Optional SHA-256 audit receipt JSON path.")
    p_hap.add_argument("--require-audit", action="store_true", help="Fail closed unless an independent auditor recorded PASS.")
    p_hap.add_argument("--session-dir", default=None)
    p_hap.add_argument("--out", default=None, help="Optional JSON report output path.")
    p_hap.set_defaults(func=_cmd_harness_apply)

    # 18g. harness validate-contracts
    p_hvc = h_sub.add_parser("validate-contracts", help="Validate all 5 declarative TOML contracts and bundled wheel parity.")
    p_hvc.add_argument("--contracts-dir", default=None)
    p_hvc.add_argument("--skip-parity", action="store_true")
    p_hvc.add_argument("--out", default=None)
    p_hvc.set_defaults(func=_cmd_harness_validate_contracts)

    return parser


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except Exception as exc:
        sys.stderr.write(f"ERROR: {type(exc).__name__}: {exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
