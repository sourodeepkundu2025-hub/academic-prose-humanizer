"""D1-D10 Deterministic Invariant & Anti-Commercial-Humanizer Defect Catch Tests.

Runs comprehensive portable synthetic D1-D10 defect fixtures on any machine, plus optional
env-var-gated external benchmark regression tests when `PROSE_HUMANIZER_WALTER_CORPUS_DIR`
and `PROSE_HUMANIZER_WALTER_METRICS_JSON` are provided locally.
"""

from __future__ import annotations

import glob
import json
import os
from pathlib import Path
import sys
import unittest

_SRC_DIR = str(Path(__file__).resolve().parent.parent / "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from prose_humanizer.invariants import rank_candidates, verify_span_invariants
from prose_humanizer.locks_and_freeze import freeze_protected_tokens


def _portable_only() -> bool:
    return os.environ.get("PROSE_HUMANIZER_PORTABLE_TESTS", "").strip().lower() in {"1", "true", "yes"}


def _env_path(var_name: str) -> Path | None:
    raw = os.environ.get(var_name, "").strip()
    return Path(raw).expanduser() if raw else None


class TestWalterDefectCatchRate(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        corpus_dir = _env_path("PROSE_HUMANIZER_WALTER_CORPUS_DIR")
        metrics_path = _env_path("PROSE_HUMANIZER_WALTER_METRICS_JSON")
        spans_path = (corpus_dir / "walter_all_90_spans.json") if corpus_dir else None
        raw_path = (corpus_dir / "walter_raw_outputs.json") if corpus_dir else None

        cls.has_external_corpus = (
            (not _portable_only())
            and spans_path is not None
            and spans_path.is_file()
            and metrics_path is not None
            and metrics_path.is_file()
        )
        if cls.has_external_corpus:
            assert corpus_dir is not None and spans_path is not None and metrics_path is not None
            cls.spans = json.loads(spans_path.read_text(encoding="utf-8"))
            cls.spans_by_id = {s["span_id"]: s for s in cls.spans}
            cls.metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
            cls.stage2_by_id: dict[str, str] = {}
            for p in sorted(glob.glob(str(corpus_dir / "chunks" / "*_rewrites.json"))):
                cls.stage2_by_id.update(json.loads(Path(p).read_text(encoding="utf-8"))["rewrites"])
            cls.raw_seed = (
                json.loads(raw_path.read_text(encoding="utf-8"))
                if raw_path is not None and raw_path.is_file()
                else {}
            )

    def test_optional_external_raw_commercial_outputs_caught(self) -> None:
        if not self.has_external_corpus or not self.raw_seed:
            self.skipTest("Set PROSE_HUMANIZER_WALTER_CORPUS_DIR and PROSE_HUMANIZER_WALTER_METRICS_JSON for external benchmark")
        for sid, rec in self.raw_seed.items():
            sp = self.spans_by_id[sid]
            res = verify_span_invariants(sp["blue_raw_latex"], rec["humanized_raw"], include_mode_b_delta=False)
            self.assertFalse(res["passed"], f"Raw commercial output {sid} should fail invariant gate")

    def test_optional_external_repaired_controls_pass_100pct(self) -> None:
        if not self.has_external_corpus or len(self.stage2_by_id) < len(self.spans):
            self.skipTest("Set PROSE_HUMANIZER_WALTER_CORPUS_DIR with repaired controls for external benchmark")
        passed = 0
        failed_ids = []
        for sp in self.spans:
            sid = sp["span_id"]
            res = verify_span_invariants(
                sp["blue_raw_latex"],
                self.stage2_by_id[sid],
                max_sentence_words=80,
                max_word_expansion_pct=65.0,
                include_mode_b_delta=False,
            )
            if res["passed"]:
                passed += 1
            else:
                failed_ids.append((sid, res["defect_codes_triggered"]))
        self.assertEqual(passed, len(self.spans), f"Expected 100% clean controls to pass; failed: {failed_ids}")

    def test_multi_candidate_ranking_rejects_corrupt_selects_clean(self) -> None:
        orig = (
            r"Phase~1 deploys the classical-surrogate gateway aligned with DECIDE-AI "
            r"\cite{fehr2024trustworthy_a12}, checking live DICOM-SR and HL7 FHIR latency "
            r"with $\{0,1\}$ alerts ($<0.98$ ceiling)."
        )
        frozen = freeze_protected_tokens(orig)
        bad_cand = "Phase 1 deploys with no DECIDE-AI and drops everything."
        good_cand = frozen["frozen_text"].replace(
            "deploys the classical-surrogate gateway aligned with",
            "introduces the classical-surrogate gateway in accordance with",
        )
        ranked = rank_candidates(
            original=orig,
            candidates=[{"id": "bad", "text": bad_cand}, {"id": "good", "text": good_cand}],
            sentinel_map=frozen["sentinel_map"],
        )
        self.assertTrue(ranked["has_passing_candidate"])
        self.assertEqual(ranked["selected_candidate_id"], "good")
        self.assertEqual(ranked["passing_count"], 1)

    def test_portable_synthetic_d1_through_d10_defect_catch(self) -> None:
        """Portable synthetic fixtures covering every D1-D10 defect class on any machine."""
        orig = (
            r"Phase~1 evaluates TRIPOD+AI and HL7 FHIR across 36 patients with live readout mitigation "
            r"\cite{refA}, keeping Brier error at 0.0656 ($<0.98$, $-6.21$ pp, fourfold reduction) "
            r"using $\tanh(z_k/2) \in (-1,1)$ on \texttt{ibm_kingston} for the third gap. "
            r"All secondary cohorts confirmed statistical parity with matched classical models."
        )
        corrupt_cases = [
            ("D1", "Phase 1 evaluates TRIPOD+AI and HL7 FHIR across 36 patients with live readout mitigation."),
            ("D2", orig.replace("with live readout mitigation", "With Live Readout Mitigation Across The Clinical Pipeline")),
            ("D2b", orig + " however this lowercase start breaks capitalization."),
            ("D3", orig.replace("TRIPOD+AI", "Tripod + Ai").replace("HL7 FHIR", "Hl7 Fhir")),
            ("D4", orig.replace("0.0656", "0.0665").replace("fourfold", "one-quarter").replace("-6.21$ pp", "-6.21%")),
            ("D5", orig.replace("with live readout mitigation", "with no live readout mitigation").replace("statistical parity with matched classical models", "outperformed matched classical models")),
            ("D6", orig.split("All secondary cohorts")[0].strip()),
            ("D7", orig.replace("using", "using —") + " This creates a the the stutter."),
            ("D8", orig.replace("Phase~1 evaluates", "We evaluate your")),
            ("D9", orig.replace("All secondary cohorts", "\n\nAll secondary cohorts")),
            ("D10", orig.replace("third gap", "fourth limitation")),
        ]
        for expected_code, bad_cand in corrupt_cases:
            res = verify_span_invariants(orig, bad_cand, include_mode_b_delta=False)
            self.assertFalse(res["passed"], f"Portable synthetic fixture for {expected_code} must fail gate")
            self.assertIn(
                expected_code,
                res["defect_codes_triggered"],
                f"Expected {expected_code} on synthetic fixture, got {res['defect_codes_triggered']}",
            )

        # Explicitly verify digit transposition & fourfold/one-quarter inversion rules fire
        d4_res = verify_span_invariants(
            orig,
            orig.replace("0.0656", "0.0665").replace("fourfold", "one-quarter"),
            include_mode_b_delta=False,
        )
        rules = {v["rule"] for v in d4_res["violations"]}
        self.assertIn("NUMERIC_DIGIT_TRANSPOSITION", rules)
        self.assertIn("FACTOR_INVERSION_FOURFOLD_VS_QUARTER", rules)


if __name__ == "__main__":
    unittest.main()
