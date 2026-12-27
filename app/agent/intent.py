"""Small deterministic readers of the user's own words. They back up the model on things that must not be missed."""
import re

from ..guardrails import _BROAD, _CANON, canonical_allergens

_YES = set("yes y yep yeah yup sure ok okay confirm confirmed haan han haa ji done perfect proceed approve approved "
           "order place book go".split())
_YES_PHRASES = re.compile(r"\b(go ahead|place (?:it|the order|order|my order)|order it|do it|kar ?do|kardo|theek hai|"
                          r"thik hai|book it|sounds good|looks good|that works)\b")
_FILLER = set("please pls it the my this that order now thanks thank you haan ji yes ok okay go ahead do again for me "
              "good great to i want confirm place is all right alright karo kar do hai bhai sir by placing both "
              "looks sounds works theek thik book and sure".split())
_NO = set("no nope nah nahi nahin mat cancel stop dont don't wait not later never".split())


def _tokens(msg: str) -> list[str]:
    return re.findall(r"[a-z']+|\d+", msg.lower().replace("’", "'"))


def is_yes(msg: str) -> bool:
    """A clear approval and nothing else. 'yes but make it two' or 'yes, add a coke' is an edit, not a yes."""
    t = _tokens(msg)
    if not t or len(t) > 12 or "?" in msg or any(w in _NO for w in t):
        return False
    said = any(w in _YES - {"order", "place", "book", "go", "ji", "done"} for w in t) or \
        bool(_YES_PHRASES.search(" ".join(t)))
    return said and all(w in _YES or w in _FILLER for w in t)


def is_no(msg: str) -> bool:
    t = _tokens(msg)
    return 0 < len(t) <= 5 and any(w in _NO for w in t) and all(w in _NO or w in _FILLER for w in t)


_ALLERGEN_WORD = "|".join(sorted((re.escape(w).replace("_", "[ -]?") for w in {*_CANON, *_BROAD}), key=len, reverse=True))
_LIST = rf"((?:(?:{_ALLERGEN_WORD})(?:\s*(?:,|and|or|&|/)\s*)?)+)"
_AVOID = [rf"\b(?:no|without|avoid|avoiding|minus|allergic to|allergy to|intolerant to|can'?t (?:eat|have))\s+(?:any\s+)?{_LIST}",
          rf"\b({_ALLERGEN_WORD})[ -]?(?:free|allergy|allergic|intolerant)\b"]


def read_limits(msg: str) -> dict:
    """Limits stated in this message: avoid (allergens), diet, max_total, max_eta, lift_budget."""
    m = msg.lower().replace("’", "'").replace(",000", "000")
    out: dict = {}
    avoid = [w.replace("-", "_").replace(" ", "_") for pat in _AVOID for hit in re.findall(pat, m)
             for w in re.findall(rf"\b(?:{_ALLERGEN_WORD})\b", hit)]
    if avoid:
        out["avoid"] = canonical_allergens(avoid)
    if d := re.search(r"\b(?:i'?m|i am|we are|we're|main)\s+(?:a\s+|pure\s+|strictly\s+|strict\s+)*"
                      r"(vegetarian|veg|jain|eggetarian)\b", m):
        out["diet"] = {"vegetarian": "veg"}.get(d[1], d[1])
    if b := re.search(r"\b(?:under|below|within|less than|max(?:imum)?|up ?to|not more than|budget (?:is|of)?)\s*"
                      r"(?:₹|rs\.?|inr)?\s*(\d{2,6})\b(?!\s*(?:min|m\b|hour|each|per|km))", m):
        out["max_total"] = int(b[1])
    if e := re.search(r"\b(?:in|within|under|less than)\s+(\d{1,3})\s*(?:min|mins|minutes)\b", m):
        out["max_eta"] = int(e[1])
    if re.search(r"\b(?:fine|ok|okay|happy) (?:to go |going |with )?(?:over|above|more)|no (?:budget|limit)|"
                 r"(?:ignore|forget|raise|increase) (?:the |my )?(?:budget|limit)", m):
        out["lift_budget"] = True
    return out


_POINTS_BACK = re.compile(r"\b(make it|make them|swap|replace|remove (?:it|that|the)|change it|same again|one more of|"
                          r"double it|isko|usko)\b", re.I)
# words that carry no clue about what to eat
_VAGUE = set("a an the i me my we us you can could would will want need get give order find show have eat eating food foods "
             "something anything some nice good great tasty yummy delicious best hungry starving lunch dinner breakfast "
             "snack meal please pls to for now today tonight hi hello hey there im i'm am is feeling like kuch khana "
             "chahiye bhook lagi hai mujhe accha acha of and so very really just".split())


def why_ask(msg: str, cart_empty: bool, answering: bool) -> str | None:
    """Ask or act? Ask only when acting would be a guess. Returns the reason to ask, or None to act.

    1. The message changes something ('make it two') but there is nothing to change.
    2. The message gives no clue at all ('something nice') and is not a reply to our own question.
    Anything with a dish, cuisine, spice, price, time or diet clue is enough to act on, because nothing is ordered
    before the preview is approved.
    """
    if answering:
        return None
    if cart_empty and _POINTS_BACK.search(msg):
        return "The user wants to change something, but the cart is empty. Ask what they would like to order."
    if cart_empty and not read_limits(msg) and all(w in _VAGUE for w in _tokens(msg)):
        return ("The request gives no clue about what they want. Ask one short question that offers two or three "
                "directions, for example by cuisine or how spicy.")
    return None
