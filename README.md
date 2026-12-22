# MIRAGE-SH

MIRAGE-SH is a terminal-native deception layer for SSH intrusion exercises. It gives an operator two panes in one window: a decoy Linux shell on the left and a live detection log on the right. Every command typed in the shell — locally, in the browser console, or through a real SSH client — is classified and scored in the detection pane with no GUI charts.

![Decoy shell and detection log side by side](docs/console.png)

The virtual machines, files, users and processes are synthetic. Nothing typed in the shell runs on the host machine. The detection covers activity inside the decoy session; it does not intercept traffic to a real SSH server on port 22.

## Quick start

Requires Python 3.12+.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python mirage.py
```

That opens the two-pane console with built-in decoy files. Type `cat .env` and watch the right pane.

### With a real SSH client

```sh
.venv/bin/python mirage.py --ssh
```

Type `:ssh` in the left pane to print a one-time pairing command, then paste it into any terminal. Commands from that SSH session appear in the same shell and detection log. The listener binds to `127.0.0.1:8022` only, accepts no passwords or keys, and disables forwarding, SFTP and SCP. Run one console at a time: a second process that tries to bind 8022 exits with a clear error.

### Browser console (alternative)

```sh
MIRAGE_SSH=1 .venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 8000 --ws websockets-sansio --ws-max-size 2048 --no-access-log
```

Open http://127.0.0.1:8000/ (keep the numeric address; the origin check rejects `localhost`). Type `:ssh` in the browser terminal for a pairing command with the same behavior.

## Try it

```
ls -la                 reveal hidden files, including .env
cat handoff.txt        decoy note pointing at .env and prod-db
cat .env               Credential Access, honey-token HT-01 fires
cat ./.env             same file again: logged, score unchanged
grep -i PAY-42 handoff.txt
cat /etc/passwd        Discovery
ssh prod-db            prompt changes, Lateral Movement
cat inventory.txt      same ticket on the second host
exit                   back to web-01
```

Console helpers: `:ssh` (SSH pairing command), `:status` (story source and SSH state), `:reset` (fresh session). `Ctrl+D` quits, `Ctrl+L` clears the shell pane, `Ctrl+C` cancels the current line. Arrow keys recall history.

Supported shell commands: `ls [-alh]`, `cd`, `pwd`, `cat`, `head`, `tail`, `grep`, `whoami`, `who`, `id`, `groups`, `hostname [-I]`, `uname [-a]`, `ps [aux]`, `ip a`, `env`, `df -h`, `free -h`, `uptime`, `history`, `echo`, `clear`, `ssh prod-db`, `exit`, `help`. Path traversal is checked component by component: `cat missing/../.env` fails instead of collapsing to the decoy.

## Detection

Each executed line produces one entry: time, transport (`local`, `web`, `ssh`), host, command, stage, score delta, running risk and token hits. Scoring counts each kind of evidence once per session.

| Evidence | Stage | Points |
|---|---|---:|
| First listing or system query | Reconnaissance | +5 |
| First read of a synthetic `/etc/passwd` | Discovery | +10 |
| First read of the HT-01 decoy file (any path, `cat`/`head`/`tail`/`grep`) | Credential Access | +60 |
| First jump to `prod-db` | Lateral Movement | +25 |

Risk is capped at 100. A failed read of a missing `.env` on the other host scores nothing. An `HT-01` alert means the decoy file was read inside this session. It says nothing about copying or using a credential anywhere else.

## AI-generated decoy files

With `--ai` (native) or `MIRAGE_STORY=opencode` (web), the server asks the installed OpenCode CLI once at startup to write three fictional records — a handoff note, an application log and a host inventory — tied together by ticket `PAY-42`. It runs through a dedicated tool-denied profile (`.opencode/agents/mirage-writer.md`), sends only a fixed scenario brief, and validates the output (keys, length, required clues, no markup or URLs) before pinning it for the session. Terminal input never reaches the model, and commands never wait on it. If the CLI is missing, quota is exhausted, or output fails validation, the console uses built-in records and `:status` reports the difference. Generation may consume your OpenCode account quota.

## Safety boundaries

- Loopback only (`127.0.0.1`). Do not expose the console or SSH listener publicly.
- The shell interprets a fixed command grammar against in-memory fixtures. It has no execution bridge to a real shell, filesystem, network or SSH service.
- The SSH listener collects no credentials, disables agent/X11 forwarding and refuses SFTP/SCP and outbound connections.
- Sessions are independent and in-memory. Reset or closing the console discards them. No command transcript is written to disk by the application (OpenCode may retain its own archived generation session).
- Decoy values are inert by construction (`HT01_INERT_*`). Never type a real credential into the shell.
- Risk scores are exercise heuristics, not a calibrated probability or a formal ATT&CK mapping.

## Layout

| File | Role |
|---|---|
| `mirage.py` | Native two-pane terminal (prompt-toolkit) |
| `app.py` / `index.html` | The same console in the browser over WebSocket |
| `ssh_decoy.py` | Optional paired SSH listener on 127.0.0.1:8022 |
| `events.py` | One ordered event stream shared by all transports |
| `sim.py` / `world.py` | Virtual hosts, files, users and command interpreter |
| `detect.py` | Stage classification and one-time evidence scoring |
| `story.py` | Startup OpenCode generation, validation and fallback |

## Verification

```sh
.venv/bin/python -m pytest -q
```

The suite covers command semantics, token deduplication, console behavior, transport isolation and the SSH listener over a real loopback connection. The automated tests use a simulated CLI; live OpenCode generation depends on the account signed into the local CLI.
