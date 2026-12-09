"""HTTP security headers for every API response.

A pure ASGI middleware (not ``BaseHTTPMiddleware``) so Server-Sent Events from Copilot and practice
stream through without buffering. WebSocket traffic is passed through untouched.

The browser-facing pages are static files served by Caddy, which sets its own Content-Security-Policy
for HTML (``frontend/Caddyfile``). The policy here is for API responses, which are JSON, audio or
SSE and never need to run scripts, load sub-resources or be framed.
"""

from __future__ import annotations

API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
HSTS = "max-age=31536000; includeSubDomains"
# Interactive API docs load Swagger UI / ReDoc assets from a CDN; they only exist outside production.
DOC_PATHS = ("/docs", "/redoc", "/openapi.json")


def _request_is_https(scope) -> bool:
    if scope.get("scheme") == "https":
        return True
    for name, value in scope.get("headers") or ():
        if name == b"x-forwarded-proto":
            return value.split(b",")[0].strip().lower() == b"https"
    return False


class SecurityHeadersMiddleware:
    def __init__(self, app, *, enable_hsts: bool) -> None:
        self.app = app
        self.enable_hsts = enable_hsts

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        is_docs = path in DOC_PATHS or path.startswith("/docs/")
        hsts = self.enable_hsts and _request_is_https(scope)

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers") or [])
                present = {name.lower() for name, _ in headers}

                def add(name: bytes, value: str) -> None:
                    if name not in present:
                        headers.append((name, value.encode("latin-1")))

                add(b"x-content-type-options", "nosniff")
                add(b"x-frame-options", "DENY")
                add(b"referrer-policy", "strict-origin-when-cross-origin")
                add(b"permissions-policy", "camera=(), geolocation=(), payment=()")
                add(b"cross-origin-opener-policy", "same-origin")
                if not is_docs:
                    add(b"content-security-policy", API_CSP)
                if hsts:
                    add(b"strict-transport-security", HSTS)
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_headers)
