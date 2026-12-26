"""Streamable HTTP ASGI application for the Twiggy MCP server."""

from mcp.server.transport_security import TransportSecuritySettings

from app.mcp_server import mcp
from app.mcp_server import tools as _tools  # noqa: F401,E402

# Render handles public hostname routing through its platform proxy.
# Keep Origin validation enabled.
transport_security = TransportSecuritySettings(
    validate_host=False,
)

mcp_asgi_app = mcp.streamable_http_app(
    transport_security=transport_security
)

__all__ = ["mcp", "mcp_asgi_app"]