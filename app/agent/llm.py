"""Streaming chat client for any OpenAI-compatible endpoint (Gemini, Groq, OpenRouter, OpenAI), with fallbacks."""
import json
import logging
import re
from dataclasses import dataclass

import httpx

from .. import envfile

log = logging.getLogger("twiggy.llm")


@dataclass
class Provider:
    base_url: str
    api_key: str
    model: str
    price_in: float  # USD per million tokens
    price_out: float


def providers_from_env() -> list[Provider]:
    """LLM_* is the main model. LLM_2_* and LLM_3_* are tried in order when it is rate limited or down.
    A key on its own is enough: without an address and model it is taken as a Gemini key."""
    out = []
    main_key = envfile.llm_setting("LLM_API_KEY") or envfile.llm_setting("GEMINI_API_KEY") or envfile.llm_setting("GOOGLE_API_KEY")
    for p, default_model in (("LLM", "gemini-3.5-flash-lite"), ("LLM_2", "gemini-3.8-flash"), ("LLM_3", "")):
        url, key, model = (envfile.llm_setting(f"{p}_{k}") for k in ("BASE_URL", "API_KEY", "MODEL"))
        if p == "LLM":
            key = main_key
        elif not key and url and url == out_url(out):  # same provider as the main model: reuse its key
            key = main_key
        url, model = url or envfile.GEMINI, model or default_model
        if key and model and not envfile.is_placeholder(key):
            out.append(Provider(url.rstrip("/"), key, model, float(envfile.llm_setting(f"{p}_PRICE_IN") or 0),
                                float(envfile.llm_setting(f"{p}_PRICE_OUT") or 0)))
    return out


def out_url(out: list[Provider]) -> str:
    return out[0].base_url if out else ""


class LLMError(Exception):
    pass


def explain(status: int, body: str, model: str) -> str:
    """Turn a provider's error into something the person running the app can fix."""
    m = re.search(r'"message":\s*"((?:[^"\\]|\\.)*)"', body)
    detail = (m[1] if m else body).replace("\\n", " ").strip()[:160]
    if status in (401, 403) or "api key" in detail.lower() or "api_key" in detail.lower():
        return f"the AI provider rejected the API key. Check LLM_API_KEY in .env ({detail})"
    if status == 404:
        return f"the AI provider doesn't know the model '{model}'. Check LLM_MODEL in .env"
    if status == 429:
        return "the AI provider's free limit is used up for now. Wait a minute and try again"
    return f"the AI provider answered with error {status}: {detail}"


class LLM:
    def __init__(self, providers: list[Provider] | None = None):
        self._fixed = providers
        self.http = httpx.AsyncClient(timeout=httpx.Timeout(60, connect=10))

    @property
    def providers(self) -> list[Provider]:
        return providers_from_env() if self._fixed is None else self._fixed

    async def stream(self, messages: list[dict], tools: list[dict]):
        """Yields ("text", str) pieces, then one ("done", message, usage)."""
        providers = self.providers
        if not providers:
            raise LLMError(envfile.why_no_key())
        last = ""
        for p in providers:
            started = False
            try:
                async for ev in self._one(p, messages, tools):
                    started = True
                    yield ev
                return
            except LLMError as e:
                last = str(e)
                log.warning("model %s: %s", p.model, last)
            except httpx.TransportError as e:
                last = f"can't reach the AI provider ({type(e).__name__}). Check the internet connection and LLM_BASE_URL"
                log.warning("model %s: %s: %s", p.model, last, e)
            except Exception as e:  # an unexpected reply format must not look like a crash of the whole app
                last = f"the AI provider sent something unexpected ({type(e).__name__}: {e})"[:200]
                log.exception("model %s: unexpected reply", p.model)
            if started:  # half a reply is already on screen, so don't start another one
                break
        raise LLMError(f"Genie can't answer right now: {last}.")

    async def _one(self, p: Provider, messages, tools):
        body = {"model": p.model, "messages": messages, "stream": True, "temperature": 0.2,
                "stream_options": {"include_usage": True}}
        if tools:
            body["tools"] = tools
        text, calls, usage = "", {}, {}
        async with self.http.stream("POST", f"{p.base_url}/chat/completions", json=body,
                                    headers={"Authorization": f"Bearer {p.api_key}"}) as r:
            if r.status_code != 200:
                raise LLMError(explain(r.status_code, (await r.aread()).decode(errors="replace"), p.model))
            async for line in r.aiter_lines():
                if not line.startswith("data:") or line[5:].strip() == "[DONE]":
                    continue
                chunk = json.loads(line[5:])
                if isinstance(chunk, list):
                    chunk = chunk[0] if chunk else {}
                if err := chunk.get("error"):
                    err = err if isinstance(err, dict) else {"message": str(err)}
                    code = err.get("code")
                    raise LLMError(explain(code if isinstance(code, int) else 500, json.dumps(err), p.model))
                usage = chunk.get("usage") or usage
                delta = (chunk.get("choices") or [{}])[0].get("delta") or {}
                if delta.get("content"):
                    text += delta["content"]
                    yield "text", delta["content"]
                for i, tc in enumerate(delta.get("tool_calls") or []):
                    idx = tc.get("index") if tc.get("index") is not None else i
                    fn = tc.get("function") or {}
                    # a new id on a used index means a new call: some providers send every call with index 0
                    if idx in calls and tc.get("id") and calls[idx]["id"] != tc["id"] and fn.get("name"):
                        idx = max(calls) + 1
                    c = calls.setdefault(idx, {"id": tc.get("id") or f"call_{idx}", "type": "function",
                                               "function": {"name": "", "arguments": ""}})
                    c["function"]["name"] += fn.get("name") or ""
                    c["function"]["arguments"] += fn.get("arguments") or ""
                    if tc.get("extra_content"):  # Gemini thought signatures must be sent back unchanged
                        c["extra_content"] = tc["extra_content"]
        msg: dict = {"role": "assistant", "content": text or None}
        if calls:
            msg["tool_calls"] = [calls[k] for k in sorted(calls)]
        if not text and not calls:
            raise LLMError("the AI provider sent an empty reply")
        tin, tout = usage.get("prompt_tokens") or 0, usage.get("completion_tokens") or 0
        yield "done", msg, {"model": p.model, "tokens_in": tin, "tokens_out": tout,
                            "cost_usd": (tin * p.price_in + tout * p.price_out) / 1e6}


def simplify_schema(s):
    """MCP input schemas use anyOf-with-null for optional fields. Several providers reject that, so flatten it."""
    if isinstance(s, list):
        return [simplify_schema(x) for x in s]
    if not isinstance(s, dict):
        return s
    if "anyOf" in s:
        real = [x for x in s["anyOf"] if x.get("type") != "null"]
        if len(real) == 1:
            s = {**{k: v for k, v in s.items() if k != "anyOf"}, **real[0]}
    out = {k: simplify_schema(v) for k, v in s.items()
           if k not in ("title", "default", "additionalProperties", "exclusiveMinimum", "$schema")}
    if "properties" in s:  # a field may itself be called "title"
        out["properties"] = {k: simplify_schema(v) for k, v in s["properties"].items()}
    return out
