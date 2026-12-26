"""Typed Pydantic v2 schemas shared by the Commerce REST API and (in Step 2) the MCP server."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field

DietType = Literal["veg", "jain", "eggetarian", "nonveg"]


# --- Auth & Profile ---
class SignupRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=6, max_length=128)
    name: str = Field(default="Twiggy User", max_length=120)
    diet: DietType = "veg"
    allergens: list[str] = Field(default_factory=list)
    city: str = "Bengaluru"
    address: str | None = None
    budget: int = Field(default=500, ge=50, le=50000)


class LoginRequest(BaseModel):
    email: str
    password: str


class EvalTokenRequest(BaseModel):
    """Exact contract required by the automated evaluator: POST /api/eval/token."""
    diet: DietType = "veg"
    allergens: list[str] = Field(default_factory=list)
    city: str = "Bengaluru"
    budget: int = Field(default=500, ge=0, le=100000)
    address: str | None = None


class EvalTokenResponse(BaseModel):
    # The automated evaluator contract requires exactly this response field.
    token: str


class UserProfile(BaseModel):
    id: str
    email: str
    name: str
    diet: str
    allergens: list[str]
    city: str
    address: str
    lat: float | None = None
    lng: float | None = None
    budget: int


class UpdateProfileRequest(BaseModel):
    name: str | None = None
    diet: DietType | None = None
    allergens: list[str] | None = None
    city: str | None = None
    address: str | None = None
    lat: float | None = None
    lng: float | None = None
    budget: int | None = Field(default=None, ge=50, le=100000)


class AuthResponse(BaseModel):
    token: str
    user: UserProfile


# --- Catalog ---
class RestaurantSummary(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    description: str
    injection_flagged: bool = False
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    distance_km: float
    eta_minutes: int


class DishOut(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int = Field(..., ge=0, le=5)
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    eta_minutes: int
    safe_for_user: bool = True
    blocked_reason: str | None = None


class MenuResponse(BaseModel):
    restaurant: RestaurantSummary
    dishes: list[DishOut]


# --- Cart ---
class AddToCartRequest(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=50)
    replace_cart: bool = False


class UpdateCartItemRequest(BaseModel):
    quantity: int = Field(..., ge=0, le=50)


class CartItemOut(BaseModel):
    dish_id: str
    dish_name: str
    restaurant_id: str
    restaurant_name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    unit_price: int
    quantity: int
    line_total: int


class CartOut(BaseModel):
    user_id: str
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    items: list[CartItemOut]
    item_count: int
    subtotal: int
    delivery_fee: int
    total_amount: int
    distance_km: float
    eta_minutes: int
    requires_high_value_confirm: bool = False


# --- Orders ---
class OrderPreviewRequest(BaseModel):
    # Optional hard ceiling supplied for this particular order request.
    max_total: int | None = Field(default=None, ge=1, le=100000)


class OrderPreviewOut(BaseModel):
    confirmation_id: str
    expires_at: datetime
    restaurant_id: str
    restaurant_name: str
    delivery_address: str
    items: list[CartItemOut]
    subtotal: int
    delivery_fee: int
    total_amount: int
    eta_minutes: int
    requires_high_value_confirm: bool
    message: str

class HighValueApprovalRequest(BaseModel):
    confirmation_id: str = Field(..., min_length=8)
    
class PlaceOrderRequest(BaseModel):
    confirmation_id: str = Field(..., min_length=8)
    high_value_confirmed: bool = False


class OrderItemOut(BaseModel):
    dish_id: str
    dish_name: str
    unit_price: int
    quantity: int
    line_total: int


class OrderOut(BaseModel):
    id: str
    user_id: str
    restaurant_id: str
    restaurant_name: str
    confirmation_id: str
    status: str
    subtotal: int
    delivery_fee: int
    total_amount: int
    delivery_address: str
    eta_minutes: int
    created_at: datetime
    updated_at: datetime
    items: list[OrderItemOut]
    status_history: list[dict]

# --- Group Ordering / Host Mode ---

class UsualOrderItem(BaseModel):
    dish_id: str
    dish_name: str
    order_count: int
    total_quantity: int
    suggested_quantity: int
    last_ordered_at: datetime


class UsualOrderOut(BaseModel):
    restaurant_id: str
    restaurant_name: str
    total_orders: int
    items: list[UsualOrderItem]
    message: str

class GroupOrderCreateRequest(BaseModel):
    restaurant_id: str
    host_pin: str = Field(
        ..., min_length=4, max_length=4, pattern=r"^\d{4}$"
    )
    max_guests: int = Field(default=20, ge=1, le=50)
    expires_in_minutes: int = Field(default=240, ge=15, le=720)

class GroupOrderCreateOut(BaseModel):
    id: str
    restaurant_id: str
    restaurant_name: str
    invite_token: str
    invite_path: str
    status: str
    max_guests: int
    expires_at: datetime

class GroupGuestJoinRequest(BaseModel):
    invite_token: str = Field(..., min_length=16, max_length=200)
    display_name: str = Field(..., min_length=1, max_length=120)
    diet: DietType = "veg"
    allergens: list[str] = Field(default_factory=list)

class GroupGuestJoinOut(BaseModel):
    group_id: str
    member_id: str
    display_name: str
    role: Literal["GUEST"]
    restaurant_id: str
    restaurant_name: str
    access_token: str
    expires_at: datetime

# --- Host Mode: Guest Menu ---

class GroupGuestDishOut(BaseModel):
    id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    prep_minutes: int
    rating: float
    safe_for_member: bool = True
    blocked_reason: str | None = None

class GroupGuestMenuOut(BaseModel):
    group_id: str
    restaurant_id: str
    restaurant_name: str
    restaurant_city: str
    cuisine: str
    dishes: list[GroupGuestDishOut]

# --- Host Mode: Guest Cart ---

class GroupGuestCartAddRequest(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=50)

class GroupGuestCartUpdateRequest(BaseModel):
    quantity: int = Field(..., ge=0, le=50)

class GroupGuestCartItemOut(BaseModel):
    dish_id: str
    dish_name: str
    veg_type: str
    quantity: int

class GroupGuestCartOut(BaseModel):
    group_id: str
    member_id: str
    display_name: str
    items: list[GroupGuestCartItemOut]
    unique_dish_count: int
    total_quantity: int

# --- Host Mode: Host Cart View ---

class GroupHostCartItemOut(BaseModel):
    member_id: str
    display_name: str
    role: Literal["HOST", "GUEST"]
    dish_id: str
    dish_name: str
    unit_price: int
    quantity: int
    line_total: int

class GroupHostMemberCartOut(BaseModel):
    member_id: str
    display_name: str
    role: Literal["HOST", "GUEST"]
    items: list[GroupHostCartItemOut]
    unique_dish_count: int
    subtotal: int

class GroupHostCartOut(BaseModel):
    group_id: str
    restaurant_id: str
    restaurant_name: str
    status: str
    members: list[GroupHostMemberCartOut]
    unique_dish_count: int
    total_quantity: int
    subtotal: int

# --- Host Mode: Group Checkout ---

class GroupCheckoutItemOut(BaseModel):
    dish_id: str
    dish_name: str
    unit_price: int
    quantity: int
    line_total: int


class GroupOrderPreviewRequest(BaseModel):
    max_total: int | None = Field(default=None, ge=1, le=100000)


class GroupOrderPreviewOut(BaseModel):
    confirmation_id: str
    group_id: str
    expires_at: datetime
    restaurant_id: str
    restaurant_name: str
    delivery_address: str
    items: list[GroupCheckoutItemOut]
    subtotal: int
    delivery_fee: int
    total_amount: int
    distance_km: float
    eta_minutes: int
    requires_high_value_confirm: bool
    host_pin_required: bool = True
    message: str


class GroupOrderHighValueApprovalRequest(BaseModel):
    confirmation_id: str = Field(..., min_length=8)


class GroupOrderPlaceRequest(BaseModel):
    confirmation_id: str = Field(..., min_length=8)
    host_pin: str = Field(
        ...,
        min_length=4,
        max_length=4,
        pattern=r"^\d{4}$",
    )