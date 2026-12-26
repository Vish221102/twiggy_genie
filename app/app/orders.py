"""Order REST endpoints including preview/place two-phase commit and SSE live tracking."""

from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Depends, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.db import SessionLocal, get_db
from app.models import User
from app.schemas import (
    HighValueApprovalRequest,
    OrderOut,
    OrderPreviewOut,
    OrderPreviewRequest,
    PlaceOrderRequest,
)
from app.security import get_current_user
from app.services import orders as order_service

router = APIRouter(prefix="/api/orders", tags=["orders"])


@router.post("/preview", response_model=OrderPreviewOut)
def preview_order(
    payload: OrderPreviewRequest | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return order_service.preview_order(
        db,
        user,
        max_total=payload.max_total if payload is not None else None,
    )


@router.post("/approve-high-value")
def approve_high_value(
    payload: HighValueApprovalRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Record the authenticated user's explicit approval for a high-value preview."""
    return order_service.approve_high_value_order(
        db,
        user,
        confirmation_id=payload.confirmation_id,
    )


@router.post("/place", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def place_order(
    payload: PlaceOrderRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return order_service.place_order(
        db,
        user,
        confirmation_id=payload.confirmation_id,
        high_value_confirmed=payload.high_value_confirmed,
    )


@router.get("", response_model=list[OrderOut])
def list_orders(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return order_service.list_orders(db, user)


@router.get("/{order_id}", response_model=OrderOut)
def track_order(
    order_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return order_service.track_order(db, user, order_id)


@router.post("/{order_id}/cancel", response_model=OrderOut)
def cancel_order(
    order_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return order_service.cancel_order(db, user, order_id)


@router.get("/{order_id}/stream")
async def stream_order_status(
    order_id: str,
    user: User = Depends(get_current_user),
):
    """Server-Sent Events (SSE) stream pushing live order status updates."""
    # Validate ownership immediately before opening the stream.
    with SessionLocal() as db:
        order_service.track_order(db, user, order_id)

    async def event_generator():
        last_status = None
        for _ in range(120):
            with SessionLocal() as db:
                current = order_service.track_order(db, user, order_id)
            if current.status != last_status:
                last_status = current.status
                yield f"data: {json.dumps(current.model_dump(mode='json'))}\n\n"
            if current.status in {"DELIVERED", "CANCELLED"}:
                break
            await asyncio.sleep(2)

    return StreamingResponse(event_generator(), media_type="text/event-stream")
