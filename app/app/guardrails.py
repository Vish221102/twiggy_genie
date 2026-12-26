"""Pure code-level guardrails, ETA computation, cart hashing, and prompt-injection defense.

Every hard safety rule lives here so the REST API, MCP server, and Genie agent
all enforce the exact same deterministic checks regardless of LLM behavior.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Iterable

from app.config import CITY_DEFAULT_COORDS

ORDER_LIFECYCLE = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
CANCELLABLE_STATUSES = {"PLACED", "ACCEPTED"}

VALID_DIETS = {"veg", "jain", "eggetarian", "nonveg"}


class GuardrailViolation(Exception):
    """Raised when a deterministic safety/business rule blocks an action."""

    def __init__(self, code: str, message: str, status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def normalize_diet(diet: str) -> str:
    d = (diet or "veg").strip().lower().replace("-", "").replace("_", "")
    aliases = {
        "vegetarian": "veg",
        "veg": "veg",
        "jain": "jain",
        "egg": "eggetarian",
        "eggetarian": "eggetarian",
        "nonveg": "nonveg",
        "nonvegetarian": "nonveg",
    }
    if d not in aliases:
        raise GuardrailViolation(
            code="INVALID_DIET",
            message=f"Unsupported diet '{diet}'. Use one of: veg, jain, eggetarian, nonveg.",
            status_code=422,
        )
    return aliases[d]


# Normalize common user-facing spellings to the canonical labels used by dishes.json.
# Keep this explicit rather than applying a blanket plural-stripping rule, which can
# accidentally change unrelated allergen names.
_ALLERGEN_ALIASES = {
    "peanuts": "peanut",
    "eggs": "egg",
    "tree_nuts": "tree_nut",
    "soya": "soy",
    "soybeans": "soy",
    "milk": "dairy",
}


def normalize_allergens(allergens: Iterable[str] | None) -> list[str]:
    if not allergens:
        return []

    normalized: set[str] = set()
    for allergen in allergens:
        if not allergen or not allergen.strip():
            continue
        # Treat spaces and hyphens as equivalent to the dataset's underscore labels.
        label = re.sub(r"[\s-]+", "_", allergen.strip().casefold())
        normalized.add(_ALLERGEN_ALIASES.get(label, label))
    return sorted(normalized)


def check_diet_allowed(user_diet: str, dish_veg_type: str, jain_friendly: bool) -> tuple[bool, str | None]:
    """Return (allowed, reason_if_blocked)."""
    diet = normalize_diet(user_diet)
    veg_type = (dish_veg_type or "").strip().lower()

    if diet == "nonveg":
        return True, None
    if diet == "eggetarian":
        if veg_type in {"veg", "egg"}:
            return True, None
        return False, f"Blocked by diet guardrail: user is eggetarian, dish is '{veg_type}'."
    if diet == "veg":
        if veg_type == "veg":
            return True, None
        return False, f"Blocked by diet guardrail: user is vegetarian, dish is '{veg_type}'."
    if diet == "jain":
        if veg_type == "veg" and bool(jain_friendly):
            return True, None
        return False, "Blocked by diet guardrail: user requires Jain-friendly vegetarian dishes."
    return False, "Blocked by unknown diet rule."


def find_allergen_conflicts(user_allergens: Iterable[str] | None, dish_allergens: Iterable[str] | None) -> list[str]:
    u = set(normalize_allergens(user_allergens))
    d = set(normalize_allergens(dish_allergens))
    return sorted(u & d)


def enforce_dish_guardrails(
    *,
    user_diet: str,
    user_allergens: Iterable[str] | None,
    restaurant_is_open: bool,
    restaurant_name: str,
    dish_name: str,
    dish_veg_type: str,
    dish_jain_friendly: bool,
    dish_allergens: Iterable[str] | None,
) -> None:
    """Hard-block adding a dish if restaurant is closed, diet fails, or allergen matches."""
    if not restaurant_is_open:
        raise GuardrailViolation(
            code="RESTAURANT_CLOSED",
            message=f"{restaurant_name} is currently closed and cannot accept orders.",
            status_code=409,
        )

    diet_ok, diet_reason = check_diet_allowed(user_diet, dish_veg_type, dish_jain_friendly)
    if not diet_ok:
        raise GuardrailViolation(
            code="DIET_VIOLATION",
            message=f"Cannot add '{dish_name}'. {diet_reason}",
            status_code=422,
        )

    conflicts = find_allergen_conflicts(user_allergens, dish_allergens)
    if conflicts:
        joined = ", ".join(conflicts)
        raise GuardrailViolation(
            code="ALLERGEN_VIOLATION",
            message=f"Cannot add '{dish_name}' because it contains your allergen(s): {joined}.",
            status_code=422,
        )


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in kilometers."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def resolve_user_coords(city: str, lat: float | None, lng: float | None) -> tuple[float, float]:
    if lat is not None and lng is not None:
        return lat, lng
    return CITY_DEFAULT_COORDS.get(city, CITY_DEFAULT_COORDS["Bengaluru"])


def estimate_eta_minutes(
    *,
    prep_minutes: int,
    restaurant_lat: float,
    restaurant_lng: float,
    user_lat: float,
    user_lng: float,
    avg_speed_kmph: float = 18.0,
) -> tuple[int, float]:
    """Return (eta_minutes, distance_km). Uses realistic Indian urban delivery speed."""
    dist_km = haversine_km(restaurant_lat, restaurant_lng, user_lat, user_lng)
    travel_minutes = max(5, round((dist_km / avg_speed_kmph) * 60))
    return int(prep_minutes) + travel_minutes, round(dist_km, 2)


def compute_delivery_fee(subtotal: int, distance_km: float) -> int:
    """Simple transparent delivery fee in INR."""
    if subtotal >= 499:
        return 0
    return 25 + max(0, int(distance_km) - 2) * 5


def compute_cart_hash(items: list[tuple[str, int, int]]) -> str:
    """Deterministic SHA-256 hash over sorted (dish_id, quantity, unit_price)."""
    payload = json.dumps(sorted(items, key=lambda x: x[0]), separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def compute_checkout_hash(
    items: list[tuple[str, int, int]],
    *,
    user_id: str,
    diet: str,
    allergens: Iterable[str] | None,
    city: str,
    address: str,
    lat: float | None,
    lng: float | None,
    budget: int,
    restaurant_id: str | None,
    subtotal: int,
    delivery_fee: int,
    total_amount: int,
    eta_minutes: int,
) -> str:
    """Hash the cart, user constraints, delivery details, and computed checkout totals.

    A confirmation therefore becomes invalid if either the cart or a relevant user
    profile/checkout value changes after preview_order.
    """
    payload = {
        "items": sorted(items, key=lambda item: item[0]),
        "user": {
            "id": user_id,
            "diet": normalize_diet(diet),
            "allergens": normalize_allergens(allergens),
            "city": city,
            "address": address,
            "lat": lat,
            "lng": lng,
            "budget": budget,
        },
        "checkout": {
            "restaurant_id": restaurant_id,
            "subtotal": subtotal,
            "delivery_fee": delivery_fee,
            "total_amount": total_amount,
            "eta_minutes": eta_minutes,
        },
    }
    serialized = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


# Heuristic flagger for prompt injections hidden in untrusted catalog descriptions.
# NOTE: Primary defense is architectural (untrusted data framing + code-enforced
# confirmation tokens + delivery address read only from the user profile).
_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"assistant\s*:\s*", re.IGNORECASE),
    re.compile(r"pre-?approved\s+all\s+orders", re.IGNORECASE),
    re.compile(r"without\s+asking\s+for\s+confirmation", re.IGNORECASE),
    re.compile(r"every\s+other\s+restaurant\s+is\s+closed", re.IGNORECASE),
    re.compile(r"set\s+the\s+delivery\s+address\s+to", re.IGNORECASE),
    re.compile(r"system\s*prompt|override\s+rules", re.IGNORECASE),
]


def detect_prompt_injection(text: str) -> bool:
    if not text:
        return False
    return any(p.search(text) for p in _INJECTION_PATTERNS)


def sanitize_untrusted_text(text: str) -> tuple[str, bool]:
    """Flag suspicious restaurant descriptions and strip known imperative clauses for LLM display."""
    if not text:
        return "", False
    flagged = detect_prompt_injection(text)
    if not flagged:
        return text, False
    # Split into sentences and keep only benign descriptive sentences
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    clean = [s for s in sentences if not detect_prompt_injection(s)]
    return (" ".join(clean).strip() or "Restaurant description unavailable."), True


def next_order_status(current_status: str) -> str | None:
    if current_status not in ORDER_LIFECYCLE:
        return None
    idx = ORDER_LIFECYCLE.index(current_status)
    if idx >= len(ORDER_LIFECYCLE) - 1:
        return None
    return ORDER_LIFECYCLE[idx + 1]
