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
