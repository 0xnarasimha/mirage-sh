"""Exercise the listening server over loopback with real SSH channels."""
import asyncio

import asyncssh
import pytest

from world import BUILTIN, new_session


def test_loopback_ssh_is_scoped_and_virtual():
    asyncio.run(check_session())


async def check_session():
    from events import Room
    from ssh_decoy import Listener
    events = []

    async def emit(e):
        events.append(e)

    room = Room(new_session(BUILTIN, "builtin"), emit)
    async with Listener(port=0) as listener:
        with listener.pair(room) as pairing:
            opts = dict(host="127.0.0.1", port=listener.port, config=None,
                        known_hosts=str(listener.known_hosts), client_keys=[], agent_path=None)
            with pytest.raises(asyncssh.PermissionDenied):
                async with asyncssh.connect(**opts, username="unknown"):
                    pytest.fail("unknown pairing accepted")
            async with asyncssh.connect(**opts, username=pairing.username) as client:
                result = await client.run("cat .env", check=True)
                assert "DB_HOST=prod-db" in result.stdout
                assert events[-1]["transport"] == "ssh" and events[-1]["alert"] == "HT-01"
                assert (await room.submit("cat .env", "local"))["delta"] == 0
                assert (await client.run("cat /proc/version")).exit_status != 0
                with pytest.raises(asyncssh.ChannelOpenError):
                    await client.open_connection("127.0.0.1", 8000)
                with pytest.raises(asyncssh.Error):
                    await client.start_sftp_client()
                async with client.create_process() as shell:
                    shell.stdin.write("cd logs\ncat app.log\nexit\n")
                    stdout, _ = await asyncio.wait_for(shell.communicate(), 3)
                    assert "PAY-42" in stdout
                    assert room.session.cwd == "/srv/payroll/logs"
        with pytest.raises(asyncssh.PermissionDenied):
            async with asyncssh.connect(**opts, username=pairing.username):
                pytest.fail("expired pairing accepted")
    assert not listener.known_hosts.exists()
