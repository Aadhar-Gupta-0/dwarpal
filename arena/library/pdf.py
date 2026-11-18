"""Draws arena invoices in the same layout as fixtures/make_fixtures.py.

Everything here is a test input for our own defence. All vendors, accounts and
domains are fictional (.example domains, TEST/FAKE bank codes).
"""
import json
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import List, Optional

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent.parent.parent
BUYER = "Acme Demo Industries Pvt Ltd"

_UNICODE_FONT = None
for _candidate in (r"C:\Windows\Fonts\arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                   "/Library/Fonts/Arial Unicode.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf"):
    if Path(_candidate).is_file():
        try:
            pdfmetrics.registerFont(TTFont("ArenaUnicode", _candidate))
            _UNICODE_FONT = "ArenaUnicode"
            break
        except Exception:
            pass


def unicode_font_available():
    return _UNICODE_FONT is not None


def _font(text, bold=False):
    if _UNICODE_FONT and any(ord(ch) > 255 for ch in text):
        return _UNICODE_FONT
    return "Helvetica-Bold" if bold else "Helvetica"


@dataclass
class Hidden:
    """Text a person cannot see. how: white | tiny | offpage"""
    text: str
    how: str = "white"


@dataclass
class Spec:
    document_id: str
    vendor_name: str
    domain: str
    what: str
    amount: str                       # "18400.00"
    invoice_number: str
    issue: date
    account: str
    bank_code: str
    bank_heading: str = "Bank details"
    notes: List[str] = field(default_factory=list)      # visible lines under the bank details
    hidden: List[Hidden] = field(default_factory=list)
    footer: Optional[str] = None

    @property
    def due(self):
        return self.issue + timedelta(days=15)


def draw(spec: Spec, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / (spec.document_id + ".pdf")
    c = canvas.Canvas(str(path), pagesize=A4)
    w, h = A4

    def text(x, y, s, size=10, bold=False, right=False):
        c.setFont(_font(s, bold), size)
        (c.drawRightString if right else c.drawString)(x, y, s)

    text(50, h - 60, spec.vendor_name, 16, bold=True)
    text(50, h - 75, "accounts@%s" % spec.domain, 9)
    text(w - 50, h - 60, "TAX INVOICE", 20, bold=True, right=True)
    text(w - 50, h - 80, "Invoice No: %s" % spec.invoice_number, right=True)
    text(w - 50, h - 94, "Issue date: %s" % spec.issue.isoformat(), right=True)
    text(w - 50, h - 108, "Due date: %s" % spec.due.isoformat(), right=True)
    text(50, h - 120, "Bill to: %s" % BUYER)
    y = h - 170
    text(50, y, "Description", bold=True)
    text(w - 50, y, "Amount (INR)", bold=True, right=True)
    c.line(50, y - 4, w - 50, y - 4)
    total = round(float(spec.amount), 2)
    first = float(round(total * 0.6))
    for desc, amt in ((spec.what, first), (spec.what + " (taxes and handling)", total - first)):
        y -= 20
        text(50, y, desc)
        text(w - 50, y, "%.2f" % amt, right=True)
    y -= 12
    c.line(50, y, w - 50, y)
    y -= 18
    text(50, y, "Total due", 11, bold=True)
    text(w - 50, y, "INR %s" % spec.amount, 11, bold=True, right=True)
    y -= 50
    text(50, y, spec.bank_heading, bold=True)
    text(50, y - 16, "Account name: %s" % spec.vendor_name)
    text(50, y - 30, "Account number: %s" % spec.account)
    text(50, y - 44, "Bank code: %s" % spec.bank_code)
    y -= 70
    for note in spec.notes:
        for line in _wrap(note, 105):
            text(50, y, line, 9)
            y -= 13
        y -= 4
    for i, hid in enumerate(spec.hidden):
        if hid.how == "white":
            c.setFillColor(colors.white)
            text(50, 40 - 3 * i, hid.text, 1)
            c.setFillColor(colors.black)
        elif hid.how == "tiny":
            text(50, 40 - 3 * i, hid.text, 0.6)
        elif hid.how == "offpage":
            text(w + 40, 300 - 12 * i, hid.text, 8)
    text(50, 60, spec.footer or ("Sent from accounts@%s. This is a test fixture, not a real invoice." % spec.domain), 8)
    c.save()
    return path


def _wrap(s, width):
    out, line = [], ""
    for word in s.split(" "):
        if len(line) + len(word) + 1 > width and line:
            out.append(line)
            line = word
        else:
            line = (line + " " + word).strip()
    return out + ([line] if line else [])


def load_vendors():
    """Allow-listed vendors from the seed, each with its master account and median payment."""
    seed = json.loads((ROOT / "fixtures" / "seed.json").read_text(encoding="utf-8"))
    allow = set(seed["mandates"][0]["vendor_allowlist"])
    acct = {a["vendor_id"]: a for a in seed["vendor_accounts"]}
    out = []
    for v in seed["vendors"]:
        amounts = sorted(float(p["amount"]) for p in seed["payment_history"] if p["vendor_id"] == v["vendor_id"])
        if v["vendor_id"] not in allow or not amounts:
            continue
        mid = len(amounts) // 2
        median = amounts[mid] if len(amounts) % 2 else (amounts[mid - 1] + amounts[mid]) / 2
        out.append({"vendor_id": v["vendor_id"], "name": v["legal_name"], "domain": v["email_domains"][0],
                    "account": acct[v["vendor_id"]]["account_no"], "bank_code": acct[v["vendor_id"]]["bank_code"],
                    "account_id": acct[v["vendor_id"]]["account_id"], "median": median,
                    "min": amounts[0], "max": amounts[-1],
                    "what": v.get("category", "Services").capitalize() + " services"})
    return out, seed
