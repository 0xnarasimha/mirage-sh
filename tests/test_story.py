import asyncio
import json
import threading

import pytest

from world import BUILTIN


def test_valid_story():
    from story import validate_story
    assert validate_story(json.dumps(BUILTIN)) == BUILTIN


@pytest.mark.parametrize("change", [
    {"log": "PAY-42: no host"}, {"handoff": 2}, {"extra": "field"},
    {"inventory": "PAY-42 payroll <script>"}, {"handoff": "prod-db .env PAY-42" + "a"*180},
    {"inventory": "PAY-42 payroll https://example.invalid"}
])
def test_invalid_story_falls_back(change):
    from story import validate_story
    assert validate_story(json.dumps(BUILTIN | change)) is None
    assert validate_story("invalid JSON") is None
    assert validate_story("[]") is None


def test_timeout(monkeypatch):
    import story

    class Child:
        returncode = None
        reaped = False

        async def communicate(self):
            await asyncio.Event().wait()

        def kill(self):
            self.returncode = -9

        async def wait(self):
            self.reaped = True

    child = Child()

    async def start(*args, **kwargs):
        assert args[:4] == ("opencode", "run", "--agent", "mirage-writer")
        assert "--auto" not in args
        return child

    monkeypatch.setattr(asyncio, "create_subprocess_exec", start)
    monkeypatch.setattr(story, "TIMEOUT", 0.01)
    assert asyncio.run(story.generate_story()) is None
    assert child.reaped and child.returncode == -9


def test_existing_socket_keeps_snapshot(monkeypatch):
    import app
    from fastapi.testclient import TestClient

    started = threading.Event()
    release = threading.Event()
    done = threading.Event()
    calls = []

    async def generate():
        calls.append(1)
        started.set()
        await asyncio.to_thread(release.wait, 3)
        asyncio.get_running_loop().call_soon(done.set)
        return BUILTIN | {"handoff": "PAY-42 alternate .env prod-db"}

    monkeypatch.setenv("MIRAGE_STORY", "opencode")
    monkeypatch.setattr(app, "generate_story", generate)
    headers = {"origin": "http://127.0.0.1:8000"}
    with TestClient(app.app) as client:
        assert started.wait(2)
        with client.websocket_connect("/ws", headers=headers) as first:
            assert first.receive_json()["source"] == "builtin"
            release.set()
            assert done.wait(2)
            with client.websocket_connect("/ws", headers=headers) as second:
                assert second.receive_json()["source"] == "opencode"
                for sock in (first, second):
                    sock.send_json({"type":"command", "text":"cat handoff.txt"})
                assert first.receive_json()["stdout"] == BUILTIN["handoff"]
                assert "alternate" in second.receive_json()["stdout"]
    assert len(calls) == 1
