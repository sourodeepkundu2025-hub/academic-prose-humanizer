# Academic Integrity, Responsible Use & Proxy Limitations

`academic-prose-humanizer` is built by and for researchers, students, and
technical writers who want **transparent, reproducible, scientifically faithful
prose editing** — never deception, ghostwriting, or plagiarism.

---

## 1. Intended & Acceptable Use

This tool is designed as a **scholarly copy-editing and de-templating aid for
author-written drafts**, including:

- Polishing non-native English researchers' manuscripts to remove stiff,
  formulaic, or over-compressed phrasing while preserving every equation,
  citation, dataset statistic, and clinical/engineering standard verbatim.
- Eliminating false-positive mechanical prose patterns (stacked noun modifiers,
  repetitive sentence openers, boilerplate transitions, mixed UK/US spelling,
  and accidental paraphraser clichés) before peer review.
- Auditing unpublished manuscripts locally for grammar, register consistency,
  citation/math integrity (`D1`–`D10`), and n-gram overlap against one's own
  prior drafts or references — without uploading embargoed work to commercial
  cloud SaaS servers.
- Researching AI-text stylometry, detector robustness, and anti-Goodhart
  calibration transparently with open weights and open code.

## 2. Prohibited & Unsupported Uses

We explicitly oppose and do **not** engineer features for:

- **Ghostwriting or misrepresenting authorship:** Submitting machine-generated
  research claims, fabricated experiments, or unverified literature reviews as
  original human scholarship violates fundamental research ethics.
- **Plagiarism obfuscation:** Rewording another author's work to hide uncredited
  copying is plagiarism regardless of similarity score. Our `similarity` tool is
  an originality guard meant to help authors *attribute and cite properly*, not
  conceal unattributed copying.
- **Adversarial obfuscation tricks:** This engine **never** inserts zero-width
  Unicode characters, Cyrillic/Greek homoglyphs, hidden white text, deliberate
  spelling errors ("smart typos"), or auto-fabricated references (`Auto-Citation
  Generators`). Such tricks trigger institutional integrity flags and corrupt
  the scientific record.

## 3. Authorship Transparency & Disclosure Guidance

Major publishers and institutions maintain specific policies on AI-assisted
language editing (e.g., ICMJE, COPE, IEEE, Nature Portfolio, Springer, Elsevier,
Frontiers, ACM, NSF, NIH):

- **Verify your target venue's policy before submission.** Many journals permit
  grammar and clarity editing tools while requiring a brief statement in the
  *Acknowledgments* or *Methods* section (for example: *"Local language-editing
  tooling was used strictly to improve phrasing clarity on author-written text;
  all scientific claims, analyses, citations, and conclusions are the sole
  responsibility of the authors."*).
- **Retain full author accountability.** Authors must inspect every diff (via
  the Web Studio Cobalt-Blue Diff view and SHA-256 audit receipt) and verify
  that every sentence reflects their exact scientific intent before submission.

## 4. Explicit Non-Guarantee & Offline-Proxy Disclaimer

> **Mode B Is an Offline Proxy, Not Turnitin Clearance:**
> Local Mode B scores (`Tier1_ZeroML_AntiGoodhart_13f` and optional
> `Tier3_Hybrid_AntiGoodhart_18f`) are empirically calibrated statistical risk
> indicators trained via Leave-One-Manuscript-Out cross-validation on academic
> prose. **They are NOT Turnitin's proprietary production classifier and provide
> zero guarantee of any specific institutional Turnitin AI or Similarity score.**
>
> Likewise, structural editing in `deterministic_offline` or BYO-LLM modes
> improves readability and lowers statistical template signals, but institutional
> submission and human editorial review remain the sole authoritative checks.

## 5. Data Confidentiality for Embargoed & Clinical Research

Unpublished manuscripts, grant proposals, and peer-review drafts should never be
leaked to opaque third-party SaaS platforms that train on user submissions:

- Use **`deterministic_offline`** or **local `ollama` / `openai_compat` (LM
  Studio / vLLM)** to keep 100% of manuscript text on your own machine.
- Never paste Protected Health Information (PHI) or personally identifiable
  patient records into any external cloud provider endpoint.
- Keep `prose-humanize serve` bound to `127.0.0.1` (its default) so local
  editing sessions and SQLite history stay strictly private on your machine.
