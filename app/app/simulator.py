"""Background order lifecycle simulator: PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy import select

from app.config import settings
from app.db import SessionLocal
from app.guardrails import next_order_status
from app.models import Order

logger = logging.getLogger("twiggy.simulator")


def advance_active_orders_once() -> int:
    """Advance every non-terminal order by one lifecycle step. Returns count updated."""
    updated = 0
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        active_orders = (
            db.execute(
                select(Order).where(Order.status.notin_(["DELIVERED", "CANCELLED"]))
            )
            .scalars()
            .all()
        )
        for order in active_orders:
            nxt = next_order_status(order.status)
            if not nxt:
                continue
            history = list(order.status_history or [])
            history.append({"status": nxt, "at": now.isoformat()})
            order.status = nxt
            order.status_history = history
            order.updated_at = now
            updated += 1
        if updated:
            db.commit()
    return updated


async def run_order_simulator(stop_event: asyncio.Event) -> None:
    """Periodically advance active orders until stop_event is set."""
    logger.info("Order simulator started (tick=%ss)", settings.simulator_tick_seconds)
    while not stop_event.is_set():
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=settings.simulator_tick_seconds)
            break
        except asyncio.TimeoutError:
            try:
                count = advance_active_orders_once()
                if count:
                    logger.info("Simulator advanced %d active order(s).", count)
            except Exception:
                logger.exception("Simulator tick failed.")
    logger.info("Order simulator stopped.")
