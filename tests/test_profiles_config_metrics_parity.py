"""Parity-gap closure: profiles/config/env compat endpoints.

Covers shared-metrics consent round-trip, profile export download (scrubbed
bounded envelope), unfinished-delete notice rows, config issues, and safe
non-secret OAuth account listing/removal. All hermetic under tmp HOME/XDG.
"""
from __future__ import annotations

import base64
import io
import json
import sys
import tarfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

_LEAKED_KEY = "sk-or-v1-reallyLongSecretKeyValue12345678"


def _cfg(tmp_path, monkeypatch):
    from voicebridge import config as C

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "c"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "s"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "d"))
    C.canonical_runtime_home().mkdir(parents=True, exist_ok=True)
    p = tmp_path / "voice.yaml"
    p.write_text("logging:\n  jsonl: false\n")
    return C.Config.load(p)


def _create_profile(cfg, name: str) -> Path:
    from voicebridge import qubit_compat as HC

    code, out = HC.h_profile_create(
        cfg, {}, {"name": name, "confirm": True, "no_skills": True}, {})
    assert code == 200, out
    P = HC._profiles_module(cfg)
    return P.get_profile_dir(name)


# ---------------------------------------------------- SHARED-1 consent write
def test_shared_metrics_consent_get_put_roundtrip_and_validation(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = HC.dispatch(cfg, "GET", "/api/shared-metrics/consent", {}, {})
    assert code == 200, out
    assert out["enabled"] is False and out["send"] is False, out
    assert out["decided"] is False and out["managed"] is False, out

    # Invalid shapes are typed 400s, never coerced into an opt-in.
    code, out = HC.dispatch(cfg, "PUT", "/api/shared-metrics/consent", {},
                            {"enabled": "yes"})
    assert code == 400 and out["code"] == "MALFORMED", (code, out)
    code, out = HC.dispatch(cfg, "PUT", "/api/shared-metrics/consent", {},
                            {"enabled": True, "send": "true"})
    assert code == 400 and out["code"] == "MALFORMED", (code, out)

    code, out = HC.dispatch(cfg, "PUT", "/api/shared-metrics/consent", {},
                            {"enabled": True, "send": True})
    assert code == 200, out
    assert out["enabled"] is True and out["send"] is True, out
    assert out["decided"] is True, out

    code, out = HC.dispatch(cfg, "GET", "/api/shared-metrics/consent", {}, {})
    assert code == 200 and out["enabled"] is True and out["send"] is True, out

    # "Local only" / "No thanks" are recorded answers; send can't outlive enabled.
    code, out = HC.dispatch(cfg, "PUT", "/api/shared-metrics/consent", {},
                            {"enabled": False, "send": True})
    assert code == 200, out
    assert out["enabled"] is False and out["send"] is False, out
    assert out["decided"] is True, out

    code, out = HC.dispatch(cfg, "PUT", "/api/shared-metrics/consent", {},
                            {"enabled": True, "send": False})
    assert code == 200 and out["enabled"] is True and out["send"] is False, out

    # A named profile keeps its own answer, separate from the default profile.
    _create_profile(cfg, "work")
    code, out = HC.dispatch(cfg, "PUT", "/api/shared-metrics/consent",
                            {"profile": "work"}, {"enabled": False, "send": False})
    assert code == 200 and out["decided"] is True and out["enabled"] is False, out
    code, default_out = HC.dispatch(cfg, "GET", "/api/shared-metrics/consent", {}, {})
    assert code == 200 and default_out["enabled"] is True, default_out
    assert "reask" in out, out


# --------------------------------------------------------- PROFILES export dl
def test_profile_export_download_is_scrubbed_and_bounded(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    profile_dir = _create_profile(cfg, "exportme")
    (profile_dir / "config.yaml").write_text(
        f"model:\n  provider: openrouter\n  api_key: {_LEAKED_KEY}\n", encoding="utf-8")
    (profile_dir / "auth.json").write_text(
        json.dumps({"credential_pool": {"openrouter": [{"access_token": _LEAKED_KEY}]}}),
        encoding="utf-8")
    (profile_dir / ".env").write_text(
        f"OPENROUTER_API_KEY={_LEAKED_KEY}\n", encoding="utf-8")
    (profile_dir / "SOUL.md").write_text(
        f"I am helpful. My key is {_LEAKED_KEY}\n", encoding="utf-8")

    code, out = HC.dispatch(
        cfg, "POST", "/api/profiles/exportme/export/download", {},
        {"extra_files": {"notes/extra.md": f"extra key {_LEAKED_KEY}"}})
    assert code == 200, out
    assert out["ok"] is True and out["filename"] == "exportme.tar.gz", out
    assert out["media_type"] == "application/gzip", out
    assert out["size"] == len(base64.b64decode(out["content_base64"])), out
    assert len(out["sha256"]) == 64, out

    data = base64.b64decode(out["content_base64"])
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tf:
        names = set(tf.getnames())
        assert "exportme/config.yaml" in names, names
        assert "exportme/SOUL.md" in names, names
        assert "exportme/notes/extra.md" in names, names
        assert "exportme/auth.json" not in names, names
        assert "exportme/.env" not in names, names
        config_text = tf.extractfile("exportme/config.yaml").read().decode()
        soul_text = tf.extractfile("exportme/SOUL.md").read().decode()
        extra_text = tf.extractfile("exportme/notes/extra.md").read().decode()
    assert _LEAKED_KEY not in config_text
    assert _LEAKED_KEY not in soul_text
    assert _LEAKED_KEY not in extra_text
    # The live profile still keeps its own files; export only stages a copy.
    assert _LEAKED_KEY in (profile_dir / ".env").read_text()

    # Unknown profile is an honest 404, bad extra paths are typed 400s.
    code, out = HC.dispatch(
        cfg, "POST", "/api/profiles/nobody/export/download", {}, {})
    assert code == 404 and out["code"] == "PROFILE_NOT_FOUND", (code, out)
    code, out = HC.dispatch(
        cfg, "POST", "/api/profiles/exportme/export/download", {},
        {"extra_files": {"../escape.txt": "x"}})
    assert code == 400 and out["code"] == "PROFILE_EXPORT_INVALID", (code, out)
    code, out = HC.dispatch(
        cfg, "POST", "/api/profiles/exportme/export/download", {},
        {"extra_files": {"big.txt": "x" * (1024 * 1024 + 1)}})
    assert code == 413 and out["code"] == "PROFILE_EXPORT_TOO_LARGE", (code, out)


# --------------------------------------------------------- PROFILES notices
def test_profiles_list_reports_unfinished_deletes_without_absolute_path(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    profile_dir = _create_profile(cfg, "gone")
    P = HC._profiles_module(cfg)
    P.mark_named_profile_deleted(profile_dir)  # simulates a delete whose rmtree failed

    code, out = HC.dispatch(cfg, "GET", "/api/profiles", {}, {})
    assert code == 200, out
    assert all(row["name"] != "gone" for row in out["profiles"]), out["profiles"]
    rows = out.get("unfinished_deletes") or []
    assert [row["name"] for row in rows] == ["gone"], rows
    message = rows[0]["message"]
    assert "Delete" in message or "Deletion" in message
    assert "qubit agent profile delete gone" in message, message
    assert "qubit agent profile rename gone" in message, message
    assert str(tmp_path) not in json.dumps(out), out


# --------------------------------------------------------------- CONFIG gaps
def test_config_issues_reports_validation_and_keeps_raw_gate(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC
    from voicebridge import qubit_runtime

    cfg = _cfg(tmp_path, monkeypatch)
    qubit_runtime.ensure_path()
    home = qubit_runtime.use_qubit_home(cfg)
    (home / "config.yaml").write_text(
        "timezone: Not/AZone\nvoice:\n  submit_mode: nonsense\n"
        "custom_providers: not-a-list\n",
        encoding="utf-8")

    code, out = HC.dispatch(cfg, "GET", "/api/config/issues", {}, {})
    assert code == 200, out
    issues = out["issues"]
    assert any("timezone" in issue["message"] for issue in issues), issues
    assert any("voice.submit_mode" in issue["message"] for issue in issues), issues
    assert any("custom_providers" in issue["message"] for issue in issues), issues
    assert all(set(issue) == {"severity", "message", "hint"} for issue in issues), issues
    assert all(issue["severity"] in ("error", "warning") for issue in issues), issues

    # Raw YAML policy unchanged: no plaintext config document is served.
    for method in ("GET", "PUT"):
        code, raw = HC.dispatch(cfg, method, "/api/config/raw", {}, {})
        assert code == 403 and raw["code"] == "SECRET_NEVER_SERVED", (method, raw)


# ----------------------------------------------------------------- ENV gaps
def _write_auth_pool(home: Path, provider: str, entries: list[dict]) -> None:
    (home / "auth.json").write_text(
        json.dumps({"credential_pool": {provider: entries}}), encoding="utf-8")


def test_oauth_accounts_list_and_delete_never_expose_secrets(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC
    from voicebridge import qubit_runtime

    cfg = _cfg(tmp_path, monkeypatch)
    qubit_runtime.ensure_path()
    home = qubit_runtime.use_qubit_home(cfg)
    secret_a = "sk-or-v1-secretAccountTokenAAAA11111111"
    secret_b = "sk-or-v1-secretAccountTokenBBBB22222222"
    _write_auth_pool(home, "acme", [
        {"id": "row001", "label": "work", "auth_type": "oauth", "priority": 0,
         "source": "manual:test", "access_token": secret_a},
        {"id": "row002", "label": "dead", "auth_type": "oauth", "priority": 1,
         "source": "manual:test", "access_token": secret_b, "last_status": "dead"},
        {"id": "row003", "label": "cool", "auth_type": "oauth", "priority": 2,
         "source": "manual:test", "access_token": secret_b,
         "last_status": "exhausted", "last_error_reset_at": time.time() + 3600},
    ])

    code, out = HC.dispatch(cfg, "GET", "/api/providers/oauth/acme/accounts", {}, {})
    assert code == 200, out
    assert out["provider"] == "acme", out
    rows = out["accounts"]
    assert [(r["id"], r["label"], r["state"], r["can_sign_in"]) for r in rows] == [
        ("row001", "work", "active", False),
        ("row002", "dead", "signed_out", False),
        ("row003", "cool", "rate_limited", False),
    ], rows
    assert rows[2]["reset_at"] and rows[2]["reset_at"] > time.time(), rows[2]
    serialized = json.dumps(out)
    for secret in (secret_a, secret_b):
        assert secret not in serialized
        assert "access_token" not in serialized and "token_preview" not in serialized

    # Unknown provider with no entries is an honest typed 400.
    code, out = HC.dispatch(
        cfg, "GET", "/api/providers/oauth/definitely-not-a-provider/accounts", {}, {})
    assert code == 400 and out["code"] == "OAUTH_ERROR", (code, out)

    # Delete stages through the shared confirmation gate, then removes the row.
    code, staged = HC.dispatch(
        cfg, "DELETE", "/api/providers/oauth/acme/accounts/row001", {}, {})
    assert code == 409 and staged["code"] == "CONFIRM_REQUIRED", (code, staged)
    code, out = HC.dispatch(
        cfg, "DELETE", "/api/providers/oauth/acme/accounts/row001", {},
        {"confirm": True})
    assert code == 200 and out["ok"] is True and out["removed"] is True, (code, out)
    assert secret_a not in json.dumps(out)
    stored = json.loads((home / "auth.json").read_text())
    ids = [row.get("id") for row in stored["credential_pool"]["acme"]]
    assert "row001" not in ids and "row002" in ids, stored

    code, out = HC.dispatch(
        cfg, "DELETE", "/api/providers/oauth/acme/accounts/row001", {},
        {"confirm": True})
    assert code == 404 and out["code"] == "OAUTH_ACCOUNT_NOT_FOUND", (code, out)

    # Reveal stays refused (SECRET_NEVER_SERVED).
    for method in ("GET", "POST"):
        code, raw = HC.dispatch(cfg, method, "/api/env/reveal", {}, {"key": "OPENROUTER_API_KEY"})
        assert code == 403 and raw["code"] == "SECRET_NEVER_SERVED", (method, raw)
