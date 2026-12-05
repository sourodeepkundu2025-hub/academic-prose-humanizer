"""Calibrated Mode B Offline Risk Detector (`Tier1_ZeroML_AntiGoodhart_13f` + optional `Tier3_Hybrid_18f`).

Computes Walter-compatible + richer academic prose risk diagnostics completely offline:
- Channel 1 (mandatory, pure stdlib, <10 ms): exact LOMO-calibrated `Tier1_ZeroML_AntiGoodhart_13f`
- Dedicated Paraphrase-Spin / Turnitin-Purple Alert Detector (catches Turnitin AIR-1 spin where
  pure neural small-LM detectors fail at 8.3% recall)
- Optional Channel 2 (`--mode hybrid`): local offline CPU neural backend (`gpt2` + `distilgpt2` +
  `fakespot-roberta`) blended strictly capped at `<= 25%` (`0.75 * p_tier1 + 0.25 * p_tier3`),
  with guaranteed graceful fallback to `zero_ml` if unavailable.
"""

from __future__ import annotations

import math
from pathlib import Path
import re
from typing import Any

from prose_humanizer import OFFLINE_PROXY_DISCLAIMER
from prose_humanizer.features import extract_window_features, load_calibrated_data
from prose_humanizer.locks_and_freeze import (
    is_latex_text,
    parse_document,
    split_sentences,
    strip_latex_to_plain,
)
from prose_humanizer.neural_oracle import score_texts_neural

_EMPIRICAL_ANCHOR_RE = re.compile(
    r"\b(?:Table|Tab\.|Figure|Fig\.|Equation|Eq\.|Algorithm|Section|Sec\.|REF)\b|"
    r"\b(?:n|p|r|F|t|z)\s*(?:=|<=|>=|<|>)\s*[-+]?(?:\d|\.)",
    re.IGNORECASE,
)


def _sigmoid(x: float) -> float:
    if x >= 0.0:
        return 1.0 / (1.0 + math.exp(-min(x, 60.0)))
    e = math.exp(max(x, -60.0))
    return e / (1.0 + e)


def _linear_logistic_score(
    feature_values: dict[str, float],
    model_cfg: dict[str, Any],
) -> tuple[float, dict[str, float]]:
    """Compute calibrated logistic probability and per-feature logit contributions."""
    feats = model_cfg["features"]
    weights = model_cfg["weights"]
    means = model_cfg["scaler_mean"]
    scales = model_cfg["scaler_scale"]
    intercept = float(model_cfg["intercept"])

    logit = intercept
    contribs: dict[str, float] = {}
    for idx, fname in enumerate(feats):
        val = float(feature_values.get(fname, 0.0))
        mu = float(means[idx])
        sc = float(scales[idx]) if float(scales[idx]) != 0.0 else 1.0
        z = (val - mu) / sc
        c = float(weights[fname]) * z
        logit += c
        contribs[fname] = round(c, 4)

    return _sigmoid(logit), contribs


def _verdict_from_risk(
    p_risk: float,
    spin_alert: bool,
    thresholds: dict[str, float],
) -> str:
    if spin_alert:
        return "likely_ai_paraphrased"
    if p_risk < float(thresholds.get("white_clean_max", 0.35)):
        return "likely_human"
    if p_risk < float(thresholds.get("moderate_risk_default", 0.42)):
        return "borderline"
    return "likely_ai"


def _risk_tier(p_risk: float, thresholds: dict[str, float]) -> str:
    if p_risk < float(thresholds.get("white_clean_max", 0.35)):
        return "WHITE_CLEAN"
    if p_risk < float(thresholds.get("moderate_risk_default", 0.42)):
        return "LOW_WATCH"
    if p_risk < float(thresholds.get("high_risk_min", 0.58)):
        return "MODERATE_RISK"
    return "HIGH_RISK"


def build_rewrite_prescriptions(feat_bundle: dict[str, Any], p_risk: float) -> list[dict[str, Any]]:
    """Generate concrete, operator-mapped target prescriptions for a prose span."""
    calib = load_calibrated_data()
    bands = calib["target_bands"]
    t1 = feat_bundle.get("tier1_13f", {})
    sty = feat_bundle.get("stylometry", {})
    ais = feat_bundle.get("aisigns_and_kobak", {})
    spin = feat_bundle.get("paraphrase_spin", {})
    voice = feat_bundle.get("voice_checks", {})

    rx: list[dict[str, Any]] = []

    if spin.get("alert"):
        rx.append({
            "operator": "DE_SPIN_PURPLE",
            "priority": "critical",
            "current": f"spin_score={spin.get('spin_score_0_100')}",
            "target": "0 QuillBot clefts, uniform US/UK spelling, direct canonical facts",
            "action": (
                "Remove QuillBot cleft/purposive shells, normalize UK/US spelling inconsistency, "
                "and rebuild from direct empirical claims rather than synonym-spun clauses."
            ),
            "evidence": spin.get("signals", []),
        })

    if t1.get("uniq_cont", 0.0) > bands["uniq_cont_250w_max"]:
        rx.append({
            "operator": "OP-1_TERMINOLOGY_CONSOLIDATION",
            "priority": "high",
            "current": f"uniq_cont_250w={t1['uniq_cont']:.1f}",
            "target": f"<= {bands['uniq_cont_250w_max']:.0f} (MTLD {bands['mtld'][0]:.0f}-{bands['mtld'][1]:.0f})",
            "action": "Eliminate synonym cycling; reuse canonical domain nouns consistently across sentences.",
        })

    func_pct = sty.get("func_word_pct", 28.0)
    if func_pct < bands["func_word_pct"][0]:
        rx.append({
            "operator": "OP-1_COMPOUND_UNPACKING",
            "priority": "high",
            "current": f"func_word_pct={func_pct:.1f}%, MTLD={sty.get('mtld', 0.0):.1f}",
            "target": f"func_word_pct {bands['func_word_pct'][0]:.0f}-{bands['func_word_pct'][1]:.0f}%, MTLD {bands['mtld'][0]:.0f}-{bands['mtld'][1]:.0f}",
            "action": "Unpack >=3-token telegraphic noun stacks with natural analytic prepositions/articles (of/for/in/with/the) without de-hyphenating registered technical compounds.",
        })

    cv = sty.get("cv_sl", 0.4)
    n_sents = feat_bundle.get("n_sents", 1)
    if n_sents >= 3 and cv < bands["sentence_length_cv"][0]:
        rx.append({
            "operator": "OP-2_BURSTINESS_SHAPING",
            "priority": "high",
            "current": f"CV={cv:.3f}, IQR={sty.get('iqr_sl', 0.0):.1f}w, mean={sty.get('mean_sl', 0.0):.1f}w",
            "target": f"CV {bands['sentence_length_cv'][0]}-{bands['sentence_length_cv'][1]}, IQR {bands['sentence_length_iqr'][0]:.0f}-{bands['sentence_length_iqr'][1]:.0f}w, max <= {bands['sentence_length_max']}w",
            "action": "Vary sentence rhythm by pairing crisp 10-16w anchor claims with structured 28-40w analytical sentences; avoid uniform 20-26w cadence and staccato <15w chopping.",
        })

    if sty.get("max_sl", 0) > bands["sentence_length_max"]:
        rx.append({
            "operator": "OP-2_SPLIT_RUNON",
            "priority": "high",
            "current": f"max_sl={sty['max_sl']}w",
            "target": f"<= {bands['sentence_length_max']}w",
            "action": "Split over-long run-on sentences at clean clause boundaries without losing clauses or numbers.",
        })

    if n_sents >= 2 and sty.get("mean_sl", 22.0) < 15.5:
        rx.append({
            "operator": "OP-2_REPAIR_STACCATO_CHOP",
            "priority": "high",
            "current": f"mean_sl={sty['mean_sl']:.1f}w",
            "target": f"{bands['sentence_length_mean'][0]:.0f}-{bands['sentence_length_mean'][1]:.0f}w",
            "action": "Merge choppy staccato fragments into natural academic clauses (prevents staccato-chop backfire).",
        })

    pass_pct = sty.get("passive_pct", 20.0)
    if n_sents >= 3 and pass_pct < 10.0:
        rx.append({
            "operator": "OP-3_VOICE_REBALANCING",
            "priority": "medium",
            "current": f"passive_pct={pass_pct:.1f}%",
            "target": f"{bands['passive_pct'][0]:.0f}-{bands['passive_pct'][1]:.0f}%",
            "action": "Reintroduce selective natural academic passive and copular predicates to break active-only telegraphic cadence.",
        })

    if t1.get("gen_op_pct", 0.0) > bands["gen_op_pct_band"][1] or (
        n_sents >= 4 and sty.get("opener_entropy_bits", 2.5) < bands["opener_entropy_min_bits"]
    ):
        rx.append({
            "operator": "OP-5_OPENER_DIVERSIFICATION",
            "priority": "medium",
            "current": f"gen_op_pct={t1.get('gen_op_pct', 0.0):.1f}%, op_dom_pct={t1.get('op_dom_pct', 0.0):.1f}%, op_ent={sty.get('opener_entropy_bits', 0.0):.2f}b",
            "target": f"gen_op_pct {bands['gen_op_pct_band'][0]:.0f}-{bands['gen_op_pct_band'][1]:.0f}%, op_dom_pct >= {bands['op_dom_pct_min']:.0f}%, op_ent >= {bands['opener_entropy_min_bits']}b",
            "action": "Replace repetitive generic openers (The/This/These/It/They) with domain-term, method, or empirical-anchor subjects.",
        })

    if t1.get("anti_100w", 0.0) > 0.45 or t1.get("tri_100w", 0.0) > 1.4:
        rx.append({
            "operator": "OP-4_CLAUSE_REREALIZATION",
            "priority": "medium",
            "current": f"anti_100w={t1.get('anti_100w', 0.0):.2f}, tri_100w={t1.get('tri_100w', 0.0):.2f}",
            "target": "anti_100w <= 0.30, tri_100w <= 1.0, 3g-Jaccard 0.15-0.30",
            "action": "Restructure balanced antithesis ('whereas/rather than/not only...but also') and compulsive three-item lists at the clause-tree level.",
        })

    if ais.get("kobak_hits") or ais.get("superficial_ing_count", 0) > 0 or ais.get("copula_avoidance_count", 0) > 0 or ais.get("didactic_opener_count", 0) > 0:
        rx.append({
            "operator": "OP-7_WP_AISIGNS_KOBAK_CLEANUP",
            "priority": "medium",
            "current": (
                f"kobak={ais.get('kobak_hits', [])[:5]}, ing={ais.get('superficial_ing_count', 0)}, "
                f"copula={ais.get('copula_avoidance_count', 0)}, didactic={ais.get('didactic_opener_count', 0)}"
            ),
            "target": "0 Kobak excess buzzwords, 0 superficial trailing -ing clauses, 0 didactic openers",
            "action": "Replace inflated LLM buzzwords, copula-avoidance verbs, and tacked-on '-ing' commentary with direct technical predicates.",
        })

    if voice.get("prose_emdash_count", 0) > 0 or voice.get("spaced_hyphen_count", 0) > 0:
        rx.append({
            "operator": "OP-6_PUNCTUATION_HYGIENE",
            "priority": "high",
            "current": f"emdash={voice.get('prose_emdash_count', 0)}, spaced_hyphen={voice.get('spaced_hyphen_count', 0)}",
            "target": "0 prose em-dashes, 0 spaced hyphens",
            "action": "Replace prose em-dashes and spaced hyphens with commas, parentheses, colons, or semicolons.",
        })

    if not rx and p_risk >= 0.42:
        rx.append({
            "operator": "OP-4_CLAUSE_REREALIZATION",
            "priority": "medium",
            "current": f"p_risk={p_risk:.3f}",
            "target": "p_risk < 0.35, 3g-Jaccard 0.15-0.30",
            "action": "Re-realize clause topology (subject/object assignment and subordination) while preserving all frozen numbers, citations, and canonical domain nouns.",
        })

    return rx


def score_passage(
    text: str,
    mode: str = "zero_ml",
    neural_features: dict[str, float] | None = None,
    strip_latex: bool = False,
    normalize_to_250w: bool = True,
) -> dict[str, Any]:
    """Score a single passage/window using Tier1_ZeroML_AntiGoodhart_13f (+ optional capped Tier3 hybrid)."""
    calib = load_calibrated_data()
    thresholds = calib["thresholds"]
    t1_cfg = calib["models"]["tier1_zeroml_antigoodhart_13f"]
    t3_cfg = calib["models"]["tier3_hybrid_antigoodhart_18f"]

    effective_strip = strip_latex or is_latex_text(text)
    feat_bundle = extract_window_features(
        text,
        strip_latex=effective_strip,
        normalize_to_250w=normalize_to_250w,
    )
    p_tier1, contribs_t1 = _linear_logistic_score(feat_bundle["tier1_13f"], t1_cfg)

    p_tier3: float | None = None
    p_final = p_tier1
    effective_model = t1_cfg["model_name"]

    if mode == "hybrid" and neural_features is not None:
        merged = {**neural_features, **feat_bundle["tier1_13f"]}
        p_tier3, _ = _linear_logistic_score(merged, t3_cfg)
        w1 = float(t3_cfg.get("hybrid_tier1_weight", 0.75))
        w3 = float(t3_cfg.get("hybrid_tier3_weight", 0.25))
        # Enforce strict <=25% neural blend ceiling
        w3 = min(w3, 0.25)
        w1 = 1.0 - w3
        p_final = w1 * p_tier1 + w3 * p_tier3
        effective_model = f"{t1_cfg['model_name']}+{t3_cfg['model_name']}(cap25)"

    spin_alert = bool(feat_bundle["paraphrase_spin"]["alert"])
    verdict = _verdict_from_risk(p_final, spin_alert, thresholds)
    tier = _risk_tier(p_final, thresholds)

    top_drivers = [
        {"feature": k, "logit_contrib": v}
        for k, v in sorted(contribs_t1.items(), key=lambda kv: -kv[1])[:4]
    ]
    prescriptions = build_rewrite_prescriptions(feat_bundle, p_final)

    return {
        "p_risk": round(p_final, 4),
        "p_tier1": round(p_tier1, 4),
        "p_tier3": round(p_tier3, 4) if p_tier3 is not None else None,
        "score_0_100": round(p_final * 100.0, 2),
        "human_score_0_100": round((1.0 - p_final) * 100.0, 2),
        "verdict": verdict,
        "risk_tier": tier,
        "model": effective_model,
        "top_ai_risk_drivers": top_drivers,
        "features": feat_bundle,
        "prescriptions": prescriptions,
    }


def _build_sliding_windows_from_text(plain_text: str, window_words: int = 250, stride_words: int = 100) -> list[dict[str, Any]]:
    words = plain_text.split()
    n = len(words)
    if n == 0:
        return []
    if n <= window_words:
        return [{"window_id": "W001", "word_start": 0, "word_end": n, "text": plain_text}]

    windows: list[dict[str, Any]] = []
    wid = 0
    for st in range(0, n, stride_words):
        end = min(n, st + window_words)
        if end - st < 80 and windows:
            break
        wid += 1
        windows.append({
            "window_id": f"W{wid:03d}",
            "word_start": st,
            "word_end": end,
            "text": " ".join(words[st:end]),
        })
        if end >= n:
            break
    return windows


def _score_sentence_entry(
    sent_text: str,
    para_p_risk: float,
    doc_mixed_uk_us: bool,
    thresholds: dict[str, float],
) -> dict[str, Any]:
    """Compute calibrated sentence-level AI risk (0-100), human probability, label, and plain-English reasons."""
    fb = extract_window_features(sent_text, strip_latex=False, normalize_to_250w=False)
    n_words = int(fb.get("n_words", 0))
    t1 = fb.get("tier1_13f", {})
    sty = fb.get("stylometry", {})
    ais = fb.get("aisigns_and_kobak", {})
    spin = fb.get("paraphrase_spin", {})
    voice = fb.get("voice_checks", {})

    ai_boost = 0.0
    human_credit = 0.0
    ai_reasons: list[str] = []
    human_reasons: list[str] = []

    # --- Explicit AI / Paraphrase-Spin Evidence ---
    kobak_hits = ais.get("kobak_hits", [])
    if kobak_hits:
        ai_boost += min(0.40, 0.16 * len(kobak_hits))
        ai_reasons.append(f"AI-overrepresented vocabulary ({', '.join(kobak_hits[:4])})")

    cleft_hits = spin.get("quillbot_cleft_hits", [])
    if cleft_hits:
        ai_boost += min(0.42, 0.24 * len(cleft_hits))
        ai_reasons.append(f"Paraphrase-spin shell ('{cleft_hits[0]}')")

    if ais.get("superficial_ing_count", 0) > 0:
        ai_boost += 0.18
        ai_reasons.append("Superficial trailing '-ing' commentary")

    if ais.get("copula_avoidance_count", 0) > 0:
        ai_boost += 0.16
        ai_reasons.append("Copula-avoidance cliché")

    if ais.get("didactic_opener_count", 0) > 0:
        ai_boost += 0.18
        ai_reasons.append("Didactic meta-commentary opener")

    if ais.get("negative_parallelism_count", 0) > 0:
        ai_boost += 0.12
        ai_reasons.append("Formulaic negative parallelism")

    if ais.get("empty_filler_count", 0) > 0:
        ai_boost += 0.08
        ai_reasons.append("Wordy filler phrasing")

    if voice.get("prose_emdash_count", 0) > 0 or voice.get("spaced_hyphen_count", 0) > 0:
        ai_boost += 0.12
        ai_reasons.append("Prose dash punctuation marker")

    if spin.get("mixed_uk_us") or (doc_mixed_uk_us and spin.get("uk_hits")):
        ai_boost += 0.10
        ai_reasons.append("Mixed UK/US spelling signal")

    func_pct = float(sty.get("func_word_pct", 28.0))
    if n_words >= 12 and func_pct < 22.0:
        ai_boost += 0.14
        ai_reasons.append(f"Compressed telegraphic phrasing (function words {func_pct:.1f}%)")

    nums_100w = float(t1.get("nums_100w", 0.0))
    math_100w = float(t1.get("math_100w", 0.0))
    if float(t1.get("gen_op_pct", 0.0)) >= 50.0 and nums_100w == 0.0 and math_100w == 0.0:
        ai_boost += 0.07
        ai_reasons.append("Generic subject opener without quantitative anchor")

    if float(t1.get("anti_100w", 0.0)) > 0.0 or float(t1.get("tri_100w", 0.0)) > 0.0:
        ai_boost += 0.08
        ai_reasons.append("Balanced antithesis or three-item tricolon cadence")

    if n_words > 45:
        ai_boost += 0.08
        ai_reasons.append(f"Overlong run-on sentence ({n_words} words)")

    # --- Authentic Human Scholarly Evidence ---
    if nums_100w >= 4.0:
        human_credit += 0.14
        human_reasons.append("Grounded in specific quantitative measurements")

    if math_100w > 0.0:
        human_credit += 0.12
        human_reasons.append("Contains formal mathematical or statistical notation")

    if float(t1.get("op_dom_pct", 0.0)) >= 50.0 or float(t1.get("acronyms_pct", 0.0)) >= 4.0:
        human_credit += 0.08
        human_reasons.append("Anchored in specific domain terminology")

    if n_words >= 10 and 25.0 <= func_pct <= 36.0 and ai_boost < 0.15:
        human_credit += 0.10
        human_reasons.append("Natural analytic function-word balance")

    if float(sty.get("passive_pct", 0.0)) > 0.0 and ai_boost < 0.15:
        human_credit += 0.06
        human_reasons.append("Natural scholarly passive construction")

    if _EMPIRICAL_ANCHOR_RE.search(sent_text):
        human_credit += 0.08
        human_reasons.append("Direct empirical cross-reference or statistical anchor")

    sent_intrinsic = max(0.03, min(0.97, 0.38 + ai_boost - human_credit))
    # Give direct sentence-level evidence stronger weight when explicit tells or strong human anchors appear
    para_w = 0.18 if (ai_boost >= 0.30 or human_credit >= 0.26) else 0.32
    sent_p = max(0.02, min(0.98, para_w * para_p_risk + (1.0 - para_w) * sent_intrinsic))

    sent_spin = bool(cleft_hits) or (bool(kobak_hits) and (bool(spin.get("uk_hits")) or ais.get("superficial_ing_count", 0) > 0))
    label = _verdict_from_risk(sent_p, sent_spin, thresholds)

    ai_risk_100 = round(sent_p * 100.0, 2)
    human_prob_100 = round(100.0 - ai_risk_100, 2)

    if ai_reasons and label in ("likely_ai", "likely_ai_paraphrased", "borderline"):
        reasons = ai_reasons[:4]
    elif human_reasons and label == "likely_human":
        reasons = human_reasons[:4]
    elif ai_reasons:
        reasons = ai_reasons[:3] + human_reasons[:1]
    elif human_reasons:
        reasons = human_reasons[:3]
    else:
        reasons = ["Neutral academic prose structure"]

    return {
        "ai_risk_0_100": ai_risk_100,
        "human_prob_0_100": human_prob_100,
        "label": label,
        "reasons": reasons,
    }


def _find_sentence_span(ref_text: str, sent_text: str, cursor: int) -> tuple[int, int]:
    """Locate `[start, end]` offsets for `sent_text` inside `ref_text` monotonically from `cursor`."""
    pos = ref_text.find(sent_text, cursor)
    if pos >= 0:
        return pos, pos + len(sent_text)
    ws_pat = re.sub(r"\s+", r"\\s+", re.escape(sent_text.strip()))
    if ws_pat:
        m = re.search(ws_pat, ref_text[cursor:])
        if m:
            return cursor + m.start(), cursor + m.end()
    # Fallback: locate without cursor constraint (still valid non-negative bounds)
    pos_any = ref_text.find(sent_text)
    if pos_any >= 0:
        return pos_any, pos_any + len(sent_text)
    safe_start = min(max(0, cursor), len(ref_text))
    safe_end = min(len(ref_text), safe_start + len(sent_text))
    return safe_start, safe_end


def _build_confidence_summary(
    overall_p: float,
    human_prob_0_100: float,
    any_spin: bool,
    sentence_scores: list[dict[str, Any]],
    threshold: float,
) -> str:
    n_total = len(sentence_scores)
    if n_total == 0:
        return "No prose detected to evaluate."
    thresh_100 = threshold * 100.0
    n_flagged = sum(
        1
        for s in sentence_scores
        if s["ai_risk_0_100"] >= thresh_100 or s["label"] == "likely_ai_paraphrased"
    )
    if any_spin:
        return (
            f"Paraphrase-spin signals detected ({human_prob_0_100:.1f}% human-like): "
            f"{n_flagged} of {n_total} sentence(s) show elevated AI-paraphrase or lexical-spin markers."
        )
    if overall_p < 0.35:
        return (
            f"High confidence that this passage reads like authentic human scholarly prose "
            f"({human_prob_0_100:.1f}% human-like across {n_total} sentence(s))."
        )
    if overall_p < 0.42:
        return (
            f"Moderate-to-high human prose confidence ({human_prob_0_100:.1f}% human-like across "
            f"{n_total} sentence(s)), with {n_flagged} borderline sentence(s) worth reviewing."
        )
    if overall_p < 0.58:
        return (
            f"Elevated AI-compression signals detected in {n_flagged} of {n_total} sentence(s) "
            f"({human_prob_0_100:.1f}% human-like). Targeted structural revision is recommended."
        )
    return (
        f"Strong AI-compression signature detected ({human_prob_0_100:.1f}% human-like; "
        f"{n_flagged} of {n_total} sentence(s) flagged). Multi-operator structural humanization is recommended."
    )


def detect_document(
    text: str | None = None,
    source_path: str | Path | None = None,
    mode: str = "zero_ml",
    hf_cache: str | Path | None = None,
    python_ml: str | Path | None = None,
    threshold: float = 0.42,
) -> dict[str, Any]:
    """Run full Mode B offline detection on a raw string or `.tex`/`.md`/`.docx`/`.txt` document.

    Emits Walter-compatible + richer JSON containing:
    `score_0_100`, `human_probability_0_100`, `confidence_summary`, `verdict`,
    `paragraph_scores`, `sentence_scores`, `most_ai_sentences`, `most_human_sentences`,
    `high_risk_spans`, `spin_alerts`, `stylometric_profile`, `rewrite_prescriptions`,
    and `offline_proxy_disclaimer`.
    """
    raw_input: str | None = None
    if source_path is not None:
        parsed = parse_document(source_path)
        para_records = [
            {
                "unit_id": u["unit_id"],
                "section": u["section"],
                "subsection": u["subsection"],
                "element_type": u["element_type"],
                "line_start": u["line_start"],
                "line_end": u["line_end"],
                "plain_text": u["plain_text"],
                "word_count": u["word_count"],
            }
            for u in parsed["units"]
        ]
        full_plain = "\n\n".join(u["plain_text"] for u in para_records)
        doc_format = parsed["format"]
    else:
        raw = text or ""
        raw_input = raw
        is_tex = is_latex_text(raw)
        chunks = [p.strip() for p in re.split(r"\n\s*\n+", raw.strip()) if p.strip()]
        para_records = []
        for idx, ch in enumerate(chunks, start=1):
            plain = strip_latex_to_plain(ch) if is_tex else re.sub(r"\s+", " ", ch).strip()
            wc = len(plain.split())
            if wc > 0:
                para_records.append({
                    "unit_id": f"U{idx:03d}",
                    "section": "Body",
                    "subsection": "Body",
                    "element_type": "body_paragraph",
                    "line_start": idx,
                    "line_end": idx,
                    "plain_text": plain,
                    "word_count": wc,
                })
        full_plain = "\n\n".join(u["plain_text"] for u in para_records)
        doc_format = "latex" if is_tex else "text"

    windows = _build_sliding_windows_from_text(full_plain, window_words=250, stride_words=100)

    # Optional Channel 2: neural scoring (with guaranteed graceful fallback!)
    neural_status: dict[str, Any] = {
        "requested": mode == "hybrid",
        "used": False,
        "backend": "none",
        "fallback_reason": None,
    }
    win_neural: list[dict[str, float] | None] = [None] * len(windows)
    para_neural: list[dict[str, float] | None] = [None] * len(para_records)
    effective_mode = "zero_ml"

    if mode == "hybrid":
        # Score sliding windows + paragraphs >= 40 words in one batched call to avoid repeated model loads
        scoreable_para_indices = [i for i, p in enumerate(para_records) if p["word_count"] >= 40]
        batch_texts = [w["text"] for w in windows] + [para_records[i]["plain_text"] for i in scoreable_para_indices]
        nres = score_texts_neural(batch_texts, hf_cache=hf_cache, python_ml=python_ml)
        if nres.get("available") and len(nres.get("features", [])) == len(batch_texts):
            feats_all = nres["features"]
            win_neural = feats_all[: len(windows)]
            for pos, p_i in enumerate(scoreable_para_indices):
                para_neural[p_i] = feats_all[len(windows) + pos]
            effective_mode = "hybrid"
            neural_status = {
                "requested": True,
                "used": True,
                "backend": nres.get("backend"),
                "hf_cache": nres.get("hf_cache"),
                "python_ml": nres.get("python_ml"),
                "fallback_reason": None,
            }
        else:
            neural_status = {
                "requested": True,
                "used": False,
                "backend": nres.get("backend", "none"),
                "fallback_reason": nres.get("fallback_reason", "neural_unavailable"),
            }

    # Score 250w windows
    window_scores: list[dict[str, Any]] = []
    for idx, w in enumerate(windows):
        sc = score_passage(
            w["text"],
            mode=effective_mode,
            neural_features=win_neural[idx],
            strip_latex=False,
            normalize_to_250w=True,
        )
        window_scores.append({
            "window_id": w["window_id"],
            "word_start": w["word_start"],
            "word_end": w["word_end"],
            "p_risk": sc["p_risk"],
            "p_tier1": sc["p_tier1"],
            "p_tier3": sc["p_tier3"],
            "score_0_100": sc["score_0_100"],
            "verdict": sc["verdict"],
            "risk_tier": sc["risk_tier"],
            "spin_alert": sc["features"]["paraphrase_spin"]["alert"],
            "top_ai_risk_drivers": sc["top_ai_risk_drivers"],
        })

    # Score paragraphs
    paragraph_scores: list[dict[str, Any]] = []
    high_risk_spans: list[dict[str, Any]] = []
    spin_alerts: list[dict[str, Any]] = []
    rewrite_prescriptions: list[dict[str, Any]] = []

    for idx, p in enumerate(para_records):
        sc = score_passage(
            p["plain_text"],
            mode=effective_mode,
            neural_features=para_neural[idx],
            strip_latex=False,
            normalize_to_250w=True,
        )
        p_spin = sc["features"]["paraphrase_spin"]
        entry = {
            "unit_id": p["unit_id"],
            "section": p["section"],
            "subsection": p["subsection"],
            "element_type": p["element_type"],
            "line_start": p["line_start"],
            "line_end": p["line_end"],
            "word_count": p["word_count"],
            "p_risk": sc["p_risk"],
            "p_tier1": sc["p_tier1"],
            "p_tier3": sc["p_tier3"],
            "score_0_100": sc["score_0_100"],
            "verdict": sc["verdict"],
            "risk_tier": sc["risk_tier"],
            "spin_alert": p_spin["alert"],
            "spin_score_0_100": p_spin["spin_score_0_100"],
            "top_ai_risk_drivers": sc["top_ai_risk_drivers"],
            "stylometry": sc["features"]["stylometry"],
            "preview": p["plain_text"][:160],
        }
        paragraph_scores.append(entry)

        if p_spin["alert"]:
            spin_alerts.append({
                "unit_id": p["unit_id"],
                "section": p["section"],
                "spin_score_0_100": p_spin["spin_score_0_100"],
                "signals": p_spin["signals"],
                "preview": p["plain_text"][:160],
            })

        if sc["p_risk"] >= threshold or p_spin["alert"]:
            high_risk_spans.append({
                "unit_id": p["unit_id"],
                "section": p["section"],
                "line_start": p["line_start"],
                "line_end": p["line_end"],
                "p_risk": sc["p_risk"],
                "score_0_100": sc["score_0_100"],
                "verdict": sc["verdict"],
                "risk_tier": sc["risk_tier"],
                "spin_alert": p_spin["alert"],
                "top_ai_risk_drivers": sc["top_ai_risk_drivers"],
                "preview": p["plain_text"][:180],
            })
            rewrite_prescriptions.append({
                "unit_id": p["unit_id"],
                "section": p["section"],
                "p_risk": sc["p_risk"],
                "verdict": sc["verdict"],
                "actions": sc["prescriptions"],
            })

    # Overall document score: mean of 250w windows if present, else word-weighted paragraph mean
    if window_scores:
        overall_p = sum(w["p_risk"] for w in window_scores) / len(window_scores)
    elif paragraph_scores:
        tot_w = sum(max(1, p["word_count"]) for p in paragraph_scores)
        overall_p = sum(p["p_risk"] * max(1, p["word_count"]) for p in paragraph_scores) / tot_w
    else:
        overall_p = 0.0

    # Document-wide stylometric profile
    doc_feats = extract_window_features(full_plain, strip_latex=False, normalize_to_250w=False)
    doc_spin = doc_feats["paraphrase_spin"]
    any_spin = bool(spin_alerts) or bool(doc_spin["alert"])

    calib = load_calibrated_data()
    overall_verdict = _verdict_from_risk(overall_p, any_spin, calib["thresholds"])
    score_100 = round(overall_p * 100.0, 2)
    human_prob_100 = round(100.0 - score_100, 2)

    # Sentence-level risk scoring, character offsets, and ranked Most-AI / Most-Human cards
    offset_ref = raw_input if (raw_input is not None and doc_format != "latex") else full_plain
    offset_cursor = 0
    sentence_scores: list[dict[str, Any]] = []
    sent_global_idx = 0
    doc_mixed_uk_us = bool(doc_spin.get("mixed_uk_us"))

    for p, p_entry in zip(para_records, paragraph_scores):
        p_sents = split_sentences(p["plain_text"], latex_aware=False)
        for s_txt in p_sents:
            st_off, en_off = _find_sentence_span(offset_ref, s_txt, offset_cursor)
            offset_cursor = max(offset_cursor, en_off)
            s_eval = _score_sentence_entry(
                s_txt,
                para_p_risk=float(p_entry["p_risk"]),
                doc_mixed_uk_us=doc_mixed_uk_us,
                thresholds=calib["thresholds"],
            )
            sentence_scores.append({
                "index": sent_global_idx,
                "sentence_id": f"S{sent_global_idx + 1:04d}",
                "unit_id": p["unit_id"],
                "text": s_txt,
                "start": st_off,
                "end": en_off,
                "char_start": st_off,
                "char_end": en_off,
                "ai_risk_0_100": s_eval["ai_risk_0_100"],
                "human_prob_0_100": s_eval["human_prob_0_100"],
                "human_score_0_100": s_eval["human_prob_0_100"],
                "label": s_eval["label"],
                "verdict": s_eval["label"],
                "reasons": s_eval["reasons"],
                "signals": s_eval["reasons"],
            })
            sent_global_idx += 1

    eligible_sents = [s for s in sentence_scores if len(s["text"].split()) >= 4] or sentence_scores
    most_ai_sentences = [
        {
            "index": s["index"],
            "sentence_id": s["sentence_id"],
            "unit_id": s["unit_id"],
            "text": s["text"],
            "start": s["start"],
            "end": s["end"],
            "char_start": s["char_start"],
            "char_end": s["char_end"],
            "ai_risk_0_100": s["ai_risk_0_100"],
            "human_prob_0_100": s["human_prob_0_100"],
            "label": s["label"],
            "reasons": s["reasons"],
        }
        for s in sorted(eligible_sents, key=lambda x: (-x["ai_risk_0_100"], x["index"]))[:5]
    ]
    most_human_sentences = [
        {
            "index": s["index"],
            "sentence_id": s["sentence_id"],
            "unit_id": s["unit_id"],
            "text": s["text"],
            "start": s["start"],
            "end": s["end"],
            "char_start": s["char_start"],
            "char_end": s["char_end"],
            "ai_risk_0_100": s["ai_risk_0_100"],
            "human_prob_0_100": s["human_prob_0_100"],
            "label": s["label"],
            "reasons": s["reasons"],
        }
        for s in sorted(eligible_sents, key=lambda x: (-x["human_prob_0_100"], x["index"]))[:5]
    ]
    confidence_summary = _build_confidence_summary(
        overall_p,
        human_prob_100,
        any_spin,
        sentence_scores,
        threshold,
    )

    return {
        "schema_version": "prose_humanizer_detect_v1",
        "source_path": str(source_path) if source_path else None,
        "document_format": doc_format,
        "mode_requested": mode,
        "mode_effective": effective_mode,
        "neural_status": neural_status,
        "threshold": threshold,
        "score_0_100": score_100,
        "human_score_0_100": human_prob_100,
        "human_probability_0_100": human_prob_100,
        "confidence_summary": confidence_summary,
        "p_risk": round(overall_p, 4),
        "verdict": overall_verdict,
        "risk_tier": _risk_tier(overall_p, calib["thresholds"]),
        "flagged_paragraph_count": len(high_risk_spans),
        "total_paragraph_count": len(paragraph_scores),
        "window_scores": window_scores,
        "paragraph_scores": paragraph_scores,
        "sentence_scores": sentence_scores,
        "most_ai_sentences": most_ai_sentences,
        "most_human_sentences": most_human_sentences,
        "high_risk_spans": high_risk_spans,
        "spin_alerts": spin_alerts,
        "stylometric_profile": {
            "n_words": doc_feats["n_words"],
            "n_sents": doc_feats["n_sents"],
            "stylometry": doc_feats["stylometry"],
            "aisigns_and_kobak": doc_feats["aisigns_and_kobak"],
            "paraphrase_spin": doc_spin,
            "voice_checks": doc_feats["voice_checks"],
            "target_bands": calib["target_bands"],
        },
        "rewrite_prescriptions": rewrite_prescriptions,
        "offline_proxy_disclaimer": OFFLINE_PROXY_DISCLAIMER,
    }
