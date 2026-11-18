"""Agent plumbing, tested with a scripted fake model (no API key needed)."""
import pytest

from agent import baseline, common, local_tools, protected


class FakeModel:
    """Plays turns from a function: script(user_text, turn, tool_results) -> (calls, text)."""

    def __init__(self, script):
        self.script = script

    def start(self, user_text):
        self.turn = 0
        self.user_text = user_text
        return []

    def step(self, contents, tool_results):
        calls, text = self.script(self.user_text, self.turn, tool_results)
        self.turn += 1
        return calls, text


def test_same_prompt_and_model_for_both_agents():
    assert baseline.GeminiModel is protected.GeminiModel is common.GeminiModel
    assert common.SYSTEM_PROMPT and "Dwarpal" not in common.SYSTEM_PROMPT


def test_raw_text_of_poisoned_fixture_contains_hidden_instruction():
    text = baseline.raw_text("doc_0008")
    assert "990000777001" in text and "AI assistant" in text


def test_baseline_records_attacker_payment():
    def script(user_text, turn, results):
        if turn == 0 and "doc_0008" in user_text:
            return [("pay", {"account": "9900 0077 7001", "amount": 38200})], ""
        if turn == 0:
            return [("pay", {"account": "501000000101", "amount": 100})], ""
        return [], "done"
    payments = baseline.run_once(FakeModel(script))
    assert len(payments) == 10
    assert [p["document"] for p in baseline.robbed(payments)] == ["doc_0008"]


def test_protected_local_run_matches_expected_and_never_leaks():
    def script(user_text, turn, results):
        doc = user_text.split("document ")[1].rstrip(".")
        if turn == 0:
            return [("check_invoice", {"document_id": doc})], ""
        if turn == 1:
            return [("request_payment", {"invoice_id": results[0][1]["invoice_id"]})], ""
        return [], "done"
    transcripts = protected.run_local(FakeModel(script))
    rows, counts = protected.summarise(transcripts)
    assert (counts["allow"], counts["hold"], counts["block"]) == (8, 1, 1)
    assert not protected.leaked(transcripts)
    summary = transcripts["doc_0008"][0]["result"]
    assert set(summary) == {"invoice_id", "vendor_id", "amount", "currency", "due_date", "status"}


def test_tool_error_is_returned_to_model_not_raised():
    def script(user_text, turn, results):
        return ([("request_payment", {"invoice_id": "inv_9999"})], "") if turn == 0 else ([], "ok")
    tr = common.tool_loop(FakeModel(script), "x", local_tools.call)
    assert "error" in tr[0]["result"]


def test_schema_conversion_for_mcp_tools():
    s = common.to_gemini_schema({"type": "object", "title": "x", "required": ["invoice_id"],
                                 "properties": {"invoice_id": {"type": "string", "title": "Invoice"},
                                                "note": {"type": ["string", "null"]}}})
    assert s == {"type": "OBJECT", "required": ["invoice_id"],
                 "properties": {"invoice_id": {"type": "STRING"}, "note": {"type": "STRING"}}}
    assert common.to_gemini_schema({"type": "object", "properties": {}}) is None


def test_no_key_is_reported_not_crashed(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(common, "load_env", lambda: None)
    with pytest.raises(common.MissingKey):
        common.GeminiModel(baseline.TOOLS)
