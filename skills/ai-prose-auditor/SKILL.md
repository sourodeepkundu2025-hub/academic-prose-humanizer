---
name: ai-prose-auditor
description: Report-free Mode B offline AI-risk audit, Turnitin-Purple Paraphrase-Spin alert detection, Most AI and Most Human sentence jump diagnostics, academic grammar checking with sentinel-safe auto-fix, originality k-shingle similarity checking, and optional capped hybrid neural scoring. Use when the user wants to inspect, score, audit, or QA an academic manuscript or passage without blindly rewriting it.
license: MIT
---

# AI Prose Auditor (Mode B Offline Diagnostics & Quality Suite)

Use this skill for **read-only diagnostics and targeted quality assurance** when the user does not have a Turnitin report (or wants a pre-submission / post-rewrite quality audit).

> **Mandatory Proxy Notice (`OFFLINE_PROXY_DISCLAIMER`):** Always state clearly in every audit report that Mode B (`Tier1_ZeroML_AntiGoodhart_13f` and optional `<=25%` capped `Tier3_Hybrid_AntiGoodhart_18f`) is a locally calibrated offline statistical risk proxy trained via Leave-One-Manuscript-Out CV — **never official Turnitin AI clearance**.

## Audit Capabilities & Exact MCP / CLI Mapping

| Audit Task | MCP Tool | CLI Command |
|---|---|---|
| Mode B AI-Risk + Purple-Spin + Sentence Rankings | `local_detect` | `prose-humanize detect <file> --mode zero_ml\|hybrid --threshold 0.42` |
| Multi-Passage / Multi-File Batch Audit (up to 50) | `local_batch_audit` | `prose-humanize batch <manifest.json> --operation detect` |
| Academic Grammar, Casing, UK/US & Cliché Lint | `local_grammar_check` | `prose-humanize grammar <file> --voice-policy third_person_strict` |
| Sentinel-Safe Grammar & Spelling Auto-Fix | `local_grammar_fix` | `prose-humanize grammar <file> --fix --out <fixed>` |
| Word `k`-Shingle Originality & Similarity Guard | `local_similarity_check` | `prose-humanize similarity <file> --ref <ref_file> --shingle-size 5` |
| `D1`–`D10` Before/After Diff Verification | `local_verify_rewrite` | `prose-humanize verify-span --original <orig> --candidate <cand>` |

## Step-by-Step Audit Protocol

### Step 1: Run Calibrated Mode B Detection (`local_detect`)
1. Call `local_detect` with `source_path` (or `text`), `mode="zero_ml"` (default `<10 ms` pure stdlib) or `mode="hybrid"` (if the user explicitly requests optional local CPU neural scoring, hard-capped at `<=25%` blend weight `0.75 * p_tier1 + 0.25 * p_tier3` with automatic fallback to `zero_ml`).
2. Extract and report:
   - Overall risk score (`0–100`), `human_probability_0_100`, `confidence_summary`, and tier:
     - `0.00–34.99`: `WHITE_CLEAN` (`likely_human`)
     - `35.00–41.99`: `LOW_WATCH` (`borderline`)
     - `42.00–57.99`: `MODERATE_RISK` (`likely_ai`)
     - `>= 58.00`: `HIGH_RISK` (`likely_ai`)
   - **Purple-Spin Alert (`spin_alert`):** Flag immediately if `true` (`likely_ai_paraphrased`), listing every triggered QuillBot cleft, Kobak-2025 buzzword, stacked fronted transition, or mixed UK/US spelling pair.
   - **Stylometric Feature Telemetry (`tier1_13f`):** Compare `func_word_pct` (`25–32%`), sentence-length `CV` (`0.38–0.46`), `IQR` (`12–16w`), `MTLD` (`190–235`), passive ratio (`18–30%`), `gen_op_pct`, `anti_100w`, and `tri_100w` against target bands.
   - **`Most AI` / `Most Human` Jump Diagnostics:** Surface top entries from `most_ai_sentences` (highest-risk rewrite targets with exact offsets/indices) and `most_human_sentences` (clean anchor prose to preserve as `LOCKED_CLEAN`).

### Step 2: Run Academic Grammar & Style Inspection (`local_grammar_check`)
1. Call `local_grammar_check` with `voice_policy` (`third_person_strict` or `first_person_allowed`) and `spelling_preference` (`auto`, `us`, or `uk`).
2. Report `score_0_100`, severity breakdown, and concrete issues (spurious Title-Case, duplicate stutters, unclosed LaTeX delimiters, mixed UK/US spelling, contractions, Kobak clichés, pronoun voice leaks).
3. **Only if the user asks to apply deterministic grammar repairs:** run `local_grammar_fix` (optionally passing `protected_terms` / `freeze_terms` and `safe_only=true`) so fixes operate strictly outside `⟦...⟧` sentinels, then verify `D1`–`D10` parity via `local_verify_rewrite`.

### Step 3: Run Originality / Similarity Guard (When References Exist)
1. When the user supplies reference drafts, prior publications, or a Turnitin similarity map, call `local_similarity_check` (`shingle_size=5` default).
2. Report `originality_score_0_100`, `similarity_pct`, and contiguous `matched_spans`. Remind the user to quote and cite overlapping source material properly rather than spinning it.

### Step 4: Deliver Actionable Diagnostic Triage
Conclude with:
1. Executive Scorecard table (`Risk`, `% Human-Like`, `Spin Alert`, `Grammar Score`, `Originality Score`, `Hybrid Neural Status`).
2. Prioritized `Most AI` sentence jump list with exact `OP-1`–`OP-8` operator prescriptions and `Most Human` sentences recommended for `locked_sentences`.
3. Clear next-step recommendation (e.g., invoke `academic-prose-humanizer` harness or `local_rewrite_sentence` on flagged indices only).
4. Explicit `OFFLINE_PROXY_DISCLAIMER`.

For complete feature weights and defect definitions, consult [Humanization Science](../academic-prose-humanizer/references/humanization_science.md) and [Defect Guardrails](../academic-prose-humanizer/references/defect_guardrails.md).
