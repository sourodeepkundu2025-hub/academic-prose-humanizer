"""Standalone offline Academic Prose Humanizer engine (`prose_humanizer` v3.0).

End-to-end declarative TOML-contract-driven, event-driven LLM Research Harness & offline suite:
- Declarative TOML Contracts (`contracts/{harness,presets,invariants,routing,team}.toml`) + pure stdlib loader
- Event-Driven State Machine (`EventBus` + `HumanizerHarness`) with atomic `state.json` + append-only `events.jsonl`
- Mode A: 4-format Turnitin PDF/JSON/Markdown ingestion + SHA-256 clean locks
- Mode B: Anti-Goodhart calibrated Zero-ML (13f) + optional Hybrid (18f) risk scoring + sentence rankings
- Reversible sentinel freezing for LaTeX, citations, math, numbers, bio/gene symbols, and clinical standards
- 10-layer D1-D10 deterministic invariant & anti-Walter defect gate
- 6-operator Zero-API offline structural decompressor (`offline_decompressor.py`) across Readability x Purpose x Strength
- Closed-loop flagged-phrase eradication (`humanize_text`, `humanize_document`) with multi-draft retention,
  per-sentence rewriting (`rewrite_single_sentence`), and Zero-API Agent-Handoff (`prepare_handoff_packet`, `verify_handoff_output`)
- Offline academic grammar/style linter + sentinel-safe auto-fixer (`apply_grammar_fixes`), k-shingle similarity guard,
  parallel batch runner, SQLite WAL history store, atomic multi-format patching, and 21-tool local stdio MCP server
"""

from __future__ import annotations

__version__ = "3.0.0"

OFFLINE_PROXY_DISCLAIMER = (
    "Local Mode B risk scores (Tier1_ZeroML_AntiGoodhart_13f / Tier3_Hybrid_AntiGoodhart_18f) "
    "are empirically calibrated offline risk indicators trained via Leave-One-Manuscript-Out CV, "
    "NOT official Turnitin AI Writing clearance. Submitting the compiled manuscript to institutional "
    "Turnitin remains the sole definitive check."
)

# Clean public SDK exports (imported after __version__ & OFFLINE_PROXY_DISCLAIMER to avoid cycles)
from prose_humanizer.batch import run_batch  # noqa: E402
from prose_humanizer.contracts_loader import (  # noqa: E402
    load_all_contracts,
    load_contract,
    resolve_preset,
    validate_contracts,
)
from prose_humanizer.detector import detect_document, score_passage  # noqa: E402
from prose_humanizer.grammar_and_similarity import (  # noqa: E402
    apply_grammar_fixes,
    check_grammar_and_style,
    check_similarity,
)
from prose_humanizer.harness import EventBus, HumanizerHarness  # noqa: E402
from prose_humanizer.history import HistoryStore  # noqa: E402
from prose_humanizer.invariants import (  # noqa: E402
    check_invariants,
    rank_candidates,
    verify_span_invariants,
)
from prose_humanizer.locks_and_freeze import (  # noqa: E402
    freeze_protected_tokens,
    is_latex_text,
    restore_protected_tokens,
)
from prose_humanizer.offline_decompressor import (  # noqa: E402
    DecompressionProfile,
    build_decompression_profile,
    decompress_frozen_span,
)
from prose_humanizer.planner_and_patcher import (  # noqa: E402
    apply_verified_patches,
    create_rewrite_plan,
    verify_plan_candidates,
)
from prose_humanizer.providers import (  # noqa: E402
    AnthropicProvider,
    BaseRewriteProvider,
    DeterministicOfflineProvider,
    GeminiProvider,
    OllamaProvider,
    OpenAICompatProvider,
    OpenAIProvider,
    create_provider,
    list_providers,
)
from prose_humanizer.rewriter import (  # noqa: E402
    PURPOSE_PRESETS,
    READABILITY_PRESETS,
    STRENGTH_PRESETS,
    build_span_prompts,
    compute_word_diff,
    humanize_document,
    humanize_text,
    prepare_handoff_packet,
    rewrite_single_sentence,
    verify_handoff_output,
)
from prose_humanizer.turnitin_ingest import ingest_turnitin_report  # noqa: E402

__all__ = [
    "__version__",
    "OFFLINE_PROXY_DISCLAIMER",
    # Detection & Turnitin Mode A
    "detect_document",
    "score_passage",
    "ingest_turnitin_report",
    # Freeze, Locks & D1-D10 Invariants
    "freeze_protected_tokens",
    "restore_protected_tokens",
    "is_latex_text",
    "verify_span_invariants",
    "check_invariants",
    "rank_candidates",
    # Plan / Verify / Patch
    "create_rewrite_plan",
    "verify_plan_candidates",
    "apply_verified_patches",
    # v2.0 + v2.1 Offline Structural Decompressor, Closed-Loop Eradication & Providers
    "DecompressionProfile",
    "build_decompression_profile",
    "decompress_frozen_span",
    "BaseRewriteProvider",
    "DeterministicOfflineProvider",
    "OllamaProvider",
    "OpenAICompatProvider",
    "GeminiProvider",
    "OpenAIProvider",
    "AnthropicProvider",
    "list_providers",
    "create_provider",
    "READABILITY_PRESETS",
    "PURPOSE_PRESETS",
    "STRENGTH_PRESETS",
    "compute_word_diff",
    "build_span_prompts",
    "humanize_text",
    "humanize_document",
    "rewrite_single_sentence",
    "prepare_handoff_packet",
    "verify_handoff_output",
    # v2.0 + v2.1 Grammar, Auto-Fix, Similarity, Batch & History
    "check_grammar_and_style",
    "apply_grammar_fixes",
    "check_similarity",
    "run_batch",
    "HistoryStore",
    # v3.0 Declarative TOML Contracts & Event-Driven LLM Harness
    "load_contract",
    "load_all_contracts",
    "resolve_preset",
    "validate_contracts",
    "EventBus",
    "HumanizerHarness",
]
