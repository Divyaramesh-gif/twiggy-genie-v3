"""Typed inputs and outputs shared by the REST API and the MCP tools."""
from typing import Annotated, Literal

from pydantic import BaseModel, Field

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
Status = Literal["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"]
Rupees = Annotated[float, Field(description="Indian rupees")]


class DishOut(BaseModel):
    dish_id: str
    name: str
    price: Rupees
    diet_class: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    spice_level: int = Field(description="0 (none) to 5 (very hot)")
    allergens: list[str]
    rating: float
    eta_minutes: int = Field(description="Prep time plus travel time to this user")


class RestaurantOut(BaseModel):
    restaurant_id: str
    name: str
    city: str
    cuisine: str
    rating: float
    price_band: int = Field(description="1 (cheap) to 4 (expensive)")
    is_open: bool
    open_hours: str
    distance_km: float
    travel_minutes: int
    delivers_to_user: bool = Field(description="False when it is in another city")


class RestaurantHit(RestaurantOut):
    matching_dishes: list[DishOut] = Field(description="Best matching dishes, already safe for this user")
    matching_dish_count: int


class Restrictions(BaseModel):
    diets: list[str]
    avoid_allergens: list[str]
    default_budget: Rupees


class SearchOut(BaseModel):
    restaurants: list[RestaurantHit]
    total: int
    next_offset: int | None
    exact_match: bool = Field(description="False when nothing matched the words or cuisine and these are alternatives")
    left_out_as_unsafe: int = Field(description="Dishes that matched the request but break the diet or allergy rules")
    unsafe_reasons: list[str]
    restrictions_applied: Restrictions
    note: str


class MenuOut(BaseModel):
    restaurant: RestaurantOut
    dishes: list[DishOut]
    total: int
    next_offset: int | None
    hidden_as_unsafe: int = Field(description="Dishes left out because of this user's diet or allergens")
    restrictions_applied: Restrictions


class FeaturedOut(BaseModel):
    dish: DishOut
    restaurant: RestaurantOut


class CartItemOut(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: Rupees
    line_total: Rupees
    spice_level: int


class CartOut(BaseModel):
    restaurant: RestaurantOut | None
    items: list[CartItemOut]
    subtotal: Rupees
    delivery_fee: Rupees
    tax: Rupees
    total: Rupees
    eta_minutes: int | None
    default_budget: Rupees
    over_default_budget_by: Rupees
    restrictions_applied: Restrictions
    cart_version: int


class PreviewOut(BaseModel):
    confirmation_id: str = Field(description="Pass to place_order after the user approves this preview")
    expires_at: str
    expires_in_seconds: int
    cart: CartOut
    total: Rupees
    eta_minutes: int
    deliver_to: str
    over_default_budget: bool
    needs_second_confirmation: bool = Field(
        description="True above ₹2,000 or above the user's default budget: the user must say yes twice")
    second_confirmation_reasons: list[str]
    next_step: str


class OrderItemOut(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: Rupees


class OrderEventOut(BaseModel):
    status: Status
    at: str


class OrderOut(BaseModel):
    order_id: str
    status: Status
    restaurant_id: str
    restaurant: str
    items: list[OrderItemOut]
    total: Rupees
    eta_minutes: int
    placed_at: str
    history: list[OrderEventOut]
    can_cancel: bool


class PlaceOut(BaseModel):
    result: Literal["placed", "second_confirmation_required"]
    order: OrderOut | None = None
    confirmation_id: str | None = Field(None, description="New id to use only after the user says yes a second time")
    total: Rupees
    message: str


class TrackOut(BaseModel):
    order: OrderOut | None
    recent_orders: list[OrderOut] = Field(description="Newest first; filled when no order_id is given")


class GroupPickOut(BaseModel):
    guest: str
    dish: str
    quantity: int


class GroupOut(BaseModel):
    code: str | None
    expires_at: str | None
    picks: list[GroupPickOut]


class GroupViewOut(BaseModel):
    host: str
    restaurant: str
    cuisine: str
    dishes: list[DishOut]
    picks: list[GroupPickOut]
