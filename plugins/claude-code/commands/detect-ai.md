---
description: Run a report-free Mode B offline AI-risk, Purple-Spin, Most AI/Most Human jump, academic grammar, and originality audit without editing the source file.
argument-hint: "<path-or-text> [--mode zero_ml|hybrid] [--voice third_person_strict] [--ref prior_draft.md] [--grammar-fix]"
---

# /detect-ai — Mode B Offline Risk, Purple-Spin & Academic QA Audit

Run a read-only diagnostic audit on `$ARGUMENTS` using the `ai-prose-auditor` skill and `prose_humanizer` MCP tools.

## Steps
1. Call `local_detect` (`mode="zero_ml"` by default, or capped `<=25%` `mode="hybrid"` if requested) on the target file or text.
2. Call `local_grammar_check` with resolved `voice_policy` (`third_person_strict` or `first_person_allowed`).
3. If `--ref` reference passages or a Turnitin similarity map are supplied, call `local_similarity_check` (`shingle_size=5`).
4. Only if `--grammar-fix` is explicitly requested, run sentinel-safe `local_grammar_fix` followed by `local_verify_rewrite` (`D1`–`D10` verification).

## Required Report
- Executive Scorecard: Mode B Risk (`0–100`), `% Human-Like`, Tier (`WHITE_CLEAN | LOW_WATCH | MODERATE_RISK | HIGH_RISK`), `spin_alert`, Grammar Score, and Originality Score (if run).
- Purple-Spin Diagnostics: list any QuillBot clefts, Kobak-2025 buzzwords, stacked transitions, or mixed UK/US spellings.
- `Most AI` Jump List (top flagged sentences with exact `OP-1`–`OP-8` fixes) and `Most Human` clean anchors recommended for `locked_sentences`.
- Explicit `OFFLINE_PROXY_DISCLAIMER`: Mode B is a calibrated offline statistical proxy, never official Turnitin AI clearance.
