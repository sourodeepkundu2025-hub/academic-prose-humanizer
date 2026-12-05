---
name: academic-prose-humanizer
description: End-to-end academic prose humanization and structural de-templating for scholarly manuscripts in LaTeX, Markdown, DOCX, and plain text. Use when the user asks to humanize, polish, de-template, rewrite, or structurally improve academic prose while preserving citations, equations, statistics, acronyms, and clean sentences through the fail-closed D1-D10 invariant shield and event-driven harness.
license: MIT
---

# Academic Prose Humanizer

Use this skill for end-to-end scholarly prose de-templating and structural humanization using the `prose_humanizer` v3.0 engine, 21-tool local stdio MCP server (`python -B -m prose_humanizer mcp-serve`), and CLI (`prose-humanize`).

> **Scope routing:**
> - If the user supplied a **Turnitin PDF, JSON, or Markdown report** and wants surgical flagged-span remediation with SHA-256 clean-sentence locks, also load the `turnitin-report-remediator` skill.
> - If the user wants a **read-only AI risk, Purple-Spin, grammar, or similarity audit** without rewriting, use the `ai-prose-auditor` skill.
> - If the user wants **full-manuscript parallel multi-section rewriting** across an editorial team, use the `editorial-humanizer-swarm` skill.

## Controls & Parameter Resolution

Resolve the 3-axis profile and safety controls from the user request before starting (defaults match `contracts/presets.toml`):

| Control | Valid Values | Default |
|---|---|---|
| `readability` | `high_school`, `university`, `masters`, `phd`, `journalist`, `general` | `university` |
| `purpose` | `academic`, `journal_q1`, `thesis`, `technical_report`, `grant`, `general` | `academic` |
| `strength` | `light`, `balanced`, `enhanced`, `maximum` | `enhanced` |
| `voice_policy` | `third_person_strict`, `first_person_allowed` | `third_person_strict` |
| `freeze_terms` | List of case-sensitive custom terms pinned to `⟦TERM_###⟧` | `[]` |
| `locked_sentences` | Verbatim clean sentences locked by dual SHA-256 hashes | `[]` |
| `turnitin_report` | Optional path to Turnitin PDF / JSON / MD report (enables Mode A) | `null` |

## Standard Workflow (Event-Driven Fail-Closed Harness)

Always prefer the **Event-Driven Harness Loop** for manuscripts and multi-paragraph edits so every span is frozen, gated, audited, and patched atomically. For single short passages or quick drafts, direct tools (`local_humanize`, `local_rewrite_sentence`) may be used while still reporting `D1`–`D10` status and the offline-proxy disclaimer.

### Step 1: Validate & Start Session
1. If contracts or hooks have not been verified in this workspace, run `harness_validate_contracts` (CLI: `prose-humanize harness validate-contracts`).
2. Call `harness_start_session` (CLI: `prose-humanize harness start`) with:
   - `source_path` (or raw text)
   - optional `turnitin_report` (Mode A) or report-free Mode B targeting (`threshold=0.42`, `mode="zero_ml"` or `"hybrid"`)
   - `readability`, `purpose`, `strength`, `voice_policy`, `freeze_terms`, `locked_sentences`
3. Record the `session_id`, total flagged spans, locked clean-sentence count, and baseline risk metrics.

### Step 2: Iterate 1-Span-Per-Packet (`harness_next_span` -> Rewrite -> `harness_submit_candidate`)
Repeat until `harness_next_span` reports no pending spans:
1. Call `harness_next_span` (`prose-humanize harness next`) to fetch the next span packet containing:
   - `frozen_text` with opaque `⟦CITE_###⟧`, `⟦REF_###⟧`, `⟦MATH_###⟧`, `⟦NUM_###⟧`, `⟦TERM_###⟧`, `⟦CODE_###⟧`, `⟦URL_###⟧` sentinels
   - `context_before_locked_readonly` and `context_after_locked_readonly` (`BB-1` read-only bridges — NEVER repeat in output)
   - `canonical_seam_nouns` (`BB-3` terminology anchors)
   - feature-level `prescriptions` (`OP-1`–`OP-8`)
2. Rewrite **only** the `frozen_text` using analytic decompression (consult [Humanization Science](./references/humanization_science.md)):
   - Unpack telegraphic modifier stacks (`OP-1`) to bring `func_share` into `25%–32%`.
   - Vary sentence rhythm (`OP-2`) to hit `CV` `0.38–0.46`, `IQR` `12–16w`, `max <= 45w`.
   - Balance active/passive voice (`OP-3`) in `18%–30%`.
   - Re-realize clause trees (`OP-4`, `3g-Jaccard` `0.15–0.30`) — never synonym-spin.
   - Diversify openers (`OP-5`), keep punctuation clean with zero prose em-dashes (`OP-6`), remove Kobak-2025 buzzwords and QuillBot clefts (`OP-7`), and preserve seam nouns (`OP-8`).
   - Keep **every sentinel verbatim, unmodified, and exactly once**.
3. Call `harness_submit_candidate` (`prose-humanize harness submit`) with the candidate text.
   - If rejected by `D1`–`D10`, Purple-Spin, or `BB-4` seam verification, inspect the returned diagnostic feedback and revise up to the contract retry budget.
   - Never bypass a failed gate; if retries exhaust, allow fail-closed fallback (`needs_review`, original preserved).

### Step 3: Independent Audit & Certified Patching
1. Call `harness_record_audit` (`prose-humanize harness audit`) after verifying semantic equivalence, claim modality (`D10`), and cross-span consistency (ideally from the `blind-auditor` role).
2. Call `harness_apply_and_certify` (`prose-humanize harness apply`) to patch all accepted spans atomically into the output manuscript and generate the SHA-256 verification receipt (`100%` locked-sentence parity, `0` leaked sentinels).
3. Optional post-polish: run `local_grammar_check` (and sentinel-safe `local_grammar_fix` if needed) plus `local_similarity_check` when reference passages exist.

## Quick Single-Passage & Zero-API Alternatives

- **Direct automated pass:** Call `local_humanize` with `provider="deterministic_offline"` (6-operator air-gapped decompressor with `FLU-1`–`FLU-5` guards) or a configured local/BYO provider (`ollama`, `openai_compat`, `gemini`, `openai`, `anthropic`), requesting `return_drafts=3` for multi-draft comparison.
- **Single-sentence surgery:** Call `local_rewrite_sentence` to produce `1–3` `D1`–`D10`-verified alternatives for one sentence while locking `100%` of surrounding text.
- **External chat handoff:** Use `local_handoff_prepare` + `local_handoff_verify` when a user wants to copy a frozen prompt into an external chat UI and verify the pasted response locally.

## Reporting Requirements

Always conclude with:
1. Before/after Mode B risk summary, `spin_alert` status, and count of `eradicated` vs `needs_review` spans.
2. `D1`–`D10` verification pass confirmation and SHA-256 clean-sentence lock parity (`100%` untouched).
3. Exact output manuscript path and SHA-256 audit receipt path (if patched to disk).
4. Explicit reminder that offline Mode B scores are an empirically calibrated proxy and **not** official Turnitin clearance.

## Deep-Dive References

Read these only when needed for detailed thresholds, formulas, or protocol fields:
- [Humanization Science, Features & Operators](./references/humanization_science.md)
- [Mode A Turnitin Ingestion, SHA-256 Locks & Sentinels](./references/turnitin_and_locks.md)
- [Ten-Layer D1-D10 Defect Guardrails & Ethics](./references/defect_guardrails.md)
- [v3.0 Event-Driven Harness, Contracts, Hooks & MCP Tools](./references/event_harness_protocol.md)
