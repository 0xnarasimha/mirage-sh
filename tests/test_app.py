import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

ORIGIN = {"origin": "http://127.0.0.1:8000"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("MIRAGE_STORY", "builtin")
    from app import app

    with TestClient(app) as c:
        yield c


def send(ws, text):
    ws.send_json({"type": "command", "text": text})
    return ws.receive_json()


def test_ready(client):
    assert client.get("/").status_code == 200
    with client.websocket_connect("/ws", headers=ORIGIN) as ws:
        assert ws.receive_json() == dict(type="ready", score=0, token_hits=0,
            elapsed_ms=0, prompt="analyst@web-01:/srv/payroll$", source="builtin")


def test_decoy_once(client):
    with client.websocket_connect("/ws", headers=ORIGIN) as ws:
        ws.receive_json()
        for n, path in enumerate((".env", "./.env", "/srv/payroll/.env"), 1):
            event = send(ws, "cat " + path)
            assert event["id"] == n
            assert event["stage"] == "Credential Access"
            assert event["score"] == 60 and event["token_hits"] == 1
            assert (event["delta"], event["alert"]) == ((60, "HT-01") if n == 1 else (0, None))
            if n == 1:
                first = event["stdout"]
                assert "HT01_INERT_ACCESS_ID" in first
            assert event["stdout"] == first


def test_bad_origin(client):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws", headers={"origin":"https://example.invalid"}):
            pytest.fail("Unexpected origin accepted")


def test_invalid_messages(client):
    with client.websocket_connect("/ws", headers=ORIGIN) as ws:
        ws.receive_json()
        ws.send_text("{")
        assert ws.receive_json()["type"] == "error"
        for text in (5, "", "  ", "a\nb", "a"*257, "<\x00>"):
            assert send(ws, text)["type"] == "error"
        ws.send_json({"type":"command", "text":"cat .env", "score":100})
        assert ws.receive_json()["type"] == "error"
        assert send(ws, "ls")["id"] == 1
        ws.send_bytes(b"ls")
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()


def test_two_tabs(client):
    with client.websocket_connect("/ws", headers=ORIGIN) as a, client.websocket_connect("/ws", headers=ORIGIN) as b:
        a.receive_json()
        b.receive_json()
        send(a, "cat .env")
        send(a, "ssh prod-db")
        result = send(b, "help")
        assert (result["score"], result["token_hits"], result["host"]) == (0, 0, "web-01")


def test_bare_terminal_and_event_stream(client):
    text = client.get("/").text
    assert "<button" not in text and "dashboard" not in text.lower()
    with client.websocket_connect("/ws", headers=ORIGIN) as ws:
        assert "ssh" not in ws.receive_json()
        event = send(ws, "cat .env")
        assert "ALERT HT-01 read /srv/payroll/.env" in event["log"]
        assert event["transport"] == "web"
