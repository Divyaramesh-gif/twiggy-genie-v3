"""Starts the real app and the stub model as separate processes. Tests talk to them over HTTP, like any client.
Set TEST_DATABASE_URL to a throwaway Postgres database; the default is a temporary SQLite file."""
import os
import subprocess
import sys
import tempfile
import time
from contextlib import asynccontextmanager

DB = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{tempfile.mkdtemp()}/test.db"
PORT, STUB = 8123, 9123
URL = f"http://127.0.0.1:{PORT}"
os.environ.update(TWIGGY_ENV_FILE="off", WEATHER="off", DATABASE_URL=DB, JWT_SECRET="test-secret-test-secret-test-secret", PORT=str(PORT), RATE_LIMIT="off",
                  STAGE_SECONDS="20,50,100,160", LLM_BASE_URL=f"http://127.0.0.1:{STUB}", LLM_API_KEY="stub",
                  LLM_MODEL="stub-not-an-llm", MCP_URL=f"{URL}/mcp")
for k in [k for k in os.environ if k.startswith(("LLM_2", "LLM_3"))]:
    del os.environ[k]

import httpx  # noqa: E402
import pytest  # noqa: E402

from app import db as models  # noqa: E402
from app.agent.mcp_tools import connect  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def server():
    models.Base.metadata.drop_all(models.engine)
    procs = [subprocess.Popen([sys.executable, "-m", "evals.stub_llm", str(STUB)]),
             subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(PORT), "--log-level", "error"],
                              # as on a real machine: no MCP_URL, a PORT that isn't the one in use
                              env={**{k: v for k, v in os.environ.items() if k != "MCP_URL"}, "PORT": "1"})]
    for _ in range(120):
        try:
            if httpx.get(URL + "/healthz").status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.25)
    else:
        raise RuntimeError("server did not start")
    yield URL
    for p in procs:
        p.terminate()


@pytest.fixture
def http(server):
    with httpx.Client(base_url=server, timeout=30) as c:
        yield c


@pytest.fixture
def token(http):
    def make(diet="nonveg", allergens=(), city="Bengaluru", budget=500) -> str:
        r = http.post("/api/eval/token", json={"diet": diet, "allergens": list(allergens), "city": city, "budget": budget})
        assert r.status_code == 200, r.text
        return r.json()["token"]
    return make


@pytest.fixture
def mcp():
    """async with mcp(token) as call: ok, data = await call("tool", arg=...)"""
    @asynccontextmanager
    async def open_(tok):
        async with connect(tok, validate=True) as t:
            async def call(name, **args):
                return await t.call(name, args)
            call.specs = t.specs
            yield call
    return open_


@pytest.fixture
def edit():
    """Change one row for the length of a test, then put it back."""
    undo = []

    def change(cls, key, **vals):
        with models.Session.begin() as s:
            row = s.get(cls, key)
            undo.append((cls, key, {k: getattr(row, k) for k in vals}))
            for k, v in vals.items():
                setattr(row, k, v)
    yield change
    for cls, key, vals in reversed(undo):
        with models.Session.begin() as s:
            for k, v in vals.items():
                setattr(s.get(cls, key), k, v)
