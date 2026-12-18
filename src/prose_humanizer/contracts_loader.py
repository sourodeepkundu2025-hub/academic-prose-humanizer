"""Declarative TOML Contract Loader, 4-Axis Preset Resolver & Validator (`contracts_loader.py`).

Loads the 5 authoritative Academic Prose Humanizer v3.0 TOML contracts using pure Python
stdlib `tomllib` (zero third-party dependencies):
  1. `harness.toml`    — Event-driven state machine, ordered lifecycle events, retry bounds, policies
  2. `presets.toml`    — 4-axis Walter-parity + Q1-academic target bands & allowed operators
  3. `invariants.toml` — D1-D10 defect gates, SHA-256 LOCKED_WHITE rules, cross-domain shield, FLU/BB rules
  4. `routing.toml`    — Cross-platform task/keyword auto-router + explicit exclusions
  5. `team.toml`       — 5-role AI Editorial Team topology, disjoint write scopes & zero self-approval

Loads cleanly from either the repository-root `contracts/` directory or the pip-bundled
`src/prose_humanizer/data/contracts/` copy.
"""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any

try:
    import tomllib  # Python 3.11+ stdlib
except ModuleNotFoundError:  # pragma: no cover
    import tomli as tomllib  # type: ignore[no-redef]


CONTRACT_NAMES: tuple[str, ...] = (
    "harness",
    "presets",
    "invariants",
    "routing",
    "team",
)

EXPECTED_HARNESS_STATES: tuple[str, ...] = (
    "INIT",
    "INTAKE",
    "LOCKED_AND_FROZEN",
    "REWRITE_DISPATCHED",
    "CANDIDATE_GATE",
    "SEMANTIC_AND_VOICE_AUDIT",
    "CERTIFIED",
    "APPLIED",
)

EXPECTED_LIFECYCLE_EVENTS: tuple[str, ...] = (
    "on_intake",
    "on_lock_and_freeze",
    "on_before_rewrite",
    "on_candidate_generated",
    "on_retry_requested",
    "on_candidate_verified",
    "on_semantic_audit_recorded",
    "on_pre_write_lock_guard",
    "on_apply_and_certify",
)

EXPECTED_OPTIONAL_EVENTS: tuple[str, ...] = (
    "on_window_250w_audit",
)

EXPECTED_READABILITY_KEYS: tuple[str, ...] = (
    "high_school",
    "university",
    "masters",
    "phd",
    "journalist",
    "general",
)

EXPECTED_PURPOSE_KEYS: tuple[str, ...] = (
    "academic",
    "journal_q1",
    "thesis",
    "technical_report",
    "grant",
    "general",
)

EXPECTED_STRENGTH_KEYS: tuple[str, ...] = (
    "light",
    "balanced",
    "enhanced",
    "maximum",
)

EXPECTED_VOICE_KEYS: tuple[str, ...] = (
    "third_person_strict",
    "first_person_allowed",
)

EXPECTED_TEAM_ROLES: tuple[str, ...] = (
    "diagnostician",
    "structural-rewriter",
    "semantic-critic",
    "voice-editor",
    "blind-auditor",
)

EXPECTED_ROUTE_IDS: tuple[str, ...] = (
    "turnitin-mode-a-remediation",
    "single-sentence-humanize",
    "purple-spin-despin",
    "full-paper-editorial-swarm",
    "zero-report-ai-audit",
    "grammar-and-originality-check",
    "local-web-studio",
)

EXPECTED_EXCLUSION_IDS: tuple[str, ...] = (
    "paper-drafting-from-scratch",
    "gate5-latex-build",
    "cv-resume-cover-letter",
    "ui-anti-slop-frontend",
    "marketing-copywriting",
)


def get_bundled_contracts_dir() -> Path:
    """Return the package-bundled contracts directory (`src/prose_humanizer/data/contracts`)."""
    return Path(__file__).resolve().parent / "data" / "contracts"


def get_repo_contracts_dir() -> Path:
    """Return the repository-root contracts directory (`<repo>/contracts`)."""
    return Path(__file__).resolve().parent.parent.parent / "contracts"


def _has_all_contracts(directory: Path) -> bool:
    return directory.is_dir() and all((directory / f"{name}.toml").is_file() for name in CONTRACT_NAMES)


def get_contracts_dir(contracts_dir: str | Path | None = None) -> Path:
    """Resolve the active contracts directory (explicit override -> repo `contracts/` -> bundled wheel copy)."""
    if contracts_dir is not None:
        p = Path(contracts_dir)
        if not p.is_dir():
            raise FileNotFoundError(f"Contracts directory not found: {p}")
        return p

    repo_dir = get_repo_contracts_dir()
    if _has_all_contracts(repo_dir):
        return repo_dir

    bundled_dir = get_bundled_contracts_dir()
    if _has_all_contracts(bundled_dir):
        return bundled_dir

    raise FileNotFoundError(
        f"Could not locate complete TOML contracts in repo ({repo_dir}) or bundled data ({bundled_dir})."
    )


def _normalize_contract_name(name: str) -> str:
    clean = str(name or "").strip().lower()
    if clean.endswith(".toml"):
        clean = clean[:-5]
    if clean not in CONTRACT_NAMES:
        raise ValueError(f"Unknown contract '{name}'. Expected one of: {', '.join(CONTRACT_NAMES)}.")
    return clean


def load_contract(
    name: str,
    *,
    contracts_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Load and parse one declarative TOML contract by name (`harness`, `presets`, `invariants`, `routing`, `team`)."""
    cname = _normalize_contract_name(name)
    base = get_contracts_dir(contracts_dir)
    path = base / f"{cname}.toml"
    if not path.is_file():
        raise FileNotFoundError(f"Contract file not found: {path}")
    raw_text = path.read_text(encoding="utf-8-sig")
    data = tomllib.loads(raw_text)
    if not isinstance(data, dict):
        raise ValueError(f"Contract '{cname}.toml' did not parse into a TOML table.")
    return data


def load_all_contracts(
    *,
    contracts_dir: str | Path | None = None,
) -> dict[str, dict[str, Any]]:
    """Load all 5 declarative TOML contracts into a single dictionary keyed by contract name."""
    base = get_contracts_dir(contracts_dir)
    return {name: load_contract(name, contracts_dir=base) for name in CONTRACT_NAMES}


def resolve_preset(
    readability: str = "university",
    purpose: str = "academic",
    strength: str = "enhanced",
    voice_policy: str = "third_person_strict",
    *,
    contracts_dir: str | Path | None = None,
    doc_white_profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Resolve the 4-axis Walter-parity + Q1-academic control contract into exact numerical target bands."""
    presets = load_contract("presets", contracts_dir=contracts_dir)
    defaults = presets.get("defaults") or {}

    r_table = presets.get("readability") or {}
    p_table = presets.get("purpose") or {}
    s_table = presets.get("strength") or {}
    v_table = presets.get("voice_policy") or {}

    r_key = str(readability or defaults.get("readability", "university")).strip().lower()
    p_key = str(purpose or defaults.get("purpose", "academic")).strip().lower()
    s_key = str(strength or defaults.get("strength", "enhanced")).strip().lower()
    v_key = str(voice_policy or defaults.get("voice_policy", "third_person_strict")).strip().lower()

    if r_key not in r_table:
        raise ValueError(f"Unsupported readability '{readability}'. Choices: {sorted(r_table.keys())}")
    if p_key not in p_table:
        raise ValueError(f"Unsupported purpose '{purpose}'. Choices: {sorted(p_table.keys())}")
    if s_key not in s_table:
        raise ValueError(f"Unsupported strength '{strength}'. Choices: {sorted(s_table.keys())}")
    if v_key not in v_table:
        raise ValueError(f"Unsupported voice_policy '{voice_policy}'. Choices: {sorted(v_table.keys())}")

    r_cfg = r_table[r_key]
    p_cfg = p_table[p_key]
    s_cfg = s_table[s_key]
    v_cfg = v_table[v_key]

    func_offset = float(p_cfg.get("func_share_offset", 0.0))
    mtld_offset = float(p_cfg.get("mtld_offset", 0.0))

    func_share_min = round(float(r_cfg["func_share_min"]) + func_offset, 2)
    func_share_max = round(float(r_cfg["func_share_max"]) + func_offset, 2)
    mtld_min = round(float(r_cfg["mtld_min"]) + mtld_offset, 2)
    mtld_max = round(float(r_cfg["mtld_max"]) + mtld_offset, 2)
    mtld_mode = str(s_cfg.get("mtld_mode", defaults.get("mtld_mode", "adaptive_white_anchor")))
    adaptive_mtld_applied = False
    if mtld_mode == "adaptive_white_anchor" and isinstance(doc_white_profile, dict):
        raw_white_mtld = doc_white_profile.get("median_mtld")
        if raw_white_mtld is None:
            raw_white_mtld = doc_white_profile.get("mtld")
        if raw_white_mtld is not None:
            try:
                white_mtld_val = float(raw_white_mtld)
            except (TypeError, ValueError):
                white_mtld_val = 0.0
            if white_mtld_val > 0.0:
                mtld_max = round(min(mtld_max, max(155.0, white_mtld_val + 35.0)), 2)
                mtld_min = round(min(mtld_min, max(110.0, mtld_max - 45.0)), 2)
                adaptive_mtld_applied = True

    cv_min = round(float(r_cfg["cv_min"]), 4)
    cv_max = round(float(r_cfg["cv_max"]), 4)
    iqr_min = round(float(r_cfg["iqr_min"]), 2)
    iqr_max = round(float(r_cfg["iqr_max"]), 2)
    mean_sl_min = round(float(r_cfg["mean_sl_min"]), 2)
    mean_sl_max = round(float(r_cfg["mean_sl_max"]), 2)

    r_pass_min = float(r_cfg["passive_min"])
    r_pass_max = float(r_cfg["passive_max"])
    p_floor = float(p_cfg.get("passive_floor", r_pass_min))
    p_ceil = float(p_cfg.get("passive_ceiling", r_pass_max))

    if p_key in {"journal_q1", "thesis"}:
        passive_min = max(r_pass_min, p_floor)
        passive_max = max(r_pass_max, p_ceil)
    elif p_key in {"grant", "general"}:
        passive_max = min(r_pass_max, p_ceil)
        passive_min = min(r_pass_min, max(4.0, passive_max - 4.0))
    else:
        passive_max = min(r_pass_max, p_ceil)
        passive_min = min(r_pass_min, max(4.0, passive_max - 4.0))
    passive_min = round(passive_min, 2)
    passive_max = round(max(passive_max, passive_min + 2.0), 2)

    max_sentence_words = min(
        int(r_cfg["max_sentence_words"]),
        int(p_cfg.get("max_sentence_words_cap", r_cfg["max_sentence_words"])),
    )

    trigram_jaccard_min = round(float(s_cfg["trigram_jaccard_min"]), 4)
    trigram_jaccard_max = round(float(s_cfg["trigram_jaccard_max"]), 4)
    word_delta_min = round(float(s_cfg["word_delta_min"]), 2)
    word_delta_max = round(float(s_cfg["word_delta_max"]), 2)
    word_delta_hard_cap = round(
        float(s_cfg.get("word_delta_hard_cap", defaults.get("word_delta_hard_cap", 25.0))),
        2,
    )
    target_mode_b_score = round(float(s_cfg["target_mode_b_score"]), 2)
    allowed_operators = [str(op) for op in s_cfg["allowed_operators"]]
    candidates_per_pass = int(s_cfg["candidates_per_pass"])
    max_passes = int(s_cfg["max_passes"])
    temperature = round(float(s_cfg["temperature"]), 3)

    # V3.1 Structural-Depth & Anti-Compression Thresholds
    articles_per_1k_min = round(float(s_cfg.get("articles_per_1k_min", 40.0)), 2)
    prep_art_ratio_max = round(float(s_cfg.get("prep_art_ratio_max", 3.0)), 2)
    hyphen_stack_max_per_1k = round(float(s_cfg.get("hyphen_stack_max_per_1k", 60.0)), 2)
    seq_ratio_max = round(float(s_cfg.get("seq_ratio_max", 0.56)), 4)
    order_concord_max = round(float(s_cfg.get("order_concord_max", 0.70)), 4)
    adj_delta_sl_min = round(float(s_cfg.get("adj_delta_sl_min", 9.5)), 2)
    op_dom_max = round(float(s_cfg.get("op_dom_max", 35.0)), 2)
    gen_op_min = round(float(s_cfg.get("gen_op_min", defaults.get("gen_op_min", 2.0))), 2)

    forbid_contractions = bool(p_cfg.get("forbid_contractions", True))
    forbid_first_person = bool(v_cfg.get("forbid_first_person", True))
    forbid_second_person = bool(v_cfg.get("forbid_second_person", True))

    return {
        "readability": r_key,
        "purpose": p_key,
        "strength": s_key,
        "voice_policy": v_key,
        "labels": {
            "readability": str(r_cfg.get("label", r_key)),
            "purpose": str(p_cfg.get("label", p_key)),
            "strength": str(s_cfg.get("label", s_key)),
            "voice_policy": str(v_cfg.get("label", v_key)),
        },
        "guidance": {
            "readability": str(r_cfg.get("guidance", "")),
            "purpose": str(p_cfg.get("guidance", "")),
            "strength": str(s_cfg.get("guidance", "")),
            "voice_policy": str(v_cfg.get("guidance", "")),
        },
        "func_share_min": func_share_min,
        "func_share_max": func_share_max,
        "mtld_min": mtld_min,
        "mtld_max": mtld_max,
        "cv_min": cv_min,
        "cv_max": cv_max,
        "iqr_min": iqr_min,
        "iqr_max": iqr_max,
        "mean_sl_min": mean_sl_min,
        "mean_sl_max": mean_sl_max,
        "passive_min": passive_min,
        "passive_max": passive_max,
        "trigram_jaccard_min": trigram_jaccard_min,
        "trigram_jaccard_max": trigram_jaccard_max,
        "word_delta_min": word_delta_min,
        "word_delta_max": word_delta_max,
        "word_delta_hard_cap": word_delta_hard_cap,
        "max_sentence_words": max_sentence_words,
        "target_mode_b_score": target_mode_b_score,
        "articles_per_1k_min": articles_per_1k_min,
        "prep_art_ratio_max": prep_art_ratio_max,
        "hyphen_stack_max_per_1k": hyphen_stack_max_per_1k,
        "seq_ratio_max": seq_ratio_max,
        "order_concord_max": order_concord_max,
        "adj_delta_sl_min": adj_delta_sl_min,
        "op_dom_max": op_dom_max,
        "gen_op_min": gen_op_min,
        "mtld_mode": mtld_mode,
        "adaptive_mtld_applied": adaptive_mtld_applied,
        "allowed_operators": allowed_operators,
        "candidates_per_pass": candidates_per_pass,
        "max_passes": max_passes,
        "temperature": temperature,
        "forbid_contractions": forbid_contractions,
        "forbid_first_person": forbid_first_person,
        "forbid_second_person": forbid_second_person,
        "target_bands": {
            "func_word_pct": [func_share_min, func_share_max],
            "mtld": [mtld_min, mtld_max],
            "mtld_mode": mtld_mode,
            "sentence_length_cv": [cv_min, cv_max],
            "sentence_length_iqr": [iqr_min, iqr_max],
            "sentence_length_mean": [mean_sl_min, mean_sl_max],
            "sentence_length_max": max_sentence_words,
            "adj_delta_sl_min": adj_delta_sl_min,
            "passive_pct": [passive_min, passive_max],
            "trigram_jaccard_vs_source": [trigram_jaccard_min, trigram_jaccard_max],
            "seq_ratio_max": seq_ratio_max,
            "order_concord_max": order_concord_max,
            "articles_per_1k_min": articles_per_1k_min,
            "prep_art_ratio_max": prep_art_ratio_max,
            "hyphen_stack_max_per_1k": hyphen_stack_max_per_1k,
            "op_dom_max": op_dom_max,
            "gen_op_min": gen_op_min,
            "word_delta_pct_target": [word_delta_min, word_delta_max],
            "word_delta_pct_hard_cap": word_delta_hard_cap,
        },
    }


def validate_contracts(
    *,
    contracts_dir: str | Path | None = None,
    check_bundled_parity: bool = True,
) -> dict[str, Any]:
    """Validate all 5 declarative TOML contracts for syntax, schema completeness, invariants, and wheel parity."""
    errors: list[str] = []
    warnings: list[str] = []
    checked: list[str] = []

    try:
        active_dir = get_contracts_dir(contracts_dir)
    except Exception as exc:
        return {
            "ok": False,
            "contracts_dir": str(contracts_dir) if contracts_dir else None,
            "contracts_checked": [],
            "bundled_parity_checked": False,
            "bundled_parity_ok": False,
            "errors": [str(exc)],
            "warnings": [],
        }

    loaded: dict[str, dict[str, Any]] = {}
    for name in CONTRACT_NAMES:
        try:
            loaded[name] = load_contract(name, contracts_dir=active_dir)
            checked.append(f"{name}.toml")
        except Exception as exc:
            errors.append(f"{name}.toml failed to parse: {type(exc).__name__}: {exc}")

    # 1. Validate harness.toml
    harness = loaded.get("harness")
    if harness is not None:
        sm = harness.get("state_machine") or {}
        states = list(sm.get("states") or [])
        if states != list(EXPECTED_HARNESS_STATES):
            errors.append(
                f"harness.toml: state_machine.states mismatch (expected {list(EXPECTED_HARNESS_STATES)}, got {states})."
            )
        events_cfg = harness.get("events") or {}
        events = list(events_cfg.get("ordered_lifecycle") or [])
        if events != list(EXPECTED_LIFECYCLE_EVENTS):
            errors.append(
                f"harness.toml: events.ordered_lifecycle mismatch (expected {list(EXPECTED_LIFECYCLE_EVENTS)}, got {events})."
            )
        ev_defs = events_cfg.get("definitions") or {}
        for opt_ev in EXPECTED_OPTIONAL_EVENTS:
            if opt_ev not in ev_defs:
                errors.append(f"harness.toml: missing event definition [events.definitions.{opt_ev}].")
        exe = harness.get("execution") or {}
        if int(exe.get("max_passes", 0)) < 1:
            errors.append("harness.toml: execution.max_passes must be >= 1.")
        if int(exe.get("candidates_per_pass", 0)) < 1:
            errors.append("harness.toml: execution.candidates_per_pass must be >= 1.")
        pol = harness.get("policies") or {}
        for req_true in (
            "fail_closed",
            "zero_self_approval",
            "offline_proxy_disclaimer_required",
            "enforce_structural_depth_gate",
            "forbid_final_pass_degradation_accept",
            "enforce_bb4_seam_hard_gate",
            "enforce_window_250w_gate",
        ):
            if pol.get(req_true) is not True:
                errors.append(f"harness.toml: policies.{req_true} must be true.")

    # 2. Validate presets.toml
    presets = loaded.get("presets")
    if presets is not None:
        for axis, expected_keys in (
            ("readability", EXPECTED_READABILITY_KEYS),
            ("purpose", EXPECTED_PURPOSE_KEYS),
            ("strength", EXPECTED_STRENGTH_KEYS),
            ("voice_policy", EXPECTED_VOICE_KEYS),
        ):
            tbl = presets.get(axis) or {}
            missing = [k for k in expected_keys if k not in tbl]
            if missing:
                errors.append(f"presets.toml: missing [{axis}] keys: {missing}.")

        # Verify every axis combination resolves cleanly with valid min <= max numerical bands
        if not errors:
            for r_k in EXPECTED_READABILITY_KEYS:
                for p_k in EXPECTED_PURPOSE_KEYS:
                    for s_k in EXPECTED_STRENGTH_KEYS:
                        for v_k in EXPECTED_VOICE_KEYS:
                            try:
                                rp = resolve_preset(r_k, p_k, s_k, v_k, contracts_dir=active_dir)
                                for lo_k, hi_k in (
                                    ("func_share_min", "func_share_max"),
                                    ("mtld_min", "mtld_max"),
                                    ("cv_min", "cv_max"),
                                    ("iqr_min", "iqr_max"),
                                    ("mean_sl_min", "mean_sl_max"),
                                    ("passive_min", "passive_max"),
                                    ("trigram_jaccard_min", "trigram_jaccard_max"),
                                    ("word_delta_min", "word_delta_max"),
                                ):
                                    if float(rp[lo_k]) > float(rp[hi_k]):
                                        errors.append(
                                            f"presets.toml: inverted band {lo_k} ({rp[lo_k]}) > {hi_k} ({rp[hi_k]}) "
                                            f"for ({r_k}, {p_k}, {s_k}, {v_k})."
                                        )
                                if not rp.get("allowed_operators"):
                                    errors.append(f"presets.toml: empty allowed_operators for strength '{s_k}'.")
                                if float(rp.get("articles_per_1k_min", 0.0)) <= 0.0:
                                    errors.append(f"presets.toml: articles_per_1k_min must be > 0 for strength '{s_k}'.")
                                if float(rp.get("prep_art_ratio_max", 0.0)) <= 0.0:
                                    errors.append(f"presets.toml: prep_art_ratio_max must be > 0 for strength '{s_k}'.")
                                if not (0.0 < float(rp.get("seq_ratio_max", 0.0)) <= 1.0):
                                    errors.append(f"presets.toml: seq_ratio_max must be in (0, 1] for strength '{s_k}'.")
                                if not (0.0 < float(rp.get("order_concord_max", 0.0)) <= 1.0):
                                    errors.append(f"presets.toml: order_concord_max must be in (0, 1] for strength '{s_k}'.")
                                if float(rp.get("adj_delta_sl_min", 0.0)) <= 0.0:
                                    errors.append(f"presets.toml: adj_delta_sl_min must be > 0 for strength '{s_k}'.")
                                if not (0.0 < float(rp.get("op_dom_max", 0.0)) <= 100.0):
                                    errors.append(f"presets.toml: op_dom_max must be in (0, 100] for strength '{s_k}'.")
                                if str(rp.get("mtld_mode", "")) != "adaptive_white_anchor":
                                    errors.append(
                                        f"presets.toml: mtld_mode must be 'adaptive_white_anchor' for strength '{s_k}'."
                                    )
                            except Exception as exc:
                                errors.append(f"presets.toml resolve_preset({r_k},{p_k},{s_k},{v_k}) failed: {exc}")

    # 3. Validate invariants.toml
    inv = loaded.get("invariants")
    if inv is not None:
        if (inv.get("gate_policy") or {}).get("fail_closed") is not True:
            errors.append("invariants.toml: gate_policy.fail_closed must be true.")
        locks_cfg = inv.get("locks") or {}
        if locks_cfg.get("algorithm") != "sha256":
            errors.append("invariants.toml: locks.algorithm must be 'sha256'.")
        if float(locks_cfg.get("locked_white_max_ai_ratio", 1.0)) > 0.15:
            errors.append("invariants.toml: locks.locked_white_max_ai_ratio must be <= 0.15.")
        defects = inv.get("defects") or {}
        for idx in range(1, 11):
            code = f"D{idx}"
            if code not in defects:
                errors.append(f"invariants.toml: missing defect contract [defects.{code}].")
            elif not (defects[code].get("rules")):
                errors.append(f"invariants.toml: [defects.{code}] must list non-empty rules.")
        flu = inv.get("fluency_guards") or {}
        for idx in range(1, 7):
            if f"FLU-{idx}" not in flu:
                errors.append(f"invariants.toml: missing fluency guard [fluency_guards.FLU-{idx}].")
        bb = inv.get("boundary_bridges") or {}
        for idx in range(1, 6):
            if f"BB-{idx}" not in bb:
                errors.append(f"invariants.toml: missing boundary bridge [boundary_bridges.BB-{idx}].")

    # 4. Validate routing.toml
    routing = loaded.get("routing")
    if routing is not None:
        routes = routing.get("routes") or []
        route_ids = {str(r.get("id", "")) for r in routes}
        missing_routes = [rid for rid in EXPECTED_ROUTE_IDS if rid not in route_ids]
        if missing_routes:
            errors.append(f"routing.toml: missing required routes: {missing_routes}.")
        for r in routes:
            for pat in r.get("patterns") or []:
                try:
                    re.compile(pat)
                except re.error as exc:
                    errors.append(f"routing.toml: invalid regex in route '{r.get('id')}': {pat!r} ({exc}).")

        exclusions = routing.get("exclusions") or []
        excl_ids = {str(e.get("id", "")) for e in exclusions}
        missing_excls = [eid for eid in EXPECTED_EXCLUSION_IDS if eid not in excl_ids]
        if missing_excls:
            errors.append(f"routing.toml: missing required exclusions: {missing_excls}.")
        for ex in exclusions:
            for pat in ex.get("patterns") or []:
                try:
                    re.compile(pat)
                except re.error as exc:
                    errors.append(f"routing.toml: invalid regex in exclusion '{ex.get('id')}': {pat!r} ({exc}).")

    # 5. Validate team.toml
    team = loaded.get("team")
    if team is not None:
        topo = team.get("topology") or {}
        if topo.get("author_cannot_self_approve") is not True:
            errors.append("team.toml: topology.author_cannot_self_approve must be true.")
        if int(topo.get("fast_path_max_spans", 0)) != 3 or int(topo.get("parallel_swarm_min_spans", 0)) != 4:
            errors.append("team.toml: fast_path_max_spans must be 3 and parallel_swarm_min_spans must be 4.")
        roles = team.get("roles") or {}
        missing_roles = [r for r in EXPECTED_TEAM_ROLES if r not in roles]
        if missing_roles:
            errors.append(f"team.toml: missing roles: {missing_roles}.")
        if (roles.get("structural-rewriter") or {}).get("can_approve_rewrites") is not False:
            errors.append("team.toml: structural-rewriter must have can_approve_rewrites = false.")
        # Verify write scopes are mutually disjoint across roles
        seen_scopes: dict[str, str] = {}
        for rname, rcfg in roles.items():
            for scope_item in rcfg.get("write_scope") or []:
                if scope_item in seen_scopes:
                    errors.append(
                        f"team.toml: overlapping write_scope '{scope_item}' between '{seen_scopes[scope_item]}' and '{rname}'."
                    )
                seen_scopes[scope_item] = rname

    # 6. Verify byte-for-byte parity between repo contracts/ and bundled src/prose_humanizer/data/contracts/
    bundled_parity_checked = False
    bundled_parity_ok = True
    if check_bundled_parity and contracts_dir is None:
        repo_dir = get_repo_contracts_dir()
        bundled_dir = get_bundled_contracts_dir()
        if repo_dir.is_dir() and bundled_dir.is_dir() and repo_dir.resolve() != bundled_dir.resolve():
            bundled_parity_checked = True
            for name in CONTRACT_NAMES:
                rp = repo_dir / f"{name}.toml"
                bp = bundled_dir / f"{name}.toml"
                if not rp.is_file() or not bp.is_file():
                    bundled_parity_ok = False
                    errors.append(f"Contract parity missing file for '{name}.toml' (repo={rp.is_file()}, bundled={bp.is_file()}).")
                elif rp.read_bytes() != bp.read_bytes():
                    bundled_parity_ok = False
                    errors.append(
                        f"Contract parity drift: '{rp.name}' differs between repo contracts/ and src/prose_humanizer/data/contracts/."
                    )
        else:
            warnings.append("Bundled parity check skipped (running from installed wheel without separate repo contracts/).")

    return {
        "ok": len(errors) == 0,
        "contracts_dir": str(active_dir),
        "contracts_checked": checked,
        "bundled_parity_checked": bundled_parity_checked,
        "bundled_parity_ok": bundled_parity_ok,
        "errors": errors,
        "warnings": warnings,
    }
