---
name: turnitin-report-remediator
description: Mode A surgical remediation of Turnitin AI Writing Cyan and Purple highlight PDFs, Turnitin Similarity PDFs, and structured JSON or Markdown flag maps. Use when the user supplies a Turnitin report alongside a LaTeX, Markdown, DOCX, or text manuscript and wants only flagged spans rewritten via V3.1 OP-1b, OP-4b, OP-9, and anti-Goodhart OP-5 while locking every clean WHITE sentence with SHA-256 hashes and enforcing BB-1 through BB-5 and FLU-6.
license: MIT
---

# Turnitin Report Remediator (Mode A)

Use this skill whenever the user provides a **Turnitin AI Writing Report** (`AI_V2_DUAL` Cyan+Purple or `AI_V3_UNIFIED` Cyan), a **Turnitin Similarity Report** (`SIM_MODERN` or `SIM_CLASSIC`), or a structured JSON/Markdown flag map alongside their manuscript (`.tex`, `.md`, `.docx`, `.txt`).

## Core Guarantee

Every sentence classified as clean (`WHITE`, `<15%` highlighted tokens) is cryptographically locked with dual SHA-256 hashes (`raw_sha256` + `canonical_sha256`). **Never edit, reformat, or drift a single byte of a `LOCKED_CLEAN` sentence.**

## Mode A Remediation Workflow

### Step 1: Ingest & Verify Report Format (V3.1 `ING-1`–`ING-6` Hardened)
1. Call `local_ingest_turnitin` (or CLI `prose-humanize ingest-turnitin <report> --source <manuscript> --out turnitin_map.json`) with `report_path` and `source_path`. V3.1 handles arbitrary LaTeX abstracts (`\begin{abstract}`, `\section*{Abstract}`, `\abstract{...}`, `\noindent\textbf{\color{...}Abstract.}` — `ING-1`), prose-gated 2-column detection (`ING-2`), automatic margin `\linenumbers` stripping & `\footnotesize` `\tablenote` retention (`ING-3`), preamble `\newcommand`/`\renewcommand` expansion (`ING-4`), intervening-gap bleed suppression (`ING-5`), and indented `\item` / one-sentence-per-line preservation (`ING-6`).
2. Inspect the detected format:
   - `AI_V2_DUAL`: Dual-layer Cyan (AI-generated) + Purple (AI-paraphrased, prioritized when `purple_ov >= 0.30` and `>= cyan_ov`). Treat Purple spans as **highest priority** for anti-spin structural reconstruction.
   - `AI_V3_UNIFIED`: Unified Cyan AI highlights + clean `WHITE` sentences.
   - `SIM_MODERN`: 5-color highlights with white-on-color badge digits stripped; captures `source_id` and flags `>=25%` matched sentences. (Remind the user to cite/quote verbatim sources properly rather than disguising unattributed copying.)
   - `SIM_CLASSIC`: Returns explicit `RASTERIZED_REPORT_DETECTED` error because the PDF contains scanned/rasterized page images with `<50` extractable body characters. **Stop and report the rasterized error clearly** — never treat it as `0%` clean!
   - `JSON_ADAPTER` / `MARKDOWN_FLAG_MAP`: Zero-dependency structured flag maps.
3. Confirm counts of `CYAN` (including any `CYAN` Abstract sentences!), `PURPLE`, `SIMILARITY`, `WHITE` (`LOCKED_CLEAN`), and `UNMATCHED_NEW` (sentences added after the report, automatically triaged by Mode B v3.1).

### Step 2: Launch Mode A Harness Session with Locks, WHITE Anchor & Bridges
1. Call `harness_start_session` (CLI: `prose-humanize harness start`) passing:
   - `source_path`
   - `turnitin_report` (original report or ingested manifest path)
   - 3-axis profile: `readability` (`high_school|university|masters|phd|journalist|general`), `purpose` (`academic|journal_q1|thesis|technical_report|grant|general`), `strength` (`light|balanced|enhanced|maximum`)
   - `voice_policy` (`third_person_strict|first_person_allowed`), `freeze_terms`, and any extra `locked_sentences`
2. Inspect the computed **`document_white_profile`** (`median_mtld`, `articles_per_1k`, `prep_art_ratio`, `cv_sl`, `adj_delta_sl`) used for adaptive `WHITE`-anchored `MTLD` (`min(preset_max, max(155, doc_white_mtld + 35))`) and the `BB-5` `adjacent_locked_white_bleed_risk` span flags (e.g., Introduction spans bordering a locked Abstract). Alternatively, call `local_prepare_plan` for manual inspection.

### Step 3: Remediate Span-by-Span Honoring `BB-1`–`BB-5`, `OP-1b`/`OP-4b`/`OP-9` & `FLU-6`
Loop `harness_next_span` -> rewrite -> `harness_submit_candidate` until zero pending spans remain:
- **`BB-1` (Read-Only Context Bridges):** Use `context_before_locked_readonly` and `context_after_locked_readonly` to keep pronoun antecedents, verb tense, and discourse flow smooth. **NEVER repeat read-only neighbor sentences in your output.**
- **`BB-2` (Contiguous Grouping, 1 Span per Packet):** Adjacent flagged sentences inside one paragraph are grouped together so you can shape asymmetric sentence-length burstiness (`CV >= 0.40`, `adj_delta_sl >= 11w`, `IQR 12–16w`, `max <= 45w`) holistically.
- **`BB-3` (Canonical Seam Nouns):** Reuse the domain terms in `canonical_seam_nouns` verbatim across locked/editable seams instead of cycling synonyms.
- **`BB-4` (Hard Seam-Window Gate):** `harness_submit_candidate` hard-gates your span joined with its locked neighbors (`seam_p <= 0.42`, zero `D10` ordinal collisions).
- **`OP-1b`, `OP-4b`, Anti-Goodhart `OP-5` & `OP-9`:** Restore natural articles (`articles_per_1k >= 42`, `prep_to_article_ratio <= 2.8`, zero `FLU-6` double determiners or broken sentinel articles), unwind non-frozen hyphenated modifiers into post-nominal `of`/`that`/`which` clauses (`hyphen_1k <= 55`, allowing `+8%..+18%` expansion when telegraphic), demolish mirrored parallelisms (`despite X-ing ... despite Y-ing`, `X without A..., and Y without C...`), NEVER crush `gen_op_pct` to `0%` or spam bare domain openers (`op_dom_pct <= 30%`, keep `The/A/In the` openers at `5%–15%`), and invert cause<->effect / method<->finding / sentence order (`SeqRatio <= 0.56`, `order_concord <= 0.70`, `3g-Jaccard <= 0.30`).
- **Purple-Span Priority:** For `PURPLE` spans, eliminate QuillBot clefts (`In order to`, `A core feature of ... is`, `is what spurred`), stacked transitions (`Furthermore,`, `Moreover,`), mixed UK/US spelling, and Kobak-2025 buzzwords while keeping every `⟦...⟧` sentinel verbatim once.
- **Fail-Closed V3.1 Gate:** Any critical `D1`–`D10` defect, `FLU-6` failure, `spin_alert == true`, hard `BB-4` spike (`> 0.42`), or unmet structural-depth/anti-compression bound triggers hard rejection with diagnostic retry feedback. If retries exhaust, the harness fails closed to `NEEDS_REVIEW` (never accepting degraded candidates!).

### Step 4: Independent Audit, `BB-5` 250w Window Audit & Atomic Certified Patch
1. Record independent verification via `harness_record_audit` (`blind-auditor`), explicitly verifying `D1`–`D10`, semantic equivalence, `articles_per_1k`, `prep_art_ratio`, `SeqRatio`, `order_concord`, `adj_delta_sl`, `hot_windows_250w`, `neural_unavailable_warning`, and `SIM_MODERN` proper attribution if similarity-driven.
2. Execute `harness_apply_and_certify` (or `local_apply_patch` for standalone plan flows) to run the pre-certify **`BB-5` full-manuscript 250w overlapping sliding-window & `LOCKED_WHITE` neighbor bleed audit**, patch `.tex`/`.md`/`.docx`/`.txt` atomically (preserving one-sentence-per-line layout), and generate the SHA-256 verification receipt.
3. Confirm in your final report:
   - `100%` SHA-256 clean-sentence lock parity (`0.0%` byte drift on all `WHITE` sentences)
   - `0` leaked `⟦...⟧` sentinels and `BB-5` `hot_windows_250w` / `locked_white_bleed_warnings` summary
   - Breakdown of `CYAN` (including Abstract), `PURPLE`, and `SIMILARITY` spans remediated vs. `NEEDS_REVIEW`
   - Exact output manuscript path and receipt path, plus `neural_unavailable_warning` (if applicable) and the offline-proxy disclaimer that institutional Turnitin re-submission remains the sole authoritative check.

For full reference tables on the 9 PDF layout fixes, sentinel freezing order, and `D1`–`D10` rules, consult [Turnitin & Locks Reference](../academic-prose-humanizer/references/turnitin_and_locks.md) and [Defect Guardrails](../academic-prose-humanizer/references/defect_guardrails.md).
