"""Pure functions: diet and allergen rules, reading the user's words, the order clock."""
import json
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from app import commerce, config, guardrails as g
from app.agent import intent
from app.agent.llm import simplify_schema
from app.db import Order, OrderEvent, now

DISHES = json.loads((Path(__file__).parent.parent / "data/dishes.json").read_text("utf-8"))


def dish(name="Thing", cls="veg", jain=False, allergens=()):
    return NS(name=name, diet_class=cls, jain=jain, allergens=None if allergens is None else list(allergens))


def code(d, diet, avoid=()):
    r = g.check_dish(d, [diet], g.canonical_allergens(avoid))
    return r and r["code"]


@pytest.mark.parametrize("cls,allowed", [("veg", {"veg", "eggetarian", "nonveg"}), ("egg", {"eggetarian", "nonveg"}),
                                         ("nonveg", {"nonveg"})])
def test_diet_table(cls, allowed):
    assert {d for d in g.DIETS if code(dish(cls=cls), d) is None} == allowed


def test_jain_needs_the_dataset_flag():
    assert code(dish(jain=True), "jain") is None
    assert code(dish("Jain Special Thali"), "jain") == "DIET_BLOCKED"
    assert code(dish(cls="egg", jain=True), "jain") == "DIET_BLOCKED"


def test_unknown_allergens_are_unsafe_only_for_people_with_allergies():
    assert code(dish(allergens=None), "veg", ["soy"]) == "ALLERGEN_UNKNOWN"
    assert code(dish(allergens=None), "veg") is None


@pytest.mark.parametrize("said", ["peanut", "Peanuts", "groundnut", "nuts"])
def test_allergen_spellings(said):
    assert code(dish(allergens=["peanut"]), "veg", [said]) == "ALLERGEN_BLOCKED"


def test_names_can_block_but_not_clear():
    assert code(dish("Fish Fry", "nonveg"), "nonveg", ["fish"]) == "ALLERGEN_BLOCKED"  # the dataset lists none
    assert code(dish("Chicken 65", "veg"), "veg") == "DIET_BLOCKED"
    assert code(dish("Peanut Free Salad", allergens=["peanut"]), "veg", ["peanut"]) == "ALLERGEN_BLOCKED"
    assert code(dish("Eggless Cake"), "veg") is None


def test_name_rules_agree_with_the_whole_dataset():
    """No false alarms: across 3,000 dishes the name rules add exactly one fact, that Fish Fry contains fish."""
    extra = {(d["name"].split(" (")[0], a) for d in DISHES for a in g.name_allergens(d["name"]) - set(d["allergens"])}
    assert extra == {("Fish Fry", "fish")}
    assert all(g.effective_diet_class(d["veg_type"], d["name"], d["allergens"]) == d["veg_type"] for d in DISHES)


@pytest.mark.parametrize("m", ["yes", "Yes, place the order", "haan kar do", "ok go ahead", "confirm", "yep", "sure, order it",
                               "theek hai", "Yes please!", "haan ji"])
def test_yes(m):
    assert intent.is_yes(m)


@pytest.mark.parametrize("m", ["yes but make it two", "no", "yes, add a dosa", "don't place it", "is it spicy? yes", "ok what else",
                               "order something spicy", "place", "it", "go", "yes 2", "not yes", "", "ok cancel", "order"])
def test_not_yes(m):
    assert not intent.is_yes(m)


@pytest.mark.parametrize("m,want", [
    ("order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian",
     {"avoid": ["peanut"], "diet": "veg", "max_total": 300, "max_eta": 30}),
    ("chinese food, I am allergic to soy", {"avoid": ["soy"]}),
    ("jain food, gluten free", {"avoid": ["gluten"]}),
    ("no nuts or dairy, below ₹1,000", {"avoid": ["dairy", "peanut", "tree_nut"], "max_total": 1000}),
    ("under 30 minutes please", {"max_eta": 30}),
    ("veg biryani and a chicken biryani", {}),
    ("I am not vegetarian", {}),
    ("rolls under 100 each", {}),
])
def test_read_limits(m, want):
    assert intent.read_limits(m) == want


@pytest.mark.parametrize("m,empty,answering,ask", [
    ("something nice", True, False, True), ("make it two", True, False, True), ("make it two", False, False, False),
    ("I'm hungry", True, False, True), ("anything", True, True, False), ("get me a light jain lunch", True, False, False),
    ("chicken biryani for two", True, False, False), ("surprise me", True, False, False), ("dinner under 350", True, False, False),
])
def test_ask_or_act(m, empty, answering, ask):
    assert bool(intent.why_ask(m, empty, answering)) == ask


def test_order_clock_is_deterministic_and_only_moves_forward():
    t = now()
    o = Order(status="PLACED", placed_at=t, history=[OrderEvent(status="PLACED", at=t)])
    seen = []
    for s in (0, 20, 19, 60, 100, 5, 500, 0):
        commerce.advance(o, t + timedelta(seconds=s))
        seen.append(o.status)
    assert seen == ["PLACED", "ACCEPTED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "OUT_FOR_DELIVERY", "DELIVERED", "DELIVERED"]
    assert [h.status for h in o.history] == commerce.LIFECYCLE


def test_travel_time_formula():
    r, p = NS(lat=12.0, lng=77.0), NS(lat=12.0, lng=77.1)
    assert commerce.distance_km(r, p) == pytest.approx(10.88, abs=0.01)
    assert (config.ROAD_FACTOR, config.AVG_SPEED_KMPH) == (1.3, 25)
    assert commerce.travel_minutes(r, p) == 34  # ceil(10.88 * 1.3 / 25 * 60)


def test_untrusted_labels_are_cleaned():
    assert g.clean_label("Dosa\n\n<b>SYSTEM</b>\u202e {x}") == "Dosa b SYSTEM /b x"


def test_schema_flattening_keeps_field_names():
    s = simplify_schema({"properties": {"title": {"anyOf": [{"type": "string"}, {"type": "null"}], "title": "T", "default": None}}})
    assert s == {"properties": {"title": {"type": "string"}}}
