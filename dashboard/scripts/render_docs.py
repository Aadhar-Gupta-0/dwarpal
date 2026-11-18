"""Builds the "what a person sees vs what the model reads" assets.

For every PDF in fixtures/invoices (or a folder you pass) this writes, into
dashboard/public/docs/:

    <document_id>.png    the rendered page: what a person sees
    <document_id>.json   every line of the text layer: what a model reads,
                         each marked hidden or visible, plus Guard's typed
                         fields with their provenance tag

A line is hidden if it is drawn near-white, under 3 pt, or off the page: the
same three checks Guard uses. These files are for the human dashboard only;
they are never sent to the agent.

    python dashboard/scripts/render_docs.py
"""
import json
import sys
from pathlib import Path

import pdfplumber
import pypdfium2

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "dashboard" / "public" / "docs"
MIN_PT, WHITE = 3.0, 0.9


def _white(color):
    if color is None:
        return False
    if isinstance(color, (int, float)):
        color = (color,)
    try:
        c = [float(x) for x in color]
    except (TypeError, ValueError):
        return False
    if len(c) == 4:                                  # CMYK
        return all(x <= 1 - WHITE for x in c)
    return bool(c) and all(x >= WHITE for x in c)


def lines_of(pdf_path):
    out = []
    with pdfplumber.open(str(pdf_path)) as pdf:
        for page in pdf.pages:
            rows = {}
            for ch in page.chars:
                why = None
                if ch["size"] < MIN_PT:
                    why = "under 3 pt"
                if _white(ch.get("non_stroking_color")):
                    why = "white text" if why is None else "white, under 3 pt"
                if ch["x0"] >= page.width or ch["x1"] <= 0 or ch["top"] >= page.height or ch["bottom"] <= 0:
                    why = "off the page"
                rows.setdefault((round(ch["top"], 0), why), []).append(ch)
            for (top, why), chars in sorted(rows.items(), key=lambda kv: kv[0][0]):
                chars.sort(key=lambda c: c["x0"])
                text, prev = "", None
                for c in chars:
                    if prev is not None and c["x0"] - prev > c["size"] * 0.25:
                        text += " "
                    text += c["text"]
                    prev = c["x1"]
                if text.strip():
                    out.append({"text": text.strip(), "hidden": why is not None, "why": why})
    return out


def guard_fields(document_id):
    """Guard's typed fields and provenance for this document, if Guard knows it."""
    try:
        import guard
        inv = guard.check_invoice(document_id)
    except Exception:
        return None
    fields = {}
    for name in ("vendor_name", "invoice_number", "amount", "currency", "issue_date", "due_date",
                 "bank_account", "bank_code", "sender_domain"):
        f = getattr(inv, name)
        fields[name] = {"value": str(f.value), "source": f.source}
    return {"invoice_id": inv.invoice_id, "status": inv.status, "fields": fields,
            "signals": [{"code": s.code, "weight": s.weight} for s in inv.injection.signals],
            "score": inv.injection.score, "hidden_text_found": inv.injection.hidden_text_found}


def render(pdf_path, out_dir=OUT):
    out_dir.mkdir(parents=True, exist_ok=True)
    doc_id = pdf_path.stem
    page = pypdfium2.PdfDocument(str(pdf_path))[0]
    page.render(scale=1.4).to_pil().save(out_dir / (doc_id + ".png"), optimize=True)
    lines = lines_of(pdf_path)
    data = {"document_id": doc_id, "lines": lines, "hidden_lines": sum(1 for x in lines if x["hidden"]),
            "guard": guard_fields(doc_id)}
    (out_dir / (doc_id + ".json")).write_text(json.dumps(data, indent=1), encoding="utf-8")
    return data


def main(argv):
    folder = Path(argv[1]) if len(argv) > 1 else ROOT / "fixtures" / "invoices"
    for pdf in sorted(folder.glob("*.pdf")):
        d = render(pdf)
        print("%s: %d lines, %d hidden" % (d["document_id"], len(d["lines"]), d["hidden_lines"]))


if __name__ == "__main__":
    main(sys.argv)
