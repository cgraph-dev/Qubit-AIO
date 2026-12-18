"""Mansion meeting records, native task projections and approved daily occurrences."""

from datetime import datetime, timedelta
import json
import re
from zoneinfo import ZoneInfo
from . import work


def migrate(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS city_meetings(
          project TEXT PRIMARY KEY, summary TEXT NOT NULL, recorded REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS city_cards(
          task INTEGER PRIMARY KEY REFERENCES office_task(id), project TEXT NOT NULL,
          owner INTEGER NOT NULL REFERENCES office_agent(id), reviewer INTEGER NOT NULL REFERENCES office_agent(id),
          due REAL NOT NULL, scope TEXT NOT NULL, grant TEXT NOT NULL, occurrence TEXT UNIQUE NOT NULL,
          review_run TEXT, released REAL, CHECK(owner <> reviewer));
        CREATE TABLE IF NOT EXISTS city_heartbeat(id INTEGER PRIMARY KEY CHECK(id=1), ts REAL NOT NULL);
    """)


def agenda(s, a):
    guests = a.get("guests", ["editor", "analyst"])
    if (
        not isinstance(guests, list)
        or not 1 <= len(guests) <= 2
        or any(g not in ("editor", "analyst") for g in guests)
        or len(set(guests)) != len(guests)
    ):
        raise ValueError("invalid_guests")
    sources = a.get("sources", "")
    if not isinstance(sources, str) or len(sources) > 4000:
        raise ValueError("invalid_sources")
    s["invited"] = ["nora", *guests]
    s["sources"] = sources.strip()
    s["rounds"] = (
        (["proposal"] if "editor" in guests else [])
        + (["counterpoint"] if "analyst" in guests else [])
        + (["discussion"] if len(guests) == 2 else [])
        + ["decision"]
    )
    return s["rounds"][0]


def minutes(db, s, now):
    turns = s["meeting"]
    summary = dict(
        project=s["project"],
        agenda=s["goal"],
        sources=s.get("sources", ""),
        participants={slug: s["seats"][slug] for slug in s.get("invited", s["seats"])},
        decision=turns[-1]["text"],
        thread=turns,
    )
    # Preserve the exact response when a participant omits a requested heading.
    for field in ("dissent", "questions"):
        summary[field] = [
            dict(author=t["author"], text=line.split(":", 1)[1].strip())
            for t in turns
            if t.get("run")
            for line in t["text"].replace("**", "").splitlines()
            if re.match(r"^\s*[-* ]*" + field + r"\s*:", line, re.I)
        ]
    db.execute(
        "INSERT INTO city_meetings VALUES(?,?,?)",
        (s["project"], json.dumps(summary), now),
    )


def preferences(a):
    hours = a.get("hours", 24)
    if type(hours) is not int or not 1 <= hours <= 720:
        raise ValueError("invalid_deadline")
    rule = a.get("repeat")
    if rule is not None:
        if not isinstance(rule, dict) or set(rule) != {
            "time",
            "zone",
            "missed",
            "count",
        }:
            raise ValueError("invalid_schedule")
        if (
            type(rule["count"]) is not int
            or not 1 <= rule["count"] <= 30
            or rule["missed"] not in ("skip", "once")
            or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", rule["time"])
        ):
            raise ValueError("invalid_schedule")
        try:
            ZoneInfo(rule["zone"])
        except (KeyError, ValueError, TypeError):
            raise ValueError("invalid_timezone") from None
    return dict(hours=hours, repeat=rule)


def next_slot(rule, now):
    """First occurrence after now. Skip nonexistent local times, use first fold only."""
    zone = ZoneInfo(rule["zone"])
    today = datetime.fromtimestamp(now, zone).date()
    h, m = map(int, rule["time"].split(":"))
    for offset in range(4):
        day = today + timedelta(days=offset)
        local = datetime(day.year, day.month, day.day, h, m, tzinfo=zone)
        stamp = local.timestamp()
        if stamp > now and datetime.fromtimestamp(stamp, zone) == local:
            return stamp
    raise ValueError("invalid_schedule")


def activate(cfg, db, s, now, occurrence):
    p = s["plan"]
    from .city_pilots import TITLES, FILES

    kind = s.get("pilot")
    tid = work.create(
        cfg,
        TITLES.get(kind, "Draft correspondence"),
        brief=p["goal"],
        exit_check="test -s " + FILES.get(kind, "letter.md"),
        department_id=s["department"],
        created_by=p["reviewer"],
        turn_budget=3,
        confirmed=True,
        transaction=db,
    )["id"]
    if s["tasks"]:
        db.execute(
            "UPDATE office_task SET status='abandoned',closed_at=? WHERE id=? AND status='fixing'",
            (now, s["tasks"][-1]),
        )
    s["tasks"].append(tid)
    due = now + p.get("hours", 24) * 3600
    db.execute(
        "INSERT INTO city_cards(task,project,owner,reviewer,due,scope,grant,occurrence) VALUES(?,?,?,?,?,?,?,?)",
        (
            tid,
            s["project"],
            p["worker"],
            p["reviewer"],
            due,
            json.dumps(p),
            s["grant"],
            occurrence,
        ),
    )
    s.update(
        due=due,
        retries=0,
        retryAt=0,
        status="queued",
        phase="write",
        error="",
        lease="",
    )


def approve(cfg, db, s, now):
    if s.get("schedule"):
        raise ValueError("existing_schedule")
    rule = s["plan"].get("repeat")
    if rule:
        s["schedule"] = dict(
            rule=rule,
            next=next_slot(rule, now),
            left=rule["count"],
            grant=s["grant"],
            plan=s["plan"],
            paused=False,
        )
    activate(cfg, db, s, now, s["grant"] + ":first")


def due(cfg, db, s, now):
    rule = s.get("schedule")
    if (
        not rule
        or rule["paused"]
        or rule["next"] > now
        or s["status"] not in {"idle", "accepted"}
    ):
        return None
    slot = rule["next"]
    rule["next"] = next_slot(rule["rule"], now)
    if rule["rule"]["missed"] == "skip" and now - slot >= 300:
        return "missed"
    occurrence = rule["grant"] + ":" + str(int(slot))
    s.update(
        project=occurrence,
        pilot=None,
        goal=rule["plan"]["goal"],
        plan=rule["plan"],
        grant=rule["grant"],
        tasks=[],
        artifact="",
        previous="",
        feedback="",
        meeting=[],
        sources="",
        rounds=[],
    )
    activate(cfg, db, s, now, occurrence)
    rule["left"] -= 1
    if not rule["left"]:
        s["schedule"] = None
    return "scheduled"


def project(db, s):
    heartbeat = db.execute("SELECT ts FROM city_heartbeat WHERE id=1").fetchone()
    s["heartbeat"] = heartbeat[0] if heartbeat else None
    s["minutes"] = [
        json.loads(r[0])
        for r in db.execute(
            "SELECT summary FROM city_meetings ORDER BY recorded DESC LIMIT 5"
        )
    ]
    s["board"] = []
    for row in db.execute("""SELECT c.*,t.status,t.run_id,t.review_note,t.artifact,
        r.status AS receipt,r.settled_cents AS cost,q.status AS review_receipt,q.settled_cents AS review_cost
        FROM city_cards c JOIN office_task t ON t.id=c.task
        LEFT JOIN office_run_receipts r ON r.run_id=t.run_id
        LEFT JOIN office_run_receipts q ON q.run_id=c.review_run ORDER BY c.task DESC LIMIT 30"""):
        card = dict(row)
        card["scope"] = json.loads(card["scope"])
        s["board"].append(card)
