"""Paused cron drafts + live-run cancel through the Qubit compat cron routes.

Ports the reference paused routine contract (idempotent draft id, target
profile/install verification, deleted-draft conflict, confirm-gated write) and
the Stop action (per-execution cancel marker in the owning profile home), over
the canonical vendored cron store.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

DRAFT = "b957cb03-5399-49a9-9419-290c4217afeb"


def _cfg(tmp_path, monkeypatch):
    from voicebridge import config as C

    for var in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME"):
        (tmp_path / var.lower()).mkdir(parents=True, exist_ok=True)
        monkeypatch.setenv(var, str(tmp_path / var.lower()))
    p = tmp_path / "voice.yaml"
    p.write_text("logging:\n  jsonl: false\n")
    return C.Config.load(p)


@pytest.fixture()
def isolated(tmp_path, monkeypatch):
    from qubit_cli import profiles

    cfg = _cfg(tmp_path, monkeypatch)
    default_home = tmp_path / ".qubit"
    profiles_root = default_home / "profiles"
    worker_home = profiles_root / "worker_alpha"
    for home in (default_home, worker_home):
        (home / "cron").mkdir(parents=True, exist_ok=True)
        (home / "config.yaml").write_text("model: test-model\n", encoding="utf-8")
    monkeypatch.setenv("QUBIT_HOME", str(default_home))
    monkeypatch.setattr(profiles, "_get_default_qubit_home", lambda: default_home)
    monkeypatch.setattr(profiles, "_get_profiles_root", lambda: profiles_root)
    return {"cfg": cfg, "default": default_home, "worker_alpha": worker_home}


def _post_draft(HC, cfg, query, body, draft=DRAFT):
    return HC.dispatch(
        cfg, "POST", f"/api/cron/jobs/paused/{draft}", query, body)


def test_paused_target_and_validation(isolated):
    from voicebridge import qubit_compat as HC

    cfg = isolated["cfg"]
    code, target = HC.dispatch(
        cfg, "GET", f"/api/cron/jobs/paused/{DRAFT}",
        {"profile": "worker_alpha"}, {})
    assert code == 200 and target["profile"] == "worker_alpha", target
    assert target["install_id"], target

    # Missing/blank profile and a malformed draft id are typed 4xx, not a 404 route.
    code, out = HC.dispatch(cfg, "GET", f"/api/cron/jobs/paused/{DRAFT}", {}, {})
    assert code == 422 and out["code"] == "MALFORMED", out
    code, out = HC.dispatch(
        cfg, "GET", f"/api/cron/jobs/paused/{DRAFT}", {"profile": "  "}, {})
    assert code == 400 and out["code"] == "MALFORMED", out
    code, out = HC.dispatch(
        cfg, "GET", "/api/cron/jobs/paused/not-a-uuid",
        {"profile": "worker_alpha"}, {})
    assert code == 422 and out["code"] == "MALFORMED", out
    code, out = _post_draft(HC, cfg, {}, {"prompt": "Check mail",
                                           "schedule": "every 1h",
                                           "paused": True})
    assert code == 422 and out["code"] == "MALFORMED", out
    code, out = _post_draft(
        HC, cfg, {"profile": "worker_alpha"},
        {"prompt": "Check mail", "schedule": "every 1h", "paused": False})
    assert code == 400 and out["code"] == "MALFORMED", out


def test_paused_draft_idempotent_confirmed_edit_and_delete(isolated):
    from voicebridge import qubit_compat as HC

    cfg = isolated["cfg"]
    draft = {"prompt": "Check mail", "schedule": "every 1h", "paused": True}
    query = {"profile": "worker_alpha"}
    # Confirm-gated: the first call stages on the shared journal and creates nothing.
    code, staged = _post_draft(HC, cfg, query, draft)
    assert code == 409 and staged["code"] == "CONFIRM_REQUIRED", staged
    cid = staged["confirmation_id"]
    assert cid
    code, jobs = HC.dispatch(
        cfg, "GET", "/api/cron/jobs", query, {})
    assert jobs == []

    code, job = _post_draft(HC, cfg, query, {**draft, "confirmation_id": cid})
    assert code == 200 and job["ok"] is True, job
    assert job["state"] == "paused" and job["enabled"] is False
    assert job["next_run_at"] is None
    assert job["profile"] == "worker_alpha"

    # Same draft id + same request is an idempotent replay (no duplicate).
    code, replay = _post_draft(HC, cfg, query, {**draft, "confirm": True})
    assert code == 200 and replay["id"] == job["id"], replay
    # Edited body for a committed draft is a typed conflict.
    code, edited = _post_draft(
        HC, cfg, query, {**draft, "prompt": "Changed", "confirm": True})
    assert code == 409 and edited["code"] == "CRON_DRAFT_CONFLICT", edited
    # The same draft id on another profile is a separate local job.
    code, other = _post_draft(
        HC, cfg, {"profile": "default"}, {**draft, "confirm": True})
    assert code == 200 and other["id"] != job["id"], other

    # Deleting the paused draft permanently retires its key: a retry conflicts.
    code, deleted = HC.dispatch(
        cfg, "DELETE", f"/api/cron/jobs/{job['id']}", query,
        {"confirm": True})
    assert code == 200, deleted
    code, retried = _post_draft(HC, cfg, query, {**draft, "confirm": True})
    assert code == 409 and retried["code"] == "CRON_DRAFT_CONFLICT", retried


def test_paused_draft_checks_target_profile_and_install_before_writing(isolated, monkeypatch):
    from voicebridge import qubit_compat as HC

    cfg = isolated["cfg"]
    draft = {"prompt": "Check mail", "schedule": "every 1h", "paused": True}
    monkeypatch.setattr("qubit_cli.install_identity.get_install_id",
                        lambda: "machine-a")
    code, target = HC.dispatch(
        cfg, "GET", f"/api/cron/jobs/paused/{DRAFT}",
        {"profile": "worker_alpha"}, {})
    assert target == {"install_id": "machine-a", "profile": "worker_alpha"}
    params = {"profile": "worker_alpha",
              "expected_profile": target["profile"],
              "expected_install": target["install_id"]}
    for mismatch in ({"profile": "default"},
                     {"expected_install": "machine-b"}):
        code, out = _post_draft(HC, cfg, {**params, **mismatch},
                                {**draft, "confirm": True})
        assert code == 409 and out["code"] == "CRON_DRAFT_TARGET_CHANGED", out
    code, jobs = HC.dispatch(cfg, "GET", "/api/cron/jobs", {}, {})
    assert jobs == []
    code, job = _post_draft(HC, cfg, params, {**draft, "confirm": True})
    assert code == 200 and job["profile"] == "worker_alpha", job


def test_paused_draft_banner_runner_settles(isolated):
    from voicebridge import dashboard_ops as OPS
    from voicebridge import qubit_compat as HC

    cfg = isolated["cfg"]
    draft = {"prompt": "Banner draft", "schedule": "every 1h", "paused": True}
    code, staged = _post_draft(HC, cfg, {"profile": "worker_alpha"}, draft)
    assert code == 409 and staged["code"] == "CONFIRM_REQUIRED", staged
    runner = OPS._compat_runner("cron.create_paused")
    assert runner is not None
    out = OPS.confirm_op(cfg, staged["confirmation_id"], actor="dashboard:user",
                         session="dashboard")
    assert out["state"] == "executed", out
    code, jobs = HC.dispatch(
        cfg, "GET", "/api/cron/jobs", {"profile": "worker_alpha"}, {})
    assert [j["prompt"] for j in jobs] == ["Banner draft"], jobs


def test_cancel_idle_and_live_run_marker(isolated):
    from cron.cancellation import CancelRequest
    from cron.executions import create_execution, mark_execution_running
    from qubit_cli import web_server_cron as WSC
    from voicebridge import cron_bridge as CB
    from voicebridge import qubit_compat as HC

    cfg = isolated["cfg"]
    worker_home = isolated["worker_alpha"]
    job = CB.create(cfg, name="cancel-probe", prompt="task",
                    schedule="every 1h", deliver="local")
    job_id = job["id"]
    query = {"profile": "default"}

    # Nothing in flight: real no-op success, schedule untouched.
    code, out = HC.dispatch(
        cfg, "POST", f"/api/cron/jobs/{job_id}/cancel", query, {})
    assert code == 200 and out["ok"] is True, out
    assert out["job_id"] == job_id
    assert out["success"] is True and out["cancelled"] is False
    assert out["execution_id"] is None
    assert CB.get_job(cfg, job_id)["enabled"] is True

    code, missing = HC.dispatch(
        cfg, "POST", "/api/cron/jobs/no-such-job/cancel", query, {})
    assert code == 404 and missing["code"] == "CRON_NOT_FOUND", missing

    # A live execution under the owning profile gets the marker written there.
    with CB.profile_scope(cfg, "worker_alpha"):
        worker_job = CB.create(cfg, name="worker-cancel-probe", prompt="task",
                               schedule="every 1h", deliver="local")
    worker_job_id = worker_job["id"]
    with WSC._cron_store_scope(worker_home):
        execution = create_execution(worker_job_id, source="gateway")
        assert mark_execution_running(execution["id"]) is not None
    code, out = HC.dispatch(
        cfg, "POST", f"/api/cron/jobs/{worker_job_id}/cancel",
        {"profile": "worker_alpha"}, {})
    assert code == 200 and out["cancelled"] is True, out
    assert out["execution_id"] == execution["id"]
    marker = worker_home / "cron" / "cancels" / f"{execution['id']}.cancel"
    assert marker.read_text(encoding="utf-8").strip() == "cancelled on request (Stop)"
    with WSC._cron_store_scope(worker_home):
        assert CancelRequest(execution["id"]).is_set()


def test_cancel_refuses_while_estop_latched(isolated, monkeypatch):
    from voicebridge import qubit_compat as HC

    cfg = isolated["cfg"]
    monkeypatch.setattr(HC, "_estop", lambda _cfg: True)
    code, out = HC.dispatch(
        cfg, "POST", "/api/cron/jobs/whatever/cancel",
        {"profile": "default"}, {})
    assert code == 403 and out["code"] == "EMERGENCY_STOP", out


def test_cron_routes_registered():
    from voicebridge import qubit_compat as HC

    for method, path, handler in (
        ("GET", f"/api/cron/jobs/paused/{DRAFT}", "h_cron_paused_target"),
        ("POST", f"/api/cron/jobs/paused/{DRAFT}", "cron_create_paused"),
        ("POST", "/api/cron/jobs/abc/cancel", "cron_cancel"),
    ):
        route, params = HC.match(method, path)
        assert route is not None, (method, path)
        assert route["disposition"] == "implemented"
        assert route["handler"] == handler
