---
description: Mode A surgical Turnitin AI Writing (Cyan+Purple) or Similarity report remediation with SHA-256 clean-sentence locks and BB-1 through BB-4 boundary bridges.
argument-hint: "<turnitin-report.pdf|json|md> --source <manuscript.tex|md|docx|txt> [--readability phd] [--purpose journal_q1] [--strength enhanced] [--freeze-terms '...']"
---

# /turnitin-fix — Mode A Turnitin Report Remediation

Execute surgical Mode A remediation on `$ARGUMENTS` using the `turnitin-report-remediator` skill.

## Steps
1. Call `local_ingest_turnitin` with `report_path` and `source_path`.
   - If `SIM_CLASSIC` returns `RASTERIZED_REPORT_DETECTED`, stop immediately and explain that the scanned PDF cannot be safely parsed.
   - Report detected format (`AI_V2_DUAL`, `AI_V3_UNIFIED`, `SIM_MODERN`, `JSON_ADAPTER`, `MARKDOWN_FLAG_MAP`) and counts of `PURPLE`, `CYAN`, `SIMILARITY`, `WHITE` (`LOCKED_CLEAN`), and `UNMATCHED_NEW`.
2. Start a Mode A session via `harness_start_session` with `turnitin_report`, resolved 3-axis controls (`readability`, `purpose`, `strength`), `voice_policy`, `freeze_terms`, and `locked_sentences`.
3. Process flagged spans in `PURPLE`-first priority via `harness_next_span` -> `OP-1`–`OP-8` structural decompression (strictly preserving `⟦...⟧` sentinels, `BB-1` read-only locked neighbors, and `BB-3` canonical seam nouns) -> `harness_submit_candidate`.
4. Verify `BB-4` seam windows and record independent `harness_record_audit`.
5. Patch atomically via `harness_apply_and_certify`, verifying `100%` SHA-256 clean-sentence lock parity (`0.0%` byte drift on all `WHITE` sentences) and `0` leaked sentinels.

## Reminder
Include the `OFFLINE_PROXY_DISCLAIMER` and note that institutional Turnitin re-submission remains the sole authoritative check. For `SIM_MODERN` spans, prioritize proper quotation and citation rather than obfuscation.
