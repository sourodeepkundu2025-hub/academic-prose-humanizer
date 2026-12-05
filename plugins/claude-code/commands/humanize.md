---
description: Humanize and structurally de-template an academic manuscript or passage through the fail-closed D1-D10 event harness with full 3-axis controls.
argument-hint: "<path-or-text> [--readability phd] [--purpose journal_q1] [--strength enhanced] [--voice third_person_strict] [--freeze-terms 'Term1,Term2'] [--turnitin report.pdf]"
---

# /humanize — Fail-Closed Academic Prose Humanization

Execute the **Academic Prose Humanizer** v3.0 event-driven harness on `$ARGUMENTS`.

## 1. Parse User Controls
Extract any explicit overrides from `$ARGUMENTS` (falling back to defaults from `contracts/presets.toml`):
- `readability`: `high_school | university | masters | phd | journalist | general` (default `university`)
- `purpose`: `academic | journal_q1 | thesis | technical_report | grant | general` (default `academic`)
- `strength`: `light | balanced | enhanced | maximum` (default `enhanced`)
- `voice_policy`: `third_person_strict | first_person_allowed` (default `third_person_strict`)
- `freeze_terms`: comma-separated custom protected terms pinned to `⟦TERM_###⟧`
- `locked_sentences`: verbatim sentences locked via SHA-256 hashes
- `turnitin_report`: optional Turnitin PDF/JSON/MD report path (switches targeting to Mode A)

## 2. Run the Event-Driven Harness Loop
1. Call `harness_start_session` (or CLI `prose-humanize harness start`) with the target source and resolved controls.
2. Loop `harness_next_span` -> structural decompression (`OP-1`–`OP-8`, keeping every `⟦...⟧` sentinel verbatim once and never echoing `BB-1` read-only locked neighbors) -> `harness_submit_candidate`.
3. Respect `D1`–`D10` and `spin_alert == false` hard rejection gates. Retry with diagnostic feedback within budget; leave exhausted spans fail-closed (`needs_review`).
4. Obtain independent verification and record `harness_record_audit`.
5. Call `harness_apply_and_certify` to write the output manuscript atomically with `100%` SHA-256 clean-lock parity and emit the audit receipt.

## 3. Output Summary
Report before/after Mode B risk, `spin_alert` status, `eradicated` vs `needs_review` counts, `D1`–`D10` & SHA-256 lock confirmation, output file paths, and the mandatory `OFFLINE_PROXY_DISCLAIMER` (Mode B is an offline proxy, never official Turnitin clearance).
