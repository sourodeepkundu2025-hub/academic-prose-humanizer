"""Iteration 1 Unit & Integration Tests:
- 6-Operator Academic Offline Structural Decompressor (`offline_decompressor.py`)
- Readability x Purpose x Strength Matrix & Multi-Draft Retention (`drafts[]`)
- Protected Terms / `--freeze-terms` Plumbing Across Engine, Plan, CLI, and MCP
- Per-Sentence Targeted Rewriting (`rewrite_single_sentence`)
- Zero-API Agent-Handoff (`prepare_handoff_packet` & `verify_handoff_output`)
- Neural-Aware Hybrid Candidate Ranking & New CLI / 15-Tool MCP Endpoints
"""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest import mock

_SRC_DIR = str(Path(__file__).resolve().parent.parent / "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

import prose_humanizer
from prose_humanizer.cli import main as cli_main
from prose_humanizer.detector import score_passage
from prose_humanizer.features import compute_trigram_jaccard
from prose_humanizer.invariants import verify_span_invariants
from prose_humanizer.locks_and_freeze import (
    SENTINEL_RE,
    freeze_protected_tokens,
    restore_protected_tokens,
    strip_latex_to_plain,
)
from prose_humanizer.mcp_server import handle_jsonrpc_message
from prose_humanizer.offline_decompressor import (
    build_decompression_profile,
    decompress_frozen_span,
)
from prose_humanizer.providers import BaseRewriteProvider, DeterministicOfflineProvider
from prose_humanizer.rewriter import (
    build_span_prompts,
    humanize_document,
    humanize_text,
    prepare_handoff_packet,
    rewrite_single_sentence,
    verify_handoff_output,
)


class _TwoCandMockProvider(BaseRewriteProvider):
    def __init__(self, cands: list[str]) -> None:
        super().__init__(name="mock_hybrid", model="mock-v2.1")
        self._cands = cands

    def rewrite_span(
        self,
        frozen_span: str,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.7,
        n: int = 1,
    ) -> list[str]:
        del frozen_span, system_prompt, user_prompt, temperature, n
        return list(self._cands)


class TestIter1OfflineDecompressor(unittest.TestCase):
    def test_telegraphic_latex_decompression_drops_mode_b_and_preserves_invariants(self) -> None:
        src = (
            r"For CGMacros this is a 23.2-fold error inflation from clipping; for OhioT1DM it is 18.6-fold. "
            r"Across many short-window settings, 99.3--100\% of the clipped estimator's error is one-sided, "
            r"consistent with the rectification bias created by Equation~(\ref{eq:clipped}). "
            r"As windows lengthen, the two estimators exhibit different empirical scaling. "
            r"The clipped-count error falls at approximately the rate expected for a $1/w$ bias term "
            r"created by the truncation boundary, whereas the signed-count error behaves closer to a "
            r"$1/\sqrt{w}$ noise reduction in the reported sweep. "
            r"The operational consequence is summarized in Table~\ref{tab:window}."
        )
        res = humanize_text(
            src,
            provider="deterministic_offline",
            readability="phd",
            purpose="journal_q1",
            strength="enhanced",
            return_drafts=3,
        )
        self.assertTrue(res["ok"])
        self.assertTrue(res["preservation_report"]["all_invariants_passed"])
        self.assertEqual(res["preservation_report"]["unresolved_sentinel_count"], 0)

        out = res["humanized_text"]
        # Exact preservation of cross-domain LaTeX, datasets, math, and escaped percent!
        for must_keep in ("CGMacros", "OhioT1DM", r"99.3--100\%", r"$1/w$", r"$1/\sqrt{w}$", r"\ref{eq:clipped}", r"\ref{tab:window}"):
            self.assertIn(must_keep, out)

        # Substantial structural Mode B drop & real trigram reduction!
        before_mb = res["before_detect"]["score_0_100"]
        after_mb = res["after_detect"]["score_0_100"]
        self.assertLessEqual(after_mb, before_mb - 10.0, f"Expected >=10 pt Mode B drop: {before_mb} -> {after_mb}")
        jacc = compute_trigram_jaccard(strip_latex_to_plain(src), strip_latex_to_plain(out))
        self.assertLessEqual(jacc, 0.70, f"Expected real structural rewrite (Jacc <= 0.70), got {jacc}")

        # Verify multi-draft retention returned >=2 distinct passing drafts!
        drafts = res["drafts"]
        self.assertGreaterEqual(len(drafts), 2)
        self.assertEqual(drafts[0]["text"], out)
        self.assertEqual(len({d["text"] for d in drafts}), len(drafts))
        for d in drafts:
            self.assertTrue(d["d1_d10_passed"])
            for k in ("draft_id", "text", "diff_tokens", "mode_b_score", "verdict", "spin_alert", "naturalness_score", "strategy"):
                self.assertIn(k, d)

    def test_clinical_and_bioinformatics_tokens_never_corrupted_including_dotted_cell_line(self) -> None:
        bio_src = (
            "In vitro RT-qPCR validation across THP-1 and EA.hy926 cell lines confirmed elevated expression "
            "of F5, PHF5A, BCL2A1, and CD8+ T cell markers (3.89 ± 0.32-fold, r = 0.87, p < 0.003). "
            "Standard cutoffs produced wide inter-hospital sensitivity gaps (up to 0.2644), whereas "
            "clinical rule-out thresholds compressed that hospital gap fourfold down to 0.0421--0.0656. "
            "The model didn't lose precision across validation cohorts."
        )
        res = humanize_text(
            bio_src,
            provider="deterministic_offline",
            readability="university",
            purpose="academic",
            strength="enhanced",
        )
        self.assertTrue(res["ok"])
        self.assertTrue(res["preservation_report"]["all_invariants_passed"])
        out = res["humanized_text"]
        # GAP-03 regression guard: EA.hy926 MUST NEVER become `EA. hy926`!
        self.assertIn("EA.hy926", out)
        self.assertNotIn("EA. hy926", out)
        for sym in ("RT-qPCR", "THP-1", "F5", "PHF5A", "BCL2A1", "CD8+", "3.89 ± 0.32-fold", "0.2644", "0.0421--0.0656"):
            self.assertIn(sym, out)
        # Academic contraction expansion (OP-6)
        self.assertNotIn("didn't", out.lower())
        self.assertIn("did not", out.lower())
        # Antithesis `whereas` eliminated & Mode B dropped!
        self.assertNotIn("whereas", out.lower())
        self.assertLess(res["after_detect"]["score_0_100"], res["before_detect"]["score_0_100"])

    def test_readability_purpose_strength_matrix_produces_distinct_profiles_and_outputs(self) -> None:
        sample = (
            "As windows lengthen, the two estimators exhibit different empirical scaling across short-window settings. "
            "The clipped-count error falls at approximately the rate expected for a bias term created by the truncation boundary, "
            "whereas the signed-count error behaves closer to a noise reduction in the reported sweep. "
            "Phase 2 audits prospective human-in-the-loop tumor-board match rates and subgroup conformal equity across diverse clinic cohorts. "
            "Only after prospective checks show clear workflow or diagnostic gains should Phase 3 open multi-center randomized controlled trials (CONSORT-AI)."
        )
        frz = freeze_protected_tokens(sample)

        # Strength differentiation: light vs balanced vs enhanced vs maximum
        out_light = decompress_frozen_span(frz["frozen_text"], strength="light", n=1, sentinel_map=frz["sentinel_map"])[0]
        out_bal = decompress_frozen_span(frz["frozen_text"], strength="balanced", n=1, sentinel_map=frz["sentinel_map"])[0]
        out_enh = decompress_frozen_span(frz["frozen_text"], strength="enhanced", n=1, sentinel_map=frz["sentinel_map"])[0]
        out_max = decompress_frozen_span(frz["frozen_text"], strength="maximum", n=1, sentinel_map=frz["sentinel_map"])[0]

        self.assertNotEqual(out_light, out_enh)
        self.assertNotEqual(out_light, out_bal)
        self.assertGreaterEqual(len({out_light, out_bal, out_enh, out_max}), 3)

        # Readability differentiation: high_school vs phd
        out_hs = decompress_frozen_span(
            frz["frozen_text"], readability="high_school", purpose="general", strength="enhanced", n=1, sentinel_map=frz["sentinel_map"]
        )[0]
        out_phd = decompress_frozen_span(
            frz["frozen_text"], readability="phd", purpose="journal_q1", strength="enhanced", n=1, sentinel_map=frz["sentinel_map"]
        )[0]
        self.assertNotEqual(out_hs, out_phd)
        self.assertIn("show", out_hs.lower())  # high_school simplifies `exhibit` -> `show`
        self.assertEqual(build_decompression_profile(readability="journalist").target_passive_band, (6.0, 14.0))
        self.assertEqual(build_decompression_profile(readability="phd", purpose="journal_q1").target_passive_band, (20.0, 30.0))

        # Multi-draft strategies produce 3 distinct invariant-safe variants!
        tri = decompress_frozen_span(frz["frozen_text"], strength="enhanced", n=3, sentinel_map=frz["sentinel_map"])
        self.assertEqual(len(tri), 3)
        self.assertEqual(len(set(tri)), 3)
        for cand in tri:
            rest = restore_protected_tokens(cand, frz["sentinel_map"])
            self.assertTrue(rest["ok"])
            ver = verify_span_invariants(sample, cand, sentinel_map=frz["sentinel_map"], include_mode_b_delta=False)
            self.assertTrue(ver["passed"], f"Invariant failure: {ver['violations']}")

    def test_custom_protected_terms_frozen_verbatim_across_rewriter_and_cli(self) -> None:
        text = (
            "In order to optimise execution, the custom sentinel-shielded module neurobridge-alpha "
            "delves into calibration drift across clinic cohorts while keeping baseline latency fixed."
        )
        res = humanize_text(
            text,
            provider="deterministic_offline",
            strength="enhanced",
            protected_terms=["neurobridge-alpha", "calibration drift"],
        )
        self.assertTrue(res["ok"])
        self.assertTrue(res["preservation_report"]["all_invariants_passed"])
        self.assertIn("neurobridge-alpha", res["humanized_text"])
        # Because `calibration drift` was explicitly frozen by user, OP-1 must NOT unpack it to `drift in calibration`!
        self.assertIn("calibration drift", res["humanized_text"])
        self.assertEqual(res["preservation_report"]["protected_terms"], ["neurobridge-alpha", "calibration drift"])


class TestIter1RewriterUpgrades(unittest.TestCase):
    def test_rewrite_single_sentence_modifies_only_target_and_respects_locks(self) -> None:
        s0 = "Baseline validation reached 0.912 AUROC across 120 held-out subjects (Table 1)."
        s1 = (
            "Across many short-window settings, standard cutoffs produced wide sensitivity gaps, "
            "whereas calibrated deferral bands compressed that gap across validation cohorts."
        )
        s2 = "Independent Type 3 hospital splits confirmed exact coverage parity (p = 0.44)."
        full = f"{s0} {s1} {s2}"

        res = rewrite_single_sentence(
            full,
            sentence_index=1,
            provider="deterministic_offline",
            strength="enhanced",
            n_alternatives=3,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["sentence_index"], 1)
        self.assertEqual(res["original_sentence"], s1)
        self.assertGreaterEqual(len(res["alternatives"]), 1)
        for alt in res["alternatives"]:
            self.assertTrue(alt["d1_d10_passed"])
            self.assertIn("diff_tokens", alt)
            self.assertIn("mode_b_delta", alt)
            # Surrounding sentences MUST remain 100% verbatim!
            self.assertTrue(alt["updated_text"].startswith(s0 + " "))
            self.assertTrue(alt["updated_text"].endswith(" " + s2))
        self.assertNotEqual(res["updated_text"], full)

        # Locked sentence cannot be modified
        locked_res = rewrite_single_sentence(
            full,
            sentence_index=0,
            locked_sentences=[s0],
        )
        self.assertFalse(locked_res["ok"])
        self.assertTrue(locked_res["locked"])
        self.assertEqual(locked_res["updated_text"], full)

    def test_zero_api_agent_handoff_prepare_and_verify_pass_and_fail_closed(self) -> None:
        locked_s = "All 420 cohort scans passed blinded quality review prior to modeling."
        edit_s = (
            "In order to optimise triage routing, this comprehensive framework delves into "
            "multifaceted calibration updates across 36 patients on TRIPOD+AI."
        )
        doc = f"{locked_s}\n\n{edit_s}"

        pkt = prepare_handoff_packet(
            doc,
            readability="phd",
            purpose="journal_q1",
            strength="enhanced",
            protected_terms=["triage routing"],
            locked_sentences=[locked_s],
        )
        self.assertTrue(pkt["ok"])
        self.assertEqual(pkt["frozen_span_count"], 1)
        self.assertGreaterEqual(pkt["locked_sentence_count"], 1)
        self.assertIn("⟦", pkt["frozen_text"])
        self.assertIn("triage routing", pkt["sentinel_map"].values())
        self.assertIn("TRIPOD+AI", pkt["sentinel_map"].values())
        self.assertIn("REQUIRED SENTINELS", pkt["ready_to_paste_prompt"])

        # 1. Valid external LLM reply (wrapped in markdown fence to test fence stripping!)
        good_frozen = pkt["frozen_text"].replace(
            "In order to optimise", "To optimize"
        ).replace(
            "this comprehensive framework delves into multifaceted calibration updates",
            "the full framework examines multi-part calibration updates",
        )
        ver_ok = verify_handoff_output(pkt, f"```text\n{good_frozen}\n```")
        self.assertTrue(ver_ok["ok"], f"Valid handoff failed: {ver_ok}")
        self.assertTrue(ver_ok["preservation_report"]["all_invariants_passed"])
        self.assertTrue(ver_ok["preservation_report"]["locked_sentences_ok"])
        self.assertIn(locked_s, ver_ok["humanized_text"])
        self.assertIn("TRIPOD+AI", ver_ok["humanized_text"])
        self.assertIn("triage routing", ver_ok["humanized_text"])
        self.assertNotIn("delves", ver_ok["humanized_text"].lower())
        self.assertEqual(ver_ok["preservation_report"]["unresolved_sentinel_count"], 0)

        # 2. Corrupt external LLM reply (drops sentinels and alters number 36 -> 99) -> fails closed!
        ver_bad = verify_handoff_output(pkt, "The model ignored everything across 99 patients.")
        self.assertFalse(ver_bad["ok"])
        self.assertEqual(ver_bad["humanized_text"], doc)  # Original preserved verbatim!
        self.assertEqual(ver_bad["spans"][0]["status"], "needs_review")
        self.assertTrue(any(code.startswith("D1:") for code in ver_bad["spans"][0]["violations_summary"]))

    def test_hybrid_candidate_ranking_prefers_lower_roberta_ai_logit(self) -> None:
        orig = "Across clinical sites, calibrated deferral bands kept worst-subgroup false-negative rates below 0.04."
        frz = freeze_protected_tokens(orig)
        cand_a = frz["frozen_text"].replace("kept", "maintained")
        cand_b = frz["frozen_text"].replace("Across clinical sites, calibrated deferral bands kept", "Calibrated bands for deferral maintained")

        # Mock offline neural oracle: cand_a spikes RoBERTa (+4.0), cand_b reads human (-3.5)
        fake_neural_ret = {
            "available": True,
            "backend": "mock",
            "features": [
                {"fdg_cross_rate": -0.05, "bino_ratio": 1.02, "ent_gpt2": 4.4, "ent_sd_gpt2": 2.0, "fakespot_logit": 4.0},
                {"fdg_cross_rate": -0.05, "bino_ratio": 1.02, "ent_gpt2": 4.4, "ent_sd_gpt2": 2.0, "fakespot_logit": -3.5},
            ],
        }
        fake_single = {
            "available": True,
            "backend": "mock",
            "features": [
                {"fdg_cross_rate": -0.05, "bino_ratio": 1.02, "ent_gpt2": 4.4, "ent_sd_gpt2": 2.0, "fakespot_logit": 1.0},
            ],
        }

        def _fake_neural(texts: list[str], **_kw: object) -> dict:
            if len(texts) == 2:
                return fake_neural_ret
            return {"available": True, "backend": "mock", "features": [fake_single["features"][0]] * len(texts)}

        with mock.patch("prose_humanizer.rewriter.score_texts_neural", side_effect=_fake_neural), \
             mock.patch("prose_humanizer.detector.score_texts_neural", side_effect=_fake_neural):
            res = humanize_text(
                orig,
                provider=_TwoCandMockProvider([cand_a, cand_b]),
                mode="hybrid",
                strength="maximum",
                candidates_per_pass=2,
                max_passes=1,
            )
        self.assertTrue(res["ok"])
        self.assertIn("bands for deferral", res["humanized_text"])

    def test_build_span_prompts_includes_anti_roberta_and_custom_terms(self) -> None:
        pkt = {
            "span_id": "SPAN_001",
            "frozen_text": "Text with ⟦TERM_001⟧.",
            "sentinel_map": {"⟦TERM_001⟧": "CustomMarker"},
            "protected_terms": ["CustomMarker"],
            "baseline_p_risk": 0.65,
            "prescriptions": [],
        }
        sys_p, usr_p = build_span_prompts(pkt, strength="enhanced")
        self.assertIn("neural classifier", sys_p.lower())
        self.assertIn("CustomMarker", usr_p)


class TestIter1CLIAnd15ToolMCP(unittest.TestCase):
    def test_cli_new_subcommands_and_flags_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            src = tdp / "draft.txt"
            src.write_text(
                "Baseline precision reached 0.91 across 40 cohorts.\n\n"
                "In order to optimise routing, the model didn't lose precision on custom-token-x and delves into calibration drift.\n",
                encoding="utf-8",
            )

            def _run_cli(argv: list[str]) -> tuple[int, dict]:
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = cli_main(argv)
                return rc, json.loads(buf.getvalue())

            # 1. `grammar --fix` with text --out
            fixed_out = tdp / "fixed.txt"
            rc, g_fix = _run_cli(["grammar", str(src), "--fix", "--out", str(fixed_out)])
            self.assertEqual(rc, 0)
            self.assertTrue(g_fix["ok"])
            self.assertGreater(g_fix["applied_count"], 0)
            self.assertTrue(fixed_out.is_file())
            self.assertIn("did not", fixed_out.read_text(encoding="utf-8").lower())

            # 2. `humanize --freeze-terms`
            rc, h_out = _run_cli(["humanize", str(src), "--freeze-terms", "custom-token-x,calibration drift"])
            self.assertEqual(rc, 0)
            self.assertIn("custom-token-x", h_out["humanized_text"])
            self.assertIn("calibration drift", h_out["humanized_text"])

            # 3. `plan --freeze-terms`
            plan_json = tdp / "plan.json"
            rc, p_out = _run_cli(["plan", str(src), "--threshold", "0.10", "--freeze-terms", "custom-token-x", "--out", str(plan_json)])
            self.assertEqual(rc, 0)
            self.assertIn("custom-token-x", p_out["protected_terms"])

            # 4. `rewrite-sentence`
            rc, rs_out = _run_cli(["rewrite-sentence", str(src), "--sentence-index", "1", "--freeze-terms", "custom-token-x"])
            self.assertEqual(rc, 0)
            self.assertTrue(rs_out["ok"])
            self.assertIn("Baseline precision reached 0.91 across 40 cohorts.", rs_out["updated_text"])
            self.assertIn("custom-token-x", rs_out["updated_text"])

            # 5. `handoff-prepare` + `handoff-verify`
            pkt_path = tdp / "handoff_pkt.json"
            rc, hp_out = _run_cli(["handoff-prepare", str(src), "--freeze-terms", "custom-token-x", "--out", str(pkt_path)])
            self.assertEqual(rc, 0)
            self.assertTrue(pkt_path.is_file())
            resp_path = tdp / "llm_reply.txt"
            resp_path.write_text(hp_out["frozen_text"].replace("delves into", "examines").replace("optimise", "optimize").replace("didn't", "did not"), encoding="utf-8")
            rc, hv_out = _run_cli(["handoff-verify", "--packet", str(pkt_path), "--response", str(resp_path)])
            self.assertEqual(rc, 0)
            self.assertTrue(hv_out["ok"])
            self.assertIn("custom-token-x", hv_out["humanized_text"])

    def test_mcp_4_new_tools_dispatch_cleanly(self) -> None:
        # 1. local_rewrite_sentence
        r_rs = handle_jsonrpc_message({
            "jsonrpc": "2.0",
            "id": 21,
            "method": "tools/call",
            "params": {
                "name": "local_rewrite_sentence",
                "arguments": {
                    "full_text": "First baseline sentence stays put. Standard cutoffs produced wide gaps, whereas clinical thresholds narrowed them.",
                    "sentence_index": 1,
                },
            },
        })
        self.assertFalse(r_rs["result"]["isError"])
        self.assertTrue(r_rs["result"]["structuredContent"]["ok"])
        self.assertTrue(r_rs["result"]["structuredContent"]["updated_text"].startswith("First baseline sentence stays put. "))

        # 2. local_grammar_fix
        r_gf = handle_jsonrpc_message({
            "jsonrpc": "2.0",
            "id": 22,
            "method": "tools/call",
            "params": {
                "name": "local_grammar_fix",
                "arguments": {"text": "The model didn't miss the the signal on EA.hy926."},
            },
        })
        self.assertFalse(r_gf["result"]["isError"])
        self.assertIn("did not", r_gf["result"]["structuredContent"]["fixed_text"].lower())
        self.assertIn("EA.hy926", r_gf["result"]["structuredContent"]["fixed_text"])

        # 3 & 4. local_handoff_prepare -> local_handoff_verify
        r_hp = handle_jsonrpc_message({
            "jsonrpc": "2.0",
            "id": 23,
            "method": "tools/call",
            "params": {
                "name": "local_handoff_prepare",
                "arguments": {
                    "text": "In order to optimise parameters, this comprehensive system delves into updates on TRIPOD+AI.",
                    "protected_terms": ["parameters"],
                },
            },
        })
        self.assertFalse(r_hp["result"]["isError"])
        pkt = r_hp["result"]["structuredContent"]
        self.assertTrue(pkt["ok"])

        r_hv = handle_jsonrpc_message({
            "jsonrpc": "2.0",
            "id": 24,
            "method": "tools/call",
            "params": {
                "name": "local_handoff_verify",
                "arguments": {
                    "packet": pkt,
                    "llm_response_text": pkt["frozen_text"].replace("In order to optimise", "To optimize").replace("delves into", "examines"),
                },
            },
        })
        self.assertFalse(r_hv["result"]["isError"])
        self.assertTrue(r_hv["result"]["structuredContent"]["ok"])
        self.assertIn("TRIPOD+AI", r_hv["result"]["structuredContent"]["humanized_text"])

    def test_public_sdk_exports_all_iter1_symbols(self) -> None:
        for sym in (
            "DecompressionProfile",
            "build_decompression_profile",
            "decompress_frozen_span",
            "rewrite_single_sentence",
            "prepare_handoff_packet",
            "verify_handoff_output",
            "apply_grammar_fixes",
            "check_invariants",
            "is_latex_text",
        ):
            self.assertTrue(hasattr(prose_humanizer, sym), f"Missing public export: {sym}")


class TestIter2bFluencyHardening(unittest.TestCase):
    """Iter 2b regression suite locking down all 5 fluency & semantic-safety fixes (FLU-1..FLU-5)."""

    def test_flu1_no_hyphen_slicing_in_op1(self) -> None:
        text = (
            "Stage 1 deploys the classical-surrogate triage gateway in silent shadow mode across partner clinics. "
            "Exploratory analysis examined admission gene expression based on subsequent heart-failure status."
        )
        for st in ("balanced", "enhanced", "maximum"):
            res = humanize_text(text, provider="deterministic_offline", strength=st)
            out = res["humanized_text"]
            self.assertTrue(res["ok"])
            self.assertTrue(res["preservation_report"]["all_invariants_passed"])
            # Must NEVER slice across hyphens (`classical-triage for the surrogate`, `heart-status of failure`, `status of heart-failure`)
            self.assertNotIn("classical-triage", out.lower())
            self.assertNotIn("heart-status", out.lower())
            self.assertNotIn("status of heart-failure", out.lower())
            self.assertIn("classical-surrogate", out)
            self.assertIn("heart-failure status", out)

    def test_flu2_semantic_safe_op2_pp_fronting(self) -> None:
        cases = [
            (
                "The absolute timings come from Python simulation code rather than operating-system kernel code.",
                lambda out: (
                    not out.lower().startswith("in the kernel")
                    and "avoiding operating-system" not in out.lower()
                    and "operating-system kernel code" in out
                ),
            ),
            (
                "The approach was less effective under severe scarcity, so a practical next step would be an automatic switch to claim-all admission in that case.",
                lambda out: not out.lower().startswith("in that case"),
            ),
            (
                "The diagnostic index was validated with out-of-fold AUC of 0.994 in the discovery cohort, and 0.874, 0.611 and 0.806 in the two independent validation cohorts.",
                lambda out: not out.lower().startswith("in the two independent") and "0.874, 0.611 and 0.806 in the two" in out,
            ),
            (
                "Inside each outer fold, the smooth hyperbolic-tangent transform bounds standardized clinical predictors into finite gate angles so patient outliers never wrap excessively around the Bloch sphere.",
                lambda out: out.startswith("Inside each outer fold,") and not out.rstrip(".").endswith("inside each outer fold"),
            ),
        ]
        for src, predicate in cases:
            frz = freeze_protected_tokens(src)
            cands = decompress_frozen_span(
                frz["frozen_text"],
                strength="maximum",
                n=3,
                sentinel_map=frz["sentinel_map"],
            )
            for cand in cands:
                restored = restore_protected_tokens(cand, frz["sentinel_map"])["restored_text"]
                self.assertTrue(predicate(restored), f"FLU-2 semantic regression on:\nSRC: {src}\nOUT: {restored}")

    def test_flu3_no_op3_passivization_on_coordinated_object_lists(self) -> None:
        src = (
            "Silent shadow mode checks live message latency, local intercept drift across scanner swaps, "
            "and clinician ease with binary alerts without altering care."
        )
        frz = freeze_protected_tokens(src)
        cands = decompress_frozen_span(
            frz["frozen_text"],
            strength="maximum",
            n=3,
            sentinel_map=frz["sentinel_map"],
        )
        for cand in cands:
            restored = restore_protected_tokens(cand, frz["sentinel_map"])["restored_text"]
            # Must NEVER split the 3-item coordinated object list with `is checked by Silent shadow mode, ...`
            self.assertNotRegex(restored, r"is\s+checked\s+by\s+silent\s+shadow\s+mode\s*,", f"FLU-3 broken list passive: {restored}")
            self.assertNotIn("live message latency is checked", restored.lower())

    def test_flu4_proper_noun_org_and_single_newline_headings_preserved(self) -> None:
        src = (
            "7. Discussion and limitations\n"
            "Signature performance was confirmed in three independent validation cohorts using cell lines "
            "(THP-1 TIB-202 and EA.hy926 CRL-2922) authenticated by the American Type Culture Collection (ATCC).\n"
            "Results: The diagnostic index achieved 0.94 AUC across both independent hospital cohorts.\n"
            "8. Conclusion\n"
            "This study finds that three-level safety checks reduced verification work by 37-43% in scalability tests.\n"
            "Index Terms—Wound classification, Vision Foundation Models, DINOv2, Selective Prediction."
        )
        res = humanize_text(src, provider="deterministic_offline", strength="enhanced")
        out = res["humanized_text"]
        self.assertTrue(res["ok"])
        self.assertTrue(res["preservation_report"]["all_invariants_passed"])
        self.assertTrue(res["preservation_report"]["locked_sentences_ok"])
        # Proper noun organization casing intact
        self.assertIn("American Type Culture Collection (ATCC)", out)
        # Single-newline headings, section labels, and Index Terms preserved on their own lines verbatim
        lines = out.splitlines()
        self.assertEqual(lines[0], "7. Discussion and limitations")
        self.assertIn("8. Conclusion", lines)
        self.assertTrue(any(ln.startswith("Results:") for ln in lines), f"Lost Results: line break in:\n{out}")
        self.assertEqual(
            lines[-1],
            "Index Terms—Wound classification, Vision Foundation Models, DINOv2, Selective Prediction.",
        )

    def test_flu5_idiomatic_driven_order_compound_integrity_anti_echo_and_compact_span(self) -> None:
        # 5a. `-driven` two-word noun phrase stays intact (no regex backtracking split!)
        s_driven = "BENCH-OPT's learning-driven optimization mechanism delves into iterative feedback to improve solution quality."
        r_driven = humanize_text(s_driven, provider="deterministic_offline", strength="enhanced")
        out_driven = r_driven["humanized_text"]
        self.assertNotIn("optimization driven by learning mechanism", out_driven.lower())
        self.assertIn("optimization mechanism driven by learning", out_driven.lower())

        # 5b. Bound compound `classical surrogate` is never split (`classical throughput of the surrogate`)
        s_comp = (
            "Across every outer split, selective conformal gates routed ambiguous borderline scans to specialist "
            "review while preserving matched classical surrogate throughput."
        )
        r_comp = humanize_text(s_comp, provider="deterministic_offline", strength="enhanced")
        out_comp = r_comp["humanized_text"]
        self.assertNotIn("classical throughput of the surrogate", out_comp.lower())
        self.assertIn("classical surrogate", out_comp.lower())

        # 5c. Anti-preposition-echo prevents triple `across ... across ... across` stutters
        s_echo = "Phase 2 audits prospective tumor-board match rates and subgroup conformal equity across diverse clinic cohorts."
        r_echo = humanize_text(s_echo, provider="deterministic_offline", strength="enhanced")
        out_echo = r_echo["humanized_text"]
        self.assertLessEqual(len(re.findall(r"\bacross\b", out_echo.lower())), 1, f"Preposition echo in: {out_echo}")

        # 5d. Compact 2-sentence dense Methods span decompresses cleanly below Mode B <= 35 with End-Weight passive & D1-D10 pass
        s_compact = (
            r"Inside bit-identical epistemic and zero-budget conformal gates, quantum second opinions faced "
            r"five matched classical surrogates, entanglement-free controls, disjoint Mondrian sets, exact "
            r"Shapley attribution, and equity checks. Full 25-fold benchmarks and noise sweeps ran in "
            r"calibrated simulation, complemented by a 122-circuit (124,928-shot, 35.0\,s) physical QPU "
            r"Heron v2 (\texttt{device\_a}) batch spanning 36 unseen borderline patients and 12 Swap-Test circuits."
        )
        r_compact = humanize_text(s_compact, provider="deterministic_offline", strength="enhanced")
        self.assertTrue(r_compact["ok"])
        self.assertTrue(r_compact["preservation_report"]["all_invariants_passed"])
        self.assertGreaterEqual(
            r_compact["before_detect"]["score_0_100"] - r_compact["after_detect"]["score_0_100"],
            20.0,
        )
        self.assertLessEqual(
            r_compact["after_detect"]["score_0_100"],
            35.0,
            f"Compact span Mode B still >35: {r_compact['after_detect']['score_0_100']} | {r_compact['humanized_text']}",
        )
        self.assertEqual(r_compact["preservation_report"]["after_spin_alerts"], 0)
        self.assertTrue(r_compact["humanized_text"].startswith("Inside bit-identical"))
        self.assertIn("That calibrated simulation was also complemented by", r_compact["humanized_text"])


if __name__ == "__main__":
    unittest.main()
