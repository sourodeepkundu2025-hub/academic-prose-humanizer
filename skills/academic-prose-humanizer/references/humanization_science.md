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

### Optional Capped Hybrid Neural Adapter (`--mode hybrid`)
When optional `[neural]` dependencies and cached local models (`gpt2`, `distilgpt2`, `fakespot-roberta`) are present, 5 neural signals (`fdg_cross_rate`, `bino_ratio`, `ent_gpt2`, `ent_sd_gpt2`, `fakespot_logit`) are blended under a hard `<= 25%` cap:

```text
p_final = 0.75 * p_tier1_zeroml + 0.25 * p_tier3_hybrid
```

This cap prevents Goodhart collapse observed when static RoBERTa/GPT-2 classifiers fail on rewritten or Purple-spun prose. If neural packages or local weights are absent, the engine falls back gracefully to `zero_ml`.

## 2. Turnitin-Purple Anti-Spin Science

Traditional synonym spinners turn **Cyan** (AI-generated) flags into **Purple** (AI-paraphrased) flags by swapping words 1:1 while preserving artificial clause skeletons. The `spin_alert` guard detects and rejects:
- **QuillBot cleft shells:** `A core feature of ... is`, `is what spurred`, `is made possible by`, `In order to`, `It is worth noting that`, `is one of its key features`
- **Mixed UK/US spelling pairs** inside one document (`optimise`/`optimize`, `colour`/`color`, `analyse`/`analyze`)
- **Stacked fronted discourse transitions:** `Furthermore,`, `Moreover,`, `Additionally,`, `Crucially,`
- **Kobak-2025 & `WP:AISIGNS` excess vocabulary:** `delve`, `tapestry`, `multifaceted`, `leverage`, `utilize`, `pivotal`, `underscores`, `fosters`, `realm`, `showcase`, `bolster`, `harness`, `intricate`, `meticulous`, `testament`, `navigate`, `nuanced`, `paramount`, `cutting-edge`, `groundbreaking`, `landscape`, `interplay`

## 3. Eight Calibrated Structural Operators (`OP-1`–`OP-8`)

| Operator | Objective | Target Effect |
|---|---|---|
| **`OP-1`** | Compound Unpacking & Terminology Consolidation | Unpack `>=3`-token modifier stacks into analytic `of`/`in`/`for`/`with` phrases (`func_share` `25–32%`); reuse canonical domain nouns instead of synonym cycling (`MTLD` `190–235`) |
| **`OP-2`** | Burstiness Shaping & Run-On Splitting | Pair crisp `10–16w` anchor claims with structured `28–40w` analytical sentences (`CV` `0.38–0.46`, `IQR` `12–16w`, mean `18–28w`, `max <= 45w`) |
| **`OP-3`** | Voice Rebalancing | Maintain natural academic passive/copular ratio in `18–30%` with accurate verb morphology |
| **`OP-4`** | Clause-Tree Re-realization & Anti-Classifier Rhythm | Dismantle balanced antithesis (`not only...but also`, `whereas`) and compulsive tricolons at clause-tree level (`3g-Jaccard` `0.15–0.30`); retain authentic empirical asymmetry |
| **`OP-5`** | Opener Diversification | Reduce generic `The/This/These/It/They` sentence starts; front concrete domain nouns, methods, or findings |
| **`OP-6`** | Punctuation Hygiene | Use commas, semicolons, colons, and parentheses cleanly; zero prose em-dashes (`—`/`---`) or spaced hyphens (` - `) |
| **`OP-7`** | `WP:AISIGNS` & Kobak-2025 Cleanup | Strip inflated LLM buzzwords, QuillBot clefts, superficial trailing `-ing` commentary, copula avoidance, contractions, and mixed UK/US spelling |
| **`OP-8`** | Seam Continuity | Match register and reuse `canonical_seam_nouns` extracted from read-only locked neighbors |

## 4. Air-Gapped 6-Operator Offline Decompressor & Fluency Guards

In zero-API mode (`provider="deterministic_offline"`), `offline_decompressor.py` runs 6 sentinel-safe operators (`OP-1`, `OP-2/OP-5`, `OP-3`, `OP-4`, `OP-6`) across a calibrated `Readability x Purpose x Strength x VoicePolicy` `DecompressionProfile`, generating up to 3 structurally distinct drafts protected by five fluency guards (`FLU-1`–`FLU-5`) plus protected hyphenated technical compounds (`heavy-hex`, `out-of-fold`, `leave-one-out`, `state-of-the-art`, `cross-validation`, etc.) and single-`\n` heading preservation.

## 5. Calibrated Target Bands Summary

| Metric | Calibrated Band | Hard Bound |
|---|---|---|
| `func_word_pct` | `25%–32%` | — |
| Sentence-length `CV` | `0.38–0.46` | — |
| Sentence-length `IQR` | `12–16w` | mean `18–28w`, `max <= 45w` |
| `MTLD` | `190–235` | avoid synonym inflation |
| Academic passive share | `18%–30%` | — |
| `3g-Jaccard` vs. source | `0.15–0.30` | clause-tree change without distortion |
| Word-count delta | `-15%` to `+20%` | `+25%` hard rejection cap |
| `spin_alert` | `false` | `true` forces `likely_ai_paraphrased` |
