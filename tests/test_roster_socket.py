import asyncio
import json
import os
import socket
import stat
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

import local_shell_mcp.roster_socket as roster_module
from local_shell_mcp.roster_socket import roster_socket


@pytest.fixture
def socket_tmp_path():
    if os.name != "posix":
        pytest.skip("Unix-domain roster sockets are supported on Unix controllers only")
    # AF_UNIX has a short path limit (104 bytes on macOS). A runner's
    # pytest tmp_path may already consume that limit before the socket name.
    with tempfile.TemporaryDirectory(prefix="lsm-roster-", dir="/tmp") as directory:
        yield Path(directory)


def test_disabled_and_unsupported_platform(monkeypatch):
    async def run():
        monkeypatch.setattr(roster_module, "os", SimpleNamespace(name="nt"))
        async with roster_socket(None, snapshot):
            pass
        with pytest.raises(ValueError, match="Unix controller"):
            async with roster_socket("unsupported.sock", snapshot):
                pass
    asyncio.run(run())


def snapshot():
    return {"machines": [{"name": "worker", "status": "online", "last_seen_age_s": 1,
                          "offline_after_s": 60, "token": "must-not-be-returned", "info": {"private": True}}]}


def test_socket_read_only_fields_and_cleanup(socket_tmp_path):
    async def run():
        path = socket_tmp_path / "private" / "roster.sock"
        async with roster_socket(str(path), snapshot):
            assert stat.S_IMODE(path.stat().st_mode) == 0o600
            assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
            reader, writer = await asyncio.open_unix_connection(str(path))
            result = json.loads(await asyncio.wait_for(reader.readline(), timeout=2))
            assert result == {"ok": True, "machines": [{"name": "worker", "status": "online",
                                                        "last_seen_age_s": 1, "offline_after_s": 60}]}
            writer.close()
            await writer.wait_closed()
        assert not path.exists()
    asyncio.run(run())


def test_unsafe_paths(socket_tmp_path):
    async def run():
        async with roster_socket(None, snapshot):
            pass
        shared = socket_tmp_path / "shared"
        shared.mkdir(mode=0o755)
        shared.chmod(0o755)
        with pytest.raises(PermissionError):
            async with roster_socket(str(shared / "sock"), snapshot):
                pass
        private = socket_tmp_path / "private"
        private.mkdir(mode=0o700)
        target = private / "data"
        target.write_text("unchanged")
        with pytest.raises(PermissionError):
            async with roster_socket(str(target), snapshot):
                pass
        assert target.read_text() == "unchanged"
    asyncio.run(run())


def test_stale_socket_recovery_and_live_socket_protection(socket_tmp_path):
    async def run():
        private = socket_tmp_path / "private"
        private.mkdir(mode=0o700)
        path = private / "sock"
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as stale:
            stale.bind(str(path))
        async with roster_socket(str(path), snapshot):
            assert path.exists()
            with pytest.raises(RuntimeError, match="already serving"):
                async with roster_socket(str(path), snapshot):
                    pass
            assert path.exists()
    asyncio.run(run())



def test_roster_fails_closed_for_invalid_snapshot(socket_tmp_path):
    async def run():
        path = socket_tmp_path / "roster.sock"
        for invalid in (lambda: {"unexpected": []}, lambda: {"machines": [{"last_seen_age_s": float("nan")}]}):
            async with roster_socket(str(path), invalid):
                reader, writer = await asyncio.open_unix_connection(str(path))
                assert await asyncio.wait_for(reader.read(), timeout=2) == b""
                writer.close()
                await writer.wait_closed()
            assert not path.exists()
    asyncio.run(run())


def test_roster_rejects_relative_path(socket_tmp_path):
    async def run():
        with pytest.raises(ValueError, match="absolute"):
            async with roster_socket("relative.sock", snapshot):
                pass
    asyncio.run(run())


def test_default_roster_snapshot(monkeypatch):
    from local_shell_mcp import remote

    monkeypatch.setattr(remote, "remote_manager", lambda: SimpleNamespace(list_machines=snapshot))
    assert roster_module._live_snapshot() == snapshot()
