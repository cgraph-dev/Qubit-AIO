"""Single session message endpoint: ``GET /api/sessions/{id}/messages/{message_id}``.

Port of the reference ``web_routers/sessions.py::get_session_message`` over the
canonical Qubit session store: full display-visible row, lineage resolution,
credential-shaped redaction without truncating long content, and typed 404s.
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _cfg(tmp_path, monkeypatch):
    from voicebridge import config as C

    for var in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME"):
        (tmp_path / var.lower()).mkdir(parents=True, exist_ok=True)
        monkeypatch.setenv(var, str(tmp_path / var.lower()))
    qhome = tmp_path / "qhome"
    qhome.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("QUBIT_HOME", str(qhome))
    p = tmp_path / "voice.yaml"
    p.write_text("logging:\n  jsonl: false\n")
    return C.Config.load(p)


def _seed(cfg):
    from voicebridge import chat_transport as CT

    store = CT.store(cfg)
    assert store.create("Chat One", session_id="chat-1")["state"] == "OK"
    long_body = "prefix sk-abcdefghijklmnop tail " + ("word " * 2100)
    # Write via the canonical DB so the fixture itself does not impose the
    # chat store's short-input bound: the endpoint must not truncate either.
    store._db.append_message("chat-1", role="user", content=long_body)
    assert store.append("chat-1", "assistant", "hello there")["state"] == "OK"
    rows = store._db.get_messages("chat-1")
    return store, int(rows[0]["id"]), int(rows[1]["id"])


def test_get_one_message_returns_full_redacted_row(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    _store, first_id, second_id = _seed(cfg)

    code, out = HC.dispatch(
        cfg, "GET", f"/api/sessions/chat-1/messages/{first_id}", {}, {})
    assert code == 200 and out["ok"] is True, out
    assert out["session_id"] == "chat-1"
    assert out["profile"] == "default"
    msg = out["message"]
    assert msg["id"] == first_id
    assert msg["session_id"] == "chat-1"
    assert msg["role"] == "user"
    assert "sk-abcdefghijklmnop" not in msg["content"]
    assert "[REDACTED]" in msg["content"]
    assert msg["content"].endswith("word " * 10)
    assert len(msg["content"]) > 10_000

    code, out = HC.dispatch(
        cfg, "GET", f"/api/sessions/chat-1/messages/{second_id}", {}, {})
    assert code == 200 and out["message"]["role"] == "assistant", out
    assert out["message"]["content"] == "hello there"


def test_get_one_message_proper_404s(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    _store, first_id, _second_id = _seed(cfg)

    code, out = HC.dispatch(
        cfg, "GET", f"/api/sessions/chat-1/messages/{first_id + 999}", {}, {})
    assert code == 404 and out["code"] == "MESSAGE_NOT_FOUND", out

    code, out = HC.dispatch(
        cfg, "GET", "/api/sessions/unknown/messages/1", {}, {})
    assert code == 404 and out["code"] == "MESSAGE_NOT_FOUND", out

    code, out = HC.dispatch(
        cfg, "GET", "/api/sessions/chat-1/messages/0", {}, {})
    assert code == 404 and out["code"] == "MESSAGE_NOT_FOUND", out


def test_route_registration():
    from voicebridge import qubit_compat as HC

    route, params = HC.match("GET", "/api/sessions/chat-1/messages/42")
    assert route is not None, route
    assert route["disposition"] == "implemented"
    assert route["handler"] == "h_session_message_show"
    assert params == {"id": "chat-1", "message_id": "42"}
