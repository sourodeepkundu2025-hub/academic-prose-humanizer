"""Parallel Batch Execution Engine with Strict Per-Item Exception Isolation.

Supports concurrent execution of `humanize`, `detect`, `grammar`, and `similarity`
across arbitrary item lists via `concurrent.futures.ThreadPoolExecutor`, always returning
ordered partial results even when individual items fail.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import time
from typing import Any

from prose_humanizer.detector import detect_document
from prose_humanizer.grammar_and_similarity import check_grammar_and_style, check_similarity
from prose_humanizer.rewriter import humanize_text

SUPPORTED_OPERATIONS = frozenset({"humanize", "detect", "grammar", "similarity"})

_HUMANIZE_KEYS = frozenset({
    "provider",
    "model",
    "base_url",
    "api_key",
    "readability",
    "purpose",
    "strength",
    "voice_policy",
    "locked_sentences",
    "turnitin_map",
    "mode",
    "threshold",
    "target_score",
    "candidates_per_pass",
    "max_passes",
})


def _execute_single_item(
    index: int,
    raw_item: dict[str, Any] | str,
    default_op: str,
    defaults: dict[str, Any],
) -> dict[str, Any]:
    t0 = time.perf_counter()
    if isinstance(raw_item, str):
        item: dict[str, Any] = {"id": f"item_{index + 1}", "text": raw_item}
    elif isinstance(raw_item, dict):
        item = raw_item
    else:
        return {
            "id": f"item_{index + 1}",
            "index": index,
            "ok": False,
            "operation": default_op,
            "error": f"Invalid batch item type: {type(raw_item).__name__}",
            "elapsed_ms": 0.0,
        }

    item_id = str(item.get("id") or f"item_{index + 1}")
    op = str(item.get("operation") or default_op).strip().lower()
    merged = {**defaults, **item}

    try:
        if op not in SUPPORTED_OPERATIONS:
            raise ValueError(
                f"Unsupported batch operation '{op}'. Supported: {sorted(SUPPORTED_OPERATIONS)}."
            )

        text = merged.get("text")
        source_path = merged.get("source_path")

        if op == "humanize":
            if text is None or not isinstance(text, str):
                raise ValueError("Batch 'humanize' item requires a string 'text' field.")
            kwargs = {k: merged[k] for k in _HUMANIZE_KEYS if k in merged}
            res = humanize_text(text, **kwargs)
        elif op == "detect":
            if text is None and source_path is None:
                raise ValueError("Batch 'detect' item requires 'text' or 'source_path'.")
            res = detect_document(
                text=text,
                source_path=source_path,
                mode=str(merged.get("mode", "zero_ml")),
                threshold=float(merged.get("threshold", 0.42)),
            )
        elif op == "grammar":
            if text is None or not isinstance(text, str):
                raise ValueError("Batch 'grammar' item requires a string 'text' field.")
            res = check_grammar_and_style(
                text,
                voice_policy=str(merged.get("voice_policy", "third_person_strict")),
                spelling_preference=str(merged.get("spelling_preference", "auto")),
            )
        else:  # similarity
            if text is None or not isinstance(text, str):
                raise ValueError("Batch 'similarity' item requires a string 'text' field.")
            res = check_similarity(
                text,
                references=merged.get("references"),
                turnitin_map=merged.get("turnitin_map"),
                shingle_size=int(merged.get("shingle_size", 5)),
            )

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return {
            "id": item_id,
            "index": index,
            "ok": True,
            "operation": op,
            "result": res,
            "elapsed_ms": elapsed_ms,
        }
    except Exception as exc:
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        # Never leak raw api_key in exception text
        err_str = f"{type(exc).__name__}: {exc}"
        key_val = merged.get("api_key")
        if isinstance(key_val, str) and len(key_val) >= 4:
            err_str = err_str.replace(key_val, "***REDACTED***")
        return {
            "id": item_id,
            "index": index,
            "ok": False,
            "operation": op,
            "error": err_str,
            "elapsed_ms": elapsed_ms,
        }


def run_batch(
    items: list[dict[str, Any]],
    *,
    operation: str = "humanize",
    defaults: dict[str, Any] | None = None,
    max_workers: int = 4,
) -> dict[str, Any]:
    """Execute a batch of `humanize`, `detect`, `grammar`, or `similarity` jobs in parallel.

    Strict per-item exception isolation ensures partial results are always returned in input order.
    """
    op = (operation or "humanize").strip().lower()
    if op not in SUPPORTED_OPERATIONS:
        raise ValueError(
            f"Unsupported batch operation '{op}'. Supported: {sorted(SUPPORTED_OPERATIONS)}."
        )

    item_list = list(items or [])
    base_defaults = dict(defaults or {})
    n_items = len(item_list)
    if n_items == 0:
        return {
            "ok": True,
            "operation": op,
            "total": 0,
            "succeeded": 0,
            "failed": 0,
            "results": [],
        }

    workers = max(1, min(int(max_workers), n_items, 16))
    ordered_results: list[dict[str, Any] | None] = [None] * n_items

    if workers == 1 or n_items == 1:
        for idx, it in enumerate(item_list):
            ordered_results[idx] = _execute_single_item(idx, it, op, base_defaults)
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = {
                pool.submit(_execute_single_item, idx, it, op, base_defaults): idx
                for idx, it in enumerate(item_list)
            }
            for fut in as_completed(futs):
                idx = futs[fut]
                ordered_results[idx] = fut.result()

    final_results = [r for r in ordered_results if r is not None]
    succeeded = sum(1 for r in final_results if r["ok"])
    failed = len(final_results) - succeeded

    return {
        "ok": failed == 0,
        "operation": op,
        "total": len(final_results),
        "succeeded": succeeded,
        "failed": failed,
        "results": final_results,
    }


__all__ = ["run_batch", "SUPPORTED_OPERATIONS"]
