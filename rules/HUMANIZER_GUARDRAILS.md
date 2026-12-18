# Academic Prose Humanizer — Global Editorial & Safety Guardrails (v3.1)

These rules govern every AI coding agent, editorial subagent, and humanization workflow operating with **Academic Prose Humanizer (`prose_humanizer` v3.1)** across Antigravity, Claude Code, OpenAI Codex, Cursor, and GitHub Copilot.

## 1. Non-Negotiable Safety & Integrity Invariants

1. **Fail-Closed Verification Only:** Never patch unverified LLM prose directly into a user's `.tex`, `.md`, `.docx`, or `.txt` manuscript. Every candidate rewrite must pass the deterministic 10-layer **`D1`–`D10`** invariant shield, **`FLU-6`** anti-compression/article guard, V3.1 structural-depth gates (`SeqRatio`, `order_concord`, `3g-Jaccard`), and hard **`BB-4`** seam check (`seam_p <= 0.42`) before acceptance. If retries exhaust, preserve the original span verbatim and mark it `NEEDS_REVIEW` — **never accept degraded candidates (`forbid_final_pass_degradation_accept = true`)**.
2. **SHA-256 Clean-Sentence Locks (`LOCKED_CLEAN` / `LOCKED_WHITE`):** Sentences classified as clean (`<15%` highlighted in Mode A Turnitin reports, below threshold in Mode B, or explicitly listed in `locked_sentences`) are protected by dual SHA-256 hashes (`raw_sha256` + `canonical_sha256`). Zero byte drift (`0.0%`) is allowed on locked sentences.
3. **Strict 1-to-1 Sentinel Bijection (`⟦KIND_NNN⟧`):** Immutable manuscript elements — citations (`⟦CITE_###⟧`), cross-references (`⟦REF_###⟧`), URLs/DOIs (`⟦URL_###⟧`), inline code (`⟦CODE_###⟧`), math (`⟦MATH_###⟧`), user-pinned `freeze_terms` (`⟦TERM_###⟧`), clinical/bio/ML standards and identifiers, and numbers/intervals/inequalities (`⟦NUM_###⟧`) — are frozen before rewriting. Every sentinel MUST appear verbatim, unmodified, and exactly once in any candidate output. Preserve protected hyphenated compounds (`heavy-hex`, `out-of-fold`, `leave-one-out`, `state-of-the-art`, `cross-validation`, `two-qubit`, `mid-circuit`, `zero-import`, `all-offered`).
4. **Zero Adversarial Obfuscation or Word-Spinning:** Never perform 1:1 synonym cycling, QuillBot-style cleft wrapping, back-translation, homoglyph substitution, zero-width Unicode injection, intentional typos, or citation fabrication.
5. **Honest Proxy Framing (`OFFLINE_PROXY_DISCLAIMER` & `neural_unavailable_warning`):** Always remind users that Mode B v3.1 (dual-channel `Tier1_ZeroML_AntiGoodhart_13f` + `AntiCompression_Guard_v31` and optional `<=25%` capped `Tier3_Hybrid_AntiGoodhart_18f`) is a locally calibrated offline statistical risk proxy — **never official Turnitin AI clearance**. Whenever `--mode hybrid` falls back to `zero_ml`, explicitly report **`neural_unavailable_warning`**.
6. **Secret & Data Confidentiality:** Never log, echo, persist to SQLite history, or commit provider API keys. Keep embargoed manuscripts and clinical/PHI text strictly offline (`deterministic_offline` or local `ollama` / `openai_compat`).

## 2. Canonical V3.1 Event-Driven Harness Loop

For any multi-sentence or full-manuscript revision, drive the revision through the fail-closed v3.1 event harness (backed by declarative contracts in `contracts/{harness,presets,invariants,routing,team}.toml` and lifecycle hooks in `hooks/`):

1. **Start Session:** Call `harness_start_session` (or `prose-humanize harness start`) with the source manuscript, optional `turnitin_report` (Mode A), 3-axis controls (`readability`, `purpose`, `strength`), `voice_policy`, `freeze_terms`, and `locked_sentences`. Record `document_white_profile` (adaptive `WHITE`-anchored `MTLD`) and `BB-5` neighbor-bleed tags.
2. **Pull Next Span:** Call `harness_next_span` (or `prose-humanize harness next`) to retrieve 1 contiguous target span per packet with `⟦...⟧` frozen sentinels, read-only locked neighbors (`BB-1`), canonical seam nouns (`BB-3`), and V3.1 operator prescriptions (`OP-1`–`OP-9`, incl. `OP-1b`, `OP-4b`, anti-Goodhart `OP-5`, `OP-9`).
3. **Rewrite Structurally Outside Sentinels:** Re-realize clause trees and discourse order (`OP-1b`/`OP-4b`/`OP-9`, never synonym-spinning) within the calibrated V3.1 target bands below.
4. **Gate & Submit Candidate:** Call `harness_submit_candidate` (or `prose-humanize harness submit`) to run sentinel restoration, `D1`–`D10` + `FLU-6` verification, Mode B v3.1 dual-channel risk + Purple-Spin scoring, structural-depth/anti-compression checks, and hard `BB-4` seam-window gating (`seam_p <= 0.42`). Retry with diagnostic feedback if unconverged; fail closed (`NEEDS_REVIEW`) if retries exhaust.
5. **Independent Blind Audit:** Call `harness_record_audit` (or `prose-humanize harness audit`) from an independent reviewer role (`blind-auditor` — never the span author) after verifying semantic fidelity, claim modality (`D10`), `articles_per_1k`, `prep_art_ratio`, `SeqRatio`, `order_concord`, `adj_delta_sl`, `hot_windows_250w`, and `neural_unavailable_warning`.
6. **Atomic Patch, `BB-5` 250w Audit & Certify:** Call `harness_apply_and_certify` (or `prose-humanize harness apply`) to run the pre-certify **`BB-5` full-manuscript 250w overlapping sliding-window & `LOCKED_WHITE` bleed audit**, write the patched manuscript atomically (preserving one-sentence-per-line layout), and emit a cryptographic receipt with `100%` SHA-256 clean-sentence lock parity and `0` leaked sentinels.
7. **Contract Validation:** Call `harness_validate_contracts` (or `prose-humanize harness validate-contracts`) whenever verifying environment or contract parity.

## 3. Calibrated V3.1 Target Bands, Operators & 3-Axis Controls

Target the empirically calibrated V3.1 scholarly distribution (anti-Goodhart, anti-compression, deep structural re-anchoring):
- **`OP-1` / `OP-1b` (Articles, Analytic `of`/Finite Clauses & Non-Protected Hyphen Unwinding):** `func_share` `25%–32%`, **`articles_per_1k >= 42/1k`** (academic `>= 40/1k`), **`prep_to_article_ratio <= 2.8`** (balanced `<= 3.4`), `hyphen_1k <= 55/1k`; allow `+8%` to `+18%` analytic expansion when telegraphic (`articles < 38/1k`). Enforce **`FLU-6`** (zero article starvation, zero preposition stuffing, zero doubled determiners `the the`/`a the`/`in the an`, zero `the ⟦MATH⟧`).
- **`OP-2` / `OP-9` (Asymmetric Cadence & Discourse-Level Re-Anchoring):** Pair `10–16w` anchor claims with `26–38w` analytical sentences (`CV` `0.38–0.46`, `>= 0.40` multi-sent; **`adj_delta_sl >= 11w`**; `IQR` `12–16w`; mean `18–28w`; hard max `<= 45w`). Invert cause<->effect, method<->finding, subordinate<->main clause order, or sentence order on `>= 40w` / multi-sentence spans (**`SeqRatio <= 0.56`** enhanced / `<= 0.48` max; **`order_concord <= 0.70`** enhanced / `<= 0.60` max; `3g-Jaccard` `0.15–0.30`).
- **`OP-4b` (Symmetric Parallelism Demolition):** Ban `despite X-ing ... despite Y-ing`, `X without A do B, and Y without C do D`, `while X-ing ... while Y-ing`, and mirrored `;`/`:` clause pairs.
- **`OP-5` (Anti-Goodhart Opener Balance):** NEVER crush `gen_op_pct` to `0%` or spam bare-acronym/domain-stack openers (`op_dom_pct > 30%`) — natural `"The ..."`, `"A ..."`, `"In the ..."` openers (`5%–15%`) are REQUIRED!
- **Adaptive `WHITE`-Anchored `MTLD`:** `190–235` default, or `min(preset_max, max(155, doc_white_mtld + 35))` whenever Mode A `document_white_profile` exists; reuse canonical domain nouns across seams.
- **Academic passive/copular share:** `18%–30%`; **Word-count delta:** `-15%` to `+20%` (hard cap `+25%`).
- **Paraphrase-Spin Alert (`spin_alert`):** MUST be `false` (zero QuillBot clefts, zero mixed UK/US spelling, zero Kobak-2025 buzzword clusters, zero stacked fronted transitions).

Expose and honor all user controls consistently:
- `readability`: `high_school | university | masters | phd | journalist | general`
- `purpose`: `academic | journal_q1 | thesis | technical_report | grant | general`
- `strength`: `light | balanced | enhanced | maximum`
- `voice_policy`: `third_person_strict | first_person_allowed`
- `freeze_terms`: custom case-sensitive protected terms (`⟦TERM_###⟧`)
- `locked_sentences`: verbatim clean sentences enforced via SHA-256 locks
- `turnitin_report`: optional Turnitin AI Writing (`AI_V2_DUAL`, `AI_V3_UNIFIED`) or Similarity (`SIM_MODERN`, `SIM_CLASSIC`) PDF, JSON, or Markdown flag map

## 4. Ten-Layer `D1`–`D10` Hard-Rejection Checklist

- **`D1`** Markup, citations, cross-refs, math delimiters, bare LaTeX commands, and `⟦...⟧` sentinel bijection
- **`D2`** Casing integrity (zero spurious mid-sentence Title-Case eruptions; zero lowercase sentence-start collapse)
- **`D3`** Exact preservation of acronyms, clinical/bio standards (`TRIPOD+AI`, `DICOM-SR`, `HL7 FHIR`, `WHO CNS5`), gene/cell tokens (`PHF5A`, `CD8+`, `EA.hy926`), datasets, and `freeze_terms`
- **`D4`** Numeric exactness, leading-dot decimals, inequalities (`<`, `>=`), intervals (`±`), units (`pp` vs `%`), named statistical tests (`paired t-test`, `Wilcoxon`), and verbal thresholds
- **`D5`** Semantic polarity, negation (`with` vs `with no`), scientific antonyms, and causal direction
- **`D6`** Clause/sentence completeness and structural headings (`Index Terms—`, numbered headings)
- **`D7`** Mechanics hygiene (zero stutters, zero prose em-dashes or spaced hyphens, zero `>45w` run-ons, zero LLM chat preambles, zero academic contractions)
- **`D8`** Scholarly register (zero 2nd-person `you/your`; zero 1st-person under `third_person_strict`; zero unescaped `&`; word-bloat cap)
- **`D9`** Exact paragraph-count parity and preserved single-`\n` structural breaks
- **`D10`** Zero cross-span ordinal collisions (`Thirdly` repeated) and zero Tier-0 claim-strength inflation

## 5. Available Local Stdio MCP Tools (`21` Tools)

Run via `python -B -m prose_humanizer mcp-serve`:
- **Harness Core (6):** `harness_start_session`, `harness_next_span`, `harness_submit_candidate`, `harness_record_audit`, `harness_apply_and_certify`, `harness_validate_contracts`
- **Direct Analysis, Rewrite & QA (15):** `local_detect`, `local_humanize`, `local_ingest_turnitin`, `local_prepare_plan`, `local_verify_rewrite`, `local_apply_patch`, `local_batch_audit`, `local_grammar_check`, `local_grammar_fix`, `local_similarity_check`, `local_batch_humanize`, `local_history_list`, `local_rewrite_sentence`, `local_handoff_prepare`, `local_handoff_verify`
