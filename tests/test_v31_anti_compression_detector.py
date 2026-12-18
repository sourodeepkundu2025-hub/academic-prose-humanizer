"""V3.1 Anti-Compression Detector, Structural Distance, Boilerplate Exemption & Neural Oracle Tests.

100% portable test suite verifying:
- V3.1 feature contract in `features.py` (all 11 new/exposed numeric keys + `compute_structural_distance`)
- Anti-compression Channel 1B catches anonymized `SPAN_002`/`SPAN_004`/`SPAN_006`-style article-starved,
  zero-`gen_op`, high-`prep/art`, high-hyphen, symmetric-parallelism prose (`>= 45/100`) that fooled v3.0
- Decompressed `SPAN_061`-style prose (`articles >= 45/1k`, `prep/art <= 2.5`, `CV >= 0.42`) scores `<= 28/100`
- Back-matter boilerplate (`Acknowledgements`, `Funding`, `Competing interests`, `Author contributions`,
  `Ethics`, `Correspondence`, `Additional information`) does NOT false-positive `>= 42/100`
- `detect_document` overlapping 250w windows (`stride_words=50`), `windows_250w` schema, enclosing-window
  propagation, V3.1 prescriptions (`OP-1b`, `OP-4b`, `OP-5`, `OP-9`), and `neural_unavailable_warning`
- `neural_oracle.py` perplexity-flatness metrics (`sent_ppl_cv`, `local_ll_window_sd`, `top10_token_frac`)
  and optional `--lm-endpoint` / `endpoint_url` support
"""

from __future__ import annotations

import io
import json
from pathlib import Path
import sys
import unittest
from unittest import mock

_SRC_DIR = str(Path(__file__).resolve().parent.parent / "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from prose_humanizer.detector import build_rewrite_prescriptions, detect_document, score_passage
from prose_humanizer.features import compute_structural_distance, extract_window_features
from prose_humanizer.neural_oracle import (
    compute_perplexity_flatness_metrics,
    resolve_lm_endpoint,
    score_texts_neural,
)


# Anonymized article-starved, zero-gen_op, high-prep/art, hyphen-stacked prose (v3.0 scored < 10/100!)
_COMPRESSED_SPAN_A = (
    "Mid-circuit measurement (MCM) paired with real-time classical feed-forward inside OpenQASM 3 and "
    "Qiskit lets dynamic circuits avoid linear swap depth via conditional Pauli updates in control flow. "
    "Constant-depth constructions for long CNOT bridges and shallow state preparation follow from prior work. "
    "Calibration-conditioned arbitration runs in closed loop across multi-chip benchmarks with coherence-scaled "
    "stalls and dependency-safe deferral under strict dirty-state contracts."
)

_COMPRESSED_SPAN_B = (
    "Calibration-conditioned arbitration drives closed-loop scheduling across sparse lattice topologies "
    "under live telemetry and coherence-scaled stalls. Exact trace-preserving lowerings pair with analytical "
    "crossover bounds alongside exact cut dynamic programming and hotspot routing across mixed-workload regimes. "
    "Hardware-level reversals impact instruction timing too: fast readout shortens execution fleet-wide yet "
    "degrades one processor despite improving another, and extra decoupling pulses hurt quiet corridors despite "
    "helping high-crosstalk links. Dual-layer verification separates fixed-site compilation from free-layout "
    "state preparation across classical benchmarks and multi-chip hardware campaigns."
)

# Decompressed Walter/SPAN_061-style scholarly prose (natural articles >= 45/1k, prep/art <= 2.5, CV >= 0.42)
_DECOMPRESSED_CLEAN_PROSE = (
    "Effect sizes are reported as paired shifts and RoM ratios alongside the effective sample size (n_eff = 24) of each cohort. "
    "A finite-shot check at 2,048 shots sets an ideal ceiling of 0.9841 for an eight-qubit Hellinger distance, "
    "and the rankings remain invariant. "
    "In the December hardware batch, Suite M0 records a full readout confusion matrix in each run (1,536 shots per batch) "
    "so that the propagated standard errors (SE) cover both the raw and the mitigated estimators across all runs. "
    "Reverse queue ordering rules out any monotonic temporal drift (r = -1.0)."
)


class TestV31FeaturesAndStructuralDistance(unittest.TestCase):
    def test_extract_window_features_contract_keys_and_formulas(self) -> None:
        fb = extract_window_features(_COMPRESSED_SPAN_B)
        required_v31_keys = (
            "articles_per_1k",
            "of_per_1k",
            "preps_per_1k",
            "aux_be_per_1k",
            "subord_per_1k",
            "prep_to_article_ratio",
            "nominal_per_100w",
            "symmetric_parallelism_100w",
            "hyphen_stack_rate",
            "adj_delta_sl",
            "mean_word_len",
        )
        for k in required_v31_keys:
            self.assertIn(k, fb, f"Missing top-level V3.1 feature key: {k}")
            self.assertIsInstance(fb[k], (int, float))
            self.assertIn(k, fb["stylometry"], f"Missing stylometry V3.1 feature key: {k}")

        # Verify exact prep_to_article_ratio formula
        expected_par = fb["preps_per_1k"] / max(fb["articles_per_1k"], 8.0)
        self.assertAlmostEqual(fb["prep_to_article_ratio"], expected_par, places=1)
        # Verify compressed span shows severe article starvation, high prep/art, and symmetric parallelism
        self.assertLess(fb["articles_per_1k"], 25.0)
        self.assertGreater(fb["prep_to_article_ratio"], 5.0)
        self.assertGreater(fb["symmetric_parallelism_100w"], 0.0)
        self.assertGreater(fb["hyphen_stack_rate"], 60.0)

        # Verify `X without A ..., and Y without C ...` parallelism detection
        fb_without = extract_window_features(
            "Routers without live telemetry stall across noisy links, and schedulers without deferral lose coherence on short blocks."
        )
        self.assertGreater(fb_without["symmetric_parallelism_100w"], 0.0)

        # Verify empty text still exposes all required V3.1 keys safely
        fb_empty = extract_window_features("")
        for k in required_v31_keys:
            self.assertIn(k, fb_empty)
            self.assertEqual(fb_empty[k], 0.0)

    def test_compute_structural_distance_metrics_and_edge_cases(self) -> None:
        orig = (
            "Telemetry calibration updates every corridor weight before the scheduler assigns dynamic cuts. "
            "Hardware benchmarks confirm higher visibility across twelve heavy-hex hops under closed-loop routing."
        )
        # 1. Identical passage
        d_same = compute_structural_distance(orig, orig)
        for k in (
            "trigram_jaccard",
            "bigram_jaccard",
            "seq_ratio",
            "content_order_concordance",
            "word_delta_pct",
            "sent_count_delta",
            "opener_changed_ratio",
        ):
            self.assertIn(k, d_same)
        self.assertEqual(d_same["trigram_jaccard"], 1.0)
        self.assertEqual(d_same["bigram_jaccard"], 1.0)
        self.assertEqual(d_same["seq_ratio"], 1.0)
        self.assertEqual(d_same["content_order_concordance"], 1.0)
        self.assertEqual(d_same["word_delta_pct"], 0.0)
        self.assertEqual(d_same["sent_count_delta"], 0)
        self.assertEqual(d_same["opener_changed_ratio"], 0.0)

        # 2. Shallow left-to-right synonym swap (high order concordance & high seq_ratio)
        shallow = (
            "Telemetry calibration refreshes each corridor weight prior to the scheduler placing dynamic cuts. "
            "Hardware evaluations verify elevated visibility across twelve heavy-hex hops using closed-loop routing."
        )
        d_shallow = compute_structural_distance(orig, shallow)
        self.assertGreater(d_shallow["content_order_concordance"], 0.90)
        self.assertGreater(d_shallow["seq_ratio"], 0.65)

        # 3. Deep discourse/clause inversion (low order concordance, low seq_ratio, changed openers)
        deep = (
            "Across twelve heavy-hex hops, closed-loop routing delivers higher visibility in hardware benchmarks. "
            "Before dynamic cuts are assigned by the scheduler, every corridor weight is updated from live telemetry calibration. "
            "That ordering keeps the hardware measurements grounded."
        )
        d_deep = compute_structural_distance(orig, deep)
        self.assertLess(d_deep["content_order_concordance"], 0.65)
        self.assertLess(d_deep["seq_ratio"], 0.56)
        self.assertEqual(d_deep["sent_count_delta"], 1)
        self.assertEqual(d_deep["opener_changed_ratio"], 1.0)
        self.assertGreater(d_deep["word_delta_pct"], 10.0)

        # 4. Fewer than 2 shared content tokens -> concordance == 1.0
        d_disjoint = compute_structural_distance("Alpha beta gamma.", "Delta epsilon zeta.")
        self.assertEqual(d_disjoint["content_order_concordance"], 1.0)


class TestV31AntiCompressionDetector(unittest.TestCase):
    def test_catches_article_starved_compressed_spans_and_clears_decompressed_prose(self) -> None:
        sc_a = score_passage(_COMPRESSED_SPAN_A, mode="zero_ml")
        sc_b = score_passage(_COMPRESSED_SPAN_B, mode="zero_ml")
        sc_clean = score_passage(_DECOMPRESSED_CLEAN_PROSE, mode="zero_ml")

        # Backward-compat + V3.1 keys present
        for sc in (sc_a, sc_b, sc_clean):
            for k in (
                "risk_0_100",
                "score_0_100",
                "p_risk",
                "tier1_risk_0_100",
                "anti_compression_risk_0_100",
                "compression_flags",
                "verdict",
                "spin_alert",
                "features",
                "prescriptions",
            ):
                self.assertIn(k, sc, f"Missing score_passage key: {k}")
            self.assertEqual(sc["risk_0_100"], sc["score_0_100"])

        # Compressed spans MUST score >= 45/100 (catching what Tier-1 scored low!)
        self.assertGreaterEqual(sc_a["risk_0_100"], 45.0, f"Compressed span A missed: {sc_a}")
        self.assertGreaterEqual(sc_b["risk_0_100"], 45.0, f"Compressed span B missed: {sc_b}")
        self.assertGreater(len(sc_a["compression_flags"]), 0)
        self.assertGreater(len(sc_b["compression_flags"]), 0)
        self.assertGreater(sc_b["anti_compression_risk_0_100"], 60.0)

        # Decompressed SPAN_061-style prose MUST score <= 28/100 (`WHITE_CLEAN`)
        self.assertLessEqual(sc_clean["risk_0_100"], 28.0, f"Decompressed prose over-scored: {sc_clean}")
        self.assertEqual(sc_clean["risk_tier"], "WHITE_CLEAN")

        # Adaptive WHITE-anchored MTLD profile raises sensitivity when doc_white_mtld is low
        sc_b_anchored = score_passage(
            _COMPRESSED_SPAN_B,
            mode="zero_ml",
            doc_white_profile={"median_mtld": 135.0},
        )
        self.assertGreaterEqual(sc_b_anchored["risk_0_100"], sc_b["risk_0_100"])

    def test_boilerplate_back_matter_never_false_positives(self) -> None:
        boilerplates = [
            (
                "Back-Matter: Acknowledgements",
                "The authors acknowledge the School of Computer Science and Engineering for computational support "
                "and open-source maintainers for simulation tooling.",
            ),
            (
                "Back-Matter: Funding",
                "This research received no external funding; all superconducting hardware executions used open compute access.",
            ),
            (
                "Back-Matter: Competing interests",
                "The authors declare no competing financial or non-financial interests.",
            ),
            (
                "Back-Matter: Author contributions",
                "S.K. conceived the architecture, implemented the compiler, executed the experiments, and drafted the manuscript. "
                "A.K. supervised the research, reviewed the manuscript, and handled correspondence. "
                "Both authors reviewed and approved the final manuscript.",
            ),
            (
                "Back-Matter: Correspondence",
                "Correspondence and requests for materials should be addressed to the corresponding author.",
            ),
            (
                "Back-Matter: Ethics",
                "This study was approved by the Institutional Review Board and informed consent was obtained from participants.",
            ),
        ]
        for sec, txt in boilerplates:
            # Standalone without section hint
            sc_text_only = score_passage(txt, mode="zero_ml")
            self.assertLess(sc_text_only["risk_0_100"], 42.0, f"Boilerplate FP (text-only) on {sec}: {sc_text_only}")
            self.assertTrue(sc_text_only["boilerplate_exempt"])
            # With explicit section name
            sc_with_sec = score_passage(txt, mode="zero_ml", section=sec)
            self.assertLess(sc_with_sec["risk_0_100"], 30.0, f"Boilerplate FP (with section) on {sec}: {sc_with_sec}")

    def test_prose_gate_disables_anti_compression_on_pure_math_blocks(self) -> None:
        math_block = (
            "For any cutset with d >= 3, let f(x) = sum_i alpha_i <= beta_i and x_k >= 0 for k = 1, 2, 3, "
            "where delta_1 != delta_2, gamma_1 <= gamma_2, lambda_1 >= lambda_2, sigma_1 <= sigma_2, "
            "mu_1 = mu_2 + tau_1 <= tau_2, and psi_1 >= psi_2 across all indices n >= 4 with eps <= 0.01, "
            "rho_1 <= rho_2, phi_1 >= phi_2, omega_1 <= omega_2, and theta_1 = theta_2."
        )
        sc_math = score_passage(math_block, mode="zero_ml")
        self.assertGreater(sc_math["features"]["tier1_13f"]["math_100w"], 4.5)
        self.assertEqual(sc_math["anti_compression_risk_0_100"], 0.0)
        self.assertEqual(sc_math["compression_flags"], [])

    def test_detect_document_250w_stride50_propagation_prescriptions_and_neural_warning(self) -> None:
        # Build a ~420-word multi-paragraph document combining compressed & clean prose + boilerplate
        doc_text = "\n\n".join([
            _COMPRESSED_SPAN_A,
            _COMPRESSED_SPAN_B,
            _COMPRESSED_SPAN_A.replace("OpenQASM 3", "OpenQASM 3.0"),
            _DECOMPRESSED_CLEAN_PROSE,
            _DECOMPRESSED_CLEAN_PROSE.replace("December", "November"),
            "The authors declare no competing financial or non-financial interests.",
        ])
        rep = detect_document(
            text=doc_text,
            mode="hybrid",
            hf_cache="/nonexistent_v31_cache_xyz",
            python_ml="/nonexistent_v31_python_xyz",
            doc_white_profile={"median_mtld": 140.0},
        )
        # Hybrid fallback MUST emit explicit neural_unavailable_warning
        self.assertEqual(rep["mode_effective"], "zero_ml")
        self.assertIsNotNone(rep["neural_unavailable_warning"])
        self.assertIn("WARNING", rep["neural_unavailable_warning"])
        self.assertTrue(rep["doc_white_profile_used"])

        # Overlapping 250w windows with stride 50
        wins = rep["windows_250w"]
        self.assertGreaterEqual(len(wins), 3)
        self.assertEqual(wins[0]["start_word"], 0)
        self.assertEqual(wins[1]["start_word"], 50)
        for w in wins:
            for k in (
                "start_word",
                "end_word",
                "risk_0_100",
                "anti_compression_risk_0_100",
                "prep_to_article_ratio",
                "articles_per_1k",
                "text_preview",
            ):
                self.assertIn(k, w)

        # Boilerplate paragraph at the end stays clean despite earlier hot windows
        bp_para = rep["paragraph_scores"][-1]
        self.assertTrue(bp_para["boilerplate_exempt"])
        self.assertLess(bp_para["risk_0_100"], 30.0)

        # Prescriptions on compressed span emit OP-1b, OP-4b, OP-5 (anti-Goodhart), and OP-9
        fb_b = extract_window_features(_COMPRESSED_SPAN_B)
        rxs = build_rewrite_prescriptions(fb_b, 0.72, doc_white_profile={"median_mtld": 140.0})
        ops = {r["operator"] for r in rxs}
        self.assertIn("OP-1b", ops)
        self.assertIn("OP-4b", ops)
        self.assertIn("OP-5", ops)
        self.assertIn("OP-9", ops)
        op5 = next(r for r in rxs if r["operator"] == "OP-5")
        self.assertIn("5-15%", op5["target"])
        self.assertIn("30%", op5["target"])


class TestV31NeuralOracleUpgrades(unittest.TestCase):
    def test_perplexity_flatness_metrics_separate_flat_vs_bursty_logprobs(self) -> None:
        # Flat AI-like logprobs: nearly identical across sentences, high top-10 share
        flat_lps = [-0.85, -0.90, -0.88, -0.82, -0.86, -0.84, -0.89, -0.87] * 4
        spans = [(0, 8), (8, 16), (16, 24), (24, 32)]
        flat_m = compute_perplexity_flatness_metrics(
            flat_lps,
            sentence_token_spans=spans,
            top10_flags=[True] * 30 + [False] * 2,
        )
        # Bursty human-like logprobs: sharp perplexity swings across sentences, lower top-10 share
        bursty_lps = (
            [-0.4, -0.5, -0.6, -0.5, -0.4, -0.7, -0.5, -0.4]
            + [-4.2, -3.8, -5.1, -2.9, -4.5, -3.6, -4.0, -3.9]
            + [-1.1, -0.9, -1.2, -0.8, -1.0, -1.3, -0.9, -1.1]
            + [-3.9, -4.4, -2.7, -4.8, -3.5, -4.1, -3.2, -4.0]
        )
        bursty_m = compute_perplexity_flatness_metrics(
            bursty_lps,
            sentence_token_spans=spans,
            top10_flags=[True, False] * 16,
        )
        self.assertLess(flat_m["sent_ppl_cv"], bursty_m["sent_ppl_cv"])
        self.assertLess(flat_m["local_ll_window_sd"], bursty_m["local_ll_window_sd"])
        self.assertGreater(flat_m["top10_token_frac"], bursty_m["top10_token_frac"])

    def test_lm_endpoint_url_validation_and_mocked_endpoint_scoring(self) -> None:
        self.assertEqual(resolve_lm_endpoint("http://127.0.0.1:11434/"), "http://127.0.0.1:11434")
        self.assertIsNone(resolve_lm_endpoint("file:///etc/passwd"))
        self.assertIsNone(resolve_lm_endpoint("ftp://example.com/model"))

        # Unavailable fallback always emits explicit neural_unavailable_warning
        unavail = score_texts_neural(["Sample passage."], hf_cache="/nonexistent_xyz")
        self.assertFalse(unavail["available"])
        self.assertIsNotNone(unavail["neural_unavailable_warning"])

        # Mocked OpenAI-compat /v1/completions logprobs response
        fake_resp = {
            "choices": [
                {
                    "logprobs": {
                        "tokens": [
                            "The", " circuit", " runs", " well", ".", " Another", " batch", " shows", " noise", ".",
                            " Final", " checks", " pass", " cleanly", ".", " Extra", " data", " confirm", " drift", ".",
                        ],
                        "token_logprobs": [
                            -0.6, -1.1, -0.8, -0.9, -0.3, -2.5, -3.1, -1.8, -2.9, -0.4,
                            -0.7, -0.9, -0.6, -1.2, -0.3, -3.0, -2.8, -2.4, -3.3, -0.5,
                        ],
                        "top_logprobs": [{"The": -0.6}] * 20,
                    }
                }
            ]
        }

        class _FakeHTTPResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        with mock.patch(
            "prose_humanizer.neural_oracle.urllib.request.urlopen",
            return_value=_FakeHTTPResp(json.dumps(fake_resp).encode("utf-8")),
        ):
            res = score_texts_neural(
                ["The circuit runs well. Another batch shows noise."],
                endpoint_url="http://127.0.0.1:8080/v1/completions",
            )
        self.assertTrue(res["available"])
        self.assertEqual(res["backend"], "lm_endpoint")
        self.assertIsNone(res["neural_unavailable_warning"])
        self.assertEqual(len(res["features"]), 1)
        feat0 = res["features"][0]
        for k in ("sent_ppl_cv", "local_ll_window_sd", "top10_token_frac", "ent_gpt2", "bino_ratio"):
            self.assertIn(k, feat0)
        self.assertGreater(feat0["sent_ppl_cv"], 0.0)


if __name__ == "__main__":
    unittest.main()
