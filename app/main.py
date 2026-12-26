"""FastAPI entrypoint for Twiggy Commerce API and the remote MCP server."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import settings
from app.db import SessionLocal, init_db
from app.guardrails import GuardrailViolation
from app.mcp_server.server import mcp, mcp_asgi_app
from app.routers import auth, cart, catalog, chat, orders, group_orders
from app.security import get_user_by_token
from app.seed import seed_database
from app.simulator import run_order_simulator


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    with SessionLocal() as db:
        seed_database(db, force=False)

    stop_event = asyncio.Event()
    sim_task = None
    if settings.simulator_enabled:
        sim_task = asyncio.create_task(run_order_simulator(stop_event))

    try:
        # Required by the MCP SDK when its ASGI app is mounted in FastAPI.
        async with mcp.session_manager.run():
            yield
    finally:
        stop_event.set()
        if sim_task:
            sim_task.cancel()
            try:
                await sim_task
            except asyncio.CancelledError:
                pass


app = FastAPI(
    title="Twiggy Commerce API",
    version="0.2.0",
    description=(
        "Per-user isolated food commerce backend with deterministic guardrails "
        "and an authenticated MCP interface."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def require_auth_for_mcp(request: Request, call_next):
    """Require a valid Twiggy bearer token for every Streamable HTTP MCP request."""
    path = request.url.path
    is_mcp_request = path == "/mcp" or path.startswith("/mcp/")

    # Let CORS preflight reach the CORS middleware without a bearer token.
    if is_mcp_request and request.method != "OPTIONS":
        authorization = request.headers.get("authorization", "")
        scheme, separator, raw_token = authorization.partition(" ")
        if not separator or scheme.lower() != "bearer" or not raw_token.strip():
            return JSONResponse(
                status_code=401,
                content={"error": "Authentication required. Supply a Bearer token."},
                headers={"WWW-Authenticate": "Bearer"},
            )

        with SessionLocal() as db:
            user = get_user_by_token(db, raw_token.strip())

        if user is None:
            return JSONResponse(
                status_code=401,
                content={"error": "Invalid or expired bearer token."},
                headers={"WWW-Authenticate": "Bearer"},
            )

    return await call_next(request)


@app.exception_handler(GuardrailViolation)
async def guardrail_exception_handler(_request: Request, exc: GuardrailViolation):
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": exc.code, "message": exc.message}},
    )


@app.get("/health")
def health():
    return {"status": "ok", "service": "twiggy-commerce-api"}


# Register all REST endpoints before the root MCP mount.
app.include_router(auth.router)
app.include_router(catalog.router)
app.include_router(cart.router)
app.include_router(orders.router)
app.include_router(chat.router)
app.include_router(group_orders.router)

# The mounted MCP sub-app exposes its own /mcp route. Keep this last because
# a root mount matches every path not handled by the REST routes above.
app.mount("/", mcp_asgi_app)
