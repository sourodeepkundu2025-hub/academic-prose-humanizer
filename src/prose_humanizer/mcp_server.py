"""Lightweight pure-stdlib JSON-RPC 2.0 stdio MCP server (`prose-humanize mcp-serve`).

Exposes 21 offline/BYO-LLM tools (100% additive & backward-compatible with v1.0, v2.0 & v2.1 MCP clients):
  1.  `local_detect`               — Mode B offline risk scoring + Purple-spin alert + sentence rankings
  2.  `local_humanize`             — v2.1 closed-loop flagged-phrase eradication + multi-drafts + freeze terms
  3.  `local_ingest_turnitin`      — Mode A 4-format Turnitin PDF/JSON/MD parser + clean locks
  4.  `local_prepare_plan`         — Mode A/B span planner with SHA-256 locks, sentinels & bridges
  5.  `local_verify_rewrite`       — 10-layer D1-D10 invariant gate + multi-candidate ranking
  6.  `local_apply_patch`          — Atomic multi-format patcher + SHA-256 lock verification + receipt
  7.  `local_batch_audit`          — v1.0 batch risk & invariant auditor (backward-compatible)
  8.  `local_grammar_check`        — v2.0/v2.1 offline academic grammar, mechanics, spelling & style checker
  9.  `local_similarity_check`     — v2.0 offline k-shingle similarity & originality guard
  10. `local_batch_humanize`       — v2.0 parallel batch humanizer/detector/grammar/similarity runner
  11. `local_history_list`         — v2.0 searchable SQLite history reader
  12. `local_rewrite_sentence`     — v2.1 targeted single-sentence rewriter (1-3 verified alternatives)
  13. `local_grammar_fix`          — v2.1 sentinel-safe deterministic grammar & spelling auto-fixer
  14. `local_handoff_prepare`      — v2.1 Zero-API Agent-Handoff prompt freezer with SHA-256 clean locks
  15. `local_handoff_verify`       — v2.1 Zero-API Agent-Handoff sentinel restorer & D1-D10 verifier
  16. `harness_start_session`      — v3.0 event-driven harness intake + SHA-256 lock + sentinel freeze session
  17. `harness_next_span`          — v3.0 controlled LLM directive dispatcher (fires on_before_rewrite)
  18. `harness_submit_candidate`   — v3.0 fail-closed D1-D10 + preset gate with surgical retry feedback
  19. `harness_record_audit`       — v3.0 independent auditor verdict recorder (enforces zero_self_approval)
  20. `harness_apply_and_certify`  — v3.0 pre-write lock guard + atomic write + SHA-256 certification receipt
  21. `harness_validate_contracts` — v3.0 declarative TOML contracts & bundled wheel parity validator
"""

from __future__ import annotations

import json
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
from prose_humanizer.invariants import rank_candidates, verify_span_invariants
from prose_humanizer.io_utils import atomic_write_json, read_json
from prose_humanizer.planner_and_patcher import (
    apply_verified_patches,
    create_rewrite_plan,
    verify_plan_candidates,
)
from prose_humanizer.rewriter import (
    humanize_document,
    humanize_text,
    prepare_handoff_packet,
    rewrite_single_sentence,
    verify_handoff_output,
)
from prose_humanizer.turnitin_ingest import ingest_turnitin_report

PROTOCOL_VERSION = "2025-03-26"

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "local_detect",
        "description": "Offline Mode B AI-risk, Paraphrase-Spin (Turnitin Purple), WP:AISIGNS/Kobak-2025, and stylometric detector.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Raw text or LaTeX prose to analyze (mutually exclusive with source_path)."},
                "source_path": {"type": "string", "description": "Path to .tex, .md, .docx, or .txt file."},
                "mode": {"type": "string", "enum": ["zero_ml", "hybrid"], "default": "zero_ml"},
                "threshold": {"type": "number", "default": 0.42},
                "hf_cache": {"type": "string"},
                "python_ml": {"type": "string"},
            },
        },
    },
    {
        "name": "local_humanize",
        "description": "Run the closed-loop flagged-phrase eradication engine on raw text or a .tex/.md/.txt/.docx manuscript with SHA-256 locks, frozen sentinels, and D1-D10 invariant gating.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Raw prose or LaTeX text to humanize."},
                "source_path": {"type": "string", "description": "Optional source document path (.tex/.md/.txt/.docx)."},
                "out_path": {"type": "string", "description": "Destination path when using source_path."},
                "turnitin_path": {"type": "string"},
                "receipt_path": {"type": "string"},
                "provider": {"type": "string", "default": "deterministic_offline"},
                "model": {"type": "string"},
                "base_url": {"type": "string"},
                "readability": {"type": "string", "enum": ["high_school", "university", "masters", "phd", "journalist", "general"], "default": "university"},
                "purpose": {"type": "string", "enum": ["academic", "journal_q1", "thesis", "technical_report", "grant", "general"], "default": "academic"},
                "strength": {"type": "string", "enum": ["light", "balanced", "enhanced", "maximum"], "default": "enhanced"},
                "voice_policy": {"type": "string", "enum": ["third_person_strict", "first_person_allowed"], "default": "third_person_strict"},
                "locked_sentences": {"type": "array", "items": {"type": "string"}},
                "protected_terms": {"type": "array", "items": {"type": "string"}},
                "turnitin_map": {"type": "object"},
                "mode": {"type": "string", "enum": ["zero_ml", "hybrid"], "default": "zero_ml"},
                "threshold": {"type": "number", "default": 0.42},
                "target_score": {"type": "number", "default": 35.0},
                "candidates_per_pass": {"type": "integer", "default": 2},
                "max_passes": {"type": "integer", "default": 2},
                "return_drafts": {"type": "integer", "default": 3},
            },
        },
    },
    {
        "name": "local_ingest_turnitin",
        "description": "Ingest a Turnitin PDF (AI_V2_DUAL, AI_V3_UNIFIED, SIM_MODERN, SIM_CLASSIC), JSON, or Markdown flag map with optional source alignment.",
        "inputSchema": {
            "type": "object",
            "required": ["report_path"],
            "properties": {
                "report_path": {"type": "string"},
                "source_path": {"type": "string"},
                "out_path": {"type": "string"},
            },
        },
    },
    {
        "name": "local_prepare_plan",
        "description": "Build a Mode A (with turnitin_path) or Mode B rewrite plan with SHA-256 clean locks, frozen sentinels, and read-only context bridges.",
        "inputSchema": {
            "type": "object",
            "required": ["source_path"],
            "properties": {
                "source_path": {"type": "string"},
                "turnitin_path": {"type": "string"},
                "mode": {"type": "string", "enum": ["zero_ml", "hybrid"], "default": "zero_ml"},
                "threshold": {"type": "number", "default": 0.42},
                "voice_policy": {"type": "string", "enum": ["third_person_strict", "first_person_allowed"], "default": "third_person_strict"},
                "protected_terms": {"type": "array", "items": {"type": "string"}},
                "out_path": {"type": "string"},
            },
        },
    },
    {
        "name": "local_verify_rewrite",
        "description": "Run the 10-layer D1-D10 deterministic invariant & anti-Walter defect gate on either a single span (original + candidate/candidates) or a full plan.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "original": {"type": "string"},
                "candidate": {"type": "string"},
                "candidates": {"type": "array", "items": {"type": "string"}},
                "sentinel_map": {"type": "object"},
                "context_before": {"type": "string"},
                "context_after": {"type": "string"},
                "voice_policy": {"type": "string", "default": "third_person_strict"},
                "protected_terms": {"type": "array", "items": {"type": "string"}},
                "plan_path": {"type": "string"},
                "candidates_path": {"type": "string"},
                "out_path": {"type": "string"},
            },
        },
    },
    {
        "name": "local_apply_patch",
        "description": "Atomically patch verified rewrites into .tex/.md/.docx/.txt with 100% SHA-256 clean-sentence lock verification and audit receipt.",
        "inputSchema": {
            "type": "object",
            "required": ["source_path", "plan_path", "verified_path", "out_path"],
            "properties": {
                "source_path": {"type": "string"},
                "plan_path": {"type": "string"},
                "verified_path": {"type": "string"},
                "out_path": {"type": "string"},
                "receipt_path": {"type": "string"},
                "allow_partial": {"type": "boolean", "default": False},
            },
        },
    },
    {
        "name": "local_batch_audit",
        "description": "Batch-audit up to 50 text passages or file paths offline, returning per-item risk scores, verdicts, spin alerts, and optional D1-D10 diff checks.",
        "inputSchema": {
            "type": "object",
            "required": ["items"],
            "properties": {
                "items": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "string"},
                            "text": {"type": "string"},
                            "source_path": {"type": "string"},
                            "original": {"type": "string"},
                            "candidate": {"type": "string"},
                        },
                    },
                },
                "mode": {"type": "string", "enum": ["zero_ml", "hybrid"], "default": "zero_ml"},
                "threshold": {"type": "number", "default": 0.42},
            },
        },
    },
    {
        "name": "local_grammar_check",
        "description": "Offline academic grammar, Title-Case, spelling (UK/US), LaTeX delimiter, hype/Kobak cliché, and voice checker.",
        "inputSchema": {
            "type": "object",
            "required": ["text"],
            "properties": {
                "text": {"type": "string"},
                "voice_policy": {"type": "string", "enum": ["third_person_strict", "first_person_allowed"], "default": "third_person_strict"},
                "spelling_preference": {"type": "string", "enum": ["auto", "us", "uk"], "default": "auto"},
            },
        },
    },
    {
        "name": "local_similarity_check",
        "description": "Compute offline word k-shingle Jaccard containment and contiguous overlap spans against supplied reference passages or a Turnitin similarity map.",
        "inputSchema": {
            "type": "object",
            "required": ["text"],
            "properties": {
                "text": {"type": "string"},
                "references": {"type": "array", "items": {}},
                "turnitin_map": {"type": "object"},
                "shingle_size": {"type": "integer", "default": 5},
            },
        },
    },
    {
        "name": "local_batch_humanize",
        "description": "Run parallel batch humanize, detect, grammar, or similarity across multiple items with per-item exception isolation.",
        "inputSchema": {
            "type": "object",
            "required": ["items"],
            "properties": {
                "items": {"type": "array", "items": {"type": "object"}},
                "operation": {"type": "string", "enum": ["humanize", "detect", "grammar", "similarity"], "default": "humanize"},
                "defaults": {"type": "object"},
                "max_workers": {"type": "integer", "default": 4},
            },
        },
    },
    {
        "name": "local_history_list",
        "description": "Search and list saved runs from the local SQLite history store (~/.prose_humanizer/history.db).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "db_path": {"type": "string"},
                "query": {"type": "string", "default": ""},
                "tool": {"type": "string"},
                "pinned_only": {"type": "boolean", "default": False},
                "limit": {"type": "integer", "default": 50},
                "entry_id": {"type": "string"},
            },
        },
    },
    {
        "name": "local_rewrite_sentence",
        "description": "Rewrite a single target sentence inside a full document with 1-3 D1-D10 verified alternatives while preserving 100% of surrounding text verbatim.",
        "inputSchema": {
            "type": "object",
            "required": ["full_text"],
            "properties": {
                "full_text": {"type": "string"},
                "sentence_index": {"type": "integer"},
                "sentence_text": {"type": "string"},
                "provider": {"type": "string", "default": "deterministic_offline"},
                "model": {"type": "string"},
                "base_url": {"type": "string"},
                "readability": {"type": "string", "enum": ["high_school", "university", "masters", "phd", "journalist", "general"], "default": "university"},
                "purpose": {"type": "string", "enum": ["academic", "journal_q1", "thesis", "technical_report", "grant", "general"], "default": "academic"},
                "strength": {"type": "string", "enum": ["light", "balanced", "enhanced", "maximum"], "default": "enhanced"},
                "voice_policy": {"type": "string", "enum": ["third_person_strict", "first_person_allowed"], "default": "third_person_strict"},
                "protected_terms": {"type": "array", "items": {"type": "string"}},
                "locked_sentences": {"type": "array", "items": {"type": "string"}},
                "n_alternatives": {"type": "integer", "default": 3},
            },
        },
    },
    {
        "name": "local_grammar_fix",
        "description": "Apply deterministic, sentinel-safe academic grammar, casing, spelling, contraction, and cliché auto-fixes without altering LaTeX, citations, or protected symbols.",
        "inputSchema": {
            "type": "object",
            "required": ["text"],
            "properties": {
                "text": {"type": "string"},
                "issue_ids": {"type": "array", "items": {"type": "string"}},
                "voice_policy": {"type": "string", "enum": ["third_person_strict", "first_person_allowed"], "default": "third_person_strict"},
                "spelling_preference": {"type": "string", "enum": ["auto", "us", "uk"], "default": "auto"},
            },
        },
    },
    {
        "name": "local_handoff_prepare",
        "description": "Zero-API Agent-Handoff Step 1: freeze protected tokens into sentinels, SHA-256 lock clean sentences, and return a ready-to-paste calibrated prompt packet.",
        "inputSchema": {
            "type": "object",
            "required": ["text"],
            "properties": {
                "text": {"type": "string"},
                "readability": {"type": "string", "enum": ["high_school", "university", "masters", "phd", "journalist", "general"], "default": "university"},
                "purpose": {"type": "string", "enum": ["academic", "journal_q1", "thesis", "technical_report", "grant", "general"], "default": "academic"},
                "strength": {"type": "string", "enum": ["light", "balanced", "enhanced", "maximum"], "default": "enhanced"},
                "voice_policy": {"type": "string", "enum": ["third_person_strict", "first_person_allowed"], "default": "third_person_strict"},
                "protected_terms": {"type": "array", "items": {"type": "string"}},
                "locked_sentences": {"type": "array", "items": {"type": "string"}},
                "turnitin_map": {"type": "object"},
                "mode": {"type": "string", "enum": ["zero_ml", "hybrid"], "default": "zero_ml"},
                "threshold": {"type": "number", "default": 0.42},
            },
        },
    },
    {
        "name": "local_handoff_verify",
        "description": "Zero-API Agent-Handoff Step 2: restore sentinels from external LLM response text, enforce D1-D10 and SHA-256 locks (failing closed per span), and return Mode B delta + diff.",
        "inputSchema": {
            "type": "object",
            "required": ["packet", "llm_response_text"],
            "properties": {
                "packet": {"type": "object"},
                "llm_response_text": {"type": "string"},
            },
        },
    },
    {
        "name": "harness_start_session",
        "description": "v3.0 Event-Driven Harness Step 1: ingest text or manuscript file, resolve 4-axis presets.toml target bands, SHA-256 lock clean sentences, freeze sentinels, and persist an auditable session.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Raw prose or LaTeX text (mutually exclusive with source_path)."},
                "source_path": {"type": "string", "description": "Path to .tex, .md, .docx, or .txt file (sets is_file=true)."},
                "text_or_path": {"type": "string", "description": "Alternative unified text or file path argument."},
                "is_file": {"type": "boolean", "default": False},
                "turnitin_path": {"type": "string", "description": "Optional Turnitin PDF/JSON/MD flag report (Mode A)."},
                "readability": {"type": "string", "enum": ["high_school", "university", "masters", "phd", "journalist", "general"], "default": "university"},
                "purpose": {"type": "string", "enum": ["academic", "journal_q1", "thesis", "technical_report", "grant", "general"], "default": "academic"},
                "strength": {"type": "string", "enum": ["light", "balanced", "enhanced", "maximum"], "default": "enhanced"},
                "voice_policy": {"type": "string", "enum": ["third_person_strict", "first_person_allowed"], "default": "third_person_strict"},
                "protected_terms": {"type": "array", "items": {"type": "string"}},
                "freeze_terms": {"type": "array", "items": {"type": "string"}},
                "locked_sentences": {"type": "array", "items": {"type": "string"}},
                "mode": {"type": "string", "enum": ["zero_ml", "hybrid"], "default": "zero_ml"},
                "threshold": {"type": "number"},
                "target_score": {"type": "number"},
                "candidates_per_pass": {"type": "integer"},
                "max_passes": {"type": "integer"},
                "session_dir": {"type": "string"},
                "single_sentence_mode": {"type": "boolean", "default": False},
                "sentence_index": {"type": "integer"},
                "sentence_text": {"type": "string"},
            },
        },
    },
    {
        "name": "harness_next_span",
        "description": "v3.0 Event-Driven Harness Step 2: fire on_before_rewrite and return the next pending/retry span directive (frozen text, sentinel map, locked bridges, preset bands, prompts), or {done: true}.",
        "inputSchema": {
            "type": "object",
            "required": ["session_id"],
            "properties": {
                "session_id": {"type": "string"},
                "span_id": {"type": "string"},
                "session_dir": {"type": "string"},
            },
        },
    },
    {
        "name": "harness_submit_candidate",
        "description": "v3.0 Event-Driven Harness Step 3: submit one or more LLM candidate rewrites to the fail-closed D1-D10 + preset target-band gate, returning VERIFIED drafts+diff or RETRY_REQUIRED surgical repair feedback.",
        "inputSchema": {
            "type": "object",
            "required": ["session_id", "span_id"],
            "properties": {
                "session_id": {"type": "string"},
                "span_id": {"type": "string"},
                "candidate": {"type": "string", "description": "Single candidate string."},
                "candidates": {"type": "array", "items": {}, "description": "List of candidate strings or objects."},
                "actor": {"type": "string", "default": "llm"},
                "session_dir": {"type": "string"},
            },
        },
    },
    {
        "name": "harness_record_audit",
        "description": "v3.0 Event-Driven Harness Step 4: record an independent auditor verdict (semantic-critic, voice-editor, or blind-auditor) with strict zero_self_approval enforcement.",
        "inputSchema": {
            "type": "object",
            "required": ["session_id", "role", "verdict"],
            "properties": {
                "session_id": {"type": "string"},
                "role": {"type": "string"},
                "verdict": {"type": "string", "enum": ["PASS", "REJECT"]},
                "notes": {"type": "string", "default": ""},
                "span_id": {"type": "string"},
                "actor": {"type": "string"},
                "session_dir": {"type": "string"},
            },
        },
    },
    {
        "name": "harness_apply_and_certify",
        "description": "v3.0 Event-Driven Harness Step 5: run fail-closed pre-write SHA-256 lock & zero-sentinel guard, reassemble text, optionally write output/receipt atomically, and return certified report.",
        "inputSchema": {
            "type": "object",
            "required": ["session_id"],
            "properties": {
                "session_id": {"type": "string"},
                "out_path": {"type": "string"},
                "receipt_path": {"type": "string"},
                "require_audit": {"type": "boolean", "default": False},
                "session_dir": {"type": "string"},
            },
        },
    },
    {
        "name": "harness_validate_contracts",
        "description": "v3.0 Event-Driven Harness Validator: parse and validate all 5 declarative TOML contracts (harness, presets, invariants, routing, team) and verify bundled wheel parity.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "contracts_dir": {"type": "string"},
                "check_bundled_parity": {"type": "boolean", "default": True},
            },
        },
    },
]


def _dispatch_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name == "local_detect":
        return detect_document(
            text=args.get("text"),
            source_path=args.get("source_path"),
            mode=args.get("mode", "zero_ml"),
            hf_cache=args.get("hf_cache"),
            python_ml=args.get("python_ml"),
            threshold=float(args.get("threshold", 0.42)),
        )

    if name == "local_humanize":
        if args.get("source_path") and args.get("out_path"):
            return humanize_document(
                source_path=args["source_path"],
                out_path=args["out_path"],
                turnitin_path=args.get("turnitin_path"),
                receipt_path=args.get("receipt_path"),
                provider=args.get("provider", "deterministic_offline"),
                model=args.get("model"),
                base_url=args.get("base_url"),
                readability=args.get("readability", "university"),
                purpose=args.get("purpose", "academic"),
                strength=args.get("strength", "enhanced"),
                voice_policy=args.get("voice_policy", "third_person_strict"),
                protected_terms=args.get("protected_terms"),
                mode=args.get("mode", "zero_ml"),
                threshold=float(args.get("threshold", 0.42)),
                target_score=float(args.get("target_score", 35.0)),
                candidates_per_pass=int(args.get("candidates_per_pass", 2)),
                max_passes=int(args.get("max_passes", 2)),
            )
        if args.get("text") is not None:
            return humanize_text(
                args["text"],
                provider=args.get("provider", "deterministic_offline"),
                model=args.get("model"),
                base_url=args.get("base_url"),
                readability=args.get("readability", "university"),
                purpose=args.get("purpose", "academic"),
                strength=args.get("strength", "enhanced"),
                voice_policy=args.get("voice_policy", "third_person_strict"),
                locked_sentences=args.get("locked_sentences"),
                protected_terms=args.get("protected_terms"),
                turnitin_map=args.get("turnitin_map"),
                mode=args.get("mode", "zero_ml"),
                threshold=float(args.get("threshold", 0.42)),
                target_score=float(args.get("target_score", 35.0)),
                candidates_per_pass=int(args.get("candidates_per_pass", 2)),
                max_passes=int(args.get("max_passes", 2)),
                return_drafts=int(args.get("return_drafts", 3)),
            )
        raise ValueError("Provide either 'text' or both 'source_path' and 'out_path'.")

    if name == "local_ingest_turnitin":
        res = ingest_turnitin_report(
            report_path=args["report_path"],
            source_path=args.get("source_path"),
        )
        if args.get("out_path"):
            atomic_write_json(args["out_path"], res)
        return res

    if name == "local_prepare_plan":
        res = create_rewrite_plan(
            source_path=args["source_path"],
            turnitin_path=args.get("turnitin_path"),
            mode=args.get("mode", "zero_ml"),
            threshold=float(args.get("threshold", 0.42)),
            voice_policy=args.get("voice_policy", "third_person_strict"),
            extra_protected_terms=args.get("protected_terms"),
        )
        if args.get("out_path"):
            atomic_write_json(args["out_path"], res)
        return res

    if name == "local_verify_rewrite":
        if args.get("plan_path") and args.get("candidates_path"):
            plan = read_json(args["plan_path"])
            cands = read_json(args["candidates_path"])
            res = verify_plan_candidates(plan, cands, voice_policy=args.get("voice_policy"))
            if args.get("out_path"):
                atomic_write_json(args["out_path"], res)
            return res
        if args.get("original") is not None and args.get("candidates"):
            return rank_candidates(
                original=args["original"],
                candidates=args["candidates"],
                sentinel_map=args.get("sentinel_map"),
                voice_policy=args.get("voice_policy", "third_person_strict"),
                context_before=args.get("context_before", ""),
                context_after=args.get("context_after", ""),
                extra_protected_terms=args.get("protected_terms"),
            )
        if args.get("original") is not None and args.get("candidate") is not None:
            return verify_span_invariants(
                original=args["original"],
                candidate=args["candidate"],
                sentinel_map=args.get("sentinel_map"),
                voice_policy=args.get("voice_policy", "third_person_strict"),
                context_before=args.get("context_before", ""),
                context_after=args.get("context_after", ""),
                extra_protected_terms=args.get("protected_terms"),
            )
        raise ValueError("Provide either (plan_path + candidates_path) or (original + candidate/candidates).")

    if name == "local_apply_patch":
        plan = read_json(args["plan_path"])
        verified = read_json(args["verified_path"])
        return apply_verified_patches(
            source_path=args["source_path"],
            plan=plan,
            verify_report=verified,
            out_path=args["out_path"],
            receipt_path=args.get("receipt_path"),
            allow_partial=bool(args.get("allow_partial", False)),
        )

    if name == "local_batch_audit":
        items = args.get("items", [])[:50]
        mode = args.get("mode", "zero_ml")
        thr = float(args.get("threshold", 0.42))
        results: list[dict[str, Any]] = []
        for idx, it in enumerate(items, start=1):
            iid = str(it.get("id", f"item_{idx}"))
            entry: dict[str, Any] = {"id": iid}
            if it.get("original") is not None and it.get("candidate") is not None:
                entry["invariant_audit"] = verify_span_invariants(
                    original=it["original"],
                    candidate=it["candidate"],
                )
            else:
                det = detect_document(
                    text=it.get("text"),
                    source_path=it.get("source_path"),
                    mode=mode,
                    threshold=thr,
                )
                entry["detect"] = {
                    "score_0_100": det["score_0_100"],
                    "verdict": det["verdict"],
                    "risk_tier": det["risk_tier"],
                    "spin_alerts": det["spin_alerts"],
                    "flagged_paragraph_count": det["flagged_paragraph_count"],
                }
            results.append(entry)
        return {"count": len(results), "results": results}

    if name == "local_grammar_check":
        return check_grammar_and_style(
            args["text"],
            voice_policy=args.get("voice_policy", "third_person_strict"),
            spelling_preference=args.get("spelling_preference", "auto"),
        )

    if name == "local_similarity_check":
        return check_similarity(
            args["text"],
            references=args.get("references"),
            turnitin_map=args.get("turnitin_map"),
            shingle_size=int(args.get("shingle_size", 5)),
        )

    if name == "local_batch_humanize":
        return run_batch(
            args.get("items", []),
            operation=args.get("operation", "humanize"),
            defaults=args.get("defaults"),
            max_workers=int(args.get("max_workers", 4)),
        )

    if name == "local_history_list":
        store = HistoryStore(db_path=args.get("db_path"))
        if args.get("entry_id"):
            entry = store.get_entry(str(args["entry_id"]))
            return {"found": entry is not None, "entry": entry}
        entries = store.list_entries(
            query=str(args.get("query", "")),
            tool=args.get("tool"),
            pinned_only=bool(args.get("pinned_only", False)),
            limit=int(args.get("limit", 50)),
        )
        return {"count": len(entries), "entries": entries}

    if name == "local_rewrite_sentence":
        return rewrite_single_sentence(
            args["full_text"],
            sentence_index=args.get("sentence_index"),
            sentence_text=args.get("sentence_text"),
            provider=args.get("provider", "deterministic_offline"),
            model=args.get("model"),
            base_url=args.get("base_url"),
            readability=args.get("readability", "university"),
            purpose=args.get("purpose", "academic"),
            strength=args.get("strength", "enhanced"),
            voice_policy=args.get("voice_policy", "third_person_strict"),
            protected_terms=args.get("protected_terms"),
            locked_sentences=args.get("locked_sentences"),
            n_alternatives=int(args.get("n_alternatives", 3)),
        )

    if name == "local_grammar_fix":
        return apply_grammar_fixes(
            args["text"],
            issue_ids=args.get("issue_ids"),
            voice_policy=args.get("voice_policy", "third_person_strict"),
            spelling_preference=args.get("spelling_preference", "auto"),
        )

    if name == "local_handoff_prepare":
        return prepare_handoff_packet(
            args["text"],
            readability=args.get("readability", "university"),
            purpose=args.get("purpose", "academic"),
            strength=args.get("strength", "enhanced"),
            voice_policy=args.get("voice_policy", "third_person_strict"),
            protected_terms=args.get("protected_terms"),
            locked_sentences=args.get("locked_sentences"),
            turnitin_map=args.get("turnitin_map"),
            mode=args.get("mode", "zero_ml"),
            threshold=float(args.get("threshold", 0.42)),
        )

    if name == "local_handoff_verify":
        return verify_handoff_output(
            args["packet"],
            args["llm_response_text"],
        )

    if name == "harness_start_session":
        harness = HumanizerHarness(session_dir=args.get("session_dir"))
        if args.get("source_path") is not None:
            src_arg = args["source_path"]
            is_file = True
        elif args.get("text_or_path") is not None:
            src_arg = args["text_or_path"]
            is_file = bool(args.get("is_file", False))
        elif args.get("text") is not None:
            src_arg = args["text"]
            is_file = False
        else:
            raise ValueError("Provide 'text', 'source_path', or 'text_or_path'.")
        p_terms = list(args.get("protected_terms") or []) + list(args.get("freeze_terms") or [])
        return harness.start_session(
            src_arg,
            is_file=is_file,
            turnitin_path=args.get("turnitin_path"),
            readability=args.get("readability", "university"),
            purpose=args.get("purpose", "academic"),
            strength=args.get("strength", "enhanced"),
            voice_policy=args.get("voice_policy", "third_person_strict"),
            protected_terms=p_terms or None,
            locked_sentences=args.get("locked_sentences"),
            mode=args.get("mode", "zero_ml"),
            threshold=float(args["threshold"]) if args.get("threshold") is not None else None,
            target_score=float(args["target_score"]) if args.get("target_score") is not None else None,
            candidates_per_pass=int(args["candidates_per_pass"]) if args.get("candidates_per_pass") is not None else None,
            max_passes=int(args["max_passes"]) if args.get("max_passes") is not None else None,
            session_dir=args.get("session_dir"),
            single_sentence_mode=bool(args.get("single_sentence_mode", False)),
            sentence_index=args.get("sentence_index"),
            sentence_text=args.get("sentence_text"),
        )

    if name == "harness_next_span":
        harness = HumanizerHarness(session_dir=args.get("session_dir"))
        return harness.next_span(
            args["session_id"],
            session_dir=args.get("session_dir"),
            span_id=args.get("span_id"),
        )

    if name == "harness_submit_candidate":
        harness = HumanizerHarness(session_dir=args.get("session_dir"))
        if args.get("candidates") is not None:
            cands = args["candidates"]
        elif args.get("candidate") is not None:
            cands = args["candidate"]
        else:
            raise ValueError("Provide 'candidate' or 'candidates'.")
        return harness.submit_candidate(
            args["session_id"],
            args["span_id"],
            cands,
            session_dir=args.get("session_dir"),
            actor=args.get("actor", "llm"),
        )

    if name == "harness_record_audit":
        harness = HumanizerHarness(session_dir=args.get("session_dir"))
        return harness.record_audit(
            args["session_id"],
            role=args["role"],
            verdict=args["verdict"],
            notes=args.get("notes", ""),
            span_id=args.get("span_id"),
            session_dir=args.get("session_dir"),
            actor=args.get("actor"),
        )

    if name == "harness_apply_and_certify":
        harness = HumanizerHarness(session_dir=args.get("session_dir"))
        return harness.apply_and_certify(
            args["session_id"],
            out_path=args.get("out_path"),
            receipt_path=args.get("receipt_path"),
            require_audit=bool(args.get("require_audit", False)),
            session_dir=args.get("session_dir"),
        )

    if name == "harness_validate_contracts":
        return validate_contracts(
            contracts_dir=args.get("contracts_dir"),
            check_bundled_parity=bool(args.get("check_bundled_parity", True)),
        )

    raise KeyError(f"Unknown tool: {name}")


def handle_jsonrpc_message(msg: dict[str, Any]) -> dict[str, Any] | None:
    """Process one JSON-RPC 2.0 MCP request and return a response dict (or None for notifications)."""
    method = msg.get("method")
    req_id = msg.get("id")
    params = msg.get("params") or {}

    # Notifications have no `id`
    if req_id is None and method in ("notifications/initialized", "notifications/cancelled"):
        return None

    try:
        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {
                        "name": "academic-prose-humanizer",
                        "version": __version__,
                    },
                },
            }
        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOL_DEFINITIONS}}
        if method == "tools/call":
            tname = params.get("name", "")
            targs = params.get("arguments") or {}
            tool_result = _dispatch_tool(tname, targs)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(tool_result, ensure_ascii=False),
                        }
                    ],
                    "structuredContent": tool_result,
                    "isError": False,
                },
            }
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }
    except Exception as exc:
        if method == "tools/call":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": f"Tool error: {type(exc).__name__}: {exc}"}],
                    "isError": True,
                },
            }
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32603, "message": f"{type(exc).__name__}: {exc}"},
        }


def run_stdio_server(in_stream: Any = None, out_stream: Any = None) -> None:
    """Run blocking JSON-RPC 2.0 MCP stdio loop supporting both Content-Length and JSONL framing."""
    inp = in_stream if in_stream is not None else sys.stdin.buffer
    out = out_stream if out_stream is not None else sys.stdout.buffer

    while True:
        first_line = inp.readline()
        if not first_line:
            break
        stripped = first_line.strip()
        if not stripped:
            continue

        framed = False
        if stripped.lower().startswith(b"content-length:"):
            framed = True
            content_length = int(stripped.split(b":", 1)[1].strip())
            # Drain remaining headers up to blank line
            while True:
                hdr = inp.readline()
                if not hdr or hdr in (b"\r\n", b"\n"):
                    break
            body = inp.read(content_length)
        else:
            body = stripped

        try:
            msg = json.loads(body.decode("utf-8"))
        except Exception as exc:
            err_resp = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            _write_frame(out, err_resp, framed)
            continue

        resp = handle_jsonrpc_message(msg)
        if resp is not None:
            _write_frame(out, resp, framed)


def _write_frame(out_stream: Any, payload: dict[str, Any], framed: bool) -> None:
    encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if framed:
        header = f"Content-Length: {len(encoded)}\r\n\r\n".encode("ascii")
        out_stream.write(header + encoded)
    else:
        out_stream.write(encoded + b"\n")
    out_stream.flush()
