"""Password hashing (stdlib scrypt) and SHA-256-hashed opaque bearer tokens."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models import AuthToken, User, GroupOrderMember, GroupOrderSession

bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt.encode("utf-8"), n=2**14, r=8, p=1)
    return f"scrypt${salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str | None) -> bool:
    if not stored_hash or not stored_hash.startswith("scrypt$"):
        return False
    _, salt, expected_hex = stored_hash.split("$", 2)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt.encode("utf-8"), n=2**14, r=8, p=1)
    return hmac.compare_digest(dk.hex(), expected_hex)


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _as_utc(value: datetime) -> datetime:
    """Normalize SQLite's sometimes-naive datetimes and PostgreSQL datetimes to UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def issue_bearer_token(db: Session, user_id: str, label: str = "session") -> str:
    raw_token = f"twg_{secrets.token_urlsafe(32)}"
    ttl = settings.eval_token_ttl_seconds if label == "eval" else settings.auth_token_ttl_seconds
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=ttl)
    token_row = AuthToken(
        id=str(uuid.uuid4()),
        user_id=user_id,
        token_hash=hash_token(raw_token),
        label=label,
        expires_at=expires_at,
    )
    db.add(token_row)
    db.commit()
    return raw_token


def get_user_by_token(db: Session, raw_token: str) -> User | None:
    if not raw_token:
        return None

    token_row = db.execute(
        select(AuthToken).where(AuthToken.token_hash == hash_token(raw_token))
    ).scalar_one_or_none()
    if token_row is None:
        return None

    # Legacy rows with no expiry remain usable; every newly issued token has an expiry.
    if token_row.expires_at is not None:
        if _as_utc(token_row.expires_at) <= datetime.now(timezone.utc):
            return None

    return db.get(User, token_row.user_id)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Authorization Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user = get_user_by_token(db, credentials.credentials)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user

def get_current_group_member(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> GroupOrderMember:
    """Authenticate a guest using their independent group access token."""

    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid group access token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    member = db.execute(
        select(GroupOrderMember).where(
            GroupOrderMember.access_token_hash == hash_token(
                credentials.credentials
            )
        )
    ).scalar_one_or_none()

    if member is None or not member.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or inactive group access token.",
        )

    group = db.get(GroupOrderSession, member.group_id)

    if group is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Group session not found.",
        )

    if _as_utc(group.expires_at) <= datetime.now(timezone.utc):
        if group.status in {"OPEN", "LOCKED"}:
            group.status = "EXPIRED"
            db.commit()

        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="This group session has expired.",
        )

    if group.status not in {"OPEN", "LOCKED"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This group session is no longer active.",
        )

    return member