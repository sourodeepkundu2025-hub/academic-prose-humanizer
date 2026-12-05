#!/usr/bin/env python3
"""Fail-Closed Pre-Write Lock & Sentinel Guard Hook (`hooks/pre_write_lock_guard.py`).

Verifies BEFORE committing a proposed file write that:
  1. 100% of SHA-256 `LOCKED_WHITE` / `LOCKED_CLEAN` sentences remain byte-for-byte intact.
  2. Zero unresolved sentinel tokens (`⟦KIND_NNN⟧`) or dangling `⟦`/`⟧` delimiters leaked.

Accepts:
  - CLI args: `--proposed <file>` (or `--proposed-text <str>`) and `--locks <locks.json>`
    (supports raw lock lists, `rewrite_plan.json`, or `.prose_harness/<id>/state.json`!)
  - Or stdin JSON `PreToolUse` payload (`{"tool_input": {"file_path": ..., "content": ...}, "locks_path": ...}`)

Exit codes:
  0 — SAFE (100% SHA-256 lock parity and 0 leaked sentinels).
  2 — BLOCKED (fail-closed; prints JSON diagnostics detailing missing locks or sentinel leaks).
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sys
from typing import Any

# Portable repo-relative import fallback when invoked outside editable install
_REPO_ROOT = Path(__file__).resolve().parent.parent
_SRC_DIR = _REPO_ROOT / "src"
if _SRC_DIR.is_dir() and str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from prose_humanizer.io_utils import (  # noqa: E402
    canonical_sha256,
    configure_utf8_stdio,
    read_json,
    read_text_utf8,
    sha256_text,
)
from prose_humanizer.locks_and_freeze import (  # noqa: E402
    SENTINEL_RE,
    detect_document_format,
    is_latex_text,
    parse_document,
    split_sentences,
    strip_latex_to_plain,
    verify_clean_sentence_locks,
)
from prose_humanizer.rewriter import (  # noqa: E402
    _is_standalone_heading_line,
    _split_document_blocks,
)


def _extract_locks_list(raw_locks: Any) -> list[dict[str, Any]]:
    """Accept a raw list of lock dicts, a `rewrite_plan.json`, or a harness `state.json`."""
    if isinstance(raw_locks, list):
        return [lk for lk in raw_locks if isinstance(lk, dict)]
    if isinstance(raw_locks, dict):
        if isinstance(raw_locks.get("locks"), list):
            return [lk for lk in raw_locks["locks"] if isinstance(lk, dict)]
        if isinstance(raw_locks.get("plan"), dict) and isinstance(raw_locks["plan"].get("locks"), list):
            return [lk for lk in raw_locks["plan"]["locks"] if isinstance(lk, dict)]
    raise ValueError("Locks JSON must be a list of SHA-256 lock records or an object containing a 'locks' list.")


def _parse_proposed_text_to_doc(text: str, *, is_tex: bool = False) -> dict[str, Any]:
    sents: list[dict[str, Any]] = []
    for p_chunk in [p for p in _split_document_blocks(text, is_tex=is_tex) if p.strip()]:
        p_s = p_chunk.strip()
        chunk_sents = (
            [p_s]
            if ((not is_tex) and _is_standalone_heading_line(p_s))
            else split_sentences(p_s, latex_aware=is_tex)
        )
        for rs in chunk_sents:
            ps_txt = strip_latex_to_plain(rs) if is_tex else re.sub(r"\s+", " ", rs).strip()
            sents.append({
                "raw_text": rs,
                "plain_text": ps_txt,
                "raw_sha256": sha256_text(rs),
                "canonical_sha256": canonical_sha256(ps_txt),
            })
    return {"sentences": sents}


def check_pre_write_lock_guard(
    *,
    proposed_path: str | Path | None = None,
    proposed_text: str | None = None,
    locks: list[dict[str, Any]],
    doc_format: str | None = None,
) -> dict[str, Any]:
    """Verify 100% SHA-256 lock parity and 0 leaked sentinels on a proposed file or raw text."""
    if proposed_path is not None:
        p = Path(proposed_path)
        if not p.is_file():
            return {
                "ok": False,
                "status": "BLOCKED",
                "reasons": [f"Proposed file not found: {p}"],
                "unresolved_sentinel_count": 0,
                "lock_verification": None,
            }
        fmt = doc_format or detect_document_format(p)
        parsed_doc = parse_document(p, fmt=fmt)
        raw_content = (
            "\n".join(u["raw_text"] for u in parsed_doc["units"])
            if fmt == "docx"
            else read_text_utf8(p)
        )
    elif proposed_text is not None:
        raw_content = proposed_text
        is_tex = (doc_format == "latex") or is_latex_text(raw_content)
        parsed_doc = _parse_proposed_text_to_doc(raw_content, is_tex=is_tex)
    else:
        return {
            "ok": False,
            "status": "BLOCKED",
            "reasons": ["No proposed file or text supplied to pre-write lock guard."],
            "unresolved_sentinel_count": 0,
            "lock_verification": None,
        }

    found_sentinels = SENTINEL_RE.findall(raw_content)
    dangling_open = raw_content.count("⟦")
    dangling_close = raw_content.count("⟧")
    unresolved_count = len(found_sentinels) + max(0, dangling_open - len(found_sentinels)) + max(0, dangling_close - len(found_sentinels))

    lock_check = verify_clean_sentence_locks(parsed_doc, locks, mode="raw")

    reasons: list[str] = []
    if unresolved_count > 0:
        reasons.append(
            f"Detected {unresolved_count} leaked/unresolved sentinel token(s) or delimiter(s) in proposed output."
        )
    if not lock_check["ok"]:
        reasons.append(
            f"SHA-256 LOCKED_WHITE violation: {lock_check['altered_or_missing_count']} of "
            f"{lock_check['total_locked']} locked clean sentence(s) were altered or deleted."
        )

    safe = (unresolved_count == 0) and bool(lock_check["ok"])
    return {
        "ok": safe,
        "status": "SAFE" if safe else "BLOCKED",
        "reasons": reasons,
        "unresolved_sentinel_count": unresolved_count,
        "leaked_sentinels": [f"⟦{k}_{n}⟧" for k, n in found_sentinels[:20]],
        "lock_verification": lock_check,
    }


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(
        description="Fail-closed SHA-256 LOCKED_WHITE & zero-sentinel pre-write guard (exit 0 SAFE, exit 2 BLOCKED)."
    )
    parser.add_argument("--proposed", default=None, help="Path to proposed file (or '-' for stdin text).")
    parser.add_argument("--proposed-text", default=None, help="Proposed raw text content.")
    parser.add_argument("--locks", default=None, help="Path to locks JSON (list, rewrite_plan.json, or harness state.json).")
    parser.add_argument("--format", choices=["latex", "markdown", "docx", "text"], default=None)
    args = parser.parse_args(argv)

    stdin_payload: dict[str, Any] = {}
    if args.proposed is None and args.proposed_text is None and not sys.stdin.isatty():
        raw_in = sys.stdin.read().strip()
        if raw_in:
            try:
                parsed = json.loads(raw_in)
                if isinstance(parsed, dict):
                    stdin_payload = parsed
            except Exception:
                pass

    locks_path = (
        args.locks
        or stdin_payload.get("locks_path")
        or os.environ.get("PROSE_HARNESS_LOCKS_JSON")
    )

    proposed_path: str | Path | None = None
    proposed_text: str | None = args.proposed_text

    if args.proposed == "-":
        proposed_text = sys.stdin.read()
    elif args.proposed is not None:
        proposed_path = Path(args.proposed)
    elif stdin_payload:
        tool_input = stdin_payload.get("tool_input") or stdin_payload
        if isinstance(tool_input, dict):
            if isinstance(tool_input.get("content"), str):
                proposed_text = tool_input["content"]
            elif isinstance(tool_input.get("file_path"), str) and Path(tool_input["file_path"]).is_file():
                proposed_path = Path(tool_input["file_path"])

    # If triggered from a generic PreToolUse hook without an active locks file, check sentinel leakage only
    locks: list[dict[str, Any]] = []
    if locks_path:
        lp = Path(str(locks_path))
        if not lp.is_file():
            sys.stdout.write(
                json.dumps({"ok": False, "status": "BLOCKED", "reasons": [f"Locks file not found: {lp}"]}, indent=2) + "\n"
            )
            sys.stdout.flush()
            return 2
        locks = _extract_locks_list(read_json(lp))
    elif stdin_payload and proposed_path is None and proposed_text is None:
        sys.stdout.write(json.dumps({"ok": True, "status": "SAFE", "reason": "no_active_write_payload"}) + "\n")
        sys.stdout.flush()
        return 0

    result = check_pre_write_lock_guard(
        proposed_path=proposed_path,
        proposed_text=proposed_text,
        locks=locks,
        doc_format=args.format,
    )
    sys.stdout.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    return 0 if result["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
