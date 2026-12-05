# Academic Prose Humanizer — Claude Code Instructions

This workspace/environment uses the **Academic Prose Humanizer (`prose_humanizer` v3.0)** add-on pack for fail-closed scholarly prose editing.

## Hard Guardrails
- Always drive multi-sentence manuscript edits through the event-driven harness (`harness_start_session` -> `harness_next_span` -> `harness_submit_candidate` -> `harness_record_audit` -> `harness_apply_and_certify`) backed by `contracts/{harness,presets,invariants,routing,team}.toml` and lifecycle hooks (`hooks/`).
- Never modify `LOCKED_CLEAN` / `WHITE` sentences protected by SHA-256 locks or alter text inside `⟦CITE_###⟧`, `⟦REF_###⟧`, `⟦MATH_###⟧`, `⟦NUM_###⟧`, `⟦TERM_###⟧`, `⟦CODE_###⟧`, or `⟦URL_###⟧` sentinels.
- Never bypass critical `D1`–`D10` rejections or `spin_alert == true` (Turnitin-Purple paraphrase spin). Fail closed to `needs_review` when retries exhaust.
- Never perform 1:1 synonym spinning, homoglyph insertion, zero-width Unicode obfuscation, deliberate typos, or citation fabrication.
- Always include the `OFFLINE_PROXY_DISCLAIMER`: Mode B is an empirically calibrated offline statistical proxy, never official Turnitin clearance.

## 3-Axis Profile Controls
Honor `readability` (`high_school|university|masters|phd|journalist|general`), `purpose` (`academic|journal_q1|thesis|technical_report|grant|general`), `strength` (`light|balanced|enhanced|maximum`), `voice_policy` (`third_person_strict|first_person_allowed`), `freeze_terms`, `locked_sentences`, and `turnitin_report`.

## Slash Commands, Skills & Subagents
- **Slash Commands:** `/humanize`, `/detect-ai`, `/turnitin-fix`, `/humanize-swarm`
- **Skills:** `academic-prose-humanizer`, `turnitin-report-remediator`, `ai-prose-auditor`, `editorial-humanizer-swarm`
- **Subagents:** `diagnostician`, `structural-rewriter`, `semantic-critic`, `voice-editor`, `blind-auditor`
- **MCP Server (`python -B -m prose_humanizer mcp-serve`, 21 tools):** 6 `harness_*` event tools + 15 `local_*` direct Turnitin/detector/rewriter/grammar/similarity/handoff tools.
