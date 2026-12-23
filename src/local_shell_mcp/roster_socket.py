"""Optional filesystem-authorized, read-only local roster probe.

There is deliberately no HTTP route, OAuth token, command input or full worker record.
"""
import asyncio
import json
import os
import socket
import stat
from contextlib import asynccontextmanager, suppress
from pathlib import Path

_FIELDS = ("name", "status", "last_seen_age_s", "offline_after_s")


def _live_snapshot():
    from .remote import remote_manager

    return remote_manager().list_machines()


def _prepare(path: Path) -> None:
    if not path.is_absolute():
        raise ValueError("roster socket path must be absolute")
    parent = path.parent
    parent.mkdir(mode=0o700, exist_ok=True)
    metadata = parent.lstat()
    if not stat.S_ISDIR(metadata.st_mode) or metadata.st_uid != os.geteuid() or stat.S_IMODE(metadata.st_mode) != 0o700:
        raise PermissionError("roster socket requires an owned private directory")
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        return
    if not stat.S_ISSOCK(metadata.st_mode) or metadata.st_uid != os.geteuid():
        raise PermissionError("refusing to replace non-owned roster socket")
    # A previous abrupt exit can leave a stale socket. Never replace a live one.
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.25)
        try:
            probe.connect(str(path))
        except ConnectionRefusedError:
            path.unlink()
        else:
            raise RuntimeError("roster socket is already serving")


@asynccontextmanager
async def roster_socket(path_value: str | None, snapshot=_live_snapshot):
    if not path_value:
        yield
        return
    if os.name != "posix":
        raise ValueError("Roster sockets require a Unix controller")
    path = Path(path_value)
    _prepare(path)

    async def serve(_reader, writer):
        try:
            result = await asyncio.wait_for(asyncio.to_thread(snapshot), timeout=3)
            rows = [{key: row.get(key) for key in _FIELDS} for row in result["machines"]]
            response = json.dumps({"ok": True, "machines": rows}, allow_nan=False).encode() + b"\n"
            writer.write(response)
            await asyncio.wait_for(writer.drain(), timeout=3)
        except (OSError, ValueError, TypeError, KeyError, TimeoutError):
            # Fail closed; the reader treats an empty/incomplete result as unavailable.
            pass
        finally:
            writer.close()
            with suppress(OSError):
                await writer.wait_closed()

    server = await asyncio.start_unix_server(serve, path=str(path))
    try:
        path.chmod(0o600)
        yield
    finally:
        server.close()
        await server.wait_closed()
        path.unlink(missing_ok=True)
