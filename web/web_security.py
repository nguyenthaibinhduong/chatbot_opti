"""Access to a single shared workspace. A guest can only search public help articles."""

import os
import secrets
import threading
import time
from collections import OrderedDict, deque

from fastapi import Depends, HTTPException, Request
from starlette.datastructures import MutableHeaders


def chat_locked() -> bool:
    return bool(os.getenv("HARBOR_CHAT_TOKEN", "").strip())


def workspace_role(request: Request) -> str:
    auth = request.headers.get("authorization")
    if auth is None:
        return "guest"
    scheme, _, token = auth.partition(" ")
    if scheme.lower() == "bearer" and token:
        for role, name in (
            ("reader", "HARBOR_CHAT_TOKEN"),
            ("admin", "HARBOR_ADMIN_TOKEN"),
        ):
            secret = os.getenv(name, "").strip()
            if secret and secrets.compare_digest(token.encode(), secret.encode()):
                return role
    raise HTTPException(
        401, "Invalid access token", headers={"WWW-Authenticate": "Bearer"}
    )


def require_admin(role: str = Depends(workspace_role)):
    if role != "admin":
        raise HTTPException(403, "Admin access required")


# Single-worker quota. Bound the number of tracked clients and do not trust raw forwarding headers.
_CHAT_TIMES: OrderedDict[str, deque] = OrderedDict()
_RATE_LOCK = threading.Lock()
CHAT_PER_MINUTE = 20


def chat_role(request: Request, role: str = Depends(workspace_role)) -> str:
    if role == "guest" and chat_locked():
        raise HTTPException(
            401, "Chat access required", headers={"WWW-Authenticate": "Bearer"}
        )
    address = request.client.host if request.client else "unknown"
    with _RATE_LOCK:
        now = time.monotonic()
        times = _CHAT_TIMES.setdefault(address, deque())
        _CHAT_TIMES.move_to_end(address)
        if len(_CHAT_TIMES) > 4096:
            _CHAT_TIMES.popitem(last=False)
        while times and times[0] <= now - 60:
            times.popleft()
        if len(times) >= CHAT_PER_MINUTE:
            retry = int(60 - (now - times[0])) + 1
            raise HTTPException(
                429, "Too many questions", headers={"Retry-After": str(retry)}
            )
        times.append(now)
    return role


class WebLimits:
    """Enforce a byte limit before JSON parsing, including chunked requests."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        size = 0

        async def limited_receive():
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))
            if size > 1024 * 1024:
                raise HTTPException(413, "Request body exceeds 1 MiB")
            return message

        async def secure_send(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Referrer-Policy"] = "no-referrer"
                if scope["path"].startswith("/api/"):
                    headers["Cache-Control"] = "no-store"
                if scope["path"] == "/" or scope["path"].startswith("/static/"):
                    headers["Cache-Control"] = "no-cache"
                    headers["Content-Security-Policy"] = (
                        "default-src 'self'; object-src 'none'; frame-ancestors 'none'; "
                        "base-uri 'none'; form-action 'self'"
                    )
            await send(message)

        await self.app(scope, limited_receive, secure_send)
