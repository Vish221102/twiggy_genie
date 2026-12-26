"""Streamable HTTP ASGI application for the Twiggy MCP server."""

from app.mcp_server import mcp

# Importing tools registers all @mcp.tool() functions on the shared server.
from app.mcp_server import tools as _tools  # noqa: F401,E402

# The default endpoint inside this ASGI app is /mcp.
mcp_asgi_app = mcp.streamable_http_app()

__all__ = ["mcp", "mcp_asgi_app"]
