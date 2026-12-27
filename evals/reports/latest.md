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