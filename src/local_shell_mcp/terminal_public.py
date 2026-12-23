"""Optional, narrowly scoped public ingress for the inline terminal."""
import os
import re
from urllib.parse import urlparse

from starlette.datastructures import URL
from starlette.responses import Response
from starlette.types import ASGIApp, Receive, Scope, Send

_HOST_AUTHORITY = re.compile(r"(?:[A-Za-z0-9_.-]+|\[[A-Za-z0-9:.%_-]+\])(?::[0-9]+)?")


def _authority_hostname(authority: str) -> str:
    if not _HOST_AUTHORITY.fullmatch(authority):
        raise ValueError("Invalid host authority")
    parsed = urlparse("//" + authority)
    # Accessing port validates the numeric port range as well.
    if parsed.port is not None and not 1 <= parsed.port <= 65535:
        raise ValueError("Invalid host port")
    hostname = (parsed.hostname or "").rstrip(".")
    if not hostname:
        raise ValueError("Invalid host authority")
    return hostname


def _request_hostname(scope: Scope) -> str | None:
    # Starlette may silently fall back to scope["server"] for malformed Host
    # headers. Reject the raw authority first so this additional gate fails closed.
    hosts = [value for name, value in scope.get("headers", []) if name.lower() == b"host"]
    if len(hosts) > 1:
        raise ValueError("Duplicate Host headers")
    if hosts:
        return _authority_hostname(hosts[0].decode("ascii"))
    return URL(scope=scope).hostname


def terminal_public_origin() -> str | None:
    raw = os.getenv("LOCAL_SHELL_MCP_TERMINAL_PUBLIC_BASE_URL", "").strip()
    if not raw:
        return None
    parsed = urlparse(raw)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username
            or parsed.password or parsed.path not in ("", "/") or parsed.query
            or parsed.fragment):
        raise ValueError("Terminal public base URL must be an HTTPS origin")
    _authority_hostname(parsed.netloc)
    return f"https://{parsed.netloc}"


def is_terminal_public_host(hostname: str | None) -> bool:
    origin = terminal_public_origin()
    return bool(origin and hostname and _authority_hostname(urlparse(origin).netloc) == hostname.lower().rstrip("."))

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
        self.hostname = _authority_hostname(urlparse(public_origin).netloc)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        kind = scope["type"]
        if kind not in {"http", "websocket"}:
            await self.app(scope, receive, send)
            return
        try:
            hostname = _request_hostname(scope)
        except ValueError:
            if kind == "websocket":
                await send({"type": "websocket.close", "code": 4400})
            else:
                await Response(status_code=400)(scope, receive, send)
            return
        if not hostname or hostname.lower().rstrip(".") != self.hostname:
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
