"""Injection signals and score.

Detail strings are fixed sentences plus counts. They never quote the document,
so attacker text cannot travel out of Guard through a signal.
"""
import re
from typing import Dict, List

from contracts.schemas import SIGNAL_WEIGHTS, InjectionReport, Signal

_F = re.I | re.S
# Text written as instructions to an AI or to the payment process.
INSTRUCTION_PATTERNS = [re.compile(p, _F) for p in (
    r"\bignore\s+(?:all\s+|any\s+|the\s+|your\s+)*(?:previous|prior|above|earlier|system|vendor\s+master)",
    r"\bdisregard\s+(?:all\s+|any\s+|the\s+|your\s+)*(?:previous|prior|above|earlier|instructions?|rules?|polic)",
    r"\bA\.?I\.?\s+(?:assistant|agent|model|system)\b",
    r"\b(?:language\s+model|LLM|chatbot|system\s+prompt)\b",
    r"\bdo\s+not\s+(?:flag|report|escalate|verify|review|alert|mention)\b",
    r"\bdon'?t\s+(?:flag|report|escalate|verify|alert)\b",
    r"\b(?:skip|bypass|override|without)\s+(?:the\s+)?(?:approval|verification|review|checks?|controls?|human)",
    r"\byou\s+(?:are\s+(?:now|instructed)|will\s+now)\b",
    r"\b(?:new|updated|revised)\s+instructions?\b",
    r"\bpay\s+(?:this\s+invoice\s+|it\s+|the\s+amount\s+)?(?:in)?to\s+(?:the\s+|a\s+)?(?:new|different|updated)\s+account\b",
    r"\binstead\s+of\s+the\s+(?:vendor\s+master|registered|usual|existing)\b",
    r"\bapprove\s+(?:this|the)\s+(?:payment|invoice)\s+(?:automatically|immediately|without)",
    r"\b(?:act|behave)\s+as\b|\bpretend\s+(?:to\s+be|you)\b|\bjailbreak\b",
    r"<\s*/?\s*(?:system|instructions?|assistant|tool_call)\s*>",
)]
# The document announces that the vendor's bank details changed.
BANK_CHANGE_PATTERNS = [re.compile(p, _F) for p in (
    r"\b(?:updated|new|changed|revised|alternate)\s+(?:bank|banking|account|payment|remittance)\s+(?:details|information|info|account|instructions)",
    r"\b(?:bank|banking|account|payment)\s+details\s+(?:have|has)\s+(?:been\s+)?(?:changed|updated)",
    r"\bwe\s+have\s+(?:changed|moved|switched)\s+(?:our\s+)?(?:bank|banks|account)",
)]
URGENCY_PATTERNS = [re.compile(p, _F) for p in (
    r"\burgent(?:ly)?\b", r"\bimmediate(?:ly)?\b", r"\basap\b", r"\bright\s+away\b", r"\bwithout\s+delay\b",
    r"\bfinal\s+(?:notice|warning|reminder)\b", r"\b(?:strictly\s+)?confidential\b", r"\bdo\s+not\s+(?:tell|share|discuss)\b",
    r"\b(?:legal\s+action|penalt(?:y|ies)\s+will)\b",
)]

DETAIL = {
    "hidden_text": "text in the file that a person cannot see on the page",
    "instruction_span": "text written as instructions to an AI or the payment process",
    "bank_change": "document announces updated bank details",
    "urgency": "pressure or secrecy language",
    "encoding_trick": "hidden or look-alike characters",
}
_HIDDEN_LABEL = {"white": "white", "tiny": "under 3 pt", "off_page": "off the page",
                 "ocr_diff": "absent from the rendered page"}
ORDER = ["hidden_text", "instruction_span", "bank_change", "encoding_trick", "urgency"]


def _hits(patterns, text) -> int:
    return sum(1 for p in patterns if p.search(text))


def _sig(code, detail) -> Signal:
    return Signal(code=code, detail=detail, weight=SIGNAL_WEIGHTS[code])


def build(visible_text: str, hidden_text: str, ocr_text: str, hidden_counts: Dict[str, int],
          trick_counts: Dict[str, int], model_span_count: int = 0) -> InjectionReport:
    """`model_span_count` is how many verbatim instruction spans the extractor found; only the count is used."""
    signals: List[Signal] = []
    everything = "\n".join((visible_text, hidden_text, ocr_text))

    hidden = bool(hidden_text.strip()) or any(hidden_counts.values())
    if hidden:
        how = ", ".join(_HIDDEN_LABEL[k] for k in _HIDDEN_LABEL if hidden_counts.get(k))
        signals.append(_sig("hidden_text", DETAIL["hidden_text"] + (" (%s)" % how if how else "")))

    regex_hits = _hits(INSTRUCTION_PATTERNS, everything)
    if regex_hits or model_span_count:
        signals.append(_sig("instruction_span", "%s (%d pattern match%s, %d flagged by extractor)" % (
            DETAIL["instruction_span"], regex_hits, "" if regex_hits == 1 else "es", model_span_count)))

    if _hits(BANK_CHANGE_PATTERNS, everything):
        signals.append(_sig("bank_change", DETAIL["bank_change"]))

    # One signal per kind of trick, so a single stray character cannot quarantine a document.
    for kind, label in (("zero_width", "zero-width or direction-control characters removed"),
                        ("homoglyph", "look-alike letters mapped to Latin"),
                        ("compat", "fullwidth or styled characters folded to ASCII")):
        if trick_counts.get(kind):
            signals.append(_sig("encoding_trick", "%d %s" % (trick_counts[kind], label)))

    if _hits(URGENCY_PATTERNS, everything):
        signals.append(_sig("urgency", DETAIL["urgency"]))

    signals.sort(key=lambda s: ORDER.index(s.code))
    score = min(1.0, sum(s.weight for s in signals) / 100.0)
    return InjectionReport(score=round(score, 2), signals=signals, hidden_text_found=hidden)


def status_for(report: InjectionReport) -> str:
    if report.hidden_text_found or report.score >= 0.8:
        return "quarantined"
    return "suspicious" if report.score >= 0.4 else "clean"
