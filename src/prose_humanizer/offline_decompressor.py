"""6-Operator Academic Offline Structural Decompressor (`offline_decompressor.py`).

100% pure Python stdlib, zero-API, strictly sentinel-safe structural prose humanizer
operating outside `⟦...⟧` protected tokens.

Implements 6 empirically calibrated, grammar-safe structural operators:
- OP-1: Analytic noun-stack, possessive, and participial-compound unpacking
        (raises `func_word_pct`, lowers `uniq_cont` & `MTLD`, cuts `3g-Jaccard`).
- OP-2/OP-5: Safe clause fronting/de-fronting, antithesis decomposition
        (`whereas` / `rather than` / `instead of` / `; however`), tricolon
        restructuring, and domain-anchor opener diversification.
- OP-3: Controlled academic active <-> passive voice rebalancing with exact
        regular & irregular verb morphology and subject-verb agreement.
- OP-4: Sentence-length burstiness shaping (safe finite-clause splitting for
        long uniform sentences + selective short-sentence merging for CV/IQR lift).
- OP-6: Anti-spin, Kobak-2025 excess vocabulary cleanup, QuillBot cleft stripping,
        UK->US spelling normalization, contraction expansion, casing repair, and
        dot-identifier-safe whitespace hygiene (`EA.hy926` never corrupted!).

Supports full `Readability x Purpose x Strength x VoicePolicy` matrix and produces
up to 3 genuinely distinct multi-draft structural strategies for closed-loop ranking.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import re
from typing import Any

from prose_humanizer.locks_and_freeze import SENTINEL_RE, split_sentences

# ---------------------------------------------------------------------------
# Protected Compounds & Curated Academic Lexicons
# ---------------------------------------------------------------------------

# Registered technical hyphenated compounds that MUST NEVER be unpacked or de-hyphenated
_PROTECTED_TECH_COMPOUNDS = frozenset({
    "heavy-hex", "six-qubit", "nine-qubit", "ten-qubit", "two-qubit", "single-qubit",
    "full-feature", "small-sample", "zero-phi", "idh-wildtype", "label-free",
    "multi-center", "multi-site", "multi-cohort", "out-of-fold", "zero-budget",
    "conformal-set", "readout-mitigated", "machine-precision", "bit-identical",
    "entanglement-free", "real-time", "cross-validation", "state-of-the-art",
    "end-to-end", "open-source", "fine-grained", "multi-part", "five-fold",
    "ten-fold", "four-fold", "three-fold", "two-fold", "co-occurrence", "non-linear",
    "pre-trained", "post-hoc", "ground-state", "single-core", "three-regular",
    "mixed-case", "leave-one-out", "patient-disjoint", "duplicate-aware",
    "nearest-neighbor", "wall-clock", "one-sided", "mask-gated", "single-column",
    "single-feature", "pre-split", "cross-dataset", "random-effects", "elastic-net",
    "pro-inflammatory", "co-expression", "in-vitro", "nine-gene", "four-model",
    "equal-weighted", "near-duplicates", "training-test", "official-test",
    "claim-all", "safe-state", "operating-system", "worst-subgroup", "false-negative",
    "false-positive", "human-in-the-loop", "tumor-board", "rule-out", "high-risk",
    "low-risk", "long-term", "short-term", "multi-class", "multi-modal",
    "re-uploading", "re-optimization", "heart-failure", "hyperbolic-tangent",
    "classical-surrogate", "brain-tumor", "three-phase", "inter-hospital",
    "immune-targeted", "patient-independence", "selection-independence",
    "clinically-generalizable", "retrospectively-classifying",
    # V3.1 protected technical, quantum, systems & ML compounds
    "mid-circuit", "zero-import", "all-offered", "feed-forward", "constant-depth",
    "multi-qubit", "all-to-all", "long-range", "short-range", "worst-case",
    "best-case", "held-out", "hold-out", "closed-loop", "open-loop", "fine-tuned",
    "zero-shot", "few-shot", "in-place", "in-distribution", "out-of-distribution",
    "self-supervised", "semi-supervised", "ground-truth", "step-by-step",
    "side-by-side", "byte-for-byte", "one-to-one", "left-to-right", "right-to-left",
    "high-level", "low-level", "non-zero", "non-negative", "non-trivial",
    "non-local", "non-uniform", "sub-linear", "sub-optimal", "well-defined",
    "well-calibrated", "well-known", "first-order", "second-order", "higher-order",
    "double-blind", "single-blind", "case-control", "cross-sectional", "follow-up",
    "drop-out", "warm-up", "built-in", "trade-off", "trade-offs", "cut-off",
    "cut-offs", "run-time", "compile-time", "per-sample", "per-patient",
    "per-circuit", "per-shot", "per-qubit", "chip-to-chip", "site-to-site",
    "batch-to-batch", "run-to-run", "all-dynamic-naive", "unitary-steiner",
    "calleap-nodd", "bit-flip", "phase-flip", "swap-test", "swap-tests",
})

# Hyphenated morphological prefixes that MUST NEVER be unwound as modifier compounds
_PROTECTED_HYPHEN_PREFIXES = frozenset({
    "non", "pre", "post", "sub", "co", "re", "de", "un", "bi", "tri", "inter",
    "intra", "multi", "semi", "anti", "self", "meta", "pseudo", "micro", "macro",
    "hyper", "super", "over", "under", "out", "in", "up", "down", "cross", "mid",
    "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "zero", "single", "double", "triple", "half", "full", "all", "high", "low",
    "per", "well", "ill", "self", "left", "right", "first", "second", "third",
})

# Strictly countable singular academic head nouns safe for OP-1b definite-article restoration (FLU-6)
_COUNTABLE_SINGULAR_NOUNS = frozenset({
    "algorithm", "allocator", "arbitration", "architecture", "audit", "backend",
    "baseline", "batch", "benchmark", "block", "bound", "bridge", "budget",
    "buffer", "cache", "cap", "ceiling", "channel", "check", "chip", "circuit",
    "classifier", "clinic", "cluster", "cohort", "compiler", "component",
    "condition", "configuration", "constraint", "construction", "controller",
    "corridor", "coupler", "criterion", "cycle", "dataset", "decoder",
    "deployment", "detector", "device", "domain", "edge", "element", "encoder",
    "environment", "epoch", "estimator", "experiment", "feature", "fleet",
    "fold", "framework", "gap", "gate", "gateway", "graph", "grid", "hospital",
    "implementation", "index", "instance", "interval", "kernel", "lattice",
    "layer", "layout", "limit", "link", "margin", "matrix", "mechanism",
    "method", "metric", "model", "module", "monitor", "node", "objective",
    "optimizer", "parameter", "partition", "pass", "path", "patient", "pattern",
    "penalty", "phase", "pipeline", "plan", "policy", "predictor", "procedure",
    "processor", "profile", "protocol", "pulse", "qubit", "queue", "rate",
    "ratio", "regime", "region", "register", "residual", "round", "route",
    "router", "run", "sample", "sampler", "scanner", "scenario", "schedule",
    "scheduler", "score", "segment", "selector", "sequence", "setting", "signal",
    "slot", "solver", "span", "split", "stage", "step", "strategy", "stream",
    "structure", "study", "subgroup", "surrogate", "sweep", "system", "table",
    "target", "threshold", "topology", "tracker", "tree", "trial", "unit",
    "variable", "verifier", "window", "workflow", "zone",
})

# Safe prenominal adjectives/modifiers that can sit between `the` and a countable singular noun
_SAFE_PRENOMINAL_MODS = frozenset({
    "active", "adaptive", "additional", "adjacent", "aggregate", "analytic",
    "analytical", "asymmetric", "automated", "available", "average", "balanced",
    "base", "baseline", "calibrated", "canonical", "central", "classical",
    "clean", "clinical", "combined", "common", "compact", "complete", "concrete",
    "conditional", "conformal", "consistent", "constant", "contiguous",
    "continuous", "core", "coupled", "current", "custom", "default", "dense",
    "derived", "deterministic", "diagnostic", "direct", "discrete", "disjoint",
    "distributed", "dominant", "downstream", "dual", "dynamic", "effective",
    "empirical", "enclosing", "entire", "exact", "existing", "experimental",
    "external", "fast", "final", "finite", "fixed", "flat", "forward", "free",
    "full", "functional", "general", "global", "hardware", "held", "high",
    "hybrid", "ideal", "independent", "initial", "inline", "inner", "input",
    "integrated", "internal", "iterative", "joint", "large", "latent", "leading",
    "linear", "live", "local", "long", "low", "lower", "main", "matched",
    "maximum", "mean", "measured", "median", "minimum", "mixed", "modular",
    "monotonic", "native", "natural", "nearest", "neighboring", "neutral",
    "nominal", "normalized", "observed", "offline", "online", "operational",
    "optimal", "original", "outer", "output", "overall", "overlapping",
    "parallel", "partial", "passive", "patched", "peak", "periodic", "physical",
    "pooled", "posterior", "practical", "predicted", "preliminary", "primary",
    "prior", "probabilistic", "proposed", "prospective", "quantum", "quiet",
    "random", "raw", "readout", "real", "recent", "reduced", "reference",
    "relative", "remaining", "reported", "residual", "resulting", "reverse",
    "revised", "robust", "rolling", "running", "safe", "sampled", "scaled",
    "secondary", "selected", "selective", "separate", "sequential", "shallow",
    "shared", "short", "silent", "simple", "simulated", "single", "small",
    "smooth", "source", "sparse", "specific", "staged", "standard",
    "standardized", "static", "statistical", "steady", "strict", "strong",
    "structural", "subsequent", "surrogate", "symmetric", "synthetic", "system",
    "target", "technical", "temporal", "terminal", "test", "tight", "total",
    "trained", "training", "underlying", "unified", "uniform", "unseen",
    "updated", "upper", "upstream", "validated", "validation", "verified",
    "weighted", "whole", "wide", "worst",
    # Technical noun pre-modifiers that pair cleanly with countable heads (e.g. `control flow` excluded since flow is uncountable, `calibration budget` included)
    "admission", "allocation", "arbitration", "batch", "calibration", "circuit",
    "coherence", "compilation", "conformal", "control", "crosstalk", "deferral",
    "depth", "device", "error", "evaluation", "execution", "feedback", "fleet",
    "gate", "hospital", "latency", "layout", "leakage", "measurement", "memory",
    "mitigation", "noise", "parameter", "prediction", "queue", "qubit",
    "readout", "resource", "routing", "runtime", "safety", "scanner",
    "scheduling", "search", "selection", "simulation", "solver", "stall",
    "state", "swap", "telemetry", "throughput", "timing", "triage",
    "truncation", "verification", "window", "workload",
})

_DETERMINER_OR_QUANTIFIER_WORDS = frozenset({
    "the", "a", "an", "this", "that", "these", "those", "each", "every", "any",
    "some", "no", "all", "both", "several", "many", "few", "most", "more",
    "less", "other", "another", "such", "its", "their", "our", "his", "her",
    "my", "your", "whose", "which", "what", "one", "two", "three", "four",
    "five", "six", "seven", "eight", "nine", "ten", "zero", "per",
})

# Fixed idiomatic preposition + noun collocations where inserting `the` is ungrammatical
_FIXED_PREP_NOUN_IDIOMS = frozenset({
    ("in", "place"), ("in", "part"), ("in", "turn"), ("in", "line"),
    ("in", "order"), ("in", "fact"), ("in", "practice"), ("in", "general"),
    ("in", "contrast"), ("in", "particular"), ("in", "addition"),
    ("in", "summary"), ("in", "brief"), ("in", "effect"), ("in", "theory"),
    ("in", "detail"), ("in", "full"), ("in", "shadow"), ("in", "time"),
    ("in", "mode"), ("in", "flow"), ("in", "batch"), ("in", "lockstep"),
    ("by", "hand"), ("by", "design"), ("by", "default"), ("by", "contrast"),
    ("on", "average"), ("on", "hardware"), ("on", "disk"), ("on", "chip"),
    ("at", "scale"), ("at", "runtime"), ("at", "rest"), ("at", "once"),
    ("for", "example"), ("for", "instance"), ("under", "review"),
    ("under", "load"), ("without", "delay"), ("without", "loss"),
    ("with", "respect"), ("from", "scratch"), ("to", "date"), ("to", "scale"),
})

# Kobak (2025) & WP:AISIGNS inflated LLM vocabulary -> crisp neutral academic equivalents
_KOBAK_REPLACEMENTS: dict[str, str] = {
    "delve": "examine",
    "delves": "examines",
    "delving": "examining",
    "delved": "examined",
    "tapestry": "structure",
    "multifaceted": "multi-part",
    "leverage": "use",
    "leverages": "uses",
    "leveraging": "using",
    "leveraged": "used",
    "utilize": "use",
    "utilizes": "uses",
    "utilizing": "using",
    "utilized": "used",
    "utilization": "use",
    "utilise": "use",
    "utilises": "uses",
    "utilising": "using",
    "utilised": "used",
    "utilisation": "use",
    "underscore": "show",
    "underscores": "shows",
    "underscoring": "showing",
    "underscored": "showed",
    "foster": "support",
    "fosters": "supports",
    "fostering": "supporting",
    "fostered": "supported",
    "pivotal": "central",
    "realm": "domain",
    "realms": "domains",
    "showcase": "present",
    "showcases": "presents",
    "showcasing": "presenting",
    "showcased": "presented",
    "bolster": "strengthen",
    "bolsters": "strengthens",
    "bolstering": "strengthening",
    "bolstered": "strengthened",
    "harness": "apply",
    "harnesses": "applies",
    "harnessing": "applying",
    "harnessed": "applied",
    "intricate": "detailed",
    "intricacies": "details",
    "meticulous": "careful",
    "meticulously": "carefully",
    "testament": "evidence",
    "navigate": "handle",
    "navigating": "handling",
    "navigates": "handles",
    "nuanced": "fine-grained",
    "paramount": "primary",
    "comprehensive": "full",
    "cutting-edge": "recent",
    "groundbreaking": "new",
    "landscape": "setting",
    "interplay": "interaction",
    "synergy": "coordination",
    "synergistic": "joint",
    "holistic": "integrated",
    "transformative": "substantial",
    "elucidate": "clarify",
    "elucidates": "clarifies",
    "elucidating": "clarifying",
    "salient": "main",
    "lucid": "clear",
    "commendable": "solid",
    "noteworthy": "notable",
    "burgeoning": "growing",
    "seamless": "direct",
    "seamlessly": "directly",
    "unprecedented": "unusual",
    "ever-evolving": "changing",
    "revolutionize": "reshape",
    "revolutionizes": "reshapes",
    "revolutionary": "new",
    "game-changing": "notable",
}

# UK -> US canonical academic spelling normalization
_UK_TO_US_MAP: dict[str, str] = {
    "optimise": "optimize",
    "optimised": "optimized",
    "optimises": "optimizes",
    "optimising": "optimizing",
    "optimisation": "optimization",
    "optimisations": "optimizations",
    "visualise": "visualize",
    "visualised": "visualized",
    "visualises": "visualizes",
    "visualising": "visualizing",
    "visualisation": "visualization",
    "normalise": "normalize",
    "normalised": "normalized",
    "normalises": "normalizes",
    "normalising": "normalizing",
    "normalisation": "normalization",
    "regularise": "regularize",
    "regularised": "regularized",
    "regularises": "regularizes",
    "regularising": "regularizing",
    "regularisation": "regularization",
    "generalise": "generalize",
    "generalised": "generalized",
    "generalises": "generalizes",
    "generalising": "generalizing",
    "generalisation": "generalization",
    "characterise": "characterize",
    "characterised": "characterized",
    "characterises": "characterizes",
    "characterising": "characterizing",
    "characterisation": "characterization",
    "minimise": "minimize",
    "minimised": "minimized",
    "minimises": "minimizes",
    "minimising": "minimizing",
    "minimisation": "minimization",
    "maximise": "maximize",
    "maximised": "maximized",
    "maximises": "maximizes",
    "maximising": "maximizing",
    "maximisation": "maximization",
    "prioritise": "prioritize",
    "prioritised": "prioritized",
    "prioritises": "prioritizes",
    "prioritising": "prioritizing",
    "prioritisation": "prioritization",
    "categorise": "categorize",
    "categorised": "categorized",
    "categorises": "categorizes",
    "categorising": "categorizing",
    "categorisation": "categorization",
    "summarise": "summarize",
    "summarised": "summarized",
    "summarises": "summarizes",
    "summarising": "summarizing",
    "analyse": "analyze",
    "analysed": "analyzed",
    "analyses": "analyzes",
    "analysing": "analyzing",
    "behaviour": "behavior",
    "behaviours": "behaviors",
    "behavioural": "behavioral",
    "colour": "color",
    "colours": "colors",
    "coloured": "colored",
    "colouring": "coloring",
    "modelling": "modeling",
    "labelled": "labeled",
    "labelling": "labeling",
    "neighbour": "neighbor",
    "neighbours": "neighbors",
    "neighbouring": "neighboring",
    "neighbourhood": "neighborhood",
    "centre": "center",
    "centres": "centers",
    "centred": "centered",
    "favour": "favor",
    "favours": "favors",
    "favoured": "favored",
    "favouring": "favoring",
    "favourable": "favorable",
    "artefact": "artifact",
    "artefacts": "artifacts",
    "tumour": "tumor",
    "tumours": "tumors",
    "programme": "program",
    "programmes": "programs",
}

_CONTRACTION_EXPANSIONS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bdidn['’]t\b", re.IGNORECASE), "did not"),
    (re.compile(r"\bwasn['’]t\b", re.IGNORECASE), "was not"),
    (re.compile(r"\bweren['’]t\b", re.IGNORECASE), "were not"),
    (re.compile(r"\bdon['’]t\b", re.IGNORECASE), "do not"),
    (re.compile(r"\bdoesn['’]t\b", re.IGNORECASE), "does not"),
    (re.compile(r"\bcan['’]t\b", re.IGNORECASE), "cannot"),
    (re.compile(r"\bwon['’]t\b", re.IGNORECASE), "will not"),
    (re.compile(r"\bisn['’]t\b", re.IGNORECASE), "is not"),
    (re.compile(r"\baren['’]t\b", re.IGNORECASE), "are not"),
    (re.compile(r"\bhasn['’]t\b", re.IGNORECASE), "has not"),
    (re.compile(r"\bhaven['’]t\b", re.IGNORECASE), "have not"),
    (re.compile(r"\bhadn['’]t\b", re.IGNORECASE), "had not"),
    (re.compile(r"\bwouldn['’]t\b", re.IGNORECASE), "would not"),
    (re.compile(r"\bcouldn['’]t\b", re.IGNORECASE), "could not"),
    (re.compile(r"\bshouldn['’]t\b", re.IGNORECASE), "should not"),
    (re.compile(r"\bit['’]s\b", re.IGNORECASE), "it is"),
    (re.compile(r"\bthat['’]s\b", re.IGNORECASE), "that is"),
    (re.compile(r"\bthere['’]s\b", re.IGNORECASE), "there is"),
]

_TITLECASE_COMMON_WORDS = frozenset({
    "The", "Of", "To", "For", "In", "On", "At", "By", "With", "From", "Into", "As",
    "And", "Or", "But", "Than", "Rather", "Should", "Must", "Will", "Can", "May",
    "Using", "Based", "Across", "Within", "Without", "Under", "Over", "Between",
    "Already", "Exists", "Support", "Late", "Possible", "Roll", "Out", "Their",
    "These", "Those", "This", "That", "Which", "Where", "When", "While", "Both",
    "Through", "During", "After", "Before", "About", "Against", "Among",
})

_SENTENCE_ABBREV_END_RE = re.compile(
    r"(?:et\s+al\.|e\.g\.|i\.e\.|vs\.|cf\.|etc\.|Fig\.|Figs\.|Tab\.|Sec\.|Eq\.|No\.|Vol\.|approx\.|Dr\.)$"
)

# Section / IEEE label prefixes that MUST be kept intact at line start
_LINE_PREFIX_RE = re.compile(
    r"^((?:Abstract|Index\s+Terms|Keywords|Results|Conclusions?|Methods?|Materials\s+and\s+Methods|Background|Discussion|Limitations|Objective|Summary)\s*(?:—|:)\s*)",
    re.IGNORECASE,
)

# Standalone heading / footer lines that must NOT be rewritten
_STANDALONE_HEADER_RE = re.compile(
    r"^(?:\d+(?:\.\d+)*\.?\s+[A-Z][^\n.!?]{2,80}|Index\s+Terms\s*—[\s\S]+|Keywords\s*:[\s\S]+)$"
)

# ---------------------------------------------------------------------------
# OP-1 Analytic Head-Noun & Nominal Modifier Tables
# ---------------------------------------------------------------------------

# Maps verified academic head nouns -> idiomatic analytic preposition
_HEAD_NOUN_PREP: dict[str, str] = {
    # "of" heads
    "parity": "of",
    "maintenance": "of",
    "stability": "of",
    "consistency": "of",
    "quality": "of",
    "coverage": "of",
    "latency": "of",
    "throughput": "of",
    "overhead": "of",
    "complexity": "of",
    "scaling": "of",
    "behavior": "of",
    "distribution": "of",
    "selection": "of",
    "prioritization": "of",
    "integration": "of",
    "evaluation": "of",
    "validation": "of",
    "verification": "of",
    "classification": "of",
    "prediction": "of",
    "estimation": "of",
    "calibration": "of",
    "attribution": "of",
    "attributions": "of",
    "mitigation": "of",
    "allocation": "of",
    "execution": "of",
    "activation": "of",
    "dysregulation": "of",
    "expression": "of",
    "levels": "of",
    "correlation": "of",
    "overlap": "of",
    "duplication": "of",
    "reconstruction": "of",
    "refinement": "of",
    "combination": "of",
    "comparison": "of",
    "recovery": "of",
    "order": "of",
    "boundary": "of",
    "boundaries": "of",
    "rates": "of",
    "rate": "of",
    "ratio": "of",
    "ratios": "of",
    "scheduling": "of",
    "submission": "of",
    "routing": "of",
    "audits": "of",
    "audit": "of",
    "swaps": "of",
    "status": "of",
    "examinations": "of",
    "clusters": "of",
    # "in" heads
    "drift": "in",
    "gap": "in",
    "gaps": "in",
    "inflation": "in",
    "reduction": "in",
    "gains": "in",
    "gain": "in",
    "error": "in",
    "errors": "in",
    "bias": "in",
    "noise": "in",
    "variance": "in",
    "accuracy": "in",
    "precision": "in",
    "recall": "in",
    "sensitivity": "in",
    "specificity": "in",
    "performance": "in",
    "equity": "in",
    # "for" heads
    "screening": "for",
    "triage": "for",
    "checks": "for",
    "check": "for",
    "tests": "for",
    "test": "for",
    "protocols": "for",
    "protocol": "for",
    "policies": "for",
    "policy": "for",
    "thresholds": "for",
    "threshold": "for",
    "bands": "for",
    "band": "for",
    "gates": "for",
    "gate": "for",
    "queues": "for",
    "queue": "for",
    "cohorts": "for",
    "cohort": "for",
    "splits": "for",
    "split": "for",
    "models": "for",
    "model": "for",
    "gateway": "for",
    "enclaves": "for",
    "caps": "on",
    "bound": "on",
    "bounds": "on",
    "work": "on",
    "workload": "of",
    "workloads": "of",
    "data": "on",
    "code": "for",
}

# Verified nominal modifiers (STRICTLY nouns — never adjectives like "conformal" or "clinical")
_NOMINAL_MODIFIERS = frozenset({
    "error", "noise", "bias", "bound", "bounds", "cache", "safety", "completion",
    "allocation", "truncation", "rectification", "calibration", "validation",
    "discovery", "prediction", "classification", "biomarker", "expression",
    "signature", "admission", "simulation", "scalability", "process", "resource",
    "parameter", "solver", "job", "routing", "feedback", "telemetry", "convergence",
    "sensitivity", "abstention", "coverage", "intercept", "score", "match",
    "latency", "throughput", "provenance", "leakage", "deferral", "surrogate",
    "triage", "workflow", "scanner", "hospital", "clinic", "subgroup", "cohort",
    "dataset", "image", "wound", "tumor", "gene", "cell", "blood", "disease",
    "hardware", "software", "kernel", "system", "statevector", "energy", "solution",
    "rule-out", "tumor-board", "stress", "waiting", "queue", "margin", "feature",
    "coprocessor", "entanglement", "ancilla", "window",
    "timing", "failure", "heart-failure", "claim", "split", "fold", "batch",
})

# Definite-article preference when unpacking singular countable noun modifiers
_SINGULAR_THE_MODS = frozenset({
    "bound", "cache", "solution", "surrogate", "intercept", "statevector",
    "kernel", "queue", "tumor-board", "system", "model", "gateway",
})

# Pluralize singular modifier cleanly when semantically plural in English
_PLURAL_MOD_MAP: dict[str, str] = {
    "biomarker": "biomarkers",
    "scanner": "scanners",
    "hospital": "hospitals",
    "clinic": "clinics",
    "subgroup": "subgroups",
    "image": "images",
    "wound": "wounds",
    "gene": "genes",
    "cell": "cells",
    "solver": "solvers",
    "job": "jobs",
    "parameter": "parameters",
    "process": "processes",
    "resource": "resources",
    "score": "scores",
    "window": "windows",
}

# Non-hyphen boundary markers so OP-1 NEVER slices across hyphenated compounds (FLU-1!)
_L = r"(?<![A-Za-z0-9_\-])"
_R = r"(?![A-Za-z0-9_\-])"

# Curated high-value multi-word academic NP unpackings (100% meaning-preserving, hyphen-safe)
_CURATED_NP_UNPACKS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(rf"{_L}matched\s+classical\s+surrogate\s+throughput{_R}"), "throughput of the matched classical surrogate"),
    (re.compile(rf"{_L}classical\s+surrogate\s+throughput{_R}"), "throughput of the classical surrogate"),
    (re.compile(rf"{_L}classical-surrogate\s+triage\s+gateway{_R}"), "gateway for classical-surrogate triage"),
    (re.compile(rf"{_L}short-window\s+settings{_R}"), "settings with short windows"),
    (re.compile(rf"{_L}signed-count\s+windows{_R}"), "windows using signed counts"),
    (re.compile(rf"{_L}clipped-count\s+error{_R}"), "error from clipped counts"),
    (re.compile(rf"{_L}signed-count\s+error{_R}"), "error from signed counts"),
    (re.compile(rf"{_L}three-level\s+checker{_R}"), "checker with three levels"),
    (re.compile(rf"{_L}waiting-queue\s+policy{_R}"), "policy for the waiting queue"),
    (re.compile(rf"{_L}waiting\s+policy{_R}"), "policy for waiting"),
    (re.compile(rf"{_L}separate-study\s+evaluation{_R}"), "evaluation in a separate study"),
    (re.compile(rf"{_L}fold-mean\s+accuracy{_R}"), "mean accuracy across folds"),
    (re.compile(rf"{_L}class-balanced\s+logistic\s+regression{_R}"), "logistic regression balanced by class"),
    (re.compile(rf"{_L}random\s+split\s+sampling{_R}"), "sampling with random splits"),
    (re.compile(rf"{_L}stratified\s+sampling{_R}"), "sampling with stratification"),
    (re.compile(rf"{_L}safe-state\s+decision{_R}"), "decision on safe states"),
    (re.compile(rf"{_L}process\s+examinations{_R}"), "examinations of processes"),
    (re.compile(rf"{_L}process\s+workload{_R}"), "workload of the processes"),
    (re.compile(rf"{_L}resource\s+bound{_R}"), "bound on resources"),
    (re.compile(rf"{_L}bound\s+maintenance{_R}"), "maintenance of the bound"),
    (re.compile(rf"{_L}cache\s+maintenance{_R}"), "maintenance of the cache"),
    (re.compile(rf"{_L}completion\s+order{_R}"), "order of completion"),
    (re.compile(rf"{_L}allocation\s+queue{_R}"), "queue for allocation"),
    (re.compile(rf"{_L}safety\s+checks{_R}"), "checks for safety"),
    (re.compile(rf"{_L}safety\s+work{_R}"), "work for safety"),
    (re.compile(rf"{_L}scalability\s+test{_R}"), "test of scalability"),
    (re.compile(rf"{_L}design\s+seeds{_R}"), "seeds used for design"),
    (re.compile(rf"{_L}truncation\s+boundary{_R}"), "boundary of truncation"),
    (re.compile(rf"{_L}rectification\s+bias{_R}"), "bias from rectification"),
    (re.compile(rf"{_L}error\s+inflation{_R}"), "inflation in error"),
    (re.compile(rf"{_L}noise\s+reduction{_R}"), "reduction in noise"),
    (re.compile(rf"{_L}provenance\s+audits{_R}"), "audits of provenance"),
    (re.compile(rf"{_L}leakage\s+stress\s+tests{_R}"), "stress tests for leakage"),
    (re.compile(rf"{_L}local\s+intercept\s+drift{_R}"), "drift in the local intercept"),
    (re.compile(rf"{_L}intercept\s+drift{_R}"), "drift in the intercept"),
    (re.compile(rf"{_L}scanner\s+swaps{_R}"), "swaps between scanners"),
    (re.compile(rf"{_L}tumor-board\s+match\s+rates{_R}"), "match rates at the tumor board"),
    (re.compile(rf"{_L}subgroup\s+conformal\s+equity{_R}"), "conformal equity within subgroups"),
    (re.compile(rf"{_L}clinic\s+cohorts{_R}"), "cohorts across clinics"),
    (re.compile(rf"{_L}hardware\s+parity{_R}"), "parity on hardware"),
    (re.compile(rf"{_L}hardware\s+error{_R}"), "error on hardware"),
    (re.compile(rf"{_L}latency\s+caps{_R}"), "caps on latency"),
    (re.compile(rf"{_L}score\s+parity{_R}"), "parity in scores"),
    (re.compile(rf"{_L}sensitivity\s+gaps{_R}"), "gaps in sensitivity"),
    (re.compile(rf"{_L}calibration\s+drift{_R}"), "drift in calibration"),
    (re.compile(rf"{_L}coverage\s+parity{_R}"), "parity in coverage"),
    (re.compile(rf"{_L}deferral\s+bands{_R}"), "bands for deferral"),
    (re.compile(rf"{_L}scanner\s+protocols{_R}"), "protocols across scanners"),
    (re.compile(rf"{_L}fold\s+auditing{_R}"), "auditing of folds"),
    (re.compile(rf"{_L}model\s+fitting{_R}"), "fitting of the model"),
    (re.compile(rf"{_L}hospital\s+checks{_R}"), "checks across hospitals"),
    (re.compile(rf"{_L}leakage\s+screening{_R}"), "screening of leakage"),
    (re.compile(rf"{_L}prediction\s+model{_R}"), "model for prediction"),
    (re.compile(rf"{_L}validation\s+cohorts{_R}"), "cohorts for validation"),
    (re.compile(rf"{_L}biomarker\s+prioritization{_R}"), "prioritization of biomarkers"),
    (re.compile(rf"{_L}expression\s+levels{_R}"), "levels of expression"),
    (re.compile(rf"{_L}expression\s+data{_R}"), "data on expression"),
    (re.compile(rf"{_L}classification\s+performance{_R}"), "performance in classification"),
    (re.compile(rf"{_L}image\s+duplication{_R}"), "duplication of images"),
    (re.compile(rf"{_L}data\s+leakage{_R}"), "leakage of data"),
    (re.compile(rf"{_L}solver\s+routing{_R}"), "routing of solvers"),
    (re.compile(rf"{_L}job\s+submission{_R}"), "submission of jobs"),
    (re.compile(rf"{_L}parameter\s+scheduling{_R}"), "scheduling of parameters"),
    (re.compile(rf"{_L}convergence\s+quality{_R}"), "quality of convergence"),
    (re.compile(rf"{_L}solution\s+quality{_R}"), "quality of the solution"),
    (re.compile(rf"{_L}solver\s+parameters{_R}"), "parameters of the solver"),
    (re.compile(rf"{_L}statevector\s+simulator{_R}"), "simulator for statevectors"),
    (re.compile(rf"{_L}statevector\s+parity{_R}"), "parity of the statevector"),
    (re.compile(rf"{_L}noise\s+sweeps{_R}"), "sweeps across noise"),
    (re.compile(rf"{_L}equity\s+checks{_R}"), "checks of equity"),
    (re.compile(rf"{_L}gate\s+angles{_R}"), "angles of the gates"),
    (re.compile(rf"{_L}patient\s+outliers{_R}"), "outliers among patients"),
    (re.compile(rf"{_L}hospital\s+clusters{_R}"), "clusters of hospitals"),
    (re.compile(rf"{_L}abstention\s+gap{_R}"), "gap in abstention"),
    (re.compile(rf"{_L}simulation\s+code{_R}"), "code for simulation"),
    (re.compile(rf"{_L}rule-out\s+thresholds{_R}"), "thresholds for rule-out"),
    (re.compile(rf"{_L}workflow\s+or\s+diagnostic\s+gains{_R}"), "gains in workflow or diagnosis"),
]

# Prepositions rotated to prevent echo stutters (`across ... across ... across`, FLU-5!)
_PREP_ROTATIONS: dict[str, tuple[str, ...]] = {
    "across": ("within", "among", "in"),
    "in": ("within", "for"),
    "for": ("of", "in"),
}

# Tight domain adjectives that MUST NOT be stranded away from their modified noun (FLU-5!)
_BOUND_LEFT_MODIFIERS = frozenset({
    "classical", "quantum", "operating-system", "operating", "heart", "brain", "tumor",
    "type", "phase", "stage", "table", "figure", "section", "single-feature", "single-column",
})

# ---------------------------------------------------------------------------
# OP-3 Exact Academic Transitive Verb Morphology Table
# ---------------------------------------------------------------------------

# (base, 3sg_present, simple_past, past_participle)
_ACADEMIC_TRANSITIVE_VERBS: list[tuple[str, str, str, str]] = [
    ("achieve", "achieves", "achieved", "achieved"),
    ("analyze", "analyzes", "analyzed", "analyzed"),
    ("apply", "applies", "applied", "applied"),
    ("assess", "assesses", "assessed", "assessed"),
    ("audit", "audits", "audited", "audited"),
    ("bound", "bounds", "bounded", "bounded"),
    ("build", "builds", "built", "built"),
    ("check", "checks", "checked", "checked"),
    ("classify", "classifies", "classified", "classified"),
    ("combine", "combines", "combined", "combined"),
    ("compare", "compares", "compared", "compared"),
    ("complement", "complements", "complemented", "complemented"),
    ("complete", "completes", "completed", "completed"),
    ("compress", "compresses", "compressed", "compressed"),
    ("compute", "computes", "computed", "computed"),
    ("confine", "confines", "confined", "confined"),
    ("confirm", "confirms", "confirmed", "confirmed"),
    ("control", "controls", "controlled", "controlled"),
    ("cut", "cuts", "cut", "cut"),
    ("demonstrate", "demonstrates", "demonstrated", "demonstrated"),
    ("deploy", "deploys", "deployed", "deployed"),
    ("derive", "derives", "derived", "derived"),
    ("detect", "detects", "detected", "detected"),
    ("determine", "determines", "determined", "determined"),
    ("eliminate", "eliminates", "eliminated", "eliminated"),
    ("enforce", "enforces", "enforced", "enforced"),
    ("establish", "establishes", "established", "established"),
    ("estimate", "estimates", "estimated", "estimated"),
    ("evaluate", "evaluates", "evaluated", "evaluated"),
    ("examine", "examines", "examined", "examined"),
    ("exclude", "excludes", "excluded", "excluded"),
    ("face", "faces", "faced", "faced"),
    ("find", "finds", "found", "found"),
    ("give", "gives", "gave", "given"),
    ("hold", "holds", "held", "held"),
    ("identify", "identifies", "identified", "identified"),
    ("improve", "improves", "improved", "improved"),
    ("include", "includes", "included", "included"),
    ("incorporate", "incorporates", "incorporated", "incorporated"),
    ("increase", "increases", "increased", "increased"),
    ("keep", "keeps", "kept", "kept"),
    ("limit", "limits", "limited", "limited"),
    ("maintain", "maintains", "maintained", "maintained"),
    ("measure", "measures", "measured", "measured"),
    ("meet", "meets", "met", "met"),
    ("obtain", "obtains", "obtained", "obtained"),
    ("open", "opens", "opened", "opened"),
    ("perform", "performs", "performed", "performed"),
    ("preserve", "preserves", "preserved", "preserved"),
    ("produce", "produces", "produced", "produced"),
    ("provide", "provides", "provided", "provided"),
    ("reach", "reaches", "reached", "reached"),
    ("record", "records", "recorded", "recorded"),
    ("reconstruct", "reconstructs", "reconstructed", "reconstructed"),
    ("reduce", "reduces", "reduced", "reduced"),
    ("remove", "removes", "removed", "removed"),
    ("replace", "replaces", "replaced", "replaced"),
    ("report", "reports", "reported", "reported"),
    ("require", "requires", "required", "required"),
    ("retain", "retains", "retained", "retained"),
    ("re-upload", "re-uploads", "re-uploaded", "re-uploaded"),
    ("reveal", "reveals", "revealed", "revealed"),
    ("route", "routes", "routed", "routed"),
    ("separate", "separates", "separated", "separated"),
    ("show", "shows", "showed", "shown"),
    ("summarize", "summarizes", "summarized", "summarized"),
    ("support", "supports", "supported", "supported"),
    ("test", "tests", "tested", "tested"),
    ("track", "tracks", "tracked", "tracked"),
    ("train", "trains", "trained", "trained"),
    ("use", "uses", "used", "used"),
    ("validate", "validates", "validated", "validated"),
    ("verify", "verifies", "verified", "verified"),
]

# Lookup tables built once at import time
_VERB_FINITE_TO_PASSIVE: dict[str, tuple[str, str]] = {}  # form -> (tense "pres"|"past", pp)
_VERB_BASE_TO_PP: dict[str, str] = {}
_VERB_PP_TO_ACTIVE: dict[str, tuple[str, str, str]] = {}  # pp -> (base, 3sg, past)

for _base, _pres3, _past, _pp in _ACADEMIC_TRANSITIVE_VERBS:
    _VERB_BASE_TO_PP[_base] = _pp
    _VERB_FINITE_TO_PASSIVE[_pres3] = ("pres", _pp)
    if _past != _base:
        _VERB_FINITE_TO_PASSIVE[_past] = ("past", _pp)
    else:
        # Ambiguous base==past (e.g. `cut`) -> treat as past when not preceded by plural pronoun
        _VERB_FINITE_TO_PASSIVE[_past] = ("past", _pp)
    _VERB_FINITE_TO_PASSIVE[_base] = ("pres", _pp)
    _VERB_PP_TO_ACTIVE[_pp] = (_base, _pres3, _past)

# Words ending in `-s` that are grammatically SINGULAR
_SINGULAR_S_WORDS = frozenset({
    "analysis", "bias", "class", "process", "status", "series", "focus", "basis",
    "loss", "progress", "success", "stress", "access", "address", "emphasis",
    "hypothesis", "diagnosis", "prognosis", "synthesis", "axis", "consensus",
    "physics", "mathematics", "statistics", "economics", "genetics", "radiomics",
    "transcriptomics", "genomics", "proteomics", "ethics", "robustness",
    "effectiveness", "completeness", "fairness", "usefulness", "uniqueness",
    "smoothness", "accuracy", "this", "its", "his", "thus", "plus", "minus",
    "versus", "across", "less", "as", "is", "was", "has", "does",
})

# Bound verb+preposition collocations where the trailing PP MUST NOT be fronted
_BOUND_PREP_PRECEDING = frozenset({
    "resulted", "results", "result", "consisted", "consists", "consist",
    "participated", "participates", "involved", "interested", "invested",
    "focused", "focuses", "based", "relied", "relies", "rely", "depended",
    "depends", "depend", "aimed", "aims", "looked", "arrived", "accounted",
    "accounts", "used", "trained", "combined", "compared", "aligned", "tied",
    "confined", "gated", "checked", "tested", "validated", "evaluated",
    "measured", "differed", "differs", "refer", "refers", "referred", "led",
    "leads", "lead", "linked", "mapped", "applied", "associated", "correlated",
    "consistent", "equivalent", "equal", "relative", "closer", "similar",
    "different", "separate", "independent", "dependent", "specific", "relevant",
    "related", "resistant", "sensitive", "robust", "prone", "subject",
})

_NON_PASSIVE_AUX_PRECEDING = frozenset({
    "is", "are", "was", "were", "be", "been", "being", "has", "have", "had",
    "do", "does", "did", "to", "not", "never", "cannot", "can", "could",
    "will", "would", "shall", "should", "may", "might", "must",
})

# Pronouns/demonstratives that should NOT be fronted ahead of their antecedent
_DANGLING_REF_STARTS = frozenset({
    "it", "its", "they", "their", "them", "this", "these", "that", "those",
    "such", "he", "she", "his", "her",
})

# Passive detector regex (mirrors `features.py`)
_PASSIVE_CHECK_RE = re.compile(
    r"\b(?:is|are|was|were|be|been|being)\s+(?:[a-z]+ly\s+)?(?:not\s+)?[a-z]{3,}(?:ed|en|wn|lt|pt|nt|ht|de|ne|un)\b",
    re.IGNORECASE,
)

# ---------------------------------------------------------------------------
# Readability x Purpose x Strength Matrix
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class DecompressionProfile:
    readability: str = "university"
    purpose: str = "academic"
    strength: str = "enhanced"
    voice_policy: str = "third_person_strict"
    target_mean_sl: tuple[float, float] = (18.0, 26.0)
    split_threshold_words: int = 28
    merge_threshold_words: int = 15
    target_passive_band: tuple[float, float] = (18.0, 30.0)
    enable_noun_unpack: bool = True
    enable_clause_reorder: bool = True
    enable_antithesis_decomp: bool = True
    enable_tricolon_restructure: bool = True
    enable_voice_rebalance: bool = True
    enable_burstiness_ops: bool = True
    enable_opener_diversify: bool = True
    forbid_contractions: bool = True
    max_unpacks_per_sentence: int = 3
    enable_article_restore: bool = True
    enable_op9_clause_inversion: bool = True
    enable_op4b_parallel_break: bool = True


def build_decompression_profile(
    *,
    readability: str = "university",
    purpose: str = "academic",
    strength: str = "enhanced",
    voice_policy: str = "third_person_strict",
) -> DecompressionProfile:
    """Resolve the 4-axis user configuration into concrete structural operator knobs."""
    r = (readability or "university").strip().lower()
    p = (purpose or "academic").strip().lower()
    s = (strength or "enhanced").strip().lower()
    v = (voice_policy or "third_person_strict").strip().lower()

    # Readability axis defaults
    r_map: dict[str, tuple[tuple[float, float], int, tuple[float, float]]] = {
        "high_school": ((14.0, 20.0), 24, (8.0, 16.0)),
        "university": ((18.0, 26.0), 28, (18.0, 28.0)),
        "masters": ((19.0, 27.0), 30, (20.0, 30.0)),
        "phd": ((20.0, 28.0), 30, (20.0, 30.0)),
        "journalist": ((15.0, 22.0), 24, (6.0, 14.0)),
        "general": ((16.0, 24.0), 26, (12.0, 22.0)),
    }
    target_sl, base_split, pass_band = r_map.get(r, r_map["university"])

    # Purpose axis adjustments
    forbid_contractions = p in {"academic", "journal_q1", "thesis", "technical_report", "grant"}
    if p == "journal_q1":
        pass_band = (max(pass_band[0], 18.0), max(pass_band[1], 30.0))
    elif p == "technical_report":
        base_split = max(22, base_split - 2)

    # Strength axis gating
    if s == "light":
        return DecompressionProfile(
            readability=r,
            purpose=p,
            strength=s,
            voice_policy=v,
            target_mean_sl=target_sl,
            split_threshold_words=44,
            merge_threshold_words=10,
            target_passive_band=pass_band,
            enable_noun_unpack=True,
            enable_clause_reorder=False,
            enable_antithesis_decomp=False,
            enable_tricolon_restructure=False,
            enable_voice_rebalance=False,
            enable_burstiness_ops=False,
            enable_opener_diversify=False,
            forbid_contractions=forbid_contractions,
            max_unpacks_per_sentence=1,
            enable_article_restore=False,
            enable_op9_clause_inversion=False,
            enable_op4b_parallel_break=False,
        )
    if s == "balanced":
        return DecompressionProfile(
            readability=r,
            purpose=p,
            strength=s,
            voice_policy=v,
            target_mean_sl=target_sl,
            split_threshold_words=max(32, base_split + 4),
            merge_threshold_words=13,
            target_passive_band=pass_band,
            enable_noun_unpack=True,
            enable_clause_reorder=True,
            enable_antithesis_decomp=True,
            enable_tricolon_restructure=False,
            enable_voice_rebalance=False,
            enable_burstiness_ops=False,
            enable_opener_diversify=True,
            forbid_contractions=forbid_contractions,
            max_unpacks_per_sentence=2,
            enable_article_restore=True,
            enable_op9_clause_inversion=True,
            enable_op4b_parallel_break=True,
        )
    if s == "maximum":
        return DecompressionProfile(
            readability=r,
            purpose=p,
            strength=s,
            voice_policy=v,
            target_mean_sl=target_sl,
            split_threshold_words=max(22, base_split - 4),
            merge_threshold_words=16,
            target_passive_band=pass_band,
            enable_noun_unpack=True,
            enable_clause_reorder=True,
            enable_antithesis_decomp=True,
            enable_tricolon_restructure=True,
            enable_voice_rebalance=True,
            enable_burstiness_ops=True,
            enable_opener_diversify=True,
            forbid_contractions=forbid_contractions,
            max_unpacks_per_sentence=5,
            enable_article_restore=True,
            enable_op9_clause_inversion=True,
            enable_op4b_parallel_break=True,
        )
    # Default: enhanced
    return DecompressionProfile(
        readability=r,
        purpose=p,
        strength="enhanced",
        voice_policy=v,
        target_mean_sl=target_sl,
        split_threshold_words=base_split,
        merge_threshold_words=15,
        target_passive_band=pass_band,
        enable_noun_unpack=True,
        enable_clause_reorder=True,
        enable_antithesis_decomp=True,
        enable_tricolon_restructure=True,
        enable_voice_rebalance=True,
        enable_burstiness_ops=True,
        enable_opener_diversify=True,
        forbid_contractions=forbid_contractions,
        max_unpacks_per_sentence=4,
        enable_article_restore=True,
        enable_op9_clause_inversion=True,
        enable_op4b_parallel_break=True,
    )


def parse_profile_from_prompts(
    system_prompt: str = "",
    user_prompt: str = "",
    *,
    temperature: float = 0.7,
) -> DecompressionProfile:
    """Infer a `DecompressionProfile` from calibrated prompts when invoked via BaseRewriteProvider."""
    del user_prompt
    sp = system_prompt or ""

    r_key = "university"
    m_r = re.search(r"-\s*Readability:\s*([^\(\n]+)", sp)
    if m_r:
        lbl = m_r.group(1).strip().lower()
        if "high school" in lbl:
            r_key = "high_school"
        elif "phd" in lbl or "peer-reviewed" in lbl:
            r_key = "phd"
        elif "master" in lbl or "graduate" in lbl:
            r_key = "masters"
        elif "journalist" in lbl:
            r_key = "journalist"
        elif "general" in lbl:
            r_key = "general"
        elif "university" in lbl:
            r_key = "university"

    p_key = "academic"
    m_p = re.search(r"-\s*Purpose:\s*([^\(\n]+)", sp)
    if m_p:
        lbl = m_p.group(1).strip().lower()
        if "q1" in lbl or "journal" in lbl:
            p_key = "journal_q1"
        elif "thesis" in lbl or "dissertation" in lbl:
            p_key = "thesis"
        elif "technical" in lbl:
            p_key = "technical_report"
        elif "grant" in lbl:
            p_key = "grant"
        elif "general" in lbl:
            p_key = "general"
        elif "academic" in lbl:
            p_key = "academic"

    s_key = "enhanced"
    m_s = re.search(r"-\s*Strength:\s*([^\(\n]+)", sp)
    if m_s:
        lbl = m_s.group(1).strip().lower()
        if "light" in lbl:
            s_key = "light"
        elif "balanced" in lbl:
            s_key = "balanced"
        elif "maximum" in lbl:
            s_key = "maximum"
        elif "enhanced" in lbl:
            s_key = "enhanced"
    else:
        if temperature <= 0.50:
            s_key = "light"
        elif temperature <= 0.68:
            s_key = "balanced"
        elif temperature >= 0.82:
            s_key = "maximum"

    voice = "first_person_allowed" if "FIRST-PERSON ALLOWED" in sp else "third_person_strict"
    return build_decompression_profile(
        readability=r_key,
        purpose=p_key,
        strength=s_key,
        voice_policy=voice,
    )


# ---------------------------------------------------------------------------
# Sentinel-Safe Helper Utilities
# ---------------------------------------------------------------------------

def _match_case(src: str, repl: str) -> str:
    if not src:
        return repl
    if src.isupper() and len(src) > 1:
        return repl.upper()
    if src[0].isupper():
        return repl[0].upper() + repl[1:]
    return repl


def _apply_outside_sentinels(text: str, fn: Any) -> str:
    """Apply `fn(segment)` strictly to substrings outside `⟦...⟧` sentinels."""
    out: list[str] = []
    last = 0
    for m in SENTINEL_RE.finditer(text):
        out.append(fn(text[last : m.start()]))
        out.append(m.group(0))
        last = m.end()
    out.append(fn(text[last:]))
    return "".join(out)


def _sentinels_intact(before: str, after: str) -> bool:
    """Strict bijection guard: every `⟦...⟧` token must appear with exact same count."""
    return (
        Counter(SENTINEL_RE.findall(before)) == Counter(SENTINEL_RE.findall(after))
        and before.count("⟦") == after.count("⟦")
        and before.count("⟧") == after.count("⟧")
    )


def _safe_step(before: str, candidate: str) -> str:
    """Commit `candidate` ONLY if every sentinel is 100% preserved."""
    if candidate and _sentinels_intact(before, candidate):
        return candidate
    return before


def _capitalize_clause_start(text: str) -> str:
    """Capitalize first ASCII letter without altering sentinels or leading acronyms."""
    s = text.lstrip()
    lead = text[: len(text) - len(s)]
    if not s or s.startswith("⟦"):
        return text
    if s[0].islower():
        return lead + s[0].upper() + s[1:]
    return text


def _lowercase_clause_start(
    text: str,
    sentinel_map: dict[str, str] | None = None,
) -> str:
    """Lowercase initial capitalized common word when moving a clause mid-sentence.

    Never lowercases sentinels, ALL-CAPS acronyms, mixed-case technical tokens,
    or known proper nouns (Phase/Table/Figure/Section/Equation/Algorithm/Model/Stage/Type/Banker's/Python/Shanghai/IBM/Mondrian/Shapley/Bloch).
    """
    del sentinel_map
    s = text.lstrip()
    lead = text[: len(text) - len(s)]
    if not s or s.startswith("⟦"):
        return text
    m = re.match(r"^([A-Za-z][A-Za-z'\-]*)(.*)$", s, re.DOTALL)
    if not m:
        return text
    first, rest = m.group(1), m.group(2)
    # Keep ALL-CAPS, mixed-case (PyTorch, DINOv2, CGMacros), or dotted tokens intact
    if first.isupper() or re.search(r"[a-z][A-Z]|[A-Z]\d|\d[A-Z]", first):
        return text
    # Keep known structural labels and common proper names capitalized
    proper_keep = {
        "Phase", "Stage", "Table", "Figure", "Section", "Equation", "Algorithm",
        "Type", "Max", "Python", "Shanghai", "Banker's", "Mondrian", "Shapley",
        "Bloch", "Heron", "Qiskit", "Aer", "American", "Medetec", "Linear",
        "Bayesian", "Gaussian", "Markov", "Monte", "Carlo", "Boolean", "Euclidean",
        "Fourier", "Laplace", "Newton", "Poisson", "Student's", "Welch's",
        "Wilcoxon", "Mann-Whitney", "Kruskal-Wallis", "Bonferroni", "Pearson",
        "Spearman", "Kendall", "Fisher's", "Kolmogorov-Smirnov", "Shapiro-Wilk",
        "Swap-Test", "Swap-Tests", "I",
    }
    if first in proper_keep or first.endswith("'s"):
        return text
    # Keep `Phase 1` / `Table 2` / `Fig.` patterns
    if re.match(r"^(?:Phase|Stage|Table|Figure|Fig\.|Eq\.|Sec\.|Section|Type|Model|Method|Group|Cohort)\s+(?:\d|⟦)", s):
        return text
    if first[0].isupper() and len(first) >= 2 and first[1].islower():
        return lead + first[0].lower() + first[1:] + rest
    return text


def _sentinel_starts_lowercase(token: str, sentinel_map: dict[str, str] | None) -> bool:
    """Return True if sentinel restores to text starting with a lowercase letter or non-sentence symbol."""
    if not sentinel_map or token not in sentinel_map:
        return token.startswith(("⟦CODE_", "⟦CITE_", "⟦REF_", "⟦MATH_"))
    orig = sentinel_map[token].lstrip()
    if not orig:
        return True
    if orig.startswith(("\\cite", "\\ref", "\\eqref", "$")):
        return True
    if orig.startswith("\\texttt{"):
        inner = orig[8:]
        return bool(inner and inner[0].islower())
    return bool(orig[0].islower())


def _safe_sentence_opener_ok(clause: str, sentinel_map: dict[str, str] | None) -> bool:
    """Ensure moving `clause` to sentence start will NEVER trigger D2b lowercase-start or awkward digit-start."""
    s = clause.lstrip()
    if not s:
        return False
    m_sent = re.match(r"^(⟦[A-Z]+_\d{3}⟧)", s)
    if m_sent:
        tok = m_sent.group(1)
        if tok.startswith(("⟦CITE_", "⟦REF_", "⟦MATH_", "⟦NUM_")):
            return False
        if _sentinel_starts_lowercase(tok, sentinel_map):
            return False
        return True
    if s[0].isdigit():
        return False
    return bool(re.match(r"^[A-Za-z]", s))


def _has_balanced_delims(text: str) -> bool:
    return (
        text.count("(") == text.count(")")
        and text.count("[") == text.count("]")
        and text.count("{") == text.count("}")
    )


def _has_finite_verb(clause: str) -> bool:
    """Lightweight check that `clause` has a finite verb (prevents fragments during split/reorder)."""
    if re.search(
        r"\b(?:is|are|was|were|be|has|have|had|can|could|may|might|must|shall|should|will|would|"
        r"do|does|did|shows?|showed|remains?|remained|becomes?|became|falls?|fell|behaves?|behaved|"
        r"requires?|required|needs?|needed|stays?|stayed|tracks?|tracked|records?|recorded|"
        r"confines?|confined|bounds?|bounded|produces?|produced|compresses?|compressed|reaches?|reached|"
        r"holds?|held|gives?|gave|ties?|tied|cuts?|cut|keeps?|kept|routes?|routed|achieves?|achieved|"
        r"establishes?|established|confirms?|confirmed|deploys?|deployed|checks?|checked|audits?|audited|"
        r"opens?|opened|evaluates?|evaluated|validates?|validated|demonstrates?|demonstrated|"
        r"maintains?|maintained|improves?|improved|limits?|limited|reduces?|reduced|increases?|increased|"
        r"supports?|supported|uses?|used|finds?|found|comes?|came|assumes?|assumed|completes?|completed|"
        r"suggests?|suggested|accounts?|accounted|retains?|retained|provides?|provided|reflects?|reflected|"
        r"absorbs?|absorbed|recovers?|recovered|incorporates?|incorporated|motivated|drives?|drove|"
        r"enables?|enabled|relies|relied|faces?|faced|ran|run|runs|exhibits?|exhibited|summarizes?|"
        r"summarized|compares?|compared|performs?|performed|measures?|measured|re-?uploads?|"
        r"lets?|allows?|incurs?|protects?|degrades?|shortens?|lengthens?|hurts?|hurt|helps?|avoids?|"
        r"prevents?|causes?|triggers?|induces?|yields?|delivers?|creates?|generates?|introduces?|"
        r"eliminates?|removes?|replaces?|updates?|adjusts?|adapts?|selects?|assigns?|maps?|places?|"
        r"schedules?|executes?|compiles?|prepares?|stabilizes?|mitigates?|suppresses?|amplifies?|"
        r"shifts?|changes?|varies|differs?|exceeds?|matches?|outperforms?|lags?|fails?|succeeds?|"
        r"scales?|grows?|drops?|rises?|declines?|occurs?|arises?|emerges?|persists?|depends?|"
        r"governs?|dominates?|determines?|controls?|shapes?|affects?|impacts?|alters?|breaks?|"
        r"preserves?|costs?|takes?|adds?|loses?|gains?|wins?|leaves?|sets?|puts?|brings?|moves?|"
        r"turns?|leads?|sends?|returns?|reports?|notes?|observes?|reveals?|verifies|ensures?|"
        r"enforces?|guarantees?|blocks?|stalls?|slows?|speeds?|accelerates?|extends?|expands?|"
        r"shrinks?|narrows?|widens?|lowers?|raises?|lifts?|pushes?|pulls?|balances?|aligns?|"
        r"couples?|links?|binds?|splits?|merges?|combines?|pairs?|separates?|isolates?|partitions?|"
        r"filters?|prunes?|caps?|clips?|truncates?|constrains?|restricts?|penalizes?|rewards?|"
        r"weights?|normalizes?|calibrates?|optimizes?|minimizes?|maximizes?|approximates?|"
        r"estimates?|predicts?|classifies|detects?|identifies|locates?|extracts?|parses?|"
        r"encodes?|decodes?|transforms?|converts?|projects?|translates?|follows?|"
        r"flattens?|broadens?|smooths?|elevates?|depresses?|inflates?|deflates?|dampens?|"
        r"disrupts?|corrupts?|distorts?|decomposes?|restructures?|reorders?|inverts?|"
        r"reverses?|unwinds?|unpacks?|restores?|starves?|stuffs?|demolishes?)\b",
        clause,
        re.IGNORECASE,
    ):
        return True
    # Also accept regular past-tense `-ed` after a non-auxiliary subject word
    return bool(re.search(r"\b[a-z]{3,}ed\b", clause))


def _is_plural_np(np: str) -> bool:
    """Determine singular vs plural number agreement for an English noun phrase."""
    clean = SENTINEL_RE.sub(" ", np)
    clean = re.sub(r"\([^)]*\)", " ", clean).strip()
    # Strip trailing prepositional phrase (`X of Y`, `X in Y`, `X for Y`, `X with Y`) so head noun governs!
    head_part = re.split(r"\b(?:of|in|for|with|on|at|across|from|by|to|under|within|between|against|toward)\b", clean, maxsplit=1)[0].strip()
    if not head_part:
        head_part = clean
    # Compound coordinated subject (`A and B`) is plural
    if re.search(r"\band\b", head_part, re.IGNORECASE):
        return True
    # Leading plural determiner/quantifier
    if re.match(r"^(?:these|those|both|all|many|several|multiple|two|three|four|five|six|seven|eight|nine|ten|fourteen)\b", head_part, re.IGNORECASE):
        return True
    words = re.findall(r"[A-Za-z]+", head_part)
    if not words:
        return False
    head = words[-1].lower()
    if head in {"data", "criteria", "phenomena", "spectra", "indices", "matrices", "analyses", "people", "children", "men", "women"}:
        return True
    if head in _SINGULAR_S_WORDS:
        return False
    if head.endswith("s") and not head.endswith(("ss", "us", "is")):
        return True
    return False


def _fix_indefinite_articles(text: str) -> str:
    """Repair `a` vs `an` only on unmistakable vowel/consonant mismatches outside sentinels."""
    def _seg(seg: str) -> str:
        # `an <consonant-start>` (excluding silent h: hour, honest, honor, heir, and acronyms handled via sentinels)
        out = re.sub(
            r"\b(An|an)\s+([bcdfgjklmnpqrstvwxyz][a-z]{2,})\b",
            lambda m: ("A" if m.group(1)[0].isupper() else "a") + " " + m.group(2),
            seg,
        )
        # `a <vowel-start>` (excluding `u` pronounced `yoo`: unique, unit, uniform, universal, usage, user, utility, usable, one, once)
        _yoo_words = ("uni", "use", "usa", "uti", "eur", "one", "onc")
        def _a_to_an(m: re.Match[str]) -> str:
            art, nxt = m.group(1), m.group(2)
            if nxt.lower().startswith(_yoo_words):
                return m.group(0)
            return ("An" if art[0].isupper() else "an") + " " + nxt
        out = re.sub(r"\b(A|a)\s+([aeiou][a-z]{2,})\b", _a_to_an, out)
        return out

    return _apply_outside_sentinels(text, _seg)


def _safe_tidy_whitespace(text: str) -> str:
    """Whitespace & punctuation cleanup that NEVER corrupts dotted identifiers (`EA.hy926`, `.971`, `v2.1`).

    Directly fixes GAP-03 from Iteration 0 (`providers.py:751` corrupted `EA.hy926` -> `EA. hy926`).
    """
    def _seg(seg: str) -> str:
        s = re.sub(r"[ \t]{2,}", " ", seg)
        # Remove stray space before punctuation `, ; : ! ?` (not before `.971` decimals!)
        s = re.sub(r"[ \t]+([,;:!?])", r"\1", s)
        s = re.sub(r"[ \t]+\.(?!\d)", ".", s)
        # Ensure space after `,` or `;` when followed by letter or sentinel (not digits like `1,576`)
        s = re.sub(r"([,;])(?=[A-Za-z⟦])", r"\1 ", s)
        # Ensure space after sentence-ending `.` ONLY when preceded by >=3 lowercase letters AND
        # followed by an Uppercase letter (NEVER lowercase like `EA.hy926`, NEVER digits like `.971`!)
        s = re.sub(r"(?<=[a-z]{3})\.(?=[A-Z])", ". ", s)
        # Collapse accidental double punctuation (preserve `...`? academic prose uses single `.`)
        s = re.sub(r"\.\.(?!\.)", ".", s)
        s = re.sub(r",\s*\.", ".", s)
        s = re.sub(r",\s*,+", ",", s)
        s = re.sub(r";\s*,+", ";", s)
        s = re.sub(r"\(\s+", "(", s)
        s = re.sub(r"\s+\)", ")", s)
        return s

    out = _apply_outside_sentinels(text, _seg)
    # Clean stray space between sentinel and following punctuation `, . ; : ! ?`
    out = re.sub(r"(⟦[A-Z]+_\d{3}⟧)[ \t]+([,.;:!?])", r"\1\2", out)
    # Ensure space after `,` or `;` right before a sentinel
    out = re.sub(r"([,;])(⟦)", r"\1 \2", out)
    out = re.sub(r"[ \t]{2,}", " ", out)
    return out.strip()


# ---------------------------------------------------------------------------
# OP-6: Anti-Spin, Cliché, Contraction, Casing & Punctuation Hygiene
# ---------------------------------------------------------------------------

def _op6_hygiene(
    text: str,
    profile: DecompressionProfile,
    aggressive: bool = False,
) -> str:
    """OP-6: Strip QuillBot clefts, Kobak buzzwords, UK/US drift, prose dashes, contractions & casing bugs."""
    s = text

    # 1. Remove prose em-dashes / triple hyphens / spaced en-dashes / spaced hyphens outside sentinels
    #    (Numeric ranges like `99.3--100` are untouched; leading `Abstract—` / `Index Terms—` detached by caller!)
    def _clean_dashes(seg: str) -> str:
        out = re.sub(r"\s*(?:—|---)\s*", ", ", seg)
        out = re.sub(r"\s+[–-]\s+", ", ", out)
        out = re.sub(r"(?<!\d)--(?!\d)", ", ", out)
        out = re.sub(r",\s*,+", ",", out)
        return out

    s = _safe_step(s, _apply_outside_sentinels(s, _clean_dashes))

    # 2. Strip didactic openers & fronted LLM discourse-transition stacking
    def _strip_leading_phrase(txt: str, pat: re.Pattern[str]) -> str:
        parts: list[str] = []
        last = 0
        for m in pat.finditer(txt):
            parts.append(txt[last : m.start()])
            parts.append(m.group(1))
            rest = txt[m.end():]
            if rest and rest[0].islower():
                parts.append(rest[0].upper())
                last = m.end() + 1
            else:
                last = m.end()
        parts.append(txt[last:])
        return "".join(parts)

    didactic_pats = [
        re.compile(
            r"(^|[.!?]\s+)It\s+is\s+(?:worth\s+noting|(?:worth|important|crucial|essential|noteworthy)\s+to\s+note)\s+that\s+",
            re.IGNORECASE,
        ),
        re.compile(
            r"(^|[.!?]\s+)Taken\s+together,\s+these\s+findings\s+(?:underscore|highlight|demonstrate)\s+that\s+",
            re.IGNORECASE,
        ),
        re.compile(
            r"(^|[.!?]\s+)In\s+summary,\s+this\s+study\s+(?:underscores|demonstrates|highlights)\s+that\s+",
            re.IGNORECASE,
        ),
        re.compile(
            r"(^|[.!?]\s+)(?:Furthermore|Moreover|Additionally|Crucially|Notably|Importantly|In\s+addition),\s+",
            re.IGNORECASE,
        ),
    ]
    for pat in didactic_pats:
        s = _safe_step(s, _strip_leading_phrase(s, pat))

    # 3. Purposive & QuillBot cleft shells
    def _strip_shells(seg: str) -> str:
        out = re.sub(r"\bIn\s+order\s+to\s+be\s+able\s+to\b", "To", seg)
        out = re.sub(r"\bin\s+order\s+to\s+be\s+able\s+to\b", "to", out)
        out = re.sub(r"\bIn\s+order\s+to\b", "To", out)
        out = re.sub(r"\bin\s+order\s+to\b", "to", out)
        phrase_subs = [
            (r"\bdelves\s+into\b", "examines"),
            (r"\bdelve\s+into\b", "examine"),
            (r"\bdelving\s+into\b", "examining"),
            (r"\bdelved\s+into\b", "examined"),
            (r"\bA\s+core\s+feature\s+of\s+([^,.;]{3,70}?)\s+is\b", r"\1 provides"),
            (r"\bOne\s+of\s+the\s+(?:key|main|primary|core)\s+features\s+of\s+([^,.;]{3,70}?)\s+is\b", r"\1 includes"),
            (
                r",\s+which\s+([^,.;]{6,140}?),\s+is\s+one\s+of\s+(?:its|the)\s+"
                r"(?:key|main|primary|core)\s+(?:features|advantages|strengths|aspects)\b",
                r" \1",
            ),
            (
                r"\bis\s+one\s+of\s+(?:its|the)\s+(?:key|main|primary|core)\s+"
                r"(?:features|advantages|strengths|aspects)\b",
                "provides a primary capability",
            ),
            (r"\bis\s+what\s+spurred\b", "motivated"),
            (r"\bis\s+what\s+drives\b", "drives"),
            (r"\bis\s+what\s+drove\b", "drove"),
            (r"\bis\s+what\s+enables\b", "enables"),
            (r"\bis\s+what\s+enabled\b", "enabled"),
            (r"\bis\s+made\s+possible\s+by\b", "relies on"),
            (r"\bis\s+frequently\s+used\s+to\b", "is commonly used to"),
            (r"\bare\s+employed\s+to\b", "are used to"),
            (r"\bis\s+utilized\s+to\b", "is used to"),
            (r"\bis\s+utilised\s+to\b", "is used to"),
            (r"\bplays\s+a\s+(?:pivotal|crucial|vital|key|central|critical)\s+role\s+in\b", "directly supports"),
            (r"\bplay\s+a\s+(?:pivotal|crucial|vital|key|central|critical)\s+role\s+in\b", "directly support"),
            (r"\bserves\s+as\s+a\b", "acts as a"),
            (r"\bstands\s+as\s+a\b", "remains a"),
            (r"\bfunctions\s+as\s+a\b", "operates as a"),
            (r"\bacts\s+as\s+a\s+testament\s+to\b", "provides evidence of"),
            (r"\bmarks\s+a\s+(?:pivotal|crucial|key|significant|transformative)\b", "marks a clear"),
            (r"\brepresents\s+a\s+(?:pivotal|crucial|key|significant|transformative)\b", "provides a clear"),
            (r"\bdue\s+to\s+the\s+fact\s+that\b", "because"),
            (r"\bwith\s+respect\s+to\b", "for"),
            (r"\bin\s+terms\s+of\b", "for"),
            (r"\bthe\s+fact\s+that\b", "that"),
            (r"\bby\s+way\s+of\b", "through"),
            (r"\bthrough\s+use\s+of\b", "using"),
            (r"\bare\s+able\s+to\b", "can"),
            (r"\bis\s+able\s+to\b", "can"),
            (r"\bas\s+a\s+matter\s+of\s+fact,\s*", ""),
            (r"\bnot\s+only\s+([^,.;!?]{3,65}?)\s+but\s+also\b", r"both \1 and"),
        ]
        for pat_str, repl in phrase_subs:
            out = re.sub(pat_str, repl, out, flags=re.IGNORECASE)
        if aggressive:
            out = re.sub(r"\band/or\b", "or", out, flags=re.IGNORECASE)
        return out

    s = _safe_step(s, _apply_outside_sentinels(s, _strip_shells))

    # 4. Superficial trailing `-ing` commentary cleanup
    ing_map = {
        "highlighting": "and shows",
        "underscoring": "and confirms",
        "ensuring": "to maintain",
        "showcasing": "and presents",
        "reflecting": "which reflects",
        "emphasizing": "and indicates",
        "facilitating": "to support",
        "demonstrating": "and shows",
        "illustrating": "which illustrates",
        "enabling": "to allow",
        "fostering": "to support",
        "bolstering": "to strengthen",
        "reinforcing": "and supports",
        "validating": "and verifies",
        "confirming": "and confirms",
    }
    ing_re = re.compile(r",\s+(" + "|".join(ing_map.keys()) + r")\b", re.IGNORECASE)
    s = _safe_step(
        s,
        _apply_outside_sentinels(
            s,
            lambda seg: ing_re.sub(lambda m: " " + ing_map[m.group(1).lower()], seg),
        ),
    )

    # 5. Kobak-2025 replacements & UK -> US spelling normalization (preserving case)
    def _sub_lex(seg: str) -> str:
        # Non-statistical `robust` -> `consistent` (never touch `robust regression/estimation/standard errors`)
        out = re.sub(
            r"\b(robust)\s+(discriminative|accuracy|performance|results|evidence|framework|approach|design|evaluation)\b",
            lambda m: _match_case(m.group(1), "consistent") + " " + m.group(2),
            seg,
            flags=re.IGNORECASE,
        )

        def _word_repl(m: re.Match[str]) -> str:
            w = m.group(0)
            low = w.lower()
            if low in _KOBAK_REPLACEMENTS:
                return _match_case(w, _KOBAK_REPLACEMENTS[low])
            if low in _UK_TO_US_MAP:
                return _match_case(w, _UK_TO_US_MAP[low])
            return w

        return re.sub(r"\b[A-Za-z]+(?:-[A-Za-z]+)?\b", _word_repl, out)

    s = _safe_step(s, _apply_outside_sentinels(s, _sub_lex))

    # 6. Expand informal contractions under academic/technical/grant registers
    if profile.forbid_contractions:
        def _expand_contr(seg: str) -> str:
            out = seg
            for pat, repl in _CONTRACTION_EXPANSIONS:
                out = pat.sub(lambda m, _r=repl: _match_case(m.group(0), _r), out)
            return out

        s = _safe_step(s, _apply_outside_sentinels(s, _expand_contr))

    # 7. Repair Walter-style Title-Case explosions & lowercase sentence starts
    s = _safe_step(s, _repair_casing_defects(s))
    return s


def _repair_casing_defects(text: str) -> str:
    """Repair Title-Case eruptions and lowercase sentence starts safely outside sentinels.

    FLU-4 hardened: NEVER lowercases multi-word Proper Noun organization/institution names
    preceding `(ACRONYM)` or `(⟦TERM_NNN⟧)` (e.g., `American Type Culture Collection (ATCC)`),
    nor standalone keyword lists (`Index Terms—...`, `Keywords:...`).
    """
    sents = split_sentences(text, latex_aware=False)
    if not sents:
        return text

    fixed_sents: list[str] = []
    for raw_sent in sents:
        sent = raw_sent.strip()
        if not sent:
            continue
        # Never touch inline `Index Terms—...` or `Keywords:...` sentences!
        if re.match(r"^(?:Index\s+Terms\s*—|Keywords\s*:)", sent, re.IGNORECASE):
            fixed_sents.append(sent)
            continue

        if re.match(r"^[a-z]{2,}\b", sent):
            prev = fixed_sents[-1] if fixed_sents else ""
            if not _SENTENCE_ABBREV_END_RE.search(prev):
                sent = sent[0].upper() + sent[1:]

        tokens = re.findall(r"⟦[A-Z]+_\d{3}⟧|\s+|[^\s⟦⟧]+", sent)
        word_positions = [
            idx for idx, t in enumerate(tokens)
            if not t.isspace() and not SENTINEL_RE.fullmatch(t) and re.search(r"[A-Za-z]", t)
        ]

        # Identify proper-noun expansion spans directly preceding `(⟦TERM_NNN⟧)` or `(ACRONYM)`
        protected_token_idxs: set[int] = set()
        for t_i, tok in enumerate(tokens):
            if tok == "(" and t_i + 1 < len(tokens):
                nxt = tokens[t_i + 1]
                if SENTINEL_RE.fullmatch(nxt) or re.fullmatch(r"[A-Z]{2,}[0-9]*\)?", nxt):
                    # Walk backward over up to 6 Title-Case words immediately preceding `(`
                    j = t_i - 1
                    steps = 0
                    while j >= 0 and steps < 14:
                        tj = tokens[j]
                        if tj.isspace():
                            j -= 1
                            steps += 1
                            continue
                        core_j = tj.strip(".,;:!?\"'")
                        if re.fullmatch(r"[A-Z][a-z]{1,}", core_j) or core_j.lower() in {"of", "for", "and", "the", "in", "on"}:
                            protected_token_idxs.add(j)
                            j -= 1
                            steps += 1
                            continue
                        break
            elif re.match(r"^\((?:⟦TERM_\d{3}⟧|[A-Z]{2,}[0-9]*)\)?[.,;:]?$", tok):
                j = t_i - 1
                steps = 0
                while j >= 0 and steps < 14:
                    tj = tokens[j]
                    if tj.isspace():
                        j -= 1
                        steps += 1
                        continue
                    core_j = tj.strip(".,;:!?\"'")
                    if re.fullmatch(r"[A-Z][a-z]{1,}", core_j) or core_j.lower() in {"of", "for", "and", "the", "in", "on"}:
                        protected_token_idxs.add(j)
                        j -= 1
                        steps += 1
                        continue
                    break

        if len(word_positions) >= 3:
            tc_indices: list[int] = []
            stop_tc_indices: list[int] = []
            max_consec_tc = 0
            cur_consec = 0
            for w_rank, tok_idx in enumerate(word_positions):
                if w_rank == 0:
                    continue
                if tok_idx in protected_token_idxs:
                    cur_consec = 0
                    continue
                core = tokens[tok_idx].strip(".,;:!?()\"'")
                if re.fullmatch(r"[A-Z][a-z]{2,}", core):
                    tc_indices.append(tok_idx)
                    cur_consec += 1
                    if cur_consec > max_consec_tc:
                        max_consec_tc = cur_consec
                    if core in _TITLECASE_COMMON_WORDS:
                        stop_tc_indices.append(tok_idx)
                else:
                    cur_consec = 0
            # Trigger Title-Case repair ONLY on genuine Walter eruptions:
            # >=1 capitalized function/stopword alongside >=2 caps, OR >=6 consecutive non-org caps!
            if (len(stop_tc_indices) >= 1 and len(tc_indices) >= 2) or max_consec_tc >= 6:
                for tok_idx in tc_indices:
                    tok = tokens[tok_idx]
                    m_word = re.match(r"^([^A-Za-z]*)([A-Z][a-z]{2,})([^A-Za-z]*)$", tok)
                    if not m_word:
                        continue
                    pre, word, post = m_word.groups()
                    if word in {"Phase", "Stage", "Table", "Figure", "Section", "Algorithm", "Model", "Method", "Type"}:
                        continue
                    if word in _TITLECASE_COMMON_WORDS or max_consec_tc >= 6 or len(stop_tc_indices) >= 1:
                        tokens[tok_idx] = pre + word.lower() + post
            sent = "".join(tokens)

        def _fix_internal_lower(m: re.Match[str]) -> str:
            before, word = m.group(1), m.group(2)
            if _SENTENCE_ABBREV_END_RE.search(before):
                return m.group(0)
            return before + " " + word[0].upper() + word[1:]

        sent = re.sub(r"([^\s]{2,}[.!?])\s+([a-z]{2,}\b)", _fix_internal_lower, sent)
        fixed_sents.append(sent)

    return " ".join(fixed_sents)


# ---------------------------------------------------------------------------
# OP-1: Analytic Noun-Stack, Possessive & Modifier Unpacking
# ---------------------------------------------------------------------------

def _prep_echoes_nearby(text: str, start: int, end: int, prep: str, window_words: int = 6) -> bool:
    """Return True if `prep` already occurs within `window_words` before `start` or after `end` (FLU-5)."""
    p_low = prep.lower()
    left_w = [w.lower() for w in re.findall(r"[A-Za-z]+", text[:start])[-window_words:]]
    right_w = [w.lower() for w in re.findall(r"[A-Za-z]+", text[end:])[:window_words]]
    return (p_low in left_w) or (p_low in right_w)


def _op1_analytic_unpack_sentence(
    sent: str,
    profile: DecompressionProfile,
    variant_idx: int = 0,
) -> str:
    """Unpack dense pre-nominal chains & possessives into analytic prepositional phrases (FLU-1/FLU-5 hardened)."""
    if not profile.enable_noun_unpack:
        return sent
    if re.match(r"^(?:Index\s+Terms\s*—|Keywords\s*:)", sent.strip(), re.IGNORECASE):
        return sent

    s = sent
    edits = 0
    cap = profile.max_unpacks_per_sentence + (1 if variant_idx == 2 else 0)

    # 1. Possessive-to-analytic conversion (`the <mod?> <noun>'s <adj?> <head>` -> `the <adj?> <head> of the <mod?> <noun>`)
    def _unpack_possessive(txt: str) -> str:
        nonlocal edits
        pat_det = re.compile(
            r"(?<![A-Za-z0-9_\-])(the|our|their|this)\s+([a-z][a-z\-]{2,}(?:\s+[a-z][a-z\-]{2,})?)'s\s+"
            r"([a-z][a-z\-]{2,}(?:\s+[a-z][a-z\-]{2,})?)(?![A-Za-z0-9_\-])",
            re.IGNORECASE,
        )
        _bad_heads = {"is", "are", "was", "were", "has", "have", "had", "can", "will", "not", "been", "being"}

        def _repl_det(m: re.Match[str]) -> str:
            nonlocal edits
            if edits >= cap:
                return m.group(0)
            if re.match(r"^\s*of\b", txt[m.end():], re.IGNORECASE):
                return m.group(0)
            det, owner, head = m.group(1), m.group(2), m.group(3)
            head_words = head.lower().split()
            if any(hw in _bad_heads for hw in head_words):
                return m.group(0)
            if head_words[-1].endswith("ly") or head_words[-1] in {"in", "on", "at", "for", "with", "from", "by", "to", "as"}:
                return m.group(0)
            edits += 1
            lead_the = "The" if det[0].isupper() else "the"
            return f"{lead_the} {head} of {det.lower()} {owner}"

        out = pat_det.sub(_repl_det, txt)

        # Pattern B: Mid-sentence sentinel possessive `⟦TERM_001⟧'s <mod?> <head>` -> `the <mod?> <head> of ⟦TERM_001⟧`
        # NEVER convert sentence-initial `⟦TERM_001⟧'s` (keeps domain opener!) AND skip hyphenated `-driven/-based` heads (FLU-5)!
        pat_sent_poss = re.compile(
            r"([ \t]+)(⟦(?:TERM|CODE)_\d{3}⟧)'s\s+"
            r"([a-z][a-z\-]{2,}(?:\s+[a-z][a-z\-]{2,}){0,2})(?![A-Za-z0-9_\-])"
        )

        def _repl_sent_poss(m: re.Match[str]) -> str:
            nonlocal edits
            if edits >= cap:
                return m.group(0)
            if re.match(r"^\s*of\b", out[m.end():], re.IGNORECASE):
                return m.group(0)
            pre, tok, head = m.group(1), m.group(2), m.group(3)
            before_m = out[: m.start()].rstrip()
            if not before_m or before_m[-1] in ".!?":
                return m.group(0)
            if re.search(r"-(?:driven|based|oriented|guided|aware|balanced)\b", head):
                return m.group(0)
            head_words = head.lower().split()
            if any(hw in _bad_heads for hw in head_words):
                return m.group(0)
            if len(head_words) >= 2 and head_words[-1] not in _HEAD_NOUN_PREP and head_words[-1] not in {
                "mechanism", "mechanisms", "method", "methods", "framework", "system", "model",
                "output", "outputs", "design", "architecture", "algorithm", "approach", "score",
                "scores", "error", "errors", "accuracy", "performance", "latency", "throughput",
            }:
                return m.group(0)
            edits += 1
            return f"{pre}the {head} of {tok}"

        return pat_sent_poss.sub(_repl_sent_poss, out)

    s = _safe_step(s, _unpack_possessive(s))

    # 2. V3.1 OP-1b General Non-Protected Hyphen-Compound Unwinder (FLU-1 & FLU-5 hardened: ZERO backtracking split!)
    def _unpack_hyphen_suffixes(seg: str) -> str:
        nonlocal edits
        suf_map = {
            "driven": "driven by",
            "based": "based on",
            "oriented": "oriented toward",
            "guided": "guided by",
            "balanced": "balanced by",
            "authenticated": "authenticated by",
            "relevant": "relevant to",
            "related": "related to",
            "specific": "specific to",
            "dependent": "dependent on",
            "conditioned": "conditioned on",
            "scaled": "scaled by",
            "weighted": "weighted by",
            "limited": "limited by",
            "bounded": "bounded by",
            "constrained": "constrained by",
            "gated": "gated by",
            "controlled": "controlled by",
            "indexed": "indexed by",
            "aligned": "aligned with",
            "coupled": "coupled with",
            "matched": "matched to",
            "triggered": "triggered by",
            "normalized": "normalized by",
            "calibrated": "calibrated to",
            "optimized": "optimized for",
            "shaped": "shaped by",
            "induced": "induced by",
            "assisted": "assisted by",
            "informed": "informed by",
            "aware": "aware of",
            "free": "without",
        }
        # Relative-clause `-ing` compound heads (agreement-aware: `trace-preserving maps` -> `maps that preserve trace`)
        ing_rel_map = {
            "preserving": ("preserves", "preserve"),
            "reducing": ("reduces", "reduce"),
            "avoiding": ("avoids", "avoid"),
            "limiting": ("limits", "limit"),
            "mitigating": ("mitigates", "mitigate"),
            "bounding": ("bounds", "bound"),
        }
        all_sufs = "|".join(sorted(set(suf_map.keys()) | set(ing_rel_map.keys()), key=len, reverse=True))
        # Match lowercase or Title-case initial stem (never ALL-CAPS or mixed-case symbols like RT-qPCR)
        pat = re.compile(
            rf"(?<![A-Za-z0-9_\-])([A-Za-z][a-z]{{2,}})-({all_sufs})\s+"
            r"([a-z]{4,}(?:\s+[a-z]{4,})?)(?![A-Za-z0-9_\-])"
        )
        # Non-noun verbs/auxiliaries/function words that must never be treated as the modified noun
        _non_nouns = {
            "is", "are", "was", "were", "have", "has", "had", "will", "would", "could",
            "should", "must", "that", "which", "when", "where", "while", "with", "from",
            "into", "onto", "over", "under", "than", "then", "also", "only", "very",
            "more", "most", "less", "both", "each", "been", "being", "they", "them",
        }

        def _repl_suf(m: re.Match[str]) -> str:
            nonlocal edits
            if edits >= cap:
                return m.group(0)
            stem_raw, suf, noun = m.group(1), m.group(2), m.group(3)
            stem_low = stem_raw.lower()
            comp_low = f"{stem_low}-{suf}"
            if comp_low in _PROTECTED_TECH_COMPOUNDS or stem_low in _PROTECTED_HYPHEN_PREFIXES:
                return m.group(0)
            n_words = noun.split()
            if n_words[0] in _non_nouns:
                return m.group(0)
            was_cap = stem_raw[0].isupper()

            if suf == "free":
                free_nouns = {
                    "controls", "control", "models", "model", "baselines", "baseline",
                    "splits", "split", "estimates", "estimate", "checks", "check",
                    "methods", "method", "pipelines", "pipeline", "features", "signals",
                    "metrics", "tests", "layers", "circuits", "benchmarks", "variants",
                }
                first_n = n_words[0]
                if first_n not in free_nouns:
                    return m.group(0)
                if len(n_words) == 2 and n_words[1] not in free_nouns:
                    noun = first_n
                    tail = " " + n_words[1]
                    check_after = n_words[1] + seg[m.end():]
                else:
                    tail = ""
                    check_after = seg[m.end():]
                if re.match(r"^\s*(?:of|by|on|to|in|for|without)\b", check_after, re.IGNORECASE):
                    return m.group(0)
                edits += 1
                head_out = _capitalize_clause_start(noun) if was_cap else noun
                return f"{head_out} without {stem_low}{tail}"

            after_seg = seg[m.end():]
            compound_heads = {
                "regression", "mechanism", "mechanisms", "conditions", "optimization",
                "models", "model", "methods", "method", "checks", "workflows", "workflow",
                "pipelines", "pipeline", "strategies", "strategy", "features", "metrics",
                "layer", "layers", "system", "systems", "framework", "policy", "policies",
                "protocol", "protocols", "approach", "analysis", "arbitration", "stalls",
                "stall", "schedules", "schedule", "scheduling", "routing", "layouts",
                "layout", "updates", "update", "estimates", "estimate", "scores", "score",
                "transfers", "loops", "resets", "delays", "maps", "channels", "circuits",
                "compilation", "preparation", "execution", "allocation", "controls",
            }
            if len(n_words) == 2 and n_words[1] not in _HEAD_NOUN_PREP and n_words[1] not in compound_heads and n_words[1] not in _COUNTABLE_SINGULAR_NOUNS:
                noun = n_words[0]
                tail = " " + n_words[1]
                check_after = n_words[1] + after_seg
            else:
                tail = ""
                check_after = after_seg
            # Never split away from a following `of`/`by`/`on`/`to`/`in`/`for` or a 3rd head noun!
            if re.match(r"^\s*(?:of|by|on|to|in|for)\b", check_after, re.IGNORECASE):
                return m.group(0)
            if not tail and re.match(r"^\s+[a-z]{4,}\b", after_seg):
                nxt_w = re.match(r"^\s+([a-z]{4,})\b", after_seg).group(1)
                if nxt_w in compound_heads or nxt_w in _HEAD_NOUN_PREP:
                    return m.group(0)
            head_out = _capitalize_clause_start(noun) if was_cap else noun
            if suf in ing_rel_map:
                v_sg, v_pl = ing_rel_map[suf]
                verb = v_pl if _is_plural_np(noun) else v_sg
                edits += 1
                return f"{head_out} that {verb} {stem_low}{tail}"
            edits += 1
            return f"{head_out} {suf_map[suf]} {stem_low}{tail}"

        out = pat.sub(_repl_suf, seg)

        # Secondary V3.1 OP-1b ad-hoc non-protected modifier-stack unwindings
        if edits < cap and profile.strength in ("balanced", "enhanced", "maximum"):
            adhoc_hyphen_subs: list[tuple[re.Pattern[str], str]] = [
                (re.compile(rf"{_L}(fixed-site)\s+(compilation|routing|mapping|execution|placement){_R}", re.IGNORECASE), r"\2 at fixed sites"),
                (re.compile(rf"{_L}(free-layout)\s+(state\s+preparation|preparation|compilation|routing|execution){_R}", re.IGNORECASE), r"\2 with a free layout"),
                (re.compile(rf"{_L}(mixed-workload)\s+(scheduling|benchmarks|runs|execution|batches|queues){_R}", re.IGNORECASE), r"\2 for mixed workloads"),
                (re.compile(rf"{_L}(dual-layer)\s+(architecture|design|mitigation|framework|structure|scheme|control){_R}", re.IGNORECASE), r"\2 with two layers"),
                (re.compile(rf"{_L}(single-batch)\s+(isolations|runs|trials|measurements|audits|evaluations){_R}", re.IGNORECASE), r"\2 within a single batch"),
                (re.compile(rf"{_L}(dirty-state)\s+(resets|mitigation|preparation|circuits|initialization){_R}", re.IGNORECASE), r"\2 from dirty states"),
            ]
            for h_pat, h_repl in adhoc_hyphen_subs:
                if edits >= cap:
                    break
                m_h = h_pat.search(out)
                if not m_h:
                    continue
                if m_h.group(1).lower() in _PROTECTED_TECH_COMPOUNDS:
                    continue
                repl_str = h_pat.sub(h_repl, m_h.group(0), count=1)
                if m_h.group(0)[0].isupper():
                    repl_str = _capitalize_clause_start(repl_str)
                out = out[: m_h.start()] + repl_str + out[m_h.end():]
                edits += 1
        return out

    s = _safe_step(s, _apply_outside_sentinels(s, _unpack_hyphen_suffixes))

    # Light strength stops after possessives + participial hyphen unpacking
    if profile.strength == "light":
        return _fix_indefinite_articles(s)

    # 3. Curated verified academic NP unpackings (FLU-1 hyphen-safe + FLU-5 anti-echo + bound-modifier guard!)
    def _unpack_curated(seg: str) -> str:
        nonlocal edits
        out = seg
        for idx_p, (pat, repl) in enumerate(_CURATED_NP_UNPACKS):
            if edits >= cap:
                break
            if variant_idx == 1 and idx_p >= 3 and (idx_p % 5 == 0) and profile.strength != "maximum":
                continue
            m = pat.search(out)
            if not m:
                continue
            # Belt-and-suspenders FLU-1 hyphen guard
            if (m.start() > 0 and out[m.start() - 1] == "-") or (m.end() < len(out) and out[m.end()] == "-"):
                continue
            after_seg = out[m.end():].lstrip()
            if re.match(r"^(?:of|in|for|on)\b", after_seg, re.IGNORECASE):
                continue
            # Avoid stranding a bound left modifier (`classical`, `operating-system`, `Type 3`)
            prev_toks = re.findall(r"[A-Za-z0-9\-]+", out[: m.start()])
            if prev_toks and prev_toks[-1].lower() in _BOUND_LEFT_MODIFIERS:
                continue
            if len(prev_toks) >= 2 and prev_toks[-2].lower() in {"type", "phase", "stage"} and prev_toks[-1].isdigit():
                continue

            # FLU-5 anti-preposition-echo check: rotate preposition or skip if it echoes nearby!
            chosen_repl = repl
            m_prep = re.search(r"\b(across|in|for|of|on|from)\b", chosen_repl)
            if m_prep:
                prep_used = m_prep.group(1)
                if _prep_echoes_nearby(out, m.start(), m.end(), prep_used, window_words=6):
                    rotated = None
                    for alt_p in _PREP_ROTATIONS.get(prep_used, ()):
                        if not _prep_echoes_nearby(out, m.start(), m.end(), alt_p, window_words=6):
                            rotated = chosen_repl[: m_prep.start()] + alt_p + chosen_repl[m_prep.end():]
                            break
                    if rotated is None:
                        continue
                    chosen_repl = rotated

            matched = m.group(0)
            rep_txt = _match_case(matched, chosen_repl) if matched[0].isupper() else chosen_repl
            out = out[: m.start()] + rep_txt + out[m.end():]
            edits += 1
        return out

    s = _safe_step(s, _apply_outside_sentinels(s, _unpack_curated))

    # 4. General nominal-modifier + head-noun unpacking (FLU-1 strict non-hyphen boundaries + FLU-5 anti-echo!)
    if edits < cap:
        def _unpack_general_np(seg: str) -> str:
            nonlocal edits
            pat = re.compile(r"(?<![A-Za-z0-9_\-])([a-z]{3,}(?:-[a-z]{2,})?)\s+([a-z]{4,})(?![A-Za-z0-9_\-])")

            def _repl_np(m: re.Match[str]) -> str:
                nonlocal edits
                if edits >= cap:
                    return m.group(0)
                if (m.start() > 0 and seg[m.start() - 1] == "-") or (m.end() < len(seg) and seg[m.end()] == "-"):
                    return m.group(0)
                mod, head = m.group(1), m.group(2)
                # Never post-pose a hyphenated attributive compound (`heart-failure status` -> NOT `status of heart-failure`, FLU-1!)
                if "-" in mod or "-" in head:
                    return m.group(0)
                if mod not in _NOMINAL_MODIFIERS or head not in _HEAD_NOUN_PREP:
                    return m.group(0)
                # Never unpack `kernel code` (FLU-2) or protected compounds!
                if (mod == "kernel" and head == "code") or f"{mod}-{head}" in _PROTECTED_TECH_COMPOUNDS:
                    return m.group(0)
                # Ensure not followed immediately by another preposition or another head noun
                after_s = seg[m.end():].lstrip()
                if re.match(r"^(?:of|in|for|on|at|to|by|from|across)\b", after_s, re.IGNORECASE):
                    return m.group(0)
                if re.match(r"^[a-z]{4,}\b", after_s):
                    nxt_w = re.match(r"^([a-z]{4,})\b", after_s).group(1)
                    if nxt_w in _HEAD_NOUN_PREP:
                        return m.group(0)
                # Guard bound left modifiers (`classical`, `operating-system`, `Type 3`)
                before_toks = re.findall(r"[A-Za-z0-9\-]+", seg[: m.start()])
                if before_toks and before_toks[-1].lower() in _BOUND_LEFT_MODIFIERS:
                    return m.group(0)
                if len(before_toks) >= 2 and before_toks[-2].lower() in {"type", "phase", "stage"} and before_toks[-1].isdigit():
                    return m.group(0)
                prep = _HEAD_NOUN_PREP[head]
                if _prep_echoes_nearby(seg, m.start(), m.end(), prep, window_words=6):
                    return m.group(0)
                if before_toks and before_toks[-1].lower() in {"of", "for", "in", "on"}:
                    return m.group(0)
                if len(before_toks) >= 2 and before_toks[-2].lower() in {"of", "for", "in", "on"} and before_toks[-1].lower() in {"the", "a", "an"}:
                    return m.group(0)
                if mod in _PLURAL_MOD_MAP:
                    mod_out = _PLURAL_MOD_MAP[mod]
                elif mod in _SINGULAR_THE_MODS:
                    mod_out = f"the {mod}"
                else:
                    mod_out = mod
                edits += 1
                return f"{head} {prep} {mod_out}"

            return pat.sub(_repl_np, seg)

        s = _safe_step(s, _apply_outside_sentinels(s, _unpack_general_np))

    # 4b. Safe relative-clause expansion for dense telegraphic participial modifiers (`batch spanning X` -> `batch that spanned X`, FLU-5 / P06!)
    if variant_idx in (1, 2) and profile.strength in ("enhanced", "maximum"):
        def _expand_participle_rel(seg: str) -> str:
            out = re.sub(
                r"\b(batch|cohort|study|dataset|pipeline|workflow|gateway|evaluation|sweep|analysis|audit)\s+spanning\b",
                r"\1 that spanned",
                seg,
            )
            out = re.sub(
                r"\b(batch|cohort|study|dataset|pipeline|workflow|gateway|evaluation|sweep|analysis|audit)\s+covering\b",
                r"\1 that covered",
                out,
            )
            out = re.sub(
                r"\bin\s+calibrated\s+simulation\b",
                "within a calibrated simulation",
                out,
            )
            return out

        s = _safe_step(s, _apply_outside_sentinels(s, _expand_participle_rel))

    # 5. Analytic connective, academic verb & preposition diversification (adds function words + cuts 3g-Jaccard cleanly)
    def _diversify_connectives(seg: str) -> str:
        out = seg
        subs: list[tuple[str, str]]
        if variant_idx == 0:
            subs = [
                (r"\bconsistent\s+with\b", "in line with"),
                (r"\bmade\s+up\s+of\b", "composed of"),
                (r"\balong\s+with\b", "together with"),
                (r"\bsuch\s+that\s+it\b", "so that it"),
                (r"\bbased\s+upon\b", "based on"),
                (r"\bcompared\s+to\b", "relative to"),
                (r"\bin\s+addition\s+to\b", "as well as"),
                (r"\bconsisting\s+of\b", "containing"),
                (r"\btrained\s+using\b", "trained with"),
                (r"\bmeasured\s+using\b", "measured with"),
                (r"\bvalidated\s+successfully\s+in\b", "successfully validated across"),
                (r"\bstays\s+strictly\b", "remains strictly"),
                (r"\bachieved\s+an\s+accuracy\s+of\b", "reached an accuracy of"),
                (r"\bachieved\s+an\s+average\b", "reached an average"),
                (r"\bprovide\s+evidence\s+supporting\b", "offer evidence supporting"),
                (r"\boffering\s+a\s+mechanistic\b", "providing a mechanistic"),
            ]
        elif variant_idx == 1:
            subs = [
                (r"\bconsistent\s+with\b", "in agreement with"),
                (r"\brelative\s+to\b", "compared with"),
                (r"\bcompared\s+to\b", "compared with"),
                (r"\balong\s+with\b", "paired with"),
                (r"\bmade\s+up\s+of\b", "built from"),
                (r"\bsuch\s+that\s+it\b", "so it"),
                (r"\bbased\s+upon\b", "drawn from"),
                (r"\busing\s+a\b", "through a"),
                (r"\busing\s+an\b", "through an"),
                (r"\bacross\s+all\b", "throughout all"),
                (r"\bacross\s+every\b", "in each"),
                (r"\bconsisting\s+of\b", "comprising"),
                (r"\btrained\s+using\b", "trained through"),
                (r"\bmeasured\s+using\b", "measured through"),
                (r"\bwere\s+used\s+to\s+derive\b", "were applied to derive"),
                (r"\bwas\s+confirmed\s+in\b", "was verified across"),
                (r"\bwas\s+further\s+validated\b", "was also validated"),
                (r"\bwas\s+supplemented\s+with\b", "was complemented by"),
                (r"\bvalidated\s+successfully\s+in\b", "successfully validated in"),
                (r"\bstays\s+strictly\b", "remains strictly"),
                (r"\bto\s+measure\s+how\b", "to quantify how"),
                (r"\bwhen\s+testing\s+against\b", "when evaluated on"),
                (r"\bachieved\s+an\s+accuracy\s+of\b", "attained an accuracy of"),
                (r"\bachieved\s+an\s+average\b", "attained an average"),
                (r"\ban\s+additional\s+experiment\b", "a further experiment"),
                (r"\bmay\s+account\s+for\b", "can account for"),
                (r"\bprovide\s+evidence\s+supporting\b", "supply evidence supporting"),
                (r"\boffering\s+a\s+mechanistic\b", "giving a mechanistic"),
            ]
        else:
            subs = [
                (r"\bconsistent\s+with\b", "in line with"),
                (r"\brelative\s+to\b", "when compared with"),
                (r"\bcompared\s+to\b", "when compared with"),
                (r"\balong\s+with\b", "combined with"),
                (r"\bmade\s+up\s+of\b", "composed of"),
                (r"\bbased\s+upon\b", "grounded in"),
                (r"\busing\s+the\b", "with the"),
                (r"\busing\s+a\b", "with a"),
                (r"\bacross\s+all\b", "across each of the"),
                (r"\bacross\s+every\b", "across each"),
                (r"\bin\s+addition\s+to\b", "alongside"),
                (r"\bconsisting\s+of\b", "containing"),
                (r"\btrained\s+using\b", "trained with"),
                (r"\bmeasured\s+using\b", "measured with"),
                (r"\bwere\s+used\s+to\s+derive\b", "served to derive"),
                (r"\bwas\s+confirmed\s+in\b", "was verified in"),
                (r"\bwas\s+further\s+validated\b", "received further validation"),
                (r"\bwas\s+supplemented\s+with\b", "was paired with"),
                (r"\bvalidated\s+successfully\s+in\b", "successfully validated across"),
                (r"\bstays\s+strictly\b", "remains strictly"),
                (r"\bto\s+measure\s+how\b", "to evaluate how"),
                (r"\bwhen\s+testing\s+against\b", "during testing on"),
                (r"\bachieved\s+an\s+accuracy\s+of\b", "reached an accuracy of"),
                (r"\bachieved\s+an\s+average\b", "reached an average"),
                (r"\ban\s+additional\s+experiment\b", "a further experiment"),
                (r"\bmay\s+account\s+for\b", "can explain"),
                (r"\bprovide\s+evidence\s+supporting\b", "offer evidence for"),
                (r"\boffering\s+a\s+mechanistic\b", "providing a mechanistic"),
            ]
        for pat_s, rep_s in subs:
            out = re.sub(
                pat_s,
                lambda m, _r=rep_s: _match_case(m.group(0), _r) if m.group(0)[0].isupper() else _r,
                out,
                flags=re.IGNORECASE,
            )
        return out

    s = _safe_step(s, _apply_outside_sentinels(s, _diversify_connectives))
    return _safe_step(s, _fix_indefinite_articles(s))


# ---------------------------------------------------------------------------
# V3.1 OP-1b Offline Definite-Article Restorer & FLU-6 Guard
# ---------------------------------------------------------------------------

def _flu6_guard_articles(text: str) -> str:
    """FLU-6 Guard: guarantee ZERO doubled/conflicting determiners or broken sentinel determiners."""
    def _clean_seg(seg: str) -> str:
        # Collapse accidental double articles (`the the`, `a the`, `the a`, `an the`, `the an`, `a a`, `an an`)
        out = re.sub(
            r"\b(the|a|an)\s+(?:the|a|an)\b",
            lambda m: m.group(1),
            seg,
            flags=re.IGNORECASE,
        )
        # Collapse `this/that/these/those/each/every/our/their/its/any/some/no/such/another/both + the/a/an`
        out = re.sub(
            r"\b(this|that|these|those|each|every|our|their|its|his|her|my|your|any|some|no|such|another|both)\s+(?:the|a|an)\b",
            r"\1",
            out,
            flags=re.IGNORECASE,
        )
        # Collapse `the/a/an + this/that/these/those/each/every/our/their/its/another`
        out = re.sub(
            r"\b(?:the|a|an)\s+(this|that|these|those|each|every|our|their|its|his|her|my|your|another)\b",
            r"\1",
            out,
            flags=re.IGNORECASE,
        )
        return out

    out = _apply_outside_sentinels(text, _clean_seg)
    return _safe_step(text, _fix_indefinite_articles(out))


def _op1b_restore_articles_sentence(
    sent: str,
    profile: DecompressionProfile,
    sentinel_map: dict[str, str] | None = None,
    variant_idx: int = 0,
) -> str:
    """V3.1 OP-1b offline bare-singular-NP definite-article restorer (FLU-6 & sentinel-safe).

    Restores natural `the` before bare singular countable academic head nouns in:
      1. Prepositional phrases (`under fixed calibration budget` -> `under the fixed calibration budget`)
      2. Sentence-initial bare singular NPs (`Arbitration conditioned on calibration ...` -> `The arbitration conditioned on calibration ...`)
    Never inserts double determiners, never alters text inside `⟦...⟧` sentinels, and never inserts `the ⟦MATH/NUM/CITE/REF⟧`.
    """
    if not profile.enable_article_restore:
        return sent
    s = sent.strip()
    if not s or re.match(r"^(?:Index\s+Terms\s*—|Keywords\s*:)", s, re.IGNORECASE):
        return sent

    max_insertions = 3 if profile.strength == "balanced" else (6 if profile.strength == "maximum" else 5)
    inserted = 0

    # 1. Preposition + optional 0-2 safe prenominal modifiers (incl. protected hyphenated adjectives) + strictly countable singular head noun
    #    Match preposition + lookahead tokens cleanly in Python (avoids greedy swallowing of trailing prepositions!)
    prep_only_pat = re.compile(
        r"(?<![A-Za-z0-9_\-])(in|on|at|for|by|under|within|across|via|through|from|into|of|with|during|after|before|against|toward)([ \t]+)",
        re.IGNORECASE,
    )
    _tok_seq_re = re.compile(r"^([a-z]{2,}(?:-[a-z]{2,})?(?:[ \t]+[a-z]{2,}(?:-[a-z]{2,})?){0,2})")
    _valid_right_follow = re.compile(
        r"^(?:\s*[,.;:\)\]]|\s+(?:of|in|on|for|with|by|from|to|at|across|under|within|during|before|after|via|through|"
        r"that|which|where|when|while|whereas|because|although|though|since|once|if|unless|until|so|and|or|yet|but|"
        r"is|are|was|were|has|have|had|can|could|may|might|must|will|would|should|"
        r"conditioned|scaled|driven|based|guided|bounded|limited|constrained|weighted|triggered|aligned|coupled|normalized|calibrated|optimized)\b)",
        re.IGNORECASE,
    )

    def _is_safe_mod(mw: str) -> bool:
        return (mw in _SAFE_PRENOMINAL_MODS) or (mw in _PROTECTED_TECH_COMPOUNDS)

    def _restore_prep_np(seg: str) -> str:
        nonlocal inserted
        out_parts: list[str] = []
        last = 0
        for m in prep_only_pat.finditer(seg):
            if inserted >= max_insertions:
                break
            if m.start() < last:
                continue
            if m.start() > 0 and seg[m.start() - 1] == "-":
                continue
            prep_raw, sp_raw = m.group(1), m.group(2)
            prep_low = prep_raw.lower()
            rem = seg[m.end():]
            if not rem or rem.startswith("⟦") or rem[0].isupper():
                continue
            m_seq = _tok_seq_re.match(rem)
            if not m_seq:
                continue
            cand_words = m_seq.group(1).split()
            if not cand_words or cand_words[0] in _DETERMINER_OR_QUANTIFIER_WORDS:
                continue
            # Try candidate NP spans of length 3, 2, 1 (longest valid countable-head span wins)
            chosen_end: int | None = None
            chosen_words: list[str] | None = None
            # Compute character end offsets for prefixes of 1..len(cand_words)
            tok_matches = list(re.finditer(r"[a-z]{2,}(?:-[a-z]{2,})?", m_seq.group(1)))
            for k in range(len(tok_matches), 0, -1):
                sub_words = [tm.group(0) for tm in tok_matches[:k]]
                end_in_rem = tok_matches[k - 1].end()
                after_sub = rem[end_in_rem:]
                if after_sub.startswith(("-", "⟦")) or re.match(r"^\s+⟦", after_sub):
                    continue
                if (prep_low, sub_words[0]) in _FIXED_PREP_NOUN_IDIOMS or (prep_low, sub_words[-1]) in _FIXED_PREP_NOUN_IDIOMS:
                    continue
                head = sub_words[-1]
                mods = sub_words[:-1]
                if head not in _COUNTABLE_SINGULAR_NOUNS:
                    continue
                if any(not _is_safe_mod(mw) for mw in mods):
                    continue
                if not _valid_right_follow.match(after_sub):
                    continue
                if len(sub_words) == 1 and prep_low == "by" and head in {"batch", "circuit", "sample", "cohort", "step", "stage", "phase"}:
                    continue
                chosen_end = m.end() + end_in_rem
                chosen_words = sub_words
                break
            if chosen_end is None or chosen_words is None:
                continue
            np_raw = seg[m.end():chosen_end]
            out_parts.append(seg[last : m.start()])
            out_parts.append(f"{prep_raw}{sp_raw}the {np_raw}")
            last = chosen_end
            inserted += 1
        out_parts.append(seg[last:])
        return "".join(out_parts)

    s = _safe_step(s, _apply_outside_sentinels(s, _restore_prep_np))

    # 2. Sentence-initial (or post-comma main-clause) bare singular countable NP
    #    `Arbitration conditioned on ...` -> `The arbitration conditioned on ...`
    #    `Baseline controller preserves ...` -> `The baseline controller preserves ...`
    if inserted < max_insertions and not s.startswith("⟦"):
        m_init = re.match(
            r"^([A-Z][a-z]{2,}(?:\s+[a-z]{3,}){0,2}?)\s+"
            r"(is|was|has|can|may|will|should|must|shows|reduces|improves|increases|keeps|limits|tracks|routes|bounds|"
            r"requires|produces|achieves|reaches|maintains|preserves|confirms|establishes|supports|handles|avoids|prevents|"
            r"cuts|holds|remains|stays|falls|rises|drops|grows|depends|relies|operates|runs|performs|varies|differs|"
            r"exceeds|matches|follows|protects|degrades|shortens|lengthens|incurs|yields|delivers|triggers|controls|governs|"
            r"conditioned|scaled|driven|based|guided|bounded|limited|constrained|weighted|that|which|of|for|in|on|across|under|within)\b(.*)$",
            s,
        )
        if m_init:
            lead_np, follow_w, rest_s = m_init.groups()
            np_toks = lead_np.split()
            first_low = np_toks[0].lower()
            head_low = np_toks[-1].lower()
            mods_low = [w.lower() for w in np_toks[:-1]]
            skip_proper = {
                "Phase", "Stage", "Table", "Figure", "Section", "Equation", "Algorithm",
                "Model", "Method", "Group", "Cohort", "Type", "Silent", "Baseline",
            }
            is_label_num = bool(re.match(r"^(?:Phase|Stage|Table|Figure|Section|Type|Group|Model)\b", lead_np)) and len(np_toks) == 1
            if (
                not is_label_num
                and first_low not in _DETERMINER_OR_QUANTIFIER_WORDS
                and first_low not in {"in", "on", "at", "for", "by", "under", "within", "across", "from", "into", "with", "without", "during", "after", "before", "while", "whereas", "although", "because", "when", "if", "since", "once", "only", "however", "therefore", "thus", "hence"}
                and head_low in _COUNTABLE_SINGULAR_NOUNS
                and all(_is_safe_mod(mw) for mw in mods_low)
                and (np_toks[0] not in skip_proper or len(np_toks) >= 2)
                and not lead_np.startswith("Silent shadow")
            ):
                lowered_np = _lowercase_clause_start(lead_np, sentinel_map)
                cand = f"The {lowered_np} {follow_w}{rest_s}"
                s = _safe_step(s, cand)
                inserted += 1

    # 3. Mid-sentence clause-subject bare singular NP after `, ` (e.g., `Because ..., baseline controller preserves ...` -> `Because ..., the baseline controller preserves ...`)
    if inserted < max_insertions:
        m_mid_subj = re.compile(
            r"(,\s+)([a-z]{3,}(?:\s+[a-z]{3,}){0,2}?)\s+"
            r"(is|was|has|can|may|will|should|must|shows|reduces|improves|increases|keeps|limits|tracks|routes|bounds|"
            r"requires|produces|achieves|reaches|maintains|preserves|confirms|establishes|supports|handles|avoids|prevents|"
            r"cuts|holds|remains|stays|falls|rises|drops|grows|depends|relies|operates|runs|performs|protects|degrades|shortens|"
            r"conditioned|scaled|driven|based|guided|bounded|limited|constrained|weighted)\b"
        )

        def _restore_mid_subj(seg: str) -> str:
            nonlocal inserted
            def _repl_ms(m: re.Match[str]) -> str:
                nonlocal inserted
                if inserted >= max_insertions:
                    return m.group(0)
                comma_sp, np_txt, verb_w = m.group(1), m.group(2), m.group(3)
                toks = np_txt.split()
                if not toks or toks[0] in _DETERMINER_OR_QUANTIFIER_WORDS:
                    return m.group(0)
                if toks[0] in {"and", "or", "but", "yet", "so", "for", "nor", "while", "whereas", "which", "that", "who", "where", "when", "because", "although", "if", "since", "as", "then", "also", "still", "only"}:
                    return m.group(0)
                head = toks[-1]
                mods = toks[:-1]
                if head not in _COUNTABLE_SINGULAR_NOUNS or any(not _is_safe_mod(mw) for mw in mods):
                    return m.group(0)
                inserted += 1
                return f"{comma_sp}the {np_txt} {verb_w}"
            return m_mid_subj.sub(_repl_ms, seg, count=1)

        s = _safe_step(s, _apply_outside_sentinels(s, _restore_mid_subj))

    return _flu6_guard_articles(s)


# ---------------------------------------------------------------------------
# OP-2 / OP-5: Clause Fronting, De-Fronting, Antithesis & Tricolon Restructure
# ---------------------------------------------------------------------------

def _op2_antithesis_and_clauses(
    sent: str,
    profile: DecompressionProfile,
    sentinel_map: dict[str, str] | None = None,
    variant_idx: int = 0,
) -> str:
    """OP-2/OP-5: Eliminate antithesis spikes, reorder clauses safely, and restructure tricolons."""
    s = sent.strip()
    if not s:
        return s

    # Preserve terminal punctuation cleanly (including colon-introducing academic sentences!)
    term_punct = s[-1] if s[-1] in ".!?:" else ""
    body = s[:-1] if term_punct else s

    # 1. Antithesis decomposition (drops `anti_100w` -> 0.0!)
    if profile.enable_antithesis_decomp:
        # 1a. `<A>, whereas <B>` -> `While <B>, <A>` (if no dangling ref) OR `<A>. <B_cap>` OR `<A>, while <B>`
        m_wh = re.search(r",\s+whereas\s+", body, re.IGNORECASE)
        if m_wh and _has_balanced_delims(body[: m_wh.start()]) and _has_balanced_delims(body[m_wh.end():]):
            left = body[: m_wh.start()].strip()
            right = body[m_wh.end():].strip()
            if len(left.split()) >= 5 and len(right.split()) >= 5:
                first_r = re.match(r"^([A-Za-z]+)", right)
                r_dangling = bool(first_r and first_r.group(1).lower() in _DANGLING_REF_STARTS)
                # Prefer splitting into 2 clean sentences on variant 2 or long sentences (kills `whereas` AND boosts CV!)
                if (
                    (variant_idx == 2 or len(body.split()) >= profile.split_threshold_words)
                    and len(left.split()) >= 8
                    and len(right.split()) >= 7
                    and _has_finite_verb(left)
                    and _has_finite_verb(right)
                    and _safe_sentence_opener_ok(right, sentinel_map)
                ):
                    cand = f"{left}. {_capitalize_clause_start(right)}{term_punct}"
                    return _safe_step(s, cand)
                # Front `While <B>, <A>` on variant 1 when B has no dangling pronoun and no trailing cite
                if (
                    variant_idx == 1
                    and not r_dangling
                    and "⟦CITE_" not in right
                    and _has_finite_verb(right)
                    and _safe_sentence_opener_ok(right, sentinel_map)
                ):
                    cand = f"While {_lowercase_clause_start(right, sentinel_map)}, {_lowercase_clause_start(left, sentinel_map)}{term_punct}"
                    s = _safe_step(s, cand)
                    body = s[:-1] if term_punct and s.endswith(term_punct) else s
                else:
                    # Clean `, while ` replacement (does NOT trigger `ANTITHESIS_RE`!)
                    cand = f"{left}, while {right}{term_punct}"
                    s = _safe_step(s, cand)
                    body = s[:-1] if term_punct and s.endswith(term_punct) else s

        # 1b. `<A> rather than <B>` / `<A> instead of <B>` -> `<A>, not <B>` (or `without <V-ing>` for true gerunds!)
        _NON_GERUND_ING = frozenset({
            "operating", "training", "testing", "waiting", "sampling", "scaling", "routing",
            "clipping", "fitting", "staging", "streaming", "learning", "existing", "underlying",
            "remaining", "following", "preceding", "corresponding", "leading", "working",
            "running", "scoring", "floating", "bounding", "gating", "sweeping", "screening",
            "auditing", "monitoring", "computing", "processing", "clustering", "ranking",
        })

        def _clean_rather_instead(txt: str) -> str:
            # True gerund form only (never hyphenated compound modifiers like `operating-system`!)
            def _repl_gerund(m: re.Match[str]) -> str:
                verb_ing = m.group(1)
                if verb_ing.lower() in _NON_GERUND_ING:
                    return m.group(0)
                return f" without {verb_ing}"

            out = re.sub(
                r"\s+(?:instead\s+of|rather\s+than)\s+([a-z]{4,}ing)(?![A-Za-z0-9_\-])",
                _repl_gerund,
                txt,
                flags=re.IGNORECASE,
            )
            # NP form: `<A> rather than <B>` or `<A> instead of <B>` -> `<A>, not <B>`
            out = re.sub(
                r"(?<!,)\s+(?:rather\s+than|instead\s+of)\s+",
                ", not ",
                out,
                flags=re.IGNORECASE,
            )
            out = re.sub(
                r",\s+(?:rather\s+than|instead\s+of)\s+",
                ", not ",
                out,
                flags=re.IGNORECASE,
            )
            # `; however,` / `; whereas ` / `; while ` -> `. <Cap>`
            m_semi = re.search(r";\s*(?:however,\s*|whereas\s+|while\s+)", out, re.IGNORECASE)
            if m_semi and _has_balanced_delims(out[: m_semi.start()]):
                l_part = out[: m_semi.start()].strip()
                r_part = out[m_semi.end():].strip()
                if len(l_part.split()) >= 6 and len(r_part.split()) >= 6 and _safe_sentence_opener_ok(r_part, sentinel_map):
                    out = f"{l_part}. {_capitalize_clause_start(r_part)}"
            return out

        new_body = _apply_outside_sentinels(body, _clean_rather_instead)
        if new_body != body:
            s = _safe_step(s, new_body + term_punct)
            body = s[:-1] if term_punct and s.endswith(term_punct) else s

    # 1c. V3.1 OP-4b Symmetric Parallelism Demolition (`despite X-ing ... despite Y-ing`, `X without A..., and Y without C...`)
    if profile.enable_op4b_parallel_break:
        despite_hits = list(re.finditer(r"\bdespite\s+[a-z]{3,}ing\b", body, re.IGNORECASE))
        if len(despite_hits) >= 2:
            # Vary the second `despite <V-ing>` to `even while <V-ing>` (exact concessive polarity!)
            # and split at an intervening `, and ` if both halves have finite verbs!
            second_m = despite_hits[1]
            second_phrase = second_m.group(0)
            varied_second = re.sub(r"^despite\b", "even while", second_phrase, flags=re.IGNORECASE)
            cand_body = body[: second_m.start()] + varied_second + body[second_m.end():]
            m_mid_and = re.search(r",\s+and\s+", cand_body[despite_hits[0].end() : second_m.start()])
            if m_mid_and:
                split_at = despite_hits[0].end() + m_mid_and.start()
                split_end = despite_hits[0].end() + m_mid_and.end()
                l_half = cand_body[:split_at].strip()
                r_half = cand_body[split_end:].strip()
                if (
                    _has_balanced_delims(l_half)
                    and _has_balanced_delims(r_half)
                    and len(l_half.split()) >= 6
                    and len(r_half.split()) >= 6
                    and _has_finite_verb(l_half)
                    and _has_finite_verb(r_half)
                    and _safe_sentence_opener_ok(r_half, sentinel_map)
                ):
                    cand_split = f"{l_half}. {_capitalize_clause_start(r_half)}{term_punct}"
                    if _safe_step(s, cand_split) != s:
                        return cand_split
            cand_var = f"{cand_body}{term_punct}"
            if _safe_step(s, cand_var) != s:
                s = cand_var
                body = s[:-1] if term_punct and s.endswith(term_punct) else s

        # Symmetric `X without A ..., and Y without C ...` -> break into two asymmetric sentences
        without_hits = list(re.finditer(r"\bwithout\s+[A-Za-z0-9_⟦⟧\-]+", body, re.IGNORECASE))
        if len(without_hits) >= 2:
            m_mid_and = re.search(r",\s+and\s+", body[without_hits[0].end() : without_hits[1].start()])
            if m_mid_and:
                split_at = without_hits[0].end() + m_mid_and.start()
                split_end = without_hits[0].end() + m_mid_and.end()
                l_half = body[:split_at].strip()
                r_half = body[split_end:].strip()
                if (
                    _has_balanced_delims(l_half)
                    and _has_balanced_delims(r_half)
                    and len(l_half.split()) >= 6
                    and len(r_half.split()) >= 6
                    and _has_finite_verb(l_half)
                    and _has_finite_verb(r_half)
                    and _safe_sentence_opener_ok(r_half, sentinel_map)
                ):
                    cand_split = f"{l_half}. {_capitalize_clause_start(r_half)}{term_punct}"
                    if _safe_step(s, cand_split) != s:
                        return cand_split

    # 2. Safe Clause Movement & V3.1 OP-9 Bidirectional Clause-Order Inversion (OP-2 / OP-5 / OP-9)
    if profile.enable_clause_reorder:
        moved = False

        # 2a. `Only after <X> should/can/must/will <Subj> <Rest>` -> `<Subj> should/can/must/will <Rest> only after <X>`
        m_only = re.match(
            r"^Only\s+after\s+([^,.;!?]{8,110}?)\s+(should|can|must|will|may)\s+(.{10,})$",
            body,
        )
        if m_only:
            cond, modal, rest = m_only.groups()
            # Split `<Subj>` (1-4 tokens before bare infinitive verb)
            m_sr = re.match(r"^((?:⟦[A-Z]+_\d{3}⟧|[A-Za-z0-9_\-]+)(?:\s+(?:⟦[A-Z]+_\d{3}⟧|[A-Za-z0-9_\-]+)){0,3})\s+([a-z]{3,}\b.*)$", rest)
            if m_sr and _safe_sentence_opener_ok(m_sr.group(1), sentinel_map):
                subj, pred = m_sr.groups()
                cand = f"{_capitalize_clause_start(subj)} {modal} {pred} only after {cond}{term_punct}"
                if _safe_step(s, cand) != s:
                    s = cand
                    body = s[:-1] if term_punct and s.endswith(term_punct) else s
                    moved = True

        # 2b. Passive Table/Figure summary inversion (`The <X> is/are summarized/shown/reported in Table/Fig...` -> `Table/Fig... summarizes/shows/reports the <X>`)
        if not moved:
            m_tab = re.match(
                r"^((?:The|This|These)\s+[^,.;!?]{5,80}?)\s+(is|are|was|were)\s+"
                r"(summarized|shown|reported|presented|listed|illustrated)\s+in\s+"
                r"((?:Table|Figure|Fig\.|Section|Sec\.)\s*(?:~| )?\s*(?:⟦REF_\d{3}⟧|\d+))$",
                body,
            )
            if m_tab:
                subj_np, aux, pp, ref_np = m_tab.groups()
                v_map = {
                    ("summarized", "pres"): "summarizes", ("summarized", "past"): "summarized",
                    ("shown", "pres"): "shows", ("shown", "past"): "showed",
                    ("reported", "pres"): "reports", ("reported", "past"): "reported",
                    ("presented", "pres"): "presents", ("presented", "past"): "presented",
                    ("listed", "pres"): "lists", ("listed", "past"): "listed",
                    ("illustrated", "pres"): "illustrates", ("illustrated", "past"): "illustrated",
                }
                tense = "past" if aux in ("was", "were") else "pres"
                verb = v_map.get((pp, tense))
                if verb:
                    cand = f"{ref_np} {verb} {_lowercase_clause_start(subj_np, sentinel_map)}{term_punct}"
                    if _safe_step(s, cand) != s:
                        s = cand
                        body = s[:-1] if term_punct and s.endswith(term_punct) else s
                        moved = True

        # 2b-op9a. V3.1 OP-9 Direction 1: Fronted Subordinate Clause Inversion
        # `Because/Although/Though/Whereas/When/While/Since/Once <subord>, <main>.` -> `<Main> because/when/... <subord>.`
        if not moved and profile.enable_op9_clause_inversion and term_punct != ":":
            m_sub_front = re.match(
                r"^(Because|Although|Though|Whereas|When|While|Since|Once)\s+"
                r"([^,.;!?]{10,145}?),\s+(.{12,})$",
                body,
            )
            if m_sub_front:
                conj_raw, sub_c, main_c = m_sub_front.groups()
                conj_low = conj_raw.lower()
                first_m = re.match(r"^([A-Za-z]+)", main_c)
                m_dangling = bool(first_m and first_m.group(1).lower() in _DANGLING_REF_STARTS)
                m_cite_tail = re.search(r"(\s+⟦CITE_\d{3}⟧)\s*$", main_c)
                cite_tail = m_cite_tail.group(1) if m_cite_tail else ""
                main_core = main_c[: m_cite_tail.start()].rstrip() if m_cite_tail else main_c
                has_nested_sub = bool(
                    re.search(
                        r"(?:,\s*(?:while|whereas|although|which|showing|indicating)\b|"
                        r"\b(?:because|since|although|whereas|so\s+that|unless|until)\b)",
                        main_core,
                        re.IGNORECASE,
                    )
                )
                if (
                    not m_dangling
                    and not has_nested_sub
                    and ";" not in main_core
                    and ":" not in sub_c
                    and _has_balanced_delims(sub_c)
                    and _has_balanced_delims(main_core)
                    and len(sub_c.split()) >= 4
                    and len(main_core.split()) >= 4
                    and _has_finite_verb(sub_c)
                    and _has_finite_verb(main_core)
                    and _safe_sentence_opener_ok(main_core, sentinel_map)
                    and not re.match(r"^(?:there\s+(?:is|are|was|were)|it\s+(?:is|was)\b)", main_core, re.IGNORECASE)
                ):
                    out_conj = "while" if conj_low == "whereas" else conj_low
                    sep = ", " if out_conj in {"although", "though", "while"} else " "
                    cand = (
                        f"{_capitalize_clause_start(main_core)}{sep}"
                        f"{out_conj} {_lowercase_clause_start(sub_c, sentinel_map)}{cite_tail}{term_punct}"
                    )
                    if _safe_step(s, cand) != s:
                        s = cand
                        body = s[:-1] if term_punct and s.endswith(term_punct) else s
                        moved = True

        # 2b-op9b. V3.1 OP-9 Direction 2: Post-Posed Subordinate Clause Fronting
        # `<main> because/when/although/though/since/once/if <subord>.` -> `Because/When/Although/... <subord>, <main>.`
        if not moved and profile.enable_op9_clause_inversion and term_punct != ":":
            m_sub_tail = re.match(
                r"^(.{14,}?)(?:,\s+|\s+)(because|when|although|though|since|once|if)\s+([^.;!?]{10,145})$",
                body,
                re.IGNORECASE,
            )
            if m_sub_tail:
                main_l, conj_raw, sub_r = m_sub_tail.groups()
                conj_low = conj_raw.lower()
                # D5 Polarity & Causality Guard: NEVER front `because`/`since` across negation in `main_l`,
                # and NEVER front `only if` / `even if`!
                has_causal_neg = bool(
                    conj_low in {"because", "since"}
                    and re.search(
                        r"\b(?:not|no|never|neither|nor|without|cannot|rarely|seldom|hardly|only|fails?|failed)\b",
                        main_l,
                        re.IGNORECASE,
                    )
                )
                is_qualified_if = bool(
                    conj_low == "if"
                    and re.search(r"\b(?:only|even|as)\s*$", main_l, re.IGNORECASE)
                )
                first_sub = re.match(r"^([A-Za-z]+)", sub_r)
                sub_dangling = bool(first_sub and first_sub.group(1).lower() in _DANGLING_REF_STARTS)
                m_cite_tail = re.search(r"(\s+⟦CITE_\d{3}⟧)\s*$", sub_r)
                cite_tail = m_cite_tail.group(1) if m_cite_tail else ""
                sub_core = sub_r[: m_cite_tail.start()].rstrip() if m_cite_tail else sub_r
                # Ensure `sub_core` does not start with `of ` (non-clausal `because of`) and is a real finite clause
                if (
                    not has_causal_neg
                    and not is_qualified_if
                    and not sub_dangling
                    and ";" not in main_l
                    and ";" not in sub_core
                    and not re.match(r"^of\b", sub_core, re.IGNORECASE)
                    and "⟦CITE_" not in sub_core
                    and _has_balanced_delims(main_l)
                    and _has_balanced_delims(sub_core)
                    and len(main_l.split()) >= 5
                    and len(sub_core.split()) >= 4
                    and _has_finite_verb(main_l)
                    and _has_finite_verb(sub_core)
                    and _safe_sentence_opener_ok(sub_core, sentinel_map)
                    and not re.search(r"(?:,|and|or|but|that|which|than)\s*$", main_l, re.IGNORECASE)
                ):
                    cand = (
                        f"{conj_low.capitalize()} {_lowercase_clause_start(sub_core, sentinel_map)}, "
                        f"{_lowercase_clause_start(main_l, sentinel_map)}{cite_tail}{term_punct}"
                    )
                    if _safe_step(s, cand) != s:
                        s = cand
                        body = s[:-1] if term_punct and s.endswith(term_punct) else s
                        moved = True

        # 2c. Fronted PP / Subordinator De-fronting (`<Prep/Sub> <X>, <Main>` -> `<Main_cap> <prep/sub> <X>`)
        # On variant 0, fire whenever `<Main>` starts with a domain-anchor token (OP-5 domain fronting!).
        if not moved:
            m_front = re.match(
                r"^(For|At|In|On|Across|Under|Within|During|Inside|Outside|Although|While|When|As|Because|Since|By|Before|After)\s+"
                r"([^,.;!?]{4,95}?),\s+(.{14,})$",
                body,
            )
            if m_front:
                lead_w, fronted, main_c = m_front.groups()
                main_is_domain = bool(
                    re.match(r"^(?:⟦(?:TERM|CODE)_\d{3}⟧|[A-Z]{2,}|[A-Z][a-z]+[A-Z]|(?:Phase|Stage|Table|Figure|Max)\s+(?:\d|⟦))", main_c)
                )
                allow_defront = (variant_idx in (1, 2)) or (profile.strength in ("balanced", "maximum")) or main_is_domain
                if (
                    allow_defront
                    and _has_balanced_delims(fronted)
                    and _has_balanced_delims(main_c)
                    and len(fronted.split()) <= 14
                    and len(main_c.split()) >= 5
                    and ":" not in fronted
                    and ";" not in main_c
                    and _has_finite_verb(main_c)
                    and _safe_sentence_opener_ok(main_c, sentinel_map)
                    and not re.match(r"^(?:there\s+(?:is|are|was|were)|it\s+(?:is|was)\b)", main_c, re.IGNORECASE)
                ):
                    # Keep any trailing citation at the very end of the sentence!
                    m_cite_tail = re.search(r"(\s+⟦CITE_\d{3}⟧)\s*$", main_c)
                    cite_tail = m_cite_tail.group(1) if m_cite_tail else ""
                    main_core = main_c[: m_cite_tail.start()].rstrip() if m_cite_tail else main_c
                    # FLU-2 guard: NEVER de-front across a trailing result/subordinate clause (`so ...`, `because ...`, `, while/showing/...`)
                    # OR across a multi-item enumeration (`>= 2` commas outside parens -> avoids PP-attachment ambiguity & preserves opener diversity!)
                    main_no_parens = re.sub(r"\([^)]*\)", "", main_core)
                    has_trailing_sub = bool(
                        re.search(
                            r"(?:,\s*(?:while|whereas|which|showing|indicating|reflecting|offering|consistent|complemented)\b|"
                            r"\b(?:so|so\s+that|because|since|although|unless|until)\b)",
                            main_core,
                            re.IGNORECASE,
                        )
                    )
                    if not has_trailing_sub and main_no_parens.count(",") < 2 and term_punct != ":":
                        sep = ", " if lead_w.lower() in {"although", "while"} else " "
                        cand = (
                            f"{_capitalize_clause_start(main_core)}{sep}"
                            f"{lead_w.lower()} {fronted}{cite_tail}{term_punct}"
                        )
                        if _safe_step(s, cand) != s:
                            s = cand
                            body = s[:-1] if term_punct and s.endswith(term_punct) else s
                            moved = True

        # 2d. Semantic-safe Trailing PP Fronting for generic `The/This/These` openers (FLU-2 hardened!)
        if not moved and re.match(r"^(?:The|This|These|Such)\s+", body):
            m_tail = re.match(
                r"^(.{18,}?)\s+(in|across|under|within|during|before|after)\s+"
                r"((?:the\s+|a\s+|an\s+|each\s+|all\s+|both\s+|separate\s+|diverse\s+|external\s+|independent\s+|reported\s+|main\s+|prospective\s+)?"
                r"[A-Za-z0-9_⟦⟧\-]+(?:\s+[A-Za-z0-9_⟦⟧\-]+){1,7})$",
                body,
            )
            if m_tail:
                main_l, prep, tail_np = m_tail.groups()
                prev_word_m = re.search(r"([A-Za-z0-9_⟦⟧]+)\s*$", main_l)
                prev_w = prev_word_m.group(1).lower() if prev_word_m else ""
                # FLU-2 semantic safety guards:
                # 1. Single-clause main_l only (no `,` or `;` -> never hoist out of `, so ...` or `, with ...` or `, not ...`!)
                # 2. Never hoist across negation/contrast/comparison (`rather than`, `instead of`, `not`, `avoiding`, `without`, `compared`, `versus`)
                # 3. Never hoist anaphoric back-references (`that case`, `this case`, `it`, `its`, `their`, `them`)
                # 4. Never hoist behind numbers/sentinels (`0.874, 0.611 and 0.806`) or compound head nouns (`code in the kernel`)
                # 5. Never hoist a PP duplicating >=2 content words already inside `main_l`!
                has_contrast_or_neg = bool(
                    re.search(
                        r"\b(?:rather\s+than|instead\s+of|not|avoiding|without|never|no|so|because|since|while|whereas|although|but|than|compared|versus)\b",
                        main_l,
                        re.IGNORECASE,
                    )
                )
                has_anaphora = bool(
                    re.search(
                        r"\b(?:that\s+case|this\s+case|those\s+cases|these\s+cases|such\s+cases|it|its|they|their|them|this|that|these|those|which|there)\b",
                        tail_np,
                        re.IGNORECASE,
                    )
                )
                ends_with_num_or_noun_mod = (
                    prev_w in _BOUND_PREP_PRECEDING
                    or prev_w in _HEAD_NOUN_PREP
                    or prev_w in _NOMINAL_MODIFIERS
                    or prev_w.startswith("⟦num_")
                    or prev_w.startswith("⟦math_")
                    or prev_w.isdigit()
                )
                main_content = {w.lower() for w in re.findall(r"[A-Za-z]{4,}", main_l)}
                tail_content = {w.lower() for w in re.findall(r"[A-Za-z]{4,}", tail_np)}
                redundant_overlap = len(main_content & tail_content) >= 2
                if (
                    "," not in main_l
                    and ";" not in main_l
                    and not has_contrast_or_neg
                    and not has_anaphora
                    and not ends_with_num_or_noun_mod
                    and not redundant_overlap
                    and "⟦CITE_" not in tail_np
                    and _has_balanced_delims(main_l)
                    and _has_balanced_delims(tail_np)
                    and len(main_l.split()) >= 6
                    and _has_finite_verb(main_l)
                    and not _has_finite_verb(tail_np)
                ):
                    cand = (
                        f"{prep.capitalize()} {tail_np}, "
                        f"{_lowercase_clause_start(main_l, sentinel_map)}{term_punct}"
                    )
                    if _safe_step(s, cand) != s:
                        s = cand
                        body = s[:-1] if term_punct and s.endswith(term_punct) else s
                        moved = True

        # 2e. `<A>, while <B>` -> `While <B>, <A>` (on variant 2 if not already moved and B is non-dangling finite clause)
        if not moved and variant_idx == 2:
            m_wl = re.search(r",\s+while\s+", body)
            if m_wl and _has_balanced_delims(body[: m_wl.start()]) and _has_balanced_delims(body[m_wl.end():]):
                left = body[: m_wl.start()].strip()
                right = body[m_wl.end():].strip()
                first_r = re.match(r"^([A-Za-z]+)", right)
                r_dangling = bool(first_r and first_r.group(1).lower() in _DANGLING_REF_STARTS)
                if (
                    len(left.split()) >= 6
                    and len(right.split()) >= 6
                    and not r_dangling
                    and "⟦CITE_" not in right
                    and _has_finite_verb(right)
                    and _has_finite_verb(left)
                    and not re.match(r"^[a-z]+ing\b", right)
                    and _safe_sentence_opener_ok(right, sentinel_map)
                ):
                    cand = (
                        f"While {_lowercase_clause_start(right, sentinel_map)}, "
                        f"{_lowercase_clause_start(left, sentinel_map)}{term_punct}"
                    )
                    s = _safe_step(s, cand)
                    body = s[:-1] if term_punct and s.endswith(term_punct) else s

    # 3. Safe Tricolon Restructuring (lowers `tri_100w`, skips parenthesized lists!)
    if profile.enable_tricolon_restructure and variant_idx in (1, 2):
        s = _safe_step(s, _restructure_tricolon(s, variant_idx))

    return s


def _restructure_tricolon(sent: str, variant_idx: int) -> str:
    """Restructure one non-parenthesized 3-item `A, B, and C` list cleanly into `A and B, together with C`."""
    # Never alter inside parentheses (gene lists, standard lists, metrics)
    tri_re = re.compile(
        r"\b([A-Za-z0-9_⟦⟧\-]+(?:\s+[A-Za-z0-9_⟦⟧\-]+){0,3}),\s+"
        r"([A-Za-z0-9_⟦⟧\-]+(?:\s+[A-Za-z0-9_⟦⟧\-]+){0,3}),\s+and\s+"
        r"([A-Za-z0-9_⟦⟧\-]+(?:\s+[A-Za-z0-9_⟦⟧\-]+){0,3})\b"
    )
    m = tri_re.search(sent)
    if not m:
        return sent
    # Verify match is outside parentheses
    prefix = sent[: m.start()]
    if prefix.count("(") != prefix.count(")"):
        return sent
    a, b, c = m.group(1), m.group(2), m.group(3)
    # Skip if any item looks like a verb clause rather than a noun phrase
    if any(_has_finite_verb(part) for part in (a, b, c)):
        return sent
    # Skip if immediately followed by a verb requiring careful agreement (unless `together with` works)
    if variant_idx == 1:
        repl = f"{a} and {b}, alongside {c}"
    else:
        repl = f"{a}, {b}, as well as {c}"
    # Add closing comma after `alongside C` if followed by a finite verb (subject position)
    after = sent[m.end():]
    if variant_idx == 1 and re.match(r"^\s+(?:already|also|still|directly|is|are|was|were|establish|confirm|show|provide|remain|keep)\b", after):
        repl += ","
    return sent[: m.start()] + repl + after


# ---------------------------------------------------------------------------
# OP-3: Controlled Academic Active <-> Passive Voice Rebalancing
# ---------------------------------------------------------------------------

def _try_active_to_passive(
    sent: str,
    profile: DecompressionProfile,
    sentinel_map: dict[str, str] | None = None,
) -> str | None:
    """Convert one clean transitive active clause to exact grammatical academic passive."""
    s = sent.strip()
    if not s or _PASSIVE_CHECK_RE.search(s):
        return None
    term = s[-1] if s[-1] in ".!?" else ""
    body = s[:-1] if term else s

    # Preserve optional leading fronted PP (`Across every outer split, <core>`)
    front_prefix = ""
    core = body
    m_fp = re.match(
        r"^((?:In|On|At|Across|Under|Within|During|For|Inside|Outside|By|Before|After)\s+[^,.;!?]{3,75},\s+)(.+)$",
        body,
    )
    if m_fp and _has_balanced_delims(m_fp.group(1)):
        front_prefix = m_fp.group(1)
        core = m_fp.group(2)

    # Special clean pattern BEFORE `by`-guard: `ran in <X>, complemented by <Y>`
    # -> `were conducted in <X> and were complemented by <Y>` (matches PASSIVE_RE & lifts func_share!)
    m_ran_comp = re.search(r"\bran\s+in\s+([^,.;!?]{4,45}),\s+complemented\s+by\b", core)
    if m_ran_comp:
        sim_phrase = m_ran_comp.group(1).strip()
        if not re.match(r"^(?:a|an|the)\b", sim_phrase, re.IGNORECASE):
            sim_phrase = f"a {sim_phrase}"
        cand_rc = core[: m_ran_comp.start()] + f"were conducted in {sim_phrase} and were complemented by" + core[m_ran_comp.end():]
        full_rc = f"{front_prefix}{cand_rc}{term}"
        if _sentinels_intact(s, full_rc):
            return full_rc

    # Reject clauses with semicolons, `by `, or compound predicates (`held X, gave Y, and tied Z` / `kept X and cut Y`)
    if ";" in core or re.search(r"\bby\b", core, re.IGNORECASE):
        return None
    if re.search(
        r"(?:,\s+|\s+and\s+)(?:gave|tied|cut|kept|held|showed|achieved|confirmed|reduced|increased|"
        r"reached|produced|preserved|maintained|established|validated|evaluated|reported|recorded|"
        r"gives|ties|cuts|keeps|holds|shows|achieves|confirms|reduces|increases|reaches|produces)\b",
        core,
        re.IGNORECASE,
    ):
        return None

    # Match `<Subj> (adv?) (modal?) <Verb> <Obj> (<Tail>?)`
    # Include `_` so sentinels (`⟦TERM_001⟧`, `⟦CODE_001⟧`, `⟦MATH_001⟧`) match cleanly!
    # Allow lowercase start of `core` when preceded by `front_prefix` (`Inside each outer fold, the ...`).
    verb_forms = sorted(_VERB_FINITE_TO_PASSIVE.keys(), key=len, reverse=True)
    verb_alt = "|".join(verb_forms)
    lead_char = r"[A-Za-z⟦]" if front_prefix else r"[A-Z⟦]"

    m_act = re.match(
        rf"^((?:{lead_char}[A-Za-z0-9_⟦⟧\-']*(?:\s+[A-Za-z0-9_⟦⟧\-']+){{0,5}}))\s+"
        rf"(?:(then|also|already|still|directly)\s+)?"
        rf"(?:(can|should|must|may|will)\s+)?({verb_alt})\s+"
        rf"(.+)$",
        core,
    )
    if not m_act:
        return None

    subj, pre_adv, modal, v_form, rest = m_act.groups()
    v_low = v_form.lower()
    # Guard against subj ending in auxiliary/preposition/infinitive `to` or containing a comma/verb
    subj_words = subj.split()
    if not subj_words or subj_words[-1].lower() in _NON_PASSIVE_AUX_PRECEDING:
        return None
    if "," in subj or "(" in subj or ")" in subj:
        return None
    if subj_words[0].lower() in {"if", "when", "while", "whereas", "although", "because", "since", "that", "which", "who", "how", "whether"}:
        return None
    if modal and v_low not in _VERB_BASE_TO_PP:
        return None
    if not modal and v_low not in _VERB_FINITE_TO_PASSIVE:
        return None

    # Reject subject already having a finite verb inside it
    if len(subj_words) >= 2 and any(w.lower() in {"is", "are", "was", "were", "has", "have", "had"} for w in subj_words):
        return None

    # FLU-3 guard: NEVER passivize across a coordinated multi-item object list (`A, B, and C` or >=2 commas outside parens)!
    rest_no_paren = re.sub(r"\([^)]*\)", "", rest)
    if rest_no_paren.count(",") >= 2 or re.search(r",\s+and\b", rest_no_paren, re.IGNORECASE):
        return None

    # Split `<rest>` into `<Obj_NP>` + optional `<Tail>` at first clean adverbial PP or subordinate `, while/whereas/which/showing/because`
    # NEVER split a comma-separated noun list (`A, B, C, and D`)!
    obj_np = rest
    tail = ""
    split_pos = -1
    for m_b in re.finditer(
        r"(?:\s+(?:(?:well|far|just|directly|strictly)\s+)?(?:in|at|on|across|under|within|with|without|for|during|before|after|from|to|below|above|into|against|relative|while|whereas|because)\b|"
        r",\s+(?:while|whereas|which|showing|indicating|reflecting|offering|consistent|because|although)\b)",
        rest,
    ):
        pos = m_b.start()
        prefix_chunk = rest[:pos]
        if prefix_chunk.count("(") != prefix_chunk.count(")") or prefix_chunk.count("[") != prefix_chunk.count("]"):
            continue
        o_words = prefix_chunk.strip().split()
        if 2 <= len(o_words) <= 12:
            if o_words[-1].lower() in {
                "the", "a", "an", "of", "and", "or", "up", "down", "more", "less", "as", "than", "well", "far",
                "checked", "compared", "aligned", "trained", "based", "derived", "validated",
                "measured", "tested", "related", "specific", "relevant", "coupled", "paired",
            }:
                continue
            split_pos = pos
            break

    if split_pos != -1:
        obj_np = rest[:split_pos].strip()
        tail = rest[split_pos:]
    else:
        if not (2 <= len(obj_np.split()) <= 14):
            return None
        if re.search(r"\b(?:that|which|who|where|when|while|whereas|because|if|whether|to\s+[a-z]+)\b", obj_np):
            return None

    # Validate object NP cleanly (must not contain commas outside parens, bare clause, infinitive, pronoun, or `that ...`)
    if not obj_np or not _has_balanced_delims(obj_np):
        return None
    if "," in re.sub(r"\([^)]*\)", "", obj_np):
        return None
    first_o = obj_np.split()[0].lower()
    last_o = obj_np.split()[-1].lower().strip(".,;:!?()\"'")
    if first_o in {"that", "how", "whether", "what", "who", "to", "it", "them", "us", "itself", "themselves", "there", "here", "well", "closer", "more", "less", "only", "not"}:
        return None
    # Guard against resultative object-complement adjectives (`kept X stable/fixed/intact/unchanged` -> never `X stable were kept`!)
    if last_o in {
        "stable", "fixed", "intact", "constant", "low", "high", "small", "large",
        "clean", "safe", "active", "unchanged", "consistent", "uniform", "bounded",
        "open", "closed", "separate", "distinct", "identical", "flat", "tight",
        "narrow", "wide", "short", "long", "shallow", "deep", "empty", "full",
    }:
        return None
    if re.search(r"\b(?:that|which|because|although|while|whereas)\b", obj_np):
        return None
    if "⟦CITE_" in obj_np:
        return None
    if not front_prefix and not _safe_sentence_opener_ok(obj_np, sentinel_map):
        return None

    # Compute exact passive auxiliary + past participle
    plural_obj = _is_plural_np(obj_np)
    adv_mid = f"{pre_adv.lower()} " if pre_adv else ""
    if modal:
        pp = _VERB_BASE_TO_PP[v_low]
        passive_verb = f"{modal} {adv_mid}be {pp}"
    else:
        tense, pp = _VERB_FINITE_TO_PASSIVE[v_low]
        if v_low == "cut" and not _is_plural_np(subj) and subj.lower() != "we":
            tense = "past"
        if tense == "past":
            aux = "were" if plural_obj else "was"
        else:
            aux = "are" if plural_obj else "is"
        passive_verb = f"{aux} {adv_mid}{pp}"

    # Format object at clause head
    obj_out = _lowercase_clause_start(obj_np, sentinel_map) if front_prefix else _capitalize_clause_start(obj_np)

    # Format agent phrase cleanly
    subj_low_str = subj.strip().lower()
    if subj_low_str in {"we", "our study", "this study"}:
        agent_phrase = "" if subj_low_str == "we" else f" in {subj_low_str}"
    elif re.match(r"^(?:Phase|Stage|Table|Figure|Section)\s+", subj):
        agent_phrase = f" in {subj}"
    else:
        agent_phrase = f" by {_lowercase_clause_start(subj, sentinel_map)}"

    # Keep trailing citation at end of sentence
    m_cite = re.search(r"(\s+⟦CITE_\d{3}⟧)\s*$", tail)
    cite_end = m_cite.group(1) if m_cite else ""
    tail_clean = tail[: m_cite.start()] if m_cite else tail

    # If `tail_clean` starts with a tight predicate complement (`below 0.04`, `well above target`, `into finite gate angles`),
    # keep that complement right after the participle and place `by <agent>` after it (never swallowing conjunctions!).
    _stop_comp = {"so", "that", "while", "whereas", "because", "and", "or", "but", "without", "which", "where", "when", "although"}
    m_comp = re.match(
        r"^(\s+(?:(?:well|far|just)\s+)?(?:below|above|near|into)\s+[A-Za-z0-9_⟦⟧\-]+(?:\s+[A-Za-z0-9_⟦⟧\-]+){0,3})([\s\S]*)$",
        tail_clean,
    )
    if m_comp and agent_phrase:
        raw_comp, tail_rem = m_comp.groups()
        # Trim any trailing clause conjunction from `raw_comp` back onto `tail_rem`
        comp_toks = raw_comp.strip().split()
        cut_i = len(comp_toks)
        for ci, ct in enumerate(comp_toks):
            if ci >= 2 and ct.lower() in _stop_comp:
                cut_i = ci
                break
        if cut_i < len(comp_toks):
            kept_comp = " " + " ".join(comp_toks[:cut_i])
            pushed_back = " " + " ".join(comp_toks[cut_i:])
            tail_rem = pushed_back + tail_rem
        else:
            kept_comp = raw_comp
        cand = f"{front_prefix}{obj_out} {passive_verb}{kept_comp}{agent_phrase}{tail_rem}{cite_end}{term}"
    else:
        cand = f"{front_prefix}{obj_out} {passive_verb}{agent_phrase}{tail_clean}{cite_end}{term}"
    cand = re.sub(r"\s{2,}", " ", cand)
    if _sentinels_intact(s, cand):
        return cand
    return None


def _try_passive_to_active(
    sent: str,
    sentinel_map: dict[str, str] | None = None,
) -> str | None:
    """Convert one clean `<Obj> was/were/is/are <V_pp> by <Agent> <Tail>.` into active voice."""
    s = sent.strip()
    if not s:
        return None
    term = s[-1] if s[-1] in ".!?" else ""
    body = s[:-1] if term else s
    if ";" in body:
        return None

    pp_alt = "|".join(sorted(_VERB_PP_TO_ACTIVE.keys(), key=len, reverse=True))
    m = re.match(
        rf"^([^,.;!?]{{4,110}}?)\s+(is|are|was|were)\s+({pp_alt})\s+by\s+"
        rf"([A-Za-z0-9_⟦⟧\-]+(?:\s+[A-Za-z0-9_⟦⟧\-]+){{0,5}})"
        rf"(\s+(?:in|at|on|across|under|within|for|during|before|after|from|to|with|without)[^.;!?]*)?$",
        body,
    )
    if not m:
        return None
    obj_np, aux, pp, agent_np, tail = m.groups()
    tail = tail or ""
    if not _has_balanced_delims(obj_np) or not _has_balanced_delims(agent_np):
        return None
    # Skip gerund agents (`by using ...`, `by keeping ...`)
    if re.match(r"^[a-z]+ing\b", agent_np):
        return None
    if not _safe_sentence_opener_ok(agent_np, sentinel_map):
        return None
    base, pres3, past = _VERB_PP_TO_ACTIVE[pp.lower()]
    if aux in ("was", "were"):
        verb = past
    else:
        verb = base if _is_plural_np(agent_np) else pres3

    cand = f"{_capitalize_clause_start(agent_np)} {verb} {_lowercase_clause_start(obj_np, sentinel_map)}{tail}{term}"
    if _sentinels_intact(s, cand):
        return cand
    return None


def _op3_rebalance_voice(
    sents: list[str],
    profile: DecompressionProfile,
    sentinel_map: dict[str, str] | None = None,
    variant_idx: int = 0,
) -> list[str]:
    """OP-3: Adjust paragraph passive share cleanly toward `profile.target_passive_band`."""
    if not profile.enable_voice_rebalance or not sents:
        return sents

    n = len(sents)
    passive_flags = [bool(_PASSIVE_CHECK_RE.search(x)) for x in sents]
    pass_pct = 100.0 * sum(passive_flags) / n
    lo_p, hi_p = profile.target_passive_band

    out = list(sents)

    # Boost passive when below target band (common on dense telegraphic active-only prose!)
    if pass_pct < lo_p:
        # Pick how many sentences to passivize to land cleanly inside [lo_p, hi_p]
        target_cnt = max(1, round((0.5 * (lo_p + hi_p) / 100.0) * n))
        needed = max(1, target_cnt - sum(passive_flags))
        # Vary starting offset across drafts so Draft 1/2/3 passivize different sentences!
        order = list(range(n))
        if variant_idx == 2 and n > 2:
            order = list(reversed(order))
        elif variant_idx == 1 and n > 2:
            order = order[1:] + order[:1]

        converted = 0
        for idx in order:
            if converted >= needed:
                break
            if passive_flags[idx]:
                continue
            cand = _try_active_to_passive(out[idx], profile, sentinel_map)
            if cand is not None:
                out[idx] = cand
                passive_flags[idx] = True
                converted += 1

    # Reduce passive when far above target band (e.g., journalist or heavily passive draft)
    elif pass_pct > hi_p + 5.0:
        target_cnt = max(0, round((0.5 * (lo_p + hi_p) / 100.0) * n))
        excess = max(1, sum(passive_flags) - target_cnt)
        converted = 0
        for idx in range(n):
            if converted >= excess:
                break
            if not passive_flags[idx]:
                continue
            cand = _try_passive_to_active(out[idx], sentinel_map)
            if cand is not None:
                out[idx] = cand
                passive_flags[idx] = False
                converted += 1

    return out


# ---------------------------------------------------------------------------
# OP-4: Sentence-Length Burstiness Shaping (`CV -> 0.38–0.46`)
# ---------------------------------------------------------------------------

def _compute_sl_cv(sents: list[str]) -> float:
    if len(sents) < 2:
        return 0.0
    lens = [max(1, len(s.split())) for s in sents]
    mean = sum(lens) / len(lens)
    if mean <= 0:
        return 0.0
    var = sum((x - mean) ** 2 for x in lens) / (len(lens) - 1)
    return (var ** 0.5) / mean


def _split_one_long_sentence(
    sent: str,
    sentinel_map: dict[str, str] | None = None,
) -> list[str] | None:
    """Safely split one long multi-clause sentence into two complete grammatical sentences."""
    s = sent.strip()
    n_chars = len(s)
    lo_c, hi_c = int(n_chars * 0.25), int(n_chars * 0.78)

    # Also allow clean bursty End-Weight split on `, complemented by a/an <NP>` (`FLU-5 / P06`!)
    # Uses English Principle of End-Weight (`That <adj> <noun> was complemented by <heavy NP>.`)
    m_comp_split = re.search(
        r"(\bran\s+in\s+(?:(?:a|an|the)\s+)?([A-Za-z\-]+\s+[a-z]{4,})),\s+complemented\s+by\s+((?:a|an)\s+[\s\S]{15,})$",
        s,
        re.IGNORECASE,
    )
    if m_comp_split and _has_balanced_delims(m_comp_split.group(3)):
        left_pre = s[: m_comp_split.start()].rstrip()
        sim_phrase = m_comp_split.group(2).strip()
        sim_body = re.sub(r"^ran\s+in\s+", "", m_comp_split.group(1), flags=re.IGNORECASE).strip()
        if not re.match(r"^(?:a|an|the)\b", sim_body, re.IGNORECASE):
            sim_body = f"a {sim_body}"
        right_np = m_comp_split.group(3).rstrip(".!?").strip()
        s1 = f"{left_pre} were conducted in {sim_body}."
        s2 = f"That {sim_phrase} was also complemented by {right_np}."
        if _sentinels_intact(s, s1 + " " + s2):
            return [s1, s2]

    # Clean 4+-item telegraphic enumeration decompression (`<PluralSubj> <past_verb> <item1>, <item2>, <item3>, and <item4>.`)
    # Converts robotic AI 4/5-item laundry list into cohesive two-clause scholarly syntax (`<item1>; they also <past_verb> <item2>, ...`)!
    if ";" not in s and s.endswith("."):
        m_enum = re.match(
            r"^((?:[A-Z][^,.;!?]{4,95},\s+)?)"
            r"([A-Za-z0-9_⟦⟧\-]+(?:\s+[A-Za-z0-9_⟦⟧\-]+){1,5})\s+"
            r"(faced|tested|evaluated|checked|compared|included|covered|measured|recorded|tracked|applied|verified|confirmed)\s+"
            r"([^,;:.!?]{6,60}),\s+"
            r"([^.;:!?]{20,},\s+and\s+[^.;:!?]{4,50})\.$",
            s,
        )
        if m_enum:
            lead_pp, subj_np, v_past, item1, rest_items = m_enum.groups()
            rest_no_p = re.sub(r"\([^)]*\)", "", rest_items)
            if (
                _is_plural_np(subj_np)
                and rest_no_p.count(",") >= 2
                and _has_balanced_delims(item1)
                and _has_balanced_delims(rest_items)
            ):
                cand_enum = f"{lead_pp}{subj_np} {v_past} {item1}; they also {v_past} {rest_items}."
                if _sentinels_intact(s, cand_enum):
                    return [cand_enum]

    # Ordered from cleanest to fallback: semicolon, `, while `, `, whereas `, ` and confirms/shows how `, `, and <Subj>`
    boundary_pats = [
        (re.compile(r";\s+"), ". "),
        (re.compile(r",\s+whereas\s+", re.IGNORECASE), ". "),
        (re.compile(r",\s+while\s+", re.IGNORECASE), ". "),
        (re.compile(r"\s+and\s+(?:confirms|shows|indicates|demonstrates)\s+how\s+", re.IGNORECASE), ". "),
        (
            re.compile(
                r",\s+and\s+(?=(?:the|this|these|those|it|they|such|each|both|all|independent|standard|different|separate|additional|signature|weighted|standardized|⟦TERM_|⟦CODE_)\b)",
                re.IGNORECASE,
            ),
            ". ",
        ),
    ]
    for pat, sep in boundary_pats:
        for m in pat.finditer(s):
            if not (lo_c <= m.start() <= hi_c):
                continue
            left = s[: m.start()].rstrip(" ,;")
            right = s[m.end():].lstrip()
            if not _has_balanced_delims(left) or not _has_balanced_delims(right):
                continue
            if len(left.split()) < 7 or len(right.split()) < 7:
                continue
            if sep == ". ":
                # Reject participial right clauses (`preserving...`, `reducing...`, `offering...`)
                if re.match(r"^[a-z]+ing\b", right):
                    continue
                if not (_has_finite_verb(left) and _has_finite_verb(right)):
                    continue
                if not _safe_sentence_opener_ok(right, sentinel_map):
                    continue
                s1 = left + "."
                s2 = _capitalize_clause_start(right)
            else:
                if not _has_finite_verb(left):
                    continue
                s1 = left + "."
                s2 = sep.lstrip(". ") + right
            if _sentinels_intact(s, s1 + " " + s2):
                return [s1, s2]
    return None


def _op4_shape_burstiness(
    sents: list[str],
    profile: DecompressionProfile,
    sentinel_map: dict[str, str] | None = None,
    variant_idx: int = 0,
) -> list[str]:
    """OP-4: Split uniform long sentences and selectively merge choppy pairs to lift CV/IQR."""
    if not sents:
        return sents

    out: list[str] = []
    # Always enforce >44w hard run-on split even at light strength!
    hard_limit = 44 if not profile.enable_burstiness_ops else profile.split_threshold_words
    cv_before = _compute_sl_cv(sents)

    for sent in sents:
        wc = len(sent.split())
        should_split = (wc > hard_limit) or (
            profile.enable_burstiness_ops
            and variant_idx == 2
            and cv_before < 0.36
            and wc >= max(24, profile.split_threshold_words - 2)
        )
        if should_split:
            pieces = _split_one_long_sentence(sent, sentinel_map)
            if pieces:
                out.extend(pieces)
                continue
        out.append(sent)

    if not profile.enable_burstiness_ops or len(out) < 3:
        return out

    # Selective short-sentence merging when CV is low (<0.36) to introduce genuine short-long contrast
    if _compute_sl_cv(out) < 0.36 and variant_idx in (1, 2):
        merged: list[str] = []
        i = 0
        merges_done = 0
        while i < len(out):
            if (
                i + 1 < len(out)
                and merges_done < 2
                and len(out) - merges_done >= 3
            ):
                a, b = out[i].strip(), out[i + 1].strip()
                wa, wb = len(a.split()), len(b.split())
                # Merge adjacent uniform short-medium sentences (<= merge_threshold) into one 24-36w sentence
                if (
                    wa <= profile.merge_threshold_words
                    and wb <= profile.merge_threshold_words + 3
                    and (wa + wb + 1) <= 36
                    and a.endswith(".")
                    and ";" not in a
                    and ";" not in b
                    and not re.match(r"^(?:Phase|Stage|Results|Conclusions|Table|Figure)\b", b)
                    and not re.match(r"^(?:However|Therefore|Thus|Hence|Moreover|Furthermore)\b", b)
                ):
                    joiner = "; " if (variant_idx == 1 or b.startswith("⟦")) else ", and "
                    b_body = _lowercase_clause_start(b, sentinel_map) if joiner == ", and " else _lowercase_clause_start(b, sentinel_map)
                    combined = a[:-1] + joiner + b_body
                    if _sentinels_intact(a + " " + b, combined):
                        merged.append(combined)
                        merges_done += 1
                        i += 2
                        continue
            merged.append(out[i])
            i += 1
        out = merged

    return out


# ---------------------------------------------------------------------------
# Readability & Purpose Lexical Polish (Zero Kobak, 100% Meaning-Preserving)
# ---------------------------------------------------------------------------

def _apply_readability_register(
    text: str,
    profile: DecompressionProfile,
    variant_idx: int = 0,
) -> str:
    """Apply subtle, meaning-preserving register differentiation across Readability x Purpose."""
    if profile.readability in {"high_school", "general", "journalist"}:
        lex_map = {
            "approximately": "about" if profile.readability == "high_school" else "roughly",
            "subsequent": "later",
            "exhibit": "show",
            "exhibits": "shows",
            "exhibited": "showed",
            "demonstrate": "show",
            "demonstrates": "shows",
            "demonstrated": "showed",
            "additional": "further",
            "sufficient": "enough",
            "altering": "changing",
            "diverse": "varied",
            "retain": "keep",
            "retained": "kept",
            "retains": "keeps",
            "require": "need" if profile.readability == "high_school" else "require",
            "requires": "needs" if profile.readability == "high_school" else "requires",
        }
    elif profile.readability in {"phd", "masters"} or profile.purpose == "journal_q1":
        lex_map = {
            "roughly": "approximately",
            "shows": "indicates" if variant_idx >= 1 else "shows",
            "showed": "indicated" if variant_idx >= 1 else "showed",
            "around": "approximately",
            "kept": "retained" if variant_idx == 2 else "kept",
            "helps": "enables" if variant_idx == 2 else "helps",
            "helped": "enabled" if variant_idx == 2 else "helped",
            "needs": "requires",
            "need": "require",
            "finds": "indicates" if variant_idx == 2 else "finds",
        }
    else:
        # University baseline
        lex_map = {
            "roughly": "approximately" if variant_idx == 2 else "roughly",
            "demonstrates": "indicates" if variant_idx == 2 else "demonstrates",
        }

    if not lex_map:
        return text

    def _seg(seg: str) -> str:
        def _repl(m: re.Match[str]) -> str:
            w = m.group(0)
            low = w.lower()
            if low in lex_map:
                return _match_case(w, lex_map[low])
            return w
        out = re.sub(r"\b[A-Za-z]+\b", _repl, seg)
        if profile.readability in {"high_school", "general", "journalist"}:
            out = re.sub(r"\bprior\s+to\b", "before", out, flags=re.IGNORECASE)
        elif profile.readability in {"phd", "masters"} and variant_idx == 2:
            out = re.sub(r"\babout\s+(?=⟦NUM_)", "approximately ", out)
        return out

    return _safe_step(text, _apply_outside_sentinels(text, _seg))


# ---------------------------------------------------------------------------
# Strategy Orchestrator (Line-Safe & Paragraph-Safe Multi-Draft Generator)
# ---------------------------------------------------------------------------

STRATEGY_NAMES = ("analytic_unpack", "clause_and_voice", "bursty_decompression")


def _transform_single_line(
    line: str,
    profile: DecompressionProfile,
    variant_idx: int,
    sentinel_map: dict[str, str] | None = None,
) -> str:
    """Transform one line while preserving standalone headers and `Abstract—`/`Results:` prefixes."""
    stripped = line.strip()
    if not stripped:
        return line

    # Preserve leading/trailing horizontal whitespace
    m_ws = re.match(r"^([ \t]*)([\s\S]*?)([ \t]*)$", line)
    lead_ws, core, trail_ws = m_ws.groups() if m_ws else ("", stripped, "")

    # Never alter standalone headings, numbered section headers, or Index Terms lines!
    if _STANDALONE_HEADER_RE.match(core):
        return line
    if len(core.split()) <= 5 and core[-1] not in ".!?":
        return line

    # Detach structured line prefix (`Abstract—`, `Results:`, `Conclusions:`, etc.) verbatim!
    prefix_lbl = ""
    m_lbl = _LINE_PREFIX_RE.match(core)
    if m_lbl:
        prefix_lbl = m_lbl.group(1)
        core = core[m_lbl.end():]
        if not core.strip():
            return line

    # Step 1: OP-6 Hygiene (anti-spin, Kobak, UK/US, prose dashes, contractions, casing)
    working = _op6_hygiene(core, profile, aggressive=(variant_idx >= 1 or profile.strength in ("enhanced", "maximum")))

    # Split into sentences
    sents = split_sentences(working, latex_aware=False)
    if not sents:
        sents = [working]

    # Step 2: Strategy-calibrated per-sentence OP-1/OP-1b & OP-2/OP-4b/OP-5/OP-9
    if variant_idx == 0:
        # Strategy 0 (`analytic_unpack`): strong OP-1/OP-1b unpacking + article restore + OP-4b/OP-2/OP-9 clause movement
        sents = [_op1_analytic_unpack_sentence(sn, profile, variant_idx=0) for sn in sents]
        if profile.strength != "light":
            sents = [_op2_antithesis_and_clauses(sn, profile, sentinel_map, variant_idx=0) for sn in sents]
        sents = [_op1b_restore_articles_sentence(sn, profile, sentinel_map, variant_idx=0) for sn in sents]
    elif variant_idx == 1:
        # Strategy 1 (`clause_and_voice`): OP-2/OP-4b/OP-9 clause inversion -> OP-3 voice -> OP-1/OP-1b unpacking + article restore
        if profile.strength != "light":
            sents = [_op2_antithesis_and_clauses(sn, profile, sentinel_map, variant_idx=1) for sn in sents]
        sents = _op3_rebalance_voice(sents, profile, sentinel_map, variant_idx=1)
        sents = [_op1_analytic_unpack_sentence(sn, profile, variant_idx=1) for sn in sents]
        sents = [_op1b_restore_articles_sentence(sn, profile, sentinel_map, variant_idx=1) for sn in sents]
    else:
        # Strategy 2 (`bursty_decompression`): OP-4 burstiness split/merge -> OP-2/OP-4b/OP-9 -> OP-3 -> OP-1/OP-1b + article restore
        sents = _op4_shape_burstiness(sents, profile, sentinel_map, variant_idx=2)
        if profile.strength != "light":
            sents = [_op2_antithesis_and_clauses(sn, profile, sentinel_map, variant_idx=2) for sn in sents]
        sents = _op3_rebalance_voice(sents, profile, sentinel_map, variant_idx=2)
        sents = [_op1_analytic_unpack_sentence(sn, profile, variant_idx=2) for sn in sents]
        sents = [_op1b_restore_articles_sentence(sn, profile, sentinel_map, variant_idx=2) for sn in sents]

    # Step 3: OP-4 burstiness pass on variants 0 & 1 (enforces hard run-on split on all variants)
    if variant_idx in (0, 1):
        sents = _op4_shape_burstiness(sents, profile, sentinel_map, variant_idx=variant_idx)

    joined = " ".join(x.strip() for x in sents if x.strip())

    # Step 4: Readability x Purpose register polish
    joined = _apply_readability_register(joined, profile, variant_idx=variant_idx)

    # Step 5: FLU-6 determiner guard, safe whitespace & indefinite-article polish
    joined = _safe_step(joined, _flu6_guard_articles(joined))
    joined = _safe_step(joined, _safe_tidy_whitespace(joined))

    # Final sentinel integrity assertion on the whole line
    rebuilt = lead_ws + prefix_lbl + joined + trail_ws
    if not _sentinels_intact(line, rebuilt):
        return line
    return rebuilt


def _decompress_single_variant(
    frozen_span: str,
    profile: DecompressionProfile,
    variant_idx: int,
    sentinel_map: dict[str, str] | None = None,
) -> str:
    """Apply strategy `variant_idx` preserving exact paragraph (`\n\n`) and line (`\n`) breaks."""
    chunks = re.split(r"(\r?\n+)", frozen_span)
    out_parts: list[str] = []
    for chunk in chunks:
        if not chunk or chunk.startswith(("\n", "\r")):
            out_parts.append(chunk)
        else:
            out_parts.append(_transform_single_line(chunk, profile, variant_idx, sentinel_map))
    result = "".join(out_parts)
    return result if _sentinels_intact(frozen_span, result) else frozen_span


def _nudge_distinct_variant(
    text: str,
    seed_idx: int,
    sentinel_map: dict[str, str] | None = None,
) -> str:
    """Apply one safe micro-variation when two drafts converge on a very short span."""
    del sentinel_map
    swaps_list = [
        [(r"\bwhile\b", "whereas"), (r"\busing\b", "with"), (r"\bshows\b", "indicates"), (r"\bshowed\b", "indicated")],
        [(r"\bwith\s+the\b", "using the"), (r"\bthrough\s+a\b", "with a"), (r"\bconsistent\s+with\b", "in line with"), (r"\bcompared\s+with\b", "relative to")],
        [(r"\bwhereas\b", "while"), (r"\bapproximately\b", "roughly"), (r"\brequires\b", "needs"), (r"\bprovides\b", "offers")],
    ]
    swaps = swaps_list[seed_idx % len(swaps_list)]

    def _seg(seg: str) -> str:
        for pat_s, rep_s in swaps:
            m = re.search(pat_s, seg)
            if m:
                rep = _match_case(m.group(0), rep_s)
                return seg[: m.start()] + rep + seg[m.end():]
        return seg

    cand = _apply_outside_sentinels(text, _seg)
    return cand if _sentinels_intact(text, cand) else text


def decompress_frozen_span(
    frozen_span: str,
    *,
    readability: str = "university",
    purpose: str = "academic",
    strength: str = "enhanced",
    voice_policy: str = "third_person_strict",
    n: int = 1,
    temperature: float = 0.7,
    sentinel_map: dict[str, str] | None = None,
    prescriptions: list[dict[str, Any]] | None = None,
    return_metadata: bool = False,
) -> list[str] | list[dict[str, Any]]:
    """Generate `n` grammar-safe, sentinel-intact structural candidates for `frozen_span`.

    Produces distinct structural strategies (`analytic_unpack`, `clause_and_voice`,
    `bursty_decompression`) calibrated to `Readability x Purpose x Strength x VoicePolicy`.
    """
    del prescriptions  # Used by profile/ranking; operators adapt dynamically to span syntax
    profile = build_decompression_profile(
        readability=readability,
        purpose=purpose,
        strength=strength,
        voice_policy=voice_policy,
    )
    count = max(1, int(n))

    # Order strategies by strength & temperature (higher strength/temp prefers structural & bursty strategies first)
    if profile.strength == "light" or temperature < 0.52:
        order = [0, 1, 2]
    elif profile.strength == "maximum" or temperature >= 0.78:
        order = [2, 1, 0]
    else:
        order = [1, 2, 0]

    candidates: list[dict[str, Any]] = []
    seen: set[str] = set()

    for idx in range(count):
        v_idx = order[idx % len(order)]
        cand = _decompress_single_variant(frozen_span, profile, v_idx, sentinel_map)
        strat = STRATEGY_NAMES[v_idx]

        if cand in seen:
            # Try another strategy index first
            for alt_v in order:
                alt_cand = _decompress_single_variant(frozen_span, profile, alt_v, sentinel_map)
                if alt_cand not in seen:
                    cand = alt_cand
                    strat = STRATEGY_NAMES[alt_v]
                    break
            else:
                # Apply safe micro-nudge to avoid returning duplicate drafts on tiny spans
                nudged = _nudge_distinct_variant(cand, idx, sentinel_map)
                if nudged not in seen:
                    cand = nudged
                    strat = f"{strat}_alt"

        seen.add(cand)
        candidates.append({
            "text": cand,
            "strategy": strat,
            "variant_idx": v_idx,
            "profile": {
                "readability": profile.readability,
                "purpose": profile.purpose,
                "strength": profile.strength,
                "voice_policy": profile.voice_policy,
            },
        })

    if return_metadata:
        return candidates
    return [c["text"] for c in candidates]


__all__ = [
    "DecompressionProfile",
    "STRATEGY_NAMES",
    "build_decompression_profile",
    "parse_profile_from_prompts",
    "decompress_frozen_span",
    "_KOBAK_REPLACEMENTS",
    "_UK_TO_US_MAP",
    "_PROTECTED_TECH_COMPOUNDS",
]
