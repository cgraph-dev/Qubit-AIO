import uuid

import pytest

from voicebridge.office import city_project as city


@pytest.fixture
def profile(tmp_path, monkeypatch):
    home = tmp_path / "mansion" / str(uuid.uuid4())
    home.mkdir(mode=0o700, parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_STATE_HOME", str(home / ".local/state"))
    monkeypatch.setattr(city.store, "legacy_db_path", lambda: None)
    cfg = city.Profile(home)
    city.dispatch(cfg, dict(kind="read"))
    return cfg


def action(cfg, kind, **data):
    return city.dispatch(
        cfg,
        dict(
            kind=kind,
            revision=city.view(cfg)["revision"],
            key=str(uuid.uuid4()),
            **data,
        ),
    )


def test_approval_and_replay(profile):
    s = action(profile, "plan", text="Write a letter")
    with pytest.raises(ValueError):
        action(profile, "approve", grant="guessed")
    old = s["grant"]
    s = action(profile, "plan", text="Write a short letter")
    with pytest.raises(ValueError):
        action(profile, "approve", grant=old)
    assert not city.view(profile)["work"]
    cmd = dict(
        kind="approve", revision=s["revision"], key=str(uuid.uuid4()), grant=s["grant"]
    )
    assert city.dispatch(profile, cmd) == city.dispatch(profile, cmd)
    assert len(city.view(profile)["work"]) == 1
    with pytest.raises(ValueError):
        city.dispatch(profile, dict(cmd, key=str(uuid.uuid4())))
    assert action(profile, "cancel")["work"][0]["status"] == "abandoned"


def test_notes(profile):
    v = ["idea", "plan", "report"]
    action(profile, "note", room="school:0", notes=v, before=None)
    with pytest.raises(ValueError):
        action(profile, "note", room="school:0", notes=["", "", ""], before=None)
    with pytest.raises(ValueError):
        action(profile, "restore", room="../other", notes=v, before=None)
    assert city.view(profile)["notes"]["school:0"] == v


def test_council(profile, monkeypatch):
    calls = []

    def agent(model, prompt):
        calls.append(prompt)
        return dict(
            state="OK",
            reply="PASS This is a sample response longer than forty characters.",
            session=str(uuid.uuid4()),
            receipt={
                "usage": dict(
                    provider="custom",
                    model=model,
                    cost_usd_est=0,
                    cost_status="measured",
                )
            },
        )

    monkeypatch.setattr(city, "local_model", lambda: "test")
    monkeypatch.setattr(city, "local_agent", agent)
    action(profile, "chat", text="Hello")
    city.drain(profile)
    assert len(calls) == 1 and not city.view(profile)["work"]
    action(profile, "council", text="Invite Jo to a meeting.")
    action(profile, "pause")
    city.drain(profile)
    assert len(calls) == 1
    action(profile, "resume")
    city.drain(profile)
    s = city.view(profile)
    assert len(calls) == 5 and s["status"] == "approval"
    assert len(set(m["run"] for m in s["meeting"])) == 4
    action(profile, "approve", grant=s["grant"])
    city.drain(profile)
    s = city.view(profile)
    assert s["passed"] and s["work"][0]["status"] == "accepted"
    assert s["seats"]["nora"] != s["work"][0]["assignee_id"]
    assert action(profile, "accept", hash=s["hash"])["status"] == "accepted"
    assert not city.view(profile)["unsettled"]


def test_private_route(profile):
    from voicebridge import office_bridge as bridge

    def send(cfg, key, version):
        return bridge.dispatch_profile(
            cfg,
            key,
            path=bridge.PREFIX + "city-project",
            query="",
            method="POST",
            body={"kind": "read", "version": version},
        )[0]

    assert send(profile, profile.key, 1) == 200
    assert send(profile, profile.key, 2) == 400
    assert send(profile, str(uuid.uuid4()), 1) == 403
    assert send(object(), "default", 1) == 403


def test_rejection_pauses_and_replay(profile, monkeypatch):
    outcomes = iter(["Invalid", "REJECT Missing content"])

    def answer(model, prompt):
        return dict(
            state="OK",
            reply=next(outcomes),
            session=str(uuid.uuid4()),
            receipt={
                "usage": dict(
                    provider="custom",
                    model=model,
                    cost_usd_est=0,
                    cost_status="measured",
                )
            },
        )

    monkeypatch.setattr(city, "local_model", lambda: "test")
    monkeypatch.setattr(city, "local_agent", answer)
    s = action(profile, "plan", text="Write an invitation")
    action(profile, "approve", grant=s["grant"])
    action(profile, "stop")
    city.drain(profile)
    with pytest.raises(ValueError):
        action(profile, "resume")
    action(profile, "reset")
    action(profile, "resume")
    city.drain(profile)
    s = city.view(profile)
    assert not s["passed"] and s["work"][0]["status"] == "fixing"
    with pytest.raises(ValueError):
        action(profile, "accept", hash=s["hash"])
    updated = action(profile, "revise", hash=s["hash"], text="Include the time")
    assert updated["status"] == "approval" and updated["grant"] != s["grant"]
    assert [r["seq"] for r in city.view(profile, 3)["events"]] == list(
        range(4, updated["revision"] + 1)
    )


def _agent(model, prompt):
    return dict(
        state="OK",
        reply="PASS A sufficiently detailed invitation to Alex for the meeting.\nDissent: none\nQuestions: Which day?",
        session=str(uuid.uuid4()),
        receipt={
            "usage": dict(
                provider="custom", model=model, cost_usd_est=0, cost_status="measured"
            )
        },
    )


def test_invites_sources_archive_and_no_task(profile, monkeypatch):
    prompts = []
    monkeypatch.setattr(city, "local_model", lambda: "test")
    monkeypatch.setattr(
        city, "local_agent", lambda m, p: prompts.append(p) or _agent(m, p)
    )
    with pytest.raises(ValueError):
        action(profile, "council", guests=["unknown"], text="A")
    action(
        profile,
        "council",
        guests=["analyst"],
        sources="Library register",
        text="Invite Alex",
    )
    city.drain(profile)
    s = city.view(profile)
    assert s["status"] == "approval" and not s["work"]
    assert len(prompts) == 2 and all("Library register" in p for p in prompts)
    saved = s["minutes"][0]
    assert [t["author"] for t in saved["thread"]] == ["analyst", "nora"]
    assert saved["questions"][0]["text"] == "Which day?"
    assert saved["dissent"][0]["author"] == "analyst"
    action(profile, "cancel")
    action(profile, "plan", text="Other")
    assert city.view(profile)["minutes"] == [saved]


def test_daily_dispatch_reopen_and_missed_policy(profile, monkeypatch):
    monkeypatch.setattr(city, "local_model", lambda: "test")
    monkeypatch.setattr(city, "local_agent", _agent)
    rule = dict(zone="Europe/Bucharest", time="09:30", missed="once", count=2)
    s = action(profile, "plan", text="Write invitation", hours=3, repeat=rule)
    first = action(profile, "approve", grant=s["grant"])
    due = first["schedule"]["next"]
    assert first["board"][0]["scope"]["hours"] == 3
    assert first["board"][0]["owner"] != first["board"][0]["reviewer"]
    city.drain(profile)
    s = city.view(profile)
    assert s["board"][0]["receipt"] == s["board"][0]["review_receipt"] == "settled"
    assert s["board"][0]["review_run"] != s["board"][0]["run_id"]
    city.tick(profile, due + 600)
    assert len(city.view(profile)["board"]) == 1
    action(profile, "accept", hash=s["hash"])
    action(profile, "stop")
    city.tick(profile, due + 600)
    assert len(city.view(profile)["board"]) == 1
    action(profile, "reset")
    reopened = city.Profile(profile.home)
    city.tick(reopened, due + 600)
    city.tick(reopened, due + 601)
    later = city.view(reopened)
    assert later["schedule"]["left"] == 1 and len(later["board"]) == 2
    assert later["board"][0]["due"] == due + 600 + 10800
    assert later["board"][1]["released"]
    assert later["heartbeat"] == due + 601
    action(reopened, "unschedule")
    assert not city.view(reopened)["schedule"]


def test_skip_and_dst(profile, monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    tz = ZoneInfo("America/New_York")
    rule = dict(time="02:30", zone=tz.key, missed="skip", count=2)
    slot = city.ops.next_slot(rule, datetime(2026, 3, 7, 23, tzinfo=tz).timestamp())
    assert datetime.fromtimestamp(slot, tz) == datetime(2026, 3, 9, 2, 30, tzinfo=tz)
    s = action(profile, "plan", text="Invite", repeat=rule)
    s = action(profile, "approve", grant=s["grant"])
    s["status"] = "idle"
    now = s["schedule"]["next"] + 301
    assert city.ops.due(profile, None, s, now) == "missed"
    assert s["schedule"]["next"] > now
    assert s["schedule"]["left"] == 2


def test_offline_retry_and_restart_during_turn(profile, monkeypatch):
    monkeypatch.setattr(
        city, "local_model", lambda: (_ for _ in ()).throw(ConnectionRefusedError())
    )
    monkeypatch.setattr(city, "local_agent", _agent)
    s = action(profile, "plan", text="Draft letter")
    action(profile, "approve", grant=s["grant"])
    city.drain(profile)
    s = city.view(profile)
    assert s["retries"] == 1 and s["retryAt"] > 0 and not s["unsettled"]
    city.drain(profile)
    assert city.view(profile)["revision"] == s["revision"]
    monkeypatch.setattr(city, "local_model", lambda: "test")
    now = s["retryAt"] + 1
    monkeypatch.setattr(city.time, "time", lambda: now)
    city.drain(city.Profile(profile.home))
    assert city.view(profile)["status"] == "review"
    with city.closing(city.store.connect(profile)) as db, db:
        s = city.read(db, profile)
        s.update(lease="orphan", status="running")
        city.save(db, s, "started", {})
    city.tick(city.Profile(profile.home), now)
    assert city.view(profile)["status"] == "interrupted"
    city.drain(profile)
    assert len(city.view(profile)["work"]) == 1


def test_killed_worker_reconnects_without_replaying_unknown_turn(profile, monkeypatch):
    import multiprocessing
    import time

    context = multiprocessing.get_context("fork")
    started = context.Event()

    def blocked(model, prompt):
        started.set()
        time.sleep(60)

    monkeypatch.setattr(city, "local_model", lambda: "test")
    monkeypatch.setattr(city, "local_agent", blocked)
    plan = action(profile, "plan", text="Write invitation")
    action(profile, "approve", grant=plan["grant"])
    process = context.Process(target=city.drain, args=(profile,))
    process.start()
    try:
        assert started.wait(10)
        city.tick(profile, time.time())
        assert city.view(profile)["status"] == "running"
    finally:
        process.terminate()
        process.join(timeout=10)
    reopened = city.Profile(profile.home)
    city.tick(reopened, time.time())
    lost = city.view(reopened)
    assert lost["status"] == "interrupted" and lost["unsettled"] == 1
    assert lost["board"][0]["run_id"] and lost["board"][0]["receipt"] == "open"
    city.drain(reopened)
    assert city.view(reopened)["board"] == lost["board"]


@pytest.mark.parametrize("pilot", ["saas", "store", "paper"])
def test_reviewed_pilots(profile, monkeypatch, pilot):
    monkeypatch.setattr(city, "local_model", lambda: "test")
    monkeypatch.setattr(city, "local_agent", _agent)
    fixture = city.dispatch(profile, dict(kind="fixture", pilot=pilot))
    assert fixture["passed"] and fixture["unresolved"]
    if pilot == "paper":
        rows = fixture["rows"]
        assert "2024-01-03 1.0919 to 2024-01-04 1.0953" in rows[3]["decision"]
        assert rows[3]["fill"] == "1.0922" and rows[3]["exposure"] == 10921
        assert (
            rows[10]["decision"].startswith("Stop triggered")
            and rows[10]["fill"] == "—"
        )
        assert rows[11]["fill"] == "1.0876" and rows[11]["stop"] == "latched"
        assert all(r["exposure"] == 0 for r in rows[11:])
        assert fixture["metrics"]["paper P&L cents"] == -48
        assert fixture["metrics"]["max drawdown cents"] == 112
    elif pilot == "saas":
        assert fixture["rows"][0]["ids"] == ["A-17", "C-41"]
        assert fixture["metrics"]["regressions passed"] == 2
        assert "404 → 200" in fixture["tests"][0]
    else:
        assert fixture["rows"][0]["available"] == 8
        assert fixture["rows"][-1]["supplier"] is None
        assert fixture["rows"][1]["supplier"] == 0
        assert (
            "Refund guaranteed" in fixture["tests"][0]
            and "Refund" not in fixture["tests"][1]
        )
    plan = action(profile, "plan", pilot=pilot, text="Prepare drafts")
    assert not plan["work"] and plan["plan"]["evidence"] == fixture
    assert city.dispatch(profile, dict(kind="reports"))["decisions"] == ["Review plan"]
    action(profile, "approve", grant=plan["grant"])
    city.drain(profile)
    s = city.view(profile)
    assert s["passed"] and s["status"] == "review"
    assert s["board"][0]["owner"] == s["seats"]["analyst"]
    assert s["board"][0]["reviewer"] != s["board"][0]["owner"]
    assert (profile.home / s["path"]).read_text() == s["artifact"]
    assert "Unresolved" in s["artifact"]
    for forbidden in (
        "publish",
        "refund",
        "purchase",
        "deploy",
        "contact",
        "trade",
        "order",
    ):
        with pytest.raises(ValueError):
            action(profile, forbidden)
    action(profile, "accept", hash=s["hash"])
    report = city.dispatch(profile, dict(kind="reports", days=1))
    assert report["accepted"] == 1 and not report["decisions"]
    assert report["jobs"][0]["evidence"] == fixture and len(report["runs"]) == 2
    assert report["unknown"] == report["settled"] == 0
    with pytest.raises(ValueError):
        city.dispatch(profile, dict(kind="reports", days=-1))


def test_reports_do_not_count_unknown_receipt_as_free(profile, monkeypatch):
    monkeypatch.setattr(city, "local_model", lambda: "test")
    monkeypatch.setattr(
        city, "local_agent", lambda *args: (_ for _ in ()).throw(TimeoutError())
    )
    action(profile, "chat", text="Hello")
    city.drain(profile)
    report = city.dispatch(profile, dict(kind="reports"))
    assert report["unknown"] == 1 and report["runs"][0]["settled_cents"] is None
    assert report["failures"] and report["decisions"]
    start = report["asOf"]
    monkeypatch.setattr(city.time, "time", lambda: start + 86401)
    later = city.dispatch(profile, dict(kind="reports", days=1))
    assert later["runs"] == later["failures"] == [] and later["decisions"]


@pytest.mark.parametrize(
    "kind,record",
    [
        (
            "saas",
            dict(id="OWN-9", issue="Sync failed", priority="high", endpoint="settings"),
        ),
        (
            "store",
            dict(
                sku="OWN-9",
                item="Notebook",
                stock=8,
                reserved=3,
                supplier=4,
                listing="In stock",
            ),
        ),
    ],
)
def test_workspace_records_only(profile, monkeypatch, kind, record):
    monkeypatch.setattr(city, "local_model", lambda: "test")
    monkeypatch.setattr(city, "local_agent", _agent)
    for records in [None, [], [record, record], [{}]]:
        with pytest.raises(ValueError):
            action(
                profile,
                "plan",
                mode="live",
                pilot=kind,
                text="Check records",
                records=records,
            )
    s = action(
        profile, "plan", mode="live", pilot=kind, text="Check records", records=[record]
    )
    with pytest.raises(ValueError):
        action(profile, "approve", mode="demo", grant=s["grant"])
    action(profile, "approve", mode="live", grant=s["grant"])
    city.drain(profile)
    s = city.view(profile)
    assert s["status"] == "review" and "OWN-9" in s["artifact"]
    assert "Order 017" not in s["artifact"] and "A-17" not in s["artifact"]
    assert city.dispatch(profile, dict(kind="reports"))["jobs"][0]["evidence"][
        "imported"
    ]
