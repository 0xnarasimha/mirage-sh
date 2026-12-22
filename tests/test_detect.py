def test_failed_read_scores_zero():
    from world import new_session, BUILTIN, Action
    from detect import classify
    s = new_session(BUILTIN, "builtin")
    result = classify(s, Action("cat", False, ".env", token_id="HT-01"))
    assert result["score"] == 0 and result["alert"] is None


def test_stage_totals():
    from world import new_session, BUILTIN
    from sim import simulate
    from detect import classify
    s = new_session(BUILTIN, "builtin")
    lines = ["ls -la", "cat handoff.txt", "cat .env", "cat ./.env", "cat /etc/passwd",
             "ssh prod-db", "cat inventory.txt", "exit"]
    results = [classify(s, simulate(s, cmd)) for cmd in lines]
    assert [r["score"] for r in results] == [5, 5, 65, 65, 75, 100, 100, 100]
    assert results[5]["stage"] == "Lateral Movement"
    assert results[4]["stage"] == "Discovery"
    assert results[0]["stage"] == "Reconnaissance"
