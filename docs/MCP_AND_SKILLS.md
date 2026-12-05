# Cross-Platform Add-On Guide: MCP, Skills, Agents & Hooks

Step-by-step installation, hook wiring, slash commands, and controlled LLM
transcripts for running **Academic Prose Humanizer v3.0** alongside:

- **Google Antigravity** (`--target antigravity`)
- **Claude Code** (`--target claude`)
- **OpenAI Codex** (`--target codex`)
- **Cursor** (`--target cursor`)
- **GitHub Copilot** (`--target copilot`)

All five integrations share the same **declarative TOML contracts**
(`contracts/*.toml`), **21-tool local stdio MCP server** (`python -B -m prose_humanizer mcp-serve`),
and **pure Python 3.10+ stdlib engine** (zero mandatory third-party packages,
zero outbound telemetry).

---

## 1. One-Command Cross-Platform Installation (`scripts/install_addon.py`)

### Prerequisites

```bash
git clone https://github.com/academic-prose-humanizer/academic-prose-humanizer.git
cd academic-prose-humanizer

# 1. Install the pure-stdlib engine (zero mandatory dependencies)
pip install -e .

# Optional: add PyMuPDF for native Turnitin PDF highlight ingestion (Mode A)
pip install -e ".[pdf]"

# 2. Confirm all 5 TOML contracts and bundled wheel copies validate cleanly
prose-humanize harness validate-contracts
```

### Installer CLI & Safety Guarantees

```bash
# Preview every file operation without touching disk
python -B scripts/install_addon.py --target all --dry-run

# Install for one runtime (default --scope user) or all 5 runtimes
python -B scripts/install_addon.py --target claude --scope user
python -B scripts/install_addon.py --target all --scope project --project-dir /path/to/your-paper

# Verify installed files, JSON/TOML syntax, AgentSkills frontmatter & live 21-tool MCP reachability
python -B scripts/install_addon.py --target all --verify

# Surgically remove ONLY what the installer placed (restoring delimited blocks cleanly)
python -B scripts/install_addon.py --target claude --uninstall
```

**Built-in safety guarantees:**
- **Atomic writes & `.bak` backups:** Every write uses `tempfile` + `os.replace`, backing up pre-existing config files to `<file>.bak` on first modification.
- **Non-destructive merges:** Sibling MCP servers in `.mcp.json` / `mcp_servers.json` / `.cursor/mcp.json`, unrelated sections in `~/.codex/config.toml`, and existing prose in `CLAUDE.md`, `AGENTS.md`, or `.github/copilot-instructions.md` are preserved verbatim via keyed JSON/TOML entries or `<!-- BEGIN/END academic-prose-humanizer -->` markers.
- **Idempotent & reversible:** Running install twice reports `status: "unchanged"`; `--uninstall` removes only installer-managed files and delimited sections.
- **Custom Python override:** Pass `--python-exe /path/to/venv/bin/python` if your agent runtime launches outside your activated virtual environment.

---

## 2. Portable Skills & 5-Role Editorial Team Agents

### 4 Portable AgentSkills (`skills/`)

| Skill Directory | Primary Use Case | Key MCP / CLI Entrypoints |
|---|---|---|
| `skills/academic-prose-humanizer/` | Controlled sentence, paragraph, or paper humanization across all 4 Walter-parity + Q1-academic axes (`readability × purpose × strength × voice_policy`), plus `references/` & `evals/` | `harness_start_session`, `harness_next_span`, `harness_submit_candidate`, `harness_record_audit`, `harness_apply_and_certify`, `local_rewrite_sentence` |
| `skills/turnitin-report-remediator/` | Mode A surgical remediation of Turnitin AI Writing (`AI_V2_DUAL` Cyan+Purple, `AI_V3_UNIFIED`) and Similarity (`SIM_MODERN`) PDFs/JSON/MD with dual SHA-256 `LOCKED_WHITE` locks & `BB-1`–`BB-4` bridges | `local_ingest_turnitin`, `harness_start_session(turnitin_path=...)`, `hooks/pre_write_lock_guard.py` |
| `skills/ai-prose-auditor/` | Read-only Mode B offline risk audit (`<10 ms`), Turnitin-Purple spin detection, `Most AI` / `Most Human` jump lists, academic grammar linting/auto-fix, and `k`-shingle originality checks | `local_detect`, `local_grammar_check`, `local_grammar_fix`, `local_similarity_check` |
| `skills/editorial-humanizer-swarm/` | Full-manuscript parallel multi-section revision orchestrating the 5-role Editorial Team with disjoint span slices and `zero_self_approval = true` (`>= 4` spans; fast-path `<= 3` spans) | `harness_validate_contracts`, `harness_start_session`, parallel `harness_next_span(span_id=...)`, `harness_record_audit`, `harness_apply_and_certify(require_audit=true)` |

### 5 Dual-Format Editorial Team Agents (`agents/*.md` & `agents/*.toml`)

Defined declaratively in `contracts/team.toml` with mutually disjoint `write_scope` paths and strict author/auditor separation (`author_cannot_self_approve = true`):

| Stage | Agent Role | Can Edit Prose? | Can Approve? | Disjoint Write Scope |
|---:|---|:---:|:---:|---|
| 1 | `diagnostician` | No | No | `diagnostics/`, `rewrite_plan.json`, `.prose_harness/*/intake_summary.json` |
| 2 | `structural-rewriter` | Yes | **No** | `candidates/`, `.prose_harness/*/candidates/` |
| 3 | `semantic-critic` | No | **Yes** | `audit/semantic_*.json`, `.prose_harness/*/audit_semantic.json` |
| 4 | `voice-editor` | Yes | **Yes** | `polished/`, `audit/voice_*.json`, `.prose_harness/*/audit_voice.json` |
| 5 | `blind-auditor` | No | **Yes** | `audit/blind_*.json`, `receipts/`, `.prose_harness/*/audit_blind.json` |

All five runtimes also receive the single-file guardrail summary [rules/HUMANIZER_GUARDRAILS.md](../rules/HUMANIZER_GUARDRAILS.md).

---

## 3. Per-Runtime Setup Guides

### 3.1 Google Antigravity

```bash
# User-wide plugin bundle (~/.gemini/config/plugins/academic-prose-humanizer/)
python -B scripts/install_addon.py --target antigravity --scope user

# Or workspace-local bundle (<project>/.gemini/plugins/academic-prose-humanizer/)
python -B scripts/install_addon.py --target antigravity --scope project --project-dir .

python -B scripts/install_addon.py --target antigravity --verify
```

**Installed layout:**
- `plugin.json` — Plugin metadata and suggested academic prompts.
- `mcp_config.json` — Registers `academic-prose-humanizer` (`python -B -m prose_humanizer mcp-serve`) with all **21** stdio MCP tools.
- `hooks.json` + `hooks/*.py` — Wires `PreInvocation` (`pre_invocation_route.py`), `PreToolUse` on write/edit/patch tools (`pre_write_lock_guard.py`), and `PostToolUse` on rewrite/verify tools (`post_rewrite_gate.py`).
- `rules/AGENTS.md` + `rules/HUMANIZER_GUARDRAILS.md`, all `4` skills under `skills/`, all `5` `.md` + `.toml` agents under `agents/`, and all `5` `contracts/*.toml`.

### 3.2 Claude Code

```bash
# User-wide install (~/.claude/ + ~/.claude/mcp_servers.json + ~/.claude/CLAUDE.md)
python -B scripts/install_addon.py --target claude --scope user

# Or project-local install (<project>/.claude/ + <project>/.mcp.json + <project>/CLAUDE.md)
python -B scripts/install_addon.py --target claude --scope project --project-dir .

python -B scripts/install_addon.py --target claude --verify
```

**Installed layout & 4 Native Slash Commands:**
- `.claude-plugin/plugin.json`, `.mcp.json` (or `mcp_servers.json`), `hooks/hooks.json` (`UserPromptSubmit`, `PreToolUse`, `PostToolUse`), `4` skills under `skills/`, `5` subagents under `agents/*.md`, `rules/HUMANIZER_GUARDRAILS.md`, and delimited `CLAUDE.md` block.
- **4 Slash Commands (`commands/`):**
  - `/humanize <path-or-text> [--readability phd] [--purpose journal_q1] [--strength enhanced] [--voice third_person_strict] [--freeze-terms 'Term1,Term2'] [--turnitin report.pdf]`
  - `/detect-ai <path-or-text> [--mode zero_ml|hybrid] [--voice third_person_strict] [--ref prior_draft.md] [--grammar-fix]`
  - `/turnitin-fix <turnitin-report.pdf|json|md> --source <manuscript.tex|md|docx|txt> [--readability phd] [--purpose journal_q1] [--strength enhanced]`
  - `/humanize-swarm <manuscript.tex|md|docx|txt> [--turnitin report.pdf] [--readability phd] [--purpose journal_q1] [--strength enhanced]`

### 3.3 OpenAI Codex

```bash
# User-wide install (~/.codex/)
python -B scripts/install_addon.py --target codex --scope user

# Or project-local install (<project>/.codex/ + <project>/AGENTS.md)
python -B scripts/install_addon.py --target codex --scope project --project-dir .

python -B scripts/install_addon.py --target codex --verify
```

**Installed layout:**
- Non-destructively merges the delimited `[mcp_servers.academic_prose_humanizer]` block into `~/.codex/config.toml` (or `<project>/.codex/config.toml`):
  ```toml
  # BEGIN academic-prose-humanizer
  [mcp_servers.academic_prose_humanizer]
  command = "python"
  args = ["-B", "-m", "prose_humanizer", "mcp-serve"]
  startup_timeout_sec = 20
  tool_timeout_sec = 120

  [mcp_servers.academic_prose_humanizer.env]
  PYTHONDONTWRITEBYTECODE = "1"
  # END academic-prose-humanizer
  ```
- Installs all `4` AgentSkills under `.codex/skills/`, all `5` `.md` + `.toml` agents under `.codex/agents/`, all `5` TOML contracts under `.codex/contracts/academic-prose-humanizer/`, `rules/HUMANIZER_GUARDRAILS.md`, and a delimited `AGENTS.md` guardrail block.

### 3.4 Cursor

```bash
# Project-local install (<project>/.cursor/rules/ + <project>/.cursor/mcp.json)
python -B scripts/install_addon.py --target cursor --scope project --project-dir .

# Or user-wide install (~/.cursor/)
python -B scripts/install_addon.py --target cursor --scope user

python -B scripts/install_addon.py --target cursor --verify --project-dir .
```

**Installed layout:**
- `.cursor/rules/academic-prose-humanizer.mdc` — Contextual rule automatically applied to `**/*.tex`, `**/*.md`, `**/*.txt`, and `**/*.docx` files enforcing the event harness loop, `D1`–`D10` invariants, `⟦...⟧` sentinel bijection, 4-axis controls, and the `OFFLINE_PROXY_DISCLAIMER`.
- `.cursor/mcp.json` — Registers the 21-tool stdio MCP server without altering sibling servers.

### 3.5 GitHub Copilot

```bash
# Install into your manuscript repository's .github/ directory
python -B scripts/install_addon.py --target copilot --project-dir .

python -B scripts/install_addon.py --target copilot --verify --project-dir .
```

**Installed layout:**
- Merges a delimited `<!-- BEGIN/END academic-prose-humanizer -->` section into `.github/copilot-instructions.md` instructing Copilot Chat & Workspace Agents to drive `prose-humanize harness` CLI / MCP tools and enforce `D1`–`D10` + SHA-256 locks.
- Installs all `5` Editorial Team role profiles under `.github/agents/` (`diagnostician.md`, `structural-rewriter.md`, `semantic-critic.md`, `voice-editor.md`, `blind-auditor.md`).

---

## 4. Executable Hook Wiring & 21-Tool MCP Reference

### Manual Stdio MCP Registration (Any MCP Client)

```json
{
  "mcpServers": {
    "academic-prose-humanizer": {
      "command": "python",
      "args": ["-B", "-m", "prose_humanizer", "mcp-serve"],
      "env": {
        "PYTHONDONTWRITEBYTECODE": "1"
      }
    }
  }
}
```

### Lifecycle Hook Mapping (`hooks/hooks.json`)

| Runtime Hook Point | Harness Event | Script | Fail-Closed Exit |
|---|---|---|---|
| `UserPromptSubmit` / `PreInvocation` | `on_intake` | `python -B hooks/pre_invocation_route.py` | Always `0` (silent on 5 exclusions) |
| `PostToolUse` (rewrite/verify tools) | `on_candidate_generated` | `python -B hooks/post_rewrite_gate.py` | `0` PASS / **`2` REJECT** (JSON repair directives) |
| `PreToolUse` (`Write\|Edit\|MultiEdit\|apply`) | `on_pre_write_lock_guard` | `python -B hooks/pre_write_lock_guard.py` | `0` SAFE / **`2` BLOCKED** (SHA-256 lock / sentinel leak) |

### 21-Tool MCP Quick Map
- **6 Harness State-Machine Tools:** `harness_validate_contracts`, `harness_start_session`, `harness_next_span`, `harness_submit_candidate`, `harness_record_audit`, `harness_apply_and_certify`.
- **15 Direct Tools:** `local_detect`, `local_humanize`, `local_ingest_turnitin`, `local_prepare_plan`, `local_verify_rewrite`, `local_apply_patch`, `local_batch_audit`, `local_grammar_check`, `local_grammar_fix`, `local_similarity_check`, `local_batch_humanize`, `local_history_list`, `local_rewrite_sentence`, `local_handoff_prepare`, `local_handoff_verify`.

Full argument schemas: [docs/API_REFERENCE.md#4-mcp-server-21-offline-stdio-tools](API_REFERENCE.md#4-mcp-server-21-offline-stdio-tools).

---

## 5. Worked Controlled LLM Transcripts

### Transcript A — Controlled Single-Sentence Humanization (With Fail-Closed Retry)

**User Prompt (Claude Code / Antigravity / Codex / Cursor):**
> `/humanize` this single sentence at `phd` / `journal_q1` / `enhanced` with `third_person_strict` and freeze `TRIPOD+AI` and `HL7 FHIR`:  
> *"Furthermore, it is worth noting that this study delves into a comprehensive TRIPOD+AI clinical triage workflow utilizing HL7 FHIR with AUROC = 0.89 (p < 0.01)."*

**1. Start Session (`on_intake` + `on_lock_and_freeze`):**
```json
// Tool call: harness_start_session
{
  "text": "Furthermore, it is worth noting that this study delves into a comprehensive TRIPOD+AI clinical triage workflow utilizing HL7 FHIR with AUROC = 0.89 (p < 0.01).",
  "single_sentence_mode": true,
  "readability": "phd",
  "purpose": "journal_q1",
  "strength": "enhanced",
  "voice_policy": "third_person_strict",
  "freeze_terms": ["TRIPOD+AI", "HL7 FHIR"]
}
// Returns: session_id = "sess_a1b2c3", state = "LOCKED_AND_FROZEN", editable_spans = 1
```

**2. Pull Frozen Span Directive (`on_before_rewrite`):**
```json
// Tool call: harness_next_span
{"session_id": "sess_a1b2c3"}
// Returns:
//   span_id: "SPAN_001"
//   frozen_text: "Furthermore, it is worth noting that this study delves into a comprehensive ⟦TERM_001⟧ clinical triage workflow utilizing ⟦TERM_002⟧ with ⟦TERM_003⟧ = ⟦NUM_001⟧ (p ⟦NUM_002⟧)."
//   resolved_preset: {func_share: [25.0, 32.0], passive: [20.0, 30.0], trigram_jaccard: [0.15, 0.30], target_mode_b_score: 35.0, allowed_operators: ["OP-1".."OP-8"]}
```

**3. Suppose a First Draft Drops a Sentinel or Flips `p < 0.01` (`on_candidate_generated` → `on_retry_requested`):**
```json
// Tool call: harness_submit_candidate (bad attempt)
{
  "session_id": "sess_a1b2c3",
  "span_id": "SPAN_001",
  "candidate": "We evaluate a TRIPOD + AI triage workflow on HL7-FHIR with AUROC = 0.98 (p > 0.01).",
  "actor": "structural-rewriter"
}
// Harness FAILS CLOSED:
//   ok: false, status: "RETRY_REQUIRED", attempts_remaining: 2
//   defect_codes_triggered: ["D1", "D3", "D4", "D8"]
//   surgical_retry_prompt: "Restore all 5 frozen sentinels verbatim; fix flipped inequality (< 0.01) & transposed AUROC (0.89); remove 1st-person 'We'."
```

**4. Submit Clean Structural Rewrite (`on_candidate_verified`):**
```json
// Tool call: harness_submit_candidate (repaired attempt)
{
  "session_id": "sess_a1b2c3",
  "span_id": "SPAN_001",
  "candidates": [
    "In this study, a clinical triage workflow adhering to ⟦TERM_001⟧ is evaluated over ⟦TERM_002⟧ data feeds, reaching an ⟦TERM_003⟧ of ⟦NUM_001⟧ (p ⟦NUM_002⟧)."
  ],
  "actor": "structural-rewriter"
}
// Harness PASSES:
//   ok: true, status: "VERIFIED", defect_codes_triggered: [], spin_alert: false
//   selected_draft: "In this study, a clinical triage workflow adhering to TRIPOD+AI is evaluated over HL7 FHIR data feeds, reaching an AUROC of 0.89 (p < 0.01)."
```

**5. Independent Audit (`on_semantic_audit_recorded`) & Certify (`on_pre_write_lock_guard` + `on_apply_and_certify`):**
```json
// Tool call: harness_record_audit (note: role="structural-rewriter" would be REJECTED under zero_self_approval!)
{"session_id": "sess_a1b2c3", "role": "semantic-critic", "verdict": "PASS", "notes": "All sentinels, standards, AUROC 0.89, and p < 0.01 exact."}

// Tool call: harness_apply_and_certify
{"session_id": "sess_a1b2c3", "require_audit": true}
// Returns: ok: true, lock_verification.ok: true, unresolved_sentinel_count: 0,
//          diff_tokens: [...], events_log_path: ".prose_harness/sess_a1b2c3/events.jsonl",
//          offline_proxy_disclaimer: "Local Mode B risk scores ... NOT official Turnitin AI Writing clearance."
```

---

### Transcript B — Mode A Turnitin Cyan+Purple Remediation

**User Prompt:**
> `/turnitin-fix examples/sample_turnitin_map.json --source examples/sample_paper.tex --readability phd --purpose journal_q1 --strength enhanced`

1. **Ingest & Classify (`local_ingest_turnitin`):** Detects format (`JSON_ADAPTER` or `AI_V2_DUAL` / `AI_V3_UNIFIED` for PDFs; halts immediately on `SIM_CLASSIC` rasterized PDFs). Partitions every `WHITE` sentence (`<15%` AI) into `LOCKED_WHITE` with dual SHA-256 digests and queues `PURPLE` (spun) spans ahead of `CYAN` (AI-generated) spans.
2. **Session Start (`harness_start_session`):** Passes `source_path="examples/sample_paper.tex"`, `turnitin_path="examples/sample_turnitin_map.json"`, locking all `WHITE` sentences and freezing every `\cite{}`, `\eqref{}`, `$<0.98$`, `$\le 10^{-10}$`, and acronym into `⟦...⟧` sentinels.
3. **Span-by-Span Decompression (`harness_next_span` → `harness_submit_candidate`):** Active LLM receives read-only `BB-1` locked neighbors and `BB-3` canonical seam nouns, rewrites only the editable span outside sentinels, and passes `D1`–`D10` + `spin_alert == false` + `BB-4` seam-window risk checks.
4. **Independent Audit & Pre-Write Lock Guard (`harness_record_audit` → `harness_apply_and_certify`):** Verifies `100%` SHA-256 `LOCKED_WHITE` parity (`0.0%` byte drift across every clean sentence) and `0` leaked sentinels before writing `sample_paper_humanized.tex` and `sample_paper_receipt.json` atomically.
   - Independently verifiable via shell hook:
     ```bash
     python -B hooks/pre_write_lock_guard.py \
       --proposed sample_paper_humanized.tex \
       --locks .prose_harness/<session_id>/state.json
     # Exit 0 -> {"ok": true, "status": "SAFE", "unresolved_sentinel_count": 0, ...}
     ```

---

### Transcript C — Full-Paper 5-Role Editorial Team Swarm (`>= 4` Spans)

**User Prompt:**
> `/humanize-swarm manuscript.tex --turnitin turnitin_ai_report.pdf --readability phd --purpose journal_q1 --strength enhanced`

1. **Stage 1 — `diagnostician` (Read-Only Triage):**
   - Calls `harness_validate_contracts`, `local_ingest_turnitin`, and `harness_start_session`.
   - Sees `editable_spans >= 4` (crossing `contracts/team.toml` `parallel_swarm_min_spans = 4`), partitions pending `span_id`s into disjoint section slices (e.g., Abstract+Intro = `SPAN_001..003`, Methods = `SPAN_004..006`, Results+Discussion = `SPAN_007..009`), and publishes the shared Terminology & `D10` Ordinal Registry.
2. **Stage 2 — Parallel `structural-rewriter` Subagents (Disjoint Spans):**
   - Each worker calls `harness_next_span(session_id, span_id=...)` exclusively for its assigned slice, produces `2` structurally distinct candidates (`OP-1`–`OP-8`, keeping all `⟦...⟧` verbatim), and submits via `harness_submit_candidate(..., actor="structural-rewriter-<slice>")`.
   - Workers **never** write to `manuscript.tex` directly and **cannot** call `harness_record_audit` (`zero_self_approval = true`).
3. **Stages 3–5 — Independent Auditors (`semantic-critic`, `voice-editor`, `blind-auditor`):**
   - `semantic-critic`: Reviews `D1`–`D10` factual/numeric/polarity fidelity and claim modality, calling `harness_record_audit(session_id, role="semantic-critic", verdict="PASS" | "REJECT", span_id=...)`. Any `REJECT` automatically routes that span back to `RETRY_REQUIRED` with surgical feedback.
   - `voice-editor`: Checks cross-section register uniformity, `local_grammar_check`, spelling consistency, `BB-1`–`BB-4` seam transitions, and `D10` ordinal continuity; records `harness_record_audit(..., role="voice-editor", verdict="PASS")`.
   - `blind-auditor`: Runs full-document `local_detect` and optional `local_similarity_check`, verifies `0` Purple-Spin alerts, and records `harness_record_audit(..., role="blind-auditor", verdict="PASS")`.
4. **Atomic Certification (Coordinator):**
   - Calls `harness_apply_and_certify(session_id, out_path="manuscript_humanized.tex", receipt_path="manuscript_receipt.json", require_audit=True)` once.
   - Delivers the patched `.tex`, SHA-256 audit receipt, `events.jsonl` trace, per-section risk deltas, and the mandatory `OFFLINE_PROXY_DISCLAIMER`.

---

## 6. Troubleshooting & Clean Uninstall

- **MCP server says `ModuleNotFoundError: No module named 'prose_humanizer'`:** Ensure you installed into the exact Python executable used by your agent runtime (`pip install -e .`), or re-run the installer with `--python-exe /path/to/that/python` and verify with `--verify`.
- **Turnitin PDF ingestion reports PyMuPDF missing:** Install the optional PDF extra: `pip install -e ".[pdf]"`. (JSON and Markdown flag maps work with zero optional packages.)
- **Contract validation fails after editing `contracts/*.toml`:** Mirror the updated TOML file into `src/prose_humanizer/data/contracts/` so bundled wheel copies remain byte-identical, then re-run `prose-humanize harness validate-contracts`.
- **Clean Uninstall:**
  ```bash
  python -B scripts/install_addon.py --target all --uninstall --project-dir .
  ```
  Restores every modified JSON/TOML/Markdown config cleanly while leaving unrelated plugins, MCP servers, and user rules untouched.
