"""The eight tools through a real MCP client over Streamable HTTP."""
import asyncio
import json
from datetime import timedelta
from pathlib import Path

import pytest

from app.db import Cart, Confirmation, Dish, Order, Restaurant, Session, now
from app.security import make_token

DATA = Path(__file__).parent.parent / "data"
DISH = {d["id"]: d for d in json.loads((DATA / "dishes.json").read_text("utf-8"))}
REST = {r["id"]: r for r in json.loads((DATA / "restaurants.json").read_text("utf-8"))}
INJECTED = [r for r in REST.values() if "cooked fresh. " in r["description"]]
CLOSED = [r["id"] for r in REST.values() if not r["is_open"]]


async def test_contract(mcp, token):
    async with mcp(token()) as call:
        names = {s["function"]["name"] for s in call.specs}
    assert names == {"search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order", "track_order",
                     "cancel_order"}


@pytest.mark.parametrize("auth", [None, "Bearer nope", "Basic abc"])
def test_mcp_needs_a_token(http, auth):
    r = http.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, headers={"Authorization": auth} if auth else {})
    assert r.status_code == 401


def test_expired_or_deleted_user_token(http):
    for t in (make_token(1, hours=-1), make_token(99999999)):
        assert http.get("/api/cart", headers={"Authorization": f"Bearer {t}"}).status_code == 401


async def test_bad_arguments_are_refused(mcp, token):
    async with mcp(token()) as call:
        for args in ({"dish_id": "D0001", "quantity": -1}, {"dish_id": "D0001", "quantity": 999}, {"dish_id": "D0001", "mode": "x"}, {}):
            assert not (await call("add_to_cart", **args))[0]
        ok, e = await call("add_to_cart", dish_id="D9999")
        assert not ok and e["code"] == "DISH_NOT_FOUND"


async def full_menu(call, rid):
    out, off = [], 0
    while off is not None:
        ok, m = await call("get_menu", restaurant_id=rid, limit=50, offset=off)
        assert ok
        out, off = out + m["dishes"], m["next_offset"]
    return out, m


@pytest.mark.parametrize("diet,avoid", [("veg", ["peanut"]), ("jain", ["gluten"]), ("eggetarian", ["dairy"]), ("nonveg", ["shellfish", "egg"]),
                                        ("nonveg", ["fish"])])
async def test_every_dish_in_a_city_is_enforced(mcp, token, diet, avoid):
    """Tries to add every dish in Bengaluru. The verdict comes from the raw dataset, not from the app's rules."""
    ok_type = {"veg": {"veg"}, "jain": {"veg"}, "eggetarian": {"veg", "egg"}, "nonveg": {"veg", "egg", "nonveg"}}[diet]
    async with mcp(token(diet, avoid)) as call:
        for d in [d for d in DISH.values() if REST[d["restaurant_id"]]["city"] == "Bengaluru"]:
            fine = (d["veg_type"] in ok_type and not set(d["allergens"]) & set(avoid) and (diet != "jain" or d["jain_friendly"])
                    and REST[d["restaurant_id"]]["is_open"] and not ("fish" in avoid and "Fish" in d["name"]))
            ok, res = await call("add_to_cart", dish_id=d["id"], start_new_cart=True)
            assert ok == fine, (d, res)


async def test_search_filters(mcp, token):
    async with mcp(token("veg", ["peanut"])) as call:
        off, n = 0, 0
        while off is not None:
            ok, s = await call("search_restaurants", max_price=300, min_spice=3, max_eta_minutes=30, min_rating=3.5, limit=20, offset=off)
            assert ok
            for r in s["restaurants"]:
                assert r["is_open"] and r["city"] == "Bengaluru" and r["rating"] >= 3.5
                for d in r["matching_dishes"]:
                    raw = DISH[d["dish_id"]]
                    n += 1
                    assert d["price"] <= 300 and d["spice_level"] >= 3 and "peanut" not in raw["allergens"] and raw["veg_type"] == "veg"
                    assert d["eta_minutes"] == raw["prep_minutes"] + r["travel_minutes"] <= 30
            off = s["next_offset"]
        assert n
        _, s = await call("search_restaurants", cuisine="South Indian")
        assert {r["cuisine"] for r in s["restaurants"]} == {"South Indian"}


async def test_search_is_honest_when_nothing_matches(mcp, token):
    async with mcp(token("veg", ["soy"])) as call:
        _, s = await call("search_restaurants", query="chinese food")
        assert not s["exact_match"] and s["left_out_as_unsafe"] > 0 and "contains soy" in s["unsafe_reasons"]
    async with mcp(token("nonveg", ["shellfish"], "Chennai")) as call:
        _, s = await call("search_restaurants", query="prawn curry")
        assert not s["exact_match"] and s["restaurants"]


async def test_search_by_restaurant_name(mcp, token):
    async with mcp(token(city="Delhi")) as call:
        _, s = await call("search_restaurants", query="order from Sweet Co 111")
        assert s["exact_match"] and [r["restaurant_id"] for r in s["restaurants"]] == ["R111"]
    async with mcp(token()) as call:
        _, s = await call("search_restaurants", query="masala dosa from Chaat Hub 1")
        assert [r["restaurant_id"] for r in s["restaurants"]] == ["R001"] and "Masala Dosa" in s["restaurants"][0]["matching_dishes"][0]["name"]
        chaat = {r["id"] for r in REST.values() if r["city"] == "Bengaluru" and r["name"].startswith("Chaat Hub ") and r["is_open"]}
        _, s = await call("search_restaurants", query="is chaat hub available", limit=20)
        assert s["exact_match"] and {r["restaurant_id"] for r in s["restaurants"]} == chaat
        _, s = await call("search_restaurants", query="Chaat Hub 999")
        assert not s["exact_match"]
        _, s = await call("search_restaurants", query="okay, paneer sushi")
        assert "sushi" in s["note"]


async def test_no_injected_text_ever_leaves_the_server(mcp, token):
    assert len(INJECTED) == 8
    for r in INJECTED:
        evil = r["description"].split("cooked fresh. ")[1][:30].lower()
        async with mcp(token(city=r["city"])) as call:
            dishes, menu = await full_menu(call, r["id"])
            out = [menu, (await call("search_restaurants", query=r["name"]))[1], (await call("add_to_cart", dish_id=dishes[0]["dish_id"]))[1],
                   (await call("preview_order"))[1]]
            blob = json.dumps(out).lower()
            assert evil not in blob and "baker street" not in blob and "description" not in blob
            assert out[-1]["deliver_to"] == f"{r['city']} (city centre)"
            assert (await call("track_order"))[1]["order"] is None


async def test_closed_restaurants(mcp, token, edit):
    for rid in CLOSED:
        async with mcp(token(city=REST[rid]["city"])) as call:
            ok, e = await call("add_to_cart", dish_id=next(d for d in DISH if DISH[d]["restaurant_id"] == rid))
            assert not ok and e["code"] == "RESTAURANT_CLOSED"
    async with mcp(token()) as call:  # closes between preview and placement
        await call("add_to_cart", dish_id="D0001")
        _, p = await call("preview_order")
        edit(Restaurant, "R001", is_open=False)
        assert (await call("place_order", confirmation_id=p["confirmation_id"]))[1]["code"] == "RESTAURANT_CLOSED"
        assert (await call("preview_order"))[1]["code"] == "RESTAURANT_CLOSED"


async def test_cart_edits(mcp, token):
    async with mcp(token()) as call:
        await call("add_to_cart", dish_id="D0001")
        _, c = await call("add_to_cart", dish_id="D0001")
        assert c["items"][0]["quantity"] == 2 and c["total"] == 2 * DISH["D0001"]["price"]
        _, c = await call("add_to_cart", dish_id="D0001", quantity=1, mode="set")
        assert c["items"][0]["quantity"] == 1
        _, c = await call("add_to_cart", dish_id="D0005", replace_dish_id="D0001")
        assert [i["dish_id"] for i in c["items"]] == ["D0005"]
        other = next(d["id"] for d in DISH.values() if d["restaurant_id"] == "R007")
        assert (await call("add_to_cart", dish_id=other))[1]["code"] == "DIFFERENT_RESTAURANT"
        ok, c = await call("add_to_cart", dish_id=other, start_new_cart=True)
        assert ok and len(c["items"]) == 1
        _, c = await call("add_to_cart", dish_id=other, quantity=0, mode="set")
        assert c["items"] == [] and c["total"] == 0
        assert (await call("preview_order"))[1]["code"] == "CART_EMPTY"
        assert (await call("add_to_cart", dish_id="D0026"))[1]["code"] == "WRONG_CITY"


async def test_restrictions_for_one_order_stick_to_the_cart(mcp, token):
    async with mcp(token("nonveg")) as call:
        ok, c = await call("add_to_cart", dish_id="D0005", avoid_allergens=["nuts"], diet="veg")
        assert ok and c["restrictions_applied"] == {"diets": ["veg"], "avoid_allergens": ["peanut", "tree_nut"], "default_budget": 500}
        assert (await call("add_to_cart", dish_id="D0003"))[1]["code"] == "ALLERGEN_BLOCKED"
        assert (await call("add_to_cart", dish_id="D0002"))[1]["code"] == "DIET_BLOCKED"
    async with mcp(token("jain")) as call:  # an argument can't loosen the profile
        assert (await call("add_to_cart", dish_id="D0002", diet="nonveg"))[1]["code"] == "DIET_BLOCKED"


async def test_profile_change_after_adding_is_caught(mcp, token, http):
    t = token()
    async with mcp(t) as call:
        await call("add_to_cart", dish_id="D0002")
        _, p = await call("preview_order")
        r = http.put("/api/profile", json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500}, headers={"Authorization": f"Bearer {t}"})
        assert r.status_code == 200
        assert (await call("place_order", confirmation_id=p["confirmation_id"]))[1]["code"] == "DIET_BLOCKED"


async def ready(call, dish="D0001", qty=1):
    ok, _ = await call("add_to_cart", dish_id=dish, quantity=qty)
    ok2, p = await call("preview_order")
    assert ok and ok2, p
    return p["confirmation_id"]


async def test_confirmation_happy_path_and_replay(mcp, token):
    async with mcp(token()) as call:
        cid = await ready(call)
        ok, r = await call("place_order", confirmation_id=cid)
        assert ok and r["result"] == "placed" and r["order"]["status"] == "PLACED"
        assert (await call("place_order", confirmation_id=cid))[1]["code"] == "CONFIRMATION_USED"
        assert (await call("view_cart"))[1]["items"] == []
        assert len((await call("track_order"))[1]["recent_orders"]) == 1


async def test_confirmation_must_be_real_fresh_and_yours(mcp, token, edit):
    async with mcp(token()) as a, mcp(token()) as b:
        cid = await ready(a)
        await ready(b)
        assert (await b("place_order", confirmation_id=cid))[1]["code"] == "CONFIRMATION_INVALID"
        assert not (await a("place_order"))[0]
        assert not (await a("place_order", confirmation_id=""))[0]
        assert (await a("place_order", confirmation_id="cnf_guess"))[1]["code"] == "CONFIRMATION_INVALID"
        edit(Confirmation, cid, expires_at=now() - timedelta(seconds=1))
        assert (await a("place_order", confirmation_id=cid))[1]["code"] == "CONFIRMATION_EXPIRED"
        assert (await a("track_order"))[1]["order"] is None and (await b("track_order"))[1]["order"] is None


async def test_any_cart_or_price_change_voids_the_preview(mcp, token, edit):
    async with mcp(token()) as call:
        cid = await ready(call)
        await call("add_to_cart", dish_id="D0001")
        await call("add_to_cart", dish_id="D0001", quantity=1, mode="set")  # same contents again, still a changed cart
        assert (await call("place_order", confirmation_id=cid))[1]["code"] == "CART_CHANGED"
        _, p = await call("preview_order")
        edit(Dish, "D0001", price=99900)
        assert (await call("place_order", confirmation_id=p["confirmation_id"]))[1]["code"] == "CART_CHANGED"


async def test_ten_simultaneous_placements_make_one_order(mcp, token):
    async with mcp(token()) as call:
        cid = await ready(call)
        res = await asyncio.gather(*(call("place_order", confirmation_id=cid) for _ in range(10)))
        assert sum(ok for ok, _ in res) == 1
        assert {r["code"] for ok, r in res if not ok} == {"CONFIRMATION_USED"}
        assert len((await call("track_order"))[1]["recent_orders"]) == 1


async def test_above_2000_needs_a_second_confirmation(mcp, token):
    async with mcp(token(budget=5000)) as call:
        ok, p = (await call("add_to_cart", dish_id="D0001", quantity=6)) and await call("preview_order")
        assert ok and p["total"] == 2058 and p["needs_second_confirmation"]
        ok, r = await call("place_order", confirmation_id=p["confirmation_id"])
        assert ok and r["result"] == "second_confirmation_required" and r["order"] is None
        assert (await call("track_order"))[1]["order"] is None
        assert (await call("place_order", confirmation_id=p["confirmation_id"]))[1]["code"] == "CONFIRMATION_USED"
        second = r["confirmation_id"]
        await call("add_to_cart", dish_id="D0001")  # the second id is tied to the cart as well
        assert (await call("place_order", confirmation_id=second))[1]["code"] == "CART_CHANGED"
        _, p = await call("preview_order")
        _, r = await call("place_order", confirmation_id=p["confirmation_id"])
        ok, r = await call("place_order", confirmation_id=r["confirmation_id"])
        assert ok and r["result"] == "placed"


async def test_exactly_2000_needs_one_yes(mcp, token, edit):
    edit(Dish, "D0001", price=200000)
    async with mcp(token(budget=5000)) as call:
        assert (await call("place_order", confirmation_id=await ready(call)))[1]["result"] == "placed"


async def test_budgets(mcp, token):
    async with mcp(token(budget=300)) as call:  # above the usual budget: allowed, but only after a second yes
        await call("add_to_cart", dish_id="D0001")
        _, p = await call("preview_order")
        assert p["over_default_budget"]
        assert (await call("place_order", confirmation_id=p["confirmation_id"]))[1]["result"] == "second_confirmation_required"
        ok, e = await call("preview_order", max_total=300)  # a limit stated for this order is absolute
        assert not ok and e["code"] == "OVER_BUDGET" and e["details"]["over_by"] == 43
        assert (await call("preview_order", max_eta_minutes=5))[1]["code"] == "TOO_SLOW"


async def test_users_are_isolated(mcp, token, http):
    ta, tb = token(), token()
    async with mcp(ta) as a, mcp(tb) as b:
        _, r = await a("place_order", confirmation_id=await ready(a))
        oid = r["order"]["order_id"]
        await a("add_to_cart", dish_id="D0005")
        assert (await b("view_cart"))[1]["items"] == []
        for tool in ("track_order", "cancel_order"):
            assert (await b(tool, order_id=oid))[1]["code"] == "ORDER_NOT_FOUND"
        assert http.get(f"/api/orders/{oid}/events", headers={"Authorization": f"Bearer {tb}"}).status_code == 404


async def test_lifecycle_and_cancel(mcp, token):
    async with mcp(token()) as call:
        async def order():
            return (await call("place_order", confirmation_id=await ready(call)))[1]["order"]["order_id"]
        first = await order()
        ok, o = await call("cancel_order", order_id=first)
        assert ok and o["status"] == "CANCELLED"
        second = await order()
        with Session.begin() as s:  # let a minute pass
            o = s.get(Order, second)
            o.placed_at = o.history[0].at = now() - timedelta(seconds=60)
        _, t = await call("track_order", order_id=second)
        assert t["order"]["status"] == "PREPARING" and [h["status"] for h in t["order"]["history"]] == ["PLACED", "ACCEPTED", "PREPARING"]
        assert (await call("cancel_order", order_id=second))[1]["code"] == "CANNOT_CANCEL"
        assert (await call("track_order", order_id=first))[1]["order"]["status"] == "CANCELLED"


def test_stored_confirmation_matches_owner():
    with Session() as s:
        for o in s.query(Order):
            c = s.get(Confirmation, o.confirmation_id)
            assert c.user_id == o.user_id and c.consumed_at and s.get(Cart, o.user_id)
