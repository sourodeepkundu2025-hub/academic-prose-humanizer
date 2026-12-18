"""Universal Mode A Turnitin Report Ingestion Engine (PDF + JSON + Markdown).

Auto-detects all 4 real Turnitin PDF formats:
  1. `AI_V2_DUAL`    — Cyan `(0.320, 0.777, 0.855)@0.40` + Purple `(0.715, 0.547, 0.984)@0.40`
  2. `AI_V3_UNIFIED` — Unified Cyan `(0.320, 0.777, 0.855)@0.40` (with defensive Purple check)
  3. `SIM_MODERN`    — 5-color `@0.15` similarity highlights + `@1.0` white-digit source badges
  4. `SIM_CLASSIC`   — Legacy Skia/PDF rasterized image body pages (emits explicit
                       `RASTERIZED_REPORT_DETECTED` status instead of silently reporting 0%)

Implements ALL 9 legacy parser bug fixes from multi-format Turnitin PDF corpus audits:
  1. Dual-layer Cyan + Purple extraction (`PURPLE` priority when `purple_ov >= 0.30 and >= cyan_ov`)
  2. Automatic 2-column gutter detector `(full_top, col_0, col_1, full_bottom)`
  3. Font-agnostic modal body font size `S_body` detection (works on LaTeX, IEEE, Word/CIDFont)
  4. Relative normalized vertical header/footer crop (`0.062*H` / `0.942*H`) + Turnitin banner strip
  5. Rotated landscape page detection (`W > H + 50` or rotation 90/270 -> single-column float zone)
  6. Legacy `SIM_CLASSIC` rasterized-body detection (`chars < 50` and `len(images) >= 1`)
  7. `SIM_MODERN` white-on-color `#ffffff` badge digit stripping + `source_id` metadata capture
  8. Source-vocabulary-aware line-break de-hyphenation (dynamic vocab fallback + prefix heuristic)
  9. `O(W)` linear word grouping by `(block_no, line_no)` instead of `O(W*L)` nested loops

Also supports JSON flag-map adapters, Markdown/text quote flag lists, and monotonic
trigram/bigram + compactness-weighted `SequenceMatcher` alignment onto `.tex`/`.md`/`.docx`/`.txt`.
"""

from __future__ import annotations

from collections import Counter, defaultdict
import difflib
import json
from pathlib import Path
import re
import statistics
from typing import Any

from prose_humanizer.io_utils import canonical_sha256, read_json, read_text_utf8, sha256_text
from prose_humanizer.locks_and_freeze import (
    build_clean_sentence_locks,
    extract_document_vocabulary,
    parse_document,
    split_sentences,
)

# Exact Turnitin RGB signatures verified across all 9 real local reports
AI_CYAN_RGB = (0.320, 0.777, 0.855)
AI_PURPLE_RGB = (0.715, 0.547, 0.984)
AI_OPACITY_BAND = (0.25, 0.70)

SIM_MODERN_OPACITY_BAND = (0.08, 0.24)
SIM_BADGE_OPACITY_MIN = 0.85
SIM_MODERN_PALETTE = (
    ("blue", (0.047, 0.469, 0.809)),
    ("teal", (0.000, 0.500, 0.590)),
    ("purple", (0.512, 0.375, 0.828)),
    ("green", (0.152, 0.531, 0.160)),
    ("orange", (0.738, 0.355, 0.055)),
)

TURNITIN_BANNER_RE = re.compile(
    r"(?:trn:oid:::\d+:\d+|Page\s+\d+\s+of\s+\d+\s*[-–—]\s*(?:AI\s+Writing|Integrity|Similarity|Cover|Originality)|"
    r"AI\s+Writing\s+Submission|Similarity\s+Report\s+ID|Submission\s+ID\s+trn:oid)",
    re.IGNORECASE,
)

REFERENCES_HEADING_RE = re.compile(
    r"^(?:\d+\.?\s*)?(?:REFERENCES|BIBLIOGRAPHY|WORKS\s+CITED|LITERATURE\s+CITED)\s*$",
    re.IGNORECASE,
)

TOP_SOURCES_HEADING_RE = re.compile(
    r"^(?:TOP\s+SOURCES|PRIMARY\s+SOURCES|ORIGINALITY\s+REPORT|MATCH\s+OVERVIEW)\b",
    re.IGNORECASE,
)

# Common English prefixes that retain hyphens when broken across lines if not in source_vocab
_HYPHEN_KEEP_PREFIXES = frozenset({
    "non", "multi", "cross", "inter", "intra", "sub", "pre", "post", "re", "co", "self",
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "high", "low", "full", "half", "long", "short", "real", "open", "end", "out", "in",
    "heavy", "small", "large", "single", "double", "triple", "per", "bit", "class", "model",
    "quantum", "classical", "patient", "hospital", "center", "site", "fold", "shot", "qubit",
    "conformal", "label", "feature", "hardware", "noise", "error", "data", "deep", "semi",
})

_LIGATURES = {
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\u00a0": " ",
}


def _clean_ligatures(text: str) -> str:
    for k, v in _LIGATURES.items():
        if k in text:
            text = text.replace(k, v)
    return text


def _rgb_dist(c1: tuple[float, float, float], c2: tuple[float, float, float]) -> float:
    return max(abs(c1[0] - c2[0]), abs(c1[1] - c2[1]), abs(c1[2] - c2[2]))


def _rect_overlap_ratio(word_rect: tuple[float, float, float, float], hl_rects: list[tuple[float, float, float, float]]) -> float:
    """Compute fraction of word bounding box area covered by union-approximated highlight rects."""
    wx0, wy0, wx1, wy1 = word_rect
    w_area = max((wx1 - wx0) * (wy1 - wy0), 1e-6)
    best = 0.0
    total = 0.0
    for rx0, ry0, rx1, ry1 in hl_rects:
        if rx1 <= wx0 or rx0 >= wx1 or ry1 <= wy0 or ry0 >= wy1:
            continue
        ix0 = max(wx0, rx0)
        iy0 = max(wy0, ry0)
        ix1 = min(wx1, rx1)
        iy1 = min(wy1, ry1)
        if ix1 > ix0 and iy1 > iy0:
            ov = ((ix1 - ix0) * (iy1 - iy0)) / w_area
            if ov > best:
                best = ov
            total += ov
    return min(1.0, max(best, total))


def _is_inside_any(rect: tuple[float, float, float, float], boxes: list[tuple[float, float, float, float]], tol: float = 2.0) -> bool:
    cx = 0.5 * (rect[0] + rect[2])
    cy = 0.5 * (rect[1] + rect[3])
    for x0, y0, x1, y1 in boxes:
        if (x0 - tol) <= cx <= (x1 + tol) and (y0 - tol) <= cy <= (y1 + tol):
            return True
    return False


def _detect_turnitin_pdf_format(doc: Any) -> dict[str, Any]:
    """Auto-detect Turnitin PDF report format (`AI_V2_DUAL`, `AI_V3_UNIFIED`, `SIM_MODERN`, `SIM_CLASSIC`)."""
    n_pages = len(doc)
    p1_text = doc[0].get_text("text") if n_pages >= 1 else ""
    p2_text = doc[1].get_text("text") if n_pages >= 2 else ""
    tail_text = "\n".join(doc[i].get_text("text") for i in range(max(0, n_pages - 2), n_pages))

    submission_id = None
    m_oid = re.search(r"(trn:oid:::\d+:\d+|oid:\d+:\d+)", p1_text + "\n" + p2_text)
    if m_oid:
        submission_id = m_oid.group(1)
    else:
        m_sid = re.search(r"Submission\s+ID[:\s]+([A-Za-z0-9:_-]+)", p1_text, re.IGNORECASE)
        if m_sid:
            submission_id = m_sid.group(1)

    reported_ai_pct = None
    reported_cyan_pct = None
    reported_purple_pct = None
    reported_sim_pct = None

    # Parse AI overview percentages
    m_ai = re.search(r"(\d{1,3})%\s*(?:detected\s+as\s+AI|qualifying\s+text)", p2_text, re.IGNORECASE)
    if not m_ai:
        m_ai = re.search(r"(\d{1,3})%\s*detected\s+as\s+AI", p1_text + "\n" + p2_text, re.IGNORECASE)
    if m_ai:
        reported_ai_pct = int(m_ai.group(1))

    m_cyan = re.search(r"(\d{1,3})%\s*(?:AI-generated\s+only|Likely\s+generated)", p2_text, re.IGNORECASE)
    if m_cyan:
        reported_cyan_pct = int(m_cyan.group(1))
    m_purp = re.search(r"(\d{1,3})%\s*(?:AI-generated\s+text\s+that\s+was\s+AI-paraphrased|AI-paraphrased)", p2_text, re.IGNORECASE)
    if m_purp:
        reported_purple_pct = int(m_purp.group(1))

    m_sim = re.search(r"(\d{1,3})%\s*(?:Overall\s+Similarity|SIMILARITY\s+INDEX)", p1_text + "\n" + tail_text, re.IGNORECASE)
    if m_sim:
        reported_sim_pct = int(m_sim.group(1))

    # Check body rasterization for SIM_CLASSIC (Fix #6)
    body_sample_indices = list(range(1, min(n_pages, 5)))
    raster_body_pages = 0
    for idx in body_sample_indices:
        pg = doc[idx]
        txt = pg.get_text("text").strip()
        if len(txt) < 50 and len(pg.get_images()) >= 1:
            raster_body_pages += 1

    p2_low = p2_text.lower()
    p1_low = p1_text.lower()
    tail_low = tail_text.lower()

    if "detected as ai" in p2_low or "ai writing" in p1_low or "ai writing" in p2_low:
        if "ai-paraphrased" in p2_low or "ai paraphrased" in p2_low:
            fmt = "AI_V2_DUAL"
        else:
            fmt = "AI_V3_UNIFIED"
        body_start_idx = 2 if n_pages > 2 else 0
        body_end_idx = n_pages
    elif raster_body_pages > 0 and (
        "originality report" in tail_low
        or "submission id" in p1_low
        or "similarity index" in tail_low
    ):
        fmt = "SIM_CLASSIC"
        body_start_idx = 1 if n_pages > 1 else 0
        body_end_idx = max(body_start_idx + 1, n_pages - 1)
    elif "similarity report" in p1_low or "overall similarity" in p1_low or "top sources" in tail_low:
        fmt = "SIM_MODERN"
        body_start_idx = 1 if n_pages > 1 else 0
        body_end_idx = n_pages
        # Stop before TOP SOURCES appendix
        for idx in range(body_start_idx, n_pages):
            ptxt = doc[idx].get_text("text")
            first_lines = "\n".join(ptxt.splitlines()[:12])
            if TOP_SOURCES_HEADING_RE.search(first_lines):
                body_end_idx = idx
                break
    else:
        # Fallback inspection by highlight opacity distribution
        has_purple = False
        has_sim_low_op = False
        for idx in range(min(n_pages, 6)):
            for drw in doc[idx].get_drawings():
                fill = drw.get("fill")
                op = drw.get("fill_opacity")
                if not fill or len(fill) != 3 or op is None:
                    continue
                rgb = (float(fill[0]), float(fill[1]), float(fill[2]))
                if AI_OPACITY_BAND[0] <= op <= AI_OPACITY_BAND[1] and _rgb_dist(rgb, AI_PURPLE_RGB) <= 0.07:
                    has_purple = True
                if SIM_MODERN_OPACITY_BAND[0] <= op <= SIM_MODERN_OPACITY_BAND[1]:
                    has_sim_low_op = True
        if raster_body_pages > 0:
            fmt = "SIM_CLASSIC"
            body_start_idx = 1 if n_pages > 1 else 0
            body_end_idx = n_pages
        elif has_sim_low_op:
            fmt = "SIM_MODERN"
            body_start_idx = 1 if n_pages > 1 else 0
            body_end_idx = n_pages
        elif has_purple:
            fmt = "AI_V2_DUAL"
            body_start_idx = 2 if n_pages > 2 else 0
            body_end_idx = n_pages
        else:
            fmt = "AI_V3_UNIFIED"
            body_start_idx = 2 if n_pages > 2 else 0
            body_end_idx = n_pages

    return {
        "report_format": fmt,
        "page_count": n_pages,
        "body_page_start_1based": body_start_idx + 1,
        "body_page_end_1based": body_end_idx,
        "body_start_idx": body_start_idx,
        "body_end_idx": body_end_idx,
        "submission_id": submission_id,
        "reported_ai_pct": reported_ai_pct,
        "reported_cyan_pct": reported_cyan_pct,
        "reported_purple_pct": reported_purple_pct,
        "reported_similarity_pct": reported_sim_pct,
        "raster_body_pages_sampled": raster_body_pages,
    }


def _extract_page_highlight_layers(page: Any, report_format: str) -> dict[str, Any]:
    """Extract format- and opacity-gated highlight rectangles (fixes #1 and #7)."""
    cyan_rects: list[tuple[float, float, float, float]] = []
    purple_rects: list[tuple[float, float, float, float]] = []
    sim_rects: list[tuple[float, float, float, float]] = []
    badge_rects: list[tuple[float, float, float, float]] = []
    red_raster_rects: list[tuple[float, float, float, float]] = []

    for drw in page.get_drawings():
        fill = drw.get("fill")
        rect = drw.get("rect")
        if not fill or len(fill) != 3 or rect is None:
            continue
        op = drw.get("fill_opacity")
        if op is None:
            op = 1.0
        op = float(op)
        rgb = (float(fill[0]), float(fill[1]), float(fill[2]))
        r_tuple = (float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1))
        w = r_tuple[2] - r_tuple[0]
        h = r_tuple[3] - r_tuple[1]
        if w < 1.5 or h < 2.0:
            continue

        if report_format in ("AI_V2_DUAL", "AI_V3_UNIFIED"):
            if AI_OPACITY_BAND[0] <= op <= AI_OPACITY_BAND[1]:
                if _rgb_dist(rgb, AI_CYAN_RGB) <= 0.06:
                    cyan_rects.append(r_tuple)
                elif _rgb_dist(rgb, AI_PURPLE_RGB) <= 0.08:
                    purple_rects.append(r_tuple)
        elif report_format == "SIM_MODERN":
            if SIM_MODERN_OPACITY_BAND[0] <= op <= SIM_MODERN_OPACITY_BAND[1]:
                if any(_rgb_dist(rgb, pal_rgb) <= 0.09 for _, pal_rgb in SIM_MODERN_PALETTE):
                    sim_rects.append(r_tuple)
            elif op >= SIM_BADGE_OPACITY_MIN and w <= 32.0 and h <= 24.0:
                if any(_rgb_dist(rgb, pal_rgb) <= 0.12 for _, pal_rgb in SIM_MODERN_PALETTE):
                    badge_rects.append(r_tuple)
        elif report_format == "SIM_CLASSIC":
            if op >= 0.85 and rgb[0] >= 0.85 and rgb[1] <= 0.20 and rgb[2] <= 0.20:
                red_raster_rects.append(r_tuple)

    return {
        "cyan_rects": cyan_rects,
        "purple_rects": purple_rects,
        "sim_rects": sim_rects,
        "badge_rects": badge_rects,
        "red_raster_rects": red_raster_rects,
    }


def _estimate_body_font_size(doc: Any, start_idx: int, end_idx: int) -> float:
    """Fix #3: Font-agnostic modal body font size `S_body` from middle 60% of body pages."""
    body_indices = list(range(start_idx, end_idx))
    if not body_indices:
        return 10.0
    n = len(body_indices)
    lo = int(n * 0.2)
    hi = max(lo + 1, int(n * 0.8))
    sample_indices = body_indices[lo:hi]
    sizes: list[float] = []
    for idx in sample_indices:
        page = doc[idx]
        H = float(page.rect.height)
        pdict = page.get_text("dict")
        for blk in pdict.get("blocks", []):
            if blk.get("type") != 0:
                continue
            for ln in blk.get("lines", []):
                bbox = ln.get("bbox", (0, 0, 0, 0))
                if bbox[1] < 0.062 * H or bbox[3] > 0.942 * H:
                    continue
                line_text = "".join(sp.get("text", "") for sp in ln.get("spans", []))
                if len(line_text.split()) >= 8:
                    for sp in ln.get("spans", []):
                        st = sp.get("text", "").strip()
                        if st and len(st) >= 3:
                            sizes.append(round(float(sp.get("size", 10.0)), 1))
    if not sizes:
        return 10.0
    return float(statistics.median(sizes))


def _dehyphenate_join(left: str, right: str, source_vocab: set[str] | None = None) -> str:
    """Fix #8: Source-vocab-aware de-hyphenation across line breaks."""
    stem = left[:-1]  # strip trailing '-'
    m_l = re.search(r"([A-Za-z]+)$", stem)
    m_r = re.match(r"^([A-Za-z]+)", right)
    if not m_l or not m_r:
        return left + right
    lw = m_l.group(1).lower()
    rw = m_r.group(1).lower()
    kept = f"{lw}-{rw}"
    joined = f"{lw}{rw}"
    if source_vocab:
        if kept in source_vocab and joined not in source_vocab:
            return left + right
        if joined in source_vocab:
            return stem + right
    if lw in _HYPHEN_KEEP_PREFIXES:
        return left + right
    return stem + right


def _quantile_sorted(sorted_vals: list[float], q: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    pos = q * (len(sorted_vals) - 1)
    lo = int(pos)
    hi = min(len(sorted_vals) - 1, lo + 1)
    frac = pos - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def _iqr(vals: list[float]) -> float:
    if len(vals) < 2:
        return 0.0
    s = sorted(float(v) for v in vals)
    return _quantile_sorted(s, 0.75) - _quantile_sorted(s, 0.25)


def _weighted_median(pairs: list[tuple[float, int]]) -> float:
    """Character-length-weighted median font size so inline math subscripts do not skew body lines."""
    if not pairs:
        return 10.0
    ordered = sorted(pairs, key=lambda kv: kv[0])
    total_w = sum(max(1, w) for _, w in ordered)
    half = 0.5 * total_w
    acc = 0.0
    for val, w in ordered:
        acc += max(1, w)
        if acc >= half:
            return float(val)
    return float(ordered[-1][0])


def _count_alpha_words(words: list[tuple[float, float, float, float, str, int]]) -> int:
    return sum(1 for t in words if re.search(r"[A-Za-z]{2,}", t[4]))


def _extract_page_graphic_boxes(page: Any, W: float, H: float) -> list[tuple[float, float, float, float]]:
    """Extract figure/plot graphic bounding boxes (ignoring Turnitin highlights and full-page frames)."""
    boxes: list[tuple[float, float, float, float]] = []
    page_area = max(W * H, 1.0)
    for drw in page.get_drawings():
        rect = drw.get("rect")
        if rect is None:
            continue
        x0, y0, x1, y1 = float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1)
        bw, bh = x1 - x0, y1 - y0
        if bw < 60.0 or bh < 45.0:
            continue
        if (bw * bh) > 0.85 * page_area:
            continue
        # Exclude Turnitin highlight overlay rectangles
        fill = drw.get("fill")
        op = drw.get("fill_opacity")
        if fill and len(fill) == 3 and op is not None:
            rgb = (float(fill[0]), float(fill[1]), float(fill[2]))
            opf = float(op)
            if AI_OPACITY_BAND[0] <= opf <= AI_OPACITY_BAND[1] and (
                _rgb_dist(rgb, AI_CYAN_RGB) <= 0.07 or _rgb_dist(rgb, AI_PURPLE_RGB) <= 0.09
            ):
                continue
            if SIM_MODERN_OPACITY_BAND[0] <= opf <= SIM_MODERN_OPACITY_BAND[1] and any(
                _rgb_dist(rgb, pal_rgb) <= 0.10 for _, pal_rgb in SIM_MODERN_PALETTE
            ):
                continue
        boxes.append((x0, y0, x1, y1))

    try:
        for img in page.get_image_info():
            bb = img.get("bbox")
            if not bb or len(bb) != 4:
                continue
            x0, y0, x1, y1 = float(bb[0]), float(bb[1]), float(bb[2]), float(bb[3])
            if y1 < 0.062 * H or y0 > 0.942 * H:
                continue
            if (x1 - x0) >= 50.0 and (y1 - y0) >= 40.0 and ((x1 - x0) * (y1 - y0)) <= 0.85 * page_area:
                boxes.append((x0, y0, x1, y1))
    except Exception:
        pass
    return boxes


def _order_lines_with_gutter_detection(
    lines: list[dict[str, Any]],
    page_w: float,
    is_landscape: bool,
    s_body: float = 10.0,
    graphic_boxes: list[tuple[float, float, float, float]] | None = None,
) -> tuple[list[dict[str, Any]], bool]:
    """Fix #2, #5 & ING-2: Prose-gated automatic 2-column gutter detection returning `(ordered_lines, is_two_col)`."""
    if is_landscape or len(lines) < 12:
        ordered = sorted(lines, key=lambda ln: (round(ln["y0"], 1), round(ln["x0"], 1)))
        return ordered, False

    mid = page_w * 0.50
    left_lines: list[dict[str, Any]] = []
    right_lines: list[dict[str, Any]] = []
    wide_lines: list[dict[str, Any]] = []

    for ln in lines:
        x0, x1 = ln["x0"], ln["x1"]
        width = x1 - x0
        if width > page_w * 0.54 and x0 < mid * 0.85 and x1 > mid * 1.15:
            wide_lines.append(ln)
        elif x1 <= mid * 1.04:
            left_lines.append(ln)
        elif x0 >= mid * 0.96:
            right_lines.append(ln)
        else:
            wide_lines.append(ln)

    gboxes = graphic_boxes or []
    min_prose_sz = 0.88 * float(s_body)

    def _is_col_prose(ln: dict[str, Any]) -> bool:
        if float(ln.get("median_size", s_body)) < min_prose_sz:
            return False
        if _count_alpha_words(ln["words"]) < 5:
            return False
        if gboxes and _is_inside_any((ln["x0"], ln["y0"], ln["x1"], ln["y1"]), gboxes, tol=2.0):
            return False
        return True

    left_prose = [ln for ln in left_lines if _is_col_prose(ln)]
    right_prose = [ln for ln in right_lines if _is_col_prose(ln)]
    wide_prose = [ln for ln in wide_lines if _is_col_prose(ln)]

    is_two_col = (
        len(left_prose) >= 10
        and len(right_prose) >= 10
        and _iqr([ln["x0"] for ln in left_prose]) <= 18.0
        and _iqr([ln["x0"] for ln in right_prose]) <= 18.0
        and (len(left_prose) + len(right_prose)) > 2 * len(wide_prose)
    )
    if not is_two_col:
        ordered = sorted(lines, key=lambda ln: (round(ln["y0"], 1), round(ln["x0"], 1)))
        return ordered, False

    col_y_min = min(ln["y0"] for ln in (left_prose + right_prose))
    col_y_max = max(ln["y1"] for ln in (left_prose + right_prose))

    full_top = [ln for ln in wide_lines if ln["y1"] <= col_y_min + 6.0]
    full_bottom = [ln for ln in wide_lines if ln["y0"] >= col_y_max - 6.0]
    mid_wide = [ln for ln in wide_lines if ln not in full_top and ln not in full_bottom]

    # Put any mid-page spanning headers/captions into top or bottom relative to vertical midpoint
    mid_y = 0.5 * (col_y_min + col_y_max)
    for ln in mid_wide:
        if ln["y0"] < mid_y:
            full_top.append(ln)
        else:
            full_bottom.append(ln)

    key = lambda ln: (round(ln["y0"], 1), round(ln["x0"], 1))
    ordered = (
        sorted(full_top, key=key)
        + sorted(left_lines, key=key)
        + sorted(right_lines, key=key)
        + sorted(full_bottom, key=key)
    )
    return ordered, True


def _parse_sim_modern_top_sources(doc: Any, start_idx: int) -> list[dict[str, Any]]:
    sources: list[dict[str, Any]] = []
    full = "\n".join(doc[i].get_text("text") for i in range(start_idx, len(doc)))
    for m in re.finditer(r"(?m)^\s*(\d{1,3})\s+([^\n]{4,120}?)\s+(\d{1,2}%|<1%)", full):
        sources.append({
            "source_id": m.group(1),
            "label": m.group(2).strip(),
            "match_pct": m.group(3),
        })
    return sources


def ingest_turnitin_pdf(
    pdf_path: str | Path,
    source_vocab: set[str] | None = None,
) -> dict[str, Any]:
    """Ingest any of the 4 Turnitin PDF report formats with all 9 legacy parser bug fixes."""
    try:
        import fitz  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "PyMuPDF (`pymupdf` / `fitz`) is required for Turnitin PDF ingestion. "
            "Install via `pip install pymupdf` or pass a pre-parsed JSON/Markdown flag map."
        ) from exc

    p = Path(pdf_path)
    doc = fitz.open(str(p))
    try:
        meta = _detect_turnitin_pdf_format(doc)
        fmt = meta["report_format"]

        # Fix #6: Legacy Turnitin Classic rasterized PDFs -> explicit status, NEVER silent 0%
        if fmt == "SIM_CLASSIC":
            total_red_rects = 0
            raster_pages = []
            for idx in range(meta["body_start_idx"], meta["body_end_idx"]):
                pg = doc[idx]
                layers = _extract_page_highlight_layers(pg, fmt)
                total_red_rects += len(layers["red_raster_rects"])
                if len(pg.get_text("text").strip()) < 50 and len(pg.get_images()) >= 1:
                    raster_pages.append(idx + 1)
            return {
                "schema_version": "turnitin_manifest_v1",
                "status": "REQUIRES_OCR_OR_SOURCE_OVERLAY",
                "error_code": "RASTERIZED_REPORT_DETECTED",
                "report_path": str(p),
                "report_format": fmt,
                "metadata": meta,
                "rasterized_pages": raster_pages,
                "opaque_red_match_rects": total_red_rects,
                "sentences": [],
                "windows_250w": [],
                "locks": [],
                "message": (
                    "Legacy Turnitin Classic report detected: body pages are rasterized image XObjects "
                    "with <50 searchable text characters. Export the modern Turnitin Similarity PDF or "
                    "run OCR / supply the source manuscript text for alignment."
                ),
            }

        s_body = _estimate_body_font_size(doc, meta["body_start_idx"], meta["body_end_idx"])

        total_cyan_rects = 0
        total_purple_rects = 0
        total_sim_rects = 0
        total_badge_digits_stripped = 0
        total_margin_linenumbers_stripped = 0
        two_col_pages: list[int] = []
        landscape_pages: list[int] = []

        # Stream of extracted body word tokens with highlight labels
        prose_tokens: list[dict[str, Any]] = []
        hit_references = False
        body_page_count = max(1, meta["body_end_idx"] - meta["body_start_idx"])

        for page_idx in range(meta["body_start_idx"], meta["body_end_idx"]):
            if hit_references:
                break
            page = doc[page_idx]
            page_no = page_idx + 1
            W = float(page.rect.width)
            H = float(page.rect.height)

            # Fix #5: Rotated landscape page detection
            is_landscape = (W > H + 50.0) or (int(getattr(page, "rotation", 0)) in (90, 270))
            if is_landscape:
                landscape_pages.append(page_no)

            layers = _extract_page_highlight_layers(page, fmt)
            c_rects = layers["cyan_rects"]
            p_rects = layers["purple_rects"]
            s_rects = layers["sim_rects"]
            b_rects = layers["badge_rects"]
            graphic_boxes = _extract_page_graphic_boxes(page, W, H)

            total_cyan_rects += len(c_rects)
            total_purple_rects += len(p_rects)
            total_sim_rects += len(s_rects)

            # Fix #7 & #9: Inspect spans from get_text("dict") to detect font sizes and white badge digits
            pdict = page.get_text("dict")
            line_meta: dict[tuple[int, int], dict[str, Any]] = {}
            white_badge_boxes: list[tuple[float, float, float, float, str]] = []

            for b_no, blk in enumerate(pdict.get("blocks", [])):
                if blk.get("type") != 0:
                    continue
                blk_id = int(blk.get("number", b_no))
                for l_no, ln in enumerate(blk.get("lines", [])):
                    bbox = ln.get("bbox", (0.0, 0.0, 0.0, 0.0))
                    spans = ln.get("spans", [])
                    size_weights: list[tuple[float, int]] = []
                    bold_chars = 0
                    total_chars = 0
                    for sp in spans:
                        st = sp.get("text", "")
                        if not st.strip():
                            continue
                        sp_bbox = tuple(float(v) for v in sp.get("bbox", bbox))
                        color = int(sp.get("color", 0))
                        # Fix #7: white `#ffffff` digit overlapping an opaque badge rect
                        if (
                            fmt == "SIM_MODERN"
                            and color == 0xFFFFFF
                            and re.fullmatch(r"\d{1,3}", st.strip())
                            and _is_inside_any(sp_bbox, b_rects, tol=3.0)
                        ):
                            white_badge_boxes.append((*sp_bbox, st.strip()))
                            continue
                        st_len = len(st.strip())
                        size_weights.append((float(sp.get("size", s_body)), st_len))
                        total_chars += st_len
                        flags = int(sp.get("flags", 0))
                        font_low = str(sp.get("font", "")).lower()
                        if (flags & 16) or "bold" in font_low:
                            bold_chars += st_len
                    line_meta[(blk_id, l_no)] = {
                        "x0": float(bbox[0]),
                        "y0": float(bbox[1]),
                        "x1": float(bbox[2]),
                        "y1": float(bbox[3]),
                        "median_size": _weighted_median(size_weights) if size_weights else s_body,
                        "is_bold": (bold_chars / max(total_chars, 1)) >= 0.70,
                    }

            # ING-3(a): Estimate body horizontal margins from alphabetic words to strip margin `\linenumbers`
            raw_page_words = page.get_text("words")
            alpha_x0s: list[float] = []
            alpha_x1s: list[float] = []
            for w_item in raw_page_words:
                wx0, wy0, wx1, wy1, wtxt, _, _, _ = w_item
                if wy0 < 0.062 * H or wy1 > 0.942 * H:
                    continue
                if len(wtxt) >= 3 and re.search(r"[A-Za-z]{2,}", wtxt):
                    alpha_x0s.append(float(wx0))
                    alpha_x1s.append(float(wx1))
            has_margin_bounds = len(alpha_x0s) >= 8
            if has_margin_bounds:
                alpha_x0s.sort()
                alpha_x1s.sort()
                body_x0_p05 = _quantile_sorted(alpha_x0s, 0.05)
                body_x1_p95 = _quantile_sorted(alpha_x1s, 0.95)
            else:
                body_x0_p05 = 0.0
                body_x1_p95 = W

            # Fix #9: O(W) linear word grouping directly by `(block_no, line_no)`
            words_by_line: dict[tuple[int, int], list[tuple[float, float, float, float, str, int]]] = defaultdict(list)
            for w_item in raw_page_words:
                wx0, wy0, wx1, wy1, wtxt, blk_no, ln_no, w_no = w_item
                # Fix #4: Relative normalized vertical header/footer crop
                if wy0 < 0.062 * H or wy1 > 0.942 * H:
                    continue
                w_stripped = str(wtxt).strip()
                # ING-3(a): Strip standalone left/right margin `\linenumbers`
                if has_margin_bounds and re.fullmatch(r"\d{1,4}", w_stripped):
                    if float(wx1) < body_x0_p05 - 4.0 or float(wx0) > body_x1_p95 + 4.0:
                        total_margin_linenumbers_stripped += 1
                        continue
                # Fix #7: Strip white badge digits from extracted prose while capturing source_id
                if fmt == "SIM_MODERN" and re.fullmatch(r"\d{1,3}", w_stripped):
                    if any(
                        _rect_overlap_ratio((wx0, wy0, wx1, wy1), [(bx0, by0, bx1, by1)]) >= 0.40
                        for bx0, by0, bx1, by1, _ in white_badge_boxes
                    ):
                        total_badge_digits_stripped += 1
                        continue
                words_by_line[(int(blk_no), int(ln_no))].append(
                    (float(wx0), float(wy0), float(wx1), float(wy1), _clean_ligatures(str(wtxt)), int(w_no))
                )

            # Build line records
            page_lines: list[dict[str, Any]] = []
            for key_bl, wlist in words_by_line.items():
                wlist.sort(key=lambda t: (t[5], t[0]))
                line_str = " ".join(t[4] for t in wlist).strip()
                if not line_str or TURNITIN_BANNER_RE.search(line_str):
                    continue
                lm = line_meta.get(key_bl)
                if lm is None:
                    lm = {
                        "x0": min(t[0] for t in wlist),
                        "y0": min(t[1] for t in wlist),
                        "x1": max(t[2] for t in wlist),
                        "y1": max(t[3] for t in wlist),
                        "median_size": s_body,
                        "is_bold": False,
                    }
                else:
                    # Recompute tight x0/x1 from surviving words (e.g. after margin line-number stripping)
                    lm = {
                        **lm,
                        "x0": min(t[0] for t in wlist),
                        "x1": max(t[2] for t in wlist),
                    }
                if lm["y0"] < 0.062 * H or lm["y1"] > 0.942 * H:
                    continue
                page_lines.append({
                    **lm,
                    "text": line_str,
                    "words": wlist,
                })

            # Fix #2, #5 & ING-2: Prose-gated column-aware reading order
            ordered_lines, is_two_col = _order_lines_with_gutter_detection(
                page_lines,
                W,
                is_landscape,
                s_body=s_body,
                graphic_boxes=graphic_boxes,
            )
            if is_two_col:
                two_col_pages.append(page_no)

            # Skip rotated landscape float pages from continuous body prose stream (Fix #5)
            if is_landscape:
                continue

            # Track nearest source badge for SIM_MODERN
            active_sim_source: str | None = None
            prev_kept_sz: float | None = None
            prev_kept_y1: float | None = None
            min_note_sz = max(7.5, s_body - 3.0)

            for ln in ordered_lines:
                txt = ln["text"].strip()
                # Check References cutoff (only after first 40% of body pages)
                rel_progress = (page_idx - meta["body_start_idx"]) / body_page_count
                if rel_progress >= 0.35 and REFERENCES_HEADING_RE.match(txt):
                    hit_references = True
                    break

                # Fix #3 & ING-3(b): Font-agnostic heading & tiny-label filtering while preserving `\footnotesize` `\tablenote` lines
                sz = ln["median_size"]
                n_w = len(ln["words"])
                n_alpha_w = _count_alpha_words(ln["words"])
                is_heading = (sz >= s_body + 0.8 and n_w <= 16) or (ln["is_bold"] and n_w <= 10 and not txt.endswith("."))
                in_graphic = bool(
                    graphic_boxes and _is_inside_any((ln["x0"], ln["y0"], ln["x1"], ln["y1"]), graphic_boxes, tol=2.0)
                )
                is_note_continuation = (
                    prev_kept_sz is not None
                    and prev_kept_y1 is not None
                    and not in_graphic
                    and n_alpha_w >= 2
                    and abs(sz - prev_kept_sz) <= 0.6
                    and -2.0 <= (ln["y0"] - prev_kept_y1) <= 16.0
                )
                if sz < min_note_sz:
                    is_tiny = True
                elif sz < s_body - 1.5:
                    is_tiny = not ((n_alpha_w >= 6 and not in_graphic) or is_note_continuation)
                else:
                    is_tiny = False

                if is_heading or is_tiny:
                    continue
                prev_kept_sz = sz
                prev_kept_y1 = ln["y1"]

                for idx_w, (wx0, wy0, wx1, wy1, wtxt, _) in enumerate(ln["words"]):
                    wrect = (wx0, wy0, wx1, wy1)
                    c_ov = _rect_overlap_ratio(wrect, c_rects) if c_rects else 0.0
                    p_ov = _rect_overlap_ratio(wrect, p_rects) if p_rects else 0.0
                    s_ov = _rect_overlap_ratio(wrect, s_rects) if s_rects else 0.0

                    # Fix #1: Dual-layer Cyan + Purple priority
                    if p_ov >= 0.30 and p_ov >= c_ov:
                        lbl = "PURPLE"
                    elif c_ov >= 0.30:
                        lbl = "CYAN"
                    elif s_ov >= 0.30:
                        lbl = "SIMILARITY"
                    else:
                        lbl = "WHITE"

                    sim_src = None
                    if lbl == "SIMILARITY" and white_badge_boxes:
                        # Associate nearest badge on same/preceding line
                        nearest = None
                        best_d = 1e9
                        for bx0, by0, bx1, by1, sid in white_badge_boxes:
                            if abs(by0 - wy0) <= 18.0 and bx0 <= wx0 + 8.0:
                                d = abs(wx0 - bx1) + 2.0 * abs(wy0 - by0)
                                if d < best_d:
                                    best_d = d
                                    nearest = sid
                        if nearest is not None:
                            active_sim_source = nearest
                        sim_src = active_sim_source

                    # Fix #8: Source-vocab-aware line-break de-hyphenation
                    if (
                        idx_w == 0
                        and prose_tokens
                        and prose_tokens[-1]["page"] == page_no
                        and prose_tokens[-1]["text"].endswith("-")
                        and len(prose_tokens[-1]["text"]) >= 3
                        and re.match(r"^[A-Za-z]", wtxt)
                    ):
                        prev_tok = prose_tokens[-1]
                        prev_tok["text"] = _dehyphenate_join(prev_tok["text"], wtxt, source_vocab)
                        # Merge flag conservatively (keep stronger flag)
                        if prev_tok["label"] == "WHITE" and lbl != "WHITE":
                            prev_tok["label"] = lbl
                        continue

                    prose_tokens.append({
                        "text": wtxt,
                        "page": page_no,
                        "label": lbl,
                        "cyan_ov": round(c_ov, 3),
                        "purple_ov": round(p_ov, 3),
                        "sim_ov": round(s_ov, 3),
                        "source_id": sim_src,
                    })

        top_sources = (
            _parse_sim_modern_top_sources(doc, meta["body_end_idx"])
            if fmt == "SIM_MODERN" and meta["body_end_idx"] < len(doc)
            else []
        )
    finally:
        doc.close()

    sentences = _build_sentences_from_tokens(prose_tokens)
    windows_250w = _build_windows_250w_from_tokens(prose_tokens)
    locks = build_clean_sentence_locks(sentences)

    label_counts = Counter(s["label"] for s in sentences)
    win_counts = Counter(w["label"] for w in windows_250w)

    return {
        "schema_version": "turnitin_manifest_v1",
        "status": "OK",
        "report_path": str(p),
        "report_format": fmt,
        "metadata": {
            **meta,
            "estimated_body_font_size": round(s_body, 2),
            "total_cyan_rects": total_cyan_rects,
            "total_purple_rects": total_purple_rects,
            "total_sim_rects": total_sim_rects,
            "badge_digits_stripped": total_badge_digits_stripped,
            "margin_linenumbers_stripped": total_margin_linenumbers_stripped,
            "two_column_pages": two_col_pages,
            "landscape_pages": landscape_pages,
            "references_cutoff_triggered": hit_references,
            "top_sources": top_sources,
        },
        "summary": {
            "total_tokens": len(prose_tokens),
            "total_sentences": len(sentences),
            "sentence_label_counts": dict(label_counts),
            "window_250w_counts": dict(win_counts),
            "locked_clean_sentences": len(locks),
        },
        "sentences": sentences,
        "windows_250w": windows_250w,
        "locks": locks,
        "_token_stream": prose_tokens,
    }


def _classify_sentence_percentages(
    cyan_pct: float,
    purple_pct: float,
    sim_pct: float,
) -> tuple[str, str]:
    """Return `(label, lock_status)` using empirically verified `<15%` clean-lock threshold."""
    if purple_pct >= 15.0 and purple_pct >= cyan_pct:
        return "PURPLE", "EDITABLE_AI_PARAPHRASED"
    if cyan_pct >= 15.0:
        return "CYAN", "EDITABLE_AI_GENERATED"
    if sim_pct >= 25.0:
        return "SIMILARITY", "EDITABLE_SIMILARITY"
    return "WHITE", "LOCKED_CLEAN"


def _build_sentences_from_tokens(tokens: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Segment token stream into sentences preserving per-token highlight labels."""
    if not tokens:
        return []

    # Build character offsets so split_sentences maps cleanly back to token slices
    parts: list[str] = []
    tok_spans: list[tuple[int, int, int]] = []  # (char_start, char_end, tok_idx)
    cursor = 0
    for idx, t in enumerate(tokens):
        w = t["text"]
        if idx > 0:
            parts.append(" ")
            cursor += 1
        start = cursor
        parts.append(w)
        cursor += len(w)
        tok_spans.append((start, cursor, idx))

    full_text = "".join(parts)
    raw_sents = split_sentences(full_text, latex_aware=False)

    sentences: list[dict[str, Any]] = []
    search_pos = 0
    tok_ptr = 0
    n_toks = len(tok_spans)
    sid = 0

    for sent_txt in raw_sents:
        pos = full_text.find(sent_txt, search_pos)
        if pos < 0:
            continue
        end = pos + len(sent_txt)
        search_pos = end

        while tok_ptr < n_toks and tok_spans[tok_ptr][1] <= pos:
            tok_ptr += 1
        s_toks: list[dict[str, Any]] = []
        j = tok_ptr
        while j < n_toks and tok_spans[j][0] < end:
            s_toks.append(tokens[tok_spans[j][2]])
            j += 1

        if len(s_toks) < 4:
            continue

        n = len(s_toks)
        c_cnt = sum(1 for t in s_toks if t["label"] == "CYAN")
        p_cnt = sum(1 for t in s_toks if t["label"] == "PURPLE")
        s_cnt = sum(1 for t in s_toks if t["label"] == "SIMILARITY")

        cyan_pct = round(100.0 * c_cnt / n, 2)
        purple_pct = round(100.0 * p_cnt / n, 2)
        sim_pct = round(100.0 * s_cnt / n, 2)
        label, lock_status = _classify_sentence_percentages(cyan_pct, purple_pct, sim_pct)
        pages = sorted({t["page"] for t in s_toks})
        src_ids = sorted({t["source_id"] for t in s_toks if t.get("source_id")})

        sid += 1
        sentences.append({
            "sentence_id": f"T{sid:04d}",
            "pages": pages,
            "raw_text": sent_txt,
            "plain_text": sent_txt,
            "word_count": n,
            "cyan_pct": cyan_pct,
            "purple_pct": purple_pct,
            "similarity_pct": sim_pct,
            "label": label,
            "lock_status": lock_status,
            "similarity_source_ids": src_ids,
            "raw_sha256": sha256_text(sent_txt),
            "canonical_sha256": canonical_sha256(sent_txt),
        })

    return sentences


def _build_windows_250w_from_tokens(
    tokens: list[dict[str, Any]],
    window_words: int = 250,
    stride_words: int = 125,
) -> list[dict[str, Any]]:
    """Build Turnitin-native 250-word sliding windows with pure-label classification."""
    windows: list[dict[str, Any]] = []
    n = len(tokens)
    if n < 80:
        return windows

    wid = 0
    step = stride_words if n >= window_words else n
    starts = list(range(0, max(1, n - window_words + 1), step))
    for st in starts:
        chunk = tokens[st : st + window_words]
        if len(chunk) < 120:
            continue
        m = len(chunk)
        c_pct = 100.0 * sum(1 for t in chunk if t["label"] == "CYAN") / m
        p_pct = 100.0 * sum(1 for t in chunk if t["label"] == "PURPLE") / m
        s_pct = 100.0 * sum(1 for t in chunk if t["label"] == "SIMILARITY") / m
        w_pct = 100.0 - c_pct - p_pct - s_pct

        # Pure-label criterion (>=80% single class) matching Turnitin window benchmarks
        if p_pct >= 60.0:
            label = "PURPLE"
            is_pure = True
        elif c_pct >= 80.0:
            label = "CYAN"
            is_pure = True
        elif s_pct >= 50.0:
            label = "SIMILARITY"
            is_pure = True
        elif w_pct >= 85.0:
            label = "WHITE"
            is_pure = True
        else:
            label = "MIXED"
            is_pure = False

        wid += 1
        windows.append({
            "window_id": f"W{wid:04d}",
            "token_start": st,
            "token_end": st + m,
            "word_count": m,
            "pages": sorted({t["page"] for t in chunk}),
            "text": " ".join(t["text"] for t in chunk),
            "cyan_pct": round(c_pct, 2),
            "purple_pct": round(p_pct, 2),
            "similarity_pct": round(s_pct, 2),
            "white_pct": round(w_pct, 2),
            "label": label,
            "is_pure": is_pure,
        })
    return windows


# ---------------------------------------------------------------------------
# JSON & Markdown Flag-Map Ingestion Adapters
# ---------------------------------------------------------------------------
def ingest_turnitin_json(json_path: str | Path) -> dict[str, Any]:
    """Ingest native `turnitin_manifest_v1` OR legacy Turnitin report extraction script JSON flag maps."""
    p = Path(json_path)
    data = read_json(p)

    if isinstance(data, dict) and data.get("schema_version") == "turnitin_manifest_v1":
        return data

    sentences: list[dict[str, Any]] = []
    # Adapter 1: legacy span-manifest JSON (`blue_spans` / `locked_white_sentences`)
    if isinstance(data, dict) and ("blue_spans" in data or "sentences" in data):
        raw_sents = data.get("sentences", [])
        if raw_sents:
            for idx, s in enumerate(raw_sents, start=1):
                txt = s.get("plain_text") or s.get("raw_text") or s.get("text") or ""
                c_pct = float(s.get("cyan_pct", 100.0 if s.get("status", "").startswith("EDITABLE") else 0.0))
                p_pct = float(s.get("purple_pct", 0.0))
                sim_pct = float(s.get("similarity_pct", 0.0))
                label, lock_status = _classify_sentence_percentages(c_pct, p_pct, sim_pct)
                sentences.append({
                    "sentence_id": s.get("sentence_id", f"T{idx:04d}"),
                    "raw_text": s.get("raw_text", txt),
                    "plain_text": txt,
                    "word_count": len(txt.split()),
                    "cyan_pct": c_pct,
                    "purple_pct": p_pct,
                    "similarity_pct": sim_pct,
                    "label": s.get("label", label),
                    "lock_status": s.get("lock_status", lock_status),
                    "raw_sha256": s.get("raw_sha256") or sha256_text(s.get("raw_text", txt)),
                    "canonical_sha256": s.get("canonical_sha256") or canonical_sha256(txt),
                })
        else:
            idx = 0
            for sp in data.get("blue_spans", []):
                txt = sp.get("blue_plain_text") or sp.get("plain_text") or ""
                for s_txt in split_sentences(txt, latex_aware=False):
                    idx += 1
                    sentences.append({
                        "sentence_id": f"T{idx:04d}",
                        "raw_text": s_txt,
                        "plain_text": s_txt,
                        "word_count": len(s_txt.split()),
                        "cyan_pct": float(sp.get("cyan_pct_mean", 100.0)),
                        "purple_pct": 0.0,
                        "similarity_pct": 0.0,
                        "label": "CYAN",
                        "lock_status": "EDITABLE_AI_GENERATED",
                        "raw_sha256": sha256_text(s_txt),
                        "canonical_sha256": canonical_sha256(s_txt),
                    })
    # Adapter 2: list of `{text, label}` or `flagged_excerpts`
    elif isinstance(data, dict) and "flagged_excerpts" in data:
        for idx, item in enumerate(data["flagged_excerpts"], start=1):
            txt = item if isinstance(item, str) else item.get("text", "")
            lbl = "CYAN" if isinstance(item, str) else str(item.get("label", "CYAN")).upper()
            c_pct = 100.0 if lbl == "CYAN" else 0.0
            p_pct = 100.0 if lbl == "PURPLE" else 0.0
            s_pct = 100.0 if lbl == "SIMILARITY" else 0.0
            label, lock_status = _classify_sentence_percentages(c_pct, p_pct, s_pct)
            sentences.append({
                "sentence_id": f"T{idx:04d}",
                "raw_text": txt,
                "plain_text": txt,
                "word_count": len(txt.split()),
                "cyan_pct": c_pct,
                "purple_pct": p_pct,
                "similarity_pct": s_pct,
                "label": label,
                "lock_status": lock_status,
                "raw_sha256": sha256_text(txt),
                "canonical_sha256": canonical_sha256(txt),
            })

    locks = build_clean_sentence_locks(sentences)
    return {
        "schema_version": "turnitin_manifest_v1",
        "status": "OK",
        "report_path": str(p),
        "report_format": "JSON_ADAPTER",
        "metadata": {"source_schema": data.get("schema_version") if isinstance(data, dict) else "list"},
        "summary": {
            "total_sentences": len(sentences),
            "sentence_label_counts": dict(Counter(s["label"] for s in sentences)),
            "locked_clean_sentences": len(locks),
        },
        "sentences": sentences,
        "windows_250w": [],
        "locks": locks,
    }


def ingest_turnitin_markdown(md_path: str | Path) -> dict[str, Any]:
    """Ingest Markdown/text flag lists (`## Flagged` / `> quote` / `[CYAN]` / `[PURPLE]` / `[WHITE]`)."""
    p = Path(md_path)
    raw = read_text_utf8(p)
    sentences: list[dict[str, Any]] = []
    current_label = "CYAN"
    idx = 0

    for raw_line in raw.splitlines():
        s = raw_line.strip()
        if not s:
            continue
        m_head = re.match(r"^#{1,6}\s+(.+)$", s)
        if m_head:
            h_low = m_head.group(1).lower()
            if "purple" in h_low or "paraphras" in h_low:
                current_label = "PURPLE"
            elif "similar" in h_low or "plagiar" in h_low:
                current_label = "SIMILARITY"
            elif "clean" in h_low or "white" in h_low or "locked" in h_low:
                current_label = "WHITE"
            else:
                current_label = "CYAN"
            continue

        line_label = current_label
        m_tag = re.match(r"^\[?(CYAN|PURPLE|WHITE|SIMILARITY)\]?[:\s]+(.+)$", s, re.IGNORECASE)
        if m_tag:
            line_label = m_tag.group(1).upper()
            body = m_tag.group(2).strip()
        elif s.startswith(">"):
            body = s.lstrip(">").strip()
        elif s.startswith(("- ", "* ")):
            body = s[2:].strip()
        else:
            body = s

        for sent in split_sentences(body, latex_aware=False):
            if len(sent.split()) < 3:
                continue
            idx += 1
            c_pct = 100.0 if line_label == "CYAN" else 0.0
            p_pct = 100.0 if line_label == "PURPLE" else 0.0
            s_pct = 100.0 if line_label == "SIMILARITY" else 0.0
            lbl, lock_st = _classify_sentence_percentages(c_pct, p_pct, s_pct)
            sentences.append({
                "sentence_id": f"T{idx:04d}",
                "raw_text": sent,
                "plain_text": sent,
                "word_count": len(sent.split()),
                "cyan_pct": c_pct,
                "purple_pct": p_pct,
                "similarity_pct": s_pct,
                "label": lbl,
                "lock_status": lock_st,
                "raw_sha256": sha256_text(sent),
                "canonical_sha256": canonical_sha256(sent),
            })

    locks = build_clean_sentence_locks(sentences)
    return {
        "schema_version": "turnitin_manifest_v1",
        "status": "OK",
        "report_path": str(p),
        "report_format": "MARKDOWN_FLAG_MAP",
        "metadata": {},
        "summary": {
            "total_sentences": len(sentences),
            "sentence_label_counts": dict(Counter(s["label"] for s in sentences)),
            "locked_clean_sentences": len(locks),
        },
        "sentences": sentences,
        "windows_250w": [],
        "locks": locks,
    }


# ---------------------------------------------------------------------------
# Monotonic Trigram/Bigram + Compactness Alignment to Source Manuscript
# ---------------------------------------------------------------------------
def _norm_align_tokens(text: str) -> list[str]:
    clean = _clean_ligatures(text).lower()
    return re.findall(r"[a-z0-9]+", clean)


def align_turnitin_to_source(
    turnitin_manifest: dict[str, Any],
    source_path: str | Path,
) -> dict[str, Any]:
    """Align Turnitin token/sentence labels monotonically onto a source manuscript (`.tex`/`.md`/`.docx`/`.txt`)
    using `ng3`/`ng2` inverted-index voting + compactness-weighted `SequenceMatcher(autojunk=False)`.
    """
    parsed_doc = parse_document(source_path)

    # Build flat PDF/report token list with labels
    raw_stream = turnitin_manifest.get("_token_stream")
    pdf_tokens: list[tuple[str, str]] = []  # (norm_word, label)
    if raw_stream:
        for t in raw_stream:
            for sub in _norm_align_tokens(t["text"]):
                pdf_tokens.append((sub, t["label"]))
    else:
        for s in turnitin_manifest.get("sentences", []):
            lbl = s.get("label", "WHITE")
            for sub in _norm_align_tokens(s.get("plain_text", "")):
                pdf_tokens.append((sub, lbl))

    n_pdf = len(pdf_tokens)
    pdf_words = [w for w, _ in pdf_tokens]

    # Build trigram & bigram inverted indices
    ng3: dict[tuple[str, str, str], list[int]] = defaultdict(list)
    ng2: dict[tuple[str, str], list[int]] = defaultdict(list)
    for i in range(max(0, n_pdf - 2)):
        ng3[(pdf_words[i], pdf_words[i + 1], pdf_words[i + 2])].append(i)
    for i in range(max(0, n_pdf - 1)):
        ng2[(pdf_words[i], pdf_words[i + 1])].append(i)

    aligned_sentences: list[dict[str, Any]] = []
    expected_pos = 0

    for s in parsed_doc["sentences"]:
        s_toks = _norm_align_tokens(s["plain_text"])
        m = len(s_toks)
        if m == 0 or n_pdf == 0:
            aligned_sentences.append({
                **s,
                "pdf_match_ratio": 0.0,
                "cyan_pct": 0.0,
                "purple_pct": 0.0,
                "similarity_pct": 0.0,
                "label": "UNMATCHED_NEW",
                "lock_status": "UNMATCHED_NEW",
            })
            continue

        votes: Counter[int] = Counter()
        if m >= 3:
            for offset in range(m - 2):
                hits = ng3.get((s_toks[offset], s_toks[offset + 1], s_toks[offset + 2]), [])
                if 0 < len(hits) <= 25:
                    for h in hits:
                        est = max(0, h - offset)
                        votes[(est // 4) * 4] += 1
        if not votes and m >= 2:
            for offset in range(m - 1):
                hits = ng2.get((s_toks[offset], s_toks[offset + 1]), [])
                if 0 < len(hits) <= 40:
                    for h in hits:
                        est = max(0, h - offset)
                        votes[(est // 4) * 4] += 1

        # Top-12 candidate offset windows (prefer closer to monotonic cursor on ties)
        cand_starts = [
            pos for pos, _ in sorted(
                votes.items(),
                key=lambda kv: (-kv[1], abs(kv[0] - expected_pos)),
            )[:12]
        ]
        if not cand_starts and n_pdf > 0:
            cand_starts = [max(0, expected_pos - 20)]

        best_score = -1.0
        best_ratio = 0.0
        best_indices: list[int] = []
        best_s_indices: list[int] = []

        for est in cand_starts:
            win_lo = max(0, est - 12)
            win_hi = min(n_pdf, int(est + 1.5 * m + 20))
            sub_pdf = pdf_words[win_lo:win_hi]
            sm = difflib.SequenceMatcher(None, s_toks, sub_pdf, autojunk=False)
            matched_pairs: list[tuple[int, int]] = []  # (src_idx, pdf_idx)
            for blk in sm.get_matching_blocks():
                if blk.size > 0:
                    for k in range(blk.size):
                        matched_pairs.append((blk.a + k, win_lo + blk.b + k))
            if not matched_pairs:
                continue

            # Split into contiguous segments with gap <= 18 tokens (keeps out intervening floats!)
            segments: list[list[tuple[int, int]]] = [[matched_pairs[0]]]
            for pair in matched_pairs[1:]:
                if pair[1] - segments[-1][-1][1] <= 18:
                    segments[-1].append(pair)
                else:
                    segments.append([pair])
            main_seg_pairs = max(segments, key=len)
            main_seg = [p_i for _, p_i in main_seg_pairs]

            match_ratio = len(main_seg) / max(m, 1)
            span_len = max(1, main_seg[-1] - main_seg[0] + 1)
            compactness = min(1.0, len(main_seg) / span_len)
            score = 0.80 * match_ratio + 0.20 * compactness
            if score > best_score:
                best_score = score
                best_ratio = match_ratio
                best_indices = main_seg
                best_s_indices = [s_i for s_i, _ in main_seg_pairs]

        # Stitch sentences split across a top-of-page `[t]` float (e.g., bottom of page P + after Table/Fig on P+1)
        stitched_across_float = False
        if best_ratio >= 0.40 and best_ratio < 0.88 and best_indices and best_s_indices:
            first_s = best_s_indices[0]
            last_s = best_s_indices[-1]
            # Check unmatched prefix (tokens before first_s) earlier in PDF stream
            if first_s >= 3:
                pre_toks = s_toks[:first_s]
                search_lo = max(0, best_indices[0] - 550)
                search_hi = best_indices[0]
                if search_hi - search_lo >= len(pre_toks):
                    sub_pre = pdf_words[search_lo:search_hi]
                    sm_pre = difflib.SequenceMatcher(None, pre_toks, sub_pre, autojunk=False)
                    pre_idx = [
                        search_lo + blk.b + k
                        for blk in sm_pre.get_matching_blocks()
                        if blk.size > 0
                        for k in range(blk.size)
                    ]
                    if len(pre_idx) >= max(3, int(0.75 * len(pre_toks))):
                        pre_span = max(1, pre_idx[-1] - pre_idx[0] + 1)
                        if len(pre_idx) / pre_span >= 0.70:
                            best_indices = pre_idx + best_indices
                            best_ratio = min(1.0, len(best_indices) / max(m, 1))
                            stitched_across_float = True
            # Check unmatched suffix (tokens after last_s) later in PDF stream
            if (m - 1 - last_s) >= 3:
                suf_toks = s_toks[last_s + 1 :]
                search_lo = best_indices[-1] + 1
                search_hi = min(n_pdf, best_indices[-1] + 550)
                if search_hi - search_lo >= len(suf_toks):
                    sub_suf = pdf_words[search_lo:search_hi]
                    sm_suf = difflib.SequenceMatcher(None, suf_toks, sub_suf, autojunk=False)
                    suf_idx = [
                        search_lo + blk.b + k
                        for blk in sm_suf.get_matching_blocks()
                        if blk.size > 0
                        for k in range(blk.size)
                    ]
                    if len(suf_idx) >= max(3, int(0.75 * len(suf_toks))):
                        suf_span = max(1, suf_idx[-1] - suf_idx[0] + 1)
                        if len(suf_idx) / suf_span >= 0.70:
                            best_indices = best_indices + suf_idx
                            best_ratio = min(1.0, len(best_indices) / max(m, 1))
                            stitched_across_float = True

        if best_ratio >= 0.55 and best_indices:
            expected_pos = best_indices[-1] + 1
            seg_lo, seg_hi = best_indices[0], best_indices[-1] + 1
            matched_labels = [pdf_tokens[i][1] for i in best_indices]
            span_labels = [pdf_tokens[i][1] for i in range(seg_lo, seg_hi)]

            def _pct(lbls: list[str], target: str) -> float:
                return 100.0 * sum(1 for x in lbls if x == target) / max(len(lbls), 1)

            # ING-5: Avoid intervening-line gap bleed on clean captions/sentences when main_seg has
            # strong direct token match (>= 75%) across an intervening gap (> 6 tokens) or stitched across a float
            max_gap = max(
                (best_indices[k] - best_indices[k - 1] - 1 for k in range(1, len(best_indices))),
                default=0,
            )
            total_gap = (seg_hi - seg_lo) - len(best_indices)
            use_matched_only = stitched_across_float or (
                (len(best_indices) >= 0.75 * m) and (max_gap > 6 or total_gap > 6)
            )

            if use_matched_only:
                cyan_pct = round(_pct(matched_labels, "CYAN"), 2)
                purple_pct = round(_pct(matched_labels, "PURPLE"), 2)
                sim_pct = round(_pct(matched_labels, "SIMILARITY"), 2)
            else:
                cyan_pct = round(max(_pct(matched_labels, "CYAN"), _pct(span_labels, "CYAN")), 2)
                purple_pct = round(max(_pct(matched_labels, "PURPLE"), _pct(span_labels, "PURPLE")), 2)
                sim_pct = round(max(_pct(matched_labels, "SIMILARITY"), _pct(span_labels, "SIMILARITY")), 2)
            lbl, lock_st = _classify_sentence_percentages(cyan_pct, purple_pct, sim_pct)
        else:
            cyan_pct = 0.0
            purple_pct = 0.0
            sim_pct = 0.0
            lbl = "UNMATCHED_NEW"
            lock_st = "UNMATCHED_NEW"

        aligned_sentences.append({
            **s,
            "pdf_match_ratio": round(best_ratio, 4),
            "cyan_pct": cyan_pct,
            "purple_pct": purple_pct,
            "similarity_pct": sim_pct,
            "label": lbl,
            "lock_status": lock_st,
        })

    locks = build_clean_sentence_locks(aligned_sentences)
    return {
        "source_path": str(Path(source_path)),
        "source_format": parsed_doc["format"],
        "total_source_sentences": len(aligned_sentences),
        "label_counts": dict(Counter(s["label"] for s in aligned_sentences)),
        "lock_status_counts": dict(Counter(s["lock_status"] for s in aligned_sentences)),
        "locked_clean_count": len(locks),
        "sentences": aligned_sentences,
        "locks": locks,
        "structural_invariants": parsed_doc["structural_invariants"],
    }


def ingest_turnitin_report(
    report_path: str | Path,
    source_path: str | Path | None = None,
) -> dict[str, Any]:
    """Unified Mode A entrypoint accepting Turnitin PDF, JSON, or Markdown flag maps."""
    rp = Path(report_path)
    ext = rp.suffix.lower()

    source_vocab: set[str] | None = None
    if source_path is not None:
        parsed_src = parse_document(source_path)
        source_vocab = extract_document_vocabulary(parsed_src)

    if ext == ".pdf":
        manifest = ingest_turnitin_pdf(rp, source_vocab=source_vocab)
    elif ext == ".json":
        manifest = ingest_turnitin_json(rp)
    else:
        manifest = ingest_turnitin_markdown(rp)

    if source_path is not None and manifest.get("status") == "OK":
        manifest["source_alignment"] = align_turnitin_to_source(manifest, source_path)
        manifest["locks"] = manifest["source_alignment"]["locks"]

    # Strip internal token stream before external JSON serialization
    manifest.pop("_token_stream", None)
    return manifest
