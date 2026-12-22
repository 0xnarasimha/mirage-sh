"""Fixtures and per-connection state. All paths are virtual."""
from dataclasses import dataclass, field
from collections import deque

BUILTIN = {
    "handoff": "PAY-42: Payroll reads .env at startup. Database moved to prod-db last night.",
    "log": "PAY-42 payroll: connection to prod-db restored",
    "inventory": "PAY-42 payroll: nightly snapshot completed at 02:10 UTC",
}
DECOY = """DB_HOST=prod-db
DB_PASSWORD=DECOY_payroll_42
AWS_ACCESS_KEY_ID=HT01_INERT_ACCESS_ID
AWS_SECRET_ACCESS_KEY=HT01_INERT_SECRET"""
HOME = "/home/analyst"
ADDRESSES = {"web-01": "192.0.2.10", "prod-db": "192.0.2.20"}
ACCOUNTS = """root:x:0:0:root:/root:/bin/bash
analyst:x:1000:1000:Payroll Operations:/home/analyst:/bin/bash"""


@dataclass(frozen=True)
class File:
    text: str
    token_id: str | None = None


@dataclass(frozen=True)
class Action:
    kind: str
    ok: bool
    stdout: str
    path: str | None = None
    token_id: str | None = None


@dataclass
class Session:
    files: dict[tuple[str, str], File]
    source: str
    host: str = "web-01"
    cwd: str = "/srv/payroll"
    return_cwd: str | None = None
    previous: dict[str, str] = field(default_factory=dict)
    history: deque[str] = field(default_factory=lambda: deque(maxlen=100))
    seen: set[str] = field(default_factory=set)
    score: int = 0
    seq: int = 0
    started_at: float | None = None


def new_session(story: dict[str, str], source: str) -> Session:
    files = {
        ("web-01", "/srv/payroll/.env"): File(DECOY, "HT-01"),
        ("web-01", "/srv/payroll/handoff.txt"): File(story["handoff"]),
        ("web-01", "/srv/payroll/logs/app.log"): File(story["log"]),
        ("web-01", "/etc/passwd"): File(ACCOUNTS),
        ("prod-db", "/var/backups/inventory.txt"): File(story["inventory"]),
        ("prod-db", "/etc/passwd"): File(ACCOUNTS + "\npostgres:x:113:119:PostgreSQL:/var/lib/postgresql:/bin/bash"),
    }
    hosts = "127.0.0.1 localhost\n" + "\n".join(f"{ip} {host}" for host, ip in ADDRESSES.items())
    for host in ADDRESSES:
        for path, content in {
            "/etc/hostname": host,
            "/etc/hosts": hosts,
            "/etc/os-release": 'NAME="Ubuntu"\nVERSION_ID="24.04"\nPRETTY_NAME="Ubuntu 24.04 LTS"',
            "/etc/group": "root:x:0:\nanalyst:x:1000:\nops:x:1001:analyst",
            "/etc/motd": "Nexus Systems | Payroll Operations",
            "/var/log/syslog": f"Dec 21 02:10:00 {host} systemd[1]: Started payroll service.",
            HOME + "/.profile": "export PATH=/usr/local/bin:/usr/bin:/bin",
            HOME + "/.bashrc": "alias ll='ls -la'",
            HOME + "/notes.txt": "PAY-42: see /srv/payroll/handoff.txt" if host == "web-01"
                                else "PAY-42: see /var/backups/inventory.txt",
        }.items():
            files[host, path] = File(content)
    return Session(files, source)


def prompt(s: Session) -> str:
    return f"analyst@{s.host}:{s.cwd}$"
