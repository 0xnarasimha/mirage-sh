"""One fixed, tool-denied story request. No connection or terminal input here."""
import asyncio
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
AGENT = ROOT / ".opencode/agents/mirage-writer.md"
AGENT_DIGEST = "44565a0338c8480c349f84bb5e56be4bff99c484307fe8f22dd6016f2d74bc6e"
TIMEOUT = 20
BRIEF = (
    "Write fictional payroll records for ticket PAY-42. Return JSON with only three keys: "
    "handoff, log, inventory. Each value is one printable ASCII line under 180 characters "
    "containing PAY-42. Use terse internal operations language. The handoff must mention "
    ".env and prod-db. The log must mention prod-db. The inventory must mention payroll. "
    "No secrets, commands, markup or commentary."
)
CLUES = {"handoff": (".env", "prod-db"), "log": ("prod-db",), "inventory": ("payroll",)}


def validate_story(raw: str) -> dict[str, str] | None:
    if not raw.isascii() or len(raw) > 2048:
        return None
    try:
        story = json.loads(raw)
    except (ValueError, RecursionError):
        return None
    if not isinstance(story, dict) or story.keys() != CLUES.keys():
        return None
    for key, clues in CLUES.items():
        line = story[key]
        if not isinstance(line, str) or not (1 <= len(line) < 180) or not line.isascii() or not line.isprintable():
            return None
        if "PAY-42" not in line or not all(clue in line.lower() for clue in clues):
            return None
        if any(marker in line.lower() for marker in ("<", ">", "://", "www.", "password=", "secret=")):
            return None
    return story


async def generate_story() -> dict[str, str] | None:
    try:
        if AGENT.is_symlink() or hashlib.sha256(AGENT.read_bytes()).hexdigest() != AGENT_DIGEST:
            return None
        model = os.getenv("MIRAGE_MODEL")
        args = ["opencode", "run", "--agent", "mirage-writer", "--archived", "--format", "default"]
        if model:
            args.extend(["--model", model])
        child = await asyncio.create_subprocess_exec(
            *args, BRIEF, cwd=ROOT, stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            stdout, _ = await asyncio.wait_for(child.communicate(), TIMEOUT)
        finally:
            if child.returncode is None:
                try:
                    child.kill()
                except ProcessLookupError:
                    pass
                await child.wait()
        if child.returncode == 0:
            return validate_story(stdout.decode("ascii").strip())
    except (OSError, TimeoutError, UnicodeError):
        pass
    return None
