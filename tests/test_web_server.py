"""End-to-End REST API, Static Asset, Security, and Studio Integration Tests for `web_server.py`."""

from __future__ import annotations

import base64
import http.client
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from typing import Any

_SRC_DIR = str(Path(__file__).resolve().parent.parent / "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from prose_humanizer.web_server import MAX_BODY_BYTES, create_server


class TestWebServerStudio(unittest.TestCase):
    """Live HTTP integration tests against `StudioHTTPServer` bound to `127.0.0.1:0`."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp_dir = tempfile.TemporaryDirectory(prefix="prose_web_test_")
        cls.db_path = Path(cls._tmp_dir.name) / "test_history.db"
        cls.server = create_server(host="127.0.0.1", port=0, db_path=cls.db_path, quiet=True)
        cls.host, cls.port = cls.server.server_address[:2]
        cls._thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls._thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls._thread.join(timeout=3.0)
        cls._tmp_dir.cleanup()

    def _raw_request(
        self,
        method: str,
        path: str,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection(self.host, self.port, timeout=15)
        try:
            req_headers = dict(headers or {})
            if body is not None and "Content-Length" not in req_headers:
                req_headers["Content-Length"] = str(len(body))
            conn.request(method, path, body=body, headers=req_headers)
            resp = conn.getresponse()
            raw = resp.read()
            resp_headers = {k.lower(): v for k, v in resp.getheaders()}
            return resp.status, resp_headers, raw
        finally:
            conn.close()

    def _json_request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
    ) -> tuple[int, dict[str, Any]]:
        body: bytes | None = None
        headers: dict[str, str] = {}
        if payload is not None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"
        status, _, raw = self._raw_request(method, path, body=body, headers=headers)
        return status, json.loads(raw.decode("utf-8"))

    # ------------------------------------------------------------------
    # Static Asset Serving & Path Traversal Security
    # ------------------------------------------------------------------
    def test_static_root_and_assets_served_cleanly(self) -> None:
        status, hdrs, raw = self._raw_request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", hdrs.get("content-type", ""))
        self.assertEqual(hdrs.get("x-content-type-options"), "nosniff")
        html = raw.decode("utf-8")
        self.assertIn("Prose Studio", html)
        self.assertIn("/static/styles.css", html)
        self.assertIn("/static/app.js", html)
        # Zero external CDNs
        self.assertNotIn("https://cdn", html)
        self.assertNotIn("fonts.googleapis.com", html)
        # All 7 views present
        for view_id in (
            "view-humanizer",
            "view-detector",
            "view-turnitin",
            "view-grammar",
            "view-similarity",
            "view-batch",
            "view-history",
        ):
            self.assertIn(view_id, html)

        st_css, h_css, raw_css = self._raw_request("GET", "/static/styles.css")
        self.assertEqual(st_css, 200)
        self.assertIn("text/css", h_css.get("content-type", ""))
        self.assertIn(".diff-insert", raw_css.decode("utf-8"))

        st_js, h_js, raw_js = self._raw_request("GET", "/static/app.js")
        self.assertEqual(st_js, 200)
        self.assertIn("javascript", h_js.get("content-type", ""))
        self.assertIn("/api/humanize", raw_js.decode("utf-8"))

        st_404, _, raw_404 = self._raw_request("GET", "/static/does_not_exist.js")
        self.assertEqual(st_404, 404)
        self.assertFalse(json.loads(raw_404.decode("utf-8"))["ok"])

    def test_static_path_traversal_rejected(self) -> None:
        traversal_paths = [
            "/static/../web_server.py",
            "/static/%2e%2e/web_server.py",
            "/static/%252e%252e/web_server.py",
            "/static/..\\__init__.py",
            "/static/sub/../../__init__.py",
        ]
        for bad_path in traversal_paths:
            status, _, raw = self._raw_request("GET", bad_path)
            self.assertIn(status, (403, 404), f"Expected 403/404 for {bad_path}, got {status}")
            data = json.loads(raw.decode("utf-8"))
            self.assertFalse(data.get("ok"))
            self.assertNotIn("StudioHTTPServer", raw.decode("utf-8", errors="ignore"))

    def test_body_size_cap_and_malformed_json(self) -> None:
        # Simulate oversized Content-Length exceeding 25 MB cap without transmitting 25 MB
        status, _, raw = self._raw_request(
            "POST",
            "/api/detect",
            body=b"",
            headers={
                "Content-Type": "application/json",
                "Content-Length": str(MAX_BODY_BYTES + 1024),
            },
        )
        self.assertEqual(status, 413)
        data = json.loads(raw.decode("utf-8"))
        self.assertFalse(data["ok"])
        self.assertIn("25 MB", data["error"])

        # Malformed JSON returns 400 clean JSON envelope
        st_bad, _, raw_bad = self._raw_request(
            "POST",
            "/api/detect",
            body=b"{not-valid-json",
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(st_bad, 400)
        self.assertFalse(json.loads(raw_bad.decode("utf-8"))["ok"])

    # ------------------------------------------------------------------
    # Health & Providers
    # ------------------------------------------------------------------
    def test_health_and_providers(self) -> None:
        st_h, health = self._json_request("GET", "/api/health")
        self.assertEqual(st_h, 200)
        self.assertTrue(health["ok"])
        self.assertEqual(health["host"], "127.0.0.1")
        self.assertTrue(health["version"])
        self.assertIsInstance(health["providers"], list)
        self.assertGreaterEqual(len(health["providers"]), 6)

        st_p, prov_res = self._json_request("GET", "/api/providers")
        self.assertEqual(st_p, 200)
        self.assertTrue(prov_res["ok"])
        ids = {p["id"] for p in prov_res["providers"]}
        for expected in (
            "deterministic_offline",
            "ollama",
            "openai_compat",
            "gemini",
            "openai",
            "anthropic",
        ):
            self.assertIn(expected, ids)
        for p in prov_res["providers"]:
            for k in ("id", "label", "kind", "configured", "env_var", "default_model", "notes"):
                self.assertIn(k, p)

    # ------------------------------------------------------------------
    # Detect Endpoint
    # ------------------------------------------------------------------
    def test_detect_endpoint_and_history_autosave(self) -> None:
        sample = (
            "In order to optimize multi-center clinical triage, it is worth noting that our "
            "study delves into a multifaceted, comprehensive pipeline that plays a pivotal role "
            "in forecasting outcomes while utilising both T1Gd and FLAIR biomarkers.\n\n"
            "Observed Brier scores averaged 0.142 across 120 validation episodes in Table 2."
        )
        st, res = self._json_request(
            "POST",
            "/api/detect",
            {"text": sample, "mode": "zero_ml", "threshold": 0.42, "save_history": True, "title": "DetectUnitTest"},
        )
        self.assertEqual(st, 200)
        self.assertTrue(res["ok"])
        self.assertIn("score_0_100", res)
        self.assertIn("verdict", res)
        self.assertIn("tier1_13f", res)
        self.assertIn("offline_proxy_disclaimer", res)
        self.assertEqual(len(res["paragraph_scores"]), 2)
        self.assertIn("delves", res["paragraph_scores"][0]["text"])
        self.assertIsInstance(res["paragraph_scores"][0]["sentences"], list)
        self.assertTrue(res.get("history_entry_id"))

    # ------------------------------------------------------------------
    # Humanize Endpoint (Locks + Blue Diff + Preservation + No Key Leak)
    # ------------------------------------------------------------------
    def test_humanize_endpoint_with_locks_diff_and_no_key_leak(self) -> None:
        locked_sentence = (
            "The framework achieves an AUROC of 0.8745 (p < 0.001) across N = 1,576 patients "
            "under TRIPOD+AI and CLAIM 2024 standards \\cite{smith2024}."
        )
        flagged_para = (
            "In order to optimize multi-center glioblastoma prognosis, it is worth noting that "
            "this study delves into a comprehensive, multifaceted radiomics pipeline that plays "
            "a pivotal role in triage while utilising T1Gd features, underscoring seamless utility."
        )
        draft = f"{flagged_para}\n\n{locked_sentence}"
        fake_secret = "sk-test-secret-never-echo-99887766"

        st, res = self._json_request(
            "POST",
            "/api/humanize",
            {
                "text": draft,
                "provider": "deterministic_offline",
                "api_key": fake_secret,
                "readability": "university",
                "purpose": "academic",
                "strength": "enhanced",
                "voice_policy": "third_person_strict",
                "locked_sentences": [locked_sentence],
                "max_passes": 2,
                "candidates_per_pass": 2,
                "save_history": True,
                "title": "HumanizeLockTest",
            },
        )
        self.assertEqual(st, 200)
        self.assertTrue(res["ok"])
        self.assertNotIn(fake_secret, json.dumps(res))
        self.assertIn(locked_sentence, res["humanized_text"])
        self.assertIsInstance(res["diff_tokens"], list)
        self.assertGreater(len(res["diff_tokens"]), 0)
        self.assertTrue(all(t["op"] in ("equal", "insert", "delete") for t in res["diff_tokens"]))

        pres = res["preservation_report"]
        self.assertTrue(pres["locked_sentences_ok"])
        self.assertGreaterEqual(pres["locked_sentences_verified"], 1)
        self.assertEqual(pres["unresolved_sentinel_count"], 0)
        self.assertIn("before_detect", res)
        self.assertIn("after_detect", res)
        self.assertIn("risk_delta", res)
        self.assertIn("offline_proxy_disclaimer", res)

        # Verify saved history record ALSO contains zero leaked secret
        entry_id = res.get("history_entry_id")
        self.assertTrue(entry_id)
        st_g, entry_res = self._json_request("GET", f"/api/history/{entry_id}")
        self.assertEqual(st_g, 200)
        self.assertNotIn(fake_secret, json.dumps(entry_res))

    # ------------------------------------------------------------------
    # Turnitin Ingest Endpoint (Base64 JSON + Source Alignment + Mode A Humanize)
    # ------------------------------------------------------------------
    def test_turnitin_ingest_base64_json_and_mode_a_humanize(self) -> None:
        s_cyan = (
            "In order to delve into clinical radiomics, this study leverages a comprehensive "
            "framework that plays a pivotal role in prognosis."
        )
        s_white = (
            "Calibration was validated across 1,576 patients under TRIPOD+AI with AUROC 0.8745."
        )
        s_purple = (
            "Furthermore, the proposed model utilises an innovative workflow in order to streamline "
            "patient stratification while optimising accuracy."
        )
        tii_payload = {
            "sentences": [
                {"sentence_id": "T0001", "plain_text": s_cyan, "cyan_pct": 95.0, "purple_pct": 0.0, "label": "CYAN"},
                {"sentence_id": "T0002", "plain_text": s_white, "cyan_pct": 0.0, "purple_pct": 0.0, "label": "WHITE"},
                {"sentence_id": "T0003", "plain_text": s_purple, "cyan_pct": 0.0, "purple_pct": 90.0, "label": "PURPLE"},
            ]
        }
        b64_data = base64.b64encode(json.dumps(tii_payload).encode("utf-8")).decode("ascii")
        source_text = f"{s_cyan} {s_white}\n\n{s_purple}"

        st, ingested = self._json_request(
            "POST",
            "/api/turnitin/ingest",
            {
                "filename": "sample_report.json",
                "content_base64": b64_data,
                "source_text": source_text,
            },
        )
        self.assertEqual(st, 200)
        self.assertTrue(ingested["ok"])
        self.assertEqual(ingested["status"], "OK")
        self.assertEqual(ingested["report_path"], "sample_report.json")
        self.assertIn("source_alignment", ingested)

        ss = ingested["studio_summary"]
        self.assertEqual(ss["cyan_count"], 1)
        self.assertEqual(ss["purple_count"], 1)
        self.assertEqual(ss["white_locked_count"], 1)
        self.assertIn(s_white, ss["locked_texts"])
        self.assertGreaterEqual(len(ingested["locks"]), 1)

        # Feed the ingested Turnitin map directly into /api/humanize
        st_h, hum = self._json_request(
            "POST",
            "/api/humanize",
            {
                "text": source_text,
                "provider": "deterministic_offline",
                "turnitin_map": ingested,
                "locked_sentences": ss["locked_texts"],
            },
        )
        self.assertEqual(st_h, 200)
        self.assertTrue(hum["ok"])
        self.assertIn(s_white, hum["humanized_text"])
        self.assertTrue(hum["preservation_report"]["locked_sentences_ok"])

        # Bad base64 cleanly returns 400
        st_bad, err_bad = self._json_request(
            "POST",
            "/api/turnitin/ingest",
            {"filename": "bad.json", "content_base64": "%%%NOT_BASE64%%%"},
        )
        self.assertEqual(st_bad, 400)
        self.assertFalse(err_bad["ok"])

    # ------------------------------------------------------------------
    # Grammar & Similarity Endpoints
    # ------------------------------------------------------------------
    def test_grammar_endpoint(self) -> None:
        bad_prose = (
            "You should delve into the the revolutionary Multi-Center Clinical Pipeline "
            "that helps optimise and optimize outcomes with unclosed $x_1 + x_2 math."
        )
        st, res = self._json_request(
            "POST",
            "/api/grammar",
            {"text": bad_prose, "voice_policy": "third_person_strict", "spelling_preference": "auto"},
        )
        self.assertEqual(st, 200)
        self.assertGreater(res["issue_count"], 0)
        self.assertIn("counts_by_severity", res)
        self.assertIn("score_0_100", res)
        self.assertIn("metrics", res)
        first = res["issues"][0]
        for k in ("id", "category", "severity", "message", "span_text", "start", "end", "suggestion"):
            self.assertIn(k, first)

    def test_similarity_endpoint(self) -> None:
        draft = (
            "Conformal prediction provides distribution-free coverage guarantees for clinical "
            "risk stratification across heterogeneous multi-center oncology cohorts."
        )
        refs = [
            {
                "id": "ref_a",
                "title": "Ref A",
                "text": "Conformal prediction provides distribution-free coverage guarantees for clinical risk stratification in hospitals.",
            },
            {
                "id": "ref_b",
                "title": "Ref B",
                "text": "Completely unrelated quantum superconducting gate fidelity benchmarks on heavy-hex lattices.",
            },
        ]
        st, res = self._json_request(
            "POST",
            "/api/similarity",
            {"text": draft, "references": refs, "shingle_size": 5},
        )
        self.assertEqual(st, 200)
        self.assertTrue(res["ok"])
        self.assertLess(res["originality_score_0_100"], 100.0)
        self.assertGreater(res["similarity_pct"], 0.0)
        self.assertGreaterEqual(len(res["matched_spans"]), 1)
        self.assertEqual(len(res["reference_scores"]), 2)

    # ------------------------------------------------------------------
    # Batch Endpoint (Normal + Isolated Partial Error)
    # ------------------------------------------------------------------
    def test_batch_endpoint_and_partial_isolation(self) -> None:
        items = [
            {"id": "p1", "text": "In order to delve into calibration, this method leverages a pivotal model."},
            {"id": "p2", "text": "Brier scores remained 0.142 across five-fold validation runs."},
        ]
        st, res = self._json_request(
            "POST",
            "/api/batch",
            {"items": items, "operation": "humanize", "defaults": {"provider": "deterministic_offline"}, "max_workers": 2},
        )
        self.assertEqual(st, 200)
        self.assertTrue(res["ok"])
        self.assertEqual(res["total"], 2)
        self.assertEqual(res["succeeded"], 2)
        self.assertEqual(res["failed"], 0)
        self.assertEqual([r["id"] for r in res["results"]], ["p1", "p2"])

        # Partial failure isolation (item 2 missing 'text')
        st_part, res_part = self._json_request(
            "POST",
            "/api/batch",
            {
                "items": [
                    {"id": "ok_item", "text": "Standard academic prose with numeric value 0.91."},
                    {"id": "bad_item"},
                ],
                "operation": "grammar",
            },
        )
        self.assertEqual(st_part, 200)
        self.assertEqual(res_part["succeeded"], 1)
        self.assertEqual(res_part["failed"], 1)
        self.assertTrue(res_part["results"][0]["ok"])
        self.assertFalse(res_part["results"][1]["ok"])

    # ------------------------------------------------------------------
    # History CRUD + Pin + Search
    # ------------------------------------------------------------------
    def test_history_crud_pin_and_search(self) -> None:
        # Create a uniquely named entry via /api/detect
        unique_tag = "UniqueNeuroRadiomicsToken42"
        st_d, det = self._json_request(
            "POST",
            "/api/detect",
            {
                "text": f"The {unique_tag} benchmark evaluates 512 validation scans across three cohorts.",
                "save_history": True,
                "title": f"Audit {unique_tag}",
            },
        )
        self.assertEqual(st_d, 200)
        eid = det["history_entry_id"]
        self.assertTrue(eid)

        # GET /api/history?q=...&tool=detect
        st_l, listed = self._json_request("GET", f"/api/history?q={unique_tag}&tool=detect")
        self.assertEqual(st_l, 200)
        self.assertTrue(listed["ok"])
        self.assertTrue(any(e["id"] == eid for e in listed["entries"]))

        # GET /api/history/<id>
        st_g, got = self._json_request("GET", f"/api/history/{eid}")
        self.assertEqual(st_g, 200)
        self.assertEqual(got["entry"]["id"], eid)
        self.assertFalse(got["entry"]["pinned"])

        # PATCH /api/history/<id> -> pin = true
        st_p, patched = self._json_request("PATCH", f"/api/history/{eid}", {"pinned": True})
        self.assertEqual(st_p, 200)
        self.assertTrue(patched["ok"])
        self.assertTrue(patched["pinned"])
        self.assertTrue(patched["entry"]["pinned"])

        # Verify appears under ?pinned=true
        st_pin, pinned_list = self._json_request("GET", f"/api/history?q={unique_tag}&pinned=true")
        self.assertEqual(st_pin, 200)
        self.assertTrue(any(e["id"] == eid for e in pinned_list["entries"]))

        # Invalid PATCH body returns 400
        st_bad_patch, _ = self._json_request("PATCH", f"/api/history/{eid}", {"pinned": "not_bool"})
        self.assertEqual(st_bad_patch, 400)

        # DELETE /api/history/<id>
        st_del, deleted = self._json_request("DELETE", f"/api/history/{eid}")
        self.assertEqual(st_del, 200)
        self.assertTrue(deleted["ok"])
        self.assertTrue(deleted["deleted"])

        # Subsequent GET returns 404
        st_gone, gone = self._json_request("GET", f"/api/history/{eid}")
        self.assertEqual(st_gone, 404)
        self.assertFalse(gone["ok"])

    def test_turnitin_markdown_base64_and_error_security_and_concurrency(self) -> None:
        # 1. Markdown flag map via base64
        md_content = (
            "## CYAN\n"
            "> In order to delve into clinical outcomes, this framework leverages a pivotal strategy.\n\n"
            "## WHITE\n"
            "> Observed calibration error remained 0.041 across all five validation folds.\n"
        )
        b64_md = base64.b64encode(md_content.encode("utf-8")).decode("ascii")
        st_md, res_md = self._json_request(
            "POST",
            "/api/turnitin/ingest",
            {"filename": "flags.md", "content_base64": b64_md},
        )
        self.assertEqual(st_md, 200)
        self.assertTrue(res_md["ok"])
        self.assertEqual(res_md["report_format"], "MARKDOWN_FLAG_MAP")
        self.assertEqual(res_md["studio_summary"]["cyan_count"], 1)
        self.assertEqual(res_md["studio_summary"]["white_locked_count"], 1)

        # 2. Error path must never leak api_key, and PUT returns 405
        err_secret = "sk-error-secret-must-never-leak-7744"
        st_err, res_err = self._json_request(
            "POST",
            "/api/humanize",
            {"text": "Test passage.", "provider": "nonexistent_provider", "api_key": err_secret},
        )
        self.assertEqual(st_err, 400)
        self.assertFalse(res_err["ok"])
        self.assertNotIn(err_secret, json.dumps(res_err))

        st_put, res_put = self._json_request("PUT", "/api/health")
        self.assertEqual(st_put, 405)
        self.assertFalse(res_put["ok"])

        # 3. Concurrent requests across worker threads (thread-safety verification)
        from concurrent.futures import ThreadPoolExecutor

        def _worker(idx: int) -> int:
            st_c, body_c = self._json_request(
                "POST",
                "/api/detect",
                {
                    "text": f"Cohort {idx} recorded an AUROC of 0.87 across 400 validation patients.",
                    "save_history": True,
                    "title": f"ConcurrentRun_{idx}",
                },
            )
            self.assertTrue(body_c.get("ok"))
            return st_c

        with ThreadPoolExecutor(max_workers=4) as pool:
            statuses = list(pool.map(_worker, range(6)))
        self.assertEqual(statuses, [200] * 6)

    # ------------------------------------------------------------------
    # v2.1 Studio Routes: Favicon, Neural Status, Protected Terms & Drafts
    # ------------------------------------------------------------------
    def test_favicon_and_neural_status_endpoints(self) -> None:
        st_fav, hdrs_fav, raw_fav = self._raw_request("GET", "/favicon.ico")
        self.assertEqual(st_fav, 200)
        self.assertIn("image/svg+xml", hdrs_fav.get("content-type", ""))
        self.assertIn(b"<svg", raw_fav)

        st_head, _, raw_head = self._raw_request("HEAD", "/favicon.ico")
        self.assertEqual(st_head, 200)
        self.assertEqual(raw_head, b"")

        st_ns, ns = self._json_request("GET", "/api/neural/status")
        self.assertEqual(st_ns, 200)
        self.assertTrue(ns["ok"])
        self.assertIsInstance(ns["available"], bool)
        self.assertIn(ns["mode_hint"], ("zero_ml", "hybrid"))
        self.assertIsInstance(ns["models_cached"], bool)

        st_h, health = self._json_request("GET", "/api/health")
        self.assertEqual(st_h, 200)
        self.assertIn("neural_oracle", health)
        self.assertEqual(health["neural_oracle"]["mode_hint"], ns["mode_hint"])

    def test_detect_sentence_rankings_and_human_probability(self) -> None:
        sample = (
            "In order to optimize clinical outcomes, it is worth noting that our study delves into "
            "a comprehensive, multifaceted framework that plays a pivotal role in triage.\n\n"
            "Observed Brier scores averaged 0.142 (n = 512, p < 0.001) across Table 2 validation cohorts."
        )
        st, res = self._json_request("POST", "/api/detect", {"text": sample, "mode": "zero_ml"})
        self.assertEqual(st, 200)
        self.assertTrue(res["ok"])
        self.assertIn("human_probability_0_100", res)
        self.assertIn("confidence_summary", res)
        self.assertIsInstance(res.get("sentence_scores"), list)
        self.assertGreaterEqual(len(res["sentence_scores"]), 2)
        self.assertIsInstance(res.get("most_ai_sentences"), list)
        self.assertIsInstance(res.get("most_human_sentences"), list)
        self.assertGreaterEqual(len(res["most_ai_sentences"]), 1)
        self.assertGreaterEqual(len(res["most_human_sentences"]), 1)
        self.assertIsInstance(res["paragraph_scores"][0].get("sentence_items"), list)

    def test_humanize_protected_terms_and_multidrafts(self) -> None:
        draft = (
            "In order to delve into clinical triage, the study leverages CGMacros and CustomTermX9 "
            "within a comprehensive, multifaceted pipeline that plays a pivotal role in short-window settings."
        )
        st, res = self._json_request(
            "POST",
            "/api/humanize",
            {
                "text": draft,
                "provider": "deterministic_offline",
                "strength": "enhanced",
                "protected_terms": ["CGMacros", "CustomTermX9"],
                "return_drafts": 3,
            },
        )
        self.assertEqual(st, 200)
        self.assertTrue(res["ok"])
        self.assertIn("CGMacros", res["humanized_text"])
        self.assertIn("CustomTermX9", res["humanized_text"])
        self.assertIsInstance(res.get("drafts"), list)
        self.assertGreaterEqual(len(res["drafts"]), 1)
        self.assertIn("CGMacros", res["drafts"][0]["humanized_text"])
        self.assertIn("CustomTermX9", res["drafts"][0]["humanized_text"])
        self.assertIn("CGMacros", res["preservation_report"]["protected_terms"])
        if res.get("spans"):
            self.assertIn("before_score_0_100", res["spans"][0])
            self.assertIn("after_score_0_100", res["spans"][0])

    def test_rewrite_sentence_route_and_alias(self) -> None:
        s1 = "In order to delve into prognosis, this pipeline leverages a comprehensive model that plays a pivotal role."
        s2 = "Observed AUROC reached 0.884 across 420 validation scans."
        full_text = f"{s1} {s2}"
        secret = "sk-sent-secret-never-echo-5511"

        st, res = self._json_request(
            "POST",
            "/api/rewrite-sentence",
            {
                "text": full_text,
                "sentence_index": 0,
                "provider": "deterministic_offline",
                "api_key": secret,
                "strength": "enhanced",
                "n_alternatives": 3,
            },
        )
        self.assertEqual(st, 200)
        self.assertTrue(res["ok"])
        self.assertNotIn(secret, json.dumps(res))
        self.assertEqual(res["sentence_index"], 0)
        self.assertIsInstance(res["alternatives"], list)
        self.assertGreaterEqual(len(res["alternatives"]), 1)
        self.assertIn(s2, res["updated_text"])

        # Backward-compatible alias `/api/humanize/sentence` + explicit lock protection
        st_alias, res_locked = self._json_request(
            "POST",
            "/api/humanize/sentence",
            {
                "text": full_text,
                "sentence_index": 1,
                "locked_sentences": [s2],
            },
        )
        self.assertEqual(st_alias, 200)
        self.assertTrue(res_locked.get("locked"))
        self.assertEqual(res_locked["updated_text"], full_text)

    def test_grammar_fix_endpoint(self) -> None:
        bad = (
            "It didn't delve into the the clinical pipeline for CGMacros with optimise and optimize "
            "routines and double  spaces ."
        )
        st_chk, chk = self._json_request("POST", "/api/grammar", {"text": bad})
        self.assertEqual(st_chk, 200)
        fixable = [i for i in chk["issues"] if i.get("auto_fixable")]
        self.assertGreaterEqual(len(fixable), 2)

        # Single-issue fix
        st_one, res_one = self._json_request(
            "POST",
            "/api/grammar/fix",
            {"text": bad, "issue_ids": [fixable[0]["id"]], "protected_terms": ["CGMacros"]},
        )
        self.assertEqual(st_one, 200)
        self.assertTrue(res_one["ok"])
        self.assertEqual(res_one["applied_count"], 1)
        self.assertIn("CGMacros", res_one["fixed_text"])

        # Apply-all safe fixes
        st_all, res_all = self._json_request(
            "POST",
            "/api/grammar/fix",
            {"text": bad, "safe_only": True, "protected_terms": ["CGMacros"]},
        )
        self.assertEqual(st_all, 200)
        self.assertTrue(res_all["ok"])
        self.assertGreaterEqual(res_all["applied_count"], 3)
        self.assertNotIn("the the", res_all["fixed_text"])
        self.assertNotIn("didn't", res_all["fixed_text"])
        self.assertIn("CGMacros", res_all["fixed_text"])
        self.assertIn("remaining_report", res_all)
        self.assertIsInstance(res_all.get("diff_tokens"), list)

    def test_handoff_prepare_and_verify_endpoints(self) -> None:
        draft = (
            "In order to optimize clinical prognosis, this study delves into a comprehensive "
            "pipeline achieving AUROC 0.8745 across N = 1,576 patients under TRIPOD+AI."
        )
        st_p, pkt = self._json_request(
            "POST",
            "/api/handoff/prepare",
            {
                "text": draft,
                "readability": "university",
                "purpose": "academic",
                "strength": "enhanced",
                "protected_terms": ["TRIPOD+AI"],
            },
        )
        self.assertEqual(st_p, 200)
        self.assertTrue(pkt["ok"])
        self.assertTrue(pkt.get("prompt_text"))
        self.assertGreaterEqual(pkt["frozen_span_count"], 1)
        self.assertGreaterEqual(pkt["protected_token_count"], 2)

        # Simulate valid external Chat LLM reply keeping all frozen sentinels verbatim
        frozen_span = pkt["spans"][0]["frozen_text"]
        sim_reply = frozen_span.replace("In order to optimize", "To improve").replace("delves into", "examines")

        st_v, ver = self._json_request(
            "POST",
            "/api/handoff/verify",
            {"packet": pkt, "llm_response_text": sim_reply, "save_history": True},
        )
        self.assertEqual(st_v, 200)
        self.assertTrue(ver["ok"])
        self.assertIn("0.8745", ver["humanized_text"])
        self.assertIn("TRIPOD+AI", ver["humanized_text"])
        self.assertEqual(ver["preservation_report"]["unresolved_sentinel_count"], 0)
        self.assertTrue(ver["preservation_report"]["all_invariants_passed"])
        self.assertTrue(ver.get("history_entry_id"))

        # Fail-closed test: corrupted/dropped sentinel must fail verification cleanly without 500
        st_fail, ver_fail = self._json_request(
            "POST",
            "/api/handoff/verify",
            {"handoff_state": pkt, "pasted_output": "Completely dropped all numbers and sentinels."},
        )
        self.assertEqual(st_fail, 200)
        self.assertFalse(ver_fail["preservation_report"]["all_invariants_passed"])
        self.assertIn("0.8745", ver_fail["humanized_text"])

    def test_docx_extract_and_export_roundtrip(self) -> None:
        from prose_humanizer.docx_io import create_minimal_docx, read_docx_structure

        with tempfile.TemporaryDirectory(prefix="prose_docx_web_") as td:
            src_docx = Path(td) / "paper.docx"
            create_minimal_docx(
                src_docx,
                paragraphs=[
                    ("Introduction", "Heading1"),
                    "In order to delve into radiomics calibration, the pipeline evaluates 512 scans.",
                    "Observed Brier scores remained 0.142 across five validation folds.",
                ],
                tables=[[["Metric", "Value"], ["AUROC", "0.8745"]]],
            )
            orig_b64 = base64.b64encode(src_docx.read_bytes()).decode("ascii")

            # 1. Extract paragraphs + table count via REST API
            st_ex, ex = self._json_request(
                "POST",
                "/api/docx/extract",
                {"filename": "paper.docx", "content_base64": orig_b64},
            )
            self.assertEqual(st_ex, 200)
            self.assertTrue(ex["ok"])
            self.assertEqual(ex["table_count"], 1)
            self.assertIn("radiomics calibration", ex["text"])
            self.assertNotIn(td, json.dumps(ex))  # Zero temp/personal paths leaked

            # 2. Export formatting- & table-preserving round-trip .docx
            updated_text = ex["text"].replace("In order to delve into", "To examine")
            st_out, exp = self._json_request(
                "POST",
                "/api/docx/export",
                {
                    "text": updated_text,
                    "filename": "paper_humanized.docx",
                    "original_docx_base64": orig_b64,
                },
            )
            self.assertEqual(st_out, 200)
            self.assertTrue(exp["ok"])
            self.assertEqual(exp["mode"], "patched_original")
            self.assertTrue(exp["patched_info"]["tables_preserved"])

            patched_bytes = base64.b64decode(exp["content_base64"])
            self.assertTrue(patched_bytes.startswith(b"PK"))
            patched_path = Path(td) / "patched.docx"
            patched_path.write_bytes(patched_bytes)
            patched_struct = read_docx_structure(patched_path)
            self.assertEqual(len(patched_struct["table_digests"]), 1)
            joined_patched = "\n".join(p["text"] for p in patched_struct["paragraphs"])
            self.assertIn("To examine radiomics calibration", joined_patched)

            # 3. Export fresh minimal .docx without original base
            st_fresh, fresh = self._json_request(
                "POST",
                "/api/docx/export",
                {"text": "First paragraph.\n\nSecond paragraph.", "filename": "fresh.docx"},
            )
            self.assertEqual(st_fresh, 200)
            self.assertTrue(fresh["ok"])
            self.assertEqual(fresh["mode"], "created_minimal")
            self.assertTrue(base64.b64decode(fresh["content_base64"]).startswith(b"PK"))

            # 4. Reject invalid non-ZIP base64 cleanly with 400
            bad_b64 = base64.b64encode(b"not a zip archive").decode("ascii")
            st_bad, err_bad = self._json_request(
                "POST",
                "/api/docx/extract",
                {"filename": "fake.docx", "content_base64": bad_b64},
            )
            self.assertEqual(st_bad, 400)
            self.assertFalse(err_bad["ok"])

    def test_frontend_dom_integrity_and_zero_xss_static_audit(self) -> None:
        import re

        web_dir = Path(__file__).resolve().parent.parent / "src" / "prose_humanizer" / "web"
        html = (web_dir / "index.html").read_text(encoding="utf-8")
        js = (web_dir / "app.js").read_text(encoding="utf-8")
        css = (web_dir / "styles.css").read_text(encoding="utf-8")

        # Zero external CDNs & zero inline event handlers
        for bad_pat in ("https://", "onclick=", "onchange=", "oninput=", "onload=", "onmouseover="):
            self.assertNotIn(bad_pat, html.lower(), f"Forbidden token `{bad_pat}` in index.html")
        self.assertIsNone(re.search(r'http://(?!127\.0\.0\.1|localhost)', html, re.IGNORECASE))
        self.assertIsNone(re.search(r"\bon[a-z]+\s*=", html, re.IGNORECASE))
        self.assertNotIn("https://", css.lower())
        self.assertNotIn("http://", css.lower())

        # Zero innerHTML usage in app.js (strict DOM textContent construction -> 0 XSS)
        self.assertNotIn(".innerHTML", js)

        # Every $("...") / getElementById("...") referenced in app.js MUST exist in index.html
        html_ids = set(re.findall(r'\bid="([^"]+)"', html))
        js_ids = set(re.findall(r'(?:\$|getElementById)\(\s*"([^"]+)"\s*\)', js))
        missing = sorted(js_ids - html_ids)
        self.assertEqual(missing, [], f"app.js references missing HTML IDs: {missing}")


if __name__ == "__main__":
    unittest.main()
