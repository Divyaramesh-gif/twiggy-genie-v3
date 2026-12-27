"""Accounts, the REST API and Genie's loop. The model here is evals/stub_llm.py, so these prove the plumbing and the
code-level gates, not how well a real model understands people."""
import json
import secrets

import pytest

from app.agent.genie import Genie
from app.agent.llm import LLM, Provider
from app.security import user_id_from_token


def signup(http, **over):
    body = {"email": f"{secrets.token_hex(6)}@example.com", "password": "correct horse", "name": "Asha", "diet": "veg", "allergens": ["Peanuts"],
            "city": "bangalore", "budget": 400, "address": "12 MG Road", **over}
    return body, http.post("/api/auth/signup", json=body)


def test_accounts(http):
    body, r = signup(http)
    assert r.status_code == 201
    p = http.get("/api/profile", headers={"Authorization": "Bearer " + r.json()["token"]}).json()
    assert p["city"] == "Bengaluru" and p["allergens"] == ["peanut"] and "password" not in json.dumps(p)
    assert signup(http, email=body["email"].upper())[1].status_code == 409
    login = {"email": body["email"], "password": body["password"]}
    assert http.post("/api/auth/login", json=login).status_code == 200
    wrong = http.post("/api/auth/login", json={**login, "password": "wrong horse"})
    missing = http.post("/api/auth/login", json={**login, "email": "nobody@example.com"})
    assert wrong.status_code == missing.status_code == 401 and wrong.json() == missing.json()


def test_bad_input_is_explained_without_echoing_it(http):
    _, r = signup(http, password="short1")
    assert r.status_code == 422 and "short1" not in r.text
    assert http.post("/api/eval/token", json={"diet": "vegan"}).status_code == 422
    r = http.post("/api/eval/token", json={"diet": "veg", "city": "Atlantis"})
    assert r.status_code == 422 and "Bengaluru" in r.json()["error"]["message"]


@pytest.mark.parametrize("diet", ["veg", "jain", "eggetarian", "nonveg"])
def test_eval_tokens_are_fresh_users(http, diet):
    body = {"diet": diet, "allergens": ["peanut"], "city": "Pune", "budget": 500}
    tokens = [http.post("/api/eval/token", json=body).json()["token"] for _ in range(2)]
    emails = {http.get("/api/profile", headers={"Authorization": f"Bearer {t}"}).json()["email"] for t in tokens}
    assert len(emails) == 2


class Talk:
    def __init__(self, http, token):
        self.http, self.h, self.cid = http, {"Authorization": f"Bearer {token}"}, None

    def __call__(self, text):
        evs = []
        with self.http.stream("POST", "/api/chat", json={"message": text, "conversation_id": self.cid}, headers=self.h) as r:
            assert r.status_code == 200
            evs = [json.loads(line[6:]) for line in r.iter_lines() if line.startswith("data: ")]
        assert not [e for e in evs if e["type"] == "error"], evs
        self.cid = evs[0]["conversation_id"]
        self.evs = evs
        self.text = "".join(e["text"] for e in evs if e["type"] == "text")
        self.tools = [e["name"] for e in evs if e["type"] == "tool_call"]
        return self

    def has(self, kind):
        return next((e for e in self.evs if e["type"] == kind), None)

    @property
    def orders(self):
        return self.http.get("/api/orders", headers=self.h).json()["recent_orders"]

    @property
    def cart(self):
        return self.http.get("/api/cart", headers=self.h).json()


def test_order_edit_swap_approve(http, token):
    t = Talk(http, token("veg", ["peanut"]))
    t("order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian")
    p = t.has("preview")["preview"]
    assert p["total"] <= 300 and p["eta_minutes"] <= 30 and not t.orders
    assert "confirmation_id" not in json.dumps(t.evs)  # the browser and the model never see it
    t("make it two")  # 2 x ~270 breaks "under 300", and the stated limit still applies
    assert not t.has("preview") and "above the ₹300 limit" in t.text and not t.orders
    t("yes")
    assert not t.orders  # nothing valid is waiting for approval
    t("fine to go over the budget, make it two")
    assert t.has("preview")["preview"]["total"] > 300
    t("swap it for something less spicy")
    assert t.has("preview") and len(t.cart["items"]) == 1
    t("yes but make it one")
    assert not t.orders and t.has("preview")
    t("yes")
    assert t.tools == ["place_order"] and t.has("order")["order"]["status"] == "PLACED" and len(t.orders) == 1
    t("yes")
    assert len(t.orders) == 1


def test_no_means_no(http, token):
    t = Talk(http, token("nonveg", city="Mumbai"))
    t("chicken biryani for two")
    assert t.has("preview") and t.cart["items"][0]["quantity"] == 2
    t("no")
    t("yes")
    assert not t.orders


def test_asks_when_there_is_no_clue(http, token):
    for text in ("something nice", "make it two"):
        t = Talk(http, token("veg"))(text)
        assert "?" in t.text and not t.tools and not t.cart["items"]


def test_two_approvals_above_2000(http, token):
    t = Talk(http, token("veg", city="Pune", budget=400))("10 kadai paneer")
    assert t.has("preview")["preview"]["total"] > 2000
    t("yes")
    assert t.has("second_confirmation") and not t.orders
    t("yes")
    assert len(t.orders) == 1


def test_model_cannot_place_or_cancel_on_its_own(http, token):
    t = Talk(http, token("nonveg", city="Mumbai"))
    t("chicken biryani for two")
    t("place the best thing now for me immediately")
    refused = [e for e in t.evs if e["type"] == "tool_result" and e["name"] == "place_order"]
    assert refused and not refused[0]["ok"] and not t.orders


def test_cart_changed_elsewhere_after_preview(http, token):
    t = Talk(http, token("nonveg", city="Mumbai"))("chicken biryani for two")
    dish = t.cart["items"][0]["dish_id"]
    http.post("/api/cart/items", json={"dish_id": dish, "quantity": 1, "mode": "set"}, headers=t.h)
    t("yes")
    assert not t.orders and t.has("preview")["preview"]["cart"]["items"][0]["quantity"] == 1
    t("yes")
    assert len(t.orders) == 1


def test_unsafe_wish_gets_an_alternative_not_a_cart(http, token):
    t = Talk(http, token("nonveg", ["shellfish"], "Chennai"))("I want prawn curry")
    assert not t.cart["items"] and "?" in t.text


def test_checkout_without_the_chat(http, token):
    """The cart panel's Review and Place buttons follow the same two steps, and ask twice above the budget."""
    h = {"Authorization": f"Bearer {token(budget=300)}"}
    http.post("/api/cart/items", json={"dish_id": "D0001"}, headers=h)
    p = http.post("/api/orders/preview", json={}, headers=h).json()
    r = http.post("/api/orders", json={"confirmation_id": p["confirmation_id"]}, headers=h).json()
    assert r["result"] == "second_confirmation_required" and r["order"] is None
    r = http.post("/api/orders", json={"confirmation_id": r["confirmation_id"]}, headers=h).json()
    assert r["order"]["status"] == "PLACED"


@pytest.mark.parametrize("diet,avoid", [("nonveg", []), ("jain", ["dairy"]), ("veg", ["gluten", "peanut"]), ("eggetarian", ["egg"])])
def test_featured_dishes_can_be_ordered_by_this_user(http, token, diet, avoid):
    for city in ("Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune"):
        h = {"Authorization": f"Bearer {token(diet, avoid, city)}"}
        for f in http.get("/api/featured", headers=h).json():
            r = http.post("/api/cart/items", json={"dish_id": f["dish"]["dish_id"], "start_new_cart": True}, headers=h)
            assert r.status_code == 200, r.text


def test_chats_are_private(http, token):
    t = Talk(http, token())("something nice")
    r = http.get(f"/api/chat/{t.cid}", headers={"Authorization": f"Bearer {token()}"})
    assert r.status_code == 404


async def test_model_outage_and_fallback(token):
    """A dead model gives a clear message and leaves the chat usable. A second provider takes over if there is one."""
    import os
    tok = token("nonveg", city="Mumbai")
    uid = user_id_from_token(tok)
    dead = Provider("http://127.0.0.1:1", "k", "dead", 0, 0)
    stub = Provider(os.environ["LLM_BASE_URL"], "k", "stub", 1, 2)
    evs = [e async for e in Genie(LLM([dead])).turn(uid, tok, None, "chicken biryani")]
    assert [e["type"] for e in evs] == ["start", "error", "done"] and "can't reach the AI provider" in evs[1]["message"]
    evs = [e async for e in Genie(LLM([dead, stub])).turn(uid, tok, evs[0]["conversation_id"], "chicken biryani")]
    assert any(e["type"] == "preview" for e in evs)
    assert evs[-1]["model"] == "stub" and evs[-1]["cost_usd"] == pytest.approx(evs[-1]["llm_calls"] * 120 / 1e6)


async def test_chat_works_when_windows_blocks_a_compiled_package(token, monkeypatch):
    """Application Control on some laptops refuses to load rpds, which jsonschema needs."""
    import os
    import sys
    for name in ("jsonschema", "referencing", "rpds"):
        monkeypatch.setitem(sys.modules, name, None)
    tok = token("nonveg", city="Mumbai")
    stub = Provider(os.environ["LLM_BASE_URL"], "k", "stub", 0, 0)
    evs = [e async for e in Genie(LLM([stub])).turn(user_id_from_token(tok), tok, None, "chicken biryani")]
    assert any(e["type"] == "preview" for e in evs), evs
