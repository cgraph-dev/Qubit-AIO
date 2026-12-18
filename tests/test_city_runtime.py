"""Authenticated City inventory must not disclose raw runtime records."""

import sqlite3

from voicebridge import (
    office_bridge as bridge,
    mcp_servers,
    plugin_runtime,
    skill_catalog,
)
from voicebridge.office import autowork, store, org, receipts, caps


def test_city_runtime(monkeypatch):
    cfg = object()
    path = bridge.PREFIX + "city-runtime"

    def read(method="GET", profile="demo"):
        return bridge.dispatch_profile(
            cfg, "demo", path=path, query="profile=" + profile, method=method
        )

    assert read(profile="default")[0] == 403
    assert read(method="POST")[0] == 405
    conn = sqlite3.connect(":memory:")
    conn.executescript("""CREATE TABLE office_task(assignee_id INTEGER,status TEXT);
        INSERT INTO office_task VALUES(2,'open'),(NULL,'open'),(2,'accepted');""")
    conn.executescript("""CREATE TABLE office_agent(id,provider,model,room_id,autonomy);
        INSERT INTO office_agent VALUES(2,'custom','test-model',11,'supervised');
        CREATE TABLE office_room(id,slug);
        INSERT INTO office_room VALUES(11,'studio');
        CREATE TABLE office_turn_budget(agent_id,day,turns_cap,turns_used);""")
    monkeypatch.setattr(caps, "resolve", lambda _: {"perRun": 5})
    monkeypatch.setattr(store, "connect", lambda _: conn)
    monkeypatch.setattr(
        org,
        "tree",
        lambda _: {
            "employees": [
                dict(
                    id=2,
                    slug="worker",
                    seat_type="worker",
                    status="active",
                    supervisor_id=1,
                    name="PRIVATE",
                )
            ]
        },
    )
    monkeypatch.setattr(
        receipts, "unsettled", lambda _: dict(count=1, runs=["PRIVATE"])
    )
    monkeypatch.setattr(
        autowork,
        "status",
        lambda _: dict(enabled=True, dispatch=False, every_seconds=900),
    )
    monkeypatch.setattr(
        plugin_runtime,
        "status",
        lambda _: dict(
            handler_kinds={"echo": "tool", "PRIVATE": "provider"},
            estop=True,
            external_runtime="UNAVAILABLE",
        ),
    )
    monkeypatch.setattr(
        skill_catalog,
        "merged_store_view",
        lambda _: [
            dict(skill_id="demo", status="enabled"),
            dict(skill_id="PRIVATE", status="disabled"),
        ],
    )
    monkeypatch.setattr(
        mcp_servers,
        "list_servers",
        lambda _: dict(servers=[dict(name="example", enabled=True, token="PRIVATE")]),
    )
    monkeypatch.setattr(
        mcp_servers, "invocation_status", lambda *_: dict(invocable=False)
    )
    status, data = read()
    assert status == 200 and data["profile"] == "demo"
    assert data["unassigned"] == data["unsettled"] == data["seats"][0]["open"] == 1
    assert data["autowork"] and not data["dispatch"]
    assert data["stopped"] and data["plugins"] == ["echo"]
    assert data["skills"] == ["demo"] and not data["mcp"][0]["invocable"]
    assert (
        data["seats"][0]["room"] == "studio"
        and data["seats"][0]["model"] == "test-model"
    )
    assert data["caps"]["perRun"] == 5
    assert "PRIVATE" not in repr(data)
