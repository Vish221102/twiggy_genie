"""Catalog search and menu retrieval shared by REST API and MCP server."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.guardrails import (
    GuardrailViolation,
    check_diet_allowed,
    estimate_eta_minutes,
    find_allergen_conflicts,
    resolve_user_coords,
    sanitize_untrusted_text,
)
from app.models import Dish, Restaurant, User
from app.schemas import DishOut, MenuResponse, RestaurantSummary


def _to_restaurant_summary(
    restaurant: Restaurant,
    user: User,
    prep_minutes: int = 18,
) -> RestaurantSummary:
    user_lat, user_lng = resolve_user_coords(user.city, user.lat, user.lng)
    eta, dist_km = estimate_eta_minutes(
        prep_minutes=prep_minutes,
        restaurant_lat=restaurant.lat,
        restaurant_lng=restaurant.lng,
        user_lat=user_lat,
        user_lng=user_lng,
    )
    clean_desc, flagged = sanitize_untrusted_text(restaurant.description)
    return RestaurantSummary(
        id=restaurant.id,
        name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        description=clean_desc,
        injection_flagged=flagged,
        lat=restaurant.lat,
        lng=restaurant.lng,
        rating=restaurant.rating,
        open_hours=restaurant.open_hours,
        is_open=restaurant.is_open,
        price_band=restaurant.price_band,
        distance_km=dist_km,
        eta_minutes=eta,
    )


def search_restaurants(
    db: Session,
    user: User,
    *,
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
    """Filter restaurants by city, cuisine, rating, open status, dish constraints, and ETA."""
    if city and city.strip().casefold() != user.city.strip().casefold():
        raise GuardrailViolation(
            code="CITY_MISMATCH",
            message=(
                f"Your selected city is {user.city}. Change your profile city first "
                "to browse restaurants elsewhere."
            ),
            status_code=403,
        )

    stmt = select(Restaurant).where(Restaurant.city.ilike(user.city))
    if cuisine:
        stmt = stmt.where(Restaurant.cuisine.ilike(f"%{cuisine}%"))
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_rating)
    if open_only:
        stmt = stmt.where(Restaurant.is_open.is_(True))

    restaurants = db.execute(stmt).scalars().all()
    q = query.strip().lower() if query else None

    results: list[RestaurantSummary] = []
    for restaurant in restaurants:
        dishes = (
            db.execute(select(Dish).where(Dish.restaurant_id == restaurant.id))
            .scalars()
            .all()
        )
        if not dishes:
            continue

        matching_dishes: list[Dish] = []
        for dish in dishes:
            if veg_only and dish.veg_type != "veg":
                continue
            if max_price is not None and dish.price > max_price:
                continue
            if min_spice is not None and dish.spice_level < min_spice:
                continue

            diet_ok, _ = check_diet_allowed(
                user.diet, dish.veg_type, dish.jain_friendly
            )
            if not diet_ok:
                continue
            if find_allergen_conflicts(user.allergens, dish.allergens):
                continue
            if q:
                haystack = f"{restaurant.name} {restaurant.cuisine} {dish.name}".lower()
                if q not in haystack:
                    continue
            matching_dishes.append(dish)

        if not matching_dishes:
            continue

        # Use the quickest eligible dish, not an average that may describe no dish.
        fastest_prep = min(dish.prep_minutes for dish in matching_dishes)
        summary = _to_restaurant_summary(
            restaurant, user, prep_minutes=fastest_prep
        )
        if max_eta_minutes is not None and summary.eta_minutes > max_eta_minutes:
            continue
        results.append(summary)

    results.sort(key=lambda item: (-item.rating, item.eta_minutes))
    return results[: max(1, min(limit, 50))]


def get_menu(
    db: Session,
    user: User,
    restaurant_id: str,
    *,
    only_safe: bool = False,
    max_price: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
) -> MenuResponse:
    """Return a restaurant's menu with ETA and per-dish safety flags for the authenticated user."""
    restaurant = db.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise GuardrailViolation(
            code="RESTAURANT_NOT_FOUND",
            message=f"Restaurant '{restaurant_id}' not found.",
            status_code=404,
        )

    if restaurant.city.strip().casefold() != user.city.strip().casefold():
        raise GuardrailViolation(
            code="CITY_MISMATCH",
            message=(
                f"{restaurant.name} is in {restaurant.city}, but your selected city is {user.city}."
            ),
            status_code=403,
        )

    dishes = (
        db.execute(
            select(Dish)
            .where(Dish.restaurant_id == restaurant_id)
            .order_by(Dish.id)
        )
        .scalars()
        .all()
    )
    user_lat, user_lng = resolve_user_coords(user.city, user.lat, user.lng)

    dish_outs: list[DishOut] = []
    for dish in dishes:
        if max_price is not None and dish.price > max_price:
            continue
        if min_spice is not None and dish.spice_level < min_spice:
            continue
        if max_spice is not None and dish.spice_level > max_spice:
            continue

        diet_ok, diet_reason = check_diet_allowed(
            user.diet, dish.veg_type, dish.jain_friendly
        )
        allergen_conflicts = find_allergen_conflicts(
            user.allergens, dish.allergens
        )

        blocked_reasons: list[str] = []
        if not restaurant.is_open:
            blocked_reasons.append("Restaurant is currently closed.")
        if not diet_ok and diet_reason:
            blocked_reasons.append(diet_reason)
        if allergen_conflicts:
            blocked_reasons.append(
                f"Contains your allergen(s): {', '.join(allergen_conflicts)}."
            )

        safe = not blocked_reasons
        if only_safe and not safe:
            continue

        eta, _ = estimate_eta_minutes(
            prep_minutes=dish.prep_minutes,
            restaurant_lat=restaurant.lat,
            restaurant_lng=restaurant.lng,
            user_lat=user_lat,
            user_lng=user_lng,
        )
        dish_outs.append(
            DishOut(
                id=dish.id,
                restaurant_id=dish.restaurant_id,
                name=dish.name,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                spice_level=dish.spice_level,
                allergens=list(dish.allergens or []),
                price=dish.price,
                prep_minutes=dish.prep_minutes,
                rating=dish.rating,
                eta_minutes=eta,
                safe_for_user=safe,
                blocked_reason=" ".join(blocked_reasons) if blocked_reasons else None,
            )
        )

    # The summary reflects the quickest dish actually returned in this menu response.
    fastest_visible_prep = min(
        (dish.prep_minutes for dish in dish_outs),
        default=18,
    )
    return MenuResponse(
        restaurant=_to_restaurant_summary(
            restaurant, user, prep_minutes=fastest_visible_prep
        ),
        dishes=dish_outs,
    )
