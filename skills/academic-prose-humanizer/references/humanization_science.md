# Humanization Science: Anti-Goodhart Detection, Purple-Spin & Structural Operators

## 1. Mode B Scoring Architecture (`Tier1_ZeroML_AntiGoodhart_13f`)

Mode B runs in `<10 ms` on pure Python stdlib using a Leave-One-Manuscript-Out (LOMO) calibrated 13-feature logistic model designed to resist Goodhart collapse and domain bias:

| Feature | Weight | Interpretation |
|---|---:|---|
| `uniq_cont` | `+0.7917` | Unique content words per 250w — #1 telegraphic compression & synonym-cycling signal |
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

### Risk Bands & Verdict Mapping
- `0.00–34.99` (`p_risk < 0.35`): `WHITE_CLEAN` -> `likely_human`
- `35.00–41.99` (`0.35 <= p_risk < 0.42`): `LOW_WATCH` -> `borderline`
- `42.00–57.99` (`0.42 <= p_risk < 0.58`): `MODERATE_RISK` -> `likely_ai`
- `>= 58.00` (`p_risk >= 0.58`): `HIGH_RISK` -> `likely_ai`
- Any passage with `spin_alert = true`: overridden to `likely_ai_paraphrased` (Turnitin-Purple hazard)

### V3.1 Dual-Channel Anti-Compression Guard (`AntiCompression_Guard_v31`) & 250w Sliding Windows
Empirical forensic audits revealed that chasing static `Tier1` monotonic opener weights (`gen_op_pct`, `op_dom_pct`) or scoring physics/quantum/systems manuscripts with un-saturated `math_100w`/`nums_100w` negative credit induced **article starvation (`articles/1k < 30`) + preposition stuffing (`prep/article > 4.5`, single-feature 250w `AUROC = 0.9137`!)** and `100%` FNR on post-rewrite CYAN windows. V3.1 closes this gap with zero external dependencies:
- **Channel 1B (`anti_compression_risk_0_100`):** Active on prose windows (`n_words >= 40`, `math_100w <= 4.5`, excluding standard back-matter declarations `Acknowledgements|Author contributions|Funding|Competing interests|Ethics|Correspondence|Additional information`). Scores: (1) article starvation (`articles_per_1k < 42`), (2) `prep_to_article_ratio > 2.8`, (3) `hyphen_stack_rate > 55/1k`, (4) `MATTR-40 > 0.925` & adaptive `WHITE`-anchored `MTLD > doc_white_mtld + 35`, (5) `mean_word_len > 5.65`, (6) **U-shaped anti-Goodhart opener penalty** (`gen_op_pct < 2.0%` OR `> 22%`, AND `op_dom_pct > 32%`), (7) flat cadence (`adj_delta_sl < 11w` or `cv_sl < 0.36`), and (8) `symmetric_parallelism_100w > 0`.
- **Prose-Gated Dual-Channel Blend & Soft Saturation:** Soft `tanh(z / 1.5)` saturation prevents high `math_100w`/`nums_100w`/`op_dom_pct` from collapsing logit below `-1.2` when compression is active; prose windows blend `p_v31 = max(p_tier1, 0.35 * p_tier1 + 0.65 * p_comp)`.
- **Overlapping 250-Word Windows (`stride=50w`) & `BB-5` Bleed Audit:** `detect_document()` evaluates overlapping 250w windows (`windows_250w`) matching Turnitin's sliding-window neighborhood, propagates enclosing window risk (`0.55 * max_enclosing_window_p + 0.45 * local_p`) into paragraph/sentence scores, and powers pre-certify **`BB-5` locked-neighbor bleed audits** (`hot_windows_250w`).

### Optional Capped Hybrid Neural Adapter (`--mode hybrid`)
When optional `[neural]` dependencies and cached local models (`gpt2`, `distilgpt2`, `fakespot-roberta`) — or an optional local `--lm-endpoint` — are present, neural signals (`fdg_cross_rate`, `bino_ratio`, `ent_gpt2`, `ent_sd_gpt2`, `fakespot_logit`, plus V3.1 perplexity-flatness features `sent_ppl_cv`, `local_ll_window_sd`, `top10_token_frac`) are blended under a hard `<= 25%` cap:

```text
p_final = 0.75 * p_v31_zeroml + 0.25 * p_tier3_hybrid
```

This cap prevents Goodhart collapse observed when static RoBERTa/GPT-2 classifiers fail on rewritten or Purple-spun prose. If neural packages or local weights are absent, the engine degrades cleanly to `zero_ml` AND emits an explicit **`neural_unavailable_warning`** (which `blind-auditor` and reports MUST disclose — never silent fallback!).

## 2. Turnitin-Purple Anti-Spin Science

Traditional synonym spinners turn **Cyan** (AI-generated) flags into **Purple** (AI-paraphrased) flags by swapping words 1:1 while preserving artificial clause skeletons. The `spin_alert` guard detects and rejects:
- **QuillBot cleft shells:** `A core feature of ... is`, `is what spurred`, `is made possible by`, `In order to`, `It is worth noting that`, `is one of its key features`
- **Mixed UK/US spelling pairs** inside one document (`optimise`/`optimize`, `colour`/`color`, `analyse`/`analyze`)
- **Stacked fronted discourse transitions:** `Furthermore,`, `Moreover,`, `Additionally,`, `Crucially,`
- **Kobak-2025 & `WP:AISIGNS` excess vocabulary:** `delve`, `tapestry`, `multifaceted`, `leverage`, `utilize`, `pivotal`, `underscores`, `fosters`, `realm`, `showcase`, `bolster`, `harness`, `intricate`, `meticulous`, `testament`, `navigate`, `nuanced`, `paramount`, `cutting-edge`, `groundbreaking`, `landscape`, `interplay`

## 3. Calibrated V3.1 Structural Operators (`OP-1`–`OP-9`)

| Operator | Objective | Target Effect |
|---|---|---|
| **`OP-1`** | Compound Unpacking & Terminology Consolidation | Unpack `>=3`-token modifier stacks into analytic `of`/`in`/`for`/`with` phrases (`func_share` `25–32%`); reuse canonical domain nouns instead of synonym cycling (adaptive `WHITE`-anchored `MTLD`) |
| **`OP-1b`** | Article & Analytic `of`/Finite-Clause Restoration + Non-Protected Hyphen Unwinding | Restore natural definite/indefinite articles (`articles_per_1k >= 42/1k`, `prep_to_article_ratio <= 2.8`), unwind non-frozen hyphenated modifiers into post-nominal `of`/`that`/`which` clauses (`hyphen_1k <= 55`), allow `+8%..+18%` analytic expansion when telegraphic (`articles < 38/1k`); obey `FLU-6` (zero doubled determiners or broken sentinel articles!) |
| **`OP-2`** | Burstiness Shaping & Run-On Splitting | Pair crisp `10–16w` anchor claims with structured `26–38w` analytical sentences (`CV` `0.38–0.46`, `>= 0.40` multi-sent, `adj_delta_sl >= 11w`, `IQR` `12–16w`, mean `18–28w`, `max <= 45w`) |
| **`OP-3`** | Voice Rebalancing | Maintain natural academic passive/copular ratio in `18–30%` with accurate verb morphology |
| **`OP-4`** | Clause-Tree Re-realization & Anti-Classifier Rhythm | Dismantle balanced antithesis (`not only...but also`, `whereas`) and compulsive tricolons at clause-tree level (`3g-Jaccard` `0.15–0.30`); retain authentic empirical asymmetry |
| **`OP-4b`** | Symmetric Parallelism Demolition | Explicitly ban mirrored `despite X-ing ... despite Y-ing`, `X without A do B, and Y without C do D`, `while X-ing ... while Y-ing`, and balanced `;`/`:` clause pairs (`symmetric_parallelism_100w == 0`) |
| **`OP-5`** | Anti-Goodhart Opener Balance | NEVER crush `gen_op_pct` to `0%` or spam bare-acronym/domain-stack openers (`op_dom_pct > 30%`) — natural `"The ..."`, `"A ..."`, `"In the ..."` openers (`5%–15%`) are REQUIRED for authentic scholarly flow |
| **`OP-6`** | Punctuation Hygiene | Use commas, semicolons, colons, and parentheses cleanly; zero prose em-dashes (`—`/`---`) or spaced hyphens (` - `) |
| **`OP-7`** | `WP:AISIGNS` & Kobak-2025 Cleanup | Strip inflated LLM buzzwords, QuillBot clefts, superficial trailing `-ing` commentary, copula avoidance, contractions, and mixed UK/US spelling |
| **`OP-8`** | Seam Continuity | Match register and reuse `canonical_seam_nouns` extracted from read-only locked neighbors (`BB-1`, `BB-3`, hard `BB-4` `seam_p <= 0.42`) |
| **`OP-9`** | Discourse-Level Re-Anchoring & Clause-Order Inversion | For multi-sentence or `>= 40w` spans, invert cause<->effect, method<->finding, subordinate<->main clauses, or sentence-to-sentence discourse order (`SeqRatio <= 0.56` enhanced / `<= 0.48` maximum, `order_concord <= 0.70` enhanced / `<= 0.60` maximum) without flipping polarity (`D5`) or triggering Purple-Spin |

## 4. Air-Gapped V3.1 Offline Decompressor & Fluency Guards (`FLU-1`–`FLU-6`)

In zero-API mode (`provider="deterministic_offline"`), `offline_decompressor.py` runs sentinel-safe V3.1 structural operators (including domain-general `OP-1b` non-protected hyphen unwinding and bare-singular-NP definite-article restoration, `OP-4b` symmetric parallelism breaking, and `OP-9` polarity-safe bidirectional clause-order inversion) across the `Readability x Purpose x Strength x VoicePolicy` `DecompressionProfile`, generating up to 3 structurally distinct drafts protected by **`FLU-1`–`FLU-6`** (including **`FLU-6` Zero Article-Starvation & Determiner Hygiene**: zero doubled determiners like `the the`/`a the`/`in the an` and zero broken `the ⟦MATH⟧` sentinel attachments), protected hyphenated compounds (`heavy-hex`, `out-of-fold`, `leave-one-out`, `state-of-the-art`, `cross-validation`, `two-qubit`, `mid-circuit`, `zero-import`, `all-offered`), and single-`\n` heading preservation.

## 5. Calibrated V3.1 Target Bands Summary

| Metric | Calibrated V3.1 Band | Hard Bound / Gate |
|---|---|---|
| `func_word_pct` | `25%–32%` | Anti-compression floor (`>= preset.func_share_min`) |
| `articles_per_1k` (`the/a/an`) | `>= 42/1k` (academic `>= 40/1k`) | `FLU-6` anti-starvation hard gate (`>= preset.articles_per_1k_min`) |
| `prep_to_article_ratio` | `<= 2.8` (balanced `<= 3.4`) | `FLU-6` anti-stuffing hard gate (`<= preset.prep_art_ratio_max`) |
| `hyphen_stack_rate` | `<= 55/1k` (balanced `<= 66/1k`) | Unwind non-frozen modifiers; keep protected terms |
| Sentence-length `CV` / `adj_delta_sl` | `CV 0.38–0.46` (`>= 0.40`), `adj\|ΔL\| >= 11w` | Hard gate on `>= 3`-sent spans (`adj_delta_sl >= 9.5–10.5w`) |
| Sentence-length `IQR` | `12–16w` | mean `18–28w`, `max <= 45w` |
| `MTLD` | `190–235` default / `adaptive_white_anchor` | `min(preset_max, max(155, doc_white_mtld + 35))` when WHITE profile exists |
| Academic passive share | `18%–30%` | — |
| Opener balance (`OP-5`) | `gen_op_pct` `5%–15%`; `op_dom_pct <= 30%` | Never `gen_op == 0%`; hard cap `op_dom <= 32–35%` |
| `3g-Jaccard` vs. source | `0.15–0.30` | Hard structural-depth gate (`<= preset.trigram_jaccard_max`) |
| `SeqRatio` / `order_concord` (`OP-9`) | `SeqRatio <= 0.56` (`0.48` max); `order_concord <= 0.70` (`0.60` max) | Hard structural-depth gate on `>= 40w` / `>= 2`-sent spans |
| `BB-4` seam window / `BB-5` 250w audit | `seam_p <= 0.42`; `0` hot rewritten 250w windows (`>= 42.0`) | Hard fail-closed gate; zero `+8.0` degradation accept |
| Word-count delta | `-15%` to `+20%` (`+8%..+18%` analytic expansion OK) | `+25%` hard rejection cap |
| `spin_alert` | `false` | `true` forces `likely_ai_paraphrased` |
