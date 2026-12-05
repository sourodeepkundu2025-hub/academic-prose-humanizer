"""Comprehensive v3.0 Tests:
- 5 Declarative TOML Contracts & Bundled Wheel Copy Parity (`contracts/` <-> `src/prose_humanizer/data/contracts/`)
- Full 4-Axis Walter + Q1-Academic Preset Matrix (`resolve_preset` across 288 combos)
- Event-Driven State Machine (`EventBus` + `HumanizerHarness`) with Atomic `state.json` & Append-Only `events.jsonl`
- Fail-Closed D1-D10 + Preset Gate, Surgical Retry Recovery, Zero Self-Approval, & Pre-Write Lock Guard
- `run_controlled_loop` with Custom Mock LLM & Offline Structural Decompressor
- All 3 Executable Hooks (`pre_invocation_route.py`, `post_rewrite_gate.py`, `pre_write_lock_guard.py`) + `hooks.json`
- CLI 18th Subcommand (`harness`) & All 6 New MCP Tools (21 Total Offline Stdio MCP Tools)
"""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

_REPO_ROOT = Path(__file__).resolve().parent.parent
_SRC_DIR = str(_REPO_ROOT / "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

import prose_humanizer
from prose_humanizer.cli import build_parser, main as cli_main
from prose_humanizer.contracts_loader import (
    CONTRACT_NAMES,
    EXPECTED_EXCLUSION_IDS,
    EXPECTED_LIFECYCLE_EVENTS,
    EXPECTED_PURPOSE_KEYS,
    EXPECTED_READABILITY_KEYS,
    EXPECTED_ROUTE_IDS,
    EXPECTED_STRENGTH_KEYS,
    EXPECTED_VOICE_KEYS,
    get_bundled_contracts_dir,
    get_repo_contracts_dir,
    load_all_contracts,
    load_contract,
    resolve_preset,
    validate_contracts,
)
from prose_humanizer.harness import EventBus, HumanizerHarness
from prose_humanizer.locks_and_freeze import (
    SENTINEL_RE,
    build_clean_sentence_locks,
    parse_document,
)
from prose_humanizer.mcp_server import TOOL_DEFINITIONS, handle_jsonrpc_message, run_stdio_server


class TestV3ContractsLoader(unittest.TestCase):
    def test_all_5_contracts_load_validate_and_match_bundled_wheel_copies(self) -> None:
        val = validate_contracts()
        self.assertTrue(val["ok"], f"Contract validation failed: {val}")
        self.assertEqual(val["contracts_checked"], [f"{n}.toml" for n in CONTRACT_NAMES])
        self.assertTrue(val["bundled_parity_checked"])
        self.assertTrue(val["bundled_parity_ok"])
        self.assertEqual(val["errors"], [])

        repo_dir = get_repo_contracts_dir()
        bundled_dir = get_bundled_contracts_dir()
        for name in CONTRACT_NAMES:
            r_bytes = (repo_dir / f"{name}.toml").read_bytes()
            b_bytes = (bundled_dir / f"{name}.toml").read_bytes()
            self.assertEqual(r_bytes, b_bytes, f"Parity drift for {name}.toml")
            self.assertEqual(
                load_contract(name, contracts_dir=repo_dir),
                load_contract(name, contracts_dir=bundled_dir),
            )

        all_c = load_all_contracts()
        self.assertEqual(set(all_c.keys()), set(CONTRACT_NAMES))
        self.assertTrue(all_c["harness"]["policies"]["fail_closed"])
        self.assertTrue(all_c["harness"]["policies"]["zero_self_approval"])
        self.assertTrue(all_c["harness"]["policies"]["offline_proxy_disclaimer_required"])
        self.assertEqual(all_c["harness"]["execution"]["max_passes"], 3)
        self.assertEqual(all_c["harness"]["execution"]["candidates_per_pass"], 2)
        self.assertLessEqual(all_c["invariants"]["locks"]["locked_white_max_ai_ratio"], 0.15)
        self.assertEqual(all_c["team"]["topology"]["fast_path_max_spans"], 3)
        self.assertEqual(all_c["team"]["topology"]["parallel_swarm_min_spans"], 4)

    def test_resolve_preset_full_walter_4_axis_matrix_and_validation(self) -> None:
        required_keys = (
            "func_share_min", "func_share_max",
            "mtld_min", "mtld_max",
            "cv_min", "cv_max",
            "iqr_min", "iqr_max",
            "mean_sl_min", "mean_sl_max",
            "passive_min", "passive_max",
            "trigram_jaccard_min", "trigram_jaccard_max",
            "word_delta_min", "word_delta_max", "word_delta_hard_cap",
            "max_sentence_words", "target_mode_b_score",
            "allowed_operators", "candidates_per_pass", "max_passes",
            "temperature", "forbid_contractions", "forbid_first_person", "forbid_second_person",
            "target_bands",
        )
        seen_signatures: set[tuple] = set()
        combo_count = 0
        for r in EXPECTED_READABILITY_KEYS:
            for p in EXPECTED_PURPOSE_KEYS:
                for s in EXPECTED_STRENGTH_KEYS:
                    for v in EXPECTED_VOICE_KEYS:
                        combo_count += 1
                        rp = resolve_preset(r, p, s, v)
                        for k in required_keys:
                            self.assertIn(k, rp)
                        self.assertLessEqual(rp["func_share_min"], rp["func_share_max"])
                        self.assertLessEqual(rp["mtld_min"], rp["mtld_max"])
                        self.assertLessEqual(rp["cv_min"], rp["cv_max"])
                        self.assertLessEqual(rp["iqr_min"], rp["iqr_max"])
                        self.assertLessEqual(rp["passive_min"], rp["passive_max"])
                        self.assertLessEqual(rp["trigram_jaccard_min"], rp["trigram_jaccard_max"])
                        self.assertLessEqual(rp["word_delta_min"], rp["word_delta_max"])
                        self.assertGreater(len(rp["allowed_operators"]), 0)
                        seen_signatures.add((
                            rp["func_share_min"],
                            rp["mtld_min"],
                            rp["passive_min"],
                            rp["target_mode_b_score"],
                            rp["forbid_first_person"],
                            rp["forbid_contractions"],
                        ))

        self.assertEqual(combo_count, 288)
        self.assertGreater(len(seen_signatures), 40)

        # Spot-check distinct axis behaviors
        light_hs = resolve_preset("high_school", "general", "light", "first_person_allowed")
        max_phd = resolve_preset("phd", "journal_q1", "maximum", "third_person_strict")
        self.assertLess(light_hs["max_sentence_words"], max_phd["max_sentence_words"])
        self.assertGreater(light_hs["target_mode_b_score"], max_phd["target_mode_b_score"])
        self.assertFalse(light_hs["forbid_first_person"])
        self.assertTrue(max_phd["forbid_first_person"])
        self.assertFalse(light_hs["forbid_contractions"])
        self.assertTrue(max_phd["forbid_contractions"])
        self.assertNotIn("OP-4", light_hs["allowed_operators"])
        self.assertIn("OP-4", max_phd["allowed_operators"])

        # Invalid axis values fail cleanly
        with self.assertRaises(ValueError):
            resolve_preset(readability="invalid_level")
        with self.assertRaises(ValueError):
            resolve_preset(purpose="invalid_purpose")
        with self.assertRaises(ValueError):
            resolve_preset(strength="ultra_invalid")
        with self.assertRaises(ValueError):
            resolve_preset(voice_policy="second_person_only")

    def test_validate_contracts_catches_broken_policy(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            repo_dir = get_repo_contracts_dir()
            for name in CONTRACT_NAMES:
                (tdp / f"{name}.toml").write_bytes((repo_dir / f"{name}.toml").read_bytes())
            # Tamper [policies] in harness.toml to disable fail_closed
            h_txt = (tdp / "harness.toml").read_text(encoding="utf-8")
            self.assertIn("[policies]\nfail_closed = true", h_txt)
            (tdp / "harness.toml").write_text(
                h_txt.replace("[policies]\nfail_closed = true", "[policies]\nfail_closed = false", 1),
                encoding="utf-8",
            )
            res = validate_contracts(contracts_dir=tdp, check_bundled_parity=False)
            self.assertFalse(res["ok"])
            self.assertTrue(any("policies.fail_closed" in e for e in res["errors"]))


class TestV3EventDrivenHarness(unittest.TestCase):
    def test_full_event_driven_lifecycle_replay_and_zero_self_approval(self) -> None:
        locked_sent = (
            "QAOA at circuit depth p = 3 achieved 91.4% accuracy on ibm_kingston across 50 instances "
            "(n = 50, p = 0.012)."
        )
        flagged_para = (
            "In order to optimise clinical routing across 36 patients on TRIPOD+AI using neurobridge-alpha, "
            "this comprehensive framework delves into multifaceted optimization with live readout mitigation "
            "and is one of its key features."
        )
        full_doc = f"{locked_sent}\n\n{flagged_para}"

        observed_events: list[str] = []
        bus = EventBus(allowed_events=EXPECTED_LIFECYCLE_EVENTS)
        bus.subscribe("*", lambda ev: observed_events.append(ev["event"]))

        with tempfile.TemporaryDirectory() as td:
            sess_root = Path(td) / "sessions"
            out_file = Path(td) / "certified.txt"
            receipt_file = Path(td) / "receipt.json"
            harness = HumanizerHarness(session_dir=sess_root, event_bus=bus)

            # 1. Start session (on_intake + on_lock_and_freeze)
            st = harness.start_session(
                full_doc,
                readability="phd",
                purpose="journal_q1",
                strength="enhanced",
                voice_policy="third_person_strict",
                protected_terms=["neurobridge-alpha"],
                locked_sentences=[locked_sent],
                max_passes=3,
                target_score=95.0,
            )
            self.assertTrue(st["ok"])
            self.assertEqual(st["state"], "LOCKED_AND_FROZEN")
            self.assertEqual(st["total_spans"], 1)
            self.assertGreaterEqual(st["locked_count"], 1)
            self.assertEqual(st["execution_topology"], "fast_path")
            self.assertIsNotNone(st["first_span_directive"])
            self.assertIn("offline", st["offline_proxy_disclaimer"].lower())
            sid = st["session_id"]

            # 2. Fetch next span directive (on_before_rewrite)
            d1 = harness.next_span(sid)
            self.assertFalse(d1["done"])
            self.assertEqual(d1["span_id"], "SPAN_001")
            self.assertEqual(d1["attempt"], 1)
            self.assertEqual(d1["max_passes"], 3)
            self.assertIn("neurobridge-alpha", d1["sentinel_map"].values())
            self.assertIn("TRIPOD+AI", d1["sentinel_map"].values())
            self.assertIn("OP-4", d1["allowed_operators"])
            self.assertIn("CONTRACT PRESET TARGET BANDS", d1["system_prompt"])

            # 3. Attempt 1: submit CORRUPT rewrite (drops sentinels, alters 36->48, flips negation `with no`) -> REJECT!
            corrupt = "Clinical teams dropped everything across 48 patients with no live readout mitigation."
            sub_bad = harness.submit_candidate(sid, "SPAN_001", corrupt, actor="structural-rewriter")
            self.assertFalse(sub_bad["ok"])
            self.assertEqual(sub_bad["status"], "RETRY_REQUIRED")
            self.assertEqual(sub_bad["attempts_used"], 1)
            self.assertEqual(sub_bad["attempts_remaining"], 2)
            self.assertIn("D1", sub_bad["defect_codes_triggered"])
            self.assertGreater(len(sub_bad["rejection_reasons"]), 0)
            self.assertIn("DIAGNOSTIC RETRY FEEDBACK", sub_bad["surgical_retry_prompt"])
            self.assertEqual(sub_bad["best_safe_fallback"], flagged_para)

            # 4. Attempt 2: fetch retry directive -> verify prior_feedback carried over -> submit CLEAN rewrite -> PASS!
            d2 = harness.next_span(sid)
            self.assertEqual(d2["attempt"], 2)
            self.assertGreater(len(d2["prior_feedback"]), 0)
            clean_frozen = (
                d2["frozen_text"]
                .replace("In order to optimise", "To optimize")
                .replace(
                    "this comprehensive framework delves into multifaceted optimization",
                    "the evaluation pipeline performs multi-part optimization",
                )
                .replace(" and is one of its key features.", " across partner cohorts.")
            )
            sub_ok = harness.submit_candidate(sid, "SPAN_001", [clean_frozen], actor="structural-rewriter")
            self.assertTrue(sub_ok["ok"], f"Clean candidate rejected: {sub_ok}")
            self.assertEqual(sub_ok["status"], "VERIFIED")
            self.assertEqual(sub_ok["next_action"], "AUDIT_OR_APPLY")
            self.assertIn("TRIPOD+AI", sub_ok["selected_draft"])
            self.assertIn("neurobridge-alpha", sub_ok["selected_draft"])
            self.assertIn("36", sub_ok["selected_draft"])
            self.assertNotIn("delves", sub_ok["selected_draft"].lower())
            self.assertGreaterEqual(len(sub_ok["drafts"]), 1)
            self.assertGreater(len(sub_ok["diff_tokens"]), 0)

            # Next span now reports done
            d_done = harness.next_span(sid)
            self.assertTrue(d_done["done"])
            self.assertTrue(d_done["ready_to_apply"])

            # 5. Zero Self-Approval enforcement!
            self_aud = harness.record_audit(sid, role="structural-rewriter", verdict="PASS", notes="Looks good to me")
            self.assertFalse(self_aud["ok"])
            self.assertEqual(self_aud["error_code"], "ZERO_SELF_APPROVAL_VIOLATION")

            # require_audit=True must fail closed before independent auditor sign-off
            blocked_apply = harness.apply_and_certify(sid, out_path=out_file, require_audit=True)
            self.assertFalse(blocked_apply["ok"])
            self.assertEqual(blocked_apply["error_code"], "AUDIT_REQUIRED")
            self.assertFalse(out_file.exists())

            # Independent auditor sign-off succeeds
            aud_ok = harness.record_audit(
                sid,
                role="semantic-critic",
                verdict="PASS",
                notes="Verified all 36 patients, TRIPOD+AI, and neurobridge-alpha intact.",
                span_id="SPAN_001",
            )
            self.assertTrue(aud_ok["ok"])
            self.assertEqual(aud_ok["state"], "SEMANTIC_AND_VOICE_AUDIT")

            # 6. Inspect status
            status = harness.get_status(sid)
            self.assertTrue(status["ok"])
            self.assertEqual(status["verified_spans"], 1)
            self.assertTrue(status["ready_to_apply"])

            # 7. Apply & Certify (on_pre_write_lock_guard + on_apply_and_certify)
            applied = harness.apply_and_certify(
                sid,
                out_path=out_file,
                receipt_path=receipt_file,
                require_audit=True,
            )
            self.assertTrue(applied["ok"], f"Apply failed: {applied}")
            self.assertEqual(applied["state"], "APPLIED")
            self.assertTrue(applied["lock_verification"]["ok"])
            self.assertEqual(applied["unresolved_sentinel_count"], 0)
            self.assertIn(locked_sent, applied["humanized_text"])
            self.assertIn("neurobridge-alpha", applied["humanized_text"])
            self.assertTrue(out_file.is_file())
            self.assertTrue(receipt_file.is_file())
            self.assertEqual(out_file.read_text(encoding="utf-8"), applied["humanized_text"])
            self.assertIn("offline", applied["offline_proxy_disclaimer"].lower())

            # 8. Verify ALL 9 ordered lifecycle event names were persisted to events.jsonl AND emitted on EventBus!
            ev_path = Path(applied["events_log_path"])
            self.assertTrue(ev_path.is_file())
            logged_events = [json.loads(ln)["event"] for ln in ev_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(observed_events, logged_events)
            for req_ev in EXPECTED_LIFECYCLE_EVENTS:
                self.assertIn(req_ev, logged_events, f"Missing lifecycle event '{req_ev}' in {logged_events}")

    def test_harness_single_sentence_mode_and_file_mode_latex_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            harness = HumanizerHarness(session_dir=tdp / "sessions")

            # A. Single-sentence mode targeting index 1 while locking index 0 & 2
            s0 = "Baseline validation reached 0.912 AUROC across 120 held-out subjects."
            s1 = "In order to optimise parameters, this comprehensive framework delves into calibration updates."
            s2 = "Independent hospital splits confirmed exact coverage parity (p = 0.44)."
            res_ss = harness.start_session(
                f"{s0} {s1} {s2}",
                single_sentence_mode=True,
                sentence_index=1,
                target_score=95.0,
            )
            self.assertTrue(res_ss["ok"])
            self.assertEqual(res_ss["total_spans"], 1)
            self.assertEqual(res_ss["locked_count"], 2)
            d1 = harness.next_span(res_ss["session_id"])
            clean_s1 = (
                d1["frozen_text"]
                .replace("In order to optimise", "To optimize")
                .replace("this comprehensive framework delves into", "the evaluation model adjusts")
            )
            self.assertTrue(harness.submit_candidate(res_ss["session_id"], d1["span_id"], clean_s1)["ok"])
            cert_ss = harness.apply_and_certify(res_ss["session_id"])
            self.assertTrue(cert_ss["ok"])
            self.assertTrue(cert_ss["humanized_text"].startswith(s0 + " "))
            self.assertTrue(cert_ss["humanized_text"].endswith(" " + s2))

            # B. File-mode LaTeX (.tex) with Mode A Turnitin locks + table + equation
            tex_src = tdp / "paper.tex"
            tex_src.write_text(
                r"""\documentclass{article}
\begin{document}
\section{Methods}
QAOA at circuit depth $p = 3$ achieved $91.4\%$ accuracy on \texttt{ibm_kingston} \cite{refA}. This comprehensive methodology delves into intricate multifaceted optimization across realms to establish pivotal synergy \cite{refB}.

\begin{equation}
\label{eq:one}
\tilde{x}_k = \tanh(z_k/2) \in (-1,1)
\end{equation}
\end{document}
""",
                encoding="utf-8",
            )
            t_md = tdp / "turnitin.md"
            t_md.write_text(
                "[WHITE] QAOA at circuit depth p = 3 achieved 91.4% accuracy on ibm_kingston.\n"
                "[CYAN] This comprehensive methodology delves into intricate multifaceted optimization across realms to establish pivotal synergy.\n",
                encoding="utf-8",
            )
            st_tex = harness.start_session(tex_src, is_file=True, turnitin_path=t_md, target_score=95.0)
            self.assertTrue(st_tex["ok"])
            self.assertEqual(st_tex["planning_mode"], "mode_a_turnitin")
            self.assertEqual(st_tex["total_spans"], 1)
            dt = harness.next_span(st_tex["session_id"])
            cite_sentinel = next(iter(dt["sentinel_map"].keys()))
            cand_tex = (
                "This optimization methodology coordinates multi-criteria parameter updates across study cohorts "
                f"to strengthen joint calibration stability {cite_sentinel}."
            )
            self.assertTrue(harness.submit_candidate(st_tex["session_id"], dt["span_id"], cand_tex)["ok"])
            tex_out = tdp / "paper_out.tex"
            rec_tex = harness.apply_and_certify(st_tex["session_id"], out_path=tex_out)
            self.assertTrue(rec_tex["ok"], f"TeX harness apply failed: {rec_tex}")
            out_s = tex_out.read_text(encoding="utf-8")
            self.assertIn(r"\cite{refA}", out_s)
            self.assertIn(r"\cite{refB}", out_s)
            self.assertIn(r"\tilde{x}_k = \tanh(z_k/2)", out_s)
            self.assertFalse(SENTINEL_RE.search(out_s))

    def test_pre_write_lock_guard_blocks_sentinel_leak_and_lock_tamper(self) -> None:
        locked_s = "All 420 cohort scans passed blinded quality review prior to modeling."
        edit_s = "In order to optimise routing, this comprehensive framework delves into calibration updates."
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            harness = HumanizerHarness(session_dir=tdp / "sessions")
            st = harness.start_session(
                f"{locked_s}\n\n{edit_s}",
                locked_sentences=[locked_s],
                target_score=95.0,
            )
            sid = st["session_id"]
            d1 = harness.next_span(sid)
            clean = d1["frozen_text"].replace("In order to optimise", "To optimize").replace("delves into", "examines")
            self.assertTrue(harness.submit_candidate(sid, d1["span_id"], clean)["ok"])

            # Tamper persisted state.json to inject a leaked sentinel -> pre-write guard MUST block!
            state_path = Path(st["session_dir"]) / "state.json"
            raw_state = json.loads(state_path.read_text(encoding="utf-8"))
            raw_state["spans"][0]["selected_draft"] = "Leaked ⟦TERM_001⟧ inside output."
            state_path.write_text(json.dumps(raw_state), encoding="utf-8")

            out_blocked = tdp / "should_not_exist.txt"
            res_blk = harness.apply_and_certify(sid, out_path=out_blocked)
            self.assertFalse(res_blk["ok"])
            self.assertEqual(res_blk["error_code"], "PRE_WRITE_LOCK_GUARD_BLOCKED")
            self.assertGreater(res_blk["unresolved_sentinel_count"], 0)
            self.assertFalse(out_blocked.exists())

    def test_run_controlled_loop_custom_mock_llm_retry_and_offline_provider(self) -> None:
        locked_s = "Baseline precision reached 0.912 AUROC across 120 held-out subjects (n = 120, p = 0.008)."
        orig_para = (
            "In order to optimise clinical routing across 36 patients on TRIPOD+AI, "
            "this comprehensive framework delves into multifaceted updates with live readout mitigation "
            "and is one of its key features."
        )
        doc = f"{locked_s}\n\n{orig_para}"

        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            harness = HumanizerHarness(session_dir=tdp / "sessions")

            # 1. Custom mock LLM callback proving Pass 1 corrupt -> Pass 2 diagnostic retry recovery!
            seen_attempts: list[int] = []

            def _mock_llm(directive: dict) -> str:
                seen_attempts.append(directive["attempt"])
                if directive["attempt"] == 1:
                    return "We dropped everything across 99 patients with no live readout mitigation."
                # Verify Pass 2 received surgical retry feedback!
                self.assertGreater(len(directive["prior_feedback"]), 0)
                return (
                    directive["frozen_text"]
                    .replace("In order to optimise", "To optimize")
                    .replace(
                        "this comprehensive framework delves into multifaceted updates",
                        "the clinical pipeline coordinates multi-part updates",
                    )
                    .replace(" and is one of its key features.", " across validation cohorts.")
                )

            res_mock = harness.run_controlled_loop(
                doc,
                llm_callback=_mock_llm,
                locked_sentences=[locked_s],
                readability="phd",
                purpose="journal_q1",
                strength="enhanced",
                max_passes=3,
                target_score=95.0,
            )
            self.assertTrue(res_mock["ok"], f"Controlled loop mock failed: {res_mock}")
            self.assertEqual(seen_attempts, [1, 2])
            self.assertEqual(res_mock["loop_iterations"], 2)
            self.assertIn("on_retry_requested", res_mock["event_sequence"])
            self.assertIn("on_candidate_verified", res_mock["event_sequence"])
            self.assertIn(locked_s, res_mock["humanized_text"])
            self.assertIn("TRIPOD+AI", res_mock["humanized_text"])
            self.assertIn("36", res_mock["humanized_text"])
            self.assertNotIn("with no", res_mock["humanized_text"])

            # 2. Built-in deterministic_offline provider via run_controlled_loop
            res_off = harness.run_controlled_loop(
                doc,
                provider="deterministic_offline",
                locked_sentences=[locked_s],
                readability="university",
                purpose="academic",
                strength="enhanced",
            )
            self.assertTrue(res_off["ok"], f"Controlled loop offline failed: {res_off}")
            self.assertIn(locked_s, res_off["humanized_text"])
            self.assertNotIn("delves", res_off["humanized_text"].lower())
            self.assertNotIn("optimise", res_off["humanized_text"].lower())
            self.assertEqual(res_off["unresolved_sentinel_count"], 0)
            self.assertTrue(res_off["lock_verification"]["ok"])


class TestV3ExecutableHooks(unittest.TestCase):
    def _run_hook(self, script_name: str, args: list[str], stdin_data: str | None = None) -> subprocess.CompletedProcess:
        script_path = _REPO_ROOT / "hooks" / script_name
        return subprocess.run(
            [sys.executable, "-B", str(script_path), *args],
            input=stdin_data,
            text=True,
            capture_output=True,
            cwd=str(_REPO_ROOT),
            check=False,
        )

    def test_hooks_json_manifest_valid_and_portable(self) -> None:
        manifest_path = _REPO_ROOT / "hooks" / "hooks.json"
        raw = manifest_path.read_text(encoding="utf-8")
        self.assertNotRegex(raw, r"(?:[A-Za-z]:\\Users\\|/Users/[^/\s]+/|/home/[^/\s]+/)")
        data = json.loads(raw)
        self.assertIn("hooks", data)
        self.assertIn("prose_humanizer_events", data)
        for ev_key in ("UserPromptSubmit", "PreToolUse", "PostToolUse"):
            self.assertIn(ev_key, data["hooks"])

    def test_pre_invocation_route_positive_routes_exclusions_and_stdin(self) -> None:
        positive_cases = [
            ("Please remediate my Turnitin AI writing PDF with Cyan and Purple highlights", "turnitin-mode-a-remediation"),
            ("De-spin this QuillBot output so it stops triggering purple paraphrase detection", "purple-spin-despin"),
            ("Run the editorial swarm to humanize my entire manuscript across all sections", "full-paper-editorial-swarm"),
            ("Launch the local Web Studio on 127.0.0.1:8765", "local-web-studio"),
            ("Run a Mode B AI audit and show the most AI sentences", "zero-report-ai-audit"),
            ("Run an academic grammar check and k-shingle similarity check", "grammar-and-originality-check"),
            ("Humanize this paragraph to sound more human", "single-sentence-humanize"),
        ]
        matched_ids: set[str] = set()
        for prompt, expected_route in positive_cases:
            cp = self._run_hook("pre_invocation_route.py", ["--prompt", prompt])
            self.assertEqual(cp.returncode, 0, cp.stderr)
            self.assertIn("<HUMANIZER_ROUTE>", cp.stdout)
            inner = cp.stdout.split("<HUMANIZER_ROUTE>", 1)[1].split("</HUMANIZER_ROUTE>", 1)[0].strip()
            payload = json.loads(inner)
            self.assertEqual(payload["route_id"], expected_route, f"Wrong route for '{prompt}': {payload}")
            matched_ids.add(payload["route_id"])
        self.assertEqual(matched_ids, set(EXPECTED_ROUTE_IDS))

        # Stdin JSON input (Claude Code / Antigravity UserPromptSubmit format)
        cp_stdin = self._run_hook(
            "pre_invocation_route.py",
            [],
            stdin_data=json.dumps({"prompt": "Humanize this Turnitin Cyan and Purple report"}),
        )
        self.assertEqual(cp_stdin.returncode, 0)
        self.assertIn("turnitin-mode-a-remediation", cp_stdin.stdout)

        # ALL 5 exclusions MUST stay silent (empty stdout) on default mode and report excluded=True under --json!
        exclusion_cases = [
            ("Write me a new full research paper from scratch on quantum sensing", "paper-drafting-from-scratch"),
            ("Fix the Gate 5 pdflatex build error and bibtex warnings", "gate5-latex-build"),
            ("Humanize my CV and cover letter for a job application", "cv-resume-cover-letter"),
            ("Apply UI anti-slop polish to my React dashboard component", "ui-anti-slop-frontend"),
            ("Write marketing copy and a sales email for our launch", "marketing-copywriting"),
        ]
        seen_excls: set[str] = set()
        for prompt, expected_excl in exclusion_cases:
            cp_silent = self._run_hook("pre_invocation_route.py", ["--prompt", prompt])
            self.assertEqual(cp_silent.returncode, 0)
            self.assertEqual(cp_silent.stdout.strip(), "", f"Expected silent exclusion for '{prompt}', got: {cp_silent.stdout}")
            cp_json = self._run_hook("pre_invocation_route.py", ["--prompt", prompt, "--json"])
            self.assertEqual(cp_json.returncode, 0)
            res = json.loads(cp_json.stdout)
            self.assertFalse(res["routed"])
            self.assertTrue(res["excluded"])
            self.assertEqual(res["exclusion_id"], expected_excl)
            seen_excls.add(res["exclusion_id"])
        self.assertEqual(seen_excls, set(EXPECTED_EXCLUSION_IDS))

    def test_post_rewrite_gate_pass_and_fail_closed_block(self) -> None:
        orig = "Phase 1 checks DICOM-SR and HL7 FHIR latency across 36 patients with live readout mitigation."
        good = "During Phase 1, the gateway verifies DICOM-SR and HL7 FHIR latency for 36 patients with live readout mitigation."
        bad = "Phase 1 Checks Dicom-Sr and Hl7-Fhir latency across 48 patients with no live readout mitigation."

        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            f_orig = tdp / "orig.txt"
            f_good = tdp / "good.txt"
            f_bad = tdp / "bad.txt"
            f_orig.write_text(orig, encoding="utf-8")
            f_good.write_text(good, encoding="utf-8")
            f_bad.write_text(bad, encoding="utf-8")

            # Clean candidate -> exit 0 PASS
            cp_ok = self._run_hook(
                "post_rewrite_gate.py",
                ["--original", str(f_orig), "--candidate", str(f_good), "--preset", "phd:journal_q1:enhanced"],
            )
            self.assertEqual(cp_ok.returncode, 0, cp_ok.stdout + cp_ok.stderr)
            res_ok = json.loads(cp_ok.stdout)
            self.assertTrue(res_ok["ok"])
            self.assertEqual(res_ok["status"], "PASS")
            self.assertEqual(res_ok["resolved_preset"]["readability"], "phd")

            # Corrupt candidate -> exit 2 REJECT with repair directives
            cp_bad = self._run_hook(
                "post_rewrite_gate.py",
                ["--original", str(f_orig), "--candidate", str(f_bad), "--preset", "phd:journal_q1:enhanced"],
            )
            self.assertEqual(cp_bad.returncode, 2, cp_bad.stdout + cp_bad.stderr)
            res_bad = json.loads(cp_bad.stdout)
            self.assertFalse(res_bad["ok"])
            self.assertEqual(res_bad["status"], "REJECT")
            self.assertGreater(len(res_bad["repair_directives"]), 0)
            self.assertIn("D3", res_bad["defect_codes_triggered"])
            self.assertIn("D4", res_bad["defect_codes_triggered"])
            self.assertIn("D5", res_bad["defect_codes_triggered"])

            # Custom --freeze-terms violation -> exit 2 REJECT
            cp_frz = self._run_hook(
                "post_rewrite_gate.py",
                [
                    "--original", "The module checks calibration drift across 36 patients.",
                    "--candidate", "The module checks drift in calibration across 36 patients.",
                    "--freeze-terms", "calibration drift",
                ],
            )
            self.assertEqual(cp_frz.returncode, 2)
            self.assertIn("D3", json.loads(cp_frz.stdout)["defect_codes_triggered"])

    def test_pre_write_lock_guard_safe_1byte_tamper_and_sentinel_leak(self) -> None:
        clean_doc = (
            "QAOA at circuit depth p = 3 achieved 91.4% accuracy on ibm_kingston across 50 instances.\n\n"
            "The calibration gateway evaluates parameter stability across validation cohorts.\n"
        )
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            src = tdp / "proposed_safe.txt"
            src.write_text(clean_doc, encoding="utf-8")
            parsed = parse_document(src)
            # Lock the first sentence as LOCKED_WHITE
            parsed["sentences"][0]["lock_status"] = "LOCKED_WHITE"
            locks = build_clean_sentence_locks(parsed["sentences"])
            locks_file = tdp / "locks.json"
            locks_file.write_text(json.dumps({"locks": locks}), encoding="utf-8")

            # 1. Untouched locked sentence -> exit 0 SAFE
            cp_safe = self._run_hook(
                "pre_write_lock_guard.py",
                ["--proposed", str(src), "--locks", str(locks_file)],
            )
            self.assertEqual(cp_safe.returncode, 0, cp_safe.stdout + cp_safe.stderr)
            res_safe = json.loads(cp_safe.stdout)
            self.assertTrue(res_safe["ok"])
            self.assertEqual(res_safe["status"], "SAFE")
            self.assertEqual(res_safe["unresolved_sentinel_count"], 0)
            self.assertTrue(res_safe["lock_verification"]["ok"])

            # 2. 1-byte tamper of LOCKED_WHITE sentence (`91.4%` -> `91.5%`) -> exit 2 BLOCKED!
            tampered = tdp / "proposed_tampered.txt"
            tampered.write_text(clean_doc.replace("91.4%", "91.5%"), encoding="utf-8")
            cp_tamper = self._run_hook(
                "pre_write_lock_guard.py",
                ["--proposed", str(tampered), "--locks", str(locks_file)],
            )
            self.assertEqual(cp_tamper.returncode, 2, cp_tamper.stdout + cp_tamper.stderr)
            res_tamper = json.loads(cp_tamper.stdout)
            self.assertFalse(res_tamper["ok"])
            self.assertEqual(res_tamper["status"], "BLOCKED")
            self.assertFalse(res_tamper["lock_verification"]["ok"])
            self.assertEqual(res_tamper["lock_verification"]["altered_or_missing_count"], 1)

            # 3. Leaked sentinel in editable paragraph -> exit 2 BLOCKED!
            leaked = tdp / "proposed_leaked.txt"
            leaked.write_text(
                clean_doc.replace("calibration gateway", "⟦TERM_001⟧ gateway"),
                encoding="utf-8",
            )
            cp_leak = self._run_hook(
                "pre_write_lock_guard.py",
                ["--proposed", str(leaked), "--locks", str(locks_file)],
            )
            self.assertEqual(cp_leak.returncode, 2, cp_leak.stdout + cp_leak.stderr)
            res_leak = json.loads(cp_leak.stdout)
            self.assertFalse(res_leak["ok"])
            self.assertEqual(res_leak["status"], "BLOCKED")
            self.assertGreater(res_leak["unresolved_sentinel_count"], 0)


class TestV3CLIHarnessAnd21ToolMCP(unittest.TestCase):
    def test_cli_18_subcommands_and_harness_workflow_end_to_end(self) -> None:
        # Verify exactly 18 top-level CLI subcommands!
        parser = build_parser()
        sub_actions = [a for a in parser._actions if hasattr(a, "choices") and isinstance(a.choices, dict)]
        self.assertEqual(len(sub_actions[0].choices), 18)
        self.assertIn("harness", sub_actions[0].choices)

        def _run_cli(argv: list[str]) -> tuple[int, dict]:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cli_main(argv)
            return rc, json.loads(buf.getvalue())

        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            sdir = tdp / "cli_sessions"
            out_txt = tdp / "applied.txt"
            rec_json = tdp / "receipt.json"

            # 1. validate-contracts
            rc, vc = _run_cli(["harness", "validate-contracts"])
            self.assertEqual(rc, 0)
            self.assertTrue(vc["ok"])

            # 2. start
            rc, st = _run_cli([
                "harness", "start",
                "--text", "In order to optimise routing across 36 patients on TRIPOD+AI, this comprehensive framework delves into calibration updates.",
                "--readability", "phd",
                "--purpose", "journal_q1",
                "--strength", "enhanced",
                "--target-score", "95",
                "--session-dir", str(sdir),
            ])
            self.assertEqual(rc, 0)
            self.assertTrue(st["ok"])
            sid = st["session_id"]

            # 3. next
            rc, nx = _run_cli(["harness", "next", sid, "--session-dir", str(sdir)])
            self.assertEqual(rc, 0)
            self.assertFalse(nx["done"])
            span_id = nx["span_id"]

            # 4. submit corrupt -> exit 1 RETRY_REQUIRED
            rc, sub_bad = _run_cli([
                "harness", "submit", sid,
                "--span-id", span_id,
                "--candidate", "Dropped all tokens across 99 patients with no calibration.",
                "--session-dir", str(sdir),
            ])
            self.assertEqual(rc, 1)
            self.assertEqual(sub_bad["status"], "RETRY_REQUIRED")

            # 5. submit clean -> exit 0 VERIFIED
            clean_c = (
                nx["frozen_text"]
                .replace("In order to optimise", "To optimize")
                .replace("this comprehensive framework delves into", "the clinical pipeline adjusts")
            )
            rc, sub_ok = _run_cli([
                "harness", "submit", sid,
                "--span-id", span_id,
                "--candidate", clean_c,
                "--session-dir", str(sdir),
            ])
            self.assertEqual(rc, 0)
            self.assertEqual(sub_ok["status"], "VERIFIED")

            # 6. audit self-approval rejected (exit 2), blind-auditor accepted (exit 0)
            rc, aud_bad = _run_cli([
                "harness", "audit", sid,
                "--role", "structural-rewriter",
                "--verdict", "PASS",
                "--session-dir", str(sdir),
            ])
            self.assertEqual(rc, 2)
            self.assertEqual(aud_bad["error_code"], "ZERO_SELF_APPROVAL_VIOLATION")

            rc, aud_ok = _run_cli([
                "harness", "audit", sid,
                "--role", "blind-auditor",
                "--verdict", "PASS",
                "--notes", "All invariants and locks verified.",
                "--session-dir", str(sdir),
            ])
            self.assertEqual(rc, 0)
            self.assertTrue(aud_ok["ok"])

            # 7. status
            rc, stat = _run_cli(["harness", "status", sid, "--session-dir", str(sdir)])
            self.assertEqual(rc, 0)
            self.assertEqual(stat["verified_spans"], 1)

            # 8. apply
            rc, app = _run_cli([
                "harness", "apply", sid,
                "--out-file", str(out_txt),
                "--receipt", str(rec_json),
                "--require-audit",
                "--session-dir", str(sdir),
            ])
            self.assertEqual(rc, 0)
            self.assertTrue(app["ok"])
            self.assertTrue(out_txt.is_file() and rec_json.is_file())
            self.assertIn("TRIPOD+AI", out_txt.read_text(encoding="utf-8"))

    def test_mcp_all_6_new_harness_tools_and_21_tool_stdio_loop(self) -> None:
        self.assertEqual(len(TOOL_DEFINITIONS), 21)

        with tempfile.TemporaryDirectory() as td:
            sdir = str(Path(td) / "mcp_sessions")
            out_path = str(Path(td) / "mcp_out.txt")

            # 1. harness_validate_contracts
            r_vc = handle_jsonrpc_message({
                "jsonrpc": "2.0",
                "id": 101,
                "method": "tools/call",
                "params": {"name": "harness_validate_contracts", "arguments": {}},
            })
            self.assertFalse(r_vc["result"]["isError"])
            self.assertTrue(r_vc["result"]["structuredContent"]["ok"])

            # 2. harness_start_session
            r_st = handle_jsonrpc_message({
                "jsonrpc": "2.0",
                "id": 102,
                "method": "tools/call",
                "params": {
                    "name": "harness_start_session",
                    "arguments": {
                        "text": "Baseline cohort reached 0.91 AUROC.\n\nIn order to optimise parameters, this comprehensive system delves into updates on TRIPOD+AI.",
                        "locked_sentences": ["Baseline cohort reached 0.91 AUROC."],
                        "readability": "phd",
                        "purpose": "journal_q1",
                        "strength": "enhanced",
                        "target_score": 95.0,
                        "session_dir": sdir,
                    },
                },
            })
            self.assertFalse(r_st["result"]["isError"])
            st_data = r_st["result"]["structuredContent"]
            self.assertTrue(st_data["ok"])
            sid = st_data["session_id"]

            # 3. harness_next_span
            r_nx = handle_jsonrpc_message({
                "jsonrpc": "2.0",
                "id": 103,
                "method": "tools/call",
                "params": {"name": "harness_next_span", "arguments": {"session_id": sid, "session_dir": sdir}},
            })
            self.assertFalse(r_nx["result"]["isError"])
            nx_data = r_nx["result"]["structuredContent"]
            self.assertFalse(nx_data["done"])
            clean_cand = (
                nx_data["frozen_text"]
                .replace("In order to optimise", "To optimize")
                .replace("this comprehensive system delves into", "the pipeline coordinates")
            )

            # 4, 5, 6 via live stdio JSON-RPC loop: submit -> audit -> apply_and_certify!
            reqs = [
                {
                    "jsonrpc": "2.0",
                    "id": 104,
                    "method": "tools/call",
                    "params": {
                        "name": "harness_submit_candidate",
                        "arguments": {
                            "session_id": sid,
                            "span_id": nx_data["span_id"],
                            "candidate": clean_cand,
                            "session_dir": sdir,
                        },
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 105,
                    "method": "tools/call",
                    "params": {
                        "name": "harness_record_audit",
                        "arguments": {
                            "session_id": sid,
                            "role": "voice-editor",
                            "verdict": "PASS",
                            "notes": "Clean register and seam continuity.",
                            "session_dir": sdir,
                        },
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 106,
                    "method": "tools/call",
                    "params": {
                        "name": "harness_apply_and_certify",
                        "arguments": {
                            "session_id": sid,
                            "out_path": out_path,
                            "require_audit": True,
                            "session_dir": sdir,
                        },
                    },
                },
            ]
            in_buf = io.BytesIO(("\n".join(json.dumps(r) for r in reqs) + "\n").encode("utf-8"))
            out_buf = io.BytesIO()
            run_stdio_server(in_stream=in_buf, out_stream=out_buf)
            resps = [json.loads(ln) for ln in out_buf.getvalue().decode("utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(resps), 3)
            self.assertTrue(resps[0]["result"]["structuredContent"]["ok"])
            self.assertEqual(resps[0]["result"]["structuredContent"]["status"], "VERIFIED")
            self.assertTrue(resps[1]["result"]["structuredContent"]["ok"])
            self.assertTrue(resps[2]["result"]["structuredContent"]["ok"])
            self.assertEqual(resps[2]["result"]["structuredContent"]["state"], "APPLIED")
            self.assertIn("Baseline cohort reached 0.91 AUROC.", resps[2]["result"]["structuredContent"]["humanized_text"])
            self.assertIn("TRIPOD+AI", resps[2]["result"]["structuredContent"]["humanized_text"])
            self.assertTrue(Path(out_path).is_file())

    def test_v3_sdk_exports_and_zero_personal_path_hygiene(self) -> None:
        self.assertEqual(prose_humanizer.__version__, "3.0.0")
        for sym in (
            "load_contract",
            "load_all_contracts",
            "resolve_preset",
            "validate_contracts",
            "EventBus",
            "HumanizerHarness",
        ):
            self.assertTrue(hasattr(prose_humanizer, sym), f"Missing v3 SDK export: {sym}")

        # Verify ZERO personal path leakage across all v3 contracts, hooks, and engine modules
        files_to_scan = [
            *(_REPO_ROOT / "contracts").glob("*.toml"),
            *(_REPO_ROOT / "src" / "prose_humanizer" / "data" / "contracts").glob("*.toml"),
            *(_REPO_ROOT / "hooks").glob("*"),
            _REPO_ROOT / "src" / "prose_humanizer" / "contracts_loader.py",
            _REPO_ROOT / "src" / "prose_humanizer" / "harness.py",
        ]
        for fp in files_to_scan:
            if fp.is_file():
                content = fp.read_text(encoding="utf-8")
                self.assertNotRegex(
                    content,
                    r"(?:[A-Za-z]:\\Users\\|/Users/[^/\s]+/|/home/[^/\s]+/)",
                    f"Hardcoded user-home path leak found in {fp}",
                )


if __name__ == "__main__":
    unittest.main()
