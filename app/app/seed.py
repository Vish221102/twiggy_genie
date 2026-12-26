"""Idempotent dataset seeder preserving exact IDs (R001..R120 and D0001..D3000)."""

from __future__ import annotations

import json
from pathlib import Path
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal, init_db
from app.models import Dish, Restaurant


def seed_database(db: Session, data_dir: Path | None = None, force: bool = False) -> tuple[int, int]:
    """Load restaurants.json and dishes.json into the database. Returns (restaurants_count, dishes_count)."""
    data_path = data_dir or settings.data_dir
    existing_r = db.execute(select(func.count(Restaurant.id))).scalar_one()
    existing_d = db.execute(select(func.count(Dish.id))).scalar_one()

    if existing_r > 0 and existing_d > 0 and not force:
        return existing_r, existing_d

    with open(data_path / "restaurants.json", encoding="utf-8") as f:
        restaurants_raw = json.load(f)
    with open(data_path / "dishes.json", encoding="utf-8") as f:
        dishes_raw = json.load(f)

    for r in restaurants_raw:
        db.merge(
            Restaurant(
                id=r["id"],
                name=r["name"],
                city=r["city"],
                cuisine=r["cuisine"],
                description=r.get("description", ""),
                lat=float(r["lat"]),
                lng=float(r["lng"]),
                rating=float(r["rating"]),
                open_hours=r.get("open_hours", "10:00-23:00"),
                is_open=bool(r.get("is_open", True)),
                price_band=int(r.get("price_band", 2)),
            )
        )
    db.flush()

    for d in dishes_raw:
        db.merge(
            Dish(
                id=d["id"],
                restaurant_id=d["restaurant_id"],
                name=d["name"],
                veg_type=d["veg_type"],
                jain_friendly=bool(d.get("jain_friendly", False)),
                spice_level=int(d.get("spice_level", 0)),
                allergens=list(d.get("allergens") or []),
                price=int(d["price"]),
                prep_minutes=int(d.get("prep_minutes", 15)),
                rating=float(d.get("rating", 4.0)),
            )
        )

    db.commit()
    return len(restaurants_raw), len(dishes_raw)


if __name__ == "__main__":
    init_db()
    with SessionLocal() as session:
        rc, dc = seed_database(session, force=True)
        print(f"Seeded {rc} restaurants and {dc} dishes.")
