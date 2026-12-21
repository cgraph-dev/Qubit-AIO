"""Focused tests for ``scripts/hermes_latest_parity_e2e.py``.

Hermetic unit tests use an in-process fake HTTP client with baseline (pre-fix)
and closed (post-fix) response sets; no network, browser, or live service is
required. A single opt-in ``live`` test drives the safe read-only verifier
against ``:8890`` when ``QUBIT_LIVE_PARITY_E2E=1`` is set.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

import hermes_latest_parity_e2e as V  # noqa: E402


# ---------------------------------------------------------------------------
# Fake transport
# ---------------------------------------------------------------------------
class FakeClient:
    def __init__(self, *, chat_html: str, pages: Optional[Dict[str, str]] = None,
                 assets: Optional[Dict[str, str]] = None,
                 routes: Optional[List[Any]] = None,
                 openapi: Optional[Dict[str, Any]] = None):
        self.base = "http://127.0.0.1:8890"
        self.chat_html = chat_html
        self.pages = pages or {}
        self.assets = assets or {"/assets/app.js": "console.log('qubit');"}
        self.routes: List[Any] = routes or []
        self.openapi = openapi or {"paths": {}}
        self.calls: List[Dict[str, Any]] = []

    def fetch(self, path: str, timeout: Optional[float] = None) -> V.Response:
        clean = path.split("?", 1)[0]
        self.calls.append({"fetch": clean})
        if clean == "/chat":
            return V.Response(200, None, self.chat_html, self.base + clean)
        if clean in self.pages:
            return V.Response(200, None, self.pages[clean], self.base + clean)
        if clean in self.assets:
            return V.Response(200, None, self.assets[clean], self.base + clean)
        if clean == "/agent/openapi.json":
            return V.Response(200, self.openapi, json.dumps(self.openapi),
                              self.base + clean)
        return V.Response(404, None, "not found", self.base + clean)

    def api(self, method: str, path: str, query=None, body=None,
            timeout=None) -> V.Response:
        self.calls.append({"api": method, "path": path,
                           "query": query, "body": body})
        if path == "/openapi.json":
            return V.Response(200, self.openapi, json.dumps(self.openapi),
                              self.base + "/agent" + path)
        for route in self.routes:
            rmethod, pattern, status, data, text = route
            if rmethod != method:
                continue
            if re.fullmatch(pattern, path):
                payload = data
                if isinstance(payload, dict) and "detail" not in payload \
                        and status == 404 and payload.get("code") == "NOT_FOUND" \
                        and not text:
                    payload = {**payload,
                               "detail": f"no compat route for {method} {path}"}
                body_text = text if text is not None else json.dumps(payload)
                return V.Response(status, payload, body_text,
                                  self.base + "/agent" + path)
        return V.Response(
            404,
            {"ok": False, "code": "NOT_FOUND",
             "detail": f"no compat route for {method} {path}"},
            "", self.base + "/agent" + path)


def _add(routes, method, pattern, status=200, data=None, text=None):
    routes.append((method, pattern, status, data, text))


def _openapi(paths: List[tuple]) -> Dict[str, Any]:
    doc: Dict[str, Any] = {"openapi": "3.0.3", "paths": {}}
    for method, path, gated in paths:
        entry = {"summary": path,
                 "description": f"Qubit operation [{ 'gated' if gated else 'implemented' }]",
                 "deprecated": bool(gated), "responses": {"200": {"description": "OK"}}}
        doc["paths"].setdefault(path, {})[method.lower()] = entry
    return doc


def _gate_paths() -> List[tuple]:
    paths: List[tuple] = []
    for method, path, _pin in V.GROUP_ROUTES["BE-GATES-33"]:
        if method == "WEBSOCKET":
            continue
        paths.append((method, path, True))
    # De-duplicate.
    return sorted(set(paths))


def _base_routes(*, closed: bool = False) -> List[Any]:
    routes: List[Any] = []

    def ok(method: str, pattern: str, data=None):
        _add(routes, method, pattern, 200,
             data if data is not None else {"ok": True})

    def err(method: str, pattern: str, status: int, code: str, detail: str = ""):
        _add(routes, method, pattern, status,
             {"ok": False, "code": code, "detail": detail or code})

    ok("GET", r"/api/status", {"ok": True, "overall": "ok", "gateway_platforms": {}})
    ok("GET", r"/api/sessions", {"sessions": []})
    ok("GET", r"/api/files", {"entries": []})
    ok("GET", r"/api/logs", {"ok": True, "lines": []})
    ok("GET", r"/api/cron/jobs", [])
    ok("GET", r"/api/skills", [])
    ok("GET", r"/api/dashboard/plugins", [])
    ok("GET", r"/api/mcp/servers", {"servers": []})
    ok("GET", r"/api/messaging/platforms", {"ok": True, "platforms": []})
    ok("GET", r"/api/webhooks", {"ok": True, "subscriptions": []})
    ok("GET", r"/api/pairing", {"ok": True})
    ok("GET", r"/api/profiles", {"ok": True, "profiles": []})
    ok("GET", r"/api/config", {"ok": True})
    ok("GET", r"/api/env", {"ok": True})
    ok("GET", r"/api/system/stats", {"ok": True})
    ok("GET", r"/api/memory", {"ok": True})
    ok("GET", r"/api/model/moa", {
        "ok": True, "read_only": True,
        "detail": "Read-only here — edit with `qubit moa configure` or moa.presets"})
    ok("GET", r"/api/gateway", {"ok": True, "state": "OK"})
    ok("GET", r"/api/analytics", {"ok": True})
    ok("GET", r"/api/analytics/usage", {"ok": True})
    ok("GET", r"/api/analytics/models", {"ok": True})
    ok("GET", r"/api/shared-metrics/consent",
       {"ok": True, "decided": False, "managed": False})
    ok("GET", r"/api/qubit/update/check", {
        "ok": True, "state": "OK" if closed else "DEGRADED",
        "remote_branch_found": True if closed else False,
        "detail": "" if closed else "origin/production has no head"})
    ok("GET", r"/api/qubit/update/receipt", {"ok": True})
    _add(routes, "GET", r"/api/hermes/update/check", 404,
         {"ok": False, "code": "NOT_FOUND",
          "detail": "no compat route for GET /api/hermes/update/check"})
    for path in ("/api/files/read", "/api/files/download",
                 "/api/files/stream", "/api/fs/download"):
        ok("GET", re.escape(path),
           {"ok": True, "data_url": "data:text/plain;base64,UkVBRE1F",
            "content_base64": "UkVBRE1F"})
    # Policy gates (present in both baseline and closed).
    err("GET", r"/api/console", 403, "PTY_NO_SHELL", "no shell")
    err("GET", r"/api/ops/backup/download", 403, "BACKUP_PASSPHRASE",
        "encrypted")
    err("POST", r"/api/ops/import-upload", 403, "IMPORT_REVIEW_REQUIRED",
        "review required")
    err("GET", r"/api/config/raw", 403, "SECRET_NEVER_SERVED", "never served")
    err("GET", r"/api/env/reveal", 403, "SECRET_NEVER_SERVED", "never served")
    err("POST", r"/api/env/reveal", 403, "SECRET_NEVER_SERVED", "never served")
    err("GET", r"/api/credentials/pool", 403, "SECRET_NEVER_SERVED", "never")
    err("GET", r"/api/git/gh-auth", 403, "GH_AUTH_OPERATOR", "operator")
    err("GET", r"/api/media", 403, "MEDIA_NOT_SERVED", "not served")
    err("GET", r"/api/audio/elevenlabs/voices", 403, "PROVIDER_EXTERNAL",
        "provider")
    err("POST", r"/api/audio/tts-lease", 403, "AUDIO_LEASE_DESKTOP", "lease")
    err("POST", r"/api/audio/voice-live/session", 403,
        "VOICE_LIVE_VENDOR_DIRECT", "vendor")
    err("GET", r"/api/ssh/ownership", 403, "SSH_OWNERSHIP_OPERATOR", "operator")
    err("POST", r"/api/profiles/import", 403, "PROFILE_IMPORT_REVIEW", "review")
    err("POST", r"/api/cron/fire", 403, "CRON_FIRE_EXTERNAL", "external")
    err("GET", r"/api/ws", 403, "WS_SINGLE_PATH", "single path")
    err("GET", r"/api/pty", 403, "PTY_NO_SHELL", "no shell")
    err("POST", r"/api/ops/import", 400, "PortableError", "not found")
    err("GET", r"/api/skills/hub/updates", 403, "BLOCKED_REMOTE_SOURCE",
        "remote source blocked")
    err("POST", r"/api/dashboard/agent-plugins/update-all", 403,
        "BLOCKED_REMOTE_SOURCE", "remote source blocked")
    if closed:
        # Earlier gate route for hub/updates is shadowed by a concrete route
        # in the real compat table; fake first-match also needs the concrete
        # route ahead of the gate, so replace the gate entry.
        routes[:] = [r for r in routes
                     if not (r[0] == "GET"
                             and r[1] == r"/api/skills/hub/updates")]
        ok("GET", r"/api/skills/hub/updates", {"ok": True, "updates": []})
        ok_put = {"ok": True, "auto_update": False}
        ok("GET", r"/api/dashboard/plugins/auto-update", ok_put)
        ok("PUT", r"/api/dashboard/plugins/auto-update", ok_put)
        ok("GET", r"/api/messaging/platforms/signature", {"signature": "sig"})
        ok("GET", r"/api/messaging/relay",
           {"ok": True, "links": [], "managed_by": "local"})
        err("GET", r"/api/messaging/relay/link/__parity_probe_missing__",
            404, "RELAY_LINK_NOT_FOUND", "unknown link code")
        err("POST", r"/api/files/ticket", 400, "MALFORMED", "path required")
        err("POST", r"/api/fs/rename", 400, "MALFORMED", "source required")
        err("POST", r"/api/profiles/__parity_probe_missing__/export/download",
            404, "PROFILE_NOT_FOUND", "profile missing")
        err("PUT", r"/api/mcp/servers/__parity_probe_missing__/tools", 404,
            "MCP_NOT_FOUND", "server missing")
        err("GET", r"/api/cron/jobs/paused/__parity_probe_missing__", 404,
            "CRON_NOT_FOUND", "draft missing")
        err("POST", r"/api/cron/jobs/__parity_probe_missing__/cancel", 404,
            "CRON_NOT_FOUND", "job missing")
        err("GET", r"/api/sessions/__parity_probe_missing__/messages/1", 404,
            "SESSION_NOT_FOUND", "session missing")
        ok("GET", r"/api/config/issues", {"issues": []})
        ok("GET", r"/api/providers/oauth/qubit/accounts",
           {"ok": True, "accounts": []})
        ok("GET", r"/api/providers/oauth/nous/accounts",
           {"ok": True, "accounts": []})
        ok("GET", r"/api/providers/oauth/nous/handoff", {"ok": True})
        ok("GET", r"/api/gateway/migrate/backends/plan", {"ok": True})
        ok("GET", r"/api/gateway/migrate/backends/status", {"ok": True})
        err("POST", r"/api/gateway/migrate/backends/apply", 403,
            "GATEWAY_MIGRATE_OPERATOR_OWNED", "operator owned")
        err("POST", r"/api/gateway/migrate/backends/restore", 403,
            "GATEWAY_MIGRATE_OPERATOR_OWNED", "operator owned")
        ok("GET", r"/api/model/moa", {
            "ok": True, "read_only": False,
            "detail": "Live MoA presets", "presets": {}})
    return routes


def _openapi_paths(closed: bool) -> List[tuple]:
    paths = _gate_paths()
    paths += [
        ("GET", "/api/config/raw", True),
        ("PUT", "/api/config/raw", True),
        ("GET", "/api/ops/backup/download", True),
        ("POST", "/api/ops/import-upload", True),
        ("GET", "/api/shared-metrics/consent", False),
    ]
    if closed:
        paths += [
            ("PUT", "/api/shared-metrics/consent", False),
            ("PUT", "/api/skills/lock", False),
            ("PUT", "/api/mcp/servers/{name}/tools", False),
            ("POST", "/api/mcp/servers/{name}/tools", False),
            ("POST", "/api/profiles/{name}/export/download", False),
            ("POST", "/api/files/ticket", False),
            ("POST", "/api/fs/rename", False),
            ("GET", "/api/cron/jobs/paused/{draft_id}", False),
            ("POST", "/api/cron/jobs/paused/{draft_id}", False),
            ("POST", "/api/cron/jobs/{job_id}/cancel", False),
            ("POST", "/api/dashboard/agent-plugins/update-all", True),
            ("GET", "/api/sessions/{session_id}/messages/{message_id}", False),
            ("GET", "/api/messaging/platforms/signature", False),
            ("POST", "/api/messaging/catalog/{name}/install", False),
            ("GET", "/api/messaging/relay", False),
            ("GET", "/api/messaging/relay/link/{code}", False),
            ("GET", "/api/providers/oauth/nous/handoff", False),
            ("GET", "/api/providers/oauth/{provider_id}/accounts", False),
            ("PUT", "/api/dashboard/plugins/auto-update", False),
            ("GET", "/api/dashboard/plugins/auto-update", False),
            ("GET", "/api/gateway/migrate/backends/plan", False),
            ("GET", "/api/gateway/migrate/backends/status", False),
            ("GET", "/api/config/issues", False),
            ("GET", "/api/cloud/machines", False),
            ("POST", "/api/cloud/machines/refresh", False),
            ("GET", "/api/cloud/agents", False),
            ("POST", "/api/cloud/agents/{agent_id}/start", False),
            ("POST", "/api/cloud/agents/{agent_id}/connect", False),
            ("POST", "/api/cloud/agents/{agent_id}/token", False),
            ("POST", "/api/chat/file-upload", False),
            ("POST", "/api/chat/media-upload", False),
            ("GET", "/api/ops/backup/chunk", False),
            ("POST", "/api/ops/transfer/chunk", False),
            ("POST", "/api/ops/transfer/pack", False),
            ("POST", "/api/ops/transfer/pack/discard", False),
            ("GET", "/api/ops/transfer/profiles", False),
            ("POST", "/api/ops/transfer/profiles", False),
            ("GET", "/api/ops/transfer/profiles/status", False),
            ("POST", "/api/ops/transfer/profiles/undo", False),
            ("POST", "/api/ops/transfer/restore", False),
            ("GET", "/api/linear/issue", False),
            ("POST", "/api/fs/export-report", False),
            ("GET", "/api/fs/export-report/preflight", False),
            ("GET", "/webapp/launch", False),
            ("GET", "/webapp/window", False),
            ("POST", "/webapp/window-session", False),
            ("POST", "/api/webapp/window-ticket", False),
            ("POST", "/api/webapp/socket-ticket", False),
            ("POST", "/api/webapp/experiments/evaluate", False),
            ("POST", "/api/webapp-access/start", False),
            ("POST", "/api/webapp-access/stop", False),
            ("POST", "/api/webapp-access/restart", False),
            ("POST", "/api/messaging/relay/{platform}/link", False),
            ("DELETE", "/api/messaging/relay/{platform}/accounts/{platform_user_id}", False),
            ("POST", "/api/gateway/migrate/backends/apply", False),
            ("POST", "/api/gateway/migrate/backends/restore", False),
            ("GET", "/api/gateway-connections", False),
            ("POST", "/api/gateway-connections", False),
            ("POST", "/api/gateway-connections/last-used", False),
            ("POST", "/api/gateway-connections/launch-mode", False),
            ("DELETE", "/api/gateway-connections/{connection_id}", False),
            ("GET", "/api/gateway-connections/{connection_id}/oauth", False),
            ("DELETE", "/api/gateway-connections/{connection_id}/oauth", False),
            ("POST", "/api/gateway-connections/{connection_id}/oauth/start", False),
            ("POST", "/api/gateway-connections/{connection_id}/oauth/complete", False),
            ("POST", "/api/gateway-connections/{connection_id}/primary", False),
            ("GET", "/api/gateway-connections/{connection_id}/ssh", False),
            ("POST", "/api/gateway-connections/{connection_id}/ssh", False),
            ("DELETE", "/api/gateway-connections/{connection_id}/ssh", False),
            ("POST", "/api/gateway-connections/{connection_id}/test", False),
        ]
    return sorted(set(paths))


def _make_client(*, closed: bool = False, token: str = "test-token",
                 markers: bool = False, chat_token: bool = True) -> FakeClient:
    token_script = (f'<script>window.__QUBIT_SESSION_TOKEN__="{token}";</script>'
                    if chat_token else "")
    chat_html = (f'<html><body><div id="root"></div>'
                 f'<script src="/assets/app.js"></script>{token_script}</body></html>')
    asset = "console.log('qubit');\n"
    if markers:
        asset += "\n".join([
            "learnSeed LearnNavigationState useLearnHandoff",
            "chunkLoadReloadedFrom Unable to preload CSS",
            "TOUCH_SCROLL_PX_PER_LINE installTerminalTouchScroll",
            "SGR_MOUSE pty-mouse-report /^\\x1b\\[<(\\d+);(\\d+);(\\d+)([Mm])$/",
            "chat-panel-collapsed readChatPanelCollapsed",
            "Update all installedHubEntry actionLog Installed",
            "allowlist-input AllowlistInput Enter an ID",
            "AvailablePlatforms RelayLinkPanel usePlatformsSignaturePoll "
            "/api/messaging/relay /api/messaging/platforms/signature",
            "auto-update autoUpdate updateAll Update all",
            "shared-metrics-consent-banner",
            "saveMoa /api/model/moa Configure Mixture of Agents MoA presets",
            "webhook-signature SignatureField GitLab Generic (timestamped)",
            "unfinished-delete UnfinishedDeletes ProfileCreationReceipt "
            "ProfilesNotices",
        ])
    pages = {p: f'<html><div id="root">ok {p}</div><script src="/assets/app.js"></script></html>'
             for p in V.ALL_PAGES if p != "/chat"}
    return FakeClient(
        chat_html=chat_html, pages=pages, assets={"/assets/app.js": asset},
        routes=_base_routes(closed=closed),
        openapi=_openapi(_openapi_paths(closed)),
    )


def _by_id(report: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return {c["id"]: c for c in report["checks"]}


# ---------------------------------------------------------------------------
# Pure: safety / helpers
# ---------------------------------------------------------------------------
def test_validate_target_refuses_reference_and_non_loopback():
    assert V.validate_target("http://127.0.0.1:8890") == "http://127.0.0.1:8890"
    for bad in ("http://127.0.0.1:9119", "http://localhost:9119",
                "http://example.com:8890", "ftp://127.0.0.1:8890"):
        with pytest.raises(V.TargetRefused):
            V.validate_target(bad)


def test_token_scrape_present_and_missing_gracefully():
    client = _make_client()
    token, detail = V.scrape_session_token(client)
    assert token == "test-token"
    assert "window.__QUBIT_SESSION_TOKEN__" in detail
    missing = _make_client(chat_token=False)
    token, detail = V.scrape_session_token(missing)
    assert token is None
    assert "not found" in detail


def test_response_classification_helpers():
    missing = V.Response(404, {"ok": False, "code": "NOT_FOUND",
                               "detail": "no compat route for GET /x"})
    assert V.is_missing_route(missing)
    gate = V.Response(403, {"ok": False, "code": "SECRET_NEVER_SERVED",
                            "detail": "no"})
    assert V.is_typed_refusal(gate, {"SECRET_NEVER_SERVED"})
    assert not V.is_missing_route(gate)
    unhandled = V.Response(500, {"ok": False, "code": "NO_HANDLER"})
    assert not V.is_typed_refusal(unhandled)
    assert not V.is_ok(unhandled)


def test_bundle_markers_extracted_from_served_assets():
    client = _make_client(markers=True)
    text, paths = V.collect_bundle_text(client)
    assert "/assets/app.js" in paths
    assert "learnSeed" in text and "shared-metrics-consent-banner" in text


# ---------------------------------------------------------------------------
# Full verification against fake baseline and closed states
# ---------------------------------------------------------------------------
def test_missing_token_produces_graceful_skip_report():
    client = _make_client(chat_token=False)
    report = V.run_verification(client=client, browser_mode="never", timeout=1)
    assert report["schema"] == V.SCHEMA
    assert report["auth"]["available"] is False
    assert report["summary"]["total"] == len(V.CHECK_CATALOG)
    assert report["summary"]["counts"]["SKIP"] == len(V.CHECK_CATALOG)
    assert report["summary"]["counts"]["FAIL"] == 0
    assert V.exit_code_for(report) == 0


def test_baseline_fake_report_classifies_known_open_gaps():
    client = _make_client(closed=False, markers=False)
    report = V.run_verification(client=client, browser_mode="never", timeout=1)
    assert report["summary"]["total"] == len(V.CHECK_CATALOG)
    ids = [c["id"] for c in report["checks"]]
    assert len(ids) == len(set(ids))
    by = _by_id(report)

    # Verified baseline + working file read pass.
    assert by["WORKING-1"]["status"] == "PASS"
    assert by["FILES-1"]["status"] == "FAIL"  # ticket route missing pre-pin

    # Open pre-pin CLOSE gaps fail against fake pre-fix responses.
    assert by["CHAT-3"]["status"] == "FAIL"
    assert by["SHARED-1"]["status"] == "FAIL"
    assert by["CHANNELS-1"]["status"] == "FAIL"
    assert by["SKILLS-1"]["status"] == "FAIL"

    # Policy/refusal expectations that need no missing routes pass on baseline.
    assert by["MODELS-1"]["status"] == "PASS"
    assert by["BE-WEBSOCKET"]["status"] == "PASS"
    assert by["BE-HERMES-UPDATE"]["status"] == "PASS"
    assert by["BE-GATES-33"]["status"] == "PASS"
    assert by["BE-AUDIO"]["status"] == "PASS"
    assert by["CONFIG-1"]["status"] == "PASS"
    assert by["ENV-1"]["status"] == "PASS"  # accounts post-pin probe skipped without flag

    # Environment degradation on update check is ENV, not FAIL.
    assert by["SYS-4"]["status"] == "ENV"
    assert "SYS-4" in report["summary"]["env_ids"]

    # Closed post-pin/remaining gaps now fail the pre-fix baseline fake.
    for cid in ("CHAT-2", "PLUGINS-1", "WEBHOOKS-1", "PROFILES-1",
                "CRON-1", "SESSIONS-1", "SYSTEM-2"):
        assert by[cid]["status"] == "FAIL"
    assert by["DOCS-1"]["status"] == "PASS"
    assert by["BE-OAUTH"]["status"] == "FAIL"  # pre-pin handoff route missing

    # Exit code defaults to real FAIL only; owner/env are opt-in.
    assert V.exit_code_for(report) == 1
    owner_only = {"summary": {"counts": {"FAIL": 0, "OWNER": 1, "ENV": 1}}}
    assert V.exit_code_for(owner_only) == 0
    assert V.exit_code_for(owner_only, ["owner"]) == 1
    assert V.exit_code_for(owner_only, ["env"]) == 1
    assert V.exit_code_for(owner_only, ["fail"]) == 0


def test_closed_fake_report_with_post_pin_has_no_failures():
    client = _make_client(closed=True, markers=True)
    report = V.run_verification(client=client, browser_mode="never",
                                timeout=1, include_post_pin=True)
    by = _by_id(report)
    assert report["summary"]["counts"]["FAIL"] == 0, report["summary"]["fail_ids"]
    for cid in ("CHAT-2", "CHAT-3", "SKILLS-1", "MCP-1", "PLUGINS-1",
                "CHANNELS-1", "WEBHOOKS-1", "PROFILES-1", "SHARED-1",
                "CRON-1", "SESSIONS-1", "FILES-1", "MODELS-1", "BE-CLOUD",
                "BE-UPLOADS", "BE-TRANSFER", "BE-LINEAR", "BE-EXPORT-REPORT",
                "BE-WEBAPP", "BE-MESSAGING", "BE-GATEWAY-CONNECTIONS",
                "BE-GATEWAY-MIGRATE", "SYSTEM-2", "DOCS-1"):
        assert by[cid]["status"] == "PASS", (cid, by[cid])
    assert by["CONFIG-1"]["status"] == "PASS"
    assert by["ENV-1"]["status"] == "PASS"
    assert by["BE-OAUTH"]["status"] == "PASS"
    assert by["BE-HERMES-UPDATE"]["status"] == "PASS"
    assert by["BE-WEBSOCKET"]["status"] == "PASS"
    assert by["BE-GATES-33"]["status"] == "PASS"


def test_include_post_pin_enforces_post_pin_closure_on_baseline():
    client = _make_client(closed=False, markers=False)
    report = V.run_verification(client=client, browser_mode="never",
                                timeout=1, include_post_pin=True)
    by = _by_id(report)
    for cid in ("CRON-1", "SESSIONS-1", "PLUGINS-1", "WEBHOOKS-1",
                "PROFILES-1", "CHAT-2", "SYSTEM-2"):
        assert by[cid]["status"] == "FAIL", (cid, by[cid]["status"])


def test_browser_dom_detects_dead_controls_and_raw_mcp_code():
    client = _make_client(closed=True, markers=True)
    page_default = {
        "path": "/system", "method": "browser", "status": "PASS",
        "evidence": "fake browser", "http_status": 200,
        "final_url": "http://127.0.0.1:8890/system", "url_matches": True,
        "content_chars": 100, "content_snippet": "System",
        "console_errors": [], "page_errors": [], "failed_requests": [],
        "non2xx_api": [], "page_error_strings": [],
        "enabled_controls": [{"tag": "button", "text": "Open console",
                              "aria": "", "title": "", "disabled": False,
                              "type": ""}],
        "disabled_controls": [], "testids": [], "dom_checks": "browser",
    }
    mcp_page = dict(page_default, path="/mcp",
                    final_url="http://127.0.0.1:8890/mcp",
                    enabled_controls=[],
                    content_snippet="airtable MCP_CLIENT_INVOCATION_OPERATOR_REQUIRED")
    broken_ops = dict(page_default, path="/operations",
                      final_url="http://127.0.0.1:8890/operations",
                      status="FAIL", enabled_controls=[],
                      content_snippet="Operations unavailable")
    report = V.run_verification(
        client=client, browser_mode="never", timeout=1,
        browser_results={"/system": page_default, "/mcp": mcp_page,
                         "/operations": broken_ops})
    by = _by_id(report)
    assert by["SYS-1"]["status"] == "FAIL"
    assert by["MCP-1"]["status"] == "FAIL"


def test_process_inspection_is_env_only_not_code_fail(monkeypatch):
    fake = {
        "inspected": True, "ui_tui_children": [{"pid": 1, "ppid": 2,
                                                "age_seconds": 40000,
                                                "age_hours": 11.1}],
        "oldest_ui_tui_age_s": 40000, "stale_ui_tui_children": 1,
        "gateway_pid": 3, "gateway_process_started_at": "x",
        "newest_office_cli_commit": {"sha": "abc", "committed_at": "y",
                                     "newer_than_process": True},
        "service_stale_vs_office_cli": True,
    }
    monkeypatch.setattr(V, "inspect_local_processes",
                        lambda *a, **k: dict(fake))
    client = _make_client(closed=True, markers=True)
    report = V.run_verification(client=client, browser_mode="never",
                                timeout=1, include_post_pin=True,
                                inspect_processes=True)
    by = _by_id(report)
    assert by["ENV-TUI"]["status"] == "ENV"
    assert by["ENV-SERVICE"]["status"] == "ENV"
    assert "ENV-TUI" not in report["summary"]["fail_ids"]
    assert report["environment"]["tui_children"]["info_only"] is True


def test_report_is_deterministic_except_timestamp():
    client = _make_client(closed=False)
    first = V.run_verification(client=client, browser_mode="never", timeout=1)
    second = V.run_verification(client=_make_client(closed=False),
                                browser_mode="never", timeout=1)
    first.pop("generated_at")
    second.pop("generated_at")
    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)


# ---------------------------------------------------------------------------
# Checklist doc alignment
# ---------------------------------------------------------------------------
def test_closure_doc_and_readme_index_cover_verifier_ids():
    doc = (REPO / "docs/HERMES_LATEST_GAP_CLOSURE.md").read_text(encoding="utf-8")
    for meta in V.CHECK_CATALOG:
        assert meta.id in doc, f"checklist doc missing {meta.id}"
    readme = (REPO / "docs/README.md").read_text(encoding="utf-8")
    assert "docs/HERMES_LATEST_GAP_CLOSURE.md" in readme


# ---------------------------------------------------------------------------
# Live opt-in read-only E2E wrapper
# ---------------------------------------------------------------------------
@pytest.mark.live
def test_live_readonly_verifier_against_8890():
    if os.environ.get("QUBIT_LIVE_PARITY_E2E") != "1":
        pytest.skip("set QUBIT_LIVE_PARITY_E2E=1 to run the live read-only verifier")
    base = V.validate_target("http://127.0.0.1:8890")
    client = V.HttpClient(base, timeout=10.0)
    token, detail = V.scrape_session_token(client)
    if not token:
        pytest.skip(f"live dashboard/token unavailable: {detail}")
    client.token = token
    report = V.run_verification(
        base, client=client, browser_mode="never", timeout=10.0,
        include_post_pin=os.environ.get("QUBIT_LIVE_PARITY_POST_PIN") == "1",
    )
    assert report["schema"] == V.SCHEMA
    assert report["auth"]["available"] is True
    assert len(report["checks"]) == len(V.CHECK_CATALOG)
    valid = set(V.STATUS_VALUES)
    assert all(c["status"] in valid for c in report["checks"])
    if os.environ.get("QUBIT_LIVE_PARITY_REQUIRE_GREEN") == "1":
        assert not report["summary"]["fail_ids"], report["summary"]["fail_ids"]
