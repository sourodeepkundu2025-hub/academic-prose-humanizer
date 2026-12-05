# System Architecture (`prose_humanizer` v3.0)

`academic-prose-humanizer` is architected as a **cross-platform, declarative
TOML-contract-driven, event-driven LLM add-on harness** backed by a
zero-dependency, offline-first Python 3.10+ verification-and-rewriting runtime:

- **Primary Add-On Harness Surface:** `5` declarative TOML contracts
  (`contracts/*.toml`), a persistent `9`-event / `8`-state `HumanizerHarness` +
  `EventBus` (`state.json` + append-only `events.jsonl`), `3` executable
  fail-closed lifecycle hooks (`hooks/*.py`), `4` portable AgentSkills
  (`skills/`), `5` dual-format (`.md` + `.toml`) Editorial Team agents
  (`agents/`), `5` native runtime plugin bundles (`plugins/`), a `1`-command
  installer (`scripts/install_addon.py`), and a **`21`-tool JSON-RPC 2.0 stdio
  MCP server** (`6` `harness_*` + `15` `local_*`).
- **Companion Deterministic Runtime:** Unified **`18`-subcommand CLI**
  (`prose-humanize`), `6`-operator air-gapped structural decompressor
  (`offline_decompressor.py`), Mode A `4`-format Turnitin PDF ingestion,
  cryptographic SHA-256 clean-sentence locks, cross-domain `D1`–`D10`
  anti-corruption shield, clean Python SDK, and an optional **`1280×720`
  `100vh` Local Web Studio** (`127.0.0.1:8765`, `22` HTTP routes, `0`
  `.innerHTML`, `0` CDNs).

---

## 1. Event-Driven Controlled LLM Harness Pipeline

Unlike single-shot prompt wrappers or unconstrained black-box paraphrasers,
every revision driven by an active LLM (**Antigravity, Claude Code, OpenAI
Codex, Cursor, or GitHub Copilot**) or built-in provider executes through a
**contract-governed, fail-closed `9`-event state machine** (`contracts/harness.toml`):

```mermaid
flowchart TD
    S0(["INIT"]) --> E1["1. on_intake<br>State: INTAKE<br>Resolve contracts/presets.toml (4-axis bands)<br>Mode A Turnitin ingest OR Mode B baseline detect"]
    E1 --> E2["2. on_lock_and_freeze<br>State: LOCKED_AND_FROZEN<br>Dual SHA-256 clean locks (WHITE < 15%)<br>Cross-domain ⟦...⟧ sentinel freeze + BB-1..BB-4 plan"]
    E2 --> E3["3. on_before_rewrite<br>State: REWRITE_DISPATCHED<br>Emit 1-span frozen directive, locked context bridges,<br>allowed operators (OP-1..OP-8) & target bands"]
    E3 --> LLM["Active Frontier LLM (MCP/CLI)<br>OR Built-In Provider (6-Op Offline / Ollama / BYO-LLM)"]
    LLM --> E4["4. on_candidate_generated<br>State: CANDIDATE_GATE<br>Sentinel restore + D1-D10 shield + Purple-Spin +<br>Mode B / preset band + Grammar evaluation"]
    E4 -- "Critical/High Defect OR Above Target<br>(retries remaining)" --> E5["5. on_retry_requested<br>State: CANDIDATE_GATE<br>Emit surgical repair directive<br>(failed D1-D10 rules & missed bands)"]
    E5 --> E3
    E4 -- "Retries Exhausted (Fail-Closed)" --> FB["Keep Original Verbatim<br>(span status = NEEDS_REVIEW)"]
    E4 -- "D1-D10 PASS + Risk & Spin Cleared" --> E6["6. on_candidate_verified<br>State: CANDIDATE_GATE<br>Store ranked Top 1-3 drafts + Cobalt-Blue Word Diff"]
    E6 --> MORE{"More Pending<br>Spans?"}
    FB --> MORE
    MORE -- "Yes" --> E3
    MORE -- "No" --> E7["7. on_semantic_audit_recorded<br>State: SEMANTIC_AND_VOICE_AUDIT<br>Independent auditor verdict (semantic-critic /<br>voice-editor / blind-auditor; zero_self_approval = true)"]
    E7 -- "Auditor REJECT" --> E3
    E7 -- "Auditor PASS (or optional non-strict apply)" --> E8["8. on_pre_write_lock_guard<br>State: CERTIFIED<br>Fail-closed 100% SHA-256 LOCKED_WHITE parity<br>+ 0 leaked ⟦...⟧ sentinels check"]
    E8 -- "Any Lock Drift or Sentinel Leak" --> BLK["BLOCKED (Exit 2 / Fail-Closed)"]
    E8 -- "100% SAFE" --> E9["9. on_apply_and_certify<br>State: APPLIED<br>Atomic .tex/.md/.docx/.txt write + SHA-256 Receipt<br>+ state.json + append-only events.jsonl"]
```

### Persistence & Auditability (`harness.py`)
- Every session writes atomically under `<session_dir>/<session_id>/` (default `.prose_harness/<session_id>/`):
  - **`state.json`**: Atomic snapshot of current state (`INIT` → `APPLIED`), resolved `presets.toml` target bands, SHA-256 lock digests, per-span frozen packets, ranked verified drafts, independent audit records, and retry history.
  - **`events.jsonl`**: Append-only JSONL audit log recording every emitted event (`seq`, `timestamp_utc`, `event`, `session_id`, `state`, `payload`).
- **`EventBus` Hooks:** Python callers can subscribe callbacks to any named lifecycle event (or `"*"`) via `harness.event_bus.subscribe(event_name, callback)` alongside the standalone CLI hooks in `hooks/`.
- **`zero_self_approval = true`:** `record_audit(...)` deterministically rejects self-approval from `structural-rewriter` or any actor ID matching the span's submitting author, requiring an independent auditor role (`semantic-critic`, `voice-editor`, or `blind-auditor`).

---

## 2. Declarative TOML Contracts (`contracts/`)

All behavioral policies, numerical target bands, defect gates, auto-routing
patterns, and multi-agent role boundaries live in **5 pure-TOML contracts**
stored in `contracts/` and mirrored byte-for-byte in
`src/prose_humanizer/data/contracts/` (bundled inside every built wheel and
verified by `prose-humanize harness validate-contracts`):

| Contract File | Schema Version | Authoritative Specification |
|---|---|---|
| `contracts/harness.toml` | `prose_humanizer_harness_contract_v3` | `8` states (`INIT`..`APPLIED`), transition graph, `9` ordered lifecycle events, retry budgets (`max_passes = 3`, `candidates_per_pass = 2`, `return_drafts = 3`), hybrid neural cap (`0.25`), and mandatory policies (`fail_closed`, `zero_self_approval`, `offline_proxy_disclaimer_required`, `require_sha256_lock_parity`, `forbid_unresolved_sentinels`, `atomic_writes`). |
| `contracts/presets.toml` | `prose_humanizer_presets_contract_v3` | Complete 4-axis Walter-parity + Q1-academic control matrix: `6` `readability` levels (`high_school`, `university`, `masters`, `phd`, `journalist`, `general`) × `6` `purpose` registers (`academic`, `journal_q1`, `thesis`, `technical_report`, `grant`, `general`) × `4` `strength` levels (`light`, `balanced`, `enhanced`, `maximum`) × `2` `voice_policy` modes (`third_person_strict`, `first_person_allowed`) = **`288` validated target-band contracts** (`func_share`, `MTLD`, `CV`, `IQR`, `mean_sl`, `max_sentence_words`, `passive_pct`, `trigram_jaccard`, `word_delta`, `target_mode_b_score`, `allowed_operators`). |
| `contracts/invariants.toml` | `prose_humanizer_invariants_contract_v3` | Machine-readable `D1`–`D10` blocking/advisory rule lists, SHA-256 `LOCKED_WHITE` (`< 0.15` AI ratio) multiplicity locks, `8` cross-domain shield flags, `FLU-1`–`FLU-5` fluency guards, and `BB-1`–`BB-4` boundary-bridge rules. |
| `contracts/routing.toml` | `prose_humanizer_routing_contract_v3` | `7` prioritized auto-routes (`turnitin-mode-a-remediation`, `purple-spin-despin`, `full-paper-editorial-swarm`, `local-web-studio`, `zero-report-ai-audit`, `grammar-and-originality-check`, `single-sentence-humanize`) evaluated *after* `5` fail-safe exclusions (paper drafting from scratch, Gate 5 LaTeX build, CV/resume, UI anti-slop, marketing copy). |
| `contracts/team.toml` | `prose_humanizer_team_contract_v3` | `5`-role Editorial Team (`diagnostician`, `structural-rewriter`, `semantic-critic`, `voice-editor`, `blind-auditor`), strictly disjoint `write_scope` paths, directed handoff triggers, `author_cannot_self_approve = true`, and fast-path (`<= 3` spans) vs. parallel swarm (`>= 4` spans) thresholds. |

### Executable Cross-Platform Hooks & Add-On Layer
- **Executable Hooks (`hooks/`):** `hooks/hooks.json` wires three zero-dependency scripts (`hooks/pre_invocation_route.py`, `hooks/post_rewrite_gate.py`, `hooks/pre_write_lock_guard.py`) to `UserPromptSubmit` / `PreInvocation`, `PostToolUse`, and `PreToolUse`. Both guard hooks fail closed with exit code `2` and structured JSON repair diagnostics on violation.
- **Portable Cross-Platform Pack:** `skills/` (`4` AgentSkills packages), `agents/` (`5` dual-format `.md` + `.toml` role definitions), `rules/HUMANIZER_GUARDRAILS.md`, `plugins/{antigravity,claude-code,codex,cursor,copilot}/`, and `scripts/install_addon.py` package the entire harness cleanly for all 5 major agent runtimes. See [docs/MCP_AND_SKILLS.md](MCP_AND_SKILLS.md).

---

## 3. Core Architectural Pillars

### Pillar 1 — Dual-Mode Targeting (`Mode A` & `Mode B`)
- **Mode A (`turnitin_ingest.py`)** ingests real institutional Turnitin PDFs
  (`AI_V2_DUAL`, `AI_V3_UNIFIED`, `SIM_MODERN`, `SIM_CLASSIC`) as well as JSON
  and Markdown flag maps. It aligns PDF highlight layers monotonically onto the
  source manuscript (`.tex`, `.md`, `.docx`, `.txt`) and locks every clean
  `WHITE` sentence (`<15%` highlighted) verbatim.
- **Mode B (`features.py`, `detector.py`, `neural_oracle.py`)** operates
  completely without a Turnitin report, scoring passages in `<10 ms` via a
  Leave-One-Manuscript-Out (LOMO) calibrated 13-feature anti-Goodhart logistic
  model (`Tier1_ZeroML_AntiGoodhart_13f`) paired with a dedicated
  **Turnitin-Purple Paraphrase-Spin Alert Detector** (`spin_alert`).
- **Detector Telemetry (`detector.py`):**
  - Uses unified `is_latex_text(...)` detection so inline math (`$...$`),
    escaped `\%`, and bare math commands (`\sqrt`, `\frac`, `\le`, etc.) are
    consistently stripped before stylometric feature extraction.
  - Emits per-sentence risk scores (`sentence_scores`) with exact character
    offsets, `human_probability_0_100`, plain-English `confidence_summary`, and
    ranked **`most_ai_sentences`** & **`most_human_sentences`** lists.
  - Optional offline neural adapter (`--mode hybrid`) is strictly capped at
    `<=25%` blend weight (`0.75 * p_tier1 + 0.25 * p_tier3`) and falls back
    gracefully to `zero_ml` if `torch`/`transformers` or cached weights are absent.

### Pillar 2 — Cryptographic Clean-Sentence Locks & Cross-Domain Sentinel Freezing (`locks_and_freeze.py`)
1. **Dual SHA-256 Clean Locks:** Every untouched clean sentence is hashed in
   both raw source form (`raw_sha256`) and markup-stripped canonical form
   (`canonical_sha256`). Before final write, `verify_clean_sentence_locks`
   verifies exact multiplicity parity (`0.0%` unintended drift).
2. **Ordered Cross-Domain Sentinel Freezing:** Before any LLM or offline
   operator sees a flagged span, immutable elements are replaced by opaque
   indexed tokens in strict specificity order:
   - **Container pass (first, keeping nested digits/terms atomic):**
     - `⟦CITE_001⟧` — `\cite{...}`, `\citep[...]`, `\citet{...}`
     - `⟦REF_001⟧` — `\ref{}`, `\eqref{}`, `\pageref{}`, `\cref{}`, `\label{}`
     - `⟦URL_001⟧` — `\url{}`, `\href{}{}`, `https://...`, DOIs (`10.xxxx/...`)
     - `⟦CODE_001⟧` — `\texttt{...}`, inline Markdown backticks, standalone `\%`
     - `⟦MATH_001⟧` — `$ ... $`, `$$ ... $$`, `\[ ... \]`, `\( ... \)`
   - **Custom user-pinned terms (pass 1b):** Longest-first, case-sensitive
     `protected_terms` / `--freeze-terms` (`+ Pin Term` chips in Web Studio) ->
     `⟦TERM_###⟧`.
   - **Cross-domain technical, clinical & bioinformatics entities (pass 2, before numbers):**
     - Multi-word standards & public benchmark datasets (`HL7 FHIR`, `CLAIM 2024`,
       `WHO CNS5`, `TCGA-GBM`, `BraTS 2021`, `ImageNet`, `PhysioNet`, `MIMIC-IV`).
     - Dotted cell lines (`EA.hy926`, `NIH.3T3`), signed immune/ion markers
       (`CD8+`, `CD4+`, `HER2+`, `PD-L1+`), compound clinical/bio/ML standards
       (`TRIPOD+AI`, `DECIDE-AI`, `DICOM-SR`, `CONSORT-AI`, `RT-qPCR`, `THP-1`,
       `M1-like`, `macro-F1`, `1-RDM`), hyphenated rank tokens (`top-2`, `top-5`),
       snake-case identifiers (`ibm_kingston`, `Case_ID`), alphanumeric gene
       symbols & GEO accessions (`F5`, `PHF5A`, `S100A12`, `GSE20680`, `T1Gd`),
       CamelCase datasets & models (`CGMacros`, `OhioT1DM`, `DINOv2`, `BioBERT`,
       `mRNA`, `qPCR`), and ALL-CAPS acronyms (`AUROC`, `MRI`, `PHI`, `QAOA`).
   - **Numeric, interval & inequality pass (pass 3):**
     - `⟦NUM_001⟧` — set notation (`{0, 1}`, `[67,68,69]`), atomic `X ± Y`
       intervals (`87.2% ± 2.3%`, `3.89 ± 0.32-fold`), leading-dot decimals
       (`.971`, `.109`), LaTeX `--` & hyphen ranges, inequalities (`<0.98`,
       `>= 10^-10`), scientific notation, and units (`%`, `\%`, `pp`, `ms`,
       `Hz`, `GB`, `mm`, `mL`, `s`, `-fold`).
3. **1-to-1 Bijection Verification:** `restore_protected_tokens` rejects any
   candidate with missing, duplicated, unknown, or unresolved sentinels or
   dangling `⟦` / `⟧` brackets.

### Pillar 3 — 1-Span-Per-Packet Planning & 4 Boundary-Bridge Rules (`planner_and_patcher.py`)
- **1 Target Span per Packet:** Short flagged runs are never packed across
  unrelated paragraphs (eliminating the `D9` split failure mode).
- **Rule `BB-1` (Read-Only Context Bridges):** 1–2 locked sentences immediately
  before and after each editable span are attached read-only for discourse continuity.
- **Rule `BB-2` (Contiguous Span Grouping):** Adjacent flagged sentences inside
  the same paragraph are grouped into one editable span so burstiness (`CV`,
  `IQR`) can be shaped holistically.
- **Rule `BB-3` (Canonical Seam Nouns):** Domain nouns extracted from locked
  neighbors keep terminology uniform across locked/editable seams without synonym cycling.
- **Rule `BB-4` (Seam-Window Verification):** Candidates are scored inside the
  assembled `(context_before + candidate + context_after)` seam window to catch
  boundary discontinuities or seam AI-risk spikes.

### Pillar 4 — 10-Layer `D1`–`D10` Anti-Corruption Gate (`invariants.py`)
Every candidate is screened deterministically across 10 independent defect layers
specified in `contracts/invariants.toml`:

| Layer | Protected Invariant | Examples of Hard-Rejected Defects |
|---|---|---|
| **`D1`** | Markup, Sentinels & Citations | Dropped/reordered `\cite{}`, stripped `\eqref{}` / `$...$` / `\texttt{}` / `\%` / bare math commands (`\sqrt`), missing/duplicated `⟦...⟧` |
| **`D2`** | Casing Integrity (`D2` & `D2b`) | Mid-sentence Title-Case explosions (`>=2` spurious caps), lowercase sentence-start collapse, LLM preamble injection |
| **`D3`** | Acronyms, Bio Symbols, Standards & Compounds | Mangled clinical standards (`TriPod + AI`, `Dicom-Sr`), mutated gene symbols/accessions (`PHF5A`, `GSE20680`, `CD8+`, `EA.hy926`), altered datasets (`CGMacros`, `OhioT1DM`, `DINOv2`), corrupted custom `--freeze-terms` |
| **`D4`** | Numbers, Inequalities, Units & Statistical Tests | Hallucinated counts (`36 -> 48`), digit transpositions (`0.0656 -> 0.0665`), dropped leading-dot decimals (`.971`), flipped inequalities (`<0.98 -> >.98`), `pp` vs `%` drift, fabricated statistical tests (`paired t-test`, `Wilcoxon`) or verbal thresholds |
| **`D5`** | Semantic Polarity & Antonyms | Negation flips (`with` vs `with no`), scientific antonyms (`structured`/`unstructured`, `worse`/`smaller Brier`, `columns`/`rows`, `tied`/`outperformed`) |
| **`D6`** | Clause & Sentence Completeness | Silent clause/sentence deletion, mid-sentence truncation, dropped structural headings (`Index Terms—`) |
| **`D7`** | Mechanics, Hygiene & Run-Ons | Stutters (`the the`), prose em-dashes / spaced hyphens, `>max_sentence_words` run-ons, missing terminal punctuation, comma splices |
| **`D8`** | Scholarly Register & Word Budget | 2nd-person `you/your` (and 1st-person under `third_person_strict`), unescaped `&`, `and/or`, academic contractions (`didn't`, `wasn't`), scare-quote surge, `>25%` word bloat |
| **`D9`** | Paragraph Structural Parity | Split or merged paragraph counts, stray punctuation-only paragraphs, collapsed single-`\n` structural headings |
| **`D10`** | Cross-Span Enumeration & Modality | Colliding discourse ordinals (`Thirdly` repeated across spans) and Tier-0 claim-strength inflation |

### Pillar 5 — 6-Operator Air-Gapped Structural Decompressor & Closed-Loop Eradication (`offline_decompressor.py`, `rewriter.py`)
1. **Zero-API 6-Operator Structural Decompression (`offline_decompressor.py`):**
   Applies a calibrated `DecompressionProfile` (`Readability × Purpose × Strength × VoicePolicy`) strictly outside `⟦...⟧` sentinels across 6 grammar-safe operators (`OP-1` analytic noun-stack unpacking, `OP-2`/`OP-5` clause fronting/antithesis/tricolon & opener diversification, `OP-3` morphology-aware active ↔ passive voice rebalancing, `OP-4` sentence-length burstiness shaping, `OP-6` anti-spin / Kobak / UK→US / contraction / casing cleanup), hardened by all 5 fluency guards (`FLU-1`–`FLU-5`).
2. **Closed-Loop Multi-Draft Ranking & Zero-API Agent-Handoff (`rewriter.py`):**
   Retains up to `3` distinct passing drafts (`drafts[]`), supports targeted single-sentence alternatives (`rewrite_single_sentence`), and offers `prepare_handoff_packet` / `verify_handoff_output` for copy-paste chat LLM workflows when MCP is not attached.

### Pillar 6 — Companion Zero-Dependency Local Web Studio (`web_server.py` + `web/*`)
- Pure Python stdlib `ThreadingHTTPServer` + vanilla HTML/CSS/JS (`0` external CDNs, `0` inline handlers, **`0` `.innerHTML` calls**, `200 OK` inline SVG `/favicon.ico`).
- Exposes **`22` HTTP routes** (plus `/api/humanize/sentence` alias) across 7 workspaces in a viewport-fit `1280×720` `100vh` layout with Multi-Draft Switcher, `+ Pin Term` chips, Click-to-Rewrite popover, `% Human-Like` hero ring + `Most AI`/`Most Human` jump cards, Grammar Auto-Fix + Undo, native `.docx` upload/export, and Zero-API Handoff.

---

## 4. Module Inventory

| Module / Directory | Layer | Responsibility |
|---|---|---|
| `contracts/*.toml` & `src/prose_humanizer/data/contracts/*.toml` | Contracts (v3.0) | 5 authoritative declarative TOML contracts (`harness`, `presets`, `invariants`, `routing`, `team`) mirrored byte-for-byte in wheels |
| `src/prose_humanizer/contracts_loader.py` | Contracts (v3.0) | Pure-stdlib `tomllib` loader (`load_contract`, `load_all_contracts`), 288-combo `resolve_preset(...)`, & `validate_contracts(...)` with wheel parity checks |
| `src/prose_humanizer/harness.py` | Harness (v3.0) | `EventBus` + `HumanizerHarness` 8-state / 9-event machine (`start_session`, `next_span`, `submit_candidate`, `record_audit`, `get_status`, `apply_and_certify`, `run_controlled_loop`), atomic `state.json` + append-only `events.jsonl` |
| `hooks/{hooks.json,*.py}` | Hooks (v3.0) | Cross-platform manifest + 3 executable hooks (`pre_invocation_route.py`, `post_rewrite_gate.py`, `pre_write_lock_guard.py`) |
| `skills/`, `agents/`, `plugins/`, `rules/`, `scripts/install_addon.py` | Add-On Pack (v3.0) | 4 portable AgentSkills, 5 dual-format `.md`+`.toml` Editorial Team agents, 5 native runtime plugins, guardrail rule, and 1-command atomic installer |
| `src/prose_humanizer/__init__.py` | SDK | Public API exports (`__version__ = "3.0.0"`, `OFFLINE_PROXY_DISCLAIMER`, all v1/v2/v2.1/v3.0 SDK symbols) |
| `src/prose_humanizer/mcp_server.py` | Agent MCP | Pure-stdlib JSON-RPC 2.0 stdio MCP server exposing **`21` offline tools** (`6` `harness_*` + `15` `local_*`) |
| `src/prose_humanizer/cli.py` | CLI | Unified **`18`-subcommand CLI** (`prose-humanize` / `python -m prose_humanizer`, including `harness`) |
| `src/prose_humanizer/turnitin_ingest.py` | Mode A | 4-format Turnitin PDF/JSON/MD parser, 9 layout fixes, monotonic alignment |
| `src/prose_humanizer/locks_and_freeze.py` | Core | `.tex`/`.md`/`.docx`/`.txt` parser, `is_latex_text`, dual SHA-256 locks, cross-domain `⟦...⟧` freezer/restorer & custom `protected_terms` |
| `src/prose_humanizer/features.py` | Mode B | 13 anti-Goodhart features, stylometry, `WP:AISIGNS`/Kobak-2025 & Purple-Spin extractors |
| `src/prose_humanizer/detector.py` | Mode B | LOMO-calibrated `Tier1` + capped `<=25%` `Tier3` scorer, `human_probability_0_100`, `most_ai_sentences`/`most_human_sentences` jump telemetry |
| `src/prose_humanizer/neural_oracle.py` | Mode B (Opt.) | Lazy offline CPU neural adapter (`gpt2`, `distilgpt2`, `fakespot-roberta`) |
| `src/prose_humanizer/invariants.py` | Shield | 10-layer `D1`–`D10` deterministic cross-domain defect gate (`verify_span_invariants`, `check_invariants`) + multi-candidate ranker |
| `src/prose_humanizer/offline_decompressor.py` | Offline Engine | 6-operator zero-API structural decompressor (`OP-1`–`OP-6`), `FLU-1`–`FLU-5` fluency guards, 3-draft structural strategies |
| `src/prose_humanizer/planner_and_patcher.py` | Core | Mode A/B 1-span planner (`BB-1`..`BB-4`), atomic multi-format patcher, SHA-256 receipts |
| `src/prose_humanizer/docx_io.py` | I/O | Pure-stdlib OOXML `.docx` parser, formatting/table/OMML-preserving run patcher, and `create_minimal_docx` |
| `src/prose_humanizer/providers.py` | Backends | 6 pure-stdlib rewrite backends (`deterministic_offline`, `ollama`, `openai_compat`, `gemini`, `openai`, `anthropic`) |
| `src/prose_humanizer/rewriter.py` | Engine | Closed-loop `humanize_text` & `humanize_document`, multi-draft retention, `rewrite_single_sentence`, Zero-API Agent-Handoff, `compute_word_diff` |
| `src/prose_humanizer/grammar_and_similarity.py` | QA | Offline academic grammar/style linter, sentinel-safe `apply_grammar_fixes(...)`, & `k`-shingle similarity guard |
| `src/prose_humanizer/history.py` | Storage | Thread-safe WAL-mode SQLite history store with automatic secret stripping |
| `src/prose_humanizer/batch.py` | Scale | `ThreadPoolExecutor` batch engine with strict per-item exception isolation |
| `src/prose_humanizer/web_server.py` + `web/*` | Companion Studio | Zero-dep `ThreadingHTTPServer` `1280×720` `100vh` Local Web Studio (`0` `.innerHTML`, 7 workspaces, `22` HTTP routes, `/favicon.ico`) |

---

## 5. Security & Privacy Boundaries

- **Zero Mandatory Network Calls:** The entire contract engine, event harness, hooks, 21-tool MCP server, 6-operator offline decompressor, and Local Web Studio run locally on Python stdlib.
- **Fail-Closed Pre-Write Guards:** Both `HumanizerHarness.apply_and_certify` and `hooks/pre_write_lock_guard.py` halt writes before disk mutation if even 1 byte of a SHA-256 `LOCKED_WHITE` sentence drifted or any `⟦...⟧` sentinel leaked.
- **Strict Localhost Binding:** `prose-humanize serve` binds to `127.0.0.1` by default with `CSP`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy: no-referrer`, a 25 MB payload cap, double-unquote static path-traversal blocking, and zero `.innerHTML` sinks.
- **In-Memory Secret Isolation:** Provider API keys are redacted from HTTP errors, excluded from JSON responses, and never persisted to SQLite history or `.prose_harness/` session state files.
