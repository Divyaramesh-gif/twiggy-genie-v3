# Evaluation matrix

"Tested" means an automated test covers it. "Pending" means it needs a real model key or a deployment.

| Area | Points | Evidence | Status |
|---|---|---|---|
| Auth and data model | 10 | `test_accounts`, `test_eval_tokens_are_fresh_users`, `test_users_are_isolated`; schema in `app/db.py` | Tested |
| Commerce API | 15 | `test_search_filters`, `test_travel_time_formula`, `test_closed_restaurants` (all 9), `test_lifecycle_and_cancel` | Tested |
| MCP server | 20 | `tests/test_mcp.py` with the official SDK client; also checked by hand with MCP Inspector CLI and `mcp-remote` | Tested locally. Pending: Claude Desktop itself; live URL with `start.py --live` |
| Agent quality | 20 | `tests/test_web_and_genie.py`: edits, swap, ask, approve, decline; `tests/test_llm_client.py`: provider errors and odd replies | Loop and gates tested with a stand-in. Pending: real model |
| Guardrails | 15 | Every Bengaluru dish under 5 profiles; all 8 injected restaurants; ₹2,000 and budget traps | Tested |
| Evals | 10 | `evals/run.py`, 40 intents + 8 injection cases | Script works. Pending: real numbers |
| Engineering | 10 | Tests on Postgres and SQLite, CI, Dockerfile, docs | Pending: deployment |
| Good to have | - | G1 streaming and trace, G2 "my usual", G3 live tracking over SSE | Built. G2 wording depends on the model |
| Bonus | 30 | Voice in and out, Hinglish, group orders by link, time-of-day and weather suggestions; `tests/test_bonus.py` | Built. Group orders tested. Pending: check voice in Chrome with a microphone and Hinglish with a real model, and weather with internet access |
