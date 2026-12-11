"""Dashboard profiles: list and row actions share ONE registry (the reference).

The reference profile authority is ``qubit_cli.profiles`` — the real per-profile
home directories ``qubit agent profile`` manages. The Profiles page list, the
create, and every row action (model / description / SOUL / rename / delete /
active) now address that ONE registry, so no row shows a control that cannot
resolve. Model/provider are echoed from the profile's own config (never a
fabricated ``ollama-local``).

Hermetic: tmp XDG state + tmp HOME only; the CLI wrapper is written under the
temp HOME so no operator bin dir is touched.
"""
from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _stub_model_validation(monkeypatch):
    """Hermetic: the real ``switch_model`` probes provider catalogs/credentials.
    This tmp home has neither, so stub it to the accepted result and exercise the
    create/set *persistence* contract the suite actually guards (the credential
    rejection path is covered by the vendored
    ``qubit_runtime/tests/qubit_cli/test_web_profiles_model_scope.py``)."""
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    if str(root / "qubit_runtime") not in sys.path:
        sys.path.insert(0, str(root / "qubit_runtime"))
    from qubit_cli import model_switch

    def _fake(**kw):
        return model_switch.ModelSwitchResult(
            success=True, new_model=kw.get("raw_input", ""),
            target_provider=kw.get("explicit_provider", ""),
            provider_changed=True, base_url="https://example.invalid/v1")

    monkeypatch.setattr(model_switch, "switch_model", _fake)


def _cfg(tmp_path, monkeypatch):
    from voicebridge import config as C

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "c"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "s"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "d"))
    # The vendored registry lists the built-in ``default`` profile only when the
    # Qubit home exists (``list_profiles`` skips a missing default home). Create
    # the canonical runtime home for this isolated machine first.
    from voicebridge import config as C

    C.canonical_runtime_home().mkdir(parents=True, exist_ok=True)
    p = tmp_path / "voice.yaml"
    p.write_text("logging:\n  jsonl: false\n")
    return C.Config.load(p)


def _rows(cfg):
    from voicebridge import qubit_compat as QC

    code, out = QC.h_profiles(cfg, {}, {}, {})
    assert code == 200, out
    return {r["name"]: r for r in out["profiles"]}


def _create(cfg, name="p9u", **fields):
    from voicebridge import qubit_compat as QC

    body = {"name": name, "confirm": True, "no_skills": True}
    body.update(fields)
    code, out = QC.h_profile_create(cfg, {}, body, {})
    assert code == 200, out
    return out


def test_list_serves_the_reference_registry(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch)
    rows = _rows(cfg)
    assert "default" in rows, rows  # the built-in profile always lists


def test_create_honors_fields_and_appears_in_list(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as QC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = QC.h_profile_create(cfg, {}, {"name": "p9u"}, {})
    assert code == 409 and out["code"] == "CONFIRM_REQUIRED", out

    out = _create(cfg, "p9u", description="a probe",
                  provider="opencode-go", model="deepseek-v4-flash")
    assert out["model_set"] is True, out

    rows = _rows(cfg)
    assert "p9u" in rows, rows
    assert rows["p9u"]["model"] == "deepseek-v4-flash", rows["p9u"]
    assert rows["p9u"]["provider"] == "opencode-go", rows["p9u"]
    assert rows["p9u"]["description"] == "a probe", rows["p9u"]


def test_set_model_echoes_stored_values_not_fabricated(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as QC

    cfg = _cfg(tmp_path, monkeypatch)
    _create(cfg, "p9u")

    code, out = QC.profile_model(
        cfg, {}, {"provider": "opencode-go", "model": "deepseek-v4-flash",
                  "confirm": True}, {"name": "p9u"})
    assert code == 200, out
    assert out["provider"] == "opencode-go", out
    assert out["model"] == "deepseek-v4-flash", out
    assert out["provider"] != "ollama-local", out

    rows = _rows(cfg)
    assert rows["p9u"]["provider"] == "opencode-go", rows["p9u"]
    assert rows["p9u"]["model"] == "deepseek-v4-flash", rows["p9u"]


def test_model_approval_and_agent_roster_stay_with_the_target_profile(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as QC

    cfg = _cfg(tmp_path, monkeypatch)
    _create(cfg, "work")
    _create(cfg, "peer")
    target = {"name": "work"}
    choice = {"provider": "opencode-go", "model": "deepseek-v4-flash"}
    code, staged = QC.profile_model(cfg, {}, choice, target)
    assert code == 409, staged
    replay = {**choice, "confirmation_id": staged["confirmation_id"], "confirm": True}

    for fields, route in [
        (replay, {"name": "peer"}),
        ({**replay, "model": "changed"}, target),
        ({**replay, "provider": "changed"}, target),
    ]:
        code, result = QC.profile_model(cfg, {}, fields, route)
        assert code == 409, result
    rows = _rows(cfg)
    assert rows["work"]["model"] is None
    assert rows["peer"]["model"] is None

    code, result = QC.profile_model(cfg, {}, replay, target)
    assert code == 200, result
    code, result = QC.profile_model(cfg, {}, replay, target)
    assert code == 409, result

    code, roster = QC.h_agents(cfg, {"profile": "work"}, {}, {})
    assert code == 200, roster
    assert roster["agents"] == [
        {"id": "profile:work", "kind": "profile", "state": "Configured", **choice}
    ]
    assert "worker" not in roster
    code, peer = QC.h_agents(cfg, {"profile": "peer"}, {}, {})
    assert code == 200, peer
    assert peer["agents"][0]["state"] == "No saved model"
    code, missing = QC.h_agents(cfg, {"profile": "missing"}, {}, {})
    assert code == 404, missing


def test_description_and_soul_round_trip(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as QC

    cfg = _cfg(tmp_path, monkeypatch)
    _create(cfg, "p9u")

    code, out = QC.profile_desc(
        cfg, {}, {"description": "hello", "confirm": True}, {"name": "p9u"})
    assert code == 200 and out["description"] == "hello", out
    assert _rows(cfg)["p9u"]["description"] == "hello"

    code, out = QC.profile_soul_set(
        cfg, {}, {"content": "SOUL-BODY", "confirm": True}, {"name": "p9u"})
    assert code == 200, out
    code, out = QC.h_profile_soul(cfg, {}, {}, {"name": "p9u"})
    assert code == 200 and out["content"] == "SOUL-BODY", out


def test_rename_moves_the_profile_and_frees_the_name(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as QC

    cfg = _cfg(tmp_path, monkeypatch)
    _create(cfg, "p9u")

    code, out = QC.profile_rename(
        cfg, {}, {"new_name": "p9u-renamed", "confirm": True}, {"name": "p9u"})
    assert code == 200 and out["name"] == "p9u-renamed", out
    rows = _rows(cfg)
    assert "p9u" not in rows and "p9u-renamed" in rows, rows


def test_delete_removes_the_profile_and_frees_the_name(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as QC

    cfg = _cfg(tmp_path, monkeypatch)
    _create(cfg, "p9u")

    code, out = QC.profile_delete(cfg, {}, {"confirm": True}, {"name": "p9u"})
    assert code == 200 and out["removed"] is True, out
    assert "p9u" not in _rows(cfg)

    # The name is no longer occupied: a re-create succeeds.
    _create(cfg, "p9u")


def test_delete_default_is_refused(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as QC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = QC.profile_delete(cfg, {}, {"confirm": True},
                                  {"name": "default"})
    assert code == 400, out
    assert out["code"] == "PROFILE_BAD_NAME", out


def test_active_selection_round_trips(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as QC

    cfg = _cfg(tmp_path, monkeypatch)
    _create(cfg, "p9u")

    code, out = QC.profiles_active_set(cfg, {}, {"active": "p9u"}, {})
    assert code == 200 and out["active"] == "p9u", out
    code, out = QC.h_profiles_active(cfg, {}, {}, {})
    assert code == 200 and out["active"] == "p9u", out

    code, out = QC.profiles_active_set(cfg, {}, {"active": "nope"}, {})
    assert code == 404 and out["code"] == "PROFILE_NOT_FOUND", out


def test_profile_create_approval_keeps_the_form_and_private_fields_bound(tmp_path, monkeypatch):
    from voicebridge import dashboard_ops as OPS
    from voicebridge import qubit_compat as QC

    cfg = _cfg(tmp_path, monkeypatch)
    profile = {"name": "profile-fixture", "description": "Approved description",
               "no_skills": True}
    code, staged = QC.h_profile_create(cfg, {}, profile, {})
    assert code == 409
    cid = staged["confirmation_id"]
    payload = OPS._journal(cfg).get(cid).meta["payload"]
    assert set(payload) == {"name", "proof"}
    code, _ = QC.h_profile_create(cfg, {}, {
        **profile, "description": "Different description", "confirmation_id": cid,
    }, {})
    assert code == 409 and "profile-fixture" not in _rows(cfg)
    code, out = QC.h_profile_create(cfg, {}, {**profile, "confirmation_id": cid}, {})
    assert code == 200 and out["name"] == "profile-fixture"
    assert _rows(cfg)["profile-fixture"]["description"] == "Approved description"
    home = QC._profiles_module(cfg).get_profile_dir("profile-fixture")
    assert not any((home / "skills").rglob("SKILL.md"))


def test_profile_create_persists_stdio_environment_in_the_new_profile(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as QC
    import yaml

    cfg = _cfg(tmp_path, monkeypatch)
    name = "builder-mcp-env"
    fixture = "builder-synthetic-credential"
    code, out = QC.h_profile_create(cfg, {}, {
        "name": name, "no_skills": True, "confirm": True,
        "mcp_servers": [{
            "name": "builder-mcp", "transport": "stdio", "command": "printf",
            "env_values": {"EXAMPLE_VALUE": fixture},
        }],
    }, {})
    assert code == 200 and out["mcp_written"] == 1, out
    home = QC._profiles_module(cfg).get_profile_dir(name)
    config = (home / "config.yaml").read_text()
    assert fixture not in config
    reference = yaml.safe_load(config)["mcp_servers"]["builder-mcp"]["env"]["EXAMPLE_VALUE"]
    key = reference[6:-1]
    assert key.startswith("QUBIT_MCP_")
    assert f"{key}={fixture}" in (home / ".env").read_text()


def test_profile_create_empty_skill_selection_disables_seeded_skills(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as QC
    from qubit_cli import profiles
    import yaml

    cfg = _cfg(tmp_path, monkeypatch)

    def seed(home, **kwargs):
        from agent.skill_utils import ESSENTIAL_SKILLS

        for name in {"builder-demo", *ESSENTIAL_SKILLS}:
            skill = home / "skills" / "test" / name / "SKILL.md"
            skill.parent.mkdir(parents=True, exist_ok=True)
            skill.write_text(f"---\nname: {name}\n---\n")

    monkeypatch.setattr(profiles, "seed_profile_skills", seed)
    code, out = QC.h_profile_create(cfg, {}, {
        "name": "builder-empty-skills", "keep_skills": [], "confirm": True,
    }, {})
    assert code == 200 and out["skills_disabled"] == 1, out
    home = QC._profiles_module(cfg).get_profile_dir("builder-empty-skills")
    assert yaml.safe_load((home / "config.yaml").read_text())["skills"]["disabled"] == ["builder-demo"]


def test_profile_rename_and_delete_approvals_keep_the_original_target(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as QC

    cfg = _cfg(tmp_path, monkeypatch)
    _create(cfg, "profile-first")
    _create(cfg, "profile-second")
    first = {"name": "profile-first"}
    second = {"name": "profile-second"}
    update = {"new_name": "profile-renamed"}
    code, staged = QC.profile_rename(cfg, {}, update, first)
    assert code == 409
    cid = staged["confirmation_id"]
    code, _ = QC.profile_rename(cfg, {}, {**update, "confirmation_id": cid}, second)
    assert code == 409 and "profile-second" in _rows(cfg)
    code, out = QC.profile_rename(cfg, {}, {**update, "confirmation_id": cid}, first)
    assert code == 200 and out["name"] == "profile-renamed"

    renamed = {"name": "profile-renamed"}
    code, staged = QC.profile_delete(cfg, {}, {}, renamed)
    assert code == 409
    cid = staged["confirmation_id"]
    query = {"confirmation_id": cid, "confirm": "true"}
    code, _ = QC.profile_delete(cfg, query, {}, second)
    assert code == 409 and "profile-second" in _rows(cfg)
    code, _ = QC.profile_delete(cfg, query, {}, renamed)
    assert code == 200
    assert "profile-renamed" not in _rows(cfg) and "profile-second" in _rows(cfg)

    code, _ = QC.profile_delete(cfg, {}, {}, {"name": "default"})
    assert code == 400


def test_portal_status_uses_only_the_selected_profile_credentials(tmp_path, monkeypatch):
    from agent import secret_scope
    from voicebridge import qubit_compat as QC

    cfg = _cfg(tmp_path, monkeypatch)
    first, second = "portal-first", "portal-second"
    fixture = "portal-fixture-secret"
    base = QC._profiles_module(cfg)
    for name, provider in ((first, "anthropic"), (second, "openrouter")):
        home = base.get_profile_dir(name)
        home.mkdir(parents=True)
        (home / "config.yaml").write_text(f"model:\n  provider: {provider}\nweb:\n  backend: firecrawl\n")
        if name == first:
            (home / ".env").write_text(f"FIRECRAWL_API_KEY={fixture}\n")

    prior = secret_scope.is_multiplex_active()
    secret_scope.set_multiplex_active(True)
    try:
        first_status, first_snapshot = QC.h_portal(cfg, {"profile": first}, {}, {})
        second_status, second_snapshot = QC.h_portal(cfg, {"profile": second}, {}, {})
        assert first_status == second_status == 200
        assert first_snapshot["provider"] == "anthropic"
        assert second_snapshot["provider"] == "openrouter"
        assert any(row["state"] == "firecrawl" for row in first_snapshot["features"])
        assert all(row["state"] != "firecrawl" for row in second_snapshot["features"])
        assert fixture not in repr(first_snapshot)
        assert not first_snapshot["subscription_url"]
        invalid, error = QC.h_portal(cfg, {"profile": "missing-portal-profile"}, {}, {})
        assert invalid == 404 and error["code"] == "SETTINGS_PROFILE_INVALID"
    finally:
        secret_scope.set_multiplex_active(prior)
