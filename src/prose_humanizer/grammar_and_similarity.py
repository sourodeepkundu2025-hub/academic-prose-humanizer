"""Offline Academic Grammar, Style, Register & N-Gram Originality/Similarity Checker.

100% pure Python stdlib — zero external API calls, zero vendor lock-in:
1. `check_grammar_and_style(...)`: detects Title-Case explosions, lowercase sentence starts,
   repeated consecutive words, >45w run-ons, comma splices, mixed UK/US spelling,
   unbalanced LaTeX braces/math delimiters, whitespace/punctuation hygiene, prose dashes,
   promotional hype, Kobak-2025/WP:AISIGNS clichés, 1st/2nd-person voice violations,
   and passive-voice balance advisories.
2. `check_similarity(...)`: computes k-shingle Jaccard containment & exact contiguous
   overlap spans against supplied reference documents/passages and/or Turnitin Similarity maps.
"""

from __future__ import annotations

import math
import re
from typing import Any

from prose_humanizer.features import (
    COPULA_AVOIDANCE_RE,
    DIDACTIC_OPENER_RE,
    EMPTY_FILLER_RE,
    HYPE_CLAIM_RE,
    QUILLBOT_CLEFT_RE,
    STOP_WORDS,
    SUPERFICIAL_ING_RE,
    extract_window_features,
    load_calibrated_data,
)
from prose_humanizer.locks_and_freeze import (
    INLINE_MATH_RE,
    SENTINEL_RE,
    freeze_protected_tokens,
    is_latex_text,
    split_sentences,
    strip_latex_to_plain,
)
from prose_humanizer.providers import _KOBAK_REPLACEMENTS, _UK_TO_US_MAP

# Reverse US -> UK spelling lookup built cleanly from canonical UK -> US table
_US_TO_UK_MAP: dict[str, str] = {us: uk for uk, us in _UK_TO_US_MAP.items()}

_CONTRACTIONS_MAP: dict[str, str] = {
    "didn't": "did not",
    "wasn't": "was not",
    "weren't": "were not",
    "isn't": "is not",
    "aren't": "are not",
    "can't": "cannot",
    "won't": "will not",
    "don't": "do not",
    "doesn't": "does not",
    "hasn't": "has not",
    "haven't": "have not",
    "hadn't": "had not",
    "wouldn't": "would not",
    "couldn't": "could not",
    "shouldn't": "should not",
    "it's": "it is",
    "that's": "that is",
    "there's": "there is",
    "we're": "we are",
    "they're": "they are",
    "you're": "you are",
    "i'm": "I am",
    "we've": "we have",
    "they've": "they have",
}
_CONTRACTION_PAT = re.compile(
    r"\b(" + "|".join(re.escape(k).replace("'", r"['’]") for k in sorted(_CONTRACTIONS_MAP, key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)
_AND_OR_RE = re.compile(r"\band/or\b", re.IGNORECASE)
_PREAMBLE_LINE_RE = re.compile(
    r"^\s*(?:"
    r"(?:Beginning|Start|Output|Response|Rewrite|Rewritten|Revised|Humanized)(?:\s+(?:text|version|output|passage|draft))?\s*(?::[ \t]*\n?|\n+)"
    r"|Here\s+is\s+(?:the\s+|a\s+)?(?:rewritten|revised|humanized|updated|edited|paraphrased)[^\n]*?(?::[ \t]*\n?|\n+)"
    r"|(?:Sure|Certainly)[,!:]\s*(?:here\s+is\b)[^\n]*?(?::[ \t]*\n?|\n+)"
    r")",
    re.IGNORECASE,
)
_IEEE_HEADER_DASH_RE = re.compile(r"(?:^|\n)\s*(?:Abstract|Index\s+Terms|Keywords)—", re.IGNORECASE)
_BARE_MATH_CMD_RE = re.compile(
    r"\\(?:sqrt|eps|epsilon|varepsilon|frac|tanh|leq?|geq?|pm)\b"
)
_ALL_MATH_AND_CODE_RE = re.compile(
    r"\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)|(?<!\\)\$(?!\s)(?:\\.|[^$\n\\])+?(?<!\s)\$|"
    r"\\(?:cite[a-zA-Z]*(?:\[[^\]]*\])*|ref|eqref|pageref|autoref|cref|Cref|label|texttt|url|href)\{[^}]*\}|`[^`]+`"
)
_SAFE_FILLER_REPLACEMENTS: dict[str, str] = {
    "due to the fact that": "because",
    "are able to": "can",
    "is able to": "can",
    "in order to": "to",
}
_GRAMMAR_AGREEMENT_RE = re.compile(
    r"\b(?:one\s+(?:potential|possible|practical|logical|important|key)\s+next\s+steps|"
    r"(?:prediction|classification|performance|accuracy|result|outcome|evidence|model|method)\s+remain\s+(?:unproven|unestablished|unclear|unknown|limited|uncertain)|"
    r"mechanistically\s+rationale)\b",
    re.IGNORECASE,
)


def _match_case_grammar(src: str, repl: str) -> str:
    if not src:
        return repl
    if src.isupper() and len(src) > 1:
        return repl.upper()
    if src[0].isupper():
        return repl[0].upper() + repl[1:]
    return repl

_TITLECASE_STOPWORDS = frozenset({
    "The", "Of", "To", "For", "In", "On", "At", "By", "With", "From", "Into", "As",
    "And", "Or", "But", "Than", "Rather", "Should", "Must", "Will", "Can", "May",
    "Using", "Based", "Across", "Within", "Without", "Under", "Over", "Between",
    "Already", "Exists", "Support", "Late", "Possible", "Roll", "Out", "Their",
    "These", "Those", "This", "That", "Which", "Where", "When", "While", "Both",
})

_SENT_ABBREV_RE = re.compile(
    r"(?:et\s+al\.|e\.g\.|i\.e\.|vs\.|cf\.|etc\.|Fig\.|Figs\.|Tab\.|Sec\.|Eq\.|No\.|Vol\.|approx\.)$"
)

_PROMO_HYPE_RE = re.compile(
    r"\b(?:groundbreaking|revolutionary|revolutionize|seamless|seamlessly|game[- ]changing|"
    r"unprecedented|cutting[- ]edge|transformative|ever[- ]evolving|"
    r"delv(?:e|es|ed|ing)\s+into|delve|delves|delving|"
    r"quantum\s+advantage|quantum\s+superiority|paradigm[- ]shifting)\b",
    re.IGNORECASE,
)

_PHRASAL_HYPE_REPLACEMENTS: dict[str, str] = {
    "delve into": "examine",
    "delves into": "examines",
    "delved into": "examined",
    "delving into": "examining",
}

_SECOND_PERSON_RE = re.compile(r"\b(?:you|your|yours|yourself|yourselves)\b", re.IGNORECASE)
_FIRST_PERSON_WORDS_RE = re.compile(r"\b(?:we|our|ours|ourselves|us|my|mine|myself)\b", re.IGNORECASE)
_FIRST_PERSON_I_RE = re.compile(
    r"(?<!Type )(?<!Phase )(?<!Stage )(?<!Table )(?<!Class )(?<!Section )(?<!Part )\bI\b"
)
_INLINE_MATH_RE = INLINE_MATH_RE

_COMMA_SPLICE_CONJ_ADV_RE = re.compile(
    r"[a-z0-9)\]]+,\s+(?:however|therefore|thus|hence|consequently|furthermore|moreover|nevertheless|nonetheless),\s+[A-Za-z]",
    re.IGNORECASE,
)
_COMMA_SPLICE_PHASE_RE = re.compile(r"\),\s*Phase\s+\d+\b")
_COMMA_SPLICE_PRON_RE = re.compile(
    r"\b[a-z]{4,}\s+[a-z]{3,},\s+(?:it|they|this|these|he|she)\s+"
    r"(?:is|are|was|were|has|have|had|can|will|does|did|shows|provides|reaches|improves|demonstrates)\b",
    re.IGNORECASE,
)


def _count_syllables(word: str) -> int:
    w = re.sub(r"[^a-z]", "", word.lower())
    if not w:
        return 0
    if len(w) <= 3:
        return 1
    w = re.sub(r"(?:[^laeiouy]es|ed|[^laeiouy]e)$", "", w)
    w = re.sub(r"^y", "", w)
    groups = re.findall(r"[aeiouy]{1,2}", w)
    return max(1, len(groups))


def _estimate_fk_grade(plain: str, n_words: int, n_sents: int) -> float:
    if n_words == 0 or n_sents == 0:
        return 0.0
    words = re.findall(r"[A-Za-z]+", plain)
    if not words:
        return 0.0
    syllables = sum(_count_syllables(w) for w in words)
    grade = 0.39 * (n_words / n_sents) + 11.8 * (syllables / len(words)) - 15.59
    return round(max(0.0, grade), 2)


def _check_latex_delimiters(text: str) -> list[dict[str, Any]]:
    """Detect unclosed `{` / `}` braces or unbalanced `$` math delimiters (ignoring comments and escapes)."""
    issues: list[dict[str, Any]] = []
    # Strip LaTeX comments while preserving character offsets
    chars = list(text)
    in_comment = False
    for idx, ch in enumerate(chars):
        if ch == "%" and (idx == 0 or chars[idx - 1] != "\\"):
            in_comment = True
        if ch == "\n":
            in_comment = False
        if in_comment:
            chars[idx] = " "
    cleaned = "".join(chars)

    # Check braces `{` and `}`
    brace_stack: list[int] = []
    i = 0
    n = len(cleaned)
    while i < n:
        ch = cleaned[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "{":
            brace_stack.append(i)
        elif ch == "}":
            if brace_stack:
                brace_stack.pop()
            else:
                issues.append({
                    "category": "latex_syntax",
                    "severity": "critical",
                    "message": "Unmatched closing brace `}` in LaTeX/text.",
                    "span_text": text[max(0, i - 10) : min(n, i + 10)],
                    "start": i,
                    "end": i + 1,
                    "suggestion": "Remove stray `}` or add matching opening `{`.",
                })
        i += 1
    for open_pos in brace_stack[:5]:
        issues.append({
            "category": "latex_syntax",
            "severity": "critical",
            "message": "Unclosed opening brace `{` in LaTeX/text.",
            "span_text": text[open_pos : min(n, open_pos + 24)],
            "start": open_pos,
            "end": open_pos + 1,
            "suggestion": "Close the LaTeX group with a matching `}`.",
        })

    # Check math `$` parity (skip escaped `\$` and display `$$`)
    dollar_positions: list[int] = []
    i = 0
    while i < n:
        ch = cleaned[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "$":
            if i + 1 < n and cleaned[i + 1] == "$":
                # Display math delimiter `$$`
                dollar_positions.append(-(i + 1))  # negative encodes display `$$`
                i += 2
                continue
            dollar_positions.append(i)
        i += 1

    inline_dollars = [p for p in dollar_positions if p >= 0]
    display_dollars = [-(p) - 1 for p in dollar_positions if p < 0]
    if len(inline_dollars) % 2 != 0:
        pos = inline_dollars[-1]
        issues.append({
            "category": "latex_syntax",
            "severity": "critical",
            "message": "Unbalanced inline math delimiter `$` (odd count detected).",
            "span_text": text[max(0, pos - 8) : min(n, pos + 20)],
            "start": pos,
            "end": pos + 1,
            "suggestion": "Pair every inline `$` math delimiter or escape currency symbols as `\\$`.",
        })
    if len(display_dollars) % 2 != 0:
        pos = display_dollars[-1]
        issues.append({
            "category": "latex_syntax",
            "severity": "critical",
            "message": "Unbalanced display math delimiter `$$` (odd count detected).",
            "span_text": text[max(0, pos - 8) : min(n, pos + 20)],
            "start": pos,
            "end": min(n, pos + 2),
            "suggestion": "Close the display math block with a matching `$$`.",
        })
    return issues


def check_grammar_and_style(
    text: str,
    *,
    voice_policy: str = "third_person_strict",
    spelling_preference: str = "auto",
) -> dict[str, Any]:
    """Run comprehensive offline grammar, mechanics, spelling, LaTeX, and scholarly style checks."""
    raw = text or ""
    is_tex = is_latex_text(raw)
    plain = strip_latex_to_plain(raw) if is_tex else raw

    raw_issues: list[dict[str, Any]] = []

    def _add(
        category: str,
        severity: str,
        message: str,
        span_text: str,
        start: int,
        end: int,
        suggestion: str,
        *,
        auto_fixable: bool = False,
        replacement: str | None = None,
    ) -> None:
        raw_issues.append({
            "category": category,
            "severity": severity,
            "message": message,
            "span_text": span_text,
            "start": max(0, int(start)),
            "end": max(0, int(end)),
            "suggestion": suggestion,
            "auto_fixable": bool(auto_fixable and replacement is not None),
            "replacement": replacement if auto_fixable else None,
        })

    if not raw.strip():
        return {
            "ok": True,
            "score_0_100": 100.0,
            "issue_count": 0,
            "counts_by_severity": {"critical": 0, "warning": 0, "info": 0},
            "issues": [],
            "metrics": {
                "word_count": 0,
                "sentence_count": 0,
                "mean_sentence_words": 0.0,
                "fk_grade": 0.0,
                "passive_pct": 0.0,
                "func_word_pct": 0.0,
                "spelling_detected": "none",
                "voice_policy": voice_policy,
            },
        }

    # Mask inline/display math and LaTeX markup commands with same-length spaces so character offsets remain exact
    masked_raw = _ALL_MATH_AND_CODE_RE.sub(lambda m: " " * len(m.group(0)), raw)

    # 0. Hallucinated LLM/humanizer preamble line (`Beginning \n`, `Here is the rewritten...`, `Rewritten:`)
    m_pre = _PREAMBLE_LINE_RE.match(raw)
    if m_pre:
        _add(
            "preamble",
            "critical",
            f"Hallucinated document preamble detected (`{m_pre.group(0).strip()}`).",
            m_pre.group(0),
            m_pre.start(),
            m_pre.end(),
            "Remove the extraneous preamble prefix.",
            auto_fixable=True,
            replacement="",
        )

    # 1. Unclosed LaTeX braces / unbalanced math `$` + bare math commands outside delimiters + unescaped `%`
    if "{" in raw or "}" in raw or "$" in raw:
        for lx in _check_latex_delimiters(raw):
            _add(
                lx["category"],
                lx["severity"],
                lx["message"],
                lx["span_text"],
                lx["start"],
                lx["end"],
                lx["suggestion"],
                auto_fixable=False,
            )

    if is_tex:
        for m in _BARE_MATH_CMD_RE.finditer(masked_raw):
            _add(
                "latex_syntax",
                "critical",
                f"LaTeX math command `{m.group(0)}` appears outside `$...$` math delimiters.",
                raw[max(0, m.start() - 6) : min(len(raw), m.end() + 10)],
                m.start(),
                m.end(),
                f"Wrap `{m.group(0)}` inside inline math `$...$` delimiters.",
                auto_fixable=False,
            )
        if r"\%" in raw or r"\ref{" in raw or r"\cite{" in raw:
            for m in re.finditer(r"(?<=\d)[ \t]*(?<!\\)%", masked_raw):
                _add(
                    "latex_syntax",
                    "critical",
                    "Unescaped `%` after a number in LaTeX text (comments out the remainder of the line).",
                    raw[max(0, m.start() - 8) : min(len(raw), m.end() + 8)],
                    m.start(),
                    m.end(),
                    r"Escape percentage symbols as `\%` in LaTeX.",
                    auto_fixable=False,
                )

    # 2. Repeated consecutive words (`the the`, `is is`)
    for m in re.finditer(r"\b([A-Za-z]{2,})\s+\1\b", masked_raw, re.IGNORECASE):
        _add(
            "repetition",
            "critical",
            f"Repeated consecutive word `{m.group(0)}`.",
            m.group(0),
            m.start(),
            m.end(),
            m.group(1),
            auto_fixable=True,
            replacement=m.group(1),
        )

    # 3. Double spaces & spacing before punctuation
    for m in re.finditer(r"(?<=\S) {2,}(?=\S)", raw):
        _add(
            "spacing",
            "info",
            "Multiple consecutive spaces inside text.",
            raw[max(0, m.start() - 6) : min(len(raw), m.end() + 6)],
            m.start(),
            m.end(),
            "Replace with a single space.",
            auto_fixable=True,
            replacement=" ",
        )
    for m in re.finditer(r"(?<=[A-Za-z0-9)\]])[ \t]+([,.;:!?])", raw):
        _add(
            "spacing",
            "warning",
            f"Stray whitespace before punctuation `{m.group(1)}`.",
            raw[max(0, m.start() - 6) : m.end()],
            m.start(),
            m.end(),
            f"Remove space before `{m.group(1)}`.",
            auto_fixable=True,
            replacement=m.group(1),
        )

    # 4. Prose em-dashes and spaced hyphens (exempt IEEE section headers `Abstract—` / `Index Terms—`)
    ieee_emdash_positions = {m.end() - 1 for m in _IEEE_HEADER_DASH_RE.finditer(raw)}
    for m in re.finditer(r"[ \t]*(?:—|(?<!-)---(?!-))[ \t]*|[ \t]+-[ \t]+", raw):
        if "—" in m.group(0) and any(pos in ieee_emdash_positions for pos in range(m.start(), m.end())):
            continue
        _add(
            "punctuation",
            "warning",
            f"Prose dash `{m.group(0).strip()}` detected (strong AI/informal register marker).",
            raw[max(0, m.start() - 12) : min(len(raw), m.end() + 12)],
            m.start(),
            m.end(),
            "Replace with a comma, semicolon, colon, or parentheses.",
            auto_fixable=True,
            replacement=", ",
        )

    # 4b. Informal English contractions (`didn't`, `wasn't`, `isn't`, `aren't`, `can't`, `won't`, `don't`, `doesn't`, ...)
    for m in _CONTRACTION_PAT.finditer(masked_raw):
        norm_key = m.group(0).lower().replace("’", "'")
        expanded = _CONTRACTIONS_MAP.get(norm_key)
        if expanded:
            rep = _match_case_grammar(m.group(0), expanded)
            _add(
                "contraction",
                "warning",
                f"Informal contraction `{m.group(0)}` in academic prose.",
                m.group(0),
                m.start(),
                m.end(),
                f"Expand to `{rep}`.",
                auto_fixable=True,
                replacement=rep,
            )

    # 4c. Informal `and/or` usage
    for m in _AND_OR_RE.finditer(masked_raw):
        rep = _match_case_grammar(m.group(0), "or")
        _add(
            "register",
            "warning",
            f"Informal slash conjunction `{m.group(0)}` detected in academic prose.",
            m.group(0),
            m.start(),
            m.end(),
            f"Replace with `{rep}` (or rephrase cleanly).",
            auto_fixable=True,
            replacement=rep,
        )

    # 4d. High-precision subject-verb / POS agreement errors
    for m in _GRAMMAR_AGREEMENT_RE.finditer(masked_raw):
        _add(
            "grammar",
            "warning",
            f"Grammatical agreement or part-of-speech error: `{m.group(0)}`.",
            m.group(0),
            m.start(),
            m.end(),
            "Correct number agreement or part-of-speech usage.",
            auto_fixable=False,
        )

    # 5. Sentence-level checks: lowercase starts, Title-Case explosions, >45w run-ons
    # Use punctuation split so lowercase sentence starts are detected too
    sent_cursor = 0
    raw_chunks = re.split(r"(?<=[.!?])\s+", raw.strip())
    for idx, sent in enumerate(raw_chunks):
        s_clean = sent.strip()
        if not s_clean:
            continue
        pos = raw.find(s_clean, sent_cursor)
        if pos < 0:
            pos = sent_cursor
        sent_cursor = pos + len(s_clean)

        # Lowercase sentence start
        m_low = re.match(r"^([a-z]{2,})\b", s_clean)
        if m_low:
            prev = raw_chunks[idx - 1].strip() if idx > 0 else ""
            if not _SENT_ABBREV_RE.search(prev) and not s_clean.startswith(("e.g.", "i.e.", "et al.")):
                w = m_low.group(1)
                cap_w = w[0].upper() + w[1:]
                _add(
                    "casing",
                    "critical",
                    f"Sentence starts in lowercase (`{w}`).",
                    s_clean[:40],
                    pos,
                    pos + len(w),
                    cap_w,
                    auto_fixable=True,
                    replacement=cap_w,
                )

        # Mid-sentence Title-Case explosion
        sent_no_acr = re.sub(r"\b(?:[A-Z][a-z]+\s+){1,5}\([A-Z]{2,}[0-9]*\)", " ", s_clean)
        words_m = list(re.finditer(r"\b[A-Za-z][A-Za-z'\-]*\b", sent_no_acr))
        tc_hits: list[re.Match[str]] = []
        tc_stop_hits: list[re.Match[str]] = []
        for w_i, wm in enumerate(words_m):
            if w_i == 0:
                continue
            # Skip word right after colon
            if wm.start() >= 2 and sent_no_acr[wm.start() - 2 : wm.start()].strip().endswith(":"):
                continue
            tok = wm.group(0)
            if re.fullmatch(r"[A-Z][a-z]{2,}", tok):
                if tok in _TITLECASE_STOPWORDS:
                    tc_hits.append(wm)
                    tc_stop_hits.append(wm)
                elif tok.lower() in STOP_WORDS:
                    tc_hits.append(wm)
                    tc_stop_hits.append(wm)
        # Also detect consecutive Title-Case bursts (>=3 consecutive capitalized common words mid-sentence)
        consec_burst = re.search(
            r"(?<=[\s,])(?:[A-Z][a-z]{2,}\s+){2,}(?:Of|To|For|In|On|At|By|With|From|And|Or|The|Should|Already|Exists)\b",
            sent_no_acr[1:],
        )
        if len(tc_stop_hits) >= 2 or consec_burst:
            samples = [m.group(0) for m in tc_hits[:6]]
            _add(
                "title_case",
                "critical",
                f"Spurious mid-sentence Title-Case capitalization detected ({samples or [consec_burst.group(0)]}).",
                s_clean[:90],
                pos,
                pos + min(len(s_clean), 90),
                "Convert non-proper mid-sentence words back to standard sentence case.",
            )

        # Run-on sentences (>45w)
        s_plain = strip_latex_to_plain(s_clean) if is_tex else s_clean
        wc = len(s_plain.split())
        if wc > 45:
            _add(
                "run_on",
                "warning" if wc <= 58 else "critical",
                f"Run-on sentence of {wc} words (recommended academic ceiling <= 45 words).",
                s_clean[:100],
                pos,
                pos + len(s_clean),
                "Split into two concise sentences at a clean clause boundary.",
            )

    # 6. Comma splice heuristics
    for pat, msg in (
        (_COMMA_SPLICE_CONJ_ADV_RE, "Possible comma splice before conjunctive adverb (use `; however,` or start a new sentence)."),
        (_COMMA_SPLICE_PHASE_RE, "Comma splice fusing independent clinical phase clause (`), Phase N`)."),
        (_COMMA_SPLICE_PRON_RE, "Possible comma splice joining two independent clauses with a bare comma."),
    ):
        for m in pat.finditer(raw):
            _add(
                "comma_splice",
                "warning",
                msg,
                m.group(0),
                m.start(),
                m.end(),
                "Replace the comma with a semicolon or period.",
            )

    # 7. Mixed UK/US spelling consistency
    uk_matches: list[re.Match[str]] = []
    us_matches: list[re.Match[str]] = []
    for m in re.finditer(r"\b[A-Za-z]{4,}\b", raw):
        low = m.group(0).lower()
        if low in _UK_TO_US_MAP:
            uk_matches.append(m)
        elif low in _US_TO_UK_MAP:
            us_matches.append(m)

    pref = (spelling_preference or "auto").strip().lower()
    if uk_matches and us_matches:
        spelling_detected = "mixed"
    elif uk_matches:
        spelling_detected = "uk"
    elif us_matches:
        spelling_detected = "us"
    else:
        spelling_detected = "neutral"

    if pref == "us":
        for m in uk_matches:
            rep = _match_case_grammar(m.group(0), _UK_TO_US_MAP[m.group(0).lower()])
            _add(
                "spelling",
                "warning",
                f"UK spelling `{m.group(0)}` conflicts with US spelling preference.",
                m.group(0),
                m.start(),
                m.end(),
                rep,
                auto_fixable=True,
                replacement=rep,
            )
    elif pref == "uk":
        for m in us_matches:
            rep = _match_case_grammar(m.group(0), _US_TO_UK_MAP[m.group(0).lower()])
            _add(
                "spelling",
                "warning",
                f"US spelling `{m.group(0)}` conflicts with UK spelling preference.",
                m.group(0),
                m.start(),
                m.end(),
                rep,
                auto_fixable=True,
                replacement=rep,
            )
    elif uk_matches and us_matches:
        # Mixed UK/US in auto mode: flag minority (defaulting to US on ties)
        minority = uk_matches if len(us_matches) >= len(uk_matches) else us_matches
        target_map = _UK_TO_US_MAP if minority is uk_matches else _US_TO_UK_MAP
        target_lbl = "US" if minority is uk_matches else "UK"
        for m in minority:
            rep = _match_case_grammar(m.group(0), target_map[m.group(0).lower()])
            _add(
                "spelling",
                "warning",
                f"Mixed UK/US spelling detected (`{m.group(0)}`; standardize to {target_lbl} `{rep}`).",
                m.group(0),
                m.start(),
                m.end(),
                rep,
                auto_fixable=True,
                replacement=rep,
            )

    # 8. Promotional hype & Kobak/WP:AISIGNS clichés
    calib = load_calibrated_data()
    kobak_set = set(calib.get("kobak_2025_excess_vocab", []))
    seen_promo_spans: set[tuple[int, int]] = set()

    for m in _PROMO_HYPE_RE.finditer(masked_raw):
        seen_promo_spans.add((m.start(), m.end()))
        low = re.sub(r"\s+", " ", m.group(0).lower())
        direct_rep = _PHRASAL_HYPE_REPLACEMENTS.get(low) or _KOBAK_REPLACEMENTS.get(low)
        rep = _match_case_grammar(m.group(0), direct_rep) if direct_rep else None
        _add(
            "hype",
            "warning",
            f"Promotional / inflated LLM term `{m.group(0)}`.",
            m.group(0),
            m.start(),
            m.end(),
            f"Replace with `{rep}`." if rep else "Replace with direct empirical wording.",
            auto_fixable=rep is not None,
            replacement=rep,
        )

    for m in HYPE_CLAIM_RE.finditer(masked_raw):
        if (m.start(), m.end()) in seen_promo_spans:
            continue
        seen_promo_spans.add((m.start(), m.end()))
        _add(
            "hype",
            "warning",
            f"Overstated claim phrase `{m.group(0)}`.",
            m.group(0),
            m.start(),
            m.end(),
            "Replace with bounded, evidence-backed academic phrasing.",
            auto_fixable=False,
        )

    for m in re.finditer(r"\b[A-Za-z]+(?:-[A-Za-z]+)?\b", masked_raw):
        if (m.start(), m.end()) in seen_promo_spans:
            continue
        low = m.group(0).lower()
        if low in kobak_set:
            direct_rep = _KOBAK_REPLACEMENTS.get(low)
            rep = _match_case_grammar(m.group(0), direct_rep) if direct_rep else None
            _add(
                "ai_cliche",
                "warning",
                f"Kobak-2025 excess AI vocabulary `{m.group(0)}`.",
                m.group(0),
                m.start(),
                m.end(),
                f"Replace with `{rep}`." if rep else "Replace with a neutral academic term.",
                auto_fixable=rep is not None,
                replacement=rep,
            )

    for pat, label, sug in (
        (QUILLBOT_CLEFT_RE, "QuillBot paraphrase-spin cleft/purposive shell", "Rewrite directly with a concrete subject and active/canonical verb."),
        (SUPERFICIAL_ING_RE, "WP:AISIGNS superficial trailing `-ing` commentary", "Replace with a grounded empirical clause or remove."),
        (COPULA_AVOIDANCE_RE, "WP:AISIGNS copula-avoidance cliché", "Use direct `is`/`are`/`operates as` phrasing."),
        (DIDACTIC_OPENER_RE, "WP:AISIGNS didactic meta-commentary opener", "Delete the meta-opener and lead with the empirical claim."),
        (EMPTY_FILLER_RE, "Wordy empty filler phrase", "Tighten to concise preposition/conjunction (e.g., `because`, `to`, `for`)."),
    ):
        for m in pat.finditer(masked_raw):
            matched_txt = m.group(0)
            low_m = matched_txt.strip().lower()
            st_i, en_i = m.start(), m.end()
            safe_rep: str | None = None
            if low_m.startswith("in order to "):
                # Narrow span to only `in order to` so the following verb stays untouched and non-overlapping
                prefix_len = len("in order to")
                en_i = st_i + prefix_len
                matched_txt = raw[st_i:en_i]
                safe_rep = _match_case_grammar(matched_txt, "to")
            elif low_m in _SAFE_FILLER_REPLACEMENTS:
                safe_rep = _match_case_grammar(matched_txt.strip(), _SAFE_FILLER_REPLACEMENTS[low_m])
            _add(
                "ai_cliche",
                "warning",
                f"{label}: `{matched_txt.strip()}`.",
                matched_txt.strip(),
                st_i,
                en_i,
                f"Replace with `{safe_rep}`." if safe_rep else sug,
                auto_fixable=safe_rep is not None,
                replacement=safe_rep,
            )

    # 9. Voice checks (2nd person always critical; 1st person when third_person_strict)
    for m in _SECOND_PERSON_RE.finditer(masked_raw):
        _add(
            "voice",
            "critical",
            f"Second-person pronoun `{m.group(0)}` is inappropriate in formal academic prose.",
            m.group(0),
            m.start(),
            m.end(),
            "Rewrite in impersonal third-person academic voice.",
        )

    if voice_policy == "third_person_strict":
        for m in _FIRST_PERSON_WORDS_RE.finditer(masked_raw):
            _add(
                "voice",
                "warning",
                f"First-person pronoun `{m.group(0)}` under `third_person_strict` policy.",
                m.group(0),
                m.start(),
                m.end(),
                "Recast using the study, method, or system as subject.",
            )
        for m in _FIRST_PERSON_I_RE.finditer(masked_raw):
            # Ignore `(I)` Roman numeral inside parens
            if m.start() > 0 and masked_raw[m.start() - 1] == "(":
                continue
            _add(
                "voice",
                "warning",
                "First-person pronoun `I` under `third_person_strict` policy.",
                m.group(0),
                m.start(),
                m.end(),
                "Recast in third-person academic voice.",
            )

    # 10. Stylometry & passive-voice advisory
    feats = extract_window_features(plain, strip_latex=False, normalize_to_250w=False)
    sty = feats.get("stylometry", {})
    n_words = feats.get("n_words", 0)
    n_sents = feats.get("n_sents", 0)
    passive_pct = float(sty.get("passive_pct", 0.0))

    if n_sents >= 3:
        if passive_pct < 10.0:
            _add(
                "voice",
                "info",
                f"Low passive-voice share ({passive_pct:.1f}%; calibrated Q1 academic band is 18-30%).",
                plain[:80],
                0,
                min(len(raw), 80),
                "Introduce selective natural academic passive constructions where the process/object is focal.",
            )
        elif passive_pct > 45.0:
            _add(
                "voice",
                "info",
                f"High passive-voice share ({passive_pct:.1f}%; calibrated Q1 academic band is 18-30%).",
                plain[:80],
                0,
                min(len(raw), 80),
                "Convert overly stacked passive clauses into direct active empirical statements.",
            )

    # Sort issues by character position and assign stable IDs
    raw_issues.sort(key=lambda x: (x["start"], {"critical": 0, "warning": 1, "info": 2}[x["severity"]]))
    issues: list[dict[str, Any]] = []
    counts = {"critical": 0, "warning": 0, "info": 0}
    for idx, it in enumerate(raw_issues, start=1):
        sev = it["severity"]
        counts[sev] += 1
        issues.append({"id": f"G{idx:03d}", **it})

    # Score deduction (bounded 0..100)
    penalty = counts["critical"] * 12.0 + counts["warning"] * 4.5 + counts["info"] * 1.5
    # Normalize lightly for longer documents so a 1000-word draft isn't harshly zeroed by a few warnings
    len_scale = max(1.0, math.sqrt(max(n_words, 50) / 150.0))
    score = round(max(0.0, min(100.0, 100.0 - (penalty / len_scale))), 2)

    return {
        "ok": counts["critical"] == 0,
        "score_0_100": score,
        "issue_count": len(issues),
        "counts_by_severity": counts,
        "issues": issues,
        "metrics": {
            "word_count": n_words,
            "sentence_count": n_sents,
            "mean_sentence_words": float(sty.get("mean_sl", 0.0)),
            "fk_grade": _estimate_fk_grade(plain, n_words, n_sents),
            "passive_pct": passive_pct,
            "func_word_pct": float(sty.get("func_word_pct", 0.0)),
            "spelling_detected": spelling_detected,
            "voice_policy": voice_policy,
        },
    }


def _compute_protected_intervals(raw_text: str, frozen_res: dict[str, Any]) -> list[tuple[int, int]]:
    """Map every frozen sentinel back to its exact `[start, end)` character interval in `raw_text`."""
    frozen_txt = frozen_res["frozen_text"]
    smap = frozen_res["sentinel_map"]
    intervals: list[tuple[int, int]] = []
    orig_pos = 0
    last = 0
    for sm in SENTINEL_RE.finditer(frozen_txt):
        literal_chunk = frozen_txt[last : sm.start()]
        orig_pos += len(literal_chunk)
        orig_val = smap.get(sm.group(0), "")
        if orig_val:
            intervals.append((orig_pos, orig_pos + len(orig_val)))
            orig_pos += len(orig_val)
        last = sm.end()
    return intervals


def apply_grammar_fixes(
    text: str,
    *,
    issue_ids: list[str] | None = None,
    voice_policy: str = "third_person_strict",
    spelling_preference: str = "auto",
    safe_only: bool = True,
    extra_protected_terms: list[str] | None = None,
) -> dict[str, Any]:
    """Deterministically apply safe grammar/style auto-fixes while strictly shielding all frozen
    LaTeX commands, citations, math, numbers, gene symbols, and protected identifiers.

    Returns `{ok, original_text, fixed_text, applied_count, applied_fixes, remaining_report, ...}`.
    """
    raw = text or ""
    before_report = check_grammar_and_style(
        raw,
        voice_policy=voice_policy,
        spelling_preference=spelling_preference,
    )
    if not raw.strip():
        return {
            "ok": True,
            "original_text": raw,
            "fixed_text": raw,
            "applied_count": 0,
            "applied_fixes": [],
            "applied_ids": [],
            "skipped_ids": [],
            "before_score_0_100": before_report["score_0_100"],
            "after_score_0_100": before_report["score_0_100"],
            "remaining_report": before_report,
            "after_report": before_report,
        }

    # Freeze protected tokens first so auto-fixes NEVER corrupt LaTeX, citations, gene symbols, or numbers!
    frozen = freeze_protected_tokens(raw, extra_protected_terms=extra_protected_terms)
    protected_intervals = _compute_protected_intervals(raw, frozen)

    def _overlaps_protected(st: int, en: int) -> bool:
        for p_st, p_en in protected_intervals:
            if st < p_en and en > p_st:
                return True
        return False

    wanted_ids = set(issue_ids) if issue_ids is not None else None
    candidates: list[dict[str, Any]] = []
    skipped_ids: list[str] = []

    for it in before_report["issues"]:
        iid = it["id"]
        if wanted_ids is not None and iid not in wanted_ids:
            continue
        if safe_only and not it.get("auto_fixable"):
            skipped_ids.append(iid)
            continue
        repl = it.get("replacement")
        if repl is None:
            skipped_ids.append(iid)
            continue
        st, en = int(it["start"]), int(it["end"])
        if st < 0 or en > len(raw) or st > en:
            skipped_ids.append(iid)
            continue
        if _overlaps_protected(st, en):
            skipped_ids.append(iid)
            continue
        candidates.append(it)

    # Select maximal non-overlapping fixes (earlier start first, wider span tie-break)
    candidates.sort(key=lambda x: (x["start"], -(x["end"] - x["start"])))
    selected: list[dict[str, Any]] = []
    last_end = -1
    for it in candidates:
        if it["start"] < last_end:
            skipped_ids.append(it["id"])
            continue
        selected.append(it)
        last_end = it["end"]

    # Apply edits from right to left so character offsets remain exact
    chars = raw
    for it in sorted(selected, key=lambda x: x["start"], reverse=True):
        st, en = int(it["start"]), int(it["end"])
        chars = chars[:st] + str(it["replacement"]) + chars[en:]

    fixed_text = chars

    # Belt-and-suspenders verification: ensure every protected token from original survives verbatim!
    fixed_ok = True
    for orig_tok in frozen["sentinel_map"].values():
        if orig_tok and fixed_text.count(orig_tok) < raw.count(orig_tok):
            fixed_ok = False
            break
    if not fixed_ok:
        fixed_text = raw
        selected = []

    applied_fixes = [
        {
            "id": it["id"],
            "category": it["category"],
            "original": raw[int(it["start"]) : int(it["end"])],
            "replacement": str(it["replacement"]),
            "start": int(it["start"]),
            "end": int(it["end"]),
            "message": it["message"],
        }
        for it in selected
    ]

    remaining_report = check_grammar_and_style(
        fixed_text,
        voice_policy=voice_policy,
        spelling_preference=spelling_preference,
    )

    return {
        "ok": True,
        "original_text": raw,
        "fixed_text": fixed_text,
        "applied_count": len(applied_fixes),
        "applied_fixes": applied_fixes,
        "applied_ids": [f["id"] for f in applied_fixes],
        "skipped_ids": skipped_ids,
        "before_score_0_100": before_report["score_0_100"],
        "after_score_0_100": remaining_report["score_0_100"],
        "remaining_report": remaining_report,
        "after_report": remaining_report,
    }


# ---------------------------------------------------------------------------
# Originality / K-Shingle Similarity Checker
# ---------------------------------------------------------------------------

def _tokenize_with_offsets(text: str) -> list[tuple[str, int, int]]:
    return [(m.group(0).lower(), m.start(), m.end()) for m in re.finditer(r"[A-Za-z0-9]+", text)]


def _extract_shingles(tokens: list[str], k: int) -> set[tuple[str, ...]]:
    if len(tokens) < k:
        return set()
    return {tuple(tokens[i : i + k]) for i in range(len(tokens) - k + 1)}


def _normalize_references(
    references: list[dict[str, Any]] | list[str] | None,
    turnitin_map: dict[str, Any] | None,
) -> list[dict[str, str]]:
    norm: list[dict[str, str]] = []
    for idx, item in enumerate(references or [], start=1):
        if isinstance(item, str):
            if item.strip():
                norm.append({
                    "id": f"ref_{idx}",
                    "title": f"Reference {idx}",
                    "text": item,
                    "source": "user_reference",
                })
        elif isinstance(item, dict):
            txt = str(item.get("text") or item.get("content") or item.get("plain_text") or "")
            if txt.strip():
                norm.append({
                    "id": str(item.get("id") or f"ref_{idx}"),
                    "title": str(item.get("title") or item.get("label") or f"Reference {idx}"),
                    "text": txt,
                    "source": "user_reference",
                })

    if isinstance(turnitin_map, dict):
        # Extract Turnitin SIMILARITY-flagged sentences from either source_alignment or top-level sentences
        t_sents = (
            (turnitin_map.get("source_alignment") or {}).get("sentences")
            or turnitin_map.get("sentences")
            or []
        )
        sim_texts = [
            str(s.get("plain_text") or s.get("raw_text") or "")
            for s in t_sents
            if s.get("label") == "SIMILARITY" or float(s.get("similarity_pct", 0.0)) >= 25.0
        ]
        if sim_texts:
            norm.append({
                "id": "turnitin_similarity_map",
                "title": "Turnitin Similarity Report Matches",
                "text": " ".join(sim_texts),
                "source": "turnitin_map",
            })
    return norm


def check_similarity(
    text: str,
    references: list[dict[str, Any]] | list[str] | None = None,
    *,
    turnitin_map: dict[str, Any] | None = None,
    shingle_size: int = 5,
) -> dict[str, Any]:
    """Compute word k-shingle Jaccard/containment and contiguous overlap spans against references."""
    raw = text or ""
    k = max(2, int(shingle_size))
    draft_toks = _tokenize_with_offsets(raw)
    draft_words = [t[0] for t in draft_toks]
    n_draft = len(draft_words)

    norm_refs = _normalize_references(references, turnitin_map)

    if n_draft == 0:
        return {
            "originality_score_0_100": 100.0,
            "similarity_pct": 0.0,
            "matched_spans": [],
            "reference_scores": [],
            "warning": "Input text is empty.",
        }

    if not norm_refs:
        return {
            "originality_score_0_100": 100.0,
            "similarity_pct": 0.0,
            "matched_spans": [],
            "reference_scores": [],
            "warning": (
                "No reference texts or Turnitin similarity map provided. Supply one or more "
                "reference passages to compute local n-gram overlap (offline check does not query "
                "external internet/CrossRef databases)."
            ),
        }

    draft_shingles = _extract_shingles(draft_words, k)
    covered_word_indices: set[int] = set()
    matched_spans: list[dict[str, Any]] = []
    reference_scores: list[dict[str, Any]] = []

    for ref in norm_refs:
        ref_words = [t[0] for t in _tokenize_with_offsets(ref["text"])]
        ref_shingles = _extract_shingles(ref_words, k)

        if not draft_shingles or not ref_shingles:
            reference_scores.append({
                "reference_id": ref["id"],
                "title": ref["title"],
                "source": ref["source"],
                "containment_pct": 0.0,
                "jaccard_pct": 0.0,
                "matched_shingles": 0,
                "matched_span_count": 0,
            })
            continue

        inter = draft_shingles & ref_shingles
        union = draft_shingles | ref_shingles
        containment = 100.0 * len(inter) / max(len(draft_shingles), 1)
        jaccard = 100.0 * len(inter) / max(len(union), 1)

        # Locate all draft word index positions covered by matching k-shingles for this reference
        ref_matched_positions: list[tuple[int, int]] = []
        for i in range(n_draft - k + 1):
            sh = tuple(draft_words[i : i + k])
            if sh in ref_shingles:
                ref_matched_positions.append((i, i + k - 1))

        # Merge overlapping/adjacent matched shingle intervals into maximal contiguous spans
        merged_intervals: list[tuple[int, int]] = []
        for st_i, en_i in ref_matched_positions:
            if merged_intervals and st_i <= merged_intervals[-1][1] + 1:
                merged_intervals[-1] = (merged_intervals[-1][0], max(merged_intervals[-1][1], en_i))
            else:
                merged_intervals.append((st_i, en_i))

        for st_i, en_i in merged_intervals:
            for w_idx in range(st_i, en_i + 1):
                covered_word_indices.add(w_idx)
            char_start = draft_toks[st_i][1]
            char_end = draft_toks[en_i][2]
            matched_spans.append({
                "reference_id": ref["id"],
                "reference_title": ref["title"],
                "source": ref["source"],
                "text": raw[char_start:char_end],
                "start": char_start,
                "end": char_end,
                "word_count": en_i - st_i + 1,
            })

        reference_scores.append({
            "reference_id": ref["id"],
            "title": ref["title"],
            "source": ref["source"],
            "containment_pct": round(containment, 2),
            "jaccard_pct": round(jaccard, 2),
            "matched_shingles": len(inter),
            "matched_span_count": len(merged_intervals),
        })

    matched_spans.sort(key=lambda sp: (sp["start"], -sp["word_count"]))
    similarity_pct = round(100.0 * len(covered_word_indices) / max(n_draft, 1), 2)
    originality = round(max(0.0, 100.0 - similarity_pct), 2)

    warning = (
        "Offline local k-shingle comparison covers only the supplied reference passages / Turnitin map, "
        "not institutional Turnitin web/CrossRef databases."
    )
    if similarity_pct >= 20.0:
        warning = (
            f"Elevated overlap ({similarity_pct:.1f}%) detected against supplied references; "
            "paraphrase matched spans structurally and verify proper attribution. " + warning
        )

    return {
        "originality_score_0_100": originality,
        "similarity_pct": similarity_pct,
        "matched_spans": matched_spans,
        "reference_scores": reference_scores,
        "warning": warning,
    }


__all__ = ["apply_grammar_fixes", "check_grammar_and_style", "check_similarity"]
