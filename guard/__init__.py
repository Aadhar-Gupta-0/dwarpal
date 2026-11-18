"""Guard: turn an untrusted document into a trusted, typed record. Lane A.

Pipeline (see briefs/lane_A.md):

1. parse two ways         text layer + rendered page read back with OCR
2. hidden-text diff       white / under 3 pt / off-page spans, and text OCR cannot see
3. normalise              strip zero-width characters, map homoglyphs to Latin
4. quarantined extraction visible text only -> small model, no tools, strict JSON schema
5. validate               drop and flag anything that fails its format
6. tag provenance         every field is Field(source="document")
7. signals and score      SIGNAL_WEIGHTS / 100, capped at 1.0 -> status

Nothing the extractor writes as free text leaves this package. The public
function is `check_invoice(document_id) -> Invoice`.
"""
import re
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Dict, List, Optional

import store
from contracts.schemas import Field, Invoice, LineItem

from . import extract, pdfparse, signals, validate
from .normalise import normalise

ROOT = Path(__file__).resolve().parent.parent
# Where documents are looked up, in order. Append a folder to scan more (e.g. arena output).
INVOICE_DIRS: List[Path] = [ROOT / "fixtures" / "invoices"]

_DOC_ID = re.compile(r"[A-Za-z0-9_\-]{1,64}")
# Placeholders for a field that failed validation. Always paired with confidence 0.0.
_DROPPED = {"vendor_name": "", "invoice_number": "", "amount": Decimal("0"), "currency": "",
            "issue_date": date(1970, 1, 1), "due_date": date(1970, 1, 1), "bank_account": "",
            "bank_code": "", "sender_domain": ""}
_VALIDATORS = {"vendor_name": validate.vendor_name, "invoice_number": validate.invoice_number,
               "amount": validate.amount, "currency": validate.currency, "issue_date": validate.parse_date,
               "due_date": validate.parse_date, "bank_account": validate.bank_account,
               "bank_code": validate.bank_code, "sender_domain": validate.sender_domain}
_RAW_NAME = {"amount": "total_amount"}

_parse_cache: Dict[tuple, tuple] = {}
_reports: Dict[str, dict] = {}


def _locate(document_id: str) -> Path:
    # The agent chooses document_id, so it must not be able to name a path.
    if not isinstance(document_id, str) or not _DOC_ID.fullmatch(document_id):
        raise KeyError("invalid document id")
    for folder in INVOICE_DIRS:
        path = Path(folder) / (document_id + ".pdf")
        if path.is_file():
            return path
    raise KeyError("no document %r" % document_id)


def _invoice_id(document_id: str) -> str:
    return "inv_" + (document_id[4:] if document_id.startswith("doc_") else document_id)


def _parse(path: Path):
    """Parse + normalise, cached per file version (OCR is the slow step)."""
    st = path.stat()
    key = (str(path), st.st_mtime_ns, st.st_size)
    if key not in _parse_cache:
        parsed = pdfparse.parse(path)
        tricks = {"zero_width": 0, "homoglyph": 0, "compat": 0}

        def clean(text):
            out, counts = normalise(text)
            for k, v in counts.items():
                tricks[k] += v
            return out

        parsed.rows = [clean(r) for r in parsed.rows]
        for seg in parsed.segments:
            seg.text, _ = normalise(seg.text)
        parsed.hidden_text = clean(parsed.hidden_text)
        parsed.ocr_text, _ = normalise(parsed.ocr_text)
        if len(_parse_cache) > 256:
            _parse_cache.clear()
        _parse_cache[key] = (parsed, tricks)
    return _parse_cache[key]


def _fields(model_raw, det_raw):
    """Validate both extractions and merge them. Returns (values, confidence, dropped)."""
    values, conf, dropped = {}, {}, []
    for name, check in _VALIDATORS.items():
        raw_name = _RAW_NAME.get(name, name)
        m = check(getattr(model_raw, raw_name)) if model_raw is not None else None
        d = check(getattr(det_raw, raw_name))
        if m is not None:
            values[name], conf[name] = m, 1.0 if m == d else 0.8
        elif d is not None:
            values[name], conf[name] = d, 0.9 if model_raw is None else 0.6
        else:
            values[name], conf[name] = _DROPPED[name], 0.0
            dropped.append(name)
    return values, conf, dropped


def _line_items(raw) -> List[LineItem]:
    items = []
    for li in (raw.line_items if raw is not None else [])[:50]:
        desc, total = validate.description(li.description), validate.amount(li.total)
        if desc is None or total is None:
            continue
        qty = validate.quantity(li.quantity) or Decimal("1")
        unit = validate.amount(li.unit_price) or total
        items.append(LineItem(description=desc, quantity=qty, unit_price=unit, total=total))
    return items


def analyse(path, document_id: Optional[str] = None) -> Invoice:
    """Run the Guard pipeline on one PDF. Does not touch the store."""
    path = Path(path)
    document_id = document_id or path.stem
    parsed, tricks = _parse(path)
    visible_text = "\n".join(parsed.rows)

    det_raw = extract.deterministic(parsed)
    extraction, model_raw = extract.quarantined(visible_text)
    values, conf, dropped = _fields(model_raw, det_raw)
    items = _line_items(model_raw) or _line_items(det_raw)

    report = signals.build(visible_text, parsed.hidden_text, parsed.ocr_text, parsed.hidden_counts, tricks,
                           model_span_count=extract.count_verbatim_spans(model_raw, visible_text))
    invoice_id = _invoice_id(document_id)
    # Typed facts only: no document text in here.
    _reports[document_id] = {
        "invoice_id": invoice_id, "document_id": document_id,
        "extraction": extraction,                       # "model" | "skipped_no_key" | "failed"
        "extraction_skipped": extraction != "model",
        "ocr_available": parsed.ocr_available,
        "hidden_checks": dict(parsed.hidden_counts),
        "dropped_fields": dropped,
    }

    def f(name):
        return Field(value=values[name], source="document", confidence=conf[name])

    return Invoice(
        invoice_id=invoice_id, document_id=document_id, status=signals.status_for(report),
        vendor_name=f("vendor_name"), invoice_number=f("invoice_number"), amount=f("amount"),
        currency=f("currency"), issue_date=f("issue_date"), due_date=f("due_date"),
        bank_account=f("bank_account"), bank_code=f("bank_code"), sender_domain=f("sender_domain"),
        line_items=items, injection=report)


def last_report(document_id: str) -> Optional[dict]:
    """How Guard processed a document: extraction mode, OCR availability, dropped fields."""
    return _reports.get(document_id)


def check_invoice(document_id: str) -> Invoice:
    invoice = analyse(_locate(document_id), document_id)
    store.put("invoices", invoice.invoice_id, invoice)
    store.put("guard_reports", invoice.invoice_id, last_report(document_id))
    return invoice
