"""File tickets + confined brokered rename for the Qubit compat file routes."""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _cfg(tmp_path, monkeypatch):
    from voicebridge import config as C

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "c"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "s"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "d"))
    p = tmp_path / "voice.yaml"
    p.write_text("logging:\n  jsonl: false\n")
    return C.Config.load(p)


def _project(cfg, folder):
    from voicebridge import projects as PJ

    created = PJ.create(cfg, "Work", [str(folder)], requested_by="t",
                        confirmed=True, use=True)
    assert created.get("state") == "OK", created
    return created


def _fixture(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch)
    root = tmp_path / "proj"
    root.mkdir()
    _project(cfg, root)
    return cfg, root


# ----------------------------------------------------------------- tickets
def test_files_ticket_mints_path_bound_redeemable_ticket(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC

    cfg, root = _fixture(tmp_path, monkeypatch)
    target = root / "hello.txt"
    target.write_text("hello ticket\n")

    code, out = HC.dispatch(cfg, "POST", "/api/files/ticket",
                            {}, {"route": "download", "path": str(target)})
    assert code == 200 and out["ok"] is True, out
    ticket = out["ticket"]
    assert isinstance(ticket, str) and len(ticket) >= 32

    query = urllib.parse.urlencode({"path": str(target)})
    raw_ok = f"/api/fs/download?{query}&ticket={ticket}"
    # A download ticket admits the exact route+query a bounded number of times.
    for _ in range(3):
        assert HC.redeem_file_ticket("GET", "/api/fs/download", raw_ok) is True
    assert HC.redeem_file_ticket("GET", "/api/fs/download", raw_ok) is False
    other = urllib.parse.urlencode({"path": str(root / "other.txt")})
    raw_other = f"/api/fs/download?{other}&ticket={ticket}"
    assert HC.redeem_file_ticket("GET", "/api/fs/download", raw_other) is False
    assert HC.redeem_file_ticket(
        "POST", "/api/fs/download", raw_ok) is False

    # Stream tickets stay reusable until expiry and are bound to their route.
    code, stream_out = HC.dispatch(
        cfg, "POST", "/api/files/ticket",
        {}, {"route": "stream", "path": str(target)})
    assert code == 200 and stream_out["ticket"], stream_out
    raw_stream = f"/api/files/stream?{query}&ticket={stream_out['ticket']}"
    assert HC.redeem_file_ticket("GET", "/api/files/stream", raw_stream) is True
    assert HC.redeem_file_ticket("GET", "/api/files/stream", raw_stream) is True
    assert HC.redeem_file_ticket(
        "GET", "/api/fs/download", raw_stream) is False


def test_files_ticket_validation_and_confinement(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC

    cfg, root = _fixture(tmp_path, monkeypatch)
    target = root / "hello.txt"
    target.write_text("hello\n")
    outside = tmp_path / "outside.txt"
    outside.write_text("secret\n")

    code, out = HC.dispatch(cfg, "POST", "/api/files/ticket", {},
                            {"route": "bogus", "path": str(target)})
    assert code == 400 and out["code"] == "MALFORMED", out
    code, out = HC.dispatch(cfg, "POST", "/api/files/ticket", {},
                            {"route": "download", "path": ""})
    assert code == 400 and out["code"] == "MALFORMED", out
    code, out = HC.dispatch(cfg, "POST", "/api/files/ticket", {},
                            {"route": "download", "path": str(outside)})
    assert code == 403 and out["code"] == "FILES_OUTSIDE_ROOT", out
    code, out = HC.dispatch(cfg, "POST", "/api/files/ticket", {},
                            {"route": "download", "path": str(root)})
    assert code == 400 and out["code"] == "FILES_BAD_INPUT", out


def test_files_ticket_http_flow_mints_and_redeems_without_token(tmp_path, monkeypatch):
    from voicebridge.config import Config
    from voicebridge.webui import WebUI

    cfg, root = _fixture(tmp_path, monkeypatch)
    target = root / "artifact.bin"
    target.write_bytes(b"\x00\x01PNG\xffdata")

    class StubOrch:
        pass

    orch = StubOrch()
    orch.cfg = Config.load()
    orch.cfg.data["webui"].update(host="127.0.0.1", token="tok123")
    w = WebUI(orchestrator=orch, port=0, state_dir=tmp_path / "state")
    w.start()
    try:
        base = f"http://127.0.0.1:{w._server.server_address[1]}"
        mint_body = json.dumps({"route": "download",
                                "path": str(target)}).encode()
        req = urllib.request.Request(
            f"{base}/agent/api/files/ticket", data=mint_body,
            headers={"X-Api-Token": "tok123",
                     "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as r:
            minted = json.loads(r.read())
        assert minted["ticket"], minted
        query = urllib.parse.urlencode({"path": str(target)})
        url = f"{base}/agent/api/fs/download?{query}&ticket={minted['ticket']}"
        with urllib.request.urlopen(url, timeout=5) as r:
            served = json.loads(r.read())
        assert served["ok"] is True and served["name"] == "artifact.bin"
        assert served["content_base64"]
        # Without a ticket the same URL still requires auth.
        with pytest.raises(urllib.error.HTTPError) as ei:
            urllib.request.urlopen(
                f"{base}/agent/api/fs/download?{query}", timeout=5)
        assert ei.value.code == 401
        ei.value.close()
    finally:
        w.stop()


# ------------------------------------------------------------------ rename
def _rename(HC, cfg, path, name, **extra):
    body = {"path": str(path), "name": name}
    body.update(extra)
    return HC.dispatch(cfg, "POST", "/api/fs/rename", {}, body)


def test_rename_requires_durable_confirmation_and_moves_file(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC

    cfg, root = _fixture(tmp_path, monkeypatch)
    src = root / "notes.txt"
    src.write_text("hello rename\n")
    code, staged = _rename(HC, cfg, src, "renamed.txt")
    assert code == 409 and staged["code"] == "CONFIRM_REQUIRED", staged
    cid = staged["confirmation_id"]
    assert cid and src.exists() and not (root / "renamed.txt").exists()

    # A bare confirm boolean is never authority for this brokered file write.
    code, still = _rename(HC, cfg, src, "renamed.txt", confirm=True)
    assert code == 409 and still["code"] == "CONFIRM_REQUIRED", still
    assert src.exists()

    code, done = _rename(HC, cfg, src, "renamed.txt",
                         confirmation_id=cid)
    assert code == 200 and done["ok"] is True, done
    assert done["path"] == str(root / "renamed.txt")
    assert done["receipt"]["code"] == "FILES_RENAMED"
    assert not src.exists()
    assert (root / "renamed.txt").read_text() == "hello rename\n"


def test_rename_directory_and_conflicts(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC

    cfg, root = _fixture(tmp_path, monkeypatch)
    folder = root / "olddir"
    folder.mkdir()
    (folder / "child.txt").write_text("child\n")
    code, staged = _rename(HC, cfg, folder, "newdir")
    assert code == 409 and staged["confirmation_id"], staged
    code, done = _rename(HC, cfg, folder, "newdir",
                         confirmation_id=staged["confirmation_id"])
    assert code == 200 and done["receipt"]["kind"] == "directory", done
    assert (root / "newdir" / "child.txt").read_text() == "child\n"
    assert not folder.exists()

    one = root / "one.txt"
    two = root / "two.txt"
    one.write_text("one\n")
    two.write_text("two\n")
    code, staged = _rename(HC, cfg, one, "two.txt")
    assert code == 409 and staged["confirmation_id"], staged
    code, conflict = _rename(HC, cfg, one, "two.txt",
                             confirmation_id=staged["confirmation_id"])
    assert code == 409 and conflict["code"] == "FILE_PATCH_CONFLICT", conflict
    assert one.read_text() == "one\n" and two.read_text() == "two\n"


def test_rename_rejects_invalid_names_traversal_and_estop(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC
    from voicebridge import file_patch as FP
    from voicebridge.power import power_control_store

    cfg, root = _fixture(tmp_path, monkeypatch)
    src = root / "notes.txt"
    src.write_text("hello\n")
    for bad in ("", "..", ".", "a/b", "a\\b", "bad\x00name"):
        code, out = _rename(HC, cfg, src, bad)
        assert code == 400 and out["code"] == "FILE_PATCH_BAD_INPUT", (bad, out)
        assert src.exists()
    outside = tmp_path / "outside.txt"
    outside.write_text("outside\n")
    code, out = _rename(HC, cfg, outside, "moved.txt")
    assert code == 400 and out["code"] == "FILE_PATCH_OUTSIDE_ROOT", out
    assert outside.exists()
    link = root / "escape"
    try:
        link.symlink_to(tmp_path, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks unavailable")
    code, out = HC.dispatch(cfg, "POST", "/api/fs/rename", {},
                            {"path": str(link / "outside.txt"),
                             "name": "moved.txt"})
    assert code == 400 and out["code"] == "FILE_PATCH_OUTSIDE_ROOT", out

    power_control_store(cfg).set(emergency_stop=True, global_disable=False,
                                 issued_by="user")
    code, out = _rename(HC, cfg, src, "blocked.txt")
    assert code == 403 and out["code"] == "FILE_PATCH_ESTOP", out
    assert src.exists()

    # Capability is registered MUTATING on the canonical broker.
    from voicebridge.broker import build_host_broker, register_file_patch
    from voicebridge.capabilities import Tier
    broker = build_host_broker()
    names = register_file_patch(broker)
    assert FP.rename_capability_name() in names
    spec = broker.registry.get(FP.rename_capability_name())
    assert spec.tier is Tier.MUTATING and spec.needs_confirmation is True


def test_file_routes_registered():
    from voicebridge import qubit_compat as HC

    for method, path, handler in (
        ("POST", "/api/files/ticket", "h_files_ticket"),
        ("POST", "/api/fs/rename", "h_fs_rename"),
    ):
        route, _ = HC.match(method, path)
        assert route is not None and route["disposition"] == "implemented"
        assert route["handler"] == handler
