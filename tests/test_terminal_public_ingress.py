from pathlib import Path

import pytest
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route, WebSocketRoute
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from local_shell_mcp.terminal_public import (
    _request_hostname,
    install_terminal_public_ingress,
    is_terminal_public_host,
    terminal_public_origin,
)

PUBLIC = "https://terminal.example.test"
PRIVATE = "https://controller.example.test"


def make_app(monkeypatch, *, public=True):
    if public:
        monkeypatch.setenv("LOCAL_SHELL_MCP_TERMINAL_PUBLIC_BASE_URL", PUBLIC)
    else:
        monkeypatch.delenv("LOCAL_SHELL_MCP_TERMINAL_PUBLIC_BASE_URL", raising=False)

    async def endpoint(_request):
        return PlainTextResponse("downstream")

    async def socket(websocket):
        await websocket.accept()
        await websocket.send_text("downstream")
        await websocket.close()

    app = Starlette(routes=[
        Route("/{path:path}", endpoint, methods=["GET", "POST", "PATCH", "OPTIONS", "DELETE"]),
        WebSocketRoute("/{path:path}", socket),
    ])
    install_terminal_public_ingress(app)
    return app


@pytest.mark.parametrize("method,path,status", [
    ("GET", "/api/ui/terminals", 200),
    ("OPTIONS", "/api/ui/terminals", 200),
    ("POST", "/api/ui/terminals/start", 200),
    ("OPTIONS", "/api/ui/terminals/start", 200),
    ("POST", "/api/ui/terminals", 405),
    ("GET", "/api/ui/terminals/start", 405),
    ("DELETE", "/api/ui/terminals/start", 405),
    ("GET", "/mcp", 404),
    ("POST", "/mcp", 404),
    ("GET", "/healthz", 404),
    ("OPTIONS", "/api/ui/machines", 404),
    ("GET", "/oauth/authorize", 404),
    ("GET", "/api/ui/terminals/", 404),
    ("GET", "/ui/ws/shell", 404),
])
def test_terminal_public_http_allowlist(monkeypatch, method, path, status):
    client = TestClient(make_app(monkeypatch), base_url=PUBLIC)
    response = client.request(method, path)
    assert response.status_code == status
    if status == 200:
        assert response.text == "downstream"
    else:
        assert "downstream" not in response.text


def test_private_host_and_disabled_option_remain_unrestricted(monkeypatch):
    assert TestClient(make_app(monkeypatch), base_url=PRIVATE).get("/mcp").text == "downstream"
    client = TestClient(make_app(monkeypatch, public=False), base_url=PUBLIC)
    assert client.get("/mcp").text == "downstream"


def test_public_websocket_only_shell(monkeypatch):
    client = TestClient(make_app(monkeypatch), base_url=PUBLIC)
    with client.websocket_connect("wss://terminal.example.test/ui/ws/shell") as socket:
        assert socket.receive_text() == "downstream"
    for path in ("/ui/ws/", "/ui/ws/desktop", "/mcp"):
        with pytest.raises(WebSocketDisconnect) as error, client.websocket_connect("wss://terminal.example.test" + path):
            pytest.fail("unrelated public websocket reached downstream")
        assert error.value.code == 4403
    with TestClient(make_app(monkeypatch), base_url=PRIVATE).websocket_connect("wss://controller.example.test/ui/ws/desktop") as socket:
        assert socket.receive_text() == "downstream"


def test_inline_terminal_has_bundled_license_notices():
    repo = Path(__file__).resolve().parents[1]
    static = repo / "src/local_shell_mcp/ui_static"
    notices = (repo / "ui/static/terminal-third-party-notices.txt").read_text(encoding="utf-8")
    assert (static / "terminal-third-party-notices.txt").read_text(encoding="utf-8") == notices
    html = (static / "terminal-inline.html").read_text(encoding="utf-8")
    assert '<script type="text/plain" id="terminal-third-party-notices">' in html
    assert notices.replace("</script", "<\\/script") in html
    for name in ("@modelcontextprotocol/ext-apps", "@modelcontextprotocol/sdk",
                 "@xterm/addon-fit", "@xterm/xterm", "zod 4.4.3", "zod-to-json-schema"):
        assert name in notices



@pytest.mark.parametrize("origin", [
    "http://terminal.example.test",
    "https://",
    "https://demo@terminal.example.test",
    "https://demo:password@terminal.example.test",
    "https://terminal.example.test/path",
    "https://terminal.example.test?query=1",
    "https://terminal.example.test#fragment",
])
def test_public_terminal_rejects_non_origin_configuration(monkeypatch, origin):
    monkeypatch.setenv("LOCAL_SHELL_MCP_TERMINAL_PUBLIC_BASE_URL", origin)
    with pytest.raises(ValueError, match="HTTPS origin"):
        terminal_public_origin()


def test_public_terminal_host_and_lifespan(monkeypatch):
    monkeypatch.setenv("LOCAL_SHELL_MCP_TERMINAL_PUBLIC_BASE_URL", "  " + PUBLIC + "/  ")
    assert terminal_public_origin() == PUBLIC
    assert is_terminal_public_host("TERMINAL.EXAMPLE.TEST")
    assert is_terminal_public_host("terminal.example.test.")
    assert not is_terminal_public_host(None)
    assert not is_terminal_public_host("controller.example.test")

    with TestClient(make_app(monkeypatch), base_url=PUBLIC) as client:
        assert client.get("/api/ui/terminals").text == "downstream"
        assert client.get("/mcp", headers={"host": "terminal.example.test."}).status_code == 404


def test_public_terminal_rejects_malformed_host(monkeypatch):
    client = TestClient(make_app(monkeypatch), base_url=PUBLIC)
    assert client.get("/api/ui/terminals", headers={"host": "[invalid"}).status_code == 400
    with pytest.raises(WebSocketDisconnect) as error, client.websocket_connect(
        "wss://terminal.example.test/ui/ws/shell", headers={"host": "[invalid"}
    ):
        pytest.fail("malformed websocket Host reached downstream")
    assert error.value.code == 4400



@pytest.mark.parametrize("host", ["bad host", "example.test:invalid", "example.test:99999", "example.test:0", "[::1]junk", "example.test/path", "."])
def test_public_terminal_rejects_invalid_authorities(monkeypatch, host):
    client = TestClient(make_app(monkeypatch), base_url=PUBLIC)
    assert client.get("/api/ui/terminals", headers={"host": host}).status_code == 400


def test_duplicate_host_headers_and_absent_header():
    scope = {
        "type": "http", "scheme": "https", "server": ("controller.example.test", 443),
        "path": "/", "headers": [],
    }
    assert _request_hostname(scope) == "controller.example.test"
    scope["headers"] = [(b"host", b"TERMINAL.EXAMPLE.TEST:443")]
    assert _request_hostname(scope) == "terminal.example.test"
    scope["headers"].append((b"host", b"controller.example.test"))
    with pytest.raises(ValueError, match="Duplicate Host"):
        _request_hostname(scope)


def test_public_terminal_rejects_invalid_origin_authority(monkeypatch):
    monkeypatch.setenv("LOCAL_SHELL_MCP_TERMINAL_PUBLIC_BASE_URL", "https://terminal.example.test:bad")
    with pytest.raises(ValueError):
        terminal_public_origin()
