"""Group orders: friends add dishes to one person's cart through a shared link, without an account.

The link can do one thing: add a dish from the cart's restaurant. Friends can't see the host's address, allergies or
budget, can't remove or order anything, and every dish must pass both the host's food rules and the friend's own.
Adding a dish changes the cart version, so a bill the host has already approved stops being valid.
"""
import secrets
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import commerce, schemas as S
from .db import Dish, GroupLink, GroupPick, User, now
from .errors import TwiggyError
from .guardrails import DIETS, canonical_allergens, check_dish, clean_label

HOURS, MAX_PORTIONS = 3, 40


def _picks(db: Session, user_id: int, cart) -> list[S.GroupPickOut]:
    names = {i.dish_id: clean_label(i.dish.name) for i in cart.items}
    rows = db.scalars(select(GroupPick).where(GroupPick.user_id == user_id).order_by(GroupPick.id))
    return [S.GroupPickOut(guest=p.guest, dish=names[p.dish_id], quantity=p.quantity) for p in rows if p.dish_id in names]


def status(db: Session, user_id: int) -> S.GroupOut:
    link = db.scalars(select(GroupLink).where(GroupLink.user_id == user_id, GroupLink.expires_at > now())).first()
    return S.GroupOut(code=link.code if link else None, expires_at=link.expires_at.isoformat() if link else None,
                      picks=_picks(db, user_id, commerce._cart(db, user_id)) if link else [])


def open_link(db: Session, user_id: int) -> S.GroupOut:
    cart = commerce._cart(db, user_id, lock=True)
    if not cart.items:
        raise TwiggyError("CART_EMPTY", "Add one dish first, so your friends get that restaurant's menu.", 409)
    if not status(db, user_id).code:
        close(db, user_id)
        db.add(GroupLink(code=secrets.token_urlsafe(12), user_id=user_id, expires_at=now() + timedelta(hours=HOURS)))
        db.flush()
    return status(db, user_id)


def close(db: Session, user_id: int) -> None:
    db.execute(delete(GroupLink).where(GroupLink.user_id == user_id))
    db.execute(delete(GroupPick).where(GroupPick.user_id == user_id))


def _host(db: Session, code: str) -> int:
    link = db.get(GroupLink, code)
    if not link or link.expires_at <= now():
        raise TwiggyError("GROUP_CLOSED", "This group order has ended. Ask your friend for a new link.", 404)
    return link.user_id


def _guest_rules(diet: str, avoid) -> tuple[list[str], list[str]]:
    if diet not in DIETS:
        raise TwiggyError("BAD_DIET", f"Diet must be one of {', '.join(DIETS)}.")
    return [diet], canonical_allergens(avoid)


def view(db: Session, code: str, diet: str = "nonveg", avoid=None) -> S.GroupViewOut:
    host = _host(db, code)
    cart = commerce._cart(db, host)
    if not cart.items:
        raise TwiggyError("GROUP_CLOSED", "This group order is empty now. Ask your friend for a new link.", 404)
    rules = _guest_rules(diet, avoid)
    menu = commerce.get_menu(db, host, cart.restaurant_id, limit=50)
    raw = {d.id: d for d in cart.restaurant.dishes}
    name = (db.get(User, host).name or "Your friend").split()[0]
    return S.GroupViewOut(host=clean_label(name, 30), restaurant=menu.restaurant.name, cuisine=menu.restaurant.cuisine,
                          dishes=[d for d in menu.dishes if not check_dish(raw[d.dish_id], *rules)], picks=_picks(db, host, cart))


def add(db: Session, code: str, guest: str, dish_id: str, quantity: int, diet: str, avoid) -> S.GroupViewOut:
    host = _host(db, code)
    cart = commerce._cart(db, host, lock=True)
    guest = clean_label(guest, 30)
    dish = db.get(Dish, dish_id)
    if not guest:
        raise TwiggyError("NAME_NEEDED", "Enter your name, so your friend knows who added it.")
    if not dish or not cart.items or dish.restaurant_id != cart.restaurant_id:
        raise TwiggyError("DISH_NOT_FOUND", "That dish isn't on this group order's menu.", 404)
    if why := check_dish(dish, *_guest_rules(diet, avoid)):
        raise TwiggyError(status=409, **why)
    if sum(i.quantity for i in cart.items) + quantity > MAX_PORTIONS:
        raise TwiggyError("GROUP_FULL", f"A group order can have at most {MAX_PORTIONS} portions.", 409)
    try:
        commerce.add_to_cart(db, host, dish_id, quantity)
    except TwiggyError as e:  # don't tell a guest what the host is allergic to
        if e.code in ("DIET_BLOCKED", "ALLERGEN_BLOCKED", "ALLERGEN_UNKNOWN"):
            raise TwiggyError("NOT_ON_THIS_MENU", "That dish isn't available for this group order.", 409) from None
        raise
    db.add(GroupPick(user_id=host, dish_id=dish_id, guest=guest, quantity=quantity))
    db.flush()
    return view(db, code, diet, avoid)
