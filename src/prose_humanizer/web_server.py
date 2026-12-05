"""Zero-dependency Local Web Studio HTTP server and REST API for `prose_humanizer` v2.1.

Built strictly on Python's standard library (`http.server.ThreadingHTTPServer`, `json`,
`base64`, `tempfile`, `pathlib`, `urllib.parse`, `webbrowser`, `zipfile`):
- Binds strictly to `127.0.0.1` by default (localhost-only security)
- Enforces a 25 MB request payload cap (for Turnitin PDF & .docx uploads)
- Strict static asset path-traversal prevention (`403`/`404`)
- Never logs, persists, or echoes API keys in responses, errors, or history records
- Clean JSON error envelopes (`{"ok": false, "error": "..."}`) on every API route
"""

from __future__ import annotations

import base64
import binascii
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
from pathlib import Path
import re
import tempfile
import threading
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit
import webbrowser
from xml.etree import ElementTree as ET
import zipfile

from prose_humanizer import OFFLINE_PROXY_DISCLAIMER, __version__
from prose_humanizer.detector import detect_document
from prose_humanizer.features import extract_window_features
from prose_humanizer.locks_and_freeze import split_sentences, strip_latex_to_plain
from prose_humanizer.turnitin_ingest import ingest_turnitin_report

WEB_DIR = Path(__file__).resolve().parent / "web"
MAX_BODY_BYTES = 25 * 1024 * 1024  # 25 MB cap (supports large Turnitin PDFs & .docx manuscripts)

_FAVICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24" '
    'fill="none" stroke="#1d4ed8" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
    '<rect x="1" y="1" width="22" height="22" rx="5" fill="#eff6ff" stroke="#bfdbfe" stroke-width="1.2"/>'
    '<path d="M12 4.5L6 7v4.6c0 3.8 2.55 7.3 6 8.2 3.45-.9 6-4.4 6-8.2V7l-6-2.5z" '
    'fill="#dbeafe" stroke="#1d4ed8" stroke-width="1.7"/>'
    '<path d="M9.4 12.2l1.8 1.8 3.6-3.6" stroke="#1d4ed8" stroke-width="1.9"/>'
    "</svg>"
).encode("utf-8")

ALLOWED_STATIC_EXTS = frozenset({
    ".html",
    ".css",
    ".js",
    ".svg",
    ".json",
    ".txt",
    ".ico",
})

CONTENT_TYPES: dict[str, str] = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".ico": "image/x-icon",
}

ALLOWED_TURNITIN_EXTS = frozenset({".pdf", ".json", ".md", ".txt"})

_SECRET_KEYS = frozenset({
    "api_key",
    "apikey",
    "x_api_key",
    "authorization",
    "access_token",
    "secret_key",
    "password",
})


class APIError(Exception):
    """Structured HTTP API error converted cleanly into a JSON error envelope."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = int(status)
        self.message = str(message)


def _strip_secrets(obj: Any) -> Any:
    """Recursively remove API keys / credential fields before serialization or logging."""
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            if str(k).lower() in _SECRET_KEYS:
                continue
            cleaned[k] = _strip_secrets(v)
        return cleaned
    if isinstance(obj, list):
        return [_strip_secrets(item) for item in obj]
    return obj


def _sanitize_error_message(message: str, secrets: list[str] | None = None) -> str:
    """Ensure no supplied API key ever leaks into error strings."""
    out = str(message)
    if secrets:
        for sec in secrets:
            if sec and len(sec) >= 4 and sec in out:
                out = out.replace(sec, "[REDACTED]")
    # Redact Bearer / sk- style tokens if any exception message echoed them
    out = re.sub(r"Bearer\s+[A-Za-z0-9._\-]+", "Bearer [REDACTED]", out)
    out = re.sub(r"\bsk-[A-Za-z0-9_\-]{12,}\b", "[REDACTED]", out)
    return out


def _auto_title(prefix: str, text: str) -> str:
    compact = re.sub(r"\s+", " ", (text or "").strip())
    if not compact:
        return prefix
    snippet = compact[:56].rstrip(" ,;:-")
    if len(compact) > 56:
        snippet += "..."
    return f"{prefix}: {snippet}"


def _clamp_int(val: Any, default: int, lo: int, hi: int) -> int:
    try:
        parsed = int(val)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, parsed))


def _clamp_float(val: Any, default: float, lo: float, hi: float) -> float:
    try:
        parsed = float(val)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, parsed))


def _parse_bool(val: Any, default: bool = False) -> bool:
    if isinstance(val, bool):
        return val
    if val is None:
        return default
    if isinstance(val, (int, float)):
        return bool(val)
    s = str(val).strip().lower()
    if s in {"1", "true", "yes", "on"}:
        return True
    if s in {"0", "false", "no", "off", ""}:
        return False
    return default


def _normalize_locked_sentences(raw: Any) -> list[str] | None:
    if raw is None:
        return None
    if isinstance(raw, str):
        lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        return lines or None
    if isinstance(raw, list):
        out = [str(item).strip() for item in raw if str(item).strip()]
        return out or None
    raise APIError(HTTPStatus.BAD_REQUEST, "`locked_sentences` must be a list of strings or newline-delimited text.")


def _normalize_protected_terms(raw: Any) -> list[str] | None:
    if raw is None:
        return None
    if isinstance(raw, str):
        items = [part.strip() for part in re.split(r"[\n,]+", raw) if part.strip()]
    elif isinstance(raw, list):
        items = [str(item).strip() for item in raw if str(item).strip()]
    else:
        raise APIError(HTTPStatus.BAD_REQUEST, "`protected_terms` must be a list of strings or comma/newline-delimited text.")
    seen: set[str] = set()
    deduped: list[str] = []
    for term in items:
        if term not in seen:
            seen.add(term)
            deduped.append(term)
    return deduped or None


def _get_neural_oracle_status() -> dict[str, Any]:
    """Fast (<5 ms), crash-free readiness probe for the optional offline neural oracle (zero personal paths)."""
    try:
        from prose_humanizer.neural_oracle import (
            DEFAULT_MODEL_IDS,
            resolve_hf_cache,
            resolve_python_ml,
        )

        resolved_cache = resolve_hf_cache(None)
        resolved_py = resolve_python_ml(None)
        models_cached = resolved_cache is not None
        torch_in_proc = (
            importlib.util.find_spec("torch") is not None
            and importlib.util.find_spec("transformers") is not None
        )
        has_python_ml = resolved_py is not None
        available = bool(models_cached and (torch_in_proc or has_python_ml))

        if available:
            backend = "in_process" if torch_in_proc else "subprocess"
            reason = "Offline neural models and ML runtime detected; Hybrid mode (<=25% neural blend) is ready."
        elif not models_cached:
            backend = "none"
            reason = "Offline neural model cache not detected; using calibrated Zero-ML (13f)."
        else:
            backend = "none"
            reason = "PyTorch/Transformers runtime not detected; using calibrated Zero-ML (13f)."

        return {
            "ok": True,
            "available": available,
            "mode_hint": "hybrid" if available else "zero_ml",
            "models_cached": models_cached,
            "backend": backend,
            "torch_in_process": torch_in_proc,
            "has_python_ml": has_python_ml,
            "required_models": list(DEFAULT_MODEL_IDS.values()),
            "reason": reason,
            "setup_hint": (
                "Cache gpt2, distilgpt2, and fakespot-roberta offline and set PROSE_HUMANIZER_HF_CACHE "
                "(plus torch+transformers or PROSE_HUMANIZER_PYTHON_ML) to enable <=25% Hybrid mode."
            ),
        }
    except Exception as exc:
        return {
            "ok": True,
            "available": False,
            "mode_hint": "zero_ml",
            "models_cached": False,
            "backend": "none",
            "torch_in_process": False,
            "has_python_ml": False,
            "required_models": [],
            "reason": f"Neural probe skipped ({type(exc).__name__}); running calibrated Zero-ML (13f).",
            "setup_hint": "Calibrated Zero-ML (13f) operates 100% offline with zero ML dependencies.",
        }


def _safe_filename(name: str, default: str = "report.json") -> str:
    raw = (name or default).strip()
    base = Path(raw.replace("\\", "/")).name
    base = re.sub(r"[^A-Za-z0-9._\-]", "_", base)
    if not base or base in {".", ".."}:
        return default
    return base


def _decode_base64_payload(raw_b64: str) -> bytes:
    cleaned = raw_b64.strip()
    if cleaned.startswith("data:") and "," in cleaned:
        cleaned = cleaned.split(",", 1)[1]
    cleaned = re.sub(r"\s+", "", cleaned)
    try:
        return base64.b64decode(cleaned, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise APIError(HTTPStatus.BAD_REQUEST, f"Invalid base64 payload: {exc}") from exc


def _extract_entry_id(entry: Any) -> Any:
    if isinstance(entry, dict):
        return entry.get("id") or entry.get("entry_id")
    return None


def _enrich_detect_result(text: str, result: dict[str, Any]) -> dict[str, Any]:
    """Attach lossless paragraph full text, sentence breakdowns, and normalized Tier-1 features for Studio UI."""
    raw = text or ""
    is_tex = ("\\cite{" in raw) or ("\\section{" in raw) or ("\\begin{" in raw)
    chunks = [p.strip() for p in re.split(r"\n\s*\n+", raw.strip()) if p.strip()]
    plain_chunks: list[str] = []
    for ch in chunks:
        plain = strip_latex_to_plain(ch) if is_tex else re.sub(r"\s+", " ", ch).strip()
        if plain.split():
            plain_chunks.append(plain)

    sents_by_unit: dict[str, list[dict[str, Any]]] = {}
    for s_obj in result.get("sentence_scores", []) or []:
        uid = str(s_obj.get("unit_id") or "")
        if uid:
            sents_by_unit.setdefault(uid, []).append(s_obj)

    enriched_paras: list[dict[str, Any]] = []
    for idx, pscore in enumerate(result.get("paragraph_scores", [])):
        p_copy = dict(pscore)
        full_p = plain_chunks[idx] if idx < len(plain_chunks) else pscore.get("preview", "")
        p_copy["text"] = full_p
        p_copy["sentences"] = split_sentences(full_p, latex_aware=False)
        p_copy["sentence_items"] = sents_by_unit.get(str(p_copy.get("unit_id") or ""), [])
        enriched_paras.append(p_copy)

    full_plain = "\n\n".join(plain_chunks)
    feat_250 = extract_window_features(full_plain, strip_latex=False, normalize_to_250w=True)

    out = dict(result)
    out["ok"] = True
    out["paragraph_scores"] = enriched_paras
    out["tier1_13f"] = feat_250.get("tier1_13f", {})
    if "human_probability_0_100" not in out and "human_score_0_100" in out:
        out["human_probability_0_100"] = out["human_score_0_100"]
    return out


def _enrich_turnitin_manifest(
    manifest: dict[str, Any],
    display_filename: str,
    display_source_filename: str | None = None,
) -> dict[str, Any]:
    """Sanitize temp paths and attach convenience arrays/counts for Turnitin Studio UI."""
    out = dict(manifest)
    out["ok"] = True
    out["report_path"] = display_filename
    if isinstance(out.get("source_alignment"), dict):
        sa = dict(out["source_alignment"])
        if display_source_filename:
            sa["source_path"] = display_source_filename
        out["source_alignment"] = sa

    # Prefer source-aligned sentences when source_text was supplied
    active_sentences = (
        out["source_alignment"]["sentences"]
        if isinstance(out.get("source_alignment"), dict) and out["source_alignment"].get("sentences")
        else out.get("sentences", [])
    )

    cyan_n = 0
    purple_n = 0
    sim_n = 0
    white_n = 0
    other_n = 0
    locked_texts: list[str] = []
    flagged_texts: list[str] = []

    for s in active_sentences:
        lbl = str(s.get("label", "WHITE")).upper()
        lock_st = str(s.get("lock_status", ""))
        txt = s.get("raw_text") or s.get("plain_text") or ""
        if lbl == "CYAN":
            cyan_n += 1
            if txt:
                flagged_texts.append(txt)
        elif lbl == "PURPLE":
            purple_n += 1
            if txt:
                flagged_texts.append(txt)
        elif lbl == "SIMILARITY":
            sim_n += 1
            if txt:
                flagged_texts.append(txt)
        elif lbl == "WHITE" or lock_st.startswith("LOCKED_"):
            white_n += 1
            if txt:
                locked_texts.append(txt)
        else:
            other_n += 1

    out["studio_summary"] = {
        "total_sentences": len(active_sentences),
        "cyan_count": cyan_n,
        "purple_count": purple_n,
        "similarity_count": sim_n,
        "white_locked_count": white_n,
        "other_count": other_n,
        "locked_texts": locked_texts,
        "flagged_texts": flagged_texts,
    }
    return out


class StudioHTTPServer(ThreadingHTTPServer):
    """Multi-threaded local HTTP server with thread-local SQLite history stores."""

    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        handler_cls: type[BaseHTTPRequestHandler],
        *,
        db_path: str | Path | None = None,
        web_dir: Path = WEB_DIR,
        max_body_bytes: int = MAX_BODY_BYTES,
        quiet: bool = False,
    ) -> None:
        super().__init__(server_address, handler_cls)
        self.db_path = Path(db_path) if db_path is not None else None
        self.web_dir = web_dir.resolve()
        self.max_body_bytes = int(max_body_bytes)
        self.quiet = bool(quiet)
        self._thread_local = threading.local()

    def get_history_store(self) -> Any:
        """Return a thread-local `HistoryStore` instance so SQLite connections never cross threads."""
        store = getattr(self._thread_local, "history_store", None)
        if store is None:
            try:
                from prose_humanizer.history import HistoryStore
            except ImportError as exc:
                raise APIError(
                    HTTPStatus.SERVICE_UNAVAILABLE,
                    f"History backend module is not available: {exc}",
                ) from exc
            store = HistoryStore(db_path=self.db_path)
            self._thread_local.history_store = store
        return store


class StudioRequestHandler(BaseHTTPRequestHandler):
    """REST API + static studio asset handler for Academic Prose Humanizer v2.0."""

    protocol_version = "HTTP/1.1"
    server: StudioHTTPServer  # type: ignore[assignment]

    def log_message(self, format: str, *args: Any) -> None:
        if getattr(self.server, "quiet", False):
            return
        # Never log query strings or payloads (avoid leaking sensitive text or params)
        safe_path = self.path.split("?", 1)[0]
        super().log_message("%s %s", self.command, safe_path)

    # ------------------------------------------------------------------
    # Low-level response & request parsing helpers
    # ------------------------------------------------------------------
    def _send_bytes(
        self,
        status: int,
        body: bytes,
        content_type: str,
        *,
        is_api: bool = False,
        is_html: bool = False,
        head_only: bool = False,
    ) -> None:
        self.send_response(int(status))
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("Referrer-Policy", "no-referrer")
        if is_api:
            self.send_header("Cache-Control", "no-store")
        else:
            self.send_header("Cache-Control", "no-cache")
        if is_html:
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; base-uri 'self'; form-action 'self'",
            )
        self.send_header("Connection", "close")
        self.end_headers()
        if not head_only:
            self.wfile.write(body)

    def _send_json(self, status: int, payload: Any, *, head_only: bool = False) -> None:
        safe_payload = _strip_secrets(payload)
        raw = json.dumps(safe_payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(
            status,
            raw,
            "application/json; charset=utf-8",
            is_api=True,
            head_only=head_only,
        )

    def _send_error_json(self, status: int, message: str, *, secrets: list[str] | None = None) -> None:
        self._send_json(
            status,
            {"ok": False, "error": _sanitize_error_message(message, secrets=secrets)},
        )

    def _read_json_body(self) -> dict[str, Any]:
        cl_header = self.headers.get("Content-Length")
        if cl_header is None:
            raise APIError(HTTPStatus.BAD_REQUEST, "Missing Content-Length header.")
        try:
            length = int(cl_header.strip())
        except ValueError as exc:
            raise APIError(HTTPStatus.BAD_REQUEST, "Invalid Content-Length header.") from exc
        if length < 0:
            raise APIError(HTTPStatus.BAD_REQUEST, "Negative Content-Length header.")
        if length > self.server.max_body_bytes:
            raise APIError(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                f"Request body exceeds {self.server.max_body_bytes // (1024 * 1024)} MB limit.",
            )
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        if len(raw) > self.server.max_body_bytes:
            raise APIError(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                f"Request body exceeds {self.server.max_body_bytes // (1024 * 1024)} MB limit.",
            )
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise APIError(HTTPStatus.BAD_REQUEST, f"Invalid JSON body: {exc}") from exc
        if not isinstance(parsed, dict):
            raise APIError(HTTPStatus.BAD_REQUEST, "JSON request body must be an object.")
        return parsed

    # ------------------------------------------------------------------
    # Static file serving with strict traversal prevention
    # ------------------------------------------------------------------
    def _serve_static(self, raw_path: str, *, head_only: bool = False) -> None:
        path_only = raw_path.split("?", 1)[0].split("#", 1)[0]
        # Double-unquote check catches encoded traversal attempts (`%2e%2e`, `%252e%252e`, `%5c`)
        once = unquote(path_only)
        twice = unquote(once)

        for candidate_str in (path_only, once, twice):
            if ".." in candidate_str or "\\" in candidate_str or "\x00" in candidate_str:
                self._send_error_json(HTTPStatus.FORBIDDEN, "Path traversal is forbidden.")
                return

        if path_only in ("/", "/index.html"):
            rel = "index.html"
        elif once.startswith("/static/"):
            rel = once[len("/static/"):]
            if not rel or rel.startswith("/") or "/" in rel and any(seg in ("", ".", "..") for seg in rel.split("/")):
                self._send_error_json(HTTPStatus.FORBIDDEN, "Forbidden static path.")
                return
        else:
            self._send_error_json(HTTPStatus.NOT_FOUND, "Route not found.")
            return

        web_root = self.server.web_dir
        try:
            target = (web_root / rel).resolve()
        except OSError:
            self._send_error_json(HTTPStatus.FORBIDDEN, "Invalid static path.")
            return

        if not target.is_relative_to(web_root):
            self._send_error_json(HTTPStatus.FORBIDDEN, "Path traversal is forbidden.")
            return

        if not target.exists() or not target.is_file():
            self._send_error_json(HTTPStatus.NOT_FOUND, "Static asset not found.")
            return

        ext = target.suffix.lower()
        if ext not in ALLOWED_STATIC_EXTS:
            self._send_error_json(HTTPStatus.FORBIDDEN, "Unsupported static asset type.")
            return

        data = target.read_bytes()
        ctype = CONTENT_TYPES.get(ext, "application/octet-stream")
        self._send_bytes(
            HTTPStatus.OK,
            data,
            ctype,
            is_api=False,
            is_html=(ext == ".html"),
            head_only=head_only,
        )

    # ------------------------------------------------------------------
    # HTTP method dispatchers
    # ------------------------------------------------------------------
    def do_HEAD(self) -> None:  # noqa: N802
        self._dispatch_get(head_only=True)

    def do_GET(self) -> None:  # noqa: N802
        self._dispatch_get(head_only=False)

    def do_POST(self) -> None:  # noqa: N802
        secrets: list[str] = []
        try:
            parsed = urlsplit(self.path)
            route = parsed.path.rstrip("/") or "/"
            body = self._read_json_body()
            if isinstance(body.get("api_key"), str) and body["api_key"]:
                secrets.append(body["api_key"])
            if isinstance(body.get("defaults"), dict) and isinstance(body["defaults"].get("api_key"), str):
                secrets.append(body["defaults"]["api_key"])

            if route == "/api/detect":
                self._handle_detect(body)
            elif route == "/api/humanize":
                self._handle_humanize(body)
            elif route in ("/api/rewrite-sentence", "/api/humanize/sentence"):
                self._handle_rewrite_sentence(body)
            elif route == "/api/turnitin/ingest":
                self._handle_turnitin_ingest(body)
            elif route == "/api/grammar":
                self._handle_grammar(body)
            elif route == "/api/grammar/fix":
                self._handle_grammar_fix(body)
            elif route == "/api/similarity":
                self._handle_similarity(body)
            elif route == "/api/batch":
                self._handle_batch(body)
            elif route == "/api/handoff/prepare":
                self._handle_handoff_prepare(body)
            elif route == "/api/handoff/verify":
                self._handle_handoff_verify(body)
            elif route == "/api/docx/extract":
                self._handle_docx_extract(body)
            elif route == "/api/docx/export":
                self._handle_docx_export(body)
            else:
                raise APIError(HTTPStatus.NOT_FOUND, f"Unknown endpoint: {route}")
        except APIError as err:
            self._send_error_json(err.status, err.message, secrets=secrets)
        except Exception as exc:
            self._send_error_json(HTTPStatus.INTERNAL_SERVER_ERROR, f"Server error: {exc}", secrets=secrets)

    def do_PATCH(self) -> None:  # noqa: N802
        try:
            parsed = urlsplit(self.path)
            route = parsed.path.rstrip("/")
            if route.startswith("/api/history/"):
                entry_id = self._parse_history_id(route)
                body = self._read_json_body()
                self._handle_history_patch(entry_id, body)
            else:
                raise APIError(HTTPStatus.NOT_FOUND, f"Unknown endpoint: {route}")
        except APIError as err:
            self._send_error_json(err.status, err.message)
        except Exception as exc:
            self._send_error_json(HTTPStatus.INTERNAL_SERVER_ERROR, f"Server error: {exc}")

    def do_DELETE(self) -> None:  # noqa: N802
        try:
            parsed = urlsplit(self.path)
            route = parsed.path.rstrip("/")
            if route.startswith("/api/history/"):
                entry_id = self._parse_history_id(route)
                self._handle_history_delete(entry_id)
            else:
                raise APIError(HTTPStatus.NOT_FOUND, f"Unknown endpoint: {route}")
        except APIError as err:
            self._send_error_json(err.status, err.message)
        except Exception as exc:
            self._send_error_json(HTTPStatus.INTERNAL_SERVER_ERROR, f"Server error: {exc}")

    def do_PUT(self) -> None:  # noqa: N802
        self._send_error_json(HTTPStatus.METHOD_NOT_ALLOWED, "Method PUT not allowed.")

    # ------------------------------------------------------------------
    # GET routes
    # ------------------------------------------------------------------
    def _dispatch_get(self, *, head_only: bool = False) -> None:
        try:
            # First catch any raw traversal attempts before urlsplit touches them
            raw_path_only = self.path.split("?", 1)[0]
            if raw_path_only.startswith("/static/") or ".." in raw_path_only or "%2e" in raw_path_only.lower():
                if not raw_path_only.startswith("/api/"):
                    self._serve_static(self.path, head_only=head_only)
                    return

            parsed = urlsplit(self.path)
            route = parsed.path

            if route == "/favicon.ico":
                self._send_bytes(
                    HTTPStatus.OK,
                    _FAVICON_SVG,
                    "image/svg+xml; charset=utf-8",
                    is_api=False,
                    head_only=head_only,
                )
                return

            if route in ("/", "/index.html") or route.startswith("/static/"):
                self._serve_static(self.path, head_only=head_only)
                return

            clean_route = route.rstrip("/")
            if clean_route == "/api/health":
                self._handle_health(head_only=head_only)
            elif clean_route == "/api/providers":
                self._handle_providers(head_only=head_only)
            elif clean_route == "/api/neural/status":
                self._handle_neural_status(head_only=head_only)
            elif clean_route == "/api/history":
                self._handle_history_list(parsed.query, head_only=head_only)
            elif clean_route.startswith("/api/history/"):
                entry_id = self._parse_history_id(clean_route)
                self._handle_history_get(entry_id, head_only=head_only)
            else:
                raise APIError(HTTPStatus.NOT_FOUND, f"Route not found: {route}")
        except APIError as err:
            self._send_error_json(err.status, err.message)
        except Exception as exc:
            self._send_error_json(HTTPStatus.INTERNAL_SERVER_ERROR, f"Server error: {exc}")

    def _parse_history_id(self, clean_route: str) -> str:
        raw_id = clean_route[len("/api/history/"):]
        entry_id = unquote(raw_id).strip()
        if not entry_id or "/" in entry_id or ".." in entry_id:
            raise APIError(HTTPStatus.BAD_REQUEST, "Invalid history entry ID.")
        return entry_id

    def _load_providers_list(self) -> list[dict[str, Any]]:
        try:
            from prose_humanizer.providers import list_providers
        except ImportError as exc:
            raise APIError(
                HTTPStatus.SERVICE_UNAVAILABLE,
                f"Providers backend module is not available: {exc}",
            ) from exc
        return list_providers()

    def _handle_health(self, *, head_only: bool = False) -> None:
        providers: list[dict[str, Any]] = []
        try:
            from prose_humanizer.providers import list_providers
            providers = list_providers()
        except ImportError:
            providers = []
        host, port = self.server.server_address[:2]
        self._send_json(
            HTTPStatus.OK,
            {
                "ok": True,
                "version": __version__,
                "host": host,
                "port": port,
                "providers": providers,
                "neural_oracle": _get_neural_oracle_status(),
                "offline_proxy_disclaimer": OFFLINE_PROXY_DISCLAIMER,
            },
            head_only=head_only,
        )

    def _handle_neural_status(self, *, head_only: bool = False) -> None:
        self._send_json(HTTPStatus.OK, _get_neural_oracle_status(), head_only=head_only)

    def _handle_providers(self, *, head_only: bool = False) -> None:
        providers = self._load_providers_list()
        self._send_json(
            HTTPStatus.OK,
            {
                "ok": True,
                "providers": providers,
            },
            head_only=head_only,
        )

    # ------------------------------------------------------------------
    # POST routes
    # ------------------------------------------------------------------
    def _handle_detect(self, body: dict[str, Any]) -> None:
        text = body.get("text")
        if not isinstance(text, str) or not text.strip():
            raise APIError(HTTPStatus.BAD_REQUEST, "`text` must be a non-empty string.")
        mode = str(body.get("mode", "zero_ml")).strip().lower()
        if mode not in ("zero_ml", "hybrid"):
            raise APIError(HTTPStatus.BAD_REQUEST, "`mode` must be 'zero_ml' or 'hybrid'.")
        threshold = _clamp_float(body.get("threshold"), 0.42, 0.05, 0.95)

        raw_res = detect_document(text=text, mode=mode, threshold=threshold)
        res = _enrich_detect_result(text, raw_res)

        if _parse_bool(body.get("save_history"), False):
            store = self.server.get_history_store()
            title = str(body.get("title") or "").strip() or _auto_title("AI Detect", text)
            saved = store.save_entry(
                title=title,
                tool="detect",
                input_text=text,
                output_text="",
                metadata={
                    "score_0_100": res.get("score_0_100"),
                    "human_score_0_100": res.get("human_score_0_100"),
                    "verdict": res.get("verdict"),
                    "risk_tier": res.get("risk_tier"),
                    "mode_effective": res.get("mode_effective"),
                    "flagged_paragraph_count": res.get("flagged_paragraph_count"),
                    "total_paragraph_count": res.get("total_paragraph_count"),
                },
            )
            res["history_entry_id"] = _extract_entry_id(saved)

        self._send_json(HTTPStatus.OK, res)

    def _handle_humanize(self, body: dict[str, Any]) -> None:
        text = body.get("text")
        if not isinstance(text, str) or not text.strip():
            raise APIError(HTTPStatus.BAD_REQUEST, "`text` must be a non-empty string.")

        try:
            from prose_humanizer.rewriter import humanize_text
        except ImportError as exc:
            raise APIError(
                HTTPStatus.SERVICE_UNAVAILABLE,
                f"Rewriter backend module is not available: {exc}",
            ) from exc

        provider = str(body.get("provider") or "deterministic_offline").strip()
        model = str(body["model"]).strip() if body.get("model") else None
        base_url = str(body["base_url"]).strip() if body.get("base_url") else None
        api_key = str(body["api_key"]).strip() if body.get("api_key") else None

        readability = str(body.get("readability") or "university").strip()
        purpose = str(body.get("purpose") or "academic").strip()
        strength = str(body.get("strength") or "enhanced").strip()
        voice_policy = str(body.get("voice_policy") or "third_person_strict").strip()
        mode = str(body.get("mode") or "zero_ml").strip()
        threshold = _clamp_float(body.get("threshold"), 0.42, 0.05, 0.95)
        target_score = _clamp_float(body.get("target_score"), 35.0, 0.0, 100.0)
        candidates_per_pass = _clamp_int(body.get("candidates_per_pass"), 2, 1, 6)
        max_passes = _clamp_int(body.get("max_passes"), 2, 1, 5)
        return_drafts = _clamp_int(body.get("return_drafts"), 3, 1, 3)
        locked_sentences = _normalize_locked_sentences(body.get("locked_sentences"))
        protected_terms = _normalize_protected_terms(
            body.get("protected_terms") if body.get("protected_terms") is not None else body.get("extra_protected_terms")
        )
        turnitin_map = body.get("turnitin_map")
        if turnitin_map is not None and not isinstance(turnitin_map, dict):
            raise APIError(HTTPStatus.BAD_REQUEST, "`turnitin_map` must be a JSON object.")

        try:
            result = humanize_text(
                text,
                provider=provider,
                model=model,
                base_url=base_url,
                api_key=api_key,
                readability=readability,
                purpose=purpose,
                strength=strength,
                voice_policy=voice_policy,
                locked_sentences=locked_sentences,
                protected_terms=protected_terms,
                turnitin_map=turnitin_map,
                mode=mode,
                threshold=threshold,
                target_score=target_score,
                candidates_per_pass=candidates_per_pass,
                max_passes=max_passes,
                return_drafts=return_drafts,
            )
        except ValueError as exc:
            raise APIError(HTTPStatus.BAD_REQUEST, str(exc)) from exc
        except RuntimeError as exc:
            raise APIError(HTTPStatus.BAD_GATEWAY, str(exc)) from exc

        safe_res = _strip_secrets(dict(result))
        safe_res.setdefault("ok", True)

        if _parse_bool(body.get("save_history"), False):
            store = self.server.get_history_store()
            title = str(body.get("title") or "").strip() or _auto_title("Humanize", text)
            before_det = safe_res.get("before_detect") or {}
            after_det = safe_res.get("after_detect") or {}
            saved = store.save_entry(
                title=title,
                tool="humanize",
                input_text=text,
                output_text=str(safe_res.get("humanized_text") or ""),
                metadata=_strip_secrets({
                    "provider": safe_res.get("provider"),
                    "model": safe_res.get("model"),
                    "settings": safe_res.get("settings"),
                    "before_score_0_100": before_det.get("score_0_100"),
                    "after_score_0_100": after_det.get("score_0_100"),
                    "risk_delta": safe_res.get("risk_delta"),
                    "eradicated_spans": safe_res.get("eradicated_spans"),
                    "total_flagged_spans": safe_res.get("total_flagged_spans"),
                    "draft_count": len(safe_res.get("drafts") or []),
                    "protected_terms": protected_terms or [],
                    "preservation_report": safe_res.get("preservation_report"),
                }),
            )
            safe_res["history_entry_id"] = _extract_entry_id(saved)

        self._send_json(HTTPStatus.OK, safe_res)

    def _handle_rewrite_sentence(self, body: dict[str, Any]) -> None:
        raw_text = body.get("text") if body.get("text") is not None else body.get("full_text")
        if not isinstance(raw_text, str) or not raw_text.strip():
            raise APIError(HTTPStatus.BAD_REQUEST, "`text` must be a non-empty string.")

        sent_idx_raw = body.get("sentence_index")
        sentence_index: int | None = None
        if sent_idx_raw is not None:
            try:
                sentence_index = int(sent_idx_raw)
            except (TypeError, ValueError) as exc:
                raise APIError(HTTPStatus.BAD_REQUEST, "`sentence_index` must be an integer.") from exc

        sent_txt_raw = body.get("sentence_text")
        sentence_text = str(sent_txt_raw).strip() if isinstance(sent_txt_raw, str) and sent_txt_raw.strip() else None
        if sentence_index is None and sentence_text is None:
            raise APIError(HTTPStatus.BAD_REQUEST, "Provide `sentence_index` or `sentence_text`.")

        try:
            from prose_humanizer.rewriter import rewrite_single_sentence
        except ImportError as exc:
            raise APIError(HTTPStatus.SERVICE_UNAVAILABLE, f"Rewriter backend module is not available: {exc}") from exc

        provider = str(body.get("provider") or "deterministic_offline").strip()
        model = str(body["model"]).strip() if body.get("model") else None
        base_url = str(body["base_url"]).strip() if body.get("base_url") else None
        api_key = str(body["api_key"]).strip() if body.get("api_key") else None

        readability = str(body.get("readability") or "university").strip()
        purpose = str(body.get("purpose") or "academic").strip()
        strength = str(body.get("strength") or "enhanced").strip()
        voice_policy = str(body.get("voice_policy") or "third_person_strict").strip()
        mode = str(body.get("mode") or "zero_ml").strip()
        n_alternatives = _clamp_int(body.get("n_alternatives"), 3, 1, 5)
        locked_sentences = _normalize_locked_sentences(body.get("locked_sentences"))
        protected_terms = _normalize_protected_terms(
            body.get("protected_terms") if body.get("protected_terms") is not None else body.get("extra_protected_terms")
        )

        try:
            res = rewrite_single_sentence(
                raw_text,
                sentence_index=sentence_index,
                sentence_text=sentence_text,
                provider=provider,
                model=model,
                base_url=base_url,
                api_key=api_key,
                readability=readability,
                purpose=purpose,
                strength=strength,
                voice_policy=voice_policy,
                protected_terms=protected_terms,
                locked_sentences=locked_sentences,
                mode=mode,
                n_alternatives=n_alternatives,
            )
        except (ValueError, IndexError) as exc:
            raise APIError(HTTPStatus.BAD_REQUEST, str(exc)) from exc
        except RuntimeError as exc:
            raise APIError(HTTPStatus.BAD_GATEWAY, str(exc)) from exc

        self._send_json(HTTPStatus.OK, _strip_secrets(dict(res)))

    def _handle_turnitin_ingest(self, body: dict[str, Any]) -> None:
        raw_filename = body.get("filename")
        content_b64 = body.get("content_base64")
        content_text = body.get("content_text")
        report_json = body.get("report_json")
        source_text = body.get("source_text")
        raw_source_name = body.get("source_filename")

        if content_b64 is not None:
            if not isinstance(content_b64, str) or not content_b64.strip():
                raise APIError(HTTPStatus.BAD_REQUEST, "`content_base64` must be a non-empty base64 string.")
            payload_bytes = _decode_base64_payload(content_b64)
            default_name = "report.pdf" if payload_bytes.startswith(b"%PDF") else "report.json"
            safe_name = _safe_filename(str(raw_filename or default_name), default=default_name)
        elif report_json is not None:
            if not isinstance(report_json, (dict, list)):
                raise APIError(HTTPStatus.BAD_REQUEST, "`report_json` must be a JSON object or list.")
            payload_bytes = json.dumps(report_json, ensure_ascii=False).encode("utf-8")
            safe_name = _safe_filename(str(raw_filename or "report.json"), default="report.json")
            if not safe_name.lower().endswith(".json"):
                safe_name += ".json"
        elif isinstance(content_text, str) and content_text.strip():
            payload_bytes = content_text.encode("utf-8")
            safe_name = _safe_filename(str(raw_filename or "flags.md"), default="flags.md")
        else:
            raise APIError(
                HTTPStatus.BAD_REQUEST,
                "Provide `content_base64` (with `filename`), `report_json`, or `content_text`.",
            )

        ext = Path(safe_name).suffix.lower()
        if ext not in ALLOWED_TURNITIN_EXTS:
            raise APIError(
                HTTPStatus.BAD_REQUEST,
                f"Unsupported Turnitin report extension `{ext}`. Use .pdf, .json, .md, or .txt.",
            )

        with tempfile.TemporaryDirectory(prefix="prose_humanizer_tii_") as tmp_dir:
            tmp_root = Path(tmp_dir)
            report_path = tmp_root / safe_name
            report_path.write_bytes(payload_bytes)

            source_path: Path | None = None
            display_source_name: str | None = None
            if isinstance(source_text, str) and source_text.strip():
                is_tex = ("\\section{" in source_text) or ("\\cite{" in source_text) or ("\\begin{" in source_text)
                default_src = "manuscript.tex" if is_tex else "manuscript.txt"
                display_source_name = _safe_filename(str(raw_source_name or default_src), default=default_src)
                source_path = tmp_root / display_source_name
                source_path.write_text(source_text, encoding="utf-8")

            try:
                manifest = ingest_turnitin_report(report_path, source_path=source_path)
            except RuntimeError as exc:
                raise APIError(HTTPStatus.BAD_REQUEST, str(exc)) from exc
            except (ValueError, json.JSONDecodeError) as exc:
                raise APIError(HTTPStatus.BAD_REQUEST, f"Failed to parse Turnitin report: {exc}") from exc

        enriched = _enrich_turnitin_manifest(
            manifest,
            display_filename=safe_name,
            display_source_filename=display_source_name,
        )

        if _parse_bool(body.get("save_history"), False):
            store = self.server.get_history_store()
            summary = enriched.get("studio_summary", {})
            saved = store.save_entry(
                title=f"Turnitin Report: {safe_name}",
                tool="turnitin",
                input_text=source_text if isinstance(source_text, str) else safe_name,
                output_text="\n".join(summary.get("flagged_texts", [])[:15]),
                metadata={
                    "filename": safe_name,
                    "report_format": enriched.get("report_format"),
                    "status": enriched.get("status"),
                    "cyan_count": summary.get("cyan_count"),
                    "purple_count": summary.get("purple_count"),
                    "similarity_count": summary.get("similarity_count"),
                    "white_locked_count": summary.get("white_locked_count"),
                },
            )
            enriched["history_entry_id"] = _extract_entry_id(saved)

        self._send_json(HTTPStatus.OK, enriched)

    def _handle_grammar(self, body: dict[str, Any]) -> None:
        text = body.get("text")
        if not isinstance(text, str) or not text.strip():
            raise APIError(HTTPStatus.BAD_REQUEST, "`text` must be a non-empty string.")
        try:
            from prose_humanizer.grammar_and_similarity import check_grammar_and_style
        except ImportError as exc:
            raise APIError(
                HTTPStatus.SERVICE_UNAVAILABLE,
                f"Grammar backend module is not available: {exc}",
            ) from exc

        voice_policy = str(body.get("voice_policy") or "third_person_strict").strip()
        spelling_preference = str(body.get("spelling_preference") or "auto").strip()
        res = dict(
            check_grammar_and_style(
                text,
                voice_policy=voice_policy,
                spelling_preference=spelling_preference,
            )
        )
        res.setdefault("ok", True)

        if _parse_bool(body.get("save_history"), False):
            store = self.server.get_history_store()
            title = str(body.get("title") or "").strip() or _auto_title("Grammar", text)
            saved = store.save_entry(
                title=title,
                tool="grammar",
                input_text=text,
                output_text="",
                metadata={
                    "score_0_100": res.get("score_0_100"),
                    "issue_count": res.get("issue_count"),
                    "counts_by_severity": res.get("counts_by_severity"),
                    "voice_policy": voice_policy,
                    "spelling_preference": spelling_preference,
                },
            )
            res["history_entry_id"] = _extract_entry_id(saved)

        self._send_json(HTTPStatus.OK, res)

    def _handle_grammar_fix(self, body: dict[str, Any]) -> None:
        text = body.get("text")
        if not isinstance(text, str) or not text.strip():
            raise APIError(HTTPStatus.BAD_REQUEST, "`text` must be a non-empty string.")
        try:
            from prose_humanizer.grammar_and_similarity import apply_grammar_fixes
            from prose_humanizer.rewriter import compute_word_diff
        except ImportError as exc:
            raise APIError(
                HTTPStatus.SERVICE_UNAVAILABLE,
                f"Grammar auto-fix backend module is not available: {exc}",
            ) from exc

        issue_ids_raw = body.get("issue_ids")
        issue_ids: list[str] | None = None
        if issue_ids_raw is not None:
            if not isinstance(issue_ids_raw, list):
                raise APIError(HTTPStatus.BAD_REQUEST, "`issue_ids` must be a list of issue ID strings.")
            issue_ids = [str(item).strip() for item in issue_ids_raw if str(item).strip()]

        voice_policy = str(body.get("voice_policy") or "third_person_strict").strip()
        spelling_preference = str(body.get("spelling_preference") or "auto").strip()
        safe_only = _parse_bool(body.get("safe_only"), True)
        protected_terms = _normalize_protected_terms(
            body.get("protected_terms") if body.get("protected_terms") is not None else body.get("extra_protected_terms")
        )

        res = dict(
            apply_grammar_fixes(
                text,
                issue_ids=issue_ids,
                voice_policy=voice_policy,
                spelling_preference=spelling_preference,
                safe_only=safe_only,
                extra_protected_terms=protected_terms,
            )
        )
        res["diff_tokens"] = compute_word_diff(text, str(res.get("fixed_text") or text))
        res.setdefault("ok", True)
        self._send_json(HTTPStatus.OK, res)

    def _handle_handoff_prepare(self, body: dict[str, Any]) -> None:
        text = body.get("text")
        if not isinstance(text, str) or not text.strip():
            raise APIError(HTTPStatus.BAD_REQUEST, "`text` must be a non-empty string.")
        try:
            from prose_humanizer.rewriter import prepare_handoff_packet
        except ImportError as exc:
            raise APIError(HTTPStatus.SERVICE_UNAVAILABLE, f"Rewriter backend module is not available: {exc}") from exc

        readability = str(body.get("readability") or "university").strip()
        purpose = str(body.get("purpose") or "academic").strip()
        strength = str(body.get("strength") or "enhanced").strip()
        voice_policy = str(body.get("voice_policy") or "third_person_strict").strip()
        mode = str(body.get("mode") or "zero_ml").strip()
        threshold = _clamp_float(body.get("threshold"), 0.42, 0.05, 0.95)
        locked_sentences = _normalize_locked_sentences(body.get("locked_sentences"))
        protected_terms = _normalize_protected_terms(
            body.get("protected_terms") if body.get("protected_terms") is not None else body.get("extra_protected_terms")
        )
        turnitin_map = body.get("turnitin_map")
        if turnitin_map is not None and not isinstance(turnitin_map, dict):
            raise APIError(HTTPStatus.BAD_REQUEST, "`turnitin_map` must be a JSON object.")

        try:
            packet = prepare_handoff_packet(
                text,
                readability=readability,
                purpose=purpose,
                strength=strength,
                voice_policy=voice_policy,
                protected_terms=protected_terms,
                locked_sentences=locked_sentences,
                turnitin_map=turnitin_map,
                mode=mode,
                threshold=threshold,
            )
        except ValueError as exc:
            raise APIError(HTTPStatus.BAD_REQUEST, str(exc)) from exc

        self._send_json(HTTPStatus.OK, _strip_secrets(dict(packet)))

    def _handle_handoff_verify(self, body: dict[str, Any]) -> None:
        packet = body.get("packet") if body.get("packet") is not None else body.get("handoff_state")
        if not isinstance(packet, dict) or not packet.get("original_text"):
            raise APIError(HTTPStatus.BAD_REQUEST, "`packet` (or `handoff_state`) must be a prepared handoff packet object.")

        llm_reply = body.get("llm_response_text")
        if llm_reply is None:
            llm_reply = body.get("pasted_output")
        if llm_reply is None:
            llm_reply = body.get("response_text")
        if not isinstance(llm_reply, str) or not llm_reply.strip():
            raise APIError(HTTPStatus.BAD_REQUEST, "`llm_response_text` (or `pasted_output`) must be a non-empty string.")

        try:
            from prose_humanizer.rewriter import verify_handoff_output
        except ImportError as exc:
            raise APIError(HTTPStatus.SERVICE_UNAVAILABLE, f"Rewriter backend module is not available: {exc}") from exc

        try:
            res = verify_handoff_output(packet, llm_reply)
        except ValueError as exc:
            raise APIError(HTTPStatus.BAD_REQUEST, str(exc)) from exc

        safe_res = _strip_secrets(dict(res))
        if _parse_bool(body.get("save_history"), False):
            store = self.server.get_history_store()
            orig_txt = str(packet.get("original_text") or "")
            title = str(body.get("title") or "").strip() or _auto_title("Agent Handoff", orig_txt)
            before_det = safe_res.get("before_detect") or {}
            after_det = safe_res.get("after_detect") or {}
            saved = store.save_entry(
                title=title,
                tool="humanize",
                input_text=orig_txt,
                output_text=str(safe_res.get("humanized_text") or ""),
                metadata=_strip_secrets({
                    "provider": "agent_handoff",
                    "model": "external_llm_verified",
                    "settings": safe_res.get("settings"),
                    "before_score_0_100": before_det.get("score_0_100"),
                    "after_score_0_100": after_det.get("score_0_100"),
                    "risk_delta": safe_res.get("risk_delta"),
                    "preservation_report": safe_res.get("preservation_report"),
                }),
            )
            safe_res["history_entry_id"] = _extract_entry_id(saved)

        self._send_json(HTTPStatus.OK, safe_res)

    def _handle_docx_extract(self, body: dict[str, Any]) -> None:
        raw_b64 = body.get("content_base64")
        if not isinstance(raw_b64, str) or not raw_b64.strip():
            raise APIError(HTTPStatus.BAD_REQUEST, "`content_base64` must be a non-empty base64 string.")

        payload_bytes = _decode_base64_payload(raw_b64)
        if not payload_bytes.startswith(b"PK"):
            raise APIError(HTTPStatus.BAD_REQUEST, "Uploaded payload is not a valid `.docx` ZIP archive.")

        safe_name = _safe_filename(str(body.get("filename") or "manuscript.docx"), default="manuscript.docx")
        if not safe_name.lower().endswith(".docx"):
            safe_name += ".docx"

        try:
            from prose_humanizer.docx_io import read_docx_structure
        except ImportError as exc:
            raise APIError(HTTPStatus.SERVICE_UNAVAILABLE, f"DOCX I/O backend module is not available: {exc}") from exc

        with tempfile.TemporaryDirectory(prefix="prose_humanizer_docx_") as tmp_dir:
            docx_path = Path(tmp_dir) / safe_name
            docx_path.write_bytes(payload_bytes)
            try:
                struct = read_docx_structure(docx_path)
            except (zipfile.BadZipFile, KeyError, ET.ParseError, OSError) as exc:
                raise APIError(HTTPStatus.BAD_REQUEST, f"Failed to read `.docx` structure: {exc}") from exc

        paragraphs = struct.get("paragraphs") or []
        non_empty = [p for p in paragraphs if str(p.get("text") or "").strip()]
        extracted_text = "\n\n".join(str(p["text"]).strip() for p in non_empty)
        editable_indices = [
            int(p["para_index"])
            for p in non_empty
            if not bool(p.get("is_heading"))
        ]

        self._send_json(
            HTTPStatus.OK,
            {
                "ok": True,
                "filename": safe_name,
                "text": extracted_text,
                "paragraphs": paragraphs,
                "paragraph_count": len(paragraphs),
                "non_empty_paragraph_count": len(non_empty),
                "editable_paragraph_indices": editable_indices,
                "table_count": len(struct.get("table_digests") or []),
                "omath_count": len(struct.get("omath_digests") or []),
            },
        )

    def _handle_docx_export(self, body: dict[str, Any]) -> None:
        text = body.get("text")
        raw_paras = body.get("paragraphs")
        if isinstance(text, str) and text.strip():
            edited_paras = [p.strip() for p in re.split(r"\n\s*\n+", text.strip()) if p.strip()]
        elif isinstance(raw_paras, list) and any(str(p).strip() for p in raw_paras):
            edited_paras = [str(p).strip() for p in raw_paras if str(p).strip()]
        else:
            raise APIError(HTTPStatus.BAD_REQUEST, "Provide non-empty `text` or `paragraphs` to export `.docx`.")

        safe_name = _safe_filename(str(body.get("filename") or "humanized_output.docx"), default="humanized_output.docx")
        if not safe_name.lower().endswith(".docx"):
            safe_name = Path(safe_name).stem + ".docx"

        base_b64 = body.get("original_docx_base64")
        if base_b64 is None:
            base_b64 = body.get("base_docx_base64")

        try:
            from prose_humanizer.docx_io import (
                create_minimal_docx,
                patch_docx_paragraphs,
                read_docx_structure,
            )
        except ImportError as exc:
            raise APIError(HTTPStatus.SERVICE_UNAVAILABLE, f"DOCX I/O backend module is not available: {exc}") from exc

        patched_info: dict[str, Any] | None = None
        export_mode = "created_minimal"

        with tempfile.TemporaryDirectory(prefix="prose_humanizer_docx_out_") as tmp_dir:
            tmp_root = Path(tmp_dir)
            out_path = tmp_root / safe_name

            if isinstance(base_b64, str) and base_b64.strip():
                orig_bytes = _decode_base64_payload(base_b64)
                if not orig_bytes.startswith(b"PK"):
                    raise APIError(HTTPStatus.BAD_REQUEST, "`original_docx_base64` is not a valid `.docx` archive.")
                orig_path = tmp_root / "original_input.docx"
                orig_path.write_bytes(orig_bytes)
                try:
                    struct = read_docx_structure(orig_path)
                except (zipfile.BadZipFile, KeyError, ET.ParseError, OSError) as exc:
                    raise APIError(HTTPStatus.BAD_REQUEST, f"Failed to parse base `.docx`: {exc}") from exc

                explicit_repl = body.get("replacements_by_para_index")
                replacements: dict[int, str] = {}
                if isinstance(explicit_repl, dict):
                    for k, v in explicit_repl.items():
                        try:
                            replacements[int(k)] = str(v)
                        except (TypeError, ValueError) as exc:
                            raise APIError(HTTPStatus.BAD_REQUEST, "Invalid paragraph index in `replacements_by_para_index`.") from exc
                else:
                    all_paras = struct.get("paragraphs") or []
                    non_empty = [p for p in all_paras if str(p.get("text") or "").strip()]
                    body_only = [p for p in non_empty if not bool(p.get("is_heading"))]
                    if len(edited_paras) == len(non_empty):
                        targets = non_empty
                    elif body_only and len(edited_paras) == len(body_only):
                        targets = body_only
                    else:
                        targets = non_empty or all_paras

                    if targets:
                        n_t = len(targets)
                        for idx_t, target_p in enumerate(targets):
                            if idx_t >= len(edited_paras):
                                break
                            if idx_t == n_t - 1 and len(edited_paras) > n_t:
                                new_val = "\n".join(edited_paras[idx_t:])
                            else:
                                new_val = edited_paras[idx_t]
                            if new_val != str(target_p.get("text") or "").strip():
                                replacements[int(target_p["para_index"])] = new_val

                try:
                    patched_info = patch_docx_paragraphs(orig_path, out_path, replacements)
                except (zipfile.BadZipFile, KeyError, ET.ParseError, OSError) as exc:
                    raise APIError(HTTPStatus.BAD_REQUEST, f"Failed to patch `.docx`: {exc}") from exc
                export_mode = "patched_original"
            else:
                create_minimal_docx(out_path, edited_paras)

            out_bytes = out_path.read_bytes()

        self._send_json(
            HTTPStatus.OK,
            {
                "ok": True,
                "filename": safe_name,
                "content_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                "content_base64": base64.b64encode(out_bytes).decode("ascii"),
                "byte_size": len(out_bytes),
                "mode": export_mode,
                "paragraph_count": len(edited_paras),
                "patched_info": patched_info,
            },
        )

    def _handle_similarity(self, body: dict[str, Any]) -> None:
        text = body.get("text")
        if not isinstance(text, str) or not text.strip():
            raise APIError(HTTPStatus.BAD_REQUEST, "`text` must be a non-empty string.")
        try:
            from prose_humanizer.grammar_and_similarity import check_similarity
        except ImportError as exc:
            raise APIError(
                HTTPStatus.SERVICE_UNAVAILABLE,
                f"Similarity backend module is not available: {exc}",
            ) from exc

        references = body.get("references")
        if references is not None and not isinstance(references, list):
            raise APIError(HTTPStatus.BAD_REQUEST, "`references` must be a list of texts or objects.")
        turnitin_map = body.get("turnitin_map")
        if turnitin_map is not None and not isinstance(turnitin_map, dict):
            raise APIError(HTTPStatus.BAD_REQUEST, "`turnitin_map` must be a JSON object.")
        shingle_size = _clamp_int(body.get("shingle_size"), 5, 3, 12)

        res = dict(
            check_similarity(
                text,
                references=references,
                turnitin_map=turnitin_map,
                shingle_size=shingle_size,
            )
        )
        res["ok"] = True

        if _parse_bool(body.get("save_history"), False):
            store = self.server.get_history_store()
            title = str(body.get("title") or "").strip() or _auto_title("Similarity", text)
            saved = store.save_entry(
                title=title,
                tool="similarity",
                input_text=text,
                output_text="",
                metadata={
                    "originality_score_0_100": res.get("originality_score_0_100"),
                    "similarity_pct": res.get("similarity_pct"),
                    "shingle_size": shingle_size,
                    "reference_count": len(references) if references else 0,
                },
            )
            res["history_entry_id"] = _extract_entry_id(saved)

        self._send_json(HTTPStatus.OK, res)

    def _handle_batch(self, body: dict[str, Any]) -> None:
        raw_items = body.get("items")
        if not isinstance(raw_items, list) or len(raw_items) == 0:
            raise APIError(HTTPStatus.BAD_REQUEST, "`items` must be a non-empty list.")
        try:
            from prose_humanizer.batch import run_batch
        except ImportError as exc:
            raise APIError(
                HTTPStatus.SERVICE_UNAVAILABLE,
                f"Batch backend module is not available: {exc}",
            ) from exc

        operation = str(body.get("operation") or "humanize").strip().lower()
        if operation not in ("humanize", "detect", "grammar", "similarity"):
            raise APIError(
                HTTPStatus.BAD_REQUEST,
                "`operation` must be one of: humanize, detect, grammar, similarity.",
            )
        defaults = body.get("defaults")
        if defaults is not None and not isinstance(defaults, dict):
            raise APIError(HTTPStatus.BAD_REQUEST, "`defaults` must be a JSON object.")
        max_workers = _clamp_int(body.get("max_workers"), 4, 1, 8)

        items: list[dict[str, Any]] = []
        for idx, item in enumerate(raw_items, start=1):
            if isinstance(item, str):
                items.append({"id": f"item_{idx:03d}", "text": item})
            elif isinstance(item, dict):
                copy_item = dict(item)
                copy_item.setdefault("id", f"item_{idx:03d}")
                items.append(copy_item)
            else:
                raise APIError(HTTPStatus.BAD_REQUEST, f"Batch item #{idx} must be a string or object.")

        res = _strip_secrets(
            dict(
                run_batch(
                    items,
                    operation=operation,
                    defaults=defaults,
                    max_workers=max_workers,
                )
            )
        )
        res.setdefault("ok", True)

        if _parse_bool(body.get("save_history"), False):
            store = self.server.get_history_store()
            title = str(body.get("title") or "").strip() or f"Batch ({operation}, {len(items)} items)"
            saved = store.save_entry(
                title=title,
                tool="batch",
                input_text=f"{len(items)} items ({operation})",
                output_text="",
                metadata=_strip_secrets({
                    "operation": operation,
                    "item_count": len(items),
                    "succeeded": res.get("succeeded"),
                    "failed": res.get("failed"),
                }),
            )
            res["history_entry_id"] = _extract_entry_id(saved)

        self._send_json(HTTPStatus.OK, res)

    # ------------------------------------------------------------------
    # History CRUD routes
    # ------------------------------------------------------------------
    def _handle_history_list(self, query_string: str, *, head_only: bool = False) -> None:
        qs = parse_qs(query_string, keep_blank_values=True)
        q = (qs.get("q") or [""])[0].strip()
        tool_raw = (qs.get("tool") or [""])[0].strip()
        tool = tool_raw if tool_raw and tool_raw.lower() != "all" else None
        pinned_raw = (qs.get("pinned") or [""])[0].strip()
        pinned_only = _parse_bool(pinned_raw, False)
        limit = _clamp_int((qs.get("limit") or ["50"])[0], 50, 1, 200)

        store = self.server.get_history_store()
        entries = store.list_entries(
            query=q,
            tool=tool,
            pinned_only=pinned_only,
            limit=limit,
        )
        self._send_json(
            HTTPStatus.OK,
            {
                "ok": True,
                "entries": entries,
                "count": len(entries),
            },
            head_only=head_only,
        )

    def _handle_history_get(self, entry_id: str, *, head_only: bool = False) -> None:
        store = self.server.get_history_store()
        entry = store.get_entry(entry_id)
        if entry is None:
            raise APIError(HTTPStatus.NOT_FOUND, f"History entry `{entry_id}` not found.")
        self._send_json(
            HTTPStatus.OK,
            {
                "ok": True,
                "entry": entry,
            },
            head_only=head_only,
        )

    def _handle_history_patch(self, entry_id: str, body: dict[str, Any]) -> None:
        if "pinned" not in body or not isinstance(body["pinned"], bool):
            raise APIError(HTTPStatus.BAD_REQUEST, "PATCH requires boolean `pinned` field.")
        pinned = body["pinned"]
        store = self.server.get_history_store()
        updated = store.set_pinned(entry_id, pinned)
        if not updated:
            raise APIError(HTTPStatus.NOT_FOUND, f"History entry `{entry_id}` not found.")
        entry = store.get_entry(entry_id)
        self._send_json(
            HTTPStatus.OK,
            {
                "ok": True,
                "id": entry_id,
                "pinned": pinned,
                "entry": entry,
            },
        )

    def _handle_history_delete(self, entry_id: str) -> None:
        store = self.server.get_history_store()
        deleted = store.delete_entry(entry_id)
        if not deleted:
            raise APIError(HTTPStatus.NOT_FOUND, f"History entry `{entry_id}` not found.")
        self._send_json(
            HTTPStatus.OK,
            {
                "ok": True,
                "id": entry_id,
                "deleted": True,
            },
        )


def create_server(
    host: str = "127.0.0.1",
    port: int = 0,
    db_path: str | Path | None = None,
    *,
    quiet: bool = True,
) -> ThreadingHTTPServer:
    """Create and return a configured `ThreadingHTTPServer` bound to `host:port` (default `127.0.0.1:0`)."""
    return StudioHTTPServer(
        (host, int(port)),
        StudioRequestHandler,
        db_path=db_path,
        web_dir=WEB_DIR,
        max_body_bytes=MAX_BODY_BYTES,
        quiet=quiet,
    )


def serve_studio(
    host: str = "127.0.0.1",
    port: int = 8765,
    db_path: str | Path | None = None,
    open_browser: bool = False,
) -> None:
    """Launch the Academic Prose Humanizer Local Web Studio on `http://127.0.0.1:8765`."""
    server = create_server(host=host, port=port, db_path=db_path, quiet=False)
    actual_host, actual_port = server.server_address[:2]
    url = f"http://{actual_host}:{actual_port}/"
    print(f"Academic Prose Humanizer v{__version__} Studio listening on {url}")
    print("Press Ctrl+C to stop.")

    if open_browser:
        threading.Timer(0.35, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Academic Prose Humanizer Studio...")
    finally:
        server.shutdown()
        server.server_close()


__all__ = ["create_server", "serve_studio", "StudioHTTPServer", "StudioRequestHandler", "MAX_BODY_BYTES", "WEB_DIR"]
