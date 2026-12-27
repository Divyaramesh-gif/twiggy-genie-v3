"""Twiggy commerce rules. REST and MCP are both thin wrappers over these functions."""
import math
import re
import secrets
from collections import Counter
from datetime import datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session, selectinload

from . import config, schemas as S
from .db import (Cart, CartItem, City, Confirmation, Dish, GroupLink, GroupPick, Order, OrderEvent, OrderItem, Profile, Restaurant,
                 now)
from .errors import TwiggyError
from .guardrails import (DIETS, canonical_allergens, check_dish, clean_label, effective_diet_class,
                         name_allergens)

LIFECYCLE = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
CANCELLABLE = ("PLACED", "ACCEPTED")


def rupees(paise: int) -> float:
    return round(paise / 100, 2)


def paise(rs: float) -> int:
    return round(rs * 100)


# ---------- profile, distance, restrictions ----------

def get_profile(db: Session, user_id: int) -> Profile:
    p = db.get(Profile, user_id)
    if not p:
        raise TwiggyError("NO_PROFILE", "Complete your profile first.", 409)
    return p


def distance_km(r: Restaurant, p: Profile) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (r.lat, r.lng, p.lat, p.lng))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def travel_minutes(r: Restaurant, p: Profile) -> int:
    return math.ceil(distance_km(r, p) * config.ROAD_FACTOR / config.AVG_SPEED_KMPH * 60)


def restrictions(p: Profile, diet: str | None = None, avoid=None, cart: Cart | None = None):
    """Profile rules plus anything stricter stated for this order. Nothing here can loosen the profile."""
    diets = {p.diet}
    allergens = set(p.allergens) | set(canonical_allergens(avoid))
    if diet:
        if diet not in DIETS:
            raise TwiggyError("BAD_DIET", f"Diet must be one of {', '.join(DIETS)}.")
        diets.add(diet)
    if cart is not None and cart.items:
        allergens |= set(cart.extra_allergens or [])
        if cart.extra_diet:
            diets.add(cart.extra_diet)
    if len(diets) > 1:
        diets.discard("nonveg")
    return sorted(diets), sorted(allergens)


def _restr_out(p: Profile, diets, allergens) -> S.Restrictions:
    return S.Restrictions(diets=diets, avoid_allergens=allergens, default_budget=rupees(p.budget))


def _rest_out(r: Restaurant, p: Profile) -> dict:
    return dict(restaurant_id=r.id, name=clean_label(r.name), city=r.city, cuisine=clean_label(r.cuisine, 40),
                rating=r.rating, price_band=r.price_band, is_open=r.is_open, open_hours=r.open_hours,
                distance_km=round(distance_km(r, p), 1), travel_minutes=travel_minutes(r, p),
                delivers_to_user=r.city == p.city)


def _dish_out(d: Dish, travel: int) -> S.DishOut:
    return S.DishOut(dish_id=d.id, name=clean_label(d.name), price=rupees(d.price),
                     diet_class=effective_diet_class(d.diet_class, d.name, d.allergens), jain_friendly=d.jain,
                     spice_level=d.spice, allergens=sorted(set(d.allergens or []) | name_allergens(d.name)),
                     rating=d.rating, eta_minutes=d.prep_min + travel)


# ---------- search and menu ----------

SPICY, MILD = 3, 1  # "spicy" means level 3 and up, "mild" means level 1 and below
# Words that describe the request, not the dish. Diet words are here because the guardrails handle them.
_STOP = set("a an the with without and or of for in from at to some something anything good nice best food foods dish "
            "dishes meal meals order get me i want please lunch dinner breakfast snack snacks light under below around "
            "rupees rs inr veg vegetarian nonveg non jain friendly spicy mild less more hot cheap quick fast free "
            "available open closed there is are do does you have "
            "restaurant restaurants whatever they recommend no not okay ok then instead office my".split())
_SYNONYMS = {"sweet": "dessert", "mithai": "dessert", "healthy": "healthy", "indochinese": "chinese", "murgh": "chicken",
             "prawns": "prawn", "bhatura": "bhature", "bhature": "bhature"}


def _words(q: str | None) -> list[str]:
    out = []
    for w in re.findall(r"[a-z0-9]+", (q or "").lower()):
        if w not in _STOP:
            w = w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w
            out.append(_SYNONYMS.get(w, w))
    return out


_vocab: set[str] = set()


def _known(db: Session, words: list[str]) -> tuple[list[str], list[str]]:
    """Split the words into ones some menu in the dataset uses and ones no menu uses ('okay', 'office', 'sushi').
    Unknown words are not allowed to spoil a good match, but they are reported."""
    if not _vocab:
        text = [*db.scalars(select(Dish.name).distinct()), *db.scalars(select(Restaurant.name)),
                *db.scalars(select(Restaurant.cuisine).distinct())]
        _vocab.update(w for t in text for w in _words(t))
    known = [w for w in words if any(v.startswith(w) for v in _vocab)]
    return (known, [w for w in words if w not in known]) if known else (words, [])


def _dish_fits(d: Dish, f: dict, travel: int) -> bool:
    return not ((f.get("max_price") is not None and d.price > paise(f["max_price"]))
                or (f.get("min_price") is not None and d.price < paise(f["min_price"]))
                or (f.get("min_spice") is not None and d.spice < f["min_spice"])
                or (f.get("max_spice") is not None and d.spice > f["max_spice"])
                or (f.get("max_eta_minutes") is not None and d.prep_min + travel > f["max_eta_minutes"]))


def _score(words: list[str], d: Dish, r: Restaurant) -> float:
    """Share of the words found in the dish name or cuisine. The restaurant's name is left out on purpose:
    in this dataset "Chaat Hub 1" serves South Indian food, so its name says nothing about its menu."""
    text = f"{d.name} {r.cuisine}".lower()
    return sum(bool(re.search(rf"\b{re.escape(w)}", text)) for w in words) / len(words) if words else 1.0


def search_restaurants(db: Session, user_id: int, *, query=None, cuisine=None, diet=None, avoid_allergens=None,
                       max_price=None, min_price=None, min_rating=None, max_eta_minutes=None, min_spice=None,
                       max_spice=None, sort_by="relevance", limit=5, offset=0) -> S.SearchOut:
    p = get_profile(db, user_id)
    diets, allergens = restrictions(p, diet, avoid_allergens, db.get(Cart, user_id))
    asked = set(re.findall(r"[a-z]+", (query or "").lower()))
    if min_spice is None and max_spice is None:
        if "spicy" in asked and not asked & {"less", "not", "non"}:
            min_spice = SPICY
        elif "mild" in asked:
            max_spice = MILD
    f = dict(max_price=max_price, min_price=min_price, min_spice=min_spice, max_spice=max_spice,
             max_eta_minutes=max_eta_minutes)
    rows = [(r, travel_minutes(r, p)) for r in db.scalars(
        select(Restaurant).where(Restaurant.city == p.city).options(selectinload(Restaurant.dishes)))
        if min_rating is None or r.rating >= min_rating]

    def collect(words, cuisine_word):
        """One pass over the city. Returns safe candidates, why others were unsafe, and closed matches."""
        found, unsafe, closed = [], Counter(), set()
        for r, travel in rows:
            if cuisine_word and cuisine_word not in r.cuisine.lower():
                continue
            for d in r.dishes:
                score = _score(words, d, r)
                if score < 0.5 or not d.available or not _dish_fits(d, f, travel):
                    continue
                if why := check_dish(d, diets, allergens):
                    if score == 1:
                        unsafe["contains " + ", ".join(a.replace("_", " ") for a in why["allergens"])
                               if "allergens" in why else "does not fit the diet"] += 1
                elif not r.is_open:
                    closed.add(r.name)
                else:
                    found.append((score, r, travel, d))
        return found, unsafe, closed

    query = (query or "").lower()
    named = [(r, t) for r, t in rows if re.search(rf"\b{re.escape(r.name.lower())}\b", query)]
    if not named:  # "Sweet House" without its number means every Sweet House here; "Sweet House 7" must not match number 12
        base = {r.id: re.sub(r"\s+\d+$", "", r.name.lower()) for r, _ in rows}
        named = [(r, t) for r, t in rows if " " in base[r.id] and re.search(rf"\b{re.escape(base[r.id])}\b(?!\s*\d)", query)]
        for r, _ in named:
            query = query.replace(base[r.id], " ")
    if named:  # "butter chicken from Royal Point 3": look only there, for the rest of the words
        rows = named
        for r, _ in named:
            query = query.replace(r.name.lower(), " ")
    words, unknown = _known(db, _words(query))
    cw = (cuisine or "").strip().lower().rstrip("s")
    found, unsafe, closed = collect(words, cw)
    exact = any(h[0] == 1 for h in found)
    if exact:
        found = [h for h in found if h[0] == 1]
    elif not found and (words or cw):  # nothing close: offer alternatives, keeping every safety rule and limit
        found = collect([], "")[0]

    groups: dict[str, list] = {}
    for h in found:
        groups.setdefault(h[1].id, []).append(h)
    for g in groups.values():
        g.sort(key=lambda h: (-h[0], -h[3].rating, h[3].price, h[3].id))
    keys = {"relevance": lambda g: (-g[0][0], -g[0][1].rating, g[0][1].id),
            "rating": lambda g: (-g[0][1].rating, g[0][1].id),
            "price": lambda g: (min(h[3].price for h in g), g[0][1].id),
            "eta": lambda g: (min(h[3].prep_min for h in g) + g[0][2], g[0][1].id)}
    ranked = sorted(groups.values(), key=keys[sort_by])
    if sort_by in ("price", "eta"):
        for g in ranked:
            g.sort(key=lambda h: (h[3].price if sort_by == "price" else h[3].prep_min, -h[3].rating, h[3].id))

    notes = []
    if unsafe:
        notes.append(f"{sum(unsafe.values())} matching dishes were left out: they are not safe for this user.")
    if not ranked:
        notes.append("Nothing open fits these limits. Say so, and offer to relax price, time or spice. Never relax diet "
                     "or allergens.")
    elif not exact:
        notes.append("Nothing safe matches the exact request. These are alternatives: tell the user that, and let them "
                     "choose before adding one.")
    if unknown:
        notes.append(f"On no menu: {', '.join(unknown[:5])}. If the user asked for that by name, say it isn't available.")
    if closed and not exact:
        notes.append(f"Closed right now: {', '.join(clean_label(n) for n in sorted(closed)[:3])}.")
    return S.SearchOut(
        restaurants=[S.RestaurantHit(**_rest_out(g[0][1], p), matching_dish_count=len(g),
                                     matching_dishes=[_dish_out(h[3], h[2]) for h in g[:4]])
                     for g in ranked[offset:offset + limit]],
        total=len(ranked), next_offset=offset + limit if offset + limit < len(ranked) else None, exact_match=exact,
        left_out_as_unsafe=sum(unsafe.values()), unsafe_reasons=[k for k, _ in unsafe.most_common(4)],
        restrictions_applied=_restr_out(p, diets, allergens),
        note=" ".join(notes) or "Every dish shown is open for orders and fits this user's diet and allergens.")


FEATURED = ("Paneer Biryani", "Fish Fry", "Butter Chicken", "Egg Biryani", "Pav Bhaji", "Paneer Butter Masala", "Medu Vada", "Chocolate Brownie",
            "Millet Khichdi", "Masala Dosa")


def featured(db: Session, user_id: int, count: int = 5) -> list[S.FeaturedOut]:
    """Dishes for the opening screens: real, open right now, and safe for this user. Nothing is shown that can't be ordered."""
    p = get_profile(db, user_id)
    diets, allergens = restrictions(p, cart=db.get(Cart, user_id))
    best: dict[str, tuple] = {}
    for r in db.scalars(select(Restaurant).where(Restaurant.city == p.city, Restaurant.is_open).options(selectinload(Restaurant.dishes))):
        for d in r.dishes:
            base = d.name.split(" (")[0]
            if base in FEATURED and d.available and not check_dish(d, diets, allergens):
                rank = (d.price <= p.budget, r.rating + d.rating, d.id)
                if base not in best or rank > best[base][0]:
                    best[base] = (rank, d, r)
    picks = [best[n] for n in FEATURED if n in best][:count]
    return [S.FeaturedOut(dish=_dish_out(d, travel_minutes(r, p)), restaurant=S.RestaurantOut(**_rest_out(r, p))) for _, d, r in picks]


def _restaurant(db: Session, rid: str) -> Restaurant:
    r = db.get(Restaurant, rid)
    if not r:
        raise TwiggyError("RESTAURANT_NOT_FOUND", "No restaurant has that id. Use an id from search_restaurants.", 404)
    return r


def get_menu(db: Session, user_id: int, restaurant_id: str, *, query=None, diet=None, avoid_allergens=None,
             max_price=None, min_spice=None, max_spice=None, limit=30, offset=0) -> S.MenuOut:
    p = get_profile(db, user_id)
    r = _restaurant(db, restaurant_id)
    diets, allergens = restrictions(p, diet, avoid_allergens, db.get(Cart, user_id))
    travel, words = travel_minutes(r, p), _words(query)
    f = dict(max_price=max_price, min_spice=min_spice, max_spice=max_spice)
    out, unsafe = [], 0
    for d in r.dishes:
        if not d.available:
            continue
        if check_dish(d, diets, allergens):
            unsafe += 1
            continue
        if _dish_fits(d, f, travel) and (score := _score(words, d, r)) >= 0.5:
            out.append((score, d))
    out.sort(key=lambda x: (-x[0], -x[1].rating, x[1].id))
    return S.MenuOut(restaurant=S.RestaurantOut(**_rest_out(r, p)), total=len(out), hidden_as_unsafe=unsafe,
                     dishes=[_dish_out(d, travel) for _, d in out[offset:offset + limit]],
                     next_offset=offset + limit if offset + limit < len(out) else None,
                     restrictions_applied=_restr_out(p, diets, allergens))


# ---------- cart ----------

def _cart(db: Session, user_id: int, lock=False) -> Cart:
    q = select(Cart).where(Cart.user_id == user_id)
    if lock:
        q = q.with_for_update().execution_options(populate_existing=True)
    return db.scalars(q).one()  # created together with the user


def _totals(items) -> tuple[int, int, int, int]:
    sub = sum(i.dish.price * i.quantity for i in items)
    fee = paise(config.DELIVERY_FEE) if items else 0
    tax = round(sub * config.TAX_PERCENT / 100)
    return sub, fee, tax, sub + fee + tax


def _cart_eta(c: Cart, p: Profile) -> int | None:
    # dishes cook in parallel, so the slowest one sets the prep time
    return max(i.dish.prep_min for i in c.items) + travel_minutes(c.restaurant, p) if c.items else None


def cart_out(c: Cart, p: Profile) -> S.CartOut:
    sub, fee, tax, total = _totals(c.items)
    return S.CartOut(
        restaurant=S.RestaurantOut(**_rest_out(c.restaurant, p)) if c.items else None,
        items=[S.CartItemOut(dish_id=i.dish_id, name=clean_label(i.dish.name), quantity=i.quantity,
                             unit_price=rupees(i.dish.price), line_total=rupees(i.dish.price * i.quantity),
                             spice_level=i.dish.spice) for i in c.items],
        subtotal=rupees(sub), delivery_fee=rupees(fee), tax=rupees(tax), total=rupees(total),
        eta_minutes=_cart_eta(c, p), default_budget=rupees(p.budget),
        over_default_budget_by=rupees(max(0, total - p.budget)),
        restrictions_applied=_restr_out(p, *restrictions(p, cart=c)), cart_version=c.version)


def view_cart(db: Session, user_id: int) -> S.CartOut:
    return cart_out(_cart(db, user_id), get_profile(db, user_id))


def add_to_cart(db: Session, user_id: int, dish_id: str, quantity: int = 1, *, mode="add", replace_dish_id=None,
                start_new_cart=False, diet=None, avoid_allergens=None) -> S.CartOut:
    """mode=add adds to the current quantity, mode=set makes it exact (0 removes the dish).
    replace_dish_id swaps an existing line in one step."""
    p = get_profile(db, user_id)
    c = _cart(db, user_id, lock=True)
    d = db.get(Dish, dish_id)
    if not d:
        raise TwiggyError("DISH_NOT_FOUND", "No dish has that id. Use an id from search_restaurants or get_menu.", 404)
    line = next((i for i in c.items if i.dish_id == dish_id), None)

    if mode == "set" and quantity == 0:
        if not line:
            raise TwiggyError("NOT_IN_CART", f"{clean_label(d.name)} is not in the cart.", 404)
        c.items.remove(line)
        return _save_cart(db, c, p)
    if quantity < 1:
        raise TwiggyError("BAD_QUANTITY", "Quantity must be at least 1. Use mode=set with 0 to remove a dish.")

    diets, allergens = restrictions(p, diet, avoid_allergens, None if start_new_cart else c)
    if reason := check_dish(d, diets, allergens):
        raise TwiggyError(status=409, dish_id=dish_id, **reason)
    r = d.restaurant
    if r.city != p.city:
        raise TwiggyError("WRONG_CITY", f"{clean_label(r.name)} is in {r.city}; you are in {p.city}.", 409)
    if not r.is_open:
        raise TwiggyError("RESTAURANT_CLOSED", f"{clean_label(r.name)} is closed right now.", 409)
    if not d.available:
        raise TwiggyError("DISH_UNAVAILABLE", f"{clean_label(d.name)} is not available right now.", 409)

    old = None
    if replace_dish_id:
        old = next((i for i in c.items if i.dish_id == replace_dish_id), None)
        if not old:
            raise TwiggyError("NOT_IN_CART", "The dish to replace is not in the cart.", 404)
    if any(i is not old for i in c.items) and c.restaurant_id != r.id and not start_new_cart:
        raise TwiggyError("DIFFERENT_RESTAURANT",
                          f"The cart has items from {clean_label(c.restaurant.name)}. One order is one restaurant. "
                          "Ask the user before starting a new cart.", 409)
    if start_new_cart and c.restaurant_id != r.id:
        c.items.clear()
        c.extra_allergens, c.extra_diet = [], None
        db.flush()
        line = old = None
    if old and old is not line:
        c.items.remove(old)
        db.flush()

    new_qty = quantity + (line.quantity if line and mode == "add" else 0)
    if new_qty > config.MAX_QTY:
        raise TwiggyError("BAD_QUANTITY", f"At most {config.MAX_QTY} of one dish per order.")
    if line:
        line.quantity = new_qty
    else:
        c.items.append(CartItem(dish_id=d.id, dish=d, quantity=new_qty))
    c.restaurant_id, c.restaurant = r.id, r
    # remember this order's extra restrictions, so preview and placement enforce them as well
    extra = set(canonical_allergens(avoid_allergens)) - set(p.allergens)
    c.extra_allergens = sorted(set(c.extra_allergens or []) | extra)
    if diet and diet != p.diet and diet != "nonveg":
        c.extra_diet = "jain" if "jain" in (diet, c.extra_diet) else "veg" if "veg" in (diet, c.extra_diet) else diet
    _recheck(c, p)  # a new restriction also applies to what is already in the cart
    return _save_cart(db, c, p)


def clear_cart(db: Session, user_id: int) -> S.CartOut:
    c = _cart(db, user_id, lock=True)
    c.items.clear()
    return _save_cart(db, c, get_profile(db, user_id))


def _save_cart(db: Session, c: Cart, p: Profile) -> S.CartOut:
    if not c.items:
        c.restaurant_id, c.restaurant, c.extra_allergens, c.extra_diet = None, None, [], None
    c.version += 1
    db.flush()
    return cart_out(c, p)


# ---------- preview and placement ----------

def _recheck(c: Cart, p: Profile) -> None:
    """Every rule that must hold for the cart as it is right now."""
    if not c.items:
        raise TwiggyError("CART_EMPTY", "The cart is empty.", 409)
    if c.restaurant.city != p.city:
        raise TwiggyError("WRONG_CITY", f"{clean_label(c.restaurant.name)} doesn't deliver to {p.city}.", 409)
    if not c.restaurant.is_open:
        raise TwiggyError("RESTAURANT_CLOSED", f"{clean_label(c.restaurant.name)} is closed right now.", 409)
    diets, allergens = restrictions(p, cart=c)
    for i in c.items:
        if not i.dish.available:
            raise TwiggyError("DISH_UNAVAILABLE", f"{clean_label(i.dish.name)} is not available right now.", 409)
        if reason := check_dish(i.dish, diets, allergens):
            raise TwiggyError(status=409, dish_id=i.dish_id, **reason)


def _snapshot(c: Cart) -> list:
    return sorted([i.dish_id, i.quantity, i.dish.price] for i in c.items)


def _issue(db: Session, c: Cart, stage: str, total: int, max_total: int | None, max_eta: int | None) -> Confirmation:
    conf = Confirmation(id="cnf_" + secrets.token_urlsafe(24), user_id=c.user_id, stage=stage, cart_version=c.version,
                        restaurant_id=c.restaurant_id, snapshot=_snapshot(c), total=total, max_total=max_total,
                        max_eta=max_eta,
                        expires_at=now() + timedelta(seconds=config.CONFIRMATION_TTL_SECONDS))
    db.add(conf)
    db.flush()
    return conf


def second_yes_reasons(total: int, p: Profile) -> list[str]:
    """Why this total needs the user to say yes twice. Decided here, not by a model."""
    out = []
    if total > paise(config.HIGH_VALUE_THRESHOLD):
        out.append(f"it is above ₹{config.HIGH_VALUE_THRESHOLD:,.0f}")
    if total > p.budget:
        out.append(f"it is above your usual budget of ₹{rupees(p.budget):,g}")
    return out


def preview_order(db: Session, user_id: int, *, max_total=None, max_eta_minutes=None) -> S.PreviewOut:
    p = get_profile(db, user_id)
    c = _cart(db, user_id, lock=True)
    _recheck(c, p)
    total, eta = _totals(c.items)[3], _cart_eta(c, p)
    hard = paise(max_total) if max_total is not None else None
    if hard is not None and total > hard:
        raise TwiggyError("OVER_BUDGET", f"The total is ₹{rupees(total):g}, above the ₹{rupees(hard):g} limit the user "
                          "set for this order. Pick something cheaper or tell the user.", 409,
                          total=rupees(total), limit=rupees(hard), over_by=rupees(total - hard))
    if max_eta_minutes is not None and eta > max_eta_minutes:
        raise TwiggyError("TOO_SLOW", f"This order takes about {eta} minutes, not {max_eta_minutes}.", 409,
                          eta_minutes=eta, limit=max_eta_minutes)
    conf = _issue(db, c, "standard", total, hard, max_eta_minutes)
    why = second_yes_reasons(total, p)
    return S.PreviewOut(
        confirmation_id=conf.id, expires_at=conf.expires_at.isoformat(), cart=cart_out(c, p),
        expires_in_seconds=int(config.CONFIRMATION_TTL_SECONDS), total=rupees(total), eta_minutes=eta,
        deliver_to=p.address or f"{p.city} (city centre)", over_default_budget=total > p.budget,
        needs_second_confirmation=bool(why), second_confirmation_reasons=why,
        next_step="Show this preview to the user and wait for a clear yes. Only then call place_order."
                  + (f" The user will then be asked a second time, because {' and '.join(why)}." if why else ""))


def place_order(db: Session, user_id: int, confirmation_id: str) -> S.PlaceOut:
    p = get_profile(db, user_id)
    c = _cart(db, user_id, lock=True)  # serialises concurrent placements by the same user
    conf = db.get(Confirmation, confirmation_id or "", with_for_update=True, populate_existing=True)
    if not conf or conf.user_id != user_id:  # same answer for both: never reveal another user's ids
        raise TwiggyError("CONFIRMATION_INVALID", "That confirmation id is not valid. Call preview_order first.", 409)
    if conf.consumed_at:
        raise TwiggyError("CONFIRMATION_USED", "That confirmation was already used.", 409, order_id=conf.order_id)
    if conf.expires_at <= now():
        raise TwiggyError("CONFIRMATION_EXPIRED", "That confirmation has expired. Preview the order again.", 409)
    if conf.cart_version != c.version or conf.restaurant_id != c.restaurant_id or conf.snapshot != _snapshot(c):
        raise TwiggyError("CART_CHANGED", "The cart or its prices changed after the preview. Preview it again.", 409)
    _recheck(c, p)
    sub, fee, tax, total = _totals(c.items)
    eta = _cart_eta(c, p)
    if total != conf.total or (conf.max_total is not None and total > conf.max_total) or \
            (conf.max_eta is not None and eta > conf.max_eta):
        raise TwiggyError("CART_CHANGED", "The total or delivery time changed after the preview. Preview it again.", 409)

    # Atomic single use: only one transaction can flip consumed_at from null.
    if db.execute(update(Confirmation).where(Confirmation.id == conf.id, Confirmation.consumed_at.is_(None))
                  .values(consumed_at=now())).rowcount != 1:
        raise TwiggyError("CONFIRMATION_USED", "That confirmation was already used.", 409)

    if (why := second_yes_reasons(total, p)) and conf.stage != "second":
        second = _issue(db, c, "second", total, conf.max_total, conf.max_eta)
        return S.PlaceOut(result="second_confirmation_required", confirmation_id=second.id, total=rupees(total),
                          message=f"NOT placed yet. The total is ₹{rupees(total):,g}, and {' and '.join(why)}. Ask the "
                                  "user to confirm this amount again. After a second yes, call place_order with this "
                                  "new confirmation_id.")
    at = now()
    o = Order(id="TWG-" + secrets.token_hex(5).upper(), user_id=user_id, restaurant_id=c.restaurant_id,
              restaurant=c.restaurant, confirmation_id=conf.id, status="PLACED", subtotal=sub, delivery_fee=fee, tax=tax,
              total=total, eta_minutes=eta, address=p.address or p.city, placed_at=at,
              items=[OrderItem(dish_id=i.dish_id, name=clean_label(i.dish.name), quantity=i.quantity,
                               unit_price=i.dish.price) for i in c.items],
              history=[OrderEvent(status="PLACED", at=at)])
    db.add(o)
    db.execute(delete(GroupLink).where(GroupLink.user_id == user_id))  # the group order ends when it is placed
    db.execute(delete(GroupPick).where(GroupPick.user_id == user_id))
    db.execute(update(Confirmation).where(Confirmation.id == conf.id).values(order_id=o.id))
    c.items.clear()
    _save_cart(db, c, p)
    return S.PlaceOut(result="placed", order=order_out(o), total=rupees(total), message=f"Order {o.id} is placed.")


# ---------- lifecycle ----------

def advance(o: Order, at: datetime | None = None) -> bool:
    """The simulator. Status is a pure function of time since placement, so it is deterministic, never moves
    backwards, and is still right after a server restart or a free-tier sleep."""
    if o.status in ("CANCELLED", "DELIVERED"):
        return False
    age = ((at or now()) - o.placed_at).total_seconds()
    changed = False
    for stage, secs in zip(LIFECYCLE[1:], config.STAGE_SECONDS, strict=True):
        if age >= secs and LIFECYCLE.index(stage) > LIFECYCLE.index(o.status):
            o.status = stage
            o.history.append(OrderEvent(status=stage, at=o.placed_at + timedelta(seconds=secs)))
            changed = True
    return changed


def order_out(o: Order) -> S.OrderOut:
    return S.OrderOut(order_id=o.id, status=o.status, restaurant_id=o.restaurant_id,
                      restaurant=clean_label(o.restaurant.name), total=rupees(o.total), eta_minutes=o.eta_minutes,
                      placed_at=o.placed_at.isoformat(), can_cancel=o.status in CANCELLABLE,
                      items=[S.OrderItemOut(dish_id=i.dish_id, name=i.name, quantity=i.quantity,
                                            unit_price=rupees(i.unit_price)) for i in o.items],
                      history=[S.OrderEventOut(status=h.status, at=h.at.isoformat())
                               for h in sorted(o.history, key=lambda h: h.at)])


def _order(db: Session, user_id: int, order_id: str) -> Order:
    o = db.scalars(select(Order).where(Order.id == order_id, Order.user_id == user_id).with_for_update()).first()
    if not o:
        raise TwiggyError("ORDER_NOT_FOUND", "You have no order with that id.", 404)
    advance(o)
    db.flush()
    return o


def track_order(db: Session, user_id: int, order_id: str | None = None) -> S.TrackOut:
    if order_id:
        return S.TrackOut(order=order_out(_order(db, user_id, order_id)), recent_orders=[])
    recent = db.scalars(select(Order).where(Order.user_id == user_id).order_by(Order.placed_at.desc()).limit(5)
                        .with_for_update()).all()
    for o in recent:
        advance(o)
    db.flush()
    out = [order_out(o) for o in recent]
    return S.TrackOut(order=out[0] if out else None, recent_orders=out)


def cancel_order(db: Session, user_id: int, order_id: str) -> S.OrderOut:
    o = _order(db, user_id, order_id)
    if o.status == "CANCELLED":
        return order_out(o)
    if o.status not in CANCELLABLE:
        raise TwiggyError("CANNOT_CANCEL", f"The order is already {o.status.lower().replace('_', ' ')}, so it can't be "
                          "cancelled.", 409, current_status=o.status)
    o.status = "CANCELLED"
    o.history.append(OrderEvent(status="CANCELLED", at=now()))
    db.flush()
    return order_out(o)


# ---------- users ----------

_CITY_ALIASES = {"bangalore": "bengaluru", "bombay": "mumbai", "madras": "chennai", "calcutta": "kolkata",
                 "gurgaon": "gurugram", "new delhi": "delhi", "delhi ncr": "delhi"}


def resolve_city(db: Session, raw: str) -> City:
    cities = {c.name.lower(): c for c in db.scalars(select(City))}
    key = raw.strip().lower()
    back = {v: k for k, v in _CITY_ALIASES.items()}
    c = cities.get(key) or cities.get(_CITY_ALIASES.get(key, "")) or cities.get(back.get(key, ""))
    if not c:
        raise TwiggyError("UNKNOWN_CITY", "Twiggy delivers in: " + ", ".join(sorted(x.name for x in cities.values())),
                          422)
    return c


def set_profile(db: Session, user, *, diet: str, allergens: list[str], budget: float, city: str, address: str = "",
                lat=None, lng=None) -> Profile:
    c = resolve_city(db, city)
    p = user.profile or Profile()
    p.diet, p.allergens, p.budget, p.city = diet, canonical_allergens(allergens), paise(budget), c.name
    p.address = address.strip()
    p.lat, p.lng = (lat, lng) if lat is not None and lng is not None else (c.lat, c.lng)
    user.profile = p
    return p
