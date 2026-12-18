"""V3.1 Operator, Offline Decompressor, Prompt, Agent & Contract Parity Tests.

Verifies:
1. V3.1 declarative TOML contracts validate cleanly with 100% repo <-> bundled wheel parity
   and expose all V3.1 anti-compression & structural-depth thresholds across all 288 presets.
2. `rewriter.py` V3.1 prompt builders encode OP-1b, OP-4b, anti-Goodhart OP-5, OP-9, FLU-6,
   adaptive WHITE-anchored MTLD, and BB-5 250w neighborhood bleed awareness.
3. `offline_decompressor.py` V3.1 domain-general operators (OP-1b non-protected hyphen unwinding
   + bare-singular-NP article restoration, OP-4b symmetric parallelism demolition, OP-9 safe
   bidirectional clause-order inversion) pass D1-D10 and FLU-1..FLU-6 while measurably raising
   `articles_per_1k` and reducing `prep_to_article_ratio`, `3g-Jaccard`, and `SeqRatio`,
   without corrupting protected hyphenated compounds, sentinels, or causal negation polarity (D5).
4. V3.1 editorial agents (`agents/*.{md,toml}`), skills (`skills/*/SKILL.md`), and
   `rules/HUMANIZER_GUARDRAILS.md` (< 24 KB) document all V3.1 operators and blind-auditor gates.
"""

from __future__ import annotations

import difflib
from pathlib import Path
import re
import sys
import unittest

try:
    import tomllib  # Python 3.11+
except ImportError:  # pragma: no cover
    tomllib = None  # type: ignore[assignment]

_REPO_ROOT = Path(__file__).resolve().parent.parent
_SRC_DIR = str(_REPO_ROOT / "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from prose_humanizer.contracts_loader import (
    CONTRACT_NAMES,
    EXPECTED_PURPOSE_KEYS,
    EXPECTED_READABILITY_KEYS,
    EXPECTED_STRENGTH_KEYS,
    EXPECTED_VOICE_KEYS,
    get_bundled_contracts_dir,
    get_repo_contracts_dir,
    load_all_contracts,
    resolve_preset,
    validate_contracts,
)
from prose_humanizer.features import compute_trigram_jaccard, extract_window_features
from prose_humanizer.invariants import verify_span_invariants
from prose_humanizer.locks_and_freeze import (
    SENTINEL_RE,
    freeze_protected_tokens,
    restore_protected_tokens,
)
from prose_humanizer.offline_decompressor import (
    _flu6_guard_articles,
    decompress_frozen_span,
)
from prose_humanizer.rewriter import build_span_prompts, humanize_text

_DOUBLE_DET_RE = re.compile(
    r"\b(?:(?:the|a|an)\s+(?:the|a|an)|"
    r"(?:this|that|these|those|each|every|our|their|its|any|some|no|such|another|both)\s+(?:the|a|an)|"
    r"(?:the|a|an)\s+(?:this|that|these|those|each|every|our|their|its|another))\b",
    re.IGNORECASE,
)


def _seq_ratio_tokens(a: str, b: str) -> float:
    ta = re.findall(r"[a-z0-9]+", a.lower())
    tb = re.findall(r"[a-z0-9]+", b.lower())
    return difflib.SequenceMatcher(None, ta, tb, autojunk=False).ratio()


def _article_and_prep_metrics(text: str) -> tuple[float, float]:
    feats = extract_window_features(text)
    if "articles_per_1k" in feats and "prep_to_article_ratio" in feats:
        return float(feats["articles_per_1k"]), float(feats["prep_to_article_ratio"])
    # Pure fallback if feature helper is called in isolation
    words = re.findall(r"[a-z]+", text.lower())
    n = max(1, len(words))
    arts = sum(1 for w in words if w in {"the", "a", "an"})
    preps = sum(
        1
        for w in words
        if w
        in {
            "in", "on", "at", "for", "by", "under", "within", "across", "via",
            "through", "from", "into", "of", "with", "during", "after",
            "before", "against", "toward", "to",
        }
    )
    art1k = 1000.0 * arts / n
    prep1k = 1000.0 * preps / n
    return art1k, prep1k / max(art1k, 8.0)


class TestV31ContractsAnd288Presets(unittest.TestCase):
    """Verify V3.1 contracts parity and all 288 preset combinations."""

    def test_v31_contracts_validate_and_bundled_parity(self) -> None:
        val = validate_contracts()
        self.assertTrue(val["ok"], f"validate_contracts failed: {val}")
        self.assertTrue(val["bundled_parity_checked"])
        self.assertTrue(val["bundled_parity_ok"])
        self.assertEqual(val["errors"], [])

        repo_dir = get_repo_contracts_dir()
        bundled_dir = get_bundled_contracts_dir()
        for name in CONTRACT_NAMES:
            self.assertEqual(
                (repo_dir / f"{name}.toml").read_bytes(),
                (bundled_dir / f"{name}.toml").read_bytes(),
                f"Repo vs bundled contract mismatch for {name}.toml",
            )

        all_c = load_all_contracts()
        h_pol = all_c["harness"].get("policies", {})
        self.assertTrue(h_pol.get("fail_closed"))
        self.assertTrue(h_pol.get("zero_self_approval"))
        # V3.1 fail-closed structural-depth & 250w window policies in harness.toml
        harness_raw = (repo_dir / "harness.toml").read_text(encoding="utf-8")
        for flag in (
            "enforce_structural_depth_gate",
            "forbid_final_pass_degradation_accept",
            "enforce_bb4_seam_hard_gate",
            "enforce_window_250w_gate",
        ):
            self.assertIn(flag, harness_raw, f"Missing V3.1 policy flag {flag} in harness.toml")

        inv_raw = (repo_dir / "invariants.toml").read_text(encoding="utf-8")
        self.assertIn("BB-5", inv_raw)
        self.assertIn("FLU-6", inv_raw)

    def test_v31_all_288_presets_expose_anti_compression_and_depth_thresholds(self) -> None:
        v31_keys = (
            "articles_per_1k_min",
            "prep_art_ratio_max",
            "hyphen_stack_max_per_1k",
            "seq_ratio_max",
            "order_concord_max",
            "adj_delta_sl_min",
            "op_dom_max",
            "mtld_mode",
        )
        combo_count = 0
        for r in EXPECTED_READABILITY_KEYS:
            for p in EXPECTED_PURPOSE_KEYS:
                for s in EXPECTED_STRENGTH_KEYS:
                    for v in EXPECTED_VOICE_KEYS:
                        combo_count += 1
                        rp = resolve_preset(r, p, s, v)
                        for k in v31_keys:
                            self.assertIn(k, rp, f"Preset ({r},{p},{s},{v}) missing V3.1 key '{k}'")
                        self.assertGreater(float(rp["articles_per_1k_min"]), 0.0)
                        self.assertGreater(float(rp["prep_art_ratio_max"]), 1.0)
                        self.assertGreater(float(rp["hyphen_stack_max_per_1k"]), 20.0)
                        self.assertTrue(0.25 <= float(rp["seq_ratio_max"]) <= 0.90)
                        self.assertTrue(0.30 <= float(rp["order_concord_max"]) <= 0.95)
                        self.assertGreater(float(rp["adj_delta_sl_min"]), 0.0)
                        self.assertTrue(15.0 <= float(rp["op_dom_max"]) <= 60.0)
                        self.assertEqual(rp["mtld_mode"], "adaptive_white_anchor")
        self.assertEqual(combo_count, 288)

        # Monotonic tightening across strength levels for phd:journal_q1:third_person_strict
        p_light = resolve_preset("phd", "journal_q1", "light", "third_person_strict")
        p_bal = resolve_preset("phd", "journal_q1", "balanced", "third_person_strict")
        p_enh = resolve_preset("phd", "journal_q1", "enhanced", "third_person_strict")
        p_max = resolve_preset("phd", "journal_q1", "maximum", "third_person_strict")

        self.assertLessEqual(p_light["articles_per_1k_min"], p_bal["articles_per_1k_min"])
        self.assertLessEqual(p_bal["articles_per_1k_min"], p_enh["articles_per_1k_min"])
        self.assertLessEqual(p_enh["articles_per_1k_min"], p_max["articles_per_1k_min"])

        self.assertGreaterEqual(p_light["prep_art_ratio_max"], p_bal["prep_art_ratio_max"])
        self.assertGreaterEqual(p_bal["prep_art_ratio_max"], p_enh["prep_art_ratio_max"])
        self.assertGreaterEqual(p_enh["prep_art_ratio_max"], p_max["prep_art_ratio_max"])

        self.assertGreater(p_bal["seq_ratio_max"], p_enh["seq_ratio_max"])
        self.assertGreater(p_enh["seq_ratio_max"], p_max["seq_ratio_max"])
        self.assertGreater(p_bal["order_concord_max"], p_enh["order_concord_max"])
        self.assertGreater(p_enh["order_concord_max"], p_max["order_concord_max"])


class TestV31RewriterPrompts(unittest.TestCase):
    """Verify rewriter.py V3.1 prompts encode OP-1b, OP-4b, anti-Goodhart OP-5, OP-9, and BB-5."""

    def test_build_span_prompts_encodes_v31_operators_and_white_anchor(self) -> None:
        pkt = {
            "span_id": "SPAN_002",
            "priority_reason": "TURNITIN_CYAN",
            "baseline_p_risk": 0.68,
            "frozen_text": "Calibration-conditioned arbitration reduces stalls across ⟦TERM_001⟧ lattice.",
            "sentinel_map": {"⟦TERM_001⟧": "heavy-hex"},
            "protected_terms": ["heavy-hex"],
            "prescriptions": [],
            "document_white_profile": {
                "median_mtld": 138.5,
                "articles_per_1k": 45.4,
                "prep_art_ratio": 2.21,
            },
            "adjacent_locked_white_bleed_risk": True,
        }
        sys_p, usr_p = build_span_prompts(
            pkt,
            readability="phd",
            purpose="journal_q1",
            strength="enhanced",
            voice_policy="third_person_strict",
        )
        # V3.1 operators & anti-Goodhart constraints
        for token in (
            "OP-1b",
            "OP-4b",
            "OP-5",
            "OP-9",
            "FLU-6",
            ">= 42/1k",
            "prep_to_article_ratio",
            "<= 2.8",
            "hyphen_1k <= 55",
            "despite X-ing ... despite Y-ing",
            "gen_op_pct",
            "op_dom_pct",
            "SeqRatio <= 0.56",
            "order_concord <= 0.70",
            "adj|ΔL| >= 11w",
            "adaptive WHITE-anchored",
        ):
            self.assertIn(token, sys_p, f"Missing V3.1 directive '{token}' in system prompt")

        # User prompt surfaces WHITE anchor & BB-5 risk
        self.assertIn("138.5", usr_p)
        self.assertIn("BB-5", usr_p)
        self.assertIn("⟦TERM_001⟧", usr_p)


class TestV31OfflineDecompressorOperators(unittest.TestCase):
    """Verify V3.1 offline operators pass D1-D10 + FLU-1..FLU-6 while improving V3.1 metrics."""

    def test_v31_offline_improves_articles_prep_ratio_jaccard_and_seq_ratio_under_d1_d10(self) -> None:
        src = (
            "Calibration-conditioned arbitration reduces coherence-scaled stalls across heavy-hex lattice "
            "under fixed calibration budget because two-qubit gates incur asymmetric crosstalk. "
            "Mid-circuit measurement with real-time classical feed-forward lets trace-preserving channels "
            "avoid linear swap depth via conditional Pauli updates in static control model when backend drift stays bounded. "
            "Because latency-bounded schedules protect quiet corridors during single-batch isolations, "
            "baseline controller preserves state-of-the-art fidelity across out-of-fold validation splits. "
            "Fast readout shortens execution fleet-wide yet degrades one chip despite improving another, "
            "and extra pulses from uniform decoupling hurt quiet corridors despite helping noisy links."
        )
        frz = freeze_protected_tokens(src)
        cands = decompress_frozen_span(
            frz["frozen_text"],
            readability="phd",
            purpose="journal_q1",
            strength="enhanced",
            n=3,
            sentinel_map=frz["sentinel_map"],
        )
        self.assertEqual(len(cands), 3)

        orig_art1k, orig_ratio = _article_and_prep_metrics(src)
        self.assertLess(orig_art1k, 20.0)
        self.assertGreater(orig_ratio, 5.0)

        best_art1k = 0.0
        best_ratio = 999.0
        best_jacc = 1.0
        best_seq = 1.0

        for cand in cands:
            rest = restore_protected_tokens(cand, frz["sentinel_map"])
            self.assertTrue(rest["ok"], f"Sentinel restoration failed: {rest}")
            out = rest["restored_text"]
            self.assertFalse(SENTINEL_RE.search(out))

            # D1-D10 invariant shield MUST pass 100%
            ver = verify_span_invariants(
                src,
                cand,
                sentinel_map=frz["sentinel_map"],
                include_mode_b_delta=False,
            )
            self.assertTrue(ver["passed"], f"D1-D10 failed: {ver['violations']}\nOUT: {out}")

            # Protected hyphenated terms MUST remain 100% untouched!
            for protected in (
                "heavy-hex",
                "two-qubit",
                "mid-circuit",
                "real-time",
                "feed-forward",
                "state-of-the-art",
                "out-of-fold",
            ):
                self.assertIn(protected, out.lower(), f"Protected compound '{protected}' corrupted in: {out}")

            # Non-protected hyphen stacks MUST unwind cleanly!
            self.assertIn("arbitration conditioned on calibration", out.lower())
            self.assertIn("stalls scaled by coherence", out.lower())
            self.assertIn("channels that preserve trace", out.lower())
            self.assertIn("schedules bounded by latency", out.lower())

            # OP-4b: symmetric `despite X-ing ... despite Y-ing` broken!
            self.assertLess(len(re.findall(r"\bdespite\s+[a-z]+ing\b", out.lower())), 2)

            # FLU-6: ZERO doubled determiners or broken sentinel determiners!
            self.assertIsNone(_DOUBLE_DET_RE.search(out), f"FLU-6 double determiner in: {out}")

            art1k, ratio = _article_and_prep_metrics(out)
            jacc = compute_trigram_jaccard(src, out)
            seq = _seq_ratio_tokens(src, out)
            best_art1k = max(best_art1k, art1k)
            best_ratio = min(best_ratio, ratio)
            best_jacc = min(best_jacc, jacc)
            best_seq = min(best_seq, seq)

        # Measurable V3.1 gains across all 4 signals!
        self.assertGreaterEqual(best_art1k, orig_art1k + 25.0, f"articles_per_1k failed to lift: {orig_art1k} -> {best_art1k}")
        self.assertGreaterEqual(best_art1k, 40.0)
        self.assertLessEqual(best_ratio, 3.0, f"prep_to_article_ratio failed to drop: {orig_ratio} -> {best_ratio}")
        self.assertLessEqual(best_jacc, 0.40, f"3g-Jaccard stayed too high: {best_jacc}")
        self.assertLessEqual(best_seq, 0.65, f"SeqRatio stayed too high: {best_seq}")

    def test_v31_protected_terms_and_flu6_sentinel_article_safety(self) -> None:
        src = (
            r"Evaluation across leave-one-out cross-validation under $x < 1$ kept zero-import "
            r"and all-offered modes stable in the calibration pipeline \cite{refA} with 99.4\% fidelity."
        )
        res = humanize_text(
            src,
            provider="deterministic_offline",
            readability="phd",
            purpose="journal_q1",
            strength="maximum",
        )
        self.assertTrue(res["ok"])
        self.assertTrue(res["preservation_report"]["all_invariants_passed"])
        out = res["humanized_text"]
        for must_keep in (
            "leave-one-out",
            "cross-validation",
            "zero-import",
            "all-offered",
            r"$x < 1$",
            r"\cite{refA}",
            r"99.4\%",
        ):
            self.assertIn(must_keep, out)
        # FLU-6 guard checks: zero doubled determiners and zero `the $` / `the \cite`
        self.assertIsNone(_DOUBLE_DET_RE.search(out))
        self.assertNotIn("the $", out.lower())
        self.assertNotIn(r"the \cite", out.lower())

        # Direct FLU-6 sanitizer check on synthetic double determiners
        sanitized = _flu6_guard_articles("In the the pipeline, a the controller ran in the an audit.")
        self.assertIsNone(_DOUBLE_DET_RE.search(sanitized))
        self.assertNotIn("the the", sanitized.lower())
        self.assertNotIn("a the", sanitized.lower())
        self.assertNotIn("the an", sanitized.lower())

    def test_op9_clause_inversion_preserves_d5_causal_negation_polarity(self) -> None:
        # 1. Positive causal sentence MUST invert cleanly to reduce SeqRatio
        pos_src = "The baseline controller reduced latency across the heavy-hex lattice because two-qubit gates stayed calibrated."
        frz_pos = freeze_protected_tokens(pos_src)
        cands_pos = decompress_frozen_span(frz_pos["frozen_text"], strength="enhanced", n=2, sentinel_map=frz_pos["sentinel_map"])
        restored_pos = [restore_protected_tokens(c, frz_pos["sentinel_map"])["restored_text"] for c in cands_pos]
        self.assertTrue(
            any(r.startswith("Because ") and _seq_ratio_tokens(pos_src, r) <= 0.65 for r in restored_pos),
            f"OP-9 failed to invert positive causal clause: {restored_pos}",
        )

        # 2. Negated causal sentence MUST NOT front `Because ...` across negation (D5 polarity trap!)
        neg_src = "The baseline controller did not stall because hardware latency exceeded the bound."
        frz_neg = freeze_protected_tokens(neg_src)
        cands_neg = decompress_frozen_span(frz_neg["frozen_text"], strength="maximum", n=3, sentinel_map=frz_neg["sentinel_map"])
        for cand in cands_neg:
            rest = restore_protected_tokens(cand, frz_neg["sentinel_map"])["restored_text"]
            self.assertFalse(rest.startswith("Because "), f"D5 causal negation corrupted by OP-9: {rest}")
            ver = verify_span_invariants(neg_src, cand, sentinel_map=frz_neg["sentinel_map"], include_mode_b_delta=False)
            self.assertTrue(ver["passed"], f"D1-D10 failed on negated causal clause: {ver['violations']}")

        # 3. Fronted `Whereas` / `Although` clause MUST invert cleanly without keeping `whereas`
        front_src = "Whereas baseline pipelines flatten burstiness across sweeps, adaptive controllers preserve variation."
        frz_f = freeze_protected_tokens(front_src)
        cands_f = decompress_frozen_span(frz_f["frozen_text"], strength="enhanced", n=2, sentinel_map=frz_f["sentinel_map"])
        restored_f = [restore_protected_tokens(c, frz_f["sentinel_map"])["restored_text"] for c in cands_f]
        self.assertTrue(
            any(
                not r.lower().startswith("whereas ")
                and "whereas" not in r.lower()
                and _seq_ratio_tokens(front_src, r) <= 0.65
                for r in restored_f
            ),
            f"OP-9 failed to invert fronted Whereas clause: {restored_f}",
        )


class TestV31AgentsSkillsAndGuardrailsDocs(unittest.TestCase):
    """Verify V3.1 documentation parity across agents, skills, and rules (< 24 KB)."""

    def test_blind_auditor_enforces_mandatory_v31_checks(self) -> None:
        md = (_REPO_ROOT / "agents" / "blind-auditor.md").read_text(encoding="utf-8")
        toml_raw = (_REPO_ROOT / "agents" / "blind-auditor.toml").read_text(encoding="utf-8")
        for token in (
            "articles_per_1k",
            "prep_art_ratio",
            "SeqRatio",
            "order_concord",
            "adj_delta_sl",
            "hot_windows_250w",
            "neural_unavailable_warning",
            "BB-5",
            "FLU-6",
        ):
            self.assertIn(token, md, f"blind-auditor.md missing mandatory V3.1 check '{token}'")

        if tomllib is not None:
            parsed = tomllib.loads(toml_raw)
            self.assertEqual(parsed["agent"]["version"], "3.1.0")
            self.assertTrue(parsed["gates"]["require_bb5_window_250w_audit"])
            self.assertTrue(parsed["gates"]["require_flu6_anti_compression_gate"])
            for field in (
                "articles_per_1k",
                "prep_art_ratio",
                "seq_ratio",
                "order_concord",
                "adj_delta_sl",
                "hot_windows_250w",
                "neural_unavailable_warning",
            ):
                self.assertIn(field, parsed["gates"]["mandatory_v31_audit_fields"])

    def test_structural_rewriter_skills_and_rules_document_v31_within_24kb(self) -> None:
        sr_md = (_REPO_ROOT / "agents" / "structural-rewriter.md").read_text(encoding="utf-8")
        for tok in ("OP-1b", "OP-4b", "OP-5", "OP-9", "FLU-6", "BB-5"):
            self.assertIn(tok, sr_md)

        rules_path = _REPO_ROOT / "rules" / "HUMANIZER_GUARDRAILS.md"
        rules_bytes = rules_path.read_bytes()
        self.assertLess(len(rules_bytes), 24000, f"rules/HUMANIZER_GUARDRAILS.md exceeds 24 KB ({len(rules_bytes)} B)")
        rules_txt = rules_bytes.decode("utf-8")
        for tok in ("OP-1b", "OP-4b", "OP-9", "BB-5", "FLU-6", "adaptive", "neural_unavailable_warning"):
            self.assertIn(tok, rules_txt)

        for rel in (
            "skills/academic-prose-humanizer/SKILL.md",
            "skills/academic-prose-humanizer/references/humanization_science.md",
            "skills/turnitin-report-remediator/SKILL.md",
            "skills/editorial-humanizer-swarm/SKILL.md",
        ):
            txt = (_REPO_ROOT / rel).read_text(encoding="utf-8")
            for tok in ("OP-1b", "OP-4b", "OP-9", "BB-5", "FLU-6"):
                self.assertIn(tok, txt, f"{rel} missing V3.1 marker '{tok}'")


if __name__ == "__main__":
    unittest.main()
