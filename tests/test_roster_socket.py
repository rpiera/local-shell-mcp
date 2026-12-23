import asyncio
import json
import socket
import stat

import pytest

from local_shell_mcp.roster_socket import roster_socket


def snapshot():
    return {"machines": [{"name": "worker", "status": "online", "last_seen_age_s": 1,
                          "offline_after_s": 60, "token": "must-not-be-returned", "info": {"private": True}}]}


def test_socket_read_only_fields_and_cleanup(tmp_path):
    async def run():
        path = tmp_path / "private" / "roster.sock"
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


def test_disabled_and_unsafe_paths(tmp_path):
    async def run():
        async with roster_socket(None, snapshot):
            pass
        shared = tmp_path / "shared"
        shared.mkdir(mode=0o755)
        shared.chmod(0o755)
        with pytest.raises(PermissionError):
            async with roster_socket(str(shared / "sock"), snapshot):
                pass
        private = tmp_path / "private"
        private.mkdir(mode=0o700)
        target = private / "data"
        target.write_text("unchanged")
        with pytest.raises(PermissionError):
            async with roster_socket(str(target), snapshot):
                pass
        assert target.read_text() == "unchanged"
    asyncio.run(run())


def test_stale_socket_recovery_and_live_socket_protection(tmp_path):
    async def run():
        private = tmp_path / "private"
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
