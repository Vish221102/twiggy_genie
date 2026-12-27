"""Order service implementing the code-enforced preview_order -> place_order confirmation flow."""

from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.config import settings
from app.guardrails import (
    CANCELLABLE_STATUSES,
    GuardrailViolation,
    compute_checkout_hash,
    enforce_dish_guardrails,
)
from app.models import CartItem, Dish, Order, OrderConfirmation, OrderItem, Restaurant, User
from app.schemas import OrderItemOut, OrderOut, OrderPreviewOut
from app.services.cart import view_cart


def _ensure_aware_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _checkout_hash(cart, user: User) -> str:
    """Create a confirmation hash bound to both the cart and current user profile."""
    return compute_checkout_hash(
        [(item.dish_id, item.quantity, item.unit_price) for item in cart.items],
        user_id=user.id,
        diet=user.diet,
        allergens=user.allergens,
        city=user.city,
        address=user.address,
        lat=user.lat,
        lng=user.lng,
        budget=user.budget,
        restaurant_id=cart.restaurant_id,
        subtotal=cart.subtotal,
        delivery_fee=cart.delivery_fee,
        total_amount=cart.total_amount,
        eta_minutes=cart.eta_minutes,
    )


def _to_order_out(db: Session, order: Order) -> OrderOut:
    restaurant = db.get(Restaurant, order.restaurant_id)
    return OrderOut(
        id=order.id,
        user_id=order.user_id,
        restaurant_id=order.restaurant_id,
        restaurant_name=restaurant.name if restaurant else order.restaurant_id,
        confirmation_id=order.confirmation_id,
        status=order.status,
        subtotal=order.subtotal,
        delivery_fee=order.delivery_fee,
        total_amount=order.total_amount,
        delivery_address=order.delivery_address,
        eta_minutes=order.eta_minutes,
        created_at=_ensure_aware_utc(order.created_at),
        updated_at=_ensure_aware_utc(order.updated_at),
        items=[
            OrderItemOut(
                dish_id=item.dish_id,
                dish_name=item.dish_name,
                unit_price=item.unit_price,
                quantity=item.quantity,
                line_total=item.unit_price * item.quantity,
            )
            for item in order.items
        ],
        status_history=list(order.status_history or []),
    )


def _revalidate_current_cart(db: Session, user: User, cart) -> Restaurant:
    """Recheck live restaurant, dish, dietary and allergen rules at checkout."""
    if not cart.items or not cart.restaurant_id:
        raise GuardrailViolation(
            code="EMPTY_CART",
            message="Your cart is empty. Add items before previewing an order.",
            status_code=400,
        )

    restaurant = db.get(Restaurant, cart.restaurant_id)
    if restaurant is None:
        raise GuardrailViolation(
            code="RESTAURANT_NOT_FOUND",
            message="Restaurant not found.",
            status_code=404,
        )

    if restaurant.city.strip().casefold() != user.city.strip().casefold():
        raise GuardrailViolation(
            code="CITY_MISMATCH",
            message=(
                f"Your cart restaurant is in {restaurant.city}, but your selected city is {user.city}."
            ),
            status_code=403,
        )

    for item in cart.items:
        dish = db.get(Dish, item.dish_id)
        if dish is None:
            raise GuardrailViolation(
                code="DISH_NOT_FOUND",
                message=f"Dish '{item.dish_id}' not found.",
                status_code=404,
            )
        if dish.restaurant_id != restaurant.id:
            raise GuardrailViolation(
                code="CART_RESTAURANT_MISMATCH",
                message="Your cart contains an item from a different restaurant.",
                status_code=409,
            )

        enforce_dish_guardrails(
            user_diet=user.diet,
            user_allergens=user.allergens,
            restaurant_is_open=restaurant.is_open,
            restaurant_name=restaurant.name,
            dish_name=dish.name,
            dish_veg_type=dish.veg_type,
            dish_jain_friendly=dish.jain_friendly,
            dish_allergens=dish.allergens,
        )

    return restaurant


def preview_order(
    db: Session,
    user: User,
    *,
    max_total: int | None = None,
) -> OrderPreviewOut:
    """Validate cart and profile, then mint a single-use, expiring confirmation ID."""
    cart = view_cart(db, user)

    if max_total is not None and max_total < 1:
        raise GuardrailViolation(
            code="INVALID_MAX_TOTAL",
            message="max_total must be a positive amount in INR.",
            status_code=422,
        )

    if not cart.items or not cart.restaurant_id:
        raise GuardrailViolation(
            code="EMPTY_CART",
            message="Your cart is empty. Add items before previewing an order.",
            status_code=400,
        )

    restaurant = _revalidate_current_cart(db, user, cart)

    # An explicitly supplied request budget is a hard ceiling including delivery fees.
    if max_total is not None and cart.total_amount > max_total:
        raise GuardrailViolation(
            code="BUDGET_EXCEEDED",
            message=(
                f"Cart total ₹{cart.total_amount} exceeds "
                f"your maximum budget of ₹{max_total}."
            ),
            status_code=422,
        )

    checkout_hash = _checkout_hash(cart, user)
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(seconds=settings.confirmation_ttl_seconds)
    confirmation_id = f"cfm_{secrets.token_urlsafe(18)}"
    requires_high_value = cart.total_amount > settings.high_value_threshold_inr

    confirmation = OrderConfirmation(
        id=confirmation_id,
        user_id=user.id,
        restaurant_id=restaurant.id,
        cart_hash=checkout_hash,
        items_snapshot=[item.model_dump() for item in cart.items],
        subtotal=cart.subtotal,
        delivery_fee=cart.delivery_fee,
        total_amount=cart.total_amount,
        delivery_address=user.address,
        eta_minutes=cart.eta_minutes,
        requires_high_value_confirm=requires_high_value,
        created_at=now,
        expires_at=expires_at,
        used_at=None,
    )
    db.add(confirmation)
    db.commit()

    if requires_high_value:
        message = (
            f"High-value order (₹{cart.total_amount} > "
            f"₹{settings.high_value_threshold_inr}). Ask the user for "
            "explicit additional confirmation before placing the order."
        )
    else:
        message = (
            "Review the preview and obtain explicit user confirmation "
            "before placing the order."
        )

    return OrderPreviewOut(
        confirmation_id=confirmation_id,
        expires_at=expires_at,
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        delivery_address=user.address,
        items=cart.items,
        subtotal=cart.subtotal,
        delivery_fee=cart.delivery_fee,
        total_amount=cart.total_amount,
        eta_minutes=cart.eta_minutes,
        requires_high_value_confirm=requires_high_value,
        message=message,
    )

def approve_high_value_order(
    db: Session,
    user: User,
    confirmation_id: str,
) -> dict:
    confirmation = db.get(OrderConfirmation, confirmation_id)

    if confirmation is None or confirmation.user_id != user.id:
        raise GuardrailViolation(
            code="INVALID_CONFIRMATION",
            message="Invalid order confirmation."
        )

    now = datetime.now(timezone.utc)

    if confirmation.used_at is not None:
        raise GuardrailViolation(
            code="CONFIRMATION_ALREADY_USED",
            message="This order confirmation has already been used."
        )

    if _ensure_aware_utc(confirmation.expires_at) <= now:
        raise GuardrailViolation(
            code="CONFIRMATION_EXPIRED",
            message="This order preview has expired. Please create a new preview."
        )

    if not confirmation.requires_high_value_confirm:
        raise GuardrailViolation(
            code="HIGH_VALUE_APPROVAL_NOT_REQUIRED",
            message="This order does not require additional high-value approval."
        )

    confirmation.high_value_approved_at = now
    db.commit()

    return {
        "approved": True,
        "confirmation_id": confirmation.id,
        "message": "High-value order approval recorded."
    }

def place_order(
    db: Session,
    user: User,
    *,
    confirmation_id: str,
    high_value_confirmed: bool = False,
) -> OrderOut:
    """Place an order only with a valid, current, user-owned, single-use confirmation."""
    if not confirmation_id:
        raise GuardrailViolation(
            code="CONFIRMATION_REQUIRED",
            message="A valid confirmation_id from preview_order is required to place an order.",
            status_code=400,
        )

    confirmation = db.get(OrderConfirmation, confirmation_id)
    if confirmation is None or confirmation.user_id != user.id:
        raise GuardrailViolation(
            code="INVALID_CONFIRMATION_ID",
            message="Invalid confirmation_id for this user.",
            status_code=403,
        )

    if confirmation.used_at is not None:
        raise GuardrailViolation(
            code="CONFIRMATION_ALREADY_USED",
            message="This confirmation_id has already been used. Call preview_order again.",
            status_code=409,
        )

    now = datetime.now(timezone.utc)
    if now > _ensure_aware_utc(confirmation.expires_at):
        raise GuardrailViolation(
            code="CONFIRMATION_EXPIRED",
            message="This confirmation_id has expired. Call preview_order again.",
            status_code=410,
        )

    # Recompute from the live cart and current profile, not from LLM-supplied values.
    cart = view_cart(db, user)
    if not cart.items:
        raise GuardrailViolation(
            code="EMPTY_CART",
            message="Your cart is empty. Call preview_order after adding items.",
            status_code=400,
        )

    restaurant = _revalidate_current_cart(db, user, cart)
    current_hash = _checkout_hash(cart, user)
    if current_hash != confirmation.cart_hash:
        raise GuardrailViolation(
            code="CART_MODIFIED_AFTER_PREVIEW",
            message=(
                "Your cart or checkout profile changed after preview_order. "
                "Call preview_order again to get a new confirmation_id."
            ),
            status_code=409,
        )

    # Recheck the stored checkout snapshot against freshly calculated totals.
    if (
        cart.restaurant_id != confirmation.restaurant_id
        or cart.subtotal != confirmation.subtotal
        or cart.delivery_fee != confirmation.delivery_fee
        or cart.total_amount != confirmation.total_amount
        or cart.eta_minutes != confirmation.eta_minutes
        or user.address != confirmation.delivery_address
    ):
        raise GuardrailViolation(
            code="CHECKOUT_CHANGED_AFTER_PREVIEW",
            message="Checkout details changed. Preview the order again before placing it.",
            status_code=409,
        )

    requires_high_value = cart.total_amount > settings.high_value_threshold_inr

    if confirmation.requires_high_value_confirm or requires_high_value:
        if confirmation.high_value_approved_at is None:
            raise GuardrailViolation(
                code="HIGH_VALUE_CONFIRMATION_REQUIRED",
                message="Explicit user approval is required for orders above ₹2,000.",
                status_code=422,
            )
    # Atomically claim the confirmation. Only one concurrent request can change
    # used_at from NULL to a timestamp. This update is part of the order transaction.
    try:
        claimed = db.execute(
            update(OrderConfirmation)
            .where(
                OrderConfirmation.id == confirmation.id,
                OrderConfirmation.user_id == user.id,
                OrderConfirmation.used_at.is_(None),
                OrderConfirmation.expires_at >= now,
            )
            .values(used_at=now)
            .execution_options(synchronize_session=False)
        )

        if claimed.rowcount != 1:
            db.rollback()
            raise GuardrailViolation(
                code="CONFIRMATION_ALREADY_USED",
                message="This confirmation is no longer valid. Preview your order again.",
                status_code=409,
            )

        order_id = f"ord_{uuid.uuid4().hex[:12]}"
        order = Order(
            id=order_id,
            user_id=user.id,
            restaurant_id=restaurant.id,
            confirmation_id=confirmation.id,
            status="PLACED",
            subtotal=cart.subtotal,
            delivery_fee=cart.delivery_fee,
            total_amount=cart.total_amount,
            delivery_address=user.address,
            eta_minutes=cart.eta_minutes,
            created_at=now,
            updated_at=now,
            status_history=[{"status": "PLACED", "at": now.isoformat()}],
        )
        db.add(order)
        db.flush()

        # Save the exact items which were previewed and revalidated.
        for snapshot_item in confirmation.items_snapshot:
            db.add(
                OrderItem(
                    order_id=order.id,
                    dish_id=snapshot_item["dish_id"],
                    dish_name=snapshot_item["dish_name"],
                    unit_price=int(snapshot_item["unit_price"]),
                    quantity=int(snapshot_item["quantity"]),
                )
            )

        db.execute(delete(CartItem).where(CartItem.user_id == user.id))
        db.commit()
        db.refresh(order)
    except Exception:
        db.rollback()
        raise

    return _to_order_out(db, order)


def list_orders(db: Session, user: User) -> list[OrderOut]:
    orders = (
        db.execute(
            select(Order)
            .where(Order.user_id == user.id)
            .order_by(Order.created_at.desc())
        )
        .scalars()
        .all()
    )
    return [_to_order_out(db, order) for order in orders]


def track_order(db: Session, user: User, order_id: str) -> OrderOut:
    order = db.execute(
        select(Order).where(Order.id == order_id, Order.user_id == user.id)
    ).scalar_one_or_none()
    if order is None:
        raise GuardrailViolation(
            code="ORDER_NOT_FOUND",
            message=f"Order '{order_id}' not found for this user.",
            status_code=404,
        )
    return _to_order_out(db, order)


def cancel_order(db: Session, user: User, order_id: str) -> OrderOut:
    order = db.execute(
        select(Order).where(Order.id == order_id, Order.user_id == user.id)
    ).scalar_one_or_none()
    if order is None:
        raise GuardrailViolation(
            code="ORDER_NOT_FOUND",
            message=f"Order '{order_id}' not found for this user.",
            status_code=404,
        )
    if order.status not in CANCELLABLE_STATUSES:
        raise GuardrailViolation(
            code="ORDER_NOT_CANCELLABLE",
            message=f"Order '{order_id}' cannot be cancelled while in status '{order.status}'.",
            status_code=409,
        )

    now = datetime.now(timezone.utc)
    history = list(order.status_history or [])
    history.append({"status": "CANCELLED", "at": now.isoformat()})
    order.status = "CANCELLED"
    order.status_history = history
    order.updated_at = now
    db.commit()
    db.refresh(order)
    return _to_order_out(db, order)
