"""Pluggable Rewrite Providers (100% pure Python stdlib, zero vendor lock-in).

Provides an offline-first, bring-your-own-LLM abstraction for span-level academic prose
humanization:
- `DeterministicOfflineProvider` (`deterministic_offline`): 100% air-gapped structural-lite
  humanizer operating strictly outside `⟦...⟧` sentinels (no API key or network required).
- `OllamaProvider` (`ollama`): Local Ollama `/api/chat` daemon.
- `OpenAICompatProvider` (`openai_compat`): LM Studio, vLLM, llama.cpp, OpenRouter, Together, Groq.
- `GeminiProvider` (`gemini`): Google Gemini REST `generateContent` API.
- `OpenAIProvider` (`openai`): OpenAI `/v1/chat/completions` API.
- `AnthropicProvider` (`anthropic`): Anthropic `/v1/messages` API.

Security invariant: raw API keys are NEVER logged, echoed, or serialized to disk or error strings.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
import json
import os
import re
import socket
from typing import Any
from urllib import error as urllib_error
from urllib import parse as urllib_parse
from urllib import request as urllib_request

from prose_humanizer.locks_and_freeze import SENTINEL_RE, split_sentences
from prose_humanizer.offline_decompressor import (
    _KOBAK_REPLACEMENTS,
    _PROTECTED_TECH_COMPOUNDS,
    _UK_TO_US_MAP,
    decompress_frozen_span,
    parse_profile_from_prompts,
)


def _redact_secret(msg: str, secret: str | None) -> str:
    if secret and len(secret) >= 4:
        return msg.replace(secret, "***REDACTED***")
    return msg


def _clean_llm_candidate(raw: str) -> str:
    """Strip accidental markdown fences or boilerplate labels returned by an LLM."""
    s = raw.strip()
    # Strip fenced code blocks if the whole reply is wrapped in ```...```
    m = re.fullmatch(r"```[a-zA-Z0-9_-]*\s*\n([\s\S]*?)\n```", s)
    if m:
        s = m.group(1).strip()
    # Strip common single-line LLM preambles
    s = re.sub(
        r"^(?:(?:Rewritten|Revised)(?:\s+(?:text|span|paragraph|passage))?|Output|Rewrite)\s*:\s*",
        "",
        s,
        flags=re.IGNORECASE,
    ).strip()
    # Strip matching wrapping quotes if entire passage was quoted
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ('"', "'"):
        inner = s[1:-1].strip()
        if inner and inner.count(s[0]) == 0:
            s = inner
    return s


def _validate_http_url(url: str) -> str:
    """Strictly allow only `http://` and `https://` provider endpoints (blocks `file://`, etc.)."""
    parsed = urllib_parse.urlsplit((url or "").strip())
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(
            f"Unsupported provider URL scheme '{scheme or 'none'}': "
            "only 'http://' and 'https://' endpoints are permitted."
        )
    return url


def _http_post_json(
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    timeout_sec: float,
    secret_to_redact: str | None = None,
) -> dict[str, Any]:
    """Perform a pure-stdlib JSON HTTP POST without ever leaking API keys in errors."""
    _validate_http_url(url)
    data = json.dumps(payload).encode("utf-8")
    req_headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "academic-prose-humanizer/2.0",
        **headers,
    }
    req = urllib_request.Request(url, data=data, headers=req_headers, method="POST")
    try:
        with urllib_request.urlopen(req, timeout=timeout_sec) as resp:
            raw_bytes = resp.read()
        return json.loads(raw_bytes.decode("utf-8", errors="replace"))
    except urllib_error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace")[:400]
        except Exception:
            pass
        safe_body = _redact_secret(body, secret_to_redact)
        raise RuntimeError(f"Provider HTTP {exc.code} from {url}: {safe_body}") from None
    except urllib_error.URLError as exc:
        safe_reason = _redact_secret(str(exc.reason), secret_to_redact)
        raise RuntimeError(f"Provider connection error for {url}: {safe_reason}") from None
    except Exception as exc:
        safe_msg = _redact_secret(str(exc), secret_to_redact)
        raise RuntimeError(f"Provider request failed: {type(exc).__name__}: {safe_msg}") from None


# ---------------------------------------------------------------------------
# Provider ABC & Implementations
# ---------------------------------------------------------------------------

class BaseRewriteProvider(ABC):
    """Abstract base class for pluggable span-level prose rewrite backends."""

    name: str
    model: str
    mode: str = "llm"

    def __init__(self, name: str, model: str, timeout_sec: float = 60.0) -> None:
        self.name = name
        self.model = model
        self.timeout_sec = float(timeout_sec)

    @abstractmethod
    def rewrite_span(
        self,
        frozen_span: str,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.7,
        n: int = 1,
    ) -> list[str]:
        """Generate `n` candidate rewrites for `frozen_span`, keeping `⟦...⟧` sentinels intact."""


class DeterministicOfflineProvider(BaseRewriteProvider):
    """100% air-gapped, zero-API-key 6-operator academic structural decompressor (`mode="structural_lite_offline"`).

    Delegates directly to `offline_decompressor.decompress_frozen_span(...)`, executing
    grammar-safe analytic noun-stack unpacking (OP-1), clause fronting/de-fronting and
    antithesis/tricolon restructuring (OP-2/OP-5), controlled academic active/passive
    voice rebalancing (OP-3), sentence-length burstiness shaping (OP-4), and anti-spin,
    Kobak/WP:AISIGNS, contraction, spelling, and casing hygiene (OP-6) strictly outside
    `⟦...⟧` sentinels across the full `Readability x Purpose x Strength` matrix.
    """

    mode: str = "structural_lite_offline"

    def __init__(self, model: str | None = None, timeout_sec: float = 60.0) -> None:
        super().__init__(
            name="deterministic_offline",
            model=model or "structural-decompressor-v2.1",
            timeout_sec=timeout_sec,
        )

    def rewrite_span(
        self,
        frozen_span: str,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.7,
        n: int = 1,
        readability: str | None = None,
        purpose: str | None = None,
        strength: str | None = None,
        voice_policy: str | None = None,
        sentinel_map: dict[str, str] | None = None,
        prescriptions: list[dict[str, Any]] | None = None,
        return_metadata: bool = False,
    ) -> list[str] | list[dict[str, Any]]:
        inferred = parse_profile_from_prompts(system_prompt, user_prompt, temperature=temperature)
        return decompress_frozen_span(
            frozen_span,
            readability=readability or inferred.readability,
            purpose=purpose or inferred.purpose,
            strength=strength or inferred.strength,
            voice_policy=voice_policy or inferred.voice_policy,
            n=n,
            temperature=temperature,
            sentinel_map=sentinel_map,
            prescriptions=prescriptions,
            return_metadata=return_metadata,
        )


class OllamaProvider(BaseRewriteProvider):
    """Local Ollama provider (`POST /api/chat`)."""

    def __init__(
        self,
        model: str | None = None,
        base_url: str | None = None,
        timeout_sec: float = 60.0,
    ) -> None:
        resolved_model = model or os.environ.get("OLLAMA_MODEL") or "llama3.1:8b"
        resolved_host = _validate_http_url(
            (base_url or os.environ.get("OLLAMA_HOST") or "http://127.0.0.1:11434").rstrip("/")
        )
        super().__init__(name="ollama", model=resolved_model, timeout_sec=timeout_sec)
        self.base_url = resolved_host

    def rewrite_span(
        self,
        frozen_span: str,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.7,
        n: int = 1,
    ) -> list[str]:
        del frozen_span  # Already embedded in user_prompt
        url = self.base_url if self.base_url.endswith("/api/chat") else f"{self.base_url}/api/chat"
        outputs: list[str] = []
        for i in range(max(1, int(n))):
            temp = min(1.0, max(0.0, float(temperature) + 0.06 * i))
            payload = {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "stream": False,
                "options": {"temperature": temp},
            }
            resp = _http_post_json(url, payload, {}, self.timeout_sec)
            msg = resp.get("message") or {}
            content = str(msg.get("content") or resp.get("response") or "")
            if content.strip():
                outputs.append(_clean_llm_candidate(content))
        return outputs


class OpenAICompatProvider(BaseRewriteProvider):
    """OpenAI-compatible `/v1/chat/completions` provider (LM Studio, vLLM, llama.cpp, OpenRouter, Together, Groq)."""

    def __init__(
        self,
        model: str | None = None,
        base_url: str | None = None,
        api_key: str | None = None,
        timeout_sec: float = 60.0,
    ) -> None:
        resolved_model = model or os.environ.get("OPENAI_COMPAT_MODEL") or "local-model"
        resolved_url = _validate_http_url(
            (
                base_url
                or os.environ.get("OPENAI_COMPAT_BASE_URL")
                or "http://127.0.0.1:1234/v1"
            ).rstrip("/")
        )
        super().__init__(name="openai_compat", model=resolved_model, timeout_sec=timeout_sec)
        self.base_url = resolved_url
        self._api_key = api_key if api_key is not None else os.environ.get("OPENAI_COMPAT_API_KEY", "")

    def _endpoint(self) -> str:
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        if re.search(r"/v\d+(?:beta)?(?:/openai)?$", self.base_url):
            return f"{self.base_url}/chat/completions"
        return f"{self.base_url}/v1/chat/completions"

    def rewrite_span(
        self,
        frozen_span: str,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.7,
        n: int = 1,
    ) -> list[str]:
        del frozen_span
        url = self._endpoint()
        headers: dict[str, str] = {}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"

        outputs: list[str] = []
        target_n = max(1, int(n))
        for i in range(target_n):
            temp = min(1.0, max(0.0, float(temperature) + 0.06 * i))
            payload = {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": temp,
            }
            resp = _http_post_json(url, payload, headers, self.timeout_sec, secret_to_redact=self._api_key)
            for choice in resp.get("choices", []):
                content = str((choice.get("message") or {}).get("content") or "")
                if content.strip():
                    outputs.append(_clean_llm_candidate(content))
                    if len(outputs) >= target_n:
                        return outputs
        return outputs


class OpenAIProvider(BaseRewriteProvider):
    """Official OpenAI `/v1/chat/completions` provider (`OPENAI_API_KEY`)."""

    def __init__(
        self,
        model: str | None = None,
        base_url: str | None = None,
        api_key: str | None = None,
        timeout_sec: float = 60.0,
    ) -> None:
        resolved_model = model or os.environ.get("OPENAI_MODEL") or "gpt-4o-mini"
        resolved_url = _validate_http_url(
            (base_url or os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
        )
        super().__init__(name="openai", model=resolved_model, timeout_sec=timeout_sec)
        self.base_url = resolved_url
        self._api_key = api_key if api_key is not None else os.environ.get("OPENAI_API_KEY", "")

    def rewrite_span(
        self,
        frozen_span: str,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.7,
        n: int = 1,
    ) -> list[str]:
        del frozen_span
        if not self._api_key:
            raise RuntimeError("OpenAI API key is not configured. Set OPENAI_API_KEY or pass api_key.")
        url = self.base_url if self.base_url.endswith("/chat/completions") else f"{self.base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {self._api_key}"}
        target_n = max(1, int(n))
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": min(1.0, max(0.0, float(temperature))),
            "n": target_n,
        }
        resp = _http_post_json(url, payload, headers, self.timeout_sec, secret_to_redact=self._api_key)
        outputs: list[str] = []
        for choice in resp.get("choices", []):
            content = str((choice.get("message") or {}).get("content") or "")
            if content.strip():
                outputs.append(_clean_llm_candidate(content))
        return outputs


class GeminiProvider(BaseRewriteProvider):
    """Google Gemini REST `generateContent` provider (`GEMINI_API_KEY`)."""

    def __init__(
        self,
        model: str | None = None,
        base_url: str | None = None,
        api_key: str | None = None,
        timeout_sec: float = 60.0,
    ) -> None:
        resolved_model = model or os.environ.get("GEMINI_MODEL") or "gemini-2.5-flash"
        resolved_url = _validate_http_url(
            (
                base_url
                or os.environ.get("GEMINI_BASE_URL")
                or "https://generativelanguage.googleapis.com/v1beta"
            ).rstrip("/")
        )
        super().__init__(name="gemini", model=resolved_model, timeout_sec=timeout_sec)
        self.base_url = resolved_url
        self._api_key = api_key if api_key is not None else os.environ.get("GEMINI_API_KEY", "")

    def rewrite_span(
        self,
        frozen_span: str,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.7,
        n: int = 1,
    ) -> list[str]:
        del frozen_span
        if not self._api_key:
            raise RuntimeError("Gemini API key is not configured. Set GEMINI_API_KEY or pass api_key.")
        url = f"{self.base_url}/models/{self.model}:generateContent"
        headers = {"x-goog-api-key": self._api_key}
        outputs: list[str] = []
        for i in range(max(1, int(n))):
            temp = min(1.0, max(0.0, float(temperature) + 0.06 * i))
            payload = {
                "system_instruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                "generationConfig": {"temperature": temp},
            }
            resp = _http_post_json(url, payload, headers, self.timeout_sec, secret_to_redact=self._api_key)
            for cand in resp.get("candidates", []):
                parts = (cand.get("content") or {}).get("parts") or []
                txt = "".join(str(p.get("text", "")) for p in parts)
                if txt.strip():
                    outputs.append(_clean_llm_candidate(txt))
                    break
        return outputs


class AnthropicProvider(BaseRewriteProvider):
    """Anthropic `/v1/messages` provider (`ANTHROPIC_API_KEY`)."""

    def __init__(
        self,
        model: str | None = None,
        base_url: str | None = None,
        api_key: str | None = None,
        timeout_sec: float = 60.0,
    ) -> None:
        resolved_model = model or os.environ.get("ANTHROPIC_MODEL") or "claude-3-5-sonnet-latest"
        resolved_url = _validate_http_url(
            (base_url or os.environ.get("ANTHROPIC_BASE_URL") or "https://api.anthropic.com").rstrip("/")
        )
        super().__init__(name="anthropic", model=resolved_model, timeout_sec=timeout_sec)
        self.base_url = resolved_url
        self._api_key = api_key if api_key is not None else os.environ.get("ANTHROPIC_API_KEY", "")

    def rewrite_span(
        self,
        frozen_span: str,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.7,
        n: int = 1,
    ) -> list[str]:
        del frozen_span
        if not self._api_key:
            raise RuntimeError("Anthropic API key is not configured. Set ANTHROPIC_API_KEY or pass api_key.")
        url = self.base_url if self.base_url.endswith("/v1/messages") else f"{self.base_url}/v1/messages"
        headers = {
            "x-api-key": self._api_key,
            "anthropic-version": "2023-06-01",
        }
        outputs: list[str] = []
        for i in range(max(1, int(n))):
            temp = min(1.0, max(0.0, float(temperature) + 0.06 * i))
            payload = {
                "model": self.model,
                "max_tokens": 2048,
                "temperature": temp,
                "system": system_prompt,
                "messages": [{"role": "user", "content": user_prompt}],
            }
            resp = _http_post_json(url, payload, headers, self.timeout_sec, secret_to_redact=self._api_key)
            blocks = resp.get("content") or []
            txt = "".join(str(b.get("text", "")) for b in blocks if b.get("type") == "text")
            if txt.strip():
                outputs.append(_clean_llm_candidate(txt))
        return outputs


# ---------------------------------------------------------------------------
# Provider Discovery & Factory
# ---------------------------------------------------------------------------

def _is_local_port_open(host: str, port: int, timeout_sec: float = 0.05) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout_sec):
            return True
    except OSError:
        return False


def list_providers() -> list[dict[str, Any]]:
    """Return metadata & configuration status for all built-in rewrite providers."""
    ollama_configured = bool(os.environ.get("OLLAMA_HOST") or os.environ.get("OLLAMA_MODEL"))
    if not ollama_configured:
        ollama_configured = _is_local_port_open("127.0.0.1", 11434, timeout_sec=0.05)

    return [
        {
            "id": "deterministic_offline",
            "label": "Offline Structural Decompressor (No API Key)",
            "kind": "offline",
            "configured": True,
            "env_var": "",
            "default_model": "structural-decompressor-v2.1",
            "notes": (
                "100% air-gapped 6-operator academic structural decompressor (OP-1 analytic noun-stack "
                "unpacking, OP-2/OP-5 clause fronting & antithesis decomposition, OP-3 controlled academic "
                "voice rebalancing, OP-4 burstiness shaping, OP-6 anti-spin/Kobak/spelling/casing hygiene) "
                "with full Readability x Purpose x Strength differentiation and multi-draft strategies."
            ),
        },
        {
            "id": "ollama",
            "label": "Ollama (Local LLM)",
            "kind": "local_llm",
            "configured": ollama_configured,
            "env_var": "OLLAMA_HOST",
            "default_model": os.environ.get("OLLAMA_MODEL") or "llama3.1:8b",
            "notes": "Private local inference via Ollama (/api/chat, default http://127.0.0.1:11434).",
        },
        {
            "id": "openai_compat",
            "label": "OpenAI-Compatible (LM Studio / vLLM / OpenRouter)",
            "kind": "local_llm",
            "configured": bool(os.environ.get("OPENAI_COMPAT_BASE_URL") or os.environ.get("OPENAI_COMPAT_API_KEY")),
            "env_var": "OPENAI_COMPAT_BASE_URL",
            "default_model": os.environ.get("OPENAI_COMPAT_MODEL") or "local-model",
            "notes": "Works with LM Studio, vLLM, llama.cpp server, OpenRouter, Together, and Groq.",
        },
        {
            "id": "gemini",
            "label": "Google Gemini",
            "kind": "cloud_llm",
            "configured": bool(os.environ.get("GEMINI_API_KEY")),
            "env_var": "GEMINI_API_KEY",
            "default_model": os.environ.get("GEMINI_MODEL") or "gemini-2.5-flash",
            "notes": "Gemini REST generateContent API using x-goog-api-key header (key never stored).",
        },
        {
            "id": "openai",
            "label": "OpenAI",
            "kind": "cloud_llm",
            "configured": bool(os.environ.get("OPENAI_API_KEY")),
            "env_var": "OPENAI_API_KEY",
            "default_model": os.environ.get("OPENAI_MODEL") or "gpt-4o-mini",
            "notes": "OpenAI /v1/chat/completions API (key kept strictly in-memory / env var).",
        },
        {
            "id": "anthropic",
            "label": "Anthropic Claude",
            "kind": "cloud_llm",
            "configured": bool(os.environ.get("ANTHROPIC_API_KEY")),
            "env_var": "ANTHROPIC_API_KEY",
            "default_model": os.environ.get("ANTHROPIC_MODEL") or "claude-3-5-sonnet-latest",
            "notes": "Anthropic /v1/messages API (key kept strictly in-memory / env var).",
        },
    ]


_PROVIDER_ALIASES: dict[str, str] = {
    "deterministic_offline": "deterministic_offline",
    "offline": "deterministic_offline",
    "structural_lite": "deterministic_offline",
    "ollama": "ollama",
    "openai_compat": "openai_compat",
    "openai-compat": "openai_compat",
    "lmstudio": "openai_compat",
    "vllm": "openai_compat",
    "openrouter": "openai_compat",
    "together": "openai_compat",
    "groq": "openai_compat",
    "gemini": "gemini",
    "google": "gemini",
    "openai": "openai",
    "anthropic": "anthropic",
    "claude": "anthropic",
}


def create_provider(
    provider_name: str = "deterministic_offline",
    model: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    timeout_sec: float = 60.0,
) -> BaseRewriteProvider:
    """Instantiate a rewrite provider by canonical ID or common alias."""
    key = _PROVIDER_ALIASES.get((provider_name or "deterministic_offline").strip().lower())
    if key == "deterministic_offline":
        return DeterministicOfflineProvider(model=model, timeout_sec=timeout_sec)
    if key == "ollama":
        return OllamaProvider(model=model, base_url=base_url, timeout_sec=timeout_sec)
    if key == "openai_compat":
        return OpenAICompatProvider(model=model, base_url=base_url, api_key=api_key, timeout_sec=timeout_sec)
    if key == "gemini":
        return GeminiProvider(model=model, base_url=base_url, api_key=api_key, timeout_sec=timeout_sec)
    if key == "openai":
        return OpenAIProvider(model=model, base_url=base_url, api_key=api_key, timeout_sec=timeout_sec)
    if key == "anthropic":
        return AnthropicProvider(model=model, base_url=base_url, api_key=api_key, timeout_sec=timeout_sec)
    raise ValueError(
        f"Unknown provider '{provider_name}'. Supported providers: "
        "deterministic_offline, ollama, openai_compat, gemini, openai, anthropic."
    )


__all__ = [
    "BaseRewriteProvider",
    "DeterministicOfflineProvider",
    "OllamaProvider",
    "OpenAICompatProvider",
    "GeminiProvider",
    "OpenAIProvider",
    "AnthropicProvider",
    "list_providers",
    "create_provider",
]
