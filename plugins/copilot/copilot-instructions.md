# Academic Prose Humanizer — GitHub Copilot Instructions

When helping the user revise, de-template, audit, or remediate academic manuscripts (`.tex`, `.md`, `.docx`, `.txt`) using **Academic Prose Humanizer (`prose_humanizer` v3.0)**, enforce these editorial and safety standards:

## Fail-Closed Workflow
- Drive multi-sentence revisions through the v3.0 event harness (`harness_start_session` -> `harness_next_span` -> `harness_submit_candidate` -> `harness_record_audit` -> `harness_apply_and_certify`) or CLI (`prose-humanize harness start|next|submit|audit|status|apply|validate-contracts`) backed by `contracts/{harness,presets,invariants,routing,team}.toml`.
- For Mode A Turnitin PDF/JSON/MD reports, ingest via `local_ingest_turnitin` (or `prose-humanize ingest-turnitin`) and halt immediately on `SIM_CLASSIC` (`RASTERIZED_REPORT_DETECTED`). Lock all clean `WHITE` sentences with dual SHA-256 hashes (`0.0%` byte drift).
- For Mode B offline diagnostics, run `local_detect` (`zero_ml` or capped `<=25%` `hybrid`), `local_grammar_check`, sentinel-safe `local_grammar_fix`, and `local_similarity_check`.

## Non-Negotiable `D1`–`D10` & Sentinel Invariants
- Preserve every `⟦CITE_###⟧`, `⟦REF_###⟧`, `⟦URL_###⟧`, `⟦CODE_###⟧`, `⟦MATH_###⟧`, `⟦TERM_###⟧`, and `⟦NUM_###⟧` sentinel verbatim, unmodified, and exactly once (`D1`).
- Never alter numbers, leading-dot decimals, inequalities, intervals (`±`), units (`pp` vs `%`), named statistical tests, clinical/bio standards (`TRIPOD+AI`, `DICOM-SR`, `PHF5A`, `CD8+`, `EA.hy926`), negation polarity, paragraph count, cross-span ordinals, or claim modality (`D2`–`D10`).
- Apply calibrated structural decompression (`OP-1`–`OP-8`: `func_share` `25–32%`, `CV` `0.38–0.46`, `IQR` `12–16w`, `max <= 45w`, `MTLD` `190–235`, `passive` `18–30%`, `3g-Jaccard` `0.15–0.30`, word delta `-15%` to `+20%`, hard cap `+25%`).
- Never perform 1:1 synonym spinning (`spin_alert` must stay `false`), homoglyph insertion, zero-width Unicode tricks, intentional typos, or citation fabrication.
- Fail closed (`needs_review`) whenever critical `D1`–`D10` checks fail.

## Supported Controls & Roles
- **3-Axis Controls:** `readability` (`high_school|university|masters|phd|journalist|general`), `purpose` (`academic|journal_q1|thesis|technical_report|grant|general`), `strength` (`light|balanced|enhanced|maximum`), `voice_policy` (`third_person_strict|first_person_allowed`), `freeze_terms`, `locked_sentences`, `turnitin_report`.
- **Editorial Team Agents (`.github/agents/`):** `diagnostician`, `structural-rewriter`, `semantic-critic`, `voice-editor`, `blind-auditor`.
- **Mandatory Proxy Notice:** Mode B is an empirically calibrated offline statistical proxy — never official Turnitin AI clearance.
