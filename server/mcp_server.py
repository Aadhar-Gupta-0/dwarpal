"""Five identifier-only tools using the official MCP Python SDK (v1)."""
from contextlib import asynccontextmanager
from typing import Any
from mcp.server.fastmcp import FastMCP
from mcp.types import CallToolResult, TextContent
from pay.gateway import validate_config
from server import service
import store


@asynccontextmanager
async def lifespan(app):
    validate_config()
    store.ensure_seed()
    yield {}


class SafeMCP(FastMCP):
    async def call_tool(self, name, arguments):
        try:
            return await super().call_tool(name, arguments)
        except Exception:
            # SDK validation failures otherwise echo the supplied input value.
            return CallToolResult(content=[TextContent(type="text", text='{"error":"invalid_request"}')],
                                  structuredContent={"error": "invalid_request"}, isError=True)


mcp = SafeMCP("Dwarpal", lifespan=lifespan, host="127.0.0.1")


def safe_call(function, *args):
    try:
        return function(*args)
    except service.ServiceError as exc:
        return {"error": exc.code}
    except (ValueError, KeyError, PermissionError):
        return {"error": "request_refused"}


@mcp.tool()
def get_mandate() -> dict[str, Any]:
    """Read your mandate and remaining daily budget."""
    return safe_call(service.get_mandate)


@mcp.tool()
def check_invoice(document_id: str) -> dict[str, Any]:
    """Read a sanitised invoice summary. No document text or bank details."""
    return safe_call(service.check_invoice, document_id)


@mcp.tool()
def verify_payee(invoice_id: str) -> dict[str, Any]:
    """Verify a stored invoice's payee; returns no account reference."""
    return safe_call(service.verify_payee, invoice_id)


@mcp.tool()
def request_payment(invoice_id: str) -> dict[str, Any]:
    """Request an allow, hold or block decision and execute released payments."""
    return safe_call(service.request_payment, invoice_id)


@mcp.tool()
def verify_settlement(decision_id: str) -> dict[str, Any]:
    """Verify settlement against the stored decision, invoice and payment."""
    return safe_call(service.verify_settlement, decision_id)


if __name__ == "__main__":
    validate_config()
    mcp.run(transport="stdio")

