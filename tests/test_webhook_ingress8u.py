"""Packet 8U — signed inbound webhook ingress (HTTP delivery endpoint).

Proves the MISSING row #24 from the OpenClaw audit: an external service can
deliver a signed event to Qubit over HTTP, with HMAC verification, timestamp
freshness, replay protection, body bounds, redacted receipts, and typed
failures. Hermetic: tmp state only, no network to real services.
"""
from __future__ import annotations

import hashlib
import hmac
import http.client
import json
import socket
import time
from pathlib import Path

SECRET = "sup3r-s3cr3t-ingress-key"
DASH_TOKEN = "dashboard-session-token"


def _cfg(tmp_path, monkeypatch, webui_token: str = ""):
    from voicebridge import config as C

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "c"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "s"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "d"))
    p = tmp_path / "voice.yaml"
    text = "logging:\n  jsonl: false\n"
    if webui_token:
        text += f"webui:\n  token: {webui_token}\n"
    p.write_text(text)
    return C.Config.load(p)


def _add(cfg, sub_id: str = "deploy", secret: str = f"env:WH_INGRESS_SECRET"):
    from voicebridge import webhooks as WH

    return WH.add(cfg, sub_id, "http://127.0.0.1:9999/hook", ["deploy"],
                  secret, confirmed=True)


def _sign(secret: str, ts: float, body: bytes) -> str:
    return hmac.new(secret.encode(),
                    f"{ts}.".encode() + body, hashlib.sha256).hexdigest()


def _headers(secret: str, ts: float, body: bytes, *, sig: str = "",
             delivery: str = "") -> dict:
    h = {
        "X-Qubit-Signature": sig or _sign(secret, ts, body),
        "X-Qubit-Timestamp": str(ts),
    }
    if delivery:
        h["X-Qubit-Delivery"] = delivery
    return h


def _scan(root: Path) -> str:
    out = []
    for p in sorted(root.rglob("*")):
        if p.is_file():
            try:
                out.append(p.read_text(errors="replace"))
            except OSError:
                pass
    return "\n".join(out)


# ---------------------------------------------------------------- unit: ingest
def test_ingest_valid_delivery_redacted_receipt(tmp_path, monkeypatch):
    from voicebridge import webhooks as WH

    monkeypatch.setenv("WH_INGRESS_SECRET", SECRET)
    cfg = _cfg(tmp_path, monkeypatch)
    _add(cfg)
    body = b'{"deploy": "prod-42"}'
    ts = time.time()
    out = WH.ingest(cfg, "deploy", body,
                    _headers(SECRET, ts, body, delivery="delivery-1"))
    assert out["state"] == "VALID"
    assert out["bytes"] == len(body)
    assert out["subscription"] == "deploy"
    assert "prod-42" not in json.dumps(out)
    # receipts/audit carry no secret and no raw payload
    blob = _scan(cfg.state_dir())
    assert SECRET not in blob, "signing secret must never be recorded"
    assert "prod-42" not in blob, "payload must not appear in receipts"
    log = (cfg.state_dir() / "webhook-log.jsonl").read_text()
    assert '"verdict": "VALID"' in log


def test_ingest_unknown_subscription_typed(tmp_path, monkeypatch):
    from voicebridge import webhooks as WH

    monkeypatch.setenv("WH_INGRESS_SECRET", SECRET)
    cfg = _cfg(tmp_path, monkeypatch)
    _add(cfg)
    body = b"{}"
    ts = time.time()
    try:
        WH.ingest(cfg, "ghost", body, _headers(SECRET, ts, body))
    except WH.WebhookError as exc:
        assert exc.code == "WEBHOOK_NOT_FOUND", exc.code
    else:
        raise AssertionError("unknown subscription must fail")


def test_ingest_missing_signature_typed(tmp_path, monkeypatch):
    from voicebridge import webhooks as WH

    monkeypatch.setenv("WH_INGRESS_SECRET", SECRET)
    cfg = _cfg(tmp_path, monkeypatch)
    _add(cfg)
    try:
        WH.ingest(cfg, "deploy", b"{}",
                  {"X-Qubit-Timestamp": str(time.time())})
    except WH.WebhookError as exc:
        assert exc.code == "WEBHOOK_BAD_SIGNATURE", exc.code
    else:
        raise AssertionError("missing signature must fail closed")


def test_ingest_bad_signature_typed(tmp_path, monkeypatch):
    from voicebridge import webhooks as WH

    monkeypatch.setenv("WH_INGRESS_SECRET", SECRET)
    cfg = _cfg(tmp_path, monkeypatch)
    _add(cfg)
    body = b"{}"
    ts = time.time()
    try:
        WH.ingest(cfg, "deploy", body,
                  _headers(SECRET, ts, body, sig="0" * 64))
    except WH.WebhookError as exc:
        assert exc.code == "WEBHOOK_BAD_SIGNATURE", exc.code
    else:
        raise AssertionError("forged signature must fail")


def test_ingest_stale_timestamp_typed(tmp_path, monkeypatch):
    from voicebridge import webhooks as WH

    monkeypatch.setenv("WH_INGRESS_SECRET", SECRET)
    cfg = _cfg(tmp_path, monkeypatch)
    _add(cfg)
    body = b"{}"
    ts = time.time() - 3600
    try:
        WH.ingest(cfg, "deploy", body, _headers(SECRET, ts, body))
    except WH.WebhookError as exc:
        assert exc.code == "WEBHOOK_STALE", exc.code
    else:
        raise AssertionError("stale timestamp must fail")


def test_ingest_replay_signature_and_delivery_id(tmp_path, monkeypatch):
    from voicebridge import webhooks as WH

    monkeypatch.setenv("WH_INGRESS_SECRET", SECRET)
    cfg = _cfg(tmp_path, monkeypatch)
    _add(cfg)
    body = b'{"deploy": "prod-1"}'
    ts = time.time()
    WH.ingest(cfg, "deploy", body,
              _headers(SECRET, ts, body, delivery="d-up"))
    # identical signature -> replay
    try:
        WH.ingest(cfg, "deploy", body, _headers(SECRET, ts, body))
    except WH.WebhookError as exc:
        assert exc.code == "WEBHOOK_REPLAY", exc.code
    else:
        raise AssertionError("duplicate signature must be rejected as replay")
    # fresh signature but the same delivery id -> replay
    ts2 = time.time()
    body2 = b'{"deploy": "prod-2"}'
    try:
        WH.ingest(cfg, "deploy", body2,
                  _headers(SECRET, ts2, body2, delivery="d-up"))
    except WH.WebhookError as exc:
        assert exc.code == "WEBHOOK_REPLAY", exc.code
    else:
        raise AssertionError("duplicate delivery id must be rejected")


def test_ingest_oversized_body_typed(tmp_path, monkeypatch):
    from voicebridge import webhooks as WH

    monkeypatch.setenv("WH_INGRESS_SECRET", SECRET)
    cfg = _cfg(tmp_path, monkeypatch)
    _add(cfg)
    body = b"x" * (WH.MAX_BODY_BYTES + 1)
    ts = time.time()
    try:
        WH.ingest(cfg, "deploy", body,
                  {"X-Qubit-Signature": "0" * 64,
                   "X-Qubit-Timestamp": str(ts)})
    except WH.WebhookError as exc:
        assert exc.code == "WEBHOOK_TOO_LARGE", exc.code
    else:
        raise AssertionError("oversized body must fail before signing")


# ---------------------------------------------------------------- HTTP ingress
class _Orch:
    def __init__(self, cfg):
        self.cfg = cfg
        self.task = type("T", (), {"active": False})()


def _post(port: int, path: str, body: bytes = b"", headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request("POST", path, body=body, headers=headers or {})
    resp = conn.getresponse()
    raw = resp.read()
    conn.close()
    try:
        payload = json.loads(raw)
    except ValueError:
        payload = {"raw": raw.decode("utf-8", "replace")}
    return resp.status, payload


def _started_ui(tmp_path, monkeypatch):
    from voicebridge.webui import WebUI

    monkeypatch.setenv("WH_INGRESS_SECRET", SECRET)
    cfg = _cfg(tmp_path, monkeypatch, webui_token=DASH_TOKEN)
    _add(cfg)
    ui = WebUI(_Orch(cfg), host="127.0.0.1", port=0,
               asr_factory=lambda: None, state_dir=cfg.state_dir())
    ui.start()
    return cfg, ui, ui._server.server_address[1]


def test_endpoint_rejects_unsigned_and_unknown(tmp_path, monkeypatch):
    cfg, ui, port = _started_ui(tmp_path, monkeypatch)
    try:
        status, out = _post(port, "/hooks/deploy", b"{}")
        assert status == 401
        assert out["code"] == "WEBHOOK_BAD_SIGNATURE"
        # the dashboard session token does NOT authenticate this route
        status, out = _post(port, "/hooks/deploy", b"{}",
                            {"X-Api-Token": DASH_TOKEN})
        assert status == 401
        assert out["code"] == "WEBHOOK_BAD_SIGNATURE"
        # unknown subscription is typed and rejected even when signed
        body = b"{}"
        ts = time.time()
        status, out = _post(port, "/hooks/ghost", body,
                            _headers(SECRET, ts, body))
        assert status == 404
        assert out["code"] == "WEBHOOK_NOT_FOUND"
    finally:
        ui.stop()


def test_endpoint_accepts_valid_signature_and_alias(tmp_path, monkeypatch):
    cfg, ui, port = _started_ui(tmp_path, monkeypatch)
    try:
        body = b'{"deploy": "prod-42"}'
        ts = time.time()
        status, out = _post(port, "/hooks/deploy", body,
                            _headers(SECRET, ts, body, delivery="e2e-1"))
        assert status == 200, (status, out)
        assert out["state"] == "VALID"
        assert out["bytes"] == len(body)
        assert SECRET not in json.dumps(out)

        body2 = b'{"deploy": "prod-43"}'
        ts2 = time.time()
        status, out = _post(port, "/hooks/deploy", body2,
                            _headers(SECRET, ts2, body2, delivery="e2e-2"))
        assert status == 200, (status, out)
        assert out["state"] == "VALID"

        # a replay of the first delivery returns a typed conflict
        status, out = _post(port, "/hooks/deploy", body,
                            _headers(SECRET, ts, body, delivery="e2e-1"))
        assert status == 409
        assert out["code"] == "WEBHOOK_REPLAY"
        blob = _scan(cfg.state_dir())
        assert SECRET not in blob
    finally:
        ui.stop()


def test_endpoint_oversized_content_length_typed(tmp_path, monkeypatch):
    from voicebridge import webhooks as WH

    cfg, ui, port = _started_ui(tmp_path, monkeypatch)
    try:
        s = socket.create_connection(("127.0.0.1", port), timeout=10)
        try:
            req = ("POST /hooks/deploy HTTP/1.0\r\n"
                   "Host: 127.0.0.1\r\n"
                   f"Content-Length: {WH.MAX_BODY_BYTES + 1}\r\n"
                   "\r\n")
            s.sendall(req.encode())
            chunks = []
            while True:
                chunk = s.recv(65536)
                if not chunk:
                    break
                chunks.append(chunk)
            data = b"".join(chunks).decode("utf-8", "replace")
        finally:
            s.close()
        assert data.startswith("HTTP/"), data[:40]
        assert "413" in data.split("\r\n", 1)[0], data.split("\r\n", 1)[0]
        assert "WEBHOOK_TOO_LARGE" in data
    finally:
        ui.stop()


def test_http_signed_channel_envelope_dispatches_once(tmp_path, monkeypatch, capsys):
    from concurrent.futures import ThreadPoolExecutor

    from voicebridge import channels_inbound as CI
    from voicebridge.cli import main as cli
    from voicebridge.communications import ingress as IG

    cfg, ui, port = _started_ui(tmp_path, monkeypatch)
    try:
        for channel in ("telegram", "discord"):
            CI.configure(cfg, channel, secret_ref="env:WH_INGRESS_SECRET",
                         events=["message"], confirmed=True)
            command = ["channels", "set-dm-policy", channel, "--allow", "fixture-sender",
                       "--config", str(tmp_path / "voice.yaml")]
            assert cli(command) == 3
            assert json.loads(capsys.readouterr().out)["code"] == IG.CONFIRM_CODE
            assert cli([*command, "--confirm", "--dry-run"]) == 0
            assert json.loads(capsys.readouterr().out)["state"] == "preview"
            assert IG.dm_allowed(cfg, channel, "fixture-sender") == (False, IG.NO_POLICY_CODE)
            assert cli([*command, "--confirm"]) == 0
            capsys.readouterr()
            assert cli(["channels", "dm-policy", channel,
                        "--config", str(tmp_path / "voice.yaml")]) == 0
            policy = json.loads(capsys.readouterr().out)["policy"]
            assert policy["allow"] == ["fixture-sender"] and policy["default_deny"]

        channel_path = "/channels/telegram"
        envelope = {"schema": IG.CHANNEL_ENVELOPE_SCHEMA, "channel": "telegram",
                    "sender": "fixture-sender", "event": "message",
                    "delivery_id": "http-fixture-delivery", "text": "Channel fixture"}

        def request(fields, *, route=channel_path):
            body = json.dumps(fields).encode()
            return _post(port, route, body, _headers(SECRET, time.time(), body))

        legacy = b'{"text":"legacy fixture"}'
        status, verified = _post(port, channel_path, legacy, _headers(SECRET, time.time(), legacy))
        assert status == 200 and verified["code"] == CI.UNAVAILABLE_CODE
        assert IG.records(cfg)["count"] == 0

        status, refused = request({**envelope, "sender": "outside-policy"})
        assert status == 403 and refused["code"] == IG.DM_DENIED_CODE
        status, refused = request(envelope, route="/channels/discord")
        assert status == 400 and refused["code"] == IG.BAD_INPUT_CODE
        assert IG.records(cfg)["count"] == 0

        body = json.dumps(envelope).encode()
        headers = _headers(SECRET, time.time(), body)
        headers["X-Qubit-Sender"] = "unsigned-header"
        with ThreadPoolExecutor(max_workers=2) as workers:
            results = list(workers.map(lambda _: _post(port, channel_path, body, headers), range(2)))
        assert sorted(status for status, _ in results) == [200, 409]
        replies = dict(results)
        assert replies[200]["state"] == "DELIVERED"
        assert replies[409]["code"] == CI.REPLAY_CODE
        rows = IG.records(cfg, channel="telegram")["messages"]
        assert len(rows) == 1 and rows[0]["sender"] == "fixture-sender"
        assert rows[0]["message_id"] == "http-fixture-delivery"
        assert rows[0]["text_preview"] == "Channel fixture"

        status, refused = request({**envelope, "delivery_id": "malformed-fixture",
                                   "buttons": [None]})
        assert status == 400 and refused["code"] == IG.BAD_ATTACHMENT_CODE

        broken_receipt = tmp_path / "receipt-is-a-directory"
        broken_receipt.mkdir()
        monkeypatch.setattr(IG, "_receipt_path", lambda cfg: broken_receipt)
        status, refused = request({**envelope, "delivery_id": "unwritable-fixture"})
        assert status == 503 and refused["code"] == IG.RECEIPT_UNAVAILABLE_CODE
    finally:
        ui.stop()

def test_receipt_pruning_keeps_concurrent_appends(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    from voicebridge import webhooks

    cfg = _cfg(tmp_path, monkeypatch)
    monkeypatch.setattr(webhooks, "MAX_LOG_LINES", 40)
    for index in range(40):
        webhooks._receipt(cfg, "fixture", "FAILED", f"old-{index}")

    def append(index):
        webhooks._receipt(cfg, "fixture", "FAILED", f"new-{index}")

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(append, range(40)))

    path = cfg.state_dir() / webhooks.LOG_NAME
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 40
    assert {row["detail"] for row in rows} == {f"new-{index}" for index in range(40)}


def test_receipt_log_recovers_after_a_torn_record(tmp_path, monkeypatch):
    from voicebridge import webhooks

    cfg = _cfg(tmp_path, monkeypatch)
    monkeypatch.setattr(webhooks, "MAX_LOG_LINES", 3)
    webhooks._receipt(cfg, "fixture", "FAILED", "first")
    path = cfg.state_dir() / webhooks.LOG_NAME
    with path.open("ab") as log:
        log.write(b'{"detail":"\xff')

    webhooks._receipt(cfg, "fixture", "FAILED", "second")
    rows = webhooks.deliveries(cfg, "fixture")["deliveries"]
    assert [row["detail"] for row in rows] == ["first", "second"]

    webhooks._receipt(cfg, "fixture", "FAILED", "third")
    rows = webhooks.deliveries(cfg, "fixture")["deliveries"]
    assert [row["detail"] for row in rows] == ["second", "third"]

def test_receipt_tail_handles_an_oversized_log(tmp_path, monkeypatch):
    from voicebridge import webhooks

    cfg = _cfg(tmp_path, monkeypatch)
    monkeypatch.setattr(webhooks, "MAX_LOG_LINES", 3)
    path = cfg.state_dir() / webhooks.LOG_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    records = [
        {"subscription": "fixture", "detail": detail}
        for detail in ("old", "first", "second")
    ]
    with path.open("wb") as log:
        log.seek(64 * 1024 * 1024)
        log.write(b"\n")
        for record in records:
            log.write((json.dumps(record) + "\n").encode("utf-8"))

    def reject_full_read(self):
        raise AssertionError(f"unexpected whole-file read for {self.name}")

    monkeypatch.setattr(Path, "read_bytes", reject_full_read)
    rows = webhooks.deliveries(cfg, "fixture")["deliveries"]
    assert rows == records

    webhooks._receipt(cfg, "fixture", "FAILED", "third")
    rows = webhooks.deliveries(cfg, "fixture")["deliveries"]
    assert [row["detail"] for row in rows] == ["first", "second", "third"]
    assert path.stat().st_size < 4096


def test_unreadable_history_refuses_retry_without_staging_approval(tmp_path, monkeypatch):
    from voicebridge import dashboard_ops, qubit_compat, webhooks

    cfg = _cfg(tmp_path, monkeypatch)
    webhooks.add(cfg, "fixture", "http://127.0.0.1:9999/hook", ["test"],
                 "env:WH_INGRESS_SECRET", confirmed=True)
    route = "/api/webhooks/fixture"
    status, empty = qubit_compat.dispatch(cfg, "GET", route + "/deliveries", {}, {})
    assert status == 200 and empty["deliveries"] == []
    status, missing = qubit_compat.dispatch(cfg, "POST", route + "/retry", {}, {})
    assert status == 404 and missing["code"] == "WEBHOOK_NOT_FOUND"

    (cfg.state_dir() / webhooks.LOG_NAME).mkdir(parents=True)
    for method, suffix in (("GET", "/deliveries"), ("POST", "/retry")):
        status, response = qubit_compat.dispatch(cfg, method, route + suffix, {}, {})
        assert status == 503 and response["code"] == "WEBHOOK_HISTORY_UNAVAILABLE", response
        assert str(cfg.state_dir()) not in response["detail"]
    assert dashboard_ops._journal(cfg).pending() == []
