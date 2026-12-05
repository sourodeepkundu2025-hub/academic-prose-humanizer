# Mode A Turnitin Ingestion, SHA-256 Clean Locks, Boundary Bridges & Sentinel Freezing

## 1. Mode A Auto-Detected Input Formats (`turnitin_ingest.py`)

| Format ID | Source | Visual / Structural Signature | Handling |
|---|---|---|---|
| `AI_V2_DUAL` | Turnitin AI Writing PDF (Dual-Layer) | Cyan `(0.320, 0.777, 0.855)@0.40` + Purple `(0.715, 0.547, 0.984)@0.40` | Separates `CYAN` (AI-generated) and `PURPLE` (AI-paraphrased, prioritized when `purple_ov >= 0.30` and `>= cyan_ov`) |
| `AI_V3_UNIFIED` | Turnitin AI Writing PDF (Unified) | Cyan `@0.40` (with defensive Purple layer check) | Extracts unified AI highlights and clean `WHITE` sentences |
| `SIM_MODERN` | Modern Turnitin Similarity PDF | 5-color `@0.15` highlights + `#ffffff@1.0` source badges | Strips white badge digits, records `source_id`, flags `>=25%` matched sentences |
| `SIM_CLASSIC` | Legacy Rasterized Similarity PDF | Body pages `<50` chars with `>=1` raster image | Fails closed with explicit `RASTERIZED_REPORT_DETECTED` error instead of false `0%` clean pass |
| `JSON_ADAPTER` | Structured JSON flag map (`turnitin_manifest_v1` or `{sentences}` / `{flagged_excerpts}`) | Labels `WHITE`, `CYAN`, `PURPLE`, `SIMILARITY` | Pure Python stdlib (zero extra dependencies) |
| `MARKDOWN_FLAG_MAP` | Markdown lists (`## Cyan`, `## Purple`, `[WHITE]: ...`) | Heading or tag labels | Pure Python stdlib |

> Native PDF parsing requires the optional `[pdf]` extra (`pymupdf`). JSON and Markdown flag maps work on pure stdlib.

## 2. Nine Production PDF Layout Fixes

1. Dual-layer Cyan + Purple extraction with `PURPLE` precedence (`>= 0.30` overlap).
2. Automatic 2-column gutter detection preserving `(full_top, col_0, col_1, full_bottom)` reading order.
3. Font-agnostic modal body size (`S_body`) across LaTeX Computer Modern, IEEE Times, and Word CIDFont PDFs.
4. Normalized header/footer cropping (`0.062*H` / `0.942*H`) and Turnitin banner (`trn:oid:::...`) removal.
5. Rotated landscape page detection (`W > H + 50` or 90/270 deg) routed to single-column float extraction.
6. Explicit `SIM_CLASSIC` rasterized PDF error guard.
7. `SIM_MODERN` white-on-color numbered badge stripping.
8. Source-vocabulary-aware line-break de-hyphenation keeping real technical compounds intact.
9. Linear `O(W)` word grouping by `(block_no, line_no)`.

## 3. Monotonic Alignment & Dual SHA-256 Clean-Sentence Locks

When a source manuscript (`.tex`, `.md`, `.docx`, `.txt`) is supplied:
- Extracted PDF tokens align monotonically onto parsed source sentences using trigram/bigram (`ng3`/`ng2`) voting plus compactness-weighted `SequenceMatcher(autojunk=False)` (`score = 0.80 * match_ratio + 0.20 * compactness`, min ratio `0.55`).
- Sentences with `<15%` highlighted tokens become `WHITE` -> `LOCKED_CLEAN` and receive dual SHA-256 digests:
  - `raw_sha256` (exact source text bytes)
  - `canonical_sha256` (markup-stripped normalized text)
- Newly added post-report sentences (`UNMATCHED_NEW`) are scored by Mode B automatically rather than silently skipped or over-edited.
- Before final disk write, `verify_clean_sentence_locks` asserts exact multiplicity parity across all locked hashes (`0.0%` byte drift).

## 4. The Four Boundary-Bridge Rules (`BB-1`–`BB-4`)

| Rule | Name | Enforcement |
|---|---|---|
| **`BB-1`** | Read-Only Context Bridges | Attach `1–2` locked sentences immediately before and after each editable span as read-only context (`context_before_locked_readonly`, `context_after_locked_readonly`) to preserve pronoun antecedents, tense, and discourse flow |
| **`BB-2`** | Contiguous Grouping (1 Span per Packet) | Merge adjacent flagged sentences within one paragraph into a single editable span so sentence-length burstiness (`CV`, `IQR`) can be shaped holistically; never pack unrelated paragraphs together |
| **`BB-3`** | Canonical Seam Nouns | Extract core domain terms from locked neighbors into `canonical_seam_nouns` so terminology remains stable across locked/editable boundaries |
| **`BB-4`** | Seam-Window Verification | Verify the candidate span joined with its locked neighbors to detect ordinal collisions (`D10`) and boundary risk spikes |

## 5. Ordered Cross-Domain Sentinel Freezing (`locks_and_freeze.py`)

Before any rewriter sees a span, immutable constructs are frozen in strict specificity order so inner digits and symbols stay atomic:

1. **Pass 1 — Structural & Markup Containers:**
   - `⟦CITE_###⟧`: `\cite{...}`, `\citep[...]`, `\citet{...}`
   - `⟦REF_###⟧`: `\ref{}`, `\eqref{}`, `\pageref{}`, `\cref{}`, `\label{}`
   - `⟦URL_###⟧`: `\url{}`, `\href{}{}`, `https://...`, DOIs (`10.xxxx/...`)
   - `⟦CODE_###⟧`: `\texttt{...}`, inline Markdown backticks, standalone `\%`
   - `⟦MATH_###⟧`: `$ ... $`, `$$ ... $$`, `\[ ... \]`, `\( ... \)`
2. **Pass 1b — User-Pinned Custom Terms (`freeze_terms` / `protected_terms`):**
   - Longest-first, case-sensitive matches -> `⟦TERM_###⟧`
3. **Pass 2 — Cross-Domain Technical, Clinical & Bioinformatics Entities (before numbers):**
   - Multi-word standards & datasets (`HL7 FHIR`, `CLAIM 2024`, `WHO CNS5`, `TCGA-GBM`, `BraTS 2021`, `ImageNet`, `PhysioNet`, `MIMIC-IV`)
   - Dotted bio/cell tokens (`EA.hy926`, `NIH.3T3`)
   - Signed immune/surface markers (`CD8+`, `CD4+`, `HER2+`, `PD-L1+`)
   - Compound standards & identifiers (`TRIPOD+AI`, `DECIDE-AI`, `DICOM-SR`, `CONSORT-AI`, `RT-qPCR`, `THP-1`, `M1-like`, `macro-F1`, `1-RDM`)
   - Hyphenated rank tokens (`top-2`, `top-5`)
   - Snake-case IDs (`Case_ID`), gene symbols & accessions (`PHF5A`, `S100A12`, `GSE20680`, `T1Gd`), CamelCase models/datasets (`CGMacros`, `OhioT1DM`, `DINOv2`, `BioBERT`, `mRNA`, `qPCR`), and ALL-CAPS acronyms (`AUROC`, `MRI`, `PHI`, `QAOA`)
4. **Pass 3 — Numeric, Interval & Inequality Pass (`⟦NUM_###⟧`):**
   - Set notation (`{0, 1}`, `[67,68,69]`), `X ± Y` intervals (`87.2% ± 2.3%`, `3.89 ± 0.32-fold`), leading-dot decimals (`.971`), LaTeX `--` and hyphen ranges, inequalities (`<0.98`, `>= 10^-10`), scientific notation, and unit-bound quantities (`%`, `\%`, `pp`, `ms`, `Hz`, `GB`, `mm`, `mL`, `s`, `-fold`)

**Restoration Contract:** `restore_protected_tokens` enforces exact 1-to-1 bijection. Any missing, duplicated, unknown, or malformed `⟦`/`⟧` token triggers immediate `D1` hard rejection.
