from __future__ import annotations

import time
from collections import defaultdict, deque

from starlette.responses import Response

from app.config import settings

_WINDOW_SECONDS = 60
_MAX_KEYS = 10000
_EXEMPT_PREFIXES = ("/docs", "/redoc", "/openapi.json", "/health", "/favicon.ico")

_RULES = (
    ("/ia/", lambda: settings.RATE_LIMIT_IA_PER_MINUTE),
    ("/reportes", lambda: settings.RATE_LIMIT_REPORTES_PER_MINUTE),
)


class RateLimitMiddleware:
    """Ventana deslizante por IP y grupo de ruta (solo si RATE_LIMIT_ENABLED).

    En serverless el estado es por instancia; se complementa con las reglas del
    firewall de Vercel para protección global.
    """

    def __init__(self, app):
        self.app = app
        self._hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not settings.RATE_LIMIT_ENABLED:
            return await self.app(scope, receive, send)

        path = scope.get("path", "")
        if any(path.startswith(p) for p in _EXEMPT_PREFIXES):
            return await self.app(scope, receive, send)

        ip = self._client_ip(scope)
        group, limit = self._rule_for(path)
        now = time.monotonic()

        bucket = self._hits[(group, ip)]
        while bucket and now - bucket[0] > _WINDOW_SECONDS:
            bucket.popleft()

        global_bucket = self._hits[("__global__", ip)]
        while global_bucket and now - global_bucket[0] > _WINDOW_SECONDS:
            global_bucket.popleft()

        if len(bucket) >= limit or len(global_bucket) >= settings.RATE_LIMIT_PER_MINUTE:
            self._prune(now)
            response = Response(
                content="Too Many Requests: limite de peticiones excedido",
                status_code=429,
                headers={"Retry-After": str(_WINDOW_SECONDS)},
            )
            return await response(scope, receive, send)

        bucket.append(now)
        global_bucket.append(now)
        return await self.app(scope, receive, send)

    @staticmethod
    def _client_ip(scope) -> str:
        for name, value in scope.get("headers", []):
            if name == b"x-forwarded-for":
                return value.split(b",", 1)[0].decode("latin-1").strip()
        client = scope.get("client")
        return client[0] if client else "unknown"

    @staticmethod
    def _rule_for(path: str) -> tuple[str, int]:
        for prefix, limit in _RULES:
            if path.startswith(prefix):
                return prefix, limit()
        return "__default__", settings.RATE_LIMIT_PER_MINUTE

    def _prune(self, now: float) -> None:
        if len(self._hits) <= _MAX_KEYS:
            return
        stale = [k for k, q in self._hits.items() if not q or now - q[-1] > _WINDOW_SECONDS]
        for k in stale:
            del self._hits[k]