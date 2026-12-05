# Academic Prose Humanizer — OpenAI Codex Agent Guide

Use the **Academic Prose Humanizer (`prose_humanizer` v3.0)** add-on pack for fail-closed scholarly prose editing, Turnitin Mode A remediation, Mode B offline auditing, and multi-section editorial swarms.

## Mandatory Protocol
1. **Event-Driven Harness First:** Drive multi-sentence revisions via `harness_start_session` -> `harness_next_span` -> `harness_submit_candidate` -> `harness_record_audit` -> `harness_apply_and_certify` (or CLI `prose-humanize harness start|next|submit|audit|status|apply|validate-contracts`).
2. **Zero Lock or Sentinel Drift:** Never edit `LOCKED_CLEAN` / `WHITE` SHA-256 sentences and never alter `⟦CITE_###⟧`, `⟦REF_###⟧`, `⟦MATH_###⟧`, `⟦NUM_###⟧`, `⟦TERM_###⟧`, `⟦CODE_###⟧`, or `⟦URL_###⟧` sentinels.
3. **Fail-Closed `D1`–`D10` & Anti-Purple-Spin Gate:** Hard-reject any candidate failing `D1`–`D10` or triggering `spin_alert == true`. Keep original span (`needs_review`) if retries exhaust.
4. **Calibrated Structural Operators (`OP-1`–`OP-8`):** Target `func_share` `25–32%`, `CV` `0.38–0.46`, `IQR` `12–16w`, `max <= 45w`, `MTLD` `190–235`, `passive` `18–30%`, `3g-Jaccard` `0.15–0.30`, word delta `-15%` to `+20%` (`+25%` hard cap). Never synonym-spin or insert homoglyphs/zero-width tricks.
5. **Honest Proxy Disclaimer:** Mode B (`Tier1_ZeroML_AntiGoodhart_13f` and optional `<=25%` capped `Tier3_Hybrid_AntiGoodhart_18f`) is a calibrated offline statistical proxy — never official Turnitin clearance.

## Controls, Contracts, Skills & Agents
- **3-Axis Controls:** `readability` (`high_school|university|masters|phd|journalist|general`), `purpose` (`academic|journal_q1|thesis|technical_report|grant|general`), `strength` (`light|balanced|enhanced|maximum`), `voice_policy` (`third_person_strict|first_person_allowed`), `freeze_terms`, `locked_sentences`, `turnitin_report`.
- **Declarative Contracts:** `contracts/{harness,presets,invariants,routing,team}.toml`
- **Installed Skills:** `academic-prose-humanizer`, `turnitin-report-remediator`, `ai-prose-auditor`, `editorial-humanizer-swarm`
- **5 Editorial Role Contracts (`.toml` & `.md`):** `diagnostician`, `structural-rewriter`, `semantic-critic`, `voice-editor`, `blind-auditor`
- **MCP Server (`academic_prose_humanizer`, 21 tools):** 6 `harness_*` tools + 15 `local_*` tools via `python -B -m prose_humanizer mcp-serve`.
