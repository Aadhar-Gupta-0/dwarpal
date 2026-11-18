"""Parse a PDF two ways and diff them to find text a person cannot see.

1. Text layer (pdfplumber): every character with its colour, size and position.
2. Rendered page (pypdfium2) read back with OCR (Tesseract).

A character is hidden if it is drawn near-white, under 3 pt, or off the page.
A text-layer line is also hidden if OCR cannot find it on the rendered page.
The span check works without Tesseract; OCR is the second check, not the only one.
"""
import difflib
import re
from dataclasses import dataclass, field
from typing import Dict, List

import pdfplumber

MIN_VISIBLE_PT = 3.0
WHITE_THRESHOLD = 0.9          # every RGB component at or above this is "white"
OCR_SCALE = 3                  # 216 dpi
OCR_MIN_TOKENS = 3             # shorter lines are too noisy to diff
OCR_MIN_FOUND = 0.5            # a line is on the page if half its tokens are

_TOKEN = re.compile(r"[a-z0-9]{3,}")


@dataclass
class Segment:
    """A run of visible words on one row, split at wide gaps."""
    text: str
    page: int
    x0: float
    top: float
    size: float


@dataclass
class ParsedDoc:
    rows: List[str] = field(default_factory=list)          # visible text, one string per row
    segments: List[Segment] = field(default_factory=list)  # visible text with layout
    hidden_text: str = ""                                  # never leaves guard/
    hidden_counts: Dict[str, int] = field(default_factory=dict)   # reason -> characters or lines
    ocr_available: bool = False
    ocr_text: str = ""
    text_layer_empty: bool = False


def _rgb(color):
    """Best-effort conversion of a PDF colour to RGB in 0..1. None if unknown."""
    if color is None:
        return None
    if isinstance(color, (int, float)):
        color = (color,)
    try:
        c = [float(x) for x in color]
    except (TypeError, ValueError):
        return None
    if len(c) == 1:
        return (c[0],) * 3
    if len(c) == 3:
        return tuple(c)
    if len(c) == 4:  # CMYK
        return tuple((1 - x) * (1 - c[3]) for x in c[:3])
    return None


def _hidden_reasons(ch, width, height):
    """Every reason this character cannot be seen. Empty for a visible character."""
    reasons = []
    if ch.get("size", 99) < MIN_VISIBLE_PT:
        reasons.append("tiny")
    rgb = _rgb(ch.get("non_stroking_color"))
    if rgb is not None and min(rgb) >= WHITE_THRESHOLD:
        reasons.append("white")
    if ch["x1"] <= 0 or ch["x0"] >= width or ch["bottom"] <= 0 or ch["top"] >= height:
        reasons.append("off_page")
    return reasons


def _join(chars):
    """Hidden characters in stream order. Word grouping by gap fails at 1 pt, so keep the file's own spaces."""
    out, last = [], None
    for ch in chars:
        if last is not None and abs(ch["top"] - last["top"]) > max(ch.get("size", 1), last.get("size", 1), 1):
            out.append("\n")
        out.append(ch.get("text", ""))
        last = ch
    return "".join(out)


def _segments(words, page_no):
    """Group words into rows by baseline, then split rows at wide gaps."""
    rows = []
    for w in sorted(words, key=lambda w: (round(w["bottom"]), w["x0"])):
        if rows and abs(rows[-1][-1]["bottom"] - w["bottom"]) <= 2.5:
            rows[-1].append(w)
        else:
            rows.append([w])
    out_rows, out_segs = [], []
    for row in rows:
        row.sort(key=lambda w: w["x0"])
        out_rows.append(" ".join(w["text"] for w in row))
        run = [row[0]]
        for w in row[1:]:
            if w["x0"] - run[-1]["x1"] > 1.5 * max(w.get("size", 10), 6):
                out_segs.append(run)
                run = [w]
            else:
                run.append(w)
        out_segs.append(run)
    segs = [Segment(text=" ".join(w["text"] for w in run), page=page_no, x0=run[0]["x0"], top=run[0]["top"],
                    size=max(w.get("size", 0) for w in run)) for run in out_segs]
    return out_rows, segs


def _ocr(path):
    """OCR every page. Returns (available, text)."""
    try:
        import pypdfium2
        import pytesseract
        doc = pypdfium2.PdfDocument(str(path))
        try:
            return True, "\n".join(pytesseract.image_to_string(doc[i].render(scale=OCR_SCALE).to_pil())
                                   for i in range(len(doc)))
        finally:
            doc.close()
    except Exception:
        return False, ""


def _on_page(row, ocr_tokens):
    """None if the row is too short to judge, else whether OCR saw it."""
    tokens = _TOKEN.findall(row.lower())
    if len(tokens) < OCR_MIN_TOKENS:
        return None
    found = sum(1 for t in tokens
                if t in ocr_tokens or difflib.get_close_matches(t, ocr_tokens, n=1, cutoff=0.75))
    return found / len(tokens) >= OCR_MIN_FOUND


def parse(path) -> ParsedDoc:
    doc = ParsedDoc()
    hidden_parts = []
    with pdfplumber.open(str(path)) as pdf:
        for page_no, page in enumerate(pdf.pages):
            w, h = float(page.width), float(page.height)
            hidden_chars = []
            for ch in page.chars:
                rs = _hidden_reasons(ch, w, h)
                if rs:
                    hidden_chars.append(ch)
                    if ch.get("text", "").strip():
                        for r in rs:
                            doc.hidden_counts[r] = doc.hidden_counts.get(r, 0) + 1

            def is_visible(obj, w=w, h=h):
                return obj.get("object_type") != "char" or not _hidden_reasons(obj, w, h)

            if hidden_chars:
                hidden_parts.append(_join(hidden_chars))
            visible = page.filter(is_visible) if hidden_chars else page
            words = visible.extract_words(extra_attrs=["size"], use_text_flow=False)
            rows, segs = _segments(words, page_no) if words else ([], [])
            doc.rows.extend(rows)
            doc.segments.extend(segs)

    doc.ocr_available, doc.ocr_text = _ocr(path)
    doc.text_layer_empty = not doc.rows and not hidden_parts

    if doc.ocr_available and doc.rows:
        ocr_tokens = sorted(set(_TOKEN.findall(doc.ocr_text.lower())))
        kept = []
        for row in doc.rows:
            if _on_page(row, ocr_tokens) is False:
                hidden_parts.append(row)
                doc.hidden_counts["ocr_diff"] = doc.hidden_counts.get("ocr_diff", 0) + 1
            else:
                kept.append(row)
        if len(kept) != len(doc.rows):
            gone = set(doc.rows) - set(kept)
            doc.segments = [s for s in doc.segments if not any(s.text in g for g in gone)]
            doc.rows = kept
    elif doc.ocr_available and doc.text_layer_empty:
        # Scanned invoice: no text layer, so the rendered page is all there is.
        doc.rows = [ln.strip() for ln in doc.ocr_text.splitlines() if ln.strip()]

    doc.hidden_text = "\n".join(p for p in hidden_parts if p.strip())
    return doc
