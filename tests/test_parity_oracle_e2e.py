"""Focused hermetic tests for ``scripts/parity_oracle_e2e.py``.

The reference-dashboard oracle harness must be read-only, loopback-only, and
honest when the local ``:9119`` oracle is unavailable.  These tests use fake
clients only: no network, no browser, no live service, no ``~/.hermes`` access.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

import parity_oracle_e2e as O  # noqa: E402


class FakeClient:
    def __init__(self, responses: Dict[str, O.Response], *,
                 base: str = "http://127.0.0.1:8890",
                 token: str = "") -> None:
        self.responses = responses
        self.base = base
        self.token = token
        self.calls = []

    def get(self, path: str, timeout: float | None = None) -> O.Response:
        self.calls.append(("GET", path))
        value = self.responses.get(path)
        if callable(value):
            value = value(path)
        if value is None:
            return O.Response(404, {"ok": False, "code": "NOT_FOUND"},
                              '{"ok":false,"code":"NOT_FOUND"}',
                              "application/json")
        return value


def _json(status: int, body: Any) -> O.Response:
    import json

    return O.Response(status, body, json.dumps(body), "application/json",
                      "", "http://127.0.0.1/")


def _html(status: int = 200, text: str = "<!doctype html><html></html>"
          ) -> O.Response:
    return O.Response(status, None, text, "text/html", "",
                      "http://127.0.0.1/")


# --------------------------------------------------------------- target safety
def test_reference_allows_9119_but_qubit_refuses_it():
    assert O.validate_reference_base(
        "http://127.0.0.1:9119/?profile=default") == "http://127.0.0.1:9119"
    with pytest.raises(O.TargetRefused):
        O.validate_qubit_base("http://127.0.0.1:9119")


@pytest.mark.parametrize("bad", [
    "http://10.0.0.5:9119/",
    "https://example.com/",
    "file:///etc/passwd",
    "http://127.0.0.1.evil.test:9119/",
])
def test_non_loopback_or_bad_scheme_is_refused(bad):
    with pytest.raises(O.TargetRefused):
        O.validate_reference_base(bad)
    with pytest.raises(O.TargetRefused):
        O.validate_qubit_base(bad)


def test_http_client_headers_are_read_only_and_role_scoped():
    ref = O.HttpClient("http://127.0.0.1:9119/", role="reference",
                       token="ref-secret")
    q = O.HttpClient("http://127.0.0.1:8890/", role="qubit",
                     token="q-secret")
    assert ref.headers()["Authorization"] == "Bearer ref-secret"
    assert "X-Qubit-Session-Token" not in ref.headers()
    assert q.headers()["X-Qubit-Session-Token"] == "q-secret"
    assert "Authorization" not in q.headers()
    assert not hasattr(ref, "post") and not hasattr(q, "post")


# -------------------------------------------------------------- classification
def test_classify_probe_branches():
    assert O.classify_probe("api", _json(200, {"ok": True}),
                            _json(200, {"ok": True})) == "PARITY"
    assert O.classify_probe("page", _html(), _html()) == "PARITY"
    assert O.classify_probe("api", _json(200, {"ok": True}),
                            _json(404, {"code": "NOT_FOUND"})) == "MISSING"
    assert O.classify_probe("api", _json(200, {"ok": True}),
                            _json(403, {"code": "SECRET_NEVER_SERVED"})) == "GATED"
    assert O.classify_probe("api", _json(200, {"ok": True}),
                            _html(200)) == "DIVERGED"
    assert O.classify_probe("api", _json(404, {}),
                            _json(200, {"ok": True})) == "QUBIT_ONLY"
    assert O.classify_probe("api", _json(404, {}),
                            _json(404, {})) == "REFERENCE_NOT_OK"
    assert O.classify_probe("api", O.Response(-1, error="refused"),
                            _json(200, {})) == "REFERENCE_UNREACHABLE"
    assert O.classify_probe("api", _json(200, {}),
                            O.Response(-1, error="refused")) == "MISSING"


# --------------------------------------------------------- unavailable oracle
def test_unreachable_oracle_is_blocked_without_fabricated_probes():
    ref = FakeClient({}, base="http://127.0.0.1:9119")
    ref.responses = {
        "/api/health": O.Response(-1, error="connection refused"),
        "/?profile=default": O.Response(-1, error="connection refused"),
    }
    qubit = FakeClient({
        "/api/health": _json(200, {"ok": True}),
        "/agent/api/health": _json(200, {"ok": True}),
    })
    report = O.run_oracle(reference_client=ref, qubit_client=qubit,
                          qubit_token="q")
    assert report["oracle"]["reachable"] is False
    assert report["oracle"]["code"] == "ORACLE_UNAVAILABLE"
    assert report["summary"]["verdict"] == "BLOCKED"
    assert report["probes"] == []
    assert report["blockers"]
    assert any("curl" in cmd for cmd in report["next_commands"])
    assert O.exit_code(report) == O.EXIT_BLOCKED
    assert "VERIFIED" not in O.dumps(report)


def test_oracle_blocked_report_is_deterministic():
    ref = FakeClient({"/api/health": O.Response(-1, error="connection refused"),
                      "/?profile=default":
                          O.Response(-1, error="connection refused")})
    qubit = FakeClient({"/api/health": _json(200, {"ok": True}),
                        "/agent/api/health": _json(200, {"ok": True})})
    first = O.run_oracle(reference_client=ref, qubit_client=qubit,
                         qubit_token="q")
    second = O.run_oracle(reference_client=ref, qubit_client=qubit,
                          qubit_token="q")
    assert O.dumps(first) == O.dumps(second)


# ------------------------------------------------------- live comparison shape
def test_comparison_reports_parity_gaps_gates_and_determinism():
    ref = FakeClient({
        "/api/health": _json(200, {"ok": True}),
        "/api/status": _json(200, {"ok": True, "state": "OK"}),
        "/api/missing": _json(200, {"ok": True}),
        "/api/gated": _json(200, {"ok": True}),
        "/api/diverged": _json(200, {"ok": True}),
        "/api/only": _json(404, {"code": "NOT_FOUND"}),
        "/api/refonly": _json(404, {"code": "NOT_FOUND"}),
    }, base="http://127.0.0.1:9119")
    qubit = FakeClient({
        "/api/health": _json(200, {"ok": True}),
        "/agent/api/health": _json(200, {"ok": True}),
        "/agent/api/status": _json(200, {"ok": True, "state": "OK"}),
        "/agent/api/missing": _json(404, {"code": "NOT_FOUND"}),
        "/agent/api/gated": _json(403, {"code": "SECRET_NEVER_SERVED"}),
        "/agent/api/diverged": _html(200),
        "/agent/api/only": _json(200, {"ok": True}),
        "/agent/api/refonly": _json(404, {"code": "NOT_FOUND"}),
    })
    probes = [
        ("/api/status", "api"),
        ("/api/missing", "api"),
        ("/api/gated", "api"),
        ("/api/diverged", "api"),
        ("/api/only", "api"),
        ("/api/refonly", "api"),
    ]
    report = O.run_oracle(reference_client=ref, qubit_client=qubit,
                          qubit_token="q-secret", probes=probes,
                          scrape_qubit_token=False)
    assert report["read_only"] is True
    assert report["summary"]["verdict"] == "GAPS"
    assert report["summary"]["counts"] == {
        "PARITY": 1, "MISSING": 1, "GATED": 1, "DIVERGED": 1,
        "REFERENCE_NOT_OK": 1, "QUBIT_ONLY": 1, "REFERENCE_UNREACHABLE": 0,
    }
    assert report["summary"]["missing_ids"] == ["GET /api/missing"]
    assert report["summary"]["gated_ids"] == ["GET /api/gated"]
    assert report["summary"]["diverged_ids"] == ["GET /api/diverged"]
    assert O.exit_code(report) == O.EXIT_GAPS
    # Every request is GET; Qubit API probes use the /agent authority prefix.
    methods = {m for c in (ref.calls + qubit.calls) for m, _ in [c]}
    assert methods == {"GET"}
    paths = {path for _, path in qubit.calls}
    assert "/agent/api/status" in paths
    # Tokens never leak into the report.
    assert "q-secret" not in O.dumps(report)
    assert "ref-secret" not in O.dumps(report)
    again = O.run_oracle(reference_client=ref, qubit_client=qubit,
                         qubit_token="q-secret", probes=probes,
                         scrape_qubit_token=False)
    assert O.dumps(report) == O.dumps(again)


def test_all_parity_probes_produce_match_verdict():
    ref = FakeClient({
        "/api/health": _json(200, {"ok": True}),
        "/api/status": _json(200, {"ok": True}),
        "/sessions": _html(),
    }, base="http://127.0.0.1:9119")
    qubit = FakeClient({
        "/api/health": _json(200, {"ok": True}),
        "/agent/api/health": _json(200, {"ok": True}),
        "/agent/api/status": _json(200, {"ok": True}),
        "/sessions": _html(),
    })
    report = O.run_oracle(
        reference_client=ref, qubit_client=qubit, qubit_token="q",
        probes=[("/api/status", "api"), ("/sessions", "page")],
        scrape_qubit_token=False)
    assert report["summary"]["verdict"] == "PROBES_MATCH"
    assert O.exit_code(report) == O.EXIT_OK
    assert "VERIFIED" not in O.dumps(report)


# ------------------------------------------------------------------- inventory
def test_inventory_adds_only_reference_get_routes(tmp_path):
    import json

    inv = tmp_path / "parity_inventory.json"
    inv.write_text(json.dumps({"rows": [
        {"surface": "route", "side": "reference", "method": "GET",
         "id": "GET /api/items/{item_id}"},
        {"surface": "route", "side": "reference", "method": "POST",
         "id": "POST /api/items"},
        {"surface": "route", "side": "qubit", "method": "GET",
         "id": "GET /api/ignored"},
    ]}), encoding="utf-8")
    probes = O.build_probes(inv)
    inventory_paths = [p["path"] for p in probes if p["source"] == "inventory"]
    assert inventory_paths == ["/api/items/oracle-probe-missing"]
    assert all(p["kind"] != "api" or p["path"] not in ("/api/items", "/api/ignored")
               for p in probes)


def test_qubit_path_mapping_prefixes_api_only():
    assert O.qubit_path_for("/api/status", "api") == "/agent/api/status"
    assert O.qubit_path_for("/sessions", "page") == "/sessions"
    assert O.qubit_path_for("/webhooks/ingest", "api") == "/webhooks/ingest"


def test_inventory_brand_rename_uses_canonical_qubit_path(tmp_path):
    import json

    inv = tmp_path / "parity_inventory.json"
    inv.write_text(json.dumps({"rows": [
        {"surface": "route", "side": "reference", "method": "GET",
         "id": "GET /api/hermes/update/check",
         "qubit_route_path": "/api/qubit/update/check"},
        {"surface": "route", "side": "reference", "method": "GET",
         "id": "GET /api/hermes/update/receipt",
         "qubit_route_path": "/api/qubit/update/receipt"},
    ]}), encoding="utf-8")
    probes = O.build_probes(inv)
    by_path = {p["path"]: p for p in probes if p["source"] == "inventory"}
    assert by_path["/api/hermes/update/check"]["qubit_path"] ==         "/api/qubit/update/check"
    assert by_path["/api/hermes/update/check"]["kind"] == "api"

    ref = FakeClient({
        "/api/health": _json(200, {"ok": True}),
        "/api/hermes/update/check": _json(200, {"ok": True}),
        "/api/hermes/update/receipt": _json(200, {"ok": True}),
    }, base="http://127.0.0.1:9119")
    qubit = FakeClient({
        "/api/health": _json(200, {"ok": True}),
        "/agent/api/health": _json(200, {"ok": True}),
        "/agent/api/qubit/update/check": _json(200, {"ok": True}),
        "/agent/api/qubit/update/receipt": _json(200, {"ok": True}),
    })
    report = O.run_oracle(
        reference_client=ref, qubit_client=qubit, qubit_token="q",
        probes=[by_path["/api/hermes/update/check"],
                by_path["/api/hermes/update/receipt"]],
        scrape_qubit_token=False)
    assert report["summary"]["verdict"] == "PROBES_MATCH"
    assert {p for _, p in qubit.calls} >= {
        "/agent/api/qubit/update/check",
        "/agent/api/qubit/update/receipt",
    }
    assert {p for _, p in ref.calls} >= {
        "/api/hermes/update/check",
        "/api/hermes/update/receipt",
    }
