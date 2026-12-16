"""Qubit curated, pinned remote plugin index (Owner Decision #1, 2026-09-23;
install policy amended by owner: fetch curated entries at the pin).

Proves, through the production compat dispatcher and the catalog module:

* ``GET /api/dashboard/plugins/catalog`` serves a curated, pinned index
  alongside the real local loadable catalog, clearly marked ``curated`` +
  ``pinned``;
* every pinned entry is a real remote source with a full 40-character commit
  SHA, a license field, and provenance — and every ``pinned_ref`` matches the
  original curated pins or the corresponding vendored catalog YAML
  (no fabricated entries);
* ``GET /api/dashboard/plugins/hub`` surfaces the same ``catalog_index``;
* the install path is pinned/verified and routed through the canonical
  e-stop -> confirmation -> audit gate, then fetched at exactly the pinned
  SHA through the vendored catalog pipeline (kill-list, exact-SHA clone,
  pre-publish scan, admission-gated enable): no confirm is a typed 409, an
  off-pin ``ref`` is a typed mismatch, an unknown name is a typed 404, and
  the fetch core receives the curated pin;
* raw, unvetted (non-index) remote fetch stays a typed ``BLOCKED_REMOTE_PLUGIN``
  refusal.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

_SHA40 = re.compile(r"^[0-9a-f]{40}$")


def _cfg(tmp_path, monkeypatch):
    from voicebridge import config as C

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "c"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "s"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "d"))
    monkeypatch.setenv("QUBIT_HOME", str(tmp_path / "qhome"))
    p = tmp_path / "voice.yaml"
    p.write_text("logging:\n  jsonl: false\n")
    return C.Config.load(p)


def _catalog(cfg, query=None):
    from voicebridge import qubit_compat as HC

    return HC.dispatch(cfg, "GET", "/api/dashboard/plugins/catalog",
                       dict(query or {}), {})


# Original name/ref pairs from qubit_runtime/qubit_cli/data/plugin_index.json
# at 42d64b846d3a5e0ca2f6cca2ccfd2328faf8c598, before the runtime reset.
# Keep these independent of the product catalog, including in shallow clones.
_ORIGINAL_PINS = {
    "hermes-media-studio": "e8d59971d2b7901405b39dac7b03bdd616272d0d",
    "hermes-telegram-business": "e905f3bc5eeaa5a9dab9bc5155601b3ebec75757",
    "plugin-llm-example": "38fe0fb53eff98d477f807432e965429e665ca33",
    "plugin-llm-async-example": "38fe0fb53eff98d477f807432e965429e665ca33",
    "hermes-plugin-chrome-profiles": "5b9c3257b464c0f926d4355149a8aed9c8f307b4"
}


def test_pinned_index_route_is_registered():
    from voicebridge import qubit_compat as HC

    route, _ = HC.match("GET", "/api/dashboard/plugins/catalog")
    assert route is not None and route["handler"] == "plugins_catalog"
    install, _ = HC.match("POST", "/api/dashboard/agent-plugins/install")
    assert install is not None and install["handler"] == "h_agent_plugin_install"


def test_catalog_serves_curated_pinned_index(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch)
    code, out = _catalog(cfg)
    assert code == 200 and out["ok"] is True
    idx = out["pinned_index"]
    assert idx["state"] == "CURATED_PINNED"
    assert idx["curated"] is True and idx["pinned"] is True
    assert idx["schema"] == "qubit-pinned-plugin-index/1"
    assert idx["count"] == len(idx["entries"]) >= 1
    assert idx["license_note"]
    assert idx["install"]["code"] == "PLUGIN_INDEX_INSTALLABLE"
    assert idx["install"]["state"] == "READY"
    for entry in idx["entries"]:
        assert entry["name"]
        # B4-06: the served display row is de-branded; the real upstream source
        # lives only in the internal ``provenance`` sub-field.
        assert "nousresearch" not in json.dumps(
            {k: v for k, v in entry.items() if k != "provenance"}).lower()
        assert entry["provenance"]["upstream_repo"].startswith("https://")
        assert _SHA40.match(entry["pinned_ref"]), entry
        assert entry["license"] == "unverified"
        assert entry["pinned"] is True
        if entry.get("curated"):
            assert entry["provenance"]["curation"] == "curated+pinned"
        else:
            assert entry["review"] == "unreviewed"
            assert entry["provenance"]["curation"] == "upstream-unreviewed"


def test_pinned_refs_match_the_vendored_source_index(tmp_path, monkeypatch):
    """Every served pin is the real pin from the vendored source index — no
    fabricated entries, no invented SHAs."""
    cfg = _cfg(tmp_path, monkeypatch)
    code, out = _catalog(cfg)
    assert code == 200
    # B4-06: served ids are de-branded; the provenance source_name is the link
    # back to the vendored source index.
    import yaml

    catalog = REPO_ROOT / "qubit_runtime" / "plugin-catalog"
    upstream = set()
    for path in catalog.glob("*.yaml"):
        row = yaml.safe_load(path.read_text(encoding="utf-8"))
        if isinstance(row, dict) and row.get("sha"):
            upstream.add((row["name"], row["repo"], row["sha"].lower()))
    assert upstream
    curated = {}
    unreviewed = set()
    # Chrome Profiles was repinned to its catalog SHA in 9bedabba7.
    # Check each row before aggregating so one cannot mask a bad pin.
    for entry in out["pinned_index"]["entries"]:
        name = entry["provenance"]["source_name"]
        if entry["curated"]:
            assert entry["provenance"]["source_ref"] == _ORIGINAL_PINS[name]
            if name == "hermes-plugin-chrome-profiles":
                repo = entry["provenance"]["upstream_repo"]
                assert (name, repo, entry["pinned_ref"]) in upstream
            else:
                assert entry["pinned_ref"] == _ORIGINAL_PINS[name]
            curated[name] = entry["provenance"]["source_ref"]
        else:
            repo = entry["provenance"]["upstream_repo"]
            assert (name, repo, entry["pinned_ref"]) in upstream
            unreviewed.add(name)
    assert curated == _ORIGINAL_PINS
    assert unreviewed
    source_path = REPO_ROOT / "qubit_runtime" / "qubit_cli" / "data" / "plugin_index.json"
    if source_path.exists():
        source = json.loads(source_path.read_text(encoding="utf-8"))
        pins = {p["name"]: p["ref"] for p in source["plugins"]}
        for name, ref in curated.items():
            assert pins[name] == ref


def test_hub_surfaces_the_catalog_index(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = HC.dispatch(cfg, "GET", "/api/dashboard/plugins/hub", {}, {})
    assert code == 200 and out["ok"] is True
    idx = out["catalog_index"]
    assert idx["state"] == "CURATED_PINNED" and idx["count"] >= 1


def test_raw_remote_fetch_stays_refused(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch)
    code, out = _catalog(cfg)
    assert code == 200
    remote = out["remote"]
    assert remote["state"] == "REFUSED"
    assert remote["code"] == "BLOCKED_REMOTE_PLUGIN"
    assert remote["prerequisite"]
    # The index block itself keeps the raw-fetch refusal explicit.
    assert out["pinned_index"]["raw_remote_fetch"]["code"] == "BLOCKED_REMOTE_PLUGIN"


def test_pinned_index_search_filters_real_entries(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch)
    code, out = _catalog(cfg, {"q": "telegram"})
    assert code == 200
    names = {e["name"] for e in out["pinned_index"]["entries"]}
    assert "qubit-telegram-business" in names, names
    code, out = _catalog(cfg, {"q": "zzz-no-match"})
    assert code == 200
    assert out["pinned_index"]["entries"] == []


@pytest.mark.parametrize("enable", [True, False])
def test_install_requires_confirmation_then_fetches_at_pin(tmp_path, monkeypatch, enable):
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    # No confirm -> canonical 409 (nothing fetched).
    code, out = HC.dispatch(
        cfg, "POST", "/api/dashboard/agent-plugins/install", {},
        {"catalog_name": "qubit-media-studio"})
    assert code == 409
    assert out["code"] == "PLUGIN_CONFIRM_REQUIRED"
    # Confirmed install goes to the vendored fetch core at the curated pin —
    # hermetic here by stubbing the network boundary (the core), while the
    # pin resolution, gate, and enable wiring stay real.
    from voicebridge import plugin_catalog as PC

    PC._prepare_runtime(cfg)
    from qubit_cli import plugins_cmd_catalog as _VCC
    calls = {}

    def _fake_install(entry, **kw):
        calls["repo"] = entry.repo
        calls["sha"] = entry.sha
        calls["ref"] = kw.get("ref")
        return ("/tmp/fake-target", {"name": "fake-from-index"}, "fake-from-index")

    monkeypatch.setattr(_VCC, "install_catalog_entry", _fake_install)
    from qubit_cli import plugins_cmd as _PCM
    monkeypatch.setattr(_PCM, "_set_plugin_enabled",
                        lambda *a, **k: calls.setdefault("enabled", True))
    import qubit_cli.plugins_activation as _PA
    monkeypatch.setattr(_PA, "activate_plugin_now", lambda *a, **k: {})
    code, out = HC.dispatch(
        cfg, "POST", "/api/dashboard/agent-plugins/install", {},
        {"catalog_name": "plugin-llm-example", "confirm": True, "enable": enable})
    assert code == 200, out
    assert out["ok"] is True and out["state"] == "INSTALLED", out
    assert out["revision"] == out["pinned_ref"]
    assert calls["sha"] == out["pinned_ref"]
    assert out["enabled"] is enable
    assert bool(calls.get("enabled")) is enable


def test_install_off_pin_ref_is_a_typed_mismatch(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = HC.dispatch(
        cfg, "POST", "/api/dashboard/agent-plugins/install", {},
        {"catalog_name": "qubit-media-studio", "ref": "0" * 40, "confirm": True})
    assert code == 403
    assert out["code"] == "PLUGIN_INDEX_REF_MISMATCH"


def test_install_unknown_catalog_name_is_typed_not_found(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = HC.dispatch(
        cfg, "POST", "/api/dashboard/agent-plugins/install", {},
        {"catalog_name": "zzz-not-in-index", "confirm": True})
    assert code == 404
    assert out["code"] == "PLUGIN_INDEX_NOT_FOUND"


def test_install_from_index_refuses_while_estop_latched(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC
    from voicebridge.power import power_control_store

    cfg = _cfg(tmp_path, monkeypatch)
    power_control_store(cfg).set(emergency_stop=True, global_disable=False,
                                 issued_by="cli:user")
    try:
        code, out = HC.dispatch(
            cfg, "POST", "/api/dashboard/agent-plugins/install", {},
            {"catalog_name": "qubit-media-studio", "confirm": True})
        assert code == 403
        assert out["code"] == "PLUGIN_ESTOP"
    finally:
        power_control_store(cfg).set(emergency_stop=False,
                                     global_disable=False, issued_by="cli:user")


def test_install_from_index_module_audits_and_fetches_at_pin(tmp_path,
                                                              monkeypatch):
    from voicebridge import plugin_catalog as PC

    cfg = _cfg(tmp_path, monkeypatch)
    PC._prepare_runtime(cfg)
    from qubit_cli import plugins_cmd_catalog as _VCC
    calls = {}

    def _fake_install(entry, **kw):
        calls["name"] = entry.name
        calls["repo"] = entry.repo
        calls["sha"] = entry.sha
        return ("/tmp/fake-target", {"name": "fake-from-index"}, "fake-from-index")

    monkeypatch.setattr(_VCC, "install_catalog_entry", _fake_install)
    from qubit_cli import plugins_cmd as _PCM
    monkeypatch.setattr(_PCM, "_set_plugin_enabled", lambda *a, **k: None)
    import qubit_cli.plugins_activation as _PA
    monkeypatch.setattr(_PA, "activate_plugin_now", lambda *a, **k: {})
    out = PC.install_from_index(cfg, "qubit-telegram-business", confirmed=True,
                                requested_by="test")
    assert out["ok"] is True and out["state"] == "INSTALLED", out
    assert out["pinned_ref"] == "e905f3bc5eeaa5a9dab9bc5155601b3ebec75757"
    assert out["revision"] == out["pinned_ref"]
    # The core was asked for the curated upstream repo at exactly the pin.
    assert calls["sha"] == out["pinned_ref"]
    assert "hermes-telegram-business" in calls["repo"]
    # Nothing reaches the network in this test: the fetch core is stubbed,
    # and no plugin tree was published into the store.
    plugins_dir = Path(cfg.state_dir()) / "plugins"
    assert not plugins_dir.exists() or not any(plugins_dir.iterdir())


def test_upstream_catalog_rows_are_installable_unreviewed(tmp_path, monkeypatch):
    from voicebridge import plugin_catalog as PC

    cfg = _cfg(tmp_path, monkeypatch)
    rows = PC.pinned_index_entries()
    upstream = [r for r in rows if not r.get("curated")]
    assert len(upstream) >= 290, len(upstream)
    by_name = {r["name"]: r for r in rows}
    adspirer = by_name.get("adspirer")
    assert adspirer is not None and adspirer["pinned_ref"].startswith("4688c38")
    assert adspirer["review"] == "unreviewed"
    # Resolution by upstream name (the Hermes catalog key).
    assert PC._index_entry("adspirer")["pinned_ref"] == adspirer["pinned_ref"]
    # Unreviewed install goes through the same pinned pipeline (core stubbed;
    # pin resolution + warning are real).
    PC._prepare_runtime(cfg)
    from qubit_cli import plugins_cmd_catalog as _VCC
    calls = {}

    def _fake_install(entry, **kw):
        calls["repo"] = entry.repo
        calls["sha"] = entry.sha
        calls["ref"] = kw.get("ref")
        return ("/tmp/fake-target", {"name": "fake-upstream"}, "fake-upstream")

    monkeypatch.setattr(_VCC, "install_catalog_entry", _fake_install)
    from qubit_cli import plugins_cmd as _PCM
    monkeypatch.setattr(_PCM, "_set_plugin_enabled", lambda *a, **k: None)
    import qubit_cli.plugins_activation as _PA
    monkeypatch.setattr(_PA, "activate_plugin_now", lambda *a, **k: {})
    out = PC.install_from_index(cfg, "adspirer", confirmed=True,
                                requested_by="test")
    assert out["ok"] is True and out["state"] == "INSTALLED", out
    assert out["review"] == "unreviewed" and out["warning"], out
    assert calls["sha"] == out["pinned_ref"]


def test_subdir_missing_install_teaches_the_catalog(tmp_path, monkeypatch):
    from voicebridge import plugin_catalog as PC

    cfg = _cfg(tmp_path, monkeypatch)
    PC._prepare_runtime(cfg)
    from qubit_cli import plugins_cmd_catalog as _VCC
    from qubit_cli.plugins_cmd import PluginOperationError

    def _fake_missing(entry, **kw):
        raise PluginOperationError(
            "Plugin subdirectory 'plugins/qubit/markifact' does not exist "
            "in the repository.")

    monkeypatch.setattr(_VCC, "install_catalog_entry", _fake_missing)
    import pytest as _pytest
    with _pytest.raises(Exception) as excinfo:
        PC.install_from_index(cfg, "markifact", confirmed=True,
                              requested_by="test")
    assert "does not exist in the repository" in str(excinfo.value)
    rows = PC.pinned_index_entries(
        known_bad=PC._known_bad_map(cfg))
    row = next(r for r in rows if r["name"] == "markifact")
    assert row["install_state"] == "BROKEN", row
    assert row["install_code"] == "PLUGIN_INDEX_KNOWN_BAD", row
    assert "missing" in row["install_note"]


def test_curated_missing_pin_is_reported_without_marking_other_pins(tmp_path, monkeypatch):
    from voicebridge import plugin_catalog as PC

    cfg = _cfg(tmp_path, monkeypatch)
    name = "qubit-media-studio"
    row = next(row for row in PC.pinned_index_entries() if row["name"] == name)
    assert row["curated"]
    pin = row["pinned_ref"]
    PC._record_known_bad(cfg, name, "0" * 40, "different pin is missing")
    assert PC.pinned_index_block(name, PC._known_bad_map(cfg))["entries"][0]["install_state"] != "BROKEN"

    PC._record_known_bad(cfg, name, pin, "directory missing at the current pin")
    rows = PC.pinned_index_entries(known_bad=PC._known_bad_map(cfg))
    row = next(row for row in rows if row["name"] == name)
    assert row["install_state"] == "BROKEN"
    assert row["install_code"] == "PLUGIN_INDEX_KNOWN_BAD"
    assert row["install_note"] == "directory missing at the current pin"


def test_index_rows_reflect_installed_state(tmp_path, monkeypatch):
    from voicebridge import plugin_catalog as PC

    cfg = _cfg(tmp_path, monkeypatch)
    pin = next(r["pinned_ref"] for r in PC.pinned_index_entries()
               if r["name"] == "agent-log")
    monkeypatch.setattr(PC, "_installed_catalog_map", lambda: {
        "agent-log": {"plugin": "agent-log", "revision": pin,
                      "pinned": True}})
    rows = {r["name"]: r for r in PC.pinned_index_entries()}
    row = rows["agent-log"]
    assert row["installed"] is True, row
    assert row["install_state"] == "INSTALLED", row
    assert row["installed_plugin"] == "agent-log", row


@pytest.mark.parametrize(
    "enable,toggle_reply,unchanged",
    [
        (False, None, True),
        (True, {"ok": True, "unchanged": True}, True),
        (True, {"ok": True, "unchanged": False, "restart_required": False}, False),
        (True, {"ok": False, "error": "fixture admission refused"}, True),
    ],
)
def test_reinstall_at_same_pin_reuses_files_and_honors_enable(tmp_path, monkeypatch,
                                                            enable, toggle_reply, unchanged):
    from voicebridge import plugin_catalog as PC

    cfg = _cfg(tmp_path, monkeypatch)
    pin = next(r["pinned_ref"] for r in PC.pinned_index_entries()
               if r["name"] == "agent-log")
    monkeypatch.setattr(PC, "_installed_catalog_map", lambda: {
        "agent-log": {"plugin": "agent-log", "revision": pin,
                      "pinned": True}})
    from qubit_cli import plugins_cmd, plugins_cmd_catalog as _VCC

    def _boom(entry, **kw):
        raise AssertionError("fetch core must not run for same-pin reinstall")

    monkeypatch.setattr(_VCC, "install_catalog_entry", _boom)
    toggles = []

    def toggle(name, *, enabled):
        toggles.append((name, enabled))
        assert toggle_reply is not None
        return toggle_reply

    monkeypatch.setattr(plugins_cmd, "dashboard_set_agent_plugin_enabled", toggle)
    out = PC.install_from_index(cfg, "agent-log", confirmed=True,
                                enable=enable, requested_by="test")
    assert out["ok"] is True and out["unchanged"] is unchanged, out
    assert out["revision"] == pin
    if not enable:
        assert not toggles
        assert "enabled" not in out
        return
    assert toggles == [("agent-log", True)]
    assert out["enabled"] is toggle_reply["ok"]
    if not toggle_reply["ok"]:
        assert "fixture admission refused" in out["enable_note"]
    if not unchanged:
        assert out["activation"]["restart_required"] is False


def test_retired_plugin_metadata_does_not_report_an_active_install(tmp_path, monkeypatch):
    from voicebridge import plugin_catalog as PC
    from voicebridge.plugin_runtime import PluginRuntimeError

    cfg = _cfg(tmp_path, monkeypatch)
    PC._prepare_runtime(cfg)
    from qubit_cli import plugins_cmd_catalog
    from qubit_cli.plugins_cmd import PluginOperationError
    from qubit_cli.plugins_cmd_git import _install_metadata_path

    name = "agent-log"
    pin = next(r["pinned_ref"] for r in PC.pinned_index_entries() if r["name"] == name)
    metadata = _install_metadata_path()
    plugin = metadata.parent / name
    plugin.mkdir(parents=True)
    (plugin / "plugin.yaml").write_text("name: agent-log\n")
    metadata.write_text(json.dumps({name: {"revision": pin, "pinned": True}}))
    row = next(r for r in PC.pinned_index_entries() if r["name"] == name)
    assert row["installed"] is True and row["install_state"] == "INSTALLED"
    plugin.rename(tmp_path / "retired-plugin")
    assert name not in PC._installed_catalog_map()
    row = next(r for r in PC.pinned_index_entries() if r["name"] == name)
    assert not row.get("installed") and row["install_state"] == "READY"

    attempted = []

    def install(entry, **_kwargs):
        attempted.append(entry.sha)
        raise PluginOperationError("fixture stopped at install")

    monkeypatch.setattr(plugins_cmd_catalog, "install_catalog_entry", install)
    with pytest.raises(PluginRuntimeError, match="fixture stopped at install"):
        PC.install_from_index(cfg, name, ref=pin, confirmed=True)
    assert attempted == [pin]
    assert name in json.loads(metadata.read_text())


def test_pinned_install_and_catalog_use_the_requested_profile(tmp_path, monkeypatch):
    from voicebridge import plugin_catalog as PC, qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    PC._prepare_runtime(cfg)
    from qubit_constants import get_qubit_home

    root = tmp_path / "qhome"
    work = root / "profiles" / "work"
    work.mkdir(parents=True)
    (work / "config.yaml").write_text("{}\n", encoding="utf-8")
    endpoint = "/api/dashboard/agent-plugins/install"
    command = {"catalog_name": "agent-log", "confirm": True}
    calls = []

    def install(_cfg, name, **kwargs):
        calls.append((get_qubit_home(), name, kwargs["confirmed"]))
        return {"ok": True, "plugin_name": name}

    monkeypatch.setattr(PC, "install_from_index", install)
    monkeypatch.setattr(PC, "local_catalog", lambda *_args, **_kwargs: {"home": str(get_qubit_home())})
    assert HC.dispatch(cfg, "POST", endpoint, {"profile": "missing"}, command)[0] == 404
    assert HC.dispatch(cfg, "POST", endpoint, {"profile": "work"},
                       {**command, "profile": "default"})[0] == 400
    assert HC.dispatch(cfg, "POST", endpoint, {"profile": "work"},
                       {**command, "confirmation_id": "unscoped"})[0] == 409
    assert not calls
    assert HC.dispatch(cfg, "POST", endpoint, {"profile": "work"}, command)[0] == 200
    assert HC.dispatch(cfg, "POST", endpoint, {}, {**command, "profile": "work"})[0] == 200
    assert calls == [(work, "agent-log", True)] * 2
    assert _catalog(cfg, {"profile": "work"}) == (200, {"home": str(work)})
    assert _catalog(cfg) == (200, {"home": str(root)})
