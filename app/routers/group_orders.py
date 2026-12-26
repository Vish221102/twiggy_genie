"""REST endpoints for Twiggy Genie Host Mode."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User

from app.schemas import (
    GroupOrderCreateRequest,
    GroupOrderCreateOut,
    GroupGuestJoinRequest,
    GroupGuestJoinOut,
    GroupOrderPreviewRequest,
    GroupOrderPreviewOut,
    GroupOrderHighValueApprovalRequest,
    GroupOrderPlaceRequest,
    OrderOut,
)

from app.security import get_current_user
from app.services import group_orders as group_order_service

from app.models import GroupOrderMember, User

from app.schemas import (
    GroupOrderCreateRequest,
    GroupOrderCreateOut,
    GroupGuestJoinRequest,
    GroupGuestJoinOut,
    GroupGuestMenuOut,
    GroupGuestCartAddRequest,
    GroupGuestCartUpdateRequest,
    GroupGuestCartOut,
    GroupHostCartOut,
)

from app.security import get_current_user, get_current_group_member

router = APIRouter(
    prefix="/api/groups",
    tags=["group-orders"],
)


@router.post(
    "",
    response_model=GroupOrderCreateOut,
    status_code=status.HTTP_201_CREATED,
)
def create_group(
    payload: GroupOrderCreateRequest,
    host: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a new group order as an authenticated host."""

    return group_order_service.create_group_session(
        db,
        host,
        restaurant_id=payload.restaurant_id,
        host_pin=payload.host_pin,
        max_guests=payload.max_guests,
        expires_in_minutes=payload.expires_in_minutes,
    )


@router.post(
    "/join",
    response_model=GroupGuestJoinOut,
    status_code=status.HTTP_201_CREATED,
)
def join_group(
    payload: GroupGuestJoinRequest,
    db: Session = Depends(get_db),
):
    """Allow a guest to join using a valid invitation token."""

    return group_order_service.join_group_session(
        db,
        invite_token=payload.invite_token,
        display_name=payload.display_name,
        diet=payload.diet,
        allergens=payload.allergens,
    )

# --- Guest routes: no prices exposed ---


@router.get("/{group_id}/menu", response_model=GroupGuestMenuOut)
def guest_group_menu(
    group_id: str,
    member: GroupOrderMember = Depends(get_current_group_member),
    db: Session = Depends(get_db),
):
    return group_order_service.get_group_guest_menu(
        db, member, group_id
    )


@router.get("/{group_id}/cart", response_model=GroupGuestCartOut)
def guest_group_cart(
    group_id: str,
    member: GroupOrderMember = Depends(get_current_group_member),
    db: Session = Depends(get_db),
):
    return group_order_service.get_group_guest_cart(
        db, member, group_id
    )


@router.post("/{group_id}/cart/items", response_model=GroupGuestCartOut)
def guest_add_group_item(
    group_id: str,
    payload: GroupGuestCartAddRequest,
    member: GroupOrderMember = Depends(get_current_group_member),
    db: Session = Depends(get_db),
):
    return group_order_service.add_group_cart_item(
        db,
        member,
        group_id,
        dish_id=payload.dish_id,
        quantity=payload.quantity,
    )


@router.patch(
    "/{group_id}/cart/items/{dish_id}",
    response_model=GroupGuestCartOut,
)
def guest_update_group_item(
    group_id: str,
    dish_id: str,
    payload: GroupGuestCartUpdateRequest,
    member: GroupOrderMember = Depends(get_current_group_member),
    db: Session = Depends(get_db),
):
    return group_order_service.update_group_cart_item(
        db,
        member,
        group_id,
        dish_id,
        quantity=payload.quantity,
    )


# --- Host routes: prices and combined cart visible only to host ---


@router.get("/{group_id}/host-cart", response_model=GroupHostCartOut)
def host_group_cart(
    group_id: str,
    host: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return group_order_service.get_group_host_cart(
        db, host, group_id
    )


@router.post("/{group_id}/host/cart/items", response_model=GroupGuestCartOut)
def host_add_group_item(
    group_id: str,
    payload: GroupGuestCartAddRequest,
    host: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    member = group_order_service.get_group_host_member(
        db, host, group_id
    )

    return group_order_service.add_group_cart_item(
        db,
        member,
        group_id,
        dish_id=payload.dish_id,
        quantity=payload.quantity,
    )


@router.patch(
    "/{group_id}/host/cart/items/{dish_id}",
    response_model=GroupGuestCartOut,
)
def host_update_group_item(
    group_id: str,
    dish_id: str,
    payload: GroupGuestCartUpdateRequest,
    host: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    member = group_order_service.get_group_host_member(
        db, host, group_id
    )

    return group_order_service.update_group_cart_item(
        db,
        member,
        group_id,
        dish_id,
        quantity=payload.quantity,
    )
# --- Host Mode: Group Checkout ---


@router.post(
    "/{group_id}/checkout/preview",
    response_model=GroupOrderPreviewOut,
)
def preview_group_checkout(
    group_id: str,
    payload: GroupOrderPreviewRequest | None = None,
    host: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return group_order_service.preview_group_order(
        db,
        host,
        group_id,
        max_total=payload.max_total if payload is not None else None,
    )


@router.post("/{group_id}/checkout/approve-high-value")
def approve_group_checkout_high_value(
    group_id: str,
    payload: GroupOrderHighValueApprovalRequest,
    host: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return group_order_service.approve_group_order_high_value(
        db,
        host,
        group_id,
        payload.confirmation_id,
    )


@router.post(
    "/{group_id}/checkout/place",
    response_model=OrderOut,
    status_code=status.HTTP_201_CREATED,
)
def place_group_checkout(
    group_id: str,
    payload: GroupOrderPlaceRequest,
    host: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return group_order_service.place_group_order(
        db,
        host,
        group_id,
        confirmation_id=payload.confirmation_id,
        host_pin=payload.host_pin,
    )