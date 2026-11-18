"""Know: is the payee the vendor we already know, unchanged? Lane C.

STUB: returns the canned PayeeResult. Real version: vendor resolution,
lookalike check, account comparison, holder-name match, history.
"""
import store
from _canned import canned
from contracts.schemas import Invoice, PayeeResult


def verify_payee(invoice: Invoice) -> PayeeResult:
    result = PayeeResult.model_validate(canned("payee", invoice.invoice_id))
    store.put("payee", invoice.invoice_id, result)
    return result
