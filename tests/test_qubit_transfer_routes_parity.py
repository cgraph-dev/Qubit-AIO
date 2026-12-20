"""BE-TRANSFER: ops backup chunk + transfer/profile/restore routes (hermetic).

Exercises the real Qubit portable-state backup bytes and the real profile
registry (export/import/delete) under an isolated HOME/QUBIT_HOME/XDG tree.
No live :8890 service, no network, and no operator data is touched.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import tarfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

TRANSFER_ROUTES = (
    ("GET", "/api/ops/backup/chunk", "h_backup_chunk"),
    ("POST", "/api/ops/transfer/chunk", "h_transfer_chunk"),
    ("POST", "/api/ops/transfer/pack", "h_transfer_pack"),
    ("POST", "/api/ops/transfer/pack/discard", "h_transfer_pack_discard"),
    ("GET", "/api/ops/transfer/profiles", "h_transfer_profiles"),
    ("POST", "/api/ops/transfer/profiles", "h_transfer_profiles_receive"),
    ("GET", "/api/ops/transfer/profiles/status", "h_transfer_profiles_status"),
    ("POST", "/api/ops/transfer/profiles/undo", "h_transfer_profiles_undo"),
    ("POST", "/api/ops/transfer/restore", "h_transfer_restore"),
)

SENTINEL = "sk-transfer-sentinel-SECRET-1234567890"
PASS = "transfer-portable-passphrase-hunter2"


def _cfg(tmp_path, monkeypatch):
    from voicebridge import config as C

    home = tmp_path / "home"
    qubit_home = tmp_path / "qubit-home"
    home.mkdir()
    qubit_home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("QUBIT_HOME", str(qubit_home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "c"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "s"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "d"))
    C.canonical_runtime_home().mkdir(parents=True, exist_ok=True)
    p = tmp_path / "voice.yaml"
    p.write_text("logging:\n  jsonl: false\n")
    return C.Config.load(p)


def _dispatch(cfg, method, path, query=None, body=None):
    from voicebridge import qubit_compat as HC

    return HC.dispatch(cfg, method, path, query or {}, body or {})


def _bundle(cfg, passphrase=PASS):
    from voicebridge import portable as PT

    return PT.export_bundle(cfg, passphrase)


def _write_backup(cfg, passphrase=PASS, data=None):
    blob = data if data is not None else _bundle(cfg, passphrase)
    path = Path(cfg.state_dir()) / f"portable-test-{os.getpid()}.vbp"
    path.write_bytes(blob)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path, blob


def _send_chunk(cfg, upload_id, offset, raw, *, query=None):
    body = {
        "upload_id": upload_id,
        "offset": offset,
        "data": base64.b64encode(raw).decode("ascii"),
    }
    return _dispatch(cfg, "POST", "/api/ops/transfer/chunk",
                     query or {}, body)


def _upload_all(cfg, data):
    code, out = _send_chunk(cfg, None, 0, data)
    assert code == 200, out
    return out["upload_id"], len(data)


def _enable_estop(cfg):
    from voicebridge.power import power_control_store

    store = power_control_store(cfg)
    store.set(emergency_stop=True, global_disable=False, issued_by="cli:user")
    return store


def _enroll(cfg):
    from voicebridge import dashboard_ops as OPS

    out = OPS.run_op(cfg, "device_enroll", {}, actor="dashboard:user",
                     session="dashboard")
    if out.get("state") == "needs-confirm":
        out = OPS.confirm_op(cfg, out["confirmation_id"],
                             actor="dashboard:user", session="dashboard")
    assert out.get("state") == "executed", out


def _create_profile(cfg, name, soul=None, env_secret=None):
    from voicebridge import qubit_compat as HC

    P = HC._profiles_module(cfg)
    path = P.create_profile(name, no_skills=True, no_alias=True)
    if soul:
        (path / "SOUL.md").write_text(soul, encoding="utf-8")
    if env_secret:
        (path / ".env").write_text(f"OPENROUTER_API_KEY={env_secret}\n",
                                   encoding="utf-8")
    return path


# --------------------------------------------------------------- route index
def test_all_transfer_routes_registered_and_in_openapi(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch)
    from voicebridge import qubit_compat as HC

    for method, path, handler in TRANSFER_ROUTES:
        route, _ = HC.match(method, path)
        assert route is not None, path
        assert route["disposition"] == "implemented", (path, route)
        assert route["handler"] == handler, (path, route)
    code, doc = HC.dispatch(cfg, "GET", "/openapi.json", {}, {})
    assert code == 200, doc
    paths = doc["paths"]
    for method, path, _handler in TRANSFER_ROUTES:
        assert path in paths, path
        assert method.lower() in paths[path], (path, method)


# --------------------------------------------------------- GET backup chunk
def test_backup_chunk_slices_real_bundle_and_guards_paths(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch)
    path, blob = _write_backup(cfg)

    code, out = _dispatch(cfg, "GET", "/api/ops/backup/chunk",
                          {"archive": str(path)})
    assert code == 200 and out["ok"] is True, out
    assert base64.b64decode(out["data"]) == blob
    assert out["size"] == len(blob) and out["done"] is True

    code, out = _dispatch(cfg, "GET", "/api/ops/backup/chunk",
                          {"archive": str(path), "offset": "4",
                           "length": "12"})
    assert code == 200, out
    assert base64.b64decode(out["data"]) == blob[4:16]
    assert out["offset"] == 4 and out["done"] is False

    for query in ({"archive": str(path), "offset": "-1"},
                  {"archive": str(path), "length": "0"},
                  {"archive": str(path), "length": "999999999"}):
        code, out = _dispatch(cfg, "GET", "/api/ops/backup/chunk", query)
        assert code == 400 and out["code"] == "BACKUP_RANGE", out
    code, out = _dispatch(cfg, "GET", "/api/ops/backup/chunk", {})
    assert code == 400 and out["code"] == "MALFORMED", out
    code, out = _dispatch(cfg, "GET", "/api/ops/backup/chunk",
                          {"archive": "no-such.vbp"})
    assert code == 404 and out["code"] == "BACKUP_NOT_FOUND", out

    outside = tmp_path / "outside.txt"
    outside.write_text("do-not-serve", encoding="utf-8")
    for bad in (str(outside), "../../etc/passwd",
                str(Path(cfg.state_dir()) / "approvals.jsonl")):
        code, out = _dispatch(cfg, "GET", "/api/ops/backup/chunk",
                              {"archive": bad})
        assert code == 403 and out["code"] == "BACKUP_OUTSIDE_DIR", (bad, out)
    assert "do-not-serve" not in json.dumps(out)

    code, out = _dispatch(cfg, "GET", "/api/ops/backup/chunk",
                          {"archive": str(path), "profile": "missing-profile"})
    assert code == 404 and out["code"] == "PROFILE_NOT_FOUND", out


# -------------------------------------------------------- POST transfer chunk
def test_transfer_chunk_appends_idempotently_without_corruption(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch)
    blob = _bundle(cfg)
    first = blob[:7]
    code, out = _send_chunk(cfg, None, 0, first)
    assert code == 200 and out["ok"] is True, out
    upload_id = out["upload_id"]
    assert len(upload_id) == 24 and out["received"] == len(first)

    code, out = _send_chunk(cfg, upload_id, len(first), blob[len(first):])
    assert code == 200 and out["received"] == len(blob), out

    # Retried duplicate chunk is idempotent; differing bytes are refused and
    # leave the upload byte-identical.
    code, out = _send_chunk(cfg, upload_id, len(first), blob[len(first):])
    assert code == 200 and out["received"] == len(blob), out
    code, out = _send_chunk(cfg, upload_id, len(first), b"X" * 3)
    assert code == 409 and out["code"] == "CHUNK_MISMATCH", out
    from voicebridge import qubit_transfer as QT

    upload_path = QT._upload_path(cfg, upload_id)[1]
    assert upload_path.read_bytes() == blob

    code, out = _send_chunk(cfg, upload_id, len(blob) + 5, b"x")
    assert code == 409 and out["code"] == "offset_gap", out
    assert out["received"] == len(blob), out

    code, out = _send_chunk(cfg, None, 3, b"x")
    assert code == 400 and out["code"] == "MALFORMED", out
    code, out = _send_chunk(cfg, "f" * 24, 0, b"x")
    assert code == 404 and out["code"] == "UPLOAD_NOT_FOUND", out
    code, out = _send_chunk(cfg, "not-valid", 0, b"x")
    assert code == 404 and out["code"] == "UPLOAD_NOT_FOUND", out
    code, out = _dispatch(cfg, "POST", "/api/ops/transfer/chunk", {},
                          {"upload_id": "", "offset": 0, "data": "not!!b64"})
    assert code == 400 and out["code"] == "TRANSFER_BAD_BASE64", out
    code, out = _dispatch(cfg, "POST", "/api/ops/transfer/chunk", {},
                          {"upload_id": "", "offset": "0", "data": ""})
    assert code == 400 and out["code"] == "MALFORMED", out
    code, out = _dispatch(cfg, "POST", "/api/ops/transfer/chunk", {},
                          {"upload_id": upload_id, "offset": 0,
                           "data": "", "expected_size": 3})
    assert code == 409 and out["code"] == "SIZE_EXCEEDED", out

    # Oversized base64/chunk is refused before it can be committed.
    from voicebridge import qubit_transfer as QT
    monkeypatch.setattr(QT, "CHUNK_MAX", 4)
    code, out = _send_chunk(cfg, None, 0, b"12345")
    assert code == 413 and out["code"] == "TRANSFER_CHUNK_TOO_LARGE", out
    monkeypatch.setattr(QT, "CHUNK_MAX", 8 * 1024 * 1024)
    monkeypatch.setattr(QT, "_BODY_MAX", 2)
    code, out = _send_chunk(cfg, None, 0, b"1")
    assert code == 413 and out["code"] == "TRANSFER_CHUNK_TOO_LARGE", out

    store = _enable_estop(cfg)
    try:
        code, out = _send_chunk(cfg, None, 0, b"abc")
        assert code == 403 and out["code"] == "EMERGENCY_STOP", out
    finally:
        store.set(emergency_stop=False, global_disable=False,
                  issued_by="cli:user")


# ------------------------------------------ profile list/pack/discard/upload
def test_transfer_profiles_lists_real_metadata_without_secrets(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch)
    path = _create_profile(cfg, "alpha", env_secret=SENTINEL)
    (path / "auth.json").write_text(json.dumps({
        "providers": {"openai-codex": {"access_token": SENTINEL},
                      "nous": {"access_token": SENTINEL}}}),
        encoding="utf-8")
    (path / "config.yaml").write_text(
        "model:\n  provider: openrouter\n  default: test-model\n",
        encoding="utf-8")

    code, out = _dispatch(cfg, "GET", "/api/ops/transfer/profiles")
    assert code == 200 and out["ok"] is True, out
    assert "default" in out["names"] and "alpha" in out["names"]
    assert out["host"]
    row = next(p for p in out["profiles"] if p["name"] == "alpha")
    assert row["display_name"] == "alpha" or row["display_name"] == ""
    assert row["provider"] == "openrouter" and row["model"] == "test-model"
    assert row["sign_ins"] == ["openai-codex"]
    assert SENTINEL not in json.dumps(out)


def test_profile_pack_discard_and_safe_chunk_read(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch)
    alpha = _create_profile(cfg, "alpha", soul="alpha-soul",
                            env_secret=SENTINEL)
    beta = _create_profile(cfg, "beta", soul="beta-soul")
    assert alpha.is_dir() and beta.is_dir()

    code, out = _dispatch(cfg, "POST", "/api/ops/transfer/pack", {},
                          {"profiles": ["alpha", "beta"]})
    assert code == 409 and out["code"] == "CONFIRM_REQUIRED", out
    cid = out["confirmation_id"]
    assert cid
    assert not list(Path(cfg.state_dir()).glob("backups/transfer-profiles-*"))

    code, out = _dispatch(cfg, "POST", "/api/ops/transfer/pack", {},
                          {"profiles": ["alpha", "beta"], "confirm": True})
    assert code == 200 and out["ok"] is True, out
    archive = Path(out["archive"])
    assert archive.is_file() and archive.suffix == ".tar"
    assert archive.stat().st_mode & 0o777 == 0o600
    assert out["size"] == archive.stat().st_size
    assert [p["name"] for p in out["profiles"]] == ["alpha", "beta"]
    assert all("sign_ins" in p for p in out["profiles"])

    # Qubit export excludes credential files and scrubs secrets from the pack.
    with tarfile.open(archive, "r:") as outer:
        assert outer.getmember("manifest.json").isfile()
        inner = outer.extractfile("alpha.tar.gz")
        with tarfile.open(fileobj=inner, mode="r:gz") as packed:
            names = packed.getnames()
            assert not any(n.endswith("/.env") for n in names)
            assert not any(n.endswith("/auth.json") for n in names)
            content = packed.extractfile("alpha/SOUL.md").read().decode()
            assert "alpha-soul" in content
    assert SENTINEL.encode() not in archive.read_bytes()

    # The packed archive is readable in bounded slices like any managed backup.
    code, chunk = _dispatch(cfg, "GET", "/api/ops/backup/chunk",
                            {"archive": str(archive), "length": "16"})
    assert code == 200 and chunk["size"] == out["size"], chunk
    assert base64.b64decode(chunk["data"]) == archive.read_bytes()[:16]

    code, out = _dispatch(cfg, "POST", "/api/ops/transfer/pack", {},
                          {"profiles": []})
    assert code == 400 and out["code"] == "MALFORMED", out
    code, out = _dispatch(cfg, "POST", "/api/ops/transfer/pack", {},
                          {"profiles": ["missing"]})
    assert code == 400 and out["code"] == "TRANSFER_UNKNOWN_PROFILE", out

    # Discard only accepts a confined transfer-pack path and is answerable.
    code, out = _dispatch(cfg, "POST", "/api/ops/transfer/pack/discard", {},
                          {"archive": str(Path(cfg.state_dir()) / "approvals.jsonl")})
    assert code == 403, out
    code, out = _dispatch(cfg, "POST", "/api/ops/transfer/pack/discard", {},
                          {"archive": str(archive)})
    assert code == 200 and out["ok"] is True and not archive.exists(), out
    code, out = _dispatch(cfg, "POST", "/api/ops/transfer/pack/discard", {},
                          {"archive": str(alpha)})
    assert code == 403 and out["code"] == "BACKUP_OUTSIDE_DIR", out

    store = _enable_estop(cfg)
    try:
        code, out = _dispatch(cfg, "POST", "/api/ops/transfer/pack", {},
                              {"profiles": ["alpha"], "confirm": True})
        assert code == 403 and out["code"] == "EMERGENCY_STOP", out
    finally:
        store.set(emergency_stop=False, global_disable=False,
                  issued_by="cli:user")


def test_pack_finalize_classifies_uploaded_bundle(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch)
    path, blob = _write_backup(cfg)
    upload_id, size = _upload_all(cfg, blob)

    code, out = _dispatch(cfg, "POST", "/api/ops/transfer/pack", {},
                          {"upload_id": upload_id, "size": size})
    assert code == 409 and out["code"] == "CONFIRM_REQUIRED", out
    code, out = _dispatch(cfg, "POST", "/api/ops/transfer/pack", {},
                          {"upload_id": upload_id, "size": size,
                           "confirm": True})
    assert code == 200 and out["ok"] is True, out
    assert out["kind"] == "portable-state" and out["ready_for_restore"] is True
    assert out["size"] == len(blob)

    code, out = _dispatch(cfg, "POST", "/api/ops/transfer/pack", {},
                          {"archive": str(path), "confirm": True})
    assert code == 200 and out["kind"] == "portable-state", out

    junk = _write_backup(cfg, data=b"not an archive")[0]
    code, out = _dispatch(cfg, "POST", "/api/ops/transfer/pack", {},
                          {"archive": str(junk), "confirm": True})
    assert code == 400 and out["code"] == "TRANSFER_UNSUPPORTED_ARCHIVE", out


# ------------------------------------------- profile receive/status/undo
def test_profile_transfer_receive_status_undo_and_ownership(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch)
    _create_profile(cfg, "alpha", soul="alpha-soul", env_secret=SENTINEL)

    code, packed = _dispatch(cfg, "POST", "/api/ops/transfer/pack", {},
                             {"profiles": ["alpha"], "confirm": True})
    assert code == 200, packed
    data = Path(packed["archive"]).read_bytes()
    upload_id, size = _upload_all(cfg, data)
    request_key = "k-1"
    expected_id = hashlib.sha256(
        f"default\0{request_key}".encode()).hexdigest()[:32]

    body = {
        "size": size, "upload_id": upload_id, "request_key": request_key,
        "profiles": [{"archive_root": "alpha", "name": "alpha-copy"}],
    }
    code, started = _dispatch(cfg, "POST", "/api/ops/transfer/profiles", {},
                              body)
    assert code == 200 and started["ok"] is True, started
    assert started["action_id"] == expected_id, started

    from voicebridge import qubit_compat as HC

    P = HC._profiles_module(cfg)
    copied = P.get_profile_dir("alpha-copy")
    assert copied.is_dir()
    assert (copied / "SOUL.md").read_text(encoding="utf-8") == "alpha-soul"
    assert not (copied / ".env").exists(), "credential store never transferred"
    assert (copied / ".transferred-by").is_file()

    code, status = _dispatch(cfg, "GET", "/api/ops/transfer/profiles/status",
                             {"action_id": expected_id})
    assert code == 200 and status["running"] is False, status
    assert status["exit_code"] == 0, status
    assert [c["name"] for c in status["result"]["created"]] == ["alpha-copy"]
    assert status["result"]["failed"] == []
    assert status["line_count"] >= 1 and status["lines"]

    # Replayed start answers the run it already started.
    code, replay = _dispatch(cfg, "POST", "/api/ops/transfer/profiles", {},
                             body)
    assert code == 200 and replay["replayed"] is True, replay
    assert replay["action_id"] == expected_id

    # Unknown action and missing upload/size are typed.
    code, out = _dispatch(cfg, "GET", "/api/ops/transfer/profiles/status",
                          {"action_id": "missing"})
    assert code == 404 and out["code"] == "unknown_action", out
    code, out = _dispatch(cfg, "POST", "/api/ops/transfer/profiles", {},
                          {"upload_id": "0" * 24, "size": 1,
                           "profiles": [{"archive_root": "alpha",
                                         "name": "fresh"}]})
    assert code == 404 and out["code"] == "UPLOAD_NOT_FOUND", out

    # A name already taken fails that agent alone without writing over it.
    upload_id2, size2 = _upload_all(cfg, data)
    code, started2 = _dispatch(cfg, "POST", "/api/ops/transfer/profiles", {},
                               {"upload_id": upload_id2, "size": size2,
                                "profiles": [{"archive_root": "alpha",
                                              "name": "alpha"}]})
    assert code == 200, started2
    code, status2 = _dispatch(cfg, "GET",
                              "/api/ops/transfer/profiles/status",
                              {"action_id": started2["action_id"]})
    assert code == 200 and status2["result"]["created"] == [], status2
    assert "already has an agent called alpha" in \
        status2["result"]["failed"][0]["error"]

    # Undo requires confirmation and removes only the created agent.
    code, out = _dispatch(cfg, "POST", "/api/ops/transfer/profiles/undo", {},
                          {"action_id": expected_id})
    assert code == 409 and out["code"] == "CONFIRM_REQUIRED", out
    assert copied.is_dir()
    code, undone = _dispatch(cfg, "POST", "/api/ops/transfer/profiles/undo", {},
                             {"action_id": expected_id, "confirm": True})
    assert code == 200 and undone["ok"] is True, undone
    assert undone["removed"] == ["alpha-copy"] and undone["failed"] == []
    assert not copied.exists() and (P.get_profile_dir("alpha")).is_dir()

    # Repeated undo is idempotent (already removed counts as removed).
    code, again = _dispatch(cfg, "POST", "/api/ops/transfer/profiles/undo", {},
                            {"action_id": expected_id, "confirm": True})
    assert code == 200 and again["ok"] is True and again["replayed"] is True
    assert "alpha-copy" in again["removed"]

    code, out = _dispatch(cfg, "POST", "/api/ops/transfer/profiles/undo", {},
                          {"action_id": "never-arrived"})
    assert code == 404 and out["code"] == "unknown_action", out

    # Ownership: a profile replaced since the transfer is not removed.
    upload_id3, size3 = _upload_all(cfg, data)
    code, started3 = _dispatch(cfg, "POST", "/api/ops/transfer/profiles", {},
                               {"upload_id": upload_id3, "size": size3,
                                "profiles": [{"archive_root": "alpha",
                                              "name": "alpha-owned"}]})
    assert code == 200, started3
    owned = P.get_profile_dir("alpha-owned")
    (owned / ".transferred-by").write_text("someone-else:token",
                                           encoding="utf-8")
    code, out = _dispatch(cfg, "POST", "/api/ops/transfer/profiles/undo", {},
                          {"action_id": started3["action_id"],
                           "confirm": True})
    assert code == 200 and out["ok"] is False, out
    assert [row["name"] for row in out["failed"]] == ["alpha-owned"]
    assert owned.is_dir()

    store = _enable_estop(cfg)
    try:
        code, out = _dispatch(cfg, "POST", "/api/ops/transfer/profiles", {},
                              body)
        assert code == 403 and out["code"] == "EMERGENCY_STOP", out
        code, out = _dispatch(cfg, "POST", "/api/ops/transfer/profiles/undo",
                              {}, {"action_id": started3["action_id"],
                                   "confirm": True})
        assert code == 403 and out["code"] == "EMERGENCY_STOP", out
    finally:
        store.set(emergency_stop=False, global_disable=False,
                  issued_by="cli:user")


def test_profile_receive_bad_archive_and_size_mismatch_are_typed(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch)
    blob = b"not a tar archive"
    upload_id, size = _upload_all(cfg, blob)
    code, out = _dispatch(cfg, "POST", "/api/ops/transfer/profiles", {},
                          {"upload_id": upload_id, "size": size + 1,
                           "profiles": [{"archive_root": "x", "name": "x"}]})
    assert code == 409 and out["code"] == "TRANSFER_SIZE_MISMATCH", out
    code, started = _dispatch(cfg, "POST", "/api/ops/transfer/profiles", {},
                              {"upload_id": upload_id, "size": size,
                               "profiles": [{"archive_root": "x",
                                             "name": "x-copy"}]})
    assert code == 200, started
    code, status = _dispatch(cfg, "GET", "/api/ops/transfer/profiles/status",
                             {"action_id": started["action_id"]})
    assert code == 200 and status["exit_code"] == 1, status
    assert status["result"]["created"] == []
    assert "could not be read" in "\n".join(status["lines"])

    code, out = _dispatch(cfg, "POST", "/api/ops/transfer/profiles", {},
                          {"upload_id": upload_id, "size": size,
                           "profiles": [{"archive_root": "x",
                                         "name": "default"}]})
    assert code == 400 and out["code"] == "MALFORMED", out


# ---------------------------------------------------- POST transfer restore
def test_transfer_restore_uses_real_confirmed_portable_restore(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch)
    _enroll(cfg)
    reports = Path(cfg.state_dir()) / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    sentinel = reports / "note.txt"
    sentinel.write_text("archived-original\n", encoding="utf-8")
    path, blob = _write_backup(cfg)
    sentinel.write_text("newer-live-data\n", encoding="utf-8")

    upload_id, size = _upload_all(cfg, blob)
    code, out = _dispatch(cfg, "POST", "/api/ops/transfer/restore", {},
                          {"upload_id": upload_id, "size": size})
    assert code == 400 and out["code"] in ("BAD_ARGS", "PASSPHRASE_REQUIRED"), out

    code, staged = _dispatch(cfg, "POST", "/api/ops/transfer/restore", {},
                             {"upload_id": upload_id, "size": size,
                              "passphrase": PASS})
    assert code == 409 and staged["code"] == "CONFIRM_REQUIRED", staged
    cid = staged["confirmation_id"]
    assert cid
    journal = (Path(cfg.state_dir()) / "approvals.jsonl").read_text(
        encoding="utf-8")
    assert PASS not in journal
    assert sentinel.read_text(encoding="utf-8") == "newer-live-data\n"

    # Confirmation without the re-supplied secret fails closed.
    code, refused = _dispatch(cfg, "POST", "/api/ops/confirm", {},
                              {"confirmation_id": cid})
    assert code == 400 and refused["code"] == "SENSITIVE_REQUIRED", refused
    assert sentinel.read_text(encoding="utf-8") == "newer-live-data\n"

    # Supply the passphrase at confirm time; the real portable restore runs.
    code, done = _dispatch(cfg, "POST", "/api/ops/transfer/restore", {},
                           {"confirmation_id": cid, "passphrase": PASS})
    assert code == 200 and done["ok"] is True, done
    assert done["restored"] is True and done["dry_run"] is False, done
    assert Path(done["backup"]).is_dir()
    assert sentinel.read_text(encoding="utf-8") == "archived-original\n"
    assert PASS not in (Path(cfg.state_dir()) / "approvals.jsonl").read_text(
        encoding="utf-8")
    assert PASS.encode() not in sentinel.read_bytes()

    # Wrong passphrase fails typed and keeps the live state intact.
    upload2, size2 = _upload_all(cfg, blob)
    code, staged2 = _dispatch(cfg, "POST", "/api/ops/transfer/restore", {},
                              {"upload_id": upload2, "size": size2,
                               "passphrase": "wrong-passphrase"})
    assert code == 409, staged2
    code, failed = _dispatch(cfg, "POST", "/api/ops/transfer/restore", {},
                             {"confirmation_id": staged2["confirmation_id"],
                              "passphrase": "wrong-passphrase"})
    assert code == 400 and failed["ok"] is False, failed
    assert failed["code"] == "WrongPassphraseError", failed
    assert sentinel.read_text(encoding="utf-8") == "archived-original\n"

    # Direct confirm:true also settles on the same real restore path.
    upload3, size3 = _upload_all(cfg, blob)
    code, preview = _dispatch(cfg, "POST", "/api/ops/transfer/restore", {},
                              {"upload_id": upload3, "size": size3,
                               "passphrase": PASS, "dry_run": True,
                               "confirm": True})
    assert code == 200 and preview["dry_run"] is True, preview
    assert sentinel.is_file()

    # Restore from a managed archive path after pack finalization.
    packed_path, blob2 = _write_backup(cfg, data=_bundle(cfg, PASS))
    code, packed = _dispatch(cfg, "POST", "/api/ops/transfer/pack", {},
                             {"archive": str(packed_path), "confirm": True})
    assert code == 200 and packed["kind"] == "portable-state", packed
    code, restored = _dispatch(cfg, "POST", "/api/ops/transfer/restore", {},
                               {"archive": str(packed_path),
                                "size": len(blob2),
                                "passphrase": PASS, "confirm": True})
    assert code == 200 and restored["restored"] is True, restored


def test_transfer_restore_typed_refusals_and_estop(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch)
    _enroll(cfg)
    _path, blob = _write_backup(cfg)
    upload_id, size = _upload_all(cfg, blob)

    code, out = _dispatch(cfg, "POST", "/api/ops/transfer/restore", {},
                          {"upload_id": "0" * 24, "size": 1,
                           "passphrase": PASS})
    assert code == 404 and out["code"] == "UPLOAD_NOT_FOUND", out
    code, out = _dispatch(cfg, "POST", "/api/ops/transfer/restore", {},
                          {"upload_id": upload_id, "size": size + 1,
                           "passphrase": PASS})
    assert code == 409 and out["code"] == "TRANSFER_SIZE_MISMATCH", out
    code, out = _dispatch(cfg, "POST", "/api/ops/transfer/restore", {},
                          {"upload_id": upload_id, "size": size})
    assert code == 400 and out["code"] == "PASSPHRASE_REQUIRED", out

    junk_upload, junk_size = _upload_all(cfg, b"not-a-portable-bundle")
    code, out = _dispatch(cfg, "POST", "/api/ops/transfer/restore", {},
                          {"upload_id": junk_upload, "size": junk_size,
                           "passphrase": PASS})
    assert code == 400 and out["code"] in (
        "TRANSFER_NOT_QUBIT_BACKUP", "TRANSFER_UNSUPPORTED_ARCHIVE"), out

    code, out = _dispatch(cfg, "POST", "/api/ops/transfer/restore", {},
                          {"archive": str(tmp_path / "outside.vbp")})
    assert code == 403 and out["code"] == "BACKUP_OUTSIDE_DIR", out

    store = _enable_estop(cfg)
    try:
        code, out = _dispatch(cfg, "POST", "/api/ops/transfer/restore", {},
                              {"upload_id": upload_id, "size": size,
                               "passphrase": PASS})
        assert code == 403 and out["code"] == "EMERGENCY_STOP", out
    finally:
        store.set(emergency_stop=False, global_disable=False,
                  issued_by="cli:user")


def test_pack_and_undo_settle_through_shared_confirm_and_default_profile(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch)
    _create_profile(cfg, "alpha", soul="alpha-soul")

    code, staged = _dispatch(cfg, "POST", "/api/ops/transfer/pack",
                             {"profile": "default"},
                             {"profiles": ["alpha"], "profile": "default"})
    assert code == 409 and staged["code"] == "CONFIRM_REQUIRED", staged
    code, packed = _dispatch(cfg, "POST", "/api/ops/confirm", {},
                             {"confirmation_id": staged["confirmation_id"]})
    assert code == 200 and packed["ok"] is True, packed
    body = packed["receipt"]["results"][0]["result"]
    archive = Path(body["archive"])
    assert archive.is_file()

    data = archive.read_bytes()
    upload_id, size = _upload_all(cfg, data)
    code, started = _dispatch(cfg, "POST", "/api/ops/transfer/profiles",
                              {"profile": "default"},
                              {"upload_id": upload_id, "size": size,
                               "upload_profile": "ignored",
                               "request_key": "confirm-flow",
                               "profiles": [{"archive_root": "alpha",
                                             "name": "alpha-confirm"}]})
    assert code == 200 and started["ok"] is True, started
    from voicebridge import qubit_compat as HC

    P = HC._profiles_module(cfg)
    assert P.get_profile_dir("alpha-confirm").is_dir()

    code, staged_undo = _dispatch(
        cfg, "POST", "/api/ops/transfer/profiles/undo",
        {"profile": "default"}, {"action_id": started["action_id"]})
    assert code == 409 and staged_undo["code"] == "CONFIRM_REQUIRED", staged_undo
    code, undone = _dispatch(cfg, "POST", "/api/ops/confirm", {},
                             {"confirmation_id": staged_undo["confirmation_id"]})
    assert code == 200 and undone["ok"] is True, undone
    assert not P.get_profile_dir("alpha-confirm").exists()
