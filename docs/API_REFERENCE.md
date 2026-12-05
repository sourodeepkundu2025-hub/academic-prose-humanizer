# API Reference (CLI, Python SDK, Local REST API, Stdio MCP & Hooks)

Complete interface specification for `academic-prose-humanizer` (`prose_humanizer` v3.0.0).

---

## 1. Command-Line Interface (`prose-humanize` / `python -m prose_humanizer`)

All **18** top-level subcommands emit clean JSON to `stdout` (and optional `--out` file)
and support `--version`.

### Subcommand Summary

| # | Subcommand | Purpose |
|---:|---|---|
| 1 | `ingest-turnitin` | Parse Turnitin PDF (`AI_V2_DUAL`, `AI_V3_UNIFIED`, `SIM_MODERN`, `SIM_CLASSIC`), JSON, or Markdown report + optional source alignment |
| 2 | `detect` | Run Mode B offline AI-risk & Purple-Spin audit (`zero_ml` default or capped `hybrid`) with per-sentence `most_ai_sentences` / `most_human_sentences` rankings |
| 3 | `plan` | Build Mode A (with `--turnitin`) or Mode B 1-span-per-packet rewrite plan with SHA-256 locks, `⟦...⟧` sentinels & `--freeze-terms` |
| 4 | `verify` | Verify & rank candidate rewrites against a `rewrite_plan.json` through `D1`–`D10` gates |
| 5 | `verify-span` | Verify a single `--original` vs. `--candidate` text file against `D1`–`D10` gates (supports `--freeze-terms`) |
| 6 | `apply` | Atomically patch verified rewrites into `.tex`/`.md`/`.docx`/`.txt` with 100% SHA-256 lock verification & audit receipt |
| 7 | `mcp-serve` | Run the **21-tool** pure-stdlib JSON-RPC 2.0 stdio MCP server (`6` `harness_*` + `15` `local_*`) |
| 8 | `humanize` | End-to-end closed-loop eradication on raw text (`-`) or `.tex`/`.md`/`.txt`/`.docx` files (supports `--freeze-terms`, 6-op offline decompressor, or BYO-LLM) |
| 9 | `grammar` | Offline academic grammar, Title-Case, UK/US spelling, LaTeX delimiter, hype/Kobak cliché & voice linter + deterministic sentinel-safe `--fix` (`--issue-ids`) |
| 10 | `similarity` | Offline word `k`-shingle similarity & originality check against `--ref` files or `--turnitin` map |
| 11 | `batch` | Parallel `ThreadPoolExecutor` runner (`humanize`, `detect`, `grammar`, `similarity`) with per-item exception isolation |
| 12 | `history` | Search, inspect (`--get`), `--pin`, `--unpin`, or `--delete` local SQLite history records |
| 13 | `providers` | List all 6 built-in providers (`deterministic_offline`, `ollama`, `openai_compat`, `gemini`, `openai`, `anthropic`) and configuration status |
| 14 | `serve` | Launch the companion zero-dependency `1280×720` `100vh` Local Web Studio on `http://127.0.0.1:8765` (`22` HTTP routes) |
| 15 | `rewrite-sentence` | Targeted single-sentence rewrite returning `1–3` `D1`–`D10`-verified alternatives while keeping surrounding text & SHA-256 locks verbatim |
| 16 | `handoff-prepare` | Zero-API Agent-Handoff Step 1: freeze protected tokens & SHA-256 clean locks into a ready-to-paste calibrated prompt packet |
| 17 | `handoff-verify` | Zero-API Agent-Handoff Step 2: restore sentinels & verify pasted external LLM output (`D1`–`D10` + SHA-256 locks + Mode B delta + word diff) |
| 18 | `harness` | **v3.0 Event-Driven Contract Harness** (`start`, `next`, `submit`, `audit`, `status`, `apply`, `validate-contracts`) persisting atomic `state.json` & append-only `events.jsonl` |

### Event-Driven Harness CLI (`prose-humanize harness ...`)

The `harness` subcommand exposes 7 actions governing the 9-event controlled LLM loop:

| Action | Lifecycle Event(s) | Key Flags & Behavior |
|---|---|---|
| `harness start` | `on_intake`, `on_lock_and_freeze` | `[input_path \| -]` or `--text "..."`, `--is-file`, `--turnitin`, `--readability`, `--purpose`, `--strength`, `--voice-policy`, `--freeze-terms`, `--locked-file`, `--mode`, `--threshold`, `--target-score`, `--candidates-per-pass`, `--max-passes`, `--single-sentence`, `--sentence-index`, `--sentence-text`, `--session-dir`, `--out` |
| `harness next` | `on_before_rewrite` | `<session_id>` `[--span-id SPAN_001]` `[--session-dir DIR]` `[--out FILE]` — emits next frozen span packet, locked `BB-1` bridges, resolved `presets.toml` bands, and prompts (`done: true` when complete) |
| `harness submit` | `on_candidate_generated` → `on_candidate_verified` or `on_retry_requested` | `<session_id> --span-id SPAN_001 (--candidate STR \| --candidate-file FILE \| --candidates-json FILE)` `[--actor llm]` `[--session-dir DIR]` — exits `0` on `VERIFIED`, `1` on `RETRY_REQUIRED` / `NEEDS_REVIEW` |
| `harness audit` | `on_semantic_audit_recorded` | `<session_id> --role semantic-critic\|voice-editor\|blind-auditor --verdict PASS\|REJECT` `[--notes "..."]` `[--span-id SPAN_001]` `[--actor ID]` — enforces `zero_self_approval = true` (exits `2` on self-approval) |
| `harness status` | *(read-only)* | `<session_id>` `[--session-dir DIR]` — returns state machine snapshot, per-span statuses, audit records, and `events.jsonl` trail summary |
| `harness apply` | `on_pre_write_lock_guard`, `on_apply_and_certify` | `<session_id>` `[--out-file DEST]` `[--receipt RECEIPT.json]` `[--require-audit]` `[--session-dir DIR]` — blocks on any SHA-256 lock drift or leaked sentinel (`exit 2`), writes atomically on `SAFE` |
| `harness validate-contracts` | *(preflight)* | `[--contracts-dir DIR]` `[--skip-parity]` `[--out FILE]` — validates all 5 TOML contracts (`288` preset bands, regexes, disjoint team scopes) and bundled wheel parity (`exit 0` ok, `exit 2` invalid) |

### Key CLI Examples

```bash
# 1. Validate all 5 declarative TOML contracts & bundled wheel copies
prose-humanize harness validate-contracts

# 2. v3.0 Controlled Event-Driven Harness Loop (Mode A Turnitin + PhD/Q1 presets)
prose-humanize harness start examples/sample_paper.tex --is-file \
  --turnitin examples/sample_turnitin_map.json \
  --readability phd --purpose journal_q1 --strength enhanced \
  --voice-policy third_person_strict --freeze-terms "TRIPOD+AI,DICOM-SR" \
  --session-dir .prose_harness --out session_start.json

prose-humanize harness next <session_id> --session-dir .prose_harness --out span_001.json
prose-humanize harness submit <session_id> --span-id SPAN_001 --candidate-file cand.txt --session-dir .prose_harness
prose-humanize harness audit <session_id> --role semantic-critic --verdict PASS --notes "Verified D1-D10 & polarity" --session-dir .prose_harness
prose-humanize harness status <session_id> --session-dir .prose_harness
prose-humanize harness apply <session_id> --out-file sample_humanized.tex --receipt sample_receipt.json --require-audit --session-dir .prose_harness

# 3. Targeted single-sentence harness session
prose-humanize harness start - --single-sentence --readability phd --purpose journal_q1 --strength enhanced \
  --text "Furthermore, it is worth noting that TRIPOD+AI guides clinical validation."

# 4. Mode A Turnitin ingestion & Mode B report-free offline detection
prose-humanize ingest-turnitin report.pdf --source paper.tex --out turnitin_map.json
prose-humanize detect examples/sample_paper.tex --mode zero_ml --threshold 0.42 --out detect.json

# 5. Standalone closed-loop humanization (6-op air-gapped offline or BYO-LLM)
prose-humanize humanize examples/sample_paper.tex \
  --turnitin examples/sample_turnitin_map.json \
  --provider deterministic_offline \
  --freeze-terms "TRIPOD+AI,CGMacros" --protect-term "DINOv2" \
  --readability phd --purpose journal_q1 --strength enhanced \
  --out paper_humanized.tex --receipt paper_receipt.json --save-history

# 6. Targeted single-sentence rewrite, sentinel-safe grammar --fix & Zero-API Handoff
prose-humanize rewrite-sentence examples/sample_manuscript.md --sentence-index 0 --n-alternatives 3
prose-humanize grammar examples/sample_manuscript.md --fix --out sample_fixed.md --json-out grammar_fix.json
prose-humanize handoff-prepare examples/sample_paper.tex --prompt-out prompt.txt --out handoff_packet.json
prose-humanize handoff-verify --packet handoff_packet.json --response reply.txt --text-out verified.tex

# 7. Similarity, Batch, History, Providers, Companion Web Studio & 21-tool MCP Server
prose-humanize similarity draft.md --ref prior_work.md --shingle-size 5
prose-humanize batch examples/sample_batch.json --operation humanize --max-workers 4 --out batch_out.json
prose-humanize history --query "clinical" --tool humanize --limit 20
prose-humanize providers
prose-humanize serve --host 127.0.0.1 --port 8765 --open-browser
prose-humanize mcp-serve
```

---

## 2. Python SDK (`import prose_humanizer`)

All public symbols exported in `prose_humanizer.__all__`:

- **Constants:** `__version__` (`"3.0.0"`), `OFFLINE_PROXY_DISCLAIMER`
- **v3.0 Declarative TOML Contracts (`contracts_loader.py`):** `load_contract`, `load_all_contracts`, `resolve_preset`, `validate_contracts`
- **v3.0 Event-Driven Controlled LLM Harness (`harness.py`):** `EventBus`, `HumanizerHarness`
- **Detection & Turnitin Mode A:** `detect_document`, `score_passage`, `ingest_turnitin_report`
- **Freeze, Locks & `D1`–`D10` Invariants:** `freeze_protected_tokens`, `restore_protected_tokens`, `is_latex_text`, `verify_span_invariants`, `check_invariants`, `rank_candidates`
- **Plan / Verify / Patch:** `create_rewrite_plan`, `verify_plan_candidates`, `apply_verified_patches`
- **6-Operator Offline Decompressor:** `DecompressionProfile`, `build_decompression_profile`, `decompress_frozen_span`
- **Closed-Loop Eradication, Single-Sentence Rewrite, Agent-Handoff & Providers:** `humanize_text`, `humanize_document`, `rewrite_single_sentence`, `prepare_handoff_packet`, `verify_handoff_output`, `compute_word_diff`, `build_span_prompts`, `READABILITY_PRESETS`, `PURPOSE_PRESETS`, `STRENGTH_PRESETS`, `list_providers`, `create_provider`, `BaseRewriteProvider`, `DeterministicOfflineProvider`, `OllamaProvider`, `OpenAICompatProvider`, `GeminiProvider`, `OpenAIProvider`, `AnthropicProvider`
- **QA, Auto-Fix, Batch & History:** `check_grammar_and_style`, `apply_grammar_fixes`, `check_similarity`, `run_batch`, `HistoryStore`

### `contracts_loader` & `HumanizerHarness` Reference

- **`load_contract(name, *, contracts_dir=None) -> dict`** — Parses one of `"harness"`, `"presets"`, `"invariants"`, `"routing"`, `"team"` from repo `contracts/` or bundled wheel data.
- **`load_all_contracts(*, contracts_dir=None) -> dict[str, dict]`** — Returns all 5 parsed contract tables keyed by name.
- **`resolve_preset(readability="university", purpose="academic", strength="enhanced", voice_policy="third_person_strict", *, contracts_dir=None) -> dict`** — Resolves exact numerical target bands (`func_share_min/max`, `mtld_min/max`, `cv_min/max`, `iqr_min/max`, `mean_sl_min/max`, `passive_min/max`, `trigram_jaccard_min/max`, `word_delta_min/max`, `word_delta_hard_cap`, `max_sentence_words`, `target_mode_b_score`, `allowed_operators`, `candidates_per_pass`, `max_passes`, `forbid_contractions`, `forbid_first_person`, `forbid_second_person`).
- **`validate_contracts(*, contracts_dir=None, check_bundled_parity=True) -> dict`** — Validates all 5 contracts, checks all `288` preset combinations, compiles routing regexes, verifies disjoint team write scopes, and asserts byte-identical wheel parity (`{ok, contracts_dir, contracts_checked, bundled_parity_checked, bundled_parity_ok, errors, warnings}`).
- **`EventBus(allowed_events=None)`** — Typed lifecycle bus supporting `.subscribe(event_name, callback)`, `.unsubscribe(...)`, `.clear()`, and `.emit(...)` with append-only `events.jsonl` persistence.
- **`HumanizerHarness(session_dir=None, *, event_bus=None, contracts_dir=None)`**:
  - `start_session(text_or_path, *, is_file=False, turnitin_path=None, readability="university", purpose="academic", strength="enhanced", voice_policy="third_person_strict", protected_terms=None, locked_sentences=None, mode="zero_ml", threshold=None, target_score=None, candidates_per_pass=None, max_passes=None, session_dir=None, single_sentence_mode=False, sentence_index=None, sentence_text=None) -> dict`
  - `next_span(session_id, *, session_dir=None, span_id=None) -> dict`
  - `submit_candidate(session_id, span_id, candidates, *, session_dir=None, actor="llm") -> dict`
  - `record_audit(session_id, role, verdict, notes="", *, span_id=None, session_dir=None, actor=None) -> dict`
  - `get_status(session_id, *, session_dir=None) -> dict`
  - `apply_and_certify(session_id, *, out_path=None, receipt_path=None, require_audit=False, session_dir=None) -> dict`
  - `run_controlled_loop(text, *, llm_callback=None, provider="deterministic_offline", audit_callback=None, ...) -> dict`

### Python Quickstart (Event-Driven Harness & Direct Engine)

```python
from prose_humanizer import (
    EventBus,
    HumanizerHarness,
    apply_grammar_fixes,
    resolve_preset,
    validate_contracts,
)

# 1. Verify all 5 declarative TOML contracts & resolve a PhD Q1 preset
assert validate_contracts()["ok"] is True
preset = resolve_preset("phd", "journal_q1", "enhanced", "third_person_strict")

# 2. Subscribe to typed lifecycle events on the harness EventBus
seen_events = []
harness = HumanizerHarness(session_dir=".prose_harness")
harness.event_bus.subscribe("*", lambda evt: seen_events.append(evt["event"]))

# 3. Interactive step-by-step LLM control loop (or call harness.run_controlled_loop(...))
draft = (
    "Furthermore, it is worth noting that this study delves into a multifaceted "
    "clinical triage pipeline using TRIPOD+AI and DICOM-SR (AUROC = 0.89, p < 0.01)."
)
session = harness.start_session(
    draft,
    readability="phd",
    purpose="journal_q1",
    strength="enhanced",
    protected_terms=["TRIPOD+AI", "DICOM-SR"],
)
sid = session["session_id"]

while True:
    step = harness.next_span(sid)
    if step["done"]:
        break
    # Replace with your active LLM call using step["system_prompt"] + step["user_prompt"]
    res = harness.submit_candidate(
        sid,
        step["span_id"],
        "This study evaluates a clinical triage pipeline built on ⟦TERM_001⟧ and ⟦TERM_002⟧ (AUROC = ⟦NUM_001⟧, p ⟦NUM_002⟧).",
        actor="structural-rewriter",
    )

harness.record_audit(sid, role="semantic-critic", verdict="PASS", notes="Zero D1-D10 defects; polarity preserved.")
certified = harness.apply_and_certify(sid, require_audit=True)
fixed = apply_grammar_fixes(certified["humanized_text"])
print(seen_events, certified["risk_delta"], certified["lock_verification"]["ok"])
```

See [examples/sdk_quickstart.py](../examples/sdk_quickstart.py) for a complete runnable script.

---

## 3. Companion Local Web Studio REST & HTTP API (`http://127.0.0.1:8765`, 22 Routes)

Launched via `prose-humanize serve` (or programmatically via
`prose_humanizer.web_server.create_server` / `serve_studio`).
Binds strictly to `127.0.0.1`, caps request bodies at **25 MB**, enforces strict
CSP/traversal headers and zero `.innerHTML`, never persists API keys, and
returns uniform JSON envelopes (`{"ok": false, "error": "..."}` on error).

| # | Method | Endpoint | Description & Request / Response Summary |
|---:|---|---|---|
| 1 | `GET` | `/` | Serves the `1280×720` `100vh` Local Web Studio SPA (`index.html`, also `/index.html`, supports `HEAD`) |
| 2 | `GET` | `/favicon.ico` | Serves the inline cobalt shield SVG (`200 OK`, `image/svg+xml`, supports `HEAD`) |
| 3 | `GET` | `/static/<file>` | Serves `styles.css`, `app.js`, and allowed static assets (double-unquote traversal-blocked) |
| 4 | `GET` | `/api/health` | Returns `{ok, version, host, port, providers, neural_oracle, offline_proxy_disclaimer}` |
| 5 | `GET` | `/api/providers` | Returns `{ok, providers: [...]}` from `list_providers()` |
| 6 | `GET` | `/api/neural/status` | Fast (`<5 ms`) offline neural oracle readiness probe -> `{ok, available, mode_hint, models_cached, backend, torch_in_process, has_python_ml, required_models, reason, setup_hint}` |
| 7 | `POST` | `/api/detect` | Body: `{text, mode?, threshold?, save_history?, title?}` -> Mode B score, `human_probability_0_100`, `confidence_summary`, `sentence_scores`, `most_ai_sentences`, `most_human_sentences`, enriched `paragraph_scores` (`sentence_items`), `tier1_13f` |
| 8 | `POST` | `/api/humanize` | Body: `{text, provider?, model?, base_url?, api_key?, readability?, purpose?, strength?, voice_policy?, locked_sentences?, protected_terms?, turnitin_map?, mode?, threshold?, target_score?, candidates_per_pass?, max_passes?, return_drafts?, save_history?, title?}` -> `{ok, original_text, humanized_text, drafts, diff_tokens, before_detect, after_detect, risk_delta, eradicated_spans, total_flagged_spans, preservation_report, spans, offline_proxy_disclaimer}` |
| 9 | `POST` | `/api/rewrite-sentence` | *(Alias: `POST /api/humanize/sentence`)* Body: `{text \| full_text, sentence_index? \| sentence_text?, provider?, model?, base_url?, api_key?, readability?, purpose?, strength?, voice_policy?, protected_terms?, locked_sentences?, mode?, n_alternatives?}` -> `{ok, alternatives, updated_text, original_sentence, ...}` |
| 10 | `POST` | `/api/turnitin/ingest` | Body: `{filename?, content_base64? \| report_json? \| content_text?, source_text?, source_filename?, save_history?}` -> parsed Turnitin manifest + `studio_summary` (`cyan_count`, `purple_count`, `similarity_count`, `white_locked_count`, `locked_texts`, `flagged_texts`) |
| 11 | `POST` | `/api/grammar` | Body: `{text, voice_policy?, spelling_preference?, save_history?, title?}` -> `{ok, score_0_100, issue_count, counts_by_severity, issues, metrics}` |
| 12 | `POST` | `/api/grammar/fix` | Body: `{text, issue_ids?, voice_policy?, spelling_preference?, safe_only?, protected_terms?}` -> `{ok, fixed_text, applied_count, applied_fixes, remaining_report, diff_tokens}` |
| 13 | `POST` | `/api/similarity` | Body: `{text, references?, turnitin_map?, shingle_size?, save_history?, title?}` -> `{ok, originality_score_0_100, similarity_pct, matched_spans, reference_scores, warning}` |
| 14 | `POST` | `/api/batch` | Body: `{items, operation?, defaults?, max_workers?, save_history?, title?}` -> `{ok, operation, total, succeeded, failed, results}` |
| 15 | `POST` | `/api/handoff/prepare` | Body: `{text, readability?, purpose?, strength?, voice_policy?, protected_terms?, locked_sentences?, turnitin_map?, mode?, threshold?}` -> prepared Zero-API Agent-Handoff packet (`ready_to_paste_prompt`, sentinels, SHA-256 locks) |
| 16 | `POST` | `/api/handoff/verify` | Body: `{packet \| handoff_state, llm_response_text \| pasted_output \| response_text, save_history?, title?}` -> sentinel-restored, `D1`–`D10` & SHA-256 verified output + Mode B delta + `diff_tokens` |
| 17 | `POST` | `/api/docx/extract` | Body: `{content_base64, filename?}` -> pure-stdlib OOXML extraction returning `{ok, filename, text, paragraphs, paragraph_count, non_empty_paragraph_count, editable_paragraph_indices, table_count, omath_count}` |
| 18 | `POST` | `/api/docx/export` | Body: `{text \| paragraphs, filename?, original_docx_base64? \| base_docx_base64?, replacements_by_para_index?}` -> Base64 `.docx` (`patched_original` preserving Word runs/tables/OMML or `created_minimal`) |
| 19 | `GET` | `/api/history` | Query params: `?q=&tool=&pinned=&limit=` -> `{ok, entries, count}` |
| 20 | `GET` | `/api/history/<id>` | Returns `{ok, entry}` or `404` |
| 21 | `PATCH` | `/api/history/<id>` | Body: `{"pinned": true \| false}` -> `{ok, id, pinned, entry}` |
| 22 | `DELETE` | `/api/history/<id>` | Deletes entry -> `{ok, id, deleted: true}` |

---

## 4. MCP Server (21 Offline Stdio Tools)

Start with `prose-humanize mcp-serve` (or `python -B -m prose_humanizer mcp-serve`).
Speaks JSON-RPC 2.0 (`protocolVersion: "2025-03-26"`) supporting **both**
newline-delimited JSONL stdio and `Content-Length:` LSP-style framing seamlessly
(100% additive and backward-compatible with v1.0, v2.0, and v2.1 MCP clients).

### Event-Driven Harness Core (`6` Tools — Primary Active-LLM Loop)

| # | MCP Tool Name | Required Args | Purpose |
|---:|---|---|---|
| 1 | `harness_start_session` | `text`, `source_path`, or `text_or_path` | Fires `on_intake` + `on_lock_and_freeze`: resolves `presets.toml` 4-axis bands (`readability`, `purpose`, `strength`, `voice_policy`), ingests optional `turnitin_path`, SHA-256 locks clean sentences, freezes `⟦...⟧` sentinels (`protected_terms` / `freeze_terms`), supports `single_sentence_mode`, and persists `state.json` + `events.jsonl` |
| 2 | `harness_next_span` | `session_id` | Fires `on_before_rewrite`: returns next pending/retry span directive (`frozen_text`, `sentinel_map`, `BB-1` read-only locked neighbors, `BB-3` canonical seam nouns, `allowed_operators`, target bands, prompts) or `{done: true}`; supports optional `span_id` for parallel swarm workers |
| 3 | `harness_submit_candidate` | `session_id`, `span_id`, and (`candidate` or `candidates`) | Fires `on_candidate_generated` → fail-closed `D1`–`D10` + Purple-Spin + Mode B + preset gate → fires `on_candidate_verified` (storing ranked drafts + cobalt-blue diff) or `on_retry_requested` (returning exact surgical repair directives) |
| 4 | `harness_record_audit` | `session_id`, `role`, `verdict` | Fires `on_semantic_audit_recorded`: logs an independent non-author verdict (`semantic-critic`, `voice-editor`, or `blind-auditor`; `PASS` or `REJECT`), enforcing `zero_self_approval = true` (rejects `structural-rewriter` or matching `actor`) |
| 5 | `harness_apply_and_certify` | `session_id` | Fires `on_pre_write_lock_guard` (fail-closed `100%` SHA-256 `LOCKED_WHITE` parity & `0` leaked sentinels) → reassembles text → optional atomic `out_path` + `receipt_path` write → fires `on_apply_and_certify` (supports `require_audit=true`) |
| 6 | `harness_validate_contracts` | *(none)* | Validates all 5 declarative TOML contracts (`harness`, `presets`, `invariants`, `routing`, `team`) and verifies bundled wheel parity (`contracts_dir`, `check_bundled_parity`) |

### Direct Turnitin, Detector, Rewriter & Quality Tools (`15` Tools)

| # | MCP Tool Name | Required Args | Purpose |
|---:|---|---|---|
| 7 | `local_detect` | `text` or `source_path` | Mode B offline risk scoring + Purple-Spin alert + `most_ai_sentences`/`most_human_sentences` rankings + operator prescriptions |
| 8 | `local_humanize` | `text` or (`source_path` + `out_path`) | Closed-loop eradication (supports `provider`, `readability`, `purpose`, `strength`, `locked_sentences`, `protected_terms`, `return_drafts`, `turnitin_map`, `turnitin_path`, `receipt_path`) |
| 9 | `local_ingest_turnitin` | `report_path` | Mode A 4-format Turnitin PDF/JSON/MD parser + optional `source_path` alignment & SHA-256 clean locks |
| 10 | `local_prepare_plan` | `source_path` | Build Mode A/B 1-span rewrite plan with SHA-256 locks, frozen `⟦...⟧` sentinels, `protected_terms` & `BB-1`–`BB-3` bridges |
| 11 | `local_verify_rewrite` | (`plan_path` + `candidates_path`) or (`original` + `candidate`/`candidates`) | 10-layer `D1`–`D10` cross-domain invariant shield (with `protected_terms`) + multi-candidate ranker |
| 12 | `local_apply_patch` | `source_path`, `plan_path`, `verified_path`, `out_path` | Atomic `.tex`/`.md`/`.docx`/`.txt` patcher + 100% SHA-256 lock verification + audit receipt |
| 13 | `local_batch_audit` | `items` | v1.0 batch risk & `D1`–`D10` diff auditor (up to 50 items; backward-compatible) |
| 14 | `local_grammar_check` | `text` | Offline academic grammar, casing, UK/US spelling, LaTeX delimiter, hype/Kobak cliché & voice linter |
| 15 | `local_similarity_check` | `text` | Offline word `k`-shingle Jaccard containment & exact overlap span detector |
| 16 | `local_batch_humanize` | `items` | Parallel batch `humanize`/`detect`/`grammar`/`similarity` runner with exception isolation |
| 17 | `local_history_list` | *(none)* | Searchable SQLite history query (`query`, `tool`, `pinned_only`, `limit`, `entry_id`, `db_path`) |
| 18 | `local_rewrite_sentence` | `full_text` | Targeted single-sentence rewriter returning `1–3` `D1`–`D10`-verified alternatives while preserving surrounding text & SHA-256 locks |
| 19 | `local_grammar_fix` | `text` | Deterministic, sentinel-safe grammar, casing, spelling, contraction & cliché auto-fixer (`issue_ids`, `voice_policy`, `spelling_preference`) |
| 20 | `local_handoff_prepare` | `text` | Zero-API Agent-Handoff Step 1: freezes protected tokens, SHA-256 locks clean sentences, returns calibrated prompt packet |
| 21 | `local_handoff_verify` | `packet`, `llm_response_text` | Zero-API Agent-Handoff Step 2: restores sentinels, enforces `D1`–`D10` + SHA-256 locks (fail-closed), returns Mode B delta + word diff |

---

## 5. Executable Lifecycle Hooks CLI (`hooks/*.py`) & Installer (`scripts/install_addon.py`)

All 3 executable hooks run on pure Python 3.10+ stdlib (zero external dependencies)
and are declared portably in [hooks/hooks.json](../hooks/hooks.json).

### 5.1 `hooks/pre_invocation_route.py` (Prompt Auto-Router)
- **Hook Event:** `UserPromptSubmit` / `PreInvocation` (`on_intake`)
- **CLI Flags:** `--prompt "<text>"` (or JSON/text on `stdin`), `--contracts-dir DIR`, `--json` (emit raw JSON even when excluded/unmatched)
- **Exit Code:** Always `0` (advisory non-blocking router). Evaluates all `5` exclusions in `contracts/routing.toml` *first* (staying silent on paper drafting, Gate 5 LaTeX build, CV/resume, UI anti-slop, marketing copy), then matches `7` prioritized routes and emits `<HUMANIZER_ROUTE>{...}</HUMANIZER_ROUTE>`.

```bash
python -B hooks/pre_invocation_route.py --prompt "Remediate Turnitin Cyan+Purple highlights in paper.tex"
```

### 5.2 `hooks/post_rewrite_gate.py` (Fail-Closed `D1`–`D10` & Preset Gate)
- **Hook Event:** `PostToolUse` (`on_candidate_generated`)
- **CLI Flags:** `--original <file|text>`, `--candidate <file|text>`, `--preset readability:purpose:strength[:voice]` (or individual `--readability`, `--purpose`, `--strength`, `--voice-policy`), `--locked-json FILE`, `--freeze-terms TERMS`, `--enforce-target-score`, `--contracts-dir DIR` (also reads JSON from `stdin`)
- **Exit Codes:** `0` = `PASS` (zero `D1`–`D10` critical/high defects, zero `spin_alert`, preset caps met); **`2` = `REJECT`** (fail-closed; emits JSON `repair_directives` and `band_advisories`).

```bash
python -B hooks/post_rewrite_gate.py \
  --original orig_span.txt --candidate cand_span.txt \
  --preset phd:journal_q1:enhanced:third_person_strict \
  --freeze-terms "TRIPOD+AI,HL7 FHIR"
```

### 5.3 `hooks/pre_write_lock_guard.py` (Fail-Closed SHA-256 Lock & Sentinel Guard)
- **Hook Event:** `PreToolUse` on `Write|Edit|MultiEdit` (`on_pre_write_lock_guard`)
- **CLI Flags:** `--proposed <file|->` or `--proposed-text "<str>"`, `--locks <locks.json|rewrite_plan.json|state.json>` (or env `PROSE_HARNESS_LOCKS_JSON`), `--format latex|markdown|docx|text` (also reads `PreToolUse` JSON on `stdin`)
- **Exit Codes:** `0` = `SAFE` (`100%` SHA-256 `LOCKED_WHITE` parity and `0` unresolved `⟦...⟧` sentinels); **`2` = `BLOCKED`** (fail-closed; prints JSON detailing missing/altered locks or leaked sentinels).

```bash
python -B hooks/pre_write_lock_guard.py \
  --proposed sample_humanized.tex \
  --locks .prose_harness/<session_id>/state.json
```

### 5.4 Cross-Platform Add-On Installer (`scripts/install_addon.py`)
```bash
python -B scripts/install_addon.py \
  --target antigravity|claude|codex|cursor|copilot|all \
  [--scope user|project] [--home-dir PATH] [--project-dir PATH] \
  [--python-exe PATH] [--dry-run] [--verify | --uninstall]
```
Full per-runtime guide and worked transcripts: [docs/MCP_AND_SKILLS.md](MCP_AND_SKILLS.md).
