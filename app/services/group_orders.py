"""Host Mode: group session creation and guest joining."""

from __future__ import annotations

from sqlalchemy import func, select, update

import hashlib
import json

from app.config import settings

from app.guardrails import (
    GuardrailViolation,
    normalize_allergens,
    normalize_diet,
    enforce_dish_guardrails,
    compute_delivery_fee,
    estimate_eta_minutes,
    resolve_user_coords,
)

from app.models import (
    Dish,
    GroupOrderConfirmation,
    GroupOrderItem,
    GroupOrderMember,
    GroupOrderSession,
    Order,
    OrderItem,
    Restaurant,
    User,
)

from app.schemas import (
    GroupOrderPreviewOut,
    GroupCheckoutItemOut,
    OrderItemOut,
    OrderOut,
)

from app.security import hash_token, hash_password, verify_password

from app.security import hash_token, hash_password

import secrets
import uuid

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.guardrails import (
    enforce_dish_guardrails,
    GuardrailViolation,
    normalize_allergens,
    normalize_diet,
)
from app.models import (
    Dish,
    GroupOrderItem,
    GroupOrderMember,
    GroupOrderSession,
    Restaurant,
    User,
)

from app.schemas import (
    GroupGuestMenuOut,
    GroupGuestDishOut,
    GroupGuestCartOut,
    GroupGuestCartItemOut,
    GroupHostCartOut,
    GroupHostMemberCartOut,
    GroupHostCartItemOut,
)

def _ensure_aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)

def create_group_session(
    db: Session,
    host: User,
    *,
    restaurant_id: str,
    host_pin: str,
    max_guests: int = 20,
    expires_in_minutes: int = 240,
):
    """Create a restaurant-locked group session."""

    restaurant = db.get(Restaurant, restaurant_id)

    if restaurant is None:
        raise GuardrailViolation(
            code="RESTAURANT_NOT_FOUND",
            message="Selected restaurant was not found.",
            status_code=404,
        )

    if restaurant.city.strip().casefold() != host.city.strip().casefold():
        raise GuardrailViolation(
            code="CITY_MISMATCH",
            message=(
                f"This restaurant is in {restaurant.city}; your selected city is {host.city}."
            ),
            status_code=403,
        )

    if not restaurant.is_open:
        raise GuardrailViolation(
            code="RESTAURANT_CLOSED",
            message="This restaurant is currently closed.",
            status_code=409,
        )

    now = datetime.now(timezone.utc)

    invite_token = secrets.token_urlsafe(32)

    group = GroupOrderSession(
        id=str(uuid.uuid4()),
        host_user_id=host.id,
        restaurant_id=restaurant.id,
        invite_token_hash=hash_token(invite_token),
        status="OPEN",
        max_guests=max_guests,
        created_at=now,
        updated_at=now,
        expires_at=now + timedelta(minutes=expires_in_minutes),
        host_pin_hash=hash_password(host_pin),
        pin_failed_attempts=0,
        pin_locked_until=None,
    )

    host_member = GroupOrderMember(
        id=str(uuid.uuid4()),
        group_id=group.id,
        user_id=host.id,
        display_name=host.name,
        role="HOST",
        diet=host.diet,
        allergens=list(host.allergens or []),
        is_active=True,
        joined_at=now,
    )

    db.add(group)
    db.add(host_member)
    db.commit()
    db.refresh(group)

    return {
        "id": group.id,
        "restaurant_id": restaurant.id,
        "restaurant_name": restaurant.name,
        "invite_token": invite_token,
        "invite_path": f"/group/{invite_token}",
        "status": group.status,
        "max_guests": group.max_guests,
        "expires_at": group.expires_at,
    }

def join_group_session(
    db: Session,
    *,
    invite_token: str,
    display_name: str,
    diet: str,
    allergens: list[str],
):
    """Join an existing group using its invitation token."""

    # Lock the group row to prevent concurrent joins exceeding the guest limit.
    group = db.execute(
        select(GroupOrderSession)
        .where(
            GroupOrderSession.invite_token_hash == hash_token(invite_token)
        )
        .with_for_update()
    ).scalar_one_or_none()

    if group is None:
        raise GuardrailViolation(
            code="INVALID_GROUP_INVITATION",
            message="This group invitation is invalid.",
            status_code=404,
        )

    if group.status != "OPEN":
        raise GuardrailViolation(
            code="GROUP_NOT_OPEN",
            message="This group is no longer accepting guests.",
            status_code=409,
        )

    now = datetime.now(timezone.utc)

    if _ensure_aware_utc(group.expires_at) <= now:
        group.status = "EXPIRED"
        db.commit()

        raise GuardrailViolation(
            code="GROUP_EXPIRED",
            message="This group invitation has expired.",
            status_code=410,
        )

    restaurant = db.get(Restaurant, group.restaurant_id)

    if restaurant is None or not restaurant.is_open:
        raise GuardrailViolation(
            code="RESTAURANT_UNAVAILABLE",
            message="The selected restaurant is no longer accepting orders.",
            status_code=409,
        )

    guest_count = db.execute(
        select(func.count())
        .select_from(GroupOrderMember)
        .where(
            GroupOrderMember.group_id == group.id,
            GroupOrderMember.role == "GUEST",
            GroupOrderMember.is_active.is_(True),
        )
    ).scalar_one()

    if guest_count >= group.max_guests:
        raise GuardrailViolation(
            code="GROUP_FULL",
            message="This group has reached its guest limit.",
            status_code=409,
        )

    # Each guest receives an independent, opaque access token.
    access_token = f"twg_group_{secrets.token_urlsafe(32)}"

    member = GroupOrderMember(
        id=str(uuid.uuid4()),
        group_id=group.id,
        user_id=None,
        display_name=display_name.strip(),
        role="GUEST",
        access_token_hash=hash_token(access_token),
        diet=normalize_diet(diet),
        allergens=normalize_allergens(allergens),
        is_active=True,
        joined_at=now,
    )

    db.add(member)
    db.commit()

    return {
        "group_id": group.id,
        "member_id": member.id,
        "display_name": member.display_name,
        "role": "GUEST",
        "restaurant_id": restaurant.id,
        "restaurant_name": restaurant.name,
        "access_token": access_token,
        "expires_at": group.expires_at,
    }

# --- Host Mode: shared group cart ---

def _get_group_for_member(
    db: Session,
    member: GroupOrderMember,
    group_id: str,
    *,
    require_open: bool = False,
) -> GroupOrderSession:
    """Verify that the authenticated member belongs to this active group."""

    if not member.is_active or member.group_id != group_id:
        raise GuardrailViolation(
            code="GROUP_ACCESS_DENIED",
            message="You do not have access to this group.",
            status_code=403,
        )

    group = db.get(GroupOrderSession, group_id)

    if group is None:
        raise GuardrailViolation(
            code="GROUP_NOT_FOUND",
            message="Group session not found.",
            status_code=404,
        )

    if group.status in {"OPEN", "LOCKED"}:
        if _ensure_aware_utc(group.expires_at) <= datetime.now(timezone.utc):
            group.status = "EXPIRED"
            db.commit()
            raise GuardrailViolation(
                code="GROUP_EXPIRED",
                message="This group session has expired.",
                status_code=410,
            )

    if group.status not in {"OPEN", "LOCKED"}:
        raise GuardrailViolation(
            code="GROUP_NOT_ACTIVE",
            message="This group session is no longer active.",
            status_code=409,
        )

    if require_open and group.status != "OPEN":
        raise GuardrailViolation(
            code="GROUP_LOCKED",
            message="The host has locked this group. Changes are no longer allowed.",
            status_code=409,
        )

    return group

def _validate_group_dish(
    db: Session,
    group: GroupOrderSession,
    member: GroupOrderMember,
    dish_id: str,
) -> Dish:
    """Check that a dish belongs to the group's restaurant and is safe for the member."""

    dish = db.get(Dish, dish_id)

    if dish is None:
        raise GuardrailViolation(
            code="DISH_NOT_FOUND",
            message="Dish not found. Please refresh the menu.",
            status_code=404,
        )

    if dish.restaurant_id != group.restaurant_id:
        raise GuardrailViolation(
            code="DISH_WRONG_RESTAURANT",
            message="This dish does not belong to the restaurant selected by the host.",
            status_code=409,
        )

    restaurant = db.get(Restaurant, group.restaurant_id)

    if restaurant is None:
        raise GuardrailViolation(
            code="RESTAURANT_NOT_FOUND",
            message="The selected restaurant could not be found.",
            status_code=404,
        )

    enforce_dish_guardrails(
        user_diet=member.diet,
        user_allergens=member.allergens or [],
        restaurant_is_open=restaurant.is_open,
        restaurant_name=restaurant.name,
        dish_name=dish.name,
        dish_veg_type=dish.veg_type,
        dish_jain_friendly=dish.jain_friendly,
        dish_allergens=dish.allergens or [],
    )

    return dish

def get_group_guest_menu(
    db: Session,
    member: GroupOrderMember,
    group_id: str,
) -> GroupGuestMenuOut:
    """Return the group's restaurant menu without exposing any prices."""

    group = _get_group_for_member(db, member, group_id)
    restaurant = db.get(Restaurant, group.restaurant_id)

    if restaurant is None:
        raise GuardrailViolation(
            code="RESTAURANT_NOT_FOUND",
            message="The selected restaurant could not be found.",
            status_code=404,
        )

    dishes = db.execute(
        select(Dish)
        .where(Dish.restaurant_id == group.restaurant_id)
        .order_by(Dish.name.asc())
    ).scalars().all()

    menu_items = []

    for dish in dishes:
        safe = True
        blocked_reason = None

        try:
            enforce_dish_guardrails(
                user_diet=member.diet,
                user_allergens=member.allergens or [],
                restaurant_is_open=restaurant.is_open,
                restaurant_name=restaurant.name,
                dish_name=dish.name,
                dish_veg_type=dish.veg_type,
                dish_jain_friendly=dish.jain_friendly,
                dish_allergens=dish.allergens or [],
            )
        except GuardrailViolation as exc:
            safe = False
            blocked_reason = exc.message

        menu_items.append(
            GroupGuestDishOut(
                id=dish.id,
                name=dish.name,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                spice_level=dish.spice_level,
                allergens=dish.allergens or [],
                prep_minutes=dish.prep_minutes,
                rating=dish.rating,
                safe_for_member=safe,
                blocked_reason=blocked_reason,
            )
        )

    return GroupGuestMenuOut(
        group_id=group.id,
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        restaurant_city=restaurant.city,
        cuisine=restaurant.cuisine,
        dishes=menu_items,
    )

def get_group_guest_cart(
    db: Session,
    member: GroupOrderMember,
    group_id: str,
) -> GroupGuestCartOut:
    """Return only the authenticated participant's own selections."""

    group = _get_group_for_member(db, member, group_id)

    rows = db.execute(
        select(GroupOrderItem, Dish)
        .join(Dish, GroupOrderItem.dish_id == Dish.id)
        .where(
            GroupOrderItem.group_id == group.id,
            GroupOrderItem.member_id == member.id,
        )
        .order_by(GroupOrderItem.created_at.asc())
    ).all()

    items = [
        GroupGuestCartItemOut(
            dish_id=dish.id,
            dish_name=dish.name,
            veg_type=dish.veg_type,
            quantity=cart_item.quantity,
        )
        for cart_item, dish in rows
    ]

    return GroupGuestCartOut(
        group_id=group.id,
        member_id=member.id,
        display_name=member.display_name,
        items=items,
        unique_dish_count=len(items),
        total_quantity=sum(item.quantity for item in items),
    )

def add_group_cart_item(
    db: Session,
    member: GroupOrderMember,
    group_id: str,
    *,
    dish_id: str,
    quantity: int,
) -> GroupGuestCartOut:
    """Add to this participant's selections, subject to their own guardrails."""

    group = _get_group_for_member(db, member, group_id, require_open=True)

    dish = _validate_group_dish(db, group, member, dish_id)

    existing = db.execute(
        select(GroupOrderItem).where(
            GroupOrderItem.group_id == group.id,
            GroupOrderItem.member_id == member.id,
            GroupOrderItem.dish_id == dish.id,
        )
    ).scalar_one_or_none()

    new_quantity = quantity + (existing.quantity if existing else 0)

    if new_quantity > 50:
        raise GuardrailViolation(
            code="QUANTITY_LIMIT_EXCEEDED",
            message="A maximum of 50 units of each dish is allowed per participant.",
            status_code=422,
        )

    if existing:
        existing.quantity = new_quantity
    else:
        db.add(
            GroupOrderItem(
                group_id=group.id,
                member_id=member.id,
                dish_id=dish.id,
                quantity=quantity,
            )
        )

    group.updated_at = datetime.now(timezone.utc)
    db.commit()

    return get_group_guest_cart(db, member, group_id)

def update_group_cart_item(
    db: Session,
    member: GroupOrderMember,
    group_id: str,
    dish_id: str,
    *,
    quantity: int,
) -> GroupGuestCartOut:
    """Update or remove a dish from this participant's own selections."""

    group = _get_group_for_member(db, member, group_id, require_open=True)

    existing = db.execute(
        select(GroupOrderItem).where(
            GroupOrderItem.group_id == group.id,
            GroupOrderItem.member_id == member.id,
            GroupOrderItem.dish_id == dish_id,
        )
    ).scalar_one_or_none()

    if existing is None:
        raise GuardrailViolation(
            code="GROUP_CART_ITEM_NOT_FOUND",
            message="This dish is not in your group cart.",
            status_code=404,
        )

    if quantity == 0:
        db.delete(existing)
    else:
        _validate_group_dish(db, group, member, dish_id)
        existing.quantity = quantity

    group.updated_at = datetime.now(timezone.utc)
    db.commit()

    return get_group_guest_cart(db, member, group_id)

def get_group_host_cart(
    db: Session,
    host: User,
    group_id: str,
) -> GroupHostCartOut:
    """Return all participants' selections and prices to the authenticated host only."""

    group = db.get(GroupOrderSession, group_id)

    if group is None:
        raise GuardrailViolation(
            code="GROUP_NOT_FOUND",
            message="Group session not found.",
            status_code=404,
        )

    if group.host_user_id != host.id:
        raise GuardrailViolation(
            code="HOST_ACCESS_DENIED",
            message="Only the host who created this group can view its combined cart.",
            status_code=403,
        )

    if group.status in {"OPEN", "LOCKED"}:
        if _ensure_aware_utc(group.expires_at) <= datetime.now(timezone.utc):
            group.status = "EXPIRED"
            db.commit()

    if group.status not in {"OPEN", "LOCKED", "PLACED"}:
        raise GuardrailViolation(
            code="GROUP_NOT_ACTIVE",
            message="This group session is no longer available.",
            status_code=409,
        )

    restaurant = db.get(Restaurant, group.restaurant_id)

    if restaurant is None:
        raise GuardrailViolation(
            code="RESTAURANT_NOT_FOUND",
            message="The selected restaurant could not be found.",
            status_code=404,
        )

    members = db.execute(
        select(GroupOrderMember)
        .where(
            GroupOrderMember.group_id == group.id,
            GroupOrderMember.is_active.is_(True),
        )
        .order_by(GroupOrderMember.joined_at.asc())
    ).scalars().all()

    rows = db.execute(
        select(GroupOrderItem, Dish)
        .join(Dish, GroupOrderItem.dish_id == Dish.id)
        .where(GroupOrderItem.group_id == group.id)
    ).all()

    items_by_member: dict[str, list[GroupHostCartItemOut]] = {
        member_row.id: [] for member_row in members
    }

    for cart_item, dish in rows:
        items_by_member.setdefault(cart_item.member_id, []).append(
            GroupHostCartItemOut(
                member_id=cart_item.member_id,
                display_name=next(
                    (m.display_name for m in members if m.id == cart_item.member_id),
                    "Participant",
                ),
                role=next(
                    (m.role for m in members if m.id == cart_item.member_id),
                    "GUEST",
                ),
                dish_id=dish.id,
                dish_name=dish.name,
                unit_price=dish.price,
                quantity=cart_item.quantity,
                line_total=dish.price * cart_item.quantity,
            )
        )

    member_carts = []

    for member_row in members:
        member_items = items_by_member.get(member_row.id, [])

        member_carts.append(
            GroupHostMemberCartOut(
                member_id=member_row.id,
                display_name=member_row.display_name,
                role=member_row.role,
                items=member_items,
                unique_dish_count=len(member_items),
                subtotal=sum(item.line_total for item in member_items),
            )
        )

    all_dish_ids = {
        item.dish_id
        for member_cart in member_carts
        for item in member_cart.items
    }

    return GroupHostCartOut(
        group_id=group.id,
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        status=group.status,
        members=member_carts,
        unique_dish_count=len(all_dish_ids),
        total_quantity=sum(
            item.quantity
            for member_cart in member_carts
            for item in member_cart.items
        ),
        subtotal=sum(member_cart.subtotal for member_cart in member_carts),
    )

def get_group_host_member(
    db: Session,
    host: User,
    group_id: str,
) -> GroupOrderMember:
    """Find the authenticated host's participant record."""

    group = db.get(GroupOrderSession, group_id)

    if group is None:
        raise GuardrailViolation(
            code="GROUP_NOT_FOUND",
            message="Group session not found.",
            status_code=404,
        )

    if group.host_user_id != host.id:
        raise GuardrailViolation(
            code="HOST_ACCESS_DENIED",
            message="Only the group host can access this participant record.",
            status_code=403,
        )

    member = db.execute(
        select(GroupOrderMember).where(
            GroupOrderMember.group_id == group.id,
            GroupOrderMember.user_id == host.id,
            GroupOrderMember.role == "HOST",
            GroupOrderMember.is_active.is_(True),
        )
    ).scalar_one_or_none()

    if member is None:
        raise GuardrailViolation(
            code="HOST_MEMBER_NOT_FOUND",
            message="The host's participant record could not be found.",
            status_code=404,
        )

    return member

# --- Host Mode: Group Checkout ---

def _get_group_checkout_data(
    db: Session,
    host: User,
    group: GroupOrderSession,
) -> dict:
    """Recalculate and validate the complete group order from live database data."""

    if group.host_user_id != host.id:
        raise GuardrailViolation(
            code="HOST_ACCESS_DENIED",
            message="Only the group host can perform checkout.",
            status_code=403,
        )

    if group.status != "OPEN":
        raise GuardrailViolation(
            code="GROUP_NOT_OPEN",
            message="This group is not available for checkout.",
            status_code=409,
        )

    if _ensure_aware_utc(group.expires_at) <= datetime.now(timezone.utc):
        group.status = "EXPIRED"
        db.commit()
        raise GuardrailViolation(
            code="GROUP_EXPIRED",
            message="This group session has expired.",
            status_code=410,
        )

    restaurant = db.get(Restaurant, group.restaurant_id)

    if restaurant is None:
        raise GuardrailViolation(
            code="RESTAURANT_NOT_FOUND",
            message="The selected restaurant could not be found.",
            status_code=404,
        )

    if restaurant.city.strip().casefold() != host.city.strip().casefold():
        raise GuardrailViolation(
            code="CITY_MISMATCH",
            message=(
                f"This group belongs to {restaurant.city}, but your selected city is {host.city}."
            ),
            status_code=403,
        )

    rows = db.execute(
        select(GroupOrderItem, GroupOrderMember, Dish)
        .join(
            GroupOrderMember,
            GroupOrderItem.member_id == GroupOrderMember.id,
        )
        .join(Dish, GroupOrderItem.dish_id == Dish.id)
        .where(
            GroupOrderItem.group_id == group.id,
            GroupOrderMember.is_active.is_(True),
        )
        .order_by(Dish.name.asc(), GroupOrderMember.joined_at.asc())
    ).all()

    if not rows:
        raise GuardrailViolation(
            code="EMPTY_GROUP_CART",
            message="The group cart is empty. Add items before checkout.",
            status_code=400,
        )

    # Revalidate every participant's own dietary and allergen preferences.
    aggregated: dict[str, dict] = {}
    max_prep = 0

    for cart_item, member, dish in rows:
        if dish.restaurant_id != group.restaurant_id:
            raise GuardrailViolation(
                code="DISH_WRONG_RESTAURANT",
                message=f"Dish '{dish.name}' does not belong to the selected restaurant.",
                status_code=409,
            )

        # Use the host's current profile rather than an old copy saved at
        # group creation. Guest preferences remain those selected at joining.
        member_diet = host.diet if member.role == "HOST" else member.diet
        member_allergens = (
            host.allergens
            if member.role == "HOST"
            else member.allergens
        )

        enforce_dish_guardrails(
            user_diet=member_diet,
            user_allergens=member_allergens or [],
            restaurant_is_open=restaurant.is_open,
            restaurant_name=restaurant.name,
            dish_name=dish.name,
            dish_veg_type=dish.veg_type,
            dish_jain_friendly=dish.jain_friendly,
            dish_allergens=dish.allergens or [],
        )

        if dish.id not in aggregated:
            aggregated[dish.id] = {
                "dish_id": dish.id,
                "dish_name": dish.name,
                "unit_price": dish.price,
                "quantity": 0,
            }

        aggregated[dish.id]["quantity"] += cart_item.quantity
        max_prep = max(max_prep, dish.prep_minutes)

    # One order line per distinct dish, even when multiple participants
    # selected that same dish.
    items = sorted(
        aggregated.values(),
        key=lambda item: item["dish_id"],
    )

    for item in items:
        item["line_total"] = item["unit_price"] * item["quantity"]

    subtotal = sum(item["line_total"] for item in items)

    user_lat, user_lng = resolve_user_coords(
        host.city,
        host.lat,
        host.lng,
    )

    eta_minutes, distance_km = estimate_eta_minutes(
        prep_minutes=max_prep,
        restaurant_lat=restaurant.lat,
        restaurant_lng=restaurant.lng,
        user_lat=user_lat,
        user_lng=user_lng,
    )

    delivery_fee = compute_delivery_fee(subtotal, distance_km)
    total_amount = subtotal + delivery_fee

    # Bind the confirmation to the complete participant cart, profiles,
    # host delivery details, live prices and recalculated totals.
    hash_payload = {
        "group_id": group.id,
        "host_id": host.id,
        "members": sorted(
            [
                {
                    "member_id": member.id,
                    "role": member.role,
                    "is_active": member.is_active,
                    "diet": normalize_diet(
                        host.diet if member.role == "HOST" else member.diet
                    ),
                    "allergens": normalize_allergens(
                        host.allergens if member.role == "HOST"
                        else member.allergens
                    ),
                }
                for member in db.execute(
                    select(GroupOrderMember).where(
                        GroupOrderMember.group_id == group.id
                    )
                ).scalars().all()
            ],
            key=lambda member: member["member_id"],
        ),
        "selections": sorted(
            [
                {
                    "member_id": cart_item.member_id,
                    "dish_id": dish.id,
                    "quantity": cart_item.quantity,
                    "unit_price": dish.price,
                }
                for cart_item, member, dish in rows
            ],
            key=lambda item: (item["member_id"], item["dish_id"]),
        ),
        "restaurant_id": restaurant.id,
        "host_profile": {
            "city": host.city,
            "address": host.address,
            "lat": host.lat,
            "lng": host.lng,
            "budget": host.budget,
        },
        "checkout": {
            "subtotal": subtotal,
            "delivery_fee": delivery_fee,
            "total_amount": total_amount,
            "distance_km": distance_km,
            "eta_minutes": eta_minutes,
        },
    }

    serialized = json.dumps(
        hash_payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )

    cart_hash = hashlib.sha256(serialized.encode("utf-8")).hexdigest()

    return {
        "restaurant": restaurant,
        "items": items,
        "subtotal": subtotal,
        "delivery_fee": delivery_fee,
        "total_amount": total_amount,
        "distance_km": distance_km,
        "eta_minutes": eta_minutes,
        "cart_hash": cart_hash,
    }

def preview_group_order(
    db: Session,
    host: User,
    group_id: str,
    *,
    max_total: int | None = None,
) -> GroupOrderPreviewOut:
    """Validate the group cart and create a single-use checkout confirmation."""

    group = db.get(GroupOrderSession, group_id)

    if group is None:
        raise GuardrailViolation(
            code="GROUP_NOT_FOUND",
            message="Group session not found.",
            status_code=404,
        )

    if max_total is not None and max_total < 1:
        raise GuardrailViolation(
            code="INVALID_MAX_TOTAL",
            message="max_total must be a positive amount in INR.",
            status_code=422,
        )

    data = _get_group_checkout_data(db, host, group)

    if max_total is not None and data["total_amount"] > max_total:
        raise GuardrailViolation(
            code="BUDGET_EXCEEDED",
            message=(
                f"Group total ₹{data['total_amount']} exceeds "
                f"the maximum allowed amount of ₹{max_total}."
            ),
            status_code=422,
        )

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(
        seconds=settings.confirmation_ttl_seconds
    )

    confirmation_id = f"gcfm_{secrets.token_urlsafe(18)}"

    requires_high_value = (
        data["total_amount"] > settings.high_value_threshold_inr
    )

    snapshot = [
        {
            key: item[key]
            for key in (
                "dish_id",
                "dish_name",
                "unit_price",
                "quantity",
            )
        }
        for item in data["items"]
    ]

    confirmation = GroupOrderConfirmation(
        id=confirmation_id,
        group_id=group.id,
        host_user_id=host.id,
        cart_hash=data["cart_hash"],
        items_snapshot=snapshot,
        subtotal=data["subtotal"],
        delivery_fee=data["delivery_fee"],
        total_amount=data["total_amount"],
        delivery_address=host.address,
        eta_minutes=data["eta_minutes"],
        requires_high_value_confirm=requires_high_value,
        created_at=now,
        expires_at=expires_at,
        used_at=None,
    )

    db.add(confirmation)
    db.commit()

    message = (
        "High-value group order. Additional high-value approval is required. "
        "The host must also enter their four-digit PIN when placing the order."
        if requires_high_value
        else (
            "Review the combined group order. The host must enter their "
            "four-digit PIN when placing the order."
        )
    )

    return GroupOrderPreviewOut(
        confirmation_id=confirmation_id,
        group_id=group.id,
        expires_at=expires_at,
        restaurant_id=data["restaurant"].id,
        restaurant_name=data["restaurant"].name,
        delivery_address=host.address,
        items=[
            GroupCheckoutItemOut(**item)
            for item in data["items"]
        ],
        subtotal=data["subtotal"],
        delivery_fee=data["delivery_fee"],
        total_amount=data["total_amount"],
        distance_km=data["distance_km"],
        eta_minutes=data["eta_minutes"],
        requires_high_value_confirm=requires_high_value,
        host_pin_required=True,
        message=message,
    )

def approve_group_order_high_value(
    db: Session,
    host: User,
    group_id: str,
    confirmation_id: str,
) -> dict:
    """Record the host's additional approval for a high-value group order."""

    confirmation = db.execute(
        select(GroupOrderConfirmation).where(
            GroupOrderConfirmation.id == confirmation_id,
            GroupOrderConfirmation.group_id == group_id,
            GroupOrderConfirmation.host_user_id == host.id,
        ).with_for_update()
    ).scalar_one_or_none()

    if confirmation is None:
        raise GuardrailViolation(
            code="INVALID_GROUP_CONFIRMATION",
            message="Invalid group order confirmation.",
            status_code=404,
        )

    now = datetime.now(timezone.utc)

    if confirmation.used_at is not None:
        raise GuardrailViolation(
            code="CONFIRMATION_ALREADY_USED",
            message="This group confirmation has already been used.",
            status_code=409,
        )

    if _ensure_aware_utc(confirmation.expires_at) <= now:
        raise GuardrailViolation(
            code="CONFIRMATION_EXPIRED",
            message="The group preview has expired. Preview the group order again.",
            status_code=410,
        )

    if not confirmation.requires_high_value_confirm:
        raise GuardrailViolation(
            code="HIGH_VALUE_APPROVAL_NOT_REQUIRED",
            message="This group order does not require additional high-value approval.",
            status_code=409,
        )

    confirmation.high_value_approved_at = now
    db.commit()

    return {
        "approved": True,
        "confirmation_id": confirmation.id,
        "message": "High-value group order approval recorded.",
    }

def place_group_order(
    db: Session,
    host: User,
    group_id: str,
    *,
    confirmation_id: str,
    host_pin: str,
) -> OrderOut:
    """Place one combined group order after validating confirmation and host PIN."""

    now = datetime.now(timezone.utc)

    # Lock the group row while checking PIN attempts and placing the order.
    group = db.execute(
        select(GroupOrderSession)
        .where(GroupOrderSession.id == group_id)
        .with_for_update()
    ).scalar_one_or_none()

    if group is None:
        raise GuardrailViolation(
            code="GROUP_NOT_FOUND",
            message="Group session not found.",
            status_code=404,
        )

    if group.host_user_id != host.id:
        raise GuardrailViolation(
            code="HOST_ACCESS_DENIED",
            message="Only the host can place this group order.",
            status_code=403,
        )

    if group.status != "OPEN":
        raise GuardrailViolation(
            code="GROUP_NOT_OPEN",
            message="This group is no longer available for checkout.",
            status_code=409,
        )

    if _ensure_aware_utc(group.expires_at) <= now:
        group.status = "EXPIRED"
        db.commit()
        raise GuardrailViolation(
            code="GROUP_EXPIRED",
            message="This group session has expired.",
            status_code=410,
        )

    confirmation = db.execute(
        select(GroupOrderConfirmation)
        .where(
            GroupOrderConfirmation.id == confirmation_id,
            GroupOrderConfirmation.group_id == group.id,
            GroupOrderConfirmation.host_user_id == host.id,
        )
        .with_for_update()
    ).scalar_one_or_none()

    if confirmation is None:
        raise GuardrailViolation(
            code="INVALID_GROUP_CONFIRMATION",
            message="Invalid group order confirmation.",
            status_code=403,
        )

    if confirmation.used_at is not None:
        raise GuardrailViolation(
            code="CONFIRMATION_ALREADY_USED",
            message="This group confirmation has already been used.",
            status_code=409,
        )

    if _ensure_aware_utc(confirmation.expires_at) <= now:
        raise GuardrailViolation(
            code="CONFIRMATION_EXPIRED",
            message="The group preview has expired. Preview the group order again.",
            status_code=410,
        )

    # Enforce the PIN lockout before accepting another attempt.
    if group.pin_locked_until is not None:
        if _ensure_aware_utc(group.pin_locked_until) > now:
            raise GuardrailViolation(
                code="HOST_PIN_LOCKED",
                message="Too many incorrect PIN attempts. Try again after 15 minutes.",
                status_code=423,
            )

        # Previous lockout expired.
        group.pin_failed_attempts = 0
        group.pin_locked_until = None

    # Recalculate the live cart and verify nothing has changed since preview.
    data = _get_group_checkout_data(db, host, group)

    if data["cart_hash"] != confirmation.cart_hash:
        raise GuardrailViolation(
            code="GROUP_CART_MODIFIED_AFTER_PREVIEW",
            message=(
                "The group cart or checkout details changed after the preview. "
                "Create a new group checkout preview."
            ),
            status_code=409,
        )

    if (
        data["subtotal"] != confirmation.subtotal
        or data["delivery_fee"] != confirmation.delivery_fee
        or data["total_amount"] != confirmation.total_amount
        or data["eta_minutes"] != confirmation.eta_minutes
        or host.address != confirmation.delivery_address
    ):
        raise GuardrailViolation(
            code="GROUP_CHECKOUT_CHANGED",
            message="Group checkout details changed. Preview the group order again.",
            status_code=409,
        )

    if confirmation.requires_high_value_confirm:
        if confirmation.high_value_approved_at is None:
            raise GuardrailViolation(
                code="HIGH_VALUE_CONFIRMATION_REQUIRED",
                message="Additional host approval is required for this group order.",
                status_code=422,
            )

    # Mandatory PIN verification for every group order.
    if not verify_password(host_pin, group.host_pin_hash):
        group.pin_failed_attempts += 1

        if group.pin_failed_attempts >= 5:
            group.pin_locked_until = now + timedelta(minutes=15)
            db.commit()

            raise GuardrailViolation(
                code="HOST_PIN_LOCKED",
                message="Five incorrect PIN attempts. Group checkout is locked for 15 minutes.",
                status_code=423,
            )

        attempts_left = 5 - group.pin_failed_attempts
        db.commit()

        raise GuardrailViolation(
            code="INVALID_HOST_PIN",
            message=f"Incorrect Host PIN. {attempts_left} attempt(s) remaining.",
            status_code=403,
        )

    # Atomically claim the confirmation to prevent duplicate orders.
    claimed = db.execute(
        update(GroupOrderConfirmation)
        .where(
            GroupOrderConfirmation.id == confirmation.id,
            GroupOrderConfirmation.used_at.is_(None),
            GroupOrderConfirmation.expires_at >= now,
        )
        .values(used_at=now)
        .execution_options(synchronize_session=False)
    )

    if claimed.rowcount != 1:
        db.rollback()
        raise GuardrailViolation(
            code="CONFIRMATION_ALREADY_USED",
            message="This group confirmation is no longer valid. Preview again.",
            status_code=409,
        )

    try:
        order_id = f"ord_{uuid.uuid4().hex[:12]}"

        order = Order(
            id=order_id,
            user_id=host.id,
            restaurant_id=group.restaurant_id,
            confirmation_id=confirmation.id,
            status="PLACED",
            subtotal=confirmation.subtotal,
            delivery_fee=confirmation.delivery_fee,
            total_amount=confirmation.total_amount,
            delivery_address=host.address,
            eta_minutes=confirmation.eta_minutes,
            created_at=now,
            updated_at=now,
            status_history=[
                {
                    "status": "PLACED",
                    "at": now.isoformat(),
                }
            ],
        )

        db.add(order)
        db.flush()

        for item in confirmation.items_snapshot:
            db.add(
                OrderItem(
                    order_id=order.id,
                    dish_id=item["dish_id"],
                    dish_name=item["dish_name"],
                    unit_price=int(item["unit_price"]),
                    quantity=int(item["quantity"]),
                )
            )

        group.status = "PLACED"
        group.placed_order_id = order.id
        group.updated_at = now

        # Reset PIN failure counters after successful authorization.
        group.pin_failed_attempts = 0
        group.pin_locked_until = None

        db.commit()
        db.refresh(order)

    except Exception:
        db.rollback()
        raise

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