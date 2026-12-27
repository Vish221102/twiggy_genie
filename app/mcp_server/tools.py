"""The eight user-scoped Twiggy commerce tools exposed over MCP."""

from __future__ import annotations

from typing import Callable, TypeVar

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from sqlalchemy.orm import Session

from app.guardrails import GuardrailViolation
from app.models import User
from app.schemas import (
    CartOut,
    MenuResponse,
    OrderOut,
    OrderPreviewOut,
    RestaurantSummary,
    UsualOrderOut,
)
from app.services import cart as cart_service
from app.services import catalog as catalog_service
from app.services import orders as order_service
from app.services import memory as memory_service
from app.mcp_server import mcp
from app.mcp_server.auth import authenticated_session

T = TypeVar("T")
Operation = Callable[[Session, User], T]


def _execute_for_user(ctx: Context, operation: Operation[T]) -> T:
    """Run one existing commerce service using the authenticated MCP caller."""
    with authenticated_session(ctx) as (db, user):
        try:
            return operation(db, user)
        except GuardrailViolation as exc:
            # ToolError tells the model/client that the requested action was blocked.
            raise ToolError(f"{exc.code}: {exc.message}") from exc


@mcp.tool()
def search_restaurants(
    ctx: Context,
    query: str | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    veg_only: bool = False,
    min_rating: float | None = None,
    max_price: int | None = None,
    max_eta_minutes: int | None = None,
    min_spice: int | None = None,
    open_only: bool = True,
    limit: int = 20,
) -> list[RestaurantSummary]:
    """Search restaurants using the authenticated user's city, diet and allergen profile.

    max_price is a per-dish ceiling. max_eta_minutes filters by the backend's
    preparation-plus-travel estimate. The backend applies dietary and allergen rules.
    """
    return _execute_for_user(
        ctx,
        lambda db, user: catalog_service.search_restaurants(
            db,
            user,
            query=query,
            city=city,
            cuisine=cuisine,
            veg_only=veg_only,
            min_rating=min_rating,
            max_price=max_price,
            max_eta_minutes=max_eta_minutes,
            min_spice=min_spice,
            open_only=open_only,
            limit=limit,
        ),
    )


@mcp.tool()
def get_menu(
    ctx: Context,
    restaurant_id: str,
    max_price: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
) -> MenuResponse:
    """Get only dishes that are safe for the authenticated user's profile."""

    return _execute_for_user(
        ctx,
        lambda db, user: catalog_service.get_menu(
            db,
            user,
            restaurant_id,
            only_safe=True,
            max_price=max_price,
            min_spice=min_spice,
            max_spice=max_spice,
        ),
    )


@mcp.tool()
def get_usual_order(ctx: Context, restaurant_id: str) -> UsualOrderOut:
    """Retrieve this authenticated user's most frequent dishes at a restaurant.

    First resolve the restaurant with search_restaurants, then pass its exact ID.
    This tool only reads order history; it never adds items to the cart.
    """
    return _execute_for_user(
        ctx,
        lambda db, user: memory_service.get_usual_order(
            db, user, restaurant_id=restaurant_id
        ),
    )


@mcp.tool()
def add_to_cart(
    ctx: Context,
    dish_id: str,
    quantity: int = 1,
    replace_cart: bool = False,
) -> CartOut:
    """Add a dish to the authenticated user's cart after backend safety checks."""
    return _execute_for_user(
        ctx,
        lambda db, user: cart_service.add_to_cart(
            db,
            user,
            dish_id=dish_id,
            quantity=quantity,
            replace_cart=replace_cart,
        ),
    )


@mcp.tool()
def view_cart(ctx: Context) -> CartOut:
    """View the authenticated user's current cart and calculated total."""
    return _execute_for_user(ctx, cart_service.view_cart)

@mcp.tool()
def update_cart_item(
    ctx: Context,
    dish_id: str,
    quantity: int,
) -> CartOut:
    """Update one cart item. Set quantity to 0 to remove it."""

    def operation(db: Session, user: User) -> CartOut:
        if quantity < 0 or quantity > 50:
            raise GuardrailViolation(
                code="INVALID_QUANTITY",
                message="Quantity must be between 0 and 50.",
                status_code=422,
            )

        return cart_service.update_cart_item(
            db, user, dish_id=dish_id, quantity=quantity
        )

    return _execute_for_user(ctx, operation)


@mcp.tool()
def clear_cart(ctx: Context) -> CartOut:
    """Clear the entire cart when explicitly requested by the user."""
    return _execute_for_user(ctx, cart_service.clear_cart)

@mcp.tool()
def preview_order(
    ctx: Context,
    max_total: int | None = None,
) -> OrderPreviewOut:
    """Validate the cart and create an expiring confirmation ID; does not place an order.

    max_total is an optional hard ceiling for the full total including delivery fees.
    """
    return _execute_for_user(
        ctx,
        lambda db, user: order_service.preview_order(
            db,
            user,
            max_total=max_total,
        ),
    )

@mcp.tool()
def record_high_value_approval(
    ctx: Context,
    confirmation_id: str,
) -> dict:
    """Record explicit high-value approval for the authenticated user."""
    return _execute_for_user(
        ctx,
        lambda db, user: order_service.approve_high_value_order(
            db,
            user,
            confirmation_id,
        ),
    )

@mcp.tool()
def place_order(
    ctx: Context,
    confirmation_id: str,
    high_value_confirmed: bool = False,
) -> OrderOut:
    """Place an order using a valid, unexpired, single-use ID from preview_order.

    For totals above ₹2,000, set high_value_confirmed=true only after the user
    has explicitly provided the additional confirmation requested by the application.
    """
    return _execute_for_user(
        ctx,
        lambda db, user: order_service.place_order(
            db,
            user,
            confirmation_id=confirmation_id,
            high_value_confirmed=high_value_confirmed,
        ),
    )


@mcp.tool()
def track_order(ctx: Context, order_id: str) -> OrderOut:
    """Retrieve the status and details of an order belonging to the authenticated user."""
    return _execute_for_user(
        ctx,
        lambda db, user: order_service.track_order(db, user, order_id),
    )


@mcp.tool()
def cancel_order(ctx: Context, order_id: str) -> OrderOut:
    """Cancel an eligible order belonging to the authenticated user."""
    return _execute_for_user(
        ctx,
        lambda db, user: order_service.cancel_order(db, user, order_id),
    )
