"""Latest-Hermes Channels/Webhooks parity: signature scheme pins, list digest,
allowlist metadata, and the curated platform-install catalog.

Hermetic: temp XDG/QUBIT_HOME tree, no network, no live service.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

pytestmark = pytest.mark.unit


def _cfg(tmp_path, monkeypatch):
    for var in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME"):
        (tmp_path / var.lower()).mkdir(parents=True, exist_ok=True)
        monkeypatch.setenv(var, str(tmp_path / var.lower()))
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("QUBIT_HOME", str(home / ".hermes"))
    p = tmp_path / "voice.yaml"
    p.write_text("logging:\n  jsonl: false\nwebui:\n  token: t\n")
    from voicebridge import config as C

    return C.Config.load(p)


def _webhook_payload(name: str, **over):
    base = {
        "name": name,
        "url": "http://127.0.0.1:9/hook",
        "events": ["task.completed"],
        "secret_ref": "env:PARITY_HOOK",
        "confirm": True,
    }
    base.update(over)
    return base


# ---------------------------------------------------------------- webhooks
def test_webhook_signature_create_list_show_update_roundtrip(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC
    from voicebridge import webhooks as W

    cfg = _cfg(tmp_path, monkeypatch)
    code, created = HC.dispatch(cfg, "POST", "/api/webhooks", {},
                                _webhook_payload("pinned", signature="github"))
    assert code == 200, created
    assert created["signature"] == "github"
    assert created["secret_set"] is True

    listing = HC.dispatch(cfg, "GET", "/api/webhooks", {}, {})[1]
    row = next(s for s in listing["subscriptions"] if s["name"] == "pinned")
    assert row["signature"] == "github"
    # The canonical store preserves the secret reference behavior unchanged.
    assert W.show(cfg, "pinned")["subscription"]["secret"] == "env:<reference>"

    # Show includes the same pin through its canonical subscription record.
    code, shown = HC.dispatch(cfg, "GET", "/api/webhooks/pinned", {}, {})
    assert code == 200
    assert shown["result"]["subscription"]["signature"] == "github"

    # PATCH validates and persists a new scheme without touching the secret ref.
    code, updated = HC.dispatch(cfg, "PATCH", "/api/webhooks/pinned", {},
                                {"signature": "linear", "confirm": True})
    assert code == 200, updated
    assert updated["subscription"]["signature"] == "linear"
    assert updated["subscription"]["secret"] == "env:<reference>"
    assert W.show(cfg, "pinned")["subscription"]["signature"] == "linear"
    assert W.show(cfg, "pinned")["subscription"]["secret"] == "env:<reference>"


def test_webhook_create_defaults_generic_and_rejects_invalid_scheme(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC
    from voicebridge import dashboard_ops as OPS
    from voicebridge import webhooks as W

    cfg = _cfg(tmp_path, monkeypatch)
    code, created = HC.dispatch(cfg, "POST", "/api/webhooks", {},
                                _webhook_payload("defaulted"))
    assert code == 200 and created["signature"] == "generic", created

    journal = OPS._journal(cfg)
    before = [entry.id for entry in journal.pending()]
    code, refused = HC.dispatch(
        cfg, "POST", "/api/webhooks", {},
        _webhook_payload("bad-scheme", signature="slack"))
    assert code == 400 and refused["code"] == "WEBHOOK_BAD_INPUT", refused
    assert [entry.id for entry in journal.pending()] == before
    assert "bad-scheme" not in {s["id"] for s in W.list_subs(cfg)["subscriptions"]}

    code, refused = HC.dispatch(
        cfg, "PATCH", "/api/webhooks/defaulted", {},
        {"signature": "nope", "confirm": True})
    assert code == 400 and refused["code"] == "WEBHOOK_BAD_INPUT", refused
    assert W.show(cfg, "defaulted")["subscription"]["signature"] == "generic"


def test_webhook_legacy_record_without_signature_stays_unpinned(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC
    from voicebridge import webhooks as W

    cfg = _cfg(tmp_path, monkeypatch)
    store = Path(cfg.state_dir()) / "webhooks.json"
    store.parent.mkdir(parents=True, exist_ok=True)
    store.write_text(json.dumps({
        "schema": W.SCHEMA,
        "subscriptions": {
            "legacy": {
                "id": "legacy", "url": "http://127.0.0.1:9/hook",
                "events": ["task.completed"], "secret_ref": "env:LEGACY_HOOK",
                "created_at": 1.0, "updated_by": "cli:user",
            }
        },
    }), encoding="utf-8")
    listing = HC.dispatch(cfg, "GET", "/api/webhooks", {}, {})[1]
    row = next(s for s in listing["subscriptions"] if s["name"] == "legacy")
    assert row["signature"] is None
    assert row["secret_set"] is True
    # Updating another field preserves the absent pin (no silent relabel).
    code, updated = HC.dispatch(cfg, "PATCH", "/api/webhooks/legacy", {},
                                {"events": ["deploy"], "confirm": True})
    assert code == 200, updated
    assert W.show(cfg, "legacy")["subscription"]["signature"] is None


def test_staged_create_approval_preserves_signature(tmp_path, monkeypatch):
    from voicebridge import dashboard_ops as OPS
    from voicebridge import qubit_compat as HC
    from voicebridge import webhooks as W

    cfg = _cfg(tmp_path, monkeypatch)
    code, staged = HC.dispatch(
        cfg, "POST", "/api/webhooks", {},
        {"name": "banner-gh", "url": "http://127.0.0.1:9/hook",
         "events": ["test"], "secret_ref": "env:BANNER_HOOK",
         "signature": "gitlab"})
    assert code == 409 and staged["code"] == "CONFIRM_REQUIRED", staged
    out = OPS.confirm_op(cfg, staged["confirmation_id"], actor="dashboard:user",
                         session="dashboard")
    assert out["state"] == "executed", out
    assert W.show(cfg, "banner-gh")["subscription"]["signature"] == "gitlab"


# ----------------------------------------------------------------- channels

def test_messaging_catalog_is_a_qubit_read_authority():
    from voicebridge import webui

    assert webui.qubit_read_authority("/api/messaging/catalog") is True
    assert webui.qubit_read_authority("/api/messaging/platforms/signature") is True


def test_platforms_list_carries_signature_matching_signature_route(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, listing = HC.dispatch(cfg, "GET", "/api/messaging/platforms", {}, {})
    assert code == 200 and listing.get("signature"), listing
    code, sig = HC.dispatch(cfg, "GET", "/api/messaging/platforms/signature", {}, {})
    assert code == 200 and sig["signature"] == listing["signature"], sig

    # config.yaml mtime is part of the digest (the reference semantics).
    home = Path(os.environ["QUBIT_HOME"])
    config_path = home / "config.yaml"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text("{}\n", encoding="utf-8")
    old = time.time() - 50
    os.utime(config_path, (old, old))
    first = HC.dispatch(cfg, "GET", "/api/messaging/platforms/signature", {}, {})[1]["signature"]
    new = time.time() + 50
    os.utime(config_path, (new, new))
    second = HC.dispatch(cfg, "GET", "/api/messaging/platforms/signature", {}, {})[1]["signature"]
    assert first != second


def test_platform_allowlist_field_carries_saved_value_and_is_list(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, done = HC.dispatch(
        cfg, "PUT", "/api/messaging/platforms/telegram", {},
        {"enabled": True, "env": {"TELEGRAM_ALLOWED_USERS": "111,222"},
         "confirm": True})
    assert code == 200, done
    code, listing = HC.dispatch(cfg, "GET", "/api/messaging/platforms", {}, {})
    telegram = next(p for p in listing["platforms"] if p["id"] == "telegram")
    field = next(v for v in telegram["env_vars"]
                 if v["key"] == "TELEGRAM_ALLOWED_USERS")
    assert field["is_list"] is True
    assert field["value"] == "111,222"
    # The secret field stays reference-shaped and never serves a saved value.
    token = next(v for v in telegram["env_vars"]
                 if v["key"] == "TELEGRAM_BOT_TOKEN")
    assert token["is_list"] is False
    assert token.get("value") is None


def test_messaging_catalog_lists_only_curated_available_rows(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, listing = HC.dispatch(cfg, "GET", "/api/messaging/catalog", {}, {})
    assert code == 200 and listing["ok"] is True, listing
    names = {row["name"] for row in listing["available"]}
    assert "xchat" in names, names
    # A bundled/built-in platform is already provided and is not offered.
    assert "homeassistant" not in names
    for row in listing["available"]:
        for key in ("name", "title", "badge", "summary", "disclosure",
                    "blocked", "blocked_reason", "install_command"):
            assert key in row, (row.get("name"), key)
        assert row["badge"] in ("official", "verified")
    # The same rows ride on GET /api/messaging/platforms.
    platform_listing = HC.dispatch(cfg, "GET", "/api/messaging/platforms", {}, {})[1]
    assert platform_listing["available"] == listing["available"]


def test_messaging_catalog_install_requires_confirmation_and_uses_pinned_installer(
        tmp_path, monkeypatch):
    from voicebridge import plugin_catalog as PC
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    # No confirm -> canonical 409 before any fetch/install.
    code, refused = HC.dispatch(
        cfg, "POST", "/api/messaging/catalog/xchat/install", {}, {})
    assert code == 409 and refused["code"] == "PLUGIN_CONFIRM_REQUIRED", refused

    calls = []

    def install(_cfg, name, **kwargs):
        calls.append((name, kwargs))
        return {"ok": True, "plugin_name": name,
                "pinned_ref": "f" * 40, "state": "INSTALLED"}

    monkeypatch.setattr(PC, "install_from_index", install)
    monkeypatch.setattr(HC, "_platform_ids_for_plugin", lambda _name: ["xchat"])
    code, out = HC.dispatch(
        cfg, "POST", "/api/messaging/catalog/xchat/install", {}, {"confirm": True})
    assert code == 200 and out["ok"] is True, out
    assert out["plugin_name"] == "xchat" and out["platforms"] == ["xchat"]
    assert out["warnings"] == []
    assert calls and calls[0][0] == "xchat"
    assert calls[0][1]["confirmed"] is True and calls[0][1]["enable"] is True

    # A name the catalog does not offer is a typed 404, never installed.
    code, out = HC.dispatch(
        cfg, "POST", "/api/messaging/catalog/not-a-platform/install", {},
        {"confirm": True})
    assert code == 404 and out["code"] == "MSG_CATALOG_NOT_FOUND", out


def test_messaging_catalog_install_honors_lazy_installs_off(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC
    from voicebridge import qubit_runtime as QR

    cfg = _cfg(tmp_path, monkeypatch)
    QR.ensure_path()
    from pm import install as PMI

    monkeypatch.setattr(PMI, "lazy_installs_allowed", lambda: False)
    listing = HC.dispatch(cfg, "GET", "/api/messaging/catalog", {}, {})[1]
    row = next(r for r in listing["available"] if r["name"] == "xchat")
    assert row["blocked"] == "lazy_installs_off"
    assert row["blocked_reason"]
    assert row["install_command"]
    code, out = HC.dispatch(
        cfg, "POST", "/api/messaging/catalog/xchat/install", {}, {"confirm": True})
    assert code == 200 and out["ok"] is False and out["code"] == "MSG_CATALOG_BLOCKED", out
    assert out["install_command"] == row["install_command"]
