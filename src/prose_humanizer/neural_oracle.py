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
import os
from pathlib import Path
import subprocess
import sys
from typing import Any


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

            renc = tok_rob(text, return_tensors="pt", truncation=True, max_length=max_len)
            rout = m_rob(**renc).logits[0].float()
            fakespot_logit = float((rout[ai_idx] - rout[hum_idx]).item())

            results.append({
                "fdg_cross_rate": round(float(fdg_rate), 5),
                "bino_ratio": round(float(bino), 5),
                "ent_gpt2": round(float(ent), 5),
                "ent_sd_gpt2": round(float(ent_sd), 5),
                "fakespot_logit": round(float(fakespot_logit), 5),
            })
    return results


_SUBPROCESS_WORKER_SCRIPT = r"""
import json, math, os, sys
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
        renc = tok_rob(text, return_tensors="pt", truncation=True, max_length=max_len)
        rout = m_rob(**renc).logits[0].float()
        fakespot_logit = float((rout[ai_idx] - rout[hum_idx]).item())
        out.append({
            "fdg_cross_rate": round(float(fdg_rate), 5),
            "bino_ratio": round(float(bino), 5),
            "ent_gpt2": round(float(ent), 5),
            "ent_sd_gpt2": round(float(ent_sd), 5),
            "fakespot_logit": round(float(fakespot_logit), 5),
        })
print(json.dumps({"ok": True, "features": out}))
"""


def score_texts_neural(
    texts: list[str],
    hf_cache: str | Path | None = None,
    python_ml: str | Path | None = None,
    max_len: int = 352,
    timeout_s: int = 120,
) -> dict[str, Any]:
    """Score texts with the optional offline neural backend.

    Never raises on missing torch/transformers/cache — returns `available: False` with
    a clear diagnostic `fallback_reason` so callers seamlessly degrade to `zero_ml`.
    """
    if not texts:
        return {"available": False, "backend": "none", "fallback_reason": "empty_input", "features": []}

    resolved_cache = resolve_hf_cache(hf_cache)
    if resolved_cache is None:
        return {
            "available": False,
            "backend": "none",
            "fallback_reason": "hf_cache_models_not_found_offline",
            "features": [],
        }

    # Prefer in-process if caller did not explicitly override python_ml and current Python has torch
    if python_ml is None and _in_process_torch_available():
        try:
            feats = _score_batch_in_process(texts, resolved_cache, max_len=max_len)
            return {
                "available": True,
                "backend": "in_process",
                "hf_cache": str(resolved_cache),
                "python_ml": sys.executable,
                "features": feats,
            }
        except Exception as exc:
            return {
                "available": False,
                "backend": "in_process_failed",
                "fallback_reason": f"in_process_error: {type(exc).__name__}: {exc}",
                "features": [],
            }

    resolved_py = resolve_python_ml(python_ml)
    if resolved_py is None:
        return {
            "available": False,
            "backend": "none",
            "fallback_reason": "torch_python_runtime_not_found",
            "features": [],
        }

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
            return {
                "available": False,
                "backend": "subprocess_failed",
                "python_ml": str(resolved_py),
                "fallback_reason": f"subprocess_rc={proc.returncode}: {err_tail}",
                "features": [],
            }
        # Parse last JSON line in stdout (ignoring any stray library banners)
        lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
        parsed = json.loads(lines[-1])
        return {
            "available": True,
            "backend": "subprocess",
            "hf_cache": str(resolved_cache),
            "python_ml": str(resolved_py),
            "features": parsed["features"],
        }
    except Exception as exc:
        return {
            "available": False,
            "backend": "subprocess_exception",
            "python_ml": str(resolved_py),
            "fallback_reason": f"{type(exc).__name__}: {exc}",
            "features": [],
        }
