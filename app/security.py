import secrets
import time
from collections import defaultdict, deque
from datetime import timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error, InvalidHashError
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from . import config
from .db import User, Session, now
from .errors import TwiggyError

_hasher = PasswordHasher()
_DUMMY = _hasher.hash(secrets.token_hex(8))
AUDIENCE = "twiggy"


def hash_password(pw: str) -> str:
    return _hasher.hash(pw)


def password_ok(stored: str | None, pw: str) -> bool:
    try:
        # verify something even when the account doesn't exist, so timing doesn't reveal which emails do
        return _hasher.verify(stored or _DUMMY, pw) and stored is not None
    except (Argon2Error, InvalidHashError):
        return False


def make_token(user_id: int, hours: float | None = None) -> str:
    exp = now() + timedelta(hours=config.TOKEN_TTL_HOURS if hours is None else hours)
    return jwt.encode({"sub": str(user_id), "aud": AUDIENCE, "iat": now(), "exp": exp}, config.JWT_SECRET, "HS256")


def user_id_from_token(token: str) -> int | None:
    """The one place identity comes from, for REST and MCP alike."""
    try:
        uid = int(jwt.decode(token, config.JWT_SECRET, ["HS256"], audience=AUDIENCE,
                             options={"require": ["exp", "sub"]})["sub"])
    except (jwt.PyJWTError, ValueError):
        return None
    with Session() as db:
        return uid if db.get(User, uid) else None


_bearer = HTTPBearer(auto_error=False)


def current_user(cred: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> int:
    uid = user_id_from_token(cred.credentials) if cred else None
    if uid is None:
        raise TwiggyError("UNAUTHENTICATED", "Log in again: the token is missing, wrong or expired.", 401)
    return uid


_hits: dict[str, deque] = defaultdict(deque)


def throttle(key: str, limit: int, seconds: int = 60) -> None:
    """In-memory sliding window. Enough for one instance; use Redis if you run several."""
    if not config.RATE_LIMIT:
        return
    t, q = time.monotonic(), _hits[key]
    while q and q[0] < t - seconds:
        q.popleft()
    if len(q) >= limit:
        raise TwiggyError("RATE_LIMITED", "Too many requests. Wait a minute and try again.", 429)
    q.append(t)
    if len(_hits) > 10_000:
        for k in [k for k, v in _hits.items() if not v or v[-1] < t - 3600]:
            del _hits[k]


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"
