import asyncio
from prompt_toolkit.input.defaults import create_pipe_input
from prompt_toolkit.output import DummyOutput

from world import BUILTIN


def test_linux_terminal_keeps_alerts_when_shell_is_cleared():
    from mirage import Console

    async def exercise():
        with create_pipe_input() as keyboard:
            ui = Console(("builtin", BUILTIN), None, input=keyboard, output=DummyOutput())
            assert not ui.shell and not ui.log
            async with asyncio.timeout(4):
                with ui:
                    keyboard.send_text("cat .env\rclear\r")
                    task = asyncio.create_task(ui.app.run_async())
                    while len(ui.log) < 2:
                        await asyncio.sleep(0.01)
                    assert not ui.shell and "HT-01" in ui.log[0]
                    keyboard.send_text("ls -al /etc\r")
                    while len(ui.log) < 3:
                        await asyncio.sleep(0.01)
                    assert "hostname" in ui.shell[-1]
                    keyboard.send_bytes(b"\x04")
                    await task

    asyncio.run(exercise())


def test_reject_controls_and_non_ascii():
    from events import execute
    from world import new_session
    session = new_session(BUILTIN, "builtin")
    for text in ["\033c", "ls\npwd", "a"*257, "–"]:
        assert execute(session, text, "local")["type"] == "error"
    assert session.seq == 0
