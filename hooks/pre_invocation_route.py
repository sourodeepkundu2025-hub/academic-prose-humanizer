#!/usr/bin/env python3
"""Pre-Invocation Prompt Auto-Router Hook (`hooks/pre_invocation_route.py`).

Reads `contracts/routing.toml` and classifies an incoming user prompt (passed via `--prompt`
or stdin JSON/text) into one of the 7 Academic Prose Humanizer routes, emitting a structured
`<HUMANIZER_ROUTE>` payload when matched and staying silent on out-of-scope exclusions or
unrelated prompts.

Exit codes:
  0 — Always exits 0 (advisory non-blocking pre-invocation router).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

# Portable repo-relative import fallback when invoked outside editable install
_REPO_ROOT = Path(__file__).resolve().parent.parent
_SRC_DIR = _REPO_ROOT / "src"
if _SRC_DIR.is_dir() and str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from prose_humanizer.contracts_loader import load_contract  # noqa: E402
from prose_humanizer.io_utils import configure_utf8_stdio  # noqa: E402


def _extract_prompt_from_stdin(raw_stdin: str) -> str:
    txt = (raw_stdin or "").strip()
    if not txt:
        return ""
    try:
        parsed = json.loads(txt)
        if isinstance(parsed, dict):
            for key in ("prompt", "user_prompt", "message", "input", "text"):
                val = parsed.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
            # Nested hook payload shape
            nested = parsed.get("payload") or parsed.get("data")
            if isinstance(nested, dict):
                for key in ("prompt", "user_prompt", "message", "text"):
                    val = nested.get(key)
                    if isinstance(val, str) and val.strip():
                        return val.strip()
            return ""
        if isinstance(parsed, str):
            return parsed.strip()
    except Exception:
        pass
    return txt


def route_prompt(
    prompt: str,
    *,
    contracts_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Evaluate `prompt` against `contracts/routing.toml` exclusions first, then positive routes."""
    text = (prompt or "").strip()
    if not text:
        return {
            "routed": False,
            "excluded": False,
            "route_id": None,
            "reason": "empty_prompt",
        }

    cfg = load_contract("routing", contracts_dir=contracts_dir)
    defaults = cfg.get("defaults") or {}
    flags = re.IGNORECASE if defaults.get("case_insensitive", True) else 0
    emit_tag = str(defaults.get("emit_tag", "HUMANIZER_ROUTE"))

    # 1. Fail-safe exclusion check FIRST
    for excl in cfg.get("exclusions") or []:
        matched_pats: list[str] = []
        for pat in excl.get("patterns") or []:
            if re.search(pat, text, flags):
                matched_pats.append(pat)
        if matched_pats:
            return {
                "routed": False,
                "excluded": True,
                "exclusion_id": str(excl.get("id", "excluded")),
                "reason": str(excl.get("reason", "Prompt matched an exclusion rule.")),
                "matched_patterns": matched_pats,
                "emit_tag": emit_tag,
            }

    # 2. Positive route matching (ordered by priority descending, then trigger hit count descending)
    best: dict[str, Any] | None = None
    best_key: tuple[int, int] = (-1, -1)

    for route in cfg.get("routes") or []:
        hits: list[str] = []
        for pat in route.get("patterns") or []:
            m = re.search(pat, text, flags)
            if m:
                hits.append(m.group(0))
        if not hits:
            continue
        prio = int(route.get("priority", 50))
        score_key = (prio, len(hits))
        if score_key > best_key:
            best_key = score_key
            best = {
                "routed": True,
                "excluded": False,
                "route_id": str(route["id"]),
                "priority": prio,
                "skill": str(route.get("skill", "")),
                "mode": str(route.get("mode", "")),
                "cli_command": str(route.get("cli_command", "")),
                "mcp_tools": list(route.get("mcp_tools") or []),
                "recommended_preset": dict(route.get("recommended_preset") or {}),
                "description": str(route.get("description", "")),
                "matched_triggers": hits,
                "confidence": min(1.0, round(0.65 + 0.12 * len(hits), 2)),
                "emit_tag": emit_tag,
            }

    if best is not None:
        return best

    return {
        "routed": False,
        "excluded": False,
        "route_id": None,
        "reason": "no_route_matched",
        "emit_tag": emit_tag,
    }


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(
        description="Route user prompts against contracts/routing.toml (silent on exclusions/non-matches)."
    )
    parser.add_argument("--prompt", default=None, help="Prompt text to classify (otherwise read from stdin).")
    parser.add_argument("--contracts-dir", default=None, help="Optional override contracts directory.")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit raw JSON even when excluded/unmatched.")
    args = parser.parse_args(argv)

    if args.prompt is not None:
        prompt_text = args.prompt
    elif not sys.stdin.isatty():
        prompt_text = _extract_prompt_from_stdin(sys.stdin.read())
    else:
        prompt_text = ""

    result = route_prompt(prompt_text, contracts_dir=args.contracts_dir)

    if args.as_json:
        sys.stdout.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
        sys.stdout.flush()
        return 0

    if result.get("routed"):
        tag = result.get("emit_tag", "HUMANIZER_ROUTE")
        body = {k: v for k, v in result.items() if k != "emit_tag"}
        sys.stdout.write(f"<{tag}>\n{json.dumps(body, indent=2, ensure_ascii=False)}\n</{tag}>\n")
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
