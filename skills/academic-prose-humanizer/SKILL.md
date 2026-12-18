---
name: academic-prose-humanizer
description: End-to-end academic prose humanization and structural de-templating for scholarly manuscripts in LaTeX, Markdown, DOCX, and plain text. Use when the user asks to humanize, polish, de-template, rewrite, or structurally improve academic prose while preserving citations, equations, statistics, acronyms, and clean sentences through the fail-closed D1-D10 invariant shield and event-driven harness.
license: MIT
---

# Academic Prose Humanizer

Use this skill for end-to-end scholarly prose de-templating and structural humanization using the `prose_humanizer` v3.1 engine, 21-tool local stdio MCP server (`python -B -m prose_humanizer mcp-serve`), and CLI (`prose-humanize`).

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
   - optional `turnitin_report` (Mode A) or report-free Mode B v3.1 dual-channel targeting (`threshold=0.42`, `mode="zero_ml"` or `"hybrid"`)
   - `readability`, `purpose`, `strength`, `voice_policy`, `freeze_terms`, `locked_sentences`
3. Record the `session_id`, total flagged spans, locked clean-sentence count, `document_white_profile` (for adaptive `WHITE`-anchored `MTLD`), `BB-5` adjacent-bleed span tags, baseline dual-channel risk metrics, and any `neural_unavailable_warning`.

### Step 2: Iterate 1-Span-Per-Packet (`harness_next_span` -> Rewrite -> `harness_submit_candidate`)
Repeat until `harness_next_span` reports no pending spans:
1. Call `harness_next_span` (`prose-humanize harness next`) to fetch the next span packet containing:
   - `frozen_text` with opaque `⟦CITE_###⟧`, `⟦REF_###⟧`, `⟦MATH_###⟧`, `⟦NUM_###⟧`, `⟦TERM_###⟧`, `⟦CODE_###⟧`, `⟦URL_###⟧` sentinels
   - `context_before_locked_readonly` and `context_after_locked_readonly` (`BB-1` read-only bridges — NEVER repeat in output)
   - `canonical_seam_nouns` (`BB-3` terminology anchors), `document_white_profile`, and `adjacent_locked_white_bleed_risk` (`BB-5`)
   - feature-level V3.1 `prescriptions` (`OP-1`–`OP-9`, incl. `OP-1b`, `OP-4b`, anti-Goodhart `OP-5`, `OP-9`)
2. Rewrite **only** the `frozen_text` using V3.1 analytic decompression (consult [Humanization Science](./references/humanization_science.md)):
   - **`OP-1` & `OP-1b`:** Restore natural definite/indefinite articles (`articles_per_1k >= 42/1k`, `prep_to_article_ratio <= 2.8`, zero `FLU-6` double determiners or broken sentinel articles), unwind non-frozen hyphenated modifier stacks into post-nominal `of`/`that`/`which` clauses (`hyphen_1k <= 55`), bring `func_share` into `25%–32%`, and allow `+8%..+18%` analytic expansion when telegraphic (`articles < 38/1k`). Honor adaptive `WHITE`-anchored `MTLD` (`min(preset_max, max(155, doc_white_mtld + 35))`) when Mode A `WHITE` baseline exists.
   - **`OP-2`:** Pair crisp `10–16w` anchor sentences with `26–38w` analytical sentences (`CV` `0.38–0.46`, `>= 0.40` on multi-sentence spans, `adj_delta_sl >= 11w`, `IQR` `12–16w`, `max <= 45w`).
   - **`OP-3`:** Balance active/passive voice in `18%–30%`.
   - **`OP-4` & `OP-4b`:** Re-realize clause trees (`3g-Jaccard` `0.15–0.30`) — never synonym-spin — and demolish symmetric parallelisms (`despite X-ing ... despite Y-ing`, `X without A do B, and Y without C do D`, mirrored `;`/`:` clauses).
   - **`OP-5` (Anti-Goodhart):** NEVER crush `gen_op_pct` to `0%` or spam bare-acronym/domain-stack openers (`op_dom_pct > 30%`) — natural `"The ..."`, `"A ..."`, `"In the ..."` openers (`5%–15%`) are REQUIRED!
   - **`OP-6`–`OP-8`:** Keep punctuation clean with zero prose em-dashes, remove Kobak-2025 buzzwords and QuillBot clefts (`spin_alert == false`), and preserve `canonical_seam_nouns`.
   - **`OP-9`:** For multi-sentence or `>= 40w` spans, invert cause<->effect, method<->finding, subordinate<->main clause order, or sentence-to-sentence discourse flow (`SeqRatio <= 0.56` enhanced / `<= 0.48` maximum, `order_concord <= 0.70` enhanced / `<= 0.60` maximum) without flipping polarity (`D5`).
   - Keep **every sentinel verbatim, unmodified, and exactly once**.
3. Call `harness_submit_candidate` (`prose-humanize harness submit`) with the candidate text.
   - V3.1 enforces hard fail-closed gating across `D1`–`D10`, `FLU-6`, Purple-Spin, structural depth (`3g-Jaccard`, `SeqRatio`, `order_concord`), anti-compression (`articles_per_1k`, `prep_art_ratio`, `func_share`, `CV`, `adj_delta_sl`, `op_dom`), and hard `BB-4` seam verification (`seam_p <= 0.42`).
   - Never bypass a failed gate; if retries exhaust, the harness fails closed to `NEEDS_REVIEW` (original preserved — zero degradation acceptance!).

### Step 3: Independent Audit & Certified Patching (`BB-5` 250w Window Audit)
1. Call `harness_record_audit` (`prose-humanize harness audit`) from an independent reviewer role (`blind-auditor` / `semantic-critic`) after explicitly verifying semantic equivalence, claim modality (`D10`), `articles_per_1k`, `prep_art_ratio`, `SeqRatio`, `order_concord`, `adj_delta_sl`, `hot_windows_250w`, and any `neural_unavailable_warning`.
2. Call `harness_apply_and_certify` (`prose-humanize harness apply`) to run the pre-certify **`BB-5` full-manuscript 250w overlapping sliding-window & `LOCKED_WHITE` neighbor bleed audit**, patch all accepted spans atomically (preserving one-sentence-per-line formatting `ING-6`), and generate the SHA-256 verification receipt (`100%` locked-sentence parity, `0` leaked sentinels, `hot_windows_250w` report).
3. Optional post-polish: run `local_grammar_check` (and sentinel-safe `local_grammar_fix` if needed) plus `local_similarity_check` when reference passages exist.

## Quick Single-Passage & Zero-API Alternatives

- **Direct automated pass:** Call `local_humanize` with `provider="deterministic_offline"` (V3.1 air-gapped structural decompressor with `OP-1b`/`OP-4b`/`OP-9` and `FLU-1`–`FLU-6` guards) or a configured local/BYO provider (`ollama`, `openai_compat`, `gemini`, `openai`, `anthropic`), requesting `return_drafts=3` for multi-draft comparison.
- **Single-sentence surgery:** Call `local_rewrite_sentence` to produce `1–3` `D1`–`D10`-verified alternatives for one sentence while locking `100%` of surrounding text.
- **External chat handoff:** Use `local_handoff_prepare` + `local_handoff_verify` when a user wants to copy a frozen prompt into an external chat UI and verify the pasted response locally.

## Reporting Requirements

Always conclude with:
1. Before/after Mode B v3.1 dual-channel risk summary, V3.1 structural/anti-compression metrics (`articles_per_1k`, `prep_art_ratio`, `SeqRatio`, `order_concord`, `adj_delta_sl`, `hot_windows_250w`), `spin_alert` status, and count of `eradicated`/`VERIFIED` vs `NEEDS_REVIEW` spans.
2. `D1`–`D10` + `FLU-6` verification confirmation, `BB-4`/`BB-5` audit status, and SHA-256 clean-sentence lock parity (`100%` untouched).
3. Exact output manuscript path and SHA-256 audit receipt path (if patched to disk).
4. Explicit `OFFLINE_PROXY_DISCLAIMER` (and `neural_unavailable_warning` if `--mode hybrid` degraded to `zero_ml`) reminding the user that offline Mode B v3.1 scores are an empirically calibrated proxy and **not** official Turnitin clearance.

## Deep-Dive References

Read these only when needed for detailed thresholds, formulas, or protocol fields:
- [Humanization Science, Features & Operators](./references/humanization_science.md)
- [Mode A Turnitin Ingestion, SHA-256 Locks & Sentinels](./references/turnitin_and_locks.md)
- [Ten-Layer D1-D10 Defect Guardrails & Ethics](./references/defect_guardrails.md)
- [v3.0 Event-Driven Harness, Contracts, Hooks & MCP Tools](./references/event_harness_protocol.md)
