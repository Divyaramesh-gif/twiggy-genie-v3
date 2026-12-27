"""Diet and allergen rules. The only place they are decided.

Search, menu, add-to-cart, preview and placement all call `check_dish`, so a dish that is unsafe for a
user cannot get through one door after being stopped at another. No model output is consulted here.

Two sources are combined and the stricter one wins:
  1. the dataset's own fields (diet class, Jain flag, allergen list);
  2. words in the dish name, which catch rows whose label contradicts their name
     (the dataset lists no allergens for "Fish Fry"). Names can only block a dish, never clear it.
"""
import re

DIETS = ("veg", "jain", "eggetarian", "nonveg")

# canonical allergen -> spellings a user or the dataset may use
_SYNONYMS = {
    "peanut": "peanut peanuts groundnut groundnuts moongphali mungfali",
    "tree_nut": "tree_nut tree_nuts treenut treenuts cashew cashews almond almonds walnut walnuts "
                "pistachio pistachios kaju badam pista hazelnut hazelnuts",
    "dairy": "dairy milk lactose",
    "gluten": "gluten wheat maida",
    "egg": "egg eggs",
    "soy": "soy soya soybean soybeans",
    "fish": "fish",
    "shellfish": "shellfish crustacean crustaceans prawn prawns shrimp shrimps crab lobster",
    "sesame": "sesame til",
    "mustard": "mustard",
}
# a vague word covers every allergen it could mean
_BROAD = {"nut": ("peanut", "tree_nut"), "nuts": ("peanut", "tree_nut"), "seafood": ("fish", "shellfish")}
_CANON = {word: canon for canon, words in _SYNONYMS.items() for word in words.split()}

# words in a dish name that reveal an allergen
_NAME_ALLERGENS = {
    "peanut": r"peanuts?|groundnuts?|satay",
    "tree_nut": r"cashews?|kaju|almonds?|badam|pistachios?|pista|walnuts?|hazelnuts?",
    "dairy": r"paneer|cheese|cheesy|butter|makhani|malai|kheer|rabri|lassi|raita|curd|dahi|ghee|khoya|"
             r"milk|milkshake|kulfi|rasmalai|shrikhand",
    "egg": r"eggs?|omelettes?|omelets?|anda|bhurji",
    "fish": r"fish|machli|macher|salmon|tuna|pomfret|surmai",
    "shellfish": r"prawns?|shrimps?|crabs?|lobsters?|jhinga",
    "gluten": r"naan|roti|paratha|kulcha|bread|noodles?|pasta|pizza|burger|maida|bhatura|samosa",
    "soy": r"soya?|tofu",
    "sesame": r"sesame|til",
}
_MEAT = r"chicken|murgh?|mutton|lamb|gosht|keema|beef|pork|bacon|ham|pepperoni|salami|sausages?|fish|" \
        r"machli|macher|prawns?|shrimps?|crabs?|lobsters?|salmon|tuna|pomfret|surmai|jhinga|duck|turkey"
# phrases that contain a trigger word without the ingredient
_EXEMPT = re.compile(r"\b(egg[- ]?less|egg[- ]?free|nut[- ]?free|dairy[- ]?free|gluten[- ]?free|paneer bhurji|"
                     r"(?:mock|vegan|veg|soya?) (?:chicken|mutton|meat|keema|fish|ham|prawns?|sausages?)|"
                     r"(?:peanut|almond|cashew) butter|vegan (?:butter|cheese|paneer))\b", re.I)


def _name(name: str) -> str:
    def keep(m: re.Match) -> str:  # drop only what the phrase disproves
        p = m.group(0).lower()
        if p == "paneer bhurji":
            return "paneer"
        if p.endswith("butter") and not p.startswith("vegan"):
            return p.split()[0]
        return "soya" if p.startswith("soy") else " "
    return _EXEMPT.sub(keep, name)


def canonical_allergen(raw: str) -> str:
    key = re.sub(r"[\s\-]+", "_", str(raw).strip().lower())
    return _CANON.get(key) or _CANON.get(key.removesuffix("s")) or key


def canonical_allergens(raw) -> list[str]:
    out: set[str] = set()
    for a in raw or []:
        a = str(a).strip().lower()
        if a and a not in ("none", "nil", "na", "n/a"):
            out |= set(_BROAD.get(a, (canonical_allergen(a),)))
    return sorted(out)


def name_allergens(name: str) -> set[str]:
    n = _name(name)
    return {a for a, pat in _NAME_ALLERGENS.items() if re.search(rf"\b(?:{pat})\b", n, re.I)}


def effective_diet_class(diet_class: str, name: str, allergens: list | None) -> str:
    if diet_class == "nonveg" or re.search(rf"\b(?:{_MEAT})\b", _name(name), re.I):
        return "nonveg"
    if diet_class == "egg" or "egg" in name_allergens(name) or "egg" in (allergens or []):
        return "egg"
    return "veg"


def check_dish(dish, diets: list[str], allergens: list[str]) -> dict | None:
    """None if the dish is allowed; otherwise why it is blocked. Every diet in `diets` must be satisfied."""
    cls = effective_diet_class(dish.diet_class, dish.name, dish.allergens)
    for diet in diets:
        ok = {"nonveg": True,
              "eggetarian": cls in ("veg", "egg"),
              "veg": cls == "veg",
              "jain": cls == "veg" and dish.jain is True}.get(diet, False)  # unknown diet: block
        if not ok:
            return {"code": "DIET_BLOCKED", "message": f"{dish.name} is not suitable for a {diet} diet."}
    if allergens:
        if dish.allergens is None:
            return {"code": "ALLERGEN_UNKNOWN",
                    "message": f"{dish.name} has no allergen information, so it can't be ordered with an allergy set."}
        hit = sorted(set(allergens) & (set(dish.allergens) | name_allergens(dish.name)))
        # an allergen we have no synonyms for still blocks on a plain name match
        hit += [a for a in allergens if a not in hit and a not in _SYNONYMS
                and re.search(rf"\b{re.escape(a.replace('_', ' '))}", dish.name, re.I)]
        if hit:
            return {"code": "ALLERGEN_BLOCKED",
                    "message": f"{dish.name} contains {', '.join(h.replace('_', ' ') for h in hit)}, "
                               "which you need to avoid.", "allergens": hit}
    return None


def clean_label(text: str, limit: int = 80) -> str:
    """Names from the dataset are untrusted too: strip control characters and markup, cap the length."""
    text = re.sub(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff<>`{}\[\]]", " ", str(text or ""))
    return re.sub(r"\s+", " ", text).strip()[:limit]
