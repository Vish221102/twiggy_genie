"""Read-only preference memory derived from a user's previous orders."""

from __future__ import annotations

from datetime import timezone

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.guardrails import GuardrailViolation
from app.models import Order, OrderItem, Restaurant, User
from app.schemas import UsualOrderItem, UsualOrderOut


def get_usual_order(db: Session, user: User, restaurant_id: str) -> UsualOrderOut:
    """Summarise the user's most frequently ordered dishes at one restaurant.

    Cancelled orders are excluded. The query is always scoped to the authenticated
    user, and this function never changes the cart or places an order.
    """
    restaurant = db.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise GuardrailViolation(
            code="RESTAURANT_NOT_FOUND",
            message="Restaurant not found. Search for the restaurant again.",
            status_code=404,
        )

    valid_order_filter = (
        Order.user_id == user.id,
        Order.restaurant_id == restaurant_id,
        Order.status != "CANCELLED",
    )

    total_orders = db.execute(
        select(func.count(Order.id)).where(*valid_order_filter)
    ).scalar_one()

    rows = db.execute(
        select(
            OrderItem.dish_id,
            OrderItem.dish_name,
            func.count(func.distinct(Order.id)).label("order_count"),
            func.sum(OrderItem.quantity).label("total_quantity"),
            func.max(Order.created_at).label("last_ordered_at"),
        )
        .join(Order, Order.id == OrderItem.order_id)
        .where(*valid_order_filter)
        .group_by(OrderItem.dish_id, OrderItem.dish_name)
        .order_by(
            desc("order_count"),
            desc("total_quantity"),
            desc("last_ordered_at"),
            OrderItem.dish_name.asc(),
        )
        .limit(10)
    ).all()

    items = []
    for row in rows:
        # SQLite stores timezone-aware SQLAlchemy DateTime values without the
        # timezone offset. Treat those naive values as UTC before Pydantic/MCP
        # serializes them to an RFC 3339 date-time string.
        last_ordered_at = row.last_ordered_at
        if last_ordered_at is not None and last_ordered_at.tzinfo is None:
            last_ordered_at = last_ordered_at.replace(tzinfo=timezone.utc)

        items.append(
            UsualOrderItem(
                dish_id=row.dish_id,
                dish_name=row.dish_name,
                order_count=int(row.order_count),
                total_quantity=int(row.total_quantity),
                suggested_quantity=max(
                    1, int(round(int(row.total_quantity) / int(row.order_count)))
                ),
                last_ordered_at=last_ordered_at,
            )
        )

    if not items:
        message = f"There is no previous order history for {restaurant.name} yet."
    else:
        message = (
            f"Found {total_orders} previous non-cancelled order(s) from "
            f"{restaurant.name}. Dishes are ranked by how many separate orders "
            "contained them; suggested quantities are rounded averages."
        )

    return UsualOrderOut(
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        total_orders=int(total_orders),
        items=items,
        message=message,
    )
