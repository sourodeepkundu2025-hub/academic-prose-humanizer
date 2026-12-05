---
name: editorial-humanizer-swarm
description: Full-manuscript parallel multi-section AI Editorial Team swarm orchestrator for Antigravity, Claude Code, and OpenAI Codex. Use when the user asks to humanize a long multi-section paper, thesis chapter, or book manuscript using coordinated specialist roles (diagnostician, structural-rewriter, semantic-critic, voice-editor, blind-auditor) with disjoint section ownership and fail-closed harness gates.
license: MIT
---

# Editorial Humanizer Swarm Orchestrator

Use this skill to coordinate a **5-role AI Editorial Team** across a multi-section scholarly manuscript (`.tex`, `.md`, `.docx`, `.txt`) in Antigravity, Claude Code, or OpenAI Codex without concurrent write collisions or unverified drift.

## Team Topology & Separation of Duties (`contracts/team.toml` & `agents/`)

Every role has a portable contract under `agents/` (both `.md` and `.toml`) with strict separation of duties:

| Role | Contract | Scope & Authority |
|---|---|---|
| **1. `diagnostician`** | `agents/diagnostician.{md,toml}` | Read-only triage: Mode A ingestion (`local_ingest_turnitin`), Mode B scan (`local_detect`), `harness_start_session`, section partitioning, `freeze_terms` & `locked_sentences` inventory |
| **2. `structural-rewriter`** | `agents/structural-rewriter.{md,toml}` | Disjoint section worker (1 worker per section or span partition): pulls `harness_next_span`, executes `OP-1`–`OP-8` clause-tree decompression outside `⟦...⟧` sentinels, calls `harness_submit_candidate` |
| **3. `semantic-critic`** | `agents/semantic-critic.{md,toml}` | Read-only factual & invariant reviewer: audits `D1`–`D10` equivalence, polarity (`D5`), numeric/statistical fidelity (`D4`), causal claims, and `BB-3` canonical seam nouns |
| **4. `voice-editor`** | `agents/voice-editor.{md,toml}` | Cross-section rhythm, register, and cohesion editor: checks `voice_policy`, `readability`/`purpose` alignment, UK/US spelling uniformity, grammar (`local_grammar_check`), and `D10` cross-span ordinal continuity |
| **5. `blind-auditor`** | `agents/blind-auditor.{md,toml}` | **Independent sign-off gate (never the span author):** executes blind `local_detect`, `local_verify_rewrite`, `local_similarity_check`, and records final approval or rejection via `harness_record_audit` |

> **Hard Rule — No Self-Approval:** A `structural-rewriter` worker MUST NEVER record `harness_record_audit` for its own spans, and MUST NEVER directly edit the source manuscript on disk. All final disk writes flow strictly through the coordinator's single atomic `harness_apply_and_certify` call.

## Parallel Swarm Execution Protocol

### Phase 1: Preflight, Contracts & Disjoint Section Partitioning
1. Run `harness_validate_contracts` (`prose-humanize harness validate-contracts`) to verify `contracts/{harness,presets,invariants,routing,team}.toml`.
2. Assign `diagnostician` to:
   - Ingest `turnitin_report` if provided (Mode A) or run `local_detect` (Mode B).
   - Start one authoritative session via `harness_start_session` with resolved 3-axis controls (`readability`, `purpose`, `strength`), `voice_policy`, `freeze_terms`, and `locked_sentences`.
   - Partition pending `span_id` lists by manuscript section (e.g., Abstract/Introduction, Methods, Results, Discussion/Conclusion) so **no two workers ever claim the same `span_id`**.
   - Publish a single shared Terminology & Ordinal Registry (`canonical_seam_nouns`, frozen terms, and cross-section enumerations like `RQ1–RQ4`, `Phase 1–3`) so parallel workers never collide on `D10`.

### Phase 2: Parallel Section Rewriting (Disjoint Workers)
1. Spawn one `structural-rewriter` worker per disjoint section slice (e.g., `rewriter-intro`, `rewriter-methods`, `rewriter-results`, `rewriter-discussion`).
2. Give each worker ONLY its assigned `session_id`, explicit `span_id` list, 3-axis preset, `voice_policy`, and the shared Terminology & Ordinal Registry.
3. Each worker loops strictly over its assigned spans:
   - Fetch packet via `harness_next_span` (scoped to its assigned span slice).
   - Rewrite `frozen_text` using `OP-1`–`OP-8` outside `⟦...⟧` sentinels while respecting `BB-1` read-only bridges and `BB-3` seam nouns.
   - Submit via `harness_submit_candidate`. On `D1`–`D10` or `spin_alert` rejection, iterate up to the contract retry cap; if exhausted, leave the span fail-closed (`needs_review`).
   - Report accepted vs. `needs_review` span IDs back to coordinator without touching the manuscript file.

### Phase 3: Independent Multi-Angle Verification
Run in parallel once section rewrites complete:
1. **`semantic-critic`:** Inspects every accepted span diff for subtle semantic drift (`D4` statistics/inequalities, `D5` polarity/antonyms, `D6` dropped clauses, `D10` claim-strength inflation). Any span with factual drift is sent back to its section rewriter.
2. **`voice-editor`:** Checks cross-section register consistency (`readability`, `purpose`, `voice_policy`), `local_grammar_check`, spelling uniformity, and cross-section ordinal continuity (`D10`).
3. **`blind-auditor`:** Independently inspects reassembled candidates via `local_detect` (confirming target risk reduction and `spin_alert == false`), `local_verify_rewrite`, and optional `local_similarity_check`, then records formal pass/fail verdicts via `harness_record_audit`.

### Phase 4: Single Atomic Certification & Receipt
1. Verify via `prose-humanize harness status` (or session state) that all spans are either `AUDITED_PASS` or fail-closed `needs_review` (zero unverified candidates).
2. Execute `harness_apply_and_certify` **once** from the coordinator to produce:
   - The atomically patched output manuscript (`.tex`, `.md`, `.docx`, or `.txt`)
   - The cryptographic SHA-256 audit receipt (`100%` `LOCKED_CLEAN` parity, `0` leaked sentinels)
3. Terminate/clean up worker agents and report per-section before/after Mode B metrics, `D1`–`D10` summary, `needs_review` list (if any), receipt path, and the mandatory `OFFLINE_PROXY_DISCLAIMER`.

For full protocol details, see [Event Harness Protocol](../academic-prose-humanizer/references/event_harness_protocol.md) and the role contracts under `agents/`.
