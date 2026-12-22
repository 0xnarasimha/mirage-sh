"""Optional loopback-only SSH transport. No login shell, SFTP or forwarding."""
import asyncio
import secrets
import shlex
import tempfile
from contextlib import contextmanager
from pathlib import Path

import asyncssh

from events import Room
from world import prompt


class Pairing:
    """An expiring capability for a single console, held in a private SSH config."""

    def __init__(self, room: Room):
        self.room = room
        self.username = "m" + secrets.token_hex(14)
        self.connection = None

    async def run(self, stdin, stdout, stderr):
        channel = stdout.channel
        if channel.get_subsystem():
            channel.exit(1)
            return

        async def line(text):
            event = await self.room.submit(text, "ssh")
            if event["type"] == "error":
                stderr.write("Invalid command\n")
                return 2
            if event["stdout"]:
                stdout.write(event["stdout"] + "\n")
            if event["kind"] == "logout":
                return -1
            return 0 if event["ok"] else 1

        command = channel.get_command()
        if command is not None:
            channel.exit(max(0, await line(command)))
            return
        pending = ""
        stdout.write(prompt(self.room.session) + " ")
        try:
            while chunk := await asyncio.wait_for(stdin.read(257), timeout=300):
                pending += chunk
                while "\n" in pending:
                    text, pending = pending.split("\n", 1)
                    text = text.removesuffix("\r")
                    if text and await line(text) < 0:
                        channel.exit(0)
                        return
                    stdout.write(prompt(self.room.session) + " ")
                    await stdout.drain()
                if len(pending) > 256:
                    stderr.write("Line too long\n")
                    channel.exit(2)
                    return
        except (TimeoutError, asyncssh.SignalReceived, asyncssh.BreakReceived):
            pass
        channel.exit(0)


class DecoyServer(asyncssh.SSHServer):
    def __init__(self, listener):
        self.listener = listener
        self.pairing = None

    def connection_made(self, conn):
        self.conn = conn
        self.listener.clients.add(conn)

    def begin_auth(self, username):
        # AsyncSSH uses False for immediate acceptance. Every other username
        # requires authentication, with all credential mechanisms disabled.
        pairing = self.listener.rooms.get(username)
        if pairing is None or pairing.connection is not None:
            return True
        pairing.connection = self.conn
        self.pairing = pairing
        return False

    def session_requested(self):
        if not self.pairing or self.pairing.connection is not self.conn:
            return False
        return self.pairing.run

    def connection_lost(self, exc):
        self.listener.clients.discard(self.conn)
        if self.pairing and self.pairing.connection is self.conn:
            self.pairing.connection = None


class Listener:
    def __init__(self, port=8022):
        self.port = port
        self.rooms = {}
        self.clients = set()

    async def __aenter__(self):
        key = asyncssh.generate_private_key("ssh-ed25519")
        self.server = await asyncssh.create_server(
            lambda: DecoyServer(self), "127.0.0.1", self.port, config=None,
            server_host_keys=[key], password_auth=False, public_key_auth=False,
            kbdint_auth=False, host_based_auth=False, gss_auth=False, gss_kex=False,
            agent_forwarding=False, x11_forwarding=False, allow_scp=False,
            login_timeout=10, max_sessions=1, max_startups=8, max_auth_tries=1,
            line_history=50, max_line_length=256, rdns_lookup=False,
        )
        self.port = self.server.get_port()
        self.temp = tempfile.TemporaryDirectory(prefix="mirage-")
        self.known_hosts = Path(self.temp.name) / "known_hosts"
        self.known_hosts.write_bytes(f"[127.0.0.1]:{self.port} ".encode() + key.export_public_key())
        return self

    @contextmanager
    def pair(self, room: Room):
        pair = Pairing(room)
        config = self.known_hosts.with_name(secrets.token_hex(5))
        config.write_text(
            f"Host mirage\n  HostName 127.0.0.1\n  Port {self.port}\n  User {pair.username}\n"
            f'  UserKnownHostsFile "{self.known_hosts}"\n  StrictHostKeyChecking yes\n'
            "  BatchMode yes\n  IdentityAgent none\n  PubkeyAuthentication no\n"
            "  PasswordAuthentication no\n  KbdInteractiveAuthentication no\n"
        )
        pair.command = f"ssh -F {shlex.quote(str(config))} mirage"
        self.rooms[pair.username] = pair
        try:
            yield pair
        finally:
            self.rooms.pop(pair.username, None)
            config.unlink(missing_ok=True)
            if pair.connection:
                pair.connection.close()
                pair.connection = None

    async def __aexit__(self, *_):
        self.server.close()
        await self.server.wait_closed()
        for client in tuple(self.clients):
            client.close()
        self.temp.cleanup()
