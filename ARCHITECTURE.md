# Architecture

```mermaid
flowchart LR
  B[Browser] -->|REST, SSE| API[FastAPI /api]
  X[Claude, Cursor, Inspector, graders] -->|Streamable HTTP + bearer| MCP["/mcp (8 tools)"]
  API --> G[Genie turn loop]
  G -->|chat completions| L[LLM]
  G -->|MCP client, user's own token| MCP
  API --> C[commerce.py]
  MCP --> C
  C --> R[guardrails.py]
  C --> D[(Postgres)]
```

One process, three parts. REST and MCP are thin wrappers around `app/commerce.py`, so there is one set of business rules. Genie has no private route: it is an ordinary MCP client using Streamable HTTP and the user's token. By default its requests are handed to the MCP app in the same process, because a server calling itself over the network breaks behind proxies and on unexpected ports. `MCP_URL` sends them over the network instead; the tests cover both.

| File | Job |
|---|---|
| `app/guardrails.py` | Diet and allergen decisions, the only place they are made |
| `app/commerce.py` | Search, cart, preview, placement, order lifecycle |
| `app/mcp_server.py` | The eight tools and token check |
| `app/agent/genie.py` | Turn loop and the gates around the model |
| `app/agent/intent.py` | Deterministic reading of yes/no, limits, and ask-or-act |
| `app/agent/llm.py` | Streaming client with provider fallback |
| `app/ingest.py` | Strict, repeatable dataset import |
| `app/envfile.py` | Finds and reads `.env`, however it was saved |
| `app/check.py` | Setup check with plain fixes |
| `evals/run.py` | End-to-end evals with an independent judge |

## Data

`users`, `profiles`, `cities`, `restaurants`, `dishes`, `carts` (one per user, with a version), `cart_items`, `confirmations`, `orders`, `order_items`, `order_events`, `conversations`, `group_links`, `group_picks`. Money is integer paise. Order items copy the name and price, so old orders don't change when a menu does.

## Why the confirmation id lives in code

A prompt that says "always confirm" is a request, and a menu can contain a counter-request. So placing an order needs a random id that only `preview_order` creates. The row stores the user, cart version, exact items and prices, total, stated limits and expiry. `place_order`:

1. locks the user's cart row, so parallel calls queue;
2. checks owner, expiry, unused, same cart version, same items and prices;
3. runs every diet, allergen, availability and open check again;
4. flips `consumed_at` from null with a conditional update, which can succeed once;
5. creates the order in the same transaction.

Above ₹2,000, or above the user's budget, step 5 is replaced by issuing a second id. The order needs two separate calls.

What this can't do: an outside assistant could call both tools without asking its user. No server can see that. It is limited by the tool descriptions, the `destructive` annotation, and clients that ask before running tools. In Genie, where we control the client, the model is never given `place_order` at all.

## A Genie turn

1. Is a preview pending and is the message a yes and nothing else? Then the app places the order, with no model call. "Yes but make it two" is an edit.
2. Limits in the message ("under 300", "no peanuts", "in 30 minutes") are read by code, kept for the chat, and added to tool calls. They can only make a call stricter.
3. **Ask or act** (`why_ask`): ask only if the message changes something that doesn't exist, or gives no clue at all. Then the model gets no tools that turn, so it can only ask. Anything else is enough to act on, because the preview comes before any order.
4. The model searches and edits the cart through MCP, at most 8 steps.
5. If the cart changed and the model didn't preview, the app does.

## Group orders

A friend's link is an unguessable code tied to the host's cart. It allows one action, adding a dish, and it goes through the same `add_to_cart` as everything else. So the host's rules apply, the cart version changes, and any confirmation the host already holds stops working. The friend's own diet and allergies are checked on the dishes they pick.

## Untrusted text

Restaurant descriptions are stored for audit and never returned by any API or tool. All eight injections in the dataset are in that field. Removing it is stronger than detecting bad phrases. Names are cleaned of control characters and markup and capped in length. The delivery address comes only from the profile; no tool can set it.

## Dish safety

The dataset label and the dish name are both checked, and the stricter one wins. In this dataset the names add one fact: "Fish Fry" lists no allergens but contains fish. A test proves there are no false alarms across all 3,000 dishes. A missing allergen list counts as unsafe for anyone with an allergy.

## Order lifecycle

Status is computed from the time since placement and saved when read. It is deterministic, never goes backwards, and stays right after a restart. The browser gets changes over SSE.

## Choices

- **One service, not three**: no cross-service auth or CORS, and one thing to keep awake on a free host.
- **Stateless MCP**: nothing is lost on restart; all state is in the database.
- **No agent framework**: the loop is short, and the gates around the model are the point of it.
- **City filtering in Python**: a city has 500 dishes, so one shared rule function beats duplicating safety rules in SQL.
