"""A single ordered stream for the local shell, browser and paired SSH client."""
import asyncio
import time
from collections.abc import Awaitable, Callable

from detect import classify
from sim import simulate
from world import Session, prompt


def valid_line(text: object) -> bool:
    return (isinstance(text, str) and 0 < len(text) <= 256 and text.isascii()
            and text.isprintable() and bool(text.strip()))


def execute(s: Session, text: str, transport: str) -> dict:
    if not valid_line(text):
        return {"type": "error", "message": "Expected 1–256 printable ASCII characters."}
    now = time.monotonic()
    if s.started_at is None:
        s.started_at = now
    s.seq += 1
    s.history.append(text)
    host, before = s.host, prompt(s)
    action = simulate(s, text)
    result = dict(type="result", id=s.seq, host=host, command=text, transport=transport,
                  stdout=action.stdout[:4096], prompt=prompt(s), before=before,
                  ok=action.ok, kind=action.kind, path=action.path,
                  elapsed_ms=int((now - s.started_at) * 1000), **classify(s, action))
    result["log"] = log_line(result)
    return result


def log_line(e: dict) -> str:
    seconds = e["elapsed_ms"] // 1000
    ts = f"{seconds//60:02d}:{seconds%60:02d}"
    alert = f"\n  ALERT {e['alert']} read {e['path']}" if e["alert"] else ""
    return (f"{ts}  #{e['id']} {e['transport']} {e['host']} $ {e['command']}\n"
            f"  {e['stage']}  +{e['delta']}  risk={e['score']}/100  hits={e['token_hits']}{alert}")


class Room:
    def __init__(self, session: Session, emit: Callable[[dict], Awaitable[None]]):
        self.session = session
        self.emit = emit
        self.lock = asyncio.Lock()

    async def submit(self, text: str, transport: str) -> dict:
        async with self.lock:
            event = execute(self.session, text, transport)
            if event["type"] == "result":
                await self.emit(event)
            return event
