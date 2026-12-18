"""Event-Driven TOML-Contract LLM Research Harness (`harness.py`).

Wraps ANY frontier LLM (Antigravity, Claude Code, OpenAI Codex, Cursor, Copilot) or built-in
provider in a deterministic, fail-closed, event-driven state machine governed by:
  - `contracts/harness.toml`    (state machine, ordered lifecycle events, bounded retries, policies)
  - `contracts/presets.toml`    (4-axis Walter-parity + Q1-academic numerical target bands)
  - `contracts/invariants.toml` (D1-D10 zero-corruption gates, SHA-256 LOCKED_WHITE locks)
  - `contracts/team.toml`       (5-role Editorial Team topology & zero self-approval)

Session state is persisted atomically (`state.json`) alongside an append-only `events.jsonl`
audit trail under `<session_dir>/<session_id>/`.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import difflib
import inspect
import json
from pathlib import Path
import re
import tempfile
from typing import Any, Callable
import uuid

from prose_humanizer import OFFLINE_PROXY_DISCLAIMER, __version__
from prose_humanizer import features as _features_mod
from prose_humanizer.contracts_loader import (
    load_all_contracts,
    resolve_preset,
)
from prose_humanizer.detector import detect_document, score_passage
from prose_humanizer.grammar_and_similarity import check_grammar_and_style
from prose_humanizer.invariants import (
    compute_trigram_jaccard,
    find_flu6_double_determiners,
    verify_span_invariants,
)
from prose_humanizer.io_utils import (
    atomic_write_json,
    atomic_write_text,
    canonical_sha256,
    read_json,
    read_text_utf8,
    sha256_bytes,
    sha256_text,
)
from prose_humanizer.locks_and_freeze import (
    SENTINEL_RE,
    build_clean_sentence_locks,
    freeze_protected_tokens,
    is_latex_text,
    parse_document,
    split_sentences,
    strip_latex_to_plain,
    verify_clean_sentence_locks,
)
from prose_humanizer.neural_oracle import score_texts_neural
from prose_humanizer.planner_and_patcher import (
    _extract_canonical_seam_nouns,
    _extract_feature_value,
    _fallback_article_prep_metrics,
    apply_verified_patches,
    compute_document_white_profile,
    create_rewrite_plan,
)
from prose_humanizer.providers import (
    BaseRewriteProvider,
    DeterministicOfflineProvider,
    _clean_llm_candidate,
    create_provider,
)
from prose_humanizer.rewriter import (
    _build_locked_hash_set,
    _is_latex_structural_only,
    _is_standalone_heading_line,
    _match_turnitin_label,
    _merge_protected_terms,
    _sigmoid_safe,
    _split_document_blocks,
    _split_document_blocks_with_parent,
    build_span_prompts,
    compute_word_diff,
)
from prose_humanizer.turnitin_ingest import ingest_turnitin_report

_ORD_LOOKUP = {"firstly": 1, "secondly": 2, "thirdly": 3, "fourthly": 4, "fifthly": 5}


# ---------------------------------------------------------------------------
# EventBus (Typed Lifecycle Events + Append-Only events.jsonl Audit Trail)
# ---------------------------------------------------------------------------

class EventBus:
    """In-process typed event bus with append-only JSONL persistence for harness lifecycle events."""

    def __init__(self, allowed_events: list[str] | tuple[str, ...] | None = None) -> None:
        self._listeners: dict[str, list[Callable[[dict[str, Any]], Any]]] = {}
        self._allowed_events: set[str] | None = set(allowed_events) if allowed_events else None

    def subscribe(self, event_name: str, callback: Callable[[dict[str, Any]], Any]) -> None:
        """Register a listener for a named lifecycle event or `'*'` for all events."""
        if event_name != "*" and self._allowed_events is not None and event_name not in self._allowed_events:
            raise ValueError(f"Unknown harness event '{event_name}'. Allowed: {sorted(self._allowed_events)}")
        bucket = self._listeners.setdefault(event_name, [])
        if callback not in bucket:
            bucket.append(callback)

    def unsubscribe(self, event_name: str, callback: Callable[[dict[str, Any]], Any]) -> None:
        bucket = self._listeners.get(event_name)
        if bucket and callback in bucket:
            bucket.remove(callback)

    def clear(self) -> None:
        self._listeners.clear()

    def emit(
        self,
        event_name: str,
        payload: dict[str, Any],
        *,
        session_id: str | None = None,
        state: str | None = None,
        seq: int | None = None,
        log_path: Path | None = None,
    ) -> dict[str, Any]:
        """Emit a lifecycle event, append it to `events.jsonl` when `log_path` is given, and run listeners."""
        if self._allowed_events is not None and event_name not in self._allowed_events:
            raise ValueError(f"Unknown harness event '{event_name}'. Allowed: {sorted(self._allowed_events)}")

        event_record: dict[str, Any] = {
            "seq": seq,
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "event": event_name,
            "session_id": session_id,
            "state": state,
            "payload": payload,
        }

        if log_path is not None:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            line = json.dumps(event_record, ensure_ascii=False) + "\n"
            with log_path.open("a", encoding="utf-8") as fh:
                fh.write(line)
                fh.flush()

        for cb in list(self._listeners.get(event_name, [])) + list(self._listeners.get("*", [])):
            cb(event_record)

        return event_record


# ---------------------------------------------------------------------------
# V3.1 Interface Compatibility & Structural-Depth / Anti-Compression Gates
# ---------------------------------------------------------------------------

def _score_passage_compat(
    text: str,
    *,
    mode: str = "zero_ml",
    neural_features: dict[str, float] | None = None,
    strip_latex: bool = False,
    normalize_to_250w: bool = True,
    doc_white_profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Invoke `score_passage`, forwarding `doc_white_profile` when supported."""
    params = inspect.signature(score_passage).parameters
    kwargs: dict[str, Any] = {
        "mode": mode,
        "neural_features": neural_features,
        "strip_latex": strip_latex,
        "normalize_to_250w": normalize_to_250w,
    }
    if "doc_white_profile" in params:
        kwargs["doc_white_profile"] = doc_white_profile
    return score_passage(text, **kwargs)


def _detect_document_compat(
    *,
    source_path: str | Path | None = None,
    text: str | None = None,
    mode: str = "zero_ml",
    threshold: float = 0.42,
    doc_white_profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Invoke `detect_document`, forwarding `doc_white_profile` when supported."""
    params = inspect.signature(detect_document).parameters
    kwargs: dict[str, Any] = {
        "mode": mode,
        "threshold": threshold,
    }
    if source_path is not None:
        kwargs["source_path"] = source_path
    if text is not None:
        kwargs["text"] = text
    if "doc_white_profile" in params:
        kwargs["doc_white_profile"] = doc_white_profile
    return detect_document(**kwargs)


def _compute_structural_distance_compat(orig_plain: str, cand_plain: str) -> dict[str, float | int]:
    """Call `features.compute_structural_distance` (with exact pure-stdlib fallback)."""
    fn = getattr(_features_mod, "compute_structural_distance", None)
    if callable(fn):
        return dict(fn(orig_plain, cand_plain))

    orig_toks = re.findall(r"[a-z0-9]+", orig_plain.lower())
    cand_toks = re.findall(r"[a-z0-9]+", cand_plain.lower())
    seq_ratio = round(difflib.SequenceMatcher(None, orig_toks, cand_toks).ratio(), 4)
    j3 = round(float(compute_trigram_jaccard(orig_plain, cand_plain)), 4)

    o_bi = set(zip(orig_toks, orig_toks[1:])) if len(orig_toks) >= 2 else set()
    c_bi = set(zip(cand_toks, cand_toks[1:])) if len(cand_toks) >= 2 else set()
    j2 = round(len(o_bi & c_bi) / max(1, len(o_bi | c_bi)), 4) if (o_bi or c_bi) else 0.0

    stop = getattr(_features_mod, "STOP_WORDS", frozenset())
    o_content = [t for t in orig_toks if len(t) >= 3 and t not in stop]
    c_content = [t for t in cand_toks if len(t) >= 3 and t not in stop]
    c_pos: dict[str, int] = {}
    for idx, tok in enumerate(c_content):
        if tok not in c_pos:
            c_pos[tok] = idx
    shared_positions: list[int] = []
    seen_o: set[str] = set()
    for tok in o_content:
        if tok in c_pos and tok not in seen_o:
            seen_o.add(tok)
            shared_positions.append(c_pos[tok])
    m = len(shared_positions)
    if m < 2:
        concordance = 1.0
    else:
        total_pairs = m * (m - 1) // 2
        concordant = sum(
            1
            for i in range(m)
            for j in range(i + 1, m)
            if shared_positions[i] < shared_positions[j]
        )
        concordance = round(concordant / max(1, total_pairs), 4)

    ow = max(1, len(orig_toks))
    word_delta_pct = round(100.0 * (len(cand_toks) - ow) / ow, 2)
    o_sents = split_sentences(orig_plain, latex_aware=False) or [orig_plain]
    c_sents = split_sentences(cand_plain, latex_aware=False) or [cand_plain]
    o_openers = [re.findall(r"[a-z]+", s.lower())[:2] for s in o_sents]
    c_openers = [re.findall(r"[a-z]+", s.lower())[:2] for s in c_sents]
    paired = min(len(o_openers), len(c_openers))
    changed = sum(1 for i in range(paired) if o_openers[i] != c_openers[i]) + abs(len(c_openers) - len(o_openers))
    opener_changed_ratio = round(changed / max(1, len(c_openers)), 4)

    return {
        "trigram_jaccard": j3,
        "bigram_jaccard": j2,
        "seq_ratio": seq_ratio,
        "content_order_concordance": concordance,
        "word_delta_pct": word_delta_pct,
        "sent_count_delta": len(c_sents) - len(o_sents),
        "opener_changed_ratio": opener_changed_ratio,
    }


def _extract_v31_span_metrics(cand_plain: str, cand_score: dict[str, Any]) -> dict[str, Any]:
    """Extract normalized V3.1 stylometric and anti-compression metrics from a scored candidate."""
    feats = cand_score.get("features") or {}
    sty = feats.get("stylometry") or {}
    t1 = feats.get("tier1_13f") or {}
    fb_art, fb_of, fb_preps, fb_ratio = _fallback_article_prep_metrics(cand_plain)

    articles_per_1k = _extract_feature_value(feats, "articles_per_1k", -1.0)
    if articles_per_1k < 0.0:
        articles_per_1k = fb_art
    of_per_1k = _extract_feature_value(feats, "of_per_1k", -1.0)
    if of_per_1k < 0.0:
        of_per_1k = fb_of
    preps_per_1k = _extract_feature_value(feats, "preps_per_1k", -1.0)
    if preps_per_1k < 0.0:
        preps_per_1k = fb_preps
    prep_to_article_ratio = _extract_feature_value(feats, "prep_to_article_ratio", -1.0)
    if prep_to_article_ratio < 0.0:
        prep_to_article_ratio = fb_ratio

    n_words = int(feats.get("n_words", len(re.findall(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*", cand_plain))))
    n_sents = int(feats.get("n_sents", max(1, len(split_sentences(cand_plain, latex_aware=False) or [cand_plain]))))

    return {
        "n_words": n_words,
        "n_sents": n_sents,
        "math_100w": round(float(t1.get("math_100w", 0.0)), 3),
        "articles_per_1k": round(articles_per_1k, 2),
        "of_per_1k": round(of_per_1k, 2),
        "preps_per_1k": round(preps_per_1k, 2),
        "prep_to_article_ratio": round(prep_to_article_ratio, 3),
        "hyphen_stack_rate": round(_extract_feature_value(feats, "hyphen_stack_rate", float(sty.get("hyphen_stack_rate", 0.0))), 2),
        "func_word_pct": round(float(sty.get("func_word_pct", t1.get("func_word_pct", 0.0))), 2),
        "cv_sl": round(float(sty.get("cv_sl", 0.0)), 4),
        "adj_delta_sl": round(_extract_feature_value(feats, "adj_delta_sl", float(sty.get("adj_delta_sl", 0.0))), 2),
        "op_dom_pct": round(float(t1.get("op_dom_pct", 0.0)), 2),
        "gen_op_pct": round(float(t1.get("gen_op_pct", 0.0)), 2),
        "mtld": round(float(sty.get("mtld", 0.0)), 2),
        "mean_word_len": round(_extract_feature_value(feats, "mean_word_len", float(sty.get("mean_word_len", 0.0))), 3),
        "symmetric_parallelism_100w": round(_extract_feature_value(feats, "symmetric_parallelism_100w", 0.0), 3),
        "tier1_risk_0_100": round(float(cand_score.get("tier1_risk_0_100", float(cand_score.get("p_tier1", cand_score.get("p_risk", 0.0))) * 100.0)), 2),
        "anti_compression_risk_0_100": round(float(cand_score.get("anti_compression_risk_0_100", 0.0)), 2),
        "compression_flags": list(cand_score.get("compression_flags") or []),
    }


def evaluate_v31_structural_and_compression_gate(
    *,
    orig_plain: str,
    cand_plain: str,
    cand_score: dict[str, Any],
    seam_p: float,
    has_seam_context: bool,
    d1_d10_passed: bool,
    spin_alert: bool,
    resolved_preset: dict[str, Any],
    target_score: float,
    bb4_seam_risk_max: float = 0.42,
    trigram_jaccard_override: float | None = None,
) -> dict[str, Any]:
    """Evaluate V3.1 fail-closed acceptance gates (D1-D10, spin, risk, BB-4 seam, structural depth, anti-compression).

    Shared single source of truth for both `HumanizerHarness` and `hooks/post_rewrite_gate.py`.
    """
    struct_dist = _compute_structural_distance_compat(orig_plain, cand_plain)
    trigram_jacc = (
        float(trigram_jaccard_override)
        if trigram_jaccard_override is not None
        else float(struct_dist.get("trigram_jaccard", 0.0))
    )
    seq_ratio = float(struct_dist.get("seq_ratio", 0.0))
    order_concord = float(struct_dist.get("content_order_concordance", 1.0))

    v31 = _extract_v31_span_metrics(cand_plain, cand_score)
    orig_words = len(re.findall(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*", orig_plain))
    cand_words = int(v31["n_words"])
    span_words = max(orig_words, cand_words)
    orig_sents = max(1, len(split_sentences(orig_plain, latex_aware=False) or [orig_plain]))
    cand_sents = int(v31["n_sents"])
    math_100w = float(v31["math_100w"])
    is_prose_35w = (span_words >= 35) and (math_100w <= 4.5)

    after_score = float(cand_score.get("risk_0_100", cand_score.get("score_0_100", 0.0)))
    failures: list[dict[str, Any]] = []
    advisories: list[str] = []

    def _fail(gate: str, rule: str, metric: str, current: Any, threshold: Any, message: str) -> None:
        failures.append({
            "gate": gate,
            "rule": rule,
            "metric": metric,
            "current": current,
            "threshold": threshold,
            "message": message,
        })

    # (1) D1-D10 + FLU-6 Double-Determiner + Paraphrase-Spin
    if not d1_d10_passed:
        _fail(
            "safety",
            "D1_D10_INVARIANT_FAILURE",
            "d1_d10_passed",
            False,
            True,
            "Candidate failed blocking D1-D10 invariant gates.",
        )
    flu6_det_hits = find_flu6_double_determiners(orig_plain, cand_plain)
    if flu6_det_hits:
        _fail(
            "safety",
            "FLU6_DOUBLE_DETERMINER_ARTIFACT",
            "flu6_double_determiners",
            flu6_det_hits,
            [],
            f"FLU-6 consecutive/mismatched double-determiner artifact(s) detected: {flu6_det_hits} — "
            "remove colliding articles/demonstratives ('a the', 'the a', 'an the', 'this the', 'the this').",
        )
    if spin_alert:
        sigs = (cand_score.get("features") or {}).get("paraphrase_spin", {}).get("signals", [])
        _fail(
            "safety",
            "PARAPHRASE_SPIN_ALERT",
            "spin_alert",
            True,
            False,
            f"Paraphrase-Spin alert active (signals={sigs}) — eliminate QuillBot clefts, mixed spelling, and AI buzzwords.",
        )

    # (2) Mode B risk + BB-4 hard seam window gate (seam_p <= 0.42)
    if after_score > target_score:
        _fail(
            "risk",
            "MODE_B_ABOVE_TARGET",
            "after_score_0_100",
            round(after_score, 2),
            round(target_score, 2),
            f"Mode B v3.1 risk {after_score:.1f}/100 exceeds preset target <= {target_score:.1f}/100.",
        )

    seam_limit = float(bb4_seam_risk_max)
    if has_seam_context and seam_p > seam_limit:
        _fail(
            "bb4_seam",
            "BB4_SEAM_WINDOW_EXCEEDED",
            "seam_p_risk",
            round(seam_p, 4),
            round(seam_limit, 4),
            f"BB-4 seam window risk p={seam_p:.3f} exceeds hard cap <= {seam_limit:.2f} — "
            "re-anchor transitions across locked context_before/context_after seams and restore natural articles.",
        )

    # (3) Structural Depth Gate
    jacc_max = float(resolved_preset.get("trigram_jaccard_max", 0.30))
    seq_max = float(resolved_preset.get("seq_ratio_max", 0.56))
    ord_max = float(resolved_preset.get("order_concord_max", 0.70))

    if is_prose_35w:
        if trigram_jacc > jacc_max:
            _fail(
                "structural_depth",
                "STRUCTURAL_DEPTH_TRIGRAM_JACCARD",
                "trigram_jaccard",
                round(trigram_jacc, 4),
                round(jacc_max, 4),
                f"3g-Jaccard={trigram_jacc:.3f} exceeds preset max {jacc_max:.2f} — "
                "re-realize clause topology instead of surface word swaps (OP-9).",
            )
        if seq_ratio > seq_max:
            _fail(
                "structural_depth",
                "STRUCTURAL_DEPTH_SEQ_RATIO",
                "seq_ratio",
                round(seq_ratio, 4),
                round(seq_max, 4),
                f"SeqRatio={seq_ratio:.3f} exceeds preset max {seq_max:.2f} — "
                "break in-place token sequence by inverting clause/discourse structure (OP-9).",
            )
        if span_words >= 40 and (orig_sents >= 2 or cand_sents >= 2):
            if order_concord > ord_max:
                _fail(
                    "structural_depth",
                    "STRUCTURAL_DEPTH_ORDER_CONCORDANCE",
                    "content_order_concordance",
                    round(order_concord, 4),
                    round(ord_max, 4),
                    f"content_order_concordance={order_concord:.3f} exceeds preset max {ord_max:.2f} — "
                    "invert cause/effect, method/finding, or sentence discourse flow (OP-9).",
                )
    else:
        # Short (< 35w) or math-heavy (> 4.5 math/100w) spans: apply non-degenerate shallow-copy guard only
        short_jacc_cap = min(0.95, jacc_max + 0.15)
        short_seq_cap = min(0.88, seq_max + 0.18)
        if trigram_jacc > short_jacc_cap:
            _fail(
                "structural_depth",
                "STRUCTURAL_DEPTH_TRIGRAM_JACCARD_SHORT",
                "trigram_jaccard",
                round(trigram_jacc, 4),
                round(short_jacc_cap, 4),
                f"Short-span 3g-Jaccard={trigram_jacc:.3f} exceeds cap {short_jacc_cap:.2f} — "
                "restructure clause syntax rather than copying verbatim.",
            )
        if seq_ratio > short_seq_cap:
            _fail(
                "structural_depth",
                "STRUCTURAL_DEPTH_SEQ_RATIO_SHORT",
                "seq_ratio",
                round(seq_ratio, 4),
                round(short_seq_cap, 4),
                f"Short-span SeqRatio={seq_ratio:.3f} exceeds cap {short_seq_cap:.2f} — "
                "restructure clause order instead of cosmetic edits.",
            )

    # (4) Anti-Compression & Cadence Gate (prose spans >= 35w, math_100w <= 4.5)
    if is_prose_35w:
        art_min = float(resolved_preset.get("articles_per_1k_min", 40.0))
        prep_art_max = float(resolved_preset.get("prep_art_ratio_max", 3.0))
        func_min_base = float(resolved_preset.get("func_share_min", 25.0))
        func_min_eff = round(func_min_base - (3.0 if cand_words < 50 else 0.0), 2)

        if v31["articles_per_1k"] < art_min:
            _fail(
                "anti_compression",
                "ANTI_COMPRESSION_ARTICLE_STARVATION",
                "articles_per_1k",
                v31["articles_per_1k"],
                art_min,
                f"articles_per_1k={v31['articles_per_1k']:.1f} below preset min {art_min:.1f} (FLU-6) — "
                "restore natural definite/indefinite articles ('the'/'a'/'an') via OP-1b.",
            )
        if v31["prep_to_article_ratio"] > prep_art_max:
            _fail(
                "anti_compression",
                "ANTI_COMPRESSION_PREP_ART_RATIO",
                "prep_to_article_ratio",
                v31["prep_to_article_ratio"],
                prep_art_max,
                f"prep_to_article_ratio={v31['prep_to_article_ratio']:.2f} exceeds preset max {prep_art_max:.2f} (FLU-6) — "
                "replace stacked prepositions with natural articles and finite/analytic of-clauses via OP-1b.",
            )
        if v31["func_word_pct"] < func_min_eff:
            _fail(
                "anti_compression",
                "ANTI_COMPRESSION_FUNC_WORD_SHARE",
                "func_word_pct",
                v31["func_word_pct"],
                func_min_eff,
                f"func_word_pct={v31['func_word_pct']:.1f}% below min {func_min_eff:.1f}% — "
                "unpack dense telegraphic noun stacks with natural articles, auxiliaries, and analytic clauses (OP-1b).",
            )

        if cand_sents >= 3:
            cv_min = float(resolved_preset.get("cv_min", 0.38))
            adj_min = float(resolved_preset.get("adj_delta_sl_min", 9.5))
            op_dom_max = float(resolved_preset.get("op_dom_max", 35.0))

            if v31["cv_sl"] < cv_min:
                _fail(
                    "cadence",
                    "CADENCE_FLAT_CV",
                    "cv_sl",
                    v31["cv_sl"],
                    cv_min,
                    f"Sentence-length CV={v31['cv_sl']:.3f} below preset min {cv_min:.2f} — "
                    "pair crisp 11-16w anchor sentences with 26-38w analytical sentences (OP-9).",
                )
            if v31["adj_delta_sl"] < adj_min:
                _fail(
                    "cadence",
                    "CADENCE_FLAT_ADJ_DELTA",
                    "adj_delta_sl",
                    v31["adj_delta_sl"],
                    adj_min,
                    f"Adjacent sentence-length delta |ΔL|={v31['adj_delta_sl']:.2f}w below preset min {adj_min:.1f}w — "
                    "break uniform sentence pacing with asymmetric splits/merges (OP-9).",
                )
            if v31["op_dom_pct"] > op_dom_max:
                _fail(
                    "opener_diversity",
                    "OPENER_DOMAIN_OVERCONCENTRATION",
                    "op_dom_pct",
                    v31["op_dom_pct"],
                    op_dom_max,
                    f"Domain/acronym opener share op_dom_pct={v31['op_dom_pct']:.1f}% exceeds preset max {op_dom_max:.1f}% — "
                    "stop crushing generic openers to 0%; mix natural 'The ...'/'A ...'/'In the ...' openers (OP-5).",
                )

        # Non-blocking advisories for hyphen stacks, symmetric parallelism, and white-anchored MTLD
        hyphen_max = float(resolved_preset.get("hyphen_stack_max_per_1k", 60.0))
        if v31["hyphen_stack_rate"] > hyphen_max:
            advisories.append(
                f"hyphen_stack_rate={v31['hyphen_stack_rate']:.1f}/1k exceeds advisory cap {hyphen_max:.1f}/1k "
                "(unwind non-protected hyphenated modifiers via OP-1b)."
            )
        if v31["symmetric_parallelism_100w"] > 0.0:
            advisories.append(
                f"symmetric_parallelism_100w={v31['symmetric_parallelism_100w']:.2f} > 0 "
                "(break mirrored clause pairs via OP-4b)."
            )
        mtld_max = float(resolved_preset.get("mtld_max", 230.0))
        if v31["mtld"] > mtld_max + 20.0:
            advisories.append(
                f"MTLD={v31['mtld']:.1f} exceeds anchored cap {mtld_max:.1f} "
                "(consolidate canonical domain nouns rather than synonym cycling)."
            )

    return {
        "passed": len(failures) == 0,
        "is_prose_35w": is_prose_35w,
        "span_words": span_words,
        "seam_p_risk": round(seam_p, 4),
        "seam_limit": round(seam_limit, 4),
        "structural_distance": struct_dist,
        "v31_metrics": v31,
        "failures": failures,
        "advisories": advisories,
    }


# ---------------------------------------------------------------------------
# Preset-Aware Target Band Evaluation & Surgical Retry Feedback
# ---------------------------------------------------------------------------

def _compute_preset_naturalness(
    sty: dict[str, Any],
    trigram_jacc: float,
    word_delta_pct: float,
    resolved_preset: dict[str, Any],
    *,
    v31_metrics: dict[str, Any] | None = None,
    structural_distance: dict[str, Any] | None = None,
) -> float:
    """Return 0.0-1.0 composite proximity to the resolved preset's exact V3.1 numerical target bands."""
    def _band(val: float, lo: float, hi: float, slack: float) -> float:
        if lo <= val <= hi:
            return 1.0
        dist = (lo - val) if val < lo else (val - hi)
        return max(0.0, 1.0 - dist / max(slack, 1e-6))

    scores = [
        _band(float(sty.get("func_word_pct", 28.0)), resolved_preset["func_share_min"], resolved_preset["func_share_max"], 14.0),
        _band(float(sty.get("mtld", 205.0)), resolved_preset["mtld_min"], resolved_preset["mtld_max"], 80.0),
        _band(float(sty.get("cv_sl", 0.40)), resolved_preset["cv_min"], resolved_preset["cv_max"], 0.25),
        _band(float(sty.get("iqr_sl", 14.0)), resolved_preset["iqr_min"], resolved_preset["iqr_max"], 12.0),
        _band(float(sty.get("passive_pct", 22.0)), resolved_preset["passive_min"], resolved_preset["passive_max"], 24.0),
        _band(float(trigram_jacc), resolved_preset["trigram_jaccard_min"], resolved_preset["trigram_jaccard_max"], 0.40),
        _band(float(word_delta_pct), resolved_preset["word_delta_min"], resolved_preset["word_delta_max"], 25.0),
    ]
    if v31_metrics is not None:
        scores.append(_band(float(v31_metrics.get("articles_per_1k", 45.0)), float(resolved_preset.get("articles_per_1k_min", 40.0)), 85.0, 25.0))
        scores.append(_band(float(v31_metrics.get("prep_to_article_ratio", 2.5)), 0.5, float(resolved_preset.get("prep_art_ratio_max", 3.0)), 2.5))
        scores.append(_band(float(v31_metrics.get("op_dom_pct", 22.0)), 0.0, float(resolved_preset.get("op_dom_max", 35.0)), 25.0))
        if int(v31_metrics.get("n_sents", 1)) >= 3:
            scores.append(_band(float(v31_metrics.get("adj_delta_sl", 12.0)), float(resolved_preset.get("adj_delta_sl_min", 9.5)), 26.0, 8.0))
    if structural_distance is not None:
        scores.append(_band(float(structural_distance.get("seq_ratio", 0.50)), 0.15, float(resolved_preset.get("seq_ratio_max", 0.56)), 0.35))
    return round(sum(scores) / len(scores), 4)


def _build_harness_prompts(
    pkt: dict[str, Any],
    resolved_preset: dict[str, Any],
    prior_feedback: list[str] | None = None,
) -> tuple[str, str]:
    """Build preset-enforced `(system_prompt, user_prompt)` encoding contracts/presets.toml bands & operators."""
    sys_p, usr_p = build_span_prompts(
        pkt,
        readability=resolved_preset["readability"],
        purpose=resolved_preset["purpose"],
        strength=resolved_preset["strength"],
        voice_policy=resolved_preset["voice_policy"],
        prior_feedback=prior_feedback or None,
    )
    ops_str = ", ".join(resolved_preset["allowed_operators"])
    bb5_note = (
        "\n- BB-5 LOCKED_WHITE NEIGHBOR BLEED RISK: This span borders >=2 locked WHITE sentences inside a 250w window; "
        "apply deep structural re-anchoring (OP-9) and article decompression (OP-1b) to prevent neighbor bleed."
        if pkt.get("adjacent_locked_white_bleed_risk")
        else ""
    )
    contract_block = (
        "\n\nCONTRACT PRESET TARGET BANDS (ENFORCED DETERMINISTICALLY — V3.1 FAIL-CLOSED):\n"
        f"- Allowed Operators: [{ops_str}]\n"
        f"- func_share: {resolved_preset['func_share_min']}-{resolved_preset['func_share_max']}%\n"
        f"- Articles (the/a/an): >= {resolved_preset.get('articles_per_1k_min', 40.0)}/1k | "
        f"prep/article ratio <= {resolved_preset.get('prep_art_ratio_max', 3.0)} | "
        f"hyphen stacks <= {resolved_preset.get('hyphen_stack_max_per_1k', 60.0)}/1k (FLU-6 / OP-1b)\n"
        f"- MTLD ({resolved_preset.get('mtld_mode', 'adaptive_white_anchor')}): {resolved_preset['mtld_min']}-{resolved_preset['mtld_max']}\n"
        f"- Sentence-length CV: {resolved_preset['cv_min']}-{resolved_preset['cv_max']} | "
        f"IQR: {resolved_preset['iqr_min']}-{resolved_preset['iqr_max']}w | "
        f"adj |ΔL| >= {resolved_preset.get('adj_delta_sl_min', 9.5)}w | "
        f"mean: {resolved_preset['mean_sl_min']}-{resolved_preset['mean_sl_max']}w | "
        f"max <= {resolved_preset['max_sentence_words']}w\n"
        f"- Openers: op_dom_pct <= {resolved_preset.get('op_dom_max', 35.0)}% | "
        f"gen_op_pct >= {resolved_preset.get('gen_op_min', 2.0)}% (NEVER crush generic openers to 0%!)\n"
        f"- Academic passive voice: {resolved_preset['passive_min']}-{resolved_preset['passive_max']}%\n"
        f"- Structural depth: 3g-Jaccard {resolved_preset['trigram_jaccard_min']}-{resolved_preset['trigram_jaccard_max']} | "
        f"SeqRatio <= {resolved_preset.get('seq_ratio_max', 0.56)} | "
        f"order_concord <= {resolved_preset.get('order_concord_max', 0.70)} (OP-9)\n"
        f"- Word budget delta: {resolved_preset['word_delta_min']}% to +{resolved_preset['word_delta_max']}% "
        f"(hard cap +{resolved_preset['word_delta_hard_cap']}%)\n"
        f"- Target Mode B v3.1 risk: <= {resolved_preset['target_mode_b_score']}/100 | BB-4 seam_p <= 0.42 | 0 Purple-Spin alerts"
        + bb5_note
    )
    return sys_p + contract_block, usr_p


def _evaluate_harness_candidate(
    pkt: dict[str, Any],
    candidate_raw: str,
    resolved_preset: dict[str, Any],
    *,
    document_enum_ledger: dict[str, Any] | None = None,
    mode: str = "zero_ml",
    neural_features: dict[str, float] | None = None,
    candidate_id: str = "cand_1",
    doc_white_profile: dict[str, Any] | None = None,
    target_score: float | None = None,
    bb4_seam_risk_max: float = 0.42,
) -> dict[str, Any]:
    """Evaluate one candidate against D1-D10, V3.1 structural-depth & anti-compression gates, BB-4 seam, Mode B, Spin, and Grammar."""
    raw_span = pkt["original_raw"]
    sentinel_map = pkt.get("sentinel_map") or {}
    ctx_before = pkt.get("context_before_locked_readonly", "")
    ctx_after = pkt.get("context_after_locked_readonly", "")
    extra_terms = pkt.get("protected_terms") or None
    voice_policy = resolved_preset["voice_policy"]
    cleaned_cand = _clean_llm_candidate(candidate_raw)

    ver = verify_span_invariants(
        original=raw_span,
        candidate=cleaned_cand,
        sentinel_map=sentinel_map,
        voice_policy=voice_policy,
        max_sentence_words=int(resolved_preset["max_sentence_words"]),
        max_word_expansion_pct=float(resolved_preset["word_delta_hard_cap"]),
        document_enum_ledger=document_enum_ledger,
        include_mode_b_delta=True,
        context_before=ctx_before,
        context_after=ctx_after,
        extra_protected_terms=extra_terms,
    )
    restored = ver["restored_candidate"]
    is_tex = is_latex_text(raw_span)
    orig_plain = str(pkt.get("original_plain") or (strip_latex_to_plain(raw_span) if is_tex else raw_span))
    restored_plain = strip_latex_to_plain(restored) if is_tex else restored

    direct_sc = _score_passage_compat(
        restored_plain,
        mode=mode,
        neural_features=neural_features,
        strip_latex=False,
        doc_white_profile=doc_white_profile,
    )
    mb = ver["mode_b_delta"] or {}
    has_seam_context = bool(str(ctx_before).strip() or str(ctx_after).strip())
    if has_seam_context:
        seam_text = " ".join(p.strip() for p in (ctx_before, restored_plain, ctx_after) if p and str(p).strip())
        seam_sc = _score_passage_compat(
            seam_text,
            mode=mode,
            strip_latex=False,
            doc_white_profile=doc_white_profile,
        )
        seam_p = float(seam_sc["p_risk"])
        seam_spin = bool(seam_sc["features"]["paraphrase_spin"]["alert"])
    else:
        seam_p = float(direct_sc["p_risk"])
        seam_spin = False

    after_score = float(direct_sc.get("risk_0_100", direct_sc["score_0_100"]))
    after_spin = bool(direct_sc["features"]["paraphrase_spin"]["alert"]) or bool(mb.get("candidate_spin_alert")) or seam_spin
    sty = direct_sc["features"].get("stylometry", {})
    eff_target_score = float(target_score) if target_score is not None else float(resolved_preset["target_mode_b_score"])

    v31_gate = evaluate_v31_structural_and_compression_gate(
        orig_plain=orig_plain,
        cand_plain=restored_plain,
        cand_score=direct_sc,
        seam_p=seam_p,
        has_seam_context=has_seam_context,
        d1_d10_passed=bool(ver["passed"]),
        spin_alert=after_spin,
        resolved_preset=resolved_preset,
        target_score=eff_target_score,
        bb4_seam_risk_max=bb4_seam_risk_max,
        trigram_jaccard_override=float(ver["trigram_jaccard_vs_original"]),
    )

    naturalness = _compute_preset_naturalness(
        sty,
        ver["trigram_jaccard_vs_original"],
        ver["word_delta_pct"],
        resolved_preset,
        v31_metrics=v31_gate["v31_metrics"],
        structural_distance=v31_gate["structural_distance"],
    )
    gram_rep = check_grammar_and_style(restored, voice_policy=voice_policy)
    grammar_score = float(gram_rep.get("score_0_100", 100.0))

    neural_pen = 0.0
    if mode == "hybrid" and neural_features and "fakespot_logit" in neural_features:
        neural_pen = -0.14 * _sigmoid_safe(float(neural_features["fakespot_logit"]))

    rank_score = (
        -0.55 * float(direct_sc["p_risk"])
        - 0.25 * seam_p
        + 0.32 * naturalness
        + 0.12 * (grammar_score / 100.0)
        - (0.50 if after_spin else 0.0)
        - (0.15 * len(v31_gate["failures"]))
        - 0.03 * int(ver["warning_count"])
        + neural_pen
    )

    return {
        "candidate_id": candidate_id,
        "passed": bool(ver["passed"]),
        "v31_gate_passed": bool(v31_gate["passed"]),
        "v31_gate_failures": list(v31_gate["failures"]),
        "v31_gate_advisories": list(v31_gate["advisories"]),
        "structural_distance": dict(v31_gate["structural_distance"]),
        "v31_metrics": dict(v31_gate["v31_metrics"]),
        "seam_p_risk": round(seam_p, 4),
        "frozen_candidate": cleaned_cand,
        "restored_candidate": restored,
        "restored_plain": restored_plain,
        "after_score_0_100": round(after_score, 2),
        "after_p_risk": float(direct_sc["p_risk"]),
        "after_verdict": direct_sc["verdict"],
        "after_spin_alert": after_spin,
        "after_stylometry": sty,
        "after_passage_score": direct_sc,
        "naturalness_score": naturalness,
        "grammar_score_0_100": round(grammar_score, 2),
        "rank_score": round(rank_score, 4),
        "critical_count": int(ver["critical_count"]),
        "high_count": int(ver["high_count"]),
        "warning_count": int(ver["warning_count"]),
        "defect_codes_triggered": list(ver["defect_codes_triggered"]),
        "violations": list(ver["violations"]),
        "trigram_jaccard_vs_original": float(ver["trigram_jaccard_vs_original"]),
        "word_delta_pct": float(ver["word_delta_pct"]),
        "mode_b_delta": mb,
    }


def _compile_harness_feedback(
    best_eval: dict[str, Any] | None,
    rejected_evals: list[dict[str, Any]],
    resolved_preset: dict[str, Any],
    target_score: float,
) -> list[str]:
    """Produce surgical D1-D10 + V3.1 structural-depth, anti-compression, and BB-4 seam repair feedback."""
    reasons: list[str] = []

    if best_eval is None:
        seen: set[str] = set()
        for rej in rejected_evals:
            for v in rej.get("violations", []):
                if v["severity"] in ("critical", "high"):
                    msg = f"{v['code']} ({v['rule']}): {v['message']}"
                    if msg not in seen:
                        seen.add(msg)
                        reasons.append(msg)
                if len(reasons) >= 10:
                    break
            if len(reasons) >= 10:
                break
        if not reasons:
            reasons.append("Candidate violated D1-D10 invariants; preserve every sentinel, number, and claim verbatim.")
        return reasons

    # Emit EVERY failed V3.1 gate metric directly with exact current vs threshold diagnostics
    for f in best_eval.get("v31_gate_failures") or []:
        reasons.append(f"[{f['gate'].upper()}:{f['rule']}] {f['message']}")
    for adv in best_eval.get("v31_gate_advisories") or []:
        reasons.append(f"[ADVISORY] {adv}")

    sc = best_eval["after_passage_score"]
    ais = sc["features"].get("aisigns_and_kobak", {})
    t1 = sc["features"].get("tier1_13f", {})
    if ais.get("kobak_hits"):
        reasons.append(f"Eliminate remaining Kobak excess buzzwords: {ais['kobak_hits'][:6]}.")
    if float(t1.get("gen_op_pct", 0.0)) > 22.0:
        reasons.append(
            f"Generic sentence openers remain high at {t1['gen_op_pct']:.1f}% — balance with clause/domain openers (target 5%-15%, never 0%)."
        )
    if not reasons:
        reasons.append(
            f"Residual Mode B v3.1 risk {best_eval['after_score_0_100']:.1f}/100 exceeds target {target_score:.1f} — "
            "apply OP-1b article decompression and OP-9 discourse re-anchoring while preserving every sentinel."
        )
    return reasons


def _normalize_submitted_candidates(candidates: str | list[Any]) -> list[tuple[str, str]]:
    """Accept a single string, list of strings, or list of dicts with `text`/`frozen_rewrite`."""
    if isinstance(candidates, str):
        return [("cand_1", candidates)]
    out: list[tuple[str, str]] = []
    for idx, item in enumerate(candidates or [], start=1):
        if isinstance(item, str):
            out.append((f"cand_{idx}", item))
        elif isinstance(item, dict):
            cid = str(item.get("candidate_id") or item.get("id") or f"cand_{idx}")
            txt = item.get("frozen_rewrite") if item.get("frozen_rewrite") is not None else item.get("text")
            if txt is not None:
                out.append((cid, str(txt)))
    return out


# ---------------------------------------------------------------------------
# HumanizerHarness (Event-Driven Persistent State Machine)
# ---------------------------------------------------------------------------

class HumanizerHarness:
    """Controlled, declarative TOML-contract-driven, event-driven LLM Humanization Harness."""

    def __init__(
        self,
        session_dir: str | Path | None = None,
        *,
        event_bus: EventBus | None = None,
        contracts_dir: str | Path | None = None,
    ) -> None:
        self.contracts_dir = Path(contracts_dir) if contracts_dir is not None else None
        self.contracts = load_all_contracts(contracts_dir=self.contracts_dir)
        harness_cfg = self.contracts["harness"]
        default_root = str((harness_cfg.get("execution") or {}).get("session_dir_default", ".prose_harness"))
        self.default_session_dir = Path(session_dir) if session_dir is not None else Path(default_root)
        events_cfg = harness_cfg.get("events") or {}
        lifecycle = list(events_cfg.get("ordered_lifecycle") or [])
        optional_events = list(events_cfg.get("optional_events") or [])
        self.event_bus = event_bus if event_bus is not None else EventBus(allowed_events=lifecycle + optional_events)
        self._state_filename = str((harness_cfg.get("execution") or {}).get("state_filename", "state.json"))
        self._events_filename = str((harness_cfg.get("execution") or {}).get("events_filename", "events.jsonl"))

    # --- Session Storage Helpers ---

    def _resolve_session_path(
        self,
        session_id: str,
        session_dir: str | Path | None = None,
        *,
        create: bool = False,
    ) -> Path:
        base = Path(session_dir) if session_dir is not None else self.default_session_dir
        if base.name == session_id:
            sess_path = base
        elif (base / self._state_filename).is_file():
            # Caller passed the exact session directory directly
            try:
                existing = read_json(base / self._state_filename)
                if isinstance(existing, dict) and existing.get("session_id") == session_id:
                    sess_path = base
                else:
                    sess_path = base / session_id
            except Exception:
                sess_path = base / session_id
        else:
            sess_path = base / session_id
        if create:
            sess_path.mkdir(parents=True, exist_ok=True)
        return sess_path

    def _load_state(self, session_id: str, session_dir: str | Path | None = None) -> tuple[dict[str, Any], Path]:
        sess_path = self._resolve_session_path(session_id, session_dir, create=False)
        state_file = sess_path / self._state_filename
        if not state_file.is_file():
            raise FileNotFoundError(f"Harness session '{session_id}' not found at {state_file}.")
        state = read_json(state_file)
        if not isinstance(state, dict) or state.get("session_id") != session_id:
            raise ValueError(f"Corrupt or mismatched session state at {state_file}.")
        return state, sess_path

    def _save_state(self, state: dict[str, Any], sess_path: Path) -> Path:
        state["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
        return atomic_write_json(sess_path / self._state_filename, state)

    def _fire_event(
        self,
        state: dict[str, Any],
        sess_path: Path,
        event_name: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        next_seq = int(state.get("event_seq", 0)) + 1
        state["event_seq"] = next_seq
        log_path = sess_path / self._events_filename
        return self.event_bus.emit(
            event_name,
            payload,
            session_id=state["session_id"],
            state=state["state"],
            seq=next_seq,
            log_path=log_path,
        )

    def _fire_optional_event(
        self,
        state: dict[str, Any],
        sess_path: Path,
        event_name: str,
        payload: dict[str, Any],
    ) -> dict[str, Any] | None:
        allowed = getattr(self.event_bus, "_allowed_events", None)
        if allowed is not None and event_name not in allowed:
            return None
        return self._fire_event(state, sess_path, event_name, payload)

    def _build_span_directive(
        self,
        state: dict[str, Any],
        sp: dict[str, Any],
        *,
        attempt_number: int,
    ) -> dict[str, Any]:
        pkt = sp["packet"]
        resolved_preset = state["resolved_preset"]
        prior_feedback = list(sp.get("prior_feedback") or [])
        sys_p, usr_p = _build_harness_prompts(pkt, resolved_preset, prior_feedback=prior_feedback)
        return {
            "span_id": sp["span_id"],
            "unit_id": sp["unit_id"],
            "section": pkt.get("section", "Body"),
            "priority_reason": pkt.get("priority_reason", "FLAGGED"),
            "attempt": attempt_number,
            "max_passes": int(state["max_passes"]),
            "candidates_per_pass": int(state["candidates_per_pass"]),
            "frozen_text": pkt["frozen_text"],
            "sentinel_map": dict(pkt["sentinel_map"]),
            "context_before_locked_readonly": pkt.get("context_before_locked_readonly", ""),
            "context_after_locked_readonly": pkt.get("context_after_locked_readonly", ""),
            "canonical_seam_nouns": list(pkt.get("canonical_seam_nouns") or []),
            "protected_terms": list(pkt.get("protected_terms") or []),
            "resolved_preset": resolved_preset,
            "allowed_operators": list(resolved_preset["allowed_operators"]),
            "before_score_0_100": sp["before_score_0_100"],
            "prescriptions": list(pkt.get("prescriptions") or []),
            "prior_feedback": prior_feedback,
            "system_prompt": sys_p,
            "user_prompt": usr_p,
        }

    # --- 1. start_session ---

    def start_session(
        self,
        text_or_path: str | Path,
        *,
        is_file: bool = False,
        turnitin_path: str | Path | None = None,
        readability: str = "university",
        purpose: str = "academic",
        strength: str = "enhanced",
        voice_policy: str = "third_person_strict",
        protected_terms: list[str] | None = None,
        locked_sentences: list[str] | None = None,
        mode: str = "zero_ml",
        threshold: float | None = None,
        target_score: float | None = None,
        candidates_per_pass: int | None = None,
        max_passes: int | None = None,
        session_dir: str | Path | None = None,
        single_sentence_mode: bool = False,
        sentence_index: int | None = None,
        sentence_text: str | None = None,
    ) -> dict[str, Any]:
        """Run `on_intake` + `on_lock_and_freeze`, resolve presets.toml bands, lock clean sentences, and persist session."""
        harness_cfg = self.contracts["harness"]
        team_cfg = self.contracts["team"]
        exe_cfg = harness_cfg.get("execution") or {}

        resolved_preset = resolve_preset(
            readability=readability,
            purpose=purpose,
            strength=strength,
            voice_policy=voice_policy,
            contracts_dir=self.contracts_dir,
        )
        eff_threshold = float(threshold) if threshold is not None else float(exe_cfg.get("default_threshold", 0.42))
        eff_target_score = (
            float(target_score) if target_score is not None else float(resolved_preset["target_mode_b_score"])
        )
        eff_max_passes = (
            max(1, int(max_passes))
            if max_passes is not None
            else int(resolved_preset.get("max_passes", exe_cfg.get("max_passes", 3)))
        )
        eff_cands_per_pass = (
            max(1, int(candidates_per_pass))
            if candidates_per_pass is not None
            else int(resolved_preset.get("candidates_per_pass", exe_cfg.get("candidates_per_pass", 2)))
        )
        resolved_preset = dict(resolved_preset)
        resolved_preset["target_mode_b_score"] = round(eff_target_score, 2)
        resolved_preset["max_passes"] = eff_max_passes
        resolved_preset["candidates_per_pass"] = eff_cands_per_pass

        merged_protected = _merge_protected_terms(protected_terms)
        session_id = f"sess_{uuid.uuid4().hex[:12]}"
        sess_path = self._resolve_session_path(session_id, session_dir, create=True)
        events_log = sess_path / self._events_filename

        state: dict[str, Any] = {
            "schema_version": "prose_humanizer_harness_session_v3",
            "engine_version": __version__,
            "session_id": session_id,
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            "updated_at_utc": datetime.now(timezone.utc).isoformat(),
            "state": "INIT",
            "event_seq": 0,
            "is_file": bool(is_file),
            "source_path": str(text_or_path) if is_file else None,
            "turnitin_path": str(turnitin_path) if turnitin_path and not isinstance(turnitin_path, dict) else None,
            "mode": mode,
            "threshold": eff_threshold,
            "target_score": eff_target_score,
            "max_passes": eff_max_passes,
            "candidates_per_pass": eff_cands_per_pass,
            "single_sentence_mode": bool(single_sentence_mode),
            "protected_terms": merged_protected,
            "resolved_preset": resolved_preset,
            "audits": [],
            "used_discourse_ordinals": {},
        }

        # State INIT -> INTAKE
        state["state"] = "INTAKE"
        if is_file:
            src = Path(text_or_path)
            if not src.is_file():
                raise FileNotFoundError(f"Source file not found: {src}")
            plan_thr = 0.0 if (resolved_preset["strength"] == "maximum" and turnitin_path is None) else eff_threshold
            before_detect = detect_document(source_path=src, mode=mode, threshold=eff_threshold)
            self._fire_event(
                state,
                sess_path,
                "on_intake",
                {
                    "source_kind": "file",
                    "source_path": str(src),
                    "document_format": before_detect.get("document_format"),
                    "planning_mode": "mode_a_turnitin" if turnitin_path is not None else "mode_b_offline",
                    "preset": {
                        "readability": resolved_preset["readability"],
                        "purpose": resolved_preset["purpose"],
                        "strength": resolved_preset["strength"],
                        "voice_policy": resolved_preset["voice_policy"],
                    },
                    "before_score_0_100": before_detect.get("score_0_100"),
                },
            )
            plan = create_rewrite_plan(
                source_path=src,
                turnitin_path=turnitin_path,
                mode=mode,
                threshold=plan_thr,
                voice_policy=resolved_preset["voice_policy"],
                extra_protected_terms=merged_protected or None,
            )
            if plan.get("status") != "OK":
                state["state"] = "INTAKE"
                self._save_state(state, sess_path)
                return {
                    "ok": False,
                    "session_id": session_id,
                    "session_dir": str(sess_path),
                    "state": state["state"],
                    "error_code": plan.get("error_code", "PLAN_FAILED"),
                    "message": plan.get("message", "Failed to build rewrite plan."),
                    "offline_proxy_disclaimer": OFFLINE_PROXY_DISCLAIMER,
                }
            # Honor optional explicit locked_sentences in file mode by filtering packets
            explicit_lock_hashes = _build_locked_hash_set(locked_sentences)
            packets = list(plan.get("packets", []))
            locks = list(plan.get("locks", []))
            if explicit_lock_hashes:
                filtered_pkts: list[dict[str, Any]] = []
                for pkt in packets:
                    if (
                        canonical_sha256(pkt["original_plain"]) in explicit_lock_hashes
                        or canonical_sha256(pkt["original_raw"]) in explicit_lock_hashes
                    ):
                        locks.append({
                            "sentence_id": (pkt.get("sentence_ids") or [pkt["span_id"]])[0],
                            "unit_id": pkt.get("unit_id"),
                            "section": pkt.get("section"),
                            "line_start": pkt.get("line_start"),
                            "para_index": pkt.get("para_index"),
                            "raw_sha256": sha256_text(pkt["original_raw"]),
                            "canonical_sha256": canonical_sha256(pkt["original_plain"]),
                            "preview": pkt["original_plain"][:120],
                        })
                    else:
                        filtered_pkts.append(pkt)
                packets = filtered_pkts
                plan["packets"] = packets
                plan["locks"] = locks

            planning_mode = plan.get("planning_mode", "mode_b_offline")
            doc_format = plan.get("source_format", "text")
            orig_text_for_diff = (
                "\n\n".join(u["raw_text"] for u in parse_document(src)["units"])
                if doc_format == "docx"
                else read_text_utf8(src)
            )
            state["plan"] = plan
            state["document_format"] = doc_format
            state["original_text"] = orig_text_for_diff
            state["is_tex"] = doc_format == "latex"
            state["locks"] = locks
            state["blocks"] = None
            state["planning_mode"] = planning_mode
            doc_white_profile = plan.get("document_white_profile")
        else:
            raw = str(text_or_path or "")
            if not raw.strip():
                raise ValueError("Input text cannot be empty for harness session.")
            is_tex = is_latex_text(raw)
            before_detect = detect_document(text=raw, mode=mode, threshold=eff_threshold)
            turnitin_map: dict[str, Any] | None = None
            if isinstance(turnitin_path, dict):
                turnitin_map = turnitin_path
            elif turnitin_path is not None:
                turnitin_map = ingest_turnitin_report(turnitin_path)

            planning_mode = "mode_a_turnitin" if turnitin_map is not None else "mode_b_offline"
            self._fire_event(
                state,
                sess_path,
                "on_intake",
                {
                    "source_kind": "text",
                    "document_format": "latex" if is_tex else "text",
                    "planning_mode": planning_mode,
                    "single_sentence_mode": bool(single_sentence_mode),
                    "preset": {
                        "readability": resolved_preset["readability"],
                        "purpose": resolved_preset["purpose"],
                        "strength": resolved_preset["strength"],
                        "voice_policy": resolved_preset["voice_policy"],
                    },
                    "before_score_0_100": before_detect.get("score_0_100"),
                },
            )

            # Build sentence records, SHA-256 locks, and editable span packets
            para_score_map = {p["unit_id"]: p for p in before_detect.get("paragraph_scores", [])}
            explicit_lock_hashes = _build_locked_hash_set(locked_sentences)

            t_sents: list[dict[str, Any]] = []
            t_hash_map: dict[str, dict[str, Any]] = {}
            if isinstance(turnitin_map, dict):
                t_sents = (
                    (turnitin_map.get("source_alignment") or {}).get("sentences")
                    or turnitin_map.get("sentences")
                    or []
                )
                for ts in t_sents:
                    pt = str(ts.get("plain_text") or ts.get("raw_text") or "")
                    if pt.strip():
                        t_hash_map[canonical_sha256(pt)] = ts

            raw_chunks = _split_document_blocks_with_parent(raw, is_tex=is_tex)
            para_blocks: list[dict[str, Any]] = []
            all_sent_records: list[dict[str, Any]] = []
            para_idx = 0
            sid_counter = 0

            for chunk, parent_uid in raw_chunks:
                if not chunk.strip():
                    para_blocks.append({"is_sep": True, "text": chunk})
                    continue
                para_idx += 1
                uid = f"U{para_idx:03d}"
                m_ws = re.match(r"^(\s*)([\s\S]*?)(\s*)$", chunk)
                lead_ws, body, trail_ws = m_ws.groups() if m_ws else ("", chunk, "")
                is_heading = (not is_tex) and _is_standalone_heading_line(body)
                is_latex_struct = is_tex and _is_latex_structural_only(body)
                is_struct_block = is_heading or is_latex_struct
                sents_raw = [body] if is_struct_block else (split_sentences(body, latex_aware=is_tex) or [body])
                ps = para_score_map.get(parent_uid or uid)
                p_risk = float(ps["p_risk"]) if ps else 0.0
                p_spin = bool(ps["spin_alert"]) if ps else False

                blk_sents: list[dict[str, Any]] = []
                for idx_in_u, raw_s in enumerate(sents_raw):
                    sid_counter += 1
                    plain_s = strip_latex_to_plain(raw_s) if is_tex else re.sub(r"\s+", " ", raw_s).strip()
                    canon_h = canonical_sha256(plain_s)
                    raw_h = sha256_text(raw_s)
                    is_sent_struct = is_struct_block or (is_tex and _is_latex_structural_only(raw_s))
                    is_exp_lock = (
                        is_sent_struct
                        or canon_h in explicit_lock_hashes
                        or canonical_sha256(raw_s) in explicit_lock_hashes
                    )

                    if is_exp_lock:
                        label, lock_status = "WHITE", "LOCKED_CLEAN"
                    elif t_sents:
                        matched = _match_turnitin_label(plain_s, t_sents, t_hash_map)
                        if matched is not None:
                            m_lbl = str(matched.get("label", "WHITE")).upper()
                            m_st = str(matched.get("lock_status", ""))
                            if m_st.startswith("LOCKED_") or m_lbl == "WHITE":
                                label, lock_status = "WHITE", "LOCKED_CLEAN"
                            elif m_lbl == "PURPLE" or m_st == "EDITABLE_AI_PARAPHRASED":
                                label, lock_status = "PURPLE", "EDITABLE_AI_PARAPHRASED"
                            elif m_lbl == "SIMILARITY" or m_st == "EDITABLE_SIMILARITY":
                                label, lock_status = "SIMILARITY", "EDITABLE_SIMILARITY"
                            else:
                                label, lock_status = "CYAN", "EDITABLE_AI_GENERATED"
                        else:
                            if p_spin:
                                label, lock_status = "PURPLE", "EDITABLE_AI_PARAPHRASED"
                            elif p_risk >= eff_threshold:
                                label, lock_status = "MODE_B_RISK", "EDITABLE_MODE_B"
                            else:
                                label, lock_status = "WHITE", "LOCKED_CLEAN"
                    elif resolved_preset["strength"] == "maximum" or p_spin or p_risk >= eff_threshold:
                        label, lock_status = (
                            ("PURPLE", "EDITABLE_AI_PARAPHRASED") if p_spin else ("MODE_B_RISK", "EDITABLE_MODE_B")
                        )
                    else:
                        label, lock_status = "WHITE", "LOCKED_CLEAN"

                    rec = {
                        "sentence_id": f"S{sid_counter:04d}",
                        "global_index": sid_counter - 1,
                        "unit_id": uid,
                        "section": "Body",
                        "sentence_index_in_unit": idx_in_u,
                        "raw_text": raw_s,
                        "plain_text": plain_s,
                        "raw_sha256": raw_h,
                        "canonical_sha256": canon_h,
                        "label": label,
                        "lock_status": lock_status,
                        "explicit_user_lock": is_exp_lock,
                    }
                    blk_sents.append(rec)
                    all_sent_records.append(rec)
                para_blocks.append({
                    "is_sep": False,
                    "unit_id": uid,
                    "lead_ws": lead_ws,
                    "trail_ws": trail_ws,
                    "body": body,
                    "sentences": blk_sents,
                })

            # Handle targeted single_sentence_mode cleanly!
            if single_sentence_mode:
                if sentence_index is not None or sentence_text is not None:
                    target_rec: dict[str, Any] | None = None
                    if sentence_index is not None:
                        idx_i = int(sentence_index)
                        if 0 <= idx_i < len(all_sent_records):
                            target_rec = all_sent_records[idx_i]
                        else:
                            raise IndexError(f"sentence_index {idx_i} out of range (0..{len(all_sent_records) - 1}).")
                    elif sentence_text:
                        t_h = canonical_sha256(strip_latex_to_plain(sentence_text) if is_tex else sentence_text)
                        for rec in all_sent_records:
                            if rec["canonical_sha256"] == t_h or rec["raw_text"] == sentence_text.strip():
                                target_rec = rec
                                break
                    if target_rec is None:
                        raise ValueError("Specify a valid sentence_index or matching sentence_text for single_sentence_mode.")
                    if target_rec["explicit_user_lock"]:
                        return {
                            "ok": False,
                            "locked": True,
                            "error_code": "SENTENCE_LOCKED",
                            "message": "Target sentence is explicitly SHA-256 locked and cannot be edited.",
                            "session_id": session_id,
                            "session_dir": str(sess_path),
                            "offline_proxy_disclaimer": OFFLINE_PROXY_DISCLAIMER,
                        }
                    for rec in all_sent_records:
                        if rec is target_rec:
                            rec["label"] = "SINGLE_SENTENCE_TARGET"
                            rec["lock_status"] = "EDITABLE_SINGLE_SENTENCE"
                        else:
                            rec["label"] = "WHITE"
                            rec["lock_status"] = "LOCKED_CLEAN"
                else:
                    # Guarantee unlocked sentences are editable in single-sentence mode even when Mode B < threshold
                    if not any(s["lock_status"].startswith("EDITABLE_") for s in all_sent_records) and not t_sents:
                        for s in all_sent_records:
                            if not s["explicit_user_lock"]:
                                s["label"] = "SINGLE_SENTENCE_TARGET"
                                s["lock_status"] = "EDITABLE_SINGLE_SENTENCE"
            elif not any(s["lock_status"].startswith("EDITABLE_") for s in all_sent_records) and not t_sents:
                # Single-passage fallback when no Turnitin map locked everything
                for s in all_sent_records:
                    if not s["explicit_user_lock"]:
                        s["label"] = "MODE_B_RISK"
                        s["lock_status"] = "EDITABLE_MODE_B"

            locks = build_clean_sentence_locks(all_sent_records)
            doc_white_profile = compute_document_white_profile(all_sent_records)

            # Precompute cumulative word ranges for BB-5 250w locked-neighbor bleed tagging
            sent_w_ranges: dict[str, tuple[int, int]] = {}
            locked_w_ranges: list[tuple[str, int, int]] = []
            w_cur = 0
            for s in all_sent_records:
                sw = max(1, len(str(s.get("plain_text") or "").split()))
                sid_k = str(s["sentence_id"])
                sent_w_ranges[sid_k] = (w_cur, w_cur + sw)
                if str(s.get("lock_status", "")).startswith("LOCKED_"):
                    locked_w_ranges.append((sid_k, w_cur, w_cur + sw))
                w_cur += sw

            packets = []
            serializable_blocks: list[dict[str, Any]] = []
            span_counter = 0

            for blk in para_blocks:
                if blk["is_sep"]:
                    serializable_blocks.append({"is_sep": True, "text": blk["text"]})
                    continue
                usents = blk["sentences"]
                runs: list[tuple[int, int]] = []
                if single_sentence_mode:
                    # Emit each editable sentence as an isolated 1-sentence span
                    for idx_u, s in enumerate(usents):
                        if s["lock_status"].startswith("EDITABLE_"):
                            runs.append((idx_u, idx_u))
                else:
                    run_start: int | None = None
                    for idx_u, s in enumerate(usents):
                        is_ed = s["lock_status"].startswith("EDITABLE_")
                        if is_ed and run_start is None:
                            run_start = idx_u
                        elif not is_ed and run_start is not None:
                            runs.append((run_start, idx_u - 1))
                            run_start = None
                    if run_start is not None:
                        runs.append((run_start, len(usents) - 1))

                block_span_slots: list[dict[str, Any]] = []
                for start_i, end_i in runs:
                    span_counter += 1
                    span_id = f"SPAN_{span_counter:03d}"
                    span_sents = usents[start_i : end_i + 1]
                    raw_span = " ".join(s["raw_text"] for s in span_sents)
                    plain_span = " ".join(s["plain_text"] for s in span_sents)
                    ctx_before = " ".join(s["plain_text"] for s in usents[max(0, start_i - 2) : start_i])
                    ctx_after = " ".join(s["plain_text"] for s in usents[end_i + 1 : min(len(usents), end_i + 3)])
                    seam_nouns = _extract_canonical_seam_nouns(ctx_before, ctx_after)
                    frozen = freeze_protected_tokens(
                        raw_span,
                        extra_protected_terms=merged_protected or None,
                        freeze_numbers=True,
                        freeze_terms=True,
                    )
                    span_sc = _score_passage_compat(
                        plain_span,
                        mode="zero_ml",
                        strip_latex=False,
                        doc_white_profile=doc_white_profile,
                    )
                    span_sids = {str(s["sentence_id"]) for s in span_sents}
                    fw0 = sent_w_ranges.get(str(span_sents[0]["sentence_id"]), (0, 0))[0]
                    lw1 = sent_w_ranges.get(str(span_sents[-1]["sentence_id"]), (fw0, fw0))[1]
                    adj_locked_ids = [
                        lsid
                        for lsid, ls0, ls1 in locked_w_ranges
                        if lsid not in span_sids and ls1 > (fw0 - 250) and ls0 < (lw1 + 250)
                    ]
                    priority = (
                        "AI_PARAPHRASED_PURPLE"
                        if any(s["lock_status"] == "EDITABLE_AI_PARAPHRASED" for s in span_sents)
                        else (
                            "SIMILARITY_MATCH"
                            if any(s["lock_status"] == "EDITABLE_SIMILARITY" for s in span_sents)
                            else (
                                "TARGETED_SINGLE_SENTENCE"
                                if single_sentence_mode
                                else ("TURNITIN_CYAN" if t_sents else "MODE_B_HIGH_RISK")
                            )
                        )
                    )
                    packets.append({
                        "span_id": span_id,
                        "unit_id": blk["unit_id"],
                        "section": "Body",
                        "priority_reason": priority,
                        "sentence_ids": [s["sentence_id"] for s in span_sents],
                        "sentence_indices_in_unit": list(range(start_i, end_i + 1)),
                        "original_raw": raw_span,
                        "original_plain": plain_span,
                        "original_sha256": sha256_text(raw_span),
                        "frozen_text": frozen["frozen_text"],
                        "sentinel_map": frozen["sentinel_map"],
                        "sentinel_counts": frozen["counts_by_kind"],
                        "context_before_locked_readonly": ctx_before,
                        "context_after_locked_readonly": ctx_after,
                        "canonical_seam_nouns": seam_nouns,
                        "adjacent_locked_white_count": len(adj_locked_ids),
                        "adjacent_locked_white_sentence_ids": adj_locked_ids[:12],
                        "adjacent_locked_white_bleed_risk": len(adj_locked_ids) >= 2,
                        "protected_terms": merged_protected,
                        "baseline_p_risk": span_sc["p_risk"],
                        "prescriptions": span_sc["prescriptions"],
                        "target_bands": resolved_preset["target_bands"],
                    })
                    block_span_slots.append({"start_i": start_i, "end_i": end_i, "span_id": span_id})

                blk_body = str(blk.get("body", ""))
                blk_use_nl = "\n" in blk_body and len(usents) >= 2 and blk_body.count("\n") >= (len(usents) - 1)
                serializable_blocks.append({
                    "is_sep": False,
                    "unit_id": blk["unit_id"],
                    "lead_ws": blk["lead_ws"],
                    "trail_ws": blk["trail_ws"],
                    "use_nl_sep": blk_use_nl,
                    "raw_sentences": [s["raw_text"] for s in usents],
                    "span_slots": block_span_slots,
                })

            state["plan"] = None
            state["document_format"] = "latex" if is_tex else "text"
            state["original_text"] = raw
            state["is_tex"] = is_tex
            state["locks"] = locks
            state["blocks"] = serializable_blocks
            state["planning_mode"] = planning_mode

        # Anchor MTLD band to document-local WHITE baseline when available (adaptive_white_anchor)
        if isinstance(doc_white_profile, dict):
            anchored_preset = resolve_preset(
                readability=resolved_preset["readability"],
                purpose=resolved_preset["purpose"],
                strength=resolved_preset["strength"],
                voice_policy=resolved_preset["voice_policy"],
                contracts_dir=self.contracts_dir,
                doc_white_profile=doc_white_profile,
            )
            anchored_preset["target_mode_b_score"] = resolved_preset["target_mode_b_score"]
            anchored_preset["max_passes"] = resolved_preset["max_passes"]
            anchored_preset["candidates_per_pass"] = resolved_preset["candidates_per_pass"]
            resolved_preset = anchored_preset
            state["resolved_preset"] = resolved_preset
            for pkt in packets:
                pkt["target_bands"] = resolved_preset["target_bands"]
        state["document_white_profile"] = doc_white_profile

        # Build per-span state trackers
        span_states: list[dict[str, Any]] = []
        total_protected_tokens = 0
        for pkt in packets:
            smap = pkt.get("sentinel_map") or {}
            total_protected_tokens += len(smap)
            b_score = round(float(pkt.get("baseline_p_risk", 0.0)) * 100.0, 2)
            span_states.append({
                "span_id": pkt["span_id"],
                "unit_id": pkt["unit_id"],
                "section": pkt.get("section", "Body"),
                "status": "PENDING",
                "attempts_used": 0,
                "before_score_0_100": b_score,
                "after_score_0_100": b_score,
                "risk_delta": 0.0,
                "selected_draft": None,
                "selected_frozen_text": None,
                "drafts": [],
                "best_safe_fallback": pkt["original_raw"],
                "prior_feedback": [],
                "last_actor": None,
                "history": [],
                "packet": pkt,
            })

        topo_cfg = team_cfg.get("topology") or {}
        fast_max = int(topo_cfg.get("fast_path_max_spans", 3))
        execution_topology = "fast_path" if len(span_states) <= fast_max else "parallel_swarm"

        state["spans"] = span_states
        state["before_detect"] = before_detect
        state["execution_topology"] = execution_topology
        state["protected_token_count"] = total_protected_tokens
        state["state"] = "LOCKED_AND_FROZEN"

        self._fire_event(
            state,
            sess_path,
            "on_lock_and_freeze",
            {
                "total_spans": len(span_states),
                "locked_count": len(state["locks"]),
                "protected_token_count": total_protected_tokens,
                "planning_mode": state["planning_mode"],
                "execution_topology": execution_topology,
                "has_document_white_profile": doc_white_profile is not None,
            },
        )
        self._save_state(state, sess_path)

        first_directive = (
            self._build_span_directive(state, span_states[0], attempt_number=1)
            if span_states
            else None
        )

        return {
            "ok": True,
            "session_id": session_id,
            "session_dir": str(sess_path),
            "state": state["state"],
            "resolved_preset": resolved_preset,
            "document_white_profile": doc_white_profile,
            "planning_mode": state["planning_mode"],
            "execution_topology": execution_topology,
            "total_spans": len(span_states),
            "locked_count": len(state["locks"]),
            "protected_token_count": total_protected_tokens,
            "before_detect": before_detect,
            "first_span_directive": first_directive,
            "events_log_path": str(events_log),
            "offline_proxy_disclaimer": OFFLINE_PROXY_DISCLAIMER,
        }

    # --- 2. next_span ---

    def next_span(
        self,
        session_id: str,
        *,
        session_dir: str | Path | None = None,
        span_id: str | None = None,
    ) -> dict[str, Any]:
        """Fire `on_before_rewrite` and return the next pending/retry span directive, or `{done: True}`."""
        state, sess_path = self._load_state(session_id, session_dir)
        spans = state.get("spans") or []

        target: dict[str, Any] | None = None
        if span_id is not None:
            for sp in spans:
                if sp["span_id"] == span_id:
                    target = sp
                    break
            if target is None:
                raise KeyError(f"Span '{span_id}' not found in session '{session_id}'.")
            if target["status"] not in ("PENDING", "RETRY_REQUIRED", "DISPATCHED"):
                return {
                    "ok": True,
                    "session_id": session_id,
                    "done": True,
                    "ready_to_apply": all(s["status"] in ("VERIFIED", "NEEDS_REVIEW") for s in spans),
                    "state": state["state"],
                    "span_id": span_id,
                    "span_status": target["status"],
                }
        else:
            for sp in spans:
                if sp["status"] in ("PENDING", "RETRY_REQUIRED", "DISPATCHED"):
                    target = sp
                    break

        if target is None:
            verified_n = sum(1 for s in spans if s["status"] == "VERIFIED")
            review_n = sum(1 for s in spans if s["status"] == "NEEDS_REVIEW")
            return {
                "ok": True,
                "session_id": session_id,
                "done": True,
                "ready_to_apply": True,
                "state": state["state"],
                "total_spans": len(spans),
                "verified_spans": verified_n,
                "needs_review_spans": review_n,
            }

        next_attempt = int(target["attempts_used"]) + 1
        target["status"] = "DISPATCHED"
        state["state"] = "REWRITE_DISPATCHED"
        directive = self._build_span_directive(state, target, attempt_number=next_attempt)

        self._fire_event(
            state,
            sess_path,
            "on_before_rewrite",
            {
                "span_id": target["span_id"],
                "unit_id": target["unit_id"],
                "attempt": next_attempt,
                "max_passes": int(state["max_passes"]),
                "before_score_0_100": target["before_score_0_100"],
                "allowed_operators": directive["allowed_operators"],
                "prior_feedback_count": len(directive["prior_feedback"]),
            },
        )
        self._save_state(state, sess_path)

        return {
            "ok": True,
            "done": False,
            "ready_to_apply": False,
            "session_id": session_id,
            "state": state["state"],
            **directive,
        }

    # --- 3. submit_candidate ---

    def submit_candidate(
        self,
        session_id: str,
        span_id: str,
        candidates: str | list[Any],
        *,
        session_dir: str | Path | None = None,
        actor: str = "llm",
    ) -> dict[str, Any]:
        """Fire `on_candidate_generated` fail-closed gate -> `on_candidate_verified` or `on_retry_requested`."""
        state, sess_path = self._load_state(session_id, session_dir)
        spans = state.get("spans") or []
        target: dict[str, Any] | None = None
        for sp in spans:
            if sp["span_id"] == span_id:
                target = sp
                break
        if target is None:
            raise KeyError(f"Span '{span_id}' not found in session '{session_id}'.")

        cand_list = _normalize_submitted_candidates(candidates)
        if not cand_list:
            raise ValueError("At least one candidate string must be submitted.")

        # If caller bypassed next_span (using first_span_directive directly), emit on_before_rewrite first
        if target["status"] == "PENDING":
            state["state"] = "REWRITE_DISPATCHED"
            self._fire_event(
                state,
                sess_path,
                "on_before_rewrite",
                {
                    "span_id": span_id,
                    "unit_id": target["unit_id"],
                    "attempt": int(target["attempts_used"]) + 1,
                    "max_passes": int(state["max_passes"]),
                    "before_score_0_100": target["before_score_0_100"],
                    "allowed_operators": list(state["resolved_preset"]["allowed_operators"]),
                    "prior_feedback_count": len(target.get("prior_feedback") or []),
                },
            )

        target["attempts_used"] = int(target["attempts_used"]) + 1
        attempts_used = target["attempts_used"]
        max_passes = int(state["max_passes"])
        attempts_remaining = max(0, max_passes - attempts_used)
        target["last_actor"] = str(actor or "llm")

        state["state"] = "CANDIDATE_GATE"
        self._fire_event(
            state,
            sess_path,
            "on_candidate_generated",
            {
                "span_id": span_id,
                "attempt": attempts_used,
                "actor": target["last_actor"],
                "candidate_count": len(cand_list),
            },
        )

        pkt = target["packet"]
        resolved_preset = state["resolved_preset"]
        target_score = float(state["target_score"])
        mode = str(state.get("mode", "zero_ml"))
        sec = str(pkt.get("section", "Body"))
        used_ords = set((state.get("used_discourse_ordinals") or {}).get(sec, []))
        doc_white_profile = state.get("document_white_profile")
        exe_cfg = (self.contracts.get("harness") or {}).get("execution") or {}
        bb4_seam_risk_max = float(exe_cfg.get("bb4_seam_risk_max", 0.42))

        passing_evals: list[dict[str, Any]] = []
        rejected_evals: list[dict[str, Any]] = []
        for cid, ctxt in cand_list:
            ev = _evaluate_harness_candidate(
                pkt,
                ctxt,
                resolved_preset,
                document_enum_ledger={"used_discourse_ordinals": sorted(used_ords)},
                mode="zero_ml",
                neural_features=None,
                candidate_id=cid,
                doc_white_profile=doc_white_profile,
                target_score=target_score,
                bb4_seam_risk_max=bb4_seam_risk_max,
            )
            if ev["passed"]:
                passing_evals.append(ev)
            else:
                rejected_evals.append(ev)

        # Optional hybrid neural re-ranking strictly on D1-D10 passing candidates
        if mode == "hybrid" and passing_evals:
            nr = score_texts_neural([e["restored_plain"] for e in passing_evals])
            if nr.get("available") and len(nr.get("features", [])) == len(passing_evals):
                passing_evals = [
                    _evaluate_harness_candidate(
                        pkt,
                        e["frozen_candidate"],
                        resolved_preset,
                        document_enum_ledger={"used_discourse_ordinals": sorted(used_ords)},
                        mode="hybrid",
                        neural_features=nf,
                        candidate_id=e["candidate_id"],
                        doc_white_profile=doc_white_profile,
                        target_score=target_score,
                        bb4_seam_risk_max=bb4_seam_risk_max,
                    )
                    for e, nf in zip(passing_evals, nr["features"])
                ]

        # Merge passing candidates across passes (deduplicated by restored text, V3.1-verified + best rank first)
        prior_drafts_by_text: dict[str, dict[str, Any]] = {
            d["text"]: d for d in (target.get("drafts") or []) if isinstance(d, dict) and d.get("text")
        }
        before_score = float(target["before_score_0_100"])

        for ev in passing_evals:
            txt = ev["restored_candidate"]
            entry = {
                "candidate_id": ev["candidate_id"],
                "text": txt,
                "frozen_candidate": ev["frozen_candidate"],
                "after_score_0_100": ev["after_score_0_100"],
                "risk_delta": round(ev["after_score_0_100"] - before_score, 2),
                "after_verdict": ev["after_verdict"],
                "after_spin_alert": ev["after_spin_alert"],
                "seam_p_risk": ev["seam_p_risk"],
                "v31_gate_passed": ev["v31_gate_passed"],
                "v31_gate_failures": ev["v31_gate_failures"],
                "structural_distance": ev["structural_distance"],
                "v31_metrics": ev["v31_metrics"],
                "naturalness_score": ev["naturalness_score"],
                "grammar_score_0_100": ev["grammar_score_0_100"],
                "rank_score": ev["rank_score"],
                "trigram_jaccard_vs_original": ev["trigram_jaccard_vs_original"],
                "word_delta_pct": ev["word_delta_pct"],
                "diff_tokens": compute_word_diff(pkt["original_raw"], txt),
            }
            prev = prior_drafts_by_text.get(txt)
            if prev is None or (
                bool(entry["v31_gate_passed"]),
                float(entry["rank_score"]),
            ) > (
                bool(prev.get("v31_gate_passed", False)),
                float(prev.get("rank_score", -999.0)),
            ):
                prior_drafts_by_text[txt] = entry

        ranked_drafts = sorted(
            prior_drafts_by_text.values(),
            key=lambda d: (bool(d.get("v31_gate_passed", False)), float(d.get("rank_score", -999.0))),
            reverse=True,
        )[:3]
        for idx_d, d in enumerate(ranked_drafts, start=1):
            d["draft_id"] = f"draft_{idx_d}"
        target["drafts"] = ranked_drafts

        pass_best = max(passing_evals, key=lambda e: (bool(e["v31_gate_passed"]), e["rank_score"])) if passing_evals else None
        if pass_best is not None:
            target["best_safe_fallback"] = pass_best["restored_candidate"]
        elif ranked_drafts:
            target["best_safe_fallback"] = ranked_drafts[0]["text"]

        # V3.1 Fail-Closed Decision Gate (GATE-1 / GATE-2 / GATE-3):
        # 1. A candidate is VERIFIED ONLY IF it passes ALL of:
        #    D1-D10 + not spin + after_score <= target_score + BB-4 seam_p <= 0.42
        #    + Structural Depth Gate + Anti-Compression Gate (`v31_gate_passed == True`).
        # 2. The legacy `+8.0` `final_pass_safe_accept` loophole is PERMANENTLY REMOVED:
        #    exhausted retries with a failing or degraded candidate MUST fail closed to NEEDS_REVIEW!
        verified_evals = [e for e in passing_evals if e["v31_gate_passed"]]
        pass_verified_best = max(verified_evals, key=lambda e: e["rank_score"]) if verified_evals else None
        cleared_target = pass_verified_best is not None

        target["history"].append({
            "attempt": attempts_used,
            "actor": target["last_actor"],
            "submitted_count": len(cand_list),
            "passed_invariants_count": len(passing_evals),
            "passed_v31_gate_count": len(verified_evals),
            "rejected_invariants_count": len(rejected_evals),
            "best_after_score_0_100": pass_best["after_score_0_100"] if pass_best else None,
            "best_seam_p_risk": pass_best["seam_p_risk"] if pass_best else None,
            "v31_gate_failure_rules": (
                [f["rule"] for f in pass_best["v31_gate_failures"]]
                if (pass_best and not cleared_target)
                else []
            ),
            "rejection_codes": sorted({c for r in rejected_evals for c in r["defect_codes_triggered"]}),
        })

        if cleared_target:
            assert pass_verified_best is not None
            chosen = next(
                (d for d in ranked_drafts if d["text"] == pass_verified_best["restored_candidate"]),
                ranked_drafts[0],
            )
            target["status"] = "VERIFIED"
            target["selected_draft"] = chosen["text"]
            target["selected_frozen_text"] = chosen["frozen_candidate"]
            target["after_score_0_100"] = chosen["after_score_0_100"]
            target["risk_delta"] = chosen["risk_delta"]
            target["prior_feedback"] = []

            # Update D10 cross-span discourse ordinal ledger
            m_ord = re.match(r"^\s*(Firstly|Secondly|Thirdly|Fourthly|Fifthly)\b", chosen["text"])
            if m_ord:
                used_ords.add(_ORD_LOOKUP[m_ord.group(1).lower()])
                state.setdefault("used_discourse_ordinals", {})[sec] = sorted(used_ords)

            more_pending = any(s["status"] in ("PENDING", "RETRY_REQUIRED", "DISPATCHED") for s in spans)
            next_action = "NEXT_SPAN" if more_pending else "AUDIT_OR_APPLY"

            self._fire_event(
                state,
                sess_path,
                "on_candidate_verified",
                {
                    "span_id": span_id,
                    "attempt": attempts_used,
                    "before_score_0_100": before_score,
                    "after_score_0_100": chosen["after_score_0_100"],
                    "seam_p_risk": pass_verified_best["seam_p_risk"],
                    "risk_delta": chosen["risk_delta"],
                    "target_met": True,
                    "v31_gate_passed": True,
                    "draft_count": len(ranked_drafts),
                    "next_action": next_action,
                },
            )
            self._save_state(state, sess_path)

            return {
                "ok": True,
                "session_id": session_id,
                "span_id": span_id,
                "state": state["state"],
                "status": "VERIFIED",
                "target_met": True,
                "v31_gate_passed": True,
                "v31_gate_failures": [],
                "seam_p_risk": pass_verified_best["seam_p_risk"],
                "structural_distance": pass_verified_best["structural_distance"],
                "v31_metrics": pass_verified_best["v31_metrics"],
                "attempts_used": attempts_used,
                "attempts_remaining": attempts_remaining,
                "selected_draft": chosen["text"],
                "drafts": ranked_drafts,
                "before_score": before_score,
                "after_score": chosen["after_score_0_100"],
                "risk_delta": chosen["risk_delta"],
                "diff_tokens": chosen["diff_tokens"],
                "next_action": next_action,
            }

        # Fail-closed rejection or bounded retry request (NEVER accept degraded/failing candidate as VERIFIED!)
        rejection_reasons = _compile_harness_feedback(
            pass_best,
            rejected_evals,
            resolved_preset,
            target_score,
        )
        v31_failures = list(pass_best["v31_gate_failures"]) if pass_best is not None else []
        target["prior_feedback"] = rejection_reasons
        status_out = "RETRY_REQUIRED" if attempts_remaining > 0 else "NEEDS_REVIEW"
        target["status"] = status_out
        if status_out == "NEEDS_REVIEW":
            target["selected_draft"] = None
            target["selected_frozen_text"] = None

        sys_retry, usr_retry = _build_harness_prompts(pkt, resolved_preset, prior_feedback=rejection_reasons)
        surgical_retry_prompt = f"{sys_retry}\n\n---\n{usr_retry}"

        self._fire_event(
            state,
            sess_path,
            "on_retry_requested",
            {
                "span_id": span_id,
                "status": status_out,
                "attempts_used": attempts_used,
                "attempts_remaining": attempts_remaining,
                "v31_gate_passed": False,
                "v31_gate_failure_rules": [f["rule"] for f in v31_failures],
                "rejection_codes": sorted({c for r in rejected_evals for c in r["defect_codes_triggered"]}),
                "rejection_reasons": rejection_reasons,
            },
        )
        self._save_state(state, sess_path)

        return {
            "ok": False,
            "session_id": session_id,
            "span_id": span_id,
            "state": state["state"],
            "status": status_out,
            "v31_gate_passed": False,
            "v31_gate_failures": v31_failures,
            "seam_p_risk": pass_best["seam_p_risk"] if pass_best is not None else None,
            "structural_distance": pass_best["structural_distance"] if pass_best is not None else None,
            "v31_metrics": pass_best["v31_metrics"] if pass_best is not None else None,
            "attempts_used": attempts_used,
            "attempts_remaining": attempts_remaining,
            "defect_codes_triggered": sorted({c for r in rejected_evals for c in r["defect_codes_triggered"]}),
            "rejection_reasons": rejection_reasons,
            "surgical_retry_prompt": surgical_retry_prompt,
            "best_safe_fallback": target["best_safe_fallback"],
        }

    # --- 4. record_audit ---

    def record_audit(
        self,
        session_id: str,
        role: str,
        verdict: str,
        notes: str = "",
        *,
        span_id: str | None = None,
        session_dir: str | Path | None = None,
        actor: str | None = None,
    ) -> dict[str, Any]:
        """Fire `on_semantic_audit_recorded` with strict `zero_self_approval` role separation."""
        state, sess_path = self._load_state(session_id, session_dir)
        team_topo = (self.contracts["team"].get("topology") or {})
        allowed_auditors = list(
            team_topo.get("allowed_auditor_roles") or ["semantic-critic", "voice-editor", "blind-auditor"]
        )
        author_roles = set(team_topo.get("author_roles") or ["structural-rewriter"])
        zero_self = bool((self.contracts["harness"].get("policies") or {}).get("zero_self_approval", True))

        clean_role = str(role or "").strip().lower()
        if zero_self and (clean_role in author_roles or clean_role not in allowed_auditors):
            return {
                "ok": False,
                "session_id": session_id,
                "error_code": "ZERO_SELF_APPROVAL_VIOLATION",
                "message": (
                    f"Role '{role}' is not permitted to record an independent audit under zero_self_approval. "
                    f"Allowed auditor roles: {allowed_auditors}."
                ),
                "allowed_auditor_roles": allowed_auditors,
            }

        # Check explicit actor collision with span author when span_id + actor are supplied
        if zero_self and actor and span_id:
            for sp in state.get("spans") or []:
                if sp["span_id"] == span_id and sp.get("last_actor") and sp["last_actor"] == actor:
                    return {
                        "ok": False,
                        "session_id": session_id,
                        "error_code": "ZERO_SELF_APPROVAL_VIOLATION",
                        "message": (
                            f"Actor '{actor}' authored span '{span_id}' and cannot self-approve it."
                        ),
                    }

        v_norm = str(verdict or "").strip().upper()
        if v_norm in ("PASS", "APPROVED", "APPROVE", "OK"):
            norm_verdict = "PASS"
        elif v_norm in ("REJECT", "REJECTED", "FAIL", "REVISE", "NEEDS_REVISION"):
            norm_verdict = "REJECT"
        else:
            raise ValueError(f"Unsupported audit verdict '{verdict}'. Expected PASS or REJECT.")

        # If auditor rejected a specific span, route it back for retry cleanly
        if norm_verdict == "REJECT" and span_id:
            for sp in state.get("spans") or []:
                if sp["span_id"] == span_id:
                    sp["status"] = "RETRY_REQUIRED"
                    fb = list(sp.get("prior_feedback") or [])
                    fb.append(f"[{clean_role} REJECT] {notes or 'Independent auditor requested revision.'}")
                    sp["prior_feedback"] = fb
                    # Grant at least 1 repair attempt if auditor explicitly requested revision
                    if int(sp["attempts_used"]) >= int(state["max_passes"]):
                        state["max_passes"] = int(sp["attempts_used"]) + 1
                    break

        audit_record = {
            "audit_id": f"aud_{len(state.get('audits') or []) + 1:03d}",
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "role": clean_role,
            "actor": actor or clean_role,
            "verdict": norm_verdict,
            "span_id": span_id,
            "notes": str(notes or ""),
        }
        state.setdefault("audits", []).append(audit_record)
        state["state"] = "SEMANTIC_AND_VOICE_AUDIT"

        self._fire_event(
            state,
            sess_path,
            "on_semantic_audit_recorded",
            {
                "audit_id": audit_record["audit_id"],
                "role": clean_role,
                "verdict": norm_verdict,
                "span_id": span_id,
                "zero_self_approval_verified": True,
            },
        )
        self._save_state(state, sess_path)

        return {
            "ok": True,
            "session_id": session_id,
            "state": state["state"],
            "audit_record": audit_record,
            "total_audits": len(state["audits"]),
        }

    # --- 5. get_status ---

    def get_status(
        self,
        session_id: str,
        *,
        session_dir: str | Path | None = None,
    ) -> dict[str, Any]:
        """Return complete state machine snapshot, per-span status, and events.jsonl summary."""
        state, sess_path = self._load_state(session_id, session_dir)
        spans = state.get("spans") or []
        events_log = sess_path / self._events_filename
        event_names: list[str] = []
        if events_log.is_file():
            for ln in events_log.read_text(encoding="utf-8").splitlines():
                if ln.strip():
                    try:
                        event_names.append(str(json.loads(ln).get("event", "")))
                    except Exception:
                        pass

        status_counts = Counter(sp["status"] for sp in spans)
        ready = all(sp["status"] in ("VERIFIED", "NEEDS_REVIEW") for sp in spans)
        return {
            "ok": True,
            "session_id": session_id,
            "session_dir": str(sess_path),
            "state": state["state"],
            "planning_mode": state.get("planning_mode"),
            "execution_topology": state.get("execution_topology"),
            "resolved_preset": state.get("resolved_preset"),
            "total_spans": len(spans),
            "verified_spans": status_counts.get("VERIFIED", 0),
            "pending_spans": status_counts.get("PENDING", 0) + status_counts.get("DISPATCHED", 0),
            "retry_required_spans": status_counts.get("RETRY_REQUIRED", 0),
            "needs_review_spans": status_counts.get("NEEDS_REVIEW", 0),
            "locked_count": len(state.get("locks") or []),
            "ready_to_apply": ready,
            "spans": [
                {
                    "span_id": sp["span_id"],
                    "unit_id": sp["unit_id"],
                    "status": sp["status"],
                    "attempts_used": sp["attempts_used"],
                    "before_score_0_100": sp["before_score_0_100"],
                    "after_score_0_100": sp["after_score_0_100"],
                    "risk_delta": sp["risk_delta"],
                }
                for sp in spans
            ],
            "audits": list(state.get("audits") or []),
            "event_count": len(event_names),
            "event_sequence": event_names,
            "events_log_path": str(events_log),
            "offline_proxy_disclaimer": OFFLINE_PROXY_DISCLAIMER,
        }

    # --- 6. apply_and_certify ---

    def _assemble_text_mode(self, state: dict[str, Any]) -> tuple[str, list[str]]:
        spans_by_id = {sp["span_id"]: sp for sp in (state.get("spans") or [])}
        is_tex = bool(state.get("is_tex", False))
        applied_ids: list[str] = []
        parts: list[str] = []

        for blk in state.get("blocks") or []:
            if blk.get("is_sep"):
                parts.append(blk["text"])
                continue
            raw_sents = list(blk["raw_sentences"])
            use_nl = bool(blk.get("use_nl_sep", False))
            sep = "\n" if use_nl else " "
            slots = {int(sl["start_i"]): (int(sl["end_i"]), str(sl["span_id"])) for sl in blk.get("span_slots", [])}
            rebuilt: list[str] = []
            i = 0
            while i < len(raw_sents):
                if i in slots:
                    end_i, sid = slots[i]
                    sp = spans_by_id.get(sid)
                    if sp and sp["status"] == "VERIFIED" and sp.get("selected_draft") is not None:
                        sel_s = str(sp["selected_draft"]).strip()
                        if use_nl and "\n" not in sel_s:
                            sel_parts = split_sentences(sel_s, latex_aware=is_tex) or [sel_s]
                            rebuilt.append("\n".join(p.strip() for p in sel_parts if p.strip()))
                        else:
                            rebuilt.append(sel_s)
                        applied_ids.append(sid)
                    else:
                        # Fail-closed: preserve original sentences verbatim
                        rebuilt.append(sep.join(raw_sents[i : end_i + 1]))
                    i = end_i + 1
                else:
                    rebuilt.append(raw_sents[i])
                    i += 1
            parts.append(blk["lead_ws"] + sep.join(rebuilt) + blk["trail_ws"])

        return "".join(parts), applied_ids

    def _audit_250w_windows_and_bleed(
        self,
        *,
        patched_text: str,
        after_detect: dict[str, Any],
        state: dict[str, Any],
        applied_span_ids: list[str],
        is_tex: bool,
    ) -> dict[str, Any]:
        """Rule BB-5 / GATE-4: Audit all overlapping 250w windows (stride 50w) and LOCKED_WHITE bleed."""
        exe_cfg = (self.contracts.get("harness") or {}).get("execution") or {}
        win_risk_max = float(exe_cfg.get("window_250w_risk_max", 42.0))
        win_prep_art_max = float(exe_cfg.get("window_250w_prep_art_ratio_max", 3.2))
        doc_white_profile = state.get("document_white_profile")
        mode = str(state.get("mode", "zero_ml"))

        patched_plain = strip_latex_to_plain(patched_text) if is_tex else patched_text
        patched_plain = re.sub(r"\s+", " ", patched_plain).strip()
        doc_words = patched_plain.split()
        total_words = len(doc_words)

        def _norm_anchor(txt: str) -> str:
            t_plain = strip_latex_to_plain(txt) if is_tex else txt
            toks = re.findall(r"[a-z0-9]+", t_plain.lower())
            return " ".join(toks[:8]) if len(toks) >= 4 else " ".join(toks)

        # Build lock anchors and rewritten-span anchors for window overlap mapping
        lock_anchors: list[tuple[str, str]] = []
        for lk in state.get("locks") or []:
            lsid = str(lk.get("sentence_id") or "")
            ltxt = str(lk.get("plain_text") or lk.get("preview") or "")
            anc = _norm_anchor(ltxt)
            if anc:
                lock_anchors.append((lsid, anc))

        applied_set = set(applied_span_ids)
        rewritten_anchors: list[tuple[str, str]] = []
        for sp in state.get("spans") or []:
            if sp["span_id"] in applied_set and sp.get("selected_draft"):
                anc = _norm_anchor(str(sp["selected_draft"]))
                if anc:
                    rewritten_anchors.append((str(sp["span_id"]), anc))

        raw_windows = list(after_detect.get("windows_250w") or [])
        if not raw_windows and total_words > 0:
            # Build overlapping 250w (stride 50w) windows cleanly if detect_document did not supply them
            starts = [0] if total_words <= 250 else list(range(0, total_words, 50))
            for idx_w, st in enumerate(starts, start=1):
                en = min(total_words, st + 250)
                if idx_w > 1 and (en - st) < 60:
                    break
                wtxt = " ".join(doc_words[st:en])
                wsc = _score_passage_compat(
                    wtxt,
                    mode=mode,
                    strip_latex=False,
                    doc_white_profile=doc_white_profile,
                )
                wm = _extract_v31_span_metrics(wtxt, wsc)
                raw_windows.append({
                    "window_id": f"W{idx_w:03d}",
                    "start_word": st,
                    "end_word": en,
                    "risk_0_100": round(float(wsc.get("risk_0_100", wsc["score_0_100"])), 2),
                    "anti_compression_risk_0_100": wm["anti_compression_risk_0_100"],
                    "prep_to_article_ratio": wm["prep_to_article_ratio"],
                    "articles_per_1k": wm["articles_per_1k"],
                    "math_100w": wm["math_100w"],
                    "text_preview": wtxt[:160],
                })
                if en >= total_words:
                    break

        hot_windows_250w: list[dict[str, Any]] = []
        locked_white_bleed_warnings: list[dict[str, Any]] = []

        for idx_w, w in enumerate(raw_windows, start=1):
            wid = str(w.get("window_id") or f"W{idx_w:03d}")
            st = int(w.get("start_word", w.get("word_start", 0)))
            en = int(w.get("end_word", w.get("word_end", total_words)))
            w_slice_txt = " ".join(doc_words[st:en]) if doc_words else str(w.get("text_preview") or "")
            w_norm = " ".join(re.findall(r"[a-z0-9]+", w_slice_txt.lower()))
            win_wc = max(0, en - st) if en > st else len(w_slice_txt.split())

            risk_val = round(
                float(w.get("risk_0_100", w.get("score_0_100", float(w.get("p_risk", 0.0)) * 100.0))),
                2,
            )
            anti_comp = round(float(w.get("anti_compression_risk_0_100", 0.0)), 2)
            fb_art, _, _, fb_ratio = _fallback_article_prep_metrics(w_slice_txt or " ")
            prep_art = round(float(w.get("prep_to_article_ratio", fb_ratio)), 3)
            art_1k = round(float(w.get("articles_per_1k", fb_art)), 2)
            math_100w = float(w.get("math_100w", 0.0))

            reasons: list[str] = []
            if risk_val >= win_risk_max:
                reasons.append(f"risk_0_100={risk_val:.1f} >= {win_risk_max:.1f}")
            if win_wc >= 40 and prep_art > win_prep_art_max and math_100w <= 4.5:
                reasons.append(f"prep_to_article_ratio={prep_art:.2f} > {win_prep_art_max:.2f}")

            if not reasons:
                continue

            if total_words <= 250 and len(raw_windows) == 1:
                ov_locks = [lsid for lsid, _ in lock_anchors]
                ov_rewrites = [rsid for rsid, _ in rewritten_anchors]
            else:
                ov_locks = [lsid for lsid, anc in lock_anchors if anc in w_norm]
                ov_rewrites = [rsid for rsid, anc in rewritten_anchors if anc in w_norm]

            hot_entry = {
                "window_id": wid,
                "start_word": st,
                "end_word": en,
                "word_count": win_wc,
                "risk_0_100": risk_val,
                "anti_compression_risk_0_100": anti_comp,
                "prep_to_article_ratio": prep_art,
                "articles_per_1k": art_1k,
                "reasons": reasons,
                "contains_rewritten_span": len(ov_rewrites) > 0,
                "rewritten_span_ids": ov_rewrites,
                "contains_locked_white": len(ov_locks) > 0,
                "locked_white_sentence_ids": ov_locks[:12],
                "text_preview": str(w.get("text_preview") or w_slice_txt[:160]),
            }
            hot_windows_250w.append(hot_entry)

            if ov_locks:
                locked_white_bleed_warnings.append({
                    "window_id": wid,
                    "start_word": st,
                    "end_word": en,
                    "risk_0_100": risk_val,
                    "prep_to_article_ratio": prep_art,
                    "articles_per_1k": art_1k,
                    "locked_white_sentence_ids": ov_locks[:12],
                    "rewritten_span_ids": ov_rewrites,
                    "message": (
                        f"BB-5 LOCKED_WHITE neighbor bleed risk in {wid} (words {st}-{en}): "
                        f"{'; '.join(reasons)}; overlaps {len(ov_locks)} locked WHITE sentence(s)."
                    ),
                })

        hot_rewritten_count = sum(1 for hw in hot_windows_250w if hw["contains_rewritten_span"])
        return {
            "summary": {
                "total_windows": len(raw_windows),
                "hot_window_count": len(hot_windows_250w),
                "hot_rewritten_window_count": hot_rewritten_count,
                "locked_white_bleed_count": len(locked_white_bleed_warnings),
                "window_risk_max": win_risk_max,
                "window_prep_art_ratio_max": win_prep_art_max,
                "passed": (len(hot_windows_250w) == 0),
            },
            "hot_windows_250w": hot_windows_250w,
            "locked_white_bleed_warnings": locked_white_bleed_warnings,
        }

    def _verify_text_locks_and_sentinels(
        self,
        proposed_text: str,
        locks: list[dict[str, Any]],
        is_tex: bool,
    ) -> tuple[dict[str, Any], int]:
        unresolved = (
            len(SENTINEL_RE.findall(proposed_text))
            + proposed_text.count("⟦")
            + proposed_text.count("⟧")
        )
        after_sents: list[dict[str, Any]] = []
        for p_chunk in [p for p in _split_document_blocks(proposed_text, is_tex=is_tex) if p.strip()]:
            p_s = p_chunk.strip()
            chunk_sents = (
                [p_s]
                if ((not is_tex) and _is_standalone_heading_line(p_s))
                else split_sentences(p_s, latex_aware=is_tex)
            )
            for rs in chunk_sents:
                ps_txt = strip_latex_to_plain(rs) if is_tex else re.sub(r"\s+", " ", rs).strip()
                after_sents.append({
                    "raw_sha256": sha256_text(rs),
                    "canonical_sha256": canonical_sha256(ps_txt),
                })
        lock_check = verify_clean_sentence_locks({"sentences": after_sents}, locks, mode="raw")
        return lock_check, unresolved

    def apply_and_certify(
        self,
        session_id: str,
        *,
        out_path: str | Path | None = None,
        receipt_path: str | Path | None = None,
        require_audit: bool = False,
        strict_window_250w_gate: bool = False,
        session_dir: str | Path | None = None,
    ) -> dict[str, Any]:
        """Fire `on_pre_write_lock_guard` + BB-5 250w window audit (fail-closed!) -> atomic write -> `on_apply_and_certify`."""
        state, sess_path = self._load_state(session_id, session_dir)
        events_log = sess_path / self._events_filename

        if require_audit:
            audits = list(state.get("audits") or [])
            has_pass = any(a.get("verdict") == "PASS" for a in audits)
            last_is_reject = bool(audits) and audits[-1].get("verdict") == "REJECT"
            if not has_pass or last_is_reject:
                return {
                    "ok": False,
                    "session_id": session_id,
                    "state": state["state"],
                    "error_code": "AUDIT_REQUIRED",
                    "message": (
                        "Cannot certify with require_audit=True until an independent auditor "
                        "(semantic-critic, voice-editor, or blind-auditor) records a PASS verdict."
                    ),
                    "offline_proxy_disclaimer": OFFLINE_PROXY_DISCLAIMER,
                }

        locks = list(state.get("locks") or [])
        is_tex = bool(state.get("is_tex", False))
        mode = str(state.get("mode", "zero_ml"))
        threshold = float(state.get("threshold", 0.42))
        orig_text = str(state.get("original_text", ""))
        doc_white_profile = state.get("document_white_profile")

        struct_ok = True
        struct_diffs: list[str] = []
        docx_patch_info: dict[str, Any] | None = None
        applied_span_ids: list[str] = []

        if state.get("is_file") and state.get("plan") is not None:
            src = Path(state["source_path"])
            plan = state["plan"]
            doc_fmt = str(state.get("document_format", "text"))
            verified_span_results = []
            for sp in state.get("spans") or []:
                if sp["status"] == "VERIFIED" and sp.get("selected_draft") is not None:
                    verified_span_results.append({
                        "span_id": sp["span_id"],
                        "unit_id": sp["unit_id"],
                        "status": "PASS",
                        "passed": True,
                        "selected_text": sp["selected_draft"],
                    })
                    applied_span_ids.append(sp["span_id"])
            verify_report = {
                "ok": True,
                "span_results": verified_span_results,
            }

            # Stage patched output in a temp file INSIDE session_dir so pre-write guard + BB-5 audit run BEFORE touching out_path!
            with tempfile.TemporaryDirectory(dir=str(sess_path)) as stage_dir:
                staged_path = Path(stage_dir) / src.name
                if verified_span_results:
                    try:
                        staged_receipt = apply_verified_patches(
                            source_path=src,
                            plan=plan,
                            verify_report=verify_report,
                            out_path=staged_path,
                            allow_partial=True,
                        )
                    except ValueError as exc:
                        self._fire_event(
                            state,
                            sess_path,
                            "on_pre_write_lock_guard",
                            {"passed": False, "error": str(exc)},
                        )
                        self._save_state(state, sess_path)
                        return {
                            "ok": False,
                            "session_id": session_id,
                            "state": state["state"],
                            "error_code": "PRE_WRITE_LOCK_GUARD_BLOCKED",
                            "message": str(exc),
                            "offline_proxy_disclaimer": OFFLINE_PROXY_DISCLAIMER,
                        }
                    lock_check = staged_receipt["clean_sentence_lock_verification"]
                    unresolved = int(staged_receipt["unresolved_sentinel_count"])
                    struct_ok = bool(staged_receipt["structural_invariants_ok"])
                    struct_diffs = list(staged_receipt.get("structural_diffs") or [])
                    docx_patch_info = staged_receipt.get("docx_patch_info")
                else:
                    staged_path.write_bytes(src.read_bytes())
                    after_doc = parse_document(staged_path)
                    lock_check = verify_clean_sentence_locks(after_doc, locks, mode="raw")
                    staged_txt = (
                        "\n\n".join(u["raw_text"] for u in after_doc["units"])
                        if doc_fmt == "docx"
                        else read_text_utf8(staged_path)
                    )
                    unresolved = (
                        len(SENTINEL_RE.findall(staged_txt))
                        + staged_txt.count("⟦")
                        + staged_txt.count("⟧")
                    )

                staged_bytes = staged_path.read_bytes()
                humanized_text = (
                    "\n\n".join(u["raw_text"] for u in parse_document(staged_path)["units"])
                    if doc_fmt == "docx"
                    else read_text_utf8(staged_path)
                )
                # Pre-certify BB-5 250w overlapping window audit BEFORE writing out_path!
                after_detect = _detect_document_compat(
                    source_path=staged_path,
                    mode=mode,
                    threshold=threshold,
                    doc_white_profile=doc_white_profile,
                )
                bb5_audit = self._audit_250w_windows_and_bleed(
                    patched_text=humanized_text,
                    after_detect=after_detect,
                    state=state,
                    applied_span_ids=applied_span_ids,
                    is_tex=(doc_fmt == "latex"),
                )

                guard_passed = bool(lock_check["ok"]) and (unresolved == 0) and struct_ok
                self._fire_event(
                    state,
                    sess_path,
                    "on_pre_write_lock_guard",
                    {
                        "passed": guard_passed,
                        "unresolved_sentinel_count": unresolved,
                        "locked_total": lock_check["total_locked"],
                        "locked_verified": lock_check["verified_verbatim"],
                        "structural_invariants_ok": struct_ok,
                        "structural_diffs": struct_diffs,
                        "window_250w_audit": bb5_audit["summary"],
                    },
                )
                if not guard_passed:
                    self._save_state(state, sess_path)
                    return {
                        "ok": False,
                        "session_id": session_id,
                        "state": state["state"],
                        "error_code": "PRE_WRITE_LOCK_GUARD_BLOCKED",
                        "message": "Pre-write lock guard blocked commit due to lock drift, sentinel leak, or structural mismatch.",
                        "lock_verification": lock_check,
                        "unresolved_sentinel_count": unresolved,
                        "structural_invariants_ok": struct_ok,
                        "structural_diffs": struct_diffs,
                        "window_250w_audit": bb5_audit["summary"],
                        "hot_windows_250w": bb5_audit["hot_windows_250w"],
                        "locked_white_bleed_warnings": bb5_audit["locked_white_bleed_warnings"],
                        "offline_proxy_disclaimer": OFFLINE_PROXY_DISCLAIMER,
                    }

                self._fire_optional_event(
                    state,
                    sess_path,
                    "on_window_250w_audit",
                    {
                        **bb5_audit["summary"],
                        "strict_window_250w_gate": bool(strict_window_250w_gate),
                    },
                )
                if strict_window_250w_gate and bb5_audit["summary"]["hot_rewritten_window_count"] > 0:
                    self._save_state(state, sess_path)
                    return {
                        "ok": False,
                        "session_id": session_id,
                        "state": state["state"],
                        "error_code": "WINDOW_250W_AUDIT_BLOCKED",
                        "message": (
                            f"BB-5 strict 250w window audit blocked certification: "
                            f"{bb5_audit['summary']['hot_rewritten_window_count']} hot window(s) containing rewritten spans "
                            f"remain above threshold ({bb5_audit['summary']['locked_white_bleed_count']} LOCKED_WHITE bleed warnings)."
                        ),
                        "window_250w_audit": bb5_audit["summary"],
                        "hot_windows_250w": bb5_audit["hot_windows_250w"],
                        "locked_white_bleed_warnings": bb5_audit["locked_white_bleed_warnings"],
                        "after_detect": after_detect,
                        "offline_proxy_disclaimer": OFFLINE_PROXY_DISCLAIMER,
                    }

                state["state"] = "CERTIFIED"
                if out_path is not None:
                    dest = Path(out_path)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    from prose_humanizer.io_utils import atomic_write_bytes

                    atomic_write_bytes(dest, staged_bytes)
                src_sha = sha256_bytes(src.read_bytes())
                out_sha = sha256_bytes(staged_bytes)
        else:
            humanized_text, applied_span_ids = self._assemble_text_mode(state)
            lock_check, unresolved = self._verify_text_locks_and_sentinels(humanized_text, locks, is_tex=is_tex)
            after_detect = _detect_document_compat(
                text=humanized_text,
                mode=mode,
                threshold=threshold,
                doc_white_profile=doc_white_profile,
            )
            bb5_audit = self._audit_250w_windows_and_bleed(
                patched_text=humanized_text,
                after_detect=after_detect,
                state=state,
                applied_span_ids=applied_span_ids,
                is_tex=is_tex,
            )

            guard_passed = bool(lock_check["ok"]) and (unresolved == 0)
            self._fire_event(
                state,
                sess_path,
                "on_pre_write_lock_guard",
                {
                    "passed": guard_passed,
                    "unresolved_sentinel_count": unresolved,
                    "locked_total": lock_check["total_locked"],
                    "locked_verified": lock_check["verified_verbatim"],
                    "structural_invariants_ok": True,
                    "window_250w_audit": bb5_audit["summary"],
                },
            )
            if not guard_passed:
                self._save_state(state, sess_path)
                return {
                    "ok": False,
                    "session_id": session_id,
                    "state": state["state"],
                    "error_code": "PRE_WRITE_LOCK_GUARD_BLOCKED",
                    "message": "Pre-write lock guard blocked commit: SHA-256 clean-sentence lock drift or sentinel leak detected.",
                    "lock_verification": lock_check,
                    "unresolved_sentinel_count": unresolved,
                    "window_250w_audit": bb5_audit["summary"],
                    "hot_windows_250w": bb5_audit["hot_windows_250w"],
                    "locked_white_bleed_warnings": bb5_audit["locked_white_bleed_warnings"],
                    "offline_proxy_disclaimer": OFFLINE_PROXY_DISCLAIMER,
                }

            self._fire_optional_event(
                state,
                sess_path,
                "on_window_250w_audit",
                {
                    **bb5_audit["summary"],
                    "strict_window_250w_gate": bool(strict_window_250w_gate),
                },
            )
            if strict_window_250w_gate and bb5_audit["summary"]["hot_rewritten_window_count"] > 0:
                self._save_state(state, sess_path)
                return {
                    "ok": False,
                    "session_id": session_id,
                    "state": state["state"],
                    "error_code": "WINDOW_250W_AUDIT_BLOCKED",
                    "message": (
                        f"BB-5 strict 250w window audit blocked certification: "
                        f"{bb5_audit['summary']['hot_rewritten_window_count']} hot window(s) containing rewritten spans "
                        f"remain above threshold ({bb5_audit['summary']['locked_white_bleed_count']} LOCKED_WHITE bleed warnings)."
                    ),
                    "window_250w_audit": bb5_audit["summary"],
                    "hot_windows_250w": bb5_audit["hot_windows_250w"],
                    "locked_white_bleed_warnings": bb5_audit["locked_white_bleed_warnings"],
                    "after_detect": after_detect,
                    "offline_proxy_disclaimer": OFFLINE_PROXY_DISCLAIMER,
                }

            state["state"] = "CERTIFIED"
            if out_path is not None:
                atomic_write_text(out_path, humanized_text)
            src_sha = sha256_text(orig_text)
            out_sha = sha256_text(humanized_text)

        state["state"] = "CERTIFIED"
        before_detect = state["before_detect"]
        risk_delta = round(float(after_detect["score_0_100"]) - float(before_detect["score_0_100"]), 2)
        diff_tokens = compute_word_diff(orig_text, humanized_text)
        neural_unavailable_warning = after_detect.get("neural_unavailable_warning")

        receipt = {
            "schema_version": "prose_humanizer_harness_receipt_v3",
            "ok": True,
            "engine_version": __version__,
            "session_id": session_id,
            "applied_at_utc": datetime.now(timezone.utc).isoformat(),
            "source_path": state.get("source_path"),
            "source_sha256": src_sha,
            "patched_path": str(out_path) if out_path else None,
            "patched_sha256": out_sha,
            "document_format": state.get("document_format", "text"),
            "resolved_preset": state.get("resolved_preset"),
            "document_white_profile": doc_white_profile,
            "applied_span_count": len(applied_span_ids),
            "applied_span_ids": applied_span_ids,
            "unresolved_sentinel_count": unresolved,
            "clean_sentence_lock_verification": lock_check,
            "structural_invariants_ok": struct_ok,
            "structural_diffs": struct_diffs,
            "docx_patch_info": docx_patch_info,
            "before_score_0_100": before_detect.get("score_0_100"),
            "after_score_0_100": after_detect.get("score_0_100"),
            "risk_delta": risk_delta,
            "window_250w_audit": bb5_audit["summary"],
            "hot_windows_250w": bb5_audit["hot_windows_250w"],
            "locked_white_bleed_warnings": bb5_audit["locked_white_bleed_warnings"],
            "neural_unavailable_warning": neural_unavailable_warning,
            "audits": list(state.get("audits") or []),
            "offline_proxy_disclaimer": OFFLINE_PROXY_DISCLAIMER,
        }
        if receipt_path is not None:
            atomic_write_json(receipt_path, receipt)

        state["state"] = "APPLIED"
        state["receipt"] = receipt
        self._fire_event(
            state,
            sess_path,
            "on_apply_and_certify",
            {
                "applied_span_count": len(applied_span_ids),
                "out_path": str(out_path) if out_path else None,
                "receipt_path": str(receipt_path) if receipt_path else None,
                "risk_delta": risk_delta,
                "hot_window_count": bb5_audit["summary"]["hot_window_count"],
                "locked_white_bleed_count": bb5_audit["summary"]["locked_white_bleed_count"],
                "certified": True,
            },
        )
        self._save_state(state, sess_path)

        return {
            "ok": True,
            "session_id": session_id,
            "session_dir": str(sess_path),
            "state": state["state"],
            "humanized_text": humanized_text,
            "diff_tokens": diff_tokens,
            "before_detect": before_detect,
            "after_detect": after_detect,
            "risk_delta": risk_delta,
            "lock_verification": lock_check,
            "unresolved_sentinel_count": unresolved,
            "applied_span_ids": applied_span_ids,
            "window_250w_audit": bb5_audit["summary"],
            "hot_windows_250w": bb5_audit["hot_windows_250w"],
            "locked_white_bleed_warnings": bb5_audit["locked_white_bleed_warnings"],
            "neural_unavailable_warning": neural_unavailable_warning,
            "audits": list(state.get("audits") or []),
            "receipt": receipt,
            "out_path": str(out_path) if out_path else None,
            "receipt_path": str(receipt_path) if receipt_path else None,
            "events_log_path": str(events_log),
            "offline_proxy_disclaimer": OFFLINE_PROXY_DISCLAIMER,
        }

    # --- 7. run_controlled_loop ---

    def run_controlled_loop(
        self,
        text: str | Path,
        *,
        llm_callback: Callable[[dict[str, Any]], str | list[Any]] | None = None,
        provider: str | BaseRewriteProvider = "deterministic_offline",
        model: str | None = None,
        base_url: str | None = None,
        api_key: str | None = None,
        is_file: bool = False,
        turnitin_path: str | Path | None = None,
        readability: str = "university",
        purpose: str = "academic",
        strength: str = "enhanced",
        voice_policy: str = "third_person_strict",
        protected_terms: list[str] | None = None,
        locked_sentences: list[str] | None = None,
        mode: str = "zero_ml",
        threshold: float | None = None,
        target_score: float | None = None,
        candidates_per_pass: int | None = None,
        max_passes: int | None = None,
        session_dir: str | Path | None = None,
        single_sentence_mode: bool = False,
        sentence_index: int | None = None,
        sentence_text: str | None = None,
        out_path: str | Path | None = None,
        receipt_path: str | Path | None = None,
        require_audit: bool = False,
        audit_callback: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Drive the full start -> next -> submit (with bounded retries) -> audit -> apply_and_certify loop."""
        start_res = self.start_session(
            text,
            is_file=is_file,
            turnitin_path=turnitin_path,
            readability=readability,
            purpose=purpose,
            strength=strength,
            voice_policy=voice_policy,
            protected_terms=protected_terms,
            locked_sentences=locked_sentences,
            mode=mode,
            threshold=threshold,
            target_score=target_score,
            candidates_per_pass=candidates_per_pass,
            max_passes=max_passes,
            session_dir=session_dir,
            single_sentence_mode=single_sentence_mode,
            sentence_index=sentence_index,
            sentence_text=sentence_text,
        )
        if not start_res.get("ok"):
            return start_res

        sid = start_res["session_id"]
        sdir = start_res["session_dir"]
        rp = start_res["resolved_preset"]

        prov: BaseRewriteProvider | None = None
        if llm_callback is None:
            prov = (
                provider
                if isinstance(provider, BaseRewriteProvider)
                else create_provider(
                    provider_name=str(provider),
                    model=model,
                    base_url=base_url,
                    api_key=api_key,
                )
            )

        loop_iterations = 0
        span_submissions: list[dict[str, Any]] = []
        safety_cap = max(1, int(start_res["total_spans"])) * (int(rp["max_passes"]) + 2) + 4

        while loop_iterations < safety_cap:
            directive = self.next_span(sid, session_dir=sdir)
            if directive.get("done"):
                break
            loop_iterations += 1
            attempt = int(directive["attempt"])
            span_id = directive["span_id"]

            if llm_callback is not None:
                raw_out = llm_callback(directive)
                cands = [raw_out] if isinstance(raw_out, str) else list(raw_out)
                actor = "llm_callback"
            else:
                assert prov is not None
                actor = prov.name
                temp = min(0.95, float(rp["temperature"]) + 0.08 * (attempt - 1))
                n_cands = max(1, int(directive["candidates_per_pass"]))
                if isinstance(prov, DeterministicOfflineProvider):
                    # Escalate strength cleanly on retry passes if first pass missed target score
                    eff_str = rp["strength"] if attempt == 1 else "maximum"
                    raw_meta = prov.rewrite_span(
                        directive["frozen_text"],
                        directive["system_prompt"],
                        directive["user_prompt"],
                        temperature=temp,
                        n=max(3, n_cands),
                        readability=rp["readability"],
                        purpose=rp["purpose"],
                        strength=eff_str,
                        voice_policy=rp["voice_policy"],
                        sentinel_map=directive["sentinel_map"],
                        prescriptions=directive["prescriptions"],
                        return_metadata=True,
                    )
                    cands = [
                        (item["text"] if isinstance(item, dict) else str(item))
                        for item in raw_meta
                    ]
                else:
                    cands = prov.rewrite_span(
                        directive["frozen_text"],
                        directive["system_prompt"],
                        directive["user_prompt"],
                        temperature=temp,
                        n=n_cands,
                    )

            sub_res = self.submit_candidate(sid, span_id, cands, session_dir=sdir, actor=actor)
            span_submissions.append({
                "span_id": span_id,
                "attempt": attempt,
                "status": sub_res["status"],
                "ok": sub_res["ok"],
            })

        if audit_callback is not None:
            st_snap = self.get_status(sid, session_dir=sdir)
            aud_decision = audit_callback(st_snap)
            if isinstance(aud_decision, dict):
                self.record_audit(
                    sid,
                    role=str(aud_decision.get("role", "blind-auditor")),
                    verdict=str(aud_decision.get("verdict", "PASS")),
                    notes=str(aud_decision.get("notes", "")),
                    span_id=aud_decision.get("span_id"),
                    session_dir=sdir,
                )

        cert_res = self.apply_and_certify(
            sid,
            out_path=out_path,
            receipt_path=receipt_path,
            require_audit=require_audit,
            session_dir=sdir,
        )
        final_status = self.get_status(sid, session_dir=sdir)
        cert_res["resolved_preset"] = rp
        cert_res["loop_iterations"] = loop_iterations
        cert_res["span_submissions"] = span_submissions
        cert_res["total_spans"] = final_status["total_spans"]
        cert_res["verified_spans"] = final_status["verified_spans"]
        cert_res["needs_review_spans"] = final_status["needs_review_spans"]
        cert_res["event_sequence"] = final_status["event_sequence"]
        return cert_res
