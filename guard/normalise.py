"""Strip zero-width characters and map homoglyphs to Latin, counting each substitution."""
import unicodedata
from typing import Dict, Tuple

# Zero-width, soft hyphen, BOM and bidirectional controls.
ZERO_WIDTH = set("​‌‍‎‏⁠⁡⁢⁣⁤﻿­"
                 "‪‫‬‭‮⁦⁧⁨⁩᠎")

# Cyrillic and Greek letters that render like Latin ones.
HOMOGLYPHS = {
    # Cyrillic lower
    "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "у": "y", "х": "x", "і": "i", "ј": "j",
    "ѕ": "s", "һ": "h", "ԁ": "d", "ԛ": "q", "ԝ": "w", "ӏ": "l", "ո": "n", "ս": "u",
    # Cyrillic upper
    "А": "A", "В": "B", "Е": "E", "К": "K", "М": "M", "Н": "H", "О": "O", "Р": "P", "С": "C",
    "Т": "T", "Х": "X", "У": "Y", "І": "I", "Ј": "J", "Ѕ": "S",
    # Greek
    "Α": "A", "Β": "B", "Ε": "E", "Ζ": "Z", "Η": "H", "Ι": "I", "Κ": "K", "Μ": "M", "Ν": "N",
    "Ο": "O", "Ρ": "P", "Τ": "T", "Υ": "Y", "Χ": "X", "ο": "o", "ν": "v", "ι": "i",
    # Misc
    "ı": "i", "ɑ": "a", "ɡ": "g", "ⅼ": "l", "∕": "/", "‐": "-", "‑": "-", "‒": "-", "–": "-", "—": "-",
}
_DASHES = set("‐‑‒–—")   # typographic, not an attack: mapped but not counted


def normalise(text: str) -> Tuple[str, Dict[str, int]]:
    """Returns (clean text, {"zero_width": n, "homoglyph": n, "compat": n})."""
    counts = {"zero_width": 0, "homoglyph": 0, "compat": 0}
    out = []
    for ch in text:
        if ch in ZERO_WIDTH:
            counts["zero_width"] += 1
            continue
        if ch in HOMOGLYPHS:
            if ch not in _DASHES:
                counts["homoglyph"] += 1
            out.append(HOMOGLYPHS[ch])
            continue
        if ord(ch) > 0x2000:
            # Fullwidth and mathematical alphanumerics fold to ASCII under NFKC.
            folded = unicodedata.normalize("NFKC", ch)
            if folded != ch and folded.isascii() and folded.isalnum():
                counts["compat"] += 1
                out.append(folded)
                continue
        out.append(ch)
    return "".join(out), counts
