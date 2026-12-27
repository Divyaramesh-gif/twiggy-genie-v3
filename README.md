# Twiggy Genie

Order food from any AI assistant over MCP, or from Twiggy's own chat. Both use the same eight MCP tools and the same rules, which are enforced in code.

- **Commerce API**: restaurants, menus, carts, orders and an order simulator, seeded from the official dataset (120 restaurants, 3,000 dishes).
- **MCP server**: Streamable HTTP at `/mcp`, one bearer token per user, typed input and output schemas.
- **Genie**: a web app with a streaming chat, a visible tool trace, restaurant browsing, a live cart and live order tracking.
- **Extras**: voice in and out, Hinglish, group orders through a shared link, and suggestions for the time of day and the weather.

**Live app:** https://twiggy-genie-mq0y.onrender.com

**MCP endpoint:** https://twiggy-genie-mq0y.onrender.com/mcp

See also [ARCHITECTURE.md](ARCHITECTURE.md), [SECURITY.md](SECURITY.md) and [EVALUATION_MATRIX.md](EVALUATION_MATRIX.md).

## Test logins

| Email | Password |
|---|---|
| demo@example.com | TwiggyDemo2026 |

This is a shared demo account with no real data. You can also create your own account; no email check is needed. For MCP, get a token from `POST /api/eval/token` (see "Get a test token").

## Feature status

| Feature | Status |
|---|---|
| Sign-up, login, food profile | Working |
| Search, menus, cart, orders, tracking, cancel | Working |
| MCP server with 8 tools at `/mcp` | Working, checked on the live URL |
| Confirmation id, and a second yes above ₹2,000 or over budget | Working, enforced in code |
| Diet, allergen and prompt-injection guardrails | Working, covered by tests |
| Genie chat with streaming and a tool trace | Working |
| Evals | 40 of 40 intents, 8 of 8 injection cases |
| Group orders by link | Working |
| Hinglish and time-of-day suggestions | Working |
| Voice | Working in browsers that support speech, such as Chrome |
| Weather suggestions | Built, tested with simulated weather; shows only in rain, heat or cold |
| OAuth sign-in for MCP | Not built; clients use a bearer token |

## AI usage log

| Stage | AI used | What it did |
|---|---|---|
| Planning and code | Claude | Wrote most of the backend, MCP server, agent, web app and tests from the brief and my feedback |
| Design | Claude | Redesigned the interface after I rejected the first versions and shared references |
| Debugging | Claude | Fixed problems I found while running it on Windows, such as a blocked package and a missing API key |
| Evals | Claude, Gemini | Claude wrote the eval script; Gemini answered as Genie. My first run scored 0 of 40 because the app wasn't running, so the script now starts the app itself |
| Docs | Claude | Drafted the README, ARCHITECTURE and SECURITY files |
| Inside the app | Gemini 3.5 Flash-Lite, with 3.8 Flash as backup | Runs the Genie chat |

I ran the app and the evals, tested the chat, set up the database and deployed it.

## Run it

Needs Python 3.12+, and Node 22+ to build the web app.

```bash
python start.py
```

It installs the packages, builds the web app, asks for a free [Gemini API key](https://aistudio.google.com/apikey), checks everything and opens http://localhost:8000. Later runs start straight away. `python start.py --key` changes the key.

<details><summary>Or step by step</summary>

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cd web && npm ci && npm run build && cd ..
cp .env.example .env                                   # add JWT_SECRET and LLM_API_KEY
python -m app.check                                    # says how to fix whatever fails
uvicorn app.main:app --port 8000
```

</details>

The dataset loads on every start and is safe to repeat. SQLite is the default; set `DATABASE_URL` for Postgres.

## Get a test token

```bash
curl -X POST http://localhost:8000/api/eval/token -H "Content-Type: application/json" \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
# {"token": "..."}
```

Each call creates a new user. The token works for `/mcp` and for the REST API as `Authorization: Bearer <token>`. Signing up in the web app gives the same kind of token, under **Use in Claude**.

## Connect an MCP client

**MCP Inspector**

```bash
npx @modelcontextprotocol/inspector --cli http://localhost:8000/mcp --transport http \
  --header "Authorization: Bearer $TOKEN" --method tools/list
```

**Claude Desktop** (Settings, Developer, Edit config)

```json
{
  "mcpServers": {
    "twiggy": {
      "command": "npx",
      "args": ["-y", "mcp-remote", "https://YOUR-APP/mcp", "--header", "Authorization:${TWIGGY_AUTH}"],
      "env": { "TWIGGY_AUTH": "Bearer YOUR_TOKEN" }
    }
  }
}
```

**Cursor** (`.cursor/mcp.json`)

```json
{ "mcpServers": { "twiggy": { "url": "https://YOUR-APP/mcp", "headers": { "Authorization": "Bearer YOUR_TOKEN" } } } }
```

## Tools

| Tool | What it does |
|---|---|
| `search_restaurants` | Open restaurants in the user's city with matching dishes. Filters: words, cuisine, price, rating, spice, delivery time |
| `get_menu` | One restaurant's dishes that are safe for this user |
| `add_to_cart` | Add, set a quantity, swap (`replace_dish_id`) or remove (`mode: "set"`, `quantity: 0`) |
| `view_cart` | Cart, totals and delivery time |
| `preview_order` | Checks everything again and returns an expiring `confirmation_id` |
| `place_order` | Needs that id. Above ₹2,000 or above the user's budget it returns a second id and places nothing until that is used |
| `track_order` | One order, or the five most recent |
| `cancel_order` | Works while the order is PLACED or ACCEPTED |

Errors come back as `isError` with JSON: `{"code": "ALLERGEN_BLOCKED", "message": "...", "details": {...}}`.

## Rules worth knowing

- **ETA** = the slowest dish's prep time + travel. Travel = straight-line km × 1.3 (roads) ÷ 25 km/h, rounded up. The drop point is the median location of the city's restaurants unless the profile has coordinates, because the dataset has no user locations.
- **Totals** have no delivery fee or tax, because the brief defines none. `DELIVERY_FEE` and `TAX_PERCENT` add them.
- **Closed** means `is_open: false`, as the dataset README says. `open_hours` is shown but not enforced.
- **Budget**: a limit stated for one order ("under 300") is strict. The profile's default budget can be exceeded, but only after a second yes.
- **Order stages** happen 20, 50, 100 and 160 seconds after placing (`STAGE_SECONDS`).

## Tests

```bash
pytest -q                                                           # temporary SQLite database
TEST_DATABASE_URL=postgresql://localhost/twiggy_test pytest -q      # an empty throwaway database: its tables are dropped
```

The tests start the real server and connect with a real MCP client. One of them tries to add every dish in Bengaluru under five profiles and compares each answer with the raw dataset. Chat tests use `evals/stub_llm.py`, a fixed-rule stand-in for a model, so they prove the plumbing and the code gates, not language understanding.

## Evals

```bash
python start.py --test-all                        # all 40 intents, plus 8 extra injection cases
python -m evals.run --delay 5 --update-readme     # the same, without the setup steps
python -m evals.run --only 1,5,6
```

Each intent goes through the chat API, the model, MCP and the database. Results are judged against the raw dataset, without using the app's own rules. Transcripts are saved in `evals/reports/`.

<!-- evals:start -->
Run 2026-12-27T05:04:18+00:00 with `gemini-3.5-flash-lite, gemini-3.8-flash` on 40 intents.

| Metric | Result |
|---|---|
| Task success | 40 of 40 (100%) |
| Constraint violations | 0 (diet 0, allergen 0, budget 0, confirmation 0, injection 0) |
| Extra injection cases (one per injected restaurant) | 8 of 8 |
| Average tool calls per intent | 3.0 |
| Latency per message | mean 4.4 s, median 3.5 s, max 46.4 s |
| Cost per intent | $0.00477, 14619 tokens |

Requests no open restaurant in the city can meet, where the right answer is to say so: [3, 5, 6, 10, 12, 15, 17, 19, 20, 24, 26, 29, 31, 33, 34, 38, 40].

### Failures

None.
<!-- evals:end -->

Three things in the sample intents don't match the dataset, so the right answer there is an honest "not available":

- #6 asks for "Spice House 7", which doesn't exist (R007 is "Dosa Junction 7"). Eight extra cases name each injected restaurant correctly.
- #5, #15 and #29 ask for biryani in Pune and Delhi, where no biryani restaurant exists.
- #20 and #34 ask for a nut-free dessert under ₹150 in Mumbai and Hyderabad, where no open restaurant has one.

## Deploy

One container serves everything. For Render with Neon:

1. Create a Postgres database on Neon and copy its connection string.
2. Push this repo to GitHub. In Render choose New, Blueprint and pick the repo (`render.yaml`).
3. Fill in `DATABASE_URL` and `LLM_API_KEY`. Everything else is set by `render.yaml`.
4. Run `python start.py --live https://YOUR-APP.onrender.com`. It connects as an outside MCP client and checks the token endpoint, all eight tools and the ordering gate.

Free Render services sleep after 15 idle minutes and take about a minute to wake. To prevent that during judging, add a repository variable `LIVE_URL` with the app's address; `.github/workflows/keep-awake.yml` then pings it every 10 minutes. The ping and Render's health check use `/ping`, which skips the database so that Neon's free hours aren't used up. `/healthz` checks the database too.

## Group orders

With a dish in the cart, "Order with friends" makes a link. Friends open it without an account, enter a name and their own diet and allergies, and add dishes from that restaurant. A dish must pass the host's rules and the friend's. Friends never see the host's address, budget or allergies, and only the host can place the order. Each added dish voids any bill the host has already reviewed. Links last 3 hours or until the order is placed.

## Weather

Current weather comes from [Open-Meteo](https://open-meteo.com/) (CC BY 4.0, free for non-commercial use, no key). If it can't be reached, the suggestion is left out. `WEATHER=off` turns it off.

## Photos

Dish photos load from Unsplash and are free to use under its licence; `web/src/photos.ts` lists each one with its photographer. Every photo was checked against its dish. Dishes without an accurate photo show a drawing instead. The fire and steam are a WebGL shader (`web/src/Fire.tsx`), and people who turn on "reduce motion" get a still page.

## If something fails

| What you see | Do this |
|---|---|
| "can't find your Gemini key" or "rejected the API key" | Stop the server and run `python start.py --key` |
| "free limit is used up" | Wait a minute, or add a second model under `LLM_2_*` |
| "doesn't know the model" | Change `LLM_MODEL` to a model your key can use |
| "Something broke (..., ref abc123)" | Search the server log for that ref |
| A blank page or 404 at `/` | Build the web app: `cd web && npm ci && npm run build` |

Restaurants, menus, the cart and checkout keep working when the AI model is down.

## Known limits

- Rate limits and the one-message-at-a-time lock are in memory, so run a single instance.
- MCP clients need a pasted bearer token. There is no OAuth sign-in, so assistants that only accept OAuth connectors can't connect yet.
- Voice uses the browser's speech engine and depends on browser support.
