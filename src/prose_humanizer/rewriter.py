"""Closed-Loop Flagged-Phrase Eradication Engine (`rewriter.py`).

Upgrades the verified v1.0 deterministic guardrails into a complete end-to-end automated
humanization pipeline (Walter Writes 3-axis controls + full academic superpowers):
1. Mode A (Turnitin map/PDF) or Mode B (calibrated anti-Goodhart offline detector) span targeting
   with cryptographic SHA-256 clean/WHITE sentence locking.
2. Reversible sentinel freezing (`⟦CITE_001⟧`, `⟦REF_001⟧`, `⟦MATH_001⟧`, `⟦NUM_001⟧`, `⟦TERM_001⟧`).
3. Closed-loop bounded multi-pass generation (`pass 1..max_passes`):
   generate `n` candidates -> restore sentinels -> hard-gate via D1-D10 invariants ->
   score Mode B risk + Purple-Spin + target-band proximity -> early-stop on eradication
   or synthesize concrete diagnostic retry feedback for the next pass.
4. Safe fail-closed preservation: never corrupts source text if all candidates violate D1-D10;
   falls back cleanly to original span with honest `status: "needs_review"`.
5. Whitespace-preserving word-level diff tokens for Walter-style blue inline diff highlighting.
6. Atomic multi-format document humanization (`.tex`, `.md`, `.txt`, `.docx`) with SHA-256 receipts.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import difflib
import math
from pathlib import Path
import re
from typing import Any
import uuid

from prose_humanizer import OFFLINE_PROXY_DISCLAIMER, __version__
from prose_humanizer.detector import detect_document, score_passage
from prose_humanizer.features import compute_trigram_jaccard, load_calibrated_data
from prose_humanizer.grammar_and_similarity import check_grammar_and_style
from prose_humanizer.invariants import verify_span_invariants
from prose_humanizer.io_utils import (
    atomic_write_bytes,
    atomic_write_json,
    canonical_sha256,
    sha256_bytes,
    sha256_text,
)
from prose_humanizer.locks_and_freeze import (
    SENTINEL_RE,
    build_clean_sentence_locks,
    freeze_protected_tokens,
    parse_document,
    split_sentences,
    strip_latex_to_plain,
    verify_clean_sentence_locks,
)
from prose_humanizer.neural_oracle import score_texts_neural
from prose_humanizer.planner_and_patcher import (
    _extract_canonical_seam_nouns,
    apply_verified_patches,
    create_rewrite_plan,
    verify_plan_candidates,
)
from prose_humanizer.providers import (
    BaseRewriteProvider,
    DeterministicOfflineProvider,
    _clean_llm_candidate,
    create_provider,
)

_LATEX_HINT_RE = re.compile(
    r"\\(?:cite|ref|eqref|label|texttt|textit|textbf|section|subsection|begin|end|sqrt|eps|epsilon|le|ge|pm|tanh|frac)\b|"
    r"\$(?:\\.|[^$\\])+\$|\\"
    r"%"
)


_STRUCTURAL_HEADING_RE = re.compile(
    r"^(?:Index\s+Terms\s*—[\s\S]+|Keywords\s*:[\s\S]+|\d+(?:\.\d+)*\.?\s+[A-Z][^\n.!?]{2,80})$"
)
_STRUCTURAL_LINE_START_RE = re.compile(
    r"^(?:Index\s+Terms\s*—|Keywords\s*:|Abstract\s*—|Results\s*:|Conclusions?\s*:|Methods?\s*:|Materials\s+and\s+Methods\s*:|Background\s*:|Discussion\s*:|Limitations\s*:|\d+(?:\.\d+)*\.?\s+[A-Z])"
)
_LATEX_STRUCT_LINE_RE = re.compile(
    r"^\s*(?:"
    r"%.*"
    r"|\\(?:documentclass|usepackage|title|author|date|affiliation|maketitle|tableofcontents|"
    r"begin|end|section|subsection|subsubsection|paragraph|subparagraph|chapter|part|"
    r"label|bibliography|bibliographystyle|appendix|newpage|clearpage|FloatBarrier|"
    r"centering|noindent|vspace|hspace|smallskip|medskip|bigskip)\*?(?:\[[^\]]*\])*(?:\{[^{}]*\})*"
    r")\s*$"
)
_LATEX_NONPROSE_ENV_RE = re.compile(
    r"\\begin\{(equation|align|gather|multline|eqnarray|tabular|table|figure|algorithm|lstlisting|verbatim)\*?\}"
    r"[\s\S]*?"
    r"\\end\{\1\*?\}"
)


def _is_latex_structural_only(text: str) -> bool:
    """Return True if a LaTeX block/sentence contains only structural commands, preamble, comments, or non-prose environments."""
    s = (text or "").strip()
    if not s:
        return True
    rem = _LATEX_NONPROSE_ENV_RE.sub("", s).strip()
    if not rem:
        return True
    lines = [ln.strip() for ln in rem.splitlines() if ln.strip()]
    if lines and all(_LATEX_STRUCT_LINE_RE.match(ln) for ln in lines):
        return True
    plain = strip_latex_to_plain(rem)
    if len(re.findall(r"[A-Za-z]{2,}", plain)) < 2:
        return True
    return False


def _is_standalone_heading_line(line: str) -> bool:
    s = line.strip()
    if not s:
        return False
    if _STRUCTURAL_HEADING_RE.match(s):
        return True
    if len(s.split()) <= 6 and s[-1] not in ".!?:;":
        return True
    return False


def _split_document_blocks_with_parent(raw: str, is_tex: bool) -> list[tuple[str, str | None]]:
    """Split text into `(chunk, parent_uid)` pairs preserving BOTH `\\n\\n` paragraph breaks
    AND single-`\\n` structural line breaks (headings, `Index Terms—`, `Results:`, `Conclusions:`,
    numbered sections, and non-LaTeX single-newline paragraphs), while mapping every non-separator
    sub-block back to its enclosing `\\n\\n` paragraph `unit_id` (`U001`, `U002`, ...) from
    `detect_document()`."""
    coarse = re.split(r"(\n\s*\n+)", raw)
    out: list[tuple[str, str | None]] = []
    coarse_para_idx = 0
    for chunk in coarse:
        if not chunk or not chunk.strip():
            out.append((chunk, None))
            continue
        coarse_para_idx += 1
        parent_uid = f"U{coarse_para_idx:03d}"
        if is_tex or "\n" not in chunk:
            out.append((chunk, parent_uid))
            continue
        lines = chunk.splitlines(keepends=True)
        buf = ""
        for idx_l, ln in enumerate(lines):
            if idx_l == 0:
                buf = ln
                continue
            prev_body = buf.rstrip("\r\n")
            prev_sep = buf[len(prev_body):]
            cur_stripped = ln.lstrip()
            should_break = (
                bool(_STRUCTURAL_LINE_START_RE.match(cur_stripped))
                or _is_standalone_heading_line(prev_body)
                or (prev_body.rstrip().endswith((".", "!", "?")) and bool(cur_stripped))
            )
            if should_break and prev_sep:
                out.append((prev_body, parent_uid))
                out.append((prev_sep, None))
                buf = ln
            else:
                buf += ln
        if buf:
            out.append((buf, parent_uid))
    return out


def _split_document_blocks(raw: str, is_tex: bool) -> list[str]:
    """Split text into alternating `(block, separator)` chunks preserving BOTH `\\n\\n`
    paragraph breaks AND single-`\\n` structural line breaks."""
    return [chunk for chunk, _ in _split_document_blocks_with_parent(raw, is_tex=is_tex)]


def _is_latex_text(raw: str) -> bool:
    """Detect whether a raw passage contains LaTeX commands, math, or escaped percent."""
    return bool(raw and _LATEX_HINT_RE.search(raw))


def _merge_protected_terms(
    protected_terms: list[str] | None,
    extra_protected_terms: list[str] | None = None,
) -> list[str]:
    """Normalize and deduplicate user-supplied protected terms while preserving order."""
    out: list[str] = []
    seen: set[str] = set()
    for src in (protected_terms, extra_protected_terms):
        for item in src or []:
            tok = str(item).strip()
            if tok and tok not in seen:
                seen.add(tok)
                out.append(tok)
    return out


def _sigmoid_safe(x: float) -> float:
    if x >= 0.0:
        return 1.0 / (1.0 + math.exp(-min(x, 60.0)))
    e = math.exp(max(x, -60.0))
    return e / (1.0 + e)


def _compute_locked_white_naturalness(
    sty: dict[str, Any],
    trigram_jacc: float,
    word_delta_pct: float,
) -> float:
    """Return 0.0-1.0 composite proximity to calibrated LOCKED_WHITE human scholarly bands."""
    bands = load_calibrated_data()["target_bands"]

    def _band_score(val: float, lo: float, hi: float, slack: float) -> float:
        if lo <= val <= hi:
            return 1.0
        dist = (lo - val) if val < lo else (val - hi)
        return max(0.0, 1.0 - dist / max(slack, 1e-6))

    scores = [
        _band_score(float(sty.get("func_word_pct", 28.0)), bands["func_word_pct"][0], bands["func_word_pct"][1], 14.0),
        _band_score(float(sty.get("mtld", 205.0)), bands["mtld"][0], bands["mtld"][1], 80.0),
        _band_score(float(sty.get("cv_sl", 0.40)), bands["sentence_length_cv"][0], bands["sentence_length_cv"][1], 0.25),
        _band_score(float(sty.get("passive_pct", 22.0)), bands["passive_pct"][0], bands["passive_pct"][1], 24.0),
        _band_score(float(trigram_jacc), 0.15, 0.35, 0.40),
        _band_score(float(word_delta_pct), bands["word_delta_pct_target"][0], bands["word_delta_pct_target"][1], 25.0),
    ]
    return round(sum(scores) / len(scores), 4)

# ---------------------------------------------------------------------------
# 3-Axis Control Presets (Walter Writes parity + Q1 Academic presets)
# ---------------------------------------------------------------------------

READABILITY_PRESETS: dict[str, dict[str, Any]] = {
    "high_school": {
        "label": "High School",
        "guidance": "Clear, direct sentences with straightforward transitions and minimal jargon beyond frozen domain terms.",
        "mean_sl_hint": "15-22 words",
    },
    "university": {
        "label": "University",
        "guidance": "Crisp undergraduate/graduate academic prose balancing analytical precision with natural rhythm.",
        "mean_sl_hint": "18-26 words",
    },
    "masters": {
        "label": "Master's / Graduate",
        "guidance": "Disciplined graduate research prose with tight empirical grounding and smooth clause subordination.",
        "mean_sl_hint": "19-27 words",
    },
    "phd": {
        "label": "PhD / Peer-Reviewed",
        "guidance": "High-rigor scholarly prose matching Q1 peer-reviewed journal cadence, canonical terminology, and guarded claims.",
        "mean_sl_hint": "20-28 words",
    },
    "journalist": {
        "label": "Science Journalist",
        "guidance": "Concrete, vivid, accessible prose with varied sentence lengths and zero academic bloat.",
        "mean_sl_hint": "16-24 words",
    },
    "general": {
        "label": "General Professional",
        "guidance": "Natural, readable professional prose avoiding stiff templates and AI clichés.",
        "mean_sl_hint": "16-24 words",
    },
}

PURPOSE_PRESETS: dict[str, dict[str, str]] = {
    "academic": {
        "label": "Academic Essay / Paper",
        "guidance": "Formal scholarly register with objective phrasing, clear method-result linkage, and zero hype.",
    },
    "journal_q1": {
        "label": "Q1 Journal Manuscript",
        "guidance": "Strict peer-reviewed journal style (Nature/IEEE/Frontiers/Elsevier caliber): bounded claims, exact statistics, natural passive/active balance.",
    },
    "thesis": {
        "label": "Thesis / Dissertation",
        "guidance": "Cohesive multi-section academic register sustaining canonical terminology across long chapters.",
    },
    "technical_report": {
        "label": "Technical Report",
        "guidance": "Precise engineering/clinical specification prose focused on concrete architectures, constraints, and measurements.",
    },
    "grant": {
        "label": "Grant Proposal",
        "guidance": "Persuasive yet disciplined evidence-based prose highlighting concrete deliverables without promotional buzzwords.",
    },
    "general": {
        "label": "General Writing",
        "guidance": "Clean, authentic human prose free from formulaic transitions and synonym-spun shells.",
    },
}

STRENGTH_PRESETS: dict[str, dict[str, Any]] = {
    "light": {
        "label": "Light",
        "temperature": 0.45,
        "guidance": "Conservative edit: eliminate AI clichés, QuillBot clefts, and awkward phrasing while staying close to original clause flow.",
    },
    "balanced": {
        "label": "Balanced",
        "temperature": 0.65,
        "guidance": "Balanced structural edit: unpack telegraphic noun stacks, vary sentence lengths, and diversify openers cleanly.",
    },
    "enhanced": {
        "label": "Enhanced",
        "temperature": 0.75,
        "guidance": (
            "Full V3.1 structural re-realization (OP-1b/OP-4b/OP-9): restore natural articles (the/a/an >= 42/1k) "
            "and prep/article <= 2.8, unwind non-frozen hyphen stacks, invert clause/discourse order (SeqRatio <= 0.56, "
            "order_concord <= 0.70), balance active/passive voice (18-30%), raise function-word share (25-32%), "
            "shape asymmetric cadence (CV >= 0.40, adj|ΔL| >= 11w), and hit 3g-Jaccard 0.15-0.30."
        ),
    },
    "maximum": {
        "label": "Maximum",
        "temperature": 0.85,
        "guidance": (
            "Deep full-document clause-tree and discourse-level reconstruction (OP-1b/OP-4b/OP-9: SeqRatio <= 0.48, "
            "order_concord <= 0.60, articles >= 42/1k, prep/article <= 2.8) on every unlocked sentence while strictly "
            "preserving all frozen sentinels, numbers, citations, and facts."
        ),
    },
}


# ---------------------------------------------------------------------------
# Whitespace-Preserving Word-Level Diff (Drives Walter-Style Blue Diff Pane)
# ---------------------------------------------------------------------------

def compute_word_diff(before: str, after: str) -> list[dict[str, str]]:
    """Compute whitespace-preserving token diff (`equal` | `insert` | `delete`) using SequenceMatcher.

    Concatenating `text` for `op != "delete"` reproduces `after` verbatim;
    concatenating `text` for `op != "insert"` reproduces `before` verbatim.
    """
    before_s = before or ""
    after_s = after or ""
    if before_s == after_s:
        return [{"op": "equal", "text": after_s}] if after_s else []

    toks_a = re.findall(r"\S+|\s+", before_s)
    toks_b = re.findall(r"\S+|\s+", after_s)
    sm = difflib.SequenceMatcher(None, toks_a, toks_b, autojunk=False)

    raw_ops: list[dict[str, str]] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            txt = "".join(toks_b[j1:j2])
            if txt:
                raw_ops.append({"op": "equal", "text": txt})
        elif tag == "delete":
            txt = "".join(toks_a[i1:i2])
            if txt:
                raw_ops.append({"op": "delete", "text": txt})
        elif tag == "insert":
            txt = "".join(toks_b[j1:j2])
            if txt:
                raw_ops.append({"op": "insert", "text": txt})
        elif tag == "replace":
            del_txt = "".join(toks_a[i1:i2])
            ins_txt = "".join(toks_b[j1:j2])
            if del_txt:
                raw_ops.append({"op": "delete", "text": del_txt})
            if ins_txt:
                raw_ops.append({"op": "insert", "text": ins_txt})

    # Merge adjacent tokens with identical op
    merged: list[dict[str, str]] = []
    for entry in raw_ops:
        if merged and merged[-1]["op"] == entry["op"]:
            merged[-1]["text"] += entry["text"]
        else:
            merged.append(entry)
    return merged


# ---------------------------------------------------------------------------
# Empirically Grounded Structural Prompt Builder (V3.1: OP-1 through OP-9)
# ---------------------------------------------------------------------------

def build_span_prompts(
    span_packet: dict[str, Any],
    *,
    readability: str = "university",
    purpose: str = "academic",
    strength: str = "enhanced",
    voice_policy: str = "third_person_strict",
    prior_feedback: list[str] | None = None,
) -> tuple[str, str]:
    """Construct calibrated V3.1 `(system_prompt, user_prompt)` encoding OP-1..OP-9 (including
    OP-1b, OP-4b, anti-Goodhart OP-5, and OP-9 discourse re-anchoring), exact target bands,
    sentinel preservation rules, span diagnostics, and any prior-pass retry feedback."""
    r_key = readability if readability in READABILITY_PRESETS else "university"
    p_key = purpose if purpose in PURPOSE_PRESETS else "academic"
    s_key = strength if strength in STRENGTH_PRESETS else "enhanced"

    r_cfg = READABILITY_PRESETS[r_key]
    p_cfg = PURPOSE_PRESETS[p_key]
    s_cfg = STRENGTH_PRESETS[s_key]

    voice_rule = (
        "STRICT THIRD-PERSON VOICE: NEVER introduce first-person (`I`, `we`, `our`, `us`) or "
        "second-person (`you`, `your`) pronouns unless already present."
        if voice_policy == "third_person_strict"
        else "FIRST-PERSON ALLOWED (academic `we/our` permitted when natural); NEVER introduce second-person (`you`, `your`)."
    )

    system_prompt = (
        "You are an expert Q1 academic structural editor executing calibrated V3.1, invariant-preserving "
        "prose humanization. Return ONLY the rewritten span text with no commentary, markdown fences, "
        "or preamble.\n\n"
        "MANDATORY SENTINEL & FACTUAL INVARIANTS (HARD REJECTION IF VIOLATED):\n"
        "1. Every frozen sentinel matching `⟦KIND_NNN⟧` (e.g., `⟦CITE_001⟧`, `⟦REF_001⟧`, `⟦MATH_001⟧`, "
        "`⟦NUM_001⟧`, `⟦TERM_001⟧`, `⟦CODE_001⟧`, `⟦URL_001⟧`) MUST appear VERBATIM, EXACTLY ONCE, "
        "unmodified and never dropped or duplicated. NEVER alter `freeze_terms` or protected hyphenated terms.\n"
        "2. Preserve EVERY factual claim, causal direction, inequality, negation (`with` vs `with no`), "
        "ordinal index (`Phase 1`, `RQ3`, `third gap`), and paragraph count verbatim. NEVER silently drop a sentence.\n"
        "3. Zero Title-Case eruptions, zero lowercase sentence starts, zero prose em-dashes (`—`/`---`) "
        "or spaced hyphens (` - `), zero `&` or `and/or`, zero scare-quote inflation, zero doubled determiners "
        "(`the the`, `a the`, `in the an`, `FLU-6`), and keep every sentence <= 45 words.\n"
        f"4. {voice_rule}\n\n"
        "CALIBRATED V3.1 STRUCTURAL OPERATORS (OP-1 THROUGH OP-9):\n"
        "- OP-1 Compound Unpacking & Terminology Consolidation: Unpack >=3-token telegraphic modifier "
        "stacks into analytic `of`/`in`/`for`/`with` phrases (especially on dense 55-80w technical spans "
        "so func_share reaches 25-32%); reuse canonical domain nouns instead of synonym cycling.\n"
        "- OP-1b Article & Analytic `of`/Finite-Clause Restoration + Non-Protected Hyphen Unwinding: "
        "Explicitly restore natural definite and indefinite articles (`the`/`a`/`an` >= 42/1k) and keep "
        "`prep_to_article_ratio` <= 2.8 (NEVER starve articles while stuffing prepositions `via`/`across`/`under`/`in`!). "
        "Unpack non-frozen hyphenated modifier stacks (e.g., `calibration-conditioned arbitration` -> "
        "`arbitration conditioned on calibration`, `coherence-scaled stalls` -> `stalls scaled by coherence`) "
        "into post-nominal `of`/`that`/`which` clauses (`hyphen_1k <= 55`). Allow `+8%` to `+18%` analytic expansion "
        "when source prose is telegraphic (`articles < 38/1k`). Never touch `⟦...⟧` sentinels or `freeze_terms`.\n"
        "- OP-2 Burstiness Shaping & Run-On Splitting: Vary sentence lengths naturally by pairing short 10-16w "
        "anchor claims with structured 26-38w analytical sentences (target CV 0.38-0.46, >= 0.40 on multi-sentence spans, "
        "IQR 12-16w, adj|ΔL| >= 11w, max <= 45w; avoid staccato chop).\n"
        "- OP-3 Voice Rebalancing: Maintain natural academic passive/copular share in the 18-30% band.\n"
        "- OP-4 Clause-Tree Re-realization & Anti-Classifier Rhythm: Restructure balanced antithesis (`not only...but also`, `whereas`) "
        "and compulsive tricolons at the clause-tree level (target 3g-Jaccard 0.15-0.30 vs source; never synonym-spin!). "
        "Avoid textbook-uniform LLM sentence smoothing or generic summary clauses that raise neural classifier probability; "
        "retain concrete empirical phrasing, specific domain syntax, and authentic scholarly asymmetry.\n"
        "- OP-4b Symmetric Parallelism Demolition: Explicitly forbid mirrored parallel clause structures — eliminate "
        "`despite X-ing ... despite Y-ing`, `X without A do B, and Y without C do D`, `while X-ing ... while Y-ing`, "
        "and symmetrically balanced `;` or `:` clause pairs by breaking them into asymmetric syntactic structures.\n"
        "- OP-5 Anti-Goodhart Opener Diversification: NEVER crush `gen_op_pct` to `0%` and NEVER spam bare-acronym or "
        "domain-stack openers (`op_dom_pct > 30%`)! Natural `The ...`, `A ...`, and `In the ...` sentence openers at "
        "`5%-15%` (`gen_op_pct`) are REQUIRED for authentic scholarly flow alongside varied clause and empirical anchors.\n"
        "- OP-6 Punctuation Hygiene: Use commas, semicolons, colons, and parentheses cleanly; zero prose em-dashes.\n"
        "- OP-7 WP:AISIGNS & Kobak-2025 Cleanup: Eradicate LLM buzzwords (`delve`, `tapestry`, `multifaceted`, "
        "`leverage`, `utilize`, `underscores`, `fosters`, `pivotal`, `realm`, `seamless`), QuillBot clefts "
        "(`In order to`, `It is worth noting that`, `is one of its key features`), superficial trailing `-ing` "
        "commentary, copula avoidance, and mixed UK/US spelling.\n"
        "- OP-8 Seam Continuity: Match register and reuse canonical nouns from read-only locked neighbor sentences.\n"
        "- OP-9 Discourse-Level Re-Anchoring & Clause-Order Inversion: For multi-sentence or >= 40w spans, invert "
        "cause<->effect, method<->finding, subordinate<->main clause order, or sentence-to-sentence discourse order "
        "(target `SeqRatio <= 0.56`, `order_concord <= 0.70`) and pair crisp 10-16w anchor sentences with 26-38w "
        "analytical sentences (`CV >= 0.40`, `adj|ΔL| >= 11w`) without synonym cycling or Purple-Spin.\n\n"
        "CALIBRATED V3.1 TARGET BANDS:\n"
        "- Function-word share (`func_share`): 25-32%\n"
        "- Definite/indefinite articles (`articles_per_1k`): >= 42/1k; `prep_to_article_ratio` <= 2.8; `hyphen_1k` <= 55\n"
        "- Sentence-length burstiness (`CV`): 0.38-0.46 (>= 0.40 on multi-sentence spans; adj|ΔL| >= 11w, mean 18-28w, max <= 45w)\n"
        "- Lexical diversity (`MTLD`): 190-235 default (or adaptive WHITE-anchored <= doc_white_mtld + 35 when Mode A WHITE baseline exists; avoid synonym cycling!)\n"
        "- Academic passive voice (`passive`): 18-30%\n"
        "- Opener balance (`OP-5` anti-Goodhart): `gen_op_pct` 5%-15% (never 0%); `op_dom_pct` <= 30%\n"
        "- Structural rewrite depth: `3g-Jaccard` 0.15-0.30; `SeqRatio` <= 0.56; `order_concord` <= 0.70\n"
        "- Word budget delta: -15% to +20% (+8% to +18% analytic expansion allowed when telegraphic; hard cap +25%)\n\n"
        f"USER PROFILE:\n"
        f"- Readability: {r_cfg['label']} ({r_cfg['guidance']} Typical length: {r_cfg['mean_sl_hint']})\n"
        f"- Purpose: {p_cfg['label']} ({p_cfg['guidance']})\n"
        f"- Strength: {s_cfg['label']} ({s_cfg['guidance']})"
    )

    prescriptions = span_packet.get("prescriptions") or []
    rx_lines = [
        f"  * [{rx.get('operator', 'OP')}] ({rx.get('priority', 'medium')}): {rx.get('action', '')} "
        f"(current: {rx.get('current', '')}; target: {rx.get('target', '')})"
        for rx in prescriptions
    ]
    rx_block = "\n".join(rx_lines) if rx_lines else "  * Re-realize clause structure cleanly while preserving all sentinels."

    ctx_before = str(span_packet.get("context_before_locked_readonly") or "").strip()
    ctx_after = str(span_packet.get("context_after_locked_readonly") or "").strip()
    seam_nouns = span_packet.get("canonical_seam_nouns") or []
    sentinels = list((span_packet.get("sentinel_map") or {}).keys())

    user_sections = [
        f"SPAN ID: {span_packet.get('span_id', 'SPAN_001')} | PRIORITY: {span_packet.get('priority_reason', 'FLAGGED')} | "
        f"BASELINE RISK: {round(float(span_packet.get('baseline_p_risk', 0.0)) * 100.0, 1)}/100",
        "DIAGNOSTIC PRESCRIPTIONS:\n" + rx_block,
    ]
    doc_white = span_packet.get("document_white_profile") or {}
    if isinstance(doc_white, dict) and doc_white:
        dw_mtld = doc_white.get("median_mtld")
        dw_art = doc_white.get("articles_per_1k")
        dw_ratio = doc_white.get("prep_art_ratio")
        dw_parts = []
        if dw_mtld is not None:
            dw_parts.append(f"WHITE MTLD={float(dw_mtld):.1f} (keep <= {float(dw_mtld) + 35.0:.1f})")
        if dw_art is not None:
            dw_parts.append(f"WHITE articles/1k={float(dw_art):.1f}")
        if dw_ratio is not None:
            dw_parts.append(f"WHITE prep/article={float(dw_ratio):.2f}")
        if dw_parts:
            user_sections.append("DOCUMENT WHITE BASELINE ANCHOR (ADAPTIVE V3.1): " + "; ".join(dw_parts))
    if span_packet.get("adjacent_locked_white_bleed_risk"):
        user_sections.append(
            "BB-5 250W NEIGHBORHOOD BLEED RISK: HIGH — this span borders locked WHITE sentences inside a 250w window. "
            "Apply full OP-1b + OP-4b + OP-9 decompression so the enclosing 250w window clears cleanly without bleeding onto locked neighbors."
        )
    if ctx_before:
        user_sections.append(f"LOCKED CONTEXT BEFORE (READ-ONLY, DO NOT REPEAT IN OUTPUT):\n{ctx_before}")
    if ctx_after:
        user_sections.append(f"LOCKED CONTEXT AFTER (READ-ONLY, DO NOT REPEAT IN OUTPUT):\n{ctx_after}")
    if seam_nouns:
        user_sections.append("CANONICAL SEAM NOUNS TO MAINTAIN: " + ", ".join(seam_nouns[:12]))
    if sentinels:
        user_sections.append("REQUIRED SENTINELS (KEEP EVERY ONE VERBATIM ONCE): " + " ".join(sentinels))
    extra_terms = span_packet.get("protected_terms") or []
    if extra_terms:
        user_sections.append("CUSTOM PROTECTED TERMS (KEEP EXACT SPELLING & CASING): " + ", ".join(str(t) for t in extra_terms[:20]))
    if prior_feedback:
        fb_lines = "\n".join(f"  - {line}" for line in prior_feedback)
        user_sections.append("DIAGNOSTIC RETRY FEEDBACK FROM PRIOR PASS (MUST FIX ALL ITEMS):\n" + fb_lines)

    user_sections.append(
        "FROZEN SPAN TO REWRITE (OUTPUT ONLY THE REWRITTEN SPAN):\n"
        + str(span_packet.get("frozen_text", ""))
    )

    return system_prompt, "\n\n".join(user_sections)


# ---------------------------------------------------------------------------
# Closed-Loop Per-Span Eradication Core
# ---------------------------------------------------------------------------

def _compile_retry_feedback(
    best_eval: dict[str, Any] | None,
    rejected_evals: list[dict[str, Any]],
    target_score: float,
) -> list[str]:
    """Synthesize concrete diagnostic feedback for Pass 2+ from D1-D10 failures or residual Mode B risk."""
    feedback: list[str] = []

    if best_eval is None:
        # All candidates failed D1-D10 hard gate -> report top violation codes/messages
        seen_msgs: set[str] = set()
        for rej in rejected_evals:
            for v in rej.get("violations", []):
                if v["severity"] in ("critical", "high"):
                    msg = f"{v['code']} ({v['rule']}): {v['message']}"
                    if msg not in seen_msgs:
                        seen_msgs.add(msg)
                        feedback.append(msg)
                if len(feedback) >= 6:
                    break
            if len(feedback) >= 6:
                break
        if not feedback:
            feedback.append("Prior candidate violated D1-D10 preservation gates; preserve every sentinel and fact verbatim.")
        return feedback

    # Best survivor passed invariants, but still needs stronger Mode B risk reduction or de-spin
    after_score = best_eval["after_score_0_100"]
    sc = best_eval["after_passage_score"]
    sty = sc["features"].get("stylometry", {})
    spin = sc["features"].get("paraphrase_spin", {})
    ais = sc["features"].get("aisigns_and_kobak", {})
    t1 = sc["features"].get("tier1_13f", {})

    if spin.get("alert"):
        feedback.append(
            f"Paraphrase-Spin alert still active (signals={spin.get('signals', [])}) — "
            "strip remaining QuillBot clefts, standardize US/UK spelling, and write direct empirical clauses."
        )
    if after_score > target_score:
        feedback.append(
            f"Mode B risk is still {after_score:.1f}/100 (target <= {target_score:.1f}) — "
            "restructure clause topology more substantially while keeping sentinels untouched."
        )
    func_pct = float(sty.get("func_word_pct", 28.0))
    if func_pct < 25.0:
        feedback.append(
            f"[OP-1/OP-1b] func_share still {func_pct:.1f}% (target 25-32%) — restore natural articles (`the`/`a`/`an`) "
            "and unpack dense modifiers into analytic `of`/`that`/`which` clauses."
        )
    art_1k = sc["features"].get("articles_per_1k")
    if art_1k is not None and float(art_1k) < 40.0 and sc["features"].get("n_words", 0) >= 35:
        feedback.append(
            f"[OP-1b] articles_per_1k still {float(art_1k):.1f}/1k (target >= 42/1k) — restore natural `the`/`a`/`an` "
            "determiners before singular head nouns instead of telegraphic bare-noun stacks."
        )
    prep_art = sc["features"].get("prep_to_article_ratio")
    if prep_art is not None and float(prep_art) > 2.8 and sc["features"].get("n_words", 0) >= 35:
        feedback.append(
            f"[OP-1b] prep_to_article_ratio still {float(prep_art):.2f} (target <= 2.8) — reduce preposition stuffing "
            "and introduce natural articles with finite clauses."
        )
    hyph_1k = sc["features"].get("hyphen_stack_rate")
    if hyph_1k is not None and float(hyph_1k) > 55.0:
        feedback.append(
            f"[OP-1b] hyphen_stack_rate still {float(hyph_1k):.1f}/1k (target <= 55/1k) — unwind non-frozen hyphenated "
            "modifiers into post-nominal `of`/`that`/`which` phrases while preserving frozen technical terms."
        )
    sym_par = sc["features"].get("symmetric_parallelism_100w")
    if sym_par is not None and float(sym_par) > 0.0:
        feedback.append(
            "[OP-4b] Symmetric parallelism detected (`despite X-ing...despite Y-ing` or mirrored clause pairs) — "
            "break mirrored clauses into asymmetric syntactic structures."
        )
    cv = float(sty.get("cv_sl", 0.4))
    n_sents_after = sc["features"].get("n_sents", 1)
    if n_sents_after >= 3 and cv < 0.38:
        feedback.append(
            f"[OP-2/OP-9] CV still {cv:.2f} (target 0.38-0.46, >= 0.40) — pair concise 10-16w anchor claims with "
            "structured 26-38w analytical sentences."
        )
    adj_dsl = sc["features"].get("adj_delta_sl")
    if n_sents_after >= 3 and adj_dsl is not None and float(adj_dsl) < 11.0:
        feedback.append(
            f"[OP-2/OP-9] Adjacent sentence length swing adj|ΔL| still {float(adj_dsl):.1f}w (target >= 11w) — "
            "alternate shorter anchor sentences with longer analytical sentences."
        )
    gen_op = float(t1.get("gen_op_pct", 10.0))
    op_dom = float(t1.get("op_dom_pct", 15.0))
    if gen_op > 22.0:
        feedback.append(
            f"[OP-5] Generic sentence openers still {gen_op:.1f}% (target 5-15%) — balance natural The/A/In the "
            "openers with varied clause and empirical anchors without spamming bare domain stacks (>30%)."
        )
    elif n_sents_after >= 3 and (gen_op < 2.0 or op_dom > 30.0):
        feedback.append(
            f"[OP-5 Anti-Goodhart] Opener imbalance (gen_op={gen_op:.1f}%, op_dom={op_dom:.1f}%) — stop crushing "
            "generic openers to 0% or spamming bare-acronym/domain stacks (>30%); use natural `The`/`A`/`In the` openers (5-15%)."
        )
    if ais.get("kobak_hits"):
        feedback.append(
            f"Remove remaining Kobak excess vocabulary: {ais['kobak_hits'][:6]}."
        )
    if best_eval["trigram_jaccard_vs_original"] > 0.50:
        feedback.append(
            f"[OP-9] 3g-Jaccard vs source is still {best_eval['trigram_jaccard_vs_original']:.2f} (target 0.15-0.30) — "
            "apply OP-9 discourse-level re-anchoring and invert clause/sentence order (SeqRatio <= 0.56, order_concord <= 0.70)."
        )
    if not feedback:
        feedback.append(
            f"Residual risk {after_score:.1f}/100 above target {target_score:.1f} — apply deeper OP-1b/OP-4b/OP-9 structural re-realization."
        )
    return feedback


def _evaluate_candidate(
    raw_span: str,
    candidate_frozen: str,
    sentinel_map: dict[str, str],
    *,
    voice_policy: str,
    context_before: str,
    context_after: str,
    document_enum_ledger: dict[str, Any] | None = None,
    extra_protected_terms: list[str] | None = None,
    mode: str = "zero_ml",
    neural_features: dict[str, float] | None = None,
    strategy: str = "default",
) -> dict[str, Any]:
    ver = verify_span_invariants(
        original=raw_span,
        candidate=candidate_frozen,
        sentinel_map=sentinel_map,
        voice_policy=voice_policy,
        context_before=context_before,
        context_after=context_after,
        document_enum_ledger=document_enum_ledger,
        include_mode_b_delta=True,
        extra_protected_terms=extra_protected_terms,
    )
    restored = ver["restored_candidate"]
    is_tex = _is_latex_text(raw_span)
    restored_plain = strip_latex_to_plain(restored) if is_tex else restored

    # Score restored span directly (honoring hybrid neural features when mode == "hybrid"!)
    direct_sc = score_passage(
        restored_plain,
        mode=mode,
        neural_features=neural_features,
        strip_latex=False,
    )
    mb = ver["mode_b_delta"] or {}
    seam_p = float(mb.get("candidate_p_risk", direct_sc["p_risk"]))
    after_score = direct_sc["score_0_100"]
    after_spin = bool(direct_sc["features"]["paraphrase_spin"]["alert"]) or bool(mb.get("candidate_spin_alert"))

    # LOCKED_WHITE naturalness proximity + fast offline grammar score
    naturalness = _compute_locked_white_naturalness(
        direct_sc["features"].get("stylometry", {}),
        ver["trigram_jaccard_vs_original"],
        ver["word_delta_pct"],
    )
    gram_rep = check_grammar_and_style(restored, voice_policy=voice_policy)
    grammar_score = float(gram_rep.get("score_0_100", 100.0))

    # Optional guarded neural classifier tie-breaker when mode == "hybrid" (strictly bounded against Goodharting!)
    neural_pen = 0.0
    if mode == "hybrid" and neural_features and "fakespot_logit" in neural_features:
        p_rob = _sigmoid_safe(float(neural_features["fakespot_logit"]))
        neural_pen = -0.14 * p_rob

    # Joint multi-objective ranking:
    # Mode B risk drop + 0 Purple-Spin + LOCKED_WHITE naturalness + Grammar quality + guarded neural score
    rank_score = (
        -0.55 * float(direct_sc["p_risk"])
        - 0.25 * seam_p
        + 0.32 * naturalness
        + 0.12 * (grammar_score / 100.0)
        - (0.50 if after_spin else 0.0)
        - 0.03 * int(ver["warning_count"])
        + neural_pen
    )
    return {
        "passed": bool(ver["passed"]),
        "strategy": strategy,
        "frozen_candidate": candidate_frozen,
        "restored_candidate": restored,
        "restored_plain": restored_plain,
        "after_score_0_100": round(after_score, 2),
        "after_p_risk": direct_sc["p_risk"],
        "after_verdict": direct_sc["verdict"],
        "after_spin_alert": after_spin,
        "after_passage_score": direct_sc,
        "naturalness_score": naturalness,
        "grammar_score_0_100": round(grammar_score, 2),
        "rank_score": round(rank_score, 4),
        "critical_count": ver["critical_count"],
        "high_count": ver["high_count"],
        "warning_count": ver["warning_count"],
        "defect_codes_triggered": ver["defect_codes_triggered"],
        "violations": ver["violations"],
        "trigram_jaccard_vs_original": ver["trigram_jaccard_vs_original"],
        "word_delta_pct": ver["word_delta_pct"],
        "target_band_proximity": ver["target_band_proximity"],
        "mode_b_delta": mb,
    }


def _eradicate_span_packet(
    pkt: dict[str, Any],
    provider: BaseRewriteProvider,
    *,
    readability: str,
    purpose: str,
    strength: str,
    voice_policy: str,
    target_score: float,
    candidates_per_pass: int,
    max_passes: int,
    document_enum_ledger: dict[str, Any] | None = None,
    extra_protected_terms: list[str] | None = None,
    mode: str = "zero_ml",
    hf_cache: str | Path | None = None,
    python_ml: str | Path | None = None,
    return_drafts: int = 3,
) -> dict[str, Any]:
    """Run closed-loop generate -> D1-D10 verify -> Mode B/hybrid risk check -> multi-draft ranking."""
    raw_span = pkt["original_raw"]
    plain_span = pkt["original_plain"]
    frozen_text = pkt["frozen_text"]
    sentinel_map = pkt["sentinel_map"]
    ctx_before = pkt.get("context_before_locked_readonly", "")
    ctx_after = pkt.get("context_after_locked_readonly", "")
    is_tex = _is_latex_text(raw_span)

    before_neural: dict[str, float] | None = None
    if mode == "hybrid":
        nr0 = score_texts_neural([plain_span], hf_cache=hf_cache, python_ml=python_ml)
        if nr0.get("available") and nr0.get("features"):
            before_neural = nr0["features"][0]

    before_sc = score_passage(plain_span, mode=mode, neural_features=before_neural, strip_latex=False)
    before_score = before_sc["score_0_100"]
    before_spin = bool(before_sc["features"]["paraphrase_spin"]["alert"])

    s_cfg = STRENGTH_PRESETS.get(strength, STRENGTH_PRESETS["enhanced"])
    base_temp = float(s_cfg["temperature"])

    all_passing_by_text: dict[str, dict[str, Any]] = {}
    best_passing: dict[str, Any] | None = None
    all_rejected: list[dict[str, Any]] = []
    prior_feedback: list[str] = []
    pass_history: list[dict[str, Any]] = []
    eradicated = False
    is_offline_prov = isinstance(provider, DeterministicOfflineProvider)
    n_cands = max(1, int(candidates_per_pass))
    if is_offline_prov:
        # Offline decompressor is <5 ms and produces 3 distinct structural strategies for multi-draft selection
        n_cands = max(n_cands, min(3, max(1, int(return_drafts))))
    n_passes = max(1, int(max_passes))

    for pass_idx in range(1, n_passes + 1):
        sys_p, usr_p = build_span_prompts(
            pkt,
            readability=readability,
            purpose=purpose,
            strength=strength,
            voice_policy=voice_policy,
            prior_feedback=prior_feedback or None,
        )
        temp = min(0.95, base_temp + 0.08 * (pass_idx - 1))

        cand_entries: list[tuple[str, str]] = []
        if is_offline_prov:
            raw_meta = provider.rewrite_span(
                frozen_text,
                sys_p,
                usr_p,
                temperature=temp,
                n=n_cands,
                readability=readability,
                purpose=purpose,
                strength=strength,
                voice_policy=voice_policy,
                sentinel_map=sentinel_map,
                prescriptions=pkt.get("prescriptions"),
                return_metadata=True,
            )
            for idx_c, item in enumerate(raw_meta):
                if isinstance(item, dict):
                    txt = str(item.get("text", "")).strip()
                    strat = str(item.get("strategy") or f"strategy_{idx_c + 1}")
                else:
                    txt = str(item).strip()
                    strat = f"strategy_{idx_c + 1}"
                if txt:
                    cand_entries.append((txt, strat))
        else:
            raw_candidates = provider.rewrite_span(
                frozen_text,
                sys_p,
                usr_p,
                temperature=temp,
                n=n_cands,
            )
            for idx_c, cand_txt in enumerate(raw_candidates):
                if isinstance(cand_txt, str) and cand_txt.strip():
                    cand_entries.append((cand_txt.strip(), f"pass{pass_idx}_cand{idx_c + 1}"))

        # Evaluate candidates (first pass deterministic gates, then optional batched hybrid neural re-ranking)
        pass_passing: list[dict[str, Any]] = []
        pass_rejected: list[dict[str, Any]] = []
        for cand_txt, strat in cand_entries:
            ev = _evaluate_candidate(
                raw_span,
                cand_txt,
                sentinel_map,
                voice_policy=voice_policy,
                context_before=ctx_before,
                context_after=ctx_after,
                document_enum_ledger=document_enum_ledger,
                extra_protected_terms=extra_protected_terms,
                mode="zero_ml",
                neural_features=None,
                strategy=strat,
            )
            if ev["passed"]:
                pass_passing.append(ev)
            else:
                pass_rejected.append(ev)
                all_rejected.append(ev)

        # Batch neural scoring once per pass ONLY on D1-D10 passing candidates when mode == "hybrid"
        if mode == "hybrid" and pass_passing:
            nr = score_texts_neural(
                [e["restored_plain"] for e in pass_passing],
                hf_cache=hf_cache,
                python_ml=python_ml,
            )
            if nr.get("available") and len(nr.get("features", [])) == len(pass_passing):
                rescored: list[dict[str, Any]] = []
                for ev_old, nf in zip(pass_passing, nr["features"]):
                    rescored.append(
                        _evaluate_candidate(
                            raw_span,
                            ev_old["frozen_candidate"],
                            sentinel_map,
                            voice_policy=voice_policy,
                            context_before=ctx_before,
                            context_after=ctx_after,
                            document_enum_ledger=document_enum_ledger,
                            extra_protected_terms=extra_protected_terms,
                            mode="hybrid",
                            neural_features=nf,
                            strategy=ev_old["strategy"],
                        )
                    )
                pass_passing = rescored

        for ev in pass_passing:
            key = ev["restored_candidate"]
            prev_ev = all_passing_by_text.get(key)
            if prev_ev is None or ev["rank_score"] > prev_ev["rank_score"]:
                all_passing_by_text[key] = ev

        pass_best = max(pass_passing, key=lambda e: e["rank_score"]) if pass_passing else None
        if pass_best is not None:
            if best_passing is None or pass_best["rank_score"] > best_passing["rank_score"]:
                best_passing = pass_best

        pass_history.append({
            "pass_index": pass_idx,
            "generated_count": len(cand_entries),
            "passed_invariants_count": len(pass_passing),
            "rejected_invariants_count": len(pass_rejected),
            "best_after_score_0_100": pass_best["after_score_0_100"] if pass_best else None,
            "best_spin_alert": pass_best["after_spin_alert"] if pass_best else None,
            "rejection_codes": sorted({
                code for rej in pass_rejected for code in rej["defect_codes_triggered"]
            }),
        })

        # Early-stop check: eradicated if risk <= target_score and no Purple-Spin alert!
        if (
            best_passing is not None
            and best_passing["after_score_0_100"] <= target_score
            and not best_passing["after_spin_alert"]
        ):
            eradicated = True
            break

        # Deterministic offline provider produces its full strategy set on Pass 1 unless strength escalates
        if is_offline_prov and pass_idx >= 1 and best_passing is not None:
            break

        if pass_idx < n_passes:
            prior_feedback = _compile_retry_feedback(best_passing, pass_rejected or all_rejected, target_score)

    # Sort top 1..3 deduplicated passing candidates for multi-draft retention!
    ranked_passing = sorted(all_passing_by_text.values(), key=lambda e: e["rank_score"], reverse=True)
    top_candidates = [
        {
            "strategy": e["strategy"],
            "frozen_candidate": e["frozen_candidate"],
            "restored_candidate": e["restored_candidate"],
            "after_score_0_100": e["after_score_0_100"],
            "after_verdict": e["after_verdict"],
            "after_spin_alert": e["after_spin_alert"],
            "naturalness_score": e["naturalness_score"],
            "grammar_score_0_100": e["grammar_score_0_100"],
            "rank_score": e["rank_score"],
            "trigram_jaccard_vs_original": e["trigram_jaccard_vs_original"],
            "word_delta_pct": e["word_delta_pct"],
        }
        for e in ranked_passing[: max(1, min(3, int(return_drafts)))]
    ]

    # Final safe decision (never corrupt source!)
    if best_passing is not None:
        worsened_badly = (
            best_passing["after_score_0_100"] > before_score + 8.0
            and best_passing["after_score_0_100"] > target_score
            and not (before_spin and not best_passing["after_spin_alert"])
        )
        if worsened_badly:
            final_text = raw_span
            final_frozen = frozen_text
            after_score = before_score
            after_spin = before_spin
            status = "kept_original_safer"
            eradicated = False
            invariants_passed = True
            trigram_jacc = 1.0
            word_delta = 0.0
            violations_summary: list[str] = []
            top_candidates = []
        else:
            final_text = best_passing["restored_candidate"]
            final_frozen = best_passing["frozen_candidate"]
            after_score = best_passing["after_score_0_100"]
            after_spin = best_passing["after_spin_alert"]
            changed = final_text.strip() != raw_span.strip()
            eradicated = (after_score <= target_score) and (not after_spin) and (changed or before_score <= target_score)
            if not changed:
                status = "unchanged"
            elif eradicated:
                status = "eradicated"
            elif after_score < before_score or (before_spin and not after_spin) or changed:
                status = "improved"
            else:
                status = "unchanged"
            invariants_passed = True
            trigram_jacc = best_passing["trigram_jaccard_vs_original"]
            word_delta = best_passing["word_delta_pct"]
            violations_summary = [
                f"{v['code']}:{v['rule']}" for v in best_passing["violations"]
            ]
    else:
        final_text = raw_span
        final_frozen = frozen_text
        after_score = before_score
        after_spin = before_spin
        status = "needs_review"
        eradicated = False
        invariants_passed = False
        trigram_jacc = 1.0
        word_delta = 0.0
        violations_summary = sorted({
            f"{v['code']}:{v['rule']}"
            for rej in all_rejected
            for v in rej.get("violations", [])
            if v["severity"] in ("critical", "high")
        })

    return {
        "span_id": pkt["span_id"],
        "unit_id": pkt["unit_id"],
        "priority_reason": pkt.get("priority_reason", "FLAGGED"),
        "status": status,
        "eradicated": eradicated,
        "invariants_passed": invariants_passed,
        "passes_used": len(pass_history),
        "before_score_0_100": round(before_score, 2),
        "after_score_0_100": round(after_score, 2),
        "risk_delta": round(after_score - before_score, 2),
        "before_spin_alert": before_spin,
        "after_spin_alert": after_spin,
        "protected_token_count": len(sentinel_map),
        "sentinel_counts": pkt.get("sentinel_counts", {}),
        "trigram_jaccard_vs_original": trigram_jacc,
        "word_delta_pct": word_delta,
        "original_text": raw_span,
        "humanized_text": final_text,
        "selected_frozen_text": final_frozen,
        "selected_strategy": best_passing["strategy"] if (best_passing and status not in ("kept_original_safer", "needs_review")) else "original",
        "top_candidates": top_candidates,
        "violations_summary": violations_summary,
        "pass_history": pass_history,
    }


# ---------------------------------------------------------------------------
# Text-Level Closed-Loop Humanizer (`humanize_text`)
# ---------------------------------------------------------------------------

def _build_locked_hash_set(locked_sentences: list[str] | None) -> set[str]:
    hashes: set[str] = set()
    for item in locked_sentences or []:
        if not isinstance(item, str) or not item.strip():
            continue
        hashes.add(canonical_sha256(item))
        hashes.add(canonical_sha256(strip_latex_to_plain(item)))
        for sub in split_sentences(item, latex_aware=False):
            if sub.strip():
                hashes.add(canonical_sha256(sub))
                hashes.add(canonical_sha256(strip_latex_to_plain(sub)))
    return hashes


def _match_turnitin_label(
    plain_sent: str,
    turnitin_sentences: list[dict[str, Any]],
    t_hash_map: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    ch = canonical_sha256(plain_sent)
    if ch in t_hash_map:
        return t_hash_map[ch]
    best_item = None
    best_ratio = 0.0
    p_low = re.sub(r"\s+", " ", plain_sent.lower()).strip()
    for ts in turnitin_sentences:
        t_txt = re.sub(r"\s+", " ", str(ts.get("plain_text") or ts.get("raw_text") or "").lower()).strip()
        if not t_txt:
            continue
        ratio = difflib.SequenceMatcher(None, p_low, t_txt, autojunk=False).ratio()
        if ratio > best_ratio:
            best_ratio = ratio
            best_item = ts
    if best_ratio >= 0.72:
        return best_item
    return None


def humanize_text(
    text: str,
    *,
    provider: str | BaseRewriteProvider = "deterministic_offline",
    model: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    readability: str = "university",
    purpose: str = "academic",
    strength: str = "enhanced",
    voice_policy: str = "third_person_strict",
    locked_sentences: list[str] | None = None,
    protected_terms: list[str] | None = None,
    extra_protected_terms: list[str] | None = None,
    turnitin_map: dict[str, Any] | None = None,
    mode: str = "zero_ml",
    threshold: float = 0.42,
    target_score: float = 35.0,
    candidates_per_pass: int = 2,
    max_passes: int = 2,
    return_drafts: int = 3,
    hf_cache: str | Path | None = None,
    python_ml: str | Path | None = None,
) -> dict[str, Any]:
    """Run the full closed-loop flagged-phrase eradication pipeline on raw prose or LaTeX text."""
    prov = (
        provider
        if isinstance(provider, BaseRewriteProvider)
        else create_provider(
            provider_name=str(provider),
            model=model,
            base_url=base_url,
            api_key=api_key,
        )
    )

    r_key = (readability or "university").strip().lower()
    p_key = (purpose or "academic").strip().lower()
    s_key = (strength or "enhanced").strip().lower()
    if r_key not in READABILITY_PRESETS:
        raise ValueError(f"Unsupported readability '{readability}'. Choices: {sorted(READABILITY_PRESETS)}")
    if p_key not in PURPOSE_PRESETS:
        raise ValueError(f"Unsupported purpose '{purpose}'. Choices: {sorted(PURPOSE_PRESETS)}")
    if s_key not in STRENGTH_PRESETS:
        raise ValueError(f"Unsupported strength '{strength}'. Choices: {sorted(STRENGTH_PRESETS)}")

    merged_protected = _merge_protected_terms(protected_terms, extra_protected_terms)
    n_drafts = max(1, min(3, int(return_drafts)))

    raw = text or ""
    settings_dict = {
        "readability": r_key,
        "purpose": p_key,
        "strength": s_key,
        "voice_policy": voice_policy,
        "protected_terms": merged_protected,
        "mode": mode,
        "threshold": float(threshold),
        "target_score": float(target_score),
        "candidates_per_pass": int(candidates_per_pass),
        "max_passes": int(max_passes),
        "return_drafts": n_drafts,
        "provider_mode": getattr(prov, "mode", "llm"),
    }

    before_detect = detect_document(
        text=raw,
        mode=mode,
        hf_cache=hf_cache,
        python_ml=python_ml,
        threshold=threshold,
    )
    if not raw.strip():
        return {
            "ok": True,
            "original_text": raw,
            "humanized_text": raw,
            "provider": prov.name,
            "model": prov.model,
            "settings": settings_dict,
            "diff_tokens": [],
            "drafts": [],
            "before_detect": before_detect,
            "after_detect": before_detect,
            "risk_delta": 0.0,
            "eradicated_spans": 0,
            "total_flagged_spans": 0,
            "preservation_report": {
                "all_invariants_passed": True,
                "unresolved_sentinel_count": 0,
                "protected_token_count": 0,
                "protected_tokens_by_kind": {},
                "protected_terms": merged_protected,
                "locked_sentences_total": 0,
                "locked_sentences_verified": 0,
                "locked_sentences_ok": True,
                "d1_d10_passed_spans": 0,
                "needs_review_spans": 0,
                "before_spin_alerts": 0,
                "after_spin_alerts": 0,
            },
            "spans": [],
            "offline_proxy_disclaimer": OFFLINE_PROXY_DISCLAIMER,
        }

    is_tex = _is_latex_text(raw)
    # Split preserving exact paragraph separators (`\n\n`) and structural single-`\n` headings/labels
    raw_chunks = _split_document_blocks_with_parent(raw, is_tex=is_tex)
    para_blocks: list[dict[str, Any]] = []
    para_idx = 0
    for chunk, parent_uid in raw_chunks:
        if not chunk.strip():
            para_blocks.append({"is_sep": True, "text": chunk})
            continue
        para_idx += 1
        uid = f"U{para_idx:03d}"
        m_ws = re.match(r"^(\s*)([\s\S]*?)(\s*)$", chunk)
        lead_ws, body, trail_ws = m_ws.groups() if m_ws else ("", chunk, "")
        is_heading = (not is_tex) and _is_standalone_heading_line(body)
        sents_raw = [body] if is_heading else split_sentences(body, latex_aware=is_tex)
        if not sents_raw:
            sents_raw = [body]
        para_blocks.append({
            "is_sep": False,
            "is_heading": is_heading,
            "unit_id": uid,
            "parent_uid": parent_uid or uid,
            "lead_ws": lead_ws,
            "trail_ws": trail_ws,
            "body": body,
            "raw_sentences": sents_raw,
        })

    non_sep_paras = [b for b in para_blocks if not b["is_sep"]]
    para_score_map = {p["unit_id"]: p for p in before_detect.get("paragraph_scores", [])}

    explicit_lock_hashes = _build_locked_hash_set(locked_sentences)

    # Prepare optional Mode A Turnitin lookup
    t_sents: list[dict[str, Any]] = []
    t_hash_map: dict[str, dict[str, Any]] = {}
    if isinstance(turnitin_map, dict):
        t_sents = (
            (turnitin_map.get("source_alignment") or {}).get("sentences")
            or turnitin_map.get("sentences")
            or []
        )
        for ts in t_sents:
            pt = str(ts.get("plain_text") or ts.get("raw_text") or "")
            if pt.strip():
                t_hash_map[canonical_sha256(pt)] = ts

    # Step 1: Classify every sentence into LOCKED vs EDITABLE
    all_sent_records: list[dict[str, Any]] = []
    sid_counter = 0
    for blk in non_sep_paras:
        uid = blk["unit_id"]
        ps = para_score_map.get(blk.get("parent_uid") or uid)
        p_risk = float(ps["p_risk"]) if ps else 0.0
        p_spin = bool(ps["spin_alert"]) if ps else False
        blk_sents: list[dict[str, Any]] = []

        for idx_in_u, raw_s in enumerate(blk["raw_sentences"]):
            sid_counter += 1
            plain_s = strip_latex_to_plain(raw_s) if is_tex else re.sub(r"\s+", " ", raw_s).strip()
            canon_h = canonical_sha256(plain_s)
            raw_h = sha256_text(raw_s)

            # Standalone headings / Index Terms / Keywords lines and explicit user locks stay 100% verbatim!
            is_locked_struct = bool(blk.get("is_heading"))
            if is_locked_struct or canon_h in explicit_lock_hashes or canonical_sha256(raw_s) in explicit_lock_hashes:
                label, lock_status = "WHITE", "LOCKED_CLEAN"
            elif t_sents:
                matched = _match_turnitin_label(plain_s, t_sents, t_hash_map)
                if matched is not None:
                    m_lbl = str(matched.get("label", "WHITE")).upper()
                    m_st = str(matched.get("lock_status", ""))
                    if m_st.startswith("LOCKED_") or m_lbl == "WHITE":
                        label, lock_status = "WHITE", "LOCKED_CLEAN"
                    elif m_lbl == "PURPLE" or m_st == "EDITABLE_AI_PARAPHRASED":
                        label, lock_status = "PURPLE", "EDITABLE_AI_PARAPHRASED"
                    elif m_lbl == "SIMILARITY" or m_st == "EDITABLE_SIMILARITY":
                        label, lock_status = "SIMILARITY", "EDITABLE_SIMILARITY"
                    else:
                        label, lock_status = "CYAN", "EDITABLE_AI_GENERATED"
                else:
                    # Unmatched new sentence routed via Mode B
                    if p_spin:
                        label, lock_status = "PURPLE", "EDITABLE_AI_PARAPHRASED"
                    elif p_risk >= threshold:
                        label, lock_status = "MODE_B_RISK", "EDITABLE_MODE_B"
                    else:
                        label, lock_status = "WHITE", "LOCKED_CLEAN"
            elif s_key == "maximum":
                label, lock_status = ("PURPLE", "EDITABLE_AI_PARAPHRASED") if p_spin else ("MODE_B_RISK", "EDITABLE_MODE_B")
            else:
                if p_spin:
                    label, lock_status = "PURPLE", "EDITABLE_AI_PARAPHRASED"
                elif p_risk >= threshold:
                    label, lock_status = "MODE_B_RISK", "EDITABLE_MODE_B"
                else:
                    label, lock_status = "WHITE", "LOCKED_CLEAN"

            rec = {
                "sentence_id": f"S{sid_counter:04d}",
                "unit_id": uid,
                "section": "Body",
                "sentence_index_in_unit": idx_in_u,
                "raw_text": raw_s,
                "plain_text": plain_s,
                "raw_sha256": raw_h,
                "canonical_sha256": canon_h,
                "label": label,
                "lock_status": lock_status,
                "explicit_user_lock": (
                    is_locked_struct
                    or canon_h in explicit_lock_hashes
                    or canonical_sha256(raw_s) in explicit_lock_hashes
                ),
            }
            blk_sents.append(rec)
            all_sent_records.append(rec)
        blk["sentences"] = blk_sents

    # Fallback when Mode B didn't cross threshold on a single-`\n\n`-paragraph document and no Turnitin map locked it
    any_editable = any(s["lock_status"].startswith("EDITABLE_") for s in all_sent_records)
    n_coarse_paras = len(before_detect.get("paragraph_scores", []))
    if not any_editable and not t_sents and n_coarse_paras <= 1:
        unlocked_in_single = [s for s in all_sent_records if not s["explicit_user_lock"]]
        if unlocked_in_single:
            if not explicit_lock_hashes:
                # Short single paragraph & no locked sentences exclude it -> allow full editable rewrite
                for s in unlocked_in_single:
                    s["label"] = "MODE_B_RISK"
                    s["lock_status"] = "EDITABLE_MODE_B"
            else:
                # User explicitly locked some sentences in a single paragraph -> score the unlocked subset itself!
                unlocked_plain = " ".join(s["plain_text"] for s in unlocked_in_single)
                u_sc = score_passage(unlocked_plain, mode=mode, strip_latex=False)
                u_ais = u_sc["features"].get("aisigns_and_kobak", {})
                has_ai_tells = bool(
                    u_sc["p_risk"] >= threshold
                    or u_sc["features"]["paraphrase_spin"]["alert"]
                    or u_ais.get("kobak_hits")
                    or u_ais.get("didactic_opener_count", 0) > 0
                    or u_ais.get("superficial_ing_count", 0) > 0
                    or u_sc["features"]["paraphrase_spin"].get("quillbot_cleft_hits")
                    or s_key in {"enhanced", "maximum"}
                )
                if has_ai_tells:
                    for s in unlocked_in_single:
                        s["label"] = "PURPLE" if u_sc["features"]["paraphrase_spin"]["alert"] else "MODE_B_RISK"
                        s["lock_status"] = "EDITABLE_AI_PARAPHRASED" if u_sc["features"]["paraphrase_spin"]["alert"] else "EDITABLE_MODE_B"

    locks = build_clean_sentence_locks(all_sent_records)
    calib = load_calibrated_data()

    # Step 2 & 3: Build contiguous editable span packets & run closed-loop eradication
    span_counter = 0
    span_reports: list[dict[str, Any]] = []
    total_protected_tokens = 0
    protected_by_kind: Counter[str] = Counter()
    used_ordinals: set[int] = set()
    ord_lookup = {"firstly": 1, "secondly": 2, "thirdly": 3, "fourthly": 4, "fifthly": 5}

    rebuilt_chunks: list[str] = []
    # Keep per-block span replacement specs so we can assemble Draft 1 / Draft 2 / Draft 3 cleanly!
    block_assembly_plans: list[dict[str, Any]] = []
    for blk in para_blocks:
        if blk["is_sep"]:
            rebuilt_chunks.append(blk["text"])
            block_assembly_plans.append({"is_sep": True, "text": blk["text"]})
            continue

        usents = blk["sentences"]
        runs: list[tuple[int, int]] = []
        run_start: int | None = None
        for i, s in enumerate(usents):
            is_ed = s["lock_status"].startswith("EDITABLE_")
            if is_ed and run_start is None:
                run_start = i
            elif not is_ed and run_start is not None:
                runs.append((run_start, i - 1))
                run_start = None
        if run_start is not None:
            runs.append((run_start, len(usents) - 1))

        if not runs:
            verbatim = blk["lead_ws"] + blk["body"] + blk["trail_ws"]
            rebuilt_chunks.append(verbatim)
            block_assembly_plans.append({"is_sep": True, "text": verbatim})
            continue

        repl_by_start: dict[int, tuple[int, str]] = {}
        span_res_by_start: dict[int, tuple[int, dict[str, Any]]] = {}
        for start_i, end_i in runs:
            span_counter += 1
            span_id = f"SPAN_{span_counter:03d}"
            span_sents = usents[start_i : end_i + 1]
            raw_span = " ".join(s["raw_text"] for s in span_sents)
            plain_span = " ".join(s["plain_text"] for s in span_sents)

            before_sents = usents[max(0, start_i - 2) : start_i]
            after_sents = usents[end_i + 1 : min(len(usents), end_i + 3)]
            ctx_before = " ".join(s["plain_text"] for s in before_sents)
            ctx_after = " ".join(s["plain_text"] for s in after_sents)
            seam_nouns = _extract_canonical_seam_nouns(ctx_before, ctx_after)

            frozen = freeze_protected_tokens(
                raw_span,
                extra_protected_terms=merged_protected or None,
                freeze_numbers=True,
                freeze_terms=True,
            )
            total_protected_tokens += len(frozen["sentinel_map"])
            for k_kind, cnt in frozen["counts_by_kind"].items():
                protected_by_kind[k_kind] += cnt

            span_sc = score_passage(plain_span, mode="zero_ml", strip_latex=False)
            priority = (
                "AI_PARAPHRASED_PURPLE"
                if any(s["lock_status"] == "EDITABLE_AI_PARAPHRASED" for s in span_sents)
                else (
                    "SIMILARITY_MATCH"
                    if any(s["lock_status"] == "EDITABLE_SIMILARITY" for s in span_sents)
                    else ("TURNITIN_CYAN" if t_sents else "MODE_B_HIGH_RISK")
                )
            )

            pkt = {
                "span_id": span_id,
                "unit_id": blk["unit_id"],
                "priority_reason": priority,
                "context_before_locked_readonly": ctx_before,
                "context_after_locked_readonly": ctx_after,
                "canonical_seam_nouns": seam_nouns,
                "original_raw": raw_span,
                "original_plain": plain_span,
                "frozen_text": frozen["frozen_text"],
                "sentinel_map": frozen["sentinel_map"],
                "sentinel_counts": frozen["counts_by_kind"],
                "protected_terms": merged_protected,
                "baseline_p_risk": span_sc["p_risk"],
                "prescriptions": span_sc["prescriptions"],
                "target_bands": calib["target_bands"],
            }

            sp_res = _eradicate_span_packet(
                pkt,
                prov,
                readability=r_key,
                purpose=p_key,
                strength=s_key,
                voice_policy=voice_policy,
                target_score=target_score,
                candidates_per_pass=candidates_per_pass,
                max_passes=max_passes,
                document_enum_ledger={"used_discourse_ordinals": sorted(used_ordinals)},
                extra_protected_terms=merged_protected or None,
                mode=mode,
                hf_cache=hf_cache,
                python_ml=python_ml,
                return_drafts=n_drafts,
            )
            span_reports.append(sp_res)

            m_ord = re.match(r"^\s*(Firstly|Secondly|Thirdly|Fourthly|Fifthly)\b", sp_res["humanized_text"])
            if m_ord:
                used_ordinals.add(ord_lookup[m_ord.group(1).lower()])

            repl_by_start[start_i] = (end_i, sp_res["humanized_text"].strip())
            span_res_by_start[start_i] = (end_i, sp_res)

        rebuilt_parts: list[str] = []
        i = 0
        while i < len(usents):
            if i in repl_by_start:
                end_i, new_txt = repl_by_start[i]
                rebuilt_parts.append(new_txt)
                i = end_i + 1
            else:
                rebuilt_parts.append(usents[i]["raw_text"])
                i += 1
        rebuilt_chunks.append(blk["lead_ws"] + " ".join(rebuilt_parts) + blk["trail_ws"])
        block_assembly_plans.append({
            "is_sep": False,
            "lead_ws": blk["lead_ws"],
            "trail_ws": blk["trail_ws"],
            "usents": usents,
            "span_res_by_start": span_res_by_start,
        })

    humanized_text = "".join(rebuilt_chunks)

    # Step 4: Post-assembly verification (Mode B + SHA-256 locks + sentinel leakage + diff tokens)
    after_detect = detect_document(
        text=humanized_text,
        mode=mode,
        hf_cache=hf_cache,
        python_ml=python_ml,
        threshold=threshold,
    )
    unresolved_sentinels = (
        len(SENTINEL_RE.findall(humanized_text))
        + humanized_text.count("⟦")
        + humanized_text.count("⟧")
    )

    after_sents: list[dict[str, Any]] = []
    for p_chunk in [p for p in _split_document_blocks(humanized_text, is_tex=is_tex) if p.strip()]:
        p_s = p_chunk.strip()
        chunk_sents = [p_s] if ((not is_tex) and _is_standalone_heading_line(p_s)) else split_sentences(p_s, latex_aware=is_tex)
        for rs in chunk_sents:
            ps_txt = strip_latex_to_plain(rs) if is_tex else re.sub(r"\s+", " ", rs).strip()
            after_sents.append({
                "raw_sha256": sha256_text(rs),
                "canonical_sha256": canonical_sha256(ps_txt),
            })
    lock_check = verify_clean_sentence_locks({"sentences": after_sents}, locks, mode="raw")

    diff_tokens = compute_word_diff(raw, humanized_text)
    risk_delta = round(after_detect["score_0_100"] - before_detect["score_0_100"], 2)
    eradicated_count = sum(1 for sp in span_reports if sp["eradicated"])
    needs_review_count = sum(1 for sp in span_reports if sp["status"] == "needs_review")
    d1_d10_passed_count = sum(1 for sp in span_reports if sp["invariants_passed"])
    all_invariants_ok = (needs_review_count == 0) and (unresolved_sentinels == 0) and lock_check["ok"]

    # Step 5: Assemble Multi-Draft Retention (`drafts[]`, top 1..3 deduplicated ranked full-text drafts)
    raw_plain_doc = strip_latex_to_plain(raw) if is_tex else raw
    orig_wc_doc = max(1, len(raw_plain_doc.split()))

    def _assemble_draft_text(rank_idx: int) -> tuple[str, str]:
        if rank_idx == 0:
            strats = [sp.get("selected_strategy", "default") for sp in span_reports if sp.get("selected_strategy")]
            return humanized_text, (strats[0] if strats else "primary")
        parts: list[str] = []
        used_strats: list[str] = []
        for bp in block_assembly_plans:
            if bp["is_sep"]:
                parts.append(bp["text"])
                continue
            usents = bp["usents"]
            smap_start = bp["span_res_by_start"]
            p_out: list[str] = []
            i_u = 0
            while i_u < len(usents):
                if i_u in smap_start:
                    end_i, sp_res = smap_start[i_u]
                    cands = sp_res.get("top_candidates") or []
                    if rank_idx < len(cands):
                        chosen = cands[rank_idx]
                        p_out.append(str(chosen["restored_candidate"]).strip())
                        used_strats.append(str(chosen.get("strategy", f"draft_{rank_idx + 1}")))
                    else:
                        p_out.append(str(sp_res["humanized_text"]).strip())
                        used_strats.append(str(sp_res.get("selected_strategy", "primary")))
                    i_u = end_i + 1
                else:
                    p_out.append(usents[i_u]["raw_text"])
                    i_u += 1
            parts.append(bp["lead_ws"] + " ".join(p_out) + bp["trail_ws"])
        strat_lbl = used_strats[0] if used_strats else f"draft_{rank_idx + 1}"
        return "".join(parts), strat_lbl

    drafts: list[dict[str, Any]] = []
    seen_draft_texts: set[str] = set()
    for d_rank in range(n_drafts):
        d_text, d_strat = _assemble_draft_text(d_rank)
        if d_rank > 0 and d_text in seen_draft_texts:
            continue
        seen_draft_texts.add(d_text)
        if d_rank == 0:
            d_det = after_detect
            d_diff = diff_tokens
        else:
            d_det = detect_document(
                text=d_text,
                mode=mode,
                hf_cache=hf_cache,
                python_ml=python_ml,
                threshold=threshold,
            )
            d_diff = compute_word_diff(raw, d_text)
        d_plain = strip_latex_to_plain(d_text) if is_tex else d_text
        d_jacc = round(compute_trigram_jaccard(raw_plain_doc, d_plain), 4)
        d_wdelta = round(100.0 * (len(d_plain.split()) - orig_wc_doc) / orig_wc_doc, 2)
        d_sty = (d_det.get("stylometric_profile") or {}).get("stylometry", {})
        d_nat = _compute_locked_white_naturalness(d_sty, d_jacc, d_wdelta)
        d_idx = len(drafts)
        drafts.append({
            "draft_id": f"draft_{d_idx + 1}",
            "draft_index": d_idx,
            "label": f"Draft {d_idx + 1}",
            "strategy": d_strat,
            "text": d_text,
            "humanized_text": d_text,
            "diff_tokens": d_diff,
            "mode_b_score": d_det["score_0_100"],
            "after_score_0_100": d_det["score_0_100"],
            "risk_delta": round(d_det["score_0_100"] - before_detect["score_0_100"], 2),
            "verdict": d_det["verdict"],
            "spin_alert": bool(d_det.get("spin_alerts")),
            "d1_d10_passed": all_invariants_ok,
            "naturalness_score": d_nat,
            "trigram_jaccard": d_jacc,
            "word_delta_pct": d_wdelta,
        })

    preservation_report = {
        "all_invariants_passed": all_invariants_ok,
        "unresolved_sentinel_count": unresolved_sentinels,
        "protected_token_count": total_protected_tokens,
        "protected_tokens_by_kind": dict(protected_by_kind),
        "protected_terms": merged_protected,
        "locked_sentences_total": lock_check["total_locked"],
        "locked_sentences_verified": lock_check["verified_verbatim"],
        "locked_sentences_ok": lock_check["ok"],
        "d1_d10_passed_spans": d1_d10_passed_count,
        "needs_review_spans": needs_review_count,
        "before_spin_alerts": len(before_detect.get("spin_alerts", [])),
        "after_spin_alerts": len(after_detect.get("spin_alerts", [])),
    }

    return {
        "ok": True,
        "original_text": raw,
        "humanized_text": humanized_text,
        "provider": prov.name,
        "model": prov.model,
        "settings": settings_dict,
        "diff_tokens": diff_tokens,
        "drafts": drafts,
        "before_detect": before_detect,
        "after_detect": after_detect,
        "risk_delta": risk_delta,
        "eradicated_spans": eradicated_count,
        "total_flagged_spans": len(span_reports),
        "preservation_report": preservation_report,
        "spans": span_reports,
        "offline_proxy_disclaimer": OFFLINE_PROXY_DISCLAIMER,
    }


# ---------------------------------------------------------------------------
# Document-Level Atomic Multi-Format Humanizer (`.tex`, `.md`, `.txt`, `.docx`)
# ---------------------------------------------------------------------------

def humanize_document(
    source_path: str | Path,
    out_path: str | Path,
    *,
    turnitin_path: str | Path | None = None,
    receipt_path: str | Path | None = None,
    provider: str | BaseRewriteProvider = "deterministic_offline",
    model: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    readability: str = "university",
    purpose: str = "academic",
    strength: str = "enhanced",
    voice_policy: str = "third_person_strict",
    protected_terms: list[str] | None = None,
    extra_protected_terms: list[str] | None = None,
    mode: str = "zero_ml",
    threshold: float = 0.42,
    target_score: float = 35.0,
    candidates_per_pass: int = 2,
    max_passes: int = 2,
    hf_cache: str | Path | None = None,
    python_ml: str | Path | None = None,
) -> dict[str, Any]:
    """Atomically humanize a `.tex`, `.md`, `.txt`, or `.docx` file end-to-end with SHA-256 receipt."""
    src = Path(source_path)
    out = Path(out_path)
    if not src.is_file():
        raise FileNotFoundError(f"Source document not found: {src}")

    prov = (
        provider
        if isinstance(provider, BaseRewriteProvider)
        else create_provider(
            provider_name=str(provider),
            model=model,
            base_url=base_url,
            api_key=api_key,
        )
    )

    r_key = (readability or "university").strip().lower()
    p_key = (purpose or "academic").strip().lower()
    s_key = (strength or "enhanced").strip().lower()
    if r_key not in READABILITY_PRESETS:
        raise ValueError(f"Unsupported readability '{readability}'.")
    if p_key not in PURPOSE_PRESETS:
        raise ValueError(f"Unsupported purpose '{purpose}'.")
    if s_key not in STRENGTH_PRESETS:
        raise ValueError(f"Unsupported strength '{strength}'.")

    merged_protected = _merge_protected_terms(protected_terms, extra_protected_terms)
    effective_thr = 0.0 if (s_key == "maximum" and turnitin_path is None) else float(threshold)
    before_detect = detect_document(
        source_path=src,
        mode=mode,
        hf_cache=hf_cache,
        python_ml=python_ml,
        threshold=float(threshold),
    )

    plan = create_rewrite_plan(
        source_path=src,
        turnitin_path=turnitin_path,
        mode=mode,
        threshold=effective_thr,
        hf_cache=hf_cache,
        python_ml=python_ml,
        voice_policy=voice_policy,
        extra_protected_terms=merged_protected or None,
    )
    if plan.get("status") != "OK":
        return {
            "ok": False,
            "error_code": plan.get("error_code"),
            "message": plan.get("message", "Failed to create rewrite plan."),
            "source_path": str(src),
            "out_path": str(out),
            "plan": plan,
            "offline_proxy_disclaimer": OFFLINE_PROXY_DISCLAIMER,
        }

    packets = plan.get("packets", [])
    if not packets:
        # Zero flagged spans: copy source bytes atomically and emit valid receipt
        src_bytes = src.read_bytes()
        atomic_write_bytes(out, src_bytes)
        src_sha = sha256_bytes(src_bytes)
        after_doc = parse_document(out)
        lock_check = verify_clean_sentence_locks(after_doc, plan.get("locks", []), mode="raw")
        receipt = {
            "schema_version": "prose_humanizer_receipt_v1",
            "ok": lock_check["ok"],
            "engine_version": __version__,
            "applied_at_utc": datetime.now(timezone.utc).isoformat(),
            "source_path": str(src),
            "source_sha256": src_sha,
            "patched_path": str(out),
            "patched_sha256": src_sha,
            "document_format": plan.get("source_format"),
            "applied_span_count": 0,
            "applied_span_ids": [],
            "unresolved_sentinel_count": 0,
            "clean_sentence_lock_verification": lock_check,
            "structural_invariants_ok": True,
            "structural_diffs": [],
            "docx_patch_info": None,
        }
        if receipt_path is not None:
            atomic_write_json(receipt_path, receipt)
        return {
            "ok": receipt["ok"],
            "source_path": str(src),
            "out_path": str(out),
            "receipt_path": str(receipt_path) if receipt_path else None,
            "provider": prov.name,
            "model": prov.model,
            "settings": {
                "readability": r_key,
                "purpose": p_key,
                "strength": s_key,
                "voice_policy": voice_policy,
                "mode": mode,
                "threshold": float(threshold),
                "target_score": float(target_score),
                "candidates_per_pass": int(candidates_per_pass),
                "max_passes": int(max_passes),
                "provider_mode": getattr(prov, "mode", "llm"),
            },
            "before_detect": before_detect,
            "after_detect": before_detect,
            "risk_delta": 0.0,
            "eradicated_spans": 0,
            "total_flagged_spans": 0,
            "spans": [],
            "receipt": receipt,
            "offline_proxy_disclaimer": OFFLINE_PROXY_DISCLAIMER,
        }

    # Run closed-loop eradication on each planned span packet
    section_ledgers: dict[str, set[int]] = {}
    ord_lookup = {"firstly": 1, "secondly": 2, "thirdly": 3, "fourthly": 4, "fifthly": 5}
    span_reports: list[dict[str, Any]] = []
    candidates_for_verify: dict[str, list[str]] = {}

    for pkt in packets:
        sec = pkt.get("section", "Body")
        used_ords = section_ledgers.setdefault(sec, set())
        sp_res = _eradicate_span_packet(
            pkt,
            prov,
            readability=r_key,
            purpose=p_key,
            strength=s_key,
            voice_policy=voice_policy,
            target_score=target_score,
            candidates_per_pass=candidates_per_pass,
            max_passes=max_passes,
            document_enum_ledger={"used_discourse_ordinals": sorted(used_ords)},
            extra_protected_terms=merged_protected or None,
            mode=mode,
            hf_cache=hf_cache,
            python_ml=python_ml,
        )
        span_reports.append(sp_res)
        if sp_res["invariants_passed"] and sp_res["status"] not in ("needs_review", "kept_original_safer"):
            candidates_for_verify[pkt["span_id"]] = [sp_res["selected_frozen_text"]]
            m_ord = re.match(r"^\s*(Firstly|Secondly|Thirdly|Fourthly|Fifthly)\b", sp_res["humanized_text"])
            if m_ord:
                used_ords.add(ord_lookup[m_ord.group(1).lower()])

    verify_report = verify_plan_candidates(plan, candidates_for_verify, voice_policy=voice_policy)
    receipt = apply_verified_patches(
        source_path=src,
        plan=plan,
        verify_report=verify_report,
        out_path=out,
        receipt_path=receipt_path,
        allow_partial=True,
    )
    after_detect = detect_document(
        source_path=out,
        mode=mode,
        hf_cache=hf_cache,
        python_ml=python_ml,
        threshold=float(threshold),
    )

    eradicated_count = sum(1 for sp in span_reports if sp["eradicated"])
    risk_delta = round(after_detect["score_0_100"] - before_detect["score_0_100"], 2)

    return {
        "ok": bool(receipt.get("ok")),
        "source_path": str(src),
        "out_path": str(out),
        "receipt_path": str(receipt_path) if receipt_path else None,
        "provider": prov.name,
        "model": prov.model,
        "settings": {
            "readability": r_key,
            "purpose": p_key,
            "strength": s_key,
            "voice_policy": voice_policy,
            "mode": mode,
            "threshold": float(threshold),
            "target_score": float(target_score),
            "candidates_per_pass": int(candidates_per_pass),
            "max_passes": int(max_passes),
            "provider_mode": getattr(prov, "mode", "llm"),
        },
        "before_detect": before_detect,
        "after_detect": after_detect,
        "risk_delta": risk_delta,
        "eradicated_spans": eradicated_count,
        "total_flagged_spans": len(span_reports),
        "spans": span_reports,
        "receipt": receipt,
        "offline_proxy_disclaimer": OFFLINE_PROXY_DISCLAIMER,
    }


# ---------------------------------------------------------------------------
# Per-Sentence Targeted Rewriting (`rewrite_single_sentence`)
# ---------------------------------------------------------------------------

def _locate_sentences_with_offsets(full_text: str, is_tex: bool) -> list[dict[str, Any]]:
    """Split `full_text` into sentence records preserving exact `(char_start, char_end)` slices."""
    records: list[dict[str, Any]] = []
    cursor = 0
    idx = 0
    for chunk in re.split(r"(\n\s*\n+)", full_text):
        if not chunk:
            continue
        if not chunk.strip():
            cursor += len(chunk)
            continue
        sents = split_sentences(chunk, latex_aware=is_tex)
        if not sents:
            sents = [chunk.strip()]
        local_pos = 0
        for s in sents:
            s_clean = s.strip()
            if not s_clean:
                continue
            found = chunk.find(s_clean, local_pos)
            if found == -1:
                found = local_pos
            char_start = cursor + found
            char_end = char_start + len(s_clean)
            local_pos = found + len(s_clean)
            plain_s = strip_latex_to_plain(s_clean) if is_tex else re.sub(r"\s+", " ", s_clean).strip()
            records.append({
                "index": idx,
                "raw_text": s_clean,
                "plain_text": plain_s,
                "char_start": char_start,
                "char_end": char_end,
            })
            idx += 1
        cursor += len(chunk)
    return records


def rewrite_single_sentence(
    full_text: str,
    sentence_index: int | None = None,
    *,
    sentence_text: str | None = None,
    provider: str | BaseRewriteProvider = "deterministic_offline",
    model: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    readability: str = "university",
    purpose: str = "academic",
    strength: str = "enhanced",
    voice_policy: str = "third_person_strict",
    protected_terms: list[str] | None = None,
    extra_protected_terms: list[str] | None = None,
    locked_sentences: list[str] | None = None,
    mode: str = "zero_ml",
    hf_cache: str | Path | None = None,
    python_ml: str | Path | None = None,
    n_alternatives: int = 3,
) -> dict[str, Any]:
    """Rewrite ONLY one target sentence inside `full_text` with 1..3 verified alternatives,
    preserving 100% of surrounding text byte-for-byte."""
    raw = full_text or ""
    if not raw.strip():
        raise ValueError("Cannot rewrite sentence in empty text.")

    prov = (
        provider
        if isinstance(provider, BaseRewriteProvider)
        else create_provider(
            provider_name=str(provider),
            model=model,
            base_url=base_url,
            api_key=api_key,
        )
    )
    r_key = (readability or "university").strip().lower()
    p_key = (purpose or "academic").strip().lower()
    s_key = (strength or "enhanced").strip().lower()
    if r_key not in READABILITY_PRESETS:
        raise ValueError(f"Unsupported readability '{readability}'.")
    if p_key not in PURPOSE_PRESETS:
        raise ValueError(f"Unsupported purpose '{purpose}'.")
    if s_key not in STRENGTH_PRESETS:
        raise ValueError(f"Unsupported strength '{strength}'.")

    merged_protected = _merge_protected_terms(protected_terms, extra_protected_terms)
    is_tex = _is_latex_text(raw)
    sent_recs = _locate_sentences_with_offsets(raw, is_tex=is_tex)
    if not sent_recs:
        raise ValueError("No sentences found in input text.")

    target_rec: dict[str, Any] | None = None
    if sentence_index is not None:
        s_idx = int(sentence_index)
        if 0 <= s_idx < len(sent_recs):
            target_rec = sent_recs[s_idx]
        else:
            raise IndexError(f"sentence_index {s_idx} out of range (0..{len(sent_recs) - 1}).")
    elif sentence_text:
        target_hash = canonical_sha256(strip_latex_to_plain(sentence_text) if is_tex else sentence_text)
        for rec in sent_recs:
            if canonical_sha256(rec["plain_text"]) == target_hash or rec["raw_text"] == sentence_text.strip():
                target_rec = rec
                break
        if target_rec is None:
            # Fuzzy fallback for minor whitespace differences
            best_ratio = 0.0
            q_low = re.sub(r"\s+", " ", sentence_text.lower()).strip()
            for rec in sent_recs:
                ratio = difflib.SequenceMatcher(None, q_low, rec["plain_text"].lower(), autojunk=False).ratio()
                if ratio > best_ratio:
                    best_ratio = ratio
                    target_rec = rec if ratio >= 0.72 else target_rec
    if target_rec is None:
        raise ValueError("Specify a valid `sentence_index` or matching `sentence_text`.")

    t_idx = target_rec["index"]
    orig_sent = target_rec["raw_text"]
    orig_plain = target_rec["plain_text"]

    # Honor explicit sentence locks strictly!
    lock_hashes = _build_locked_hash_set(locked_sentences)
    if canonical_sha256(orig_plain) in lock_hashes or canonical_sha256(orig_sent) in lock_hashes:
        return {
            "ok": False,
            "locked": True,
            "error": "Target sentence is explicitly locked (SHA-256) and cannot be modified.",
            "sentence_index": t_idx,
            "original_sentence": orig_sent,
            "alternatives": [],
            "updated_text": raw,
            "updated_text_for_top": raw,
        }

    ctx_before = " ".join(r["plain_text"] for r in sent_recs[max(0, t_idx - 2) : t_idx])
    ctx_after = " ".join(r["plain_text"] for r in sent_recs[t_idx + 1 : min(len(sent_recs), t_idx + 3)])
    seam_nouns = _extract_canonical_seam_nouns(ctx_before, ctx_after)

    frozen = freeze_protected_tokens(
        orig_sent,
        extra_protected_terms=merged_protected or None,
        freeze_numbers=True,
        freeze_terms=True,
    )
    calib = load_calibrated_data()
    seam_orig_plain = " ".join(p for p in (ctx_before, orig_plain, ctx_after) if p)
    before_sc = score_passage(seam_orig_plain, mode="zero_ml", strip_latex=False)
    before_score = before_sc["score_0_100"]

    pkt = {
        "span_id": f"SENT_{t_idx + 1:03d}",
        "unit_id": "U001",
        "priority_reason": "TARGETED_SINGLE_SENTENCE",
        "context_before_locked_readonly": ctx_before,
        "context_after_locked_readonly": ctx_after,
        "canonical_seam_nouns": seam_nouns,
        "original_raw": orig_sent,
        "original_plain": orig_plain,
        "frozen_text": frozen["frozen_text"],
        "sentinel_map": frozen["sentinel_map"],
        "sentinel_counts": frozen["counts_by_kind"],
        "protected_terms": merged_protected,
        "baseline_p_risk": before_sc["p_risk"],
        "prescriptions": before_sc["prescriptions"],
        "target_bands": calib["target_bands"],
    }

    target_n = max(1, min(5, int(n_alternatives)))
    sys_p, usr_p = build_span_prompts(
        pkt,
        readability=r_key,
        purpose=p_key,
        strength=s_key,
        voice_policy=voice_policy,
    )
    s_cfg = STRENGTH_PRESETS[s_key]
    temp = float(s_cfg["temperature"])

    cand_entries: list[tuple[str, str]] = []
    if isinstance(prov, DeterministicOfflineProvider):
        raw_meta = prov.rewrite_span(
            frozen["frozen_text"],
            sys_p,
            usr_p,
            temperature=temp,
            n=max(3, target_n),
            readability=r_key,
            purpose=p_key,
            strength=s_key,
            voice_policy=voice_policy,
            sentinel_map=frozen["sentinel_map"],
            prescriptions=pkt["prescriptions"],
            return_metadata=True,
        )
        for idx_c, item in enumerate(raw_meta):
            if isinstance(item, dict):
                cand_entries.append((str(item["text"]).strip(), str(item.get("strategy", f"alt_{idx_c + 1}"))))
            else:
                cand_entries.append((str(item).strip(), f"alt_{idx_c + 1}"))
    else:
        raw_cands = prov.rewrite_span(
            frozen["frozen_text"],
            sys_p,
            usr_p,
            temperature=temp,
            n=max(3, target_n),
        )
        for idx_c, c_txt in enumerate(raw_cands):
            if isinstance(c_txt, str) and c_txt.strip():
                cand_entries.append((c_txt.strip(), f"alt_{idx_c + 1}"))

    evaluated: list[dict[str, Any]] = []
    seen_texts: set[str] = set()
    for c_frozen, strat in cand_entries:
        if not c_frozen:
            continue
        ev = _evaluate_candidate(
            orig_sent,
            c_frozen,
            frozen["sentinel_map"],
            voice_policy=voice_policy,
            context_before=ctx_before,
            context_after=ctx_after,
            extra_protected_terms=merged_protected or None,
            mode="zero_ml",
            strategy=strat,
        )
        if not ev["passed"]:
            continue
        rest = ev["restored_candidate"].strip()
        if rest in seen_texts:
            continue
        seen_texts.add(rest)
        evaluated.append(ev)

    # Optional batched hybrid re-ranking when mode == "hybrid"
    if mode == "hybrid" and evaluated:
        nr = score_texts_neural([e["restored_plain"] for e in evaluated], hf_cache=hf_cache, python_ml=python_ml)
        if nr.get("available") and len(nr.get("features", [])) == len(evaluated):
            evaluated = [
                _evaluate_candidate(
                    orig_sent,
                    e["frozen_candidate"],
                    frozen["sentinel_map"],
                    voice_policy=voice_policy,
                    context_before=ctx_before,
                    context_after=ctx_after,
                    extra_protected_terms=merged_protected or None,
                    mode="hybrid",
                    neural_features=nf,
                    strategy=e["strategy"],
                )
                for e, nf in zip(evaluated, nr["features"])
            ]

    evaluated.sort(key=lambda e: e["rank_score"], reverse=True)
    cs, ce = target_rec["char_start"], target_rec["char_end"]

    alternatives: list[dict[str, Any]] = []
    for idx_a, ev in enumerate(evaluated[:target_n], start=1):
        cand_txt = ev["restored_candidate"].strip()
        seam_cand = (ev.get("mode_b_delta") or {}).get("candidate_p_risk", ev["after_p_risk"])
        after_sc = round(float(seam_cand) * 100.0, 2)
        delta = round(after_sc - before_score, 2)
        spliced = raw[:cs] + cand_txt + raw[ce:]
        alternatives.append({
            "id": f"alt_{idx_a}",
            "strategy": ev["strategy"],
            "text": cand_txt,
            "diff_tokens": compute_word_diff(orig_sent, cand_txt),
            "after_score_0_100": after_sc,
            "mode_b_delta": delta,
            "risk_delta": delta,
            "d1_d10_passed": True,
            "trigram_jaccard": ev["trigram_jaccard_vs_original"],
            "naturalness_score": ev["naturalness_score"],
            "updated_text": spliced,
        })

    top_updated = alternatives[0]["updated_text"] if alternatives else raw
    return {
        "ok": True,
        "sentence_index": t_idx,
        "total_sentences": len(sent_recs),
        "original_sentence": orig_sent,
        "before_score_0_100": round(before_score, 2),
        "protected_terms": merged_protected,
        "alternatives": alternatives,
        "updated_text": top_updated,
        "updated_text_for_top": top_updated,
        "offline_proxy_disclaimer": OFFLINE_PROXY_DISCLAIMER,
    }


# ---------------------------------------------------------------------------
# Zero-API Agent-Handoff Mode (`prepare_handoff_packet` & `verify_handoff_output`)
# ---------------------------------------------------------------------------

def prepare_handoff_packet(
    text: str,
    *,
    readability: str = "university",
    purpose: str = "academic",
    strength: str = "enhanced",
    voice_policy: str = "third_person_strict",
    protected_terms: list[str] | None = None,
    extra_protected_terms: list[str] | None = None,
    locked_sentences: list[str] | None = None,
    turnitin_map: dict[str, Any] | None = None,
    mode: str = "zero_ml",
    threshold: float = 0.42,
) -> dict[str, Any]:
    """Freeze protected tokens, lock clean sentences with SHA-256, and assemble a copy-paste
    calibrated prompt packet for ANY external chat LLM (zero API key required!)."""
    r_key = (readability or "university").strip().lower()
    p_key = (purpose or "academic").strip().lower()
    s_key = (strength or "enhanced").strip().lower()
    if r_key not in READABILITY_PRESETS:
        raise ValueError(f"Unsupported readability '{readability}'.")
    if p_key not in PURPOSE_PRESETS:
        raise ValueError(f"Unsupported purpose '{purpose}'.")
    if s_key not in STRENGTH_PRESETS:
        raise ValueError(f"Unsupported strength '{strength}'.")

    raw = text or ""
    if not raw.strip():
        raise ValueError("Input text cannot be empty for Agent-Handoff preparation.")

    merged_protected = _merge_protected_terms(protected_terms, extra_protected_terms)
    is_tex = _is_latex_text(raw)
    before_detect = detect_document(text=raw, mode=mode, threshold=threshold)
    para_score_map = {p["unit_id"]: p for p in before_detect.get("paragraph_scores", [])}
    explicit_lock_hashes = _build_locked_hash_set(locked_sentences)

    t_sents: list[dict[str, Any]] = []
    t_hash_map: dict[str, dict[str, Any]] = {}
    if isinstance(turnitin_map, dict):
        t_sents = (
            (turnitin_map.get("source_alignment") or {}).get("sentences")
            or turnitin_map.get("sentences")
            or []
        )
        for ts in t_sents:
            pt = str(ts.get("plain_text") or ts.get("raw_text") or "")
            if pt.strip():
                t_hash_map[canonical_sha256(pt)] = ts

    raw_chunks = _split_document_blocks_with_parent(raw, is_tex=is_tex)
    para_blocks: list[dict[str, Any]] = []
    all_sent_records: list[dict[str, Any]] = []
    para_idx = 0
    sid_counter = 0

    for chunk, parent_uid in raw_chunks:
        if not chunk.strip():
            para_blocks.append({"is_sep": True, "text": chunk})
            continue
        para_idx += 1
        uid = f"U{para_idx:03d}"
        m_ws = re.match(r"^(\s*)([\s\S]*?)(\s*)$", chunk)
        lead_ws, body, trail_ws = m_ws.groups() if m_ws else ("", chunk, "")
        is_heading = (not is_tex) and _is_standalone_heading_line(body)
        is_latex_struct = is_tex and _is_latex_structural_only(body)
        is_struct_block = is_heading or is_latex_struct
        sents_raw = [body] if is_struct_block else (split_sentences(body, latex_aware=is_tex) or [body])
        ps = para_score_map.get(parent_uid or uid)
        p_risk = float(ps["p_risk"]) if ps else 0.0
        p_spin = bool(ps["spin_alert"]) if ps else False

        blk_sents: list[dict[str, Any]] = []
        for idx_in_u, raw_s in enumerate(sents_raw):
            sid_counter += 1
            plain_s = strip_latex_to_plain(raw_s) if is_tex else re.sub(r"\s+", " ", raw_s).strip()
            canon_h = canonical_sha256(plain_s)
            raw_h = sha256_text(raw_s)
            is_sent_struct = is_struct_block or (is_tex and _is_latex_structural_only(raw_s))
            is_exp_lock = is_sent_struct or canon_h in explicit_lock_hashes or canonical_sha256(raw_s) in explicit_lock_hashes

            if is_exp_lock:
                label, lock_status = "WHITE", "LOCKED_CLEAN"
            elif t_sents:
                matched = _match_turnitin_label(plain_s, t_sents, t_hash_map)
                if matched is not None:
                    m_lbl = str(matched.get("label", "WHITE")).upper()
                    m_st = str(matched.get("lock_status", ""))
                    if m_st.startswith("LOCKED_") or m_lbl == "WHITE":
                        label, lock_status = "WHITE", "LOCKED_CLEAN"
                    elif m_lbl == "PURPLE" or m_st == "EDITABLE_AI_PARAPHRASED":
                        label, lock_status = "PURPLE", "EDITABLE_AI_PARAPHRASED"
                    elif m_lbl == "SIMILARITY" or m_st == "EDITABLE_SIMILARITY":
                        label, lock_status = "SIMILARITY", "EDITABLE_SIMILARITY"
                    else:
                        label, lock_status = "CYAN", "EDITABLE_AI_GENERATED"
                else:
                    label, lock_status = ("MODE_B_RISK", "EDITABLE_MODE_B") if (p_risk >= threshold or p_spin) else ("WHITE", "LOCKED_CLEAN")
            elif s_key == "maximum" or p_spin or p_risk >= threshold:
                label, lock_status = ("PURPLE", "EDITABLE_AI_PARAPHRASED") if p_spin else ("MODE_B_RISK", "EDITABLE_MODE_B")
            else:
                label, lock_status = "WHITE", "LOCKED_CLEAN"

            rec = {
                "sentence_id": f"S{sid_counter:04d}",
                "unit_id": uid,
                "section": "Body",
                "sentence_index_in_unit": idx_in_u,
                "raw_text": raw_s,
                "plain_text": plain_s,
                "raw_sha256": raw_h,
                "canonical_sha256": canon_h,
                "label": label,
                "lock_status": lock_status,
                "explicit_user_lock": is_exp_lock,
            }
            blk_sents.append(rec)
            all_sent_records.append(rec)
        para_blocks.append({
            "is_sep": False,
            "unit_id": uid,
            "lead_ws": lead_ws,
            "trail_ws": trail_ws,
            "body": body,
            "sentences": blk_sents,
        })

    # If no spans crossed threshold (and user did not lock everything via Turnitin), make all unlocked sentences editable!
    if not any(s["lock_status"].startswith("EDITABLE_") for s in all_sent_records) and not t_sents:
        for s in all_sent_records:
            if not s["explicit_user_lock"]:
                s["label"] = "MODE_B_RISK"
                s["lock_status"] = "EDITABLE_MODE_B"

    locks = build_clean_sentence_locks(all_sent_records)
    calib = load_calibrated_data()

    span_packets: list[dict[str, Any]] = []
    combined_sentinel_map: dict[str, str] = {}
    sentinel_map_by_span: dict[str, dict[str, str]] = {}
    span_counter = 0
    serializable_blocks: list[dict[str, Any]] = []

    for blk in para_blocks:
        if blk["is_sep"]:
            serializable_blocks.append({"is_sep": True, "text": blk["text"]})
            continue
        usents = blk["sentences"]
        runs: list[tuple[int, int]] = []
        run_start: int | None = None
        for i, s in enumerate(usents):
            is_ed = s["lock_status"].startswith("EDITABLE_")
            if is_ed and run_start is None:
                run_start = i
            elif not is_ed and run_start is not None:
                runs.append((run_start, i - 1))
                run_start = None
        if run_start is not None:
            runs.append((run_start, len(usents) - 1))

        block_span_slots: list[dict[str, Any]] = []
        for start_i, end_i in runs:
            span_counter += 1
            span_id = f"SPAN_{span_counter:03d}"
            span_sents = usents[start_i : end_i + 1]
            raw_span = " ".join(s["raw_text"] for s in span_sents)
            plain_span = " ".join(s["plain_text"] for s in span_sents)
            ctx_before = " ".join(s["plain_text"] for s in usents[max(0, start_i - 2) : start_i])
            ctx_after = " ".join(s["plain_text"] for s in usents[end_i + 1 : min(len(usents), end_i + 3)])
            seam_nouns = _extract_canonical_seam_nouns(ctx_before, ctx_after)
            frozen = freeze_protected_tokens(
                raw_span,
                extra_protected_terms=merged_protected or None,
                freeze_numbers=True,
                freeze_terms=True,
            )
            span_sc = score_passage(plain_span, mode="zero_ml", strip_latex=False)
            pkt = {
                "span_id": span_id,
                "unit_id": blk["unit_id"],
                "priority_reason": "AGENT_HANDOFF",
                "original_raw": raw_span,
                "original_plain": plain_span,
                "frozen_text": frozen["frozen_text"],
                "sentinel_map": frozen["sentinel_map"],
                "sentinel_counts": frozen["counts_by_kind"],
                "context_before_locked_readonly": ctx_before,
                "context_after_locked_readonly": ctx_after,
                "canonical_seam_nouns": seam_nouns,
                "protected_terms": merged_protected,
                "baseline_p_risk": span_sc["p_risk"],
                "prescriptions": span_sc["prescriptions"],
                "target_bands": calib["target_bands"],
            }
            span_packets.append(pkt)
            sentinel_map_by_span[span_id] = dict(frozen["sentinel_map"])
            for sk, sv in frozen["sentinel_map"].items():
                combined_sentinel_map[f"{span_id}:{sk}" if len(runs) > 1 or span_counter > 1 else sk] = sv
            block_span_slots.append({"start_i": start_i, "end_i": end_i, "span_id": span_id})

        serializable_blocks.append({
            "is_sep": False,
            "unit_id": blk["unit_id"],
            "lead_ws": blk["lead_ws"],
            "trail_ws": blk["trail_ws"],
            "raw_sentences": [s["raw_text"] for s in usents],
            "span_slots": block_span_slots,
        })

    # If single span, keep sentinel_map flat (`⟦TERM_001⟧ -> value`); if multi-span, map cleanly
    if len(span_packets) == 1:
        top_sentinel_map = dict(span_packets[0]["sentinel_map"])
        top_frozen_text = span_packets[0]["frozen_text"]
        sys_p, usr_p = build_span_prompts(
            span_packets[0],
            readability=r_key,
            purpose=p_key,
            strength=s_key,
            voice_policy=voice_policy,
        )
        ready_prompt = (
            f"{sys_p}\n\n"
            f"---\n"
            f"{usr_p}\n"
        )
    else:
        top_sentinel_map = combined_sentinel_map
        top_frozen_text = "\n\n".join(
            f"<<<{p['span_id']}>>>\n{p['frozen_text']}\n<<<END_{p['span_id']}>>>"
            for p in span_packets
        )
        sys_p = ""
        usr_blocks: list[str] = []
        for pkt in span_packets:
            sp_sys, sp_usr = build_span_prompts(
                pkt,
                readability=r_key,
                purpose=p_key,
                strength=s_key,
                voice_policy=voice_policy,
            )
            if not sys_p:
                sys_p = sp_sys
            usr_blocks.append(
                f"<<<{pkt['span_id']}>>>\n"
                f"{sp_usr}\n"
                f"<<<END_{pkt['span_id']}>>>"
            )
        usr_p = (
            "Rewrite EACH span below independently and return EVERY span wrapped in its exact "
            "`<<<SPAN_NNN>>> ... <<<END_SPAN_NNN>>>` markers. Keep EVERY `⟦...⟧` sentinel verbatim!\n\n"
            + "\n\n".join(usr_blocks)
        )
        ready_prompt = f"{sys_p}\n\n---\n{usr_p}\n"

    packet_id = f"handoff_{uuid.uuid4().hex[:12]}"
    locked_raw_list = [s["raw_text"] for s in all_sent_records if s["lock_status"].startswith("LOCKED_")]
    total_tokens = sum(len(p["sentinel_map"]) for p in span_packets)

    return {
        "ok": True,
        "packet_id": packet_id,
        "handoff_id": packet_id,
        "original_text": raw,
        "is_tex": is_tex,
        "frozen_text": top_frozen_text,
        "sentinel_map": top_sentinel_map,
        "sentinel_map_by_span": sentinel_map_by_span,
        "spans": span_packets,
        "blocks": serializable_blocks,
        "locked_sentences": locked_raw_list,
        "locks": locks,
        "protected_terms": merged_protected,
        "settings": {
            "readability": r_key,
            "purpose": p_key,
            "strength": s_key,
            "voice_policy": voice_policy,
            "mode": mode,
            "threshold": float(threshold),
            "protected_terms": merged_protected,
        },
        "system_prompt": sys_p,
        "user_prompt": usr_p,
        "ready_to_paste_prompt": ready_prompt,
        "prompt_text": ready_prompt,
        "before_detect": before_detect,
        "frozen_span_count": len(span_packets),
        "locked_sentence_count": len(locks),
        "protected_token_count": total_tokens,
        "offline_proxy_disclaimer": OFFLINE_PROXY_DISCLAIMER,
    }


def verify_handoff_output(
    packet: dict[str, Any],
    llm_response_text: str,
) -> dict[str, Any]:
    """Restore sentinels from pasted external LLM output, run D1-D10 + SHA-256 lock verification,
    and return a full `humanize_text`-compatible verification & diff envelope (fail-closed per span!)."""
    if not isinstance(packet, dict) or not packet.get("original_text"):
        raise ValueError("Invalid Agent-Handoff packet: missing `original_text`.")

    raw = str(packet["original_text"])
    is_tex = bool(packet.get("is_tex", _is_latex_text(raw)))
    settings = dict(packet.get("settings") or {})
    voice_policy = str(settings.get("voice_policy", "third_person_strict"))
    mode = str(settings.get("mode", "zero_ml"))
    threshold = float(settings.get("threshold", 0.42))
    protected_terms = list(packet.get("protected_terms") or settings.get("protected_terms") or [])
    span_packets = list(packet.get("spans") or [])
    blocks = list(packet.get("blocks") or [])
    locks = list(packet.get("locks") or [])
    before_detect = packet.get("before_detect") or detect_document(text=raw, mode=mode, threshold=threshold)

    cleaned_reply = _clean_llm_candidate(llm_response_text or "")

    # Parse multi-span `<<<SPAN_NNN>>> ... <<<END_SPAN_NNN>>>` blocks or single-span body
    parsed_by_span: dict[str, str] = {}
    tag_re = re.compile(r"<<<(SPAN_\d{3})>>>\s*([\s\S]*?)\s*<<<END_\1>>>")
    for m in tag_re.finditer(cleaned_reply):
        parsed_by_span[m.group(1)] = _clean_llm_candidate(m.group(2))

    if not parsed_by_span and len(span_packets) == 1:
        parsed_by_span[span_packets[0]["span_id"]] = cleaned_reply
    elif not parsed_by_span and len(span_packets) > 1:
        # Fallback: split by paragraph breaks if count matches exact span count
        reply_paras = [p.strip() for p in re.split(r"\n\s*\n+", cleaned_reply) if p.strip()]
        if len(reply_paras) == len(span_packets):
            for pkt, rp in zip(span_packets, reply_paras):
                parsed_by_span[pkt["span_id"]] = rp

    span_reports: list[dict[str, Any]] = []
    verified_text_by_span: dict[str, str] = {}
    total_protected_tokens = 0
    protected_by_kind: Counter[str] = Counter()

    for pkt in span_packets:
        sid = pkt["span_id"]
        raw_span = pkt["original_raw"]
        plain_span = pkt["original_plain"]
        smap = pkt.get("sentinel_map") or {}
        total_protected_tokens += len(smap)
        for k_kind, cnt in (pkt.get("sentinel_counts") or {}).items():
            protected_by_kind[k_kind] += cnt

        before_sc = score_passage(plain_span, mode="zero_ml", strip_latex=False)
        before_score = before_sc["score_0_100"]
        before_spin = bool(before_sc["features"]["paraphrase_spin"]["alert"])

        cand_frozen = parsed_by_span.get(sid, "").strip()
        if not cand_frozen:
            verified_text_by_span[sid] = raw_span
            span_reports.append({
                "span_id": sid,
                "unit_id": pkt.get("unit_id", "U001"),
                "priority_reason": "AGENT_HANDOFF",
                "status": "needs_review",
                "eradicated": False,
                "invariants_passed": False,
                "passes_used": 1,
                "before_score_0_100": round(before_score, 2),
                "after_score_0_100": round(before_score, 2),
                "risk_delta": 0.0,
                "before_spin_alert": before_spin,
                "after_spin_alert": before_spin,
                "protected_token_count": len(smap),
                "sentinel_counts": pkt.get("sentinel_counts", {}),
                "trigram_jaccard_vs_original": 1.0,
                "word_delta_pct": 0.0,
                "original_text": raw_span,
                "humanized_text": raw_span,
                "selected_frozen_text": pkt.get("frozen_text", ""),
                "violations_summary": ["D1:MISSING_HANDOFF_SPAN_OUTPUT"],
                "violations": [{
                    "code": "D1",
                    "rule": "MISSING_HANDOFF_SPAN_OUTPUT",
                    "severity": "critical",
                    "message": f"Missing output block for {sid} in pasted LLM response.",
                }],
            })
            continue

        ev = _evaluate_candidate(
            raw_span,
            cand_frozen,
            smap,
            voice_policy=voice_policy,
            context_before=pkt.get("context_before_locked_readonly", ""),
            context_after=pkt.get("context_after_locked_readonly", ""),
            extra_protected_terms=protected_terms or None,
            mode="zero_ml",
            strategy="agent_handoff",
        )
        if ev["passed"]:
            final_txt = ev["restored_candidate"]
            verified_text_by_span[sid] = final_txt
            after_sc = ev["after_score_0_100"]
            after_spin = ev["after_spin_alert"]
            changed = final_txt.strip() != raw_span.strip()
            eradicated = (after_sc <= 35.0) and (not after_spin) and changed
            status = "eradicated" if eradicated else ("improved" if changed else "unchanged")
            span_reports.append({
                "span_id": sid,
                "unit_id": pkt.get("unit_id", "U001"),
                "priority_reason": "AGENT_HANDOFF",
                "status": status,
                "eradicated": eradicated,
                "invariants_passed": True,
                "passes_used": 1,
                "before_score_0_100": round(before_score, 2),
                "after_score_0_100": round(after_sc, 2),
                "risk_delta": round(after_sc - before_score, 2),
                "before_spin_alert": before_spin,
                "after_spin_alert": after_spin,
                "protected_token_count": len(smap),
                "sentinel_counts": pkt.get("sentinel_counts", {}),
                "trigram_jaccard_vs_original": ev["trigram_jaccard_vs_original"],
                "word_delta_pct": ev["word_delta_pct"],
                "original_text": raw_span,
                "humanized_text": final_txt,
                "selected_frozen_text": cand_frozen,
                "violations_summary": [f"{v['code']}:{v['rule']}" for v in ev["violations"]],
                "violations": ev["violations"],
            })
        else:
            # Fail closed: keep original span untouched and expose exact D1-D10 violations!
            verified_text_by_span[sid] = raw_span
            span_reports.append({
                "span_id": sid,
                "unit_id": pkt.get("unit_id", "U001"),
                "priority_reason": "AGENT_HANDOFF",
                "status": "needs_review",
                "eradicated": False,
                "invariants_passed": False,
                "passes_used": 1,
                "before_score_0_100": round(before_score, 2),
                "after_score_0_100": round(before_score, 2),
                "risk_delta": 0.0,
                "before_spin_alert": before_spin,
                "after_spin_alert": before_spin,
                "protected_token_count": len(smap),
                "sentinel_counts": pkt.get("sentinel_counts", {}),
                "trigram_jaccard_vs_original": 1.0,
                "word_delta_pct": 0.0,
                "original_text": raw_span,
                "humanized_text": raw_span,
                "selected_frozen_text": pkt.get("frozen_text", ""),
                "violations_summary": sorted({
                    f"{v['code']}:{v['rule']}"
                    for v in ev["violations"]
                    if v["severity"] in ("critical", "high")
                }),
                "violations": ev["violations"],
            })

    # Reassemble full text preserving every LOCKED sentence and paragraph separator verbatim
    rebuilt_chunks: list[str] = []
    if blocks:
        for blk in blocks:
            if blk.get("is_sep"):
                rebuilt_chunks.append(blk["text"])
                continue
            raw_sents = blk.get("raw_sentences") or []
            slot_by_start = {sl["start_i"]: (sl["end_i"], sl["span_id"]) for sl in blk.get("span_slots") or []}
            parts: list[str] = []
            i = 0
            while i < len(raw_sents):
                if i in slot_by_start:
                    end_i, sid = slot_by_start[i]
                    parts.append(verified_text_by_span.get(sid, " ".join(raw_sents[i : end_i + 1])).strip())
                    i = end_i + 1
                else:
                    parts.append(raw_sents[i])
                    i += 1
            rebuilt_chunks.append(blk.get("lead_ws", "") + " ".join(parts) + blk.get("trail_ws", ""))
        humanized_text = "".join(rebuilt_chunks)
    else:
        humanized_text = verified_text_by_span.get(span_packets[0]["span_id"], raw) if span_packets else raw

    after_detect = detect_document(text=humanized_text, mode=mode, threshold=threshold)
    unresolved_sentinels = (
        len(SENTINEL_RE.findall(humanized_text))
        + humanized_text.count("⟦")
        + humanized_text.count("⟧")
    )

    after_sents: list[dict[str, Any]] = []
    for p_chunk in [p for p in _split_document_blocks(humanized_text, is_tex=is_tex) if p.strip()]:
        p_s = p_chunk.strip()
        chunk_sents = (
            [p_s]
            if (((not is_tex) and _is_standalone_heading_line(p_s)) or (is_tex and _is_latex_structural_only(p_s)))
            else (split_sentences(p_s, latex_aware=is_tex) or [p_s])
        )
        for rs in chunk_sents:
            ps_txt = strip_latex_to_plain(rs) if is_tex else re.sub(r"\s+", " ", rs).strip()
            after_sents.append({
                "raw_sha256": sha256_text(rs),
                "canonical_sha256": canonical_sha256(ps_txt),
            })
    lock_check = verify_clean_sentence_locks({"sentences": after_sents}, locks, mode="raw")

    needs_review_count = sum(1 for sp in span_reports if sp["status"] == "needs_review")
    d1_d10_passed_count = sum(1 for sp in span_reports if sp["invariants_passed"])
    eradicated_count = sum(1 for sp in span_reports if sp["eradicated"])
    all_invariants_ok = (needs_review_count == 0) and (unresolved_sentinels == 0) and lock_check["ok"]
    diff_tokens = compute_word_diff(raw, humanized_text)
    risk_delta = round(after_detect["score_0_100"] - before_detect["score_0_100"], 2)

    preservation_report = {
        "all_invariants_passed": all_invariants_ok,
        "unresolved_sentinel_count": unresolved_sentinels,
        "protected_token_count": total_protected_tokens,
        "protected_tokens_by_kind": dict(protected_by_kind),
        "protected_terms": protected_terms,
        "locked_sentences_total": lock_check["total_locked"],
        "locked_sentences_verified": lock_check["verified_verbatim"],
        "locked_sentences_ok": lock_check["ok"],
        "d1_d10_passed_spans": d1_d10_passed_count,
        "needs_review_spans": needs_review_count,
        "before_spin_alerts": len(before_detect.get("spin_alerts", [])),
        "after_spin_alerts": len(after_detect.get("spin_alerts", [])),
    }

    return {
        "ok": all_invariants_ok,
        "packet_id": packet.get("packet_id") or packet.get("handoff_id"),
        "original_text": raw,
        "humanized_text": humanized_text,
        "provider": "agent_handoff",
        "model": "external_llm_verified",
        "settings": settings,
        "diff_tokens": diff_tokens,
        "before_detect": before_detect,
        "after_detect": after_detect,
        "risk_delta": risk_delta,
        "eradicated_spans": eradicated_count,
        "total_flagged_spans": len(span_reports),
        "preservation_report": preservation_report,
        "spans": span_reports,
        "offline_proxy_disclaimer": OFFLINE_PROXY_DISCLAIMER,
    }


__all__ = [
    "READABILITY_PRESETS",
    "PURPOSE_PRESETS",
    "STRENGTH_PRESETS",
    "compute_word_diff",
    "build_span_prompts",
    "humanize_text",
    "humanize_document",
    "rewrite_single_sentence",
    "prepare_handoff_packet",
    "verify_handoff_output",
]
