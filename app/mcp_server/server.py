"""Streamable HTTP ASGI application for the Twiggy MCP server."""

from mcp.server.transport_security import TransportSecuritySettings

from app.mcp_server import mcp
from app.mcp_server import tools as _tools  # noqa: F401,E402

transport_security = TransportSecuritySettings(
    allowed_hosts=[
        "twiggy-genie-api-kfo8.onrender.com",
        "twiggy-genie-api-kfo8.onrender.com:*",
        "localhost:*",
        "127.0.0.1:*",
    ],
)

print("MCP allowed hosts:", transport_security.allowed_hosts)

mcp_asgi_app = mcp.streamable_http_app(
    transport_security=transport_security
)

__all__ = ["mcp", "mcp_asgi_app"]