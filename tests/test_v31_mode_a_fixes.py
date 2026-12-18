"""V3.1 Mode A Ingestion & LaTeX Parsing Fixes (`ING-1` through `ING-6`).

100% portable synthetic test suite verifying:
- ING-1: General LaTeX abstract detection (`\\noindent\\textbf{\\color{p2indigo}Abstract.}\\;`,
         `\\textbf{Abstract.}`, `\\section*{Abstract}`, `\\abstract{...}`, `\\begin{abstract}`)
- ING-2: Prose-gated 2-column gutter detection (ignores margin line numbers & tiny plot labels
         inside vector graphic boxes while still detecting true 2-column prose pages)
- ING-3: Left/right margin `\\linenumbers` stripping + `\\footnotesize` `\\tablenote` retention
- ING-4: Zero-argument preamble `\\newcommand`/`\\renewcommand`/`\\DeclareRobustCommand` expansion
- ING-5: Intervening-line gap bleed prevention on clean captions/sentences
- ING-6: Indented `\\item` whitespace preservation for verbatim SHA-256 lock verification
"""

from __future__ import annotations

from pathlib import Path
import re
import sys
import tempfile
import unittest

_SRC_DIR = str(Path(__file__).resolve().parent.parent / "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from prose_humanizer.locks_and_freeze import (
    build_clean_sentence_locks,
    extract_latex_macros,
    parse_document,
    strip_container_prefix,
    strip_latex_to_plain,
    verify_clean_sentence_locks,
)
from prose_humanizer.turnitin_ingest import align_turnitin_to_source, ingest_turnitin_report


class TestV31ModeAFixes(unittest.TestCase):
    def test_ing1_general_latex_abstract_variants_parsed_without_drops(self) -> None:
        abs_body = (
            "Generating remote entanglement across heavy-hex superconducting lattices imposes a strict trade-off. "
            "Serial unitary swaps accumulate coherent phase errors past moderate distances, whereas dense dynamic relays add readout noise. "
            "Closed-loop telemetry arbitration balances both regimes across 499 hardware circuits."
        )
        intro_body = "Superconducting processors remain constrained by sparse nearest-neighbor connectivity across planar chips."

        variants = {
            "color_noindent_newline": (
                "\\documentclass{article}\n\\begin{document}\n\\linenumbers\n"
                "\\noindent\\textbf{\\color{p2indigo}Abstract.}\\;\n"
                f"{abs_body}\n\n"
                f"\\section{{Introduction}}\n{intro_body}\n\\end{{document}}\n"
            ),
            "color_noindent_inline": (
                "\\documentclass{article}\n\\begin{document}\n"
                f"\\noindent\\textbf{{\\color{{p2indigo}}Abstract.}}\\; {abs_body}\n\n"
                f"\\section{{Introduction}}\n{intro_body}\n\\end{{document}}\n"
            ),
            "textbf_abstract": (
                "\\documentclass{article}\n\\begin{document}\n"
                "\\textbf{Abstract.}\n"
                f"{abs_body}\n\n"
                f"\\section{{Introduction}}\n{intro_body}\n\\end{{document}}\n"
            ),
            "section_star_abstract": (
                "\\documentclass{article}\n\\begin{document}\n"
                "\\section*{Abstract}\n"
                f"{abs_body}\n\n"
                f"\\section{{Introduction}}\n{intro_body}\n\\end{{document}}\n"
            ),
            "braced_abstract_cmd": (
                "\\documentclass{article}\n\\begin{document}\n"
                f"\\abstract{{\n{abs_body}\n}}\n\n"
                f"\\section{{Introduction}}\n{intro_body}\n\\end{{document}}\n"
            ),
            "begin_abstract_env": (
                "\\documentclass{article}\n\\begin{document}\n"
                "\\begin{abstract}\n"
                f"{abs_body}\n"
                "\\end{abstract}\n"
                f"\\section{{Introduction}}\n{intro_body}\n\\end{{document}}\n"
            ),
        }

        with tempfile.TemporaryDirectory() as td:
            for name, tex in variants.items():
                p = Path(td) / f"{name}.tex"
                p.write_text(tex, encoding="utf-8")
                parsed = parse_document(p)
                abs_sents = [s for s in parsed["sentences"] if s["element_type"] == "abstract"]
                body_sents = [s for s in parsed["sentences"] if s["element_type"] == "body_paragraph"]
                self.assertEqual(len(abs_sents), 3, f"{name}: expected 3 abstract sentences, got {len(abs_sents)}")
                self.assertEqual(len(body_sents), 1, f"{name}: expected 1 intro sentence, got {len(body_sents)}")
                self.assertTrue(all(s["section"] == "Abstract" for s in abs_sents), f"{name}: wrong abstract section")
                self.assertEqual(body_sents[0]["section"], "1 Introduction", f"{name}: did not exit abstract on \\section")
                # Color name `p2indigo` must NEVER leak into plain text
                for s in abs_sents:
                    self.assertNotIn("p2indigo", s["plain_text"], f"{name}: color token leaked into plain text")
                self.assertTrue(
                    abs_sents[0]["plain_text"].startswith("Generating remote entanglement"),
                    f"{name}: unexpected abstract first sentence: {abs_sents[0]['plain_text']!r}",
                )

    def test_ing4_preamble_newcommand_expansion_in_strip_and_parse(self) -> None:
        preamble_snippet = (
            r"\newcommand{\calleap}{\textsc{CalLeap}}" + "\n"
            r"\newcommand{\ds}{\textsf{[DS]}}" + "\n"
            r"\renewcommand{\mTwo}{\textup{\texttt{measure\_2}}}" + "\n"
            r"\DeclareRobustCommand{\spcon}{\texttt{[SP]}}" + "\n"
            r"\newcommand{\nested}{\calleap{} under \ds{}}" + "\n"
            r"\newcommand{\tablenote}[1]{\parbox{\textwidth}{\footnotesize #1}}" + "\n"
        )
        macros = extract_latex_macros(preamble_snippet)
        self.assertEqual(macros["calleap"], r"\textsc{CalLeap}")
        self.assertEqual(macros["ds"], r"\textsf{[DS]}")
        self.assertEqual(macros["mTwo"], r"\textup{\texttt{measure\_2}}")
        self.assertEqual(macros["spcon"], r"\texttt{[SP]}")
        self.assertNotIn("tablenote", macros)  # 1-arg macro must not be expanded as zero-arg

        # Direct inline expansion inside strip_latex_to_plain
        plain_inline = strip_latex_to_plain(
            preamble_snippet + r"This study introduces \calleap{} with \ds{}, \spcon{}, fast \mTwo{}, and \nested{}."
        )
        self.assertIn("CalLeap", plain_inline)
        self.assertIn("[DS]", plain_inline)
        self.assertIn("[SP]", plain_inline)
        self.assertIn("measure_2", plain_inline)
        self.assertIn("CalLeap under [DS]", plain_inline)
        self.assertNotIn("newcommand", plain_inline)

        # Full parse_document expansion
        with tempfile.TemporaryDirectory() as td:
            tex_p = Path(td) / "macros_doc.tex"
            tex_p.write_text(
                "\\documentclass{article}\n"
                + preamble_snippet
                + "\\begin{document}\n"
                + "\\section{Results}\n"
                + r"Under \ds{} and \spcon{} contracts, \calleap{} gates fast \mTwo{} across three chips."
                + "\n\\end{document}\n",
                encoding="utf-8",
            )
            parsed = parse_document(tex_p)
            self.assertEqual(len(parsed["sentences"]), 1)
            s_plain = parsed["sentences"][0]["plain_text"]
            self.assertIn("[DS]", s_plain)
            self.assertIn("[SP]", s_plain)
            self.assertIn("CalLeap", s_plain)
            self.assertIn("measure_2", s_plain)

    def test_ing6_indented_latex_list_item_preserves_prefix_and_raw_sha256(self) -> None:
        raw_item = "  \\item First experimental configuration evaluates six-qubit readout fidelity across calibrated chips."
        prefix, body, suffix = strip_container_prefix(raw_item, "list_item")
        self.assertEqual(prefix, "  \\item ")
        self.assertEqual(suffix, "")
        self.assertEqual(prefix + body + suffix, raw_item)

        raw_opt_item = "    \\item[Phase A] Secondary configuration measures spectator dephasing under idle delays."
        p2, b2, s2 = strip_container_prefix(raw_opt_item, "list_item")
        self.assertEqual(p2, "    \\item[Phase A] ")
        self.assertEqual(p2 + b2 + s2, raw_opt_item)

        with tempfile.TemporaryDirectory() as td:
            tex_p = Path(td) / "list_doc.tex"
            tex_p.write_text(
                "\\documentclass{article}\n\\begin{document}\n\\section{Methods}\n"
                "\\begin{itemize}\n"
                + raw_item + "\n"
                + raw_opt_item + "\n"
                "\\end{itemize}\n\\end{document}\n",
                encoding="utf-8",
            )
            parsed = parse_document(tex_p)
            self.assertEqual(len(parsed["units"]), 2)
            self.assertEqual(parsed["units"][0]["prefix"], "  \\item ")
            self.assertEqual(parsed["units"][1]["prefix"], "    \\item[Phase A] ")
            for s in parsed["sentences"]:
                s["lock_status"] = "LOCKED_CLEAN"
            locks = build_clean_sentence_locks(parsed["sentences"])
            ver = verify_clean_sentence_locks(parsed, locks, mode="raw")
            self.assertTrue(ver["ok"])
            self.assertEqual(ver["verified_verbatim"], 2)

    def test_ing2_single_col_page_with_figure_labels_not_two_col_and_true_two_col_detected(self) -> None:
        try:
            import fitz  # type: ignore[import-not-found]
        except ImportError:
            self.skipTest("pymupdf not installed")

        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            # 1. Single-column PDF with vector figure box + many tiny left/right plot labels + left margin linenumbers
            single_pdf = tdp / "single_with_fig.pdf"
            doc = fitz.open()
            p0 = doc.new_page()
            p0.insert_text((72, 100), "AI Writing Submission Report trn:oid:::1:111111", fontsize=12)
            p1 = doc.new_page()
            p1.insert_text((72, 100), "25% detected as AI\nQualifying text overview", fontsize=11)
            p2 = doc.new_page(width=595, height=842)

            # Vector figure plot frame in top half of page
            p2.draw_rect(fitz.Rect(75, 70, 520, 340), color=(0.2, 0.2, 0.2), fill=(0.98, 0.98, 0.98), fill_opacity=1.0)
            for idx in range(12):
                y = 90 + idx * 18
                p2.insert_text((90 + (idx % 3) * 20, y), f"Panel a tick label item {idx} value", fontsize=6.5)
                p2.insert_text((320 + (idx % 3) * 20, y), f"Panel b legend series {idx} score", fontsize=6.5)

            # Single-column body lines in bottom half with left-margin line numbers
            body_lines = [
                "Closed-loop arbitration balances unitary routing against dynamic relays across superconducting chips.",
                "Telemetry calibration updates every corridor weight before the scheduler assigns measurement cuts.",
                "Experimental circuits confirm consistent parity visibility across twelve heavy-hex hop distances.",
                "Independent control batches verify that deferral shielding isolates short disjoint subcircuits.",
                "Additional benchmarks demonstrate stable runtime scaling across four hundred logical qubits.",
                "Readout confusion matrices recorded during each batch propagate standard errors cleanly.",
            ]
            for idx, ln in enumerate(body_lines, start=1):
                y = 400 + idx * 18
                p2.insert_text((44, y), str(idx), fontsize=8.0)
                p2.insert_text((72, y), ln, fontsize=10.5)
            doc.save(str(single_pdf))
            doc.close()

            res_single = ingest_turnitin_report(single_pdf)
            self.assertEqual(res_single["status"], "OK")
            self.assertEqual(
                res_single["metadata"]["two_column_pages"],
                [],
                f"Single-col page falsely classified as 2-col: {res_single['metadata']['two_column_pages']}",
            )

            # 2. Genuine two-column prose PDF page (12 prose lines in left col x=45..265, 12 in right col x=315..545)
            twocol_pdf = tdp / "true_twocol.pdf"
            doc2 = fitz.open()
            q0 = doc2.new_page()
            q0.insert_text((72, 100), "AI Writing Submission Report trn:oid:::1:222222", fontsize=12)
            q1 = doc2.new_page()
            q1.insert_text((72, 100), "30% detected as AI\nQualifying text overview", fontsize=11)
            q2 = doc2.new_page(width=595, height=842)
            for idx in range(13):
                y = 110 + idx * 18
                q2.insert_text((48, y), f"Left column clinical study row {idx} shows gain.", fontsize=9.5)
                q2.insert_text((318, y), f"Right column external test row {idx} stays stable.", fontsize=9.5)
            doc2.save(str(twocol_pdf))
            doc2.close()

            res_two = ingest_turnitin_report(twocol_pdf)
            self.assertEqual(res_two["status"], "OK")
            self.assertIn(3, res_two["metadata"]["two_column_pages"])

    def test_ing3_margin_linenumbers_stripped_and_footnotesize_tablenote_retained(self) -> None:
        try:
            import fitz  # type: ignore[import-not-found]
        except ImportError:
            self.skipTest("pymupdf not installed")

        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            tex_p = tdp / "paper_note.tex"
            note_sent = (
                "Core suite verified across 1,149 classical circuits and 200 occupancy scaling benchmarks "
                "with matched offline dynamic comparators."
            )
            body_sents = [
                "The superconducting lattice couples every transmon qubit to at most three immediate neighbors.",
                "Closed-loop telemetry tracks coherence drift across all three processors before circuit lowering.",
                "Paired Wilcoxon tests confirm positive visibility margins across the full multi-processor fleet.",
                "Reverse queue ordering checks exclude monotonic temporal drift during the hardware batch.",
            ]
            tex_p.write_text(
                "\\documentclass{article}\n\\begin{document}\n\\section{Results}\n"
                + "\n".join(body_sents)
                + "\n\\begin{table}[t]\n\\caption{Summary of compiler metrics across hardware backends.}\n"
                + f"\\tablenote{{{note_sent}}}\n\\end{{table}}\n\\end{{document}}\n",
                encoding="utf-8",
            )

            pdf_p = tdp / "turnitin_linenum_note.pdf"
            doc = fitz.open()
            p0 = doc.new_page()
            p0.insert_text((72, 100), "AI Writing Submission Report trn:oid:::1:333333", fontsize=12)
            p1 = doc.new_page()
            p1.insert_text((72, 100), "20% detected as AI\nQualifying text overview", fontsize=11)
            p2 = doc.new_page(width=595, height=842)

            # Body lines with left-margin linenumbers 1..30 (some blank/short lines too)
            y = 120
            lnum = 1
            for s_txt in body_sents:
                p2.insert_text((44, y), str(lnum), fontsize=8.0)
                p2.insert_text((72, y), s_txt, fontsize=10.9)
                y += 18
                lnum += 1
            # Add extra numbered prose lines so s_body is robustly 10.9pt
            for extra_i in range(12):
                p2.insert_text((44, y), str(lnum), fontsize=8.0)
                p2.insert_text(
                    (72, y),
                    f"Calibration sweep iteration {extra_i} maintains stable gate fidelity across the heavy-hex corridor.",
                    fontsize=10.9,
                )
                y += 18
                lnum += 1

            # Caption + 8.5pt \footnotesize \tablenote (must be retained!) + 6.2pt figure label (must be filtered!)
            p2.insert_text((72, y + 12), "Summary of compiler metrics across hardware backends.", fontsize=9.8)
            p2.insert_text(
                (72, y + 32),
                "Core suite verified across 1,149 classical circuits and 200 occupancy scaling benchmarks",
                fontsize=8.5,
            )
            p2.insert_text(
                (72, y + 43),
                "with matched offline dynamic comparators.",
                fontsize=8.5,
            )
            p2.insert_text((72, y + 70), "tiny axis label 0.1 0.2 0.3", fontsize=6.2)

            doc.save(str(pdf_p))
            doc.close()

            res = ingest_turnitin_report(pdf_p, source_path=tex_p)
            self.assertEqual(res["status"], "OK")
            self.assertGreaterEqual(res["metadata"]["margin_linenumbers_stripped"], 16)

            # Verify zero standalone margin line numbers leaked into extracted PDF sentences
            for s in res["sentences"]:
                toks = s["plain_text"].split()
                for tok in toks:
                    if re.fullmatch(r"\d{1,2}", tok):
                        # Only valid numeric tokens like 0..11 from `iteration {extra_i}` can appear
                        self.assertIn("iteration " + tok, s["plain_text"], f"Leaked line number {tok!r} in {s['plain_text']!r}")

            # Verify 8.5pt \tablenote aligned cleanly (>= 0.90 match ratio, NOT UNMATCHED_NEW)
            aligned = res["source_alignment"]["sentences"]
            note_rows = [s for s in aligned if s["element_type"] == "table_note"]
            self.assertEqual(len(note_rows), 1)
            self.assertGreaterEqual(note_rows[0]["pdf_match_ratio"], 0.90)
            self.assertEqual(note_rows[0]["label"], "WHITE")

    def test_ing5_gap_bleed_prevented_on_clean_caption(self) -> None:
        # Synthetic token stream where a clean caption is split across an intervening 10-token CYAN block:
        # ING-5 must score matched tokens only (0% CYAN -> WHITE) instead of bleeding from span_labels!
        clean_part1 = ["Figure", "shows", "calibrated", "hardware", "visibility", "across"]
        intervening_cyan = ["intervening", "cyan", "prose", "block", "spanning", "ten", "tokens", "inside", "other", "column"]
        clean_part2 = ["all", "three", "superconducting", "processors", "under", "standard", "readout."]
        stream = (
            [{"text": w, "page": 1, "label": "WHITE"} for w in clean_part1]
            + [{"text": w, "page": 1, "label": "CYAN"} for w in intervening_cyan]
            + [{"text": w, "page": 1, "label": "WHITE"} for w in clean_part2]
        )
        manifest = {"_token_stream": stream, "sentences": []}
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "cap.txt"
            src.write_text(
                "Figure shows calibrated hardware visibility across all three superconducting processors under standard readout.\n",
                encoding="utf-8",
            )
            al = align_turnitin_to_source(manifest, src)
            self.assertEqual(len(al["sentences"]), 1)
            row = al["sentences"][0]
            self.assertGreaterEqual(row["pdf_match_ratio"], 0.90)
            self.assertEqual(row["cyan_pct"], 0.0)
            self.assertEqual(row["label"], "WHITE")


if __name__ == "__main__":
    unittest.main()
