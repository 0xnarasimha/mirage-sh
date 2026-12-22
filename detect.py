from world import Action, Session


def classify(s: Session, action: Action) -> dict:
    evidence, points = None, 0
    if not action.ok:
        stage = "Unrecognized"
    elif action.token_id:
        stage, evidence, points = "Credential Access", action.token_id, 60
    elif action.kind in {"cat", "head", "tail", "grep"} and action.path == "/etc/passwd":
        stage, evidence, points = "Discovery", "accounts", 10
    elif action.kind in {"ls", "pwd", "whoami", "hostname", "ps", "uname", "id",
                         "ip", "who", "uptime", "env", "df", "free", "groups"}:
        stage, evidence, points = "Reconnaissance", "survey", 5
    elif action.kind == "ssh":
        stage, evidence, points = "Lateral Movement", "pivot", 25
    else:
        stage = "Navigation"
    delta, alert = 0, None
    if evidence and evidence not in s.seen:
        s.seen.add(evidence)
        delta = min(100 - s.score, points)
        s.score += delta
        alert = action.token_id
    return dict(stage=stage, delta=delta, score=s.score, alert=alert,
                token_hits=sum(key.startswith("HT-") for key in s.seen))
