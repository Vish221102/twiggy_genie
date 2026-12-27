"""Cart service with code-enforced diet, allergen, and closed-restaurant guardrails."""

from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import settings
from app.guardrails import (
    GuardrailViolation,
    compute_delivery_fee,
    enforce_dish_guardrails,
    estimate_eta_minutes,
    resolve_user_coords,
)
from app.models import CartItem, Dish, Restaurant, User
from app.schemas import CartItemOut, CartOut


def view_cart(db: Session, user: User) -> CartOut:
    rows = (
        db.execute(
            select(CartItem)
            .where(CartItem.user_id == user.id)
            .order_by(CartItem.id)
        )
        .scalars()
        .all()
    )
    if not rows:
        return CartOut(
            user_id=user.id,
            items=[],
            item_count=0,
            subtotal=0,
            delivery_fee=0,
            total_amount=0,
            distance_km=0.0,
            eta_minutes=0,
            requires_high_value_confirm=False,
        )

    restaurant = db.get(Restaurant, rows[0].restaurant_id)
    user_lat, user_lng = resolve_user_coords(user.city, user.lat, user.lng)

    items_out: list[CartItemOut] = []
    subtotal = 0
    item_count = 0
    max_prep = 0

    for row in rows:
        dish = db.get(Dish, row.dish_id)
        rest = db.get(Restaurant, row.restaurant_id)
        if not dish or not rest:
            continue
        line_total = dish.price * row.quantity
        subtotal += line_total
        item_count += row.quantity
        max_prep = max(max_prep, dish.prep_minutes)
        items_out.append(
            CartItemOut(
                dish_id=dish.id,
                dish_name=dish.name,
                restaurant_id=rest.id,
                restaurant_name=rest.name,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                spice_level=dish.spice_level,
                allergens=list(dish.allergens or []),
                unit_price=dish.price,
                quantity=row.quantity,
                line_total=line_total,
            )
        )

    eta, dist_km = (
        estimate_eta_minutes(
            prep_minutes=max_prep,
            restaurant_lat=restaurant.lat,
            restaurant_lng=restaurant.lng,
            user_lat=user_lat,
            user_lng=user_lng,
        )
        if restaurant
        else (0, 0.0)
    )
    delivery_fee = compute_delivery_fee(subtotal, dist_km)
    total_amount = subtotal + delivery_fee

    return CartOut(
        user_id=user.id,
        restaurant_id=restaurant.id if restaurant else None,
        restaurant_name=restaurant.name if restaurant else None,
        items=items_out,
        item_count=item_count,
        subtotal=subtotal,
        delivery_fee=delivery_fee,
        total_amount=total_amount,
        distance_km=dist_km,
        eta_minutes=eta,
        requires_high_value_confirm=total_amount > settings.high_value_threshold_inr,
    )


def add_to_cart(
    db: Session,
    user: User,
    *,
    dish_id: str,
    quantity: int = 1,
    replace_cart: bool = False,
) -> CartOut:
    """Validate guardrails in code before inserting or incrementing a dish in the user's cart."""
    if quantity < 1:
        raise GuardrailViolation(
            code="INVALID_QUANTITY",
            message="Quantity must be at least 1.",
            status_code=422,
        )

    dish = db.get(Dish, dish_id)
    if dish is None:
        raise GuardrailViolation(
            code="DISH_NOT_FOUND",
            message=f"Dish '{dish_id}' not found.",
            status_code=404,
        )

    restaurant = db.get(Restaurant, dish.restaurant_id)
    if restaurant is None:
        raise GuardrailViolation(
            code="RESTAURANT_NOT_FOUND",
            message=f"Restaurant '{dish.restaurant_id}' not found.",
            status_code=404,
        )

    if restaurant.city.strip().casefold() != user.city.strip().casefold():
        raise GuardrailViolation(
            code="CITY_MISMATCH",
            message=(
                f"This restaurant is in {restaurant.city}; your selected city is {user.city}."
            ),
            status_code=403,
        )

    # Hard code-level guardrails: closed restaurant, diet, allergens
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

    existing_items = db.execute(select(CartItem).where(CartItem.user_id == user.id)).scalars().all()
    if existing_items and existing_items[0].restaurant_id != restaurant.id:
        if not replace_cart:
            raise GuardrailViolation(
                code="DIFFERENT_RESTAURANT",
                message=(
                    f"Your cart currently has items from '{existing_items[0].restaurant.name}'. "
                    "Pass replace_cart=true or clear the cart before ordering from a different restaurant."
                ),
                status_code=409,
            )
        db.execute(delete(CartItem).where(CartItem.user_id == user.id))
        db.flush()

    existing = db.execute(
        select(CartItem).where(CartItem.user_id == user.id, CartItem.dish_id == dish.id)
    ).scalar_one_or_none()

    if existing:
        existing.quantity += quantity
    else:
        db.add(
            CartItem(
                user_id=user.id,
                restaurant_id=restaurant.id,
                dish_id=dish.id,
                quantity=quantity,
            )
        )
    db.commit()
    return view_cart(db, user)


def update_cart_item(db: Session, user: User, *, dish_id: str, quantity: int) -> CartOut:
    existing = db.execute(
        select(CartItem).where(CartItem.user_id == user.id, CartItem.dish_id == dish_id)
    ).scalar_one_or_none()
    if existing is None:
        raise GuardrailViolation(
            code="CART_ITEM_NOT_FOUND",
            message=f"Dish '{dish_id}' is not in your cart.",
            status_code=404,
        )
    if quantity <= 0:
        db.delete(existing)
    else:
        existing.quantity = quantity
    db.commit()
    return view_cart(db, user)


def clear_cart(db: Session, user: User) -> CartOut:
    db.execute(delete(CartItem).where(CartItem.user_id == user.id))
    db.commit()
    return view_cart(db, user)
