"""Iteration 1 Core Shield, Cross-Domain Freezer, LaTeX Detector, and Sentinel-Safe Grammar Auto-Fix Tests.

100% portable, public-safe synthetic fixtures verifying:
- Cross-domain bioinformatics, clinical, CS, and LaTeX token freezing + lossless restoration
- Custom `extra_protected_terms` support in `freeze_protected_tokens` and `check_invariants`
- D1-D10 cross-domain blind-spot closure with zero self-consistency false positives
- `detector.py` LaTeX auto-stripping (`is_tex` fix) and sentence-level risk/human ranking
- `grammar_and_similarity.py` contractions/and-or/preamble checks and sentinel-safe `apply_grammar_fixes`
"""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

_SRC_DIR = str(Path(__file__).resolve().parent.parent / "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from prose_humanizer.detector import detect_document, score_passage
from prose_humanizer.grammar_and_similarity import apply_grammar_fixes, check_grammar_and_style
from prose_humanizer.invariants import check_invariants, rank_candidates, verify_span_invariants
from prose_humanizer.locks_and_freeze import (
    freeze_protected_tokens,
    is_latex_text,
    restore_protected_tokens,
    strip_latex_to_plain,
)


class TestIter1TokenFreezer(unittest.TestCase):
    def test_extra_protected_terms_longest_first_case_sensitive(self) -> None:
        raw = (
            "The conformal gate and conformal gate threshold operate alongside "
            "CustomModelX while custommodelx stays lowercase."
        )
        frz = freeze_protected_tokens(
            raw,
            extra_protected_terms=["conformal gate", "conformal gate threshold", "CustomModelX"],
        )
        ftxt = frz["frozen_text"]
        smap = frz["sentinel_map"]
        vals = list(smap.values())

        # Longest-first prevents `"conformal gate"` from breaking `"conformal gate threshold"`
        self.assertIn("conformal gate threshold", vals)
        self.assertIn("conformal gate", vals)
        self.assertIn("CustomModelX", vals)
        self.assertNotIn("custommodelx", vals)
        self.assertIn("custommodelx", ftxt)
        # All custom terms frozen into ⟦TERM_###⟧ sentinels
        for tok, val in smap.items():
            if val in ("conformal gate", "conformal gate threshold", "CustomModelX"):
                self.assertTrue(tok.startswith("⟦TERM_"), f"Expected TERM sentinel for {val}, got {tok}")

        rest = restore_protected_tokens(ftxt, smap)
        self.assertTrue(rest["ok"])
        self.assertEqual(rest["restored_text"], raw)

    def test_bioinformatics_gene_symbols_markers_and_cell_lines_atomic(self) -> None:
        raw = (
            "Cohorts (GSE20680, GSE60993, GSE59867, GSE123342) evaluated STEMI versus stable CAD "
            "via WGCNA and SVM across an index (F5, PHF5A, S100A12, C9ORF66, BCL2A1, EDA2R, BAX, "
            "ASGR2, TNFRSF10D) plus transcripts (CXCL2, IL6, NFKBIZ, ICAM1). Validation used RT-qPCR "
            "in THP-1, TIB-202, EA.hy926, and CRL-2922 lines from ATCC, tracking M1-like macrophages "
            "and CD8+ or CD4+ T cells (3.89 ± 0.32-fold, 4.25 ± 0.45-fold)."
        )
        frz = freeze_protected_tokens(raw)
        vals = set(frz["sentinel_map"].values())
        expected_atomic = {
            "GSE20680", "GSE60993", "GSE59867", "GSE123342",
            "STEMI", "CAD", "WGCNA", "SVM", "ATCC", "RT-qPCR",
            "F5", "PHF5A", "S100A12", "C9ORF66", "BCL2A1", "EDA2R", "BAX", "ASGR2", "TNFRSF10D",
            "CXCL2", "IL6", "NFKBIZ", "ICAM1",
            "THP-1", "TIB-202", "EA.hy926", "CRL-2922", "M1-like", "CD8+", "CD4+",
            "3.89 ± 0.32-fold", "4.25 ± 0.45-fold",
        }
        missing = expected_atomic - vals
        self.assertEqual(missing, set(), f"Missing atomic frozen tokens: {missing}")

        rest = restore_protected_tokens(frz["frozen_text"], frz["sentinel_map"])
        self.assertTrue(rest["ok"])
        self.assertEqual(rest["restored_text"], raw)

    def test_datasets_leading_dot_decimals_ranks_ranges_and_latex_atomic(self) -> None:
        raw = (
            r"For CGMacros, clipping yielded 23.2-fold inflation while OhioT1DM showed 99.3--100\% "
            r"bias from Equation~(\ref{eq:clip}) and Table~\ref{tab:win} at $\eps_w = 1$, $1/w$, "
            r"and $1/\sqrt{w}$ in Eq.~\eqref{eq:scale} \cite{refA}. On DINOv2 with Medetec and AZH "
            r"five-fold and nine-gene benchmarks, macro-F1 reached 87.2% ± 2.3%, macro-AUC-ROC hit "
            r".971 (p = .109), top-2 accuracy reached 96.4%, latency dropped 37-43%, and speedup was 2.4-2.9."
        )
        frz = freeze_protected_tokens(raw)
        vals = set(frz["sentinel_map"].values())
        for expected in (
            "CGMacros", "OhioT1DM", "DINOv2", "Medetec", "AZH",
            "macro-F1", "macro-AUC-ROC", "top-2",
            "23.2-fold", r"99.3--100\%", "87.2% ± 2.3%", ".971", ".109", "96.4%", "37-43%", "2.4-2.9",
            r"$\eps_w = 1$", r"$1/w$", r"$1/\sqrt{w}$",
            r"\ref{eq:clip}", r"\ref{tab:win}", r"\eqref{eq:scale}", r"\cite{refA}",
        ):
            self.assertIn(expected, vals, f"Expected atomic token {expected!r} in {vals}")

        # Must never steal `-2` out of `top-2` or strip leading `.` from `.971`/`.109`
        self.assertNotIn("-2", vals)
        self.assertNotIn("971", vals)
        self.assertNotIn("109", vals)
        # Word-only hyphenated compounds stay natural editable prose
        self.assertIn("five-fold", frz["frozen_text"])
        self.assertIn("nine-gene", frz["frozen_text"])

        rest = restore_protected_tokens(frz["frozen_text"], frz["sentinel_map"])
        self.assertTrue(rest["ok"])
        self.assertEqual(rest["restored_text"], raw)

        # strip_latex_to_plain must preserve `eps_w` and `sqrt(w)` cleanly
        plain = strip_latex_to_plain(r"At $\eps_w = 1$, scaling follows $1/\sqrt{w}$ and 99.3--100\%.")
        self.assertIn("eps_w", plain)
        self.assertIn("sqrt(w)", plain)
        self.assertIn("99.3–100%", plain)


class TestIter1CrossDomainInvariants(unittest.TestCase):
    def test_self_consistency_zero_false_positives_ieee_apa_and_latex(self) -> None:
        ieee_src = (
            "Abstract—Evaluation on DINOv2 with 730 AZH and 161 Medetec images achieved "
            "macro-AUC-ROC of .971, top-2 accuracy of 96.4%, and paired test p = .109.\n"
            "Index Terms—Medical Imaging, DINOv2, Calibration."
        )
        res_ieee = check_invariants(ieee_src, ieee_src, voice_policy="first_person_allowed", include_mode_b_delta=False)
        self.assertTrue(res_ieee["passed"], f"Self-consistency FP on IEEE source: {res_ieee['violations']}")

        latex_src = (
            r"For CGMacros, 99.3--100\% of error follows Equation~(\ref{eq:a}) and Table~\ref{tab:b} "
            r"at $\eps_w = 1$ with $1/w$ and $1/\sqrt{w}$ scaling."
        )
        res_tex = check_invariants(latex_src, latex_src, include_mode_b_delta=False)
        self.assertTrue(res_tex["passed"], f"Self-consistency FP on LaTeX source (ghost REF?): {res_tex['violations']}")
        # Ensure ghost 'REF' is never flagged if prose alters phrasing around \ref{}
        latex_clean_edit = (
            r"On CGMacros, 99.3--100\% of clipping bias matches Equation~(\ref{eq:a}) and Table~\ref{tab:b} "
            r"for $\eps_w = 1$ with $1/w$ and $1/\sqrt{w}$ scaling."
        )
        res_edit = check_invariants(latex_src, latex_clean_edit, include_mode_b_delta=False)
        self.assertTrue(res_edit["passed"], f"Clean LaTeX rewrite triggered FP: {res_edit['violations']}")

    def test_d1_partial_math_drop_bare_macro_and_unescaped_percent(self) -> None:
        orig = (
            r"Across short windows, 99.3--100\% of error matches $1/w$ bias and $1/\sqrt{w}$ decay at $\eps_w = 1$."
        )
        # Partial math drop: keeps `$\eps_w = 1$` while corrupting `$1/w$` and `$1/\sqrt{w}$`
        cand_partial = (
            r"Across short windows, 99.3--100\% of error matches value of w bias and \sqrt{w} decay at $\eps_w = 1$."
        )
        res_partial = check_invariants(orig, cand_partial, include_mode_b_delta=False)
        self.assertFalse(res_partial["passed"])
        rules = {v["rule"] for v in res_partial["violations"]}
        self.assertIn("LATEX_INLINE_MATH_PARTIAL_LOSS", rules)
        self.assertIn("LATEX_BARE_MATH_COMMAND_OUTSIDE_DELIMITERS", rules)

        # Escaped `\%` corrupted to bare `%`
        cand_pct = orig.replace(r"99.3--100\%", "99.3--100%")
        res_pct = check_invariants(orig, cand_pct, include_mode_b_delta=False)
        self.assertFalse(res_pct["passed"])
        self.assertIn("LATEX_ESCAPED_PERCENT_CORRUPTED", {v["rule"] for v in res_pct["violations"]})

    def test_d2_preamble_and_isolated_mid_sentence_caps(self) -> None:
        orig = (
            "Three independent cohorts validated admission STEMI versus stable CAD. "
            "Signature performance remained robust in three independent validation cohorts."
        )
        # 1. Hallucinated document preamble
        res_pre = check_invariants(orig, "Beginning \n" + orig, include_mode_b_delta=False)
        self.assertFalse(res_pre["passed"])
        self.assertIn("HALLUCINATED_PREAMBLE_TOKEN", {v["rule"] for v in res_pre["violations"]})

        res_pre2 = check_invariants(orig, "Here is the rewritten text:\n" + orig, include_mode_b_delta=False)
        self.assertFalse(res_pre2["passed"])
        self.assertIn("HALLUCINATED_PREAMBLE_TOKEN", {v["rule"] for v in res_pre2["violations"]})

        # 2. Isolated mid-sentence `Three` (despite sentence-initial `Three` in source) & `Stable` after `vs.`
        cand_caps = (
            "Three independent cohorts validated admission STEMI vs. Stable CAD. "
            "Signature performance remained robust in Three independent validation cohorts."
        )
        res_caps = check_invariants(orig, cand_caps, include_mode_b_delta=False)
        self.assertFalse(res_caps["passed"])
        self.assertIn("D2", res_caps["defect_codes_triggered"])

    def test_d3_cross_domain_symbols_all_occurrences_and_extra_protected_terms(self) -> None:
        orig = (
            "CGMacros and OhioT1DM datasets alongside DINOv2 models were evaluated. "
            "Gene panels (F5, PHF5A, BCL2A1, EDA2R, TNFRSF10D, BAX) from GSE59867 and GSE20680 "
            "were assayed in THP-1 and EA.hy926 lines authenticated by ATCC, measuring CD8+ T cells "
            "and M1-like macrophages across STEMI and SVM classifiers, with secondary THP-1 replicates."
        )
        # Keep 1st THP-1 intact, mangle ONLY 2nd THP-1 -> thp-1; keep GSE59867, mangle GSE20680 -> gse20680!
        cand_second_occ = (
            orig.replace("secondary THP-1", "secondary thp-1")
            .replace("GSE20680", "gse20680")
        )
        res_2nd = check_invariants(orig, cand_second_occ, include_mode_b_delta=False)
        self.assertFalse(res_2nd["passed"])
        self.assertIn("D3", res_2nd["defect_codes_triggered"])
        rules_2nd = {v["rule"] for v in res_2nd["violations"]}
        self.assertIn("ENTITY_CASE_MANGLED", rules_2nd)
        self.assertIn("GENE_OR_BIO_SYMBOL_CORRUPTED", rules_2nd)

        # Space-splitting CamelCase datasets + gene/marker lowercasing
        cand_split = (
            orig.replace("CGMacros", "CG Macros")
            .replace("OhioT1DM", "Ohio T1 DM")
            .replace("DINOv2", "DINO v2")
            .replace("PHF5A", "phf5a")
            .replace("CD8+", "cd8+")
            .replace("EA.hy926", "EA. hy926")
            .replace("M1-like", "m1-like")
        )
        res_split = check_invariants(orig, cand_split, include_mode_b_delta=False)
        self.assertFalse(res_split["passed"])
        rules_sp = {v["rule"] for v in res_split["violations"]}
        self.assertIn("DATASET_OR_MODEL_NAME_CORRUPTED", rules_sp)
        self.assertIn("GENE_OR_BIO_SYMBOL_CORRUPTED", rules_sp)
        self.assertIn("ENTITY_CASE_MANGLED", rules_sp)

        # User-supplied `extra_protected_terms` enforcement
        orig_u = "The selective conformal gate maintained calibration parity across all hospital sites."
        cand_u_bad = "The selective confidence filter maintained calibration parity across all hospital sites."
        res_u_bad = check_invariants(
            orig_u,
            cand_u_bad,
            extra_protected_terms=["conformal gate"],
            include_mode_b_delta=False,
        )
        self.assertFalse(res_u_bad["passed"])
        self.assertIn("USER_PROTECTED_TERM_ALTERED_OR_DROPPED", {v["rule"] for v in res_u_bad["violations"]})

        # Also verify rank_candidates forwards extra_protected_terms cleanly
        ranked = rank_candidates(
            orig_u,
            [cand_u_bad, orig_u.replace("maintained", "preserved")],
            extra_protected_terms=["conformal gate"],
        )
        self.assertTrue(ranked["has_passing_candidate"])
        self.assertEqual(ranked["passing_count"], 1)

    def test_d4_d5_d6_d7_d8_fabrications_drops_distortions_and_contractions(self) -> None:
        # 1. Verbal threshold + numeric fabrication + lexical distortion + logical contradiction + contractions
        orig_os = (
            "The three-level checker reduced safety work by 37-43% when resources became scarce; "
            "the tested version did not include a policy switch. Two of the 330 runs exceeded 1.3 times "
            "the group median, and the study retained them. A practical next step adds automatic switching."
        )
        cand_os_bad = (
            "The three level checkered approach reduced safety work by 37-43% when resources fell to "
            "no more than half (below 50%); the tested version didn't include a switch and it wasn't tested. "
            "The analysis lost two of the 330 runs above 1.3 times the median and chose to keep both. "
            "One potential next steps adds automatic switching."
        )
        res_os = check_invariants(orig_os, cand_os_bad, include_mode_b_delta=False)
        self.assertFalse(res_os["passed"])
        rules_os = {v["rule"] for v in res_os["violations"]}
        self.assertIn("FABRICATED_VERBAL_THRESHOLD", rules_os)
        self.assertIn("NUMERIC_HALLUCINATED", rules_os)
        self.assertIn("ANTONYM_OR_FACT_INVERSION:checker_vs_checkered", rules_os)
        self.assertIn("LOGICAL_RETENTION_CONTRADICTION", rules_os)
        self.assertIn("GRAMMAR_AGREEMENT_REGRESSION", rules_os)
        self.assertIn("INFORMAL_CONTRACTION_INTRUSION", rules_os)

        # 2. Statistical test narrowing + Index Terms line drop + `and/or` escalation + agreement break
        orig_cv = (
            "Abstract—No statistical difference appeared under a paired test (p = .109). "
            "Whether selection-independent and/or generalizable predictions hold remains unestablished.\n"
            "Index Terms—Wound classification, DINOv2, Calibration."
        )
        cand_cv_bad = (
            "Abstract—No statistical difference appeared under a paired t-test (p = .109). "
            "Whether patient-independent and/or selection-independent and/or generalizable prediction remain unproven."
        )
        res_cv = check_invariants(orig_cv, cand_cv_bad, include_mode_b_delta=False)
        self.assertFalse(res_cv["passed"])
        rules_cv = {v["rule"] for v in res_cv["violations"]}
        self.assertIn("FABRICATED_STATISTICAL_TEST", rules_cv)
        self.assertIn("STRUCTURED_SECTION_DROPPED", rules_cv)
        self.assertIn("GRAMMAR_AGREEMENT_REGRESSION", rules_cv)
        self.assertIn("INFORMAL_AND_OR", rules_cv)

        # 3. Silent severe tail shrinkage (>= 22% word loss) on a 60-word multi-sentence passage
        orig_long = (
            "The primary sensor calibration pipeline measures baseline drift across twelve clinical wards using "
            "paired reference logs recorded every fifteen minutes during routine operation. "
            "Secondary validation experiments evaluate cross-device reproducibility across three regional hospitals "
            "under varied ambient temperatures and shift schedules. "
            "Final deployment audits verify alert latency budgets, archival traceability, and fail-safe operator "
            "overrides prior to prospective institutional sign-off."
        )
        cand_trunc = (
            "The primary sensor calibration pipeline measures baseline drift across twelve clinical wards using "
            "paired reference logs recorded every fifteen minutes during routine operation. "
            "Secondary validation experiments evaluate cross-device reproducibility across three regional hospitals."
        )
        res_trunc = check_invariants(orig_long, cand_trunc, include_mode_b_delta=False)
        self.assertFalse(res_trunc["passed"])
        rules_tr = {v["rule"] for v in res_trunc["violations"]}
        self.assertTrue(
            "SILENT_TAIL_TRUNCATION" in rules_tr or "SILENT_SENTENCE_OR_CLAUSE_DROP" in rules_tr,
            f"Expected tail truncation rule, got {rules_tr}",
        )


class TestIter1DetectorUpgrades(unittest.TestCase):
    def test_detector_is_tex_strips_math_and_macros_without_cite_or_section(self) -> None:
        tex_snippet = (
            r"On physical hardware, \texttt{Evo-PQK} restricts two-qubit entanglers to an open six-qubit "
            r"heavy-hex chain. Inside each outer fold, the smooth transform "
            r"$\tilde{x}_k=\tanh(z_k/2)\in(-1,1)$ bounds clinical predictors $z_k$ into finite angles "
            r"while keeping error at $41.95\%$ ($\le 0.98$, $\pm 0.02$) in Table~\ref{tab:one} and "
            r"Eq.~\eqref{eq:two} at $\eps_w = 1$ with $1/\sqrt{w}$ scaling."
        )
        self.assertTrue(is_latex_text(tex_snippet))
        # Currency prose must NOT be misclassified as LaTeX
        self.assertFalse(is_latex_text("Hardware costs ranged from $100 to $200 per experiment across 5 sites."))

        rep_raw = detect_document(text=tex_snippet, mode="zero_ml")
        plain_equiv = strip_latex_to_plain(tex_snippet)
        rep_plain = detect_document(text=plain_equiv, mode="zero_ml")

        self.assertEqual(rep_raw["document_format"], "latex")
        self.assertAlmostEqual(rep_raw["score_0_100"], rep_plain["score_0_100"], places=2)
        sc_raw = score_passage(tex_snippet, mode="zero_ml")
        sc_plain = score_passage(plain_equiv, mode="zero_ml")
        self.assertAlmostEqual(sc_raw["score_0_100"], sc_plain["score_0_100"], places=2)

    def test_detector_sentence_level_fields_offsets_and_ranking(self) -> None:
        doc = (
            "QAOA at circuit depth p = 3 achieved 91.4% ground-state energy recovery on ibm_kingston "
            "across 50 MaxCut instances (n = 50, p = 0.012). "
            "Table 2 reports paired Wilcoxon bounds (p >= 0.14) against baseline rounding in 12.4 ms. "
            "In order to optimise routing, this comprehensive framework delves into multifaceted workflows, "
            "underscoring pivotal synergy across diverse realms. "
            "Furthermore, it is worth noting that this groundbreaking tapestry serves as a transformative "
            "paradigm — showcasing seamless efficiency."
        )
        rep = detect_document(text=doc, mode="zero_ml")

        # Exact additive fields required
        self.assertAlmostEqual(rep["human_probability_0_100"], round(100.0 - rep["score_0_100"], 2), places=2)
        self.assertIsInstance(rep["confidence_summary"], str)
        self.assertGreater(len(rep["confidence_summary"]), 15)

        sents = rep["sentence_scores"]
        self.assertEqual(len(sents), 4)
        for idx, s in enumerate(sents):
            self.assertEqual(s["index"], idx)
            for key in ("index", "text", "start", "end", "ai_risk_0_100", "human_prob_0_100", "label", "reasons"):
                self.assertIn(key, s)
            self.assertAlmostEqual(s["ai_risk_0_100"] + s["human_prob_0_100"], 100.0, places=2)
            self.assertEqual(doc[s["start"] : s["end"]], s["text"])
            self.assertGreater(len(s["reasons"]), 0)

        most_ai = rep["most_ai_sentences"]
        most_human = rep["most_human_sentences"]
        self.assertLessEqual(len(most_ai), 5)
        self.assertLessEqual(len(most_human), 5)
        # AI-cliché sentences (indices 2 & 3) MUST rank above empirical human sentences (indices 0 & 1)
        self.assertIn(most_ai[0]["index"], (2, 3))
        self.assertIn(most_human[0]["index"], (0, 1))
        self.assertGreater(most_ai[0]["ai_risk_0_100"], most_human[0]["ai_risk_0_100"])


class TestIter1GrammarAutoFix(unittest.TestCase):
    def test_grammar_detects_contractions_and_or_preamble_and_bare_latex(self) -> None:
        raw = (
            "Beginning \n"
            "The pipeline didn't drop CGMacros, wasn't altering EA.hy926, isn't touching F5, "
            "aren't skipping PHF5A, can't fail, won't drift, don't leak, and doesn't split "
            "99.3--100\\% or $1/w$ and/or $1/\\sqrt{w}$ \\cite{refA}."
        )
        rep = check_grammar_and_style(raw)
        cats = {it["category"] for it in rep["issues"]}
        self.assertIn("preamble", cats)
        self.assertIn("contraction", cats)
        self.assertIn("register", cats)

        # Every contraction, preamble, and `and/or` issue is marked auto_fixable with a replacement
        for it in rep["issues"]:
            self.assertIn("auto_fixable", it)
            self.assertIn("replacement", it)
            if it["category"] in ("preamble", "contraction", "register"):
                self.assertTrue(it["auto_fixable"])
                self.assertIsNotNone(it["replacement"])

        # Bare LaTeX command outside `$...$` is flagged as critical latex_syntax (non-auto-fixable)
        bare_tex = r"Noise scales as a factor of \sqrt{w} across 99.3 -- 100 % in Table \ref{tab:w}."
        rep_tex = check_grammar_and_style(bare_tex)
        self.assertFalse(rep_tex["ok"])
        lx_issues = [i for i in rep_tex["issues"] if i["category"] == "latex_syntax"]
        self.assertGreaterEqual(len(lx_issues), 2)
        self.assertTrue(all(not i["auto_fixable"] for i in lx_issues))

    def test_apply_grammar_fixes_sentinel_safe_full_and_selective(self) -> None:
        raw = (
            "Beginning \n"
            "In order to optimise calibration, the pipeline didn't alter CGMacros or EA.hy926 "
            "and/or PHF5A genes — it can't corrupt 99.3--100\\% or $1/\\sqrt{w}$ in Eq.~\\eqref{eq:1} "
            "\\cite{refA}. however, the the model checks color and behavior  , because it delves into data."
        )
        # 1. Selective fix applying ONLY a single contraction issue_id
        before = check_grammar_and_style(raw)
        cont_issue = next(i for i in before["issues"] if i["category"] == "contraction")
        sel = apply_grammar_fixes(raw, issue_ids=[cont_issue["id"]])
        self.assertTrue(sel["ok"])
        self.assertEqual(sel["applied_count"], 1)
        self.assertEqual(sel["applied_fixes"][0]["id"], cont_issue["id"])
        self.assertIn("did not", sel["fixed_text"])
        self.assertIn("Beginning", sel["fixed_text"])  # Untouched because not selected!

        # 2. Full safe auto-fix
        full = apply_grammar_fixes(raw, extra_protected_terms=["calibration"])
        self.assertTrue(full["ok"])
        for key in ("ok", "original_text", "fixed_text", "applied_count", "applied_fixes", "remaining_report"):
            self.assertIn(key, full)
        self.assertGreaterEqual(full["applied_count"], 8)
        self.assertGreater(full["remaining_report"]["score_0_100"], before["score_0_100"])

        fixed = full["fixed_text"]
        # Protected tokens MUST survive 100% verbatim!
        for protected in (
            "CGMacros", "EA.hy926", "PHF5A", "calibration",
            r"99.3--100\%", r"$1/\sqrt{w}$", r"\eqref{eq:1}", r"\cite{refA}",
        ):
            self.assertIn(protected, fixed, f"Protected token corrupted: {protected}")

        # Fixed defects MUST be gone
        self.assertNotIn("Beginning", fixed)
        self.assertNotIn("didn't", fixed)
        self.assertNotIn("can't", fixed)
        self.assertNotIn("and/or", fixed)
        self.assertNotIn("the the", fixed)
        self.assertNotIn("—", fixed)
        self.assertNotIn("delves into", fixed)
        self.assertIn("examines data", fixed)


if __name__ == "__main__":
    unittest.main()
