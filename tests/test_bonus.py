"""Group orders and weather ideas."""
import pytest

from app import weather
from app.db import GroupLink, now


def auth(t):
    return {"Authorization": f"Bearer {t}"}


@pytest.fixture
def party(http, token):
    h = auth(token("veg", ["peanut"], budget=5000))
    assert http.post("/api/group", headers=h).status_code == 409  # nothing in the cart yet
    http.post("/api/cart/items", json={"dish_id": "D0005"}, headers=h)
    return h, http.post("/api/group", headers=h).json()["code"]


def test_friend_adds_a_dish_and_the_host_approves(http, party):
    h, code = party
    v = http.get(f"/api/group/{code}").json()
    dish = v["dishes"][0]
    preview = http.post("/api/orders/preview", json={}, headers=h).json()
    r = http.post(f"/api/group/{code}", json={"guest": "Ravi <b>", "dish_id": dish["dish_id"], "quantity": 2})
    assert r.status_code == 200 and r.json()["picks"] == [{"guest": "Ravi b", "dish": dish["name"], "quantity": 2}]
    # the bill the host saw before Ravi joined can no longer be used
    r = http.post("/api/orders", json={"confirmation_id": preview["confirmation_id"]}, headers=h)
    assert r.json()["error"]["code"] == "CART_CHANGED"
    p = http.post("/api/orders/preview", json={}, headers=h).json()
    assert http.post("/api/orders", json={"confirmation_id": p["confirmation_id"]}, headers=h).json()["result"] == "placed"
    assert http.get(f"/api/group/{code}").status_code == 404  # the link ends with the order
    assert http.get("/api/group", headers=h).json() == {"code": None, "expires_at": None, "picks": []}


def test_both_peoples_rules_apply_and_the_hosts_stay_private(http, party):
    _, code = party
    v = http.get(f"/api/group/{code}")
    assert all(d["diet_class"] == "veg" and "peanut" not in d["allergens"] for d in v.json()["dishes"])
    assert "city centre" not in v.text and "avoid" not in v.text and "budget" not in v.text and "@" not in v.text
    r = http.post(f"/api/group/{code}", json={"guest": "Ravi", "dish_id": "D0002"})  # not vegetarian
    assert r.status_code == 409 and r.json()["error"]["code"] == "NOT_ON_THIS_MENU" and "veg" not in r.text
    risky = next(d for d in v.json()["dishes"] if d["allergens"])
    avoid = risky["allergens"][0]
    r = http.post(f"/api/group/{code}", json={"guest": "Ravi", "dish_id": risky["dish_id"], "allergens": [avoid]})
    assert r.json()["error"]["code"] == "ALLERGEN_BLOCKED"
    safe = http.get(f"/api/group/{code}", params={"allergens": [avoid]}).json()["dishes"]
    assert all(avoid not in d["allergens"] for d in safe)


def test_link_limits(http, party, edit):
    h, code = party
    assert http.get("/api/group/guess").status_code == 404
    assert http.post(f"/api/group/{code}", json={"guest": "A", "dish_id": "D0150"}).status_code == 404  # another restaurant
    assert http.post(f"/api/group/{code}", json={"guest": "A", "dish_id": "D0005", "quantity": 11}).status_code == 422
    assert http.post("/api/group", headers=h).json()["code"] == code  # asking again gives the same link
    edit(GroupLink, code, expires_at=now())
    assert http.post(f"/api/group/{code}", json={"guest": "A", "dish_id": "D0005"}).status_code == 404


def test_host_can_close_the_link(http, party):
    h, code = party
    http.delete("/api/group", headers=h)
    assert http.get(f"/api/group/{code}").status_code == 404
    assert len(http.get("/api/cart", headers=h).json()["items"]) == 1


@pytest.mark.parametrize("temp,wet,word", [(24, True, "rain"), (36, False, "heat"), (12, False, "cold"), (25, False, None)])
def test_weather_ideas(temp, wet, word):
    got = weather.idea(temp, wet, "Pune")
    assert (got is None) if word is None else word in got["idea"]


def test_weather_never_breaks_the_page(monkeypatch):
    monkeypatch.setenv("WEATHER", "on")
    for reply in (weather.httpx.ConnectError("down"), {"odd": 1}, {"current": {"temperature_2m": 35.2, "weather_code": 0}}):
        def get(*_, reply=reply, **__):
            if isinstance(reply, Exception):
                raise reply
            return weather.httpx.Response(200, json=reply, request=weather.httpx.Request("GET", "http://x"))
        weather._cache.clear()
        monkeypatch.setattr(weather.httpx, "get", get)
        out = weather.suggestion("Pune", 18.5, 73.8)
        assert (out is None) == ("current" not in reply if isinstance(reply, dict) else True)


def test_ping_and_well_known(http):
    assert http.get("/ping").json() == {"ok": True}
    assert http.get("/.well-known/oauth-protected-resource").status_code == 404  # not the web page: clients probe this
