"""End-to-End Freeze -> Plan -> Verify -> Apply Round-Trip Tests (.tex, .md, .txt, .docx),
CLI Subcommand Tests, and Offline JSON-RPC 2.0 Stdio MCP Server Tests."""

from __future__ import annotations

import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

_SRC_DIR = str(Path(__file__).resolve().parent.parent / "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from prose_humanizer.cli import main as cli_main
from prose_humanizer.docx_io import create_minimal_docx, read_docx_structure
from prose_humanizer.locks_and_freeze import (
    SENTINEL_RE,
    freeze_protected_tokens,
    parse_document,
    restore_protected_tokens,
    verify_clean_sentence_locks,
)
from prose_humanizer.mcp_server import handle_jsonrpc_message, run_stdio_server
from prose_humanizer.planner_and_patcher import (
    apply_verified_patches,
    create_rewrite_plan,
    verify_plan_candidates,
)


class TestRoundTripAndMCP(unittest.TestCase):
    def test_token_freeze_and_restore_bijection_standards_and_latex(self) -> None:
        raw = (
            r"Retrospective audits establish baseline evidence (TRIPOD+AI, CLAIM 2024, MINIMAR) "
            r"\cite{fehr2024trustworthy_a12} aligned with DECIDE-AI, DICOM-SR, and HL7 FHIR on "
            r"\texttt{ibm_kingston} for T1Gd scans ($x_k = \tanh(z_k/2) \in (-1,1)$, $<0.98$, "
            r"$\le 10^{-10}$, $-6.21$ pp, $\{0, 1\}$, CONSORT-AI) in Eq.~\eqref{eq:one}."
        )
        frz = freeze_protected_tokens(raw)
        ftxt = frz["frozen_text"]
        smap = frz["sentinel_map"]
        # Ensure protected entities are frozen cleanly as atomic sentinels
        values = set(smap.values())
        self.assertIn(r"\cite{fehr2024trustworthy_a12}", values)
        self.assertIn(r"\eqref{eq:one}", values)
        self.assertIn(r"\texttt{ibm_kingston}", values)
        self.assertIn("TRIPOD+AI", values)
        self.assertIn("CLAIM 2024", values)
        self.assertIn("HL7 FHIR", values)
        self.assertIn("DICOM-SR", values)
        self.assertIn("CONSORT-AI", values)
        self.assertIn("T1Gd", values)
        self.assertNotIn("TRIPOD+AI", ftxt)
        self.assertNotIn(r"\cite{", ftxt)

        restored = restore_protected_tokens(ftxt, smap)
        self.assertTrue(restored["ok"])
        self.assertEqual(restored["restored_text"], raw)

    def test_end_to_end_latex_mode_a_lock_retention_and_structural_parity(self) -> None:
        tex_content = r"""\documentclass{article}
\begin{document}
\section{Methods}
QAOA at circuit depth $p = 3$ achieved $91.4\%$ accuracy on \texttt{ibm_kingston} \cite{refA}. This comprehensive methodology delves into intricate multifaceted optimization across realms to establish pivotal synergy \cite{refB}. Phase~1 audits live DICOM-SR and HL7 FHIR latency with $\{0,1\}$ alerts (TRIPOD+AI, CLAIM 2024) as shown in Table~\ref{tab:res}.

\begin{table}[h]
\caption{Summary metrics on external cohort.}
\label{tab:res}
\begin{tabular}{lc}
Model & AUROC \\
Classical & 0.8994 \\
\end{tabular}
\end{table}

\begin{equation}
\label{eq:one}
\tilde{x}_k = \tanh(z_k/2) \in (-1,1)
\end{equation}
\end{document}
"""
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            src = tdp / "paper.tex"
            src.write_text(tex_content, encoding="utf-8")

            # Mode A flag map: sentence 1 & 3 are WHITE (locked), sentence 2 is CYAN (editable)!
            flag_md = tdp / "turnitin_flags.md"
            flag_md.write_text(
                "## Clean\n"
                "[WHITE] QAOA at circuit depth p = 3 achieved 91.4% accuracy on ibm_kingston.\n"
                "[WHITE] Phase 1 audits live DICOM-SR and HL7 FHIR latency with {0,1} alerts (TRIPOD+AI, CLAIM 2024) as shown in Table 1.\n\n"
                "## Flagged\n"
                "[CYAN] This comprehensive methodology delves into intricate multifaceted optimization across realms to establish pivotal synergy.\n",
                encoding="utf-8",
            )

            plan = create_rewrite_plan(src, turnitin_path=flag_md)
            self.assertEqual(plan["status"], "OK")
            self.assertEqual(plan["planning_mode"], "mode_a_turnitin")
            self.assertEqual(plan["summary"]["editable_span_packets"], 1)
            self.assertGreaterEqual(plan["summary"]["locked_clean_sentences"], 2)

            pkt = plan["packets"][0]
            self.assertIn("QAOA", pkt["context_before_locked_readonly"])
            self.assertIn("Phase", pkt["context_after_locked_readonly"])
            self.assertGreater(len(pkt["canonical_seam_nouns"]), 0)
            # Rewrite using frozen sentinels (preserving \cite{refB} and core meaning!)
            cand_frozen = (
                "This optimization methodology coordinates multi-criteria parameter updates across "
                "all study cohorts to improve joint calibration stability "
                + list(pkt["sentinel_map"].keys())[0]
                + "."
            )
            ver = verify_plan_candidates(plan, {pkt["span_id"]: [cand_frozen]})
            self.assertTrue(ver["ok"], f"Verify failed: {ver}")

            out_tex = tdp / "paper_patched.tex"
            receipt_path = tdp / "receipt.json"
            receipt = apply_verified_patches(src, plan, ver, out_tex, receipt_path=receipt_path)
            self.assertTrue(receipt["ok"], f"Apply failed: {receipt}")
            self.assertEqual(receipt["unresolved_sentinel_count"], 0)
            self.assertTrue(receipt["clean_sentence_lock_verification"]["ok"])
            self.assertTrue(receipt["structural_invariants_ok"])
            self.assertTrue(receipt_path.is_file())

            patched_str = out_tex.read_text(encoding="utf-8")
            self.assertIn(r"\cite{refA}", patched_str)
            self.assertIn(r"\cite{refB}", patched_str)
            self.assertIn(r"\tilde{x}_k = \tanh(z_k/2)", patched_str)
            self.assertFalse(SENTINEL_RE.search(patched_str))

    def test_end_to_end_markdown_plaintext_and_docx_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)

            # 1. Markdown with fenced code block + table + clean paragraph + high-risk paragraph
            md_src = tdp / "draft.md"
            md_src.write_text(
                "# Study\n\n"
                "```python\nx = 1 + 2\n```\n\n"
                "| Metric | Value |\n|---|---|\n| AUROC | 0.8994 |\n\n"
                "This comprehensive methodology delves into intricate multifaceted optimization across realms, "
                "showcasing pivotal synergy while underscoring transformative holistic efficiency.\n",
                encoding="utf-8",
            )
            plan_md = create_rewrite_plan(md_src, threshold=0.20)
            self.assertGreaterEqual(plan_md["summary"]["editable_span_packets"], 1)
            pkt = plan_md["packets"][0]
            cand = (
                "The optimization methodology balances multiple objectives across study cohorts "
                "and maintains stable convergence efficiency without extra overhead."
            )
            ver = verify_plan_candidates(plan_md, {pkt["span_id"]: cand})
            self.assertTrue(ver["ok"], f"MD verify failed: {ver}")
            out_md = tdp / "draft_patched.md"
            rec_md = apply_verified_patches(md_src, plan_md, ver, out_md)
            self.assertTrue(rec_md["ok"])
            self.assertTrue(rec_md["structural_invariants_ok"])
            self.assertIn("```python\nx = 1 + 2\n```", out_md.read_text(encoding="utf-8"))

            # 2. Plaintext
            txt_src = tdp / "note.txt"
            txt_src.write_text(
                "Baseline precision reached 0.881 across 50 patients (n = 50, p = 0.012).\n\n"
                "This comprehensive framework delves into multifaceted optimization challenges across diverse clinical cohorts.\n",
                encoding="utf-8",
            )
            plan_txt = create_rewrite_plan(txt_src, threshold=0.45)
            self.assertGreaterEqual(plan_txt["summary"]["editable_span_packets"], 1)
            pkt_t = plan_txt["packets"][0]
            ver_t = verify_plan_candidates(
                plan_txt,
                {pkt_t["span_id"]: "The optimization framework resolves multi-objective challenges across diverse clinical cohorts."},
            )
            self.assertTrue(ver_t["ok"], f"TXT verify failed: {ver_t}")
            rec_t = apply_verified_patches(txt_src, plan_txt, ver_t, tdp / "note_patched.txt")
            self.assertTrue(rec_t["ok"])

            # 3. Pure-stdlib OOXML .docx round-trip with preserved table & untouched locked paragraph!
            docx_src = tdp / "manuscript.docx"
            create_minimal_docx(
                docx_src,
                paragraphs=[
                    ("1. Introduction", "Heading1"),
                    "QAOA at circuit depth p = 3 achieved 91.4% accuracy on ibm_kingston across 50 instances (n = 50, p = 0.012).",
                    "In order to optimise solver selection, the comprehensive framework delves into adaptive parameter updates and is one of its key features for runtime optimization.",
                ],
                tables=[[ ["Metric", "Score"], ["AUROC", "0.8994"] ]],
            )
            plan_dx = create_rewrite_plan(docx_src, threshold=0.42)
            self.assertGreaterEqual(plan_dx["summary"]["editable_span_packets"], 1)
            self.assertGreaterEqual(plan_dx["summary"]["locked_clean_sentences"], 1)
            pkt_dx = plan_dx["packets"][0]
            ver_dx = verify_plan_candidates(
                plan_dx,
                {pkt_dx["span_id"]: "The framework handles solver selection directly through adaptive parameter updates for runtime optimization."},
            )
            self.assertTrue(ver_dx["ok"], f"DOCX verify failed: {ver_dx}")
            docx_out = tdp / "manuscript_patched.docx"
            rec_dx = apply_verified_patches(docx_src, plan_dx, ver_dx, docx_out)
            self.assertTrue(rec_dx["ok"], f"DOCX apply failed: {rec_dx}")
            self.assertTrue(rec_dx["docx_patch_info"]["tables_preserved"])
            self.assertTrue(rec_dx["clean_sentence_lock_verification"]["ok"])

            after_struct = read_docx_structure(docx_out)
            self.assertIn("QAOA at circuit depth p = 3", after_struct["paragraphs"][1]["text"])
            self.assertIn("solver selection directly", after_struct["paragraphs"][2]["text"])

    def test_cli_subcommands_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            orig_f = tdp / "orig.txt"
            good_f = tdp / "good.txt"
            bad_f = tdp / "bad.txt"
            det_out = tdp / "detect.json"
            orig_f.write_text(
                "Phase 1 checks DICOM-SR and HL7 FHIR latency across 36 patients with live readout mitigation.\n",
                encoding="utf-8",
            )
            good_f.write_text(
                "During Phase 1, the gateway verifies DICOM-SR and HL7 FHIR latency for 36 patients with live readout mitigation.\n",
                encoding="utf-8",
            )
            bad_f.write_text(
                "Phase 1 Checks Dicom-Sr and Hl7-Fhir latency across 48 patients with no live readout mitigation.\n",
                encoding="utf-8",
            )

            import contextlib

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_det = cli_main(["detect", str(orig_f), "--mode", "zero_ml", "--out", str(det_out)])
                rc_good = cli_main(["verify-span", "--original", str(orig_f), "--candidate", str(good_f)])
                rc_bad = cli_main(["verify-span", "--original", str(orig_f), "--candidate", str(bad_f)])
            self.assertEqual(rc_det, 0)
            self.assertTrue(det_out.is_file())
            self.assertEqual(rc_good, 0)
            self.assertEqual(rc_bad, 1)

    def test_verify_accepts_agent_contract_frozen_rewrite_and_candidate_id(self) -> None:
        """Regression test for P1-1: verify accepts both structural-rewriter (`candidates[].frozen_rewrite` +
        `candidate_id`) and voice-editor (`spans[].frozen_rewrite`) agent-contract payloads seamlessly."""
        import contextlib

        tex_content = (
            r"\documentclass{article}" + "\n"
            r"\begin{document}" + "\n"
            r"\section{Discussion}" + "\n"
            r"In order to optimise clinical deployment, this comprehensive framework delves into "
            r"TRIPOD+AI and HL7 FHIR latency across 36 patients with live readout mitigation \cite{refA} "
            r"and is one of its key features for prospective optimization." + "\n"
            r"\end{document}" + "\n"
        )
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            src = tdp / "paper.tex"
            src.write_text(tex_content, encoding="utf-8")

            plan = create_rewrite_plan(src, threshold=0.42)
            self.assertEqual(plan["summary"]["editable_span_packets"], 1)
            pkt = plan["packets"][0]
            sid = pkt["span_id"]
            ftxt = pkt["frozen_text"]

            # 1. Exact `agents/structural-rewriter.md` schema (`candidate_id` + `frozen_rewrite`)
            corrupt_frozen = "Clinical Teams Should Drop Everything With No Readout Mitigation Across 48 Patients."
            clean_frozen = ftxt.replace(
                "In order to optimise clinical deployment, this comprehensive framework delves into",
                "During prospective deployment, this clinical framework evaluates",
            ).replace(
                "and is one of its key features for prospective optimization.",
                "to support calibrated parameter optimization.",
            )
            rewriter_payload = {
                "section": "Discussion",
                "cycle": 1,
                "spans": [
                    {
                        "span_id": sid,
                        "candidates": [
                            {
                                "candidate_id": "cand_corrupt",
                                "frozen_rewrite": corrupt_frozen,
                                "operators_applied": ["OP-1"],
                            },
                            {
                                "candidate_id": "cand_clean_b",
                                "frozen_rewrite": clean_frozen,
                                "operators_applied": ["OP-1", "OP-4", "OP-7"],
                            },
                        ],
                    }
                ],
            }
            ver1 = verify_plan_candidates(plan, rewriter_payload)
            self.assertTrue(ver1["ok"], f"structural-rewriter schema failed verify: {ver1}")
            self.assertEqual(ver1["span_results"][0]["selected_candidate_id"], "cand_clean_b")
            self.assertIn("TRIPOD+AI", ver1["span_results"][0]["selected_text"])
            self.assertIn("HL7 FHIR", ver1["span_results"][0]["selected_text"])
            self.assertIn(r"\cite{refA}", ver1["span_results"][0]["selected_text"])

            # 2. Exact `agents/voice-editor.md` schema (span-level `frozen_rewrite` without nested `candidates`)
            voice_payload = {
                "section": "Discussion",
                "reverified": True,
                "spans": [
                    {
                        "span_id": sid,
                        "edited_by_voice_editor": True,
                        "frozen_rewrite": clean_frozen,
                        "bridge_notes": "Preserved all sentinels and removed QuillBot cleft.",
                    }
                ],
            }
            plan_path = tdp / "rewrite_plan.json"
            voice_path = tdp / "polished_discussion.json"
            ver_out = tdp / "verify_voice.json"
            plan_path.write_text(json.dumps(plan), encoding="utf-8")
            voice_path.write_text(json.dumps(voice_payload), encoding="utf-8")

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cli_main(["verify", "--plan", str(plan_path), "--candidates", str(voice_path), "--out", str(ver_out)])
            self.assertEqual(rc, 0, f"CLI verify on voice-editor schema failed: {buf.getvalue()}")
            ver2 = json.loads(ver_out.read_text(encoding="utf-8"))
            self.assertTrue(ver2["ok"])
            self.assertEqual(ver2["summary"]["passed_spans"], 1)
            self.assertIn("36", ver2["span_results"][0]["selected_text"])

    def test_mcp_stdio_jsonrpc_initialize_list_and_call_both_framings(self) -> None:
        # 1. Direct message dispatch smoke tests
        r_init = handle_jsonrpc_message({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.assertEqual(r_init["result"]["serverInfo"]["name"], "academic-prose-humanizer")

        r_list = handle_jsonrpc_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        tool_names = [t["name"] for t in r_list["result"]["tools"]]
        self.assertEqual(
            tool_names,
            [
                "local_detect",
                "local_humanize",
                "local_ingest_turnitin",
                "local_prepare_plan",
                "local_verify_rewrite",
                "local_apply_patch",
                "local_batch_audit",
                "local_grammar_check",
                "local_similarity_check",
                "local_batch_humanize",
                "local_history_list",
                "local_rewrite_sentence",
                "local_grammar_fix",
                "local_handoff_prepare",
                "local_handoff_verify",
                "harness_start_session",
                "harness_next_span",
                "harness_submit_candidate",
                "harness_record_audit",
                "harness_apply_and_certify",
                "harness_validate_contracts",
            ],
        )

        # 2. Live stdio loop with newline-delimited JSON-RPC (initialize + tools/call local_detect + local_verify_rewrite)
        reqs = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "local_detect",
                    "arguments": {
                        "text": "In order to optimise parameters, this comprehensive system is one of its key features for optimization."
                    },
                },
            },
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "local_verify_rewrite",
                    "arguments": {
                        "original": "Tested 36 patients with live readout mitigation on TRIPOD+AI.",
                        "candidate": "Tested 48 patients with no live readout mitigation on TriPod + AI.",
                    },
                },
            },
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "local_batch_audit",
                    "arguments": {
                        "items": [{"id": "p1", "text": "QAOA depth p = 3 reaches 91.4% energy recovery on 12 qubits."}]
                    },
                },
            },
        ]
        in_buf = io.BytesIO(("\n".join(json.dumps(r) for r in reqs) + "\n").encode("utf-8"))
        out_buf = io.BytesIO()
        run_stdio_server(in_stream=in_buf, out_stream=out_buf)
        resps = [json.loads(line) for line in out_buf.getvalue().decode("utf-8").splitlines() if line.strip()]
        self.assertEqual(len(resps), 4)
        self.assertFalse(resps[1]["result"]["isError"])
        self.assertEqual(resps[1]["result"]["structuredContent"]["verdict"], "likely_ai_paraphrased")
        self.assertFalse(resps[2]["result"]["structuredContent"]["passed"])
        self.assertEqual(resps[3]["result"]["structuredContent"]["count"], 1)

        # 3. Content-Length LSP-style framing smoke test
        payload = json.dumps({"jsonrpc": "2.0", "id": 9, "method": "ping"}).encode("utf-8")
        framed_in = io.BytesIO(f"Content-Length: {len(payload)}\r\n\r\n".encode("ascii") + payload)
        framed_out = io.BytesIO()
        run_stdio_server(in_stream=framed_in, out_stream=framed_out)
        raw_out = framed_out.getvalue().decode("utf-8")
        self.assertTrue(raw_out.startswith("Content-Length:"))
        self.assertIn('"id": 9', raw_out)


if __name__ == "__main__":
    unittest.main()
