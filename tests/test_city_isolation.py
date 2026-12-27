"""Regression tests for the six-city profile boundary."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base
from app.guardrails import GuardrailViolation
from app.models import CartItem, Dish, GroupOrderSession, Restaurant, User
from app.routers.auth import update_profile
from app.schemas import UpdateProfileRequest
from app.services import catalog as catalog_service
from app.services import group_orders as group_order_service
from app.services.cart import add_to_cart, view_cart
from app.services.orders import _revalidate_current_cart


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


def _add_city_data(db):
    user = User(
        id="city-user",
        email="city-user@example.test",
        name="City User",
        diet="veg",
        allergens=[],
        city="Bengaluru",
        address="MG Road, Bengaluru",
        lat=12.9716,
        lng=77.5946,
        budget=500,
        is_eval_user=True,
    )
    bengaluru = Restaurant(
        id="RBENG",
        name="Bengaluru Kitchen",
        city="Bengaluru",
        cuisine="Indian",
        description="Bengaluru test restaurant",
        lat=12.9716,
        lng=77.5946,
        rating=4.5,
        open_hours="10:00-23:00",
        is_open=True,
        price_band=2,
    )
    pune = Restaurant(
        id="RPUNE",
        name="Pune Kitchen",
        city="Pune",
        cuisine="Indian",
        description="Pune test restaurant",
        lat=18.5204,
        lng=73.8567,
        rating=4.5,
        open_hours="10:00-23:00",
        is_open=True,
        price_band=2,
    )
    bengaluru_dish = Dish(
        id="DBENG",
        restaurant_id="RBENG",
        name="Bengaluru Bowl",
        veg_type="veg",
        jain_friendly=True,
        spice_level=1,
        allergens=[],
        price=150,
        prep_minutes=10,
        rating=4.5,
    )
    pune_dish = Dish(
        id="DPUNE",
        restaurant_id="RPUNE",
        name="Pune Bowl",
        veg_type="veg",
        jain_friendly=True,
        spice_level=1,
        allergens=[],
        price=150,
        prep_minutes=10,
        rating=4.5,
    )
    db.add_all([user, bengaluru, pune, bengaluru_dish, pune_dish])
    db.commit()
    return user, bengaluru, pune, bengaluru_dish, pune_dish


def test_restaurant_search_is_locked_to_profile_city(db_session):
    user, _, _, _, _ = _add_city_data(db_session)
    results = catalog_service.search_restaurants(db_session, user)
    assert [restaurant.city for restaurant in results] == ["Bengaluru"]

    with pytest.raises(GuardrailViolation) as exc_info:
        catalog_service.search_restaurants(db_session, user, city="Pune")
    assert exc_info.value.code == "CITY_MISMATCH"


def test_menu_cannot_be_opened_for_another_city(db_session):
    user, _, pune, _, _ = _add_city_data(db_session)
    with pytest.raises(GuardrailViolation) as exc_info:
        catalog_service.get_menu(db_session, user, pune.id)
    assert exc_info.value.code == "CITY_MISMATCH"


def test_menu_rejects_restaurant_outside_current_profile_city(db_session):
    user, bengaluru, _, _, _ = _add_city_data(db_session)
    user.city = "Pune"
    db_session.commit()

    with pytest.raises(GuardrailViolation) as exc_info:
        catalog_service.get_menu(db_session, user, bengaluru.id)
    assert exc_info.value.code == "CITY_MISMATCH"


def test_cart_cannot_accept_a_dish_from_another_city(db_session):
    user, _, _, _, pune_dish = _add_city_data(db_session)
    with pytest.raises(GuardrailViolation) as exc_info:
        add_to_cart(db_session, user, dish_id=pune_dish.id)
    assert exc_info.value.code == "CITY_MISMATCH"


def test_checkout_rejects_a_stale_cart_from_another_city(db_session):
    user, _, pune, _, pune_dish = _add_city_data(db_session)
    db_session.add(
        CartItem(
            user_id=user.id,
            restaurant_id=pune.id,
            dish_id=pune_dish.id,
            quantity=1,
        )
    )
    db_session.commit()
    cart = view_cart(db_session, user)

    with pytest.raises(GuardrailViolation) as exc_info:
        _revalidate_current_cart(db_session, user, cart)
    assert exc_info.value.code == "CITY_MISMATCH"


def test_group_creation_rejects_restaurant_outside_host_city(db_session):
    user, _, pune, _, _ = _add_city_data(db_session)
    with pytest.raises(GuardrailViolation) as exc_info:
        group_order_service.create_group_session(
            db_session,
            user,
            restaurant_id=pune.id,
            host_pin="1234",
        )
    assert exc_info.value.code == "CITY_MISMATCH"


def test_changing_city_is_blocked_while_host_group_is_active(db_session):
    user, bengaluru, _, _, _ = _add_city_data(db_session)
    now = datetime.now(timezone.utc)
    db_session.add(
        GroupOrderSession(
            id="active-city-group",
            host_user_id=user.id,
            restaurant_id=bengaluru.id,
            invite_token_hash="a" * 64,
            status="OPEN",
            max_guests=10,
            host_pin_hash="test-hash",
            pin_failed_attempts=0,
            pin_locked_until=None,
            expires_at=now + timedelta(minutes=30),
            created_at=now,
            updated_at=now,
        )
    )
    db_session.commit()

    with pytest.raises(HTTPException) as exc_info:
        update_profile(UpdateProfileRequest(city="Pune"), user, db_session)

    assert exc_info.value.status_code == 409
    assert user.city == "Bengaluru"


def test_changing_city_clears_old_city_cart(db_session):
    user, bengaluru, _, bengaluru_dish, _ = _add_city_data(db_session)
    db_session.add(
        CartItem(
            user_id=user.id,
            restaurant_id=bengaluru.id,
            dish_id=bengaluru_dish.id,
            quantity=2,
        )
    )
    db_session.commit()

    profile = update_profile(UpdateProfileRequest(city="Pune"), user, db_session)

    assert profile.city == "Pune"
    assert user.city == "Pune"
    assert db_session.execute(
        select(CartItem).where(CartItem.user_id == user.id)
    ).scalars().all() == []
