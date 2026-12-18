"""Deterministic stylometric, anti-Goodhart Mode B, WP:AISIGNS, Kobak-2025, Purple-spin,
and scholarly voice feature extraction (100% pure Python stdlib).

Computes all 13 calibrated `Tier1_ZeroML_AntiGoodhart_13f` features plus Walter-parity
stylometry (`MTLD`, `CV`, `IQR`, adjacent `|ΔL|`, `passive_pct`, `hyphen_stack_rate`,
`opener_entropy`, `trigram_jaccard`), Wikipedia `WP:AISIGNS` + Kobak (2025) tells,
and the Turnitin-Purple Paraphrase-Spin Alert Detector.
"""

from __future__ import annotations

from collections import Counter
import difflib
import json
import math
from pathlib import Path
import re
from typing import Any

from prose_humanizer.locks_and_freeze import split_sentences, strip_latex_to_plain


DATA_PATH = Path(__file__).resolve().parent / "data" / "calibrated_weights.json"
_WEIGHTS_CACHE: dict[str, Any] | None = None


def load_calibrated_data() -> dict[str, Any]:
    global _WEIGHTS_CACHE
    if _WEIGHTS_CACHE is None:
        _WEIGHTS_CACHE = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    return _WEIGHTS_CACHE


# Stopwords for content-word extraction (matches `neural_turnitin_oracle.py` & LOMO calibration)
STOP_WORDS = frozenset({
    "the", "a", "an", "of", "in", "to", "for", "with", "on", "at", "from", "by", "as",
    "and", "or", "but", "is", "are", "was", "were", "be", "been", "being", "that", "this",
    "these", "those", "it", "its", "they", "their", "them", "which", "not", "no", "all",
    "each", "both", "into", "through", "under", "over", "across", "within", "without",
    "than", "then", "also", "more", "most", "only", "can", "may", "will", "would",
    "should", "could", "have", "has", "had", "do", "does", "did", "such", "there",
    "here", "when", "where", "while", "whereas", "who", "whom", "whose", "what",
    "our", "we", "us", "you", "your", "he", "she", "his", "her", "if", "so", "nor",
    "yet", "about", "after", "before", "between", "during", "since", "until", "upon",
    "per", "via", "among", "against", "above", "below", "up", "down", "out", "off",
})

# Analytic function words tracked in Walter forensics (`18.31% -> 33.33%`, target `25-32%`)
FUNCTION_WORDS = STOP_WORDS | frozenset({
    "shall", "must", "might", "ought", "some", "any", "many", "few", "several",
    "every", "either", "neither", "other", "another", "same", "own", "very",
    "still", "even", "just", "well", "too", "how", "why", "because", "although",
    "though", "unless", "whether", "however", "therefore", "thus", "hence",
})

GENERIC_OPENERS = frozenset({
    "the", "this", "these", "those", "it", "they", "there", "such", "our", "we",
})

PREPOSITION_OPENERS = frozenset({
    "in", "on", "at", "by", "for", "from", "with", "within", "without", "across",
    "under", "over", "during", "through", "between", "among", "after", "before",
    "beyond", "despite", "against", "toward", "towards", "throughout", "into",
    "inside", "regarding", "concerning", "following", "using", "given", "based",
})

DISCOURSE_OPENERS = frozenset({
    "however", "therefore", "thus", "hence", "moreover", "furthermore", "additionally",
    "consequently", "nevertheless", "nonetheless", "meanwhile", "similarly", "conversely",
    "specifically", "notably", "importantly", "crucially", "overall", "finally",
    "first", "second", "third", "fourth", "firstly", "secondly", "thirdly", "instead",
    "alternatively", "accordingly", "subsequently", "indeed", "likewise",
})

SUBORDINATOR_OPENERS = frozenset({
    "although", "though", "while", "whereas", "because", "since", "if", "unless",
    "when", "whenever", "where", "even", "once", "until", "whether",
})

# V3.1 Decomposed Function-Word Inventories (anti-Goodhart separation of articles vs prepositions)
ARTICLES = frozenset({"the", "a", "an"})

PREPOSITIONS = frozenset({
    "of", "in", "to", "for", "with", "on", "at", "from", "by", "as",
    "into", "through", "under", "over", "across", "within", "without",
    "between", "among", "during", "after", "before", "against", "about",
    "above", "below", "upon", "per", "via", "beyond", "despite",
    "toward", "towards", "throughout", "inside", "outside", "around",
    "near", "along", "behind", "beside", "until", "since", "onto",
})

AUX_BE_WORDS = frozenset({"is", "are", "was", "were", "be", "been", "being", "am"})

SUBORDINATORS = frozenset({
    "that", "which", "who", "whom", "whose", "where", "when", "while",
    "whereas", "although", "though", "because", "since", "if", "unless",
    "until", "whether", "once", "whenever", "wherever",
})

NOMINAL_SUFFIX_RE = re.compile(
    r"^[a-z]{3,}(?:tion|sion|ment|ness|ity|ance|ence|ization|isation)s?$"
)
NON_NOMINAL_WORDS = frozenset({
    "section", "sections", "station", "stations", "moment", "moments",
    "element", "elements", "segment", "segments", "comment", "comments",
    "document", "documents", "experiment", "experiments", "instrument", "instruments",
    "patient", "patients", "present", "different", "current", "implement",
    "mention", "mentions", "question", "questions", "action", "actions",
    "fraction", "fractions", "function", "functions", "motion", "portion",
    "version", "versions", "distance", "distances", "instance", "instances",
    "sentence", "sentences", "sequence", "sequences", "reference", "references",
})

# V3.1 Symmetric Parallelism Patterns (OP-4b targets invisible to legacy ANTITHESIS_RE)
_SYMM_DESPITE_ING_RE = re.compile(
    r"\bdespite\s+[a-z]{3,}ing\b[^.!?]{2,120}\bdespite\s+[a-z]{3,}ing\b",
    re.IGNORECASE,
)
_SYMM_WHILE_ING_RE = re.compile(
    r"\bwhile\s+[a-z]{3,}ing\b[^.!?]{2,120}\bwhile\s+[a-z]{3,}ing\b",
    re.IGNORECASE,
)
_SYMM_WITHOUT_PAIR_RE = re.compile(
    r"\bwithout\b[^.!?]{2,90}(?:,\s*(?:and|but|while|whereas)|;)\s+[^.!?]{2,90}\bwithout\b",
    re.IGNORECASE,
)
_SYMM_YET_DESPITE_RE = re.compile(
    r"\byet\b[^.!?]{2,80}\bdespite\b[^.!?]{2,100}\b(?:and|while|whereas)\b[^.!?]{2,80}\bdespite\b",
    re.IGNORECASE,
)
_SYMM_CONTRAST_SEMI_RE = re.compile(
    r"\b(?:yet|whereas|while|despite|without|unlike|instead|rather|however|conversely)\b",
    re.IGNORECASE,
)

CITE_PAREN_RE = re.compile(r"\(\s*\d+(?:\s*[,–\-]\s*\d+)*\s*\)|\[\s*\d+(?:\s*[,–\-]\s*\d+)*\s*\]")
NUM_TOKEN_RE = re.compile(r"(?<![A-Za-z])[-+]?\d+(?:,\d{3})*(?:\.\d+)?%?")
MATH_SYM_RE = re.compile(
    r"(?:<=|>=|!=|≈|≠|≤|≥|±|×|∈|∉|∀|∃|∞|∑|∏|∫|√|→|←|↔|[α-ωΑ-Ω]|(?<=\s)[=<>](?=\s)|[A-Za-z]\^\{?-?\d+\}?)"
)
TRICOLON_RE = re.compile(
    r"\b[A-Za-z0-9\-]{2,}(?:\s+[A-Za-z0-9\-]{2,}){0,3},\s+"
    r"[A-Za-z0-9\-]{2,}(?:\s+[A-Za-z0-9\-]{2,}){0,3},?\s+(?:and|or)\s+"
    r"[A-Za-z0-9\-]{2,}(?:\s+[A-Za-z0-9\-]{2,}){0,3}\b"
)
ANTITHESIS_RE = re.compile(
    r"\b(?:whereas|rather\s+than|instead\s+of|not\s+only\b[^.!?]{1,80}\bbut\s+also|"
    r"by\s+contrast|conversely|in\s+contrast|on\s+the\s+other\s+hand|unlike)\b|;\s*(?:however|whereas|while)\b",
    re.IGNORECASE,
)
PASSIVE_RE = re.compile(
    r"\b(?:is|are|was|were|be|been|being)\s+(?:[a-z]+ly\s+)?(?:not\s+)?[a-z]{3,}(?:ed|en|wn|lt|pt|nt|ht|de|ne|un)\b",
    re.IGNORECASE,
)
NON_PASSIVE_PARTICIPLES = frozenset({
    "red", "bed", "led", "fed", "need", "seed", "speed", "indeed", "exceed", "proceed",
    "between", "green", "screen", "seen", "seven", "eleven", "often", "open", "even",
    "present", "different", "consistent", "sufficient", "efficient", "independent",
    "evident", "dependent", "absent", "recent", "current", "adjacent", "relevant",
    "significant", "important", "dominant", "transparent", "inherent", "coherent",
    "equivalent", "patient", "latent", "gradient", "percent", "component", "segment",
    "element", "moment", "content", "extent", "intent", "event", "agent", "point",
    "joint", "mount", "count", "amount", "account", "front", "font", "hint", "print",
    "right", "light", "might", "sight", "tight", "slight", "weight", "height", "eight",
    "default", "result", "difficult", "built", "side", "wide", "mode", "node", "code",
    "inside", "outside", "beside", "line", "fine", "nine", "none", "one", "zone",
    "done", "gone", "alone", "stone", "phone", "tone", "cone", "bone", "run", "sun",
})

# WP:AISIGNS & Paraphrase-Spin Patterns
SUPERFICIAL_ING_RE = re.compile(
    r",\s+(?:highlighting|underscoring|ensuring|showcasing|reflecting|emphasizing|facilitating|"
    r"demonstrating|illustrating|enabling|fostering|bolstering|paving\s+the\s+way\s+for|"
    r"reinforcing|validating|confirming)\b",
    re.IGNORECASE,
)
NEG_PARALLELISM_RE = re.compile(
    r"\b(?:not\s+only\b[^.!?]{1,90}\bbut\s+also|not\s+(?:merely|just|simply)\b[^.!?]{1,80}(?:;|,|\bbut\b)|"
    r"rather\s+than\s+(?:merely|simply|just)\b)",
    re.IGNORECASE,
)
COPULA_AVOIDANCE_RE = re.compile(
    r"\b(?:serves\s+as|stands\s+as|functions\s+as|boasts\s+a|marks\s+a\s+pivotal|"
    r"acts\s+as\s+a\s+testament|represents\s+a\s+(?:pivotal|crucial|key|significant|transformative))\b",
    re.IGNORECASE,
)
DIDACTIC_OPENER_RE = re.compile(
    r"\b(?:it\s+is\s+(?:important|worth|crucial|essential|noteworthy)\s+to\s+note\s+that|"
    r"taken\s+together,\s+these\s+findings|in\s+summary,\s+this\s+study\s+underscores|"
    r"^(?:crucially|notably|importantly),)\b",
    re.IGNORECASE,
)
DISCOURSE_TRANSITION_RE = re.compile(
    r"\b(?:furthermore|moreover|additionally|in\s+addition|consequently|nevertheless|"
    r"nonetheless|in\s+order\s+to|as\s+a\s+result|for\s+this\s+reason)\b",
    re.IGNORECASE,
)
EMPTY_FILLER_RE = re.compile(
    r"\b(?:due\s+to\s+the\s+fact\s+that|are\s+able\s+to|in\s+terms\s+of|with\s+respect\s+to|"
    r"as\s+a\s+matter\s+of\s+fact|the\s+fact\s+that|by\s+way\s+of|through\s+use\s+of)\b",
    re.IGNORECASE,
)
QUILLBOT_CLEFT_RE = re.compile(
    r"\b(?:is\s+one\s+of\s+(?:its|the)\s+(?:key|main|primary|core)\s+(?:features|advantages|strengths|aspects)|"
    r"is\s+what\s+[a-z]+(?:ed|s)\b|is\s+made\s+possible\s+by\b|is\s+frequently\s+used\s+to\b|"
    r"are\s+employed\s+to\b|is\s+utilized\s+to\b|in\s+order\s+to\s+[a-z]+\b)",
    re.IGNORECASE,
)

# UK vs US spelling pairs (empirically observed 4.0x higher in Turnitin Purple!)
UK_SPELLING_RE = re.compile(
    r"\b(?:optimis(?:e|ed|es|ing|ation|ations)|visualis(?:e|ed|es|ing|ation)|"
    r"utilis(?:e|ed|es|ing|ation)|normalis(?:e|ed|es|ing|ation)|"
    r"regularis(?:e|ed|es|ing|ation)|general(?:ise|ised|ising|isation)|"
    r"characteris(?:e|ed|es|ing|ation)|minimis(?:e|ed|es|ing|ation)|"
    r"maximis(?:e|ed|es|ing|ation)|prioritis(?:e|ed|es|ing|ation)|"
    r"categoris(?:e|ed|es|ing|ation)|summar(?:ise|ised|ising)|"
    r"analy(?:se|sed|ses|sing)|behaviou?r(?:s|al)?|colou?r(?:s|ed|ing)?|"
    r"modelling|labelled|labelling|neighbour(?:s|ing|hood)?|centre(?:s|d)?|"
    r"favour(?:s|ed|ing|able)?|artefact(?:s)?)\b",
    re.IGNORECASE,
)
US_SPELLING_RE = re.compile(
    r"\b(?:optimiz(?:e|ed|es|ing|ation|ations)|visualiz(?:e|ed|es|ing|ation)|"
    r"utiliz(?:e|ed|es|ing|ation)|normaliz(?:e|ed|es|ing|ation)|"
    r"regulariz(?:e|ed|es|ing|ation)|generaliz(?:e|ed|es|ing|ation)|"
    r"characteriz(?:e|ed|es|ing|ation)|minimiz(?:e|ed|es|ing|ation)|"
    r"maximiz(?:e|ed|es|ing|ation)|prioritiz(?:e|ed|es|ing|ation)|"
    r"categoriz(?:e|ed|es|ing|ation)|summariz(?:e|ed|es|ing)|"
    r"analyz(?:e|ed|es|ing)|behavior(?:s|al)?|color(?:s|ed|ing)?|"
    r"modeling|labeled|labeling|neighbor(?:s|ing|hood)?|center(?:s|ed)?|"
    r"favor(?:s|ed|ing|able)?|artifact(?:s)?)\b",
    re.IGNORECASE,
)

# Academic scholarly voice & register patterns
FIRST_SECOND_PERSON_RE = re.compile(r"\b(?:we|our|ours|ourselves|us|i|my|mine|myself|you|your|yours|yourself)\b", re.IGNORECASE)
INFORMAL_SLANG_RE = re.compile(r"\b(?:a\s+lot|cleaned\s+up|configs|picking|shrinkage|pretty\s+much|basically|kind\s+of|sort\s+of|tons\s+of|huge)\b", re.IGNORECASE)
HYPE_CLAIM_RE = re.compile(
    r"\b(?:quantum\s+advantage|quantum\s+superiority|end-to-end\s+hardware\s+validation|"
    r"game[- ]changing|revolutionary|groundbreaking|unprecedented\s+breakthrough)\b",
    re.IGNORECASE,
)


def _quantile(sorted_vals: list[float], q: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    pos = q * (len(sorted_vals) - 1)
    lo = int(math.floor(pos))
    hi = min(len(sorted_vals) - 1, lo + 1)
    frac = pos - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def compute_mtld(tokens: list[str], threshold: float = 0.72) -> float:
    """Bidirectional Measure of Textual Lexical Diversity (MTLD) at `threshold = 0.72`."""
    if len(tokens) < 10:
        return float(len(set(tokens)) / max(len(tokens), 1) * 100.0)

    def _one_pass(seq: list[str]) -> float:
        factors = 0.0
        types: set[str] = set()
        count = 0
        for tok in seq:
            count += 1
            types.add(tok)
            ttr = len(types) / count
            if ttr <= threshold:
                factors += 1.0
                types.clear()
                count = 0
        if count > 0:
            ttr = len(types) / count
            denom = max(1.0 - threshold, 1e-6)
            factors += max(0.0, (1.0 - ttr) / denom)
        if factors < 0.05:
            return min(500.0, float(len(seq)))
        return min(500.0, len(seq) / factors)

    fwd = _one_pass(tokens)
    bwd = _one_pass(list(reversed(tokens)))
    return 0.5 * (fwd + bwd)


def compute_trigram_jaccard(text_a: str, text_b: str) -> float:
    """Compute word-level trigram Jaccard similarity between two passages (anti-spin metric)."""
    toks_a = re.findall(r"[a-z0-9]+", text_a.lower())
    toks_b = re.findall(r"[a-z0-9]+", text_b.lower())
    if len(toks_a) < 3 or len(toks_b) < 3:
        set_a, set_b = set(toks_a), set(toks_b)
        return len(set_a & set_b) / max(len(set_a | set_b), 1)
    tri_a = set(zip(toks_a, toks_a[1:], toks_a[2:]))
    tri_b = set(zip(toks_b, toks_b[1:], toks_b[2:]))
    return len(tri_a & tri_b) / max(len(tri_a | tri_b), 1)


def compute_bigram_jaccard(text_a: str, text_b: str) -> float:
    """Compute word-level bigram Jaccard similarity between two passages."""
    toks_a = re.findall(r"[a-z0-9]+", text_a.lower())
    toks_b = re.findall(r"[a-z0-9]+", text_b.lower())
    if len(toks_a) < 2 or len(toks_b) < 2:
        set_a, set_b = set(toks_a), set(toks_b)
        return len(set_a & set_b) / max(len(set_a | set_b), 1)
    bi_a = set(zip(toks_a, toks_a[1:]))
    bi_b = set(zip(toks_b, toks_b[1:]))
    return len(bi_a & bi_b) / max(len(bi_a | bi_b), 1)


def _compute_content_order_concordance(orig_toks: list[str], cand_toks: list[str]) -> float:
    """Kendall-style pairwise order concordance in `[0.0, 1.0]` over shared content tokens.

    Returns `1.0` when fewer than 2 shared content tokens exist.
    """
    orig_content = [w for w in orig_toks if len(w) >= 3 and w not in STOP_WORDS and not w.isdigit()]
    cand_content = [w for w in cand_toks if len(w) >= 3 and w not in STOP_WORDS and not w.isdigit()]

    cand_occ_pos: dict[tuple[str, int], int] = {}
    cand_counts: Counter[str] = Counter()
    for pos_c, w in enumerate(cand_content):
        occ = cand_counts[w]
        cand_counts[w] += 1
        cand_occ_pos[(w, occ)] = pos_c

    orig_counts: Counter[str] = Counter()
    matched_cand_positions: list[int] = []
    for w in orig_content:
        occ = orig_counts[w]
        orig_counts[w] += 1
        pos_c = cand_occ_pos.get((w, occ))
        if pos_c is not None:
            matched_cand_positions.append(pos_c)

    m = len(matched_cand_positions)
    if m < 2:
        return 1.0

    concordant = 0
    total_pairs = m * (m - 1) // 2
    for i in range(m - 1):
        pi = matched_cand_positions[i]
        for j in range(i + 1, m):
            if pi < matched_cand_positions[j]:
                concordant += 1
    return concordant / total_pairs


def compute_structural_distance(orig_plain: str, cand_plain: str) -> dict[str, Any]:
    """Compute V3.1 multi-axis structural rewrite distance between `orig_plain` and `cand_plain`.

    Returns:
      - `trigram_jaccard`: word 3-gram Jaccard overlap in `[0.0, 1.0]`
      - `bigram_jaccard`: word 2-gram Jaccard overlap in `[0.0, 1.0]`
      - `seq_ratio`: `difflib.SequenceMatcher` ratio on normalized lowercase word tokens
      - `content_order_concordance`: pairwise order concordance in `[0.0, 1.0]` on shared content tokens
      - `word_delta_pct`: signed percent change in word count `(cand - orig) / max(orig, 1) * 100`
      - `sent_count_delta`: signed integer change in sentence count `len(cand_sents) - len(orig_sents)`
      - `opener_changed_ratio`: fraction of sentence openers changed in `[0.0, 1.0]`
    """
    orig_clean = re.sub(r"\s+", " ", orig_plain or "").strip()
    cand_clean = re.sub(r"\s+", " ", cand_plain or "").strip()

    orig_toks = re.findall(r"[a-z0-9]+", orig_clean.lower())
    cand_toks = re.findall(r"[a-z0-9]+", cand_clean.lower())

    tri_j = compute_trigram_jaccard(orig_clean, cand_clean) if (orig_toks or cand_toks) else 1.0
    bi_j = compute_bigram_jaccard(orig_clean, cand_clean) if (orig_toks or cand_toks) else 1.0

    if not orig_toks and not cand_toks:
        seq_ratio = 1.0
    elif not orig_toks or not cand_toks:
        seq_ratio = 0.0
    else:
        seq_ratio = difflib.SequenceMatcher(None, orig_toks, cand_toks, autojunk=False).ratio()

    concordance = _compute_content_order_concordance(orig_toks, cand_toks)

    orig_wc = len(orig_clean.split()) if orig_clean else 0
    cand_wc = len(cand_clean.split()) if cand_clean else 0
    word_delta_pct = 100.0 * (cand_wc - orig_wc) / max(orig_wc, 1) if (orig_wc or cand_wc) else 0.0

    orig_sents = split_sentences(orig_clean, latex_aware=False) if orig_clean else []
    cand_sents = split_sentences(cand_clean, latex_aware=False) if cand_clean else []
    sent_count_delta = len(cand_sents) - len(orig_sents)

    def _first_opener_word(s: str) -> str:
        m = re.match(r"^\s*[\"'(\[]*([A-Za-z0-9_+.\-]+)", s)
        return m.group(1).lower() if m else ""

    orig_openers = [_first_opener_word(s) for s in orig_sents]
    cand_openers = [_first_opener_word(s) for s in cand_sents]
    max_s = max(len(orig_openers), len(cand_openers))
    if max_s == 0:
        opener_changed_ratio = 0.0
    else:
        same_pos = sum(1 for a, b in zip(orig_openers, cand_openers) if a and a == b)
        opener_changed_ratio = 1.0 - (same_pos / max_s)

    return {
        "trigram_jaccard": round(float(tri_j), 4),
        "bigram_jaccard": round(float(bi_j), 4),
        "seq_ratio": round(float(seq_ratio), 4),
        "content_order_concordance": round(float(concordance), 4),
        "word_delta_pct": round(float(word_delta_pct), 2),
        "sent_count_delta": int(sent_count_delta),
        "opener_changed_ratio": round(float(opener_changed_ratio), 4),
    }


def _count_symmetric_parallelisms(sents: list[str]) -> int:
    """Count V3.1 OP-4b symmetric parallelism hits across sentences."""
    hits = 0
    for s in sents:
        matched_sent = False
        if _SYMM_DESPITE_ING_RE.search(s):
            hits += 1
            matched_sent = True
        if _SYMM_WHILE_ING_RE.search(s):
            hits += 1
            matched_sent = True
        if _SYMM_WITHOUT_PAIR_RE.search(s):
            hits += 1
            matched_sent = True
        if not matched_sent and _SYMM_YET_DESPITE_RE.search(s):
            hits += 1
            matched_sent = True
        if ";" in s:
            parts = [p.strip() for p in s.split(";") if p.strip()]
            if len(parts) == 2:
                w1 = len(re.findall(r"[A-Za-z0-9]+", parts[0]))
                w2 = len(re.findall(r"[A-Za-z0-9]+", parts[1]))
                if w1 >= 8 and w2 >= 8 and abs(w1 - w2) <= 3:
                    # Require explicit contrastive/parallel cue or matching opener category across mirror clauses
                    if (
                        _SYMM_CONTRAST_SEMI_RE.search(parts[0])
                        or _SYMM_CONTRAST_SEMI_RE.search(parts[1])
                        or _classify_opener_category(parts[0]) == _classify_opener_category(parts[1])
                    ):
                        hits += 1
    return hits


def _is_domain_opener(sent: str) -> bool:
    """True when sentence begins with a domain acronym, technical identifier, equation, or numbered phase."""
    m = re.match(r"^\s*[\"'(\[]*([A-Za-z0-9_+.\-]+)", sent)
    if not m:
        return False
    tok = m.group(1)
    if tok.lower() in GENERIC_OPENERS or tok.lower() in PREPOSITION_OPENERS or tok.lower() in DISCOURSE_OPENERS:
        return False
    # ALL-CAPS acronym >= 2 letters (e.g., AUROC, QAOA, MRI, TRIPOD+AI, DICOM-SR)
    if re.match(r"^[A-Z]{2,}[0-9A-Za-z+\-_]*$", tok):
        return True
    # Mixed-case technical token (e.g., T1Gd, PyTorch, p-value, ibm_kingston, 1-RDM, QAOA)
    if "_" in tok or "+" in tok or re.search(r"[a-z][A-Z]|[A-Z]\d|\d[A-Z]", tok):
        return True
    # Hyphenated compound opener with domain cue or digit (e.g., Six-qubit, Heavy-hex, Phase-1, Multi-center)
    if "-" in tok and len(tok) >= 5:
        return True
    # Starts with digit / Greek / Phase/Stage/Table/Figure/Algorithm/Section
    if re.match(r"^(?:\d|Phase\b|Stage\b|Table\b|Figure\b|Fig\.|Algorithm\b|Eq\.|Section\b)", sent.strip()):
        return True
    return False


def _classify_opener_category(sent: str) -> str:
    s = sent.strip()
    if _is_domain_opener(s):
        return "domain_term"
    m = re.match(r"^\s*[\"'(\[]*([A-Za-z]+)", s)
    if not m:
        return "other"
    w = m.group(1).lower()
    if w in GENERIC_OPENERS:
        return "generic_det_pron"
    if w in DISCOURSE_OPENERS:
        return "discourse_adv"
    if w in PREPOSITION_OPENERS:
        return "prepositional"
    if w in SUBORDINATOR_OPENERS:
        return "subordinator"
    if w.endswith("ing") and len(w) >= 5:
        return "gerund_participle"
    return "plain_np"


def _is_passive_sentence(sent: str) -> bool:
    for m in PASSIVE_RE.finditer(sent):
        parts = m.group(0).lower().split()
        participle = parts[-1]
        if participle not in NON_PASSIVE_PARTICIPLES:
            return True
    return False


def _is_acronym_token(tok: str) -> bool:
    clean = tok.strip("()[]{}.,;:!?\"'")
    if len(clean) < 2:
        return False
    if clean in {"II", "III", "IV", "VI", "VII", "VIII", "IX", "XI", "AM", "PM", "NO", "OR", "IN", "ON", "TO", "OF", "AT", "BY", "AS", "AN", "IF", "IS", "IT", "WE", "US"}:
        return False
    if re.fullmatch(r"[A-Z]{2,}[0-9]*", clean):
        return True
    if re.fullmatch(r"[A-Z]{2,}[+-][A-Za-z0-9]+|[A-Z]\d+[A-Za-z]+|\d+-[A-Z]{2,}|[A-Z][a-z]+-[A-Z]{2,}", clean):
        return True
    return False


def extract_window_features(
    text: str,
    strip_latex: bool = False,
    normalize_to_250w: bool = True,
) -> dict[str, Any]:
    """Extract all 13 calibrated anti-Goodhart features + Walter stylometry + WP:AISIGNS/Kobak/Purple alerts.

    When `normalize_to_250w=True` and `n_words < 200`, `uniq_cont` and `word_ent` are smoothly
    projected to their 250-word window equivalents via Heaps' law (`beta=0.78`) so single-paragraph
    scoring stays calibrated to the 250-word Turnitin window distribution.
    """
    plain = strip_latex_to_plain(text) if (strip_latex or ("\\cite" in text or "\\section" in text)) else text
    plain = re.sub(r"\s+", " ", plain).strip()
    if not plain:
        return {
            "n_words": 0,
            "n_sents": 0,
            "articles_per_1k": 0.0,
            "of_per_1k": 0.0,
            "preps_per_1k": 0.0,
            "aux_be_per_1k": 0.0,
            "subord_per_1k": 0.0,
            "prep_to_article_ratio": 0.0,
            "nominal_per_100w": 0.0,
            "symmetric_parallelism_100w": 0.0,
            "hyphen_stack_rate": 0.0,
            "adj_delta_sl": 0.0,
            "mean_word_len": 0.0,
            "tier1_13f": {k: 0.0 for k in load_calibrated_data()["models"]["tier1_zeroml_antigoodhart_13f"]["features"]},
            "stylometry": {},
            "aisigns_and_kobak": {},
            "paraphrase_spin": {"alert": False, "spin_score_0_100": 0.0, "signals": []},
            "voice_checks": {},
        }

    raw_words = plain.split()
    n_words = max(len(raw_words), 1)
    alpha_tokens = re.findall(r"[A-Za-z][A-Za-z'\-]*", plain)
    n_alpha = max(len(alpha_tokens), 1)
    lower_alpha = [w.lower() for w in alpha_tokens]

    # Content words (len >= 3 and not STOP_WORDS)
    content = [w for w in lower_alpha if len(w) >= 3 and w not in STOP_WORDS]
    n_content = len(content)
    uniq_cont_raw = len(set(content))

    # Smooth 250w Heaps' law projection for short passages (exact identity when n_words == 250)
    if normalize_to_250w and n_words < 220:
        scale_ratio = 250.0 / max(n_words, 20)
        uniq_cont = float(uniq_cont_raw) * (scale_ratio ** 0.78)
        uniq_cont = min(210.0, max(60.0, uniq_cont))
    elif normalize_to_250w and n_words > 280:
        scale_ratio = 250.0 / n_words
        uniq_cont = float(uniq_cont_raw) * (scale_ratio ** 0.78)
    else:
        uniq_cont = float(uniq_cont_raw)

    # Shannon word entropy (base 2) over lowercase alpha tokens
    tok_counts = Counter(lower_alpha)
    word_ent_raw = -sum((c / n_alpha) * math.log2(c / n_alpha) for c in tok_counts.values())
    if normalize_to_250w and n_words < 220:
        word_ent = min(7.85, word_ent_raw + 0.72 * math.log2(250.0 / max(n_words, 20)))
    elif normalize_to_250w and n_words > 280:
        word_ent = max(5.5, word_ent_raw - 0.55 * math.log2(n_words / 250.0))
    else:
        word_ent = word_ent_raw

    # MATTR-40 on content words (exact parity with neural_turnitin_oracle.py)
    if n_content >= 40:
        vals = [len(set(content[i : i + 40])) / 40.0 for i in range(0, n_content - 39, 5)]
        mattr40 = sum(vals) / len(vals)
    else:
        mattr40 = len(set(content)) / max(n_content, 1)

    # MATTR-50 on all lowercase alpha words (matches Walter metrics)
    if len(lower_alpha) >= 50:
        m50 = [len(set(lower_alpha[i : i + 50])) / 50.0 for i in range(0, len(lower_alpha) - 49, 5)]
        mattr50 = sum(m50) / len(m50)
    else:
        mattr50 = len(set(lower_alpha)) / max(len(lower_alpha), 1)

    # Canonical content term repetition rate (%)
    rep_pct = 100.0 * (n_content - uniq_cont_raw) / max(n_content, 1)

    # Function-word share (%) + V3.1 decomposed function-word & anti-compression features
    func_cnt = sum(1 for w in lower_alpha if w in FUNCTION_WORDS)
    func_word_pct = 100.0 * func_cnt / n_alpha

    articles_cnt = sum(1 for w in lower_alpha if w in ARTICLES)
    of_cnt = sum(1 for w in lower_alpha if w == "of")
    preps_cnt = sum(1 for w in lower_alpha if w in PREPOSITIONS)
    aux_be_cnt = sum(1 for w in lower_alpha if w in AUX_BE_WORDS)
    subord_cnt = sum(1 for w in lower_alpha if w in SUBORDINATORS)
    nominal_cnt = sum(
        1 for w in lower_alpha
        if w not in NON_NOMINAL_WORDS and bool(NOMINAL_SUFFIX_RE.match(w))
    )

    articles_per_1k = 1000.0 * articles_cnt / n_words
    of_per_1k = 1000.0 * of_cnt / n_words
    preps_per_1k = 1000.0 * preps_cnt / n_words
    aux_be_per_1k = 1000.0 * aux_be_cnt / n_words
    subord_per_1k = 1000.0 * subord_cnt / n_words
    prep_to_article_ratio = preps_per_1k / max(articles_per_1k, 8.0)
    nominal_per_100w = 100.0 * nominal_cnt / n_words

    # Sentence segmentation and burstiness metrics
    sents = split_sentences(plain, latex_aware=False)
    if not sents:
        sents = [plain]
    slens = [len(re.findall(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*", s)) for s in sents]
    slens = [max(1, x) for x in slens]
    n_sents = len(slens)
    mean_sl = sum(slens) / n_sents
    if n_sents > 1:
        var_sl = sum((x - mean_sl) ** 2 for x in slens) / (n_sents - 1)
        sd_sl = math.sqrt(var_sl)
        adj_delta_sl = sum(abs(slens[i] - slens[i - 1]) for i in range(1, n_sents)) / (n_sents - 1)
    else:
        sd_sl = 0.0
        adj_delta_sl = 0.0
    cv_sl = sd_sl / mean_sl if mean_sl > 0 else 0.0
    sorted_sl = sorted(float(x) for x in slens)
    median_sl = _quantile(sorted_sl, 0.50)
    iqr_sl = _quantile(sorted_sl, 0.75) - _quantile(sorted_sl, 0.25)
    max_sl = max(slens)

    # Sentence opener distribution
    opener_cats = [_classify_opener_category(s) for s in sents]
    cat_counts = Counter(opener_cats)
    gen_op_pct = 100.0 * cat_counts.get("generic_det_pron", 0) / n_sents
    op_dom_pct = 100.0 * cat_counts.get("domain_term", 0) / n_sents
    op_ent = -sum((c / n_sents) * math.log2(c / n_sents) for c in cat_counts.values())

    # Tricolons, antithesis, symmetric parallelisms, parentheticals, numbers, math, acronyms
    tri_100w = 100.0 * len(TRICOLON_RE.findall(plain)) / n_words
    anti_100w = 100.0 * len(ANTITHESIS_RE.findall(plain)) / n_words
    symm_par_cnt = _count_symmetric_parallelisms(sents)
    symmetric_parallelism_100w = 100.0 * symm_par_cnt / n_words

    # Non-citation parentheticals
    plain_no_cite = CITE_PAREN_RE.sub(" ", plain)
    parens_matches = re.findall(r"\([^()]{2,120}\)", plain_no_cite)
    parens_100w = 100.0 * len(parens_matches) / n_words

    nums_100w = 100.0 * len(NUM_TOKEN_RE.findall(plain_no_cite)) / n_words
    math_100w = 100.0 * len(MATH_SYM_RE.findall(plain)) / n_words

    acronyms_cnt = sum(1 for tok in raw_words if _is_acronym_token(tok))
    acronyms_pct = 100.0 * acronyms_cnt / n_words

    # Walter stylometry metrics
    mtld = compute_mtld(lower_alpha, threshold=0.72)
    passive_cnt = sum(1 for s in sents if _is_passive_sentence(s))
    passive_pct = 100.0 * passive_cnt / n_sents
    hyphen_compounds = re.findall(r"\b[A-Za-z0-9]+(?:-[A-Za-z0-9]+)+\b", plain)
    hyphen_stack_rate = 1000.0 * len(hyphen_compounds) / n_words
    # Telegraphic >=3-token pre-modifier compound stacks (e.g., `zero-budget conformal-set escalation`)
    telegraphic_stacks = re.findall(r"\b[A-Za-z0-9]+-[A-Za-z0-9]+(?:\s+[A-Za-z0-9]+-[A-Za-z0-9]+)+\b", plain)
    mean_word_len = sum(len(w) for w in alpha_tokens) / n_alpha

    commas_per_1k = 1000.0 * plain.count(",") / n_words
    semicolons_per_1k = 1000.0 * plain.count(";") / n_words
    colons_per_1k = 1000.0 * plain.count(":") / n_words

    # Kobak 2025 excess vocabulary & Wikipedia WP:AISIGNS linter
    calib = load_calibrated_data()
    kobak_set = set(calib.get("kobak_2025_excess_vocab", []))
    kobak_hits = [w for w in lower_alpha if w in kobak_set]
    kobak_100w = 100.0 * len(kobak_hits) / n_words

    sup_ing_hits = SUPERFICIAL_ING_RE.findall(plain)
    neg_par_hits = NEG_PARALLELISM_RE.findall(plain)
    copula_hits = COPULA_AVOIDANCE_RE.findall(plain)
    didactic_hits = DIDACTIC_OPENER_RE.findall(plain)
    trans_hits = DISCOURSE_TRANSITION_RE.findall(plain)
    filler_hits = EMPTY_FILLER_RE.findall(plain)
    trans_100w = 100.0 * len(trans_hits) / n_words

    # Paraphrase-Spin / Turnitin-Purple Alert Detector
    uk_hits = UK_SPELLING_RE.findall(plain)
    us_hits = US_SPELLING_RE.findall(plain)
    mixed_uk_us = bool(uk_hits and us_hits)
    cleft_hits = QUILLBOT_CLEFT_RE.findall(plain)
    cite_hits = CITE_PAREN_RE.findall(plain)

    spin_signals: list[str] = []
    if mixed_uk_us:
        spin_signals.append(f"MIXED_UK_US_SPELLING(uk={uk_hits[:4]}, us={us_hits[:4]})")
    elif len(uk_hits) >= 2:
        spin_signals.append(f"UK_SPELLING_CLUSTER({uk_hits[:4]})")
    if cleft_hits:
        spin_signals.append(f"QUILLBOT_CLEFT_OR_PURPOSIVE({[c.strip() for c in cleft_hits[:4]]})")
    if trans_100w >= 0.55:
        spin_signals.append(f"FRONTED_TRANSITION_STACK(trans_100w={trans_100w:.2f})")
    if kobak_100w >= 0.40:
        spin_signals.append(f"KOBAK_EXCESS_VOCAB_SPIKE(kobak_100w={kobak_100w:.2f}, hits={sorted(set(kobak_hits))[:5]})")
    if passive_pct >= 28.0 and nums_100w < 2.0 and not cite_hits:
        spin_signals.append(f"CLUNKY_PASSIVE_NO_ANCHORS(passive={passive_pct:.1f}%, nums_100w={nums_100w:.2f})")

    spin_alert = (len(spin_signals) >= 2) or (mixed_uk_us and bool(cleft_hits))
    spin_score = min(
        100.0,
        round(
            (32.0 if mixed_uk_us else (12.0 if uk_hits else 0.0))
            + min(36.0, 22.0 * len(cleft_hits))
            + min(20.0, 18.0 * max(0.0, trans_100w - 0.25))
            + min(20.0, 25.0 * kobak_100w)
            + (14.0 if (passive_pct >= 28.0 and nums_100w < 2.0) else 0.0),
            1,
        ),
    )

    # Academic author voice & Tier-0 register checks
    pronoun_hits = FIRST_SECOND_PERSON_RE.findall(plain)
    slang_hits = INFORMAL_SLANG_RE.findall(plain)
    hype_hits = HYPE_CLAIM_RE.findall(plain)
    emdash_hits = plain.count("—") + len(re.findall(r"(?<!-)---(?!-)", plain))
    spaced_hyphen_hits = len(re.findall(r" - ", plain))

    tier1_13f = {
        "uniq_cont": round(uniq_cont, 4),
        "word_ent": round(word_ent, 4),
        "mattr40": round(mattr40, 4),
        "rep_pct": round(rep_pct, 4),
        "func_word_pct": round(func_word_pct, 4),
        "gen_op_pct": round(gen_op_pct, 4),
        "op_dom_pct": round(op_dom_pct, 4),
        "tri_100w": round(tri_100w, 4),
        "anti_100w": round(anti_100w, 4),
        "parens_100w": round(parens_100w, 4),
        "nums_100w": round(nums_100w, 4),
        "math_100w": round(math_100w, 4),
        "acronyms_pct": round(acronyms_pct, 4),
    }

    return {
        "n_words": n_words,
        "n_sents": n_sents,
        # Top-level V3.1 numeric feature keys (also mirrored inside `stylometry` for universal access)
        "articles_per_1k": round(articles_per_1k, 2),
        "of_per_1k": round(of_per_1k, 2),
        "preps_per_1k": round(preps_per_1k, 2),
        "aux_be_per_1k": round(aux_be_per_1k, 2),
        "subord_per_1k": round(subord_per_1k, 2),
        "prep_to_article_ratio": round(prep_to_article_ratio, 3),
        "nominal_per_100w": round(nominal_per_100w, 2),
        "symmetric_parallelism_100w": round(symmetric_parallelism_100w, 3),
        "hyphen_stack_rate": round(hyphen_stack_rate, 2),
        "adj_delta_sl": round(adj_delta_sl, 2),
        "mean_word_len": round(mean_word_len, 3),
        "tier1_13f": tier1_13f,
        "stylometry": {
            "mtld": round(mtld, 2),
            "mattr40": round(mattr40, 4),
            "mattr50": round(mattr50, 4),
            "ttr": round(len(set(lower_alpha)) / n_alpha, 4),
            "uniq_cont_raw": uniq_cont_raw,
            "func_word_pct": round(func_word_pct, 2),
            "articles_per_1k": round(articles_per_1k, 2),
            "of_per_1k": round(of_per_1k, 2),
            "preps_per_1k": round(preps_per_1k, 2),
            "aux_be_per_1k": round(aux_be_per_1k, 2),
            "subord_per_1k": round(subord_per_1k, 2),
            "prep_to_article_ratio": round(prep_to_article_ratio, 3),
            "nominal_per_100w": round(nominal_per_100w, 2),
            "symmetric_parallelism_count": symm_par_cnt,
            "symmetric_parallelism_100w": round(symmetric_parallelism_100w, 3),
            "mean_sl": round(mean_sl, 2),
            "sd_sl": round(sd_sl, 2),
            "cv_sl": round(cv_sl, 4),
            "median_sl": round(median_sl, 2),
            "iqr_sl": round(iqr_sl, 2),
            "max_sl": max_sl,
            "adj_delta_sl": round(adj_delta_sl, 2),
            "passive_count": passive_cnt,
            "passive_pct": round(passive_pct, 2),
            "hyphen_compound_count": len(hyphen_compounds),
            "hyphen_stack_rate": round(hyphen_stack_rate, 2),
            "telegraphic_stack_count": len(telegraphic_stacks),
            "mean_word_len": round(mean_word_len, 3),
            "opener_entropy_bits": 0.0 if abs(op_ent) < 1e-9 else round(op_ent, 3),
            "opener_distribution": dict(cat_counts),
            "commas_per_1k": round(commas_per_1k, 2),
            "semicolons_per_1k": round(semicolons_per_1k, 2),
            "colons_per_1k": round(colons_per_1k, 2),
        },
        "aisigns_and_kobak": {
            "kobak_100w": round(kobak_100w, 3),
            "kobak_hits": sorted(set(kobak_hits)),
            "trans_100w": round(trans_100w, 3),
            "superficial_ing_count": len(sup_ing_hits),
            "negative_parallelism_count": len(neg_par_hits),
            "copula_avoidance_count": len(copula_hits),
            "didactic_opener_count": len(didactic_hits),
            "empty_filler_count": len(filler_hits),
            "empty_fillers": sorted({h.lower() for h in filler_hits}),
        },
        "paraphrase_spin": {
            "alert": spin_alert,
            "spin_score_0_100": spin_score,
            "mixed_uk_us": mixed_uk_us,
            "uk_hits": sorted({h.lower() for h in uk_hits}),
            "us_hits": sorted({h.lower() for h in us_hits}),
            "quillbot_cleft_hits": [c.strip() for c in cleft_hits],
            "signals": spin_signals,
        },
        "voice_checks": {
            "first_second_person_count": len(pronoun_hits),
            "first_second_person_hits": sorted({h.lower() for h in pronoun_hits}),
            "informal_slang_hits": sorted({h.lower() for h in slang_hits}),
            "hype_claim_hits": sorted({h.lower() for h in hype_hits}),
            "prose_emdash_count": emdash_hits,
            "spaced_hyphen_count": spaced_hyphen_hits,
        },
    }
