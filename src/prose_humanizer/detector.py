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

_BOILERPLATE_SECTION_RE = re.compile(
    r"\b(?:acknowledg(?:e)?ments?|author\s+contributions?|funding|competing\s+interests?|"
    r"conflicts?\s+of\s+interest|ethics(?:\s+(?:approval|statement|declarations?))?|"
    r"correspondence|additional\s+information|declarations?)\b",
    re.IGNORECASE,
)

_BOILERPLATE_TEXT_RE = re.compile(
    r"(?:\bthe\s+authors?\s+(?:acknowledge|thank|declare\s+no\s+(?:competing|conflict))|"
    r"\bno\s+competing\s+(?:financial\s+or\s+non-financial\s+)?interests\b|"
    r"\bno\s+conflicts?\s+of\s+interest\b|"
    r"\bthis\s+(?:research|study|work)\s+(?:received\s+no\s+(?:external|specific)\s+funding|was\s+(?:funded|supported)\s+by)\b|"
    r"\bcorrespondence\s+and\s+requests\s+for\s+materials\s+should\s+be\s+addressed\b|"
    r"\bsupplementary\s+information\s+accompanies\s+this\s+(?:paper|manuscript|article)\b|"
    r"\bboth\s+authors\s+(?:reviewed|read)\s+and\s+approved\s+the\s+final\s+manuscript\b|"
    r"\ball\s+authors\s+(?:reviewed|read)\s+and\s+approved\s+the\s+final\s+manuscript\b|"
    r"^[A-Z]\.(?:\s*[A-Z]\.)+\s+(?:conceived|designed|supervised|performed|drafted|wrote)\b|"
    r"\b(?:institutional\s+review\s+board|ethics\s+(?:committee|approval)|informed\s+consent\s+was\s+obtained)\b)",
    re.IGNORECASE,
)

_SATURATED_DOMAIN_CREDIT_FEATURES = frozenset({"math_100w", "nums_100w", "op_dom_pct"})


def _is_boilerplate_declaration(plain_text: str, section: str | None = None, n_words: int | None = None) -> bool:
    """Return True for standard back-matter scholarly declarations (Acknowledgements, Funding,
    Competing interests, Author contributions, Ethics, Correspondence, Additional information)."""
    if section and _BOILERPLATE_SECTION_RE.search(section):
        return True
    wc = n_words if n_words is not None else len(plain_text.split())
    if wc <= 140 and _BOILERPLATE_TEXT_RE.search(plain_text.strip()):
        return True
    return False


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


def _linear_logistic_score_saturated(
    feature_values: dict[str, float],
    model_cfg: dict[str, Any],
    sat_scale: float = 1.5,
    logit_floor: float = -1.2,
) -> float:
    """Domain-shift-stabilized Tier-1 probability with soft `tanh(z/1.5)` saturation on
    negative credit from `math_100w`, `nums_100w`, and `op_dom_pct` and logit floor `-1.2`."""
    feats = model_cfg["features"]
    weights = model_cfg["weights"]
    means = model_cfg["scaler_mean"]
    scales = model_cfg["scaler_scale"]
    logit = float(model_cfg["intercept"])

    for idx, fname in enumerate(feats):
        val = float(feature_values.get(fname, 0.0))
        mu = float(means[idx])
        sc = float(scales[idx]) if float(scales[idx]) != 0.0 else 1.0
        z = (val - mu) / sc
        w = float(weights[fname])
        c = w * z
        if fname in _SATURATED_DOMAIN_CREDIT_FEATURES and c < 0.0:
            c = w * (sat_scale * math.tanh(z / sat_scale))
        logit += c

    return _sigmoid(max(logit_floor, logit))


def _resolve_mtld_anchor(
    doc_white_profile: dict[str, Any] | None,
    guard_cfg: dict[str, Any],
) -> float:
    th = guard_cfg.get("thresholds", {})
    default_anchor = float(th.get("mtld_default_anchor", 200.0))
    if isinstance(doc_white_profile, dict):
        w_mtld = doc_white_profile.get("median_mtld")
        if w_mtld is None:
            w_mtld = doc_white_profile.get("mtld")
        if w_mtld is not None:
            margin = float(th.get("mtld_white_margin", 35.0))
            floor_val = float(th.get("mtld_white_floor", 155.0))
            return max(floor_val, float(w_mtld) + margin)
    return default_anchor


def _compute_anti_compression_channel(
    feat_bundle: dict[str, Any],
    guard_cfg: dict[str, Any],
    doc_white_profile: dict[str, Any] | None = None,
) -> tuple[float, list[str], bool]:
    """Compute Channel 1B (`AntiCompression_Guard_v31`) probability and triggered compression flags.

    Returns `(p_comp, compression_flags, prose_eligible)`.
    """
    n_words = int(feat_bundle.get("n_words", 0))
    n_sents = int(feat_bundle.get("n_sents", 0))
    t1 = feat_bundle.get("tier1_13f", {})
    sty = feat_bundle.get("stylometry", {})
    math_100w = float(t1.get("math_100w", 0.0))

    min_words = int(guard_cfg.get("prose_gate_min_words", 40))
    max_math = float(guard_cfg.get("prose_gate_max_math_100w", 4.5))
    taper_start = float(guard_cfg.get("math_taper_start_100w", 2.5))

    if n_words < min_words or math_100w > max_math:
        return 0.0, [], False

    th = guard_cfg.get("thresholds", {})
    wt = guard_cfg.get("weights", {})

    art = float(feat_bundle.get("articles_per_1k", sty.get("articles_per_1k", 45.0)))
    par = float(feat_bundle.get("prep_to_article_ratio", sty.get("prep_to_article_ratio", 2.4)))
    hyph = float(feat_bundle.get("hyphen_stack_rate", sty.get("hyphen_stack_rate", 40.0)))
    mwlen = float(feat_bundle.get("mean_word_len", sty.get("mean_word_len", 5.3)))
    adj = float(feat_bundle.get("adj_delta_sl", sty.get("adj_delta_sl", 12.0)))
    symm = float(feat_bundle.get("symmetric_parallelism_100w", sty.get("symmetric_parallelism_100w", 0.0)))
    mtld = float(sty.get("mtld", 150.0))
    mattr40 = float(sty.get("mattr40", 0.90))
    cv_sl = float(sty.get("cv_sl", 0.42))
    gen_op = float(t1.get("gen_op_pct", 10.0))
    op_dom = float(t1.get("op_dom_pct", 15.0))

    mtld_anchor = _resolve_mtld_anchor(doc_white_profile, guard_cfg)
    z = float(guard_cfg.get("intercept", -2.15))
    flags: list[str] = []

    # 1. Article starvation vs natural article density credit
    art_target = float(th.get("articles_per_1k_target", 42.0))
    art_flag = float(th.get("articles_per_1k_flag", 38.0))
    art_credit_min = float(th.get("articles_per_1k_credit_min", 46.0))
    if art < art_target:
        z += float(wt.get("article_starvation", 0.95)) * min(2.5, (art_target - art) / 14.0)
        if art < art_flag:
            flags.append(f"ARTICLE_STARVATION({art:.1f}/1k)")
    elif art >= art_credit_min and par <= 2.6:
        z += float(wt.get("article_credit", -0.40)) * min(1.5, (art - art_credit_min) / 14.0)

    # 2. Preposition-to-article ratio (single-feature AUROC > 0.91 on post-rewrite Turnitin corpora)
    par_target = float(th.get("prep_to_article_ratio_target", 2.8))
    par_flag = float(th.get("prep_to_article_ratio_flag", 3.0))
    par_credit_max = float(th.get("prep_to_article_ratio_credit_max", 2.4))
    if par > par_target:
        z += float(wt.get("prep_art_ratio", 1.25)) * min(3.0, (par - par_target) / 1.35)
        if par > par_flag:
            flags.append(f"PREP_ARTICLE_IMBALANCE({par:.2f})")
    elif par < par_credit_max and art >= 40.0:
        z += float(wt.get("prep_art_credit", -0.35)) * min(1.5, (par_credit_max - par) / 0.8)

    # 3. Hyphenated modifier stacking
    hyph_target = float(th.get("hyphen_stack_target", 55.0))
    hyph_flag = float(th.get("hyphen_stack_flag", 60.0))
    if hyph > hyph_target:
        z += float(wt.get("hyphen_stack", 0.50)) * min(2.0, (hyph - hyph_target) / 22.0)
        if hyph > hyph_flag:
            flags.append(f"HYPHEN_MODIFIER_STACK({hyph:.1f}/1k)")

    # 4. Lexical density (MATTR-40 & adaptive WHITE-anchored MTLD)
    mattr_target = float(th.get("mattr40_target", 0.925))
    if mattr40 > mattr_target:
        z += float(wt.get("mattr40", 0.35)) * min(1.8, (mattr40 - mattr_target) / 0.025)
    if mtld > mtld_anchor:
        z += float(wt.get("mtld", 0.40)) * min(1.8, (mtld - mtld_anchor) / 45.0)
        if mtld > mtld_anchor + 10.0:
            flags.append(f"HIGH_LEXICAL_DENSITY(MTLD={mtld:.1f}>{mtld_anchor:.0f})")

    # 5. Mean word length compression
    mwlen_target = float(th.get("mean_word_len_target", 5.65))
    if mwlen > mwlen_target:
        z += float(wt.get("mean_word_len", 0.35)) * min(1.8, (mwlen - mwlen_target) / 0.40)

    # 6. U-shaped anti-Goodhart opener penalty (catches BOTH gen_op=0% over-hacking AND gen_op>22% spam)
    gen_lo = float(th.get("gen_op_low_min", 2.0))
    gen_hi = float(th.get("gen_op_high_max", 22.0))
    op_dom_hi = float(th.get("op_dom_high_max", 32.0))
    if n_sents >= 3:
        if gen_op < gen_lo and (op_dom > 28.0 or art < 40.0):
            z += float(wt.get("gen_op_zero_goodhart", 0.35))
            flags.append(f"OPENER_GOODHART_ZERO_GEN(gen={gen_op:.1f}%)")
        elif gen_op > gen_hi:
            z += float(wt.get("gen_op_high", 0.40)) * min(2.0, (gen_op - gen_hi) / 18.0)
            if gen_op > 25.0:
                flags.append(f"OPENER_GENERIC_OVERUSE({gen_op:.1f}%)")
        if op_dom > op_dom_hi:
            z += float(wt.get("op_dom_high", 0.55)) * min(2.0, (op_dom - op_dom_hi) / 15.0)
            flags.append(f"OPENER_DOMAIN_STACK({op_dom:.1f}%)")
    elif n_sents == 2 and op_dom >= 50.0 and art < 36.0:
        z += 0.35
        flags.append(f"OPENER_DOMAIN_STACK({op_dom:.1f}%)")

    # 7. Flat sentence cadence (`adj_delta_sl` & `cv_sl`)
    adj_min = float(th.get("adj_delta_sl_min", 11.0))
    cv_min = float(th.get("cv_sl_min", 0.36))
    if n_sents >= 3:
        if adj < adj_min:
            z += float(wt.get("adj_delta_sl", 0.35)) * min(1.8, (adj_min - adj) / 4.0)
        if cv_sl < cv_min:
            z += float(wt.get("cv_sl", 0.45)) * min(1.8, (cv_min - cv_sl) / 0.12)
        if adj < 10.0 or cv_sl < cv_min:
            flags.append(f"FLAT_CADENCE(CV={cv_sl:.2f},adj={adj:.1f}w)")

    # 8. Symmetric parallelism (OP-4b target)
    if symm > 0.0:
        z += min(0.85, float(wt.get("symmetric_parallelism", 0.55)) * (1.0 + symm))
        flags.append(f"SYMMETRIC_PARALLELISM({symm:.2f}/100w)")

    p_comp_raw = _sigmoid(z)
    if math_100w <= taper_start:
        taper = 1.0
    else:
        taper = max(0.0, (max_math - math_100w) / max(max_math - taper_start, 1e-6))
    p_comp = p_comp_raw * taper
    return p_comp, flags, True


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


def build_rewrite_prescriptions(
    feat_bundle: dict[str, Any],
    p_risk: float,
    doc_white_profile: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Generate concrete, operator-mapped V3.1 target prescriptions for a prose span."""
    calib = load_calibrated_data()
    bands = calib["target_bands"]
    guard_cfg = calib["models"].get("anti_compression_guard_v31", {})
    t1 = feat_bundle.get("tier1_13f", {})
    sty = feat_bundle.get("stylometry", {})
    ais = feat_bundle.get("aisigns_and_kobak", {})
    spin = feat_bundle.get("paraphrase_spin", {})
    voice = feat_bundle.get("voice_checks", {})

    n_words = int(feat_bundle.get("n_words", 0))
    n_sents = int(feat_bundle.get("n_sents", 1))
    math_100w = float(t1.get("math_100w", 0.0))
    mtld_anchor = _resolve_mtld_anchor(doc_white_profile, guard_cfg)
    mtld_target_str = (
        f"<= {mtld_anchor:.0f} (WHITE-anchored)"
        if isinstance(doc_white_profile, dict) and (doc_white_profile.get("median_mtld") or doc_white_profile.get("mtld"))
        else f"{bands['mtld'][0]:.0f}-{bands['mtld'][1]:.0f}"
    )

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

    # V3.1 OP-1b: Article + analytic `of` restoration & non-protected hyphen unwinding
    art_1k = float(feat_bundle.get("articles_per_1k", sty.get("articles_per_1k", 45.0)))
    of_1k = float(feat_bundle.get("of_per_1k", sty.get("of_per_1k", 12.0)))
    par_ratio = float(feat_bundle.get("prep_to_article_ratio", sty.get("prep_to_article_ratio", 2.4)))
    hyph_1k = float(feat_bundle.get("hyphen_stack_rate", sty.get("hyphen_stack_rate", 45.0)))
    art_min = float(bands.get("articles_per_1k_min", 42.0))
    par_max = float(bands.get("prep_to_article_ratio_max", 2.8))
    hyph_max = float(bands.get("hyphen_stack_max_per_1k", 55.0))
    if n_words >= 20 and math_100w <= 4.5 and (art_1k < art_min or par_ratio > par_max or hyph_1k > hyph_max):
        rx.append({
            "operator": "OP-1b",
            "priority": "high",
            "current": f"articles_per_1k={art_1k:.1f}, prep/art={par_ratio:.2f}, of_per_1k={of_1k:.1f}, hyphen_1k={hyph_1k:.1f}",
            "target": f"articles_per_1k >= {art_min:.0f}, prep_to_article_ratio <= {par_max:.1f}, of_per_1k >= 12, hyphen_1k <= {hyph_max:.0f}",
            "action": (
                "Restore natural definite/indefinite articles (the/a/an) and analytic 'of'/'that'/'which' clauses; "
                "unwind non-protected hyphenated modifier stacks while keeping frozen technical compounds verbatim; "
                "allow +8%..+18% analytic expansion when prose is telegraphic."
            ),
        })

    if t1.get("uniq_cont", 0.0) > bands["uniq_cont_250w_max"]:
        rx.append({
            "operator": "OP-1_TERMINOLOGY_CONSOLIDATION",
            "priority": "high",
            "current": f"uniq_cont_250w={t1['uniq_cont']:.1f}",
            "target": f"<= {bands['uniq_cont_250w_max']:.0f} (MTLD {mtld_target_str})",
            "action": "Eliminate synonym cycling; reuse canonical domain nouns consistently across sentences.",
        })

    func_pct = sty.get("func_word_pct", 28.0)
    if func_pct < bands["func_word_pct"][0]:
        rx.append({
            "operator": "OP-1_COMPOUND_UNPACKING",
            "priority": "high",
            "current": f"func_word_pct={func_pct:.1f}%, MTLD={sty.get('mtld', 0.0):.1f}",
            "target": f"func_word_pct {bands['func_word_pct'][0]:.0f}-{bands['func_word_pct'][1]:.0f}%, MTLD {mtld_target_str}",
            "action": "Unpack >=3-token telegraphic noun stacks with natural articles and analytic prepositions (the/a/of/for/in/with) without de-hyphenating registered technical compounds.",
        })

    cv = sty.get("cv_sl", 0.4)
    adj_d = float(feat_bundle.get("adj_delta_sl", sty.get("adj_delta_sl", 12.0)))
    if n_sents >= 3 and (cv < bands["sentence_length_cv"][0] or adj_d < float(bands.get("adjacent_delta_min", 10.0))):
        rx.append({
            "operator": "OP-2_BURSTINESS_SHAPING",
            "priority": "high",
            "current": f"CV={cv:.3f}, adj_delta={adj_d:.1f}w, IQR={sty.get('iqr_sl', 0.0):.1f}w, mean={sty.get('mean_sl', 0.0):.1f}w",
            "target": f"CV {bands['sentence_length_cv'][0]}-{bands['sentence_length_cv'][1]}, adj_delta >= {bands.get('adjacent_delta_min', 10.0):.0f}w, IQR {bands['sentence_length_iqr'][0]:.0f}-{bands['sentence_length_iqr'][1]:.0f}w, max <= {bands['sentence_length_max']}w",
            "action": "Vary sentence rhythm by pairing crisp 10-16w anchor claims with structured 28-38w analytical sentences; avoid uniform 20-26w cadence and staccato <15w chopping.",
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

    # V3.1 Fixed OP-5: anti-Goodhart opener balance (`gen_op 5-15%`, `op_dom <= 30%`, NEVER crush `gen_op` to 0%!)
    gen_op = float(t1.get("gen_op_pct", 0.0))
    op_dom = float(t1.get("op_dom_pct", 0.0))
    op_dom_max = float(bands.get("op_dom_pct_max", 30.0))
    gen_lo, gen_hi = float(bands["gen_op_pct_band"][0]), float(bands["gen_op_pct_band"][1])
    if (
        gen_op > gen_hi
        or (n_sents >= 3 and op_dom > op_dom_max)
        or (n_sents >= 3 and gen_op < 2.0 and (op_dom > 25.0 or art_1k < 40.0))
        or (n_sents >= 4 and sty.get("opener_entropy_bits", 2.5) < bands["opener_entropy_min_bits"])
    ):
        rx.append({
            "operator": "OP-5",
            "priority": "medium",
            "current": f"gen_op_pct={gen_op:.1f}%, op_dom_pct={op_dom:.1f}%, op_ent={sty.get('opener_entropy_bits', 0.0):.2f}b",
            "target": f"gen_op_pct {gen_lo:.0f}-{gen_hi:.0f}% (never crush to 0%), op_dom_pct <= {op_dom_max:.0f}%, op_ent >= {bands['opener_entropy_min_bits']}b",
            "action": (
                "Maintain natural definite-NP openers ('The ...', 'A ...', 'In the ...') at 5-15% without crushing "
                "gen_op to 0%, and cap bare-acronym/domain-stack openers at <= 30%."
            ),
        })

    # V3.1 OP-4b: Symmetric parallelism demolition
    symm_100w = float(feat_bundle.get("symmetric_parallelism_100w", sty.get("symmetric_parallelism_100w", 0.0)))
    if symm_100w > 0.0:
        rx.append({
            "operator": "OP-4b",
            "priority": "high",
            "current": f"symmetric_parallelism_100w={symm_100w:.2f}",
            "target": "0 mirrored 'despite ...ing / while ...ing', 'without ... and ... without', or balanced ';' clause pairs",
            "action": "Demolish symmetric mirrored clauses into asymmetric sentences with distinct grammatical roles.",
        })

    if t1.get("anti_100w", 0.0) > 0.45 or t1.get("tri_100w", 0.0) > 1.4:
        rx.append({
            "operator": "OP-4_CLAUSE_REREALIZATION",
            "priority": "medium",
            "current": f"anti_100w={t1.get('anti_100w', 0.0):.2f}, tri_100w={t1.get('tri_100w', 0.0):.2f}",
            "target": "anti_100w <= 0.30, tri_100w <= 1.0, 3g-Jaccard 0.15-0.30",
            "action": "Restructure balanced antithesis ('whereas/rather than/not only...but also') and compulsive three-item lists at the clause-tree level.",
        })

    # V3.1 OP-9: Discourse re-anchoring & clause-order inversion
    if p_risk >= 0.35 and (n_words >= 35 or n_sents >= 2):
        rx.append({
            "operator": "OP-9",
            "priority": "high" if p_risk >= 0.42 else "medium",
            "current": f"p_risk={p_risk:.3f}, n_sents={n_sents}, adj_delta={adj_d:.1f}w",
            "target": "SeqRatio <= 0.56, content_order_concordance <= 0.70, 3g-Jaccard <= 0.25",
            "action": (
                "Perform discourse-level re-anchoring and clause-order inversion: invert cause/effect, "
                "method/finding, or sentence order across the span instead of in-place left-to-right paraphrasing."
            ),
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
            "operator": "OP-9",
            "priority": "medium",
            "current": f"p_risk={p_risk:.3f}",
            "target": "p_risk < 0.35, SeqRatio <= 0.56, 3g-Jaccard 0.15-0.30",
            "action": "Re-realize clause topology and invert discourse order while preserving all frozen numbers, citations, and canonical domain nouns.",
        })

    return rx


def score_passage(
    text: str,
    mode: str = "zero_ml",
    neural_features: dict[str, float] | None = None,
    strip_latex: bool = False,
    normalize_to_250w: bool = True,
    doc_white_profile: dict[str, Any] | None = None,
    section: str | None = None,
) -> dict[str, Any]:
    """Score a single passage/window using V3.1 dual-channel scoring
    (`Tier1_ZeroML_AntiGoodhart_13f` + `AntiCompression_Guard_v31` + optional capped `Tier3_Hybrid_18f`)."""
    calib = load_calibrated_data()
    thresholds = calib["thresholds"]
    t1_cfg = calib["models"]["tier1_zeroml_antigoodhart_13f"]
    t3_cfg = calib["models"]["tier3_hybrid_antigoodhart_18f"]
    guard_cfg = calib["models"].get("anti_compression_guard_v31", {})

    effective_strip = strip_latex or is_latex_text(text)
    plain_for_check = strip_latex_to_plain(text) if effective_strip else re.sub(r"\s+", " ", text).strip()
    feat_bundle = extract_window_features(
        text,
        strip_latex=effective_strip,
        normalize_to_250w=normalize_to_250w,
    )
    p_tier1, contribs_t1 = _linear_logistic_score(feat_bundle["tier1_13f"], t1_cfg)

    spin_alert = bool(feat_bundle["paraphrase_spin"]["alert"])
    kobak_100w = float(feat_bundle.get("aisigns_and_kobak", {}).get("kobak_100w", 0.0))
    is_boilerplate = (
        _is_boilerplate_declaration(plain_for_check, section=section, n_words=feat_bundle.get("n_words", 0))
        and not spin_alert
        and kobak_100w < 0.8
    )

    if is_boilerplate:
        p_comp = 0.0
        compression_flags: list[str] = []
        p_v31 = min(p_tier1, float(guard_cfg.get("boilerplate_cap_p", 0.22)))
        effective_model = f"{t1_cfg['model_name']}+BoilerplateExempt_v31"
    else:
        p_comp, compression_flags, prose_eligible = _compute_anti_compression_channel(
            feat_bundle,
            guard_cfg,
            doc_white_profile=doc_white_profile,
        )
        if prose_eligible:
            w_t1 = float(guard_cfg.get("blend_tier1_weight", 0.35))
            w_cp = float(guard_cfg.get("blend_comp_weight", 0.65))
            trigger_min = float(guard_cfg.get("tier1_trigger_min_comp_p", 0.35))
            if compression_flags and p_comp >= trigger_min:
                p_tier1_eff = _linear_logistic_score_saturated(
                    feat_bundle["tier1_13f"],
                    t1_cfg,
                    sat_scale=float(guard_cfg.get("tanh_saturation_scale", 1.5)),
                    logit_floor=float(guard_cfg.get("tier1_saturated_logit_floor", -1.2)),
                )
            else:
                p_tier1_eff = p_tier1
            p_v31 = max(p_tier1, w_t1 * p_tier1_eff + w_cp * p_comp)
            effective_model = f"{t1_cfg['model_name']}+{guard_cfg.get('model_name', 'AntiCompression_Guard_v31')}"
        else:
            p_v31 = p_tier1
            effective_model = t1_cfg["model_name"]

    p_tier3: float | None = None
    p_final = p_v31

    if mode == "hybrid" and neural_features is not None and not is_boilerplate:
        merged = {**neural_features, **feat_bundle["tier1_13f"]}
        p_tier3, _ = _linear_logistic_score(merged, t3_cfg)
        w3 = min(float(t3_cfg.get("hybrid_tier3_weight", 0.25)), 0.25)
        w1 = 1.0 - w3
        p_final = w1 * p_v31 + w3 * p_tier3
        effective_model = f"{effective_model}+{t3_cfg['model_name']}(cap25)"

    verdict = _verdict_from_risk(p_final, spin_alert, thresholds)
    tier = _risk_tier(p_final, thresholds)

    top_drivers = [
        {"feature": k, "logit_contrib": v}
        for k, v in sorted(contribs_t1.items(), key=lambda kv: -kv[1])[:4]
    ]
    prescriptions = build_rewrite_prescriptions(feat_bundle, p_final, doc_white_profile=doc_white_profile)
    score_100 = round(p_final * 100.0, 2)

    return {
        "p_risk": round(p_final, 4),
        "p_tier1": round(p_tier1, 4),
        "p_tier3": round(p_tier3, 4) if p_tier3 is not None else None,
        "score_0_100": score_100,
        "risk_0_100": score_100,
        "tier1_risk_0_100": round(p_tier1 * 100.0, 2),
        "anti_compression_risk_0_100": round(p_comp * 100.0, 2),
        "compression_flags": compression_flags,
        "boilerplate_exempt": is_boilerplate,
        "spin_alert": spin_alert,
        "human_score_0_100": round((1.0 - p_final) * 100.0, 2),
        "verdict": verdict,
        "risk_tier": tier,
        "model": effective_model,
        "top_ai_risk_drivers": top_drivers,
        "features": feat_bundle,
        "prescriptions": prescriptions,
    }


def _build_sliding_windows_from_text(plain_text: str, window_words: int = 250, stride_words: int = 50) -> list[dict[str, Any]]:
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
    enclosing_window_p: float | None = None,
    boilerplate_exempt: bool = False,
) -> dict[str, Any]:
    """Compute calibrated V3.1 sentence-level AI risk (0-100), human probability, label, and plain-English reasons."""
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

    # --- Explicit AI / Paraphrase-Spin / V3.1 Compression Evidence ---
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

    if float(fb.get("symmetric_parallelism_100w", 0.0)) > 0.0:
        ai_boost += 0.16
        ai_reasons.append("Symmetric mirrored clause parallelism (OP-4b)")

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
    art_1k = float(fb.get("articles_per_1k", 45.0))
    par_ratio = float(fb.get("prep_to_article_ratio", 2.4))
    hyph_1k = float(fb.get("hyphen_stack_rate", 40.0))
    nums_100w = float(t1.get("nums_100w", 0.0))
    math_100w = float(t1.get("math_100w", 0.0))

    if n_words >= 12 and func_pct < 22.0:
        ai_boost += 0.14
        ai_reasons.append(f"Compressed telegraphic phrasing (function words {func_pct:.1f}%)")

    if n_words >= 16 and math_100w <= 4.5 and art_1k < 25.0 and par_ratio > 3.5:
        ai_boost += 0.14
        ai_reasons.append(f"Article starvation & preposition stuffing (articles={art_1k:.1f}/1k, prep/art={par_ratio:.2f})")

    if n_words >= 16 and math_100w <= 4.5 and hyph_1k >= 85.0:
        ai_boost += 0.08
        ai_reasons.append(f"Dense hyphenated modifier stack ({hyph_1k:.1f}/1k)")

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

    if (float(t1.get("op_dom_pct", 0.0)) >= 50.0 or float(t1.get("acronyms_pct", 0.0)) >= 4.0) and par_ratio <= 3.5:
        human_credit += 0.08
        human_reasons.append("Anchored in specific domain terminology")

    if n_words >= 10 and 25.0 <= func_pct <= 36.0 and art_1k >= 38.0 and par_ratio <= 3.0 and ai_boost < 0.15:
        human_credit += 0.12
        human_reasons.append("Natural analytic article and function-word balance")

    if float(sty.get("passive_pct", 0.0)) > 0.0 and ai_boost < 0.15:
        human_credit += 0.06
        human_reasons.append("Natural scholarly passive construction")

    if _EMPIRICAL_ANCHOR_RE.search(sent_text):
        human_credit += 0.08
        human_reasons.append("Direct empirical cross-reference or statistical anchor")

    sent_intrinsic = max(0.03, min(0.97, 0.38 + ai_boost - human_credit))
    para_w = 0.18 if (ai_boost >= 0.30 or human_credit >= 0.26) else 0.32
    sent_local_p = max(0.02, min(0.98, para_w * para_p_risk + (1.0 - para_w) * sent_intrinsic))

    if boilerplate_exempt and not cleft_hits and not kobak_hits:
        sent_p = min(sent_local_p, 0.22)
    elif enclosing_window_p is not None:
        # V3.1 Turnitin 250w window propagation: 0.55 * max_enclosing_window_p + 0.45 * local_p
        sent_p = max(0.02, min(0.98, 0.55 * float(enclosing_window_p) + 0.45 * sent_local_p))
    else:
        sent_p = sent_local_p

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


def _max_enclosing_window_p(
    w_start: int,
    w_end: int,
    windows_250w: list[dict[str, Any]],
) -> float | None:
    """Return the maximum `p_risk` across all 250w windows overlapping `[w_start, w_end)`."""
    if not windows_250w or w_end <= w_start:
        return None
    best: float | None = None
    for w in windows_250w:
        ws = int(w["start_word"])
        we = int(w["end_word"])
        if ws < w_end and we > w_start:
            pv = float(w["p_risk"])
            if best is None or pv > best:
                best = pv
    return best


def detect_document(
    text: str | None = None,
    source_path: str | Path | None = None,
    mode: str = "zero_ml",
    hf_cache: str | Path | None = None,
    python_ml: str | Path | None = None,
    threshold: float = 0.42,
    doc_white_profile: dict[str, Any] | None = None,
    lm_endpoint: str | None = None,
) -> dict[str, Any]:
    """Run full Mode B V3.1 offline detection on a raw string or `.tex`/`.md`/`.docx`/`.txt` document.

    Emits Walter-compatible + V3.1 dual-channel JSON containing:
    `score_0_100`, `risk_0_100`, `tier1_risk_0_100`, `anti_compression_risk_0_100`,
    `human_probability_0_100`, `confidence_summary`, `verdict`, `windows_250w`,
    `window_scores`, `paragraph_scores`, `sentence_scores`, `most_ai_sentences`,
    `most_human_sentences`, `high_risk_spans`, `spin_alerts`, `stylometric_profile`,
    `rewrite_prescriptions`, `neural_unavailable_warning`, and `offline_proxy_disclaimer`.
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

    # Track exact word offsets of every paragraph in `full_plain` for 250w window propagation
    word_cursor = 0
    for p in para_records:
        p_wc = len(p["plain_text"].split())
        p["word_start"] = word_cursor
        p["word_end"] = word_cursor + p_wc
        word_cursor += p_wc

    # V3.1 Turnitin-matched overlapping 250w sliding windows (`stride_words=50`)
    windows = _build_sliding_windows_from_text(full_plain, window_words=250, stride_words=50)

    # Optional Channel 2: neural scoring (with guaranteed graceful fallback & loud warning!)
    neural_status: dict[str, Any] = {
        "requested": mode == "hybrid",
        "used": False,
        "backend": "none",
        "fallback_reason": None,
        "neural_unavailable_warning": None,
    }
    neural_unavailable_warning: str | None = None
    win_neural: list[dict[str, float] | None] = [None] * len(windows)
    para_neural: list[dict[str, float] | None] = [None] * len(para_records)
    effective_mode = "zero_ml"

    if mode == "hybrid":
        # Score sliding windows + paragraphs >= 40 words in one batched call to avoid repeated model loads
        scoreable_para_indices = [i for i, p in enumerate(para_records) if p["word_count"] >= 40]
        batch_texts = [w["text"] for w in windows] + [para_records[i]["plain_text"] for i in scoreable_para_indices]
        nres = score_texts_neural(
            batch_texts,
            hf_cache=hf_cache,
            python_ml=python_ml,
            endpoint_url=lm_endpoint,
        )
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
                "endpoint_url": nres.get("endpoint_url"),
                "fallback_reason": None,
                "neural_unavailable_warning": None,
            }
        else:
            reason = nres.get("fallback_reason", "neural_unavailable")
            neural_unavailable_warning = nres.get("neural_unavailable_warning") or (
                f"WARNING: Hybrid neural oracle unavailable ({reason}); "
                "fell back to zero_ml dual-channel detection without LM perplexity-flatness scoring."
            )
            neural_status = {
                "requested": True,
                "used": False,
                "backend": nres.get("backend", "none"),
                "fallback_reason": reason,
                "neural_unavailable_warning": neural_unavailable_warning,
            }

    calib = load_calibrated_data()
    thresholds_cfg = calib["thresholds"]

    # Score overlapping 250w windows
    window_scores: list[dict[str, Any]] = []
    windows_250w: list[dict[str, Any]] = []
    for idx, w in enumerate(windows):
        sc = score_passage(
            w["text"],
            mode=effective_mode,
            neural_features=win_neural[idx],
            strip_latex=False,
            normalize_to_250w=True,
            doc_white_profile=doc_white_profile,
        )
        w_feats = sc["features"]
        w_t1 = w_feats.get("tier1_13f", {})
        window_scores.append({
            "window_id": w["window_id"],
            "word_start": w["word_start"],
            "word_end": w["word_end"],
            "p_risk": sc["p_risk"],
            "p_tier1": sc["p_tier1"],
            "p_tier3": sc["p_tier3"],
            "score_0_100": sc["score_0_100"],
            "risk_0_100": sc["risk_0_100"],
            "tier1_risk_0_100": sc["tier1_risk_0_100"],
            "anti_compression_risk_0_100": sc["anti_compression_risk_0_100"],
            "prep_to_article_ratio": w_feats.get("prep_to_article_ratio", 0.0),
            "articles_per_1k": w_feats.get("articles_per_1k", 0.0),
            "compression_flags": sc["compression_flags"],
            "verdict": sc["verdict"],
            "risk_tier": sc["risk_tier"],
            "spin_alert": sc["spin_alert"],
            "top_ai_risk_drivers": sc["top_ai_risk_drivers"],
        })
        windows_250w.append({
            "window_id": w["window_id"],
            "start_word": w["word_start"],
            "end_word": w["word_end"],
            "word_start": w["word_start"],
            "word_end": w["word_end"],
            "p_risk": sc["p_risk"],
            "risk_0_100": sc["risk_0_100"],
            "score_0_100": sc["score_0_100"],
            "tier1_risk_0_100": sc["tier1_risk_0_100"],
            "anti_compression_risk_0_100": sc["anti_compression_risk_0_100"],
            "prep_to_article_ratio": w_feats.get("prep_to_article_ratio", 0.0),
            "articles_per_1k": w_feats.get("articles_per_1k", 0.0),
            "math_100w": float(w_t1.get("math_100w", 0.0)),
            "compression_flags": sc["compression_flags"],
            "verdict": sc["verdict"],
            "risk_tier": sc["risk_tier"],
            "text_preview": w["text"][:160],
        })

    # Score paragraphs & propagate enclosing 250w window risk (`0.55 * max_enclosing_window_p + 0.45 * local_p`)
    # whenever the document actually spans multiple overlapping 250w sliding windows.
    paragraph_scores: list[dict[str, Any]] = []
    high_risk_spans: list[dict[str, Any]] = []
    spin_alerts: list[dict[str, Any]] = []
    rewrite_prescriptions: list[dict[str, Any]] = []
    use_window_prop = len(windows_250w) > 1

    for idx, p in enumerate(para_records):
        sc = score_passage(
            p["plain_text"],
            mode=effective_mode,
            neural_features=para_neural[idx],
            strip_latex=False,
            normalize_to_250w=True,
            doc_white_profile=doc_white_profile,
            section=p.get("section"),
        )
        p_spin = sc["features"]["paraphrase_spin"]
        local_p = float(sc["p_risk"])
        is_bp = bool(sc.get("boilerplate_exempt", False))
        enclosing_p = (
            _max_enclosing_window_p(p["word_start"], p["word_end"], windows_250w)
            if (use_window_prop and not is_bp)
            else None
        )
        if enclosing_p is not None:
            eff_p = round(0.55 * enclosing_p + 0.45 * local_p, 4)
        else:
            eff_p = round(local_p, 4)

        eff_score_100 = round(eff_p * 100.0, 2)
        eff_verdict = _verdict_from_risk(eff_p, bool(p_spin["alert"]), thresholds_cfg)
        eff_tier = _risk_tier(eff_p, thresholds_cfg)
        eff_prescriptions = (
            build_rewrite_prescriptions(sc["features"], eff_p, doc_white_profile=doc_white_profile)
            if abs(eff_p - local_p) >= 0.05
            else sc["prescriptions"]
        )

        entry = {
            "unit_id": p["unit_id"],
            "section": p["section"],
            "subsection": p["subsection"],
            "element_type": p["element_type"],
            "line_start": p["line_start"],
            "line_end": p["line_end"],
            "word_count": p["word_count"],
            "p_risk": eff_p,
            "p_local": round(local_p, 4),
            "p_enclosing_window_250w": round(enclosing_p, 4) if enclosing_p is not None else None,
            "p_tier1": sc["p_tier1"],
            "p_tier3": sc["p_tier3"],
            "score_0_100": eff_score_100,
            "risk_0_100": eff_score_100,
            "tier1_risk_0_100": sc["tier1_risk_0_100"],
            "anti_compression_risk_0_100": sc["anti_compression_risk_0_100"],
            "compression_flags": sc["compression_flags"],
            "boilerplate_exempt": is_bp,
            "verdict": eff_verdict,
            "risk_tier": eff_tier,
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

        if eff_p >= threshold or p_spin["alert"]:
            high_risk_spans.append({
                "unit_id": p["unit_id"],
                "section": p["section"],
                "line_start": p["line_start"],
                "line_end": p["line_end"],
                "p_risk": eff_p,
                "score_0_100": eff_score_100,
                "risk_0_100": eff_score_100,
                "tier1_risk_0_100": sc["tier1_risk_0_100"],
                "anti_compression_risk_0_100": sc["anti_compression_risk_0_100"],
                "compression_flags": sc["compression_flags"],
                "verdict": eff_verdict,
                "risk_tier": eff_tier,
                "spin_alert": p_spin["alert"],
                "top_ai_risk_drivers": sc["top_ai_risk_drivers"],
                "preview": p["plain_text"][:180],
            })
            rewrite_prescriptions.append({
                "unit_id": p["unit_id"],
                "section": p["section"],
                "p_risk": eff_p,
                "verdict": eff_verdict,
                "actions": eff_prescriptions,
            })

    # Overall document score: mean of 250w windows if present, else word-weighted paragraph mean
    if window_scores:
        overall_p = sum(w["p_risk"] for w in window_scores) / len(window_scores)
        overall_t1_100 = round(sum(w["tier1_risk_0_100"] for w in window_scores) / len(window_scores), 2)
        overall_comp_100 = round(
            sum(w["anti_compression_risk_0_100"] for w in window_scores) / len(window_scores), 2
        )
    elif paragraph_scores:
        tot_w = sum(max(1, p["word_count"]) for p in paragraph_scores)
        overall_p = sum(p["p_risk"] * max(1, p["word_count"]) for p in paragraph_scores) / tot_w
        overall_t1_100 = round(
            sum(p["tier1_risk_0_100"] * max(1, p["word_count"]) for p in paragraph_scores) / tot_w, 2
        )
        overall_comp_100 = round(
            sum(p["anti_compression_risk_0_100"] * max(1, p["word_count"]) for p in paragraph_scores) / tot_w, 2
        )
    else:
        overall_p = 0.0
        overall_t1_100 = 0.0
        overall_comp_100 = 0.0

    # Document-wide stylometric profile
    doc_feats = extract_window_features(full_plain, strip_latex=False, normalize_to_250w=False)
    doc_spin = doc_feats["paraphrase_spin"]
    any_spin = bool(spin_alerts) or bool(doc_spin["alert"])

    overall_verdict = _verdict_from_risk(overall_p, any_spin, thresholds_cfg)
    score_100 = round(overall_p * 100.0, 2)
    human_prob_100 = round(100.0 - score_100, 2)

    # Sentence-level risk scoring, character offsets, 250w window propagation, and ranked Most-AI / Most-Human cards
    offset_ref = raw_input if (raw_input is not None and doc_format != "latex") else full_plain
    offset_cursor = 0
    sentence_scores: list[dict[str, Any]] = []
    sent_global_idx = 0
    doc_mixed_uk_us = bool(doc_spin.get("mixed_uk_us"))

    for p, p_entry in zip(para_records, paragraph_scores):
        p_sents = split_sentences(p["plain_text"], latex_aware=False)
        s_word_cursor = p["word_start"]
        is_bp = bool(p_entry.get("boilerplate_exempt", False))
        for s_txt in p_sents:
            st_off, en_off = _find_sentence_span(offset_ref, s_txt, offset_cursor)
            offset_cursor = max(offset_cursor, en_off)
            s_wc = len(s_txt.split())
            s_enclosing_p = (
                _max_enclosing_window_p(s_word_cursor, s_word_cursor + max(1, s_wc), windows_250w)
                if (use_window_prop and not is_bp)
                else None
            )
            s_word_cursor += s_wc
            s_eval = _score_sentence_entry(
                s_txt,
                para_p_risk=float(p_entry["p_local"]),
                doc_mixed_uk_us=doc_mixed_uk_us,
                thresholds=thresholds_cfg,
                enclosing_window_p=s_enclosing_p,
                boilerplate_exempt=is_bp,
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
        "neural_unavailable_warning": neural_unavailable_warning,
        "doc_white_profile_used": bool(doc_white_profile),
        "threshold": threshold,
        "score_0_100": score_100,
        "risk_0_100": score_100,
        "tier1_risk_0_100": overall_t1_100,
        "anti_compression_risk_0_100": overall_comp_100,
        "human_score_0_100": human_prob_100,
        "human_probability_0_100": human_prob_100,
        "confidence_summary": confidence_summary,
        "p_risk": round(overall_p, 4),
        "verdict": overall_verdict,
        "risk_tier": _risk_tier(overall_p, thresholds_cfg),
        "flagged_paragraph_count": len(high_risk_spans),
        "total_paragraph_count": len(paragraph_scores),
        "window_scores": window_scores,
        "windows_250w": windows_250w,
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
