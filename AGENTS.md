# AGENTS.md — Coding Agent & Contributor Guide

This file provides concise, high-signal onboarding instructions for autonomous
coding agents (**Antigravity, Claude Code, OpenAI Codex, Cursor, GitHub Copilot,
Gemini CLI, Windsurf**) and human contributors working inside the **Academic
Prose Humanizer** repository.

## Project Overview

`academic-prose-humanizer` (`prose_humanizer` v3.0.0) is a **cross-platform,
declarative TOML-contract-driven, event-driven LLM add-on harness** backed by an
offline-first, zero-dependency Python 3.10+ runtime:

- **Primary Hero Surface (Add-On Harness):** `5` declarative TOML contracts
  (`contracts/*.toml`), `9` ordered lifecycle events (`HumanizerHarness` +
  `EventBus`), `3` executable fail-closed hooks (`hooks/*.py` + `hooks/hooks.json`),
  `4` portable AgentSkills (`skills/`), `5` dual-format (`.md` + `.toml`)
  Editorial Team agents (`agents/`), `5` drop-in runtime plugins (`plugins/`),
  a `1`-command installer (`scripts/install_addon.py`), and a **`21`-tool local
  stdio MCP server** (`6` `harness_*` + `15` `local_*`).
- **Companion Deterministic Runtime:** **`18`-subcommand CLI**
  (`prose-humanize`, including `harness`), `6`-operator air-gapped structural
  decompressor (`offline_decompressor.py`), Mode A 4-format Turnitin PDF
  ingestion, dual SHA-256 clean-sentence locks, cross-domain `D1`–`D10`
  invariant shield, and optional **`22`-route Local Web Studio**
  (`prose-humanize serve`, `1280×720` `100vh`, `0` `.innerHTML`, `0` CDNs).

## Repository Map

```text
academic-prose-humanizer/
├── pyproject.toml                   # v3.0.0 package metadata, CLI entrypoint, bundled data/contracts/*.toml & web/*
├── Dockerfile / docker-compose.yml  # Containerized companion Web Studio (academic-prose-humanizer:3.0.0, port 8765)
├── .github/workflows/ci.yml         # Python 3.10-3.12 portable tests + validate-contracts + install_addon --dry-run
├── contracts/                       # 5 authoritative declarative TOML contracts (mirrored in src/.../data/contracts/)
│   ├── harness.toml                 # 8-state machine (INIT..APPLIED), 9 lifecycle events, retry bounds, fail-closed policies
│   ├── presets.toml                 # 4-axis Walter + Q1-academic matrix (6 readability x 6 purpose x 4 strength x 2 voice)
│   ├── invariants.toml              # D1-D10 rules, SHA-256 LOCKED_WHITE <0.15 locks, FLU-1..FLU-5, BB-1..BB-4
│   ├── routing.toml                 # 7 task/keyword auto-routes + 5 explicit fail-safe exclusions
│   └── team.toml                    # 5-role disjoint-scope Editorial Team & zero_self_approval = true
├── hooks/                           # Executable cross-platform hooks + portable hooks.json manifest
│   ├── hooks.json                   # UserPromptSubmit / PreToolUse / PostToolUse wiring (relative python -B commands)
│   ├── pre_invocation_route.py      # Evaluates contracts/routing.toml -> <HUMANIZER_ROUTE> (silent on exclusions)
│   ├── post_rewrite_gate.py         # Fail-closed D1-D10 + preset gate (exit 0 PASS / exit 2 REJECT + repair JSON)
│   └── pre_write_lock_guard.py      # Fail-closed SHA-256 LOCKED_WHITE & zero-sentinel guard (exit 0 SAFE / exit 2 BLOCKED)
├── skills/                          # 4 portable AgentSkills packages
│   ├── academic-prose-humanizer/    # Core humanizer skill + references/ + evals/
│   ├── turnitin-report-remediator/  # Mode A Turnitin Cyan/Purple & Similarity remediation skill
│   ├── ai-prose-auditor/            # Mode B offline AI-risk, Purple-Spin, grammar & similarity auditor skill
│   └── editorial-humanizer-swarm/   # Full-manuscript parallel multi-section Editorial Team swarm skill
├── agents/                          # 5 dual-format (.md + .toml) Editorial Team contracts
│   └── {diagnostician,structural-rewriter,semantic-critic,voice-editor,blind-auditor}.{md,toml}
├── plugins/                         # 5 native runtime packs: antigravity/, claude-code/, codex/, cursor/, copilot/
├── rules/HUMANIZER_GUARDRAILS.md    # Portable single-file workspace guardrail summary
├── scripts/install_addon.py         # Pure-stdlib 1-command atomic installer/verifier/uninstaller across all 5 runtimes
├── src/prose_humanizer/
│   ├── __init__.py                  # Public SDK exports (__version__ = "3.0.0") & OFFLINE_PROXY_DISCLAIMER
│   ├── contracts_loader.py          # Pure-stdlib tomllib contract loader, resolve_preset(), validate_contracts()
│   ├── harness.py                   # EventBus + HumanizerHarness (atomic state.json + append-only events.jsonl)
│   ├── cli.py                       # 18-subcommand CLI (`prose-humanize`, incl. `harness`)
│   ├── mcp_server.py                # 21-tool pure-stdlib JSON-RPC 2.0 stdio MCP server (6 harness_* + 15 local_*)
│   ├── turnitin_ingest.py           # Mode A: 4-format Turnitin PDF/JSON/MD parser + monotonic alignment
│   ├── locks_and_freeze.py          # SHA-256 clean locks + reversible `⟦...⟧` cross-domain sentinel freezer
│   ├── features.py / detector.py    # Mode B Tier1 13f Zero-ML + Purple-Spin + sentence rankings + optional Hybrid
│   ├── neural_oracle.py             # Optional <=25% capped offline neural adapter (graceful fallback)
│   ├── invariants.py                # 10-layer D1-D10 cross-domain anti-corruption gate + multi-candidate ranker
│   ├── offline_decompressor.py      # 6-operator zero-API structural decompressor (OP-1..OP-6, FLU-1..FLU-5)
│   ├── planner_and_patcher.py       # Mode A/B 1-span packets, BB-1..BB-4 bridges, atomic patcher
│   ├── docx_io.py                   # Pure-stdlib OOXML .docx reader & formatting-preserving patcher
│   ├── providers.py / rewriter.py   # 6 pure-stdlib backends, closed-loop rewriter, single-sentence & Agent-Handoff
│   ├── grammar_and_similarity.py    # Offline academic grammar/style linter + sentinel-safe auto-fix & k-shingle similarity
│   ├── history.py / batch.py        # Thread-safe WAL SQLite history store + ThreadPoolExecutor batch runner
│   ├── web_server.py + web/*        # Companion 22-route Local Web Studio (0 .innerHTML, 0 CDNs, 1280x720 100vh)
│   └── data/{calibrated_weights.json,contracts/*.toml} # Bundled weights & wheel-packaged TOML contracts
├── tests/                           # 115 stdlib unittest tests (incl. test_v3_harness_and_hooks.py & test_v3_addon_installer.py)
├── docs/                            # Architecture, MCP & Skills, API Reference, Benchmarks, Providers, Turnitin, Integrity
└── examples/                        # Public-safe, zero-API-key runnable examples
```

## Essential Commands

```bash
# 1. Install editable package (zero required dependencies)
pip install -e .

# 2. Validate all 5 declarative TOML contracts & bundled wheel parity
prose-humanize harness validate-contracts

# 3. Preview cross-platform add-on install across all 5 runtimes (zero disk mutation)
python -B scripts/install_addon.py --target all --dry-run

# 4. Run portable unit & integration test suite (106 portable / 115 total, zero private fixtures needed)
PROSE_HUMANIZER_PORTABLE_TESTS=1 python -B -m unittest discover -s tests -v

# 5. Run offline CLI & SDK smoke checks on examples/
prose-humanize providers
prose-humanize detect examples/sample_paper.tex --mode zero_ml
prose-humanize grammar examples/sample_manuscript.md
python examples/sdk_quickstart.py

# 6. Run local stdio MCP server (21 offline tools: 6 harness_* + 15 local_*)
prose-humanize mcp-serve

# 7. Launch optional companion Local Web Studio (localhost-only, 22 HTTP routes, zero CDNs)
prose-humanize serve --host 127.0.0.1 --port 8765
```

## Non-Negotiable Engineering Invariants

1. **Zero Mandatory Third-Party Dependencies:** Core code in `src/prose_humanizer/`,
   `hooks/`, and `scripts/install_addon.py` must rely solely on the Python 3.10+
   standard library. Optional libraries (`pymupdf`, `torch`, `transformers`,
   `numpy`) must be imported lazily with clear fallback behavior.
2. **Contract Parity & Fail-Closed Gates:** Any edit to `contracts/*.toml` must
   keep `src/prose_humanizer/data/contracts/*.toml` byte-identical (verified by
   `prose-humanize harness validate-contracts`). Never relax `fail_closed = true`
   or `zero_self_approval = true`.
3. **Sentinel & SHA-256 Lock Integrity:** Never alter text inside `⟦...⟧`
   sentinels or modify sentences marked `LOCKED_CLEAN` / `LOCKED_WHITE`. Any
   rewrite candidate failing critical `D1`–`D10` checks must be rejected rather
   than patched into a user's manuscript.
4. **Never Persist or Leak Secrets:** API keys (`GEMINI_API_KEY`, `OPENAI_API_KEY`,
   `ANTHROPIC_API_KEY`, `OPENAI_COMPAT_API_KEY`) must stay strictly in memory,
   never appear in logs/errors/HTTP responses, and never be written to SQLite
   history or `.prose_harness/` session state.
5. **No Word-Spinning or Obfuscation Tricks:** Never implement 1:1 synonym
   cycling, homoglyph/zero-width Unicode insertion, intentional typo injection,
   or fabricated citations.
6. **Honest Proxy Framing:** Preserve `OFFLINE_PROXY_DISCLAIMER` in detector,
   humanizer, and harness outputs — Mode B is a calibrated offline risk proxy,
   never an official Turnitin guarantee.
7. **Public-Safety Hygiene:** Never commit private manuscripts, personal PDFs,
   real keys, `__pycache__` / `.pyc` files, or local machine paths to the
   repository.

## Using This Repo as an Agent Tool (Event-Driven Harness & MCP Workflow)

When an AI coding agent uses `prose_humanizer` via the **21-tool stdio MCP server**
(or `prose-humanize harness` CLI) to revise a user's sentence, paragraph, or paper:

1. **Validate Contracts (Optional Preflight):** Call `harness_validate_contracts`
   to confirm all 5 declarative TOML contracts are valid.
2. **Start Session (`on_intake` + `on_lock_and_freeze`):** Call
   `harness_start_session` with the text or `source_path`, optional
   `turnitin_path` (Mode A), 4-axis controls (`readability`, `purpose`,
   `strength`, `voice_policy`), `freeze_terms`, `locked_sentences`, or
   `single_sentence_mode=true`.
3. **Dispatch & Rewrite (`on_before_rewrite`):** Loop `harness_next_span` to
   pull 1 frozen `⟦...⟧` span packet at a time with `BB-1` read-only locked
   neighbors, `BB-3` canonical seam nouns, and resolved `presets.toml` numerical
   bands (`OP-1`–`OP-8`). Rewrite strictly outside `⟦...⟧` sentinels.
4. **Fail-Closed Gate (`on_candidate_generated` -> `on_candidate_verified` / `on_retry_requested`):**
   Submit 1–3 candidates via `harness_submit_candidate`. On `RETRY_REQUIRED`,
   follow the returned surgical repair directives; never bypass `D1`–`D10` or
   `spin_alert`.
5. **Independent Audit (`on_semantic_audit_recorded`):** Record an independent
   non-author verdict via `harness_record_audit` (`role` in `semantic-critic`,
   `voice-editor`, `blind-auditor` — `zero_self_approval = true`).
6. **Pre-Write Guard & Certify (`on_pre_write_lock_guard` + `on_apply_and_certify`):**
   Call `harness_apply_and_certify` to verify `100%` SHA-256 `LOCKED_WHITE`
   parity and `0` leaked sentinels before writing atomically and emitting the
   SHA-256 audit receipt and `events.jsonl` trail.

For per-runtime installation and worked transcripts across Antigravity, Claude
Code, Codex, Cursor, and Copilot, see [docs/MCP_AND_SKILLS.md](docs/MCP_AND_SKILLS.md).
