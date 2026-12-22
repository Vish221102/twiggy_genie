"""Catalog REST endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User
from app.schemas import MenuResponse, RestaurantSummary
from app.security import get_current_user
from app.services import catalog as catalog_service

router = APIRouter(prefix="/api", tags=["catalog"])


@router.get("/restaurants", response_model=list[RestaurantSummary])
def search_restaurants(
    query: str | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    veg_only: bool = False,
    min_rating: float | None = Query(default=None, ge=0, le=5),
    max_price: int | None = Query(default=None, ge=0),
    max_eta_minutes: int | None = Query(default=None, ge=1),
    min_spice: int | None = Query(default=None, ge=0, le=5),
    open_only: bool = True,
    limit: int = Query(default=20, ge=1, le=50),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return catalog_service.search_restaurants(
        db,
        user,
        query=query,
        city=city,
        cuisine=cuisine,
        veg_only=veg_only,
        min_rating=min_rating,
        max_price=max_price,
        max_eta_minutes=max_eta_minutes,
        min_spice=min_spice,
        open_only=open_only,
        limit=limit,
    )


@router.get("/restaurants/{restaurant_id}/menu", response_model=MenuResponse)
def get_menu(
    restaurant_id: str,
    only_safe: bool = False,
    max_price: int | None = Query(default=None, ge=0),
    min_spice: int | None = Query(default=None, ge=0, le=5),
    max_spice: int | None = Query(default=None, ge=0, le=5),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return catalog_service.get_menu(
        db,
        user,
        restaurant_id,
        only_safe=only_safe,
        max_price=max_price,
        min_spice=min_spice,
        max_spice=max_spice,
    )
