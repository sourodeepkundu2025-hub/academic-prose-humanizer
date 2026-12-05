"""Comprehensive v2.0 Pipeline Tests: Providers, Closed-Loop Rewriter, Grammar & Similarity,
SQLite History Store, Parallel Batch Engine, v2.0 CLI Subcommands, and 11-Tool MCP Server."""

from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
from urllib import error as urllib_error

_SRC_DIR = str(Path(__file__).resolve().parent.parent / "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

import prose_humanizer
from prose_humanizer.batch import run_batch
from prose_humanizer.cli import main as cli_main
from prose_humanizer.docx_io import create_minimal_docx, read_docx_structure
from prose_humanizer.grammar_and_similarity import check_grammar_and_style, check_similarity
from prose_humanizer.history import HistoryStore
from prose_humanizer.locks_and_freeze import SENTINEL_RE, freeze_protected_tokens, restore_protected_tokens
from prose_humanizer.mcp_server import handle_jsonrpc_message
from prose_humanizer.providers import (
    AnthropicProvider,
    BaseRewriteProvider,
    DeterministicOfflineProvider,
    GeminiProvider,
    OllamaProvider,
    OpenAICompatProvider,
    OpenAIProvider,
    create_provider,
    list_providers,
)
from prose_humanizer.rewriter import (
    build_span_prompts,
    compute_word_diff,
    humanize_document,
    humanize_text,
)


class _ScriptedMockProvider(BaseRewriteProvider):
    """Deterministic test double recording received prompts and returning scripted pass outputs."""

    def __init__(self, passes: list[list[str]]) -> None:
        super().__init__(name="mock_llm", model="mock-v2")
        self._passes = passes
        self.calls: list[dict] = []

    def rewrite_span(
        self,
        frozen_span: str,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.7,
        n: int = 1,
    ) -> list[str]:
        call_idx = len(self.calls)
        self.calls.append({
            "frozen_span": frozen_span,
            "system_prompt": system_prompt,
            "user_prompt": user_prompt,
            "temperature": temperature,
            "n": n,
        })
        if call_idx < len(self._passes):
            return list(self._passes[call_idx])
        return list(self._passes[-1])


class _FakeHTTPResponse:
    def __init__(self, payload: dict) -> None:
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> _FakeHTTPResponse:
        return self

    def __exit__(self, *args: object) -> bool:
        return False


class TestV2Providers(unittest.TestCase):
    def test_sdk_version_and_provider_registry(self) -> None:
        self.assertEqual(prose_humanizer.__version__, "3.0.0")
        provs = list_providers()
        ids = [p["id"] for p in provs]
        self.assertEqual(
            ids,
            ["deterministic_offline", "ollama", "openai_compat", "gemini", "openai", "anthropic"],
        )
        for p in provs:
            for key in ("id", "label", "kind", "configured", "env_var", "default_model", "notes"):
                self.assertIn(key, p)
        self.assertTrue(provs[0]["configured"])
        self.assertEqual(provs[0]["kind"], "offline")

        # Factory + aliases + error handling
        self.assertIsInstance(create_provider("deterministic_offline"), DeterministicOfflineProvider)
        self.assertIsInstance(create_provider("offline"), DeterministicOfflineProvider)
        self.assertIsInstance(create_provider("ollama"), OllamaProvider)
        self.assertIsInstance(create_provider("openai_compat"), OpenAICompatProvider)
        self.assertIsInstance(create_provider("lmstudio"), OpenAICompatProvider)
        self.assertIsInstance(create_provider("gemini"), GeminiProvider)
        self.assertIsInstance(create_provider("openai"), OpenAIProvider)
        self.assertIsInstance(create_provider("anthropic"), AnthropicProvider)
        with self.assertRaises(ValueError):
            create_provider("nonexistent_provider_xyz")

    def test_deterministic_offline_provider_preserves_sentinels_and_eradicates_spin(self) -> None:
        raw = (
            r"It is worth noting that in order to optimise clinical routing across 36 patients "
            r"\cite{refA}, this comprehensive tapestry delves into multifaceted learning-driven "
            r"mechanisms on TRIPOD+AI ($<0.98$, 0.0656) and plays a pivotal role in runtime optimization — "
            r"underscoring seamless performance, while the system also tracks secondary baseline checks "
            r"across hospital queues, audit records, calibration tables, and external cohorts without extra delay."
        )
        frz = freeze_protected_tokens(raw)
        prov = DeterministicOfflineProvider()
        self.assertEqual(prov.mode, "structural_lite_offline")

        cands = prov.rewrite_span(frz["frozen_text"], "", "", temperature=0.75, n=3)
        self.assertEqual(len(cands), 3)
        for cand in cands:
            rest = restore_protected_tokens(cand, frz["sentinel_map"])
            self.assertTrue(rest["ok"], f"Sentinel corruption: {rest}")
            txt = rest["restored_text"]
            self.assertIn(r"\cite{refA}", txt)
            self.assertIn("TRIPOD+AI", txt)
            self.assertIn("0.0656", txt)
            self.assertNotIn("It is worth noting that", txt)
            self.assertNotIn("in order to", txt.lower())
            self.assertNotIn("delves", txt.lower())
            self.assertNotIn("tapestry", txt.lower())
            self.assertNotIn("optimise", txt.lower())
            self.assertNotIn("—", txt)

    def test_http_providers_headers_and_zero_secret_leakage(self) -> None:
        secret = "sk-SUPER-SECRET-TEST-KEY-98765"

        # 1. Gemini uses x-goog-api-key header (never query string!)
        with mock.patch("urllib.request.urlopen") as m_open:
            m_open.return_value = _FakeHTTPResponse(
                {"candidates": [{"content": {"parts": [{"text": "Clean rewritten span."}]}}]}
            )
            gp = GeminiProvider(api_key=secret, model="gemini-2.5-flash")
            out = gp.rewrite_span("span", "sys", "usr", n=1)
            self.assertEqual(out, ["Clean rewritten span."])
            req_obj = m_open.call_args[0][0]
            self.assertNotIn(secret, req_obj.full_url)
            self.assertEqual(req_obj.headers.get("X-goog-api-key"), secret)

        # 2. OpenAI & Anthropic redact raw key from HTTP error messages
        fake_err = urllib_error.HTTPError(
            url="https://api.openai.com/v1/chat/completions",
            code=401,
            msg="Unauthorized",
            hdrs=None,
            fp=io.BytesIO(f"Invalid key {secret}".encode("utf-8")),
        )
        with mock.patch("urllib.request.urlopen", side_effect=fake_err):
            op = OpenAIProvider(api_key=secret)
            with self.assertRaises(RuntimeError) as ctx:
                op.rewrite_span("span", "sys", "usr")
            self.assertNotIn(secret, str(ctx.exception))
            self.assertIn("REDACTED", str(ctx.exception))

        # 3. Ollama & OpenAI-compat & Anthropic success parsing
        with mock.patch("urllib.request.urlopen") as m_open:
            m_open.return_value = _FakeHTTPResponse({"message": {"content": "```text\nOllama output.\n```"}})
            ol = OllamaProvider(model="llama3.1:8b")
            self.assertEqual(ol.rewrite_span("span", "sys", "usr"), ["Ollama output."])

        with mock.patch("urllib.request.urlopen") as m_open:
            m_open.return_value = _FakeHTTPResponse({"choices": [{"message": {"content": "Rewritten: Compat output."}}]})
            oc = OpenAICompatProvider(base_url="http://127.0.0.1:1234/v1", model="qwen2.5:7b")
            self.assertEqual(oc.rewrite_span("span", "sys", "usr"), ["Compat output."])

        with mock.patch("urllib.request.urlopen") as m_open:
            m_open.return_value = _FakeHTTPResponse({"content": [{"type": "text", "text": "Anthropic output."}]})
            ap = AnthropicProvider(api_key=secret)
            self.assertEqual(ap.rewrite_span("span", "sys", "usr"), ["Anthropic output."])

    def test_provider_url_scheme_guard_rejects_file_and_ftp(self) -> None:
        for bad_url in ("file:///etc/passwd", "file://C:/Windows/win.ini", "ftp://example.com/api", "javascript:alert(1)"):
            with self.assertRaises(ValueError):
                create_provider("ollama", base_url=bad_url)
            with self.assertRaises(ValueError):
                create_provider("openai_compat", base_url=bad_url)
            with self.assertRaises(ValueError):
                create_provider("openai", base_url=bad_url, api_key="sk-test")
            with self.assertRaises(ValueError):
                create_provider("gemini", base_url=bad_url, api_key="sk-test")
            with self.assertRaises(ValueError):
                create_provider("anthropic", base_url=bad_url, api_key="sk-test")


class TestV2ClosedLoopRewriter(unittest.TestCase):
    def test_compute_word_diff_roundtrips_whitespace_verbatim(self) -> None:
        before = "In order to optimise parameters, the comprehensive framework delves into details.\n\nSecond paragraph."
        after = "To optimize parameters, the full framework examines details.\n\nSecond paragraph."
        tokens = compute_word_diff(before, after)
        rebuilt_before = "".join(t["text"] for t in tokens if t["op"] != "insert")
        rebuilt_after = "".join(t["text"] for t in tokens if t["op"] != "delete")
        self.assertEqual(rebuilt_before, before)
        self.assertEqual(rebuilt_after, after)
        self.assertTrue(any(t["op"] == "insert" for t in tokens))
        self.assertTrue(any(t["op"] == "delete" for t in tokens))

    def test_build_span_prompts_includes_operators_bands_sentinels_and_feedback(self) -> None:
        pkt = {
            "span_id": "SPAN_001",
            "priority_reason": "AI_PARAPHRASED_PURPLE",
            "baseline_p_risk": 0.78,
            "frozen_text": "In order to optimise ⟦TERM_001⟧ across ⟦NUM_001⟧ cohorts.",
            "sentinel_map": {"⟦TERM_001⟧": "TRIPOD+AI", "⟦NUM_001⟧": "36"},
            "context_before_locked_readonly": "Baseline cohorts reached 0.8994 AUROC.",
            "context_after_locked_readonly": "Readout latency stayed below 12 ms.",
            "canonical_seam_nouns": ["AUROC", "cohorts", "latency"],
            "prescriptions": [{"operator": "DE_SPIN_PURPLE", "priority": "critical", "current": "60", "target": "0", "action": "Strip clefts."}],
        }
        sys_p, usr_p = build_span_prompts(
            pkt,
            readability="phd",
            purpose="journal_q1",
            strength="enhanced",
            voice_policy="third_person_strict",
            prior_feedback=["func_share still 20.1% — unpack dense modifiers"],
        )
        for marker in ("OP-1", "OP-8", "25-32%", "0.38-0.46", "190-235", "18-30%", "0.15-0.30", "STRICT THIRD-PERSON"):
            self.assertIn(marker, sys_p)
        for marker in ("⟦TERM_001⟧", "⟦NUM_001⟧", "func_share still 20.1%", "Baseline cohorts reached 0.8994 AUROC."):
            self.assertIn(marker, usr_p)

    def test_humanize_text_offline_eradicates_purple_spin_and_preserves_locked_sentences(self) -> None:
        locked_sent = (
            "QAOA at circuit depth p = 3 achieved 91.4% accuracy on ibm_kingston across 50 instances "
            "(n = 50, p = 0.012)."
        )
        purple_sent = (
            "In order to automate parameter scheduling and adaptive re-optimization, the system incorporates a "
            "modular orchestration layer. The controller's feedback-driven optimisation mechanism, which uses "
            "iterative telemetry updates to improve convergence quality, is one of its key features. "
            "Furthermore, the growing difficulty of distributed scheduling is what spurred this comprehensive tapestry."
        )
        full_text = f"{locked_sent}\n\n{purple_sent}"
        res = humanize_text(
            full_text,
            provider="deterministic_offline",
            locked_sentences=[locked_sent],
            readability="phd",
            purpose="journal_q1",
            strength="enhanced",
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["provider"], "deterministic_offline")
        self.assertIn(locked_sent, res["humanized_text"])
        self.assertTrue(res["preservation_report"]["locked_sentences_ok"])
        self.assertGreaterEqual(res["preservation_report"]["locked_sentences_verified"], 1)
        self.assertEqual(res["preservation_report"]["unresolved_sentinel_count"], 0)
        self.assertGreaterEqual(res["before_detect"]["stylometric_profile"]["paraphrase_spin"]["spin_score_0_100"], 30.0)
        self.assertEqual(res["preservation_report"]["after_spin_alerts"], 0)
        self.assertFalse(res["after_detect"]["stylometric_profile"]["paraphrase_spin"]["alert"])
        self.assertTrue(len(res["diff_tokens"]) > 0)
        self.assertIn("offline", res["offline_proxy_disclaimer"].lower())

    def test_closed_loop_pass1_corrupt_rejected_and_pass2_diagnostic_retry_succeeds(self) -> None:
        orig = (
            "This comprehensive framework delves into multifaceted clinical routing across 36 patients "
            "on TRIPOD+AI with live readout mitigation, showcasing pivotal synergy."
        )
        frz = freeze_protected_tokens(orig)
        # Pass 1 returns a corrupt candidate (drops sentinels & flips polarity `with no`) -> MUST BE REJECTED!
        corrupt_p1 = "Clinical teams dropped everything across 48 patients with no live readout mitigation."
        # Pass 2 returns a clean candidate preserving every sentinel and eliminating AI tells
        clean_p2 = frz["frozen_text"].replace(
            "This comprehensive framework delves into multifaceted clinical routing across",
            "The evaluation pipeline measures clinical routing across",
        ).replace(
            ", showcasing pivotal synergy.",
            " under fixed calibration limits.",
        )
        mock_prov = _ScriptedMockProvider(passes=[[corrupt_p1], [clean_p2]])
        res = humanize_text(
            orig,
            provider=mock_prov,
            strength="maximum",
            candidates_per_pass=1,
            max_passes=2,
            target_score=95.0,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(len(mock_prov.calls), 2)
        # Verify Pass 2 received exact D1/D4/D5 diagnostic retry feedback!
        self.assertIn("DIAGNOSTIC RETRY FEEDBACK", mock_prov.calls[1]["user_prompt"])
        self.assertIn("D1", mock_prov.calls[1]["user_prompt"])
        self.assertIn("36", res["humanized_text"])
        self.assertIn("TRIPOD+AI", res["humanized_text"])
        self.assertNotIn("with no", res["humanized_text"])
        self.assertEqual(res["spans"][0]["passes_used"], 2)
        self.assertTrue(res["spans"][0]["invariants_passed"])

    def test_closed_loop_early_stop_on_pass1_eradication(self) -> None:
        orig = (
            "This comprehensive methodology delves into intricate multifaceted optimization across realms, "
            "underscoring pivotal synergy for 36 patients on TRIPOD+AI."
        )
        frz = freeze_protected_tokens(orig)
        clean_low_risk = (
            "Across ⟦NUM_001⟧ patients under ⟦TERM_001⟧ (n = 36, p = 0.012) — wait no, "
        )
        # Build clean, valid rewrite without introducing new numbers (so D4 passes!) and without dashes
        clean_valid = frz["frozen_text"].replace(
            "This comprehensive methodology delves into intricate multifaceted optimization across realms, underscoring pivotal synergy for",
            "Calibration audits evaluate direct parameter optimization across clinical cohorts for",
        )
        del clean_low_risk
        mock_prov = _ScriptedMockProvider(passes=[[clean_valid], [clean_valid]])
        res = humanize_text(
            orig,
            provider=mock_prov,
            strength="maximum",
            candidates_per_pass=1,
            max_passes=3,
            target_score=99.0,  # Guaranteed <= target_score to trigger early stop on Pass 1
        )
        self.assertEqual(len(mock_prov.calls), 1)
        self.assertEqual(res["spans"][0]["passes_used"], 1)
        self.assertTrue(res["spans"][0]["eradicated"])
        self.assertEqual(res["eradicated_spans"], 1)

    def test_closed_loop_all_corrupt_never_corrupts_source_and_flags_needs_review(self) -> None:
        orig = "Phase 1 checks DICOM-SR and HL7 FHIR latency across 36 patients with live readout mitigation."
        bad_always = "We Dropped Everything Across 99 Patients With No Mitigation."
        mock_prov = _ScriptedMockProvider(passes=[[bad_always], [bad_always]])
        res = humanize_text(
            orig,
            provider=mock_prov,
            strength="maximum",
            candidates_per_pass=1,
            max_passes=2,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["humanized_text"], orig)
        self.assertEqual(res["spans"][0]["status"], "needs_review")
        self.assertFalse(res["spans"][0]["invariants_passed"])
        self.assertEqual(res["preservation_report"]["needs_review_spans"], 1)

    def test_humanize_text_mode_a_turnitin_map_respects_white_and_edits_purple(self) -> None:
        s1 = "Baseline validation achieved 0.8994 AUROC on 50 held-out subjects without tuning."
        s2 = "In order to optimise routing, this comprehensive framework delves into multifaceted workflows and is one of its key features."
        text = f"{s1} {s2}"
        t_map = {
            "sentences": [
                {"plain_text": s1, "label": "WHITE", "lock_status": "LOCKED_CLEAN"},
                {"plain_text": s2, "label": "PURPLE", "lock_status": "EDITABLE_AI_PARAPHRASED"},
            ]
        }
        res = humanize_text(text, turnitin_map=t_map, provider="deterministic_offline")
        self.assertIn(s1, res["humanized_text"])
        self.assertNotIn("delves", res["humanized_text"].lower())
        self.assertNotIn("optimise", res["humanized_text"].lower())
        self.assertTrue(res["preservation_report"]["locked_sentences_ok"])

    def test_humanize_document_atomic_multiformat_tex_md_txt_docx(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)

            # 1. LaTeX (.tex) with locked sentence, table, equation, and Purple-spun paragraph
            tex_src = tdp / "paper.tex"
            tex_src.write_text(
                r"""\documentclass{article}
\begin{document}
\section{Methods}
QAOA at circuit depth $p = 3$ achieved $91.4\%$ accuracy on \texttt{ibm_kingston} \cite{refA}.

In order to optimise clinical routing across 36 patients \cite{refB}, this comprehensive framework delves into multifaceted optimization across realms and is one of its key features for prospective optimization.

\begin{table}[h]
\caption{Cohort metrics.}
\label{tab:m}
\begin{tabular}{lc}
Model & AUROC \\
Baseline & 0.8994 \\
\end{tabular}
\end{table}

\begin{equation}
\label{eq:m}
\tilde{x}_k = \tanh(z_k/2)
\end{equation}
\end{document}
""",
                encoding="utf-8",
            )
            tex_out = tdp / "paper_clean.tex"
            tex_rec = tdp / "tex_receipt.json"
            res_tex = humanize_document(tex_src, tex_out, receipt_path=tex_rec, provider="deterministic_offline")
            self.assertTrue(res_tex["ok"], f"TeX humanize failed: {res_tex}")
            self.assertTrue(tex_out.is_file() and tex_rec.is_file())
            out_s = tex_out.read_text(encoding="utf-8")
            self.assertIn(r"\cite{refA}", out_s)
            self.assertIn(r"\cite{refB}", out_s)
            self.assertIn(r"\tilde{x}_k = \tanh(z_k/2)", out_s)
            self.assertNotIn("delves", out_s.lower())
            self.assertFalse(SENTINEL_RE.search(out_s))
            self.assertTrue(res_tex["receipt"]["structural_invariants_ok"])

            # 2. Markdown (.md)
            md_src = tdp / "note.md"
            md_src.write_text(
                "# Summary\n\n```python\nx = 42\n```\n\n"
                "In order to optimise latency, this comprehensive system delves into multifaceted optimization and is one of its key features.\n",
                encoding="utf-8",
            )
            md_out = tdp / "note_clean.md"
            res_md = humanize_document(md_src, md_out, provider="deterministic_offline")
            self.assertTrue(res_md["ok"])
            self.assertIn("```python\nx = 42\n```", md_out.read_text(encoding="utf-8"))
            self.assertNotIn("delves", md_out.read_text(encoding="utf-8").lower())

            # 3. Plaintext (.txt)
            txt_src = tdp / "draft.txt"
            txt_src.write_text(
                "It is worth noting that in order to optimise execution, this comprehensive framework delves into multifaceted optimization.\n",
                encoding="utf-8",
            )
            txt_out = tdp / "draft_clean.txt"
            res_txt = humanize_document(txt_src, txt_out, provider="deterministic_offline", strength="maximum")
            self.assertTrue(res_txt["ok"])
            self.assertNotIn("It is worth noting", txt_out.read_text(encoding="utf-8"))

            # 4. Word (.docx)
            dx_src = tdp / "ms.docx"
            create_minimal_docx(
                dx_src,
                paragraphs=[
                    ("1. Methods", "Heading1"),
                    "QAOA at circuit depth p = 3 achieved 91.4% accuracy on ibm_kingston across 50 instances (n = 50, p = 0.012).",
                    "In order to optimise solver selection, this comprehensive framework delves into multifaceted updates and is one of its key features for runtime optimization.",
                ],
                tables=[[["Metric", "Value"], ["AUROC", "0.8994"]]],
            )
            dx_out = tdp / "ms_clean.docx"
            res_dx = humanize_document(dx_src, dx_out, provider="deterministic_offline")
            self.assertTrue(res_dx["ok"], f"DOCX humanize failed: {res_dx}")
            self.assertTrue(res_dx["receipt"]["docx_patch_info"]["tables_preserved"])
            after_dx = read_docx_structure(dx_out)
            self.assertIn("QAOA at circuit depth p = 3", after_dx["paragraphs"][1]["text"])
            self.assertNotIn("delves", after_dx["paragraphs"][2]["text"].lower())


class TestV2GrammarSimilarityHistoryBatch(unittest.TestCase):
    def test_grammar_and_style_catches_all_academic_defect_classes(self) -> None:
        bad_text = (
            r"We Tested The Clinical Pipeline With Live Data  , and we observed the the anomaly — "
            r"you should analyse how optimization affects colour and behavior across this groundbreaking realm "
            r"\cite{refA. "
            r"furthermore, however, this sentence runs far past the recommended ceiling because it keeps adding "
            r"clause after clause across hospital departments, calibration benchmarks, retrospective audits, "
            r"radiology queues, statistical validation tables, sensitivity curves, hardware error profiles, "
            r"and institutional review workflows without ever reaching a clean stopping point for readers today."
        )
        res = check_grammar_and_style(bad_text, voice_policy="third_person_strict", spelling_preference="auto")
        self.assertFalse(res["ok"])
        self.assertLess(res["score_0_100"], 80.0)
        cats = {i["category"] for i in res["issues"]}
        for expected in ("latex_syntax", "repetition", "spacing", "punctuation", "casing", "title_case", "run_on", "spelling", "hype", "voice"):
            self.assertIn(expected, cats, f"Missing expected grammar category '{expected}' in {cats}")

        # Verify first_person_allowed does not flag `We`
        fp_clean = "We evaluated 50 patients across two independent centers using fixed calibration thresholds."
        res_strict = check_grammar_and_style(fp_clean, voice_policy="third_person_strict")
        res_allow = check_grammar_and_style(fp_clean, voice_policy="first_person_allowed")
        self.assertTrue(any(i["category"] == "voice" for i in res_strict["issues"]))
        self.assertFalse(any(i["category"] == "voice" for i in res_allow["issues"]))

    def test_similarity_shingle_overlap_and_turnitin_map(self) -> None:
        ref = (
            "Variational quantum eigensolver circuits optimize parameterized rotation angles on superconducting "
            "transmon processors using gradient-free classical loops."
        )
        draft = (
            "Variational quantum eigensolver circuits optimize parameterized rotation angles on superconducting "
            "transmon processors. Independent post-processing removes readout bias cleanly."
        )
        sim = check_similarity(draft, references=[{"id": "paper_1", "title": "VQE Paper", "text": ref}], shingle_size=5)
        self.assertGreater(sim["similarity_pct"], 40.0)
        self.assertAlmostEqual(sim["originality_score_0_100"] + sim["similarity_pct"], 100.0, places=2)
        self.assertGreaterEqual(len(sim["matched_spans"]), 1)
        self.assertEqual(sim["reference_scores"][0]["reference_id"], "paper_1")

        # Empty references emits clear warning
        empty_sim = check_similarity(draft, references=None)
        self.assertEqual(empty_sim["originality_score_0_100"], 100.0)
        self.assertIn("No reference", empty_sim["warning"])

        # Turnitin similarity map support
        t_sim = check_similarity(
            draft,
            turnitin_map={"sentences": [{"plain_text": ref, "label": "SIMILARITY", "similarity_pct": 90.0}]},
            shingle_size=5,
        )
        self.assertGreater(t_sim["similarity_pct"], 40.0)

    def test_history_store_crud_search_pin_and_secret_sanitization(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "test_history.db"
            store = HistoryStore(db_path=db)

            e1 = store.save_entry(
                title="Abstract Humanize",
                tool="humanize",
                input_text="Original draft on quantum calibration.",
                output_text="Clean draft on quantum calibration.",
                metadata={"provider": "deterministic_offline", "api_key": "SECRET_DO_NOT_STORE"},
            )
            e2 = store.save_entry(
                title="Methods Detect",
                tool="detect",
                input_text="Clinical MRI triage evaluation.",
                output_text="score=24.0",
                metadata={"score_0_100": 24.0},
            )
            self.assertNotIn("api_key", e1["metadata"])
            fetched = store.get_entry(e1["id"])
            self.assertIsNotNone(fetched)
            self.assertEqual(fetched["title"], "Abstract Humanize")

            # Search & tool filter
            q_res = store.list_entries(query="quantum")
            self.assertEqual(len(q_res), 1)
            self.assertEqual(q_res[0]["id"], e1["id"])
            t_res = store.list_entries(tool="detect")
            self.assertEqual(len(t_res), 1)
            self.assertEqual(t_res[0]["id"], e2["id"])

            # Pinning orders pinned first & filters cleanly
            self.assertTrue(store.set_pinned(e1["id"], True))
            pinned_list = store.list_entries(pinned_only=True)
            self.assertEqual(len(pinned_list), 1)
            self.assertEqual(pinned_list[0]["id"], e1["id"])
            self.assertTrue(pinned_list[0]["pinned"])

            # Delete
            self.assertTrue(store.delete_entry(e1["id"]))
            self.assertIsNone(store.get_entry(e1["id"]))
            self.assertFalse(store.delete_entry("nonexistent_id"))

            # Verify PROSE_HUMANIZER_DB_PATH environment variable is honored when db_path is omitted
            env_db = Path(td) / "env_subdir" / "env_history.db"
            with mock.patch.dict(os.environ, {"PROSE_HUMANIZER_DB_PATH": str(env_db)}):
                env_store = HistoryStore()
                self.assertEqual(env_store.db_path, env_db)
                saved = env_store.save_entry("Env DB Test", "humanize", "in", "out")
                self.assertEqual(env_store.get_entry(saved["id"])["title"], "Env DB Test")
                self.assertTrue(env_db.is_file())

    def test_batch_parallel_execution_and_per_item_exception_isolation(self) -> None:
        items = [
            {"id": "ok_1", "text": "In order to optimise parameters, this comprehensive tool delves into updates."},
            {"id": "bad_item", "text": "Will fail", "provider": "invalid_provider_xyz", "api_key": "sk-SECRET-XYZ"},
            {"id": "ok_2", "text": "QAOA at circuit depth p = 3 reaches 91.4% recovery on 12 qubits."},
        ]
        res = run_batch(items, operation="humanize", defaults={"provider": "deterministic_offline"}, max_workers=3)
        self.assertFalse(res["ok"])  # One item failed
        self.assertEqual(res["total"], 3)
        self.assertEqual(res["succeeded"], 2)
        self.assertEqual(res["failed"], 1)
        # Input order preserved!
        self.assertEqual([r["id"] for r in res["results"]], ["ok_1", "bad_item", "ok_2"])
        self.assertTrue(res["results"][0]["ok"])
        self.assertFalse(res["results"][1]["ok"])
        self.assertNotIn("sk-SECRET-XYZ", res["results"][1]["error"])
        self.assertTrue(res["results"][2]["ok"])

        # Grammar & detect & similarity batch modes
        res_gr = run_batch(
            [{"id": "g1", "text": "We saw the the anomaly."}],
            operation="grammar",
            max_workers=2,
        )
        self.assertTrue(res_gr["ok"])
        self.assertGreaterEqual(res_gr["results"][0]["result"]["issue_count"], 2)

        res_det = run_batch(
            [{"id": "d1", "text": "QAOA depth p = 3 reaches 91.4% on 12 qubits."}],
            operation="detect",
        )
        self.assertTrue(res_det["ok"])
        self.assertIn("score_0_100", res_det["results"][0]["result"])

        res_sim = run_batch(
            [{"id": "s1", "text": "alpha beta gamma delta epsilon zeta", "references": ["alpha beta gamma delta epsilon zeta"]}],
            operation="similarity",
            defaults={"shingle_size": 4},
        )
        self.assertTrue(res_sim["ok"])
        self.assertEqual(res_sim["results"][0]["result"]["similarity_pct"], 100.0)


class TestV2CLIAndMCP(unittest.TestCase):
    def test_v2_cli_subcommands_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            draft = tdp / "draft.txt"
            draft.write_text(
                "In order to optimise parameters, this comprehensive framework delves into multifaceted updates and is one of its key features.\n",
                encoding="utf-8",
            )
            out_txt = tdp / "draft_clean.txt"
            rec_json = tdp / "receipt.json"
            ref_txt = tdp / "ref.txt"
            ref_txt.write_text("In order to optimise parameters, this comprehensive framework delves into updates.\n", encoding="utf-8")
            batch_json = tdp / "batch.json"
            batch_json.write_text(
                json.dumps([{"id": "b1", "text": "It is worth noting that this delves into realms."}]),
                encoding="utf-8",
            )
            db_path = tdp / "cli_history.db"

            def _run_cli(argv: list[str]) -> tuple[int, dict]:
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = cli_main(argv)
                return rc, json.loads(buf.getvalue())

            # 1. providers
            rc, out_p = _run_cli(["providers"])
            self.assertEqual(rc, 0)
            self.assertEqual(len(out_p["providers"]), 6)

            # 2. humanize (file atomic mode + receipt + history save)
            rc, out_h = _run_cli([
                "humanize", str(draft),
                "--out", str(out_txt),
                "--receipt", str(rec_json),
                "--save-history",
                "--db", str(db_path),
            ])
            self.assertEqual(rc, 0)
            self.assertTrue(out_h["ok"])
            self.assertTrue(out_txt.is_file() and rec_json.is_file())

            # 3. grammar
            rc, out_g = _run_cli(["grammar", str(draft)])
            self.assertEqual(rc, 0)  # warnings only, 0 critical
            self.assertGreater(out_g["issue_count"], 0)

            # 4. similarity
            rc, out_s = _run_cli(["similarity", str(draft), "--ref", str(ref_txt), "--shingle-size", "4"])
            self.assertEqual(rc, 0)
            self.assertGreater(out_s["similarity_pct"], 25.0)

            # 5. batch
            rc, out_b = _run_cli(["batch", str(batch_json), "--operation", "humanize"])
            self.assertEqual(rc, 0)
            self.assertEqual(out_b["succeeded"], 1)

            # 6. history list / pin / get / delete
            rc, out_hl = _run_cli(["history", "--db", str(db_path)])
            self.assertEqual(rc, 0)
            self.assertEqual(out_hl["count"], 1)
            eid = out_hl["entries"][0]["id"]
            rc, out_pin = _run_cli(["history", "--db", str(db_path), "--pin", eid])
            self.assertEqual(rc, 0)
            self.assertTrue(out_pin["pinned"])
            rc, out_get = _run_cli(["history", "--db", str(db_path), "--get", eid])
            self.assertEqual(rc, 0)
            self.assertTrue(out_get["pinned"])
            rc, out_del = _run_cli(["history", "--db", str(db_path), "--delete", eid])
            self.assertEqual(rc, 0)
            self.assertTrue(out_del["deleted"])

    def test_v2_mcp_new_tools_dispatch(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "mcp_hist.db"
            store = HistoryStore(db_path=db)
            store.save_entry("MCP Test", "humanize", "orig", "out")

            # 1. local_humanize
            r_h = handle_jsonrpc_message({
                "jsonrpc": "2.0",
                "id": 10,
                "method": "tools/call",
                "params": {
                    "name": "local_humanize",
                    "arguments": {
                        "text": "In order to optimise parameters, this comprehensive framework delves into multifaceted updates.",
                        "provider": "deterministic_offline",
                        "strength": "maximum",
                    },
                },
            })
            self.assertFalse(r_h["result"]["isError"])
            self.assertTrue(r_h["result"]["structuredContent"]["ok"])
            self.assertNotIn("delves", r_h["result"]["structuredContent"]["humanized_text"].lower())

            # 2. local_grammar_check
            r_g = handle_jsonrpc_message({
                "jsonrpc": "2.0",
                "id": 11,
                "method": "tools/call",
                "params": {
                    "name": "local_grammar_check",
                    "arguments": {"text": "We observed the the groundbreaking anomaly."},
                },
            })
            self.assertFalse(r_g["result"]["isError"])
            self.assertFalse(r_g["result"]["structuredContent"]["ok"])

            # 3. local_similarity_check
            r_s = handle_jsonrpc_message({
                "jsonrpc": "2.0",
                "id": 12,
                "method": "tools/call",
                "params": {
                    "name": "local_similarity_check",
                    "arguments": {
                        "text": "quantum circuits measure expectation values over Pauli strings",
                        "references": ["quantum circuits measure expectation values over Pauli strings"],
                        "shingle_size": 4,
                    },
                },
            })
            self.assertFalse(r_s["result"]["isError"])
            self.assertEqual(r_s["result"]["structuredContent"]["similarity_pct"], 100.0)

            # 4. local_batch_humanize
            r_b = handle_jsonrpc_message({
                "jsonrpc": "2.0",
                "id": 13,
                "method": "tools/call",
                "params": {
                    "name": "local_batch_humanize",
                    "arguments": {
                        "items": [{"id": "i1", "text": "It is worth noting that this delves into optimization."}],
                        "operation": "humanize",
                    },
                },
            })
            self.assertFalse(r_b["result"]["isError"])
            self.assertEqual(r_b["result"]["structuredContent"]["succeeded"], 1)

            # 5. local_history_list
            r_hl = handle_jsonrpc_message({
                "jsonrpc": "2.0",
                "id": 14,
                "method": "tools/call",
                "params": {
                    "name": "local_history_list",
                    "arguments": {"db_path": str(db), "query": "MCP"},
                },
            })
            self.assertFalse(r_hl["result"]["isError"])
            self.assertEqual(r_hl["result"]["structuredContent"]["count"], 1)


if __name__ == "__main__":
    unittest.main()
