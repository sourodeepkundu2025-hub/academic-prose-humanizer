# Rewrite Providers Setup Guide (60-Second Quickstarts)

`academic-prose-humanizer` v2.0 ships **6 built-in, zero-dependency rewrite
providers** (pure Python `urllib.request`, zero SDK packages required) plus
native **Coding-Agent / MCP Editorial Team** mode.

Inspect configured providers anytime via CLI or Web Studio:

```bash
prose-humanize providers
```

| Provider ID | Kind | Cost / Privacy | Best For | Env Variable | Default Model |
|---|---|---|---|---|---|
| `deterministic_offline` | `offline` | Free • 100% Air-Gapped | Fast anti-spin, Kobak/WP:AISIGNS cleanup, casing repair, CI/smoke tests | *(none)* | `structural-lite-v2` |
| `ollama` | `local_llm` | Free • 100% Local | Private full clause-tree restructuring on laptops/workstations | `OLLAMA_HOST` | `llama3.1:8b` |
| `openai_compat` | `local_llm` | Free or BYO | LM Studio, vLLM, `llama.cpp` server, OpenRouter, Together, Groq | `OPENAI_COMPAT_BASE_URL` | `local-model` |
| `gemini` | `cloud_llm` | BYO Key | Fast high-quality scholarly restructuring via Gemini REST API | `GEMINI_API_KEY` | `gemini-2.5-flash` |
| `openai` | `cloud_llm` | BYO Key | OpenAI `/v1/chat/completions` models | `OPENAI_API_KEY` | `gpt-4o-mini` |
| `anthropic` | `cloud_llm` | BYO Key | Anthropic Claude `/v1/messages` models | `ANTHROPIC_API_KEY` | `claude-3-5-sonnet-latest` |

> **Security Guarantee:** API keys passed via environment variables or Web
> Studio session fields are kept strictly in memory, redacted from all errors
> and responses, and never written to SQLite history.

---

## 1. Air-Gapped Offline Structural-Lite (`deterministic_offline`)

Works immediately after `pip install -e .` with **zero API keys and zero
network traffic**.

**What it does outside `⟦...⟧` sentinels:**
- Strips QuillBot cleft shells (`It is worth noting that`, `A core feature of ... is`, `In order to`, `plays a pivotal role in`, trailing `-ing` commentary)
- Replaces Kobak (2025) / `WP:AISIGNS` buzzwords (`delve`, `tapestry`, `leverage`, `utilize`, `underscores`, `fosters`, `pivotal`, `realm`, etc.) with crisp neutral academic verbs/nouns
- Normalizes mixed UK/US spelling (`optimise/optimize`, `tumour/tumor`, `modelling/modeling`) that drives Turnitin-Purple spin scores
- Repairs Title-Case eruptions, lowercase sentence starts, and prose em-dashes
- Unpacks overly dense non-protected hyphenated modifier stacks and splits `>42w` run-on sentences

> **Honest Scope Note:** `deterministic_offline` (`mode: "structural_lite_offline"`)
> excels at eliminating clichés, Purple-Spin footprints, casing errors, and run-ons.
> For full multi-sentence clause-tree reorganization and voice rebalancing, pair
> the engine with **Ollama (free local LLM)** or a BYO cloud provider.

```bash
prose-humanize humanize examples/sample_paper.tex \
  --provider deterministic_offline \
  --turnitin examples/sample_turnitin_map.json \
  --out sample_paper_humanized.tex \
  --receipt sample_paper_receipt.json
```

---

## 2. Free Local LLM via Ollama (`ollama`) — Recommended for Private Manuscripts

100% local, zero cloud exposure, zero per-token fees.

### 60-Second Setup
1. Install Ollama from [https://ollama.com](https://ollama.com).
2. Pull a strong 7B–14B instruct model:
   ```bash
   ollama pull llama3.1:8b
   # Strong alternatives: qwen2.5:7b, qwen2.5:14b, gemma3:12b, mistral-nemo
   ```
3. Verify Ollama is reachable (`prose-humanize providers` auto-detects `127.0.0.1:11434`):
   ```bash
   export OLLAMA_HOST="http://127.0.0.1:11434"
   export OLLAMA_MODEL="llama3.1:8b"
   prose-humanize providers
   ```
4. Run closed-loop humanization:
   ```bash
   prose-humanize humanize manuscript.tex \
     --provider ollama --model llama3.1:8b \
     --readability phd --purpose journal_q1 --strength enhanced \
     --max-passes 2 --candidates-per-pass 2 \
     --out manuscript_humanized.tex --receipt manuscript_receipt.json
   ```

> **Docker users:** `docker-compose.yml` pre-wires `host.docker.internal:11434`
> so the containerized Web Studio talks straight to Ollama running on your host.

---

## 3. LM Studio, vLLM, `llama.cpp`, OpenRouter, Together & Groq (`openai_compat`)

Any server speaking `/v1/chat/completions` works via `openai_compat` (aliases:
`lmstudio`, `vllm`, `openrouter`, `together`, `groq`).

### LM Studio (Local Desktop)
1. Start the Local Server in LM Studio (default `http://127.0.0.1:1234/v1`).
2. Run:
   ```bash
   export OPENAI_COMPAT_BASE_URL="http://127.0.0.1:1234/v1"
   export OPENAI_COMPAT_MODEL="your-loaded-model-id"
   prose-humanize humanize manuscript.tex --provider openai_compat --out manuscript_out.tex
   ```

### vLLM / `llama.cpp` Server (Local GPU Server)
```bash
export OPENAI_COMPAT_BASE_URL="http://127.0.0.1:8000/v1"
export OPENAI_COMPAT_MODEL="Qwen/Qwen2.5-14B-Instruct"
prose-humanize humanize manuscript.tex --provider vllm --out manuscript_out.tex
```

### OpenRouter / Groq / Together (Hosted OpenAI-Compatible)
```bash
export OPENAI_COMPAT_BASE_URL="https://openrouter.ai/api/v1"
export OPENAI_COMPAT_MODEL="anthropic/claude-3.5-sonnet"
export OPENAI_COMPAT_API_KEY="sk-or-..."
prose-humanize humanize manuscript.tex --provider openrouter --out manuscript_out.tex
```

---

## 4. Google Gemini (`gemini`)

Uses the official Gemini REST `generateContent` endpoint with the
`x-goog-api-key` header (zero `google-genai` package dependency).

```bash
export GEMINI_API_KEY="your-gemini-api-key"
# Optional model override (default: gemini-2.5-flash):
export GEMINI_MODEL="gemini-2.5-flash"

prose-humanize humanize manuscript.tex \
  --provider gemini --readability phd --purpose journal_q1 \
  --out manuscript_gemini.tex --receipt manuscript_gemini.receipt.json
```

---

## 5. OpenAI (`openai`)

Uses `/v1/chat/completions` directly over HTTPS.

```bash
export OPENAI_API_KEY="your-openai-api-key"
# Optional model override (default: gpt-4o-mini):
export OPENAI_MODEL="gpt-4o"

prose-humanize humanize manuscript.tex \
  --provider openai --readability university --purpose academic \
  --out manuscript_openai.tex --receipt manuscript_openai.receipt.json
```

---

## 6. Anthropic Claude (`anthropic`)

Uses `/v1/messages` with `anthropic-version: 2023-06-01`.

```bash
export ANTHROPIC_API_KEY="your-anthropic-api-key"
# Optional model override (default: claude-3-5-sonnet-latest):
export ANTHROPIC_MODEL="claude-3-5-sonnet-latest"

prose-humanize humanize manuscript.tex \
  --provider anthropic --readability phd --purpose journal_q1 \
  --out manuscript_claude.tex --receipt manuscript_claude.receipt.json
```

---

## 7. Coding-Agent / AI Editorial Team Mode (Antigravity, Claude Code, Cursor, Codex)

You can also let your existing coding agent act as the **editorial rewriter**
while `prose_humanizer` supplies all deterministic planning, freezing,
verification, and atomic patching via its **11-tool offline stdio MCP server**
(zero extra LLM API keys required!).

### Register the MCP Server

```json
{
  "mcpServers": {
    "academic-prose-humanizer": {
      "command": "prose-humanize",
      "args": ["mcp-serve"]
    }
  }
}
```

### Recommended 4-Step Agent Workflow
1. **Scan / Ingest:** Agent calls `local_ingest_turnitin` (Mode A) or
   `local_detect` (Mode B).
2. **Plan & Freeze:** Agent calls `local_prepare_plan` to receive
   1-span-per-packet JSON containing `frozen_text` (`⟦CITE_001⟧`, `⟦MATH_001⟧`,
   `⟦NUM_001⟧`, `⟦TERM_001⟧`), read-only locked neighbors (`BB-1`), and
   canonical seam nouns (`BB-3`).
3. **Verify Candidates:** Agent drafts `2` structurally distinct rewrites
   outside sentinels and passes them to `local_verify_rewrite` (`D1`–`D10` +
   Mode B + Purple-Spin ranking).
4. **Atomic Patch & Receipt:** Agent calls `local_apply_patch` to write the
   verified manuscript with `100%` SHA-256 clean-sentence lock verification and
   a cryptographic audit receipt.

---

## 8. 3-Axis Rewrite Controls (`Readability` × `Purpose` × `Strength`)

Every provider respects the same 3-axis presets and `voice_policy`:

- **`--readability`:** `high_school`, `university` *(default)*, `masters`, `phd`, `journalist`, `general`
- **`--purpose`:** `academic` *(default)*, `journal_q1`, `thesis`, `technical_report`, `grant`, `general`
- **`--strength`:** `light` *(temp 0.45)*, `balanced` *(temp 0.65)*, `enhanced` *(default, temp 0.75)*, `maximum` *(temp 0.85, unlocks all non-locked sentences)*
- **`--voice-policy`:** `third_person_strict` *(default)* | `first_person_allowed`
