---
description: Launch a parallel 5-role AI Editorial Team swarm (diagnostician, structural-rewriter, semantic-critic, voice-editor, blind-auditor) across disjoint sections of a full manuscript.
argument-hint: "<manuscript.tex|md|docx|txt> [--turnitin report.pdf] [--readability phd] [--purpose journal_q1] [--strength enhanced] [--voice third_person_strict] [--freeze-terms '...']"
---

# /humanize-swarm — Multi-Section AI Editorial Team Swarm

Orchestrate a full-manuscript parallel revision on `$ARGUMENTS` following the `editorial-humanizer-swarm` skill and `contracts/team.toml`.

## Execution Phases
1. **Preflight & Triage (`diagnostician`):**
   - Call `harness_validate_contracts`.
   - Ingest `turnitin_report` if present (`local_ingest_turnitin`) or run `local_detect`.
   - Start a single authoritative session via `harness_start_session` with resolved 3-axis controls, `voice_policy`, `freeze_terms`, and `locked_sentences`.
   - Partition pending `span_id` entries into strictly **disjoint section slices** and publish the shared Terminology & Ordinal Registry (`canonical_seam_nouns`, `freeze_terms`, `RQ1–RQN` / `Phase 1–N`).
2. **Parallel Section Rewriting (`structural-rewriter` subagents):**
   - Spawn one `structural-rewriter` subagent per disjoint section slice.
   - Each worker pulls only its assigned spans (`harness_next_span`), executes `OP-1`–`OP-8` outside `⟦...⟧` sentinels, and gates via `harness_submit_candidate` (never writing directly to disk and never calling `harness_record_audit`).
3. **Independent Verification (`semantic-critic`, `voice-editor`, `blind-auditor`):**
   - `semantic-critic`: audits `D1`–`D10` factual/numeric/polarity fidelity and claim modality.
   - `voice-editor`: verifies cross-section register, `local_grammar_check`, spelling uniformity, and `D10` ordinal continuity.
   - `blind-auditor`: runs independent `local_detect`, `local_verify_rewrite`, and optional `local_similarity_check`, then records binding verdicts via `harness_record_audit`.
4. **Atomic Certification:**
   - Coordinator runs `harness_apply_and_certify` once to emit the patched manuscript and SHA-256 audit receipt (`100%` `LOCKED_CLEAN` parity, `0` leaked sentinels).
   - Report per-section before/after metrics, `needs_review` spans (if any), and the `OFFLINE_PROXY_DISCLAIMER`.
