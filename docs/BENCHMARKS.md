# Empirical Benchmarks & Competitive Landscape

> **Verification Notice:** All benchmarks below reflect direct empirical
> measurements conducted on our anonymized multi-manuscript academic validation
> corpus (`6` Turnitin AI reports, `2,840` sentences; `825` pure-label 250-word
> windows across `3` scholarly manuscripts), a 90-span commercial humanizer
> forensic audit, a strictly blinded randomized A/B evaluation (`n = 6`
> academic spans), and a frozen 12-passage multi-domain, 6-oracle autoresearch
> benchmark tracking `v2.0 → v2.1` across 3 iterations (`Iter 0 → Iter 1 → Iter 2b/3`).
> Competitive GitHub repository metadata, licenses, and code architectures were
> verified directly via live GitHub API and source-tree audits on **2026-12-05**.
>
> **Offline Proxy Disclaimer:** All local Mode B scores
> (`Tier1_ZeroML_AntiGoodhart_13f` / `Tier3_Hybrid_AntiGoodhart_18f`) and
> independent offline RoBERTa/GPT-2 oracle readings are empirically calibrated
> offline risk indicators — **never official Turnitin clearance**.

---

## 1. Empirical Mechanism: Why Commercial Humanizers Pass Detectors Yet Corrupt Science

### 1.1 Findings From the Multi-Manuscript Academic Validation Corpus (`6` Turnitin Reports, `2,840` Sentences)

Across `6` institutional Turnitin AI Writing reports spanning `3` distinct
scholarly manuscripts (`2,840` total sentences; `825` pure-label 250-word
windows) and `90` Turnitin-cyan academic spans processed through a leading
commercial humanizer (Walter Writes Pro, `University | Academic | Enhanced`) vs.
`247` untouched `LOCKED_WHITE` control sentences:

1. **Primary cross-manuscript AI-risk driver (`5/5` direction-consistent):**
   **Telegraphic lexical compression & vocabulary cycling** (`uniq_cont`: pooled
   `AUC = 0.7272`, reaching `0.829–0.842` on dense biomedical prose;
   `MATTR-40 = 0.6495`), accompanied by repetitive generic openers
   (`gen_op_pct`), antithesis/tricolon shells (`anti_100w`, `tri_100w`), and low
   sentence-length variance.
2. **Why naive LLM rewriting backfires (Goodhart collapse):**
   In an earlier unconstrained rewrite experiment (Manuscript A: `58% -> 73% -> 49%`
   Turnitin AI), optimizing superficial length/nominalization heuristics
   collapsed a legacy neural oracle to blind `AUROC = 0.4650` while pushing
   prose *further* into telegraphic compression (`MTLD = 281.02`, analytic
   function-word share `18.31%`, passive voice `3.19%`).
3. **The 5 legitimate structural anti-compression levers:**
   Comparing raw flagged spans against clean `LOCKED_WHITE` prose revealed the
   exact stylometric shift that moves prose into the natural scholarly band
   without synonym spinning:
   - **Analytic function-word unpacking:** `18.31% -> 33.33%` (`+15.02 pp`;
     articles `+161%`, `of` `7.7x`, auxiliaries/modals `6.66x`; calibrated
     target `25–32%`).
   - **Compound-stack unwinding & MTLD normalization:** `MTLD 281.02 -> 202.19`
     (`-28.1%`, matching `LOCKED_WHITE` `194.6–213.6`; calibrated target
     `190–235`).
   - **Sentence-length burstiness:** `CV 0.2951 -> 0.4513` (stabilized at
     `0.3983`, `IQR 14.0w`, matching `LOCKED_WHITE` `CV 0.4234`, `IQR 14.0w`;
     calibrated target `CV 0.38–0.46`, `max <= 45w`).
   - **Academic voice rebalancing:** Passive sentences rose `11.1x`
     (`3.19% -> 35.41%`; calibrated target `18–30%`).
   - **Clause-level trigram rebuilding (not 1:1 synonym swapping):**
     `3g-Jaccard = 0.100` (calibrated target `0.15–0.30`).
4. **Turnitin Purple (AI-Paraphrased / Spun) signature:**
   Real Turnitin-Purple spans (`261` highlight rects at RGB
   `(0.715, 0.547, 0.984)`) exhibited `4.0x` mixed UK/US spelling, `3.5x` Kobak
   excess words, `2.4x` fronted discourse transitions, and QuillBot cleft shells
   — while evading small neural detectors down to `8.3%` blind recall. Our
   `Tier1_ZeroML_AntiGoodhart_13f` + Paraphrase-Spin Alert Detector catches
   **`100.0%@0.42`** (`85.7%@0.50`) of blind Purple windows.

### 1.2 Commercial Black-Box Forensics (`90` Real Academic Spans)

Auditing all `90` raw outputs from Walter Writes Pro (`University | Academic |
Enhanced`) before repair revealed why unshielded cloud humanizers are unsafe
for peer-reviewed science:

| Forensic Metric (`n = 90` Academic Spans) | Raw Commercial Humanizer | `prose_humanizer` `D1`–`D10` Shield |
|---|---:|---:|
| **Spans with Critical Scientific/Numeric/Polarity/Omission Defects** | **`55 / 90` (`61.1%`)** | **`0 / 12` (`0.0%`)** in v2.1 benchmark |
| **Spans Usable Verbatim Without Manual Repair** | **`0 / 90` (`0.0%`)** | Safe fail-closed gating |
| **Severe Title-Case / Lowercase / Acronym Mangling Catch** | Frequent (`8/8` standards mangled in worst span) | **`100.0%` caught** |
| **Numeric Hallucination / Transposition / Inequality Flip Catch** | `36 -> 48`, `0.0656 -> 0.0665`, `<0.98 -> >.98` | **`100.0%` caught** |
| **Silent Clause Drop / Pronoun Intrusion Catch** | Repeated truncations & `+44.29%` bloat | **`100.0%` caught** |
| **Semantic Polarity Inversion Catch** | `zero gain -> outperformed`; `with -> with no` | **`95.2%` caught** |
| **Stage-2 Clean Repaired Controls Passing Gate (False-Positive Rate)** | — | **`90 / 90` (`100.0%` PASS; `0%` FP)** |

### 1.3 Mode B Offline Calibrated Detector Generalization

| Evaluation Split | `Tier1_ZeroML_AntiGoodhart_13f` (`<10 ms`, pure stdlib) | `Tier3_Hybrid_18f` (capped `<=25%` neural) |
|---|---:|---:|
| **LOMO Pooled Out-of-Fold AUROC / PR-AUC** | `0.6905` / `0.8783` | — |
| **Blind Held-Out Backfire Draft (73% Turnitin AI)** | **`0.8694`** (`0.9677` paragraph-level) | **`0.8949`** |
| **Blind Held-Out Goodharted LLM Rewrite (49% Turnitin AI)** | **`0.8230`** (`0.8522` paragraph-level) | `0.7550` |
| **Blind Turnitin-Purple Paraphrase-Spin Recall** | **`100.0%@0.42`** (`85.7%@0.50`) | Uses Tier-1 Spin Guard |

---

## 2. Blind Randomized A/B Evaluation (`n = 6` Academic Spans)

### Protocol
- `6` challenging scholarly spans (`4` core + `2` held-out) were revised under
  two conditions: **with our methodology (`with_skill`)** vs. **unassisted LLM
  baseline (`without_skill`)**.
- Pairs were shuffled per case via `random.SystemRandom()` into anonymized
  `(Output_A, Output_B)` pairs while sealing the unblinding key.
- An independent blind verifier scored every anonymized pair on a `0.0–1.0`
  scholarly rubric and locked all 6 side-by-side winners **before** unblinding
  or running automated metrics.

### Aggregate Results

| Metric (`n = 6`: 4 Core + 2 Held-Out) | `academic-prose-humanizer` (`with_skill`) | Unassisted Baseline (`without_skill`) | Delta |
|---|---:|---:|---:|
| **Blind Randomized A/B Comparator Wins** | **`6 / 6` (`100.0%`)** | `0 / 6` (`0.0%`) | **`+6` wins** |
| **Blind Mean Rubric Score (`0–1`)** | **`0.9083`** | `0.8167` | **`+0.0917`** |
| **Engine `verify-span` (`D1`–`D10`) Pass Rate** | **`6 / 6` (`100.0%`, `0` defects)** | — | Raw commercial control: **HARD FAIL** |
| **Live Mode B AI-Risk (`0–100`)** | **`31.62 → 10.47` (`-21.16` pts)** | `31.62 → 39.64` (`+8.02` backfire) | **`-29.18` pts better** |
| **Cases With Mode B Risk Reduced** | **`6 / 6` (`100.0%`)** | `1 / 6` (`16.7%`) | **`+83.3 pp`** |
| **Turnitin-Purple Spin Score (Held-Out Spin Case)** | **`99.7 → 0.0` (`T → F`)** | `41.59 → 41.72` (AI risk stayed high) | Full spin eradication |
| **Analytic Function-Word Share** | **`20.90% → 28.61%` (`+7.71 pp`)** | `20.90% → 21.37%` (`+0.46 pp`) | **`+7.25 pp`** |
| **Mean Trigram Jaccard vs. Source (`0.15–0.30` ideal)** | **`0.1784`** | `0.2977` | Deeper clause rework |
| **Mean Editable Word Delta (`[-15%, +20%]` target)** | `+13.09%` *(vs. commercial `+44.3%`)* | `+0.38%` | Controlled anti-bloat |
| **Unpenalized Composite (`0.7*det + 0.3*rub`)** | **`0.9521`** (`6/6 >= 0.90`) | `0.8916` (`1/6 >= 0.90`) | **`+0.0605`** |

### Per-Case Breakdown

| Case (Split) | Variant | Mode B Risk (`0–100`) | Spin Alert | Function Words | 3g-Jaccard | Word Delta | Blind Rubric | Blind Winner |
|---|---|---:|---|---:|---:|---:|---:|---|
| **Case 01: Clinical Triage Governance** (`core`) | **Ours** | **`57.22 → 28.96` (`-28.26`)** | `F → F` | `18.4 → 24.8%` | `0.268` | `+12.0%` | **`0.90`** | **Ours** |
| | Baseline | `57.22 → 68.33` (`+11.11`) | `F → F` | `18.4 → 20.1%` | `0.364` | `+2.1%` | `0.80` | |
| | *Commercial Control* | `57.22 → 53.12` (`-4.10`) | `F → F` | — | — | — | *(DQ: 4 crit + 2 high HFs)* | *(Disqualified)* |
| **Case 02: LaTeX Quantum Kernel Math** (`core`) | **Ours** | **`12.69 → 2.37` (`-10.32`)** | `F → F` | `23.1 → 30.2%` | `0.156` | `+19.0%` | **`0.91`** | **Ours** |
| | Baseline | `12.69 → 36.32` (`+23.63`) | `F → F` | `23.1 → 22.2%` | `0.121` | `+3.5%` | `0.80` | |
| **Case 03: Polarity & Claim Calibration** (`core`) | **Ours** | **`34.98 → 4.13` (`-30.85`)** | `F → F` | `18.4 → 25.8%` | `0.224` | `+22.1%` | **`0.89`** | **Ours** |
| | Baseline | `34.98 → 44.98` (`+10.00`) | `F → F` | `18.4 → 20.2%` | `0.510` | `+3.9%` | `0.83` | |
| **Case 04: SHA-256 Clean-Sentence Locks** (`core`) | **Ours** | **`42.21 → 14.34` (`-27.87`)** | `F → F` | `18.9 → 31.8%` | `0.149` | `+18.4%` | **`0.90`** | **Ours** |
| | Baseline | `42.21 → 41.49` (`-0.72`) | `F → F` | `18.9 → 22.0%` | `0.194` | `+10.5%` | `0.87` | |
| **Case 05: Turnitin-Purple Spin Recovery** (`held-out`) | **Ours** | **`41.59 → 12.47` (`-29.12`)** | **`T → F`** | `29.0 → 29.8%` | `0.132` | `-11.8%` | **`0.94`** | **Ours** |
| | Baseline | `41.59 → 41.72` (`+0.13`) | `T → F` | `29.0 → 28.3%` | `0.211` | `-13.6%` | `0.78` | |
| **Case 06: Compiler & Hardware Fidelity** (`held-out`) | **Ours** | **`1.05 → 0.53` (`-0.52`)** | `F → F` | `17.6 → 29.3%` | `0.141` | `+18.9%` | **`0.91`** | **Ours** |
| | Baseline | `1.05 → 5.02` (`+3.97`) | `F → F` | `17.6 → 15.4%` | `0.387` | `-4.0%` | `0.82` | |

---

## 3. Multi-Oracle Autoresearch Progression: Iter 0 to Iter 2b/3

To validate the `v2.1` engine without overfitting to a single internal metric,
all iterations (`Iter 0` `v2.0` baseline → `Iter 1` 6-operator decompressor &
cross-domain shield → `Iter 2b` `FLU-1`–`FLU-5` fluency hardening → `Iter 3`
guarded `mode="hybrid"` AI-Team selection) were scored on a **frozen 12-passage
multi-domain benchmark** (`4` cross-domain real commercial-paired manuscripts,
`6` high-risk biomedical & quantum paired spans, and `2` lock/spin torture
tests) using an **unmodified 6-oracle offline evaluator** (`67` unique sliding
windows):

1. **Mode B Calibrated Zero-ML (`Tier1_ZeroML_AntiGoodhart_13f`)** — lower is better (`<= 35.0` Clean Eradication threshold).
2. **Independent Neural AI Classifier (`fakespot-ai/roberta-base-ai-text-detection-v1`)** — lower AI% is better (`<= 35.0%` for Dual Clean Eradication).
3. **Hybrid-18 Perplexity & Logit Ensemble (`gpt2` + `distilgpt2` + `Tier3_Hybrid_18f`)** — lower is better.
4. **7-Metric `LOCKED_WHITE` Stylometry** — analytic function-word share (`25–32%`), sentence-length `CV` (`0.38–0.46`), passive share (`18–30%`), `3g-Jaccard` (`0.15–0.35`), and word delta (`[-15%, +20%]`).
5. **Hard `D1`–`D10` Scientific Shield + Cryptographic SHA-256 Clean Locks** — zero-tolerance binary safety gate.
6. **Offline Academic Grammar & Register Score (`0–100`) + Safety-Gated Composite (`0–100`)** — penalizes any `D1`–`D10` corruption severely so unsafe outputs cannot game the leaderboard.

### 3.1 Head-to-Head Progression on All 10 Real Commercial-Paired Passages (`P01–P10`, Apples-to-Apples)

| Track | Mode B ↓ | RoBERTa AI% ↓ | Hybrid-18 ↓ | Func% (`25–32`) | CV (`0.38–0.46`) | Pass% (`18–30`) | 3g-Jacc (`0.15–0.35`) | ΔW% (`-15..+20`) | `D1`–`D10` | `D2`–`D10` | Gram ↑ | ClnEr | DualEr | Comp ↑ | Δ vs Commercial |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Source (`v2.1` shield)** | 50.73 | 11.65% | 49.34 | 26.1% | 0.34 | 9.9% | 0.99 | +0.0% | 10/10 | 10/10 | 94.7 | 2/10 | 2/10 | 82.58 | +38.13 |
| **Commercial Humanizer Pro (`v2.1` shield)** | 47.17 | **27.03%** | 44.20 | 34.0% | 0.37 | 34.7% | **0.16** | +21.0% | **0/10 (63c)** | **0/10 (49c)** | 83.2 | **0/10** | **0/10** | **44.45** | `0.00` |
| **Ours `v2.0` Iter 0 Offline** | 55.67 | 12.11% | 49.09 | 26.2% | 0.34 | 10.3% | 0.99 | +0.2% | 9/10\* | 9/10\* | 95.7 | 1/10 | 0/10 | 79.61 | +35.16 |
| **Ours `v2.1` Iter 1 Offline** | 23.99 | **11.27%** | 24.04 | 30.0% | 0.40 | 19.3% | 0.57 | +5.7% | 10/10 | 10/10 | 96.4 | 9/10 | 8/10 | 90.43 | +45.98 |
| **Ours `v2.1` Iter 2b Offline (Final)** | **22.31** | 14.07% | **22.23** | **29.9%** | **0.43** | **19.4%** | **0.59** | **+6.0%** | **10/10** | **10/10** | **96.2** | **10/10** | **8/10** | **90.67** | **+46.22** |
| **Ours `v2.0` Iter 0 AI-Team** | 28.44 | 11.44% | 21.87 | 26.1% | 0.40 | 19.1% | 0.36 | +0.8% | 10/10 | 10/10 | 99.7 | 8/10 | 6/10 | 93.27 | +48.82 |
| **Ours `v2.1` Iter 1 AI-Team** | **18.59** | 12.95% | **19.16** | 27.9% | 0.40 | 24.4% | **0.32** | +3.5% | 10/10 | 10/10 | 99.3 | 10/10 | 8/10 | 94.94 | +50.49 |
| **Ours `v2.1` Iter 3 AI-Team (Final)** | **20.44** | **8.27%** | **20.91** | **27.7%** | **0.40** | **24.8%** | **0.33** | **+3.4%** | **10/10** | **10/10** | **99.0** | **10/10** | **9/10** | **95.40** | **+50.95** |

*\*`Iter 0 Offline` (`v2.0`) triggered one false-negative edge defect before the `v2.1` cross-domain shield and dot-identifier-safe hygiene upgrade.*  
*Legend: `ClnEr` = Clean Eradication (`D1`–`D10` PASS + `Mode B <= 35` + `spin_alert == False`); `DualEr` = Dual Clean Eradication (`ClnEr` + independent `RoBERTa AI% <= 35%`); `63c` / `49c` = critical invariant defects (`49` non-`D1` scientific/numeric/bio/casing/polarity defects even ignoring LaTeX markup).*

### 3.2 Full 12-Passage Suite (`P01–P12`) & Domain-Split Progression

| Split | Track | N | Mode B ↓ | RoBERTa ↓ | Hybrid-18 ↓ | Func% | CV | Pass% | 3g-Jacc | ΔW% | `D1`–`D10` | Gram ↑ | ClnEr | DualEr | Comp ↑ |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **All 12** | Source (`v2.1`) | 12 | 49.26 | 26.15% | 48.50 | 25.7% | 0.34 | 8.3% | 0.99 | +0.0% | 12/12 | 89.3 | 2/12 | 2/12 | 79.10 |
| **All 12** | Commercial Humanizer Pro (`v2.1`) | 10 | 47.17 | 27.03% | 44.20 | 34.0% | 0.37 | 34.7% | 0.16 | +21.0% | 0/10 | 83.2 | 0/10 | 0/10 | 44.45 |
| **All 12** | Iter 0 Offline (`v2.0`) | 12 | 53.47 | 20.25% | 48.20 | 25.5% | 0.35 | 8.6% | 0.93 | -0.1% | 11/12 | 95.8 | 1/12 | 0/12 | 79.41 |
| **All 12** | Iter 1 Offline (`v2.1`) | 12 | 24.04 | 17.75% | 24.53 | 30.1% | 0.38 | 20.2% | 0.54 | +5.6% | 12/12 | 97.0 | 11/12 | 9/12 | 90.04 |
| **All 12** | **Iter 2b Offline (`v2.1` Final)** | 12 | **21.91** | 20.34% | **22.37** | **29.7%** | **0.40** | **18.3%** | **0.55** | **+5.4%** | **12/12** | **96.7** | **12/12** | **9/12** | **90.12** |
| **All 12** | Iter 0 AI-Team (`v2.0`) | 12 | 27.09 | 15.33% | 22.00 | 26.3% | 0.38 | 22.2% | 0.35 | -0.2% | 12/12 | 99.6 | 10/12 | 7/12 | 92.68 |
| **All 12** | Iter 1 AI-Team (`v2.1`) | 12 | 19.05 | 16.74% | 19.93 | 27.7% | 0.37 | 24.5% | 0.32 | +2.2% | 12/12 | 99.1 | 12/12 | 9/12 | 93.77 |
| **All 12** | **Iter 3 AI-Team (`v2.1` Final)** | 12 | **20.59** | **12.83%** | **21.39** | **27.5%** | **0.37** | **24.8%** | **0.33** | **+2.0%** | **12/12** | **98.9** | **12/12** | **10/12** | **94.15** |
| **Cross-Domain 4** | Commercial Humanizer Pro | 4 | 44.41 | 37.41% | 41.05 | 38.2% | 0.48 | 31.7% | 0.16 | +2.0% | 0/4 | 72.0 | 0/4 | 0/4 | 38.87 |
| **Cross-Domain 4** | **Iter 2b Offline** | 4 | **20.43** | 33.94% | **19.13** | 37.2% | 0.50 | 23.6% | 0.60 | +2.3% | **4/4** | 91.3 | **4/4** | 2/4 | **85.14** |
| **Cross-Domain 4** | **Iter 3 AI-Team** | 4 | **22.37** | **14.36%** | **21.64** | **31.2%** | **0.39** | **22.4%** | **0.26** | -7.5% | **4/4** | **98.5** | **4/4** | **3/4** | **94.79** |
| **Biomedical & Quantum 6** | Commercial Humanizer Pro | 6 | 49.01 | 20.11% | 46.29 | 31.2% | 0.30 | 36.7% | 0.16 | +33.7% | 0/6 | 90.6 | 0/6 | 0/6 | 48.17 |
| **Biomedical & Quantum 6** | **Iter 2b Offline** | 6 | **23.56** | **0.82%** | **24.30** | **25.1%** | **0.38** | 16.7% | 0.57 | **+8.5%** | **6/6** | **99.5** | **6/6** | **6/6** | **94.35** |
| **Biomedical & Quantum 6** | **Iter 3 AI-Team** | 6 | **19.15** | **4.21%** | **20.43** | **25.3%** | **0.41** | **26.4%** | **0.38** | **+10.6%** | **6/6** | **99.2** | **6/6** | **6/6** | **95.81** |
| **Torture Tests 2** | **Iter 2b Offline** | 2 | **19.93** | 51.71% | **23.07** | **28.3%** | 0.26 | 12.5% | 0.37 | **+2.2%** | **2/2** | **99.2** | **2/2** | 1/2 | **87.41** |
| **Torture Tests 2** | **Iter 3 AI-Team** | 2 | **21.34** | **35.66%** | **23.77** | **26.6%** | 0.24 | **25.0%** | **0.30** | -4.8% | **2/2** | **98.5** | **2/2** | 1/2 | **87.88** |

### 3.3 Anonymized Per-Passage Final Showdown (`P01–P12`)

| Passage ID & Domain (Anonymized) | Source (MB / RoB%) | Commercial Pro (MB / RoB% / Defs / Comp) | Iter 2b Offline (MB / RoB% / 3g / Comp / Dual) | Iter 3 AI-Team (MB / RoB% / 3g / Comp / Dual) |
|---|---|---|---|---|
| **`P01`** — Clinical Time-Series LaTeX | 54.5 / 0.4% | 50.5 / 1.1% / `c8` / 33.1 | **13.0 / 0.2%** / 0.55 / **93.8** / **Yes** | **14.5 / 0.1%** / 0.15 / **95.8** / **Yes** |
| **`P02`** — Medical Imaging IEEE Abstract | 35.1 / 68.4% | 40.8 / 73.6% / `c5h2` / 36.8 | **27.0** / 66.5% / 0.64 / 75.6 / No | **15.9** / 50.1% / 0.14 / **91.3** / No |
| **`P03`** — Systems Simulation Discussion | 48.7 / 18.2% | 57.8 / 51.5% / `c8h3` / 32.8 | **22.3 / 3.8%** / 0.58 / **93.5** / **Yes** | **26.0 / 1.7%** / 0.35 / **97.7** / **Yes** |
| **`P04`** — Biomedical Transcriptomics | 27.4 / 21.7% | 28.6 / 23.5% / `c6h3` / 52.8 | **19.4** / 65.3% / 0.65 / 77.7 / No | **33.1 / 5.6%** / 0.41 / **94.3** / **Yes** |
| **`P05`** — Clinical Triage Governance | 58.1 / 3.7% | 53.1 / 0.3% / `c7h2` / 50.2 | **24.4 / 1.3%** / 0.53 / **95.3** / **Yes** | **20.5 / 0.7%** / 0.26 / **94.3** / **Yes** |
| **`P06`** — Quantum/ML Simulation Methods | 62.0 / 0.5% | 74.9 / 0.2% / `c3h1` / 47.1 | **33.7 / 0.2%** / 0.51 / **94.5** / **Yes** | **16.9 / 0.5%** / 0.36 / **94.8** / **Yes** |
| **`P07`** — Calibration & Validation Results | 29.8 / 0.1% | 39.5 / 0.6% / `c10` / 54.4 | **29.8 / 0.1%** / 0.80 / **92.1** / **Yes** | **30.9 / 0.1%** / 0.29 / **99.7** / **Yes** |
| **`P08`** — Statistical Preprocessing | 49.3 / 1.2% | 72.1 / 1.6% / `c4` / 48.5 | **14.4 / 1.9%** / 0.68 / **95.3** / **Yes** | **2.2 / 2.3%** / 0.51 / **97.6** / **Yes** |
| **`P09`** — Subgroup Abstention Analysis | 73.8 / 1.6% | 16.8 / 46.3% / `c6` / 46.2 | **18.2 / 0.7%** / 0.35 / **95.6** / **Yes** | **29.4 / 20.2%** / 0.46 / **92.3** / **Yes** |
| **`P10`** — Clinical Deployment Ethics | 68.8 / 0.5% | 37.7 / 71.7% / `c6` / 42.7 | **20.9 / 0.7%** / 0.57 / **93.3** / **Yes** | **15.0 / 1.4%** / 0.41 / **96.1** / **Yes** |
| **`P11`** — SHA-256 Clean-Lock Torture Test | 42.2 / 97.9% | *(N/A)* | **30.6** / 99.8% / 0.45 / 79.8 / No | **32.1** / 67.9% / 0.41 / **82.0** / No |
| **`P12`** — Turnitin-Purple Spin Torture Test | 41.6 / 99.5% | *(N/A)* | **9.2 / 3.6%** / 0.30 / **95.1** / **Yes** | **10.6 / 3.4%** / 0.19 / **93.8** / **Yes** |

### 3.4 Fluency Hardening (`FLU-1`–`FLU-5`), Guarded Hybrid Ranking & Honest Residual Bounds

Every sentence of all `12` raw `v2.1` (`Iter 2b`) `deterministic_offline`
outputs was manually audited word-for-word against the `5` fluency bugs found in
`Iter 1`:

- **`FLU-1` (Zero Hyphen Slicing):** Non-hyphen boundaries in `OP-1` eliminated
  `100%` of mid-compound splits (keeping hyphenated domain modifiers intact).
- **`FLU-2` (Semantic-Safe Clause Fronting):** Contrast, negation, anaphora,
  and numeric-tail guards in `OP-2` eliminated `100%` of semantic-inverting PP
  fronting and compound-noun stranding.
- **`FLU-3` (Coordinated-List Passive Guard):** `OP-3` skips passivization over
  multi-item comma/`and` object lists (`0` broken passives).
- **`FLU-4` (Proper-Noun Casing & Structural Headings):** Preserves multi-word
  organization names (`American Type Culture Collection (ATCC)`) and keeps
  single-`\n` structural headings/labels (`Index Terms—`, `Results:`,
  `Conclusions:`, numbered headers) verbatim on their own lines.
- **`FLU-5` (Idiomatic Unpacking & Anti-Echo):** Fixes `-driven`/`-based`
  word order, prevents preposition echoes via 6-word rotation, and expands
  compact Methods spans to reach **`12/12` (`100%`) offline Clean Eradication**
  (upgrading overall offline fluency from `6/12` flawed in `Iter 1` to **`12/12`
  semantically faithful, grammatically clean, zero-corruption** in `Iter 2b`).

**Guarded `mode="hybrid"` Finding & Transparent Residual Bounds:**
1. **Guarded Hybrid Neural Selection (`P04` Breakthrough):** Selecting across
   `3` structurally distinct `D1`–`D10`-passing candidates under `Mode B <= 35`
   + capped offline hybrid ranking dropped `P04` independent RoBERTa AI
   probability from **`52.47% → 5.62%` (`-46.85 pp`)**, outperforming Source
   (`21.7%`), Commercial Pro (`23.5%`), and Offline (`65.3%`).
2. **Honest Two-Passage RoBERTa Bounds (`DualEr = 10/12`, not `12/12`):**
   - **`P02` (`50.1%` RoBERTa):** Window 2 scored **`0.22%` HUMAN**, while a
     compact enumerated IEEE abstract opening kept Window 1 elevated (`50.1%`
     still beats Source `68.4%`, Offline `66.5%`, and Commercial Pro `73.6%`,
     with Mode B `15.9`, Grammar `100.0`, `D1`–`D10` PASS).
   - **`P11` (`67.9%` RoBERTa):** Structurally bounded because **2 of its 4
     sentences are SHA-256 locked verbatim** (`100%` lock immutability enforced;
     still cut RoBERTa `-30.0 pp` from Source's `97.9%` with Mode B `32.1`).
3. **Honest Offline Scope:** On air-gapped `deterministic_offline`, mild
   literalness on unpacked noun phrases (e.g., `"policy for waiting"`) can
   remain on `6/12` passages with zero grammar or meaning errors; for full
   clause-tree re-realization (`3g-Jaccard ~0.26–0.33`), pair the engine with
   local Ollama, a BYO LLM, or Zero-API Agent-Handoff.

---

## 4. Competitive Feature Matrices (Verified 2026-12-05)

> *Verified directly via live GitHub REST API metadata, raw `README.md` / `LICENSE` inspection, and source-tree audits on **2026-12-05**. Legend: ✅ Supported natively | 🟡 Partial / manual / prompt-only | ❌ Not supported.*

### Table A: Primary Comparison (`academic-prose-humanizer` v3.0 vs. Walter Writes Pro & Top 8 GitHub Repos)

| Capability | **academic-prose-humanizer v3.0 (Ours)** | **Walter Writes Pro** *(Commercial)* | **blader/humanizer** *(77.2k★)* | **Turnitout-Humanizer** *(12.9k★)*\* | **AIScientists/academic-humanizer** *(7.2k★)* | **lynote-ai/humanize-text** *(3.5k★)* | **sgaofen/humanizer-local-model** *(1.3k★)* | **Moonlit/AIGC-Detector-Rewriter** *(508★)* | **DadaNanjesha/AI-Detector-Humanizer** *(550★)*† | **rudra496/StealthHumanizer** *(250★)* |
|---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| **True Open-Source License** | ✅ MIT | ❌ Closed SaaS | ✅ MIT | ❌ **Proprietary**\* | ✅ MIT | ✅ MIT | ✅ Apache-2.0 | ✅ Apache-2.0 | ✅ MIT | ✅ MIT |
| **Zero-API Local / Offline Execution** | ✅ 6-Op Stdlib (`12/12` ClnEr) + Local LLM | ❌ Cloud only | 🟡 Host LLM | ❌ Hosted mirrors | 🟡 Host LLM | ❌ Cloud API + Niutrans | ✅ 12B GGUF (6–14 GB RAM) | 🟡 Host LLM | ✅ SpaCy/NLTK/HF | 🟡 Ollama / VPS |
| **Bring-Your-Own-LLM + Zero-API Handoff** | ✅ 6 backends + Agent Handoff | ❌ Proprietary | 🟡 Agent LLM | ❌ None | 🟡 Agent LLM | ✅ OpenAI-compat | 🟡 External OpenAI-compat | 🟡 Agent LLM | ❌ None | ✅ 35 providers |
| **Local Web Studio + Inline Diff + Drafts** | ✅ `100vh` Studio (`0` `.innerHTML`, `22` routes) | ✅ SaaS Web UI | ❌ None | 🟡 Remote Streamlit | ❌ None | ❌ CLI/Docker (SaaS UI) | ✅ Desktop Webview Diff | ❌ None | 🟡 Streamlit (no diff) | ✅ Next.js Studio |
| **Turnitin PDF Cyan/Purple Ingestion** | ✅ PyMuPDF (`V2`/`V3`/`SIM`) | ❌ None | ❌ None | ❌ None | ❌ None | ❌ None | ❌ Text import only | 🟡 Manual paste | ❌ Generic HF PDF only | ❌ Text import only |
| **SHA-256 Clean-Sentence Locking** | ✅ Automatic + Verified | ❌ None | ❌ None | ❌ None | ❌ None | ❌ None | 🟡 Manual "Create fact" | ❌ Prompt-only | ❌ None | ❌ None |
| **LaTeX / Bio / Math / Citation Shield** | ✅ `⟦...⟧` + `D1–D10` + `+ Pin Term` | ❌ `61.1%` crit. fail‡ | ❌ Prompt-only | 🟡 Unaudited closed app | ❌ Prompt-only | ❌ MT drifts terms | 🟡 Digits stderr (`10.5%` err) | ❌ Prompt-only (245 KB) | 🟡 Regex cites only | ❌ None |
| **Anti-Word-Spin / Purple-Spin Guard** | ✅ Calibrated guard (`spin_alert`) | ❌ None | ❌ None | ❌ Uses 1:1 synonym swap | ❌ None | ❌ 4-hop MT | ✅ Human-trained | 🟡 Prompt rules | ❌ Uses WordNet spin | ❌ 500+ synonym swaps |
| **Closed-Loop Verify + Diagnostic Retry** | ✅ Bounded `D1–D10` + Mode B / Hybrid | 🟡 Manual "Rewrite" | 🟡 Prompt self-check | ❌ None | 🟡 Prompt self-check | ❌ Open-loop | ❌ Single-shot | 🟡 External manual loop | ❌ Single-shot | 🟡 Static RoBERTa best-of-8 |
| **Academic Formats (`.tex`/`.docx`/`.md`)** | ✅ Atomic + Browser `.docx` Round-Trip | 🟡 Upload/paste | 🟡 Agent file edit | 🟡 Remote upload | 🟡 Agent file edit | ❌ `.txt` / string | 🟡 `.md`/`.docx` (loses runs) | 🟡 Manual | 🟡 PDF read only | 🟡 `.pdf`/`.docx` |
| **Presets + Batch + History + Auto-Fix Grammar** | ✅ All 4 built-in + Undo | ✅ SaaS (word caps) | ❌ None | 🟡 Batch ZIP | ❌ Grant/paper modes | ❌ CLI tiers | 🟡 Batch script | ❌ Ledger text | 🟡 Batch PDF | ✅ Presets + Batch + Grammar |
| **Local MCP Server + Agent Add-On Harness** | ✅ 21-tool stdio MCP + 5 TOML contracts + 9-event harness + 5 runtimes (`install_addon.py`) | 🟡 Paid remote MCP | ✅ Skill only | ❌ None | ✅ Skill only | ❌ n8n / Docker | 🟡 `AGENTS.md` | ✅ Skill only | ❌ FastAPI only | ❌ CLI only |
| **Honest Non-Guarantee & Ethics Policy** | ✅ Explicit offline-proxy notice | 🟡 Marketing claims | ✅ Explicit | ❌ "Destroyer" hype | ✅ Explicit | ✅ Explicit | ✅ Explicit | ✅ Explicit | 🟡 "Avoids detector" | 🟡 "Bypass" branding |

*\*`AhmadHassan-BTed/Turnitout-Humanizer` (12,909★) is a docs-only GitHub repository with zero engine source code and a Proprietary "All Rights Reserved" `LICENSE`.*  
*†Combined stars of `DadaNanjesha/AI-Text-Humanizer-App` (448★) and successor `DadaNanjesha/AI-content-detector-Humanizer` (102★).*  
*‡Measured across all 90 Turnitin cyan spans in our empirical forensic audit (`55 / 90` critical defects; `0 / 90` usable verbatim) and independently replicated in our 10-passage cross-domain showdown (`0 / 10` passing `D1`–`D10`, `63` critical defects).*

### Table B: Supplementary Academic, CLI/CI, MCP & Research-RL Peers

| Repository | Stars | License | Core Innovation | Key Gap vs. `academic-prose-humanizer` v3.0 |
|---|---:|---|---|---|
| [`Nanako0129/sepia`](https://github.com/Nanako0129/sepia) | 4,033 | MIT | StoryScope narrative-architecture skill + 5-platform plugins | Fiction/tech-docs focus; no academic LaTeX/bio shield, no Turnitin PDF parser, no statistical detector or Web Studio. |
| [`xiaofenggan01/aigc-reduce`](https://github.com/xiaofenggan01/aigc-reduce) | 817 | MIT | Academic anti-colloquialization gate + 13-dim Python scan | Chinese/CNKI-centric heuristic; prompt-only protection; no Turnitin PDF ingestion, SHA-256 locks, or standalone rewriter. |
| [`harshaneel/humanize`](https://github.com/harshaneel/humanize) | 664 | MIT | 50+ paper literature synthesis (`humanize` + `ai-check`), Binoculars check | Pure `SKILL.md` (zero code); explicitly hits learned-classifier ceiling (`99–100%` AI); no document/Turnitin tooling. |
| [`Aboudjem/humanizer-skill`](https://github.com/Aboudjem/humanizer-skill) | 337 | MIT | Zero-dep Node CLI `0–100` score, `--check-facts`, CI/pre-commit gate | Blog/README focus; naive token fact-check misses swapped numbers/claims; no Turnitin PDF, LaTeX, or rewriter engine. |
| [`martiansideofthemoon/ai-detection-paraphrases`](https://github.com/martiansideofthemoon/ai-detection-paraphrases) | 210 | Apache-2.0 | DIPPER 11B discourse paraphraser (NeurIPS 2023) | Needs `>=40 GB` GPU VRAM; unmaintained since 2023; no UI/document pipeline; high diversity degrades academic fidelity. |
| [`ColinLu50/Evade-GPT-Detector`](https://github.com/ColinLu50/Evade-GPT-Detector) | 70 | None | SICO in-context example optimization (TMLR 2024) | Research scripts targeting legacy 2023 detectors; no document preservation, no Turnitin/LaTeX shield, no UI. |
| [`zhouying20/HMGC`](https://github.com/zhouying20/HMGC) | 60 | Apache-2.0 | COLING 2024 ADAT adversarial attack via surrogate detector | Adversarial word perturbations risk Turnitin Purple flags and scientific distortion; research scripts only. |
| [`Firdavs-coder/ai_humanizer`](https://github.com/Firdavs-coder/ai_humanizer) | 41 | None | Minimal Streamlit + local Ollama `phi3` | Explicitly injects "smart typos" & repetition (peer-review fatal); unlicensed; no document or invariant support. |
| [`suraj-ranganath/StealthRL`](https://github.com/suraj-ranganath/StealthRL) | 25 | MIT | GRPO + LoRA on Qwen3-4B against 2-detector ensemble (2026) | Single-shot research benchmark (`MAGE`); multi-GPU/`tinker` setup; zero Turnitin/LaTeX/invariant/document tooling. |
| [`aousabdo/humanizer-mcp`](https://github.com/aousabdo/humanizer-mcp) | 2 | MIT | Smooth PyPI/npm/Docker MCP server + onboarding PDF guides | Uncalibrated blog-oriented 8-signal heuristic (penalizes formal academic prose); zero Turnitin/LaTeX/SHA-256 locks. |

---

## 5. Reproducing Our Portable Verification Suite

Anyone cloning this repository can run the full portable verification suite in
seconds with zero API keys and zero network access:

```bash
# 1. Bytecode verification
python -m compileall -q src tests examples

# 2. Portable unit & integration test suite (Mode A/B, D1-D10, 6-op decompressor, FLU-1..5, Web Studio, MCP)
PROSE_HUMANIZER_PORTABLE_TESTS=1 python -B -m unittest discover -s tests -v

# 3. End-to-end offline SDK & CLI smoke verification
python examples/sdk_quickstart.py
prose-humanize detect examples/sample_paper.tex --mode zero_ml
prose-humanize humanize examples/sample_paper.tex \
  --turnitin examples/sample_turnitin_map.json \
  --provider deterministic_offline \
  --freeze-terms "TRIPOD+AI" \
  --out sample_paper_humanized.tex \
  --receipt sample_paper_receipt.json
prose-humanize grammar examples/sample_manuscript.md --fix
```
