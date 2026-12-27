"""Replies and settings that once broke the chat with an unhelpful message. Each one is served over real HTTP."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.agent.llm import LLM, LLMError, Provider, providers_from_env

DELTA = '{"choices":[{"delta":%s}]}'
CALL = '{"tool_calls":[{"index":%s,"id":"%s","function":{"name":"view_cart","arguments":"{}"}}]}'


@pytest.fixture
def provider():
    servers = []

    def make(status=200, *chunks):
        body = "".join(f"data: {c}\n\n" for c in chunks) if status == 200 else chunks[0]

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                self.send_response(status)
                self.end_headers()
                self.wfile.write(body.encode())

            def log_message(self, *_):
                pass
        s = HTTPServer(("127.0.0.1", 0), H)
        servers.append(s)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        return Provider(f"http://127.0.0.1:{s.server_port}", "key", "some-model", 1, 1)
    yield make
    for s in servers:
        s.shutdown()


async def ask(p):
    return [e async for e in LLM([p]).stream([{"role": "user", "content": "hi"}], [])][-1]


async def test_missing_usage_and_null_counts(provider):
    _, msg, use = await ask(provider(200, DELTA % '{"content":"hello"}', '{"choices":[],"usage":{"prompt_tokens":5,"completion_tokens":null}}'))
    assert msg["content"] == "hello" and use["tokens_in"] == 5 and use["tokens_out"] == 0


async def test_tool_calls_with_null_or_repeated_index(provider):
    for a, b in (("null", "0"), ("0", "0"), ("0", "1")):
        _, msg, _ = await ask(provider(200, DELTA % (CALL % (a, "x")), DELTA % (CALL % (b, "y"))))
        assert [c["id"] for c in msg["tool_calls"]] == ["x", "y"]


@pytest.mark.parametrize("status,body,want", [
    (400, '[{"error":{"code":400,"message":"API key not valid."}}]', "rejected the API key"), (403, "{}", "rejected the API key"),
    (404, "{}", "doesn't know the model 'some-model'"), (429, "{}", "free limit"), (500, "oops", "error 500"),
    (200, '[{"error":{"code":429,"message":"quota"}}]', "free limit"), (200, '{"choices":"nonsense"}', "unexpected"), (200, "{}", "empty reply")])
async def test_every_failure_says_what_to_do(provider, status, body, want):
    with pytest.raises(LLMError, match=want):
        await ask(provider(status, body))


async def test_bad_address():
    for url in ("http://127.0.0.1:x", "http://127.0.0.1:1", "nonsense"):
        with pytest.raises(LLMError, match="can't answer"):
            await ask(Provider(url, "k", "m", 0, 0))


def test_pasted_keys_are_cleaned(monkeypatch):
    for k, v in {"LLM_BASE_URL": " https://x.test/v1/ ", "LLM_API_KEY": "“abc\u200b123” ", "LLM_MODEL": "'m'"}.items():
        monkeypatch.setenv(k, v)
    p = providers_from_env()[0]
    assert (p.base_url, p.api_key, p.model) == ("https://x.test/v1", "abc123", "m")
    json.dumps(p.__dict__).encode("ascii")
