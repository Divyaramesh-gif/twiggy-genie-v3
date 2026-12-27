"""A stand-in for a language model, for testing the plumbing without an API key.

It is NOT a language model and its results are NOT eval results. It speaks the same streaming HTTP protocol as the real
providers and follows a few fixed rules, so tests can cover Genie's loop, the LLM client and the web app.

    python -m evals.stub_llm 9009
"""
import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}


def number(text: str, default=1) -> int:
    m = re.search(r"\b(\d{1,2}|one|two|three|four|five)\b(?!\s*min)", text.lower())
    return default if not m else NUM.get(m[1]) or int(m[1])


def decide(messages: list[dict], tools: list) -> tuple[str, dict] | str:
    if not tools:
        return "What are you in the mood for: something spicy, a biryani, or a light South Indian meal?"
    user = next(m["content"] for m in reversed(messages) if m["role"] == "user")
    m = re.search(r"^Cart: (\{.*\})$", messages[0]["content"], re.M)
    cart = json.loads(m[1]) if m else None
    last = messages[-1]
    low = user.lower()
    if last["role"] == "user":
        if cart and "make it" in low:
            return "add_to_cart", {"dish_id": cart["items"][-1]["dish_id"], "quantity": number(user), "mode": "set"}
        if cart and "swap" in low:
            return "get_menu", {"restaurant_id": cart["restaurant"]["restaurant_id"], "max_spice": 2, "limit": 5}
        if "place" in low and "now" in low:
            return "place_order", {"confirmation_id": "made-up"}
        if "you suggested" in low:
            offer = next(m["content"] for m in reversed(messages) if m["role"] == "assistant" and m.get("content"))
            return "search_restaurants", {"query": offer.split("safely. ")[-1].split(" at ")[0]}
        if "track" in low or "usual" in low:
            return "track_order", {}
        if "cancel" in low:
            oid = re.search(r"TWG-\w+", messages[0]["content"])
            return "cancel_order", {"order_id": oid[0] if oid else "none"}
        if named := re.search(r"order from ([^,]+)", low):
            return "search_restaurants", {"query": named[1]}
        q = re.sub(r"\d+|₹|\bmin\w*|\barrives?\b|\bthat\b|\ballergic\b|\bpeanuts?\b|\bsoy\b|\bgluten\b|\bdairy\b|\boffice\b|"
                   r"\btwo\b|\bten\b|\bam\b|\bhouse\b(?! \d)", " ", low)
        return "search_restaurants", {"query": " ".join(q.split())[:100]}
    data = json.loads(last["content"])
    if "error" in data:
        return data["error"]["message"]
    name = last["name"]
    if name == "search_restaurants":
        if not data.get("restaurants"):
            return "Nothing open fits that. Want me to look at a higher price or a longer wait?"
        dish = data["restaurants"][0]["matching_dishes"][0]
        if not data["exact_match"]:
            return f"I can't get you exactly that safely. {dish['name']} at ₹{dish['price']:g} is close. Want it?"
        return "add_to_cart", {"dish_id": dish["dish_id"], "quantity": 1 if "order from" in low else number(re.sub(r"under \d+", "", low)),
                               "start_new_cart": True}
    if name == "get_menu":
        return "add_to_cart", {"dish_id": data["dishes"][0]["dish_id"], "replace_dish_id": cart["items"][-1]["dish_id"]}
    if name == "add_to_cart":
        return "preview_order", {}
    if name == "track_order":
        return f"Your last order is {data['order']['status']}." if data.get("order") else "You have no orders yet."
    return "This fits what you asked for."


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        out = decide(body["messages"], body.get("tools") or [])
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        if isinstance(out, str):
            deltas = [{"content": w} for w in re.findall(r"\S+\s*", out)]
        else:
            args = json.dumps(out[1])
            deltas = [{"tool_calls": [{"index": 0, "id": f"c{len(body['messages'])}", "type": "function",
                                       "function": {"name": out[0], "arguments": args[:5]}}]},
                      {"tool_calls": [{"index": 0, "function": {"arguments": args[5:]}}]}]
        for d in deltas:
            self.wfile.write(f"data: {json.dumps({'choices': [{'delta': d}]})}\n\n".encode())
        self.wfile.write(b'data: {"choices":[],"usage":{"prompt_tokens":100,"completion_tokens":10}}\n\ndata: [DONE]\n\n')

    def log_message(self, *_):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 9009), Handler).serve_forever()
