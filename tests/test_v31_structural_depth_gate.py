"""Comprehensive V3.1 Fail-Closed Structural-Depth, Anti-Compression, BB-4 Seam & BB-5 250w Gate Tests.

Covers:
  - GATE-1: Rejects shallow in-place paraphrases (`SeqRatio`, `order_concord`, `3g-Jaccard`),
            article-starved / preposition-stuffed prose (`articles_per_1k`, `prep_to_article_ratio`),
            and flat-cadence 3+ sentence spans (`cv_sl`, `adj_delta_sl`, `op_dom_pct`) EVEN WHEN Mode B <= 10/100;
            accepts genuinely decompressed deep rewrites; protects short (<35w) spans from false cadence blocks.
  - GATE-2: Permanently deletes `+8.0` `final_pass_safe_accept` degradation loophole; exhausted retries
            fail closed to `NEEDS_REVIEW` (never `VERIFIED`) and preserve original text verbatim on apply.
  - GATE-3: Enforces `BB-4` hard seam-window gate (`seam_p <= 0.42`) with explicit seam repair feedback.
  - GATE-4: Pre-certify `BB-5` full-manuscript 250w overlapping sliding-window audit in `apply_and_certify`,
            recording `hot_windows_250w` and `locked_white_bleed_warnings` in audit receipt JSON and blocking
            under `strict_window_250w_gate=True`.
  - V3.1 Contracts, Adaptive WHITE-Anchored MTLD, `document_white_profile`, `BB-5` planner tags,
    `ING-6` one-sentence-per-line patch formatting, and hardened `hooks/post_rewrite_gate.py`.
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

_REPO_ROOT = Path(__file__).resolve().parent.parent
_SRC_DIR = str(_REPO_ROOT / "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from prose_humanizer.contracts_loader import (
    CONTRACT_NAMES,
    get_repo_contracts_dir,
    load_all_contracts,
    resolve_preset,
    validate_contracts,
)
from prose_humanizer.harness import HumanizerHarness
from prose_humanizer.invariants import verify_span_invariants
from prose_humanizer.planner_and_patcher import (
    apply_verified_patches,
    create_rewrite_plan,
    verify_plan_candidates,
)


# 3-sentence ~78w technical prose span (zero articles, heavy preposition & hyphen stacking, uniform lengths)
_TELEGRAPHIC_ORIG = (
    "Mid-circuit measurement paired with real-time classical feed-forward inside OpenQASM 3 and Qiskit "
    "lets dynamic circuits bypass linear swap depth via conditional Pauli updates in control flow. "
    "Calibration-conditioned arbitration handles coherence-scaled stalls across fixed-site compilation "
    "pipelines during mixed-workload execution on heavy-hex hardware lattices. "
    "Error-mitigated telemetry benchmarks track readout fidelity across twelve batch queues without "
    "adding extra routing latency under uniform XY4 decoupling."
)

# Shallow in-place swap: preserves left-to-right order, stays article-starved & uniform cadence
_SHALLOW_ARTICLE_STARVED_CAND = (
    "Mid-circuit measurement combined with real-time classical feed-forward inside OpenQASM 3 and Qiskit "
    "lets dynamic circuits avoid linear swap depth via conditional Pauli updates in control flow. "
    "Calibration-conditioned arbitration manages coherence-scaled stalls across fixed-site compilation "
    "pipelines during mixed-workload execution on heavy-hex hardware lattices. "
    "Error-mitigated telemetry benchmarks record readout fidelity across twelve batch queues without "
    "adding extra routing latency under uniform XY4 decoupling."
)

# Deep Walter-level V3.1 structural re-anchoring:
# - Inverted discourse order (readout/XY4 -> arbitration/stalls -> OpenQASM 3/Qiskit dynamic circuits)
# - Natural articles (`the`/`a`/`an` >= 50/1k), low prep/art ratio (<= 2.5), high func_word_pct (>= 28%)
# - Asymmetric 3-sentence rhythm (~12w, ~35w, ~24w -> CV >= 0.40, adj |ΔL| >= 15w)
# - Diverse non-domain openers (op_dom_pct <= 33.3%), word delta <= +20%, and zero D1-D10 corruption!
_DEEP_DECOMPRESSED_CAND = (
    "Twelve batch queues keep stable readout fidelity without extra latency under uniform XY4 decoupling. "
    "When a mixed-workload run executes on a heavy-hex lattice, an arbitration policy conditioned "
    "on calibration resolves the stalls scaled by coherence during fixed-site compilation, holding the "
    "error-mitigated telemetry benchmarks steady across every batch. "
    "Inside OpenQASM 3 and Qiskit, the conditional Pauli updates in control flow let a dynamic circuit "
    "using mid-circuit measurement and real-time feed-forward avoid linear swap depth."
)


def _apply_sentinels(text: str, sentinel_map: dict[str, str]) -> str:
    """Replace frozen literal tokens in a test candidate with their exact harness sentinels."""
    out = text
    for skey, sval in sorted(sentinel_map.items(), key=lambda kv: -len(kv[1])):
        out = out.replace(sval, skey, 1)
    return out


class TestV31ContractsAndPlanner(unittest.TestCase):
    def test_v31_contracts_validate_parity_and_adaptive_white_mtld(self) -> None:
        val = validate_contracts()
        self.assertTrue(val["ok"], f"validate_contracts failed: {val}")
        self.assertTrue(val["bundled_parity_checked"])
        self.assertTrue(val["bundled_parity_ok"])

        contracts = load_all_contracts()
        self.assertEqual(contracts["harness"]["engine_version"], "3.1.0")
        self.assertEqual(contracts["presets"]["engine_version"], "3.1.0")
        self.assertEqual(contracts["invariants"]["engine_version"], "3.1.0")

        pol = contracts["harness"]["policies"]
        for key in (
            "enforce_structural_depth_gate",
            "forbid_final_pass_degradation_accept",
            "enforce_bb4_seam_hard_gate",
            "enforce_window_250w_gate",
        ):
            self.assertTrue(pol[key], f"Expected policy {key}=true")

        self.assertIn("on_window_250w_audit", contracts["harness"]["events"]["definitions"])
        self.assertIn("FLU-6", contracts["invariants"]["fluency_guards"])
        self.assertIn("BB-5", contracts["invariants"]["boundary_bridges"])

        # Per-strength V3.1 thresholds exact check
        expected = {
            "light": (34.0, 3.8, 72.0, 0.78, 0.86, 7.0, 42.0),
            "balanced": (38.0, 3.4, 66.0, 0.68, 0.78, 8.5, 38.0),
            "enhanced": (40.0, 3.0, 60.0, 0.56, 0.70, 9.5, 35.0),
            "maximum": (42.0, 2.8, 56.0, 0.48, 0.60, 10.5, 32.0),
        }
        for s_k, vals in expected.items():
            rp = resolve_preset("phd", "journal_q1", s_k, "third_person_strict")
            self.assertEqual(
                (
                    rp["articles_per_1k_min"],
                    rp["prep_art_ratio_max"],
                    rp["hyphen_stack_max_per_1k"],
                    rp["seq_ratio_max"],
                    rp["order_concord_max"],
                    rp["adj_delta_sl_min"],
                    rp["op_dom_max"],
                ),
                vals,
            )
            self.assertEqual(rp["mtld_mode"], "adaptive_white_anchor")
            self.assertFalse(rp["adaptive_mtld_applied"])

        # Adaptive WHITE-anchored MTLD: min(preset_mtld_max, max(155.0, doc_white_mtld + 35.0))
        rp_calleap = resolve_preset(
            "phd",
            "journal_q1",
            "enhanced",
            "third_person_strict",
            doc_white_profile={"median_mtld": 138.5},
        )
        self.assertTrue(rp_calleap["adaptive_mtld_applied"])
        self.assertEqual(rp_calleap["mtld_max"], 173.5)
        self.assertLessEqual(rp_calleap["mtld_min"], rp_calleap["mtld_max"])

        # Floor at 155.0 when doc_white_mtld is very low
        rp_low = resolve_preset(
            "phd",
            "journal_q1",
            "enhanced",
            "third_person_strict",
            doc_white_profile={"median_mtld": 100.0},
        )
        self.assertEqual(rp_low["mtld_max"], 155.0)

        # Tampering a V3.1 fail-closed policy must fail validate_contracts()
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            repo_dir = get_repo_contracts_dir()
            for name in CONTRACT_NAMES:
                (tdp / f"{name}.toml").write_bytes((repo_dir / f"{name}.toml").read_bytes())
            h_txt = (tdp / "harness.toml").read_text(encoding="utf-8")
            (tdp / "harness.toml").write_text(
                h_txt.replace("forbid_final_pass_degradation_accept = true", "forbid_final_pass_degradation_accept = false"),
                encoding="utf-8",
            )
            bad_val = validate_contracts(contracts_dir=tdp, check_bundled_parity=False)
            self.assertFalse(bad_val["ok"])
            self.assertTrue(any("forbid_final_pass_degradation_accept" in e for e in bad_val["errors"]))

    def test_planner_white_profile_bb5_bleed_tag_and_ing6_newline_preservation(self) -> None:
        tex_content = (
            r"\documentclass{article}" + "\n"
            r"\begin{document}" + "\n"
            r"\section{Introduction}" + "\n"
            "The first locked benchmark establishes a clean reference on 42 held-out instances across a single lattice.\n"
            "A second locked control confirms that the baseline calibration stays within 1.2 percent across every run.\n"
            "This comprehensive methodology delves into intricate multifaceted optimization across realms to establish pivotal synergy.\n"
            "A third locked check reports the final readout accuracy of 94.8 percent after post-processing.\n"
            r"\end{document}" + "\n"
        )
        flags_md = (
            "[WHITE] The first locked benchmark establishes a clean reference on 42 held-out instances across a single lattice.\n"
            "[WHITE] A second locked control confirms that the baseline calibration stays within 1.2 percent across every run.\n"
            "[CYAN] This comprehensive methodology delves into intricate multifaceted optimization across realms to establish pivotal synergy.\n"
            "[WHITE] A third locked check reports the final readout accuracy of 94.8 percent after post-processing.\n"
        )
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            src = tdp / "paper.tex"
            t_md = tdp / "flags.md"
            out_tex = tdp / "paper_patched.tex"
            src.write_text(tex_content, encoding="utf-8")
            t_md.write_text(flags_md, encoding="utf-8")

            plan = create_rewrite_plan(src, turnitin_path=t_md)
            self.assertEqual(plan["status"], "OK")
            self.assertIsNotNone(plan["document_white_profile"])
            wp = plan["document_white_profile"]
            for key in (
                "median_mtld",
                "articles_per_1k",
                "prep_art_ratio",
                "hyphen_stack_rate",
                "mean_sl",
                "cv_sl",
                "adj_delta_sl",
                "op_dom_pct",
            ):
                self.assertIn(key, wp)
            self.assertGreater(wp["articles_per_1k"], 40.0)

            self.assertEqual(len(plan["packets"]), 1)
            pkt = plan["packets"][0]
            # Borders 3 locked WHITE sentences inside 250w -> BB-5 bleed risk MUST be True!
            self.assertTrue(pkt["adjacent_locked_white_bleed_risk"])
            self.assertGreaterEqual(pkt["adjacent_locked_white_count"], 3)

            # ING-6: Replace the 1-line CYAN sentence with a 2-sentence rewrite; must stay one-sentence-per-line!
            cand_two_sents = (
                "The optimization methodology coordinates multi-criteria updates across all study cohorts. "
                "This calibration procedure strengthens joint stability during repeated runs."
            )
            ver = verify_plan_candidates(plan, {pkt["span_id"]: [cand_two_sents]})
            self.assertTrue(ver["ok"], f"verify failed: {ver}")
            receipt = apply_verified_patches(src, plan, ver, out_tex)
            self.assertTrue(receipt["ok"], f"apply failed: {receipt}")
            self.assertTrue(receipt["clean_sentence_lock_verification"]["ok"])

            patched_lines = out_tex.read_text(encoding="utf-8").splitlines()
            self.assertIn(
                "The first locked benchmark establishes a clean reference on 42 held-out instances across a single lattice.",
                patched_lines,
            )
            self.assertIn(
                "The optimization methodology coordinates multi-criteria updates across all study cohorts.",
                patched_lines,
            )
            self.assertIn(
                "This calibration procedure strengthens joint stability during repeated runs.",
                patched_lines,
            )
            self.assertIn(
                "A third locked check reports the final readout accuracy of 94.8 percent after post-processing.",
                patched_lines,
            )


class TestV31StructuralDepthAndFailClosedGates(unittest.TestCase):
    def test_gate1_rejects_shallow_article_starved_and_flat_cadence_even_when_mode_b_low(self) -> None:
        """GATE-1: Rejects shallow/article-starved/flat-cadence rewrites EVEN WHEN Mode B <= 10/100,
        then accepts a deeply restructured, article-rich, asymmetric candidate on retry!"""
        with tempfile.TemporaryDirectory() as td:
            harness = HumanizerHarness(session_dir=Path(td) / "sessions")
            st = harness.start_session(
                _TELEGRAPHIC_ORIG,
                readability="phd",
                purpose="journal_q1",
                strength="enhanced",
                voice_policy="third_person_strict",
                max_passes=3,
                target_score=95.0,  # Intentionally permissive Mode B target to prove GATE-1 never rubber-stamps!
            )
            self.assertTrue(st["ok"])
            sid = st["session_id"]
            d1 = harness.next_span(sid)
            span_id = d1["span_id"]

            # Attempt 1: Shallow article-starved candidate with flat cadence -> MUST BE REJECTED!
            # Explicitly force Mode B to 6.5/100 (<= 10/100) to prove GATE-1 never rubber-stamps low Mode B!
            from prose_humanizer import harness as harness_mod

            real_score = harness_mod._score_passage_compat

            def _mock_low_mode_b(text: str, **kwargs):
                res = dict(real_score(text, **kwargs))
                res["p_risk"] = 0.065
                res["score_0_100"] = 6.5
                res["risk_0_100"] = 6.5
                return res

            shallow_frozen = _apply_sentinels(_SHALLOW_ARTICLE_STARVED_CAND, d1["sentinel_map"])
            with mock.patch.object(harness_mod, "_score_passage_compat", side_effect=_mock_low_mode_b):
                sub_shallow = harness.submit_candidate(sid, span_id, shallow_frozen, actor="structural-rewriter")
            self.assertFalse(sub_shallow["ok"], f"GATE-1 failed to reject shallow candidate: {sub_shallow}")
            self.assertEqual(sub_shallow["status"], "RETRY_REQUIRED")
            self.assertFalse(sub_shallow["v31_gate_passed"])

            failed_rules = {f["rule"] for f in sub_shallow["v31_gate_failures"]}
            self.assertIn("STRUCTURAL_DEPTH_TRIGRAM_JACCARD", failed_rules)
            self.assertIn("STRUCTURAL_DEPTH_SEQ_RATIO", failed_rules)
            self.assertIn("STRUCTURAL_DEPTH_ORDER_CONCORDANCE", failed_rules)
            self.assertIn("ANTI_COMPRESSION_ARTICLE_STARVATION", failed_rules)
            self.assertIn("ANTI_COMPRESSION_PREP_ART_RATIO", failed_rules)
            self.assertIn("CADENCE_FLAT_CV", failed_rules)
            self.assertIn("CADENCE_FLAT_ADJ_DELTA", failed_rules)
            # Every failed metric must appear in actionable retry diagnostics!
            joined_fb = "\n".join(sub_shallow["rejection_reasons"])
            self.assertIn("SeqRatio", joined_fb)
            self.assertIn("articles_per_1k", joined_fb)
            self.assertIn("prep_to_article_ratio", joined_fb)

            # Attempt 2: Deep decompressed, article-rich, inverted-order, asymmetric candidate -> VERIFIED!
            d2 = harness.next_span(sid)
            self.assertGreater(len(d2["prior_feedback"]), 0)
            deep_frozen = _apply_sentinels(_DEEP_DECOMPRESSED_CAND, d2["sentinel_map"])
            sub_deep = harness.submit_candidate(sid, span_id, deep_frozen, actor="structural-rewriter")
            self.assertTrue(sub_deep["ok"], f"Deep decompressed candidate unexpectedly rejected: {sub_deep}")
            self.assertEqual(sub_deep["status"], "VERIFIED")
            self.assertTrue(sub_deep["v31_gate_passed"])
            self.assertEqual(sub_deep["v31_gate_failures"], [])
            self.assertLessEqual(sub_deep["structural_distance"]["seq_ratio"], 0.56)
            self.assertLessEqual(sub_deep["structural_distance"]["content_order_concordance"], 0.70)
            self.assertGreaterEqual(sub_deep["v31_metrics"]["articles_per_1k"], 40.0)
            self.assertLessEqual(sub_deep["v31_metrics"]["prep_to_article_ratio"], 3.0)
            self.assertGreaterEqual(sub_deep["v31_metrics"]["cv_sl"], 0.38)
            self.assertGreaterEqual(sub_deep["v31_metrics"]["adj_delta_sl"], 9.5)

    def test_gate1_short_span_allows_legitimate_rewrite_and_blocks_verbatim_copy(self) -> None:
        """Short (<35w) 1-sentence spans skip degenerate 3-sentence cadence gates while still blocking verbatim copies."""
        short_orig = (
            "In order to optimise parameters across 36 patients on TRIPOD+AI, "
            "the comprehensive framework delves into calibration updates."
        )
        with tempfile.TemporaryDirectory() as td:
            harness = HumanizerHarness(session_dir=Path(td) / "sessions")
            st = harness.start_session(
                short_orig,
                readability="phd",
                purpose="journal_q1",
                strength="enhanced",
                max_passes=2,
                target_score=95.0,
            )
            sid = st["session_id"]
            d1 = harness.next_span(sid)
            # Verbatim copy -> rejected by short-span shallow-copy guard
            sub_copy = harness.submit_candidate(sid, d1["span_id"], d1["frozen_text"], actor="structural-rewriter")
            self.assertFalse(sub_copy["ok"])
            self.assertEqual(sub_copy["status"], "RETRY_REQUIRED")
            copy_rules = {f["rule"] for f in sub_copy["v31_gate_failures"]}
            self.assertTrue(
                "STRUCTURAL_DEPTH_SEQ_RATIO_SHORT" in copy_rules or "STRUCTURAL_DEPTH_TRIGRAM_JACCARD_SHORT" in copy_rules
            )
            # Legitimate short rewrite -> VERIFIED without false 3-sentence CV/adj_delta blocks
            d2 = harness.next_span(sid)
            clean_short = (
                d2["frozen_text"]
                .replace("In order to optimise", "To optimize")
                .replace("the comprehensive framework delves into", "the clinical pipeline adjusts")
            )
            sub_ok = harness.submit_candidate(sid, d2["span_id"], clean_short, actor="structural-rewriter")
            self.assertTrue(sub_ok["ok"], f"Legitimate short rewrite falsely blocked: {sub_ok}")
            self.assertEqual(sub_ok["status"], "VERIFIED")

    def test_gate1_post_rewrite_gate_hook_enforces_structural_depth_flag(self) -> None:
        """Hardened hooks/post_rewrite_gate.py blocks shallow/article-starved spans under --enforce-structural-depth."""
        script = _REPO_ROOT / "hooks" / "post_rewrite_gate.py"
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            f_orig = tdp / "orig.txt"
            f_shallow = tdp / "shallow.txt"
            f_deep = tdp / "deep.txt"
            f_orig.write_text(_TELEGRAPHIC_ORIG, encoding="utf-8")
            f_shallow.write_text(_SHALLOW_ARTICLE_STARVED_CAND, encoding="utf-8")
            f_deep.write_text(_DEEP_DECOMPRESSED_CAND, encoding="utf-8")

            cp_rej = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(script),
                    "--original",
                    str(f_orig),
                    "--candidate",
                    str(f_shallow),
                    "--preset",
                    "phd:journal_q1:enhanced",
                    "--enforce-structural-depth",
                ],
                capture_output=True,
                text=True,
                cwd=str(_REPO_ROOT),
                check=False,
            )
            self.assertEqual(cp_rej.returncode, 2, cp_rej.stdout + cp_rej.stderr)
            res_rej = json.loads(cp_rej.stdout)
            self.assertFalse(res_rej["ok"])
            self.assertEqual(res_rej["status"], "REJECT")
            pv_rules = {v["rule"] for v in res_rej["preset_violations"]}
            self.assertIn("STRUCTURAL_DEPTH_SEQ_RATIO", pv_rules)
            self.assertIn("ANTI_COMPRESSION_ARTICLE_STARVATION", pv_rules)

            cp_ok = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(script),
                    "--original",
                    str(f_orig),
                    "--candidate",
                    str(f_deep),
                    "--preset",
                    "phd:journal_q1:enhanced",
                    "--enforce-structural-depth",
                ],
                capture_output=True,
                text=True,
                cwd=str(_REPO_ROOT),
                check=False,
            )
            self.assertEqual(cp_ok.returncode, 0, cp_ok.stdout + cp_ok.stderr)
            res_ok = json.loads(cp_ok.stdout)
            self.assertTrue(res_ok["ok"])
            self.assertEqual(res_ok["status"], "PASS")
            self.assertEqual(res_ok["preset_violations"], [])
            self.assertEqual(
                [
                    f for f in res_ok["v31_gate_failures"]
                    if f.get("gate") in {"structural_depth", "anti_compression", "cadence", "opener_diversity", "bb4_seam"}
                ],
                [],
            )

    def test_gate2_exhausted_retries_never_accept_degraded_or_failing_candidate_as_verified(self) -> None:
        """GATE-2: Exhausted retries with a failing or degraded (+8.0) candidate MUST fail closed to NEEDS_REVIEW."""
        with tempfile.TemporaryDirectory() as td:
            harness = HumanizerHarness(session_dir=Path(td) / "sessions")
            st = harness.start_session(
                _TELEGRAPHIC_ORIG,
                readability="phd",
                purpose="journal_q1",
                strength="enhanced",
                max_passes=2,
                target_score=35.0,
            )
            sid = st["session_id"]
            d1 = harness.next_span(sid)
            span_id = d1["span_id"]

            # Attempt 1 & Attempt 2 both submit shallow D1-D10-passing candidates (would have been stamped VERIFIED
            # by v3.0's `+8.0` `final_pass_safe_accept` loophole!) -> MUST fail closed to NEEDS_REVIEW!
            shallow_frozen = _apply_sentinels(_SHALLOW_ARTICLE_STARVED_CAND, d1["sentinel_map"])
            r1 = harness.submit_candidate(sid, span_id, shallow_frozen, actor="structural-rewriter")
            self.assertFalse(r1["ok"])
            self.assertEqual(r1["status"], "RETRY_REQUIRED")
            self.assertEqual(r1["attempts_remaining"], 1)

            r2 = harness.submit_candidate(sid, span_id, shallow_frozen, actor="structural-rewriter")
            self.assertFalse(r2["ok"], f"GATE-2 violated: exhausted retry was wrongly accepted: {r2}")
            self.assertEqual(r2["status"], "NEEDS_REVIEW")
            self.assertEqual(r2["attempts_remaining"], 0)
            self.assertFalse(r2["v31_gate_passed"])

            # Verify status reports 0 VERIFIED, 1 NEEDS_REVIEW, and apply_and_certify preserves original verbatim!
            snap = harness.get_status(sid)
            self.assertEqual(snap["verified_spans"], 0)
            self.assertEqual(snap["needs_review_spans"], 1)
            cert = harness.apply_and_certify(sid)
            self.assertTrue(cert["ok"])
            self.assertEqual(cert["applied_span_ids"], [])
            self.assertEqual(cert["humanized_text"], _TELEGRAPHIC_ORIG)

    def test_gate3_bb4_seam_window_above_042_hard_rejected(self) -> None:
        """GATE-3: Candidate passing isolated target + structural depth, yet pushing BB-4 seam_p > 0.42, is hard-rejected."""
        locked_before = "Baseline telemetry on twelve held-out circuits established an invariant calibration reference."
        locked_after = "Subsequent validation batches retained exact coverage parity across every hardware node."
        para = f"{locked_before} {_TELEGRAPHIC_ORIG} {locked_after}"

        with tempfile.TemporaryDirectory() as td:
            harness = HumanizerHarness(session_dir=Path(td) / "sessions")
            st = harness.start_session(
                para,
                readability="phd",
                purpose="journal_q1",
                strength="enhanced",
                locked_sentences=[locked_before, locked_after],
                max_passes=2,
                target_score=35.0,
            )
            self.assertTrue(st["ok"])
            sid = st["session_id"]
            d1 = harness.next_span(sid)
            span_id = d1["span_id"]
            self.assertIn("Baseline telemetry", d1["context_before_locked_readonly"])
            self.assertIn("Subsequent validation", d1["context_after_locked_readonly"])

            # Simulate isolated candidate scoring cleanly (18/100) while assembled BB-4 seam window spikes to 0.58 (> 0.42)
            from prose_humanizer import harness as harness_mod

            real_score = harness_mod._score_passage_compat

            def _mock_seam_spike(text: str, **kwargs):
                res = dict(real_score(text, **kwargs))
                if "Baseline telemetry" in text and "Subsequent validation" in text:
                    res["p_risk"] = 0.58
                    res["score_0_100"] = 58.0
                    res["risk_0_100"] = 58.0
                else:
                    res["p_risk"] = 0.18
                    res["score_0_100"] = 18.0
                    res["risk_0_100"] = 18.0
                return res

            deep_frozen = _apply_sentinels(_DEEP_DECOMPRESSED_CAND, d1["sentinel_map"])
            with mock.patch.object(harness_mod, "_score_passage_compat", side_effect=_mock_seam_spike):
                sub = harness.submit_candidate(sid, span_id, deep_frozen, actor="structural-rewriter")

            self.assertFalse(sub["ok"], f"GATE-3 failed to block BB-4 seam spike: {sub}")
            self.assertEqual(sub["status"], "RETRY_REQUIRED")
            self.assertGreater(sub["seam_p_risk"], 0.42)
            failed_rules = {f["rule"] for f in sub["v31_gate_failures"]}
            self.assertIn("BB4_SEAM_WINDOW_EXCEEDED", failed_rules)
            self.assertTrue(
                any("BB-4" in r or "seam" in r.lower() for r in sub["rejection_reasons"]),
                f"Expected explicit BB-4 seam feedback in {sub['rejection_reasons']}",
            )

    def test_gate4_apply_and_certify_250w_window_audit_flags_hot_and_locked_white_bleed(self) -> None:
        """GATE-4: apply_and_certify runs pre-certify 250w window audit, records hot_windows_250w &
        locked_white_bleed_warnings in receipt JSON, and blocks under strict_window_250w_gate=True."""
        locked_white_1 = (
            "The calibration study evaluated twelve quantum processors over a four-week measurement campaign "
            "using randomized benchmarking sequences with verified readout error mitigation."
        )
        locked_white_2 = (
            "Each hardware node maintained stable two-qubit gate fidelity across the baseline reference runs "
            "while logging exact confusion matrices for every experimental batch."
        )
        # Build a ~280w document combining locked WHITE neighbors + a hot rewritten zone
        doc_text = "\n\n".join([locked_white_1, locked_white_2, _TELEGRAPHIC_ORIG, _TELEGRAPHIC_ORIG])

        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            harness = HumanizerHarness(session_dir=tdp / "sessions")
            st = harness.start_session(
                doc_text,
                readability="phd",
                purpose="journal_q1",
                strength="enhanced",
                locked_sentences=[locked_white_1, locked_white_2],
                max_passes=2,
                target_score=95.0,
            )
            self.assertTrue(st["ok"])
            sid = st["session_id"]

            # Verify first editable span with deep rewrite (so applied_span_ids is non-empty)
            d1 = harness.next_span(sid)
            deep_frozen = _apply_sentinels(_DEEP_DECOMPRESSED_CAND, d1["sentinel_map"])
            sub_ok = harness.submit_candidate(sid, d1["span_id"], deep_frozen, actor="structural-rewriter")
            self.assertTrue(sub_ok["ok"], f"Deep candidate rejected: {sub_ok}")

            # Force a hot 250w window overlapping both the locked WHITE sentences and the rewritten span
            from prose_humanizer import harness as harness_mod

            real_detect = harness_mod._detect_document_compat

            def _mock_hot_250w_detect(**kwargs):
                res = dict(real_detect(**kwargs))
                res["windows_250w"] = [
                    {
                        "window_id": "W001",
                        "start_word": 0,
                        "end_word": 250,
                        "risk_0_100": 58.4,
                        "anti_compression_risk_0_100": 64.2,
                        "prep_to_article_ratio": 4.45,
                        "articles_per_1k": 26.5,
                        "math_100w": 0.5,
                        "text_preview": locked_white_1[:140],
                    }
                ]
                return res

            out_strict = tdp / "strict_blocked.txt"
            with mock.patch.object(harness_mod, "_detect_document_compat", side_effect=_mock_hot_250w_detect):
                blocked = harness.apply_and_certify(
                    sid,
                    out_path=out_strict,
                    strict_window_250w_gate=True,
                )
            self.assertFalse(blocked["ok"])
            self.assertEqual(blocked["error_code"], "WINDOW_250W_AUDIT_BLOCKED")
            self.assertFalse(out_strict.exists())
            self.assertGreaterEqual(len(blocked["hot_windows_250w"]), 1)
            self.assertGreaterEqual(len(blocked["locked_white_bleed_warnings"]), 1)
            self.assertTrue(blocked["hot_windows_250w"][0]["contains_rewritten_span"])
            self.assertTrue(blocked["hot_windows_250w"][0]["contains_locked_white"])

            # Non-strict apply_and_certify still records full hot_windows_250w + locked_white_bleed_warnings in receipt JSON!
            out_file = tdp / "audited.txt"
            receipt_file = tdp / "receipt.json"
            with mock.patch.object(harness_mod, "_detect_document_compat", side_effect=_mock_hot_250w_detect):
                applied = harness.apply_and_certify(
                    sid,
                    out_path=out_file,
                    receipt_path=receipt_file,
                    strict_window_250w_gate=False,
                )
            self.assertTrue(applied["ok"], f"apply failed: {applied}")
            self.assertTrue(receipt_file.is_file())
            receipt_json = json.loads(receipt_file.read_text(encoding="utf-8"))
            self.assertEqual(len(receipt_json["hot_windows_250w"]), 1)
            self.assertEqual(len(receipt_json["locked_white_bleed_warnings"]), 1)
            self.assertFalse(receipt_json["window_250w_audit"]["passed"])
            self.assertIn("BB-5 LOCKED_WHITE neighbor bleed risk", receipt_json["locked_white_bleed_warnings"][0]["message"])

            # Verify on_window_250w_audit event was logged to events.jsonl
            ev_lines = Path(applied["events_log_path"]).read_text(encoding="utf-8").splitlines()
            ev_names = [json.loads(ln)["event"] for ln in ev_lines if ln.strip()]
            self.assertIn("on_window_250w_audit", ev_names)

    def test_flu6_mismatched_double_determiners_hard_rejected_in_verify_submit_and_hook(self) -> None:
        """P1-1 Regression: `a the`, `the a`, `an the`, `this the`, and `the this` MUST be hard-rejected
        by verify_span_invariants (verify_rewrite), harness.submit_candidate, and post_rewrite_gate.py,
        while valid complementizer `that the` / `that a` and sentinel interiors stay clean."""
        bad_phrases = (
            ("a the", "a the stalls"),
            ("the a", "the a stalls"),
            ("an the", "an the stalls"),
            ("this the", "this the stalls"),
            ("the this", "the this stalls"),
        )
        # 1. verify_span_invariants (underlying engine of verify_rewrite / local_verify_rewrite)
        for label, injected in bad_phrases:
            mutated = _DEEP_DECOMPRESSED_CAND.replace("the stalls", injected, 1)
            ver = verify_span_invariants(original=_TELEGRAPHIC_ORIG, candidate=mutated)
            self.assertFalse(ver["passed"], f"verify_span_invariants failed to reject `{label}`: {ver}")
            self.assertIn("D7", ver["defect_codes_triggered"])
            rules = {v["rule"] for v in ver["violations"]}
            self.assertIn("FLU6_DOUBLE_DETERMINER_ARTIFACT", rules)

        # Valid English complementizer `that the` / `that a` MUST NOT trigger FLU-6!
        clean_with_that = _DEEP_DECOMPRESSED_CAND.replace(
            "Twelve batch queues keep stable readout fidelity",
            "Twelve batch queues show that the readout fidelity stays stable",
            1,
        )
        ver_clean = verify_span_invariants(original=_TELEGRAPHIC_ORIG, candidate=clean_with_that)
        self.assertNotIn(
            "FLU6_DOUBLE_DETERMINER_ARTIFACT",
            {v["rule"] for v in ver_clean["violations"]},
            f"Valid complementizer `that the` falsely flagged: {ver_clean['violations']}",
        )

        # 2. harness.submit_candidate hard-rejects EVERY mismatched double-determiner on a passing deep candidate!
        with tempfile.TemporaryDirectory() as td:
            harness = HumanizerHarness(session_dir=Path(td) / "sessions")
            st = harness.start_session(
                _TELEGRAPHIC_ORIG,
                readability="phd",
                purpose="journal_q1",
                strength="enhanced",
                max_passes=6,
                target_score=95.0,
            )
            sid = st["session_id"]
            d1 = harness.next_span(sid)
            span_id = d1["span_id"]
            smap = d1["sentinel_map"]

            for label, injected in bad_phrases:
                mutated = _DEEP_DECOMPRESSED_CAND.replace("the stalls", injected, 1)
                mutated_frozen = _apply_sentinels(mutated, smap)
                sub = harness.submit_candidate(sid, span_id, mutated_frozen, actor="structural-rewriter")
                self.assertFalse(sub["ok"], f"submit_candidate failed to reject `{label}`: {sub}")
                self.assertEqual(sub["status"], "RETRY_REQUIRED")
                self.assertIn("D7", sub["defect_codes_triggered"])
                self.assertTrue(
                    any("FLU6_DOUBLE_DETERMINER_ARTIFACT" in r for r in sub["rejection_reasons"]),
                    f"Missing FLU-6 diagnostic for `{label}`: {sub['rejection_reasons']}",
                )

            # Final pass with clean deep candidate succeeds cleanly
            clean_frozen = _apply_sentinels(_DEEP_DECOMPRESSED_CAND, smap)
            sub_ok = harness.submit_candidate(sid, span_id, clean_frozen, actor="structural-rewriter")
            self.assertTrue(sub_ok["ok"], f"Clean candidate rejected after FLU-6 retries: {sub_ok}")
            self.assertEqual(sub_ok["status"], "VERIFIED")

        # 3. hooks/post_rewrite_gate.py rejects `a the` with exit code 2 even without --enforce-structural-depth!
        script = _REPO_ROOT / "hooks" / "post_rewrite_gate.py"
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            f_orig = tdp / "orig.txt"
            f_bad = tdp / "bad_det.txt"
            f_orig.write_text(_TELEGRAPHIC_ORIG, encoding="utf-8")
            f_bad.write_text(_DEEP_DECOMPRESSED_CAND.replace("the stalls", "a the stalls", 1), encoding="utf-8")
            cp = subprocess.run(
                [sys.executable, "-B", str(script), "--original", str(f_orig), "--candidate", str(f_bad)],
                capture_output=True,
                text=True,
                cwd=str(_REPO_ROOT),
                check=False,
            )
            self.assertEqual(cp.returncode, 2, cp.stdout + cp.stderr)
            res = json.loads(cp.stdout)
            self.assertFalse(res["ok"])
            self.assertIn("D7", res["defect_codes_triggered"])
            self.assertIn("FLU6_DOUBLE_DETERMINER_ARTIFACT", {v["rule"] for v in res["violations"]})


    def test_d3_user_protected_term_substring_inside_compound_no_false_positive(self) -> None:
        """A protected term like SABRE must not trigger a false D3 drop inside LightSABRE."""
        from prose_humanizer.invariants import verify_span_invariants

        orig = "The LightSABRE compiler routes the circuit on the heavy-hex grid."
        cand = "On the heavy-hex grid, the LightSABRE compiler routes the circuit."
        res = verify_span_invariants(
            orig,
            cand,
            protected_terms=["SABRE", "LightSABRE"],
        )
        codes = [v["code"] for v in res["violations"]]
        self.assertNotIn("USER_PROTECTED_TERM_ALTERED_OR_DROPPED", codes)
        self.assertTrue(res["passed"], f"Unexpected violations: {res['violations']}")


if __name__ == "__main__":
    unittest.main()
