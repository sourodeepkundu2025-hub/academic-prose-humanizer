"""Mode B Calibration Verification (Portable Synthetic Benchmarks + Optional Env-Gated Corpus Tests)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import unittest

_SRC_DIR = str(Path(__file__).resolve().parent.parent / "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from prose_humanizer.detector import detect_document, score_passage
from prose_humanizer.features import load_calibrated_data
from prose_humanizer.neural_oracle import resolve_hf_cache, resolve_python_ml
from prose_humanizer.turnitin_ingest import ingest_turnitin_report


def _portable_only() -> bool:
    return os.environ.get("PROSE_HUMANIZER_PORTABLE_TESTS", "").strip().lower() in {"1", "true", "yes"}


def _env_path(var_name: str) -> Path | None:
    raw = os.environ.get(var_name, "").strip()
    return Path(raw).expanduser() if raw else None


def _compute_auroc(y_true: list[int], y_score: list[float]) -> float:
    pairs = sorted(zip(y_score, y_true), key=lambda x: -x[0])
    pos = sum(y_true)
    neg = len(y_true) - pos
    if pos == 0 or neg == 0:
        return 0.5
    ranks: list[tuple[float, int]] = []
    i = 0
    while i < len(pairs):
        j = i
        while j < len(pairs) and pairs[j][0] == pairs[i][0]:
            j += 1
        avg_r = 0.5 * (i + 1 + j)
        for k in range(i, j):
            ranks.append((avg_r, pairs[k][1]))
        i = j
    n = len(pairs)
    sum_pos_asc = sum((n + 1 - r) for r, y in ranks if y == 1)
    return (sum_pos_asc - pos * (pos + 1) / 2.0) / (pos * neg)


class TestModeBCalibration(unittest.TestCase):
    def test_calibrated_weights_parity_with_optional_external_features_json(self) -> None:
        features_path = _env_path("PROSE_HUMANIZER_TURNITIN_FEATURES_JSON")
        if _portable_only() or features_path is None or not features_path.is_file():
            self.skipTest("Set PROSE_HUMANIZER_TURNITIN_FEATURES_JSON to run external calibration parity check")
        external = json.loads(features_path.read_text(encoding="utf-8"))
        local = load_calibrated_data()["models"]
        for key in ("tier1_zeroml_antigoodhart_13f", "tier2_pure_neural_5f", "tier3_hybrid_antigoodhart_18f"):
            self.assertEqual(local[key]["features"], external["mode_b_calibrated_models"][key]["features"])
            self.assertEqual(local[key]["weights"], external["mode_b_calibrated_models"][key]["weights"])
            self.assertEqual(local[key]["scaler_mean"], external["mode_b_calibrated_models"][key]["scaler_mean"])
            self.assertEqual(local[key]["scaler_scale"], external["mode_b_calibrated_models"][key]["scaler_scale"])
            self.assertAlmostEqual(
                local[key]["intercept"],
                external["mode_b_calibrated_models"][key]["intercept"],
                places=6,
            )

    def test_optional_external_turnitin_pdf_corpus_auroc_and_purple_recall(self) -> None:
        pdf_dir = _env_path("PROSE_HUMANIZER_TURNITIN_PDF_DIR")
        if _portable_only() or pdf_dir is None or not pdf_dir.is_dir():
            self.skipTest("Set PROSE_HUMANIZER_TURNITIN_PDF_DIR to run private Turnitin corpus AUROC benchmark")

        # Optional manifest inside PROSE_HUMANIZER_TURNITIN_PDF_DIR mapping eval_split_1 / eval_split_2 / purple_pdf
        manifest_path = pdf_dir / "corpus_manifest.json"
        if not manifest_path.is_file():
            self.skipTest("Optional corpus_manifest.json not present inside PROSE_HUMANIZER_TURNITIN_PDF_DIR")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

        for key, min_auc in (("eval_split_1", 0.85), ("eval_split_2", 0.80)):
            rel = manifest.get(key)
            if not rel:
                continue
            pdf_p = pdf_dir / rel
            if not pdf_p.is_file():
                continue
            rep = ingest_turnitin_report(pdf_p)
            ys, scores = [], []
            for w in rep["windows_250w"]:
                if w["is_pure"] and w["label"] in ("CYAN", "WHITE"):
                    ys.append(1 if w["label"] == "CYAN" else 0)
                    scores.append(score_passage(w["text"], mode="zero_ml", normalize_to_250w=False)["p_risk"])
            if ys and len(set(ys)) == 2:
                auc = _compute_auroc(ys, scores)
                self.assertGreaterEqual(auc, min_auc, f"{key} AUROC collapsed: {auc:.4f}")

        purp_rel = manifest.get("purple_pdf")
        if purp_rel and (pdf_dir / purp_rel).is_file():
            rep_p = ingest_turnitin_report(pdf_dir / purp_rel)
            purp_scores = [
                score_passage(w["text"], mode="zero_ml", normalize_to_250w=False)["p_risk"]
                for w in rep_p["windows_250w"]
                if w["is_pure"] and w["label"] == "PURPLE"
            ]
            if len(purp_scores) >= 5:
                self.assertGreaterEqual(sum(1 for p in purp_scores if p >= 0.50) / len(purp_scores), 0.70)
                self.assertGreaterEqual(sum(1 for p in purp_scores if p >= 0.42) / len(purp_scores), 0.85)

    def test_paraphrase_spin_detector_catches_synthetic_purple_spin(self) -> None:
        # Synthetic public-safe paraphrase-spun academic passage exhibiting all Turnitin Purple signals:
        # mixed UK/US spelling, QuillBot purposive & cleft shells, fronted transition stack, Kobak buzzwords.
        purple_text = (
            "In order to automate parameter calibration, scheduling, telemetry auditing, and adaptive "
            "re-optimization across distributed compute queues, the architecture incorporates a modular "
            "scheduling controller. The framework's feedback-driven optimisation routine, which uses "
            "iterative telemetry updates to refine convergence bounds and execution stability, is one of "
            "its key features. Furthermore, the rising complexity of heterogeneous workloads is what "
            "spurred this comprehensive tapestry."
        )
        rep = detect_document(text=purple_text, mode="zero_ml")
        self.assertEqual(rep["verdict"], "likely_ai_paraphrased")
        self.assertGreaterEqual(len(rep["spin_alerts"]), 1)
        self.assertTrue(rep["stylometric_profile"]["paraphrase_spin"]["mixed_uk_us"])
        self.assertIn("offline", rep["offline_proxy_disclaimer"].lower())

    def test_hybrid_mode_graceful_fallback_when_cache_missing(self) -> None:
        sample = (
            "QAOA at circuit depth p = 3 recovers 91.4% of ground-state energy on the statevector "
            "simulator across 50 random 3-regular MaxCut instances (n = 12 qubits, 1,024 shots)."
        )
        rep = detect_document(
            text=sample,
            mode="hybrid",
            hf_cache="/nonexistent_hf_cache_dir_xyz",
            python_ml="/nonexistent_python_xyz",
        )
        self.assertEqual(rep["mode_requested"], "hybrid")
        self.assertEqual(rep["mode_effective"], "zero_ml")
        self.assertFalse(rep["neural_status"]["used"])
        self.assertIsNotNone(rep["neural_status"]["fallback_reason"])
        self.assertGreaterEqual(rep["score_0_100"], 0.0)
        self.assertLessEqual(rep["score_0_100"], 100.0)

    def test_hybrid_mode_optional_local_neural_smoke(self) -> None:
        py_ml = _env_path("PROSE_HUMANIZER_PYTHON_ML")
        hf_cache = _env_path("PROSE_HUMANIZER_NEURAL_CACHE_DIR") or _env_path("PROSE_HUMANIZER_HF_CACHE")
        if _portable_only() or hf_cache is None or not hf_cache.is_dir():
            self.skipTest("Set PROSE_HUMANIZER_NEURAL_CACHE_DIR (and optional PROSE_HUMANIZER_PYTHON_ML) for live neural smoke")
        if py_ml is not None and not py_ml.is_file():
            self.skipTest("PROSE_HUMANIZER_PYTHON_ML points to a missing executable")
        sample = (
            "QAOA at circuit depth p = 3 recovers 91.4% of ground-state energy on the statevector "
            "simulator across 50 random 3-regular MaxCut instances (n = 12 qubits, 1,024 shots). "
            "Baseline classical Goemans-Williamson semidefinite rounding reaches 94.2% approximation ratio "
            "in 12.4 ms on a single CPU core without variational parameter tuning."
        )
        rep = detect_document(
            text=sample,
            mode="hybrid",
            hf_cache=hf_cache,
            python_ml=py_ml,
        )
        self.assertEqual(rep["mode_effective"], "hybrid")
        self.assertTrue(rep["neural_status"]["used"])
        self.assertIsNotNone(rep["window_scores"][0]["p_tier3"])

    def test_neural_oracle_portable_env_resolution_defaults(self) -> None:
        self.assertIsNone(resolve_hf_cache("/nonexistent_cache_12345"))
        self.assertIsNone(resolve_python_ml("/nonexistent_python_12345"))

    def test_portable_calibrated_weights_integrity_and_risk_separation(self) -> None:
        """Portable calibration check verifying shipped weights and risk separation on synthetic prose."""
        calib = load_calibrated_data()
        t1 = calib["models"]["tier1_zeroml_antigoodhart_13f"]
        t3 = calib["models"]["tier3_hybrid_antigoodhart_18f"]
        self.assertEqual(len(t1["features"]), 13)
        self.assertEqual(len(t1["scaler_mean"]), 13)
        self.assertEqual(len(t1["scaler_scale"]), 13)
        self.assertEqual(len(t3["features"]), 18)
        self.assertLessEqual(t3["hybrid_tier3_weight"], 0.25)

        empirical_human = (
            "QAOA at circuit depth p = 3 reaches 91.4% ground-state energy recovery on the simulator "
            "across 50 random 3-regular MaxCut instances (n = 12 qubits, 1,024 shots, p = 0.012). "
            "Table 2 reports paired Wilcoxon bounds (p >= 0.14) against Goemans-Williamson rounding (94.2%, 12.4 ms). "
            "Readout calibration on ibm_kingston kept single-qubit assignment error below 0.018 across 120 runs."
        )
        ai_boilerplate = (
            "This comprehensive framework delves into multifaceted optimization challenges across diverse realms, "
            "showcasing pivotal synergy while underscoring transformative holistic performance. "
            "These intricate mechanisms leverage cutting-edge paradigms, whereas traditional methods struggle with scalability, "
            "efficiency, and adaptability. It is important to note that this seamless landscape fosters unprecedented "
            "improvements, bolstering robust outcomes while paving the way for future innovation."
        )
        sc_human = score_passage(empirical_human, mode="zero_ml")
        sc_ai = score_passage(ai_boilerplate, mode="zero_ml")
        self.assertLess(sc_human["p_risk"], sc_ai["p_risk"])
        self.assertGreater(sc_ai["p_risk"], 0.42)


if __name__ == "__main__":
    unittest.main()
