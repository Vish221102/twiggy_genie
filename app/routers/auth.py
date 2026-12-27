"""Auth, user profile, and required POST /api/eval/token endpoint."""

from __future__ import annotations

from datetime import datetime, timezone
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import CITY_DEFAULT_COORDS
from app.db import get_db
from app.guardrails import normalize_allergens, normalize_diet
from app.models import CartItem, GroupOrderSession, User
from app.schemas import (
    AuthResponse,
    EvalTokenRequest,
    EvalTokenResponse,
    LoginRequest,
    SignupRequest,
    UpdateProfileRequest,
    UserProfile,
)
from app.security import get_current_user, hash_password, issue_bearer_token, verify_password

router = APIRouter(prefix="/api", tags=["auth"])


def _canonical_city(city: str) -> str:
    """Return a canonical dataset city name or reject an unsupported city."""
    cleaned = (city or "").strip()
    for supported_city in CITY_DEFAULT_COORDS:
        if cleaned.casefold() == supported_city.casefold():
            return supported_city
    allowed = ", ".join(CITY_DEFAULT_COORDS)
    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail=f"Unsupported city '{city}'. Supported cities: {allowed}.",
    )


def _to_profile(user: User) -> UserProfile:
    return UserProfile(
        id=user.id,
        email=user.email,
        name=user.name,
        diet=user.diet,
        allergens=list(user.allergens or []),
        city=user.city,
        address=user.address,
        lat=user.lat,
        lng=user.lng,
        budget=user.budget,
    )


@router.post("/auth/signup", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def signup(payload: SignupRequest, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    if db.execute(select(User).where(User.email == email)).scalar_one_or_none():
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    city = _canonical_city(payload.city)
    lat, lng = CITY_DEFAULT_COORDS[city]
    user = User(
        id=str(uuid.uuid4()),
        email=email,
        name=payload.name.strip() or "Twiggy User",
        password_hash=hash_password(payload.password),
        diet=normalize_diet(payload.diet),
        allergens=normalize_allergens(payload.allergens),
        city=city,
        address=payload.address or f"City Center, {city}",
        lat=lat,
        lng=lng,
        budget=payload.budget,
        is_eval_user=False,
    )
    db.add(user)
    db.commit()
    token = issue_bearer_token(db, user.id, label="signup")
    return AuthResponse(token=token, user=_to_profile(user))


@router.post("/auth/login", response_model=AuthResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    token = issue_bearer_token(db, user.id, label="login")
    return AuthResponse(token=token, user=_to_profile(user))


@router.get("/profile", response_model=UserProfile)
def get_profile(user: User = Depends(get_current_user)):
    return _to_profile(user)


@router.patch("/profile", response_model=UserProfile)
def update_profile(
    payload: UpdateProfileRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.name is not None:
        user.name = payload.name.strip()
    if payload.diet is not None:
        user.diet = normalize_diet(payload.diet)
    if payload.allergens is not None:
        user.allergens = normalize_allergens(payload.allergens)
    if payload.city is not None:
        city = _canonical_city(payload.city)
        if city != user.city:
            active_group_id = db.execute(
                select(GroupOrderSession.id).where(
                    GroupOrderSession.host_user_id == user.id,
                    GroupOrderSession.status.in_(["OPEN", "LOCKED"]),
                    GroupOrderSession.expires_at > datetime.now(timezone.utc),
                ).limit(1)
            ).scalar_one_or_none()
            if active_group_id is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        "Finish or let your active group order expire before changing cities."
                    ),
                )

            # Do not carry a cart from the previous city into the new city.
            db.execute(delete(CartItem).where(CartItem.user_id == user.id))

            # Keep generated demo addresses aligned with the selected city.
            if user.address == f"Default Eval Address, {user.city}":
                user.address = f"Default Eval Address, {city}"
            elif user.address == f"City Center, {user.city}":
                user.address = f"City Center, {city}"

        user.city = city
        if payload.lat is None and payload.lng is None:
            user.lat, user.lng = CITY_DEFAULT_COORDS[city]
    if payload.address is not None:
        user.address = payload.address.strip()
    if payload.lat is not None:
        user.lat = payload.lat
    if payload.lng is not None:
        user.lng = payload.lng
    if payload.budget is not None:
        user.budget = payload.budget
    db.commit()
    db.refresh(user)
    return _to_profile(user)


@router.post("/eval/token", response_model=EvalTokenResponse, status_code=status.HTTP_201_CREATED)
def create_eval_token(payload: EvalTokenRequest, db: Session = Depends(get_db)):
    """Create a fresh evaluator user and return exactly {\"token\": \"...\"}."""
    user_id = str(uuid.uuid4())
    city = _canonical_city(payload.city)
    lat, lng = CITY_DEFAULT_COORDS[city]
    user = User(
        id=user_id,
        email=f"eval+{user_id[:8]}@twiggy.local",
        name="Eval User",
        password_hash=None,
        diet=normalize_diet(payload.diet),
        allergens=normalize_allergens(payload.allergens),
        city=city,
        address=payload.address or f"Default Eval Address, {city}",
        lat=lat,
        lng=lng,
        budget=payload.budget,
        is_eval_user=True,
    )
    db.add(user)
    db.commit()
    token = issue_bearer_token(db, user.id, label="eval")
    return EvalTokenResponse(token=token)
