"""Optional decoupled local CPU neural oracle backend (`gpt2` + `distilgpt2` + `fakespot-roberta`).

Strictly optional Channel 2 for `--mode hybrid` (capped at <=25% blend inside `detector.py`):
- Never a hard import in core stdlib modules.
- Auto-probes cached weights in `--hf-cache`, `PROSE_HUMANIZER_HF_CACHE`,
  `PROSE_HUMANIZER_NEURAL_CACHE_DIR`, `HF_HOME`, and `~/.cache/huggingface`.
- Runs either in-process (when current interpreter has `torch` + `transformers`) OR via an isolated
  JSON-over-stdin/stdout subprocess (`--python-ml` or `PROSE_HUMANIZER_PYTHON_ML`).
- Clean, guaranteed graceful fallback to `zero_ml` (`available: False`, zero crash) whenever torch,
  transformers, or cached weights are missing!
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any
from urllib.parse import urlparse
import urllib.request


DEFAULT_MODEL_IDS = {
    "scoring_lm": "gpt2",
    "sampling_lm": "distilgpt2",
    "classifier": "fakespot-ai/roberta-base-ai-text-detection-v1",
}

KNOWN_HF_CACHE_CANDIDATES = [
    Path.home() / ".cache" / "huggingface",
]

KNOWN_PYTHON_ML_CANDIDATES: list[Path] = []


def _cache_has_models(cache_root: Path) -> bool:
    """Return True if `cache_root` (or `cache_root/hub`) contains all 3 cached model directories."""
    hub = cache_root / "hub" if (cache_root / "hub").is_dir() else cache_root
    if not hub.is_dir():
        return False
    required = [
        "models--gpt2",
        "models--distilgpt2",
        "models--fakespot-ai--roberta-base-ai-text-detection-v1",
    ]
    return all((hub / d).is_dir() for d in required)


def resolve_hf_cache(explicit_cache: str | Path | None = None) -> Path | None:
    """Locate a valid offline HF cache directory containing the 3 local models (zero downloads)."""
    candidates: list[Path] = []
    if explicit_cache:
        p = Path(explicit_cache).expanduser()
        # Allow passing either `.../hf_cache` or `.../hf_cache/hub`
        candidates.append(p.parent if p.name == "hub" else p)
        candidates.append(p)
    for env_key in ("PROSE_HUMANIZER_HF_CACHE", "PROSE_HUMANIZER_NEURAL_CACHE_DIR", "HF_HOME"):
        val = os.environ.get(env_key, "").strip()
        if val:
            ep = Path(val).expanduser()
            candidates.append(ep.parent if ep.name == "hub" else ep)
            candidates.append(ep)
    candidates.extend(KNOWN_HF_CACHE_CANDIDATES)
    for cand in candidates:
        if _cache_has_models(cand):
            return cand.parent if cand.name == "hub" else cand
    return None


def resolve_python_ml(explicit_python: str | Path | None = None) -> Path | None:
    """Resolve an optional external Python runtime containing `torch` + `transformers`."""
    if explicit_python:
        p = Path(explicit_python).expanduser()
        return p if p.is_file() else None
    env_py = os.environ.get("PROSE_HUMANIZER_PYTHON_ML", "").strip()
    if env_py:
        p = Path(env_py).expanduser()
        if p.is_file():
            return p
    for cand in KNOWN_PYTHON_ML_CANDIDATES:
        if cand.is_file():
            return cand
    return None


def resolve_lm_endpoint(explicit_endpoint: str | None = None) -> str | None:
    """Resolve an optional local LM HTTP endpoint (`--lm-endpoint` / `PROSE_HUMANIZER_LM_ENDPOINT`).

    Strictly validates `http://` or `https://` scheme to block `file://` or arbitrary schemes.
    """
    raw = (explicit_endpoint or os.environ.get("PROSE_HUMANIZER_LM_ENDPOINT", "")).strip()
    if not raw:
        return None
    parsed = urlparse(raw)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return None
    return raw.rstrip("/")


def compute_perplexity_flatness_metrics(
    token_logprobs: list[float],
    sentence_token_spans: list[tuple[int, int]] | None = None,
    top10_flags: list[bool] | None = None,
    window_tokens: int = 16,
    window_stride: int = 4,
) -> dict[str, float]:
    """Compute V3.1 perplexity-burstiness and token-rank flatness signals from per-token log-probs.

    - `sent_ppl_cv`: coefficient of variation across sentence-level perplexities (low = AI flatness).
    - `local_ll_window_sd`: SD across rolling `window_tokens`-token mean log-prob windows (low = flat).
    - `top10_token_frac`: fraction of predicted tokens inside the LM top-10 candidate set (high = AI).
    """
    n = len(token_logprobs)
    if n == 0:
        return {"sent_ppl_cv": 0.0, "local_ll_window_sd": 0.0, "top10_token_frac": 0.0}

    # 1. Rolling 16-token local log-probability window SD
    if n >= window_tokens + window_stride:
        win_means = [
            sum(token_logprobs[i : i + window_tokens]) / window_tokens
            for i in range(0, n - window_tokens + 1, window_stride)
        ]
        if len(win_means) >= 2:
            mu_w = sum(win_means) / len(win_means)
            var_w = sum((x - mu_w) ** 2 for x in win_means) / (len(win_means) - 1)
            local_ll_window_sd = math.sqrt(max(0.0, var_w))
        else:
            local_ll_window_sd = 0.0
    elif n >= 2:
        mu_t = sum(token_logprobs) / n
        var_t = sum((x - mu_t) ** 2 for x in token_logprobs) / (n - 1)
        local_ll_window_sd = math.sqrt(max(0.0, var_t))
    else:
        local_ll_window_sd = 0.0

    # 2. Sentence-level perplexity CV
    sent_ppls: list[float] = []
    if sentence_token_spans:
        for lo, hi in sentence_token_spans:
            lo_c = max(0, int(lo))
            hi_c = min(n, int(hi))
            if hi_c - lo_c >= 4:
                mean_ll = sum(token_logprobs[lo_c:hi_c]) / (hi_c - lo_c)
                sent_ppls.append(math.exp(min(20.0, max(-20.0, -mean_ll))))
    if len(sent_ppls) >= 2:
        mu_p = sum(sent_ppls) / len(sent_ppls)
        var_p = sum((x - mu_p) ** 2 for x in sent_ppls) / (len(sent_ppls) - 1)
        sent_ppl_cv = math.sqrt(max(0.0, var_p)) / max(mu_p, 1e-6)
    else:
        sent_ppl_cv = 0.0

    # 3. Top-10 token fraction
    if top10_flags:
        top10_token_frac = sum(1 for f in top10_flags if f) / max(len(top10_flags), 1)
    else:
        # Fallback proxy when only logprobs are available (log(0.025) ~ -3.69)
        top10_token_frac = sum(1 for lp in token_logprobs if lp >= -3.5) / n

    return {
        "sent_ppl_cv": round(float(sent_ppl_cv), 5),
        "local_ll_window_sd": round(float(local_ll_window_sd), 5),
        "top10_token_frac": round(float(top10_token_frac), 5),
    }


def _split_simple_sentences(text: str) -> list[str]:
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])", text.strip()) if p.strip()]
    return parts or ([text.strip()] if text.strip() else [])


def _score_batch_lm_endpoint(
    texts: list[str],
    endpoint_url: str,
    model: str | None = None,
    timeout_s: int = 30,
) -> list[dict[str, float]]:
    """Query an optional local OpenAI-compat (`/v1/completions`) or Ollama (`/api/generate`) endpoint
    for per-token logprobs and compute V3.1 perplexity-flatness features (zero PyTorch required)."""
    parsed_url = urlparse(endpoint_url)
    if parsed_url.scheme.lower() not in {"http", "https"}:
        raise ValueError(f"Unsupported LM endpoint scheme: {parsed_url.scheme}")

    is_ollama_generate = parsed_url.path.rstrip("/").endswith("/api/generate")
    target_url = endpoint_url
    if not parsed_url.path or parsed_url.path == "/":
        target_url = f"{endpoint_url}/v1/completions"

    lm_model = model or os.environ.get("PROSE_HUMANIZER_LM_MODEL", "").strip() or "default"
    results: list[dict[str, float]] = []

    for text in texts:
        if is_ollama_generate:
            body = json.dumps({
                "model": lm_model,
                "prompt": text,
                "stream": False,
                "options": {"num_predict": 1, "temperature": 0.0},
                "logprobs": True,
                "top_logprobs": 10,
            }).encode("utf-8")
        else:
            body = json.dumps({
                "model": lm_model,
                "prompt": text,
                "max_tokens": 0,
                "echo": True,
                "logprobs": 10,
                "temperature": 0.0,
            }).encode("utf-8")

        req = urllib.request.Request(
            target_url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:  # noqa: S310
            data = json.loads(resp.read().decode("utf-8", errors="replace"))

        tok_lps: list[float] = []
        tok_strs: list[str] = []
        top10_flags: list[bool] = []
        entropies: list[float] = []

        if "choices" in data and data["choices"]:
            lp_obj = data["choices"][0].get("logprobs") or {}
            raw_lps = lp_obj.get("token_logprobs") or []
            raw_toks = lp_obj.get("tokens") or []
            raw_top = lp_obj.get("top_logprobs") or []
            for idx, lp in enumerate(raw_lps):
                if lp is None:
                    continue
                lpf = float(lp)
                tok_lps.append(lpf)
                tok_s = str(raw_toks[idx]) if idx < len(raw_toks) else ""
                tok_strs.append(tok_s)
                top_d = raw_top[idx] if idx < len(raw_top) and isinstance(raw_top[idx], dict) else None
                if top_d:
                    top10_flags.append(tok_s in top_d or lpf >= min(float(v) for v in top_d.values()))
                    probs = [math.exp(min(0.0, float(v))) for v in top_d.values()]
                    entropies.append(-sum(p * math.log(max(p, 1e-12)) for p in probs))
                else:
                    top10_flags.append(lpf >= -3.5)
        elif "logprobs" in data and isinstance(data["logprobs"], list):
            for entry in data["logprobs"]:
                if isinstance(entry, dict) and entry.get("logprob") is not None:
                    lpf = float(entry["logprob"])
                    tok_lps.append(lpf)
                    tok_strs.append(str(entry.get("token", "")))
                    top_list = entry.get("top_logprobs") or []
                    if isinstance(top_list, list) and top_list:
                        top_toks = {str(x.get("token", "")) for x in top_list if isinstance(x, dict)}
                        top10_flags.append(str(entry.get("token", "")) in top_toks)
                    else:
                        top10_flags.append(lpf >= -3.5)

        if not tok_lps:
            raise ValueError("LM endpoint response contained no token_logprobs")

        # Derive approximate sentence token spans from token strings ending with sentence punctuation
        sent_spans: list[tuple[int, int]] = []
        span_start = 0
        for idx, ts in enumerate(tok_strs):
            if re.search(r"[.!?][\"')\]]*\s*$", ts):
                sent_spans.append((span_start, idx + 1))
                span_start = idx + 1
        if span_start < len(tok_lps):
            sent_spans.append((span_start, len(tok_lps)))

        flat = compute_perplexity_flatness_metrics(
            tok_lps,
            sentence_token_spans=sent_spans,
            top10_flags=top10_flags or None,
        )
        mean_nll = -sum(tok_lps) / len(tok_lps)
        ent_mean = sum(entropies) / len(entropies) if entropies else mean_nll
        ent_sd = (
            math.sqrt(sum((x - ent_mean) ** 2 for x in entropies) / max(len(entropies) - 1, 1))
            if len(entropies) >= 2
            else flat["local_ll_window_sd"]
        )
        results.append({
            "fdg_cross_rate": 0.0,
            "bino_ratio": round(min(1.5, max(0.6, mean_nll / max(ent_mean, 0.5))), 5),
            "ent_gpt2": round(float(ent_mean), 5),
            "ent_sd_gpt2": round(float(ent_sd), 5),
            "fakespot_logit": 0.0,
            "sent_ppl_cv": flat["sent_ppl_cv"],
            "local_ll_window_sd": flat["local_ll_window_sd"],
            "top10_token_frac": flat["top10_token_frac"],
        })
    return results


def _in_process_torch_available() -> bool:
    try:
        import torch  # noqa: F401
        import transformers  # noqa: F401
        return True
    except Exception:
        return False


def _score_batch_in_process(texts: list[str], hf_cache: Path, max_len: int = 352) -> list[dict[str, float]]:
    """Compute the 5 exact neural features (`fdg_cross_rate`, `bino_ratio`, `ent_gpt2`,
    `ent_sd_gpt2`, `fakespot_logit`) in-process using local cached safetensors weights."""
    import math
    os.environ["HF_HOME"] = str(hf_cache)
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    os.environ["TRANSFORMERS_VERBOSITY"] = "error"

    import torch  # type: ignore[import-not-found]
    import torch.nn.functional as F  # type: ignore[import-not-found]
    from transformers import (  # type: ignore[import-not-found]
        AutoModelForCausalLM,
        AutoModelForSequenceClassification,
        AutoTokenizer,
    )

    torch.set_num_threads(max(1, min(6, os.cpu_count() or 4)))
    kw = {"local_files_only": True}
    tok_g2 = AutoTokenizer.from_pretrained(DEFAULT_MODEL_IDS["scoring_lm"], **kw)
    m_g2 = AutoModelForCausalLM.from_pretrained(DEFAULT_MODEL_IDS["scoring_lm"], **kw).eval()
    m_d2 = AutoModelForCausalLM.from_pretrained(DEFAULT_MODEL_IDS["sampling_lm"], **kw).eval()
    tok_rob = AutoTokenizer.from_pretrained(DEFAULT_MODEL_IDS["classifier"], **kw)
    m_rob = AutoModelForSequenceClassification.from_pretrained(DEFAULT_MODEL_IDS["classifier"], **kw).eval()

    id2l = getattr(m_rob.config, "id2label", {0: "Human", 1: "AI"})
    ai_idx = 1
    for k, v in id2l.items():
        if any(w in str(v).lower() for w in ("ai", "gpt", "machine", "fake")):
            ai_idx = int(k)
            break
    hum_idx = 1 - ai_idx

    results: list[dict[str, float]] = []
    with torch.no_grad():
        for text in texts:
            enc = tok_g2(text, return_tensors="pt", truncation=True, max_length=max_len)
            input_ids = enc["input_ids"]
            T = int(input_ids.shape[1])
            if T < 6:
                fdg_rate, bino, ent, ent_sd = 0.0, 1.07, 4.5, 2.0
                sent_ppl_cv, local_ll_window_sd, top10_token_frac = 0.0, 0.0, 0.0
            else:
                logits_p = m_g2(input_ids).logits[0, :-1, :].float()
                logits_q = m_d2(input_ids).logits[0, :-1, :].float()
                labels = input_ids[0, 1:].unsqueeze(-1)

                logp = F.log_softmax(logits_p, dim=-1)
                p_probs = logp.exp()
                logp_sq = logp.square()
                logq = F.log_softmax(logits_q, dim=-1)
                q_probs = logq.exp()

                ll_p_tok = logp.gather(-1, labels).squeeze(-1)
                mu_pp = (p_probs * logp).sum(-1)
                mu_pq = (q_probs * logp).sum(-1)
                var_pq = ((q_probs * logp_sq).sum(-1) - mu_pq.square()).clamp_min(1e-8)

                fdg_raw = ((ll_p_tok - mu_pq).sum() / var_pq.sum().sqrt()).item()
                fdg_rate = fdg_raw / math.sqrt(max(T - 1, 1))
                ll_p = ll_p_tok.mean().item()
                ent_tok = -mu_pp
                ent = ent_tok.mean().item()
                ent_sd = ent_tok.std().item() if len(ent_tok) > 1 else 0.0
                cross_ce = (-mu_pq).mean().item()
                bino = (-ll_p) / max(cross_ce, 1e-4)

                # V3.1 Perplexity-flatness & top-10 token concentration features
                top10_idx = torch.topk(logits_p, k=min(10, logits_p.shape[-1]), dim=-1).indices
                in_top10 = (top10_idx == labels).any(dim=-1).tolist()
                ll_list = [float(v) for v in ll_p_tok.tolist()]
                # Approximate sentence spans via decoded token boundaries
                sent_spans: list[tuple[int, int]] = []
                sp_start = 0
                tok_ids_pred = input_ids[0, 1:].tolist()
                for idx_t, tid in enumerate(tok_ids_pred):
                    piece = tok_g2.decode([tid])
                    if re.search(r"[.!?][\"')\]]*\s*$", piece):
                        sent_spans.append((sp_start, idx_t + 1))
                        sp_start = idx_t + 1
                if sp_start < len(ll_list):
                    sent_spans.append((sp_start, len(ll_list)))
                flat_m = compute_perplexity_flatness_metrics(
                    ll_list,
                    sentence_token_spans=sent_spans,
                    top10_flags=[bool(x) for x in in_top10],
                )
                sent_ppl_cv = flat_m["sent_ppl_cv"]
                local_ll_window_sd = flat_m["local_ll_window_sd"]
                top10_token_frac = flat_m["top10_token_frac"]

            renc = tok_rob(text, return_tensors="pt", truncation=True, max_length=max_len)
            rout = m_rob(**renc).logits[0].float()
            fakespot_logit = float((rout[ai_idx] - rout[hum_idx]).item())

            results.append({
                "fdg_cross_rate": round(float(fdg_rate), 5),
                "bino_ratio": round(float(bino), 5),
                "ent_gpt2": round(float(ent), 5),
                "ent_sd_gpt2": round(float(ent_sd), 5),
                "fakespot_logit": round(float(fakespot_logit), 5),
                "sent_ppl_cv": round(float(sent_ppl_cv), 5),
                "local_ll_window_sd": round(float(local_ll_window_sd), 5),
                "top10_token_frac": round(float(top10_token_frac), 5),
            })
    return results


_SUBPROCESS_WORKER_SCRIPT = r"""
import json, math, os, re, sys
payload = json.loads(sys.stdin.read())
os.environ["HF_HOME"] = payload["hf_cache"]
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["TOKENIZERS_PARALLELISM"] = "false"
os.environ["TRANSFORMERS_VERBOSITY"] = "error"

import torch
import torch.nn.functional as F
from transformers import AutoModelForCausalLM, AutoModelForSequenceClassification, AutoTokenizer

torch.set_num_threads(max(1, min(6, os.cpu_count() or 4)))
kw = {"local_files_only": True}
tok_g2 = AutoTokenizer.from_pretrained("gpt2", **kw)
m_g2 = AutoModelForCausalLM.from_pretrained("gpt2", **kw).eval()
m_d2 = AutoModelForCausalLM.from_pretrained("distilgpt2", **kw).eval()
tok_rob = AutoTokenizer.from_pretrained("fakespot-ai/roberta-base-ai-text-detection-v1", **kw)
m_rob = AutoModelForSequenceClassification.from_pretrained("fakespot-ai/roberta-base-ai-text-detection-v1", **kw).eval()

id2l = getattr(m_rob.config, "id2label", {0: "Human", 1: "AI"})
ai_idx = 1
for k, v in id2l.items():
    if any(w in str(v).lower() for w in ("ai", "gpt", "machine", "fake")):
        ai_idx = int(k)
        break
hum_idx = 1 - ai_idx
max_len = int(payload.get("max_len", 352))
out = []
with torch.no_grad():
    for text in payload["texts"]:
        enc = tok_g2(text, return_tensors="pt", truncation=True, max_length=max_len)
        input_ids = enc["input_ids"]
        T = int(input_ids.shape[1])
        if T < 6:
            fdg_rate, bino, ent, ent_sd = 0.0, 1.07, 4.5, 2.0
            sent_ppl_cv, local_ll_window_sd, top10_token_frac = 0.0, 0.0, 0.0
        else:
            logits_p = m_g2(input_ids).logits[0, :-1, :].float()
            logits_q = m_d2(input_ids).logits[0, :-1, :].float()
            labels = input_ids[0, 1:].unsqueeze(-1)
            logp = F.log_softmax(logits_p, dim=-1)
            p_probs = logp.exp()
            logp_sq = logp.square()
            logq = F.log_softmax(logits_q, dim=-1)
            q_probs = logq.exp()
            ll_p_tok = logp.gather(-1, labels).squeeze(-1)
            mu_pp = (p_probs * logp).sum(-1)
            mu_pq = (q_probs * logp).sum(-1)
            var_pq = ((q_probs * logp_sq).sum(-1) - mu_pq.square()).clamp_min(1e-8)
            fdg_raw = ((ll_p_tok - mu_pq).sum() / var_pq.sum().sqrt()).item()
            fdg_rate = fdg_raw / math.sqrt(max(T - 1, 1))
            ll_p = ll_p_tok.mean().item()
            ent_tok = -mu_pp
            ent = ent_tok.mean().item()
            ent_sd = ent_tok.std().item() if len(ent_tok) > 1 else 0.0
            cross_ce = (-mu_pq).mean().item()
            bino = (-ll_p) / max(cross_ce, 1e-4)

            top10_idx = torch.topk(logits_p, k=min(10, logits_p.shape[-1]), dim=-1).indices
            in_top10 = (top10_idx == labels).any(dim=-1).tolist()
            top10_token_frac = sum(1 for x in in_top10 if x) / max(len(in_top10), 1)
            ll_list = [float(v) for v in ll_p_tok.tolist()]
            n_ll = len(ll_list)
            if n_ll >= 20:
                wmeans = [sum(ll_list[i:i+16]) / 16.0 for i in range(0, n_ll - 15, 4)]
                mu_w = sum(wmeans) / len(wmeans)
                local_ll_window_sd = math.sqrt(sum((x - mu_w) ** 2 for x in wmeans) / max(len(wmeans) - 1, 1)) if len(wmeans) >= 2 else 0.0
            elif n_ll >= 2:
                mu_t = sum(ll_list) / n_ll
                local_ll_window_sd = math.sqrt(sum((x - mu_t) ** 2 for x in ll_list) / (n_ll - 1))
            else:
                local_ll_window_sd = 0.0
            sent_ppls = []
            sp_st = 0
            for idx_t, tid in enumerate(input_ids[0, 1:].tolist()):
                if re.search(r"[.!?][\"')\]]*\s*$", tok_g2.decode([tid])):
                    if idx_t + 1 - sp_st >= 4:
                        mll = sum(ll_list[sp_st:idx_t + 1]) / (idx_t + 1 - sp_st)
                        sent_ppls.append(math.exp(min(20.0, max(-20.0, -mll))))
                    sp_st = idx_t + 1
            if n_ll - sp_st >= 4:
                mll = sum(ll_list[sp_st:n_ll]) / (n_ll - sp_st)
                sent_ppls.append(math.exp(min(20.0, max(-20.0, -mll))))
            if len(sent_ppls) >= 2:
                mu_p = sum(sent_ppls) / len(sent_ppls)
                sent_ppl_cv = math.sqrt(sum((x - mu_p) ** 2 for x in sent_ppls) / (len(sent_ppls) - 1)) / max(mu_p, 1e-6)
            else:
                sent_ppl_cv = 0.0

        renc = tok_rob(text, return_tensors="pt", truncation=True, max_length=max_len)
        rout = m_rob(**renc).logits[0].float()
        fakespot_logit = float((rout[ai_idx] - rout[hum_idx]).item())
        out.append({
            "fdg_cross_rate": round(float(fdg_rate), 5),
            "bino_ratio": round(float(bino), 5),
            "ent_gpt2": round(float(ent), 5),
            "ent_sd_gpt2": round(float(ent_sd), 5),
            "fakespot_logit": round(float(fakespot_logit), 5),
            "sent_ppl_cv": round(float(sent_ppl_cv), 5),
            "local_ll_window_sd": round(float(local_ll_window_sd), 5),
            "top10_token_frac": round(float(top10_token_frac), 5),
        })
print(json.dumps({"ok": True, "features": out}))
"""


def _unavailable_response(
    backend: str,
    fallback_reason: str,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    warning = (
        f"WARNING: Local neural oracle unavailable ({fallback_reason}); "
        "falling back to zero_ml dual-channel detection without LM perplexity-flatness scoring."
    )
    out: dict[str, Any] = {
        "available": False,
        "backend": backend,
        "fallback_reason": fallback_reason,
        "neural_unavailable_warning": warning,
        "features": [],
    }
    if extra:
        out.update(extra)
    return out


def score_texts_neural(
    texts: list[str],
    hf_cache: str | Path | None = None,
    python_ml: str | Path | None = None,
    max_len: int = 352,
    timeout_s: int = 120,
    endpoint_url: str | None = None,
    lm_endpoint: str | None = None,
    lm_model: str | None = None,
) -> dict[str, Any]:
    """Score texts with the optional offline neural backend or local LM endpoint.

    Never raises on missing torch/transformers/cache/endpoint — returns `available: False` with
    a clear `fallback_reason` AND explicit `neural_unavailable_warning` so callers degrade cleanly.
    """
    if not texts:
        return _unavailable_response("none", "empty_input")

    # Optional zero-PyTorch local LM endpoint (`--lm-endpoint` / `endpoint_url` / `PROSE_HUMANIZER_LM_ENDPOINT`)
    raw_ep = endpoint_url or lm_endpoint
    resolved_ep = resolve_lm_endpoint(raw_ep)
    if raw_ep and resolved_ep is None:
        return _unavailable_response("lm_endpoint_invalid", "invalid_lm_endpoint_url")
    if resolved_ep is not None:
        try:
            feats = _score_batch_lm_endpoint(
                texts,
                resolved_ep,
                model=lm_model,
                timeout_s=min(timeout_s, 60),
            )
            return {
                "available": True,
                "backend": "lm_endpoint",
                "endpoint_url": resolved_ep,
                "neural_unavailable_warning": None,
                "features": feats,
            }
        except Exception as exc:
            # If caller explicitly passed an endpoint_url and no HF cache, report failure cleanly
            if resolve_hf_cache(hf_cache) is None:
                return _unavailable_response(
                    "lm_endpoint_failed",
                    f"lm_endpoint_error: {type(exc).__name__}: {exc}",
                    {"endpoint_url": resolved_ep},
                )

    resolved_cache = resolve_hf_cache(hf_cache)
    if resolved_cache is None:
        return _unavailable_response("none", "hf_cache_models_not_found_offline")

    # Prefer in-process if caller did not explicitly override python_ml and current Python has torch
    if python_ml is None and _in_process_torch_available():
        try:
            feats = _score_batch_in_process(texts, resolved_cache, max_len=max_len)
            return {
                "available": True,
                "backend": "in_process",
                "hf_cache": str(resolved_cache),
                "python_ml": sys.executable,
                "neural_unavailable_warning": None,
                "features": feats,
            }
        except Exception as exc:
            return _unavailable_response(
                "in_process_failed",
                f"in_process_error: {type(exc).__name__}: {exc}",
            )

    resolved_py = resolve_python_ml(python_ml)
    if resolved_py is None:
        return _unavailable_response("none", "torch_python_runtime_not_found")

    try:
        payload = json.dumps({"hf_cache": str(resolved_cache), "texts": texts, "max_len": max_len})
        proc = subprocess.run(
            [str(resolved_py), "-B", "-c", _SUBPROCESS_WORKER_SCRIPT],
            input=payload,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
            check=False,
        )
        if proc.returncode != 0:
            err_tail = (proc.stderr or proc.stdout or "").strip()[-300:]
            return _unavailable_response(
                "subprocess_failed",
                f"subprocess_rc={proc.returncode}: {err_tail}",
                {"python_ml": str(resolved_py)},
            )
        # Parse last JSON line in stdout (ignoring any stray library banners)
        lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
        parsed = json.loads(lines[-1])
        return {
            "available": True,
            "backend": "subprocess",
            "hf_cache": str(resolved_cache),
            "python_ml": str(resolved_py),
            "neural_unavailable_warning": None,
            "features": parsed["features"],
        }
    except Exception as exc:
        return _unavailable_response(
            "subprocess_exception",
            f"{type(exc).__name__}: {exc}",
            {"python_ml": str(resolved_py)},
        )
