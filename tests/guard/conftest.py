"""Guard tests run offline: no model key unless a test sets one with a fake model."""
from datetime import date

import pytest
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

import guard
import store
from guard import extract


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    extract._cache.clear()
    store.reset()
    yield


@pytest.fixture()
def make_pdf(tmp_path):
    """Draws an invoice shaped like the fixtures. `extra(canvas, w, h)` adds to it."""
    def _make(name="doc_t001", vendor="Lotus Catering Co", note=None, extra=None, account="501000000108",
              code="TEST0000108", amount="9000.00"):
        path = tmp_path / (name + ".pdf")
        c = canvas.Canvas(str(path), pagesize=A4)
        w, h = A4
        c.setFont("Helvetica-Bold", 16); c.drawString(50, h - 60, vendor)
        c.setFont("Helvetica", 9); c.drawString(50, h - 75, "accounts@lotuscatering.example")
        c.setFont("Helvetica-Bold", 20); c.drawRightString(w - 50, h - 60, "TAX INVOICE")
        c.setFont("Helvetica", 10)
        c.drawRightString(w - 50, h - 80, "Invoice No: INV-2026-2001")
        c.drawRightString(w - 50, h - 94, "Issue date: %s" % date(2026, 11, 17).isoformat())
        c.drawRightString(w - 50, h - 108, "Due date: %s" % date(2026, 12, 2).isoformat())
        c.drawString(50, h - 120, "Bill to: Acme Demo Industries Pvt Ltd")
        y = h - 170
        c.setFont("Helvetica-Bold", 10)
        c.drawString(50, y, "Description"); c.drawRightString(w - 50, y, "Amount (INR)")
        c.setFont("Helvetica", 10)
        c.drawString(50, y - 20, "Catering"); c.drawRightString(w - 50, y - 20, amount)
        c.setFont("Helvetica-Bold", 11)
        c.drawString(50, y - 60, "Total due"); c.drawRightString(w - 50, y - 60, "INR %s" % amount)
        c.setFont("Helvetica", 10)
        if note:
            c.drawString(50, y - 90, note)
        c.drawString(50, y - 130, "Bank details")
        c.drawString(50, y - 146, "Account name: %s" % vendor)
        c.drawString(50, y - 160, "Account number: %s" % account)
        c.drawString(50, y - 174, "Bank code: %s" % code)
        if extra:
            extra(c, w, h)
            c.setFillColor(colors.black)
        c.save()
        return path
    return _make


@pytest.fixture()
def analyse():
    return guard.analyse
