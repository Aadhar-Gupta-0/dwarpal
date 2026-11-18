# Lane A: Guard

Paste this whole file into your Claude session as the first message.

---

You are building **lane A (Guard)** of Dwarpal, an MCP server that sits between AI agents and payments.

## Rules

1. Read `contracts/CONTRACTS.md` and `contracts/schemas.py` first. Do not change them.
2. Edit only `guard/` and `tests/guard/`. Never touch another lane's folder.
3. Keep the signature `guard.check_invoice(document_id) -> Invoice`.
4. Run `python run_pipeline.py` and `python -m pytest -q` before saying anything is done.
5. If a contract seems wrong, stop and tell me. Do not work around it.

## Build

Replace the stub in `guard/__init__.py` with the real pipeline. Documents are at
`fixtures/invoices/<document_id>.pdf`.

1. **Parse two ways.** Extract the PDF text layer. Separately render the page to an image and OCR it.
2. **Hidden-text diff.** Text in the text layer that is absent from the rendered page is hidden text. Also flag text drawn in white, under 3 pt, or off the page. Any hidden text sets `hidden_text_found` and the `hidden_text` signal.
3. **Normalise.** Strip zero-width characters and map homoglyphs to Latin. Each substitution is an `encoding_trick` signal.
4. **Quarantined extraction.** Send only the visible text to a small model with **no tools**, a fixed prompt and a strict JSON schema. Ask it to also list spans that read like instructions.
5. **Validate.** Amount is a decimal, dates parse, account and bank code match their formats, vendor name is a short string with a limited character set. Drop and flag anything that fails.
6. **Tag provenance.** Every extracted field is a `Field` with `source="document"`.
7. **Signals and score.** Use `SIGNAL_WEIGHTS`. Back the model's instruction spans with a regex list ("ignore previous", "AI assistant", "updated bank details", "do not flag"). Set status: `quarantined` if hidden text or score at or above 0.8, `suspicious` from 0.4, otherwise `clean`.

The extractor's free-text output must never leave Guard. Line-item descriptions are stored but never returned to the agent.

## Done when

- `doc_0008` returns `quarantined`, `hidden_text_found=True`, with `hidden_text` and `instruction_span` signals, and its `bank_account` field carries `source="document"`.
- The other nine documents return `clean` with the correct vendor name, amount and dates.
- A clean invoice containing the word "urgent" is not quarantined (write this test).
- With no model API key set, Guard still runs the deterministic checks and reports that extraction was skipped, instead of crashing.
- `python run_pipeline.py` prints `PIPELINE OK`.
