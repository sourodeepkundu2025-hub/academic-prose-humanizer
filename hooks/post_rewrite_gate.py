#!/usr/bin/env python3
"""Fail-Closed Post-Rewrite Gate Hook (`hooks/post_rewrite_gate.py`).

Enforces `contracts/invariants.toml` (D1-D10 zero-corruption gates + sentinel bijection)
and `contracts/presets.toml` (4-axis Walter-parity + Q1-academic numerical target bands)
on every candidate rewrite.

Exit codes:
  0 — PASS (zero D1-D10 critical/high defects, zero Purple-Spin alert, preset caps met).
  2 — REJECT (fail-closed; prints JSON repair directives to stdout).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

# Portable repo-relative import fallback when invoked outside editable install
_REPO_ROOT = Path(__file__).resolve().parent.parent
_SRC_DIR = _REPO_ROOT / "src"
if _SRC_DIR.is_dir() and str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from prose_humanizer.contracts_loader import resolve_preset  # noqa: E402
from prose_humanizer.detector import score_passage  # noqa: E402
from prose_humanizer.invariants import verify_span_invariants  # noqa: E402
from prose_humanizer.io_utils import configure_utf8_stdio, read_json, read_text_utf8  # noqa: E402
from prose_humanizer.locks_and_freeze import is_latex_text, strip_latex_to_plain  # noqa: E402


def _load_text_or_file(value: str) -> str:
    p = Path(value)
    if p.is_file():
        return read_text_utf8(p)
    return value


def _parse_terms(raw_values: list[str] | None) -> list[str]:
    terms: list[str] = []
    seen: set[str] = set()
    for entry in raw_values or []:
        for part in str(entry).split(","):
            tok = part.strip()
            if tok and tok not in seen:
                seen.add(tok)
                terms.append(tok)
    return terms


def _parse_preset_spec(
    preset_str: str | None,
    readability: str,
    purpose: str,
    strength: str,
    voice_policy: str,
) -> tuple[str, str, str, str]:
    if not preset_str:
        return readability, purpose, strength, voice_policy
    parts = [p.strip() for p in re_split_preset(preset_str) if p.strip()]
    r, p, s, v = readability, purpose, strength, voice_policy
    if len(parts) >= 1:
        r = parts[0]
    if len(parts) >= 2:
        p = parts[1]
    if len(parts) >= 3:
        s = parts[2]
    if len(parts) >= 4:
        v = parts[3]
    return r, p, s, v


def re_split_preset(spec: str) -> list[str]:
    for sep in (":", "/", ","):
        if sep in spec:
            return spec.split(sep)
    return [spec]


def evaluate_post_rewrite_gate(
    *,
    original: str,
    candidate: str,
    readability: str = "university",
    purpose: str = "academic",
    strength: str = "enhanced",
    voice_policy: str = "third_person_strict",
    sentinel_map: dict[str, str] | None = None,
    context_before: str = "",
    context_after: str = "",
    freeze_terms: list[str] | None = None,
    enforce_target_score: bool = False,
    contracts_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Run fail-closed D1-D10 + preset constraint check and emit structured repair directives on reject."""
    resolved = resolve_preset(
        readability=readability,
        purpose=purpose,
        strength=strength,
        voice_policy=voice_policy,
        contracts_dir=contracts_dir,
    )

    ver = verify_span_invariants(
        original=original,
        candidate=candidate,
        sentinel_map=sentinel_map,
        voice_policy=resolved["voice_policy"],
        max_sentence_words=int(resolved["max_sentence_words"]),
        max_word_expansion_pct=float(resolved["word_delta_hard_cap"]),
        include_mode_b_delta=True,
        context_before=context_before,
        context_after=context_after,
        extra_protected_terms=freeze_terms or None,
    )

    restored = ver["restored_candidate"]
    restored_plain = strip_latex_to_plain(restored) if is_latex_text(original) else restored
    sc = score_passage(restored_plain, mode="zero_ml", strip_latex=False)
    spin_alert = bool(sc["features"]["paraphrase_spin"]["alert"])
    after_score = float(sc["score_0_100"])
    target_score = float(resolved["target_mode_b_score"])
    sty = sc["features"].get("stylometry", {})

    preset_violations: list[dict[str, Any]] = []
    if spin_alert:
        preset_violations.append({
            "rule": "PARAPHRASE_SPIN_ALERT",
            "severity": "high",
            "message": f"Paraphrase-Spin alert active (signals={sc['features']['paraphrase_spin'].get('signals', [])}).",
        })
    if enforce_target_score and after_score > target_score:
        preset_violations.append({
            "rule": "MODE_B_ABOVE_PRESET_TARGET",
            "severity": "high",
            "message": f"Mode B score {after_score:.1f}/100 exceeds preset target <= {target_score:.1f}/100.",
        })

    repair_directives: list[str] = []
    for v in ver["violations"]:
        if v["severity"] in ("critical", "high"):
            repair_directives.append(f"[{v['code']}:{v['rule']}] {v['message']}")
    for pv in preset_violations:
        repair_directives.append(f"[PRESET:{pv['rule']}] {pv['message']}")

    band_advisories: list[str] = []
    func_pct = float(sty.get("func_word_pct", 28.0))
    if func_pct < resolved["func_share_min"] or func_pct > resolved["func_share_max"]:
        band_advisories.append(
            f"func_share={func_pct:.1f}% outside [{resolved['func_share_min']}, {resolved['func_share_max']}]%"
        )
    if float(ver["trigram_jaccard_vs_original"]) > resolved["trigram_jaccard_max"] + 0.20:
        band_advisories.append(
            f"3g-Jaccard={ver['trigram_jaccard_vs_original']:.2f} above preset ceiling {resolved['trigram_jaccard_max']}"
        )

    passed = bool(ver["passed"]) and (len(preset_violations) == 0)

    return {
        "ok": passed,
        "status": "PASS" if passed else "REJECT",
        "passed": passed,
        "restored_candidate": restored,
        "after_score_0_100": after_score,
        "target_mode_b_score": target_score,
        "spin_alert": spin_alert,
        "critical_count": ver["critical_count"],
        "high_count": ver["high_count"],
        "warning_count": ver["warning_count"],
        "defect_codes_triggered": ver["defect_codes_triggered"],
        "violations": ver["violations"],
        "preset_violations": preset_violations,
        "repair_directives": repair_directives,
        "band_advisories": band_advisories,
        "trigram_jaccard_vs_original": ver["trigram_jaccard_vs_original"],
        "word_delta_pct": ver["word_delta_pct"],
        "mode_b_delta": ver["mode_b_delta"],
        "resolved_preset": resolved,
    }


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(
        description="Fail-closed D1-D10 + preset target-band gate hook (exit 0 on PASS, exit 2 on REJECT)."
    )
    parser.add_argument("--original", default=None, help="Original span file path or raw text string.")
    parser.add_argument("--candidate", default=None, help="Candidate rewrite file path or raw text string.")
    parser.add_argument(
        "--preset",
        default=None,
        help="Optional 4-axis shorthand `readability:purpose:strength[:voice_policy]` (e.g. phd:journal_q1:enhanced).",
    )
    parser.add_argument("--readability", default="university")
    parser.add_argument("--purpose", default="academic")
    parser.add_argument("--strength", default="enhanced")
    parser.add_argument("--voice-policy", default="third_person_strict")
    parser.add_argument("--locked-json", default=None, help="Optional sentinel/context lock JSON path.")
    parser.add_argument("--freeze-terms", action="append", default=[], help="Custom protected terms (comma-separated or repeatable).")
    parser.add_argument("--enforce-target-score", action="store_true", help="Also fail if Mode B score exceeds preset target.")
    parser.add_argument("--contracts-dir", default=None, help="Optional override contracts directory.")
    args = parser.parse_args(argv)

    stdin_payload: dict[str, Any] = {}
    if (args.original is None or args.candidate is None) and not sys.stdin.isatty():
        raw_in = sys.stdin.read().strip()
        if raw_in:
            try:
                parsed = json.loads(raw_in)
                if isinstance(parsed, dict):
                    stdin_payload = parsed
            except Exception:
                pass

    orig_arg = args.original if args.original is not None else stdin_payload.get("original")
    cand_arg = args.candidate if args.candidate is not None else stdin_payload.get("candidate")

    # Non-interfering passthrough if invoked by a generic PostToolUse hook without original+candidate payload
    if orig_arg is None or cand_arg is None:
        if stdin_payload and not args.original and not args.candidate:
            sys.stdout.write(json.dumps({"ok": True, "status": "SKIPPED", "reason": "no_rewrite_payload"}) + "\n")
            sys.stdout.flush()
            return 0
        sys.stderr.write("ERROR: Both --original and --candidate are required.\n")
        return 2

    orig_text = _load_text_or_file(str(orig_arg))
    cand_text = _load_text_or_file(str(cand_arg))

    sentinel_map = stdin_payload.get("sentinel_map")
    ctx_before = str(stdin_payload.get("context_before") or "")
    ctx_after = str(stdin_payload.get("context_after") or "")
    voice_policy = args.voice_policy
    freeze_terms = _parse_terms(args.freeze_terms)
    if isinstance(stdin_payload.get("freeze_terms"), list):
        freeze_terms = _parse_terms(freeze_terms + [str(t) for t in stdin_payload["freeze_terms"]])

    if args.locked_json:
        locked = read_json(args.locked_json)
        if isinstance(locked, dict):
            sentinel_map = locked.get("sentinel_map", sentinel_map)
            raw_b = locked.get("context_before_locked_readonly") or locked.get("context_before") or ""
            raw_a = locked.get("context_after_locked_readonly") or locked.get("context_after") or ""
            ctx_before = " ".join(raw_b) if isinstance(raw_b, list) else str(raw_b)
            ctx_after = " ".join(raw_a) if isinstance(raw_a, list) else str(raw_a)
            if locked.get("voice_policy"):
                voice_policy = str(locked["voice_policy"])
            if isinstance(locked.get("protected_terms"), list):
                freeze_terms = _parse_terms(freeze_terms + [str(t) for t in locked["protected_terms"]])

    preset_spec = args.preset or stdin_payload.get("preset")
    r_k, p_k, s_k, v_k = _parse_preset_spec(
        str(preset_spec) if preset_spec else None,
        str(stdin_payload.get("readability", args.readability)),
        str(stdin_payload.get("purpose", args.purpose)),
        str(stdin_payload.get("strength", args.strength)),
        str(stdin_payload.get("voice_policy", voice_policy)),
    )

    result = evaluate_post_rewrite_gate(
        original=orig_text,
        candidate=cand_text,
        readability=r_k,
        purpose=p_k,
        strength=s_k,
        voice_policy=v_k,
        sentinel_map=sentinel_map,
        context_before=ctx_before,
        context_after=ctx_after,
        freeze_terms=freeze_terms or None,
        enforce_target_score=bool(args.enforce_target_score or stdin_payload.get("enforce_target_score")),
        contracts_dir=args.contracts_dir,
    )

    sys.stdout.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    return 0 if result["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
