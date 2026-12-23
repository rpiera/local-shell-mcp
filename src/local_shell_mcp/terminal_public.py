"""Optional, narrowly scoped public ingress for the inline terminal."""
import os
from urllib.parse import urlparse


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
