"""Mode A & Mode B Span Planner, Multi-Candidate Verifier, and Atomic Multi-Format Patcher.

Key anti-Walter design invariants:
- 1 target editable span per packet (ZERO short-span packing -> eliminates D9 11.8x split failure)
- Rule BB-1: Read-only 1-2 sentence locked context bridges before & after each span
- Rule BB-2: Contiguous flagged sentences inside one paragraph grouped into one span
- Rule BB-3: Canonical domain nouns extracted from locked neighbors for seam continuity
- Rule BB-4: Seam-window Mode B risk check during verification
- Reversible sentinel freezing (`⟦CITE_001⟧`, `⟦REF_001⟧`, `⟦MATH_001⟧`, `⟦TERM_001⟧`, `⟦NUM_001⟧`)
- Atomic patching for `.tex`, `.md`, `.docx`, `.txt` with 100% SHA-256 clean-sentence lock
  verification, zero unresolved sentinels, structural invariant parity, and SHA-256 audit receipt.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import inspect
from pathlib import Path
import re
from statistics import median
from typing import Any

from prose_humanizer import OFFLINE_PROXY_DISCLAIMER, __version__
from prose_humanizer.detector import build_rewrite_prescriptions, detect_document, score_passage
from prose_humanizer.docx_io import patch_docx_paragraphs
from prose_humanizer.features import STOP_WORDS, extract_window_features, load_calibrated_data
from prose_humanizer.invariants import rank_candidates, verify_span_invariants
from prose_humanizer.io_utils import (
    atomic_write_json,
    atomic_write_text,
    read_json,
    read_text_utf8,
    sha256_bytes,
    sha256_text,
)
from prose_humanizer.locks_and_freeze import (
    SENTINEL_RE,
    build_clean_sentence_locks,
    freeze_protected_tokens,
    parse_document,
    split_sentences,
    verify_clean_sentence_locks,
)
from prose_humanizer.turnitin_ingest import align_turnitin_to_source, ingest_turnitin_report


_BOILERPLATE_SECTION_RE = re.compile(
    r"\b(?:acknowledg(?:e)?ments?|author\s+contributions?|funding|competing\s+interests?|"
    r"conflict(?:s)?\s+of\s+interest|ethics(?:\s+declarations?)?|correspondence|"
    r"additional\s+information|publisher'?s?\s+note|data\s+availability|code\s+availability)\b",
    re.IGNORECASE,
)
_ARTICLES_SET = frozenset({"the", "a", "an"})
_PREPS_SET = frozenset({
    "in", "of", "to", "for", "with", "on", "at", "from", "by", "about", "as",
    "into", "like", "through", "after", "over", "between", "out", "against",
    "during", "without", "before", "under", "around", "among", "across", "via",
    "upon", "within", "toward", "towards", "throughout", "per",
})


def _extract_feature_value(feat_bundle: dict[str, Any], key: str, default: float = 0.0) -> float:
    """Safely extract a numeric feature from top-level or nested V3.0/V3.1 feature dicts."""
    if not isinstance(feat_bundle, dict):
        return default
    for container in (
        feat_bundle,
        feat_bundle.get("stylometry"),
        feat_bundle.get("tier1_13f"),
        feat_bundle.get("v31_features"),
        feat_bundle.get("anti_compression"),
    ):
        if isinstance(container, dict) and key in container and container[key] is not None:
            try:
                return float(container[key])
            except (TypeError, ValueError):
                pass
    return default


def _fallback_article_prep_metrics(plain_text: str) -> tuple[float, float, float, float]:
    """Pure-stdlib fallback for (articles_per_1k, of_per_1k, preps_per_1k, prep_to_article_ratio)."""
    toks = re.findall(r"[A-Za-z]+", plain_text.lower())
    n = max(1, len(toks))
    art = sum(1 for t in toks if t in _ARTICLES_SET)
    of_c = sum(1 for t in toks if t == "of")
    preps = sum(1 for t in toks if t in _PREPS_SET)
    art_1k = 1000.0 * art / n
    of_1k = 1000.0 * of_c / n
    preps_1k = 1000.0 * preps / n
    ratio = preps_1k / max(art_1k, 8.0)
    return round(art_1k, 2), round(of_1k, 2), round(preps_1k, 2), round(ratio, 3)


def _score_passage_with_profile(
    text: str,
    *,
    mode: str = "zero_ml",
    strip_latex: bool = False,
    doc_white_profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Call `score_passage`, passing `doc_white_profile` when supported by the loaded detector."""
    params = inspect.signature(score_passage).parameters
    kwargs: dict[str, Any] = {"mode": mode, "strip_latex": strip_latex}
    if "doc_white_profile" in params:
        kwargs["doc_white_profile"] = doc_white_profile
    return score_passage(text, **kwargs)


def compute_document_white_profile(
    sentences: list[dict[str, Any]],
    units_by_id: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Compute a document-local stylometric anchor profile across LOCKED_CLEAN body/abstract sentences."""
    primary_sents: list[dict[str, Any]] = []
    fallback_sents: list[dict[str, Any]] = []

    for s in sentences:
        if not str(s.get("lock_status", "")).startswith("LOCKED_"):
            continue
        plain = str(s.get("plain_text") or "").strip()
        if not plain or len(plain.split()) < 3:
            continue
        sec = str(s.get("section") or "")
        u = (units_by_id or {}).get(str(s.get("unit_id") or "")) if units_by_id else None
        if u is not None:
            sec = str(u.get("section") or sec)
            etype = str(u.get("element_type") or "body_paragraph")
        else:
            etype = str(s.get("element_type") or "body_paragraph")

        fallback_sents.append(s)
        is_body_or_abs = etype in {"body_paragraph", "abstract", "paragraph", "text", "list_item"}
        if is_body_or_abs and not _BOILERPLATE_SECTION_RE.search(sec):
            primary_sents.append(s)

    primary_words = sum(len(str(s.get("plain_text") or "").split()) for s in primary_sents)
    pool = primary_sents if primary_words >= 40 else fallback_sents
    pool_words = sum(len(str(s.get("plain_text") or "").split()) for s in pool)
    if pool_words < 30 or not pool:
        return None

    white_text = " ".join(str(s.get("plain_text") or "").strip() for s in pool if str(s.get("plain_text") or "").strip())
    feats = extract_window_features(white_text, strip_latex=False, normalize_to_250w=False)

    # Compute median_mtld over ~180-250w locked prose chunks (or per-unit chunks) so long docs don't drift
    mtld_samples: list[float] = []
    chunk_buf: list[str] = []
    chunk_wc = 0
    for s in pool:
        pt = str(s.get("plain_text") or "").strip()
        if not pt:
            continue
        wc = len(pt.split())
        chunk_buf.append(pt)
        chunk_wc += wc
        if chunk_wc >= 180:
            cf = extract_window_features(" ".join(chunk_buf), strip_latex=False, normalize_to_250w=False)
            mtld_samples.append(_extract_feature_value(cf, "mtld", 0.0))
            chunk_buf = []
            chunk_wc = 0
    if chunk_buf and chunk_wc >= 45:
        cf = extract_window_features(" ".join(chunk_buf), strip_latex=False, normalize_to_250w=False)
        mtld_samples.append(_extract_feature_value(cf, "mtld", 0.0))

    whole_mtld = _extract_feature_value(feats, "mtld", 160.0)
    median_mtld = round(float(median(mtld_samples)), 2) if mtld_samples else round(whole_mtld, 2)

    fb_art, fb_of, fb_preps, fb_ratio = _fallback_article_prep_metrics(white_text)
    articles_per_1k = _extract_feature_value(feats, "articles_per_1k", -1.0)
    if articles_per_1k < 0.0:
        articles_per_1k = fb_art
    of_per_1k = _extract_feature_value(feats, "of_per_1k", -1.0)
    if of_per_1k < 0.0:
        of_per_1k = fb_of
    preps_per_1k = _extract_feature_value(feats, "preps_per_1k", -1.0)
    if preps_per_1k < 0.0:
        preps_per_1k = fb_preps
    prep_art_ratio = _extract_feature_value(feats, "prep_to_article_ratio", -1.0)
    if prep_art_ratio < 0.0:
        prep_art_ratio = fb_ratio

    return {
        "sentence_count": len(pool),
        "word_count": pool_words,
        "median_mtld": median_mtld,
        "mtld": round(whole_mtld, 2),
        "articles_per_1k": round(articles_per_1k, 2),
        "of_per_1k": round(of_per_1k, 2),
        "preps_per_1k": round(preps_per_1k, 2),
        "prep_art_ratio": round(prep_art_ratio, 3),
        "prep_to_article_ratio": round(prep_art_ratio, 3),
        "hyphen_stack_rate": round(_extract_feature_value(feats, "hyphen_stack_rate", 0.0), 2),
        "mean_sl": round(_extract_feature_value(feats, "mean_sl", 0.0), 2),
        "cv_sl": round(_extract_feature_value(feats, "cv_sl", 0.0), 4),
        "adj_delta_sl": round(_extract_feature_value(feats, "adj_delta_sl", 0.0), 2),
        "op_dom_pct": round(_extract_feature_value(feats, "op_dom_pct", 0.0), 2),
        "gen_op_pct": round(_extract_feature_value(feats, "gen_op_pct", 0.0), 2),
        "func_word_pct": round(_extract_feature_value(feats, "func_word_pct", 0.0), 2),
    }


def _unit_uses_sentence_per_line(u: dict[str, Any], usents: list[dict[str, Any]]) -> bool:
    """Detect whether a parsed source unit formats one sentence per line (ING-6)."""
    raw = str(u.get("raw_text", ""))
    if "\n" not in raw or len(usents) < 2:
        return False
    body = raw
    prefix = str(u.get("prefix", ""))
    suffix = str(u.get("suffix", ""))
    if prefix and body.startswith(prefix):
        body = body[len(prefix) :]
    if suffix and body.endswith(suffix):
        body = body[: -len(suffix)]

    cursor = 0
    nl_gaps = 0
    total_gaps = 0
    for idx in range(len(usents) - 1):
        s_cur = str(usents[idx].get("raw_text", ""))
        s_nxt = str(usents[idx + 1].get("raw_text", ""))
        pos_cur = body.find(s_cur, cursor)
        if pos_cur < 0:
            continue
        after_cur = pos_cur + len(s_cur)
        pos_nxt = body.find(s_nxt, after_cur)
        if pos_nxt < 0:
            continue
        gap = body[after_cur:pos_nxt]
        total_gaps += 1
        if "\n" in gap:
            nl_gaps += 1
        cursor = pos_nxt
    return total_gaps > 0 and (nl_gaps / total_gaps) >= 0.5


def _extract_canonical_seam_nouns(context_before: str, context_after: str, top_k: int = 12) -> list[str]:
    """Rule BB-3: Extract canonical domain terms from read-only locked neighbors for reuse across seams."""
    combined = f"{context_before} {context_after}".strip()
    if not combined:
        return []
    toks = re.findall(r"\b[A-Za-z][A-Za-z0-9\-_+]{3,}\b", combined)
    counts: Counter[str] = Counter()
    canon_form: dict[str, str] = {}
    for t in toks:
        low = t.lower()
        if low in STOP_WORDS or len(low) < 4:
            continue
        counts[low] += 1
        # Prefer mixed/uppercase acronym form if present
        if low not in canon_form or any(ch.isupper() for ch in t):
            canon_form[low] = t
    return [canon_form[k] for k, _ in counts.most_common(top_k)]


def create_rewrite_plan(
    source_path: str | Path,
    turnitin_path: str | Path | None = None,
    mode: str = "zero_ml",
    threshold: float = 0.42,
    hf_cache: str | Path | None = None,
    python_ml: str | Path | None = None,
    voice_policy: str = "third_person_strict",
    freeze_numbers: bool = True,
    freeze_terms: bool = True,
    extra_protected_terms: list[str] | None = None,
) -> dict[str, Any]:
    """Create a full Mode A (with Turnitin map/PDF) or Mode B (report-free offline) rewrite plan.

    Locks all clean/WHITE sentences via SHA-256, freezes protected tokens per editable span,
    attaches read-only context bridges and canonical seam nouns, and emits calibrated target bands.
    """
    src = Path(source_path)
    parsed_doc = parse_document(src)
    calib = load_calibrated_data()
    units_by_id = {u["unit_id"]: u for u in parsed_doc["units"]}

    # Assign per-sentence lock_status & label via Mode A or Mode B
    planning_mode = "mode_a_turnitin" if turnitin_path is not None else "mode_b_offline"
    turnitin_meta: dict[str, Any] | None = None
    mode_b_report: dict[str, Any] | None = None

    if turnitin_path is not None:
        tp = Path(turnitin_path)
        if tp.suffix.lower() == ".json":
            t_data = read_json(tp)
            # If already aligned to this exact source, reuse alignment directly; else align now
            if isinstance(t_data, dict) and t_data.get("source_alignment") and Path(
                t_data["source_alignment"].get("source_path", "")
            ).resolve() == src.resolve():
                alignment = t_data["source_alignment"]
                turnitin_meta = {
                    "report_path": str(tp),
                    "report_format": t_data.get("report_format"),
                    "metadata": t_data.get("metadata", {}),
                }
            else:
                manifest = ingest_turnitin_report(tp)
                alignment = align_turnitin_to_source(manifest, src)
                turnitin_meta = {
                    "report_path": str(tp),
                    "report_format": manifest.get("report_format"),
                    "metadata": manifest.get("metadata", {}),
                }
        else:
            manifest = ingest_turnitin_report(tp, source_path=src)
            if manifest.get("status") != "OK":
                return {
                    "schema_version": "prose_humanizer_plan_v1",
                    "status": manifest.get("status", "ERROR"),
                    "error_code": manifest.get("error_code"),
                    "message": manifest.get("message"),
                    "source_path": str(src),
                    "turnitin_report": manifest,
                }
            alignment = manifest["source_alignment"]
            turnitin_meta = {
                "report_path": str(tp),
                "report_format": manifest.get("report_format"),
                "metadata": manifest.get("metadata", {}),
            }

        sentences = alignment["sentences"]
        # Route any UNMATCHED_NEW sentences automatically through Mode B offline scorer!
        unit_mode_b_cache: dict[str, dict[str, Any]] = {}
        for s in sentences:
            if s.get("lock_status") == "UNMATCHED_NEW":
                uid = s["unit_id"]
                if uid not in unit_mode_b_cache:
                    u_plain = units_by_id[uid]["plain_text"]
                    unit_mode_b_cache[uid] = score_passage(u_plain, mode="zero_ml", strip_latex=False)
                sc = unit_mode_b_cache[uid]
                if sc["p_risk"] >= threshold or sc["features"]["paraphrase_spin"]["alert"]:
                    s["lock_status"] = "EDITABLE_AI_PARAPHRASED" if sc["features"]["paraphrase_spin"]["alert"] else "EDITABLE_MODE_B"
                    s["label"] = "PURPLE" if sc["features"]["paraphrase_spin"]["alert"] else "MODE_B_RISK"
                else:
                    s["lock_status"] = "LOCKED_NEW_CLEAN"
                    s["label"] = "WHITE"
                s["mode_b_p_risk"] = sc["p_risk"]
    else:
        # Mode B (no Turnitin report): run calibrated offline detector
        mode_b_report = detect_document(
            source_path=src,
            mode=mode,
            hf_cache=hf_cache,
            python_ml=python_ml,
            threshold=threshold,
        )
        para_score_map = {p["unit_id"]: p for p in mode_b_report["paragraph_scores"]}
        sentences = []
        for s in parsed_doc["sentences"]:
            ps = para_score_map.get(s["unit_id"])
            p_risk = float(ps["p_risk"]) if ps else 0.0
            spin_alert = bool(ps["spin_alert"]) if ps else False
            if spin_alert:
                lbl, lst = "PURPLE", "EDITABLE_AI_PARAPHRASED"
            elif p_risk >= threshold:
                lbl, lst = "MODE_B_RISK", "EDITABLE_MODE_B"
            else:
                lbl, lst = "WHITE", "LOCKED_CLEAN"
            sentences.append({
                **s,
                "label": lbl,
                "lock_status": lst,
                "mode_b_p_risk": p_risk,
                "spin_alert": spin_alert,
            })

    # Group sentences by unit and form contiguous editable spans (Rule BB-2, 1 span per packet!)
    sents_by_unit: dict[str, list[dict[str, Any]]] = {}
    sent_word_ranges: dict[str, tuple[int, int]] = {}
    locked_sent_ranges: list[tuple[str, int, int]] = []
    word_cursor = 0
    for s in sentences:
        sents_by_unit.setdefault(s["unit_id"], []).append(s)
        sw = max(1, len(str(s.get("plain_text") or "").split()))
        w_start = word_cursor
        w_end = word_cursor + sw
        word_cursor = w_end
        sid_key = str(s.get("sentence_id") or "")
        sent_word_ranges[sid_key] = (w_start, w_end)
        if str(s.get("lock_status", "")).startswith("LOCKED_"):
            locked_sent_ranges.append((sid_key, w_start, w_end))

    doc_white_profile = compute_document_white_profile(sentences, units_by_id=units_by_id)
    locks = build_clean_sentence_locks(sentences)
    packets: list[dict[str, Any]] = []
    span_counter = 0

    for u in parsed_doc["units"]:
        uid = u["unit_id"]
        usents = sents_by_unit.get(uid, [])
        if not usents:
            continue

        # Identify contiguous editable sentence runs inside this paragraph
        runs: list[tuple[int, int]] = []
        run_start: int | None = None
        for idx, s in enumerate(usents):
            is_editable = s["lock_status"].startswith("EDITABLE_")
            if is_editable and run_start is None:
                run_start = idx
            elif not is_editable and run_start is not None:
                runs.append((run_start, idx - 1))
                run_start = None
        if run_start is not None:
            runs.append((run_start, len(usents) - 1))

        for start_i, end_i in runs:
            span_counter += 1
            span_id = f"SPAN_{span_counter:03d}"
            span_sents = usents[start_i : end_i + 1]
            raw_span = " ".join(s["raw_text"] for s in span_sents)
            plain_span = " ".join(s["plain_text"] for s in span_sents)

            # Rule BB-1: Read-only 1-2 sentence locked context bridges before & after
            before_sents = usents[max(0, start_i - 2) : start_i]
            after_sents = usents[end_i + 1 : min(len(usents), end_i + 3)]
            ctx_before_plain = " ".join(s["plain_text"] for s in before_sents)
            ctx_after_plain = " ".join(s["plain_text"] for s in after_sents)
            ctx_before_raw = " ".join(s["raw_text"] for s in before_sents)
            ctx_after_raw = " ".join(s["raw_text"] for s in after_sents)

            # Rule BB-3: Canonical seam nouns from read-only locked neighbors
            seam_nouns = _extract_canonical_seam_nouns(ctx_before_plain, ctx_after_plain)

            # Reversible sentinel freezing on raw span
            frozen = freeze_protected_tokens(
                raw_span,
                extra_protected_terms=extra_protected_terms,
                freeze_numbers=freeze_numbers,
                freeze_terms=freeze_terms,
            )

            # Current stylometric & Mode B baseline for this span (anchored to doc_white_profile if available)
            span_score = _score_passage_with_profile(
                plain_span,
                mode="zero_ml",
                strip_latex=False,
                doc_white_profile=doc_white_profile,
            )

            # Rule BB-5: Detect whether >= 2 LOCKED_WHITE sentences share a 250w window with this span
            span_sids = {str(s.get("sentence_id") or "") for s in span_sents}
            first_w_start = sent_word_ranges.get(str(span_sents[0].get("sentence_id") or ""), (0, 0))[0]
            last_w_end = sent_word_ranges.get(str(span_sents[-1].get("sentence_id") or ""), (first_w_start, first_w_start))[1]
            adj_locked_ids = [
                lsid
                for lsid, lw_start, lw_end in locked_sent_ranges
                if lsid not in span_sids and lw_end > (first_w_start - 250) and lw_start < (last_w_end + 250)
            ]
            adjacent_locked_white_count = len(adj_locked_ids)
            adjacent_locked_white_bleed_risk = adjacent_locked_white_count >= 2

            priority_reason = (
                "AI_PARAPHRASED_PURPLE"
                if any(s["lock_status"] == "EDITABLE_AI_PARAPHRASED" for s in span_sents)
                else (
                    "SIMILARITY_MATCH"
                    if any(s["lock_status"] == "EDITABLE_SIMILARITY" for s in span_sents)
                    else ("TURNITIN_CYAN" if planning_mode == "mode_a_turnitin" else "MODE_B_HIGH_RISK")
                )
            )

            packets.append({
                "span_id": span_id,
                "unit_id": uid,
                "section": u["section"],
                "subsection": u["subsection"],
                "element_type": u["element_type"],
                "line_start": u["line_start"],
                "line_end": u["line_end"],
                "para_index": u.get("para_index"),
                "sentence_ids": [s["sentence_id"] for s in span_sents],
                "sentence_indices_in_unit": list(range(start_i, end_i + 1)),
                "sentence_count": len(span_sents),
                "word_count": len(plain_span.split()),
                "priority_reason": priority_reason,
                "context_before_locked_readonly": ctx_before_plain,
                "context_after_locked_readonly": ctx_after_plain,
                "context_before_raw_readonly": ctx_before_raw,
                "context_after_raw_readonly": ctx_after_raw,
                "canonical_seam_nouns": seam_nouns,
                "adjacent_locked_white_count": adjacent_locked_white_count,
                "adjacent_locked_white_sentence_ids": adj_locked_ids[:12],
                "adjacent_locked_white_bleed_risk": adjacent_locked_white_bleed_risk,
                "original_raw": raw_span,
                "original_plain": plain_span,
                "original_sha256": sha256_text(raw_span),
                "frozen_text": frozen["frozen_text"],
                "sentinel_map": frozen["sentinel_map"],
                "sentinel_counts": frozen["counts_by_kind"],
                "baseline_p_risk": span_score["p_risk"],
                "baseline_verdict": span_score["verdict"],
                "baseline_stylometry": span_score["features"]["stylometry"],
                "prescriptions": span_score["prescriptions"],
                "target_bands": calib["target_bands"],
                "voice_policy": voice_policy,
                "protected_terms": list(extra_protected_terms or []),
            })

    src_bytes = src.read_bytes()
    return {
        "schema_version": "prose_humanizer_plan_v1",
        "status": "OK",
        "engine_version": __version__,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "planning_mode": planning_mode,
        "source_path": str(src),
        "source_format": parsed_doc["format"],
        "source_sha256": sha256_bytes(src_bytes),
        "threshold": threshold,
        "voice_policy": voice_policy,
        "protected_terms": list(extra_protected_terms or []),
        "turnitin_metadata": turnitin_meta,
        "mode_b_summary": (
            {
                "mode_effective": mode_b_report["mode_effective"],
                "score_0_100": mode_b_report["score_0_100"],
                "verdict": mode_b_report["verdict"],
                "neural_status": mode_b_report["neural_status"],
            }
            if mode_b_report
            else None
        ),
        "summary": {
            "total_units": parsed_doc["total_units"],
            "total_sentences": len(sentences),
            "locked_clean_sentences": len(locks),
            "editable_span_packets": len(packets),
            "editable_sentences": sum(p["sentence_count"] for p in packets),
            "bb5_bleed_risk_spans": sum(1 for p in packets if p.get("adjacent_locked_white_bleed_risk")),
            "short_span_packing": False,
        },
        "document_white_profile": doc_white_profile,
        "target_bands": calib["target_bands"],
        "locks": locks,
        "structural_invariants": parsed_doc["structural_invariants"],
        "packets": packets,
        "offline_proxy_disclaimer": OFFLINE_PROXY_DISCLAIMER,
    }


def _normalize_candidates_payload(raw_candidates: Any) -> dict[str, list[str | dict[str, Any]]]:
    """Accept flexible candidate JSON layouts (both canonical engine & agent-contract schemas):
    1. `{"SPAN_001": "rewritten...", "SPAN_002": ["cand1", "cand2"]}`
    2. `{"SPAN_001": {"text": "..."} | {"frozen_rewrite": "..."}}`
    3. `{"spans": [{"span_id": "SPAN_001", "candidates": [{"candidate_id": "cand_a", "frozen_rewrite": "..."}]}]}`
       (`agents/structural-rewriter.md` contract)
    4. `{"spans": [{"span_id": "SPAN_001", "frozen_rewrite": "..."}]}` (`agents/voice-editor.md` contract)
    5. `{"candidates": [{"span_id": "SPAN_001", "candidate": "..."} | {"span_id": ..., "candidates": [...]}]}`
    6. `[{"span_id": "SPAN_001", "text": "..." | "frozen_rewrite": "..."}]`
    """
    out: dict[str, list[str | dict[str, Any]]] = {}

    if isinstance(raw_candidates, dict):
        if "candidates" in raw_candidates and isinstance(raw_candidates["candidates"], list):
            items = raw_candidates["candidates"]
        elif "spans" in raw_candidates and isinstance(raw_candidates["spans"], list):
            items = raw_candidates["spans"]
        else:
            for k, v in raw_candidates.items():
                if isinstance(v, list):
                    out[str(k)] = v
                elif isinstance(v, str):
                    out[str(k)] = [v]
                elif isinstance(v, dict) and ("text" in v or "frozen_rewrite" in v):
                    out[str(k)] = [v]
            return out
    elif isinstance(raw_candidates, list):
        items = raw_candidates
    else:
        raise ValueError("Unsupported candidates JSON payload format.")

    for item in items:
        if not isinstance(item, dict):
            continue
        sid = str(item.get("span_id", ""))
        if not sid:
            continue
        if "candidates" in item and isinstance(item["candidates"], list):
            out.setdefault(sid, []).extend(item["candidates"])
        elif "candidate" in item:
            out.setdefault(sid, []).append(item["candidate"])
        elif "frozen_rewrite" in item and item["frozen_rewrite"] is not None:
            cid = str(item.get("id") or item.get("candidate_id") or "cand_1")
            out.setdefault(sid, []).append({"id": cid, "text": item["frozen_rewrite"]})
        elif "text" in item and item["text"] is not None:
            cid = str(item.get("id") or item.get("candidate_id") or "cand_1")
            out.setdefault(sid, []).append({"id": cid, "text": item["text"]})
    return out


def verify_plan_candidates(
    plan: dict[str, Any],
    candidates_payload: Any,
    voice_policy: str | None = None,
) -> dict[str, Any]:
    """Run D1-D10 invariant gating + sentinel restoration + multi-candidate ranking across a plan."""
    cand_map = _normalize_candidates_payload(candidates_payload)
    effective_voice = voice_policy or plan.get("voice_policy", "third_person_strict")
    packets = plan.get("packets", [])

    # Document-wide ordinal ledger (D10 cross-span collision prevention)
    section_ledgers: dict[str, set[int]] = {}
    results: list[dict[str, Any]] = []
    passed_spans = 0
    failed_spans = 0
    skipped_spans = 0

    for pkt in packets:
        sid = pkt["span_id"]
        cands = cand_map.get(sid)
        if not cands:
            skipped_spans += 1
            results.append({
                "span_id": sid,
                "unit_id": pkt["unit_id"],
                "status": "NO_CANDIDATE_SUPPLIED",
                "passed": False,
                "selected_text": None,
            })
            continue

        sec = pkt.get("section", "Body")
        used_ords = section_ledgers.setdefault(sec, set())
        extra_terms = pkt.get("protected_terms") or plan.get("protected_terms") or None
        ranking = rank_candidates(
            original=pkt["original_raw"],
            candidates=cands,
            sentinel_map=pkt.get("sentinel_map"),
            voice_policy=effective_voice,
            context_before=pkt.get("context_before_locked_readonly", ""),
            context_after=pkt.get("context_after_locked_readonly", ""),
            document_enum_ledger={"used_discourse_ordinals": sorted(used_ords)},
            extra_protected_terms=extra_terms,
        )
        if ranking["has_passing_candidate"]:
            passed_spans += 1
            sel_txt = ranking["selected_text"] or ""
            m_lead = re.match(r"^\s*(Firstly|Secondly|Thirdly|Fourthly|Fifthly)\b", sel_txt)
            if m_lead:
                ord_val = {"firstly": 1, "secondly": 2, "thirdly": 3, "fourthly": 4, "fifthly": 5}[m_lead.group(1).lower()]
                used_ords.add(ord_val)
            status = "PASS"
        else:
            failed_spans += 1
            status = "FAIL"

        results.append({
            "span_id": sid,
            "unit_id": pkt["unit_id"],
            "section": sec,
            "status": status,
            "passed": ranking["has_passing_candidate"],
            "selected_candidate_id": ranking["selected_candidate_id"],
            "selected_text": ranking["selected_text"],
            "passing_count": ranking["passing_count"],
            "total_candidates": ranking["total_candidates"],
            "ranked_candidates": ranking["ranked_candidates"],
        })

    all_supplied_passed = (failed_spans == 0) and (passed_spans > 0 or len(packets) == 0)
    return {
        "schema_version": "prose_humanizer_verify_v1",
        "ok": all_supplied_passed,
        "plan_source_path": plan.get("source_path"),
        "plan_source_sha256": plan.get("source_sha256"),
        "summary": {
            "total_plan_spans": len(packets),
            "passed_spans": passed_spans,
            "failed_spans": failed_spans,
            "skipped_spans": skipped_spans,
        },
        "span_results": results,
    }


def apply_verified_patches(
    source_path: str | Path,
    plan: dict[str, Any],
    verify_report: dict[str, Any],
    out_path: str | Path,
    receipt_path: str | Path | None = None,
    allow_partial: bool = False,
) -> dict[str, Any]:
    """Apply ONLY verified passing rewrites atomically to `.tex`/`.md`/`.docx`/`.txt`,
    verify 100% SHA-256 clean-sentence lock retention & 0 unresolved sentinels, and emit audit receipt.
    """
    src = Path(source_path)
    out = Path(out_path)
    src_bytes = src.read_bytes()
    src_sha = sha256_bytes(src_bytes)

    if plan.get("source_sha256") and plan["source_sha256"] != src_sha:
        raise ValueError(
            f"Source file SHA-256 mismatch vs plan (`{src_sha[:12]}` != `{plan['source_sha256'][:12]}`). "
            "Re-run `plan` against the current source file before applying."
        )

    verified_by_span = {
        r["span_id"]: r
        for r in verify_report.get("span_results", [])
        if r.get("passed") and r.get("selected_text") is not None
    }
    failed_spans = [
        r["span_id"]
        for r in verify_report.get("span_results", [])
        if r.get("status") == "FAIL"
    ]
    if failed_spans and not allow_partial:
        raise ValueError(
            f"Refusing to apply patch: {len(failed_spans)} span(s) failed D1-D10 invariant gates: {failed_spans}"
        )

    parsed_src = parse_document(src)
    doc_fmt = parsed_src["format"]

    # Map packets by unit_id
    packets_by_unit: dict[str, list[dict[str, Any]]] = {}
    for pkt in plan.get("packets", []):
        if pkt["span_id"] in verified_by_span:
            packets_by_unit.setdefault(pkt["unit_id"], []).append(pkt)

    sents_by_unit: dict[str, list[dict[str, Any]]] = {}
    for s in parsed_src["sentences"]:
        sents_by_unit.setdefault(s["unit_id"], []).append(s)

    # Detect document-level sentence-per-line convention for 1-sentence units (ING-6)
    multi_sent_units = [
        u for u in parsed_src["units"]
        if len(sents_by_unit.get(u["unit_id"], [])) >= 2 and u.get("element_type") in {"body_paragraph", "abstract", "paragraph", "text"}
    ]
    doc_sent_per_line_count = sum(
        1 for u in multi_sent_units if _unit_uses_sentence_per_line(u, sents_by_unit.get(u["unit_id"], []))
    )
    doc_uses_sent_per_line = (
        doc_fmt != "docx"
        and len(multi_sent_units) > 0
        and (doc_sent_per_line_count / len(multi_sent_units)) >= 0.6
    )

    # Reconstruct ONLY units that have verified span replacements; untouched sentences use exact raw_text
    unit_replacements: dict[str, dict[str, Any]] = {}
    applied_span_ids: list[str] = []

    for u in parsed_src["units"]:
        uid = u["unit_id"]
        u_pkts = packets_by_unit.get(uid)
        if not u_pkts:
            continue
        usents = sents_by_unit.get(uid, [])
        use_nl_sep = (
            doc_fmt != "docx"
            and (
                _unit_uses_sentence_per_line(u, usents)
                or (len(usents) == 1 and doc_uses_sent_per_line and u.get("element_type") in {"body_paragraph", "abstract", "paragraph", "text"})
            )
        )
        line_sep = "\r\n" if "\r\n" in str(u.get("raw_text", "")) else "\n"

        # Map sentence start index -> (end_index, selected_text, span_id)
        span_by_start: dict[int, tuple[int, str, str]] = {}
        for pkt in u_pkts:
            idxs = pkt["sentence_indices_in_unit"]
            sel = verified_by_span[pkt["span_id"]]["selected_text"]
            if SENTINEL_RE.search(sel) or "⟦" in sel or "⟧" in sel:
                raise ValueError(f"Unresolved sentinel detected in selected text for {pkt['span_id']}")
            span_by_start[idxs[0]] = (idxs[-1], sel, pkt["span_id"])

        rebuilt_parts: list[str] = []
        i = 0
        while i < len(usents):
            if i in span_by_start:
                end_i, sel_txt, sid = span_by_start[i]
                cleaned_sel = sel_txt.strip()
                if use_nl_sep:
                    if "\n" in cleaned_sel:
                        sel_lines = [ln.strip() for ln in cleaned_sel.splitlines() if ln.strip()]
                        rebuilt_parts.append(line_sep.join(sel_lines))
                    else:
                        split_sel = split_sentences(cleaned_sel, latex_aware=(doc_fmt == "latex")) or [cleaned_sel]
                        rebuilt_parts.append(line_sep.join(s_part.strip() for s_part in split_sel if s_part.strip()))
                else:
                    rebuilt_parts.append(cleaned_sel)
                applied_span_ids.append(sid)
                i = end_i + 1
            else:
                # Untouched / LOCKED_CLEAN sentence stays 100% verbatim!
                rebuilt_parts.append(usents[i]["raw_text"])
                i += 1

        new_body = (line_sep if use_nl_sep else " ").join(rebuilt_parts)
        new_raw = u["prefix"] + new_body + u["suffix"]
        unit_replacements[uid] = {
            "unit": u,
            "new_raw": new_raw,
        }

    # Write patched output atomically according to format
    docx_patch_info: dict[str, Any] | None = None
    if doc_fmt == "docx":
        para_map = {
            rep["unit"]["para_index"]: rep["new_raw"]
            for rep in unit_replacements.values()
            if rep["unit"].get("para_index") is not None
        }
        docx_patch_info = patch_docx_paragraphs(src, out, para_map)
        out_plain_check = "\n".join(u["raw_text"] for u in parse_document(out)["units"])
    else:
        orig_text = read_text_utf8(src)
        lines = orig_text.splitlines(keepends=True)
        # Apply replacements from bottom to top so line indices never shift
        sorted_reps = sorted(
            unit_replacements.values(),
            key=lambda r: r["unit"]["line_start"],
            reverse=True,
        )
        for rep in sorted_reps:
            u = rep["unit"]
            ls = u["line_start"] - 1
            le = u["line_end"]  # slice end (exclusive)
            # Preserve original trailing newline style of the replaced block
            trailing_nl = ""
            if le > 0 and le <= len(lines):
                last_ln = lines[le - 1]
                if last_ln.endswith("\r\n"):
                    trailing_nl = "\r\n"
                elif last_ln.endswith("\n"):
                    trailing_nl = "\n"
            lines[ls:le] = [rep["new_raw"] + trailing_nl]
        patched_text = "".join(lines)
        atomic_write_text(out, patched_text)
        out_plain_check = patched_text

    # Mandatory post-patch verification!
    unresolved_count = len(SENTINEL_RE.findall(out_plain_check)) + out_plain_check.count("⟦") + out_plain_check.count("⟧")
    after_doc = parse_document(out)
    lock_check = verify_clean_sentence_locks(after_doc, plan.get("locks", []), mode="raw")

    # Structural invariant check (tables, equations, citations, refs, OMML)
    struct_ok = True
    struct_diffs: list[str] = []
    before_struct = plan.get("structural_invariants", {})
    after_struct = after_doc.get("structural_invariants", {})
    if doc_fmt == "latex":
        for key in (
            "tabular_digests",
            "equation_digests",
            "algorithm_digests",
            "includegraphics",
            "cite_first_appearance",
            "labels",
            "refs",
            "eqrefs",
        ):
            if before_struct.get(key) != after_struct.get(key):
                struct_ok = False
                struct_diffs.append(f"latex_structural_mismatch:{key}")
    elif doc_fmt == "docx":
        if docx_patch_info and not docx_patch_info.get("ok"):
            struct_ok = False
            struct_diffs.append("docx_table_or_omath_mismatch")
    elif doc_fmt == "markdown":
        for key in ("code_block_digests", "table_digests"):
            if before_struct.get(key) != after_struct.get(key):
                struct_ok = False
                struct_diffs.append(f"markdown_structural_mismatch:{key}")

    all_ok = lock_check["ok"] and (unresolved_count == 0) and struct_ok
    out_sha = sha256_bytes(out.read_bytes())

    receipt = {
        "schema_version": "prose_humanizer_receipt_v1",
        "ok": all_ok,
        "engine_version": __version__,
        "applied_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_path": str(src),
        "source_sha256": src_sha,
        "patched_path": str(out),
        "patched_sha256": out_sha,
        "document_format": doc_fmt,
        "applied_span_count": len(applied_span_ids),
        "applied_span_ids": applied_span_ids,
        "unresolved_sentinel_count": unresolved_count,
        "clean_sentence_lock_verification": lock_check,
        "structural_invariants_ok": struct_ok,
        "structural_diffs": struct_diffs,
        "docx_patch_info": docx_patch_info,
    }

    if receipt_path is not None:
        atomic_write_json(receipt_path, receipt)

    return receipt
