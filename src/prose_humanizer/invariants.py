"""10-Layer D1-D10 Deterministic Invariant & Anti-Walter Defect Gate.

Eliminates all 10 commercial-humanizer defect classes (D1-D10 across 90 audited academic spans):
  - D1 : LaTeX / citation / cross-ref / math markup & frozen sentinel bijection/order
  - D2 : Title-Case eruption (`>=2` spurious mid-sentence caps) & D2b lowercase collapse
  - D3 : Protected acronym, clinical standard (`TRIPOD+AI`, `CLAIM 2024`, `MINIMAR`, `DECIDE-AI`,
         `DICOM-SR`, `HL7 FHIR`, `CONSORT-AI`, `T1Gd`, `ibm_kingston`) & technical compound lock
  - D4 : Numeric hallucination, silent digit transposition (`0.0656 -> 0.0665`), dropped numbers,
         inequality/formula flips (`<0.98 -> >.98`, `<= 10^-10`, `tanh`, `±0.13`), unit (`pp` vs `%`)
         & multiplier (`fourfold` vs `one-quarter`) & leading-zero drift
  - D5 : Semantic polarity inversions, boolean negation flips (`with` vs `with no`), scientific
         antonym flips (`structured`/`unstructured`, `worse`/`smaller Brier`, `tied`/`outperformed`,
         `columns`/`rows`, `historical`/`today`), method-replacement inversions, domain nonsense
  - D6 : Silent clause & full-sentence deletions / mid-sentence truncation
  - D7 : Grammar stutters, typos, missing terminal punctuation, prose em/en/spaced dashes, run-ons
  - D8 : Journal register drops, 1st/2nd-person pronoun intrusions, scare-quote surge, `&`/`and/or`,
         word-bloat budget cap
  - D9 : Paragraph-count parity & stray punctuation-only paragraphs
  - D10: Cross-span ordinal/enumeration collisions (`third -> fourth`, `RQ3/RQ4`, `Thirdly/Fourthly`)
         + Tier-0 academic claim/modality guardrails + multi-candidate ranking.
"""

from __future__ import annotations

from collections import Counter
import re
from typing import Any

from prose_humanizer.detector import score_passage
from prose_humanizer.features import (
    QUILLBOT_CLEFT_RE,
    STOP_WORDS,
    compute_trigram_jaccard,
    extract_window_features,
    load_calibrated_data,
)
from prose_humanizer.locks_and_freeze import (
    ALLCAPS_ACRONYM_RE,
    COMPOUND_STANDARD_RE,
    DOTTED_BIO_TOKEN_RE,
    GENE_ALNUM_RE,
    INLINE_MATH_RE,
    KNOWN_DATASET_NAMES,
    KNOWN_MULTIWORD_STANDARDS,
    MIXED_CASE_NAME_RE,
    SIGNED_MARKER_RE,
    SNAKE_ID_RE,
    is_latex_text,
    restore_protected_tokens,
    split_sentences,
    strip_latex_to_plain,
)

# Small cardinal word <-> numeric value map for fair equivalence when exact value is preserved
_WORD_TO_INT = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
    "twenty-five": 25, "thirty": 30, "fifty": 50, "hundred": 100,
}

_ORDINAL_MAP = {
    "first": 1, "firstly": 1, "1st": 1,
    "second": 2, "secondly": 2, "2nd": 2,
    "third": 3, "thirdly": 3, "3rd": 3,
    "fourth": 4, "fourthly": 4, "4th": 4,
    "fifth": 5, "fifthly": 5, "5th": 5,
}

_TITLECASE_STOPWORDS = frozenset({
    "The", "Of", "To", "For", "In", "On", "At", "By", "With", "From", "Into", "As",
    "And", "Or", "But", "Than", "Rather", "Should", "Must", "Will", "Can", "May",
    "Using", "Based", "Across", "Within", "Without", "Under", "Over", "Between",
    "Already", "Exists", "Support", "Late", "Possible", "Roll", "Out", "Their",
    "These", "Those", "This", "That", "Which", "Where", "When", "While", "Both",
    "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten",
    "Eleven", "Twelve", "Twenty", "Several", "Multiple", "Many", "Few", "Each",
    "Every", "All", "Some", "Stable", "Independent", "Primary", "Secondary", "Additional",
})

_PREAMBLE_RE = re.compile(
    r"^\s*(?:"
    r"(?:Beginning|Start|Output|Response|Rewrite|Rewritten|Revised|Humanized)(?:\s+(?:text|version|output|passage|draft))?\s*(?:[:\n]|$)"
    r"|Here\s+is\s+(?:the\s+|a\s+)?(?:rewritten|revised|humanized|updated|edited|paraphrased)\b"
    r"|Sure[,!:]\s*(?:here\s+is\b|I\s+can\b)"
    r"|Certainly[,!:]\s*(?:here\s+is\b)"
    r")",
    re.IGNORECASE,
)

_AMBIGUOUS_ENGLISH_ACRONYMS = frozenset({
    "act", "age", "aid", "all", "and", "are", "bed", "bit", "but", "can", "cat",
    "col", "cut", "day", "dog", "end", "far", "few", "fit", "for", "gap", "get",
    "had", "has", "key", "led", "let", "log", "low", "man", "map", "max", "may",
    "men", "met", "min", "net", "new", "non", "not", "now", "old", "one", "out",
    "pad", "per", "pre", "raw", "red", "row", "run", "set", "six", "sum", "ten",
    "the", "top", "two", "use", "way",
})

_VERBAL_THRESHOLD_RE = re.compile(
    r"\b(?:"
    r"(?:no|not)\s+more\s+than\s+(?:half|a\s+third|a\s+quarter|one[- ]half|one[- ]third|one[- ]quarter)"
    r"|(?:less|fewer|more|greater)\s+than\s+(?:half|a\s+third|a\s+quarter|one[- ]half|one[- ]third|one[- ]quarter|50%|fifty\s+percent)"
    r"|(?:at\s+least|at\s+most|under|below|above|over)\s+(?:half|one[- ]half|50%|fifty\s+percent)"
    r")\b",
    re.IGNORECASE,
)

_NAMED_STAT_TESTS: tuple[tuple[str, str], ...] = (
    (r"\bpaired\s+t[- ]test\b", "paired t-test"),
    (r"\bstudent'?s?\s+t[- ]test\b", "Student's t-test"),
    (r"\bwelch'?s?\s+t[- ]test\b", "Welch's t-test"),
    (r"\bt[- ]test\b", "t-test"),
    (r"\b(?:rm[- ]?)?anova\b", "ANOVA"),
    (r"\bmanova\b", "MANOVA"),
    (r"\bchi[- ]square(?:d)?\b", "chi-square"),
    (r"\bwilcoxon\b", "Wilcoxon"),
    (r"\bmann[- ]whitney\b", "Mann-Whitney"),
    (r"\bkruskal[- ]wallis\b", "Kruskal-Wallis"),
    (r"\bmcnemar'?s?\b", "McNemar"),
    (r"\bfisher'?s?\s+exact\b", "Fisher's exact"),
    (r"\bkolmogorov[- ]smirnov\b", "Kolmogorov-Smirnov"),
    (r"\bshapiro[- ]wilk\b", "Shapiro-Wilk"),
    (r"\bpearson'?s?\s+(?:r|correlation)\b", "Pearson correlation"),
    (r"\bspearman'?s?\b", "Spearman"),
    (r"\bkendall'?s?\b", "Kendall"),
    (r"\bbonferroni\b", "Bonferroni"),
    (r"\bbenjamini[- ]hochberg\b", "Benjamini-Hochberg"),
    (r"\bdelong'?s?\s+test\b", "DeLong's test"),
)

_RETENTION_CONTRADICTION_RE = re.compile(
    r"\b(?:lost|discarded|dropped|removed|excluded|omitted)\b(?:[^.;!?]|\.\d){1,160}"
    r"\b(?:and|but)\s+(?:chose\s+to\s+|decided\s+to\s+|still\s+)?(?:keep|kept|retain|retained|include|included)\s+(?:them|both|all|it)\b",
    re.IGNORECASE,
)

_STRUCTURED_LABEL_RE = re.compile(
    r"(?:^|\n)\s*(Index\s+Terms|Keywords|Abstract|Background|Objective|Materials\s+and\s+Methods|Methods|Results|Discussion|Conclusions?)\s*(?:[:—–\-]|(?=\n))",
    re.IGNORECASE,
)

_IEEE_HEADER_EMDASH_RE = re.compile(
    r"(^|\n)(\s*(?:Abstract|Index\s+Terms|Keywords))—",
    re.IGNORECASE,
)

_GRAMMAR_REGRESSION_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bone\s+(?:potential|possible|practical|logical|important|key)\s+next\s+steps\b", re.IGNORECASE), "singular_one_with_plural_steps"),
    (re.compile(r"\b(?:prediction|classification|performance|accuracy|result|outcome|evidence|model|method)\s+remain\s+(?:unproven|unestablished|unclear|unknown|limited|uncertain)\b", re.IGNORECASE), "singular_subject_plural_remain"),
    (re.compile(r"\bmechanistically\s+rationale\b", re.IGNORECASE), "adverb_modifying_noun_rationale"),
    (re.compile(r"\b(?:a|an)\s+[a-z]+(?:-[a-z]+)?\s+next\s+steps\b", re.IGNORECASE), "singular_article_plural_steps"),
]

_CONTRACTION_RE = re.compile(
    r"\b(?:didn['’]t|wasn['’]t|weren['’]t|don['’]t|doesn['’]t|can['’]t|won['’]t|"
    r"isn['’]t|aren['’]t|hasn['’]t|haven['’]t|hadn['’]t|wouldn['’]t|couldn['’]t|"
    r"shouldn['’]t|it['’]s|that['’]s|there['’]s|we['’]re|they['’]re|you['’]re|i['’]m|we['’]ve|they['’]ve)\b",
    re.IGNORECASE,
)

_BARE_LATEX_MATH_CMD_RE = re.compile(
    r"\\(?:sqrt|eps|epsilon|varepsilon|frac|tanh|leq?|geq?|pm|tilde|hat|alpha|beta|gamma|delta|lambda|sigma|theta|omega)\b"
)
_ALL_MATH_BLOCKS_RE = re.compile(
    r"\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)|(?<!\\)\$(?!\s)(?:\\.|[^$\n\\])+?(?<!\s)\$"
)

_KNOWN_TYPOS_RE = re.compile(
    r"\b(?:heterogenous|matrixes|onco-human|blue\s+print|ID['’]s|entangled\s+deception|"
    r"zero\s+noise\s+exponential|barriers\s+of\s+the\s+plateau)\b",
    re.IGNORECASE,
)

_STUTTER_PATTERNS = [
    re.compile(r"\b([a-z]{2,})\s+\1\b", re.IGNORECASE),
    re.compile(r"\b([a-z]{3,})[- ]\1(?:al|ed|ing|ion|ional|s)?\b", re.IGNORECASE),
    re.compile(r"\b(?:routed\s+routing|exclusively\s+using\s+only|zero\s+routing\s+swaps,\s+no\s+routing\s+swaps|inter-interventional)\b", re.IGNORECASE),
]

# FLU-6: Consecutive & mismatched double-determiner guard (catches `a the`, `the a`, `an the`, `this the`, `the this`, etc.
# while preserving valid complementizer constructions like `confirms that the ...` / `shows that a ...` and hyphenated `the that-clause`).
_FLU6_SENTINEL_MASK_RE = re.compile(r"⟦[^⟦⟧]+⟧")
_FLU6_DOUBLE_DETERMINER_RE = re.compile(
    r"(?<!['’-])\b(?:"
    r"(?:the|a|an)\s+(?:the|a|an)"
    r"|(?:this|these|those|each|every|our|their|its)\s+(?:the|a|an)"
    r"|(?:the|a|an)\s+(?:this|that|these|those|our|their|its|every)"
    r")\b(?!['’-])",
    re.IGNORECASE,
)


def find_flu6_double_determiners(orig_plain: str, cand_plain: str) -> list[str]:
    """Return newly introduced FLU-6 consecutive/mismatched double-determiner artifacts (ignoring sentinel interiors)."""
    o_masked = _FLU6_SENTINEL_MASK_RE.sub(" SENTINELTOK ", orig_plain or "")
    c_masked = _FLU6_SENTINEL_MASK_RE.sub(" SENTINELTOK ", cand_plain or "")
    orig_counts = Counter(m.group(0).lower() for m in _FLU6_DOUBLE_DETERMINER_RE.finditer(o_masked))
    seen_cand: Counter[str] = Counter()
    hits: list[str] = []
    for m in _FLU6_DOUBLE_DETERMINER_RE.finditer(c_masked):
        raw_hit = m.group(0)
        key = raw_hit.lower()
        seen_cand[key] += 1
        if seen_cand[key] > orig_counts.get(key, 0):
            hits.append(raw_hit)
    return hits

_CITE_KEY_RE = re.compile(r"\\cite[a-zA-Z]*(?:\[[^\]]*\])*\{([^}]+)\}")
_REF_KEY_RE = re.compile(r"\\(?:ref|eqref|pageref|autoref|cref|Cref)\{([^}]+)\}")
_LABEL_KEY_RE = re.compile(r"\\label\{([^}]+)\}")
_TEXTTT_RE = re.compile(r"\\texttt\{([^{}]*)\}")
_INLINE_MATH_RE = INLINE_MATH_RE
_CITE_PAREN_RE = re.compile(r"\(\s*\d+(?:\s*[,–\-]\s*\d+)*\s*\)|\[\s*\d+(?:\s*[,–\-]\s*\d+)*\s*\]")

# Polarity / Scientific-Antonym Guardrail Pairs
_DIRECT_ANTONYM_PAIRS = [
    (r"\bstructured\b", r"\bunstructured\b", "structured_vs_unstructured"),
    (r"\bworse\s+(?:brier|calibration|error|loss|mae|rmse)\b", r"\b(?:smaller|lower|better)\s+(?:brier|calibration|error|loss|mae|rmse)\b", "worse_vs_smaller_error_metric"),
    (r"\b(?:smaller|lower|better)\s+(?:brier|calibration|error|loss|mae|rmse)\b", r"\b(?:worse|larger|higher)\s+(?:brier|calibration|error|loss|mae|rmse)\b", "smaller_vs_worse_error_metric"),
    (r"\bconcentrate(?:s|d)?\s+exponentially\b", r"\bincrease(?:s|d)?\s+exponentially\b", "concentrate_vs_increase_exponentially"),
    (r"\bduplicate\s+columns?\b", r"\b(?:identical|duplicate)\s+rows?\b", "duplicate_columns_vs_rows"),
    (r"\bhistorical\s+(?:collection|data|cohort)\b", r"\bpossible\s+today\b", "historical_vs_today_temporal_flip"),
    (r"\bmisses?\s+(?:an?\s+)?aggressive\b", r"\bto\s+identify\s+(?:an?\s+)?aggressive\b", "misses_vs_identify_clinical_flip"),
    (r"\bconserved\s+specialist\s+calls?\b", r"\bcontinue\s+calling\b", "conserved_vs_continue_calling_flip"),
    (r"\bdata\s+re-?uploading\b", r"\bdelays?\s+in\s+uploading\s+data\b", "data_reuploading_mistranslation"),
    (r"\bhardware\s+counts\b", r"\bnumber\s+of\s+devices\s+counted\b", "hardware_counts_mistranslation"),
    (r"\bmachine-precision\b", r"\bfrom\s+their\s+respective\s+machines\b", "machine_precision_mistranslation"),
    (r"\bchecker\b", r"\bcheckered\b", "checker_vs_checkered"),
    (r"\binflammatory\s+transcripts?\b", r"\binflamed\s+transcripts?\b", "inflammatory_vs_inflamed_transcripts"),
]


def _add_violation(
    violations: list[dict[str, Any]],
    code: str,
    rule: str,
    severity: str,
    message: str,
    evidence: Any = None,
) -> None:
    violations.append({
        "code": code,
        "rule": rule,
        "severity": severity,
        "message": message,
        "evidence": evidence,
    })


def _extract_cites(text: str) -> list[str]:
    out: list[str] = []
    for m in _CITE_KEY_RE.finditer(text):
        for k in m.group(1).split(","):
            ks = k.strip()
            if ks:
                out.append(ks)
    return out


def _check_d1_markup_and_sentinels(
    original: str,
    candidate: str,
    sentinel_map: dict[str, str] | None,
    violations: list[dict[str, Any]],
) -> tuple[str, dict[str, Any] | None]:
    """D1: Verify sentinel bijection/restoration and LaTeX cite/ref/label/math preservation."""
    sentinel_res = None
    eval_cand = candidate
    if sentinel_map is not None:
        sentinel_res = restore_protected_tokens(candidate, sentinel_map)
        eval_cand = sentinel_res["restored_text"]
        if not sentinel_res["ok"]:
            _add_violation(
                violations,
                "D1",
                "SENTINEL_BIJECTION_FAILURE",
                "critical",
                "Protected sentinel tokens were dropped, duplicated, corrupted, or left unresolved.",
                {
                    "missing": sentinel_res["missing_sentinels"],
                    "duplicated": sentinel_res["duplicated_sentinels"],
                    "unknown": sentinel_res["unknown_sentinels"],
                    "unresolved": sentinel_res["unresolved_sentinels"],
                    "dangling_brackets": sentinel_res["dangling_brackets"],
                },
            )
    elif "⟦" in candidate or "⟧" in candidate:
        _add_violation(
            violations,
            "D1",
            "UNRESOLVED_SENTINEL_LEAK",
            "critical",
            "Unresolved sentinel delimiter `⟦...⟧` leaked into candidate text.",
        )

    # Check LaTeX command preservation whenever original contains LaTeX markup
    orig_cites = _extract_cites(original)
    if orig_cites:
        cand_cites = _extract_cites(eval_cand)
        if cand_cites != orig_cites:
            _add_violation(
                violations,
                "D1",
                "LATEX_CITE_ORDER_OR_LOSS",
                "critical",
                "LaTeX \\cite{...} keys were dropped, added, or reordered.",
                {"expected": orig_cites, "got": cand_cites},
            )

    orig_refs = Counter(_REF_KEY_RE.findall(original))
    if orig_refs:
        cand_refs = Counter(_REF_KEY_RE.findall(eval_cand))
        if cand_refs != orig_refs:
            _add_violation(
                violations,
                "D1",
                "LATEX_REF_MISMATCH",
                "critical",
                "LaTeX \\ref/\\eqref keys changed or were stripped.",
                {"expected": dict(orig_refs), "got": dict(cand_refs)},
            )

    orig_labels = Counter(_LABEL_KEY_RE.findall(original))
    if orig_labels:
        cand_labels = Counter(_LABEL_KEY_RE.findall(eval_cand))
        if cand_labels != orig_labels:
            _add_violation(
                violations,
                "D1",
                "LATEX_LABEL_MISMATCH",
                "critical",
                "LaTeX \\label keys changed or were stripped.",
                {"expected": dict(orig_labels), "got": dict(cand_labels)},
            )

    orig_math = _INLINE_MATH_RE.findall(original)
    if orig_math and is_latex_text(original):
        cand_math = _INLINE_MATH_RE.findall(eval_cand)
        if len(cand_math) == 0 and len(orig_math) > 0:
            _add_violation(
                violations,
                "D1",
                "LATEX_INLINE_MATH_OBLITERATED",
                "critical",
                f"All {len(orig_math)} LaTeX inline math expressions ($...$) were stripped.",
                {"original_math_count": len(orig_math)},
            )
        elif len(cand_math) < len(orig_math):
            _add_violation(
                violations,
                "D1",
                "LATEX_INLINE_MATH_PARTIAL_LOSS",
                "critical",
                f"Lost {len(orig_math) - len(cand_math)} of {len(orig_math)} LaTeX inline math expression(s) ($...$).",
                {"expected_math_count": len(orig_math), "got_math_count": len(cand_math)},
            )
        else:
            # Verify math macros inside `$...$` (e.g., `\sqrt`, `\eps`, `\tanh`, `\frac`, `\le`) were not stripped
            orig_math_cmds = Counter(cmd for expr in orig_math for cmd in re.findall(r"\\[a-zA-Z]+", expr))
            cand_math_cmds = Counter(cmd for expr in cand_math for cmd in re.findall(r"\\[a-zA-Z]+", expr))
            missing_cmds = list((orig_math_cmds - cand_math_cmds).elements())
            if missing_cmds:
                _add_violation(
                    violations,
                    "D1",
                    "LATEX_MATH_COMMAND_LOST",
                    "critical",
                    f"LaTeX math command(s) dropped from inline math: {missing_cmds}.",
                    {"missing_commands": missing_cmds},
                )

    # Check bare LaTeX math macros leaked outside `$...$` / `\[...\]` / `\(...\)`
    if is_latex_text(original):
        orig_outside = _ALL_MATH_BLOCKS_RE.sub(" ", original)
        cand_outside = _ALL_MATH_BLOCKS_RE.sub(" ", eval_cand)
        orig_leaked = Counter(_BARE_LATEX_MATH_CMD_RE.findall(orig_outside))
        cand_leaked = Counter(_BARE_LATEX_MATH_CMD_RE.findall(cand_outside))
        new_leaked = list((cand_leaked - orig_leaked).elements())
        if new_leaked:
            _add_violation(
                violations,
                "D1",
                "LATEX_BARE_MATH_COMMAND_OUTSIDE_DELIMITERS",
                "critical",
                f"LaTeX math command(s) leaked outside math delimiters: {new_leaked}.",
                {"leaked_commands": new_leaked},
            )

    # Check LaTeX escaped percent (`\%` -> bare `%`) corruption
    if r"\%" in original:
        orig_esc_pct = original.count(r"\%")
        cand_esc_pct = eval_cand.count(r"\%")
        orig_bare_pct = len(re.findall(r"(?<!\\)%", original))
        cand_bare_pct = len(re.findall(r"(?<!\\)%", eval_cand))
        if cand_esc_pct < orig_esc_pct or cand_bare_pct > orig_bare_pct:
            _add_violation(
                violations,
                "D1",
                "LATEX_ESCAPED_PERCENT_CORRUPTED",
                "critical",
                f"LaTeX escaped percent (`\\%`) was dropped or corrupted to bare `%` ({orig_esc_pct} -> {cand_esc_pct}).",
                {
                    "expected_escaped_pct": orig_esc_pct,
                    "got_escaped_pct": cand_esc_pct,
                    "got_bare_pct": cand_bare_pct,
                },
            )

    orig_tt = Counter(_TEXTTT_RE.findall(original))
    if orig_tt:
        cand_tt = Counter(_TEXTTT_RE.findall(eval_cand))
        missing_tt = list((orig_tt - cand_tt).elements())
        if missing_tt:
            _add_violation(
                violations,
                "D1",
                "LATEX_TEXTTT_LOST",
                "critical",
                "LaTeX \\texttt{...} technical identifiers were stripped.",
                {"missing": missing_tt},
            )

    return eval_cand, sentinel_res


def _check_d2_casing(
    orig_plain: str,
    cand_plain: str,
    violations: list[dict[str, Any]],
    *,
    original_raw: str | None = None,
    eval_cand_raw: str | None = None,
) -> None:
    """D2 & D2b: Catch hallucinated preambles, Title-Case eruptions, isolated mid-sentence caps, and lowercase collapse."""
    raw_o = original_raw if original_raw is not None else orig_plain
    raw_c = eval_cand_raw if eval_cand_raw is not None else cand_plain
    m_pre = _PREAMBLE_RE.match(raw_c)
    if m_pre and not _PREAMBLE_RE.match(raw_o):
        _add_violation(
            violations,
            "D2",
            "HALLUCINATED_PREAMBLE_TOKEN",
            "critical",
            f"Hallucinated document preamble injected: `{m_pre.group(0).strip()}`.",
            {"preamble": m_pre.group(0).strip()},
        )

    # Collect tokens legitimately capitalized MID-SENTENCE in original (so sentence-initial `"Three"` never whitelists mid-sentence `"Three"`!)
    orig_mid_sent_caps: set[str] = set()
    for ln in orig_plain.splitlines():
        ln_s = ln.strip()
        if not ln_s:
            continue
        # Preserve IEEE header tokens after `Abstract—` / `Index Terms—`
        ln_s_clean = _IEEE_HEADER_EMDASH_RE.sub(r"\1\2: ", ln_s)
        for o_sent in split_sentences(ln_s_clean, latex_aware=False):
            o_words = re.findall(r"(?:[:—]\s+)?[A-Za-z][A-Za-z0-9'\-+_]*", o_sent)
            for wi, ow in enumerate(o_words):
                if wi == 0:
                    continue
                clean_ow = re.sub(r"^[:—]\s+", "", ow)
                if re.match(r"^[A-Z][A-Za-z0-9\-+_]*$", clean_ow):
                    orig_mid_sent_caps.add(clean_ow)

    orig_lower_words = set(re.findall(r"\b[a-z]{3,}\b", orig_plain))

    # Strip legitimate acronym expansion Title-Case right before `(ACRONYM)` e.g. `Mean Absolute Error (MAE)`
    cand_for_tc = re.sub(r"\b(?:[A-Z][a-z]+\s+){1,5}\([A-Z]{2,}[0-9]*\)", " ", cand_plain)

    # D2b: Sentence starting lowercase (split by punctuation even when lowercase follows period!)
    raw_sents = re.split(r"(?<=[.!?])\s+", cand_for_tc.strip())
    lowercase_starts: list[str] = []
    for s_idx, sent in enumerate(raw_sents):
        s_clean = sent.strip()
        if not s_clean:
            continue
        if re.match(r"^[a-z]{2,}\b", s_clean):
            first_w = re.match(r"^([a-z]+)", s_clean).group(1)
            prev = raw_sents[s_idx - 1].strip() if s_idx > 0 else ""
            if not re.search(r"(?:et\s+al\.|e\.g\.|i\.e\.|vs\.|Fig\.|Tab\.|Sec\.|Eq\.|No\.|Vol\.|approx\.)$", prev):
                if not re.search(rf"(?:^|[.!?]\s+){re.escape(first_w)}\b", orig_plain):
                    lowercase_starts.append(s_clean[:40])

    # D2: Mid-sentence spurious Title-Case words using abbreviation-aware sentence splitting (keeps `vs. Stable CAD` mid-sentence!)
    spurious_caps: list[str] = []
    spurious_stop_caps: list[str] = []
    isolated_stop_caps: list[str] = []

    for ln in cand_for_tc.splitlines():
        ln_s = ln.strip()
        if not ln_s:
            continue
        # Skip short standalone section headings without terminal sentence punctuation (e.g. `7. Discussion and Limitations`)
        if len(ln_s) <= 75 and ln_s[-1] not in ".!?" and not re.match(r"^(?:Abstract|Index\s+Terms|Keywords)\b", ln_s, re.IGNORECASE):
            continue
        ln_norm = _IEEE_HEADER_EMDASH_RE.sub(r"\1\2: ", ln_s)
        for s_clean in split_sentences(ln_norm, latex_aware=False):
            words = re.findall(r"(?:[:—]\s+)?[A-Za-z][A-Za-z'\-]*", s_clean)
            for w_idx, raw_w in enumerate(words):
                if w_idx == 0:
                    continue
                if raw_w.startswith((":", "—")):
                    continue
                if re.fullmatch(r"[A-Z][a-z]{2,}", raw_w):
                    if raw_w in orig_mid_sent_caps:
                        continue
                    if raw_w in _TITLECASE_STOPWORDS:
                        spurious_caps.append(raw_w)
                        spurious_stop_caps.append(raw_w)
                        if raw_w.lower() in orig_lower_words:
                            isolated_stop_caps.append(raw_w)
                    elif raw_w.lower() in orig_lower_words:
                        spurious_caps.append(raw_w)
                    elif raw_w.lower() in STOP_WORDS:
                        spurious_caps.append(raw_w)
                        spurious_stop_caps.append(raw_w)

    if len(spurious_caps) >= 3 or (len(spurious_caps) >= 2 and len(spurious_stop_caps) >= 1):
        sev = "critical" if len(spurious_caps) >= 4 else "high"
        _add_violation(
            violations,
            "D2",
            "TITLE_CASE_CORRUPTION",
            sev,
            f"Detected {len(spurious_caps)} spurious mid-sentence Title-Case tokens.",
            {"count": len(spurious_caps), "samples": spurious_caps[:15]},
        )
    elif isolated_stop_caps:
        _add_violation(
            violations,
            "D2",
            "ISOLATED_SPURIOUS_MID_SENTENCE_CAP",
            "high",
            f"Detected isolated mid-sentence spurious capitalization: {isolated_stop_caps[:8]}.",
            {"count": len(isolated_stop_caps), "samples": isolated_stop_caps[:8]},
        )

    if lowercase_starts:
        _add_violation(
            violations,
            "D2b",
            "LOWERCASE_SENTENCE_COLLAPSE",
            "critical",
            f"Detected {len(lowercase_starts)} sentence(s) starting in lowercase.",
            {"samples": lowercase_starts[:6]},
        )


def _entity_boundary_pattern(entity: str, *, allow_plural: bool = False, ignore_case: bool = False) -> re.Pattern[str]:
    lb = r"(?<![A-Za-z0-9_])" if re.match(r"[A-Za-z0-9_]", entity[0]) else ""
    rb = r"(?![A-Za-z0-9_])" if re.match(r"[A-Za-z0-9_+-]", entity[-1]) else ""
    plural = "s?" if (allow_plural and not entity.endswith("s") and entity[-1].isalnum()) else ""
    flags = re.IGNORECASE if ignore_case else 0
    return re.compile(f"{lb}{re.escape(entity)}{plural}{rb}", flags)


def _entity_space_split_pattern(entity: str) -> re.Pattern[str] | None:
    """Build a case-insensitive regex matching space-split versions of CamelCase/compound entities
    (e.g. `CGMacros` -> `CG Macros`, `OhioT1DM` -> `Ohio T1 DM`, `DINOv2` -> `DINO v2`, `EA.hy926` -> `EA. hy926`)."""
    if len(entity) < 4:
        return None
    parts = re.findall(r"[A-Z]+(?=[A-Z][a-z])|[A-Z][a-z]+|[A-Z]+|[a-z]+|\d+|[.+\-]", entity)
    if len(parts) < 2:
        return None
    joined = r"[\s]*".join(re.escape(p) for p in parts)
    lb = r"(?<![A-Za-z0-9_])" if re.match(r"[A-Za-z0-9_]", entity[0]) else ""
    rb = r"(?![A-Za-z0-9_])" if re.match(r"[A-Za-z0-9_+-]", entity[-1]) else ""
    return re.compile(f"{lb}{joined}{rb}", re.IGNORECASE)


def _extract_protected_entities(
    orig_plain: str,
    *,
    original_raw: str | None = None,
) -> dict[str, list[str]]:
    """Extract clinical standards, bio cell lines/markers, gene symbols, mixed-case datasets/models,
    identifiers, ALL-CAPS acronyms, and technical compounds."""
    standards: list[str] = []
    identifiers: list[str] = []
    mixed_case_names: list[str] = []
    gene_bio_symbols: list[str] = []
    acronyms: list[str] = []

    def _add_unique(bucket: list[str], tok: str) -> None:
        if tok not in bucket:
            bucket.append(tok)

    for std in (*KNOWN_MULTIWORD_STANDARDS, *KNOWN_DATASET_NAMES):
        if re.search(rf"\b{re.escape(std)}\b", orig_plain):
            _add_unique(standards, std)

    # Dotted cell lines & biological identifiers: EA.hy926, U87.MG
    for m in DOTTED_BIO_TOKEN_RE.finditer(orig_plain):
        _add_unique(standards, m.group(0))

    # Signed immune/surface markers: CD8+, CD4+, HER2+, PD-L1+
    for m in SIGNED_MARKER_RE.finditer(orig_plain):
        _add_unique(standards, m.group(0))

    # Hyphenated/plus clinical & bio standards: TRIPOD+AI, DECIDE-AI, DICOM-SR, RT-qPCR, THP-1, TIB-202, CRL-2922, M1-like, macro-F1, Q-SHAP
    for m in COMPOUND_STANDARD_RE.finditer(orig_plain):
        _add_unique(standards, m.group(0))

    # Snake-case / hardware / dataset identifiers: ibm_kingston, Case_ID, brain_mri_radiomics, tcga_glioma
    for m in SNAKE_ID_RE.finditer(orig_plain):
        _add_unique(identifiers, m.group(0))

    # Bioinformatics gene symbols & alphanumeric accessions/codes: F5, PHF5A, S100A12, C9ORF66, BCL2A1, EDA2R, TNFRSF10D, GSE20680, T1Gd, L2
    for m in GENE_ALNUM_RE.finditer(orig_plain):
        tok = m.group(0)
        if any(tok in s for s in standards) or any(tok in ident for ident in identifiers):
            continue
        _add_unique(gene_bio_symbols, tok)

    # Mixed-case CamelCase & Multi-Caps+Lowercase datasets/models/RNA: CGMacros, OhioT1DM, DINOv2, BioBERT, PyTorch, mRNA
    for m in MIXED_CASE_NAME_RE.finditer(orig_plain):
        tok = m.group(0)
        if any(tok in s for s in standards) or any(tok in ident for ident in identifiers):
            continue
        _add_unique(mixed_case_names, tok)

    # Detect whether `REF` / `URL` actually existed in raw original outside `\ref{...}` / `\url{...}` (fixes B6 ghost `'REF'` FP!)
    raw_without_ref_cmds = original_raw or orig_plain
    raw_without_ref_cmds = re.sub(r"\\(?:ref|eqref|pageref|autoref|cref|Cref|url)\{[^}]*\}", " ", raw_without_ref_cmds)
    has_literal_ref = bool(re.search(r"\bREF\b", raw_without_ref_cmds))
    has_literal_url = bool(re.search(r"\bURL\b", raw_without_ref_cmds))

    # Pure ALL-CAPS acronyms (>=2 chars, excluding short Roman numerals, common words, and synthetic REF/URL)
    skip_caps = {
        "II", "III", "IV", "VI", "VII", "VIII", "IX", "XI",
        "AM", "PM", "NO", "OR", "IN", "ON", "TO", "OF", "AT",
        "BY", "AS", "AN", "IF", "IS", "IT", "WE", "US", "ALL", "NOT",
    }
    if not has_literal_ref:
        skip_caps.add("REF")
    if not has_literal_url:
        skip_caps.add("URL")

    already_covered = standards + identifiers + gene_bio_symbols + mixed_case_names
    for m in ALLCAPS_ACRONYM_RE.finditer(orig_plain):
        tok = m.group(0)
        if tok in skip_caps:
            continue
        if any(tok in s for s in already_covered):
            continue
        _add_unique(acronyms, tok)

    # Registered technical hyphenated compounds (e.g., heavy-hex, six-qubit, full-feature, small-sample, zero-PHI)
    tech_compounds = sorted(
        set(
            re.findall(
                r"\b(?:heavy-hex|six-qubit|nine-qubit|ten-qubit|full-feature|small-sample|zero-PHI|"
                r"IDH-wildtype|label-free|multi-center|multi-site|out-of-fold|zero-budget|"
                r"conformal-set|readout-mitigated|machine-precision|bit-identical|entanglement-free)\b",
                orig_plain,
                re.IGNORECASE,
            )
        )
    )

    return {
        "standards": standards,
        "identifiers": identifiers,
        "mixed_case_names": mixed_case_names,
        "gene_bio_symbols": gene_bio_symbols,
        "acronyms": acronyms,
        "tech_compounds": tech_compounds,
    }


def _inspect_entity_preservation(
    ent: str,
    orig_plain: str,
    cand_plain: str,
    *,
    allow_plural: bool = False,
    allow_expansion_pat: str | None = None,
    check_ambiguous_english: bool = False,
) -> tuple[str, list[str]]:
    """Verify ALL occurrences (not just first existence!) of `ent` in `cand_plain`.

    Returns `(status, evidence_samples)` where status is one of:
    `"ok"`, `"case_mangled"`, `"space_split"`, `"dropped"`.
    """
    exact_re = _entity_boundary_pattern(ent, allow_plural=allow_plural, ignore_case=False)
    ci_re = _entity_boundary_pattern(ent, allow_plural=allow_plural, ignore_case=True)

    orig_exact = exact_re.findall(orig_plain)
    cand_exact = exact_re.findall(cand_plain)
    orig_ci = ci_re.findall(orig_plain)
    cand_ci = ci_re.findall(cand_plain)

    def _is_exact_match(hit: str) -> bool:
        if hit == ent:
            return True
        if allow_plural and hit.endswith("s") and not ent.endswith("s") and hit[:-1] == ent:
            return True
        if allow_plural and ent.endswith("s") and hit == ent[:-1]:
            return True
        return False

    orig_wrong = [h for h in orig_ci if not _is_exact_match(h)]
    cand_wrong = [h for h in cand_ci if not _is_exact_match(h)]

    if len(cand_wrong) > len(orig_wrong):
        # Prevent FP on pure-alpha acronyms colliding with common lowercase English words (e.g. `MAP` + verb `map`)
        is_ambiguous = (
            check_ambiguous_english
            and ent.isalpha()
            and ent.lower() in _AMBIGUOUS_ENGLISH_ACRONYMS
            and len(cand_exact) >= len(orig_exact)
        )
        if not is_ambiguous:
            return "case_mangled", cand_wrong[:6]

    if cand_exact:
        return "ok", []

    if allow_plural and ent.endswith("s") and _entity_boundary_pattern(ent[:-1], allow_plural=False, ignore_case=False).search(cand_plain):
        return "ok", []

    if ent.upper() in ("ROC-AUC", "ROC-AUCS") and ("AUROC" in cand_plain or "ROC-AUC" in cand_plain):
        return "ok", []

    if allow_expansion_pat and re.search(allow_expansion_pat, cand_plain, re.IGNORECASE):
        return "ok", []

    split_re = _entity_space_split_pattern(ent)
    if split_re is not None:
        m_sp = split_re.search(cand_plain)
        if m_sp and m_sp.group(0) != ent:
            return "space_split", [m_sp.group(0)]

    return "dropped", []


def _check_d3_entities(
    orig_plain: str,
    cand_plain: str,
    violations: list[dict[str, Any]],
    *,
    original_raw: str | None = None,
    eval_cand_raw: str | None = None,
    extra_protected_terms: list[str] | None = None,
) -> None:
    """D3: Verify exact casing and retention across ALL occurrences of standards, bio symbols,
    mixed-case datasets/models, identifiers, acronyms, user-pinned terms, and technical compounds."""
    ents = _extract_protected_entities(orig_plain, original_raw=original_raw)

    mangled_or_missing_std: list[str] = []
    case_mangled_std: list[dict[str, Any]] = []
    for std in ents["standards"]:
        status, ev = _inspect_entity_preservation(std, orig_plain, cand_plain, allow_plural=True)
        if status == "case_mangled":
            case_mangled_std.append({"expected": std, "got": ev})
        elif status != "ok":
            mangled_or_missing_std.append(std)
    if case_mangled_std:
        _add_violation(
            violations,
            "D3",
            "ENTITY_CASE_MANGLED",
            "critical",
            "Protected clinical/bio standards suffered case mangling on one or more occurrences.",
            {"mangled": case_mangled_std},
        )
    if mangled_or_missing_std:
        _add_violation(
            violations,
            "D3",
            "CLINICAL_STANDARD_MANGLED_OR_DROPPED",
            "critical",
            "Protected clinical/technical standards were case-mangled, split, or dropped.",
            {"missing_exact": mangled_or_missing_std},
        )

    # Mixed-case datasets & models (`CGMacros`, `OhioT1DM`, `DINOv2`, `BioBERT`, `PyTorch`)
    bad_mixed: list[dict[str, Any]] = []
    for name in ents["mixed_case_names"]:
        status, ev = _inspect_entity_preservation(name, orig_plain, cand_plain, allow_plural=True)
        if status != "ok":
            bad_mixed.append({"expected": name, "issue": status, "got": ev})
    if bad_mixed:
        _add_violation(
            violations,
            "D3",
            "DATASET_OR_MODEL_NAME_CORRUPTED",
            "critical",
            "Protected CamelCase/mixed-case dataset or model names were split, case-mangled, or dropped.",
            {"issues": bad_mixed},
        )

    # Bioinformatics gene symbols & alphanumeric accessions (`F5`, `PHF5A`, `BCL2A1`, `EDA2R`, `TNFRSF10D`, `GSE20680`, `T1Gd`)
    bad_genes: list[dict[str, Any]] = []
    for sym in ents["gene_bio_symbols"]:
        status, ev = _inspect_entity_preservation(sym, orig_plain, cand_plain, allow_plural=True)
        if status != "ok":
            bad_genes.append({"expected": sym, "issue": status, "got": ev})
    if bad_genes:
        _add_violation(
            violations,
            "D3",
            "GENE_OR_BIO_SYMBOL_CORRUPTED",
            "critical",
            "Protected gene symbols, GEO accessions, or alphanumeric scientific codes were case-mangled or dropped.",
            {"issues": bad_genes},
        )

    mangled_or_missing_id: list[str] = []
    for ident in ents["identifiers"]:
        status, _ = _inspect_entity_preservation(ident, orig_plain, cand_plain, allow_plural=False)
        if status != "ok":
            mangled_or_missing_id.append(ident)
    if mangled_or_missing_id:
        _add_violation(
            violations,
            "D3",
            "TECHNICAL_IDENTIFIER_MANGLED_OR_DROPPED",
            "critical",
            "Protected snake_case / hardware / dataset identifiers were altered or dropped.",
            {"missing_exact": mangled_or_missing_id},
        )

    _ALLOWED_EXPANSIONS = {
        "AUROC": r"area\s+under\s+the\s+(?:receiver\s+operating|ROC)",
        "MAE": r"mean\s+absolute\s+error",
        "ID": r"\bidentifier(?:s)?\b",
        "IRB": r"institutional\s+review\s+board",
    }

    mangled_acronyms: list[dict[str, Any]] = []
    dropped_acronyms: list[str] = []
    for acr in ents["acronyms"]:
        status, ev = _inspect_entity_preservation(
            acr,
            orig_plain,
            cand_plain,
            allow_plural=True,
            allow_expansion_pat=_ALLOWED_EXPANSIONS.get(acr),
            check_ambiguous_english=True,
        )
        if status == "case_mangled":
            mangled_acronyms.append({"expected": acr, "got": ev[0] if ev else ""})
        elif status == "space_split":
            mangled_acronyms.append({"expected": acr, "got": ev[0] if ev else ""})
        elif status == "dropped":
            dropped_acronyms.append(acr)

    if mangled_acronyms:
        _add_violation(
            violations,
            "D3",
            "ACRONYM_CASE_MANGLED",
            "critical",
            "Protected ALL-CAPS acronyms suffered case mangling.",
            {"mangled": mangled_acronyms},
        )
    if dropped_acronyms:
        sev = "critical" if len(dropped_acronyms) >= 1 else "high"
        _add_violation(
            violations,
            "D3",
            "ACRONYM_DROPPED",
            sev,
            "Protected domain acronyms were silently dropped.",
            {"dropped": dropped_acronyms},
        )

    # User-supplied `extra_protected_terms` / `protected_terms` verbatim preservation check
    if extra_protected_terms:
        raw_o = original_raw if original_raw is not None else orig_plain
        raw_c = eval_cand_raw if eval_cand_raw is not None else cand_plain
        bad_user_terms: list[dict[str, Any]] = []
        for term in sorted({str(t).strip() for t in extra_protected_terms if t and str(t).strip()}, key=len, reverse=True):
            # Check in whichever space (raw or plain) the term appears as a boundary-matched token in original
            # (prevents false-positive drops when e.g. `SABRE` is a substring of `LightSABRE`).
            term_re = _entity_boundary_pattern(term, allow_plural=False, ignore_case=False)
            if term_re.search(raw_o):
                status, ev = _inspect_entity_preservation(term, raw_o, raw_c, allow_plural=False)
                if status != "ok":
                    bad_user_terms.append({"term": term, "issue": status, "got": ev})
            elif term_re.search(orig_plain):
                status, ev = _inspect_entity_preservation(term, orig_plain, cand_plain, allow_plural=False)
                if status != "ok":
                    bad_user_terms.append({"term": term, "issue": status, "got": ev})
        if bad_user_terms:
            _add_violation(
                violations,
                "D3",
                "USER_PROTECTED_TERM_ALTERED_OR_DROPPED",
                "critical",
                "User-pinned protected term(s) were altered, case-mangled, or dropped.",
                {"issues": bad_user_terms},
            )

    # Check lazy space-splitting de-hyphenation (e.g., `heavy-hex` -> `heavy hex`, `six-qubit` -> `six qubit`)
    dehyph: list[str] = []
    for comp in ents["tech_compounds"]:
        spaced = comp.replace("-", " ")
        if not re.search(re.escape(comp), cand_plain, re.IGNORECASE) and re.search(rf"\b{re.escape(spaced)}\b", cand_plain, re.IGNORECASE):
            dehyph.append(f"{comp} -> {spaced}")
    if dehyph:
        _add_violation(
            violations,
            "D3",
            "TECHNICAL_COMPOUND_DEHYPHENATED",
            "warning",
            "Registered technical hyphenated compounds were lazily de-hyphenated.",
            {"dehyphenated": dehyph},
        )


def _normalize_numeric_token(tok: str) -> str:
    """Canonicalize numeric literal string (`1,576` -> `1576`, `.8745` -> `0.8745`, preserve decimal precision)."""
    s = tok.replace(",", "").strip()
    if s.startswith("."):
        s = "0" + s
    if s.startswith("-."):
        s = "-0." + s[2:]
    return s


def _extract_numeric_multiset(plain: str) -> tuple[Counter[str], list[str]]:
    """Extract canonical quantitative numeric strings (ignoring citation parens, inline list labels `(1)..(4)`,
    structural Phase/Stage/RQ/Type cross-references, and acronym digits like `T1Gd`/`IDH1`/`HL7`)."""
    no_cite = _CITE_PAREN_RE.sub(" ", plain)
    # Strip inline enumerated list markers like `1) `, `2) `, `3) `, `4) `
    no_enum = re.sub(r"(?:^|[\s:;])[1-9]\)(?=\s)", " ", no_cite)
    # Strip repeated structural label indices (`Phase 2`, `Stage 1`, `RQ 3`, `Type 3`) which D10 checks separately
    no_struct = re.sub(r"\b(?:Phase|Stage|RQ|Type|Figure|Fig\.|Table|Tab\.|Section|Sec\.)\s*\d+\b", " ", no_enum, flags=re.IGNORECASE)
    # Mask digits attached inside alphanumeric identifiers like T1Gd, HL7, IDH1, CNS5, L2, RQ1, THP-1, TIB-202, CRL-2922
    masked = re.sub(r"\b(?:[A-Z]{2,}-\d+[A-Za-z0-9]*|[A-Za-z]+\d+[A-Za-z0-9]*|\d+[A-Za-z]+)\b", " ", no_struct)
    raw_nums = re.findall(r"(?<![A-Za-z0-9.])(?:\d+(?:,\d{3})*(?:\.\d+)?|\.\d+)(?![A-Za-z0-9])", masked)
    norm_counter: Counter[str] = Counter()
    bare_leading_dots: list[str] = []
    for r in raw_nums:
        if r.startswith("."):
            bare_leading_dots.append(r)
        norm_counter[_normalize_numeric_token(r)] += 1
    return norm_counter, bare_leading_dots


def _extract_word_numbers(plain: str) -> Counter[str]:
    counts: Counter[str] = Counter()
    for m in re.finditer(r"\b(" + "|".join(sorted(_WORD_TO_INT.keys(), key=len, reverse=True)) + r")\b", plain.lower()):
        counts[str(_WORD_TO_INT[m.group(1)])] += 1
    return counts


def _extract_inequality_assertions(plain: str) -> list[tuple[str, str]]:
    """Extract normalized `(operator, number)` pairs for inequalities and `±` bounds."""
    norm = plain.replace("≤", "<=").replace("≥", ">=").replace("−", "-")
    pairs: list[tuple[str, str]] = []
    for m in re.finditer(r"(<=|>=|<|>|±)\s*(?:10\s*\^\s*\{?-?\d+\}?|(?:\d+(?:,\d{3})*(?:\.\d+)?|\.\d+))", norm):
        op = m.group(1)
        val = re.sub(r"\s+", "", m.group(0)[len(op):])
        if val.startswith("."):
            val = "0" + val
        pairs.append((op, val))
    return pairs


def _check_d4_numbers_inequalities_units(
    orig_plain: str,
    cand_plain: str,
    violations: list[dict[str, Any]],
) -> None:
    """D4: Exact numeric preservation, transposition catch, inequality/formula lock, unit & leading-zero parity."""
    o_nums, orig_bare_dots = _extract_numeric_multiset(orig_plain)
    c_nums, cand_bare_dots = _extract_numeric_multiset(cand_plain)
    o_words = _extract_word_numbers(orig_plain)
    c_words = _extract_word_numbers(cand_plain)

    # Compare digit multisets, allowing exact integer-word <-> digit swap for small integers (0..25)
    # e.g. `six` <-> `6` is allowed ONLY if value matches and count matches!
    missing_nums: list[str] = []
    added_nums: list[str] = []

    all_keys = set(o_nums.keys()) | set(c_nums.keys())
    for k in sorted(all_keys):
        oc = o_nums.get(k, 0)
        cc = c_nums.get(k, 0)
        if cc < oc:
            diff = oc - cc
            # Could missing digit `k` have been spelled out as a word in candidate (e.g., `6` -> `six`)?
            spelled_gain = max(0, c_words.get(k, 0) - o_words.get(k, 0))
            rem = diff - min(diff, spelled_gain)
            if rem > 0:
                missing_nums.extend([k] * rem)
        elif cc > oc:
            diff = cc - oc
            # Could extra digit `k` have been spelled out in original (e.g., `six` -> `6`)?
            spelled_drop = max(0, o_words.get(k, 0) - c_words.get(k, 0))
            rem = diff - min(diff, spelled_drop)
            if rem > 0:
                added_nums.extend([k] * rem)

    # Also detect small-word cardinal value hallucinations (e.g., `six` -> `seven` or fabricated cardinal counts)
    dropped_words: list[str] = []
    added_words: list[str] = []
    for k in set(o_words.keys()) | set(c_words.keys()):
        if k in {"0", "1"}:
            continue
        ow = o_words.get(k, 0) + o_nums.get(k, 0)
        cw = c_words.get(k, 0) + c_nums.get(k, 0)
        if ow == 0 and cw > 0:
            added_words.append(k)
        elif ow > 0 and cw == 0:
            dropped_words.append(k)
    word_num_shifts: list[str] = []
    # Trigger ONLY on genuine substitution (both dropped and added, e.g. `six -> seven`) or hallucinated cardinal >= 4
    if (dropped_words and added_words) or any(int(x) >= 4 for x in added_words):
        word_num_shifts = [f"-{x}" for x in sorted(dropped_words)] + [f"+{x}" for x in sorted(added_words)]

    # Detect malformed exponentiation corruption (e.g., `tanh(z_k/2) in (-1,1)` -> `(z_k / 2)^(-1,1)`)
    if re.search(r"\^\s*\(\s*-\d+\s*,", cand_plain) and not re.search(r"\^\s*\(\s*-\d+\s*,", orig_plain):
        _add_violation(
            violations,
            "D4",
            "MATH_EXPONENTIATION_CORRUPTION",
            "critical",
            "Interval/function expression was corrupted into malformed exponentiation `^(-a,b)`.",
        )

    # Detect digit transpositions explicitly (e.g. `0.0656` -> `0.0665`)
    transpositions: list[dict[str, str]] = []
    for mn in list(missing_nums):
        for an in list(added_nums):
            if len(mn) >= 4 and len(mn) == len(an) and sorted(mn) == sorted(an) and mn != an:
                transpositions.append({"original": mn, "candidate": an})

    if transpositions:
        _add_violation(
            violations,
            "D4",
            "NUMERIC_DIGIT_TRANSPOSITION",
            "critical",
            "Silent digit transposition detected in quantitative value.",
            {"transpositions": transpositions},
        )
    if missing_nums:
        _add_violation(
            violations,
            "D4",
            "NUMERIC_MISSING_OR_ALTERED",
            "critical",
            f"Source numeric values dropped or mutated: {missing_nums}.",
            {"missing": missing_nums},
        )
    if added_nums:
        _add_violation(
            violations,
            "D4",
            "NUMERIC_HALLUCINATED",
            "critical",
            f"Hallucinated / altered numeric values introduced: {added_nums}.",
            {"added": added_nums},
        )
    if word_num_shifts and not missing_nums and not added_nums:
        # e.g. `six` -> `seven` or `all five clinical cohorts` (`-6`, `+7`, `+5`)
        _add_violation(
            violations,
            "D4",
            "CARDINAL_WORD_SHIFT",
            "critical",
            f"Cardinal count word altered or fabricated: {word_num_shifts}.",
            {"shifts": word_num_shifts},
        )

    # Set-notation & list preservation: `{0, 1}`, `[67,68,69,...]`
    orig_sets = re.findall(r"\{[0-9.,\s+-]+\}|\[[0-9]+(?:\s*,\s*[0-9]+)+\]", orig_plain)
    for st in orig_sets:
        compact = re.sub(r"\s+", "", st)
        if compact not in re.sub(r"\s+", "", cand_plain):
            _add_violation(
                violations,
                "D4",
                "SET_OR_TUPLE_DROPPED",
                "critical",
                f"Mathematical set/tuple `{st}` was dropped or corrupted.",
                {"expected": st},
            )

    # Inequality & ± CI bound lock (`<0.98`, `<= 10^-10`, `p >= 0.11`, `±0.13`)
    o_ineq = _extract_inequality_assertions(orig_plain)
    c_ineq = _extract_inequality_assertions(cand_plain)
    c_ineq_set = Counter(c_ineq)
    o_ineq_set = Counter(o_ineq)
    missing_ineq = list((o_ineq_set - c_ineq_set).elements())
    if missing_ineq:
        # Allow verbal equivalent ONLY for `<=` ("at most") or `>=` ("at least") if NOT flipped to opposite sign or bare `=`
        truly_bad = []
        for op, val in missing_ineq:
            # Explicitly check for flipped inequality or flattened `= val`
            opposite = {"<": ">", "<=": ">=", ">": "<", ">=": "<="}.get(op)
            if opposite and (opposite, val) in c_ineq:
                truly_bad.append(f"FLIPPED {op}{val} -> {opposite}{val}")
            elif op == "±" and f"±" not in cand_plain and "plus or minus" not in cand_plain.lower():
                truly_bad.append(f"LOST_CI_PLUSMINUS ±{val}")
            else:
                truly_bad.append(f"LOST_OR_FLATTENED {op}{val}")
        if truly_bad:
            _add_violation(
                violations,
                "D4",
                "INEQUALITY_OR_CI_CORRUPTED",
                "critical",
                "Inequality bound or ± confidence interval was flipped, flattened, or corrupted.",
                {"issues": truly_bad},
            )

    # Math function preservation (`tanh`, `log`, `exp`, `argmax`, `softmax`, `sqrt`)
    for fn_name in ("tanh", "sigmoid", "softmax", "argmax", "argmin", "log2", "sqrt"):
        if re.search(rf"\b{fn_name}\b", orig_plain) and not re.search(rf"\b{fn_name}\b", cand_plain):
            _add_violation(
                violations,
                "D4",
                "MATH_FUNCTION_OBLITERATED",
                "critical",
                f"Mathematical function `{fn_name}` was destroyed or omitted.",
                {"function": fn_name},
            )

    # Unit drift: `pp` (percentage points) -> `%` (e.g., `-6.21 pp` -> `– 6.21%`)
    orig_pp = re.findall(r"([-+]?\d+(?:\.\d+)?)\s*pp\b", orig_plain)
    for val in orig_pp:
        if not re.search(rf"{re.escape(val)}\s*(?:pp\b|percentage\s+points?)", cand_plain, re.IGNORECASE):
            _add_violation(
                violations,
                "D4",
                "UNIT_PP_VS_PERCENT_DRIFT",
                "critical",
                f"Percentage-point unit `{val} pp` was corrupted (likely conflated with relative `%`).",
                {"expected": f"{val} pp"},
            )

    # Multiplier / factor inversion (`fourfold` -> `one-quarter`, `five-fold` -> `5x`)
    if re.search(r"\bfourfold\b|\b4-?fold\b", orig_plain, re.IGNORECASE):
        if re.search(r"\b(?:one-?quarter|quarter|25%)\b", cand_plain, re.IGNORECASE):
            _add_violation(
                violations,
                "D4",
                "FACTOR_INVERSION_FOURFOLD_VS_QUARTER",
                "critical",
                "Fourfold (75%) reduction was inverted into one-quarter (25%).",
            )
    if re.search(r"\bfive-?fold\b", orig_plain, re.IGNORECASE):
        if re.search(r"\b5x\b", cand_plain, re.IGNORECASE) and not re.search(r"\bfive-?fold\b|\b5-?fold\b", cand_plain, re.IGNORECASE):
            _add_violation(
                violations,
                "D4",
                "FOLD_VS_MULTIPLIER_DRIFT",
                "critical",
                "`five-fold` cross-validation/attribution was corrupted into `5x` multiplier.",
            )

    # Newly fabricated verbal proportion/threshold bounds (`no more than half`, `less than 50%`) absent in original
    cand_vthresh = _VERBAL_THRESHOLD_RE.findall(cand_plain)
    if cand_vthresh and not _VERBAL_THRESHOLD_RE.search(orig_plain):
        if not re.search(r"\b(?:half|50%|0\.5|fifty\s+percent)\b", orig_plain, re.IGNORECASE):
            _add_violation(
                violations,
                "D4",
                "FABRICATED_VERBAL_THRESHOLD",
                "critical",
                f"Fabricated quantitative verbal threshold(s) not present in source: {cand_vthresh[:4]}.",
                {"fabricated": cand_vthresh[:4]},
            )

    # Bare leading decimal dots (`.8745`, `.028`, `.11`) — flag ONLY newly stripped leading zeros (avoids FP on APA/IEEE sources like `.971`)
    new_bare_dots = list((Counter(cand_bare_dots) - Counter(orig_bare_dots)).elements())
    if new_bare_dots:
        _add_violation(
            violations,
            "D4",
            "LEADING_ZERO_STRIPPED",
            "high",
            f"Academic leading zero stripped on decimal(s): {new_bare_dots}.",
            {"bare_decimals": new_bare_dots},
        )


def _check_d5_semantic_polarity(
    orig_plain: str,
    cand_plain: str,
    violations: list[dict[str, Any]],
) -> None:
    """D5: Catch thesis/polarity inversions, boolean negation flips, antonym flips, and domain nonsense."""
    o_low = orig_plain.lower()
    c_low = cand_plain.lower()

    # 1. Thesis-destroying null/parity -> superiority inversion
    null_thesis_re = re.compile(
        r"\b(?:zero\s+standalone\s+quantum\s+gain|no\s+standalone\s+quantum\s+(?:gain|advantage)|"
        r"tied\s+matched\s+classical|statistical\s+parity\s+with\s+(?:matched\s+)?classical|"
        r"no\s+statistically\s+significant\s+(?:gain|advantage|difference))\b"
    )
    claim_win_re = re.compile(r"\b(?:outperformed|surpassed|superior\s+to|beat|exceeded)\b")
    if null_thesis_re.search(o_low):
        # Check if candidate turned a null/parity statement into an unnegated superiority claim
        if claim_win_re.search(c_low) and not re.search(
            r"\b(?:not|never|no|neither|failed\s+to|did\s+not|without)\s+(?:\w+\s+){0,4}(?:outperform|surpass|superior|beat|exceed)",
            c_low,
        ):
            _add_violation(
                violations,
                "D5",
                "THESIS_PARITY_TO_SUPERIORITY_INVERSION",
                "critical",
                "Null/parity scientific claim was inverted into an unnegated superiority/outperformance claim.",
            )

    # 2. Direct boolean negation flip around key phrases (`with <X>` <-> `with no <X>` / `without <X>`)
    for m in re.finditer(r"\bwith\s+(?:live\s+)?([a-z][a-z\-]+(?:\s+[a-z][a-z\-]+){0,2})\b", o_low):
        phrase = m.group(1)
        if phrase.startswith(("no ", "out ")):
            continue
        if re.search(rf"\b(?:with\s+no|without)\s+(?:live\s+)?{re.escape(phrase)}\b", c_low):
            _add_violation(
                violations,
                "D5",
                "BOOLEAN_NEGATION_FLIP",
                "critical",
                f"Positive presence `with {phrase}` was flipped to negated `with no / without {phrase}`.",
                {"phrase": phrase},
            )
    for m in re.finditer(r"\b(?:with\s+no|without)\s+([a-z][a-z\-]+(?:\s+[a-z][a-z\-]+){0,2})\b", o_low):
        phrase = m.group(1)
        if re.search(rf"\bwith\s+{re.escape(phrase)}\b", c_low) and not re.search(
            rf"\b(?:with\s+no|without)\s+{re.escape(phrase)}\b", c_low
        ):
            _add_violation(
                violations,
                "D5",
                "BOOLEAN_NEGATION_FLIP",
                "critical",
                f"Negated condition `without/with no {phrase}` was flipped to positive `with {phrase}`.",
                {"phrase": phrase},
            )

    # 3. Direct scientific antonym & domain mistranslation pairs
    for orig_pat, cand_pat, rule_tag in _DIRECT_ANTONYM_PAIRS:
        if re.search(orig_pat, o_low) and re.search(cand_pat, c_low) and not re.search(cand_pat, o_low):
            _add_violation(
                violations,
                "D5",
                f"ANTONYM_OR_FACT_INVERSION:{rule_tag}",
                "critical",
                f"Detected scientific polarity inversion or domain mistranslation (`{rule_tag}`).",
            )

    # 4. Method-replacement inversion (`Replacing X, Y` -> `X in place of Y`)
    m_rep = re.search(r"\breplacing\s+([^,.;]{4,45}),\s*([^,.;]{4,60})", o_low)
    if m_rep:
        old_method_toks = [w for w in re.findall(r"[a-z]{4,}", m_rep.group(1)) if w not in STOP_WORDS]
        new_method_toks = [w for w in re.findall(r"[a-z]{4,}", m_rep.group(2)) if w not in STOP_WORDS]
        m_ip = re.search(r"([^.;]{4,60})\s+in\s+place\s+of\s+([^.;]{4,60})", c_low)
        if m_ip and old_method_toks and new_method_toks:
            before_ip, after_ip = m_ip.group(1), m_ip.group(2)
            old_in_before = sum(1 for t in old_method_toks if t in before_ip)
            new_in_after = sum(1 for t in new_method_toks if t in after_ip)
            if old_in_before >= 1 and new_in_after >= 1:
                _add_violation(
                    violations,
                    "D5",
                    "METHOD_REPLACEMENT_INVERSION",
                    "critical",
                    "Method replacement direction (`Replacing X, Y`) was inverted (`X in place of Y`).",
                )

    # 5. Self-contradictory `for X rather than premature X` clinical recommendation inversion
    if re.search(r"\bfor\s+(?:the\s+)?(?:roll-?out\s+of\s+)?autonomous\s+clinical\s+care\s+rather\s+than\s+premature\s+autonomous", c_low):
        _add_violation(
            violations,
            "D5",
            "CLINICAL_RECOMMENDATION_SELF_CONTRADICTION",
            "critical",
            "Clinical recommendation inverted into advocating autonomous clinical care rather than premature autonomous clinical care.",
        )

    # 6. Tier-0 hardware modality guardrail (`silicon` introduced when absent from original)
    if "silicon" in c_low and "silicon" not in o_low:
        _add_violation(
            violations,
            "D5",
            "TIER0_SILICON_MODALITY_FABRICATION",
            "critical",
            "Introduced `silicon` hardware modality not present in original (superconducting transmon QPU guardrail).",
        )

    # 7. Fabricated specific named statistical tests (`paired test` -> `paired t-test`, invented ANOVA/Wilcoxon/etc.)
    fabricated_tests: list[str] = []
    for pat, label in _NAMED_STAT_TESTS:
        if re.search(pat, c_low) and not re.search(pat, o_low):
            if label == "t-test" and "paired t-test" in fabricated_tests:
                continue
            fabricated_tests.append(label)
    if fabricated_tests:
        _add_violation(
            violations,
            "D5",
            "FABRICATED_STATISTICAL_TEST",
            "critical",
            f"Fabricated specific statistical test(s) absent from original: {fabricated_tests}.",
            {"fabricated_tests": fabricated_tests},
        )

    # 8. Internal logical retention contradiction (`lost/discarded ... and chose to keep both`)
    m_contra = _RETENTION_CONTRADICTION_RE.search(c_low)
    if m_contra and not _RETENTION_CONTRADICTION_RE.search(o_low):
        _add_violation(
            violations,
            "D5",
            "LOGICAL_RETENTION_CONTRADICTION",
            "critical",
            f"Logical contradiction combining exclusion/loss with retention: `{m_contra.group(0)[:90]}`.",
            {"match": m_contra.group(0)[:120]},
        )


def _check_d6_silent_drops(
    orig_plain: str,
    cand_plain: str,
    violations: list[dict[str, Any]],
) -> None:
    """D6: Catch mid-sentence truncation and silent clause/full-sentence deletions."""
    o_strip = orig_plain.strip()
    c_strip = cand_plain.strip()

    # 1. Mid-sentence truncation check
    if o_strip and o_strip[-1] in ".!?" and c_strip and c_strip[-1] not in ".!?\"'”)]}":
        _add_violation(
            violations,
            "D6",
            "MID_SENTENCE_TRUNCATION",
            "critical",
            f"Candidate ends abruptly without terminal punctuation: `...{c_strip[-40:]}`.",
        )

    # 2. Per-sentence concept recall check (both overall and sentence-unique stems; catches silent drops)
    orig_sents = split_sentences(o_strip, latex_aware=False)
    cand_stems = {w[:5] for w in re.findall(r"[a-z]{4,}", c_strip.lower()) if w not in STOP_WORDS}
    cand_nums = set(re.findall(r"\d+(?:\.\d+)?", c_strip))

    sent_stem_sets: list[set[str]] = []
    stem_doc_freq: Counter[str] = Counter()
    for s in orig_sents:
        st_set = {w.lower()[:5] for w in re.findall(r"[A-Za-z]{4,}", s) if w.lower() not in STOP_WORDS}
        sent_stem_sets.append(st_set)
        for st in st_set:
            stem_doc_freq[st] += 1

    dropped_sents: list[str] = []
    for s, st_set in zip(orig_sents, sent_stem_sets):
        if len(st_set) < 5:
            continue
        overlap = sum(1 for st in st_set if st in cand_stems)
        recall = overlap / len(st_set)
        uniq_stems = {st for st in st_set if stem_doc_freq[st] == 1}
        uniq_recall = (
            sum(1 for st in uniq_stems if st in cand_stems) / len(uniq_stems)
            if len(uniq_stems) >= 5
            else 1.0
        )
        s_nums = set(re.findall(r"\d+(?:\.\d+)?", s))
        num_lost = bool(s_nums and not (s_nums & cand_nums))
        if recall < 0.22 or uniq_recall < 0.16 or (recall < 0.35 and num_lost):
            dropped_sents.append(s[:110])

    if dropped_sents:
        _add_violation(
            violations,
            "D6",
            "SILENT_SENTENCE_OR_CLAUSE_DROP",
            "critical",
            f"Detected {len(dropped_sents)} source sentence(s) whose core propositions vanished from candidate.",
            {"dropped_previews": dropped_sents[:5]},
        )

    # 3. Structured section / footer line drop check (`Index Terms—...`, `Keywords:`, `Results:`, `Conclusions:`)
    def _norm_sec_lbl(lbl: str) -> str:
        low = re.sub(r"\s+", " ", lbl.strip().lower())
        return "conclusion" if low == "conclusions" else low

    orig_sec_labels = sorted({_norm_sec_lbl(m.group(1)) for m in _STRUCTURED_LABEL_RE.finditer(o_strip)})
    if orig_sec_labels:
        cand_sec_labels = {_norm_sec_lbl(m.group(1)) for m in _STRUCTURED_LABEL_RE.finditer(c_strip)}
        dropped_labels: list[str] = []
        for lbl in orig_sec_labels:
            if lbl in cand_sec_labels:
                continue
            # Also check plain phrase match (e.g. `Index Terms` retained without em-dash)
            pat_lbl = r"conclusions?" if lbl == "conclusion" else re.escape(lbl)
            if not re.search(rf"\b{pat_lbl}\b", c_strip, re.IGNORECASE):
                dropped_labels.append(lbl)
        if dropped_labels:
            _add_violation(
                violations,
                "D6",
                "STRUCTURED_SECTION_DROPPED",
                "critical",
                f"Structured section/footer heading(s) silently dropped: {dropped_labels}.",
                {"dropped_sections": dropped_labels},
            )

    # 4. Silent severe tail shrinkage / word-loss floor (`>= 22%` word loss or missing final-sentence anchors)
    ow = len(o_strip.split())
    cw = len(c_strip.split())
    shrink_pct = 100.0 * (cw - ow) / max(ow, 1)

    final_recall = 1.0
    if len(orig_sents) >= 3:
        last_sent = orig_sents[-1]
        last_stems = {w.lower()[:5] for w in re.findall(r"[A-Za-z]{4,}", last_sent) if w.lower() not in STOP_WORDS}
        if len(last_stems) >= 4:
            final_recall = sum(1 for st in last_stems if st in cand_stems) / len(last_stems)
            if final_recall < 0.25 and not dropped_sents:
                _add_violation(
                    violations,
                    "D6",
                    "SILENT_TAIL_DROP",
                    "critical",
                    f"Final sentence anchors vanished from candidate (recall={final_recall:.2f}).",
                    {"final_sentence": last_sent[:120], "recall": round(final_recall, 3)},
                )

    if ow >= 45:
        has_quillbot_bloat = bool(QUILLBOT_CLEFT_RE.search(o_strip))
        if shrink_pct <= -28.0 or (shrink_pct <= -22.0 and (not has_quillbot_bloat or final_recall < 0.45)):
            _add_violation(
                violations,
                "D6",
                "SILENT_TAIL_TRUNCATION",
                "critical",
                f"Severe word-count shrinkage ({shrink_pct:+.1f}%, {ow} -> {cw}w) indicates silent deletion/truncation.",
                {"orig_words": ow, "cand_words": cw, "delta_pct": round(shrink_pct, 2)},
            )


def _check_d7_grammar_dashes_runons(
    orig_plain: str,
    cand_plain: str,
    max_sentence_words: int,
    violations: list[dict[str, Any]],
) -> None:
    """D7: Catch stutters, typos, fused sentences, prose dashes, and >max_sentence_words run-ons."""
    for pat in _STUTTER_PATTERNS:
        m = pat.search(cand_plain)
        if m and not pat.search(orig_plain):
            _add_violation(
                violations,
                "D7",
                "GRAMMAR_STUTTER_OR_TAUTOLOGY",
                "critical",
                f"Detected stutter/tautology artifact: `{m.group(0)}`.",
                {"match": m.group(0)},
            )
            break

    flu6_det_hits = find_flu6_double_determiners(orig_plain, cand_plain)
    if flu6_det_hits:
        _add_violation(
            violations,
            "D7",
            "FLU6_DOUBLE_DETERMINER_ARTIFACT",
            "critical",
            f"FLU-6 consecutive/mismatched double-determiner artifact detected: {flu6_det_hits}.",
            {"matches": flu6_det_hits},
        )

    typo_hits = [m.group(0) for m in _KNOWN_TYPOS_RE.finditer(cand_plain) if not re.search(re.escape(m.group(0)), orig_plain, re.IGNORECASE)]
    if typo_hits:
        _add_violation(
            violations,
            "D7",
            "ORTHOGRAPHY_OR_TYPO_REGRESSION",
            "critical",
            f"Detected spelling/nonsense regression: {typo_hits}.",
            {"typos": typo_hits},
        )

    # Prose dashes: Unicode em-dash, LaTeX triple dash, spaced en-dash/hyphen (` – `, ` - `), stray `--`
    # Exempt source-native IEEE section headers (`Abstract—`, `Index Terms—`, `Keywords—`) when already in original!
    cand_for_dashes = cand_plain
    if _IEEE_HEADER_EMDASH_RE.search(orig_plain):
        cand_for_dashes = _IEEE_HEADER_EMDASH_RE.sub(r"\1\2:", cand_for_dashes)

    dash_hits: list[str] = []
    if "—" in cand_for_dashes or "---" in cand_for_dashes:
        dash_hits.append("em_dash")
    if re.search(r"(?:^|\s)[–—](?:\s|$)", cand_for_dashes):
        dash_hits.append("spaced_en_or_em_dash")
    if re.search(r"(?<!\d)--(?!\d)", cand_for_dashes):
        dash_hits.append("double_hyphen")
    if " - " in cand_for_dashes and " - " not in orig_plain:
        dash_hits.append("spaced_hyphen")
    if dash_hits:
        _add_violation(
            violations,
            "D7",
            "PROSE_DASH_VIOLATION",
            "critical",
            f"Prohibited prose dash/spaced-hyphen punctuation detected: {dash_hits}.",
            {"kinds": dash_hits},
        )

    # High-precision subject-verb agreement & POS regressions absent from original
    gram_reg_hits: list[dict[str, str]] = []
    for pat, tag in _GRAMMAR_REGRESSION_PATTERNS:
        m_gr = pat.search(cand_plain)
        if m_gr and not pat.search(orig_plain):
            gram_reg_hits.append({"tag": tag, "match": m_gr.group(0)})
    if gram_reg_hits:
        _add_violation(
            violations,
            "D7",
            "GRAMMAR_AGREEMENT_REGRESSION",
            "high",
            f"Detected agreement or part-of-speech regression: {[h['match'] for h in gram_reg_hits]}.",
            {"regressions": gram_reg_hits},
        )

    # Fused sentence / comma splice before Phase/Stage transition (e.g. `), Phase 1` or `(Consort-Ai) as Late`)
    if re.search(r"\),\s*Phase\s+\d", cand_plain):
        _add_violation(
            violations,
            "D7",
            "COMMA_SPLICE_OR_FUSED_SENTENCE",
            "high",
            "Detected comma splice fusing independent clinical phase sentence (`), Phase N`).",
        )

    # Parenthetical bare conjunction artifact (e.g., `(as well as)`)
    paren_conj_re = re.compile(r"\(\s*(?:as\s+well\s+as|and|or|but)\s*\)", re.IGNORECASE)
    if paren_conj_re.search(cand_plain) and not paren_conj_re.search(orig_plain):
        _add_violation(
            violations,
            "D7",
            "PARENTHETICAL_CONJUNCTION_ARTIFACT",
            "high",
            "Awkward parenthetical conjunction injected into prose (e.g. `(as well as)`).",
            {"matches": paren_conj_re.findall(cand_plain)},
        )

    # Run-on sentences (adapt ceiling cleanly if original itself already exceeded 45w)
    orig_sents = split_sentences(orig_plain, latex_aware=False)
    cand_sents = split_sentences(cand_plain, latex_aware=False)
    orig_max = max((len(s.split()) for s in orig_sents), default=0)
    hard_runon_cap = max(max_sentence_words + 10, orig_max + 12)
    warn_runon_cap = max(max_sentence_words, orig_max + 5)

    cand_max = max((len(s.split()) for s in cand_sents), default=0)
    if cand_max > hard_runon_cap:
        _add_violation(
            violations,
            "D7",
            "RUN_ON_SENTENCE_EXCEEDS_HARD_CAP",
            "critical",
            f"Candidate contains a {cand_max}-word run-on sentence (hard cap {hard_runon_cap}w).",
            {"max_sentence_words": cand_max, "hard_cap": hard_runon_cap},
        )
    elif cand_max > warn_runon_cap:
        _add_violation(
            violations,
            "D7",
            "LONG_SENTENCE_WARNING",
            "warning",
            f"Candidate sentence length {cand_max}w exceeds target cap {warn_runon_cap}w.",
            {"max_sentence_words": cand_max, "target_cap": warn_runon_cap},
        )


def _check_d8_register_and_bloat(
    orig_plain: str,
    cand_plain: str,
    voice_policy: str,
    max_word_expansion_pct: float,
    violations: list[dict[str, Any]],
) -> None:
    """D8: Enforce third-person register, zero `&`/`and/or`, scare-quote restraint, and word bloat cap."""
    second_p_re = re.compile(r"\b(?:you|your|yours|yourself)\b", re.IGNORECASE)
    # Require uppercase `I` (never lowercase math variable `i` or `(i)`) and ignore Roman numeral `Type I / Phase I`
    first_p_re = re.compile(
        r"(?:\b(?:we|our|ours|ourselves|us|my|mine|myself)\b)|"
        r"(?<!Type )(?<!Phase )(?<!Stage )(?<!Table )(?<!Class )(?<!Section )(?<!Part )\bI\b",
    )
    first_p_ci_re = re.compile(r"\b(?:we|our|ours|ourselves|us|my|mine|myself)\b", re.IGNORECASE)

    def _find_first_person(txt: str) -> list[str]:
        no_math = _INLINE_MATH_RE.sub(" ", txt)
        no_roman = re.sub(r"\(\s*i+\s*\)", " ", no_math, flags=re.IGNORECASE)
        hits = first_p_ci_re.findall(no_roman)
        hits.extend(re.findall(r"(?<!Type )(?<!Phase )(?<!Stage )(?<!Table )(?<!Class )(?<!Section )(?<!Part )\bI\b", no_roman))
        return hits

    if second_p_re.search(cand_plain) and not second_p_re.search(orig_plain):
        _add_violation(
            violations,
            "D8",
            "SECOND_PERSON_PRONOUN_INTRUSION",
            "critical",
            "Second-person pronoun (`you`/`your`) injected into academic prose.",
            {"hits": second_p_re.findall(cand_plain)},
        )
    if voice_policy == "third_person_strict":
        cand_fp = _find_first_person(cand_plain)
        orig_fp = _find_first_person(orig_plain)
        if cand_fp and not orig_fp:
            _add_violation(
                violations,
                "D8",
                "FIRST_PERSON_PRONOUN_INTRUSION",
                "critical",
                "First-person pronoun (`we`/`our`/`us`/`I`) injected under strict third-person policy.",
                {"hits": cand_fp},
            )

    if re.search(r"(?<!\\)&", cand_plain) and not re.search(r"(?<!\\)&", orig_plain):
        _add_violation(
            violations,
            "D8",
            "UNESCAPED_AMPERSAND",
            "high",
            "Informal/unescaped `&` symbol injected into prose.",
        )

    orig_and_or = len(re.findall(r"\band/or\b", orig_plain, re.IGNORECASE))
    cand_and_or = len(re.findall(r"\band/or\b", cand_plain, re.IGNORECASE))
    if cand_and_or > orig_and_or:
        _add_violation(
            violations,
            "D8",
            "INFORMAL_AND_OR",
            "high",
            f"Informal `and/or` usage increased ({orig_and_or} -> {cand_and_or}) in academic prose.",
            {"orig_count": orig_and_or, "cand_count": cand_and_or},
        )

    # Informal English contractions injected under academic register (`didn't`, `wasn't`, `isn't`, `can't`, `don't`, ...)
    if voice_policy != "casual":
        o_cont = Counter(m.group(0).lower().replace("’", "'") for m in _CONTRACTION_RE.finditer(orig_plain))
        c_cont = Counter(m.group(0).lower().replace("’", "'") for m in _CONTRACTION_RE.finditer(cand_plain))
        new_cont = list((c_cont - o_cont).elements())
        if new_cont:
            _add_violation(
                violations,
                "D8",
                "INFORMAL_CONTRACTION_INTRUSION",
                "high",
                f"Informal contraction(s) injected into academic prose: {sorted(set(new_cont))}.",
                {"contractions": sorted(set(new_cont))},
            )

    orig_quotes = len(re.findall(r'"[^"]{2,40}"', orig_plain))
    cand_quotes = len(re.findall(r'"[^"]{2,40}"', cand_plain))
    if cand_quotes - orig_quotes >= 2:
        _add_violation(
            violations,
            "D8",
            "SCARE_QUOTE_INFLATION",
            "high",
            f"Candidate injected {cand_quotes - orig_quotes} new scare-quoted phrases.",
            {"orig_quotes": orig_quotes, "cand_quotes": cand_quotes},
        )

    ow = max(1, len(orig_plain.split()))
    cw = len(cand_plain.split())
    delta_pct = 100.0 * (cw - ow) / ow
    if delta_pct > max_word_expansion_pct and ow >= 20:
        sev = "critical" if delta_pct > max_word_expansion_pct + 20.0 else "warning"
        _add_violation(
            violations,
            "D8",
            "WORD_BLOAT_EXCEEDS_CAP",
            sev,
            f"Word count expanded by {delta_pct:+.1f}% ({ow} -> {cw}w), exceeding cap +{max_word_expansion_pct:.0f}%.",
            {"orig_words": ow, "cand_words": cw, "delta_pct": round(delta_pct, 2)},
        )


def _check_d9_paragraph_parity(
    original: str,
    candidate: str,
    violations: list[dict[str, Any]],
) -> None:
    """D9: Paragraph count parity and stray punctuation-only paragraphs."""
    orig_paras = [p.strip() for p in re.split(r"\n\s*\n+", original.strip()) if p.strip()]
    cand_paras = [p.strip() for p in re.split(r"\n\s*\n+", candidate.strip()) if p.strip()]
    if len(orig_paras) != len(cand_paras):
        _add_violation(
            violations,
            "D9",
            "PARAGRAPH_COUNT_MISMATCH",
            "critical",
            f"Paragraph count changed from {len(orig_paras)} to {len(cand_paras)}.",
            {"expected": len(orig_paras), "got": len(cand_paras)},
        )
    for idx, cp in enumerate(cand_paras):
        if len(re.findall(r"[A-Za-z0-9]", cp)) == 0:
            _add_violation(
                violations,
                "D9",
                "STRAY_PUNCTUATION_PARAGRAPH",
                "critical",
                f"Paragraph {idx + 1} contains only stray punctuation (`{cp}`).",
            )


def _check_d10_ordinals_and_enums(
    orig_plain: str,
    cand_plain: str,
    document_enum_ledger: dict[str, Any] | None,
    violations: list[dict[str, Any]],
) -> None:
    """D10: Catch within-span ordinal/RQ/Phase shifts and cross-span enumeration collisions."""
    # Check RQ1..RQ9, Phase 1..9, Stage 0..9 exact index-set preservation (allows clean back-references!)
    for prefix in ("RQ", "Phase", "Stage"):
        pat = re.compile(rf"\b{prefix}\s*(\d+)\b", re.IGNORECASE)
        o_vals = set(pat.findall(orig_plain))
        c_vals = set(pat.findall(cand_plain))
        if o_vals and o_vals != c_vals:
            _add_violation(
                violations,
                "D10",
                f"ENUM_INDEX_SHIFT:{prefix}",
                "critical",
                f"{prefix} enumeration index set changed (`{sorted(o_vals)}` -> `{sorted(c_vals)}`).",
                {"expected": sorted(o_vals), "got": sorted(c_vals)},
            )

    # Check explicit caveat/gap ordinal shifts (`third gap` -> `fourth limitation`)
    gap_ord_re = re.compile(
        r"\b(first|second|third|fourth|fifth|firstly|secondly|thirdly|fourthly)\s+"
        r"(?:gap|limitation|caveat|contribution|stage|phase|finding)\b",
        re.IGNORECASE,
    )
    o_ords = [_ORDINAL_MAP[m.group(1).lower()] for m in gap_ord_re.finditer(orig_plain)]
    c_ords = [_ORDINAL_MAP[m.group(1).lower()] for m in gap_ord_re.finditer(cand_plain)]
    if o_ords and c_ords and set(o_ords) != set(c_ords):
        _add_violation(
            violations,
            "D10",
            "ORDINAL_DISCOURSE_SHIFT",
            "critical",
            f"Discourse ordinal shifted (`{o_ords}` -> `{c_ords}`).",
            {"expected": o_ords, "got": c_ords},
        )

    # Cross-span ledger check (optional)
    if document_enum_ledger:
        used_ords = set(document_enum_ledger.get("used_discourse_ordinals", []))
        m_lead = re.match(r"^\s*(Firstly|Secondly|Thirdly|Fourthly|Fifthly)\b", cand_plain)
        if m_lead:
            ord_num = _ORDINAL_MAP[m_lead.group(1).lower()]
            if ord_num in used_ords:
                _add_violation(
                    violations,
                    "D10",
                    "CROSS_SPAN_ORDINAL_COLLISION",
                    "high",
                    f"Leading ordinal `{m_lead.group(1)}` collides with an earlier span in the same section.",
                )


def verify_span_invariants(
    original: str,
    candidate: str,
    sentinel_map: dict[str, str] | None = None,
    voice_policy: str = "third_person_strict",
    max_sentence_words: int = 45,
    max_word_expansion_pct: float = 25.0,
    document_enum_ledger: dict[str, Any] | None = None,
    include_mode_b_delta: bool = True,
    context_before: str = "",
    context_after: str = "",
    extra_protected_terms: list[str] | None = None,
    protected_terms: list[str] | None = None,
) -> dict[str, Any]:
    """Run all 10 deterministic D1-D10 gates + Mode B before/after risk delta on a candidate rewrite."""
    violations: list[dict[str, Any]] = []

    # D1 first (restores sentinels if provided!)
    eval_cand, sentinel_res = _check_d1_markup_and_sentinels(original, candidate, sentinel_map, violations)

    is_latex = is_latex_text(original)
    orig_plain = strip_latex_to_plain(original) if is_latex else re.sub(r"[ \t]+", " ", original).strip()
    cand_plain = strip_latex_to_plain(eval_cand) if is_latex else re.sub(r"[ \t]+", " ", eval_cand).strip()

    merged_user_terms: list[str] = []
    for src_t in (extra_protected_terms, protected_terms):
        if src_t:
            merged_user_terms.extend(str(t) for t in src_t if t and str(t).strip())

    # D2 - D10
    _check_d2_casing(orig_plain, cand_plain, violations, original_raw=original, eval_cand_raw=eval_cand)
    _check_d3_entities(
        orig_plain,
        cand_plain,
        violations,
        original_raw=original,
        eval_cand_raw=eval_cand,
        extra_protected_terms=merged_user_terms or None,
    )
    _check_d4_numbers_inequalities_units(orig_plain, cand_plain, violations)
    _check_d5_semantic_polarity(orig_plain, cand_plain, violations)
    _check_d6_silent_drops(orig_plain, cand_plain, violations)
    _check_d7_grammar_dashes_runons(orig_plain, cand_plain, max_sentence_words, violations)
    _check_d8_register_and_bloat(orig_plain, cand_plain, voice_policy, max_word_expansion_pct, violations)
    _check_d9_paragraph_parity(original, eval_cand, violations)
    _check_d10_ordinals_and_enums(orig_plain, cand_plain, document_enum_ledger, violations)

    critical = [v for v in violations if v["severity"] == "critical"]
    high = [v for v in violations if v["severity"] == "high"]
    warnings = [v for v in violations if v["severity"] == "warning"]
    defects_by_code: dict[str, list[dict[str, Any]]] = {}
    for v in violations:
        defects_by_code.setdefault(v["code"], []).append(v)

    # Strict fail-closed gate: ANY critical or high defect fails the candidate!
    passed = (len(critical) == 0) and (len(high) == 0)

    # Stylometric & Mode B risk comparison (including Rule BB-4 seam-window evaluation when context provided)
    trigram_jacc = round(compute_trigram_jaccard(orig_plain, cand_plain), 4)
    ow = max(1, len(orig_plain.split()))
    cw = len(cand_plain.split())
    word_delta_pct = round(100.0 * (cw - ow) / ow, 2)

    mode_b_delta = None
    target_band_proximity = 0.0
    if include_mode_b_delta:
        def _assemble(mid: str) -> str:
            parts = [p.strip() for p in (context_before, mid, context_after) if p and p.strip()]
            return " ".join(parts)

        orig_sc = score_passage(_assemble(orig_plain), mode="zero_ml", strip_latex=False)
        cand_sc = score_passage(_assemble(cand_plain), mode="zero_ml", strip_latex=False)
        seam_ok = cand_sc["p_risk"] <= 0.42 or cand_sc["p_risk"] <= orig_sc["p_risk"]
        mode_b_delta = {
            "original_p_risk": orig_sc["p_risk"],
            "candidate_p_risk": cand_sc["p_risk"],
            "delta_p_risk": round(cand_sc["p_risk"] - orig_sc["p_risk"], 4),
            "original_verdict": orig_sc["verdict"],
            "candidate_verdict": cand_sc["verdict"],
            "candidate_spin_alert": cand_sc["features"]["paraphrase_spin"]["alert"],
            "seam_window_ok": seam_ok,
        }
        target_band_proximity = _compute_target_band_proximity(
            cand_sc["features"]["stylometry"],
            trigram_jacc,
            word_delta_pct,
        )

    return {
        "passed": passed,
        "restored_candidate": eval_cand,
        "critical_count": len(critical),
        "high_count": len(high),
        "warning_count": len(warnings),
        "defect_codes_triggered": sorted(defects_by_code.keys()),
        "violations": violations,
        "defects_by_code": defects_by_code,
        "sentinel_check": sentinel_res,
        "trigram_jaccard_vs_original": trigram_jacc,
        "word_delta_pct": word_delta_pct,
        "mode_b_delta": mode_b_delta,
        "target_band_proximity": round(target_band_proximity, 4),
    }


def _compute_target_band_proximity(
    sty: dict[str, Any],
    trigram_jacc: float,
    word_delta_pct: float,
) -> float:
    """Return 0.0-1.0 composite proximity to calibrated Walter-parity Q1 academic target bands."""
    bands = load_calibrated_data()["target_bands"]

    def _band_score(val: float, lo: float, hi: float, slack: float) -> float:
        if lo <= val <= hi:
            return 1.0
        dist = (lo - val) if val < lo else (val - hi)
        return max(0.0, 1.0 - dist / max(slack, 1e-6))

    scores = [
        _band_score(sty.get("cv_sl", 0.0), bands["sentence_length_cv"][0], bands["sentence_length_cv"][1], 0.25),
        _band_score(sty.get("mtld", 200.0), bands["mtld"][0], bands["mtld"][1], 80.0),
        _band_score(sty.get("func_word_pct", 28.0), bands["func_word_pct"][0], bands["func_word_pct"][1], 15.0),
        _band_score(sty.get("passive_pct", 20.0), bands["passive_pct"][0], bands["passive_pct"][1], 25.0),
        _band_score(trigram_jacc, bands["trigram_jaccard_vs_source"][0], bands["trigram_jaccard_vs_source"][1], 0.35),
        _band_score(word_delta_pct, bands["word_delta_pct_target"][0], bands["word_delta_pct_target"][1], 25.0),
    ]
    return sum(scores) / len(scores)


def rank_candidates(
    original: str,
    candidates: list[str | dict[str, Any]],
    sentinel_map: dict[str, str] | None = None,
    voice_policy: str = "third_person_strict",
    context_before: str = "",
    context_after: str = "",
    document_enum_ledger: dict[str, Any] | None = None,
    extra_protected_terms: list[str] | None = None,
    protected_terms: list[str] | None = None,
) -> dict[str, Any]:
    """Verify and rank multiple rewrite candidates for one span.

    Hard-rejects any candidate with D1-D10 critical/high defects, then ranks passing candidates by:
    composite = risk reduction + target-band proximity + zero Purple-spin bonus.
    """
    evaluated: list[dict[str, Any]] = []
    for idx, item in enumerate(candidates, start=1):
        if isinstance(item, str):
            cid, ctxt = f"cand_{idx}", item
        else:
            cid = str(item.get("id") or item.get("candidate_id") or f"cand_{idx}")
            if "text" in item and item["text"] is not None:
                ctxt = str(item["text"])
            elif "frozen_rewrite" in item and item["frozen_rewrite"] is not None:
                ctxt = str(item["frozen_rewrite"])
            else:
                ctxt = ""
        ver = verify_span_invariants(
            original=original,
            candidate=ctxt,
            sentinel_map=sentinel_map,
            voice_policy=voice_policy,
            context_before=context_before,
            context_after=context_after,
            document_enum_ledger=document_enum_ledger,
            include_mode_b_delta=True,
            extra_protected_terms=extra_protected_terms,
            protected_terms=protected_terms,
        )
        mb = ver["mode_b_delta"] or {}
        delta_p = float(mb.get("delta_p_risk", 0.0))
        spin_pen = -0.35 if mb.get("candidate_spin_alert") else 0.0
        warn_pen = -0.05 * ver["warning_count"]
        # Higher composite is better
        composite = (-delta_p) + 0.50 * ver["target_band_proximity"] + spin_pen + warn_pen
        evaluated.append({
            "candidate_id": cid,
            "passed": ver["passed"],
            "composite_score": round(composite, 4),
            **ver,
        })

    ranked = sorted(
        evaluated,
        key=lambda x: (0 if x["passed"] else 1, -x["composite_score"]),
    )
    passing = [c for c in ranked if c["passed"]]
    selected = passing[0] if passing else None
    return {
        "has_passing_candidate": selected is not None,
        "selected_candidate_id": selected["candidate_id"] if selected else None,
        "selected_text": selected["restored_candidate"] if selected else None,
        "passing_count": len(passing),
        "total_candidates": len(evaluated),
        "ranked_candidates": ranked,
    }


# Public alias matching cross-module contract (`invariants.check_invariants(..., extra_protected_terms=None)`)
check_invariants = verify_span_invariants
