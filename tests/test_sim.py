import pytest


def session():
    from world import new_session, BUILTIN
    return new_session(BUILTIN, "builtin")


def test_listing_and_aliases():
    from sim import simulate
    s = session()
    assert ".env" not in simulate(s, "ls").stdout
    assert ".env" in simulate(s, "ls -la").stdout
    assert simulate(s, "cd logs").ok
    assert "PAY-42" in simulate(s, "cat app.log").stdout
    assert simulate(s, "cat ../.env").token_id == "HT-01"
    assert simulate(s, "cd ../../..").ok and s.cwd == "/"
    assert "analyst:" in simulate(s, "cat /etc/passwd").stdout
    assert not simulate(s, "cat /etc").ok
    assert not simulate(s, "cd /etc/passwd").ok


def test_pivot_and_exit():
    from sim import simulate
    s = session()
    simulate(s, "cd logs")
    assert simulate(s, "ssh prod-db").ok
    assert simulate(s, "hostname").stdout == "prod-db"
    assert "PAY-42" in simulate(s, "cat inventory.txt").stdout
    assert not simulate(s, "cat .env").ok
    assert "postgres" in simulate(s, "ps aux").stdout
    assert simulate(s, "exit").ok
    assert s.host == "web-01" and s.cwd == "/srv/payroll/logs"
    assert simulate(s, "whoami").stdout == "analyst"


@pytest.mark.parametrize("text", ["cat .env; pwd", "ssh example.invalid", "cat /proc/self/environ",
                                  "<b>test</b>", "cat .env extra", "cat .env/", "ls | cat", "cat missing/../.env"])
def test_no_host_access(text):
    from sim import simulate
    s = session()
    a = simulate(s, text)
    assert not a.ok and not a.token_id
    assert (s.host, s.cwd) == ("web-01", "/srv/payroll")


def test_directory_traversal_and_hidden_files():
    from sim import simulate
    s = session()
    assert "etc" in simulate(s, "ls /").stdout
    assert ".env" in simulate(s, "ls -alh /srv/payroll").stdout
    assert "app.log" in simulate(s, "ls -l logs").stdout
    assert "analyst" in simulate(s, "ls /home").stdout
    assert simulate(s, "cd").ok and s.cwd == "/home/analyst"
    assert simulate(s, "cd -").stdout == "/srv/payroll"
    assert simulate(s, "cd ~").ok and s.cwd == "/home/analyst"
    assert not simulate(s, "cat /etc/passwd/../hostname").ok
    assert simulate(s, "cat /etc/hostname").stdout == "web-01"
    assert simulate(s, "ssh analyst@prod-db").ok
    assert simulate(s, "cat /etc/hostname").stdout == "prod-db"
    assert "web-01" in simulate(s, "cat /etc/hosts").stdout


@pytest.mark.parametrize("command, expected", [
    ("id", "uid=1000"), ("uname -a", "web-01"), ("env", "USER=analyst"),
    ("hostname -I", "192.0.2."), ("ip a", "eth0"), ("free -h", "Mem:"),
    ("df -h", "Filesystem"), ("ps", "bash"), ("uptime", "load average"),
    ("echo .env", ".env"), ("cat /etc/os-release", "Ubuntu"),
    ("grep -i 'PAY-42' handoff.txt", "PAY-42"), ("clear", ""),
    ("ls -l .env", ".env"), ("who", "analyst"), ("pwd", "/srv/payroll")
])
def test_basic_shell_commands(command, expected):
    from sim import simulate
    result = simulate(session(), command)
    assert result.ok and expected in result.stdout and result.token_id is None


def test_every_read_path_uses_the_same_token():
    from events import execute
    s = session()
    first = execute(s, "head -n 1 .env", "local")
    assert first["alert"] == "HT-01" and first["stdout"] == "DB_HOST=prod-db"
    second = execute(s, "grep DB_HOST .env", "local")
    assert second["delta"] == 0 and second["token_hits"] == 1
    assert "AWS_SECRET" in execute(s, "tail -n 1 .env", "local")["stdout"]
    assert "head -n 1 .env" in execute(s, "history", "local")["stdout"]
    assert not execute(s, "echo .env", "local")["alert"]
