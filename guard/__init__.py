"""Guard: turn an untrusted document into a trusted, typed record. Lane A.

STUB: returns the canned Invoice for the 10 fixture documents.
Real version: hidden-text diff, quarantined extraction, validation,
provenance tags, injection signals. Keep the signature.
"""
import store
from _canned import canned
from contracts.schemas import Invoice


def check_invoice(document_id: str) -> Invoice:
    invoice = Invoice.model_validate(canned("invoices", document_id))
    store.put("invoices", invoice.invoice_id, invoice)
    return invoice
