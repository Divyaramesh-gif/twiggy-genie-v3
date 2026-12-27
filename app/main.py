"""One process serves everything: REST at /api, the MCP server at /mcp, and the built web app at /."""
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from . import ingest
from .api import api
from .db import Session
from .errors import TwiggyError
from .mcp_server import mcp, mcp_app

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
for noisy in ("httpx", "httpx2", "mcp"):
    logging.getLogger(noisy).setLevel(logging.WARNING)
WEB = Path(__file__).resolve().parent.parent / "web" / "dist"


@asynccontextmanager
async def lifespan(_: FastAPI):
    logging.getLogger("twiggy").info("dataset: %s", ingest.load())
    async with mcp.session_manager.run():
        yield


web = FastAPI(title="Twiggy Commerce API", version="1.0.0", lifespan=lifespan)
web.include_router(api)


@web.exception_handler(TwiggyError)
async def twiggy_error(_: Request, e: TwiggyError):
    return JSONResponse({"error": e.as_dict()}, e.status)


@web.exception_handler(RequestValidationError)
async def bad_request(_: Request, e: RequestValidationError):
    # Name the fields but never echo the input: it may hold a password.
    fields = [{"field": ".".join(str(x) for x in i["loc"][1:]), "problem": i["msg"]} for i in e.errors()]
    msg = "; ".join(f"{f['field'] or 'body'}: {f['problem']}" for f in fields)
    return JSONResponse({"error": {"code": "BAD_REQUEST", "message": msg, "details": {"fields": fields}}}, 422)


@web.get("/ping", include_in_schema=False)
def ping():
    """For the host's frequent health checks. It leaves the database alone, so a free Neon database can sleep."""
    return {"ok": True}


@web.get("/healthz")
def healthz():
    with Session() as db:
        db.execute(text("select 1"))
    return {"ok": True}


if WEB.exists():
    web.mount("/assets", StaticFiles(directory=WEB / "assets"), name="assets")

    @web.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith(("api/", ".well-known/")):
            return JSONResponse({"error": {"code": "NOT_FOUND", "message": "No such endpoint."}}, 404)
        return FileResponse(WEB / "index.html")


async def app(scope, receive, send):
    """Send /mcp to the MCP app, which has its own auth, and everything else to FastAPI."""
    if scope["type"] == "http" and scope["path"].rstrip("/") == "/mcp":
        await mcp_app({**scope, "path": "/mcp", "raw_path": b"/mcp"}, receive, send)
    else:
        await web(scope, receive, send)
