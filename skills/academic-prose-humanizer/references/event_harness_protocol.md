# v3.0 Event-Driven Harness Protocol, Contracts, Hooks & MCP Surface

## 1. Declarative Contracts (`contracts/*.toml`)

All runtime behavior, routing, thresholds, and editorial role boundaries are anchored in five repository contracts:
- `contracts/harness.toml`: Session state machine transitions, retry ceilings, fail-closed policy, audit receipt schema, and atomic patch settings.
- `contracts/presets.toml`: 3-axis Walter controls (`readability`, `purpose`, `strength`), `voice_policy`, and calibrated stylometric target bands.
- `contracts/invariants.toml`: `D1`–`D10` hard-rejection rule registry, sentinel bijection policy, and SHA-256 clean-lock rules.
- `contracts/routing.toml`: Intent-to-skill / intent-to-role routing rules across single-span, Mode A Turnitin, Mode B audit, and multi-section swarm workflows.
- `contracts/team.toml`: Disjoint 5-role AI Editorial Team topology (`diagnostician`, `structural-rewriter`, `semantic-critic`, `voice-editor`, `blind-auditor`), read/write scopes, and separation-of-duties enforcement.

Validate contracts at any time via `harness_validate_contracts` or `prose-humanize harness validate-contracts`.

## 2. Lifecycle Guard Hooks (`hooks/`)

Three fail-closed lifecycle hooks enforce safety automatically across Antigravity and Claude Code:
- `hooks/pre_invocation_route.py` (`PreInvocation` / `UserPromptSubmit`): Inspects user intent against `contracts/routing.toml` to route Turnitin remediation, report-free audit, single-span rewrite, or multi-section swarm work cleanly.
- `hooks/pre_write_lock_guard.py` (`PreToolUse` on file write/edit/patch tools): Blocks unauthorized direct edits to manuscripts that have an active harness lock manifest or violate SHA-256 `LOCKED_CLEAN` invariants.
- `hooks/post_rewrite_gate.py` (`PostToolUse` on rewrite/patch tools): Verifies `D1`–`D10` pass status, `0` leaked `⟦...⟧` sentinels, and `spin_alert == false` after candidate submission or patching.

## 3. Event-Driven Harness State Machine

```text
START (harness_start_session)
  │  Mode A (turnitin_report) or Mode B (offline proxy)
  │  Partition LOCKED_CLEAN (dual SHA-256) vs PENDING spans + freeze ⟦...⟧ sentinels
  ▼
NEXT_SPAN (harness_next_span)
  │  Yields 1 contiguous span packet (BB-1 read-only neighbors, BB-3 seam nouns, OP-1..OP-8)
  ▼
SUBMIT_CANDIDATE (harness_submit_candidate)
  ├── D1-D10 FAIL or spin_alert or BB-4 seam spike ──> diagnostic feedback ──> retry (bounded)
  │                                                      └── budget exhausted -> needs_review (original kept)
  └── D1-D10 PASS & risk within target ──> ACCEPTED_PENDING_AUDIT
  ▼
RECORD_AUDIT (harness_record_audit)
  │  Independent semantic-critic / blind-auditor approval (or rejection back to rewrite)
  ▼
APPLY_AND_CERTIFY (harness_apply_and_certify)
  │  Atomic write (.tex/.md/.docx/.txt) + 100% SHA-256 lock verification + 0 leaked sentinels + receipt
  ▼
CERTIFIED_COMPLETE
```

## 4. CLI Subcommands (`prose-humanize`)

### v3.0 Event-Driven Harness Subcommands
- `prose-humanize harness start` — Initialize a stateful revision session (Mode A or Mode B) with SHA-256 locks and frozen span packets
- `prose-humanize harness next` — Emit the next pending 1-span packet with `BB-1`/`BB-3` context and prescriptions
- `prose-humanize harness submit` — Submit a rewritten frozen candidate for `D1`–`D10`, Mode B, Purple-Spin, and `BB-4` verification
- `prose-humanize harness audit` — Record an independent editorial / blind-auditor pass or defect finding
- `prose-humanize harness status` — Inspect session progress, accepted/pending/`needs_review` counts, and lock status
- `prose-humanize harness apply` — Atomically patch all certified spans and emit the SHA-256 verification receipt
- `prose-humanize harness validate-contracts` — Parse and verify all `contracts/*.toml` schemas

### All 17 Core v2.1 Subcommands (Fully Preserved)
`ingest-turnitin`, `detect`, `plan`, `verify`, `verify-span`, `apply`, `mcp-serve`, `humanize`, `grammar`, `similarity`, `batch`, `history`, `providers`, `serve`, `rewrite-sentence`, `handoff-prepare`, `handoff-verify`.

## 5. Complete Local Stdio MCP Tool Surface (`21` Tools)

Launch server: `python -B -m prose_humanizer mcp-serve` (JSON-RPC 2.0, `protocolVersion: "2025-03-26"`, zero mandatory third-party deps).

### Harness Event-Driven Core (`6` Tools)
1. `harness_start_session` — Start Mode A/B harness session with 3-axis controls, `voice_policy`, `freeze_terms`, `locked_sentences`, and `turnitin_report`
2. `harness_next_span` — Fetch next pending frozen span packet with `BB-1` read-only bridges, `BB-3` canonical seam nouns, and `OP-1`–`OP-8` prescriptions
3. `harness_submit_candidate` — Restore sentinels and gate a candidate through `D1`–`D10`, Mode B, `spin_alert`, and `BB-4` seam checks
4. `harness_record_audit` — Record independent reviewer / blind-auditor sign-off or revision request
5. `harness_apply_and_certify` — Atomically apply certified spans with `100%` SHA-256 clean-lock verification and receipt generation
6. `harness_validate_contracts` — Validate `contracts/{harness,presets,invariants,routing,team}.toml`

### Direct Turnitin / Detector / Rewriter / Quality Tools (`15` Tools)
7. `local_detect` — Mode B offline risk + Purple-Spin + `most_ai_sentences`/`most_human_sentences` rankings (`zero_ml` or capped `hybrid`)
8. `local_humanize` — End-to-end closed-loop humanizer (6-op offline decompressor or BYO-LLM) with multi-draft retention
9. `local_ingest_turnitin` — Mode A 4-format Turnitin PDF/JSON/MD ingestion and monotonic source alignment
10. `local_prepare_plan` — Build Mode A/B 1-span-per-packet rewrite plan with SHA-256 locks and sentinels
11. `local_verify_rewrite` — Run `D1`–`D10` deterministic defect gate + multi-candidate ranker
12. `local_apply_patch` — Atomic `.tex`/`.md`/`.docx`/`.txt` patcher with SHA-256 lock verification and audit receipt
13. `local_batch_audit` — Batch-audit up to 50 passages/files offline
14. `local_grammar_check` — Offline academic grammar, Title-Case, UK/US spelling, LaTeX delimiter, Kobak cliché, and voice linter
15. `local_grammar_fix` — Sentinel-safe deterministic grammar & spelling auto-fixer
16. `local_similarity_check` — Word `k`-shingle Jaccard containment & originality guard
17. `local_batch_humanize` — Parallel batch humanize/detect/grammar/similarity with per-item exception isolation
18. `local_history_list` — Search local WAL-mode SQLite run history (secrets stripped)
19. `local_rewrite_sentence` — Targeted single-sentence rewrite (`1–3` verified alternatives, surrounding text verbatim)
20. `local_handoff_prepare` — Zero-API Agent-Handoff frozen prompt generator
21. `local_handoff_verify` — Zero-API Agent-Handoff sentinel restorer and `D1`–`D10` verifier
