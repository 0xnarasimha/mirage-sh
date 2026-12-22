"""Read-only command interpreter for virtual hosts. No execution or host file APIs."""
import posixpath
import re
import shlex

from world import ADDRESSES, HOME, Action, File, Session

HELP = """ls [-alh] [path]   cd [path|~|-]   pwd   cat path
head|tail [-n count] path   grep [-i] text path
whoami   who   id   groups   hostname [-I]   uname [-a]
ps [aux|-ef]   ip a   env   df -h   free -h   uptime
history   echo text   clear   ssh prod-db   exit
Paths and commands operate only on the decoy filesystem."""


def directories(s: Session) -> set[str]:
    result = {"/", "/tmp", "/usr", "/usr/local", "/usr/local/bin", "/usr/bin", "/bin", "/opt"}
    for host, path in s.files:
        if host == s.host:
            while path != "/":
                path = posixpath.dirname(path)
                result.add(path)
    return result


def resolve(s: Session, raw: str) -> str:
    """Check each component before '..' can collapse it away."""
    if raw == "~" or raw.startswith("~/"):
        raw = HOME + raw[1:]
    dirs = directories(s)
    path = "/" if raw.startswith("/") else s.cwd
    for part in raw.split("/"):
        if path not in dirs:
            raise ValueError("Not a directory" if (s.host, path) in s.files else "No such file or directory")
        if part == "..":
            path = posixpath.dirname(path)
        elif part not in ("", "."):
            path = posixpath.join(path, part)
    if path not in dirs and (s.host, path) not in s.files:
        raise ValueError("No such file or directory")
    return path


def listing(s: Session, args: list[str]) -> str:
    flags = ""
    while args and args[0].startswith("-"):
        option = args.pop(0)
        if not re.fullmatch(r"-[alh]+", option):
            raise ValueError("usage: ls [-alh] [path]")
        flags += option[1:]
    if len(args) > 1:
        raise ValueError("expected one path")
    path = resolve(s, args[0] if args else ".")
    target = s.files.get((s.host, path))
    entries: dict[str, File | None] = {}
    if target:
        entries[args[0]] = target
    else:
        if "a" in flags:
            entries.update({".": None, "..": None})
        for d in directories(s) - {"/"}:
            if posixpath.dirname(d) == path:
                entries[posixpath.basename(d)] = None
        for (host, name), f in s.files.items():
            if host == s.host and posixpath.dirname(name) == path:
                name = posixpath.basename(name)
                if not name.startswith(".") or "a" in flags:
                    entries[name] = f
    if "l" not in flags:
        return "  ".join(sorted(entries))
    rows = []
    for name, f in sorted(entries.items()):
        mode = "drwxr-xr-x" if not f else "-rw-------" if f.token_id else "-rw-r--r--"
        size = str(len(f.text)) if f else ("4.0K" if "h" in flags else "4096")
        rows.append(f"{mode}  {2 if not f else 1} analyst ops {size:>5} Dec 21 02:10 {name}")
    return "\n".join(rows)


def read_file(s: Session, verb: str, args: list[str]) -> Action:
    count, insensitive = 10, False
    if verb in {"head", "tail"} and len(args) == 3 and args[0] == "-n" and args[1].isdigit():
        count = int(args[1])
        args = args[2:]
    if verb == "grep" and args[:1] == ["-i"]:
        insensitive = True
        args = args[1:]
    if len(args) != (2 if verb == "grep" else 1):
        raise ValueError("invalid arguments; see help")
    path = resolve(s, args[-1])
    file = s.files.get((s.host, path))
    if not file:
        raise ValueError("Is a directory")
    lines = file.text.splitlines()
    if verb == "head":
        lines = lines[:count]
    if verb == "tail":
        lines = lines[-count:] if count else []
    if verb == "grep":
        term = args[0]
        lines = [line for line in lines if (term.lower() in line.lower() if insensitive else term in line)]
    # The detector records the read, including a search which returned no lines.
    return Action(verb, True, "\n".join(lines), path, file.token_id)


def simulate(s: Session, text: str) -> Action:
    if not text.strip() or not re.fullmatch(r"""[a-zA-Z0-9_ ./@~'":=+-]+""", text):
        return Action("error", False, "bash: unsupported command syntax")
    verb = "bash"
    try:
        verb, *args = shlex.split(text)
        if any(not arg for arg in args):
            raise ValueError("empty argument")
        if verb in {"cat", "head", "tail", "grep"}:
            return read_file(s, verb, args)
        if verb == "ls":
            return Action(verb, True, listing(s, args))
        if verb == "cd" and len(args) <= 1:
            raw = args[0] if args else HOME
            if raw == "-" and s.host not in s.previous:
                raise ValueError("OLDPWD not set")
            path = resolve(s, s.previous[s.host] if raw == "-" else raw)
            if path not in directories(s):
                raise ValueError("Not a directory")
            s.previous[s.host], s.cwd = s.cwd, path
            return Action(verb, True, path if raw == "-" else "")
    except ValueError as exc:
        return Action(verb, False, f"{verb}: {exc}")

    ip = ADDRESSES[s.host]
    commands = {
        "pwd": s.cwd, "whoami": "analyst", "hostname": s.host, "hostname -I": ip,
        "id": "uid=1000(analyst) gid=1000(analyst) groups=1000(analyst),1001(ops)",
        "who": "analyst  pts/0  2026-12-21 02:10", "groups": "analyst ops",
        "uname": "Linux", "uname -a": f"Linux {s.host} 6.8.0-51-generic #52-Ubuntu SMP x86_64 GNU/Linux",
        "ip a": f"1: lo: <UP,LOOPBACK> inet 127.0.0.1/8\n2: eth0: <UP> inet {ip}/24",
        "env": f"HOME={HOME}\nUSER=analyst\nPWD={s.cwd}\nSHELL=/bin/bash\nHOSTNAME={s.host}",
        "df -h": "Filesystem     Size  Used Avail Use% Mounted on\n/dev/vda1       40G   12G   28G  30% /",
        "free -h": "       total   used   free\nMem:   4.0Gi  1.2Gi  2.8Gi",
        "uptime": " 08:15:47 up 7 days, 1 user, load average: 0.12, 0.09, 0.10",
        "help": HELP, "clear": "",
    }
    key = " ".join([verb, *args])
    if key in commands:
        return Action(verb, True, commands[key])
    match [verb, *args]:
        case ["history"]:
            return Action(verb, True, "\n".join(f"{n:4}  {line}" for n, line in enumerate(s.history, 1)))
        case ["echo", *_]:
            return Action(verb, True, " ".join(args))
        case ["ps"] | ["ps", "aux" | "-ef"]:
            service = "postgres  431  0.3  1.2 postgres: payroll" if s.host == "prod-db" else "www-data  328  0.1  0.6 nginx: worker process"
            return Action(verb, True, "USER      PID %CPU %MEM COMMAND\nroot        1  0.0  0.1 /sbin/init\n"
                          + service + "\nanalyst   854  0.0  0.1 -bash")
        case ["ssh", "prod-db" | "analyst@prod-db"] if s.host == "web-01":
            s.return_cwd, s.host, s.cwd = s.cwd, "prod-db", "/var/backups"
            return Action(verb, True, "Connected to prod-db.\nPayroll archive · PAY-42")
        case ["ssh", target]:
            return Action(verb, False, f"ssh: {target}: Connection refused")
        case ["exit"]:
            if not s.return_cwd:
                return Action("logout", True, "logout")
            s.host, s.cwd, s.return_cwd = "web-01", s.return_cwd, None
            return Action(verb, True, "Connection to prod-db closed.")
        case _:
            return Action("error", False, f"bash: {verb}: command not found or unsupported arguments")
