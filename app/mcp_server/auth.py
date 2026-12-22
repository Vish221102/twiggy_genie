"""Authentication helpers shared by Twiggy MCP tools."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.models import User
from app.security import get_user_by_token


def _bearer_token_from_context(ctx: Context) -> str:
    """Read a Bearer token from the current Streamable HTTP request."""
    headers = ctx.headers or {}
    authorization = headers.get("authorization") or headers.get("Authorization")
    if not authorization:
        raise ToolError("Authentication required. Supply Authorization: Bearer <token>.")

    scheme, separator, raw_token = authorization.partition(" ")
    if not separator or scheme.lower() != "bearer" or not raw_token.strip():
        raise ToolError("Invalid Authorization header. Expected Bearer <token>.")

    return raw_token.strip()


@contextmanager
def authenticated_session(ctx: Context) -> Iterator[tuple[Session, User]]:
    """Open a database session and resolve the user from a verified bearer token."""
    raw_token = _bearer_token_from_context(ctx)
    db = SessionLocal()
    try:
        user = get_user_by_token(db, raw_token)
        if user is None:
            raise ToolError("Invalid or expired bearer token. Obtain a fresh Twiggy token.")
        yield db, user
    finally:
        db.close()
