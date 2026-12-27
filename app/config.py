"""All settings come from environment variables. See .env.example."""
import logging
import os
import secrets

from . import envfile

envfile.load()  # works with or without uvicorn --env-file
log = logging.getLogger("twiggy")


def _f(name: str, default: float) -> float:
    return float(os.getenv(name, default))


DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{(envfile.ROOT / 'twiggy.db').as_posix()}")
# Hosted Postgres providers hand out postgres:// or postgresql:// URLs; SQLAlchemy needs the driver name.
for _p in ("postgres://", "postgresql://"):
    if DATABASE_URL.startswith(_p):
        DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL[len(_p):]

JWT_SECRET = os.getenv("JWT_SECRET", "")
if not JWT_SECRET:
    if os.getenv("ENV") == "production":
        raise RuntimeError("JWT_SECRET must be set in production")
    JWT_SECRET = secrets.token_hex(32)
    log.warning("JWT_SECRET not set: using a random one, tokens will not survive a restart")
elif len(JWT_SECRET) < 32 or " " in JWT_SECRET:
    raise RuntimeError("JWT_SECRET must be at least 32 characters with no spaces")
TOKEN_TTL_HOURS = _f("TOKEN_TTL_HOURS", 168)

# Render sets RENDER_EXTERNAL_URL by itself, so a deployment there needs no PUBLIC_URL.
PUBLIC_URL = (os.getenv("PUBLIC_URL") or os.getenv("RENDER_EXTERNAL_URL") or "http://localhost:8000").rstrip("/")
PORT = int(os.getenv("PORT", "8000"))
# Genie is an ordinary MCP client of /mcp. By default its HTTP requests are handed to the MCP app inside this process,
# so ports, proxies and firewalls can't get in the way. Set MCP_URL to use an MCP server elsewhere.
MCP_URL = os.getenv("MCP_URL", "").strip()

CONFIRMATION_TTL_SECONDS = _f("CONFIRMATION_TTL_SECONDS", 600)
HIGH_VALUE_THRESHOLD = _f("HIGH_VALUE_THRESHOLD", 2000)
MAX_QTY = int(_f("MAX_QTY", 20))

# The brief defines no fees, so both default to zero and the total equals the item total.
DELIVERY_FEE = _f("DELIVERY_FEE", 0)
TAX_PERCENT = _f("TAX_PERCENT", 0)

# ETA = prep time + travel time. Travel = straight-line km * ROAD_FACTOR / AVG_SPEED_KMPH.
ROAD_FACTOR = _f("ROAD_FACTOR", 1.3)
AVG_SPEED_KMPH = _f("AVG_SPEED_KMPH", 25)

# Seconds after placement at which an order reaches each stage.
STAGE_SECONDS = [int(x) for x in os.getenv("STAGE_SECONDS", "20,50,100,160").split(",")]
if len(STAGE_SECONDS) != 4 or STAGE_SECONDS != sorted(STAGE_SECONDS):
    raise RuntimeError("STAGE_SECONDS needs four ascending numbers")

RATE_LIMIT = os.getenv("RATE_LIMIT", "on") != "off"
