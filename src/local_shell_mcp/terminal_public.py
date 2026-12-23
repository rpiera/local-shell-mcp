"""Optional, narrowly scoped public ingress for the inline terminal."""
import os
from urllib.parse import urlparse

from starlette.datastructures import URL
from starlette.responses import Response
from starlette.types import ASGIApp, Receive, Scope, Send


def terminal_public_origin() -> str | None:
    raw = os.getenv("LOCAL_SHELL_MCP_TERMINAL_PUBLIC_BASE_URL", "").strip()
    if not raw:
        return None
    parsed = urlparse(raw)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username
            or parsed.password or parsed.path not in ("", "/") or parsed.query
            or parsed.fragment):
        raise ValueError("Terminal public base URL must be an HTTPS origin")
    return f"https://{parsed.netloc}"


def is_terminal_public_host(hostname: str | None) -> bool:
    origin = terminal_public_origin()
    return bool(origin and hostname and urlparse(origin).hostname == hostname.lower())

# This is defense in depth, not a substitute for a dedicated deny-by-default
# TLS proxy. Endpoint authentication and worker binding are unchanged.
_TERMINAL_HTTP_METHODS = {
    "/api/ui/terminals": frozenset({"GET", "OPTIONS"}),
    "/api/ui/terminals/start": frozenset({"POST", "OPTIONS"}),
}
_TERMINAL_WS_PATH = "/ui/ws/shell"


class TerminalPublicIngressMiddleware:
    """Restrict the explicitly configured terminal-only Host to its narrow API."""

    def __init__(self, app: ASGIApp, public_origin: str):
        self.app = app
        self.hostname = urlparse(public_origin).hostname

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        kind = scope["type"]
        if kind not in {"http", "websocket"}:
            await self.app(scope, receive, send)
            return
        try:
            hostname = URL(scope=scope).hostname
        except ValueError:
            if kind == "websocket":
                await send({"type": "websocket.close", "code": 4400})
            else:
                await Response(status_code=400)(scope, receive, send)
            return
        if not hostname or hostname.lower() != self.hostname:
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        if kind == "websocket":
            if path != _TERMINAL_WS_PATH:
                await send({"type": "websocket.close", "code": 4403})
                return
        else:
            methods = _TERMINAL_HTTP_METHODS.get(path)
            if methods is None:
                await Response(status_code=404)(scope, receive, send)
                return
            if scope.get("method") not in methods:
                await Response(status_code=405, headers={"Allow": ", ".join(sorted(methods))})(scope, receive, send)
                return
        await self.app(scope, receive, send)


def install_terminal_public_ingress(app) -> None:
    origin = terminal_public_origin()
    if origin:
        app.add_middleware(TerminalPublicIngressMiddleware, public_origin=origin)
