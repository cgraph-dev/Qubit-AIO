import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from voicebridge import office_bridge, office_launcher
from voicebridge.config import Config


@pytest.fixture(autouse=True)
def _isolate_xdg(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg-config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg-state"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg-data"))


def test_private_office_bridge_binds_connection_to_listener_profile(tmp_path, monkeypatch):
    cfg = Config(data={"logging": {"jsonl": False}})
    home = tmp_path / "profiles" / "office-audit"
    home.mkdir(parents=True)
    monkeypatch.setenv("QUBIT_HOME", str(home))
    monkeypatch.delenv("QUBIT_OFFICE_BRIDGE_TOKEN", raising=False)
    token = "office-fixture-token-not-a-credential"
    request = {
        "peer": "127.0.0.1",
        "origin": "",
        "token": token,
        "path": "/api/office/v1/status",
        "query": "profile=office-audit",
    }

    def get(**changes):
        return office_bridge.dispatch(cfg, **{**request, **changes})

    assert get()[0] == 503
    monkeypatch.setenv("QUBIT_OFFICE_BRIDGE_TOKEN", token)
    assert get(token="wrong")[0] == 401
    assert get(peer="192.0.2.3")[0] == 403
    assert get(origin="http://localhost:4747")[0] == 403
    assert get(query="profile=other")[0] == 403
    assert get(query="profile=office-audit&profile=other")[0] == 403
    assert get() == (200, {"ok": True, "schema": "qubit-office/1", "profile": "office-audit"})
    assert get(path="/api/office/v1/unknown")[0] == 404


def test_office_model_approval_keeps_exact_seat_and_model(tmp_path, monkeypatch):
    from voicebridge import dashboard_ops
    from voicebridge import qubit_compat

    profile = tmp_path / "profiles" / "office-audit"
    profile.mkdir(parents=True)
    monkeypatch.setenv("QUBIT_HOME", str(profile))
    token = "office-fixture-token-not-a-credential"
    monkeypatch.setenv("QUBIT_OFFICE_BRIDGE_TOKEN", token)
    cfg = Config(data={"logging": {"jsonl": False}})
    applied = []

    def set_model(_cfg, _query, fields, path):
        applied.append((path["id"], fields))
        return 200, {"ok": True}

    monkeypatch.setattr(qubit_compat, "h_office_habblaud_agent_model_set", set_model)
    fields = {"provider": "fixture", "model": "chosen"}

    def post(body, seat="1"):
        return office_bridge.dispatch(
            cfg, peer="127.0.0.1", origin="", token=token,
            path=f"/api/office/v1/agents/{seat}/model", query="profile=office-audit",
            method="POST", body=body,
        )

    code, staged = post({**fields, "confirm": True})
    assert code == 409
    approval = staged["confirmation_id"]
    approved = {**fields, "confirmation_id": approval}
    assert post(approved, seat="2")[0] == 409
    assert post({**approved, "model": "other"})[0] == 409
    assert applied == []
    assert post(approved)[0] == 200
    assert applied == [("1", fields)]
    assert post(approved)[0] == 409
    assert dashboard_ops._journal(cfg).get(approval).state == "complete"


def test_office_launcher_uses_configured_port_and_checks_service_identity():
    class Health(BaseHTTPRequestHandler):
        name = "Qubit Office"

        def do_GET(self):
            assert self.path == "/health"
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps({"ok": True, "name": self.name}).encode())

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Health) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}/"
            cfg = Config(data={"office": {"url": url}})
            assert office_launcher.status(cfg) == {"state": "running", "url": url}
            Health.name = "Unrelated service"
            assert office_launcher.status(cfg) == {"state": "stopped", "url": url}
            assert office_launcher.status(Config(data={"office": {"url": "http://example.test/"}})) == {
                "state": "invalid", "url": None,
            }
        finally:
            server.shutdown()
            thread.join()


def test_office_message_binds_original_text_without_recording_it_in_approval(tmp_path, monkeypatch):
    from voicebridge import dashboard_ops, qubit_compat
    from voicebridge.office import desk

    profile = tmp_path / "profiles" / "office-audit"
    profile.mkdir(parents=True)
    monkeypatch.setenv("QUBIT_HOME", str(profile))
    token = "office-fixture-token-not-a-credential"
    monkeypatch.setenv("QUBIT_OFFICE_BRIDGE_TOKEN", token)
    cfg = Config(data={"logging": {"jsonl": False}})
    sent = []
    launched = []

    def deliver(_cfg, _query, fields, _path):
        sent.append(fields)
        return 201, {"ok": True, "taskId": str(len(sent))}

    def launch(_cfg, agent_id, task_id):
        launched.append((agent_id, task_id))
        return (202, {"ok": True}) if task_id == 2 else (409, {"ok": False})

    monkeypatch.setattr(qubit_compat, "h_office_habblaud_message_send", deliver)
    monkeypatch.setattr(desk, "start", launch)

    def post(body):
        return office_bridge.dispatch(
            cfg, peer="127.0.0.1", origin="", token=token,
            path="/api/office/v1/agents/1/message", query="profile=office-audit",
            method="POST", body=body,
        )

    text = "Review the fixture."
    code, staged = post({"text": text})
    assert code == 409
    approval = staged["confirmation_id"]
    entry = dashboard_ops._journal(cfg).get(approval)
    assert text not in str(entry.meta)
    assert dashboard_ops.confirm_op(cfg, approval)["code"] == "OFFICE_MESSAGE_RECONFIRM_IN_FORM"
    assert post({"text": "Changed task.", "confirmation_id": approval})[0] == 409
    assert post({"text": text, "run": True, "confirmation_id": approval})[0] == 409
    assert sent == []
    assert post({"text": text, "confirmation_id": approval})[0] == 201
    assert sent == [{"agentId": "1", "text": text}]
    assert launched == []
    assert post({"text": text, "confirmation_id": approval})[0] == 409
    assert post({"text": text, "run": "true"})[0] == 400

    request = {"text": text, "run": True}
    for task_id, expected in ((2, "scheduled"), (3, "queued")):
        code, staged = post(request)
        assert code == 409
        confirm = {"confirmation_id": staged["confirmation_id"]}
        assert post({"text": text, **confirm})[0] == 409
        assert post({**request, **confirm}) == (
            201, {"ok": True, "taskId": str(task_id), "runState": expected},
        )
        assert post({**request, **confirm})[0] == 409
    assert launched == [(1, 2), (1, 3)]


def test_office_terminal_follows_the_seat_owned_session(tmp_path, monkeypatch):
    from voicebridge import chat_transport
    from voicebridge.office import org, runner, sessions

    profile = tmp_path / "profiles" / "office-audit"
    profile.mkdir(parents=True)
    monkeypatch.setenv("QUBIT_HOME", str(profile))
    cfg = Config(data={"logging": {"jsonl": False}})
    seat_id = org.hire(cfg, "finance", seat_type="ceo", confirmed=True)["id"]
    seat = runner._seat(cfg, seat_id)
    chat = chat_transport.store(cfg)
    assert chat.create("Unrelated chat", session_id="finance")["state"] == "OK"
    chat.append("finance", "user", "Unrelated transcript")
    assert sessions.lookup(cfg, seat_id) is None

    def transcript(target_seat=seat_id, *, method="GET", profile="office-audit"):
        return office_bridge.dispatch_profile(
            cfg, "office-audit", path=f"/api/office/v1/agents/{target_seat}/transcript",
            query=f"profile={profile}", method=method,
        )

    assert transcript() == (200, {"ok": True, "messages": [], "truncated": False})
    assert transcript(method="POST")[0] == 405
    assert transcript(profile="other")[0] == 403
    assert transcript(target_seat=999)[0] == 404
    assert sessions.lookup(cfg, seat_id) is None
    owned_id = sessions.open_for_turn(cfg, seat)
    assert owned_id != "finance"
    assert sessions.open_for_turn(cfg, seat) == owned_id
    assert sessions.lookup(cfg, seat_id) == owned_id
    chat.append(owned_id, "user", "Instruction for this seat")
    chat.append(owned_id, "assistant", "Response from this seat")
    assert [row["content"] for row in chat.conversation_history(owned_id)] == [
        "Instruction for this seat", "Response from this seat",
    ]
    assert [row["text"] for row in transcript()[1]["messages"]] == [
        "Instruction for this seat", "Response from this seat",
    ]
    assert chat.meta_get("finance")["session"]["name"] == "Unrelated chat"
    chat.archive(owned_id, True)
    assert sessions.lookup(cfg, seat_id) is None
    assert transcript()[1]["messages"] == []


def test_office_seat_keeps_one_conversation_after_a_confirmed_stop(tmp_path, monkeypatch):
    import sys
    from threading import Event
    from time import monotonic, sleep
    from types import ModuleType

    from test_agent_tool_capable_worker9u import _install_fake_vendored_agent

    from voicebridge import chat_transport
    from voicebridge import qubit_runtime
    from voicebridge.office import desk, ledger, org, sessions

    qubit_runtime.ensure_path()
    from tools.approval import request_tool_approval
    import qubit_cli.plugin_session

    profile = tmp_path / "profiles" / "office-audit"
    profile.mkdir(parents=True)
    monkeypatch.setenv("QUBIT_HOME", str(profile))
    cfg = Config(data={"agent": {"enabled": True}, "logging": {"jsonl": False}})
    seat = org.hire(cfg, "finance", seat_type="ceo", confirmed=True)["id"]
    sibling = org.hire(cfg, "operations", seat_type="worker", supervisor_id=seat, confirmed=True)["id"]
    ledger.record(cfg, "revenue", 500, agent_id=seat)
    chat_transport.store(cfg)
    _install_fake_vendored_agent(monkeypatch, {})
    mcp = ModuleType("qubit_cli.mcp_startup")
    mcp.ensure_mcp_discovery_before_agent_build = lambda **_kwargs: None
    monkeypatch.setitem(sys.modules, mcp.__name__, mcp)
    waiting = Event()
    interrupted = Event()
    calls = []
    worker_threads = []

    class Runtime:
        session_cost_status = "included"
        session_total_tokens = 1

        def __init__(self, *, session_id, **_kwargs):
            self.session_id = session_id

        def run_conversation(self, text, *, conversation_history=None):
            calls.append((self.session_id, conversation_history or []))
            if "Use a reviewed tool" in text:
                approved = request_tool_approval("fixture_tool", "Write a fixture report")["approved"]
                return {"final_response": "Allowed" if approved else "Denied"}
            if "Pause this turn" in text:
                waiting.set()
                if not interrupted.wait(8):
                    raise RuntimeError("The Office stop did not reach the runtime")
                return {"interrupted": True}
            return {"final_response": f"Report {len(calls)}"}

        def hard_interrupt(self, *, tool_reason):
            assert tool_reason == "Office task stopped by operator"
            interrupted.set()

        def close(self):
            pass

    def track_thread(*args, **kwargs):
        thread = Thread(*args, **kwargs)
        worker_threads.append(thread)
        return thread

    monkeypatch.setattr(sys.modules["run_agent"], "AIAgent", Runtime)
    monkeypatch.setattr(desk, "Thread", track_thread)

    def request(resource, body=None, *, config=cfg, target=seat):
        return office_bridge.dispatch_profile(
            config, "office-audit", path=f"/api/office/v1/agents/{target}/{resource}",
            query="profile=office-audit", method="GET" if body is None else "POST",
            body=body,
        )

    def approve(resource, body, expected_status):
        status, staged = request(resource, body)
        assert status == 409
        status, result = request(resource, {**body, "confirmation_id": staged["confirmation_id"]})
        assert status == expected_status
        return result

    def send(text):
        result = approve("message", {"text": text, "run": True}, 201)
        assert result["runState"] == "scheduled"
        return int(result["taskId"])

    def finished(task_id):
        worker_threads[-1].join(timeout=8)
        assert not worker_threads[-1].is_alive()
        return next(task for task in request("tasks")[1]["tasks"] if task["id"] == task_id)

    assert request("transcript")[1]["messages"] == []
    first = finished(send("Start a report"))
    assert first["status"] == "review", first
    seat_session = sessions.lookup(cfg, seat)
    assert seat_session and calls == [(seat_session, [])]

    second_id = send("Pause this turn")
    try:
        assert waiting.wait(8)
        approve("tasks", {"task_id": second_id, "action": "stop"}, 202)
        assert interrupted.wait(8)
    finally:
        if not interrupted.is_set():
            interrupted.set()
    second = finished(second_id)
    assert second["status"] == "abandoned"
    assert second["run_result"] == "CANCELLED"
    assert second["receipt_status"] == "settled"

    third = finished(send("Resume the report"))
    assert third["status"] == "review"
    assert {sid for sid, _history in calls} == {seat_session}
    assert [row["role"] for row in calls[2][1]] == ["user", "assistant", "user"]

    reopened = Config(data=cfg.data)
    assert sessions.lookup(reopened, seat) == seat_session
    transcript = request("transcript", config=reopened)[1]["messages"]
    assert [row["text"] for row in transcript if row["role"] == "assistant"] == [
        "Report 1", "Report 3",
    ]

    for decision, reply in (("once", "Allowed"), ("deny", "Denied")):
        task_id = send("Use a reviewed tool")
        stop_at = monotonic() + 8
        while not (pending := request("tasks")[1]["tool_approvals"]):
            assert monotonic() < stop_at
            sleep(0.05)
        assert len(pending) == 1
        assert pending[0]["description"] == "Write a fixture report"
        assert pending[0]["task_id"] == task_id
        assert request("tasks", target=sibling)[1]["tool_approvals"] == []
        choice = {"action": "tool-approval", "task_id": task_id,
                  "request_id": pending[0]["request_id"], "decision": decision}
        status, staged = request("tasks", choice)
        assert status == 409
        confirmed = {**choice, "confirmation_id": staged["confirmation_id"]}
        assert request("tasks", {**confirmed, "decision": "deny" if decision == "once" else "once"})[0] == 409
        assert request("tasks", confirmed, target=sibling)[0] == 409
        assert request("tasks", confirmed)[0] == 200
        assert request("tasks", confirmed)[0] == 409
        assert finished(task_id)["status"] == "review"
        assert request("tasks")[1]["tool_approvals"] == []
        assert request("transcript")[1]["messages"][-1]["text"] == reply


def test_office_discovers_chat_without_projecting_the_transcript(monkeypatch):
    from voicebridge import chat_transport

    def row(sid, source):
        return {
            "id": sid, "source": source, "model": "fixture",
            "started_at": office_bridge.time.time(), "last_active": office_bridge.time.time(),
            "message_count": 1, "tool_call_count": 0, "input_tokens": 0, "output_tokens": 0,
            "preview": "private text", "title": "private title",
        }

    class Store:
        def list(self, *, limit):
            return {"sessions": [row("chat", "tui"), row("worker", "qubit-office"),
                                 row("cron", "cron"), row("office-a", "dashboard")]}

    monkeypatch.setattr(chat_transport, "store", lambda _cfg: Store())
    sessions = office_bridge._chat_sessions(None)
    assert [row["id"] for row in sessions] == ["chat"]
    assert "private" not in repr(sessions)


def test_office_chat_model_approval_targets_one_interactive_session(tmp_path, monkeypatch):
    from voicebridge import chat_transport, qubit_compat

    home = tmp_path / "profiles" / "office-audit"
    home.mkdir(parents=True)
    monkeypatch.setenv("QUBIT_HOME", str(home))
    cfg = Config(data={"logging": {"jsonl": False}})
    store = chat_transport.store(cfg)
    for session, source in (("chat:one", "tui"), ("chat:two", "dashboard"), ("cron", "cron")):
        store.create(session, session_id=session, source=source)
        store.append(session, "user", "fixture")
        store.set_model(session, "old", provider="fixture")
    monkeypatch.setattr(qubit_compat, "h_model_options", lambda *_: (200, {"providers": [
        {"slug": "fixture", "models": ["new"], "api_key": "private"},
    ]}))
    monkeypatch.setattr(qubit_compat, "_chat_session_provider_pair", lambda _cfg, provider, model: {
        "ok": True, "provider": provider, "model": model,
    })

    def request(session="chat%3Aone", body=None, profile="office-audit"):
        return office_bridge.dispatch_profile(
            cfg, "office-audit", path=f"/api/office/v1/chats/{session}/model",
            query=f"profile={profile}", method="GET" if body is None else "POST", body=body,
        )

    status, initial = request()
    assert status == 200 and initial["model"] == "old"
    assert initial["terminal_model_request"] is None
    assert "private" not in repr(initial)
    assert request("cron")[0] == 404
    assert request(profile="other")[0] == 403
    choice = {"provider": "fixture", "model": "new", "confirm_expensive_model": True}
    status, staged = request(body=choice)
    assert status == 409
    approved = {**choice, "confirmation_id": staged["confirmation_id"]}
    assert request("chat%3Atwo", approved)[0] == 409
    assert request(body={**approved, "confirm_expensive_model": False})[0] == 409
    assert request(body=approved)[0] == 200
    assert request(body=approved)[0] == 409
    _, queued = request()
    assert queued["terminal_model_request"]["state"] == "queued"
    assert queued["terminal_model_request"]["model"] == "new"
    assert queued["model"] == "old"
    assert request("chat%3Atwo")[1]["terminal_model_request"] is None


def test_office_discovery_publishes_private_profile_socket(tmp_path, monkeypatch):
    import os
    import shutil
    import socket
    import stat
    import tempfile
    from pathlib import Path

    from voicebridge import office_discovery

    if not hasattr(os, "geteuid") or not hasattr(socket, "AF_UNIX"):
        pytest.skip("Unix discovery requires user-owned sockets")
    profile = tmp_path / "profiles" / "office-audit"
    profile.mkdir(parents=True)
    monkeypatch.setenv("QUBIT_HOME", str(profile))
    monkeypatch.delenv("QUBIT_OFFICE_DISCOVERY", raising=False)
    monkeypatch.delenv("QUBIT_OFFICE_BRIDGE_TOKEN", raising=False)
    cfg = Config(data={"logging": {"jsonl": False}})
    directory = tempfile.mkdtemp(prefix="q-", dir="/tmp")
    try:
        monkeypatch.setenv("XDG_RUNTIME_DIR", directory)
        listener = office_discovery.publish(cfg, "127.0.0.1", 8890)
        assert listener is not None
        try:
            metadata = json.loads(listener.descriptor.read_text())
            assert metadata == {
                "version": 1, "profile": "office-audit", "socket": listener.socket.name,
                "url": "http://127.0.0.1:8890/",
            }
            assert stat.S_IMODE(listener.descriptor.stat().st_mode) == 0o600
            assert stat.S_IMODE(listener.socket.stat().st_mode) == 0o600

            def request(profile_name, origin=""):
                with socket.socket(socket.AF_UNIX) as client:
                    client.settimeout(3)
                    client.connect(str(listener.socket))
                    client.sendall(
                        f"GET /api/office/v1/status?profile={profile_name} HTTP/1.0\r\n"
                        f"{origin}\r\n".encode()
                    )
                    with client.makefile("rb") as stream:
                        return stream.read()

            assert b" 200 " in request("office-audit").splitlines()[0]
            assert b"OFFICE_BRIDGE_WRONG_PROFILE" in request("other")
            assert b"OFFICE_BRIDGE_LOCAL_ONLY" in request("office-audit", "Origin: http://localhost\r\n")
        finally:
            listener.close()
        assert not listener.descriptor.exists()
        assert not listener.socket.exists()
        assert list(Path(directory).joinpath("qubit-office-bridge").iterdir()) == []
        monkeypatch.setenv("QUBIT_OFFICE_DISCOVERY", "0")
        assert office_discovery.publish(cfg, "127.0.0.1", 8890) is None
    finally:
        shutil.rmtree(directory, ignore_errors=True)


def test_office_charge_settlement_binds_exact_receipt_and_amount(tmp_path, monkeypatch):
    from filelock import FileLock

    from voicebridge.office import dispatch, ledger, org, receipts

    home = tmp_path / "profiles" / "office-audit"
    home.mkdir(parents=True)
    monkeypatch.setenv("QUBIT_HOME", str(home))
    cfg = Config(data={"logging": {"jsonl": False}})
    seat = org.hire(cfg, "ceo", seat_type="ceo", confirmed=True)["id"]
    run_id = receipts.begin_run(cfg, seat, cap_cents=50, model="fixture")["run_id"]

    def request(body=None, profile="office-audit"):
        return office_bridge.dispatch_profile(
            cfg, "office-audit", path=f"/api/office/v1/agents/{seat}/tasks",
            query=f"profile={profile}", method="GET" if body is None else "POST", body=body,
        )

    assert request()[1]["receipts"][0]["run_id"] == run_id
    charge = {"action": "settle", "run_id": run_id, "cents": 25}
    assert request(charge, profile="other")[0] == 403
    assert request({**charge, "cents": True})[0] == 400
    with FileLock(str(dispatch.dispatch_lock_path(cfg))):
        status, staged = request(charge)
        assert status == 409
        code, blocked = request({**charge, "confirmation_id": staged["confirmation_id"]})
        assert code == 409 and blocked["code"] == "OFFICE_DISPATCH_BUSY"
    assert ledger.health(cfg)["complete"] is False
    status, staged = request(charge)
    assert status == 409
    approved = {**charge, "confirmation_id": staged["confirmation_id"]}
    assert request({**approved, "cents": 0})[0] == 409
    assert request({**approved, "attested_as": "limit"})[0] == 409
    assert request({**approved, "run_id": "run_other"})[0] == 409
    assert request(approved) == (200, {"ok": True, "run_id": run_id})
    assert request(approved)[0] == 409
    assert request()[1]["receipts"] == []
    health = ledger.health(cfg)
    assert health["complete"] is True and health["cost_cents"] == 25

    capped = receipts.begin_run(cfg, seat, cap_cents=50, model="fixture")["run_id"]
    assert request()[1]["receipts"][0]["cap_cents"] == 50
    charge = {"action": "settle", "run_id": capped, "cents": 49, "attested_as": "limit"}
    _, staged = request(charge)
    assert request({**charge, "confirmation_id": staged["confirmation_id"]})[0] == 409
    charge["cents"] = 50
    _, staged = request(charge)
    approved = {**charge, "confirmation_id": staged["confirmation_id"]}
    assert request({**approved, "attested_as": "entered"})[0] == 409
    assert request(approved)[0] == 200
    assert ledger.health(cfg)["cost_cents"] == 75
    from voicebridge.office import store
    conn = store.connect(cfg)
    try:
        row = conn.execute("SELECT attested_as FROM office_run_receipts WHERE run_id=?", (capped,)).fetchone()
        assert row["attested_as"] == "limit"
    finally:
        conn.close()


def test_city_hire_requires_confirmation_and_creates_one_supervised_worker(tmp_path, monkeypatch):
    from voicebridge.office import org, runner

    profile = tmp_path / "profiles" / "office-audit"
    profile.mkdir(parents=True)
    monkeypatch.setenv("QUBIT_HOME", str(profile))
    cfg = Config(data={"logging": {"jsonl": False}})
    chief = org.hire(cfg, "chief", seat_type="ceo", confirmed=True)["id"]

    def hire(body, method="POST", query="profile=office-audit"):
        return office_bridge.dispatch_profile(cfg, "office-audit",
            path=f"/api/office/v1/agents/{chief}/hire", method=method, query=query, body=body)

    request = {"resident": "Mika", "confirmed": True}
    assert hire(request, "GET")[0] == 405
    assert hire(request, query="profile=other")[0] == 403
    assert hire({"resident": "Mika"})[0] == 400
    assert hire(dict(request, confirmed=1))[0] == 400
    assert hire(dict(request, seat_type="ceo"))[0] == 400
    status, result = hire(request)
    assert status == 201
    worker = runner._seat(cfg, result["id"])
    assert worker["seat_type"] == "worker"
    assert worker["supervisor_id"] == chief
    assert worker["slug"] == "city-mika"
    assert hire(request)[0] == 409
    status, snapshot = office_bridge.dispatch_profile(cfg, "office-audit",
        path="/api/office/v1/snapshot", method="GET", query="profile=office-audit")
    assert status == 200
    assert [a["id"] for a in snapshot["agents"] if a.get("cityResident") == "Mika"] == [str(worker["id"])]
    assert hire(dict(request, resident="Unknown"))[0] == 400
    for name in ("Vera", "Pia", "Eli"):
        code, hired = hire(dict(request, resident=name))
        assert code == 201
        assert runner._seat(cfg, hired["id"])["supervisor_id"] == chief
