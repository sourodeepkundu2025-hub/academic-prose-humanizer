"""Multi-format document parser, cryptographic SHA-256 sentence locks, and reversible token freezer.

Supports:
- LaTeX (`.tex`): preamble/comment/equation/tabular/algorithm/bibliography protection,
  reversible `(prefix, body, suffix)` container splitting, math & brace-aware sentence splitter,
  Vancouver citation order and structural invariant digests.
- Markdown (`.md`): YAML frontmatter, fenced code blocks, GFM tables, display math `$$...$$`,
  headings, and footnote protection.
- Word (`.docx`): pure-stdlib OOXML reader via `docx_io.py` with table/OMML locks.
- Plaintext (`.txt`): paragraph-level parsing and sentence segmentation.

Reversible token freezing maps immutable spans (`\\cite`, `\\ref`, `\\eqref`, `\\label`, `\\texttt`,
inline/display math, URLs, DOIs, exact numbers/units/inequalities/intervals, ALL-CAPS/mixed-case
acronyms & standards like `TRIPOD+AI`, `DICOM-SR`, `HL7 FHIR`, `CONSORT-AI`, `T1Gd`, `ibm_kingston`)
into opaque indexed sentinels (`⟦CITE_001⟧`, `⟦REF_001⟧`, `⟦MATH_001⟧`, `⟦CODE_001⟧`,
`⟦URL_001⟧`, `⟦NUM_001⟧`, `⟦TERM_001⟧`) with lossless restoration and strict bijection checks.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
import re
from typing import Any

from prose_humanizer.docx_io import read_docx_structure
from prose_humanizer.io_utils import canonical_sha256, read_text_utf8, sha256_text


ABBREV_ENDINGS = (
    "et al.", "et~al.", "e.g.", "i.e.", "vs.", "cf.", "etc.", "approx.",
    "Fig.", "Figs.", "Tab.", "Tabs.", "Sec.", "Secs.", "Eq.", "Eqs.", "Alg.",
    "Ref.", "Refs.", "No.", "Vol.", "Proc.", "Int.", "Conf.", "Trans.",
    "Dr.", "Prof.", "Mr.", "Ms.", "Mrs.", "St.", "Dept.", "Univ.",
    "Pt.", "Disc.", "Ext.", "Adap.", "Real.", "Sing.", "Abst.", "Unc.",
    "Lin.", "Med.", "Bord.", "Kern.", "Fid.", "Bl.", "Rev.", "neg.",
)

# Multi-word clinical / engineering standards that MUST stay intact as one frozen term
KNOWN_MULTIWORD_STANDARDS = (
    "HL7 FHIR",
    "CLAIM 2024",
    "WHO CNS5",
    "IEEE Access",
    "IBM Heron",
    "TCGA-GBM",
    "TCGA-LGG",
    "TCGA-Glioma",
    "BraTS 2021",
    "DiagnosticReport",
    "ServiceRequest",
    "AuditEvent",
)

# Public open-access scientific benchmark / dataset proper names with ordinary Title-Case spelling
KNOWN_DATASET_NAMES = (
    "Medetec",
    "ImageNet",
    "PhysioNet",
    "MIMIC-III",
    "MIMIC-IV",
    "PubMed",
)

SENTINEL_RE = re.compile(r"⟦([A-Z]+)_(\d{3})⟧")

# Common English words / section prefixes / short Roman numerals that should NOT be frozen as acronyms
_NON_ACRONYM_WORDS = frozenset({
    "A", "I", "IN", "ON", "AT", "TO", "OF", "OR", "AND", "THE", "FOR", "BY", "AS", "AN",
    "BE", "IS", "IT", "NO", "SO", "WE", "US", "IF", "DO", "UP", "MY", "HE", "ALL", "NOT",
    "II", "III", "IV", "VI", "VII", "VIII", "IX", "XI", "AM", "PM",
})

# Shared cross-domain entity & LaTeX detection regexes (reused by invariants.py, detector.py, grammar_and_similarity.py)
_LATEX_CMD_DETECT_RE = re.compile(
    r"\\(?:cite[a-zA-Z]*(?:\[[^\]]*\])*|ref|eqref|pageref|autoref|cref|Cref|label|"
    r"section\*?|subsection\*?|subsubsection\*?|begin|end|"
    r"texttt|textit|textbf|emph|textrm|text|textsc|mathrm|mathbf|mathcal|operatorname|"
    r"caption|footnote|url|href|noindent|tilde|hat|bar|vec)\{"
    r"|\\(?:sqrt|frac|leq?|geq?|pm|times|approx|neq|eps|epsilon|varepsilon|tanh|"
    r"alpha|beta|gamma|Gamma|delta|Delta|lambda|Lambda|mu|sigma|Sigma|theta|Theta|"
    r"phi|Phi|psi|Psi|omega|Omega|rho|tau|eta|pi|sum|prod|int|partial|nabla)\b"
    r"|\\%|\\,|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)|\$\$[\s\S]+?\$\$"
)

# Inline math `$...$`: requires non-space immediately inside both `$` delimiters so currency pairs like `$100 and $200` never false-match
INLINE_MATH_RE = re.compile(r"(?<!\\)\$(?!\s)(?:\\.|[^$\n\\])+?(?<!\s)\$")

_CURRENCY_SPAN_RE = re.compile(r"^\d+(?:,\d{3})*(?:\.\d+)?\s+[a-z]{2,}\b")


def is_latex_text(raw: str) -> bool:
    """Return True if `raw` contains LaTeX commands, escaped `%`, thin spaces, or inline/display math."""
    if not raw:
        return False
    if _LATEX_CMD_DETECT_RE.search(raw):
        return True
    for m in INLINE_MATH_RE.finditer(raw):
        inner = m.group(0)[1:-1].strip()
        if not inner:
            continue
        if _CURRENCY_SPAN_RE.match(inner):
            continue
        if re.search(r"[\\=_^<>/*+\-(){}]", inner) or (len(inner) <= 10 and " " not in inner):
            return True
    return False


# ---------------------------------------------------------------------------
# LaTeX Helpers
# ---------------------------------------------------------------------------
def strip_latex_comments(tex: str) -> str:
    return "\n".join(re.sub(r"(?<!\\)%.*$", "", line) for line in tex.splitlines())


def extract_braced(text: str, open_idx: int) -> tuple[str, int]:
    depth = 0
    out: list[str] = []
    i = open_idx
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            out.append(ch)
            out.append(text[i + 1])
            i += 2
            continue
        if ch == "{":
            if depth > 0:
                out.append(ch)
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return "".join(out), i + 1
            out.append(ch)
        else:
            out.append(ch)
        i += 1
    return "".join(out), n


# Standard LaTeX layout/counter commands that should never be expanded as prose macros
_SKIP_LATEX_MACRO_NAMES = frozenset({
    "topfraction", "bottomfraction", "textfraction", "floatpagefraction",
    "headrulewidth", "footrulewidth", "headrule", "footrule",
    "thepage", "thesection", "thesubsection", "thefigure", "thetable",
    "arraystretch", "baselinestretch", "bibsep", "bibitem",
    "refname", "bibname", "figurename", "tablename", "contentsname",
    "abstractname", "urlprefix",
})

_LATEX_MACRO_DEF_RE = re.compile(
    r"\\(?:newcommand|renewcommand|providecommand|DeclareRobustCommand)\*?"
    r"\s*(?:\{\s*\\([A-Za-z]+)\s*\}|\\([A-Za-z]+))"
    r"\s*(?:\[(\d+)\])?\s*\{"
)


def extract_latex_macros(tex_text: str) -> dict[str, str]:
    """Parse zero-argument LaTeX preamble macro definitions (`\\newcommand`, `\\renewcommand`,
    `\\providecommand`, `\\DeclareRobustCommand`) into a `{macro_name: body}` map (ING-4)."""
    nc = strip_latex_comments(tex_text)
    doc_idx = nc.find(r"\begin{document}")
    region = nc[:doc_idx] if doc_idx >= 0 else nc
    macros: dict[str, str] = {}
    pos = 0
    n = len(region)
    while pos < n:
        m = _LATEX_MACRO_DEF_RE.search(region, pos)
        if not m:
            break
        name = m.group(1) or m.group(2) or ""
        n_args_raw = m.group(3)
        open_brace = m.end() - 1
        body, next_pos = extract_braced(region, open_brace)
        pos = max(next_pos, m.end())
        if n_args_raw is not None and int(n_args_raw) != 0:
            continue
        if not name or name in _SKIP_LATEX_MACRO_NAMES:
            continue
        macros[name] = body.strip()
    return macros


def _strip_macro_definitions(raw: str) -> str:
    """Remove `\\newcommand`/`\\renewcommand`/`\\providecommand`/`\\DeclareRobustCommand` declarations
    from `raw` using balanced-brace walking so definitions do not leak into plain text."""
    out: list[str] = []
    pos = 0
    n = len(raw)
    while pos < n:
        m = _LATEX_MACRO_DEF_RE.search(raw, pos)
        if not m:
            out.append(raw[pos:])
            break
        out.append(raw[pos : m.start()])
        _, next_pos = extract_braced(raw, m.end() - 1)
        pos = max(next_pos, m.end())
    return "".join(out)


def _expand_latex_macros(text: str, macros: dict[str, str], max_depth: int = 3) -> str:
    """Expand zero-argument LaTeX macros up to `max_depth` nested passes (ING-4)."""
    if not macros or not text or "\\" not in text:
        return text
    ordered = sorted(macros.items(), key=lambda kv: -len(kv[0]))
    s = text
    for _ in range(max(1, max_depth)):
        changed = False
        for name, body in ordered:
            pat = rf"\\{re.escape(name)}(?:\{{\}}|(?![A-Za-z]))"
            if re.search(pat, s):
                new_s = re.sub(pat, lambda _m, _b=body: _b, s)
                if new_s != s:
                    s = new_s
                    changed = True
        if not changed:
            break
    return s


def strip_latex_to_plain(raw: str, macros: dict[str, str] | None = None) -> str:
    """Convert LaTeX prose cleanly to plain academic text matching Turnitin PDF rendering."""
    s = re.sub(r"(?<!\\)%.*$", "", raw, flags=re.M)
    # ING-4: parse inline preamble definitions if present and expand zero-arg custom macros
    merged_macros: dict[str, str] = {}
    if any(
        cmd in s
        for cmd in (r"\newcommand", r"\renewcommand", r"\providecommand", r"\DeclareRobustCommand")
    ):
        merged_macros.update(extract_latex_macros(s))
        s = _strip_macro_definitions(s)
    if macros:
        merged_macros.update(macros)
    if merged_macros:
        s = _expand_latex_macros(s, merged_macros, max_depth=3)

    s = re.sub(r"\\(?:cite[a-zA-Z]*(?:\[[^\]]*\])*|label)\{[^}]*\}", " ", s)
    s = re.sub(r"\\(?:ref|eqref|pageref|autoref|cref|Cref)\{[^}]*\}", " REF ", s)
    s = re.sub(r"\\url\{[^}]*\}", " URL ", s)
    s = re.sub(r"\\href\{[^}]*\}\{([^}]*)\}", r"\1", s)
    s = re.sub(r"\\texorpdfstring\{[^}]*\}\{([^}]*)\}", r"\1", s)
    for _ in range(5):
        s = re.sub(r"\\textcolor(?:\[[^\]]*\])?\{[^{}]*\}\{([^{}]*)\}", r"\1", s)
        s = re.sub(r"\\color(?:\[[^\]]*\])?\{[^{}]*\}", "", s)
        s = re.sub(
            r"\\(?:textbf|textit|emph|texttt|textrm|textsf|textup|textnormal|textmd|textsl|text|textsc|"
            r"underline|mathrm|mathbf|mathcal|mathsf|mathtt|boldsymbol|bm|operatorname|mbox|hbox)\{([^{}]*)\}",
            r"\1",
            s,
        )
    s = re.sub(
        r"\\(?:noindent|par|vspace|hspace|FloatBarrier|item|centering)\b(?:\[[^\]]*\])*(?:\{[^}]*\})*",
        " ",
        s,
    )
    s = s.replace("``", '"').replace("''", '"')
    s = s.replace("---", " — ").replace("--", "–").replace("~", " ")
    s = re.sub(r"(?<!\\)\\[;,: ]", " ", s)
    s = re.sub(r"(?<!\\)\\!", "", s)
    s = s.replace(r"\%", "%").replace(r"\&", "&").replace(r"\_", "_").replace(r"\#", "#")
    # Preserve structured math calls (`\sqrt{w}` -> `sqrt(w)`, `\frac{a}{b}` -> `a/b`) before stripping braces
    for _ in range(3):
        s = re.sub(r"\\sqrt\{([^{}]*)\}", r"sqrt(\1)", s)
        s = re.sub(r"\\frac\{([^{}]*)\}\{([^{}]*)\}", r"\1/\2", s)
    # Preserve common math operators, named functions, and Greek symbols before stripping unknown macros
    for latex_cmd, repl in (
        (r"\leq", "<="), (r"\le", "<="), (r"\geq", ">="), (r"\ge", ">="),
        (r"\pm", "±"), (r"\times", "×"), (r"\approx", "≈"), (r"\neq", "≠"),
        (r"\in", " in "), (r"\to", "->"), (r"\equiv", "="), (r"\cdot", "*"),
        (r"\varepsilon", "eps"), (r"\epsilon", "eps"), (r"\eps", "eps"),
        (r"\alpha", "alpha"), (r"\beta", "beta"), (r"\gamma", "gamma"), (r"\Gamma", "Gamma"),
        (r"\delta", "delta"), (r"\Delta", "Delta"), (r"\zeta", "zeta"), (r"\eta", "eta"),
        (r"\theta", "theta"), (r"\Theta", "Theta"), (r"\kappa", "kappa"),
        (r"\lambda", "lambda"), (r"\Lambda", "Lambda"), (r"\mu", "mu"), (r"\nu", "nu"),
        (r"\xi", "xi"), (r"\pi", "pi"), (r"\rho", "rho"),
        (r"\sigma", "sigma"), (r"\Sigma", "Sigma"), (r"\tau", "tau"),
        (r"\varphi", "phi"), (r"\phi", "phi"), (r"\Phi", "Phi"), (r"\chi", "chi"),
        (r"\psi", "psi"), (r"\Psi", "Psi"), (r"\omega", "omega"), (r"\Omega", "Omega"),
        (r"\infty", "infinity"), (r"\sum", "sum"), (r"\prod", "prod"), (r"\int", "int"),
        (r"\partial", "partial"), (r"\nabla", "nabla"), (r"\propto", "propto"),
        (r"\tanh", "tanh"), (r"\log", "log"), (r"\ln", "ln"), (r"\exp", "exp"),
        (r"\max", "max"), (r"\min", "min"), (r"\sqrt", "sqrt"), (r"\frac", "frac"),
        (r"\sin", "sin"), (r"\cos", "cos"), (r"\tan", "tan"),
    ):
        s = re.sub(rf"{re.escape(latex_cmd)}(?![A-Za-z])", repl, s)
    s = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?", " ", s)
    s = s.replace("$", " ").replace("{", "").replace("}", "")
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"\s+([,.;:!?])", r"\1", s)
    return s


def strip_markdown_to_plain(raw: str) -> str:
    """Convert Markdown prose to plain text for feature extraction and alignment."""
    s = raw
    s = re.sub(r"`([^`]+)`", r"\1", s)
    s = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = re.sub(r"(\*\*|__)(.*?)\1", r"\2", s)
    s = re.sub(r"(\*|_)(.*?)\1", r"\2", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def strip_container_prefix(raw: str, el_type: str) -> tuple[str, str, str]:
    """Split a raw unit line into `(prefix, body, suffix)` such that `prefix + body + suffix == raw`."""
    if el_type == "abstract":
        idx_abs = raw.find(r"\abstract{")
        if idx_abs >= 0 and not raw[:idx_abs].strip():
            open_b = idx_abs + len(r"\abstract")
            inner, end_idx = extract_braced(raw, open_b)
            return raw[: open_b + 1], inner, raw[end_idx - 1 :]
        m_env = re.match(r"^(\s*\\begin\{abstract\}\s*)([\s\S]*?)(\s*\\end\{abstract\}\s*)?$", raw)
        if m_env:
            return m_env.group(1), m_env.group(2), m_env.group(3) or ""
        m_hdr = re.match(
            r"^(\s*(?:\\noindent\s*)?\\textbf\{(?:\\color(?:\[[^\]]*\])?\{[^}]+\}\s*)?Abstract\.?:?\}(?:\\[;,: ]|\s)*)",
            raw,
            re.IGNORECASE,
        )
        if m_hdr:
            return m_hdr.group(1), raw[m_hdr.end():], ""
        m = re.match(r"^((?:\\noindent)?(?:\\textbf|\\section)\{[^:]+:\}\s*)", raw)
        if m:
            return m.group(1), raw[m.end():], ""
    elif el_type == "list_item":
        # ING-6: preserve leading indentation before `\item` verbatim!
        m = re.match(r"^(\s*\\item(?:\[[^\]]*\])?\s+)", raw)
        if m:
            return m.group(1), raw[m.end():], ""
        m_md = re.match(r"^(\s*(?:[-*+]|\d+\.)\s+)", raw)
        if m_md:
            return m_md.group(1), raw[m_md.end():], ""
    elif el_type.endswith("_caption"):
        idx = raw.find(r"\caption{")
        if idx >= 0:
            open_b = idx + len(r"\caption")
            inner, end_idx = extract_braced(raw, open_b)
            return raw[: open_b + 1], inner, raw[end_idx - 1 :]
    elif el_type == "table_note":
        for cmd in (r"\tablenotecol", r"\tablenote"):
            idx = raw.find(cmd + "{")
            if idx >= 0:
                open_b = idx + len(cmd)
                inner, end_idx = extract_braced(raw, open_b)
                return raw[: open_b + 1], inner, raw[end_idx - 1 :]
    return "", raw, ""


def split_sentences(body: str, latex_aware: bool = True) -> list[str]:
    """Deterministically split raw prose into exact contiguous sentence strings.

    Protects inline math (`$...$`), brace depth (`{...}`), backticks (`` `...` ``),
    and scholarly abbreviations (`et al.`, `Fig.`, `Eq.`, `e.g.`, single initials `J.`).
    """
    n = len(body)
    if not body.strip():
        return []
    in_math = False
    in_code = False
    brace_depth = 0
    splits = [0]
    i = 0
    while i < n:
        ch = body[i]
        if latex_aware and ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "`" and not in_math:
            in_code = not in_code
            i += 1
            continue
        if ch == "$" and not in_code:
            in_math = not in_math
            i += 1
            continue
        if not in_math and not in_code:
            if latex_aware and ch == "{":
                brace_depth += 1
            elif latex_aware and ch == "}":
                brace_depth = max(0, brace_depth - 1)
            elif ch in ".!?" and brace_depth == 0:
                j = i + 1
                while j < n and body[j] in "'\")]}":
                    j += 1
                if j < n and body[j] in " \t\n":
                    prefix_window = body[max(0, i - 18) : i + 1]
                    is_abbr = any(prefix_window.endswith(ab) for ab in ABBREV_ENDINGS)
                    if not is_abbr and re.search(r"(?:^|[\s(\[])[A-Z]\.$", prefix_window):
                        is_abbr = True
                    # Avoid splitting on decimal points like `0.5`
                    if ch == "." and i > 0 and body[i - 1].isdigit() and j < n and body[j].isdigit():
                        is_abbr = True
                    k = j
                    while k < n and body[k] in " \t\n":
                        k += 1
                    rest = body[k:]
                    valid_start = bool(
                        re.match(
                            r"^(?:[A-Z0-9\"'\(\[`⟦]|\\(?:texttt|textit|textbf|emph|textsc)\{)",
                            rest,
                        )
                    )
                    if not is_abbr and valid_start:
                        splits.append(k)
                        i = k
                        continue
        i += 1
    splits.append(n)
    return [
        body[splits[t] : splits[t + 1]].strip()
        for t in range(len(splits) - 1)
        if body[splits[t] : splits[t + 1]].strip()
    ]


# ---------------------------------------------------------------------------
# Multi-Format Document Parsing (.tex / .md / .docx / .txt)
# ---------------------------------------------------------------------------
def extract_latex_cite_order(tex: str) -> list[str]:
    nc = strip_latex_comments(tex)
    order: list[str] = []
    seen: set[str] = set()
    for m in re.finditer(r"\\cite[a-zA-Z]*(?:\[[^\]]*\])*\{([^}]+)\}", nc):
        for raw_key in m.group(1).split(","):
            key = raw_key.strip()
            if key and key not in seen:
                seen.add(key)
                order.append(key)
    return order


def extract_latex_structural_invariants(tex: str) -> dict[str, Any]:
    nc = strip_latex_comments(tex)
    tabular_digests: list[dict[str, Any]] = []
    for t_idx, m in enumerate(re.finditer(r"\\begin\{(tabularx?)\}(.*?)\\end\{\1\}", nc, re.S), start=1):
        body = m.group(2)
        pos = 0
        n_args = 2 if m.group(1) == "tabularx" else 1
        for _ in range(n_args):
            idx = body.find("{", pos)
            if idx < 0:
                break
            _, pos = extract_braced(body, idx)
        inner = body[pos:]
        rows = []
        for raw_ln in inner.splitlines():
            s = raw_ln.strip()
            if not s or re.match(r"^\\(?:toprule|midrule|bottomrule|cmidrule|hline|addlinespace)\b", s):
                continue
            rows.append([re.sub(r"\s+", " ", c).strip() for c in re.split(r"(?<!\\)&", s)])
        tabular_digests.append({
            "index": t_idx,
            "row_count": len(rows),
            "sha256": sha256_text(repr(rows)),
        })

    eq_digests = [
        {"index": idx, "sha256": sha256_text(re.sub(r"\s+", " ", m.group(1)).strip())}
        for idx, m in enumerate(re.finditer(r"\\begin\{(equation\*?|align\*?|gather\*?)\}(.*?)\\end\{\1\}", nc, re.S), start=1)
    ]
    alg_digests = [
        {"index": idx, "sha256": sha256_text(re.sub(r"\s+", " ", m.group(1)).strip())}
        for idx, m in enumerate(re.finditer(r"\\begin\{algorithmic\}(.*?)\\end\{algorithmic\}", nc, re.S), start=1)
    ]
    includegraphics = [m.group(1).strip() for m in re.finditer(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", nc)]
    labels = sorted(re.findall(r"\\label\{([^}]+)\}", nc))
    refs = sorted(re.findall(r"\\ref\{([^}]+)\}", nc))
    eqrefs = sorted(re.findall(r"\\eqref\{([^}]+)\}", nc))

    return {
        "tabular_digests": tabular_digests,
        "equation_digests": eq_digests,
        "algorithm_digests": alg_digests,
        "includegraphics": includegraphics,
        "labels": labels,
        "refs": refs,
        "eqrefs": eqrefs,
        "cite_first_appearance": extract_latex_cite_order(tex),
    }


_ABSTRACT_BEGIN_ENV_RE = re.compile(r"^\\begin\{abstract\}(.*)$")
_ABSTRACT_HEADING_RE = re.compile(
    r"^(?:\\noindent\s*)?\\textbf\{(?:\\color(?:\[[^\]]*\])?\{[^}]+\}\s*)?Abstract\.?:?\}(?:\\[;,: ]|\s)*(.*)$",
    re.IGNORECASE,
)
_ABSTRACT_SECTION_RE = re.compile(r"^\\section\*?\{Abstract\}(.*)$", re.IGNORECASE)
_ABSTRACT_EXIT_RE = re.compile(
    r"^(?:\\end\{abstract\}|"
    r"\\par\\noindent\\textbf\{(?:\\color(?:\[[^\]]*\])?\{[^}]+\}\s*)?Keywords:?\}|"
    r"(?:\\noindent\s*)?\\textbf\{(?:\\color(?:\[[^\]]*\])?\{[^}]+\}\s*)?Keywords:?\}|"
    r"\\keywords\b|\\keyFont\{|\\begin\{keywords\})",
    re.IGNORECASE,
)


def _brace_delta(line: str) -> int:
    """Count net unescaped `{` minus `}` brace balance on a single LaTeX line (ignoring comments)."""
    nc = re.sub(r"(?<!\\)%.*$", "", line)
    delta = 0
    i = 0
    n = len(nc)
    while i < n:
        ch = nc[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "{":
            delta += 1
        elif ch == "}":
            delta -= 1
        i += 1
    return delta


def _parse_tex_document(tex_text: str) -> dict[str, Any]:
    lines = tex_text.splitlines()
    units: list[dict[str, Any]] = []
    macros = extract_latex_macros(tex_text)

    has_begin_doc = any(r"\begin{document}" in ln for ln in lines)
    in_document = not has_begin_doc

    sec_num = 0
    subsec_num = 0
    cur_sec = "Frontmatter" if has_begin_doc else "Body"
    cur_subsec = cur_sec
    in_abstract = False
    in_braced_abstract = False
    braced_abstract_depth = 0
    braced_abstract_buf: list[tuple[int, str]] = []
    in_float: str | None = None
    in_skip_env: str | None = None
    uid = 0

    # Group contiguous multi-line body paragraphs cleanly while preserving single-line units
    para_buf: list[tuple[int, str]] = []

    def _flush_para() -> None:
        nonlocal uid
        if not para_buf:
            return
        line_start = para_buf[0][0]
        line_end = para_buf[-1][0]
        raw_joined = "\n".join(x[1] for x in para_buf)
        el_type = "abstract" if in_abstract else (
            "back_matter" if cur_sec.startswith("Back-Matter") else "body_paragraph"
        )
        _, body_only, _ = strip_container_prefix(raw_joined, el_type)
        plain = strip_latex_to_plain(body_only if el_type == "abstract" else raw_joined, macros=macros)
        wc = len(re.findall(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*", plain))
        if wc >= 4:
            uid += 1
            units.append({
                "unit_id": f"U{uid:03d}",
                "element_type": el_type,
                "section": cur_sec,
                "subsection": cur_subsec,
                "line_start": line_start,
                "line_end": line_end,
                "raw_text": raw_joined,
                "plain_text": plain,
                "word_count": wc,
            })
        para_buf.clear()

    def _flush_braced_abstract() -> None:
        nonlocal uid, in_braced_abstract, braced_abstract_depth
        if braced_abstract_buf:
            raw_joined = "\n".join(x[1] for x in braced_abstract_buf)
            _, body_only, _ = strip_container_prefix(raw_joined, "abstract")
            plain = strip_latex_to_plain(body_only, macros=macros)
            wc = len(re.findall(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*", plain))
            if wc >= 4:
                uid += 1
                units.append({
                    "unit_id": f"U{uid:03d}",
                    "element_type": "abstract",
                    "section": "Abstract",
                    "subsection": "Abstract",
                    "line_start": braced_abstract_buf[0][0],
                    "line_end": braced_abstract_buf[-1][0],
                    "raw_text": raw_joined,
                    "plain_text": plain,
                    "word_count": wc,
                })
            braced_abstract_buf.clear()
        in_braced_abstract = False
        braced_abstract_depth = 0

    for i, raw_line in enumerate(lines, start=1):
        s = raw_line.strip()

        if not in_document:
            if r"\begin{document}" in s:
                in_document = True
            continue

        if in_braced_abstract:
            braced_abstract_buf.append((i, raw_line))
            braced_abstract_depth += _brace_delta(raw_line)
            if braced_abstract_depth <= 0:
                _flush_braced_abstract()
            continue

        if (
            s.startswith(r"\bibliographystyle")
            or s.startswith(r"\bibliography")
            or s.startswith(r"\begin{thebibliography}")
            or s.startswith(r"\end{document}")
            or s.startswith(r"{\footnotesize\linespread")
        ):
            _flush_para()
            break

        if in_skip_env:
            if re.match(rf"^\\end\{{{re.escape(in_skip_env)}\}}", s):
                in_skip_env = None
            continue

        m_skip = re.match(r"^\\begin\{(equation\*?|align\*?|gather\*?|tabularx?|algorithmic|verbatim|lstlisting)\}", s)
        if m_skip:
            _flush_para()
            env = m_skip.group(1)
            if not re.search(rf"\\end\{{{re.escape(env)}\}}", s):
                in_skip_env = env
            continue

        # ING-1: General LaTeX abstract detector (`\begin{abstract}`, `\section*{Abstract}`,
        # `\abstract{...}`, and `^\noindent\textbf{(\color{...})?Abstract.?}`)
        if s.startswith(r"\abstract{"):
            _flush_para()
            in_abstract = False
            in_braced_abstract = True
            braced_abstract_buf = [(i, raw_line)]
            braced_abstract_depth = _brace_delta(raw_line)
            if braced_abstract_depth <= 0:
                _flush_braced_abstract()
            continue

        m_abs_env = _ABSTRACT_BEGIN_ENV_RE.match(s)
        if m_abs_env:
            _flush_para()
            in_abstract = True
            cur_sec = "Abstract"
            cur_subsec = "Abstract"
            rest = m_abs_env.group(1).strip()
            if rest:
                para_buf.append((i, raw_line))
                if r"\end{abstract}" in rest:
                    _flush_para()
                    in_abstract = False
                    cur_sec = "Frontmatter" if has_begin_doc else "Body"
                    cur_subsec = cur_sec
            continue

        m_abs_sec = _ABSTRACT_SECTION_RE.match(s)
        if m_abs_sec:
            _flush_para()
            in_abstract = True
            cur_sec = "Abstract"
            cur_subsec = "Abstract"
            continue

        m_abs_hdr = _ABSTRACT_HEADING_RE.match(s)
        if m_abs_hdr:
            _flush_para()
            in_abstract = True
            cur_sec = "Abstract"
            cur_subsec = "Abstract"
            rest = m_abs_hdr.group(1).strip()
            if rest:
                para_buf.append((i, raw_line))
            continue

        if in_abstract and _ABSTRACT_EXIT_RE.match(s):
            _flush_para()
            in_abstract = False
            cur_sec = "Frontmatter" if has_begin_doc else "Body"
            cur_subsec = cur_sec
            continue

        if in_abstract and re.match(
            r"^(?:\\noindent)?(?:\\textbf|\\section)\{(Background|Objective|Methods|Results|Conclusion):\}", s
        ):
            _flush_para()
            m = re.match(r"^(?:\\noindent)?(?:\\textbf|\\section)\{([^:]+):\}", s)
            sub_lbl = m.group(1) if m else "Abstract"
            plain = strip_latex_to_plain(s, macros=macros)
            uid += 1
            units.append({
                "unit_id": f"U{uid:03d}",
                "element_type": "abstract",
                "section": "Abstract",
                "subsection": f"Abstract ({sub_lbl})",
                "line_start": i,
                "line_end": i,
                "raw_text": raw_line,
                "plain_text": plain,
                "word_count": len(re.findall(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*", plain)),
            })
            continue

        m_sec = re.match(r"^\\section(\*?)\{([^}]+)\}", s)
        if m_sec:
            _flush_para()
            in_abstract = False
            is_star = bool(m_sec.group(1))
            title = m_sec.group(2).strip()
            if is_star:
                cur_sec = f"Back-Matter: {title}"
                cur_subsec = cur_sec
            else:
                sec_num += 1
                subsec_num = 0
                cur_sec = f"{sec_num} {title}"
                cur_subsec = cur_sec
            continue

        m_sub = re.match(r"^\\subsection\*?\{([^}]+)\}", s)
        if m_sub:
            _flush_para()
            subsec_num += 1
            cur_subsec = f"{sec_num}.{subsec_num} {m_sub.group(1).strip()}"
            continue

        m_beg_float = re.match(r"^\\begin\{(table|figure|algorithm)\*?\}", s)
        if m_beg_float:
            _flush_para()
            in_float = m_beg_float.group(1)
            continue
        if in_float and re.match(rf"^\\end\{{{in_float}\*?\}}", s):
            in_float = None
            continue

        if in_float:
            if r"\caption{" in s:
                idx = s.find(r"\caption{") + len(r"\caption")
                cap_raw, _ = extract_braced(s, idx)
                plain = strip_latex_to_plain(cap_raw, macros=macros)
                uid += 1
                units.append({
                    "unit_id": f"U{uid:03d}",
                    "element_type": f"{in_float}_caption",
                    "section": cur_sec,
                    "subsection": cur_subsec,
                    "line_start": i,
                    "line_end": i,
                    "raw_text": raw_line,
                    "plain_text": plain,
                    "word_count": len(re.findall(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*", plain)),
                })
            elif r"\tablenote{" in s or r"\tablenotecol{" in s:
                cmd = r"\tablenote" if r"\tablenote{" in s else r"\tablenotecol"
                idx = s.find(cmd + "{") + len(cmd)
                note_raw, _ = extract_braced(s, idx)
                plain = strip_latex_to_plain(note_raw, macros=macros)
                uid += 1
                units.append({
                    "unit_id": f"U{uid:03d}",
                    "element_type": "table_note",
                    "section": cur_sec,
                    "subsection": cur_subsec,
                    "line_start": i,
                    "line_end": i,
                    "raw_text": raw_line,
                    "plain_text": plain,
                    "word_count": len(re.findall(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*", plain)),
                })
            continue

        if (
            not s
            or s.startswith("%")
            or s.startswith(r"\[")
            or s.startswith(r"\]")
            or cur_sec == "Frontmatter"
            or re.match(r"^\\(?:begin|end)\{(?:enumerate|itemize|description|document|@twocolumnfalse|abstract)\}", s)
            or re.match(r"^\\(?:setlength|vspace|hspace|par\\noindent\{\\footnotesize|tiny|begingroup|endgroup|maketitle|title|author|date|label|linenumbers|nolinenumbers)\b", s)
            or s in {r"\FloatBarrier", r"\thispagestyle{firstpage}", "}]", "}"}
        ):
            _flush_para()
            continue

        if re.match(r"^\\item(?:\[|\s|$)", s):
            _flush_para()
            plain = strip_latex_to_plain(s, macros=macros)
            uid += 1
            units.append({
                "unit_id": f"U{uid:03d}",
                "element_type": "list_item",
                "section": cur_sec,
                "subsection": cur_subsec,
                "line_start": i,
                "line_end": i,
                "raw_text": raw_line,
                "plain_text": plain,
                "word_count": len(re.findall(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*", plain)),
            })
            continue

        para_buf.append((i, raw_line))

    _flush_braced_abstract()
    _flush_para()
    return {
        "format": "latex",
        "units": units,
        "macros": macros,
        "structural_invariants": extract_latex_structural_invariants(tex_text),
    }


def _parse_markdown_document(md_text: str) -> dict[str, Any]:
    lines = md_text.splitlines()
    units: list[dict[str, Any]] = []
    cur_sec = "Document"
    cur_subsec = "Document"
    in_frontmatter = False
    in_fence = False
    in_math_block = False
    uid = 0
    para_buf: list[tuple[int, str]] = []
    code_digests: list[str] = []
    table_digests: list[str] = []
    cur_table: list[str] = []

    def _flush_table() -> None:
        if cur_table:
            table_digests.append(sha256_text("\n".join(cur_table)))
            cur_table.clear()

    def _flush_para() -> None:
        nonlocal uid
        if not para_buf:
            return
        raw_joined = "\n".join(x[1] for x in para_buf)
        plain = strip_markdown_to_plain(raw_joined)
        wc = len(re.findall(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*", plain))
        if wc >= 4:
            uid += 1
            units.append({
                "unit_id": f"U{uid:03d}",
                "element_type": "body_paragraph",
                "section": cur_sec,
                "subsection": cur_subsec,
                "line_start": para_buf[0][0],
                "line_end": para_buf[-1][0],
                "raw_text": raw_joined,
                "plain_text": plain,
                "word_count": wc,
            })
        para_buf.clear()

    fence_buf: list[str] = []
    for i, raw_line in enumerate(lines, start=1):
        s = raw_line.strip()
        if i == 1 and s == "---":
            in_frontmatter = True
            continue
        if in_frontmatter:
            if s == "---":
                in_frontmatter = False
            continue
        if s.startswith("```") or s.startswith("~~~"):
            _flush_para()
            _flush_table()
            if in_fence:
                fence_buf.append(raw_line)
                code_digests.append(sha256_text("\n".join(fence_buf)))
                fence_buf.clear()
                in_fence = False
            else:
                in_fence = True
                fence_buf = [raw_line]
            continue
        if in_fence:
            fence_buf.append(raw_line)
            continue
        if s.startswith("$$"):
            _flush_para()
            _flush_table()
            if s == "$$" or not s.endswith("$$") or len(s) == 2:
                in_math_block = not in_math_block
            continue
        if in_math_block:
            continue
        if s.startswith("|") and "|" in s[1:]:
            _flush_para()
            cur_table.append(raw_line)
            continue
        _flush_table()

        m_h = re.match(r"^(#{1,6})\s+(.+)$", s)
        if m_h:
            _flush_para()
            level = len(m_h.group(1))
            title = m_h.group(2).strip()
            if level <= 2:
                cur_sec = title
                cur_subsec = title
            else:
                cur_subsec = title
            continue

        if not s or re.match(r"^\[\^[^\]]+\]:", s):
            _flush_para()
            continue

        if re.match(r"^\s*(?:[-*+]|\d+\.)\s+", raw_line):
            _flush_para()
            plain = strip_markdown_to_plain(re.sub(r"^\s*(?:[-*+]|\d+\.)\s+", "", raw_line))
            wc = len(re.findall(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*", plain))
            if wc >= 4:
                uid += 1
                units.append({
                    "unit_id": f"U{uid:03d}",
                    "element_type": "list_item",
                    "section": cur_sec,
                    "subsection": cur_subsec,
                    "line_start": i,
                    "line_end": i,
                    "raw_text": raw_line,
                    "plain_text": plain,
                    "word_count": wc,
                })
            continue

        para_buf.append((i, raw_line))

    _flush_para()
    _flush_table()
    return {
        "format": "markdown",
        "units": units,
        "structural_invariants": {
            "code_block_digests": code_digests,
            "table_digests": table_digests,
        },
    }


def _parse_txt_document(txt_text: str) -> dict[str, Any]:
    lines = txt_text.splitlines()
    units: list[dict[str, Any]] = []
    uid = 0
    para_buf: list[tuple[int, str]] = []

    def _flush() -> None:
        nonlocal uid
        if not para_buf:
            return
        raw_joined = "\n".join(x[1] for x in para_buf)
        plain = re.sub(r"\s+", " ", raw_joined).strip()
        wc = len(re.findall(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*", plain))
        if wc >= 3:
            uid += 1
            units.append({
                "unit_id": f"U{uid:03d}",
                "element_type": "body_paragraph",
                "section": "Body",
                "subsection": "Body",
                "line_start": para_buf[0][0],
                "line_end": para_buf[-1][0],
                "raw_text": raw_joined,
                "plain_text": plain,
                "word_count": wc,
            })
        para_buf.clear()

    for i, raw_line in enumerate(lines, start=1):
        if not raw_line.strip():
            _flush()
        else:
            para_buf.append((i, raw_line))
    _flush()
    return {
        "format": "text",
        "units": units,
        "structural_invariants": {},
    }


def _parse_docx_document(docx_path: str | Path) -> dict[str, Any]:
    struct = read_docx_structure(docx_path)
    units: list[dict[str, Any]] = []
    cur_sec = "Document"
    uid = 0
    for p in struct["paragraphs"]:
        txt = p["text"].strip()
        if not txt:
            continue
        if p["is_heading"]:
            cur_sec = txt
            continue
        wc = len(re.findall(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*", txt))
        if wc >= 4:
            uid += 1
            units.append({
                "unit_id": f"U{uid:03d}",
                "element_type": "body_paragraph",
                "section": cur_sec,
                "subsection": cur_sec,
                "para_index": p["para_index"],
                "line_start": p["para_index"] + 1,
                "line_end": p["para_index"] + 1,
                "raw_text": p["text"],
                "plain_text": re.sub(r"\s+", " ", txt),
                "word_count": wc,
                "has_omath": p["has_omath"],
            })
    return {
        "format": "docx",
        "units": units,
        "structural_invariants": {
            "table_digests": struct["table_digests"],
            "omath_digests": struct["omath_digests"],
        },
    }


def detect_document_format(path: str | Path) -> str:
    ext = Path(path).suffix.lower()
    if ext in {".tex", ".ltx"}:
        return "latex"
    if ext in {".md", ".markdown"}:
        return "markdown"
    if ext == ".docx":
        return "docx"
    return "text"


def parse_document(source_path: str | Path, fmt: str | None = None) -> dict[str, Any]:
    """Parse `.tex`, `.md`, `.docx`, or `.txt` into units and sentence-level records with SHA-256 hashes."""
    p = Path(source_path)
    doc_fmt = fmt or detect_document_format(p)
    if doc_fmt == "docx":
        parsed = _parse_docx_document(p)
    else:
        raw_content = read_text_utf8(p)
        if doc_fmt == "latex":
            parsed = _parse_tex_document(raw_content)
        elif doc_fmt == "markdown":
            parsed = _parse_markdown_document(raw_content)
        else:
            parsed = _parse_txt_document(raw_content)

    latex_aware = doc_fmt == "latex"
    doc_macros = parsed.get("macros") if latex_aware else None
    sentences: list[dict[str, Any]] = []
    sid = 0
    for u in parsed["units"]:
        prefix, body, suffix = strip_container_prefix(u["raw_text"], u["element_type"])
        u["prefix"] = prefix
        u["body"] = body
        u["suffix"] = suffix
        raw_sents = split_sentences(body, latex_aware=latex_aware)
        u["sentence_ids"] = []
        for idx_in_unit, raw_s in enumerate(raw_sents):
            sid += 1
            sent_id = f"S{sid:04d}"
            u["sentence_ids"].append(sent_id)
            if doc_fmt == "latex":
                plain_s = strip_latex_to_plain(raw_s, macros=doc_macros)
            elif doc_fmt == "markdown":
                plain_s = strip_markdown_to_plain(raw_s)
            else:
                plain_s = re.sub(r"\s+", " ", raw_s).strip()
            sentences.append({
                "sentence_id": sent_id,
                "unit_id": u["unit_id"],
                "sentence_index_in_unit": idx_in_unit,
                "element_type": u["element_type"],
                "section": u["section"],
                "subsection": u["subsection"],
                "line_start": u["line_start"],
                "line_end": u["line_end"],
                "para_index": u.get("para_index"),
                "raw_text": raw_s,
                "plain_text": plain_s,
                "word_count": len(re.findall(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*", plain_s)),
                "raw_sha256": sha256_text(raw_s),
                "canonical_sha256": canonical_sha256(plain_s),
            })

    parsed["source_path"] = str(p)
    parsed["sentences"] = sentences
    parsed["total_units"] = len(parsed["units"])
    parsed["total_sentences"] = len(sentences)
    return parsed


def extract_document_vocabulary(parsed_doc: dict[str, Any]) -> set[str]:
    """Extract lowercase words and hyphenated forms from parsed source for PDF de-hyphenation (Fix #8)."""
    vocab: set[str] = set()
    for u in parsed_doc.get("units", []):
        for tok in re.findall(r"[A-Za-z]+(?:-[A-Za-z]+)*", u.get("plain_text", "")):
            vocab.add(tok.lower())
    return vocab


# ---------------------------------------------------------------------------
# Cryptographic SHA-256 Clean-Sentence Locks
# ---------------------------------------------------------------------------
def build_clean_sentence_locks(sentences: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Build SHA-256 raw+canonical lock records for all LOCKED_CLEAN sentences."""
    locks: list[dict[str, Any]] = []
    for s in sentences:
        if s.get("lock_status") in {"LOCKED_CLEAN", "LOCKED_NEW_CLEAN", "LOCKED_WHITE"}:
            locks.append({
                "sentence_id": s["sentence_id"],
                "unit_id": s.get("unit_id"),
                "section": s.get("section"),
                "line_start": s.get("line_start"),
                "para_index": s.get("para_index"),
                "raw_sha256": s.get("raw_sha256") or sha256_text(s["raw_text"]),
                "canonical_sha256": s.get("canonical_sha256") or canonical_sha256(s.get("plain_text", s["raw_text"])),
                "preview": s.get("plain_text", s["raw_text"])[:120],
            })
    return locks


def verify_clean_sentence_locks(
    candidate_doc: dict[str, Any],
    locks: list[dict[str, Any]],
    mode: str = "raw",
) -> dict[str, Any]:
    """Verify 100% SHA-256 clean-sentence preservation with exact multiplicity matching."""
    cand_raw_counts: Counter[str] = Counter()
    cand_canon_counts: Counter[str] = Counter()
    for s in candidate_doc.get("sentences", []):
        cand_raw_counts[s["raw_sha256"]] += 1
        cand_canon_counts[s["canonical_sha256"]] += 1

    expected_raw: Counter[str] = Counter()
    expected_canon: Counter[str] = Counter()
    raw_map: dict[str, list[dict[str, Any]]] = {}
    canon_map: dict[str, list[dict[str, Any]]] = {}

    for lk in locks:
        rh = lk["raw_sha256"]
        ch = lk["canonical_sha256"]
        expected_raw[rh] += 1
        expected_canon[ch] += 1
        raw_map.setdefault(rh, []).append(lk)
        canon_map.setdefault(ch, []).append(lk)

    missing_raw: list[dict[str, Any]] = []
    for rh, exp_cnt in expected_raw.items():
        got = cand_raw_counts.get(rh, 0)
        if got < exp_cnt:
            missing_raw.extend(raw_map[rh][: exp_cnt - got])

    missing_canon: list[dict[str, Any]] = []
    for ch, exp_cnt in expected_canon.items():
        got = cand_canon_counts.get(ch, 0)
        if got < exp_cnt:
            missing_canon.extend(canon_map[ch][: exp_cnt - got])

    missing = missing_raw if mode == "raw" else missing_canon
    return {
        "ok": len(missing) == 0,
        "mode": mode,
        "total_locked": len(locks),
        "verified_verbatim": len(locks) - len(missing),
        "altered_or_missing_count": len(missing),
        "raw_missing_count": len(missing_raw),
        "canonical_missing_count": len(missing_canon),
        "altered_or_missing": missing[:25],
    }


# ---------------------------------------------------------------------------
# Reversible Token Freezer (Sentinels: ⟦CITE_001⟧, ⟦MATH_001⟧, ⟦NUM_001⟧, ⟦TERM_001⟧, ...)
# ---------------------------------------------------------------------------

# Shared cross-domain entity patterns (strictly ordered most-specific -> general)
DOTTED_BIO_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_])[A-Z][A-Za-z0-9]{1,6}\.(?:[a-z]{1,5}\d+[A-Za-z0-9]*|[A-Z]{2,}[A-Za-z0-9]*|\d+[A-Za-z]+[A-Za-z0-9]*)(?![A-Za-z0-9_])"
)
SIGNED_MARKER_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:"
    r"[A-Z][A-Za-z0-9\-]{0,7}\d+[A-Za-z]{0,2}\+"
    r"|[A-Z]{2,}[A-Za-z0-9\-]{0,5}\d+[A-Za-z]{0,2}-"
    r")(?![A-Za-z0-9_])"
)
COMPOUND_STANDARD_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:"
    r"[A-Z]{2,}(?:[+-][A-Z0-9][A-Za-z0-9]*)+"
    r"|[A-Z]{1,3}-[a-z]{1,2}[A-Z]{2,}[A-Za-z0-9]*"
    r"|[a-z]{1,2}[A-Z]{2,}-[A-Z]{2,}[A-Za-z0-9]*"
    r"|[A-Z]-[A-Z]{2,}[A-Za-z0-9]*"
    r"|[A-Z][a-z]+-[A-Z]{2,}[A-Za-z0-9]*"
    r"|[A-Z]\d+-like\b"
    r"|(?:macro|micro|weighted)-[A-Z][A-Za-z0-9]*(?:-[A-Z0-9]+)*"
    r"|\d+-[A-Z]{2,}[A-Za-z0-9]*"
    r")(?![A-Za-z0-9_])"
)
SNAKE_ID_RE = re.compile(r"\b[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)+\b")
GENE_ALNUM_RE = re.compile(r"\b(?:[A-Z][A-Z0-9]*\d[A-Z0-9]*|[A-Z]\d+[A-Za-z][A-Za-z0-9]*)\b")
MIXED_CASE_NAME_RE = re.compile(
    r"\b(?:[A-Z][a-z]+[A-Z][A-Za-z0-9]*|[A-Z]{2,}[a-z]{2,}[A-Za-z0-9]*|[A-Z]{2,}[a-z]\d+[A-Za-z0-9]*|[a-z]{1,2}[A-Z]{2,}[A-Za-z0-9]*)\b"
)
HYPHEN_RANK_RE = re.compile(r"\btop-\d+\b", re.IGNORECASE)
ALLCAPS_ACRONYM_RE = re.compile(r"\b[A-Z]{2,}[0-9]*\b")


def _build_term_patterns() -> list[re.Pattern[str]]:
    known_all = sorted(set(KNOWN_MULTIWORD_STANDARDS) | set(KNOWN_DATASET_NAMES), key=len, reverse=True)
    multi_pat = "|".join(re.escape(t) for t in known_all)
    return [
        # 1. Known multiword clinical/engineering standards & public benchmark dataset names
        re.compile(rf"\b(?:{multi_pat})\b"),
        # 2. Dotted cell lines & biological/technical identifiers (EA.hy926, U87.MG, NIH.3T3)
        DOTTED_BIO_TOKEN_RE,
        # 3. Signed immune/surface/ion markers (CD8+, CD4+, HER2+, PD-L1+, Ca2+)
        SIGNED_MARKER_RE,
        # 4. Clinical/technical/bio hyphenated & plus standards (TRIPOD+AI, RT-qPCR, THP-1, TIB-202, CRL-2922, M1-like, macro-F1, macro-AUC-ROC, Q-SHAP, 1-RDM)
        COMPOUND_STANDARD_RE,
        # 5. Hyphenated rank tokens kept atomic (top-2, top-5) so number freezer never steals `-2`
        HYPHEN_RANK_RE,
        # 6. Snake-case / hardware / dataset identifiers (ibm_kingston, Case_ID, brain_mri_radiomics)
        SNAKE_ID_RE,
        # 7. Bioinformatics gene symbols & alphanumeric accessions/codes (F5, PHF5A, S100A12, C9ORF66, BCL2A1, EDA2R, TNFRSF10D, GSE20680, T1Gd, L2)
        GENE_ALNUM_RE,
        # 8. Mixed-case CamelCase & Multi-Caps+Lowercase dataset/model/RNA names (OhioT1DM, CGMacros, DINOv2, BioBERT, PyTorch, mRNA, qPCR)
        MIXED_CASE_NAME_RE,
        # 9. Pure ALL-CAPS acronyms & gene symbols (AUROC, AZH, BAX, NFKBIZ, WGCNA, STEMI, CAD, SVM, ATCC, AMI, MRI, QAOA)
        ALLCAPS_ACRONYM_RE,
    ]


_TERM_PATTERNS = _build_term_patterns()

# Container-level markup patterns (frozen FIRST so internal digits/terms stay atomic)
_CONTAINER_FREEZE_SPEC: list[tuple[str, re.Pattern[str]]] = [
    ("CITE", re.compile(r"\\cite[a-zA-Z]*(?:\[[^\]]*\])*\{[^}]+\}")),
    ("REF", re.compile(r"\\(?:ref|eqref|pageref|autoref|cref|Cref|label)\{[^}]+\}")),
    ("URL", re.compile(r"\\(?:url|href)\{[^}]+\}(?:\{[^}]+\})?|https?://[^\s)\]>]+|\b10\.\d{4,9}/[^\s,;)\]]+")),
    ("CODE", re.compile(r"\\texttt\{[^{}]*\}|`[^`]+`")),
    ("MATH", re.compile(r"\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)|(?<!\\)\$(?!\s)(?:\\.|[^$\n\\])+?(?<!\s)\$")),
]

# Numeric, set-notation, ± interval, inequality, range (including LaTeX `--`), scientific-notation,
# leading-dot decimal (`.971`, `.109`), and unit patterns (frozen AFTER terms!)
_NUM_ATOM = r"(?:\d+(?:,\d{3})*(?:\.\d+)?|\.\d+)"
_PREFIX_OP = r"(?:(?:<=|>=|<|>|≤|≥|±|\+)\s*|(?:(?<=^)|(?<=[\s(\[{,:;=/]))[-–−]\s*)"
_SCI_SUFFIX = r"(?:\s*(?:×|x)\s*10\^\{?-?\d+\}?|\^\{?-?\d+\}?|[eE][+-]?\d+)"
_RANGE_SUFFIX = rf"(?:\s*(?:--|[–−\-])\s*{_NUM_ATOM})"
_UNIT_SUFFIX = (
    r"(?:(?:\\,|\s)*(?:\\%|%|pp\b|ms\b|Hz\b|kHz\b|MHz\b|GHz\b|GB\b|MB\b|KB\b|mm\b|cm\b|mL\b|AUROC\b)"
    r"|(?:\\,|\s+)s\b"
    r"|(?:\s*-\s*|\s+)fold\b)"
)

_NUMBER_FREEZE_SPEC: list[tuple[str, re.Pattern[str]]] = [
    # N1: Set notation / intervals / braced math tuples like {0, 1}, [67,68,69]
    ("NUM", re.compile(r"\{[0-9.,\s+-]+\}|\[[0-9]+(?:\s*,\s*[0-9]+)+\]")),
    # N2: Atomic `X ± Y` intervals/bounds with optional units (`87.2% ± 2.3%`, `3.89 ± 0.32-fold`, `3.91 ± 0.22- fold`)
    (
        "NUM",
        re.compile(
            rf"(?<![A-Za-z0-9_.]){_NUM_ATOM}(?:(?:\\,|\s)*(?:\\%|%))?"
            rf"\s*±\s*{_NUM_ATOM}(?:{_UNIT_SUFFIX})?"
        ),
    ),
    # N3: Inequalities, signed numbers, leading-dot decimals, LaTeX `--`/hyphen ranges, sci notation, & units
    # Explicitly never steals `-` from hyphenated word-digit ranks like `top-2` or `step-2`!
    (
        "NUM",
        re.compile(
            rf"(?:{_PREFIX_OP}|(?<![A-Za-z0-9_.]))"
            rf"{_NUM_ATOM}"
            rf"(?:{_SCI_SUFFIX})?"
            rf"(?:{_RANGE_SUFFIX})?"
            rf"(?:{_UNIT_SUFFIX}|(?![A-Za-z]))"
        ),
    ),
]

_STANDALONE_ESC_PERCENT_RE = re.compile(r"\\%")


def _compile_extra_term_pattern(terms: list[str]) -> re.Pattern[str] | None:
    """Compile case-sensitive longest-first boundary-safe regex for user-supplied protected terms."""
    cleaned = sorted({t.strip() for t in terms if t and t.strip()}, key=len, reverse=True)
    if not cleaned:
        return None
    parts: list[str] = []
    for t in cleaned:
        lb = r"(?<![A-Za-z0-9_])" if re.match(r"[A-Za-z0-9_]", t[0]) else ""
        rb = r"(?![A-Za-z0-9_])" if re.match(r"[A-Za-z0-9_+-]", t[-1]) else ""
        parts.append(f"{lb}{re.escape(t)}{rb}")
    return re.compile("|".join(parts))


def _apply_outside_sentinels(text: str, fn: Any) -> str:
    """Apply `fn(segment)` strictly to substrings outside existing `⟦...⟧` sentinels."""
    out_parts: list[str] = []
    last = 0
    for sm in SENTINEL_RE.finditer(text):
        out_parts.append(fn(text[last : sm.start()]))
        out_parts.append(sm.group(0))
        last = sm.end()
    out_parts.append(fn(text[last:]))
    return "".join(out_parts)


def freeze_protected_tokens(
    text: str,
    extra_protected_terms: list[str] | None = None,
    freeze_numbers: bool = True,
    freeze_terms: bool = True,
    *,
    extra_terms: list[str] | None = None,
    protected_terms: list[str] | None = None,
) -> dict[str, Any]:
    """Replace protected markup, math, URLs, custom terms, acronyms/standards, bio symbols,
    and numbers/inequalities/ranges with reversible sentinels (`⟦CITE_001⟧`, `⟦REF_001⟧`,
    `⟦MATH_001⟧`, `⟦TERM_001⟧`, `⟦NUM_001⟧`)."""
    counters: dict[str, int] = Counter()
    sentinel_map: dict[str, str] = {}
    sentinel_order: list[dict[str, str]] = []

    def _register(kind: str, raw_val: str) -> str:
        counters[kind] += 1
        token = f"⟦{kind}_{counters[kind]:03d}⟧"
        sentinel_map[token] = raw_val
        sentinel_order.append({"sentinel": token, "kind": kind, "original": raw_val})
        return token

    working = text

    # 1. Container-level freezing (CITE, REF, URL, CODE, MATH)
    for kind, pat in _CONTAINER_FREEZE_SPEC:
        working = _apply_outside_sentinels(
            working,
            lambda seg, _p=pat, _k=kind: _p.sub(lambda m: _register(_k, m.group(0)), seg),
        )

    # 1b. User-supplied custom protected terms (always honored, longest-first, case-sensitive -> ⟦TERM_###⟧)
    merged_extra: list[str] = []
    for src_list in (extra_protected_terms, extra_terms, protected_terms):
        if src_list:
            merged_extra.extend(str(x) for x in src_list if x and str(x).strip())
    if merged_extra:
        extra_pat = _compile_extra_term_pattern(merged_extra)
        if extra_pat is not None:
            working = _apply_outside_sentinels(
                working,
                lambda seg, _p=extra_pat: _p.sub(lambda m: _register("TERM", m.group(0)), seg),
            )

    # 2. Protected technical terms, clinical standards, bio symbols, acronyms, and identifiers BEFORE numbers
    #    so standards like `CLAIM 2024`, `HL7 FHIR`, `1-RDM`, `T1Gd`, `PHF5A`, `CD8+`, `EA.hy926`, `top-2` stay atomic.
    if freeze_terms:
        for pat in _TERM_PATTERNS:
            working = _apply_outside_sentinels(
                working,
                lambda seg, _p=pat: _freeze_terms_in_segment(seg, _p, _register),
            )

    # 3. Exact numbers, ± intervals, inequalities, ranges (`--`), leading-dot decimals, sci notation, and units
    if freeze_numbers:
        for kind, pat in _NUMBER_FREEZE_SPEC:
            def _num_seg(seg: str, _p: re.Pattern[str] = pat, _k: str = kind) -> str:
                def _repl(m: re.Match[str]) -> str:
                    val = m.group(0)
                    stripped = val.lstrip()
                    lead = val[: len(val) - len(stripped)]
                    if not re.search(r"\d", stripped):
                        return val
                    return lead + _register(_k, stripped)
                return _p.sub(_repl, seg)

            working = _apply_outside_sentinels(working, _num_seg)

        # 3b. Any standalone escaped LaTeX percent `\%` not attached to a number stays frozen too
        working = _apply_outside_sentinels(
            working,
            lambda seg: _STANDALONE_ESC_PERCENT_RE.sub(lambda m: _register("CODE", m.group(0)), seg),
        )

    return {
        "frozen_text": working,
        "sentinel_map": sentinel_map,
        "sentinel_order": sentinel_order,
        "counts_by_kind": dict(counters),
    }


def _freeze_terms_in_segment(seg: str, pat: re.Pattern[str], register_fn: Any) -> str:
    def _repl(m: re.Match[str]) -> str:
        val = m.group(0)
        if val in _NON_ACRONYM_WORDS:
            return val
        return register_fn("TERM", val)

    return pat.sub(_repl, seg)


def restore_protected_tokens(text: str, sentinel_map: dict[str, str]) -> dict[str, Any]:
    """Restore sentinels back to exact originals and verify 1-to-1 bijection and zero leakage."""
    found = [m.group(0) for m in SENTINEL_RE.finditer(text)]
    expected_set = set(sentinel_map.keys())
    found_counts = Counter(found)

    missing = sorted(tok for tok in expected_set if found_counts.get(tok, 0) == 0)
    duplicated = sorted(tok for tok, c in found_counts.items() if c > 1)
    unknown = sorted(tok for tok in found_counts if tok not in expected_set)

    restored = SENTINEL_RE.sub(lambda m: sentinel_map.get(m.group(0), m.group(0)), text)
    unresolved = [m.group(0) for m in SENTINEL_RE.finditer(restored)]
    dangling_brackets = ("⟦" in restored) or ("⟧" in restored)

    ok = (
        not missing
        and not duplicated
        and not unknown
        and not unresolved
        and not dangling_brackets
    )
    return {
        "ok": ok,
        "restored_text": restored,
        "expected_count": len(expected_set),
        "found_count": len(found),
        "missing_sentinels": missing,
        "duplicated_sentinels": duplicated,
        "unknown_sentinels": unknown,
        "unresolved_sentinels": unresolved,
        "dangling_brackets": dangling_brackets,
    }
