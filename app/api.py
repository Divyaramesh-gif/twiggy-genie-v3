"""REST API for the web app, plus the evaluation token endpoint."""
import asyncio
import json
import secrets
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from . import commerce, config, group, schemas as S, weather
from .agent.genie import IST, Genie
from .db import Cart, City, Conversation, Dish, Restaurant, Session, User
from .errors import TwiggyError
from .security import client_ip, current_user, hash_password, make_token, password_ok, throttle

api = APIRouter(prefix="/api")
Uid = Annotated[int, Depends(current_user)]


def _email(v: str) -> str:
    v = v.strip().lower()
    name, _, domain = v.partition("@")
    if not name or "." not in domain or " " in v or domain.endswith(".invalid"):
        raise ValueError("Enter a valid email address")
    return v


Email = Annotated[str, Field(max_length=254), AfterValidator(_email)]
Allergens = Annotated[list[Annotated[str, Field(max_length=40)]], Field(max_length=20)]


class ProfileIn(BaseModel):
    diet: S.Diet = "nonveg"
    allergens: Allergens = []
    budget: float = Field(500, gt=0, le=100_000)
    city: str = Field("Bengaluru", max_length=80)
    address: str = Field("", max_length=300)
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)


class SignupIn(ProfileIn):
    email: Email
    password: str = Field(min_length=8, max_length=128)
    name: str = Field("", max_length=80)


class LoginIn(BaseModel):
    email: Email
    password: str = Field(max_length=128)


class TokenOut(BaseModel):
    token: str


class ProfileOut(ProfileIn):
    name: str
    email: str


def _create_user(db, body: ProfileIn, email: str, password_hash: str | None, name: str = "") -> User:
    u = User(email=email, password_hash=password_hash, name=name)
    commerce.set_profile(db, u, **body.model_dump(include=set(ProfileIn.model_fields)))
    db.add(u)
    db.flush()
    db.add(Cart(user_id=u.id))
    return u


@api.post("/eval/token", response_model=TokenOut)
def eval_token(body: ProfileIn, request: Request):
    """Required by the brief: a fresh user with this profile, and a token for /mcp and the REST API."""
    throttle(f"eval:{client_ip(request)}", 300)
    with Session.begin() as db:
        u = _create_user(db, body, f"eval-{secrets.token_hex(8)}@eval.invalid", None, "Eval user")
        db.flush()
        uid = u.id
    return {"token": make_token(uid)}


@api.post("/auth/signup", response_model=TokenOut, status_code=201)
def signup(body: SignupIn, request: Request):
    throttle(f"auth:{client_ip(request)}", 15)
    try:
        with Session.begin() as db:
            uid = _create_user(db, body, body.email, hash_password(body.password), body.name.strip()).id
    except IntegrityError:
        raise TwiggyError("EMAIL_TAKEN", "An account with this email exists. Log in instead.", 409) from None
    return {"token": make_token(uid)}


@api.post("/auth/login", response_model=TokenOut)
def login(body: LoginIn, request: Request):
    throttle(f"auth:{client_ip(request)}", 15)
    with Session() as db:
        u = db.scalars(select(User).where(User.email == body.email)).first()
        if not password_ok(u.password_hash if u else None, body.password):
            raise TwiggyError("BAD_LOGIN", "That email and password don't match.", 401)
        return {"token": make_token(u.id)}


@api.get("/profile", response_model=ProfileOut)
def get_profile(uid: Uid):
    with Session() as db:
        u, p = db.get(User, uid), commerce.get_profile(db, uid)
        return ProfileOut(name=u.name, email=u.email, diet=p.diet, allergens=p.allergens, city=p.city,
                          budget=commerce.rupees(p.budget), address=p.address, lat=p.lat, lng=p.lng)


@api.put("/profile", response_model=ProfileOut)
def put_profile(body: ProfileIn, uid: Uid):
    with Session.begin() as db:
        commerce.set_profile(db, db.get(User, uid), **body.model_dump())
    return get_profile(uid)


@api.get("/restaurants", response_model=S.SearchOut)
def restaurants(uid: Uid, query: str | None = None, cuisine: str | None = None, diet: S.Diet | None = None,
                avoid_allergens: Annotated[list[str] | None, Query()] = None, max_price: float | None = None,
                min_price: float | None = None, min_rating: float | None = None, max_eta_minutes: int | None = None,
                min_spice: int | None = None, max_spice: int | None = None,
                sort_by: Literal["relevance", "rating", "price", "eta"] = "relevance",
                limit: Annotated[int, Query(ge=1, le=20)] = 10, offset: Annotated[int, Query(ge=0)] = 0):
    with Session() as db:
        return commerce.search_restaurants(
            db, uid, query=query, cuisine=cuisine, diet=diet, avoid_allergens=avoid_allergens, max_price=max_price,
            min_price=min_price, min_rating=min_rating, max_eta_minutes=max_eta_minutes, min_spice=min_spice,
            max_spice=max_spice, sort_by=sort_by, limit=limit, offset=offset)


@api.get("/featured", response_model=list[S.FeaturedOut])
def featured(uid: Uid):
    with Session() as db:
        return commerce.featured(db, uid)


@api.get("/restaurants/{restaurant_id}/menu", response_model=S.MenuOut)
def menu(restaurant_id: str, uid: Uid, query: str | None = None, limit: Annotated[int, Query(ge=1, le=50)] = 50):
    with Session() as db:
        return commerce.get_menu(db, uid, restaurant_id, query=query, limit=limit)


class CartItemIn(BaseModel):
    dish_id: str = Field(max_length=64)
    quantity: int = Field(1, ge=0, le=config.MAX_QTY)
    mode: Literal["add", "set"] = "add"
    replace_dish_id: str | None = None
    start_new_cart: bool = False


@api.get("/cart", response_model=S.CartOut)
def cart(uid: Uid):
    with Session() as db:
        return commerce.view_cart(db, uid)


@api.post("/cart/items", response_model=S.CartOut)
def cart_item(body: CartItemIn, uid: Uid):
    with Session.begin() as db:
        return commerce.add_to_cart(db, uid, **body.model_dump())


@api.delete("/cart", response_model=S.CartOut)
def cart_clear(uid: Uid):
    with Session.begin() as db:
        return commerce.clear_cart(db, uid)


@api.get("/group", response_model=S.GroupOut)
def group_status(uid: Uid):
    with Session() as db:
        return group.status(db, uid)


@api.post("/group", response_model=S.GroupOut)
def group_open(uid: Uid):
    with Session.begin() as db:
        return group.open_link(db, uid)


@api.delete("/group", response_model=S.GroupOut)
def group_close(uid: Uid):
    with Session.begin() as db:
        group.close(db, uid)
        return group.status(db, uid)


class GroupAddIn(BaseModel):
    guest: str = Field(min_length=1, max_length=30)
    dish_id: str = Field(max_length=64)
    quantity: int = Field(1, ge=1, le=10)
    diet: S.Diet = "nonveg"
    allergens: Allergens = []


# No account needed for these two: the unguessable code is the permission.
@api.get("/group/{code}", response_model=S.GroupViewOut)
def group_view(code: str, request: Request, diet: S.Diet = "nonveg", allergens: Annotated[list[str] | None, Query(max_length=20)] = None):
    throttle(f"group:{client_ip(request)}", 60)
    with Session() as db:
        return group.view(db, code, diet, allergens)


@api.post("/group/{code}", response_model=S.GroupViewOut)
def group_add(code: str, body: GroupAddIn, request: Request):
    throttle(f"group:{client_ip(request)}", 60)
    with Session.begin() as db:
        return group.add(db, code, body.guest, body.dish_id, body.quantity, body.diet, body.allergens)


class PreviewIn(BaseModel):
    max_total: float | None = Field(None, gt=0)
    max_eta_minutes: int | None = Field(None, ge=1)


@api.post("/orders/preview", response_model=S.PreviewOut)
def preview(body: PreviewIn, uid: Uid):
    with Session.begin() as db:
        return commerce.preview_order(db, uid, **body.model_dump())


class PlaceIn(BaseModel):
    confirmation_id: str = Field(min_length=1, max_length=64)


@api.post("/orders", response_model=S.PlaceOut)
def place(body: PlaceIn, uid: Uid):
    with Session.begin() as db:
        return commerce.place_order(db, uid, body.confirmation_id)


@api.get("/orders", response_model=S.TrackOut)
def orders(uid: Uid):
    with Session.begin() as db:
        return commerce.track_order(db, uid)


@api.get("/orders/{order_id}", response_model=S.TrackOut)
def order(order_id: str, uid: Uid):
    with Session.begin() as db:
        return commerce.track_order(db, uid, order_id)


@api.post("/orders/{order_id}/cancel", response_model=S.OrderOut)
def cancel(order_id: str, uid: Uid):
    with Session.begin() as db:
        return commerce.cancel_order(db, uid, order_id)


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


@api.get("/orders/{order_id}/events")
async def order_events(order_id: str, uid: Uid):
    """Pushes the order each time its status changes, and ends when it is delivered or cancelled."""
    first = await asyncio.to_thread(order, order_id, uid)  # 404 before the stream starts

    async def stream():
        out, last = first, None
        while True:
            if out.order.status != last:
                last = out.order.status
                yield _sse(out.order.model_dump())
            else:
                yield ": keep-alive\n\n"
            if last in ("DELIVERED", "CANCELLED"):
                return
            await asyncio.sleep(2)
            out = await asyncio.to_thread(order, order_id, uid)

    return StreamingResponse(stream(), media_type="text/event-stream", headers=SSE_HEADERS)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    conversation_id: str | None = Field(None, max_length=40)


genie = Genie()
_busy: set[int] = set()


@api.post("/chat")
async def chat(body: ChatIn, request: Request, uid: Uid):
    throttle(f"chat:{uid}", 30)
    if uid in _busy:
        raise TwiggyError("BUSY", "Genie is still answering your last message.", 409)
    token = request.headers["authorization"].split(" ", 1)[1]

    async def stream():
        _busy.add(uid)
        try:
            async for ev in genie.turn(uid, token, body.conversation_id, body.message.strip()):
                yield _sse(ev)
        finally:
            _busy.discard(uid)

    return StreamingResponse(stream(), media_type="text/event-stream", headers=SSE_HEADERS)


@api.get("/chat/{conversation_id}")
def chat_history(conversation_id: str, uid: Uid):
    with Session() as db:
        c = db.get(Conversation, conversation_id)
        if not c or c.user_id != uid:
            raise TwiggyError("NOT_FOUND", "That chat doesn't exist.", 404)
        return {"messages": [{"role": m["role"], "text": m["content"]} for m in c.messages
                             if m["role"] in ("user", "assistant") and m.get("content")]}


@api.get("/suggestions")
def suggestions(uid: Uid):
    """Openers for the time of day in India, led by the user's usual if they have one."""
    h = datetime.now(IST).hour
    when, ideas = (
        ("morning", ["Idli or dosa for breakfast", "Something light and not spicy"]) if 5 <= h < 11 else
        ("lunchtime", ["A quick lunch under 250", "Biryani for two"]) if 11 <= h < 16 else
        ("evening", ["Chaat in 30 minutes", "A sweet snack under 200"]) if 16 <= h < 19 else
        ("dinner time", ["North Indian dinner under 400", "Something spicy, arriving within 40 minutes"])
        if 19 <= h < 23 else ("late", ["A late-night snack that comes fast", "Something mild and light"]))
    with Session.begin() as db:
        recent = commerce.track_order(db, uid).recent_orders
        c = db.get(City, commerce.get_profile(db, uid).city)
    sky = weather.suggestion(c.name, c.lat, c.lng)  # after the transaction, so a slow reply holds no locks
    names = [o.restaurant for o in recent if o.status != "CANCELLED"]
    usual = max(set(names), key=lambda n: (names.count(n), -names.index(n))) if names else None
    return {"when": when, "usual": usual, "weather": sky["note"] if sky else None,
            "ideas": ([f"My usual from {usual}"] if usual else []) + ([sky["idea"]] if sky else []) + ideas + ["Kuch teekha khana hai, 300 ke andar"]}


@api.get("/meta")
def meta():
    with Session() as db:
        return {"cities": sorted(db.scalars(select(City.name))),
                "cuisines": sorted(set(db.scalars(select(Restaurant.cuisine)))),
                "allergens": ["peanut", "tree_nut", "dairy", "gluten", "egg", "soy", "fish", "shellfish"],
                "restaurants": db.scalar(select(func.count(Restaurant.id))),
                "dishes": db.scalar(select(func.count(Dish.id))), "mcp_url": config.PUBLIC_URL + "/mcp"}
