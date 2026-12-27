"""Genie's only way to touch commerce: a real MCP client using Streamable HTTP with the user's own token.

The protocol, the bearer check and the tools are the ones every outside client gets. Only the network hop is skipped,
unless MCP_URL points somewhere else.
"""
import json
from contextlib import asynccontextmanager

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from .. import config
from .llm import simplify_schema


class Tools:
    def __init__(self, client: Client, specs: list[dict]):
        self._client, self.specs = client, specs

    async def call(self, name: str, args: dict) -> tuple[bool, dict]:
        res = await self._client.call_tool(name, args)
        if not res.is_error:
            return True, res.structured_content
        text = "".join(getattr(c, "text", "") for c in res.content)
        try:
            err = json.loads(text[text.index("{"):])
        except ValueError:  # argument validation errors are plain text
            err = {"code": "BAD_ARGUMENTS", "message": text[:400], "details": {}}
        return False, err


@asynccontextmanager
async def connect(token: str, validate: bool = False):
    # The server already builds every result from a typed model. Checking it again here needs a compiled package (rpds)
    # that Windows Application Control blocks on some laptops, so only the tests turn it on.
    transport = None
    if not config.MCP_URL:
        from ..mcp_server import mcp_app
        transport = httpx2.ASGITransport(app=mcp_app)
    async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=60, transport=transport) as http:
        async with Client(streamable_http_client(config.MCP_URL or "http://genie.local/mcp", http_client=http), validate_tool_results=validate) as client:
            listed = await client.list_tools()
            specs = [{"type": "function", "function": {"name": t.name, "description": t.description,
                                                       "parameters": simplify_schema(t.input_schema)}}
                     for t in listed.tools]
            yield Tools(client, specs)
