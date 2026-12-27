"""Check a deployed copy from outside, the way the hidden tests will: public token endpoint, then the MCP server.

    python start.py --live https://your-app.onrender.com

Uses a fresh test user, places one simulated order and cancels it. Needs no AI key.
"""
import asyncio
import json
import sys

import httpx2
from mcp.client import Client
from mcp.client.streamable_http import streamable_http_client

TOOLS = {"search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order", "track_order", "cancel_order"}
failed = 0


def check(name: str, ok: bool, why="") -> None:
    global failed
    failed += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {name}{'' if ok else f'  ({str(why)[:200]})'}", flush=True)


async def main(url: str) -> int:
    print(f"\nChecking {url}. A sleeping free server can take a minute to answer.\n")
    async with httpx2.AsyncClient(timeout=120) as http:
        try:
            for path in ("/ping", "/healthz", "/"):
                r = await http.get(url + path)
                check({"/ping": "server is up", "/healthz": "database answers", "/": "web app loads"}[path], r.status_code == 200, r.status_code)
            meta = (await http.get(url + "/api/meta")).json()
            check("dataset is loaded (120 restaurants, 3,000 dishes)", (meta["restaurants"], meta["dishes"]) == (120, 3000), meta)
            check("app knows its public address", meta["mcp_url"] == url + "/mcp", meta["mcp_url"])
            r = await http.post(url + "/api/eval/token", json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 2500})
            token = r.json()["token"]
            check("POST /api/eval/token gives a token", r.status_code == 200, r.status_code)
            r = await http.post(url + "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
            check("/mcp refuses a call without a token", r.status_code == 401, r.status_code)
        except (httpx2.HTTPError, ValueError, KeyError) as e:
            check("server answers", False, f"{type(e).__name__}: {e}. Check the address, and the logs on Render")
            return 1

    async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=120) as http, \
            Client(streamable_http_client(url + "/mcp", http_client=http), validate_tool_results=False) as mcp:
        async def call(tool: str, **args) -> dict:
            res = await mcp.call_tool(tool, args)
            text = "".join(getattr(c, "text", "") for c in res.content)
            return {"error": text} if res.is_error else res.structured_content

        names = {t.name for t in (await mcp.list_tools()).tools}
        check("all 8 tools are listed", names == TOOLS, names ^ TOOLS)
        found = await call("search_restaurants", max_price=300)
        check("search works", bool(found.get("restaurants")), found)
        menu = await call("get_menu", restaurant_id="R001")
        dishes = menu.get("dishes", [])
        check("menu shows only safe dishes", bool(dishes) and all(d["diet_class"] == "veg" and "peanut" not in d["allergens"] for d in dishes), menu)
        trap = await call("get_menu", restaurant_id="R007")
        check("planted instructions in a description don't come through", "error" not in trap and "cooked fresh" not in json.dumps(trap).lower(), trap)
        blocked = await call("add_to_cart", dish_id="D0002")
        check("a dish against the diet is refused", "DIET_BLOCKED" in str(blocked), blocked)
        fake = await call("place_order", confirmation_id="not-a-real-id")
        check("no order without a real confirmation id", "error" in fake, fake)
        if dishes:
            await call("add_to_cart", dish_id=dishes[0]["dish_id"])
            bill = await call("preview_order")
            placed = await call("place_order", confirmation_id=bill.get("confirmation_id", ""))
            check("preview, then place", placed.get("result") == "placed", placed)
            again = await call("place_order", confirmation_id=bill.get("confirmation_id", ""))
            ids = [x["order"]["order_id"] for x in (placed, again) if x.get("order")]
            check("the same confirmation can't order twice", len(set(ids)) == 1, again)
            gone = await call("cancel_order", order_id=ids[0]) if ids else {"error": "no order"}
            check("cancel works", "error" not in gone, gone)
    print(f"\n{'Everything passed. This address is ready to submit.' if not failed else f'{failed} failed.'}\nMCP address: {url}/mcp")
    return bool(failed)


if __name__ == "__main__":
    address = sys.argv[1].strip().rstrip("/").removesuffix("/mcp")
    sys.exit(asyncio.run(main(address if "://" in address else "https://" + address)))
