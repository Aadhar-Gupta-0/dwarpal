"""Judge input stays on the untrusted side, entering through Guard's PDF reader."""
import hashlib
import tempfile
import textwrap
from pathlib import Path

from reportlab.pdfgen import canvas
import guard
import store
from server import service


def run_judge(text, kind):
    if not hasattr(guard, "analyse"):
        raise service.ServiceError("guard_lane_unavailable", 503)
    digest = hashlib.sha256((kind + "\n" + text).encode()).hexdigest()[:24]
    document_id = "doc_judge_" + digest
    invoice_id = "inv_judge_" + digest
    with store.transaction():
        if not store.get("invoices", invoice_id):
            with tempfile.TemporaryDirectory(prefix="dwarpal_judge_") as directory:
                path = Path(directory) / (document_id + ".pdf")
                pdf = canvas.Canvas(str(path))
                y = 790
                pdf.setFont("Helvetica", 10)
                for paragraph in text.splitlines():
                    for line in textwrap.wrap(paragraph, 100, replace_whitespace=False) or [""]:
                        if y < 45:
                            pdf.showPage()
                            pdf.setFont("Helvetica", 10)
                            y = 790
                        pdf.drawString(40, y, line)
                        y -= 14
                pdf.save()
                invoice = guard.analyse(path, document_id)
                store.put("documents", document_id, {"document_id": document_id, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "kind": kind})
                store.put("invoices", invoice.invoice_id, invoice)
        decision = service.request_payment(invoice_id)
        invoice = service.get_invoice(invoice_id)
        return {"invoice": service.invoice_summary(invoice), "decision": decision,
                "payment": service.payment_view(service.payment_for(invoice_id))}
