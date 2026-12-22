"""Native two-pane terminal. The operator console and SSH share one virtual session."""
import argparse
import asyncio
import sys
from collections import deque
from contextlib import ExitStack, nullcontext

from prompt_toolkit.application import Application
from prompt_toolkit.data_structures import Point
from prompt_toolkit.history import InMemoryHistory
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout import HSplit, Layout, VSplit, Window
from prompt_toolkit.layout.controls import FormattedTextControl
from prompt_toolkit.layout.dimension import Dimension
from prompt_toolkit.widgets import TextArea

from events import Room, execute
from ssh_decoy import Listener
from story import generate_story
from world import BUILTIN, new_session, prompt


def pane(lines, *, monitor=False):
    def content():
        chunks = []
        for i, entry in enumerate(lines):
            if i:
                chunks.append(("", "\n"))
            color = ""
            if monitor:
                color = "bold fg:ansired" if "\n  ALERT " in entry else "fg:ansicyan"
            chunks.append((color, entry))
        return chunks

    def bottom():
        last = lines[-1].split("\n")[-1] if lines else ""
        return Point(x=max(0, len(last) - 1), y=max(0, sum(t.count("\n")+1 for t in lines)-1))

    return Window(FormattedTextControl(content, get_cursor_position=bottom),
                  wrap_lines=True, always_hide_cursor=True, dont_extend_height=not monitor,
                  ignore_content_width=True, height=Dimension(min=0))


class Console:
    def __init__(self, snapshot, listener, **terminal):
        self.snapshot = snapshot
        self.listener = listener
        self.connections = ExitStack()
        self.shell = deque(maxlen=100)
        self.log = deque(maxlen=100)
        self.input = TextArea(
            multiline=False, wrap_lines=False, history=InMemoryHistory(),
            prompt=lambda: [("bold fg:ansigreen", prompt(self.room.session) + " ")],
            accept_handler=self.enter,
        )
        left = HSplit([pane(self.shell), self.input, Window(height=Dimension(min=0))],
                      width=Dimension(weight=1))
        right = pane(self.log, monitor=True)
        right.width = Dimension(weight=1)
        layout = VSplit([left, Window(width=1, char="│", style="fg:ansibrightblack"),
                         Window(width=1), right])
        keys = KeyBindings()

        @keys.add("c-d")
        def quit_console(event):
            event.app.exit()

        @keys.add("c-c")
        def interrupt(event):
            self.input.buffer.reset()

        @keys.add("c-l")
        def clear(event):
            self.shell.clear()

        self.app = Application(layout=Layout(layout, focused_element=self.input),
                               key_bindings=keys, full_screen=True, **terminal)

    def __enter__(self):
        self.reset()
        return self

    def __exit__(self, *exc):
        self.connections.close()

    def reset(self):
        self.connections.close()
        self.shell.clear()
        self.log.clear()
        self.input.buffer.history = InMemoryHistory()
        source, files = self.snapshot
        self.room = Room(new_session(files, source), self.on_ssh)
        self.pairing = self.connections.enter_context(self.listener.pair(self.room)) if self.listener else None

    async def on_ssh(self, event):
        self.show(event)
        self.app.invalidate()

    def show(self, event):
        if event["type"] == "error":
            self.shell.append(event["message"])
            return
        if event["kind"] == "clear":
            self.shell.clear()
        else:
            entry = f"{event['before']} {event['command']}"
            if event["stdout"]:
                entry += "\n" + event["stdout"]
            self.shell.append(entry)
        self.log.append(event["log"])

    def enter(self, buffer):
        text = buffer.text
        if not text.strip():
            return False
        if text == ":reset":
            self.reset()
        elif text == ":ssh":
            self.log.append(self.pairing.command if self.pairing else "SSH disabled. Start with --ssh.")
        elif text == ":status":
            self.log.append(f"source={self.snapshot[0]}  ssh={'127.0.0.1:8022' if self.pairing else 'off'}")
        else:
            event = execute(self.room.session, text, "local")
            self.show(event)
            if event.get("kind") == "logout":
                self.app.exit()
            elif text == "help":
                self.shell.append(":ssh   :status   :reset   Ctrl+D quit")
        return False


async def main(args):
    story = None
    if args.ai:
        print("Preparing decoy files with OpenCode…", file=sys.stderr)
        story = await generate_story()
        if not story:
            print("Using built-in files. Check :status in the console.", file=sys.stderr)
    snapshot = ("opencode", story) if story else ("builtin", BUILTIN)
    async with Listener() if args.ssh else nullcontext() as listener:
        with Console(snapshot, listener) as ui:
            await ui.app.run_async()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="MIRAGE-SH | terminal deception console")
    parser.add_argument("--ssh", action="store_true", help="enable paired SSH on 127.0.0.1:8022")
    parser.add_argument("--ai", action="store_true", help="prepare virtual files with OpenCode once")
    options = parser.parse_args()
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        parser.error("run inside an interactive terminal")
    try:
        asyncio.run(main(options))
    except (KeyboardInterrupt, EOFError):
        pass
    except OSError as exc:
        parser.exit(1, f"Cannot start console: {exc}\n")
