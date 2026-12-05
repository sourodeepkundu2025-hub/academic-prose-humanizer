# Changelog

All notable changes to **Academic Prose Humanizer** (`prose_humanizer`) are
documented in this file. This project follows
[Semantic Versioning](https://semver.org/).

## [3.0.0] - 2026-12-05

Major architectural release elevating **Academic Prose Humanizer** into a
**Cross-Platform, Declarative TOML-Contract-Driven, Event-Driven LLM Add-On
Harness** for **Antigravity, Claude Code, OpenAI Codex, Cursor, and GitHub
Copilot** — pairing `5` declarative TOML contracts, a `9`-event fail-closed
state machine, `3` executable lifecycle hooks, `4` portable AgentSkills, `5`
dual-format (`.md` + `.toml`) Editorial Team agents, `5` native runtime plugin
packs, a `1`-command cross-platform installer, an **`18`-subcommand CLI**, and
a **`21`-tool local stdio MCP server**, while preserving 100% of the verified
v2.1 6-operator air-gapped offline decompressor, cross-domain shield, and
companion `22`-route Local Web Studio.

### Added
- **5 Declarative TOML Contracts (`contracts/*.toml` + Wheel-Bundled `src/prose_humanizer/data/contracts/*.toml`)**:
  - `contracts/harness.toml` — Authoritative 8-state machine (`INIT` → `INTAKE`
    → `LOCKED_AND_FROZEN` → `REWRITE_DISPATCHED` → `CANDIDATE_GATE` →
    `SEMANTIC_AND_VOICE_AUDIT` → `CERTIFIED` → `APPLIED`), 9 ordered lifecycle
    events, bounded retry budgets (`max_passes = 3`, `candidates_per_pass = 2`),
    and mandatory `fail_closed = true`, `zero_self_approval = true`, and
    `offline_proxy_disclaimer_required = true` policies.
  - `contracts/presets.toml` — Complete 4-axis Walter-parity + Q1-academic
    control matrix (`6` readability × `6` purpose × `4` strength × `2` voice
    policies = **`288`** resolved numerical target-band combinations specifying
    `func_share`, `MTLD`, `CV`, `IQR`, `mean_sl`, `max_sentence_words`,
    `passive_pct`, `trigram_jaccard`, `word_delta`, `target_mode_b_score`, and
    `allowed_operators`).
  - `contracts/invariants.toml` — Machine-readable `D1`–`D10` zero-corruption
    defect rules, SHA-256 `LOCKED_WHITE` (`< 0.15`) lock rules, cross-domain
    bio/gene/dataset/LaTeX/statistical shield flags, `FLU-1`–`FLU-5` fluency
    guards, and `BB-1`–`BB-4` boundary-bridge rules.
  - `contracts/routing.toml` — Portable cross-platform task & keyword
    auto-router with `7` specialized positive routes (`turnitin-mode-a-remediation`,
    `purple-spin-despin`, `full-paper-editorial-swarm`, `local-web-studio`,
    `zero-report-ai-audit`, `grammar-and-originality-check`,
    `single-sentence-humanize`) and `5` fail-safe exclusions evaluated first
    (paper drafting from scratch, Gate 5 LaTeX build, CV/resume/cover letter,
    UI anti-slop frontend, marketing copywriting).
  - `contracts/team.toml` — 5-role AI Editorial Team topology (`diagnostician`,
    `structural-rewriter`, `semantic-critic`, `voice-editor`, `blind-auditor`),
    mutually disjoint write scopes, directed handoffs, `author_cannot_self_approve = true`,
    and fast-path (`<= 3` spans) vs. parallel swarm (`>= 4` spans) thresholds.
- **Pure-Stdlib Contract Loader & Validator (`prose_humanizer.contracts_loader`)**:
  - Added `load_contract`, `load_all_contracts`, `resolve_preset`, and
    `validate_contracts` (validating syntax, schema completeness, all `288`
    preset numerical bands, regex patterns, disjoint team write scopes, and
    byte-for-byte parity between repo `contracts/` and wheel-bundled
    `src/prose_humanizer/data/contracts/`).
- **Event-Driven Controlled LLM Harness (`prose_humanizer.harness`)**:
  - Added `EventBus` and `HumanizerHarness` persisting atomic `state.json` and
    an append-only `events.jsonl` audit trail under `.prose_harness/<session_id>/`
    across all 9 typed lifecycle events (`on_intake`, `on_lock_and_freeze`,
    `on_before_rewrite`, `on_candidate_generated`, `on_retry_requested`,
    `on_candidate_verified`, `on_semantic_audit_recorded`,
    `on_pre_write_lock_guard`, `on_apply_and_certify`).
  - Interactive LLM-in-the-loop API (`start_session`, `next_span`,
    `submit_candidate`, `record_audit`, `get_status`, `apply_and_certify`) plus
    single-call `run_controlled_loop(...)` supporting custom LLM callbacks or
    any built-in provider, single-sentence mode, and multi-format `.tex`/`.md`/`.docx`/`.txt`
    files.
  - Enforces fail-closed `D1`–`D10` + Purple-Spin + preset gating with surgical
    retry feedback, strict `zero_self_approval` role/actor separation, and
    pre-write `100%` SHA-256 `LOCKED_WHITE` + zero-sentinel verification.
- **Executable Cross-Platform Lifecycle Hooks (`hooks/`)**:
  - `hooks/hooks.json` — Portable `UserPromptSubmit`, `PreToolUse`, and
    `PostToolUse` hook manifest with zero hardcoded machine paths.
  - `hooks/pre_invocation_route.py` — Prompt auto-router backed by
    `contracts/routing.toml` emitting `<HUMANIZER_ROUTE>` on match and staying
    silent on exclusions/unrelated prompts (always exits `0`).
  - `hooks/post_rewrite_gate.py` — Fail-closed `D1`–`D10` + preset gate
    accepting `--original`, `--candidate`, `--preset`, `--locked-json`,
    `--freeze-terms`, or stdin JSON (exits `0` on `PASS`, `2` on `REJECT` with
    structured JSON repair directives).
  - `hooks/pre_write_lock_guard.py` — Fail-closed pre-write SHA-256
    `LOCKED_WHITE` & zero-sentinel guard accepting `--proposed`,
    `--proposed-text`, `--locks`, or `PreToolUse` stdin payloads (exits `0` on
    `SAFE`, `2` on `BLOCKED`).
- **Cross-Platform Add-On Pack (`rules/`, `skills/`, `agents/`, `plugins/`, `scripts/install_addon.py`)**:
  - `rules/HUMANIZER_GUARDRAILS.md` — Portable single-file workspace guardrail
    contract.
  - `4` AgentSkills-spec portable skills under `skills/`:
    `academic-prose-humanizer` (with `references/` and `evals/`),
    `turnitin-report-remediator`, `ai-prose-auditor`, and
    `editorial-humanizer-swarm`.
  - `5` dual-format (`.md` + `.toml`) Editorial Team agent definitions under
    `agents/` (`diagnostician`, `structural-rewriter`, `semantic-critic`,
    `voice-editor`, `blind-auditor`).
  - `5` idiomatic drop-in runtime plugins under `plugins/`:
    - `plugins/antigravity/` (`plugin.json`, `mcp_config.json`, `hooks.json`, `README.md`)
    - `plugins/claude-code/` (`.claude-plugin/plugin.json`, `.mcp.json`,
      `hooks/hooks.json`, `CLAUDE.md`, and 4 slash commands: `/humanize`,
      `/detect-ai`, `/turnitin-fix`, `/humanize-swarm`)
    - `plugins/codex/` (`config.toml`, `AGENTS.md`, `README.md`)
    - `plugins/cursor/` (`.cursor/rules/academic-prose-humanizer.mdc`, `.cursor/mcp.json`, `README.md`)
    - `plugins/copilot/` (`copilot-instructions.md`, `README.md`)
  - `scripts/install_addon.py` — Pure Python 3.10+ stdlib 1-command installer
    (`--target antigravity|claude|codex|cursor|copilot|all`, `--scope user|project`,
    `--home-dir`, `--project-dir`, `--python-exe`, `--dry-run`, `--verify`,
    `--uninstall`) with atomic writes, automatic `.bak` backups, and
    non-destructive JSON/TOML/Markdown merging.
- **Expanded CLI (`18` Subcommands), Stdio MCP (`21` Tools) & Python SDK**:
  - Added `prose-humanize harness` with 7 actions (`start`, `next`, `submit`,
    `audit`, `status`, `apply`, `validate-contracts`) alongside all 17 v2.1
    subcommands (`18` total).
  - Expanded `mcp-serve` from `15` to **`21` offline stdio MCP tools** by adding
    `harness_start_session`, `harness_next_span`, `harness_submit_candidate`,
    `harness_record_audit`, `harness_apply_and_certify`, and
    `harness_validate_contracts` (100% additive and backward-compatible).
  - Exported `load_contract`, `load_all_contracts`, `resolve_preset`,
    `validate_contracts`, `EventBus`, and `HumanizerHarness` from
    `prose_humanizer` (`__version__ = "3.0.0"`).
- **New Cross-Platform Documentation & Tests**:
  - Added [docs/MCP_AND_SKILLS.md](docs/MCP_AND_SKILLS.md) covering 1-command
    installation, slash commands, hooks, 21-tool MCP setup, and worked
    controlled transcripts for Antigravity, Claude Code, Codex, Cursor, and
    GitHub Copilot.
  - Added `tests/test_v3_harness_and_hooks.py` (`14` tests) and
    `tests/test_v3_addon_installer.py` (`12` tests), expanding the suite to
    **`115` discovered tests** (`106` portable passing, `9` optional-env
    skipped, `0` failures).

### Changed
- Bumped package version to `3.0.0` in `pyproject.toml`, `prose_humanizer/__init__.py`,
  and `docker-compose.yml` (`academic-prose-humanizer:3.0.0`).
- Bundled `data/contracts/*.toml` inside `[tool.setuptools.package-data]` so
  built wheels include all 5 declarative TOML contracts alongside
  `data/calibrated_weights.json` and `web/*`.
- Reframed `README.md`, `AGENTS.md`, `docs/ARCHITECTURE.md`, and
  `docs/API_REFERENCE.md` around the Cross-Platform Event-Driven LLM Add-On
  Harness as the primary hero workflow while positioning the standalone CLI,
  6-operator air-gapped decompressor, and Local Web Studio as the deterministic
  companion runtime.
- Extended `.github/workflows/ci.yml` offline smoke checks with
  `prose-humanize harness validate-contracts` and
  `python -B scripts/install_addon.py --target all --dry-run`.

## [2.1.0] - 2026-12-05

Three-iteration empirical autoresearch release introducing a pure-stdlib
6-operator offline structural decompressor, fluency hardening (`FLU-1`–`FLU-5`),
a cross-domain bioinformatics/LaTeX/statistical anti-corruption shield, guarded
hybrid neural candidate ranking, and a `1280×720` `100vh` Local Web Studio
upgrade with zero `.innerHTML`, `22` HTTP routes, `17` CLI subcommands, and
`15` stdio MCP tools.

### Added
- **6-Operator Air-Gapped Structural Decompressor (`prose_humanizer.offline_decompressor`)**:
  - Pure Python stdlib, zero-API structural prose humanizer operating strictly
    outside `⟦...⟧` protected sentinels (`DecompressionProfile`,
    `build_decompression_profile`, `decompress_frozen_span`):
    - **`OP-1`**: Analytic noun-stack, possessive, and participial-compound
      unpacking (raises analytic function-word share, lowers `uniq_cont` &
      `MTLD`, reduces `3g-Jaccard`) while preserving registered technical
      hyphenated compounds verbatim.
    - **`OP-2` / `OP-5`**: Semantic-safe clause fronting/de-fronting,
      antithesis decomposition (`whereas` / `rather than` / `instead of`),
      tricolon restructuring, and domain-anchor sentence-opener diversification.
    - **`OP-3`**: Controlled academic active ↔ passive voice rebalancing with
      regular/irregular morphology, subject-verb agreement, and coordinated
      multi-item object guards.
    - **`OP-4`**: Sentence-length burstiness shaping (safe finite-clause
      splitting, selective short-sentence merging, and end-weight decompression
      for `CV` / `IQR` calibration).
    - **`OP-6`**: Anti-spin, Kobak-2025 / `WP:AISIGNS` cleanup, QuillBot cleft
      stripping, UK→US normalization, academic contraction expansion, casing
      repair, and dot-identifier-safe whitespace hygiene (`EA.hy926`).
  - Full `Readability × Purpose × Strength × VoicePolicy` matrix generating up
    to `3` distinct multi-draft structural strategies for closed-loop ranking.
  - Lifted air-gapped `deterministic_offline` performance on the frozen
    12-passage multi-domain benchmark from `v2.0` (`Mode B 53.47`, `1/12` Clean
    Eradication, `79.41` Composite) to **`Mode B 21.91`**, **`12/12` (`100%`)
    Clean Eradication**, **`12/12` `D1`–`D10` + SHA-256 locks**, and **`90.12`
    Composite** (`90.67` on 10 commercial-paired passages vs. `44.45` for
    Commercial Humanizer Pro).
- **Iteration 2b Fluency Hardening (`FLU-1`–`FLU-5`)**:
  - **`FLU-1`**: Strict non-hyphen boundaries in `OP-1` eliminating all
    mid-compound hyphen slicing.
  - **`FLU-2`**: Contrast/negation/numeric-tail/anaphora guards in `OP-2`
    eliminating semantic-inverting prepositional-phrase fronting and
    hyphenated `-ing` modifier rewrites.
  - **`FLU-3`**: Coordinated-list guard in `OP-3` preventing broken passives
    across multi-item comma/`and` object lists.
  - **`FLU-4`**: Proper-noun organization casing protection (e.g.,
    `American Type Culture Collection (ATCC)`) and single-`\n` structural
    heading/label preservation in `rewriter.py` (`Index Terms—`, `Results:`,
    `Conclusions:`, numbered section headers kept verbatim on their own lines).
  - **`FLU-5`**: Idiomatic `-driven`/`-based`/`-aware` unpacking order,
    bound-modifier noun-phrase integrity, 6-word anti-preposition-echo rotation,
    and compact Methods decompression (`12/12` offline Clean Eradication).
- **Cross-Domain Bio / Gene / LaTeX / Statistical Shield (`locks_and_freeze.py`, `invariants.py`)**:
  - Added reversible sentinel freezing & `D3` verification for dotted biological
    cell lines (`EA.hy926`, `NIH.3T3`), signed immune/ion markers (`CD8+`,
    `HER2+`), compound bio/clinical standards (`THP-1`, `RT-qPCR`, `M1-like`,
    `macro-F1`), alphanumeric gene symbols & GEO accessions (`F5`, `PHF5A`,
    `S100A12`, `GSE20680`), CamelCase/mixed-case public datasets & models
    (`CGMacros`, `OhioT1DM`, `DINOv2`, `BioBERT`, `mRNA`), hyphenated ranks
    (`top-2`), leading-dot decimals (`.971`), `±` intervals, LaTeX `--` ranges,
    and escaped `\%`.
  - Added user-defined custom freeze terms (`protected_terms` / `--freeze-terms`
    / `--protect-term`) honored across freezing, planning, humanization, and
    `D3` invariant verification.
  - Hardened `D1`–`D10` with named statistical-test locks (`paired t-test`,
    `Wilcoxon`, `ANOVA`, etc.), verbal-threshold preservation (`no more than
    half`), LLM chat-preamble hard rejection (`Beginning:`, `Here is...`),
    academic contraction detection (`didn't`, `wasn't`), and multi-occurrence
    entity enforcement.
- **Detector Accuracy & Sentence-Level Jump Telemetry (`detector.py`)**:
  - Unified `is_latex_text(...)` detection (`locks_and_freeze.py`) fixing
    false-negative `is_tex` classification on inline math, escaped `\%`, and
    math-command LaTeX excerpts.
  - Added per-sentence risk scores (`sentence_scores`) with character offsets,
    `human_probability_0_100`, plain-English `confidence_summary`, and ranked
    `most_ai_sentences` / `most_human_sentences` arrays.
  - Verified guarded `mode="hybrid"` (`<=25%` offline neural tie-breaking under
    hard `D1`–`D10` + `Mode B <= 35` gates): reduced independent RoBERTa AI
    probability on the 10-passage paired benchmark to **`8.27%`** (`-18.76 pp`
    vs. Commercial Humanizer Pro's `27.03%`) and raised Composite to **`95.40`**
    (`+50.95` pts over commercial) with **`10/10` (`12/12` full suite) Clean
    Eradication** and **`9/10` (`10/12` full suite) Dual Clean Eradication**.
- **New Core Workflows (`rewriter.py`, `grammar_and_similarity.py`, `docx_io.py`)**:
  - **Multi-Draft Retention (`drafts[]`)**: `humanize_text` returns up to `3`
    ranked passing drafts (`return_drafts=3`) with Mode B scores and `D1`–`D10`
    badges.
  - **Targeted Single-Sentence Rewriter (`rewrite_single_sentence`)**: Produces
    `1–3` `D1`–`D10`-verified alternatives for one sentence while preserving
    `100%` of surrounding prose verbatim and honoring SHA-256 locks.
  - **Sentinel-Safe Grammar Auto-Fixer (`apply_grammar_fixes`)**: Deterministically
    repairs casing, stutters, contractions, mixed spelling, filler, and Kobak
    clichés outside frozen sentinels without altering LaTeX, citations, or
    protected symbols.
  - **Zero-API Agent-Handoff (`prepare_handoff_packet`, `verify_handoff_output`)**:
    Freezes protected tokens & locks clean sentences into a ready-to-paste
    prompt for any external chat LLM (Antigravity, Claude, ChatGPT, Gemini),
    then restores sentinels and enforces `D1`–`D10`, SHA-256 locks, Mode B
    deltas, and word-level diffs on the pasted reply.
- **Scholarly Local Web Studio v2.1 (`web_server.py`, `web/*` — `22` HTTP Routes)**:
  - Viewport-fit **`1280×720` `100vh`** above-the-fold layout with draggable
    column split resizer (`25%–75%`), collapsible telemetry bar, and
    non-clipping sidebar footer.
  - **Zero `.innerHTML`** (100% safe DOM node construction), zero inline event
    handlers, zero external CDNs, and **`200 OK` inline SVG `/favicon.ico`**
    (eliminating console `404` errors).
  - **Multi-Draft Switcher** (`Draft 1 / 2 / 3` pills) + session checkpoints.
  - Interactive **`+ Pin Term`** cobalt freeze chips forwarded as `protected_terms`.
  - Per-sentence hover sync & **Click-to-Rewrite** inline popover calling
    `POST /api/rewrite-sentence` (`1–3` alternatives, `Lock SHA-256`, `Restore Orig`).
  - Upgraded AI Detector with **`% Human-Like`** hero ring, **Your Most AI /
    Most Human Sentences** ranked jump cards (`Show in Text` smooth-scroll
    highlight), `Humanize Flagged Spans` CTA, and live Neural Oracle status pill
    (`GET /api/neural/status`).
  - **Grammar Auto-Fix + Undo** (`Apply Fix` per card, `Apply All Safe Fixes`,
    `Undo` stack via `POST /api/grammar/fix`).
  - Native browser **`.docx` Upload & Export** (`POST /api/docx/extract` &
    `POST /api/docx/export` preserving Word styles, tables, and OMML via
    pure-stdlib `docx_io.py`).
  - Collapsible **Zero-API Chat LLM Handoff** drawer (`POST /api/handoff/prepare`
    & `POST /api/handoff/verify`).
- **Expanded CLI (`17` Subcommands), Stdio MCP (`15` Tools) & Python SDK**:
  - Added CLI subcommands `rewrite-sentence`, `handoff-prepare`, and
    `handoff-verify`, plus `--freeze-terms` / `--protect-term` and
    `grammar --fix` / `--issue-ids`.
  - Expanded `mcp-serve` from `11` to **`15` offline stdio MCP tools** (added
    `local_rewrite_sentence`, `local_grammar_fix`, `local_handoff_prepare`,
    `local_handoff_verify`; 100% backward-compatible).
  - Exported all new v2.1 functions and classes directly from `prose_humanizer`
    (`__version__ = "2.1.0"`).

### Changed
- Bumped package version to `2.1.0` in `pyproject.toml` and `prose_humanizer/__init__.py`.
- Fixed live Web Studio span telemetry display (`before_score_0_100` /
  `after_score_0_100` and `protected_token_count`), history-restore export
  unlocking, abbreviation-aware sentence counting, and busy-button label
  preservation.
- Expanded portable unit & integration test suite to `89` discovered tests
  (`80` portable passing + `9` optional-environment skipped, `0` failures).

## [2.0.0] - 2026-12-05

Major public open-source release upgrading the v1.0 offline engine into a
complete, standalone academic prose humanization suite with a zero-dependency
Local Web Studio, pluggable BYO-LLM + air-gapped rewriting, closed-loop
verification, grammar/originality auditing, batch processing, and persistent
SQLite history.

### Added
- **Pluggable Rewrite Providers (`prose_humanizer.providers`)**: Pure-stdlib
  HTTP adapters (zero extra pip dependencies) for 6 backends:
  - `deterministic_offline` (air-gapped structural-lite anti-spin, Kobak/WP:AISIGNS
    cleanup, UK/US normalization, casing repair, compound unpacking, run-on splitting)
  - `ollama` (local Ollama `/api/chat`)
  - `openai_compat` (LM Studio, vLLM, llama.cpp server, OpenRouter, Together, Groq)
  - `gemini` (Google Gemini REST `generateContent`)
  - `openai` (OpenAI `/v1/chat/completions`)
  - `anthropic` (Anthropic `/v1/messages`)
- **Closed-Loop Flagged-Phrase Eradication Engine (`prose_humanizer.rewriter`)**:
  - `humanize_text(...)` and `humanize_document(...)` implementing the bounded
    `Plan -> Sentinel Freeze -> Multi-Candidate Generate -> D1-D10 Gate -> Mode B & Purple-Spin Verify -> Diagnostic Retry` loop.
  - 3-axis readability/purpose/strength controls (`readability`, `purpose`, `strength`)
    plus `voice_policy` (`third_person_strict` | `first_person_allowed`).
  - Word-level inline diff tokens (`compute_word_diff`) and atomic `.tex`/`.md`/`.docx`/`.txt`
    patching with SHA-256 verification receipts.
- **Zero-Dependency Local Web Studio (`prose_humanizer.web_server` & `web/`)**:
  - Single-command `prose-humanize serve` (`http://127.0.0.1:8765`, zero Flask/FastAPI/Node/CDN dependencies).
  - 7 studio views: Humanizer Studio (dual-pane synced editor + cobalt-blue inline diff toggle),
    AI Detector, Turnitin Report Studio, Grammar & Style Checker, Originality/Similarity Guard,
    Batch Queue, and Documents/History + Provider Settings.
  - Strict localhost security headers, 25 MB upload cap, static traversal guards,
    and never-persisted API key redaction.
- **Offline Grammar, Style & Similarity Guard (`prose_humanizer.grammar_and_similarity`)**:
  - `check_grammar_and_style(...)` covering casing defects, repeated words, run-ons,
    comma splices, mixed UK/US spelling, unbalanced LaTeX delimiters, promotional hype,
    Kobak/WP:AISIGNS clichés, and voice-policy compliance.
  - `check_similarity(...)` computing word k-shingle containment and exact contiguous
    overlap spans against user references or Turnitin Similarity maps.
- **SQLite History Store (`prose_humanizer.history`) & Parallel Batch Engine (`prose_humanizer.batch`)**:
  - Thread-safe WAL-mode SQLite persistence (`~/.prose_humanizer/history.db`,
    overridable via `PROSE_HUMANIZER_DB_PATH`) with search, pinning, and secret stripping.
  - `ThreadPoolExecutor` batch runner (`humanize`, `detect`, `grammar`, `similarity`)
    with strict per-item exception isolation.
- **Expanded CLI (`14` subcommands) & Local Stdio MCP Server (`11` tools)**:
  - New CLI subcommands: `humanize`, `grammar`, `similarity`, `batch`, `history`,
    `providers`, `serve` (preserving all 7 v1.0 subcommands).
  - Expanded `mcp-serve` to 11 offline JSON-RPC 2.0 tools (adding `local_humanize`,
    `local_grammar_check`, `local_similarity_check`, `local_batch_humanize`,
    `local_history_list` while keeping all 6 v1.0 tools backward-compatible).
- **Public Repository Infrastructure & Documentation**:
  - `Dockerfile`, `docker-compose.yml`, GitHub Actions CI matrix (Python 3.10–3.12),
    `.env.example`, `AGENTS.md`, `SECURITY.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`,
    6 deep-dive guides in `docs/`, and 5 zero-key runnable files in `examples/`.

### Changed
- Upgraded package version to `2.0.0` and bundled `web/*` static assets alongside
  `data/*.json` via `pyproject.toml` `package-data`.
- Added portable test gating (`PROSE_HUMANIZER_PORTABLE_TESTS=1`) so external
  contributors and CI runners execute the full test suite cleanly without private
  local PDF fixtures.

## [1.0.0] - 2026-12-05

Initial certified standalone offline engine release (Gate 4/5 Certified Pass).

### Added
- **Mode A Turnitin Ingestion (`turnitin_ingest.py`)**: 4-format Turnitin PDF
  auto-detection (`AI_V2_DUAL`, `AI_V3_UNIFIED`, `SIM_MODERN`, `SIM_CLASSIC`) plus
  JSON and Markdown flag maps, 2-column gutter reading order, font-agnostic body-size
  detection, landscape float handling, and monotonic trigram+compactness alignment.
- **Mode B Calibrated Offline Detector (`features.py`, `detector.py`, `neural_oracle.py`)**:
  - `Tier1_ZeroML_AntiGoodhart_13f` (`<10 ms`, pure stdlib, Leave-One-Manuscript-Out
    calibrated weights) and dedicated Turnitin-Purple Paraphrase-Spin Alert Detector.
  - Optional capped (`<=25%` blend) offline hybrid neural adapter (`Tier3_Hybrid_AntiGoodhart_18f`)
    with graceful fallback to `zero_ml`.
- **Cryptographic Locks & Reversible Sentinel Freezing (`locks_and_freeze.py`)**:
  - Dual raw+canonical SHA-256 locks for untouched `WHITE` sentences (`<15%` flagged).
  - Lossless sentinel freezing (`⟦CITE_###⟧`, `⟦REF_###⟧`, `⟦MATH_###⟧`, `⟦CODE_###⟧`,
    `⟦URL_###⟧`, `⟦TERM_###⟧`, `⟦NUM_###⟧`).
- **10-Layer Anti-Walter Invariant Gate (`invariants.py`)**: Deterministic `D1`–`D10`
  corruption gate and multi-candidate ranker.
- **Span Planner, Atomic Patcher & Stdio MCP Server (`planner_and_patcher.py`, `docx_io.py`, `cli.py`, `mcp_server.py`)**:
  - 1-span-per-packet planning with 4 Boundary-Bridge rules (`BB-1`..`BB-4`).
  - Atomic `.tex`, `.md`, `.txt`, and pure-stdlib OOXML `.docx` patching with SHA-256
    audit receipts, 7 CLI subcommands, and 6 local stdio MCP tools.
