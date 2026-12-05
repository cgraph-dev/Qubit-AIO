"""Dashboard audit fix — cron/webhook/pairing mutations require confirmation.

Every one of these mutations previously executed without the shared confirm
contract (e-stop + single-use journal approval) or bypassed the addressed job:

- cron pause/resume called the store with ``confirmed=True`` directly;
- cron trigger ignored the path job id and ran every due job;
- webhook create and enable/disable used ``confirm`` defaults that executed;
- pairing mutations bypassed the e-stop and flattened ``PairingError`` to 500.

Each is now a typed 409 with a real ``confirmation_id`` when unconfirmed, and
executes exactly once when settled. The canonical stores (schedules, webhooks,
pairing) perform and audit the write.
"""
from __future__ import annotations

from pathlib import Path

import pytest


def _cfg(tmp_path, monkeypatch):
    from voicebridge import config as C

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "c"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "s"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "d"))
    home = tmp_path / "home" / ".hermes"
    home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("QUBIT_HOME", str(home))
    p = tmp_path / "voice.yaml"
    p.write_text("logging:\n  jsonl: false\n")
    return C.Config.load(p)


# --------------------------------------------------------------------- cron
def _cron_job(cfg, name):
    from voicebridge import cron_bridge as CB

    return CB.create(cfg, name=name, prompt="task", schedule="every 60 minutes",
                     deliver="local")["id"]


def test_cron_pause_requires_confirmation_then_persists(tmp_path, monkeypatch):
    from voicebridge import cron_bridge as CB
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    job_id = _cron_job(cfg, "pause-me")

    code, staged = HC.dispatch(cfg, "POST",
                               f"/api/cron/jobs/{job_id}/pause", {}, {})
    assert code == 409 and staged["code"] == "CONFIRM_REQUIRED", staged
    assert staged["confirmation_id"], staged
    assert CB.get_job(cfg, job_id)["enabled"] is True, "pause bypassed"

    code, done = HC.dispatch(cfg, "POST", f"/api/cron/jobs/{job_id}/pause",
                             {}, {"confirmation_id": staged["confirmation_id"]})
    assert code == 200 and done["ok"] is True, (code, done)
    assert CB.get_job(cfg, job_id)["enabled"] is False

    code, staged = HC.dispatch(cfg, "POST",
                               f"/api/cron/jobs/{job_id}/resume", {}, {})
    assert code == 409 and staged["confirmation_id"], staged
    code, done = HC.dispatch(cfg, "POST", f"/api/cron/jobs/{job_id}/resume",
                             {}, {"confirm": True})
    assert code == 200, (code, done)
    assert CB.get_job(cfg, job_id)["enabled"] is True


def test_cron_trigger_addresses_only_the_path_job(tmp_path, monkeypatch):
    from voicebridge import cron_bridge as CB
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    job_a = _cron_job(cfg, "job-a")
    job_b = _cron_job(cfg, "job-b")

    code, out = HC.dispatch(cfg, "POST",
                            f"/api/cron/jobs/{job_b}/trigger", {}, {})
    assert code == 200, (code, out)
    # The trigger addresses exactly the path job and returns that job's shaped
    # record (``cron.jobs.trigger_job``: schedule for the next ticker pass),
    # never a blanket run_due over every job.
    assert out["result"]["id"] == job_b, out
    assert CB.get_job(cfg, job_a)["id"] == job_a, "job A was mutated"


# ----------------------------------------------------------------- webhooks
def _spa_webhook(name="wh-confirm"):
    return {"name": name, "url": "http://127.0.0.1:9/hook",
            "events": ["task.completed"], "secret_ref": "env:WH_CONFIRM"}


def test_webhook_create_requires_confirmation_and_audits(tmp_path,
                                                         monkeypatch):
    from voicebridge import qubit_compat as HC
    from voicebridge import webhooks as W

    cfg = _cfg(tmp_path, monkeypatch)
    code, staged = HC.dispatch(cfg, "POST", "/api/webhooks", {},
                               _spa_webhook())
    assert code == 409 and staged["code"] == "CONFIRM_REQUIRED", staged
    assert staged["confirmation_id"], staged
    assert W.list_subs(cfg)["subscriptions"] == [], "create bypassed confirm"

    audits = []
    monkeypatch.setattr(W, "_audit",
                        lambda op, actor, detail: audits.append(op))
    code, created = HC.dispatch(cfg, "POST", "/api/webhooks", {},
                                {**_spa_webhook(), "confirm": True})
    assert code == 200 and created["ok"] is True, (code, created)
    assert [s["id"] for s in W.list_subs(cfg)["subscriptions"]] == \
        ["wh-confirm"]
    assert "add" in audits, audits


def test_webhook_enable_and_sub_toggle_require_confirmation(tmp_path,
                                                            monkeypatch):
    from voicebridge import qubit_compat as HC
    from voicebridge import webhooks as W

    cfg = _cfg(tmp_path, monkeypatch)
    code, _ = HC.dispatch(cfg, "POST", "/api/webhooks", {},
                          {**_spa_webhook("wh-toggle"), "confirm": True})
    assert code == 200

    # Store-wide delivery toggle: unconfirmed must not execute.
    code, staged = HC.dispatch(cfg, "POST", "/api/webhooks/enable", {},
                               {"enabled": False})
    assert code == 409 and staged["confirmation_id"], staged
    assert W.is_enabled(cfg) is True, "enable toggle bypassed confirm"
    code, done = HC.dispatch(cfg, "POST", "/api/webhooks/enable", {},
                             {"enabled": False, "confirm": True})
    assert code == 200 and done["enabled"] is False, (code, done)

    # Per-subscription toggle: unconfirmed must not execute.
    code, staged = HC.dispatch(cfg, "PUT",
                               "/api/webhooks/wh-toggle/enabled", {},
                               {"enabled": False})
    assert code == 409 and staged["confirmation_id"], staged
    assert W.show(cfg, "wh-toggle")["subscription"]["enabled"] is True
    code, done = HC.dispatch(cfg, "PUT",
                             "/api/webhooks/wh-toggle/enabled", {},
                             {"enabled": False, "confirm": True})
    assert code == 200, (code, done)
    assert W.show(cfg, "wh-toggle")["subscription"]["enabled"] is False


# ------------------------------------------------------------------ pairing
def test_pairing_create_list_and_mutations_are_confirmed_and_typed(
        tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)

    # Create is confirm-gated; nothing is issued unconfirmed.
    code, staged = HC.dispatch(cfg, "POST", "/api/pairing", {},
                               {"label": "dev", "scopes": ["chat"]})
    assert code == 409 and staged["confirmation_id"], staged
    code, created = HC.dispatch(cfg, "POST", "/api/pairing", {},
                                {"label": "dev", "scopes": ["chat"],
                                 "confirm": True})
    assert code == 200 and created["result"]["state"] == "OK", created
    record = created["result"]

    # The list must emit a usable request_id (non-empty, resolvable id).
    code, listed = HC.dispatch(cfg, "GET", "/api/pairing", {}, {})
    assert code == 200, (code, listed)
    pending = listed["pending"]
    assert pending and pending[0]["request_id"], listed
    assert pending[0]["request_id"] == pending[0]["user_id"]
    assert pending[0]["request_id"] == record["code_id"]

    # Approve accepts the real code; an unknown code is a typed 4xx (not 500).
    code, out = HC.dispatch(cfg, "POST", "/api/pairing/approve", {},
                            {"code": "ZZZZZZZZ", "confirm": True})
    assert code == 400 and out["code"] == "PAIRING_BAD_CODE", (code, out)
    code, out = HC.dispatch(cfg, "POST", "/api/pairing/approve", {},
                            {"code": record["code"], "confirm": True})
    assert code == 200 and out["ok"] is True, (code, out)

    # Revoke accepts the ``user_id`` alias the SPA sends.
    code, out = HC.dispatch(cfg, "POST", "/api/pairing/revoke", {},
                            {"user_id": record["code_id"], "confirm": True})
    assert code == 200 and out["ok"] is True, (code, out)
    code, out = HC.dispatch(cfg, "POST", "/api/pairing/revoke", {},
                            {"user_id": "pair_missing", "confirm": True})
    assert code == 404 and out["code"] == "PAIRING_NOT_FOUND", (code, out)


def test_pairing_mutations_refuse_while_estop_latched(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    monkeypatch.setattr(HC, "_estop", lambda c: True)
    code, out = HC.dispatch(cfg, "POST", "/api/pairing", {},
                            {"label": "dev", "scopes": ["chat"],
                             "confirm": True})
    assert code == 403 and out["code"] == "EMERGENCY_STOP", (code, out)


def test_pairing_approval_stays_with_its_profile_and_request(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    home = tmp_path / "runtime"
    monkeypatch.setenv("QUBIT_HOME", str(home))
    for profile in ("work", "sibling"):
        folder = home / "profiles" / profile
        folder.mkdir(parents=True)
        (folder / "config.yaml").write_text("{}\n")

    def call(method, suffix="", *, profile="work", body=None):
        return HC.dispatch(cfg, method, "/api/pairing" + suffix,
                           {"profile": profile}, body or {})

    def create(profile, label):
        code, out = call("POST", profile=profile,
                         body={"label": label, "scopes": ["chat"], "confirm": True})
        assert code == 200 and out["ok"]
        return out["result"]

    work = create("work", "Work fixture")
    other = create("work", "Second work fixture")
    sibling = create("sibling", "Sibling fixture")
    _, roster = call("GET")
    assert {row["request_id"] for row in roster["pending"]} == {work["code_id"], other["code_id"]}
    assert work["code"] not in str(roster)

    body = {"request_id": work["code_id"]}
    code, stage = call("POST", "/approve", body=body)
    assert code == 409 and stage["confirmation_id"]
    approval = {"confirmation_id": stage["confirmation_id"]}
    assert call("POST", "/approve", body=approval | {"request_id": other["code_id"]})[0] == 409
    assert call("POST", "/approve", profile="sibling",
                body=approval | {"request_id": sibling["code_id"]})[0] == 409
    code, granted = call("POST", "/approve", body=body | approval)
    assert code == 200 and granted["result"]["scopes"] == ["chat"]
    assert call("POST", "/approve", body=body | approval)[0] == 409

    assert call("POST", "/revoke", body={"user_id": work["code_id"], "confirm": True})[0] == 200
    assert call("GET")[1]["approved"] == []
    code, clear = call("POST", "/clear-pending")
    assert code == 409 and clear["confirmation_id"]
    create("work", "New request after approval")
    code, fresh = call("POST", "/clear-pending", body={"confirmation_id": clear["confirmation_id"]})
    assert code == 409 and len(call("GET")[1]["pending"]) == 2
    code, cleared = call("POST", "/clear-pending", body={"confirmation_id": fresh["confirmation_id"]})
    assert code == 200 and cleared["cleared"] == 2
    assert call("GET")[1]["pending"] == []
    assert [row["request_id"] for row in call("GET", profile="sibling")[1]["pending"]] == [sibling["code_id"]]
