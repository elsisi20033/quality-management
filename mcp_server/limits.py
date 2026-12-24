"""Who may use the remote MCP server and how much: the networks blocked in «الحماية وسجل الدخول» are refused here too, and
one person's questions are counted per minute (SecuritySettings.mcp_per_minute)."""
import threading
import time
from collections import deque

from asgiref.sync import sync_to_async
from django.test.client import RequestFactory

from quality import security

_calls = {}   # user id -> the times of their calls in the last minute (this server is one process)
_lock = threading.Lock()


def allow(user_id, now=None):
    """Counts one more call; False when this person made too many in the last minute."""
    now = now or time.monotonic()
    most = security.current().mcp_per_minute
    with _lock:
        times = _calls.setdefault(user_id, deque())
        while times and now - times[0] > 60:
            times.popleft()
        if len(times) >= most:
            return False
        times.append(now)
        return True


def refused(headers, peer):
    """Does this request come from a blocked network? `headers`: ASGI pairs of bytes; `peer`: who connected to us."""
    forwarded = b",".join(v for k, v in headers if k == b"x-forwarded-for").decode("latin-1")
    request = RequestFactory().get("/mcp", REMOTE_ADDR=peer, HTTP_X_FORWARDED_FOR=forwarded)
    return security.is_blocked(security.client_ip(request))


class BlockedNetworks:
    """Wraps the ASGI app: a request from a blocked network gets 403."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and await sync_to_async(refused)(
                scope["headers"], (scope.get("client") or ("",))[0]):
            await send({"type": "http.response.start", "status": 403, "headers": [(b"content-type", b"text/plain")]})
            await send({"type": "http.response.body", "body": b"Forbidden"})
            return
        await self.app(scope, receive, send)
