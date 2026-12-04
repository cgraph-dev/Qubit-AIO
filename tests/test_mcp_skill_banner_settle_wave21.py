"""MCP + skill mutations settle through the pending-approvals banner.

Compat MCP/skill writes stage through ``_compat_confirm`` (409 +
``confirmation_id``). The shared banner's id-only ``POST /api/ops/confirm``
must execute the SAME canonical backend exactly once — not fail
``CONFIRM_UNSUPPORTED``. This pins the ``dashboard_ops._compat_runner``
branches and the staged payloads (``skills_update`` carries the new content;
MCP create carries the validated, reference-only server fields).

Hermetic: temp XDG_*/QUBIT_HOME only; no live service, network, or subprocess.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

pytestmark = pytest.mark.unit


def _cfg(tmp_path, monkeypatch):
    from voicebridge import config as C

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "c"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "s"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "d"))
    monkeypatch.setenv("QUBIT_HOME", str(tmp_path / "qh"))
    p = tmp_path / "voice.yaml"
    p.write_text("logging:\n  jsonl: false\n")
    cfg = C.Config.load(p)
    from voicebridge import qubit_runtime

    qubit_runtime.use_qubit_home(cfg)
    return cfg


def test_compat_runner_has_mcp_and_skill_mutation_branches():
    from voicebridge import dashboard_ops as OPS

    for action in ("skills_update", "skills_delete", "mcp_server_create",
                   "mcp_server_delete", "mcp_server_enabled",
                   "mcp_server_auth"):
        assert OPS._compat_runner(action) is not None, action


def _seed_skill(tmp_path) -> Path:
    import os

    d = Path(os.environ["QUBIT_HOME"]) / "skills" / "demo"
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text(
        "---\nname: demo\ndescription: x.\n---\n\nOld body.\n")
    return d


def _settle(cfg, out):
    from voicebridge import dashboard_ops as OPS

    assert out.get("code") == "CONFIRM_REQUIRED", out
    cid = out.get("confirmation_id")
    assert cid, out
    return OPS.confirm_op(cfg, cid, actor="dashboard:user",
                          session="dashboard")


def test_skills_update_settles_through_banner(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch)
    from voicebridge import qubit_compat as HC

    d = _seed_skill(cfg)
    new = "---\nname: demo\ndescription: x.\n---\n\nNew body.\n"
    code, staged = HC.skill_update(cfg, {}, {"name": "demo", "content": new},
                                   {})
    assert code == 409
    # nothing applied before confirmation
    assert "Old body." in (d / "SKILL.md").read_text()

    out = _settle(cfg, staged)
    assert out["state"] == "executed", out
    assert (d / "SKILL.md").read_text() == new

    # settle-once: a replay cannot double-apply
    from voicebridge import dashboard_ops as OPS

    again = OPS.confirm_op(cfg, staged["confirmation_id"],
                           actor="dashboard:user", session="dashboard")
    assert again["state"] == "failed", again


def test_skill_editor_body_profile_and_replay_stay_in_the_original_home(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch)
    from voicebridge import qubit_compat as HC

    root = tmp_path / "qh"
    files = {}
    for profile in ("default", "work", "sibling"):
        home = root if profile == "default" else root / "profiles" / profile
        skill = home / "skills/demo/SKILL.md"
        skill.parent.mkdir(parents=True)
        (home / "config.yaml").write_text("{}\n", encoding="utf-8")
        skill.write_text(f"---\nname: demo\ndescription: Fixture skill.\n---\n\n{profile} original.\n")
        files[profile] = skill
    before = {name: file.read_bytes() for name, file in files.items()}
    updated = "---\nname: demo\ndescription: Fixture skill.\n---\n\nWork edit.\n"
    body = {"name": "demo", "content": updated, "profile": "work"}
    endpoint = "/api/skills/content"

    code, response = HC.dispatch(cfg, "PUT", endpoint, {"profile": "sibling"}, body)
    assert code == 400 and response["code"] == "PROFILE_MISMATCH"
    code, staged = HC.dispatch(cfg, "PUT", endpoint, {}, body)
    assert code == 409 and staged["confirmation_id"]
    token = staged["confirmation_id"]
    code, _ = HC.dispatch(cfg, "PUT", endpoint, {}, {**body, "profile": "sibling", "confirmation_id": token})
    assert code == 409
    assert all(file.read_bytes() == before[name] for name, file in files.items())

    code, _ = HC.dispatch(cfg, "PUT", endpoint, {"profile": "work"}, {**body, "confirmation_id": token})
    assert code == 200 and files["work"].read_text() == updated
    code, _ = HC.dispatch(cfg, "PUT", endpoint, {"profile": "work"}, {**body, "confirmation_id": token})
    assert code == 409
    assert all(files[name].read_bytes() == before[name] for name in ("default", "sibling"))


def test_stale_skill_edit_fails_through_both_confirmation_paths(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch)
    from voicebridge import qubit_compat as HC

    skill = _seed_skill(cfg) / "SKILL.md"
    endpoint = "/api/skills/content"
    query = {"name": "demo"}
    code, opened = HC.dispatch(cfg, "GET", endpoint, query, {})
    assert code == 200 and len(opened["revision"]) == 64

    draft = {"name": "demo", "expected_revision": opened["revision"]}
    older = {**draft, "content": opened["content"].replace("Old body.", "Older draft.")}
    newer = {**draft, "content": opened["content"].replace("Old body.", "Saved first.")}
    _, direct = HC.dispatch(cfg, "PUT", endpoint, {}, older)
    _, banner = HC.dispatch(cfg, "PUT", endpoint, {}, {**older, "content": older["content"] + "\n"})
    assert direct["code"] == banner["code"] == "CONFIRM_REQUIRED"
    assert direct["confirmation_id"] != banner["confirmation_id"]
    code, _ = HC.dispatch(cfg, "PUT", endpoint, {}, {**newer, "confirm": True})
    assert code == 200

    code, conflict = HC.dispatch(cfg, "PUT", endpoint, {},
                                  {**older, "confirmation_id": direct["confirmation_id"]})
    assert code == 409 and conflict["code"] == "SKILL_EDIT_CONFLICT"
    failed = _settle(cfg, banner)
    assert failed["state"] == "failed" and failed["code"] == "SKILL_EDIT_CONFLICT", failed
    assert skill.read_text() == newer["content"]

    code, latest = HC.dispatch(cfg, "GET", endpoint, query, {})
    assert code == 200 and latest["revision"] != opened["revision"]
    code, _ = HC.dispatch(cfg, "PUT", endpoint, {},
                          {**older, "expected_revision": latest["revision"], "confirm": True})
    assert code == 200 and skill.read_text() == older["content"]


def test_named_skill_delete_cannot_fall_back_to_shared_permissions(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch)
    from voicebridge import permissions, qubit_compat as HC

    profile = tmp_path / "qh" / "profiles" / "work"
    profile.mkdir(parents=True)
    (profile / "config.yaml").write_text("{}\n", encoding="utf-8")

    def unexpected_store(_cfg):
        pytest.fail("A named-profile delete reached the machine-wide permission store")

    monkeypatch.setattr(permissions, "permissions_store", unexpected_store)
    status, reply = HC.dispatch(cfg, "DELETE", "/api/skills", {},
                                {"name": "missing", "profile": "work", "confirm": True})
    assert status == 404 and reply["code"] == "NOT_FOUND"


def test_skills_delete_settles_through_banner(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch)
    from voicebridge import qubit_compat as HC

    d = _seed_skill(cfg)
    code, staged = HC.skill_delete(cfg, {"name": "demo"}, {"name": "demo"}, {})
    assert code == 409
    assert d.exists()

    out = _settle(cfg, staged)
    assert out["state"] == "executed", out
    assert not d.exists()


def test_mcp_create_enable_delete_settle_through_banner(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch)
    from voicebridge import mcp_servers as MS
    from voicebridge import qubit_compat as HC

    code, staged = HC.mcp_create(
        cfg, {}, {"name": "probe", "transport": "stdio", "command": "echo",
                  "args": ["hi"], "capabilities": ["ping"]}, {})
    assert code == 409
    assert MS.list_servers(cfg)["servers"] == []

    out = _settle(cfg, staged)
    assert out["state"] == "executed", out
    rows = {s["name"]: s for s in MS.list_servers(cfg)["servers"]}
    assert rows["probe"]["enabled"] is False
    assert rows["probe"]["capabilities"] == ["ping"]

    code, staged = HC.mcp_set_enabled(cfg, {}, {"enabled": True},
                                      {"id": "probe"})
    assert code == 409
    out = _settle(cfg, staged)
    assert out["state"] == "executed", out
    rows = {s["name"]: s for s in MS.list_servers(cfg)["servers"]}
    assert rows["probe"]["enabled"] is True

    code, staged = HC.mcp_delete(cfg, {}, {"name": "probe"}, {"id": "probe"})
    assert code == 409
    out = _settle(cfg, staged)
    assert out["state"] == "executed", out
    assert MS.list_servers(cfg)["servers"] == []


def test_mcp_auth_reference_settles_through_banner(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch)
    from voicebridge import mcp_servers as MS
    from voicebridge import qubit_compat as HC

    code, out = HC.mcp_create(
        cfg, {}, {"name": "authsrv", "transport": "http",
                  "url": "https://example.test/mcp", "confirm": True}, {})
    assert code == 200, out

    code, staged = HC.mcp_auth(cfg, {}, {"name": "authsrv",
                                        "reference": "env:MCP_TOKEN"},
                               {"id": "authsrv"})
    assert code == 409, staged

    out = _settle(cfg, staged)
    assert out["state"] == "executed", out
    rec = [s for s in MS.list_servers(cfg)["servers"]
           if s["name"] == "authsrv"][0]
    assert rec["auth"] != "none"
