"""Focused hermetic tests for ``scripts/voice_commandability_e2e.py``.

The live verifier must be read-only, loopback-only, honest on auth failure,
and must catch blank/unverified voice-edit examples and unresolved voice
intents without touching audio hardware, config, or live state. Fake clients
only: no network, no browser, no live service.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from typing import Any, Dict

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import parity_oracle_e2e as ORACLE  # noqa: E402
import voice_commandability_e2e as V  # noqa: E402


class FakeClient:
    def __init__(self, responses: Dict[str, Any], *,
                 base: str = "http://127.0.0.1:8890",
                 token: str = "") -> None:
        self.responses = responses
        self.base = base
        self.token = token
        self.calls = []

    def get(self, path: str, timeout: float | None = None) -> ORACLE.Response:
        self.calls.append(("GET", path))
        value = self.responses.get(path)
        if callable(value):
            value = value(path)
        if value is None:
            return ORACLE.Response(404, {"ok": False, "code": "NOT_FOUND"},
                                   '{"ok":false,"code":"NOT_FOUND"}',
                                   "application/json", "", self.base + path)
        return value


def _json(status: int, body: Any) -> ORACLE.Response:
    return ORACLE.Response(status, body, json.dumps(body),
                           "application/json", "", "http://127.0.0.1/")


def _html(text: str) -> ORACLE.Response:
    return ORACLE.Response(200, None, text, "text/html", "",
                           "http://127.0.0.1/chat")


def _rows() -> list[Dict[str, Any]]:
    from voicebridge import dashboard_ops as OPS

    by_id = {row["id"]: row for row in OPS.catalog()}
    return [copy.deepcopy(by_id[op_id]) for op_id in (
        "status", "guard_file_patch", "export_state")]


def _voice_edit_payload() -> Dict[str, Any]:
    return {
        "ok": True,
        "groups": [
            {"id": "local", "items": [
                {"name": "open_website", "examples": [
                    {"text": "open youtube", "verified": True}]},
            ]},
            {"id": "skills", "items": [
                {"name": "time", "examples": [
                    {"text": "what time is it", "verified": True}]},
            ]},
        ],
        "custom_commands": [],
        "custom_actions": ["open_website", "play_youtube",
                           "open_app", "open_document"],
    }


def _pass_responses(rows=None):
    rows = rows if rows is not None else _rows()
    return {
        "/agent/api/health": _json(200, {"ok": True}),
        "/agent/api/ops": _json(200, {"ok": True, "count": len(rows),
                                      "ops": rows}),
        "/agent/api/voice-edit/commands": _json(
            200, _voice_edit_payload()),
    }


# --------------------------------------------------------------- target safety
@pytest.mark.parametrize("bad", [
    "http://10.0.0.5:8890/",
    "https://example.com/",
    "http://127.0.0.1:9119/",
    "file:///etc/passwd",
])
def test_non_loopback_or_reference_target_is_refused(bad):
    with pytest.raises(ORACLE.TargetRefused):
        V.run_check(qubit_base=bad, scrape_qubit_token=False)


def test_read_only_get_only_and_token_never_recorded():
    rows = _rows()
    client = FakeClient(_pass_responses(rows), token="q-secret")
    report = V.run_check(qubit_base="http://127.0.0.1:8890",
                         client=client, scrape_qubit_token=False,
                         local_rows=rows)
    assert report["summary"]["verdict"] == "PASS"
    assert report["read_only"] is True
    assert report["target_policy"]["http_methods_allowed"] == ["GET"]
    assert report["target_policy"]["no_audio_hardware_or_models"] is True
    assert {method for method, _ in client.calls} == {"GET"}
    assert "q-secret" not in V.dumps(report)
    assert "VERIFIED" not in V.dumps(report)


def test_pass_classifies_real_guard_and_non_voice_guard():
    rows = _rows()
    client = FakeClient(_pass_responses(rows), token="q-secret")
    report = V.run_check(qubit_base="http://127.0.0.1:8890",
                         client=client, scrape_qubit_token=False,
                         local_rows=rows)
    voice = report["checks"]["ops_voice"]["voice_ops"]
    assert voice["total"] == 2
    assert voice["real"] == 1 and voice["guard"] == 1
    assert voice["unresolved"] == 0
    non_voice = report["checks"]["ops_voice"]["non_voice_ops"]
    assert non_voice["total"] == 1
    assert non_voice["missing_guard_ids"] == []
    assert report["checks"]["voice_edit_catalog"]["blank_ids"] == []
    assert report["checks"]["voice_edit_catalog"]["unverified_ids"] == []
    assert report["summary"]["ops_catalog_match"] is True


def test_scrapes_chat_token_for_authenticated_get():
    rows = _rows()
    responses = _pass_responses(rows)
    responses["/chat"] = _html(
        '<script>window.__QUBIT_SESSION_TOKEN__="scraped-token";</script>')
    client = FakeClient(responses, token="")
    report = V.run_check(qubit_base="http://127.0.0.1:8890", client=client,
                         local_rows=rows)
    assert report["summary"]["verdict"] == "PASS"
    assert report["auth"]["qubit_token_available"] is True
    assert client.token == "scraped-token"
    assert "scraped-token" not in V.dumps(report)


# -------------------------------------------------------------------- blocking
def test_unreachable_qubit_is_blocked_without_fabricated_pass():
    client = FakeClient({
        "/agent/api/health": ORACLE.Response(-1, error="connection refused"),
    })
    report = V.run_check(qubit_base="http://127.0.0.1:8890", client=client,
                         scrape_qubit_token=False)
    assert report["summary"]["verdict"] == "BLOCKED"
    assert report["qubit"]["code"] == "QUBIT_UNAVAILABLE"
    assert report["checks"] == {}
    assert V.exit_code(report) == V.EXIT_BLOCKED
    assert "VERIFIED" not in V.dumps(report)


def test_missing_session_token_is_blocked():
    client = FakeClient({
        "/agent/api/health": _json(200, {"ok": True}),
        "/chat": _html("<html>no token here</html>"),
    }, token="")
    report = V.run_check(qubit_base="http://127.0.0.1:8890", client=client,
                         scrape_qubit_token=True)
    assert report["summary"]["verdict"] == "BLOCKED"
    assert report["qubit"]["code"] == "QUBIT_AUTH_UNAVAILABLE"
    assert V.exit_code(report) == V.EXIT_BLOCKED


# ----------------------------------------------------------------------- gaps
def test_unresolved_voice_intent_and_blank_examples_are_gaps():
    rows = _rows()
    fake_voice = {
        "id": "not_a_real_registry_op",
        "tier": "registry",
        "interfaces": ["cli", "dashboard", "voice"],
        "interface_reason": "",
        "voice_guard": "",
        "parity": [],
    }
    rows.append(fake_voice)
    responses = _pass_responses(rows)
    payload = _voice_edit_payload()
    payload["groups"][0]["items"][0]["examples"] = [
        {"text": "", "verified": False},
        {"text": "open youtube", "verified": False},
    ]
    responses["/agent/api/voice-edit/commands"] = _json(200, payload)
    client = FakeClient(responses, token="q-secret")
    report = V.run_check(qubit_base="http://127.0.0.1:8890", client=client,
                         scrape_qubit_token=False, local_rows=rows)
    assert report["summary"]["verdict"] == "GAPS"
    blockers = "\n".join(report["blockers"])
    assert "VOICE_INTENT_UNRESOLVED" in blockers
    assert "VOICE_EDIT_BLANK_EXAMPLES" in blockers
    assert "VOICE_EDIT_UNVERIFIED_EXAMPLES" in blockers
    assert V.exit_code(report) == V.EXIT_GAPS


def test_catalog_drift_and_missing_reason_are_gaps():
    rows = _rows()
    live = copy.deepcopy(rows[:-1])
    live[0]["interfaces"] = ["cli", "dashboard"]
    live[0]["interface_reason"] = ""
    responses = _pass_responses(live)
    client = FakeClient(responses, token="q-secret")
    report = V.run_check(qubit_base="http://127.0.0.1:8890", client=client,
                         scrape_qubit_token=False, local_rows=rows)
    assert report["summary"]["verdict"] == "GAPS"
    blockers = "\n".join(report["blockers"])
    assert "OPS_CATALOG_MISSING_IN_LIVE" in blockers
    assert "OPS_CATALOG_FIELD_MISMATCH" in blockers
    assert "VOICE_INTERFACE_REASON_MISSING" in blockers


def test_report_is_deterministic():
    rows = _rows()
    first = V.dumps(V.run_check(
        qubit_base="http://127.0.0.1:8890",
        client=FakeClient(_pass_responses(rows), token="q-secret"),
        scrape_qubit_token=False, local_rows=rows))
    second = V.dumps(V.run_check(
        qubit_base="http://127.0.0.1:8890",
        client=FakeClient(_pass_responses(rows), token="q-secret"),
        scrape_qubit_token=False, local_rows=rows))
    assert first == second
