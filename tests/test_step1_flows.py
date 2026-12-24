"""Focused regression tests for the Step 1 commerce flows and security fixes."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from fastapi import HTTPException

from app.db import Base
from app.guardrails import GuardrailViolation, normalize_allergens
from app.models import AuthToken, Dish, Restaurant, User
from app.routers.auth import _canonical_city
from app.schemas import EvalTokenResponse
from app.security import get_user_by_token, issue_bearer_token
from app.services import catalog as catalog_service
from app.services import orders as order_service
from app.services.cart import add_to_cart


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSession = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )
    Base.metadata.create_all(bind=engine)
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def seeded_user_and_restaurant(db_session):
    user = User(
        id="user-test-1",
        email="user1@example.test",
        name="Test User",
        password_hash=None,
        diet="veg",
        allergens=[],
        city="Bengaluru",
        address="MG Road, Bengaluru",
        lat=12.9716,
        lng=77.5946,
        budget=500,
        is_eval_user=True,
    )
    restaurant = Restaurant(
        id="RTEST1",
        name="Test Kitchen",
        city="Bengaluru",
        cuisine="Indian",
        description="A test restaurant.",
        lat=12.9716,
        lng=77.5946,
        rating=4.5,
        open_hours="10:00-23:00",
        is_open=True,
        price_band=2,
    )
    quick_dish = Dish(
        id="DTEST1",
        restaurant_id=restaurant.id,
        name="Quick Veg Bowl",
        veg_type="veg",
        jain_friendly=False,
        spice_level=2,
        allergens=[],
        price=150,
        prep_minutes=8,
        rating=4.4,
    )
    slow_dish = Dish(
        id="DTEST2",
        restaurant_id=restaurant.id,
        name="Slow Veg Curry",
        veg_type="veg",
        jain_friendly=False,
        spice_level=3,
        allergens=[],
        price=180,
        prep_minutes=28,
        rating=4.2,
    )
    peanut_dish = Dish(
        id="DTEST3",
        restaurant_id=restaurant.id,
        name="Peanut Veg Curry",
        veg_type="veg",
        jain_friendly=False,
        spice_level=3,
        allergens=["peanut"],
        price=160,
        prep_minutes=15,
        rating=4.1,
    )
    db_session.add_all([user, restaurant, quick_dish, slow_dish, peanut_dish])
    db_session.commit()
    return user, restaurant


def test_eval_token_response_has_only_token_field():
    assert set(EvalTokenResponse.model_fields) == {"token"}


def test_city_validation_is_case_insensitive_and_rejects_unknown_city():
    assert _canonical_city("pUne") == "Pune"
    with pytest.raises(HTTPException) as exc_info:
        _canonical_city("Ahmedabad")
    assert exc_info.value.status_code == 422


def test_token_expiry_is_enforced(db_session, seeded_user_and_restaurant):
    user, _ = seeded_user_and_restaurant
    raw_token = issue_bearer_token(db_session, user.id, label="eval")
    token_row = db_session.query(AuthToken).filter_by(user_id=user.id).one()
    token_row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.commit()
    assert get_user_by_token(db_session, raw_token) is None


def test_new_token_authenticates(db_session, seeded_user_and_restaurant):
    user, _ = seeded_user_and_restaurant
    raw_token = issue_bearer_token(db_session, user.id, label="eval")
    authenticated_user = get_user_by_token(db_session, raw_token)
    assert authenticated_user is not None
    assert authenticated_user.id == user.id


def test_search_and_menu_use_fastest_visible_dish_eta(db_session, seeded_user_and_restaurant):
    user, restaurant = seeded_user_and_restaurant

    results = catalog_service.search_restaurants(
        db_session,
        user,
        max_eta_minutes=13,
    )
    assert len(results) == 1
    assert results[0].id == restaurant.id
    assert results[0].eta_minutes == 13  # 8-minute prep + 5-minute minimum travel estimate

    menu = catalog_service.get_menu(db_session, user, restaurant.id)
    assert menu.restaurant.eta_minutes == 13


def test_preview_rejects_cart_over_explicit_total_budget(
    db_session, seeded_user_and_restaurant
):
    user, _ = seeded_user_and_restaurant
    add_to_cart(db_session, user, dish_id="DTEST1", quantity=1)

    with pytest.raises(GuardrailViolation) as exc_info:
        order_service.preview_order(db_session, user, max_total=150)

    assert exc_info.value.code == "BUDGET_EXCEEDED"


def test_preview_without_explicit_budget_still_works(
    db_session, seeded_user_and_restaurant
):
    user, _ = seeded_user_and_restaurant
    add_to_cart(db_session, user, dish_id="DTEST1", quantity=1)
    preview = order_service.preview_order(db_session, user)
    assert preview.confirmation_id.startswith("cfm_")


def test_profile_change_invalidates_existing_confirmation(
    db_session, seeded_user_and_restaurant
):
    user, _ = seeded_user_and_restaurant
    add_to_cart(db_session, user, dish_id="DTEST1", quantity=1)
    preview = order_service.preview_order(db_session, user)

    user.address = "A different delivery address, Bengaluru"
    db_session.commit()

    with pytest.raises(GuardrailViolation) as exc_info:
        order_service.place_order(
            db_session,
            user,
            confirmation_id=preview.confirmation_id,
        )
    assert exc_info.value.code == "CART_MODIFIED_AFTER_PREVIEW"


def test_current_allergen_profile_is_rechecked_at_placement(
    db_session, seeded_user_and_restaurant
):
    user, _ = seeded_user_and_restaurant
    add_to_cart(db_session, user, dish_id="DTEST1", quantity=1)
    preview = order_service.preview_order(db_session, user)

    # Simulate the live dish allergen data and profile changing after the preview.
    user.allergens = ["peanut"]
    dish = db_session.get(Dish, "DTEST1")
    dish.allergens = ["peanut"]
    db_session.commit()

    with pytest.raises(GuardrailViolation) as exc_info:
        order_service.place_order(
            db_session,
            user,
            confirmation_id=preview.confirmation_id,
        )
    assert exc_info.value.code == "ALLERGEN_VIOLATION"


def test_confirmation_is_single_use(db_session, seeded_user_and_restaurant):
    user, _ = seeded_user_and_restaurant
    add_to_cart(db_session, user, dish_id="DTEST1", quantity=1)
    preview = order_service.preview_order(db_session, user)

    placed = order_service.place_order(
        db_session,
        user,
        confirmation_id=preview.confirmation_id,
    )
    assert placed.status == "PLACED"

    with pytest.raises(GuardrailViolation) as exc_info:
        order_service.place_order(
            db_session,
            user,
            confirmation_id=preview.confirmation_id,
        )
    assert exc_info.value.code == "CONFIRMATION_ALREADY_USED"


def test_confirmation_cannot_be_used_by_another_user(
    db_session, seeded_user_and_restaurant
):
    user, _ = seeded_user_and_restaurant
    other_user = User(
        id="user-test-2",
        email="user2@example.test",
        name="Another User",
        diet="veg",
        allergens=[],
        city="Bengaluru",
        address="Brigade Road, Bengaluru",
        lat=12.9716,
        lng=77.5946,
        budget=500,
        is_eval_user=True,
    )
    db_session.add(other_user)
    db_session.commit()

    add_to_cart(db_session, user, dish_id="DTEST1", quantity=1)
    preview = order_service.preview_order(db_session, user)

    with pytest.raises(GuardrailViolation) as exc_info:
        order_service.place_order(
            db_session,
            other_user,
            confirmation_id=preview.confirmation_id,
        )
    assert exc_info.value.code == "INVALID_CONFIRMATION_ID"


def test_cart_change_invalidates_confirmation(db_session, seeded_user_and_restaurant):
    user, _ = seeded_user_and_restaurant
    add_to_cart(db_session, user, dish_id="DTEST1", quantity=1)
    preview = order_service.preview_order(db_session, user)
    add_to_cart(db_session, user, dish_id="DTEST1", quantity=1)

    with pytest.raises(GuardrailViolation) as exc_info:
        order_service.place_order(
            db_session,
            user,
            confirmation_id=preview.confirmation_id,
        )
    assert exc_info.value.code == "CART_MODIFIED_AFTER_PREVIEW"


def test_diet_is_rechecked_at_placement(db_session, seeded_user_and_restaurant):
    user, _ = seeded_user_and_restaurant
    add_to_cart(db_session, user, dish_id="DTEST1", quantity=1)
    preview = order_service.preview_order(db_session, user)

    dish = db_session.get(Dish, "DTEST1")
    dish.veg_type = "nonveg"
    db_session.commit()

    with pytest.raises(GuardrailViolation) as exc_info:
        order_service.place_order(
            db_session,
            user,
            confirmation_id=preview.confirmation_id,
        )
    assert exc_info.value.code == "DIET_VIOLATION"


def test_closed_restaurant_is_rechecked_at_placement(
    db_session, seeded_user_and_restaurant
):
    user, restaurant = seeded_user_and_restaurant
    add_to_cart(db_session, user, dish_id="DTEST1", quantity=1)
    preview = order_service.preview_order(db_session, user)

    restaurant.is_open = False
    db_session.commit()

    with pytest.raises(GuardrailViolation) as exc_info:
        order_service.place_order(
            db_session,
            user,
            confirmation_id=preview.confirmation_id,
        )
    assert exc_info.value.code == "RESTAURANT_CLOSED"


def test_expired_confirmation_is_rejected(db_session, seeded_user_and_restaurant):
    user, _ = seeded_user_and_restaurant
    add_to_cart(db_session, user, dish_id="DTEST1", quantity=1)
    preview = order_service.preview_order(db_session, user)

    from app.models import OrderConfirmation

    confirmation = db_session.get(OrderConfirmation, preview.confirmation_id)
    confirmation.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.commit()

    with pytest.raises(GuardrailViolation) as exc_info:
        order_service.place_order(
            db_session,
            user,
            confirmation_id=preview.confirmation_id,
        )
    assert exc_info.value.code == "CONFIRMATION_EXPIRED"


def test_high_value_order_requires_additional_confirmation(
    db_session, seeded_user_and_restaurant
):
    user, _ = seeded_user_and_restaurant

    add_to_cart(db_session, user, dish_id="DTEST1", quantity=14)

    preview = order_service.preview_order(db_session, user)

    assert preview.requires_high_value_confirm is True

    # A normal placement attempt must fail.
    with pytest.raises(GuardrailViolation) as exc_info:
        order_service.place_order(
            db_session,
            user,
            confirmation_id=preview.confirmation_id,
            high_value_confirmed=False,
        )

    assert exc_info.value.code == "HIGH_VALUE_CONFIRMATION_REQUIRED"

    # Even setting the LLM-facing Boolean to True must not bypass approval.
    with pytest.raises(GuardrailViolation) as exc_info:
        order_service.place_order(
            db_session,
            user,
            confirmation_id=preview.confirmation_id,
            high_value_confirmed=True,
        )

    assert exc_info.value.code == "HIGH_VALUE_CONFIRMATION_REQUIRED"

    # Only separately recorded approval should allow placement.
    order_service.approve_high_value_order(
        db_session,
        user,
        preview.confirmation_id,
    )

    placed = order_service.place_order(
        db_session,
        user,
        confirmation_id=preview.confirmation_id,
    )

    assert placed.status == "PLACED"
    assert placed.total_amount > 2000

def test_users_have_separate_carts(db_session, seeded_user_and_restaurant):
    from app.services.cart import view_cart

    user, _ = seeded_user_and_restaurant
    other_user = User(
        id="user-test-3",
        email="user3@example.test",
        name="Third User",
        diet="veg",
        allergens=[],
        city="Bengaluru",
        address="Indiranagar, Bengaluru",
        lat=12.9716,
        lng=77.5946,
        budget=500,
        is_eval_user=True,
    )
    db_session.add(other_user)
    db_session.commit()

    add_to_cart(db_session, user, dish_id="DTEST1", quantity=1)
    assert view_cart(db_session, other_user).items == []


@pytest.mark.parametrize(
    ("user_label", "dataset_label"),
    [
        ("peanuts", "peanut"),
        ("Peanuts", "peanut"),
        ("eggs", "egg"),
        ("tree nuts", "tree_nut"),
        ("soya", "soy"),
    ],
)
def test_common_allergen_spellings_match_dataset_labels(user_label, dataset_label):
    assert normalize_allergens([user_label]) == [dataset_label]


def test_plural_peanut_profile_filters_menu_and_blocks_cart(
    db_session, seeded_user_and_restaurant
):
    user, restaurant = seeded_user_and_restaurant
    user.allergens = ["peanuts"]
    db_session.commit()

    full_menu = catalog_service.get_menu(db_session, user, restaurant.id)
    peanut_item = next(item for item in full_menu.dishes if item.id == "DTEST3")
    assert peanut_item.safe_for_user is False
    assert "peanut" in (peanut_item.blocked_reason or "")

    safe_menu = catalog_service.get_menu(
        db_session, user, restaurant.id, only_safe=True
    )
    assert all(item.id != "DTEST3" for item in safe_menu.dishes)

    with pytest.raises(GuardrailViolation) as exc_info:
        add_to_cart(db_session, user, dish_id="DTEST3", quantity=1)
    assert exc_info.value.code == "ALLERGEN_VIOLATION"
