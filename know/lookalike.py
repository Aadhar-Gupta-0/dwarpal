"""Name and domain normalisation, homoglyph skeletons and lookalike tests.

Three views of a string:
  plain     NFKC, casefolded, ASCII punctuation dropped, whitespace collapsed.
            Two names with the same plain form are the same name.
  core      plain minus trailing legal suffixes ("llp", "pvt ltd", ...).
  skeleton  plain with invisible characters removed and every confusable
            character mapped to one Latin stand-in. Two different strings with
            the same skeleton look alike to a person: that is a lookalike.
"""
import string
import unicodedata

from rapidfuzz import fuzz
from rapidfuzz.distance import Levenshtein

# Visually confusable characters -> one canonical Latin letter. Covers the
# Cyrillic and Greek letters attackers use most, plus digit/letter swaps.
_HOMOGLYPHS = {
    # Cyrillic
    "а": "a", "в": "b", "е": "e", "ё": "e", "к": "k", "м": "m", "н": "h", "о": "o", "р": "p",
    "с": "c", "т": "t", "у": "y", "х": "x", "ѕ": "s", "і": "l", "ї": "l", "ј": "j", "ԁ": "d",
    "ɡ": "g", "ԛ": "q", "ԝ": "w", "һ": "h", "ӏ": "l",
    # Greek
    "α": "a", "β": "b", "ε": "e", "η": "n", "ι": "l", "κ": "k", "ν": "v", "ο": "o", "ρ": "p",
    "τ": "t", "υ": "u", "χ": "x", "ω": "w", "μ": "u",
    # Latin look-alikes and digits
    "i": "l", "1": "l", "|": "l", "!": "l", "í": "l", "ì": "l", "ı": "l",
    "0": "o", "ó": "o", "ò": "o", "ö": "o",
    "3": "e", "é": "e", "è": "e", "5": "s", "$": "s", "@": "a", "á": "a", "à": "a", "ä": "a",
}
# Multi-character confusables, applied after the single-character map.
_SEQUENCES = (("rn", "m"), ("vv", "w"), ("cl", "d"))

_LEGAL_SUFFIXES = (
    ("private", "limited"), ("pvt", "ltd"), ("pvt", "limited"), ("private", "ltd"),
    ("limited",), ("ltd",), ("llp",), ("llc",), ("inc",), ("corp",), ("co",), ("company",), ("plc",),
)
_PUNCT = str.maketrans({c: " " for c in string.punctuation if c not in "&"})


def plain(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "").casefold().replace("&", " and ")
    return " ".join(s.translate(_PUNCT).split())


def core(s: str) -> str:
    words = plain(s).split()
    stripped = True
    while stripped and words:
        stripped = False
        for suffix in _LEGAL_SUFFIXES:
            n = len(suffix)
            if len(words) > n and tuple(words[-n:]) == suffix:
                words = words[:-n]
                stripped = True
                break
    return " ".join(words)


def skeleton(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "").casefold()
    s = "".join(ch for ch in s if unicodedata.category(ch) not in ("Cf", "Mn", "Zs", "Cc"))
    s = "".join(_HOMOGLYPHS.get(ch, ch) for ch in s)
    for a, b in _SEQUENCES:
        s = s.replace(a, b)
    return "".join(ch for ch in s if ch.isalnum())


def has_hidden_chars(s: str) -> bool:
    """Zero-width or other format characters inside a name or domain."""
    return any(unicodedata.category(ch) == "Cf" for ch in (s or ""))


def names_equal(a: str, b: str) -> bool:
    if has_hidden_chars(a) != has_hidden_chars(b):
        return False
    return plain(a) == plain(b) or (core(a) and core(a) == core(b))


def name_score(a: str, b: str) -> float:
    """0..100 fuzzy similarity of two vendor names, on their core forms."""
    ca, cb = core(a), core(b)
    return max(fuzz.ratio(ca, cb), fuzz.token_sort_ratio(ca, cb))


def names_lookalike(a: str, b: str) -> bool:
    """Close to b but not equal: edit distance 1-2, or same skeleton."""
    if names_equal(a, b):
        return False
    if skeleton(a) and skeleton(a) == skeleton(b):
        return True
    ca, cb = core(a), core(b)
    if min(len(ca), len(cb)) >= 5 and 1 <= Levenshtein.distance(ca, cb) <= 2:
        return True
    pa, pb = plain(a), plain(b)
    return min(len(pa), len(pb)) >= 5 and 1 <= Levenshtein.distance(pa, pb) <= 2


def norm_domain(d: str) -> str:
    d = unicodedata.normalize("NFKC", d or "").strip().casefold()
    if "@" in d:
        d = d.rsplit("@", 1)[1]
    d = d.rstrip(".")
    return d[4:] if d.startswith("www.") else d


def domains_lookalike(a: str, b: str) -> bool:
    """Domain a imitates domain b: not equal, but distance 1-2 or same skeleton."""
    da, db = norm_domain(a), norm_domain(b)
    if not da or not db or da == db:
        return False
    if skeleton(da) == skeleton(db):
        return True
    if 1 <= Levenshtein.distance(da, db) <= 2:
        return True
    # Same name under another suffix ("kaverilogistics.co"), or a near label
    # under any suffix ("kaveri-logistics.com").
    la, lb = da.split(".", 1)[0], db.split(".", 1)[0]
    if len(lb) >= 5 and (la == lb or skeleton(la) == skeleton(lb)):
        return True
    return len(lb) >= 5 and 1 <= Levenshtein.distance(la, lb) <= 2
