"""Check the setup and say how to fix what's wrong.

    python -m app.check

Reads .env, then tests the database, the MCP tools and the AI model, in that order. Your key is never printed.
"""
import asyncio
import logging
import os
import secrets
import sys

from .envfile import ROOT

OK, BAD = "[ ok ]", "[FAIL]"


def main() -> int:
    from . import envfile
    from .agent.llm import providers_from_env
    if "--has-key" in sys.argv:
        return 0 if providers_from_env() else 1
    if "--save-key" in sys.argv:  # start.py sends the key on standard input, so it never appears in a command line
        new = {"LLM_API_KEY": envfile.clean(sys.stdin.read())}
        if not envfile.clean(envfile.read().get("JWT_SECRET")):
            new["JWT_SECRET"] = secrets.token_hex(32)  # keeps people logged in after a restart
        envfile.save(new)
        return 0
    envfile.load()
    logging.disable(logging.ERROR)  # only the results below matter here
    if not os.environ.get("JWT_SECRET"):
        os.environ["JWT_SECRET"] = secrets.token_hex(32)
        print("[note] JWT_SECRET is empty, so everyone is logged out each time the server restarts.")
    if not (ROOT / "web/dist/index.html").exists():
        print(f"{BAD} The web app isn't built. Run: cd web, npm ci, npm run build")
    try:
        return asyncio.run(run())
    except Exception as e:
        print(f"{BAD} {type(e).__name__}: {e}")
        return 1


async def run() -> int:
    from . import commerce, envfile, ingest
    from .agent.llm import LLM, LLMError
    from .agent.mcp_tools import connect
    from .db import Cart, Session, User
    from .mcp_server import mcp
    from .security import make_token

    got = ingest.load()
    print(f"{OK} Database: {got['restaurants']} restaurants, {got['dishes']} dishes")
    with Session.begin() as db:
        u = User(email=f"check-{secrets.token_hex(6)}@eval.invalid", name="Setup check")
        commerce.set_profile(db, u, diet="veg", allergens=[], budget=500, city="Bengaluru")
        db.add(u)
        db.flush()
        db.add(Cart(user_id=u.id))
        uid = u.id
    async with mcp.session_manager.run():
        async with connect(make_token(uid)) as tools:
            good, res = await tools.call("search_restaurants", {"query": "paneer"})
            specs = tools.specs
    print(f"{OK if good else BAD} MCP tools: {len(specs)} tools, test search found {res.get('total')} restaurants")

    llm = LLM()
    if not llm.providers:
        print(f"{BAD} AI model: {envfile.why_no_key()}")
        return 1
    failed, refused = 0, False
    for p in llm.providers:
        try:
            ask = [{"role": "user", "content": "Search for paneer dishes using the tool."}]
            async for ev in LLM([p]).stream(ask, specs):
                if ev[0] == "done":
                    used = "and can call tools" if ev[1].get("tool_calls") else "but did not call a tool in this test"
                    print(f"{OK} AI model {p.model}: answers {used}")
        except LLMError as e:
            failed += 1
            refused |= "rejected the API key" in str(e)
            print(f"{BAD} AI model {p.model}: {e}")
    ready = good and failed < len(llm.providers)
    print("\nReady. Start the server." if ready else "\nFix the lines marked FAIL, then run this again.")
    return 0 if ready else 2 if refused else 1


if __name__ == "__main__":
    sys.exit(main())
