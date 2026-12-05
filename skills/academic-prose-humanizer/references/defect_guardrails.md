# Ten-Layer D1-D10 Deterministic Defect Guardrails & Academic Integrity

## 1. Complete `D1`–`D10` Anti-Corruption Matrix (`invariants.py`)

Every rewrite candidate is deterministically checked across all 10 layers. Any critical defect triggers **hard rejection** (never patched into the user's manuscript).

| Layer | Protected Invariant | Concrete Hard-Rejected Failure Modes |
|---|---|---|
| **`D1`** | Markup, Sentinels & Citations | Dropped/reordered `\cite{}`, stripped `\eqref{}`/`\ref{}`/`$...$`/`\texttt{}`/`\%`, missing bare math commands (`\sqrt`, `\frac`), missing/duplicated/corrupted `⟦...⟧` sentinels or dangling brackets |
| **`D2`** | Casing Integrity (`D2` & `D2b`) | Spurious mid-sentence Title-Case eruptions (`>=2` unwarranted capitalized words) or lowercase sentence-start collapse |
| **`D3`** | Acronyms, Bio Symbols, Standards & Compounds | Altered clinical/ML standards (`TriPod + AI`, `Dicom-Sr`), mutated gene/accession/cell tokens (`PHF5A`, `GSE20680`, `CD8+`, `EA.hy926`, second-occurrence `thp-1` case drift), corrupted datasets (`CGMacros`, `OhioT1DM`, `DINOv2`), modified `freeze_terms` |
| **`D4`** | Numbers, Inequalities, Units & Statistical Tests | Hallucinated counts (`36 -> 48`), digit transpositions (`0.0656 -> 0.0665`), dropped leading-dot decimals (`.971`), flipped inequalities (`<0.98 -> >.98`), unit confusion (`pp` vs `%`), multiplier inversions (`fourfold` vs `one-quarter`), dropped named statistical tests (`paired t-test`, `Student's t-test`, `Welch's t-test`, `ANOVA`, `chi-square`, `Wilcoxon`, `Mann-Whitney`, `Kruskal-Wallis`), altered verbal thresholds (`no more than half`) |
| **`D5`** | Semantic Polarity & Antonyms | Boolean negation flips (`with` vs `with no`), scientific antonym inversions (`structured`/`unstructured`, `worse`/`smaller Brier`, `tied`/`outperformed`, `columns`/`rows`, `historical`/`today`), causal or methodological inversions |
| **`D6`** | Clause & Sentence Completeness | Silent sentence or clause deletion, mid-sentence truncation, dropped structural labels (`Index Terms—`, `Keywords:`, `Results:`) |
| **`D7`** | Mechanics, Hygiene & Preambles | Duplicate word stutters (`the the`), prose em-dashes (`—`/`---`) or spaced hyphens (` - `), run-on sentences `>45` words, missing terminal punctuation, leaked LLM chat preambles (`Beginning:`, `Here is the revised text:`, `Sure,`), academic contractions (`didn't`, `wasn't`) |
| **`D8`** | Scholarly Register & Word Budget | Second-person pronouns (`you`/`your`), first-person pronouns (`I`/`we`/`our`/`us`) when `voice_policy="third_person_strict"`, unescaped `&` or `and/or`, scare-quote surge, word expansion exceeding `+25%` hard cap |
| **`D9`** | Paragraph Structural Parity | Split or merged paragraph counts, stray punctuation-only paragraphs, collapsed single-`\n` structural headings |
| **`D10`** | Cross-Span Enumeration & Modality | Colliding discourse ordinals across neighboring spans (`Thirdly`/`Fourthly`, `RQ3`/`RQ4`), and Tier-0 claim-strength inflation (e.g., turning cautious evidence `suggests` / `indicates` into absolute `proves` / `guarantees`) |

## 2. Fail-Closed Fallback Policy

- Every span runs up to its configured retry budget (`max_passes` / `max_span_retries` from `contracts/harness.toml`).
- On any `D1`–`D10` failure or `spin_alert`, the harness feeds exact defect codes and feature gaps back to the rewriter for targeted correction.
- If no candidate achieves a clean `D1`–`D10` pass within the retry budget, the harness **never** forces a broken rewrite: it retains the original span verbatim and marks the span `status: "needs_review"` in the final audit receipt so the human author can inspect it directly.

## 3. Responsible Use & Academic Integrity Boundaries

- **Intended Use:** Transparent scholarly copy-editing, de-templating of author-written drafts, non-native English clarity polishing, pre-submission invariant/grammar/originality auditing, and open stylometry research.
- **Strictly Prohibited:** Ghostwriting unauthored research, disguising unattributed plagiarism, inserting zero-width Unicode characters, Cyrillic/Greek homoglyphs, hidden text, deliberate "smart typos", or fabricated citations.
- **Mandatory Proxy Disclosure (`OFFLINE_PROXY_DISCLAIMER`):** Mode B scores (`Tier1_ZeroML_AntiGoodhart_13f` and optional `<=25%` capped `Tier3_Hybrid_AntiGoodhart_18f`) are locally calibrated offline statistical proxies trained via LOMO cross-validation — **never Turnitin's proprietary classifier and never a guarantee of any institutional score**.
- **Venue Policy Compliance:** Remind authors to verify target journal/conference disclosure guidelines (ICMJE, COPE, IEEE, Nature, Springer, Elsevier, Frontiers, ACM) and review every word diff before submission.
