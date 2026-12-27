from .flow import Call, process
from .store import seed, snapshot

CASES = [
    (1, "7", "", "invalid"),
    (2, "no_answer", "", "no_answer"),
    (3, "1", "Actually, I will not be home", "review"),
    (4, "3", "Come sometime after lunch, maybe", "clarify"),
    (5, "3", "AC leaks, near Sector 18 Metro, 9 am", "full"),
    (6, "1", "There is a burning smell from the fridge", "urgent"),
    (7, "1", "How much will the repair cost?", "unknown"),
    (8, "1", "Do not call me again", "opt_out"),
]


def check_case(before, after, call, expected, result):
    def bookings(board):
        return {v["id"]: (v["technician"], v["slot"]) for v in board["schedule"]}

    # All eight exceptions must preserve the reservation and waiting order.
    human = expected not in {"invalid", "no_answer"}
    row = next((v for v in after["schedule"] if v["id"] == call.visit), None)
    checks = {
        "decision": result["status"] == expected and bool(result["reason"]),
        "handoff": result["human"] == human and ("human" in result["route"]) == human,
        "reservations": bookings(before) == bookings(after) and before["waiting"] == after["waiting"],
        "visit": row is not None
        and row["status"] == (expected if human else "pending")
        and row["opt_out"] == (expected == "opt_out"),
        "response": any(
            str(h["event_id"]) == str(call.event_id) and h["result"] == result
            for h in after["history"]
        ),
    }
    return dict(
        visit=call.visit,
        input=call.reply or call.choice,
        expected=expected,
        actual=result["status"],
        human=result["human"],
        reason=result["reason"],
        route=result["route"],
        checks=checks,
        passed=all(checks.values()),
    )


def replay(calls):
    run = seed()
    before = snapshot(run)
    results = []
    for visit, key, text, expected in CASES:
        call = Call(visit=visit, choice=key, reply=text)
        result = process(run, call, calls)
        after = snapshot(run)
        results.append(check_case(before, after, call, expected, result))
        before = after
    return run, results


if __name__ == "__main__":
    import json
    from . import store

    store.setup()
    calls = store.collection()
    try:
        run, rows = replay(calls)
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        if not all(row["passed"] for row in rows):
            raise SystemExit(1)
    finally:
        calls.database.client.close()
