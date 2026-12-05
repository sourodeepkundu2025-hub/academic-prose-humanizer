---
name: turnitin-report-remediator
description: Mode A surgical remediation of Turnitin AI Writing Cyan and Purple highlight PDFs, Turnitin Similarity PDFs, and structured JSON or Markdown flag maps. Use when the user supplies a Turnitin report alongside a LaTeX, Markdown, DOCX, or text manuscript and wants only flagged spans rewritten while locking every clean WHITE sentence with SHA-256 hashes and preserving BB-1 through BB-4 boundary bridges.
license: MIT
---

# Turnitin Report Remediator (Mode A)

Use this skill whenever the user provides a **Turnitin AI Writing Report** (`AI_V2_DUAL` Cyan+Purple or `AI_V3_UNIFIED` Cyan), a **Turnitin Similarity Report** (`SIM_MODERN` or `SIM_CLASSIC`), or a structured JSON/Markdown flag map alongside their manuscript (`.tex`, `.md`, `.docx`, `.txt`).

## Core Guarantee

Every sentence classified as clean (`WHITE`, `<15%` highlighted tokens) is cryptographically locked with dual SHA-256 hashes (`raw_sha256` + `canonical_sha256`). **Never edit, reformat, or drift a single byte of a `LOCKED_CLEAN` sentence.**

## Mode A Remediation Workflow

### Step 1: Ingest & Verify Report Format
1. Call `local_ingest_turnitin` (or CLI `prose-humanize ingest-turnitin <report> --source <manuscript> --out turnitin_map.json`) with `report_path` and `source_path`.
2. Inspect the detected format:
   - `AI_V2_DUAL`: Dual-layer Cyan (AI-generated) + Purple (AI-paraphrased, prioritized when `purple_ov >= 0.30` and `>= cyan_ov`). Treat Purple spans as **highest priority** for anti-spin structural reconstruction.
   - `AI_V3_UNIFIED`: Unified Cyan AI highlights + clean `WHITE` sentences.
   - `SIM_MODERN`: 5-color highlights with white-on-color badge digits stripped; captures `source_id` and flags `>=25%` matched sentences. (Remind the user to cite/quote verbatim sources properly rather than disguising unattributed copying.)
   - `SIM_CLASSIC`: Returns explicit `RASTERIZED_REPORT_DETECTED` error because the PDF contains scanned/rasterized page images with `<50` extractable body characters. **Stop and report the rasterized error clearly** — never treat it as `0%` clean!
   - `JSON_ADAPTER` / `MARKDOWN_FLAG_MAP`: Zero-dependency structured flag maps.
3. Confirm counts of `CYAN`, `PURPLE`, `SIMILARITY`, `WHITE` (`LOCKED_CLEAN`), and `UNMATCHED_NEW` (sentences added after the report, automatically triaged by Mode B).

### Step 2: Launch Mode A Harness Session with Locks & Bridges
1. Call `harness_start_session` (CLI: `prose-humanize harness start`) passing:
   - `source_path`
   - `turnitin_report` (original report or ingested manifest path)
   - 3-axis profile: `readability` (`high_school|university|masters|phd|journalist|general`), `purpose` (`academic|journal_q1|thesis|technical_report|grant|general`), `strength` (`light|balanced|enhanced|maximum`)
   - `voice_policy` (`third_person_strict|first_person_allowed`), `freeze_terms`, and any extra `locked_sentences`
2. Alternatively, for manual plan inspection, call `local_prepare_plan` with `source_path` and `turnitin_path`.

### Step 3: Remediate Span-by-Span Honoring `BB-1`–`BB-4`
Loop `harness_next_span` -> rewrite -> `harness_submit_candidate` until zero pending spans remain:
- **`BB-1` (Read-Only Context Bridges):** Use `context_before_locked_readonly` and `context_after_locked_readonly` to keep pronoun antecedents, verb tense, and discourse flow smooth. **NEVER repeat read-only neighbor sentences in your output.**
- **`BB-2` (Contiguous Grouping, 1 Span per Packet):** Adjacent flagged sentences inside one paragraph are grouped together so you can shape sentence-length burstiness (`CV` `0.38–0.46`, `IQR` `12–16w`, `max <= 45w`) holistically.
- **`BB-3` (Canonical Seam Nouns):** Reuse the domain terms in `canonical_seam_nouns` verbatim across locked/editable seams instead of cycling synonyms.
- **`BB-4` (Seam-Window Verification):** `harness_submit_candidate` evaluates your span joined with its locked neighbors to catch ordinal collisions (`D10`) and boundary risk spikes.
- **Purple-Span Priority:** For `PURPLE` spans, eliminate QuillBot clefts (`In order to`, `A core feature of ... is`, `is what spurred`), stacked transitions (`Furthermore,`, `Moreover,`), mixed UK/US spelling, and Kobak-2025 buzzwords via clause-tree re-realization (`OP-1`–`OP-8`), keeping every `⟦...⟧` sentinel verbatim once.
- **Fail-Closed Gate:** Any critical `D1`–`D10` defect or `spin_alert == true` triggers hard rejection with diagnostic retry feedback. If retries exhaust, retain original text (`needs_review`).

### Step 4: Audit & Atomic Certified Patch
1. Record independent verification via `harness_record_audit` (verifying `D1`–`D10`, semantic equivalence, and `SIM_MODERN` proper attribution if similarity-driven).
2. Execute `harness_apply_and_certify` (or `local_apply_patch` for standalone plan flows) to patch `.tex`/`.md`/`.docx`/`.txt` atomically and generate the SHA-256 verification receipt.
3. Confirm in your final report:
   - `100%` SHA-256 clean-sentence lock parity (`0.0%` byte drift on all `WHITE` sentences)
   - `0` leaked `⟦...⟧` sentinels
   - Breakdown of `CYAN`, `PURPLE`, and `SIMILARITY` spans remediated vs. `needs_review`
   - Exact output manuscript path and receipt path, plus the offline-proxy disclaimer that institutional Turnitin re-submission remains the sole authoritative check.

For full reference tables on the 9 PDF layout fixes, sentinel freezing order, and `D1`–`D10` rules, consult [Turnitin & Locks Reference](../academic-prose-humanizer/references/turnitin_and_locks.md) and [Defect Guardrails](../academic-prose-humanizer/references/defect_guardrails.md).
