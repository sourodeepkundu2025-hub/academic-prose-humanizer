"""Mode A Turnitin Ingestion Tests (Portable 4-Format Synthetic PDFs, JSON, Markdown + Optional Env-Gated Corpus)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

_SRC_DIR = str(Path(__file__).resolve().parent.parent / "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from prose_humanizer.turnitin_ingest import ingest_turnitin_report


def _portable_only() -> bool:
    return os.environ.get("PROSE_HUMANIZER_PORTABLE_TESTS", "").strip().lower() in {"1", "true", "yes"}


def _env_pdf(var_name: str) -> Path | None:
    raw = os.environ.get(var_name, "").strip()
    if raw:
        p = Path(raw).expanduser()
        return p if p.is_file() else None
    return None


class TestTurnitinIngest(unittest.TestCase):
    def test_optional_external_ai_v2_dual_pdf(self) -> None:
        pdf_path = _env_pdf("PROSE_HUMANIZER_PDF_AI_V2_DUAL")
        if _portable_only() or pdf_path is None:
            self.skipTest("Set PROSE_HUMANIZER_PDF_AI_V2_DUAL to run private AI_V2_DUAL PDF regression test")
        res = ingest_turnitin_report(pdf_path)
        self.assertEqual(res["status"], "OK")
        self.assertEqual(res["report_format"], "AI_V2_DUAL")
        self.assertGreater(res["metadata"]["total_cyan_rects"], 0)
        self.assertGreater(res["summary"]["total_sentences"], 10)

    def test_optional_external_ai_v3_unified_pdf(self) -> None:
        pdf_path = _env_pdf("PROSE_HUMANIZER_PDF_AI_V3_UNIFIED")
        if _portable_only() or pdf_path is None:
            self.skipTest("Set PROSE_HUMANIZER_PDF_AI_V3_UNIFIED to run private AI_V3_UNIFIED PDF regression test")
        res = ingest_turnitin_report(pdf_path)
        self.assertEqual(res["status"], "OK")
        self.assertEqual(res["report_format"], "AI_V3_UNIFIED")
        self.assertGreater(res["metadata"]["total_cyan_rects"], 0)

    def test_optional_external_sim_modern_pdf(self) -> None:
        pdf_path = _env_pdf("PROSE_HUMANIZER_PDF_SIM_MODERN")
        if _portable_only() or pdf_path is None:
            self.skipTest("Set PROSE_HUMANIZER_PDF_SIM_MODERN to run private SIM_MODERN PDF regression test")
        res = ingest_turnitin_report(pdf_path)
        self.assertEqual(res["status"], "OK")
        self.assertEqual(res["report_format"], "SIM_MODERN")
        self.assertGreater(res["metadata"]["total_sim_rects"], 0)
        self.assertEqual(res["metadata"]["total_cyan_rects"], 0)

    def test_optional_external_sim_classic_pdf(self) -> None:
        pdf_path = _env_pdf("PROSE_HUMANIZER_PDF_SIM_CLASSIC")
        if _portable_only() or pdf_path is None:
            self.skipTest("Set PROSE_HUMANIZER_PDF_SIM_CLASSIC to run private SIM_CLASSIC PDF regression test")
        res = ingest_turnitin_report(pdf_path)
        self.assertEqual(res["report_format"], "SIM_CLASSIC")
        self.assertEqual(res["status"], "REQUIRES_OCR_OR_SOURCE_OVERLAY")
        self.assertEqual(res["error_code"], "RASTERIZED_REPORT_DETECTED")

    def test_markdown_and_json_flag_map_ingestion_with_source_alignment(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            src = tdp / "paper.txt"
            src.write_text(
                "QAOA at circuit depth p = 3 recovers 91.4% of ground-state energy on the statevector simulator. "
                "The comprehensive framework delves into multifaceted optimization challenges across realms.\n",
                encoding="utf-8",
            )
            md_flag = tdp / "flags.md"
            md_flag.write_text(
                "## Clean\n"
                "[WHITE] QAOA at circuit depth p = 3 recovers 91.4% of ground-state energy on the statevector simulator.\n\n"
                "## Flagged AI\n"
                "> The comprehensive framework delves into multifaceted optimization challenges across realms.\n",
                encoding="utf-8",
            )
            res_md = ingest_turnitin_report(md_flag, source_path=src)
            self.assertEqual(res_md["status"], "OK")
            self.assertEqual(res_md["report_format"], "MARKDOWN_FLAG_MAP")
            al = res_md["source_alignment"]
            self.assertEqual(al["locked_clean_count"], 1)
            self.assertEqual(al["label_counts"].get("CYAN"), 1)

            js_flag = tdp / "flags.json"
            js_flag.write_text(
                json.dumps({
                    "flagged_excerpts": [
                        {
                            "label": "PURPLE",
                            "text": "The comprehensive framework delves into multifaceted optimization challenges across realms.",
                        }
                    ]
                }),
                encoding="utf-8",
            )
            res_js = ingest_turnitin_report(js_flag, source_path=src)
            self.assertEqual(res_js["status"], "OK")
            self.assertEqual(res_js["source_alignment"]["label_counts"].get("PURPLE"), 1)

    def test_portable_synthetic_turnitin_pdfs_all_4_formats(self) -> None:
        """Portable synthetic Turnitin PDF fixtures covering AI_V2_DUAL, AI_V3_UNIFIED, SIM_MODERN, and SIM_CLASSIC."""
        try:
            import fitz  # type: ignore[import-not-found]
        except ImportError:
            self.skipTest("pymupdf not installed")

        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)

            # 1. Synthetic AI_V2_DUAL PDF (Cyan + Purple + Clean WHITE)
            ai_v2_pdf = tdp / "synthetic_ai_v2.pdf"
            doc = fitz.open()
            p0 = doc.new_page()
            p0.insert_text((72, 100), "AI Writing Submission Report trn:oid:::1:999999", fontsize=12)
            p1 = doc.new_page()
            p1.insert_text(
                (72, 100),
                "55% detected as AI\n35% AI-generated only\n20% AI-generated text that was AI-paraphrased",
                fontsize=11,
            )
            p2 = doc.new_page()
            p2.insert_text(
                (72, 140),
                "Baseline classical models achieved 0.891 AUROC across all 50 external cases without tuning.",
                fontsize=10,
            )
            p2.draw_rect(fitz.Rect(70, 165, 520, 185), color=None, fill=(0.320, 0.777, 0.855), fill_opacity=0.40)
            p2.insert_text(
                (72, 178),
                "This comprehensive methodology delves into intricate multifaceted optimization across clinical realms.",
                fontsize=10,
            )
            p2.draw_rect(fitz.Rect(70, 200, 520, 220), color=None, fill=(0.715, 0.547, 0.984), fill_opacity=0.40)
            p2.insert_text(
                (72, 213),
                "In order to optimise parameters, the adaptive feedback loop is one of its key features.",
                fontsize=10,
            )
            doc.save(str(ai_v2_pdf))
            doc.close()

            res_v2 = ingest_turnitin_report(ai_v2_pdf)
            self.assertEqual(res_v2["status"], "OK")
            self.assertEqual(res_v2["report_format"], "AI_V2_DUAL")
            self.assertGreaterEqual(res_v2["metadata"]["total_cyan_rects"], 1)
            self.assertGreaterEqual(res_v2["metadata"]["total_purple_rects"], 1)
            counts = res_v2["summary"]["sentence_label_counts"]
            self.assertGreaterEqual(counts.get("WHITE", 0), 1)
            self.assertGreaterEqual(counts.get("CYAN", 0), 1)
            self.assertGreaterEqual(counts.get("PURPLE", 0), 1)

            # 2. Synthetic AI_V3_UNIFIED PDF (unified Cyan + rotated landscape table page detection)
            ai_v3_pdf = tdp / "synthetic_ai_v3.pdf"
            v3doc = fitz.open()
            vp0 = v3doc.new_page()
            vp0.insert_text((72, 100), "AI Writing Submission Report trn:oid:::1:888888", fontsize=12)
            vp1 = v3doc.new_page()
            vp1.insert_text((72, 100), "42% detected as AI\nQualifying text overview", fontsize=11)
            vp2 = v3doc.new_page()
            vp2.draw_rect(fitz.Rect(70, 145, 520, 165), color=None, fill=(0.320, 0.777, 0.855), fill_opacity=0.40)
            vp2.insert_text(
                (72, 158),
                "This unified benchmark evaluates cross-center reproducibility across four external validation cohorts.",
                fontsize=10,
            )
            vp3_land = v3doc.new_page(width=792, height=612)
            vp3_land.insert_text((72, 100), "Landscape wide supplementary table float content.", fontsize=10)
            v3doc.save(str(ai_v3_pdf))
            v3doc.close()

            res_v3 = ingest_turnitin_report(ai_v3_pdf)
            self.assertEqual(res_v3["status"], "OK")
            self.assertEqual(res_v3["report_format"], "AI_V3_UNIFIED")
            self.assertGreaterEqual(res_v3["metadata"]["total_cyan_rects"], 1)
            self.assertIn(4, res_v3["metadata"]["landscape_pages"])

            # 3. Synthetic SIM_MODERN PDF (0.15 opacity highlight + opaque white-digit badge stripping)
            sim_pdf = tdp / "synthetic_sim_modern.pdf"
            sdoc = fitz.open()
            sp0 = sdoc.new_page()
            sp0.insert_text((72, 100), "Similarity Report\n18% Overall Similarity", fontsize=12)
            sp1 = sdoc.new_page()
            sp1.draw_rect(fitz.Rect(92, 155, 520, 175), color=None, fill=(0.047, 0.469, 0.809), fill_opacity=0.15)
            sp1.draw_rect(fitz.Rect(70, 156, 86, 172), color=None, fill=(0.047, 0.469, 0.809), fill_opacity=1.0)
            sp1.insert_text((74, 168), "1", fontsize=9, color=(1, 1, 1))
            sp1.insert_text(
                (94, 168),
                "Quantum variational circuits measure expectation values over Pauli observables across noisy backends.",
                fontsize=10,
            )
            sp1.insert_text(
                (72, 200),
                "Independent calibration verified stable readout fidelity across every hardware evaluation run.",
                fontsize=10,
            )
            sdoc.save(str(sim_pdf))
            sdoc.close()

            res_sim = ingest_turnitin_report(sim_pdf)
            self.assertEqual(res_sim["status"], "OK")
            self.assertEqual(res_sim["report_format"], "SIM_MODERN")
            self.assertGreaterEqual(res_sim["metadata"]["total_sim_rects"], 1)
            self.assertGreaterEqual(res_sim["summary"]["sentence_label_counts"].get("SIMILARITY", 0), 1)

            # 4. Synthetic SIM_CLASSIC rasterized PDF -> explicit RASTERIZED_REPORT_DETECTED error (never silent 0%)
            classic_pdf = tdp / "synthetic_sim_classic.pdf"
            cdoc = fitz.open()
            cp0 = cdoc.new_page()
            cp0.insert_text((72, 100), "Submission ID: 1234567890", fontsize=12)
            cp1 = cdoc.new_page()
            pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 16, 16), False)
            pix.clear_with(240)
            cp1.insert_image(fitz.Rect(50, 50, 500, 700), pixmap=pix)
            cp1.draw_rect(fitz.Rect(80, 120, 320, 136), color=None, fill=(0.95, 0.05, 0.05), fill_opacity=1.0)
            cp2 = cdoc.new_page()
            cp2.insert_text((72, 100), "ORIGINALITY REPORT\n24% SIMILARITY INDEX", fontsize=12)
            cdoc.save(str(classic_pdf))
            cdoc.close()

            res_classic = ingest_turnitin_report(classic_pdf)
            self.assertEqual(res_classic["report_format"], "SIM_CLASSIC")
            self.assertEqual(res_classic["status"], "REQUIRES_OCR_OR_SOURCE_OVERLAY")
            self.assertEqual(res_classic["error_code"], "RASTERIZED_REPORT_DETECTED")
            self.assertGreaterEqual(res_classic["opaque_red_match_rects"], 1)


if __name__ == "__main__":
    unittest.main()
