"""Tests for per-user preference memory derived from prior orders."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base
from app.guardrails import GuardrailViolation
from app.models import Order, OrderItem, Restaurant, User
from app.services.memory import get_usual_order


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    testing_session = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )
    Base.metadata.create_all(bind=engine)
    session = testing_session()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def memory_setup(db_session):
    user = User(
        id="memory-user-1",
        email="memory@example.test",
        name="Memory User",
        diet="veg",
        allergens=[],
        city="Bengaluru",
        address="MG Road, Bengaluru",
        budget=500,
    )
    other_user = User(
        id="memory-user-2",
        email="other@example.test",
        name="Other User",
        diet="veg",
        allergens=[],
        city="Bengaluru",
        address="Indiranagar, Bengaluru",
        budget=500,
    )
    restaurant = Restaurant(
        id="R-MEMORY",
        name="Meghana's Test Kitchen",
        city="Bengaluru",
        cuisine="Indian",
        description="Memory test restaurant",
        lat=12.97,
        lng=77.59,
        rating=4.5,
        open_hours="10:00-23:00",
        is_open=True,
        price_band=2,
    )
    db_session.add_all([user, other_user, restaurant])
    db_session.commit()
    return user, other_user, restaurant


def add_order(db, *, order_id, user_id, restaurant_id, status, created_at, items):
    order = Order(
        id=order_id,
        user_id=user_id,
        restaurant_id=restaurant_id,
        confirmation_id=f"confirm-{order_id}",
        status=status,
        subtotal=500,
        delivery_fee=0,
        total_amount=500,
        delivery_address="MG Road, Bengaluru",
        eta_minutes=30,
        created_at=created_at,
        updated_at=created_at,
        status_history=[{"status": status, "at": created_at.isoformat()}],
    )
    db.add(order)
    db.flush()
    for dish_id, dish_name, quantity in items:
        db.add(
            OrderItem(
                order_id=order_id,
                dish_id=dish_id,
                dish_name=dish_name,
                unit_price=200,
                quantity=quantity,
            )
        )


def test_usual_order_ranks_dishes_and_excludes_cancelled_orders(db_session, memory_setup):
    user, _other_user, restaurant = memory_setup
    now = datetime.now(timezone.utc)

    add_order(
        db_session,
        order_id="order-1",
        user_id=user.id,
        restaurant_id=restaurant.id,
        status="DELIVERED",
        created_at=now - timedelta(days=10),
        items=[("D-BIRYANI", "Paneer Biryani", 1), ("D-NAAN", "Butter Naan", 2)],
    )
    add_order(
        db_session,
        order_id="order-2",
        user_id=user.id,
        restaurant_id=restaurant.id,
        status="DELIVERED",
        created_at=now - timedelta(days=5),
        items=[("D-BIRYANI", "Paneer Biryani", 1), ("D-NAAN", "Butter Naan", 1)],
    )
    add_order(
        db_session,
        order_id="order-3",
        user_id=user.id,
        restaurant_id=restaurant.id,
        status="OUT_FOR_DELIVERY",
        created_at=now - timedelta(days=1),
        items=[("D-BIRYANI", "Paneer Biryani", 2)],
    )
    add_order(
        db_session,
        order_id="order-cancelled",
        user_id=user.id,
        restaurant_id=restaurant.id,
        status="CANCELLED",
        created_at=now,
        items=[("D-BIRYANI", "Paneer Biryani", 5)],
    )
    db_session.commit()

    result = get_usual_order(db_session, user, restaurant.id)

    assert result.total_orders == 3
    assert result.items[0].dish_name == "Paneer Biryani"
    assert result.items[0].order_count == 3
    assert result.items[0].total_quantity == 4
    assert result.items[0].suggested_quantity == 1
    # SQLite drops timezone offsets from DateTime(timezone=True) values;
    # the service must restore UTC so MCP emits a valid RFC 3339 date-time.
    assert result.items[0].last_ordered_at.tzinfo is not None
    serialized_timestamp = result.model_dump(mode="json")["items"][0]["last_ordered_at"]
    assert serialized_timestamp.endswith("+00:00") or serialized_timestamp.endswith("Z")
    naan = next(item for item in result.items if item.dish_id == "D-NAAN")
    assert naan.order_count == 2
    assert naan.total_quantity == 3
    assert naan.suggested_quantity == 2


def test_usual_order_is_scoped_to_authenticated_user(db_session, memory_setup):
    user, other_user, restaurant = memory_setup
    now = datetime.now(timezone.utc)
    add_order(
        db_session,
        order_id="other-users-order",
        user_id=other_user.id,
        restaurant_id=restaurant.id,
        status="DELIVERED",
        created_at=now,
        items=[("D-OTHER", "Other User's Dish", 4)],
    )
    db_session.commit()

    result = get_usual_order(db_session, user, restaurant.id)

    assert result.total_orders == 0
    assert result.items == []
    assert "no previous order history" in result.message.lower()


def test_usual_order_rejects_unknown_restaurant(db_session, memory_setup):
    user, _other_user, _restaurant = memory_setup

    with pytest.raises(GuardrailViolation) as exc_info:
        get_usual_order(db_session, user, "DOES-NOT-EXIST")

    assert exc_info.value.code == "RESTAURANT_NOT_FOUND"
