"""Windowed City inbox. Source tables are read from a single Office snapshot."""

import json
import time


def inbox(db, s, days):
    if type(days) is not int or days not in (1, 7, 30):
        raise ValueError("invalid_window")
    now = time.time()
    start = now - days * 86400
    rows = []
    for row in db.execute(
        """SELECT c.task,c.scope,c.project,c.released,c.due,c.review_run,
        t.created_at,t.status,t.run_id,t.review_note,t.artifact,t.verdict
        FROM city_cards c JOIN office_task t ON t.id=c.task
        WHERE t.created_at BETWEEN ? AND ? ORDER BY c.task DESC""",
        (start, now),
    ):
        item = dict(row)
        plan = json.loads(item.pop("scope"))
        item.update(
            goal=plan["goal"],
            evidence=plan.get("evidence"),
            reviewer=plan["reviewer"],
            owner=plan["worker"],
        )
        rows.append(item)
    runs = [
        dict(row)
        for row in db.execute(
            """SELECT run_id,agent_id,provider,model,started_at,
        status,settled_cents FROM office_run_receipts WHERE started_at BETWEEN ? AND ?
        ORDER BY started_at DESC""",
            (start, now),
        )
    ]
    failures = []
    for row in db.execute(
        """SELECT seq,ts,project,kind,detail FROM city_events
            WHERE ts BETWEEN ? AND ? AND kind IN ('turn','interrupted') ORDER BY seq DESC""",
        (start, now),
    ):
        detail = json.loads(row["detail"])
        state = detail.get("state", row["kind"])
        if state != "OK" and not detail.get("retrying"):
            failures.append(
                dict(
                    event=row["seq"],
                    ts=row["ts"],
                    project=row["project"],
                    state=state,
                    run=detail.get("run"),
                )
            )
    decisions = []
    if s["status"] == "approval":
        decisions.append("Review plan" if s["expires"] > now else "Renew expired plan")
    elif s["status"] == "review":
        decisions.append(
            "Review the draft for internal acceptance"
            if s.get("passed")
            else "Request a correction"
        )
    elif s["status"] in ("failed", "interrupted", "paused"):
        decisions.append("Inspect " + s["status"] + " work")
    for row in db.execute(
        "SELECT run_id FROM office_run_receipts WHERE status!='settled'"
    ):
        decisions.append("Reconcile open receipt " + row[0])
    if s.get("stopped"):
        decisions.append("Review the workspace pause before resuming")
    pending = s.get("schedule")
    if pending and pending.get("paused"):
        decisions.append("Inspect suspended schedule")
    heartbeat = db.execute("SELECT ts FROM city_heartbeat WHERE id=1").fetchone()
    return dict(
        schema="city-reports/1",
        asOf=now,
        start=start,
        days=days,
        revision=s["revision"],
        heartbeat=heartbeat[0] if heartbeat else None,
        scheduled=bool(pending),
        sources=[
            "Office tasks and board",
            "Run receipts",
            "City events",
            "Current approvals",
        ],
        jobs=rows,
        runs=runs,
        failures=failures,
        decisions=decisions,
        accepted=sum(bool(t["released"]) for t in rows),
        settled=sum(
            r["settled_cents"]
            for r in runs
            if r["settled_cents"] is not None and r["status"] == "settled"
        ),
        unknown=sum(
            r["settled_cents"] is None or r["status"] != "settled" for r in runs
        ),
    )
