"""Focused tests for Qubit's honest backend-migration route surface.

``/api/gateway/migrate/backends/*`` is Hermes-only (legacy dashboard/serve ->
gateway Webapp). Qubit has no such legacy backend source, so plan/status are
honest read-only 2xx no-op answers and apply/restore are typed operator-owned
refusals that never touch services, system units or the filesystem.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _cfg(tmp_path, monkeypatch, home=None):
    from voicebridge import config as C

    home = home or (tmp_path / "qhome")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "c"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "s"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "d"))
    monkeypatch.setenv("QUBIT_HOME", str(home))
    p = tmp_path / "voice.yaml"
    p.write_text("logging:\n  jsonl: false\n")
    return C.Config.load(p)


def _tree(root: Path) -> dict:
    if not root.exists():
        return {}
    return {
        str(p.relative_to(root)): (p.stat().st_size, p.stat().st_mtime_ns)
        for p in sorted(root.rglob("*")) if p.is_file()
    }


def test_backend_migration_routes_in_canonical_table_and_openapi(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC

    expected = [
        ("GET", "/api/gateway/migrate/backends/plan",
         "h_gateway_migrate_backends_plan"),
        ("POST", "/api/gateway/migrate/backends/apply",
         "h_gateway_migrate_backends_apply"),
        ("POST", "/api/gateway/migrate/backends/restore",
         "h_gateway_migrate_backends_restore"),
        ("GET", "/api/gateway/migrate/backends/status",
         "h_gateway_migrate_backends_status"),
    ]
    for method, path, handler in expected:
        route, _ = HC.match(method, path)
        assert route is not None, (method, path)
        assert route["handler"] == handler
        assert callable(HC.HANDLERS.get(handler)), handler
    cfg = _cfg(tmp_path, monkeypatch)
    code, doc = HC.dispatch(cfg, "GET", "/openapi.json", {}, {})
    assert code == 200
    paths = doc["paths"]
    assert "get" in paths["/api/gateway/migrate/backends/plan"]
    assert "post" in paths["/api/gateway/migrate/backends/apply"]
    assert "post" in paths["/api/gateway/migrate/backends/restore"]
    assert "get" in paths["/api/gateway/migrate/backends/status"]


def test_plan_is_read_only_honest_noop(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC
    from voicebridge import qubit_backend_migration as BM

    home = tmp_path / "qhome"
    cfg = _cfg(tmp_path, monkeypatch, home)
    before = _tree(tmp_path)

    code, out = HC.dispatch(
        cfg, "GET", "/api/gateway/migrate/backends/plan", {}, {})
    assert code == 200 and out["ok"] is True, out
    assert out["applied"] is False and out["dry_run"] is True
    assert out["exit_code"] == 0 and out["report"] == []
    assert out["supported"] is False
    assert out["reason_code"] == BM.NOT_APPLICABLE_CODE
    plan = out["plan"]
    assert plan["nothing_to_do"] is True and plan["found"] is False
    assert plan["old_backend"] is None and plan["old_address"] is None
    assert plan["new_address"] is None and plan["unsupported"] == []
    assert plan["blockers"] == [] and plan["steps"] == []
    assert plan["supported"] is False
    assert plan["expect_token"] is None
    assert plan["copy_env_keys"] == []
    assert out["run"]["state"] == "none"
    assert out["run"]["manual_steps"] == []
    assert out["profile"]
    assert "hermes" not in out["commands"]["restore"].lower()
    assert "qubit" in out["commands"]["restore"]
    assert _tree(tmp_path) == before, "plan route must not write anything"


def test_status_is_read_only_none_with_support_detail(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC
    from voicebridge import qubit_backend_migration as BM

    home = tmp_path / "qhome"
    cfg = _cfg(tmp_path, monkeypatch, home)
    before = _tree(tmp_path)

    code, out = HC.dispatch(
        cfg, "GET", "/api/gateway/migrate/backends/status", {}, {})
    assert code == 200 and out["ok"] is True, out
    assert out["state"] == "none"
    assert out["step"] == "" and out["steps"] == []
    assert out["manual_steps"] == [] and out["log_tail"] == []
    assert out["served_by"] == "dashboard"
    assert out["supported"] is False
    assert out["reason_code"] == BM.NOT_APPLICABLE_CODE
    assert out["finished_at"] is None and out["started_at"] == 0.0
    assert _tree(tmp_path) == before, "status route must not write anything"


def test_apply_and_restore_are_typed_operator_refusals_without_side_effects(
        tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC
    from voicebridge import qubit_backend_migration as BM

    home = tmp_path / "qhome"
    cfg = _cfg(tmp_path, monkeypatch, home)
    monkeypatch.setattr("voicebridge.broker.estop_engaged", lambda _cfg: False)
    before = _tree(tmp_path)
    calls = []

    def forbidden(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("backend migration refusal must not run commands")

    monkeypatch.setattr(subprocess, "run", forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    monkeypatch.setattr(os, "system", forbidden)

    for action in ("apply", "restore"):
        for body in ({}, {"confirm": True, "address": "0.0.0.0:9119",
                          "keep_webapp_address": False,
                          "force_interrupt": True, "expect": "tok"}):
            code, out = HC.dispatch(
                cfg, "POST", f"/api/gateway/migrate/backends/{action}",
                {}, body)
            assert code == 403, (action, body, code, out)
            assert out["ok"] is False
            assert out["code"] == BM.REFUSAL_CODE
            assert out["owner"] == "qubit-policy"
            assert out["action"] == action
            assert "qubit gateway migrate" in out["qubit_counterpart"]
            assert out["rollback"]
    assert calls == []
    assert _tree(tmp_path) == before, "refusals must not write or rewrite files"


def test_apply_and_restore_honor_emergency_stop_latch(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    monkeypatch.setattr("voicebridge.broker.estop_engaged", lambda _cfg: True)
    for action in ("apply", "restore"):
        code, out = HC.dispatch(
            cfg, "POST", f"/api/gateway/migrate/backends/{action}", {},
            {"confirm": True})
        assert code == 403, (action, code, out)
        assert out["code"] == "EMERGENCY_STOP"


def test_no_dashboard_secret_or_url_userinfo_leaks(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC

    secret = "secret-backend-migration-never-served"
    monkeypatch.setenv("QUBIT_DASHBOARD_BASIC_AUTH_PASSWORD", secret)
    monkeypatch.setenv("HERMES_DASHBOARD_BASIC_AUTH_PASSWORD", secret)
    home = tmp_path / f"qhome-{secret}"
    cfg = _cfg(tmp_path, monkeypatch, home)

    for method, path, body in [
        ("GET", "/api/gateway/migrate/backends/plan", {}),
        ("GET", "/api/gateway/migrate/backends/status", {}),
        ("POST", "/api/gateway/migrate/backends/apply", {}),
        ("POST", "/api/gateway/migrate/backends/restore", {}),
    ]:
        code, out = HC.dispatch(cfg, method, path, {}, body)
        assert code in (200, 403), (method, path, code)
        assert secret not in repr(out), (method, path, out)

    from voicebridge import qubit_backend_migration as BM
    assert secret not in repr(BM.plan_payload(Path("/tmp"), None))
    assert BM._scrub("https://admin:pw@relay.example/x") == \
        "https://***@relay.example/x"
