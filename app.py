import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager, nullcontext
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse

from events import Room, valid_line
from ssh_decoy import Listener
from story import generate_story
from world import BUILTIN, new_session, prompt


async def prepare_story(server: FastAPI):
    candidate = await generate_story()
    if candidate:
        server.state.story = ("opencode", candidate)
    logging.getLogger("uvicorn.error").info("Story ready: %s", "OpenCode" if candidate else "Built-in")


@asynccontextmanager
async def lifespan(server: FastAPI):
    server.state.story = ("builtin", BUILTIN)
    task = None
    if os.getenv("MIRAGE_STORY") == "opencode":
        task = asyncio.create_task(prepare_story(server))
    try:
        ssh = os.getenv("MIRAGE_SSH") == "1"
        async with Listener() if ssh else nullcontext() as listener:
            server.state.listener = listener
            yield
    finally:
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)


@app.get("/")
async def page():
    return FileResponse(Path(__file__).with_name("index.html"), headers={
        "Cache-Control": "no-store",
        "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; connect-src ws://127.0.0.1:8000; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
    })


def parse(raw: str) -> str | None:
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or set(data) != {"type", "text"} or data["type"] != "command":
        return None
    text = data["text"]
    if valid_line(text):
        return text
    return None


@app.websocket("/ws")
async def ws(socket: WebSocket):
    if socket.headers.get("origin") != "http://127.0.0.1:8000":
        await socket.close(code=1008)
        return
    source, story = app.state.story
    session = new_session(story, source)
    room = Room(session, socket.send_json)
    listener = app.state.listener
    await socket.accept()
    try:
        with listener.pair(room) if listener else nullcontext() as pairing:
            ready = dict(type="ready", prompt=prompt(session), score=0, token_hits=0,
                         elapsed_ms=0, source=source)
            if pairing:
                ready["ssh"] = pairing.command
            await socket.send_json(ready)
            while True:
                frame = await socket.receive()
                if frame["type"] == "websocket.disconnect":
                    break
                raw = frame.get("text")
                if raw is None or len(raw.encode()) > 2048:
                    await socket.close(code=1003 if raw is None else 1009)
                    break
                text = parse(raw)
                if text is None:
                    await socket.send_json({"type": "error", "message": "Invalid command"})
                else:
                    await room.submit(text, "web")
    except WebSocketDisconnect:
        return
