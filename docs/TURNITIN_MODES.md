# Turnitin Modes: Mode A (Report-Driven) vs. Mode B (Offline Proxy) & Purple-Spin Science

`academic-prose-humanizer` operates in two complementary targeting modes so you
never touch already-clean sentences when you have a Turnitin report — and still
get calibrated risk diagnostics when you do not.

---

## 1. Mode A — Native Turnitin Report Ingestion (`turnitin_ingest.py`)

When you possess an institutional Turnitin AI Writing Report PDF, Turnitin
Similarity Report PDF, or a structured JSON/Markdown flag map, **Mode A**
extracts highlight geometry directly from the report, aligns it monotonically
onto your source manuscript (`.tex`, `.md`, `.docx`, `.txt`), and locks every
untouched sentence with cryptographic SHA-256 hashes.

### 1.1 Supported Input Formats (Auto-Detected)

| Format ID | Source Type | Color / Opacity Signature | Behavior |
|---|---|---|---|
| **`AI_V2_DUAL`** | Turnitin AI Writing PDF (Dual-Layer) | Cyan `(0.320, 0.777, 0.855)@0.40` + Purple `(0.715, 0.547, 0.984)@0.40` | Separates AI-generated (`CYAN`) and AI-paraphrased (`PURPLE`, given priority when `purple_ov >= 0.30` and `>= cyan_ov`) |
| **`AI_V3_UNIFIED`** | Turnitin AI Writing PDF (Unified) | Cyan `(0.320, 0.777, 0.855)@0.40` (with defensive Purple check) | Extracts unified AI highlights and clean `WHITE` regions |
| **`SIM_MODERN`** | Modern Turnitin Similarity PDF | 5-color `@0.15` highlights + `@1.0` `#ffffff` white-digit source badges | Strips white badge digits cleanly, captures `source_id`, flags `>=25%` matched sentences |
| **`SIM_CLASSIC`** | Legacy Skia/PDF Rasterized Similarity PDF | Body pages `<50` chars with `>=1` raster image | Emits explicit `RASTERIZED_REPORT_DETECTED` error status instead of silently reporting `0%` |
| **`JSON_ADAPTER`** | Native `turnitin_manifest_v1` or `{sentences}` / `{flagged_excerpts}` JSON | Structured labels (`WHITE`, `CYAN`, `PURPLE`, `SIMILARITY`) | Runs 100% on stdlib (no `pymupdf` required); see `examples/sample_turnitin_map.json` |
| **`MARKDOWN_FLAG_MAP`** | Markdown/text lists (`## Cyan`, `## Purple`, `[WHITE]: ...`) | Tag or heading-driven labels | Fast manual triage without PDF parsing |

> **Installing PDF support:** Native PDF ingestion requires PyMuPDF
> (`pip install -e ".[pdf]"`). JSON and Markdown flag maps require zero extra
> dependencies.

### 1.2 Nine Real-World PDF Parser Fixes Built In

Turnitin PDFs generated from IEEE/Frontiers/ACM two-column LaTeX and Word
templates frequently break naive PDF text extractors. `turnitin_ingest.py`
incorporates nine verified layout fixes:

1. **Dual-layer Cyan + Purple extraction** with `PURPLE` precedence when overlap `>= 0.30`.
2. **Automatic 2-column gutter detection** preserving `(full_top, col_0, col_1, full_bottom)` reading order.
3. **Font-agnostic modal body size (`S_body`) detection** across LaTeX Computer Modern, Times/IEEE, and Word CIDFont PDFs.
4. **Normalized relative header/footer cropping** (`0.062*H` / `0.942*H`) plus Turnitin banner (`trn:oid:::...`) stripping.
5. **Rotated landscape page detection** (`W > H + 50` or 90°/270° rotation -> single-column float zone).
6. **Rasterized `SIM_CLASSIC` detection** returning an explicit error code instead of a false clean pass.
7. **`SIM_MODERN` white-on-color badge stripping** so numbered source badges do not corrupt aligned words.
8. **Source-vocabulary-aware line-break de-hyphenation** preserving valid domain compounds (`six-qubit`, `zero-PHI`) while rejoining soft line wraps.
9. **`O(W)` linear word grouping** by `(block_no, line_no)`.

### 1.3 Monotonic Alignment & Cryptographic SHA-256 Clean-Sentence Locks

When `--source manuscript.tex` is provided:
- PDF tokens are matched monotonically onto parsed source sentences using
  trigram/bigram (`ng3`/`ng2`) inverted-index voting plus compactness-weighted
  `SequenceMatcher(autojunk=False)` (`score = 0.80 * match_ratio + 0.20 * compactness`,
  minimum match ratio `0.55`).
- Every sentence with **`<15%` highlighted tokens** is classified `WHITE` ->
  `LOCKED_CLEAN` and receives dual hashes (`raw_sha256` + `canonical_sha256`).
- Any sentence added *after* the Turnitin report (`UNMATCHED_NEW`) is
  automatically scored by Mode B so newly drafted text is neither silently
  ignored nor needlessly rewritten.
- During `apply` / `humanize`, `verify_clean_sentence_locks` checks exact
  multiplicity of every locked hash (`0.0%` byte drift guaranteed) and records
  the result in the SHA-256 audit receipt.

### 1.4 The 4 Boundary-Bridge Rules (`BB-1`–`BB-4`)

Editing flagged spans in isolation creates jarring discourse seams next to
locked `WHITE` sentences. `planner_and_patcher.py` enforces four deterministic
bridge rules:

- **`BB-1` (Read-Only Context Bridges):** 1–2 locked sentences immediately
  before and after each editable span are included read-only in the packet so
  the rewriter preserves pronoun antecedents, verb tense, and discourse flow.
- **`BB-2` (Contiguous Grouping, 1 Span per Packet):** Adjacent flagged
  sentences within the same paragraph are grouped into a single editable span
  (allowing proper sentence-length burstiness), while unrelated paragraphs are
  never packed together.
- **`BB-3` (Canonical Seam Nouns):** Core domain terms from locked neighbors
  are extracted and passed to the rewriter so terminology stays consistent
  across seams instead of synonym-drifting.
- **`BB-4` (Seam-Window Verification):** Candidate verification evaluates the
  rewritten span alongside its locked neighbors to catch ordinal collisions
  (`D10`) and seam risk spikes.

---

## 2. Mode B — Report-Free Calibrated Offline Proxy (`detector.py`)

> **Mandatory Proxy Notice:** Mode B (`Tier1_ZeroML_AntiGoodhart_13f` and
> optional `Tier3_Hybrid_AntiGoodhart_18f`) is an empirically calibrated local
> offline risk proxy trained via Leave-One-Manuscript-Out CV on scholarly
> manuscripts — **never official Turnitin AI clearance**.

### 2.1 Channel 1: `Tier1_ZeroML_AntiGoodhart_13f` (Default, `<10 ms`, Pure Stdlib)

A standardized logistic scorer trained with Leave-One-Manuscript-Out (LOMO)
cross-validation over 13 domain-robust, anti-Goodhart features stored in
`src/prose_humanizer/data/calibrated_weights.json`:

| Feature | Direction (Weight) | What It Captures |
|---|---:|---|
| `uniq_cont` | `+0.7917` | Unique content words per 250w — #1 telegraphic compression / synonym-cycling signal |
| `anti_100w` | `+0.4266` | Balanced antithesis templates (`whereas`, `rather than`, `not only...but also`) |
| `gen_op_pct` | `+0.4219` | Repetitive generic sentence openers (`The`, `This`, `These`, `It`, `They`) |
| `tri_100w` | `+0.2377` | Compulsive three-item tricolon enumerations |
| `mattr40` | `+0.1607` | Moving-Average Type-Token Ratio (window 40) |
| `rep_pct` | `+0.0561` | Local lexical repetition ratio |
| `parens_100w` | `-0.0078` | Parenthetical scholarly qualification density |
| `func_word_pct` | `-0.0832` | Analytic function-word share (`of`, `in`, `for`, `with`, articles, auxiliaries) |
| `word_ent` | `-0.0997` | Unigram token entropy |
| `acronyms_pct` | `-0.2090` | Technical acronym / domain identifier density |
| `nums_100w` | `-0.2674` | Empirical numeric grounding density |
| `op_dom_pct` | `-0.3869` | Domain-term / empirical-subject sentence opener share |
| `math_100w` | `-0.7347` | Mathematical / formal operator grounding density |

**Risk Tiers & Default Thresholds:**
- `0.00 – 34.99` (`p_risk < 0.35`): **`WHITE_CLEAN`** -> `likely_human`
- `35.00 – 41.99` (`0.35 <= p_risk < 0.42`): **`LOW_WATCH`** -> `borderline`
- `42.00 – 57.99` (`0.42 <= p_risk < 0.58`): **`MODERATE_RISK`** -> `likely_ai`
- `>= 58.00` (`p_risk >= 0.58`): **`HIGH_RISK`** -> `likely_ai`
- Any passage triggering `spin_alert = true`: overridden to **`likely_ai_paraphrased`** (Turnitin-Purple risk)

### 2.2 Channel 2 (Optional): Capped Offline Hybrid Neural Adapter (`--mode hybrid`)

When `[neural]` extras (`torch`, `transformers`, `numpy`) and local cached
weights (`gpt2`, `distilgpt2`, `fakespot-roberta`) are installed locally,
`--mode hybrid` adds 5 neural features (`fdg_cross_rate`, `bino_ratio`,
`ent_gpt2`, `ent_sd_gpt2`, `fakespot_logit`) via `Tier3_Hybrid_AntiGoodhart_18f`.

To prevent Goodhart collapse (where small static RoBERTa/GPT-2 detectors drop
to `0.465` AUROC on rewritten prose or `8.3%` recall on Purple-spun text), the
hybrid neural weight is **hard-capped at `<= 25%`**:

```text
p_final = 0.75 * p_tier1_zeroml + 0.25 * p_tier3_hybrid
```

If PyTorch, Transformers, or local weights are unavailable, the engine
automatically falls back to `zero_ml` with zero crash.

---

## 3. Turnitin Purple (AI-Paraphrased) Anti-Spin Science

Turnitin's AI Writing model distinguishes:
- **Cyan:** AI-generated text (often telegraphic, uniform cadence, generic openers, antithesis/tricolon templates).
- **Purple:** AI-generated text subsequently run through a synonym spinner or automated paraphraser (QuillBot-style clefts, mixed UK/US spelling, stacked discourse transitions, inflated Kobak vocabulary).

**Why traditional humanizers trigger Purple flags:**
Tools that rely on 1:1 WordNet synonym replacement, collocation swapping, or
multi-hop back-translation destroy natural collocations while leaving
underlying clause templates intact — turning Cyan highlights into Purple
highlights that carry heightened integrity scrutiny.

**How `prose_humanizer` prevents and eradicates Purple spin:**
1. **Dedicated Paraphrase-Spin Alert Detector (`spin_alert`):** Screens every
   passage and every rewrite candidate for QuillBot cleft shells (`A core
   feature of ... is`, `is what spurred`, `is made possible by`, `In order to`),
   mixed UK/US spelling pairs, stacked fronted transitions (`Furthermore,`,
   `Moreover,`, `Additionally,`, `Crucially,`), and Kobak (2025) excess
   vocabulary (`delve`, `tapestry`, `multifaceted`, `leverage`, `pivotal`,
   `underscores`, `realm`). Verified **`100.0%@0.42`** recall on real blind
   Turnitin-Purple windows.
2. **Analytic Decompression Instead of Synonym Cycling:** Rather than swapping
   words in place, rewrite prompts and prescriptions target the empirically
   calibrated scholarly distribution:
   - Analytic function-word share: **`25–32%`**
   - Sentence-length `CV`: **`0.38–0.46`**, `IQR`: **`12–16w`**, `max <= 45w`, `mean 18–28w`
   - `MTLD`: **`190–235`** (consistent canonical domain nouns across sentences)
   - Natural academic passive ratio: **`18–30%`**
   - Trigram Jaccard vs. source: **`0.15–0.30`** (clause-tree re-realization)
   - Word-count budget: **`[-15%, +20%]`** target (`+25%` hard cap)
