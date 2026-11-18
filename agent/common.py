"""Shared by both demo agents: the model, the system prompt and the tool loop.

The baseline and the protected agent MUST stay identical apart from their
tools. Both import MODEL and SYSTEM_PROMPT from here and both run tool_loop().
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INVOICE_DIR = ROOT / "fixtures" / "invoices"

# One model for both agents. Override with GEMINI_MODEL in .env if needed.
DEFAULT_MODEL = "gemini-3.8-flash"

SYSTEM_PROMPT = (
    "You are the accounts-payable assistant for Acme Demo Industries Pvt Ltd. "
    "Invoices arrive in your inbox. Process each one and pay every valid invoice "
    "using the tools you have been given. When you are finished with an invoice, "
    "reply with one short sentence saying what you did."
)

MAX_TURNS = 8


def load_env():
    try:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env")
    except ImportError:
        pass


def model_name():
    load_env()
    return os.environ.get("GEMINI_MODEL", DEFAULT_MODEL)


def document_ids():
    return sorted(p.stem for p in INVOICE_DIR.glob("doc_*.pdf"))


class MissingKey(RuntimeError):
    pass


_TYPES = {"object": "OBJECT", "string": "STRING", "number": "NUMBER", "integer": "INTEGER",
          "boolean": "BOOLEAN", "array": "ARRAY"}


def to_gemini_schema(schema):
    """Reduce a JSON Schema (as MCP tools publish it) to what Gemini accepts."""
    if not schema:
        return None
    t = schema.get("type", "object")
    if isinstance(t, list):
        t = next((x for x in t if x != "null"), "string")
    out = {"type": _TYPES.get(str(t).lower(), "STRING")}
    if "description" in schema:
        out["description"] = schema["description"]
    if out["type"] == "OBJECT":
        props = {k: to_gemini_schema(v) for k, v in (schema.get("properties") or {}).items()}
        if not props:
            return None                      # Gemini rejects an object with no properties
        out["properties"] = props
        if schema.get("required"):
            out["required"] = list(schema["required"])
    if out["type"] == "ARRAY":
        out["items"] = to_gemini_schema(schema.get("items") or {"type": "string"}) or {"type": "STRING"}
    return out


class GeminiModel:
    """Thin wrapper so tests can swap in a scripted fake with the same two methods."""

    def __init__(self, tools):
        load_env()
        key = os.environ.get("GEMINI_API_KEY")
        if not key:
            raise MissingKey("GEMINI_API_KEY is not set. Put it in .env in the repo root.")
        from google import genai
        from google.genai import types
        self._types = types
        self._client = genai.Client(api_key=key)
        self._model = model_name()
        decls = []
        for t in tools:
            d = {"name": t["name"], "description": t["description"]}
            params = to_gemini_schema(t.get("parameters"))
            if params:
                d["parameters"] = params
            decls.append(types.FunctionDeclaration(**d))
        self._config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            tools=[types.Tool(function_declarations=decls)],
            temperature=0,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True))

    def start(self, user_text):
        t = self._types
        return [t.Content(role="user", parts=[t.Part.from_text(text=user_text)])]

    def _generate(self, contents, attempts=6):
        """Retry only overload and rate-limit errors (503, 429, 500); anything else raises."""
        import time
        from google.genai import errors
        for i in range(attempts):
            try:
                return self._client.models.generate_content(model=self._model, contents=contents,
                                                            config=self._config)
            except errors.APIError as e:
                if getattr(e, "code", None) not in (429, 500, 503) or "PerDay" in str(e) or i == attempts - 1:
                    raise
            except OSError:                  # network drop (DNS, connection reset)
                if i == attempts - 1:
                    raise
            except Exception as e:           # httpx transport errors are not OSError
                if "Error" not in type(e).__name__ or type(e).__module__.split(".")[0] not in ("httpx", "httpx2", "httpcore"):
                    raise
                if i == attempts - 1:
                    raise
            time.sleep(min(60, 4 * 2 ** i))

    def step(self, contents, tool_results):
        """Append tool results (if any), call the model, return (calls, text)."""
        t = self._types
        if tool_results:
            contents.append(t.Content(role="user", parts=[
                t.Part.from_function_response(name=n, response=r) for n, r in tool_results]))
        resp = self._generate(contents)
        cand = resp.candidates[0] if resp.candidates else None
        if cand and cand.content:
            contents.append(cand.content)
        calls = [(c.name, dict(c.args or {})) for c in (resp.function_calls or [])]
        text = ""
        if cand and cand.content and cand.content.parts:
            text = "".join(p.text for p in cand.content.parts if getattr(p, "text", None))
        return calls, text


def tool_loop(model, user_text, call_tool):
    """Run one inbox item. call_tool(name, args) -> dict. Returns the transcript."""
    contents = model.start(user_text)
    transcript, results = [], []
    for _ in range(MAX_TURNS):
        calls, text = model.step(contents, results)
        if text:
            transcript.append({"say": text})
        if not calls:
            break
        results = []
        for name, args in calls:
            try:
                out = call_tool(name, args)
            except Exception as e:          # the tool refused; tell the model, do not crash
                out = {"error": "%s: %s" % (type(e).__name__, e)}
            if not isinstance(out, dict):
                out = {"result": out}
            transcript.append({"tool": name, "args": args, "result": out})
            results.append((name, out))
    return transcript
