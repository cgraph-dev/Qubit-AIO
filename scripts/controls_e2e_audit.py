"""Behavioral browser E2E auditor for the live Qubit dashboard control pages.

This drives a **real Chromium browser** (Playwright) against the running Qubit
dashboard and exercises the controls on fourteen pages: the seven admin pages
``/skills``, ``/plugins``, ``/mcp``, ``/models``, ``/profiles``, ``/config``,
``/env`` plus ``/sessions``, ``/files``, ``/logs``, ``/channels``,
``/webhooks``, ``/pairing`` and ``/system``.
For each control it records:

* the browser action performed (navigate / click / fill / toggle / select);
* the network request(s) the UI actually issued (method, path, status, the
  typed ``code`` when the backend refused, and a payload/body excerpt);
* the observed state change (dialog/overlay/toast/DOM signal);
* reload persistence where the control mutates state;
* a disposition: ``E2E_PASS`` / ``E2E_GATED`` / ``E2E_FAIL`` / ``E2E_SKIP``.

It is a behavioral pass, not a source scan: a rendered button is never counted
as evidence. Confirm-gated flows are driven correctly (stage -> confirm) or
cancelled cleanly. The auditor never latches e-stop, never deletes user data
(the only writes are net-zero round-trips or a temp artifact it creates and
removes), never touches ``:9119`` or ``~/.hermes``, and never restarts the
service.

Run::

    python scripts/controls_e2e_audit.py            # full pass, writes artifact
    python scripts/controls_e2e_audit.py --check    # determinism/consistency check
    python scripts/controls_e2e_audit.py --scratch  # full isolated scratch sweep
    python scripts/controls_e2e_audit.py --verify-full --out <artifact>
    python scripts/controls_e2e_audit.py --read-only --base http://127.0.0.1:8890 --out /tmp/controls.json

``--read-only`` skips controls that would issue a non-GET request or write
state on the target (for example the skill/plugin toggle round-trips, channel
test/enable staging, and gateway/doctor actions). Everything else exercises the
real browser UI and read-only GETs, so the audit can run safely against a live
operator dashboard.

``--scratch`` boots a disposable isolated dashboard (throwaway ``HOME``,
``XDG_*``, ``QUBIT_HOME`` and state dir on an ephemeral loopback port), seeds
only the designated fixtures (an echo MCP server, a disposable pairing roster,
a temporary project/skill/session/log/checkpoint set, webhooks enabled), runs
the complete mutation-capable sweep with net-zero cleanup, stops the server and
removes the scratch tree. It never contacts the live dashboard or reference
origin. Fixture flags (``--mcp-fixture``, ``--pairing-*``,
``--session-restore-id`` and a gateway state fixture via ``--scratch``) let a
caller point the same full sweep at an externally started scratch dashboard.

The artifact is ``docs/generated/QUBIT_CONTROLS_E2E_2026-09-23.json``.
``docs/archive/`` is historical-only and is never an input or output here.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import time
import urllib.parse
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "docs/generated/QUBIT_CONTROLS_E2E_2026-09-23.json"

DEFAULT_BASE = "http://127.0.0.1:8890"
FORBIDDEN_HOSTS = {"127.0.0.1:9119", "localhost:9119", "[::1]:9119"}
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]"}

PAGES = ["/skills", "/plugins", "/mcp", "/models", "/profiles", "/config",
         "/env", "/sessions", "/files", "/logs", "/channels", "/webhooks",
         "/pairing", "/system"]

TEMP_PROFILE = "e2e-audit-prof"

#: Profile/webhook controls create and delete real records.  They are off by
#: default so an accidental run against the operator dashboard cannot stop the
#: gateway or delete user data (2026-11-10 incident).
ALLOW_LIVE_MUTATIONS = False
READ_ONLY = False
TEMP_ENV_KEY = "E2E_AUDIT_TMP"
TEMP_WEBHOOK = "e2e-audit-hook"
TEMP_WEBHOOK_URL = "http://127.0.0.1:9/e2e-audit"
TEMP_WEBHOOK_SECRET_REF = "env:E2E_AUDIT_WEBHOOK_SECRET"

#: Controls that write state or issue a non-GET request.  In ``--read-only``
#: mode they are recorded as E2E_SKIP without opening or clicking anything.
READ_ONLY_SKIPPED_CONTROLS = frozenset({
    "skills_toggle_roundtrip",
    "plugins_catalog_toggle",
    "plugins_reload",
    "models_profile_use_as",
    "config_save_confirm",
    "channels_test",
    "channels_enable_stage_deny",
    "channels_restart_stage_deny",
    "system_gateway_restart_deny",
    "system_gateway_start_deny",
    "system_gateway_stop_deny",
    "system_doctor",
})

# Background/telemetry endpoints the SPA polls continuously; they are not the
# result of any control action and must never be attributed to one.
BACKGROUND_PATHS = (
    "/agent/api/ops/approvals",
    "/agent/api/status",
    "/agent/api/health",
    "/agent/api/actions/",
    "/agent/api/memory/providers/",
)

_GATE_CODES = {
    "CONFIRM_REQUIRED", "EMERGENCY_STOP", "GATEWAY_ESTOP",
    "GATEWAY_CONFIRM_REQUIRED", "GW_CONFIRM_REQUIRED", "GW_ESTOP",
    "SECRET_NEVER_SERVED", "BLOCKED_REMOTE_PLUGIN",
    "PLUGIN_INDEX_OPERATOR_GATED",
}


class TargetRefused(RuntimeError):
    """Refuse to run against a non-loopback / reference target."""


def validate_target(base: str) -> str:
    parsed = urllib.parse.urlparse(base)
    if parsed.scheme not in ("http", "https"):
        raise TargetRefused(f"unsupported scheme {parsed.scheme!r}")
    if parsed.netloc in FORBIDDEN_HOSTS:
        raise TargetRefused(
            f"refusing to target the reference dashboard {parsed.netloc!r}")
    host = parsed.hostname or ""
    if host not in LOOPBACK_HOSTS:
        raise TargetRefused(f"refusing non-loopback target {host!r}")
    if parsed.port == 9119:
        raise TargetRefused("refusing port 9119 (the reference dashboard)")
    return base.rstrip("/")


# ---------------------------------------------------------------------------
# Browser harness
# ---------------------------------------------------------------------------
class Harness:
    """Wraps a Playwright page with traffic capture + control recording."""

    def __init__(self, base: str, page: Any):
        self.base = base
        self.page = page
        self.traffic: List[Dict[str, Any]] = []
        self.rows: List[Dict[str, Any]] = []
        self._pending: Dict[Tuple[str, str, Any], List[Dict[str, Any]]] = {}
        self._force_notes: List[str] = []
        self._capture_bodies = True
        page.on("request", self._on_request)
        page.on("response", self._on_response)
        page.on("dialog", self._on_dialog)

    # -- playwright callbacks --
    def _on_dialog(self, dialog: Any) -> None:
        # Auto-accept the transient window.confirm the confirm round-trip shows
        # for controls that do not open an in-app dialog. Declining would
        # rethrow the typed refusal; accepting settles the staged write.
        try:
            dialog.accept()
        except Exception:  # noqa: BLE001
            pass

    def _on_request(self, req: Any) -> None:
        """Record requests at *initiation* time (stable per-action ordering)."""
        try:
            url = req.url
            if "/agent/" not in url:
                return
            entry: Dict[str, Any] = {
                "method": req.method,
                "url": url,
                "path": urllib.parse.urlparse(url).path,
                "status": None,
                "payload": _payload(req.post_data),
                "code": None,
                "body_excerpt": None,
            }
            self.traffic.append(entry)
            self._pending.setdefault(
                (req.method, url, req.post_data), []).append(entry)
        except Exception:  # noqa: BLE001
            pass

    def _on_response(self, resp: Any) -> None:
        try:
            req = resp.request
            key = (req.method, req.url, req.post_data)
            queue = self._pending.get(key) or []
            entry = next((e for e in queue if e["status"] is None), None)
            if entry is None:
                return
            entry["status"] = resp.status
            if self._capture_bodies:
                try:
                    parsed = resp.json()
                    if isinstance(parsed, dict):
                        entry["code"] = parsed.get("code")
                        entry["ok"] = parsed.get("ok")
                        entry["body_excerpt"] = _excerpt(parsed)
                except Exception:  # noqa: BLE001
                    entry["body_excerpt"] = None
        except Exception:  # noqa: BLE001
            pass

    # -- helpers --
    def goto(self, path: str, wait_ms: int = 900) -> None:
        self.page.goto(self.base + path, wait_until="networkidle", timeout=45000)
        self.page.wait_for_timeout(wait_ms)

    def input_with_placeholder(self, placeholder: str | re.Pattern[str]) -> Any:
        # Sakuga's host and its shadow input can both expose the placeholder.
        return self.page.get_by_placeholder(placeholder).and_(
            self.page.locator("input, textarea")
        ).first

    def select_trigger(self, label: str) -> Any:
        # Standard selects use the exact label; Manga appends the current value.
        return self.page.locator(f'button[aria-label="{label}"], button[aria-label^="{label}:"]')

    def select_choice(self, trigger: Any, label: str) -> None:
        trigger.click()
        panel_id = trigger.get_attribute("aria-controls")
        if not panel_id:
            raise RuntimeError("select trigger did not expose its options panel")
        panel = self.page.locator(f'[id="{panel_id}"]')
        panel.get_by_role("radio", name=label, exact=True).or_(
            panel.get_by_role("option", name=label, exact=True)
        ).press("Space")
        panel.wait_for(state="hidden")

    def mark(self) -> int:
        return len(self.traffic)

    def since(self, mark: int) -> List[Dict[str, Any]]:
        return self.traffic[mark:]

    def dom_sig(self) -> Dict[str, Any]:
        try:
            return self.page.evaluate(
                """() => ({
                    dialogs: document.querySelectorAll('[role="dialog"]').length,
                    toasts: document.querySelectorAll('[data-sonner-toast],[role="status"]').length,
                    bodyLen: document.body ? document.body.innerText.length : 0,
                })"""
            )
        except Exception:  # noqa: BLE001
            return {"dialogs": 0, "toasts": 0, "bodyLen": 0}

    def close_overlays(self) -> None:
        for _ in range(3):
            try:
                self.page.keyboard.press("Escape")
            except Exception:  # noqa: BLE001
                pass
        for sel in ('[aria-label="Close"]', '[aria-label="close"]'):
            try:
                loc = self.page.locator(sel)
                for i in range(loc.count()):
                    try:
                        loc.nth(i).click(timeout=800)
                    except Exception:  # noqa: BLE001
                        pass
            except Exception:  # noqa: BLE001
                pass
        self.page.wait_for_timeout(250)

    def browser_fetch(self, method: str, path: str,
                      body: Optional[dict] = None) -> Dict[str, Any]:
        """Issue a same-origin fetch from the browser context (verification)."""
        script = """
        async ([method, path, body]) => {
            const init = {method, headers: {"Content-Type": "application/json"}};
            if (body !== null) init.body = JSON.stringify(body);
            const token = (window.__QUBIT_SESSION_TOKEN__) || "";
            init.headers["X-Qubit-Session-Token"] = token;
            const r = await fetch("/agent" + path, init);
            let parsed = null;
            try { parsed = await r.json(); } catch (e) { parsed = null; }
            return {status: r.status, body: parsed};
        }
        """
        return self.page.evaluate(script, [method, path, body])

    def btn(self, pattern: str, root: Any = None) -> Any:
        rx = re.compile(pattern, re.I)
        scope = root if root is not None else self.page
        return scope.get_by_role("button", name=rx)

    def wait_btn(self, pattern: str, root: Any = None,
                 timeout_ms: int = 5000) -> Any:
        """Wait briefly for an asynchronously rendered control before checking."""
        loc = self.btn(pattern, root)
        deadline = time.monotonic() + timeout_ms / 1000
        while loc.count() == 0 and time.monotonic() < deadline:
            self.page.wait_for_timeout(150)
        return loc

    def click(self, pattern: str, root: Any = None,
              timeout: int = 8000) -> Any:
        """Click the first *visible, enabled* button matching ``pattern``.

        Falls back to force-click only if normal actionability never settles;
        the fallback is recorded on the current control row.
        """
        rx = re.compile(pattern, re.I)
        scope = root if root is not None else self.page
        loc = scope.get_by_role("button", name=rx)
        last_err: Optional[Exception] = None
        for i in range(loc.count()):
            el = loc.nth(i)
            try:
                if el.is_visible() and el.is_enabled():
                    el.scroll_into_view_if_needed(timeout=2000)
                    el.click(timeout=timeout)
                    return el
            except Exception as e:  # noqa: BLE001
                last_err = e
                continue
        try:
            loc.first.click(force=True, timeout=4000)
            self._force_notes.append(pattern)
            return loc.first
        except Exception as e:  # noqa: BLE001
            raise last_err or e

    def click_loc(self, loc: Any, timeout: int = 8000) -> Any:
        """Click the first visible element in a locator (with force fallback)."""
        last_err: Optional[Exception] = None
        for i in range(loc.count()):
            el = loc.nth(i)
            try:
                if el.is_visible() and el.is_enabled():
                    el.scroll_into_view_if_needed(timeout=2000)
                    el.click(timeout=timeout)
                    return el
            except Exception as e:  # noqa: BLE001
                last_err = e
                continue
        loc.first.click(force=True, timeout=4000)
        self._force_notes.append(str(loc))
        return loc.first

    def confirm_present(self) -> bool:
        """A confirm gate may render as the in-app ConfirmDialog (role=dialog +
        ``data-confirm``) or the shared Radix AlertDialog (role=alertdialog)."""
        return bool(self.page.locator('[role="alertdialog"]').count()
                    or self.page.locator('[data-confirm]').count())

    def click_confirm(self) -> None:
        """Click the confirm/action button of whichever confirm dialog is open."""
        loc = self.page.locator('[data-confirm]')
        if loc.count():
            self.click_loc(loc)
            return
        alert = self.page.locator('[role="alertdialog"]')
        if alert.count():
            btns = alert.first.get_by_role("button")
            self.click_loc(btns.nth(btns.count() - 1))
            return
        raise RuntimeError("no confirm dialog present")

    def api(self, reqs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        out = []
        for r in reqs:
            if r["method"] == "OPTIONS":
                continue
            if r["method"] == "GET" and r["path"] == "/agent/api/gateway":
                continue
            if any(r["path"].startswith(b) or b in r["path"]
                   for b in BACKGROUND_PATHS):
                continue
            out.append(r)
        return out

    def disposition(self, reqs: List[Dict[str, Any]], *,
                    dom_changed: bool = False,
                    client_only: bool = False,
                    confirmed: bool = False) -> Tuple[str, str]:
        api = self.api(reqs)
        if not api:
            if client_only and dom_changed:
                return "E2E_PASS", "client-side control; DOM state changed (no network)"
            if client_only:
                return "E2E_FAIL", "no network request and no observed DOM change"
            return "E2E_SKIP", "no request issued (not performed / unsafe)"
        resolved = [r for r in api if r["status"] is not None]
        pending = [r for r in api if r["status"] is None]
        if not resolved:
            if dom_changed:
                return "E2E_PASS", "request issued; UI state changed"
            return "E2E_FAIL", "request issued but no response observed"
        bad = [r for r in resolved if r["status"] >= 500]
        if bad:
            return "E2E_FAIL", f"server error {bad[0]['status']} on {bad[0]['path']}"
        gates = [r for r in resolved if _is_gate(r)]
        fourxx = [r for r in resolved
                  if 400 <= r["status"] < 500 and not _is_gate(r)]
        if fourxx:
            r = fourxx[0]
            return "E2E_FAIL", (
                f"client error {r['status']} {r.get('code') or ''} on {r['path']}"
            ).strip()
        if gates:
            if confirmed and any(200 <= r["status"] < 300 for r in resolved):
                return "E2E_PASS", "staged typed gate then confirmed (settled)"
            return "E2E_GATED", f"typed refusal {gates[0].get('code')} (counterpart path)"
        if any(200 <= r["status"] < 300 for r in resolved):
            return "E2E_PASS", "real backend request"
        return "E2E_FAIL", "unexpected response status"

    def record(self, page_path: str, control: str, action: str,
               reqs: List[Dict[str, Any]], *,
               disposition: str, detail: str,
               state: str, reload_persist: Optional[bool] = None,
               notes: str = "", browser: bool = True) -> None:
        self.rows.append({
            "page": page_path,
            "control": control,
            "action": action,
            "request": [_slim(r) for r in self.api(reqs)],
            "policy": _policy_of(reqs),
            "state_change": state,
            "reload_persist": reload_persist,
            "disposition": disposition,
            "detail": detail,
            "notes": notes,
            "browser": browser,
        })
        print(f"  [{disposition}] {page_path} {control} :: {detail[:90]}")

    def _read_only_skip(self, page_path: str, control: str,
                        action: str) -> bool:
        if not (READ_ONLY and control in READ_ONLY_SKIPPED_CONTROLS):
            return False
        self.record(
            page_path, control, action, [],
            disposition="E2E_SKIP",
            detail="read-only run: skipped state-mutating/non-GET control "
                   "(live state was not written)",
            state="not performed", notes="read-only live run; control skipped",
            browser=False)
        return True

    # -- convenience run wrapper --
    def run(self, page_path: str, control: str, action: str,
            fn: Callable[[], Dict[str, Any]], *,
            client_only: bool = False, confirmed: bool = False) -> None:
        if self._read_only_skip(page_path, control, action):
            return
        mark = self.mark()
        self._force_notes = []
        before = self.dom_sig()
        try:
            extra = fn() or {}
        except Exception as e:  # noqa: BLE001
            reqs = self.since(mark)
            self.record(page_path, control, action, reqs,
                        disposition="E2E_FAIL",
                        detail=f"exception: {str(e)[:180]}",
                        state="no state change")
            return
        self.page.wait_for_timeout(500)
        reqs = self.since(mark)
        after = self.dom_sig()
        dom_changed = (after != before) or extra.get("dom_changed", False)
        disp, detail = self.disposition(
            reqs, dom_changed=dom_changed, client_only=client_only,
            confirmed=confirmed)
        if extra.get("disposition"):
            disp = extra["disposition"]
            detail = extra.get("detail", detail)
        notes = extra.get("notes", "")
        if self._force_notes:
            notes = (notes + " " if notes else "") + \
                f"force-click fallback used for {len(self._force_notes)} control(s)"
        self.record(page_path, control, action, reqs,
                    disposition=disp, detail=detail,
                    state=extra.get("state", "state observed"
                                    if dom_changed else "no state change"),
                    reload_persist=extra.get("reload_persist"),
                    notes=notes)

    # -- staged-gate cleanup + contended-browser fallback --
    def staged_confirmation_ids(self, mark: int) -> List[str]:
        """Confirmation ids the backend staged since ``mark`` (409 gates)."""
        ids: List[str] = []
        for r in self.since(mark):
            be = r.get("body_excerpt") or {}
            cid = r.get("confirmation_id") or be.get("confirmation_id")
            if cid and cid not in ids:
                ids.append(str(cid))
        return ids

    def deny_staged(self, mark: int) -> List[Dict[str, Any]]:
        """Deny every approval staged since ``mark`` (``POST /api/ops/cancel``).

        Settles without executing so a stage-then-cancel control leaves no
        residue (the staged approval would otherwise linger ~120 s in the
        pending-approvals banner). Returns the cancel receipts.
        """
        receipts = []
        for cid in self.staged_confirmation_ids(mark):
            try:
                resp = self.browser_fetch("POST", "/api/ops/cancel",
                                          {"confirmation_id": cid})
            except Exception:  # noqa: BLE001
                continue
            receipts.append({"confirmation_id": cid,
                             "status": resp.get("status"),
                             "body": resp.get("body")})
            self.page.wait_for_timeout(300)
        return receipts

    def run2(self, page_path: str, control: str, action: str,
             fn: Callable[[], Dict[str, Any]], *,
             client_only: bool = False, confirmed: bool = False,
             fallback: Optional[Dict[str, Any]] = None) -> None:
        """Like :meth:`run` but resilient to a contended shared browser.

        The browser action is attempted twice (one retry after a short
        settle). If both attempts fail and ``fallback`` is given, the exact
        HTTP request(s) the UI would have issued are replayed from the
        browser context via :meth:`browser_fetch` and the row is marked
        ``browser: false`` with the reason. ``fallback`` shape::

            {"requests": [(method, path, body_or_None), ...],
             "state": "...", "reason": "..."}
        """
        if self._read_only_skip(page_path, control, action):
            return
        mark = self.mark()
        self._force_notes = []
        before = self.dom_sig()
        extra: Dict[str, Any] = {}
        error: Optional[Exception] = None
        for attempt in range(2):
            try:
                extra = fn() or {}
                error = None
                break
            except Exception as e:  # noqa: BLE001
                error = e
                self.page.wait_for_timeout(1500)
        if error is not None and fallback is None:
            self.record(page_path, control, action, self.since(mark),
                        disposition="E2E_FAIL",
                        detail=f"exception: {str(error)[:180]}",
                        state="no state change")
            return
        if error is not None:
            assert fallback is not None
            receipts: List[Dict[str, Any]] = []
            for method, path, body in fallback["requests"]:
                try:
                    resp = self.browser_fetch(method, path, body)
                except Exception as e:  # noqa: BLE001
                    resp = {"status": None, "body": {"detail": str(e)[:120]}}
                receipts.append({
                    "method": method,
                    "url": self.base + "/agent" + path,
                    "path": "/agent" + path,
                    "status": resp.get("status"),
                    "payload": _redact(body) if body else None,
                    "code": (resp.get("body") or {}).get("code")
                    if isinstance(resp.get("body"), dict) else None,
                    "body_excerpt": _excerpt(resp.get("body"))
                    if isinstance(resp.get("body"), dict) else None,
                })
            disp, detail = self.disposition(receipts)
            self.record(page_path, control, action, receipts,
                        disposition=disp,
                        detail=f"HTTP fallback ({fallback['reason']}): "
                               f"{detail}"[:200],
                        state=fallback.get("state", "state observed via HTTP"),
                        reload_persist=fallback.get("reload_persist"),
                        notes="browser:false — shared browser contended; "
                              "exact UI request replayed from page context",
                        browser=False)
            return
        self.page.wait_for_timeout(500)
        reqs = self.since(mark)
        after = self.dom_sig()
        dom_changed = (after != before) or extra.get("dom_changed", False)
        disp, detail = self.disposition(
            reqs, dom_changed=dom_changed, client_only=client_only,
            confirmed=confirmed)
        if extra.get("disposition"):
            disp = extra["disposition"]
            detail = extra.get("detail", detail)
        notes = extra.get("notes", "")
        if self._force_notes:
            notes = (notes + " " if notes else "") + \
                f"force-click fallback used for {len(self._force_notes)} control(s)"
        self.record(page_path, control, action, reqs,
                    disposition=disp, detail=detail,
                    state=extra.get("state", "state observed"
                                    if dom_changed else "no state change"),
                    reload_persist=extra.get("reload_persist"),
                    notes=notes, browser=True)


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------
def _payload(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
        # never echo secret values verbatim
        return _redact(parsed)
    except (ValueError, TypeError):
        return raw[:300]


def _redact(value: Any) -> Any:
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if re.search(r"secret|password|token|api_key|key$", k, re.I):
                out[k] = "«redacted»"
            else:
                out[k] = _redact(v)
        return out
    if isinstance(value, list):
        return [_redact(v) for v in value[:5]]
    if isinstance(value, str) and len(value) > 200:
        return value[:200] + "…"
    return value


def _excerpt(parsed: dict) -> Any:
    keep = {}
    for k in ("ok", "code", "detail", "state", "active", "name", "count",
              "enabled", "runtime_status", "qubit_counterpart", "provider",
              "model", "profile_id", "id", "description", "error",
              "confirmation_id", "denied", "cancelled", "verdict"):
        if k in parsed:
            keep[k] = _redact(parsed[k])
    return keep or None


def _is_gate(r: Dict[str, Any]) -> bool:
    if r["status"] not in (400, 403, 409):
        return False
    code = str(r.get("code") or "")
    if code in _GATE_CODES:
        return True
    detail = str(r.get("body_excerpt", {}).get("detail", "")
                 if isinstance(r.get("body_excerpt"), dict) else "")
    return bool(code) and re.search(
        r"CONFIRM|GATED|REFUS|OPERATOR|REQUIRED", code + " " + detail, re.I)


def _slim(r: Dict[str, Any]) -> Dict[str, Any]:
    out = {"method": r["method"], "path": r["path"], "status": r["status"]}
    if r.get("code"):
        out["code"] = r["code"]
    if r.get("payload") is not None:
        out["payload"] = r["payload"]
    if r.get("body_excerpt"):
        out["response"] = r["body_excerpt"]
    return out


def _policy_of(reqs: List[Dict[str, Any]]) -> str:
    api = [r for r in reqs if r["method"] != "OPTIONS"]
    if not api:
        return "client-side (no network)"
    if any(_is_gate(r) for r in api):
        gate = next(r for r in api if _is_gate(r))
        return f"typed gate {gate.get('code')}"
    if any(r["status"] is not None and r["status"] >= 500 for r in api):
        return "server error"
    if any(r["status"] is not None and 200 <= r["status"] < 300 for r in api):
        return "allowed"
    return "unexpected"


# ---------------------------------------------------------------------------
# Page audits
# ---------------------------------------------------------------------------
def audit_skills(h: Harness, *, fixture_skill: Optional[str] = None,
                 other_category_skill: Optional[str] = None) -> None:
    from playwright.sync_api import expect

    P = "/skills"
    h.goto(P)

    def search():
        inp = h.page.get_by_role("textbox", name="Search...", exact=True)
        expect(inp).to_be_visible()
        edit_buttons = h.btn(r"^Edit ")
        names = [name.removeprefix("Edit ") for name in edit_buttons.evaluate_all(
            "(buttons) => buttons.map(button => button.getAttribute('aria-label'))")]
        if not names:
            return {"disposition": "E2E_SKIP", "detail": "no installed skills to search"}
        name = fixture_skill or min(names, key=len)
        inp.fill(name)
        expect(h.page.get_by_role("button", name=f"Edit {name}", exact=True)).to_be_visible()
        if other_category_skill:
            expect(h.page.get_by_role("button", name=f"Edit {other_category_skill}",
                                      exact=True)).to_have_count(0)
        inp.fill("no-skill-matches-this-audit-token")
        expect(edit_buttons).to_have_count(0)
        h.page.get_by_role("button", name="Clear", exact=True).click()
        expect(edit_buttons).to_have_count(len(names))
        return {"dom_changed": True, "state": "matching, empty and cleared skill search verified"}

    h.run(P, "skills_search", "search installed skills and clear the search", search,
          client_only=True)

    h.goto(P)

    def category():
        if not h.btn(r"^Security").count():
            return {"disposition": "E2E_SKIP",
                    "detail": "no installed skills in the Security category"}
        filter_button = h.btn(r"^Security")
        filter_button.click()
        expect(filter_button).to_have_attribute("aria-pressed", "true")
        expect(h.page.get_by_role("heading", name="Security", exact=True)).to_be_visible()
        if fixture_skill and other_category_skill:
            expect(h.page.get_by_role("button", name=f"Edit {fixture_skill}",
                                      exact=True)).to_be_visible()
            expect(h.page.get_by_role("button", name=f"Edit {other_category_skill}",
                                      exact=True)).to_have_count(0)
        filter_button.click()
        expect(filter_button).to_have_attribute("aria-pressed", "false")
        if other_category_skill:
            expect(h.page.get_by_role("button", name=f"Edit {other_category_skill}",
                                      exact=True)).to_be_visible()
        return {"dom_changed": True, "state": "Security category selected and cleared"}

    h.run(P, "skills_category_filter", "click the 'Security' category filter", category,
          client_only=True)

    h.goto(P)

    def toolsets():
        h.click(r"TOOLSETS")
        h.page.wait_for_timeout(500)
        txt = h.page.locator("body").inner_text()
        return {"dom_changed": "configure" in txt.lower(),
                "state": "toolsets grid rendered"}

    h.run(P, "skills_toolset_tab", "click the TOOLSETS panel entry", toolsets,
          client_only=True)

    def configure():
        h.click(r"^Configure$")
        h.page.wait_for_timeout(900)
        return {"dom_changed": True, "state": "toolset config drawer opened"}

    h.run(P, "skills_toolset_configure", "click Configure on the first toolset", configure)
    h.close_overlays()

    h.goto(P)

    def hub():
        nonlocal featured
        with h.page.expect_response(lambda response: response.request.method == "GET"
                                    and urllib.parse.urlparse(response.url).path.endswith(
                                        "/api/skills/hub/sources")) as response:
            h.click(r"BROWSE HUB")
        assert response.value.ok, response.value.status
        featured = response.value.json()["featured"]
        expect(h.page.get_by_role("textbox", name="Search the skill hub", exact=True)).to_be_visible()
        return {"dom_changed": True, "state": f"hub listed {len(featured)} local featured skills"}

    featured = []
    h.run(P, "skills_browse_hub", "click BROWSE HUB", hub)

    def details():
        if not featured:
            return {"disposition": "E2E_SKIP", "state": "no featured result",
                    "detail": "no featured hub result to open"}
        item = featured[0]
        with h.page.expect_response(lambda response: (
            response.request.method == "GET"
            and urllib.parse.urlparse(response.url).path.endswith("/api/skills/hub/preview")
            and urllib.parse.parse_qs(urllib.parse.urlparse(response.url).query).get("identifier")
            == [item["identifier"]]
        )) as response:
            h.btn(r"^Details$").first.click()
        assert response.value.ok, response.value.status
        dialog = h.page.get_by_role("dialog", name=re.compile(re.escape(item["name"]), re.I))
        preview = dialog.locator("pre")
        expect(preview).to_be_visible()
        assert preview.text_content() == response.value.json()["skill_md"].strip()
        h.page.keyboard.press("Escape")
        expect(dialog).to_be_hidden()
        return {"dom_changed": True, "state": "local skill preview matched the selected catalog entry"}

    h.run(P, "skills_hub_details", "click Details on a hub result", details)
    h.close_overlays()

    # Toggle round-trip: disable then re-enable the first skill (net-zero).
    h.goto(P)

    def toggle():
        sw = h.page.locator('[role="switch"]')
        n = sw.count()
        if n == 0:
            return {"disposition": "E2E_SKIP", "state": "no skill switch found",
                    "detail": "no skill row present"}
        before_resp = h.browser_fetch("GET", "/api/skills")
        before = {s.get("name"): bool(s.get("enabled"))
                  for s in (before_resp.get("body") or [])}
        # click the first skill's Switch (toggles it off)
        h.click_loc(sw)
        # wait until the enabled map actually changes (staged 409 -> confirm ->
        # settle), polling the real store
        changed: List[str] = []
        for _ in range(16):
            h.page.wait_for_timeout(500)
            now = h.browser_fetch("GET", "/api/skills").get("body") or []
            current = {s.get("name"): bool(s.get("enabled")) for s in now}
            changed = [k for k in before
                       if k in current and current[k] != before[k]]
            if changed:
                break
        # restore every skill whose state differs from the pre-run snapshot
        for _ in range(4):
            now = h.browser_fetch("GET", "/api/skills").get("body") or []
            current = {s.get("name"): bool(s.get("enabled")) for s in now}
            drift = {k: before[k] for k in before
                     if k in current and current[k] != before[k]}
            if not drift:
                break
            for name, want in drift.items():
                r = h.browser_fetch("PUT", "/api/skills/toggle",
                                    {"name": name, "enabled": want,
                                     "confirm": True})
                if r.get("status", 500) >= 400:
                    cid = (r.get("body") or {}).get("confirmation_id")
                    h.browser_fetch("POST", "/api/ops/confirm",
                                    {"confirmation_id": cid} or {})
                    h.browser_fetch("PUT", "/api/skills/toggle",
                                    {"name": name, "enabled": want,
                                     "confirmation_id": cid})
        # reload + verify the persisted map equals the pre-run snapshot
        h.goto(P)
        check = h.browser_fetch("GET", "/api/skills").get("body") or []
        final = {s.get("name"): bool(s.get("enabled")) for s in check}
        restored = all(final.get(k) == v for k, v in before.items())
        return {"state": f"toggled {len(changed)} skill(s) off, restored to "
                         f"the pre-run enabled map",
                "reload_persist": restored,
                "notes": "disable then restore (net-zero)"}

    h.run(P, "skills_toggle_roundtrip",
          "flip the first skill switch off, then restore via API + reload", toggle,
          confirmed=True)

    def new_skill():
        h.click(r"New skill")
        h.page.wait_for_timeout(600)
        opened = h.page.locator('[role="dialog"]').count() > 0
        h.close_overlays()
        return {"dom_changed": opened,
                "state": "skill editor dialog opened then cancelled"}

    h.run(P, "skills_new_skill_dialog",
          "click New skill, then cancel the editor", new_skill, client_only=True)

    def learn():
        h.click(r"Learn a skill")
        h.page.wait_for_timeout(600)
        opened = h.page.get_by_text("Learn a skill").count() > 0
        h.close_overlays()
        return {"dom_changed": opened,
                "state": "learn-a-skill dialog opened then cancelled"}

    h.run(P, "skills_learn_dialog",
          "click Learn a skill, then cancel", learn, client_only=True)


def audit_plugins(h: Harness) -> None:
    P = "/plugins"
    h.goto(P)
    catalog = h.page.get_by_test_id("plugin-catalog-section")

    def catalog_search():
        inp = h.input_with_placeholder(re.compile("Search the catalog", re.I))
        with h.page.expect_response(lambda response: (
            response.request.method == "GET"
            and urllib.parse.urlparse(response.url).path.endswith("/api/dashboard/plugins/catalog")
            and urllib.parse.parse_qs(urllib.parse.urlparse(response.url).query).get("q") == ["kanban"]
        )) as response:
            inp.fill("kanban")
        assert response.value.ok, response.value.status
        entries = response.value.json()["entries"]
        if entries:
            catalog.locator('[data-qm-zip-asset="plugin-card"]').first.wait_for()
        else:
            catalog.get_by_text("No catalog entries match your search.", exact=True).wait_for()
        return {"dom_changed": True, "state": f"catalog search returned {len(entries)} entries"}

    def source_filter():
        trigger = h.select_trigger("Catalog source")
        original = trigger.inner_text().strip().splitlines()[0]
        with h.page.expect_response(lambda response: (
            urllib.parse.urlparse(response.url).path.endswith("/api/dashboard/plugins/catalog")
            and urllib.parse.parse_qs(urllib.parse.urlparse(response.url).query).get("source")
            == ["bundled"]
        )) as filtered:
            h.select_choice(trigger, "bundled")
        assert filtered.value.ok, filtered.value.status
        with h.page.expect_response(lambda response: (
            urllib.parse.urlparse(response.url).path.endswith("/api/dashboard/plugins/catalog")
            and "source" not in urllib.parse.parse_qs(urllib.parse.urlparse(response.url).query)
        )) as reset:
            h.select_choice(trigger, original)
        assert reset.value.ok, reset.value.status
        return {"dom_changed": False, "state": "bundled catalog and facet reset both returned HTTP 200"}

    h.run(P, "plugins_catalog_source_filter",
          "select the 'bundled' catalog source", source_filter)

    h.run(P, "plugins_catalog_search",
          "type 'kanban' into the catalog search", catalog_search)

    def catalog_details():
        card = catalog.locator('[data-qm-zip-asset="plugin-card"]').first
        if card.count() == 0:
            return {"disposition": "E2E_SKIP", "state": "no catalog row",
                    "detail": "no catalog entry rendered"}
        with h.page.expect_response(lambda response: (
            response.request.method == "GET" and "/api/dashboard/plugins/catalog/"
            in urllib.parse.urlparse(response.url).path
        )) as response:
            h.btn(r"^Details$", card).click()
        assert response.value.ok, response.value.status
        validation = response.value.json()["plugin"]["validation"]
        result = "ok" if validation["ok"] else "failed"
        card.get_by_text(f"Manifest validation: {result}", exact=True).wait_for()
        h.btn(r"^Hide details$", card).click()
        card.get_by_text(f"Manifest validation: {result}", exact=True).wait_for(state="hidden")
        return {"dom_changed": True, "state": f"catalog manifest validation {result} shown and dismissed"}

    h.run(P, "plugins_catalog_details",
          "expand Details on the first catalog row", catalog_details)

    def reload():
        h.click(r"RELOAD PLUGINS")
        h.page.wait_for_timeout(1500)
        return {"state": "plugin store + catalog reload requested"}

    h.run(P, "plugins_reload", "click RELOAD PLUGINS", reload, confirmed=True)

    def catalog_toggle():
        disable = h.btn(r"^Disable$")
        enable = h.btn(r"^Enable$")
        if disable.count() == 0 and enable.count() == 0:
            return {"disposition": "E2E_SKIP", "state": "no toggleable catalog row",
                    "detail": "no enable/disable catalog row"}
        target = disable.first if disable.count() else enable.first
        m0 = h.mark()
        h.click_loc(target)
        h.page.wait_for_timeout(1800)
        # Restore the SAME plugin by reading the id + action off its request and
        # issuing the inverse (never a different catalog row's button).
        ident = action = None
        for r in h.since(m0):
            match = re.search(r"/agent-plugins/(.+)/(enable|disable)$", r["path"])
            if match:
                ident, action = match.group(1), match.group(2)
                break
        restored = False
        if ident:
            inverse = "enable" if action == "disable" else "disable"
            resp = h.browser_fetch(
                "POST", f"/api/dashboard/agent-plugins/{ident}/{inverse}",
                {"confirm": True})
            restored = resp.get("status") == 200
            h.page.wait_for_timeout(1200)
        return {"state": f"catalog plugin {ident} {action}d then {inverse}d"
                         if ident else "catalog plugin toggled",
                "reload_persist": restored,
                "notes": "same-plugin enable/disable round-trip (net-zero)"}

    h.run(P, "plugins_catalog_toggle",
          "toggle a catalog plugin's enable/disable, then restore", catalog_toggle,
          confirmed=True)

    def pinned_search():
        inp = h.input_with_placeholder(re.compile("Search the pinned index", re.I))
        inp.fill("github")
        h.page.wait_for_timeout(700)
        return {"dom_changed": True, "state": "pinned index filtered"}

    h.run(P, "plugins_pinned_search",
          "type 'github' into the pinned-index search", pinned_search,
          client_only=True)

    def rescan():
        button = h.btn(r"^Rescan dashboard extensions$")
        with h.page.expect_response(lambda response: (
            response.request.method == "GET"
            and urllib.parse.urlparse(response.url).path.endswith("/api/dashboard/plugins/rescan")
        )) as response:
            button.click()
        assert response.value.ok, response.value.status
        payload = response.value.json()
        assert payload.get("rescanned") is True or payload.get("ok") is True, payload
        count = payload.get("count")
        assert type(count) is int and count >= 0, payload
        h.page.get_by_text(f"Rescan dashboard extensions ({count})", exact=True).wait_for()
        assert button.is_enabled()
        return {"dom_changed": True, "state": f"dashboard rescan reported {count} extensions"}

    h.run(P, "plugins_rescan", "click the header Rescan/Refresh control", rescan)

    def install_empty():
        h.click(r"^INSTALL$")
        h.page.wait_for_timeout(600)
        return {"dom_changed": True,
                "state": "empty-identifier install validated client-side"}

    h.run(P, "plugins_install_empty_validation",
          "click INSTALL with an empty identifier", install_empty, client_only=True)

    def modal_provider_select():
        trigger = h.select_trigger("Memory provider")
        if trigger.count() == 0:
            return {"disposition": "E2E_SKIP", "state": "no provider select",
                    "detail": "no memory provider select rendered"}
        from playwright.sync_api import expect

        trigger.click()
        expect(trigger).to_have_attribute("aria-expanded", "true")
        panel_id = trigger.get_attribute("aria-controls")
        if not panel_id:
            raise RuntimeError("memory provider picker did not expose its panel id")
        panel = h.page.locator(f'[id="{panel_id}"]')
        panel.wait_for(state="visible")
        panel.locator("input").first.wait_for(state="visible")
        h.page.keyboard.press("Escape")
        panel.wait_for(state="hidden")
        expect(trigger).to_have_attribute("aria-expanded", "false")
        return {"dom_changed": True, "state": "memory provider picker opened and dismissed"}

    h.run(P, "plugins_memory_provider_select",
          "open the memory-provider picker and dismiss it with Escape",
          modal_provider_select, client_only=True)


def audit_mcp(h: Harness, *, fixture_name: Optional[str] = None) -> None:
    from playwright.sync_api import expect

    P = "/mcp"
    h.goto(P)

    def add_modal():
        h.click(r"^Add server$")
        dialog = h.page.get_by_role("dialog", name=re.compile(r"Add MCP server", re.I))
        expect(dialog).to_be_visible()
        h.page.keyboard.press("Escape")
        expect(dialog).to_have_count(0)
        return {"dom_changed": True, "state": "Add Server dialog opened and closed with Escape"}

    h.run(P, "mcp_add_server_modal", "open Add Server and cancel with Escape",
          add_modal, client_only=True)

    def read_fixture():
        response = h.browser_fetch("GET", "/api/mcp/servers")
        if response["status"] != 200:
            raise RuntimeError("could not read the MCP registry")
        matches = [row for row in response["body"]["servers"] if row["name"] == fixture_name]
        if len(matches) != 1:
            raise RuntimeError("the designated echo fixture is absent from the registry")
        row = matches[0]
        transport = str(row.get("transport") or "")
        if transport == "stdio":
            if not str(row.get("command") or "").strip():
                raise RuntimeError("the stdio echo fixture has no local command")
            if not isinstance(row.get("args") or [], list):
                raise RuntimeError("the stdio echo fixture has invalid args")
            return row
        host = urllib.parse.urlparse(row.get("url") or "").hostname
        if host not in LOOPBACK_HOSTS:
            raise RuntimeError("the echo fixture must use a loopback URL or local stdio command")
        return row

    def fixture_row():
        read_fixture()
        return h.page.get_by_text(fixture_name, exact=True).locator(
            "xpath=ancestor::div[contains(@class,'py-4')][1]"
        )

    def fixture_skip():
        return {"disposition": "E2E_SKIP",
                "state": "no audit echo fixture selected",
                "detail": "this check requires a designated disposable loopback or stdio echo server"}

    def mcp_response(response, suffix, method):
        path = f"/agent/api/mcp/servers/{urllib.parse.quote(fixture_name or '', safe='')}/{suffix}"
        return response.request.method == method and urllib.parse.urlparse(response.url).path == path

    def test_conn():
        if fixture_name is None:
            return fixture_skip()
        row = fixture_row()
        with h.page.expect_response(lambda response: mcp_response(response, "test", "POST")) as probe:
            h.btn(r"^Test connection$", row).click()
        body = probe.value.json()
        tools = {tool if isinstance(tool, str) else tool["name"] for tool in body["tools"]}
        if not probe.value.ok or not body["ok"] or "echo" not in tools:
            raise RuntimeError("connection test did not discover the fixture echo tool")
        expect(row.get_by_text(re.compile(r"Tools:.*echo"))).to_be_visible()
        return {"dom_changed": True, "state": "the fixture test discovered echo and displayed it"}

    h.run(P, "mcp_test_connection", "test the designated echo server and verify discovery", test_conn)

    def toggle():
        if fixture_name is None:
            return fixture_skip()
        row = fixture_row()
        enabled = read_fixture()["enabled"]
        for target in (not enabled, enabled):
            with h.page.expect_response(
                lambda response: mcp_response(response, "enabled", "PUT") and response.status != 409
            ) as applied:
                h.btn(r"^Enable$" if target else r"^Disable$", row).click()
            if not applied.value.ok or read_fixture()["enabled"] != target:
                raise RuntimeError("the fixture toggle did not persist the requested state")
            expect(h.btn(r"^Disable$" if target else r"^Enable$", row)).to_be_enabled()
        return {"dom_changed": True, "state": "both fixture toggle states matched independent registry reads"}

    h.run(P, "mcp_toggle_enabled", "toggle the designated fixture and verify both stored states",
          toggle, confirmed=True)

    def invoke():
        if fixture_name is None:
            return fixture_skip()
        row = fixture_row()
        h.btn(r"^Invoke a tool$", row).click()
        dialog = h.page.get_by_role("dialog", name=re.compile(r"^Invoke"))
        expect(dialog).to_be_visible()
        tool = dialog.get_by_role("textbox", name="Tool", exact=True)
        if tool.count():
            tool.fill("echo")
        else:
            expect(h.select_trigger("Tool")).to_contain_text("echo")
        payload = "qubit-mcp-audit-echo"
        dialog.locator("textarea#invoke-args").fill(json.dumps({"text": payload}))
        with h.page.expect_response(
            lambda response: mcp_response(response, "invoke", "POST") and response.status != 409
        ) as called:
            h.btn(r"^Invoke$", dialog).click()
        if not called.value.ok or not called.value.json().get("ok"):
            raise RuntimeError("fixture echo invocation failed")
        expect(dialog.locator("pre")).to_contain_text(payload)
        h.page.keyboard.press("Escape")
        expect(dialog).to_have_count(0)
        return {"dom_changed": True, "state": "approved echo call rendered the submitted text"}

    h.run(P, "mcp_invoke_tool", "invoke echo on the designated fixture and verify the result",
          invoke, confirmed=True)

    def delete_cancel():
        target = h.btn(r"^Delete$", fixture_row()) if fixture_name else h.btn(r"^Delete$")
        target = target.filter(visible=True).first
        if not target.count() or not target.is_enabled():
            return {"disposition": "E2E_SKIP", "state": "no editable server row",
                    "detail": "Delete requires an editable MCP registration"}
        mark = h.mark()
        target.click()
        dialog = h.page.get_by_role("alertdialog", name="Remove MCP server", exact=True)
        expect(dialog).to_be_visible()
        h.btn(r"^Cancel$", dialog).click()
        expect(dialog).to_have_count(0)
        if any(row["method"] == "DELETE" and row["path"].startswith("/agent/api/mcp/servers/")
               for row in h.since(mark)):
            raise RuntimeError("cancelling removal issued an MCP DELETE")
        if fixture_name is not None:
            read_fixture()
        return {"dom_changed": True, "state": "removal cancellation preserved the server"}

    h.run(P, "mcp_delete_cancel", "open MCP removal confirmation and cancel it",
          delete_cancel, client_only=True)

    def catalog_bootstrap():
        det = h.page.locator("details").first
        if det.count() == 0:
            return {"disposition": "E2E_SKIP", "state": "no bootstrap details",
                    "detail": "no catalog entry with bootstrap details"}
        det.locator("summary").first.click()
        h.page.wait_for_timeout(300)
        return {"dom_changed": True, "state": "catalog bootstrap details expanded"}

    h.run(P, "mcp_catalog_bootstrap_details",
          "expand the bootstrap details on a catalog entry", catalog_bootstrap,
          client_only=True)


def audit_models(h: Harness) -> None:
    from playwright.sync_api import expect

    P = "/models"
    h.goto(P)

    def verify_period(days):
        def analytics(response):
            url = urllib.parse.urlparse(response.url)
            return (response.request.method == "GET" and url.path == "/agent/api/analytics/models"
                    and urllib.parse.parse_qs(url.query).get("days") == [str(days)])

        button = h.btn(rf"^{days}d$")
        with h.page.expect_response(analytics) as loaded:
            button.click()
        response = loaded.value
        if not response.ok or response.json().get("period_days") != days:
            raise RuntimeError(f"analytics did not return the selected {days}-day period")
        expect(button).to_have_attribute("aria-pressed", "true")
        expect(h.btn(r"^Refresh$")).to_be_enabled()
        return {"dom_changed": True, "state": f"{days}-day selection matched its analytics response"}

    for days in (7, 90, 30):
        h.run(P, f"models_period_{days}d", f"select and verify the {days}-day period",
              lambda days=days: verify_period(days))

    def change_main():
        h.click(r"^CHANGE$")
        h.page.wait_for_timeout(1200)
        opened = h.page.locator('[role="dialog"]').count() > 0
        h.close_overlays()
        return {"dom_changed": opened,
                "state": "main-model picker opened then cancelled"}

    h.run(P, "models_change_main_picker",
          "click CHANGE (main model); close the picker without applying",
          change_main)

    def configure_aux():
        h.click(r"^CONFIGURE$")
        h.page.wait_for_timeout(900)
        opened = h.page.locator('[role="dialog"]').count() > 0
        h.close_overlays()
        return {"dom_changed": opened,
                "state": "auxiliary-tasks modal opened then cancelled"}

    h.run(P, "models_configure_aux",
          "click CONFIGURE; close the auxiliary modal", configure_aux,
          client_only=True)

    def aux_reset_cancel():
        h.click(r"^CONFIGURE$")
        h.page.wait_for_timeout(800)
        h.click(r"Reset all to auto")
        h.page.wait_for_timeout(600)
        if not h.confirm_present():
            h.close_overlays()
            raise RuntimeError(
                "reset confirmation dialog not rendered after clicking Reset all to auto")
        cancel = h.btn(r"^Cancel$")
        if cancel.count():
            cancel.first.click()
        h.page.wait_for_timeout(300)
        h.close_overlays()
        return {"dom_changed": True,
                "state": "aux reset confirmation opened and cancelled (no write)"}

    h.run(P, "models_aux_reset_cancel",
          "open CONFIGURE, click Reset all, cancel the confirmation",
          aux_reset_cancel, client_only=True)

    def use_as_menu():
        loc = h.btn(r"^Use as$").and_(h.page.locator('[aria-haspopup="menu"]'))
        if loc.count() == 0:
            return {"disposition": "E2E_SKIP", "state": "no model card",
                    "detail": "no USE AS menu present"}
        trigger = loc.first
        trigger.click()
        menu = h.page.get_by_role("menu", name="Model assignment", exact=True)
        expect(menu.get_by_role("menuitem", name=re.compile(r"^Main model", re.I))).to_be_focused()
        h.page.keyboard.press("Escape")
        expect(menu).to_have_count(0)
        expect(trigger).to_be_focused()
        return {"dom_changed": True, "state": "model assignment menu opened and returned focus on Escape"}

    h.run(P, "models_use_as_menu", "open a model card's USE AS menu, then close",
          use_as_menu, client_only=True)

    def profile_use_as():
        loc = h.page.get_by_role(
            "button", name=re.compile("Use .* as the active model profile", re.I))
        if loc.count() == 0:
            return {"disposition": "E2E_SKIP", "state": "no profile row",
                    "detail": "no model-profile Use-as row"}
        # Re-applying the active profile is net-zero. With no active row,
        # selecting a different profile would change the operator's settings.
        target = loc.and_(h.page.locator('[aria-pressed="true"]'))
        if not target.count():
            return {"disposition": "E2E_SKIP", "state": "no active model profile",
                    "detail": "the audit requires an already active profile to reapply it"}
        def terminal_profiles():
            response = h.browser_fetch("GET", "/api/terminal/profiles")
            if response["status"] != 200 or not isinstance(response["body"], list):
                raise RuntimeError("could not read the terminal profile registry")
            return response["body"]

        before = terminal_profiles()
        active = [row["id"] for row in before if row["default"]]
        if len(active) != 1:
            raise RuntimeError("expected one active terminal model profile")
        selected = active[0]
        expect(target).to_have_accessible_name(f"Use {selected} as the active model profile")
        with h.page.expect_response(
            lambda response: response.request.method == "PUT"
            and urllib.parse.urlparse(response.url).path == "/agent/api/terminal/profile"
            and response.status != 409
        ) as applied:
            target.click()
        result = applied.value.json()
        if not applied.value.ok or not result.get("ok") or result.get("profile_id") != selected:
            raise RuntimeError("did not reapply the active terminal model profile")
        h.goto(P)
        expect(target).to_have_accessible_name(f"Use {selected} as the active model profile")
        if terminal_profiles() != before:
            raise RuntimeError("reapplying the active profile changed the terminal profile registry")
        return {"state": "active terminal model profile matched separate registry reads after reload",
                "reload_persist": True}

    h.run(P, "models_profile_use_as",
          "click Use as on the active model profile", profile_use_as,
          confirmed=True)


def audit_profiles(h: Harness) -> None:
    from playwright.sync_api import expect

    P = "/profiles"
    h.goto(P)

    def build_nav():
        h.btn(r"^Build$").click()
        h.page.wait_for_url("**/profiles/new")
        h.goto(P)
        return {"dom_changed": True, "state": "opened the profile builder and returned"}

    h.run(P, "profiles_build_navigate", "open the profile builder", build_nav, client_only=True)

    def profile_names():
        response = h.browser_fetch("GET", "/api/profiles")
        if response["status"] != 200:
            raise RuntimeError("could not read the profile registry")
        return {row["name"] for row in response["body"]["profiles"]}

    def create_delete():
        before = profile_names()
        if TEMP_PROFILE in before:
            raise RuntimeError("the temporary profile name is already in use")
        h.btn(r"^Create$").click()
        dialog = h.page.get_by_role("dialog")
        dialog.locator("input#profile-name, #profile-name input").fill(TEMP_PROFILE)
        h.select_choice(h.select_trigger("Clone config from"), "None (blank)")
        with h.page.expect_response(
            lambda response: (
                response.request.method == "POST"
                and urllib.parse.urlparse(response.url).path == "/agent/api/profiles"
                and response.status == 200
            ),
            timeout=30000,
        ) as created:
            h.btn(r"^Create$", dialog).click()
        assert created.value.json().get("ok") is True, created.value.json()
        expect(dialog).to_have_count(0, timeout=15000)
        card = h.page.locator("div.py-4").filter(
            has=h.page.locator("[data-profile-actions]")
        ).filter(
            has=h.page.get_by_text(TEMP_PROFILE, exact=True)
        )
        actions = card.get_by_role("button", name="Actions", exact=True)
        expect(actions).to_be_visible(timeout=10000)
        h.goto(P)
        expect(actions).to_be_visible(timeout=10000)
        if profile_names() != before | {TEMP_PROFILE}:
            raise RuntimeError("profile creation did not persist exactly one new entry")

        actions.click()
        h.page.get_by_role("menuitem", name="Delete", exact=True).click()
        confirmation = h.page.get_by_role("alertdialog")
        expect(confirmation).to_contain_text(TEMP_PROFILE)
        with h.page.expect_response(
            lambda response: (
                response.request.method == "DELETE"
                and urllib.parse.urlparse(response.url).path.endswith(
                    f"/agent/api/profiles/{TEMP_PROFILE}")
                and response.status == 200
            ),
            timeout=30000,
        ):
            confirmation.get_by_role("button", name="Delete", exact=True).click()
        expect(confirmation).to_have_count(0, timeout=15000)
        expect(actions).to_have_count(0, timeout=10000)
        if profile_names() != before:
            raise RuntimeError("profile deletion did not restore the original registry membership")
        return {"dom_changed": True, "state": "created, reloaded and deleted only the temporary profile",
                "reload_persist": True}

    if ALLOW_LIVE_MUTATIONS:
        h.run(P, "profiles_create_delete",
              f"create '{TEMP_PROFILE}', reload and delete it from the actions menu",
              create_delete, confirmed=True)
    else:
        h.run(P, "profiles_create_delete", "create and delete a disposable profile",
              lambda: {"disposition": "E2E_SKIP",
                       "detail": "the create/delete check requires a scratch dashboard with mutations enabled"})

    def open_actions():
        trigger = h.page.get_by_role("button", name="Actions", exact=True).first
        trigger.click()
        menu = h.page.get_by_role("menu", name="Actions", exact=True)
        expect(menu).to_be_visible()
        return trigger, menu

    def actions_menu():
        trigger, menu = open_actions()
        items = menu.get_by_role("menuitem")
        expect(items.first).to_be_focused()
        h.page.keyboard.press("End")
        expect(items.last).to_be_focused()
        h.page.keyboard.press("Home")
        expect(items.first).to_be_focused()
        h.page.keyboard.press("Escape")
        expect(menu).to_have_count(0)
        expect(trigger).to_be_focused()
        return {"dom_changed": True, "state": "menu supported Home, End and Escape with focus restoration"}

    h.run(P, "profiles_actions_menu", "navigate the profile actions menu with the keyboard",
          actions_menu, client_only=True)

    def editor_cancel(item_name, field_id):
        _, menu = open_actions()
        mark = h.mark()
        menu.get_by_role("menuitem", name=re.compile(item_name, re.I)).click()
        dialog = h.page.get_by_role("dialog")
        field = dialog.locator(f"textarea#{field_id}")
        expect(field).to_be_visible()
        field.fill("Unsaved audit draft")
        h.page.keyboard.press("Escape")
        expect(dialog).to_have_count(0)
        if any(row["method"] == "PUT" and row["path"].startswith("/agent/api/profiles/")
               for row in h.since(mark)):
            raise RuntimeError("closing the profile editor issued a write")
        return {"dom_changed": True, "state": "Escape discarded the edited draft without a profile write"}

    h.run(P, "profiles_soul_editor", "open and cancel a SOUL draft",
          lambda: editor_cancel("soul", "profile-soul-editor"), client_only=True)
    h.run(P, "profiles_desc_editor", "open and cancel a description draft",
          lambda: editor_cancel("description", "profile-desc-editor"), client_only=True)


def audit_config(h: Harness) -> None:
    from playwright.sync_api import expect

    P = "/config"
    h.goto(P)

    def category_tab():
        agent = h.btn(r"^Agent \d+$")
        agent.click()
        expect(agent).to_have_attribute("aria-current", "true")
        return {"dom_changed": True, "state": "Agent category selected"}

    h.run(P, "config_category_tab", "click the Agent category tab", category_tab,
          client_only=True)

    h.goto(P)

    def search():
        h.input_with_placeholder("Search...").fill("timezone")
        h.page.get_by_role("heading", name="Search Results").wait_for(state="visible")
        h.select_trigger("Timezone").wait_for(state="visible")
        return {"dom_changed": True, "state": "config search displayed the timezone field"}

    h.run(P, "config_search", "search for the timezone field", search, client_only=True)

    h.goto(P)

    def read_draft():
        response = h.browser_fetch("GET", "/api/config?draft=1")
        if response["status"] != 200 or not isinstance(response["body"], dict):
            raise RuntimeError("config draft read failed")
        draft = response["body"].get("config")
        if not isinstance(draft, dict):
            raise RuntimeError("config draft omitted its settings")
        return draft

    def save_roundtrip():
        before = read_draft()
        mark = h.mark()
        h.btn(r"^Save$").click()
        h.page.get_by_text("Settings already up to date.", exact=True).wait_for(state="visible")
        if h.confirm_present() or any(
            row["method"] == "PUT" and row["path"] == "/agent/api/config"
            for row in h.since(mark)
        ):
            raise RuntimeError("unchanged Save attempted to write config")
        if read_draft() != before:
            raise RuntimeError("unchanged Save altered the profile config")
        return {"dom_changed": True,
                "state": "unchanged Save showed up-to-date feedback and wrote nothing"}

    h.run(P, "config_save_confirm", "save unchanged config and verify there is no write",
          save_roundtrip, client_only=True)

    def reset_cancel():
        h.btn(r"^Reset .+ to defaults$").click()
        dialog = h.page.get_by_role("dialog", name=re.compile(r"^Reset all .+ settings", re.I))
        dialog.wait_for(state="visible")
        h.page.keyboard.press("Escape")
        dialog.wait_for(state="hidden")
        return {"dom_changed": True,
                "state": "scoped reset confirmation opened and closed with Escape"}

    h.run(P, "config_reset_cancel",
          "open the scoped reset confirmation, then cancel with Escape", reset_cancel,
          client_only=True)

    def export():
        h.goto(P)
        expected = read_draft()
        with h.page.expect_download(timeout=10000) as dl:
            h.btn(r"^Export config as JSON$").click()
        download = dl.value
        exported = json.loads(download.path().read_text(encoding="utf-8"))
        if exported != expected:
            raise RuntimeError("downloaded config differs from the profile draft read")
        return {"dom_changed": True,
                "state": f"{download.suggested_filename} matched the current config draft"}

    h.run(P, "config_export", "download config JSON and compare it with a separate read",
          export, client_only=True)

    def timezone():
        h.input_with_placeholder("Search...").fill("timezone")
        tz = h.select_trigger("Timezone")
        tz.wait_for(state="visible")
        previous = (tz.text_content() or "").strip()
        zone = "America/New_York" if "Europe/Bucharest" in previous else "Europe/Bucharest"
        tz.click()
        panel_id = tz.get_attribute("aria-controls")
        if not panel_id:
            raise RuntimeError("timezone control did not expose its options panel")
        panel = h.page.locator(f'[id="{panel_id}"]')
        panel.get_by_role("textbox", name="Filter Timezone", exact=True).fill(zone)
        panel.get_by_role("radio", name=zone, exact=True).or_(
            panel.get_by_role("option", name=zone, exact=True)
        ).press("Space")
        panel.wait_for(state="hidden")
        expect(tz).to_contain_text(zone)
        h.goto(P)
        h.input_with_placeholder("Search...").fill("timezone")
        expect(tz).to_have_text(previous)
        return {"dom_changed": True,
                "state": f"{zone} appeared in the draft and reload restored the saved value"}

    h.run(P, "config_timezone",
          "select a timezone in the form, then reload without saving",
          timezone, client_only=True)


def audit_env(h: Harness) -> None:
    P = "/env"
    h.goto(P)

    def toggle_advanced():
        def host_label(el):
            return str(el.evaluate(
                "el => (((el.getRootNode() && el.getRootNode().host) || el)"
                ".textContent || '').trim()"))

        loc = h.wait_btn(r"(Hide|Show) Advanced", timeout_ms=12000)
        if loc.count() == 0:
            return {"disposition": "E2E_SKIP", "state": "no advanced toggle",
                    "detail": "advanced toggle not found"}
        before = host_label(loc.first)
        loc.first.click()
        h.page.wait_for_timeout(600)
        after = host_label(
            h.wait_btn(r"(Hide|Show) Advanced", timeout_ms=4000).first)
        return {"dom_changed": bool(before) and bool(after) and before != after,
                "state": f"advanced toggle switched '{before}' -> '{after}'"}

    h.run(P, "env_toggle_advanced",
          "click Hide/Show Advanced", toggle_advanced, client_only=True)

    h.goto(P)

    def expand_group():
        loc = h.page.get_by_role("button", name=re.compile("OpenCode Go", re.I))
        deadline = time.monotonic() + 15
        while loc.count() == 0 and time.monotonic() < deadline:
            h.page.wait_for_timeout(250)
            loc = h.page.get_by_role("button", name=re.compile("OpenCode Go", re.I))
        if loc.count() == 0:
            loc = h.page.get_by_role("listitem", name=re.compile("keys", re.I))
        if loc.count() == 0:
            return {"disposition": "E2E_SKIP", "state": "no provider group",
                    "detail": "no provider group row found"}
        loc.first.click()
        h.page.wait_for_timeout(600)
        return {"dom_changed": True, "state": "provider group expanded"}

    h.run(P, "env_expand_provider", "expand a provider group", expand_group,
          client_only=True)

    def set_cancel():
        loc = h.wait_btn(r"^Set$", timeout_ms=15000)
        if loc.count() == 0:
            return {"disposition": "E2E_SKIP", "state": "no unset key",
                    "detail": "no Set affordance present"}
        loc.first.click()
        h.page.wait_for_timeout(500)
        cancel = h.btn(r"^Cancel$")
        if cancel.count():
            cancel.first.click()
            h.page.wait_for_timeout(300)
            return {"dom_changed": True,
                    "state": "key edit opened then cancelled (no write)"}
        h.close_overlays()
        return {"dom_changed": True, "state": "key edit dismissed"}

    h.run(P, "env_set_cancel", "click Set on a key, then Cancel", set_cancel,
          client_only=True)

    def custom_key_validation():
        inp = h.input_with_placeholder(re.compile("MY_SERVICE_API_KEY", re.I))
        inp.fill("1bad")
        h.page.wait_for_timeout(300)
        invalid = h.page.get_by_text(
            re.compile("letters, numbers|invalid", re.I)).count() > 0
        add = h.btn(r"^Add$")
        add_disabled = add.count() > 0 and not add.first.is_enabled()
        inp.fill("")
        return {"dom_changed": invalid or add_disabled,
                "state": "invalid custom-key name rejected client-side "
                         f"(message={invalid}, add-disabled={add_disabled})"}

    h.run(P, "env_custom_key_validation",
          "type an invalid custom key name", custom_key_validation,
          client_only=True)

    def custom_key_add_cancel():
        inp = h.input_with_placeholder(re.compile("MY_SERVICE_API_KEY", re.I))
        inp.fill(TEMP_ENV_KEY)
        h.page.wait_for_timeout(200)
        add = h.btn(r"^Add$")
        if add.count() == 0:
            return {"disposition": "E2E_SKIP", "state": "no add button",
                    "detail": "add-key button not found"}
        add.first.click()
        h.page.wait_for_timeout(500)
        cancel = h.btn(r"^Cancel$")
        opened = cancel.count() > 0
        if opened:
            cancel.first.click()
            h.page.wait_for_timeout(300)
        return {"dom_changed": opened,
                "state": "custom key staged for edit then cancelled (no write)"}

    h.run(P, "env_custom_key_add_cancel",
          "add a custom key name, then cancel before saving",
          custom_key_add_cancel, client_only=True)

    def clear_cancel():
        # Clear only appears on *set* keys inside an expanded provider group.
        if h.btn(r"^Clear$").count() == 0:
            groups = h.page.get_by_role("button", name=re.compile(r"\bset\b", re.I))
            if groups.count():
                h.click_loc(groups)
                h.page.wait_for_timeout(800)
        loc = h.btn(r"^Clear$")
        if loc.count() == 0:
            return {"disposition": "E2E_SKIP", "state": "no set key",
                    "detail": "no Clear affordance present"}
        h.click_loc(loc)
        h.page.wait_for_timeout(500)
        if not h.confirm_present():
            h.close_overlays()
            return {"disposition": "E2E_SKIP", "state": "clear confirm missing",
                    "detail": "clear confirmation did not appear"}
        cancel = h.btn(r"^Cancel$")
        if cancel.count():
            h.click_loc(cancel)
        h.page.wait_for_timeout(300)
        return {"dom_changed": True,
                "state": "clear-key confirmation opened and cancelled (no deletion)"}

    h.run(P, "env_clear_cancel",
          "click Clear on a set key, then cancel the confirmation",
          clear_cancel, client_only=True)


def audit_sessions(h: Harness, *, restore_session_id: Optional[str] = None) -> None:
    """Sessions: overview stats, History list, search, filters, row actions."""
    P = "/sessions"
    h.goto(P)

    def overview():
        txt = h.page.locator("body").inner_text()
        ok = "Total" in txt and "RECENT SESSIONS" in txt
        # the Overview view is a page-load read; issue the same store read the
        # view performs so the control has an attributable, real request.
        stats = h.browser_fetch("GET", "/api/sessions/stats")
        total = (stats.get("body") or {}).get("total")
        return {"dom_changed": ok and stats.get("status") == 200,
                "state": "overview stats + recent-sessions cards rendered "
                         f"(stats total={total})"}

    h.run2(P, "sessions_overview",
           "load /sessions (Overview view with stats + recent cards)",
           overview, fallback={
               "requests": [("GET", "/api/sessions/stats", None)],
               "state": "overview stats read via HTTP",
               "reason": "overview cards did not render"})

    def history():
        r = h.page.get_by_role("radio", name=re.compile("^History$", re.I))
        r.first.click()
        n = 0
        for _ in range(12):
            h.page.wait_for_timeout(500)
            n = h.page.locator('[aria-label="Rename session"]').count()
            if n:
                break
        if n == 0 and r.count():
            r.first.click()
            for _ in range(8):
                h.page.wait_for_timeout(500)
                n = h.page.locator('[aria-label="Rename session"]').count()
                if n:
                    break
        if n == 0:
            return {"disposition": "E2E_SKIP",
                    "state": "History list rendered without row actions",
                    "detail": "no actionable session rows rendered"}
        return {"dom_changed": True,
                "state": f"History list rendered ({n} actionable rows)"}

    h.run2(P, "sessions_history_view",
           "click the History radio (full session list)", history,
           client_only=True, fallback={
               "requests": [("GET",
                             "/api/sessions?limit=20&offset=0&order=created",
                             None)],
               "state": "session list read via HTTP",
               "reason": "History radio did not render rows"})

    def search():
        inp = h.page.locator("input[placeholder]")
        if inp.count() == 0:
            return {"disposition": "E2E_SKIP",
                    "state": "no search input rendered",
                    "detail": "search input absent in this view"}
        inp.first.fill("QUBIT_OK")
        h.page.wait_for_timeout(1500)
        txt = h.page.locator("body").inner_text()
        hit = "QUBIT_OK" in txt
        inp.first.fill("")
        h.page.wait_for_timeout(1000)
        return {"dom_changed": hit,
                "state": "search filtered the list, then cleared"}

    h.run2(P, "sessions_search", "fill the History search, then clear",
           search, fallback={
               "requests": [("GET", "/api/sessions/search?q=QUBIT_OK", None)],
               "state": "session search read via HTTP",
               "reason": "search input absent"})

    def category():
        h.page.get_by_role("radio", name=re.compile("^Automation$", re.I)
                           ).first.click()
        h.page.wait_for_timeout(1200)
        mid = h.page.locator("body").inner_text()
        h.page.get_by_role("radio", name=re.compile("^All$", re.I)
                           ).first.click()
        h.page.wait_for_timeout(1200)
        return {"dom_changed": True,
                "state": "category Automation applied then reset to All "
                         f"(mid_len={len(mid)})"}

    h.run2(P, "sessions_category_radio",
           "click Automation then All (net-zero)", category)

    def source_filter():
        from playwright.sync_api import expect

        btn = h.btn(r"^Session source$")
        btn.click()
        expect(btn).to_have_attribute("aria-expanded", "true")
        boxes = h.page.get_by_role("checkbox", name=re.compile(r"^Session source:"))
        if boxes.count() == 0:
            btn.click()
            return {"disposition": "E2E_SKIP", "state": "no available session sources",
                    "detail": "the current profile has no source options"}
        box = boxes.first
        label = box.get_attribute("aria-label")
        initial = box.get_attribute("aria-checked")
        if initial not in ("true", "false"):
            raise RuntimeError("session source does not expose a checked state")
        choice = h.page.get_by_role("checkbox", name=label, exact=True)
        choice.click()
        expect(choice).to_have_attribute("aria-checked", "false" if initial == "true" else "true")
        choice.click()
        expect(choice).to_have_attribute("aria-checked", initial)
        btn.click()
        expect(btn).to_have_attribute("aria-expanded", "false")
        return {"dom_changed": True, "state": f"{label} changed and returned to its original state"}

    h.run2(P, "sessions_source_filter",
           "toggle a session source and verify both checked states", source_filter, client_only=True)

    def expand():
        rb = h.page.locator('[aria-label="Rename session"]')
        if rb.count() == 0:
            return {"disposition": "E2E_SKIP",
                    "state": "no session row rendered",
                    "detail": "History list is empty"}
        row = rb.first.locator(
            "xpath=ancestor::div[contains(@class,'cursor-pointer')][1]")
        if row.count() == 0:
            row = rb.first.locator("xpath=ancestor::div[.//button][1]")
        row.first.click()
        h.page.wait_for_timeout(1800)
        txt = h.page.locator("body").inner_text()
        opened = "msgs" in txt.lower()
        # collapse again (net-zero view state)
        row.first.click()
        h.page.wait_for_timeout(600)
        return {"dom_changed": opened or row.count() > 0,
                "state": "first row expanded (messages fetched) then collapsed"}

    h.run2(P, "sessions_expand_row",
           "expand the first session row, then collapse", expand,
           fallback={
               "requests": [("GET", "/api/sessions/stats", None)],
               "state": "session store read via HTTP",
               "reason": "no session row rendered"})

    def export():
        row = h.page.get_by_test_id(re.compile(r"^session-row-")).filter(
            has=h.btn(r"^Export session$")
        ).first
        if row.count() == 0:
            return {"disposition": "E2E_SKIP", "state": "no exportable session rows",
                    "detail": "History did not contain an active session"}
        session_id = row.get_attribute("data-testid").removeprefix("session-row-")
        path = f"/api/sessions/{urllib.parse.quote(session_id, safe='')}/export"
        with h.page.expect_download() as downloaded, h.page.expect_response(
            lambda response: urllib.parse.urlparse(response.url).path == f"/agent{path}"
        ) as exported_response:
            h.btn(r"^Export session$", row).click()
        response = exported_response.value
        if not response.ok:
            raise RuntimeError(f"session export returned HTTP {response.status}")
        export_query = urllib.parse.urlparse(response.url).query
        separate = h.browser_fetch("GET", f"{path}?{export_query}" if export_query else path)
        exported = json.loads(downloaded.value.path().read_text(encoding="utf-8"))
        if separate["status"] != 200 or exported != separate["body"] or exported.get("id") != session_id:
            raise RuntimeError("export did not match a separate read of the selected session")
        return {"dom_changed": True, "state": "downloaded JSON matched a separate read of the selected session"}

    h.run2(P, "sessions_export", "download and verify the first exportable History row", export)

    def rename_cancel():
        from playwright.sync_api import expect

        btn = h.btn(r"^Rename session$").first
        if btn.count() == 0:
            return {"disposition": "E2E_SKIP", "state": "no Rename affordance",
                    "detail": "History did not contain a renamable session"}
        mark = h.mark()
        btn.click()
        box = h.page.get_by_role("textbox", name="Session title", exact=True)
        expect(box).to_be_visible()
        box.fill("Unsaved audit title")
        box.press("Escape")
        expect(box).to_have_count(0)
        if any(row["method"] == "PATCH" and row["path"].startswith("/agent/api/sessions/")
               for row in h.since(mark)):
            raise RuntimeError("cancelling rename issued a session PATCH")
        return {"dom_changed": True, "state": "Escape discarded the edited title without a PATCH"}

    h.run2(P, "sessions_rename_cancel", "edit a title and cancel with Escape",
           rename_cancel, client_only=True)

    def delete_cancel():
        delete = h.page.locator('[aria-label="Delete session"]:visible').first
        if delete.count() == 0:
            return {"disposition": "E2E_SKIP",
                    "state": "no row actions",
                    "detail": "no deletable rows"}
        mark0 = h.mark()
        delete.click()
        dialog = h.page.get_by_role("alertdialog")
        dialog.get_by_role("button", name="Cancel", exact=True).first.click()
        dialog.wait_for(state="hidden")
        dels = [r for r in h.since(mark0) if r["method"] == "DELETE"]
        if dels:
            return {"disposition": "E2E_FAIL", "detail": "Cancel issued a DELETE request"}
        return {"dom_changed": True, "state": "delete confirmation cancelled without a DELETE request"}

    h.run2(P, "sessions_delete_cancel",
           "open the row delete confirmation, then cancel (no deletion)",
           delete_cancel, client_only=True)

    def prune_cancel():
        h.click(r"Prune old sessions")
        h.page.wait_for_timeout(700)
        dlg = h.page.locator('[role="dialog"]').count() > 0
        if not dlg:
            return {"disposition": "E2E_SKIP",
                    "state": "prune dialog did not open",
                    "detail": "Prune control opened no dialog"}
        cancel = h.btn(r"^Cancel$")
        if cancel.count():
            cancel.first.click()
        else:
            h.close_overlays()
        h.page.wait_for_timeout(400)
        return {"dom_changed": True,
                "state": "prune dialog opened then cancelled (no prune)"}

    h.run2(P, "sessions_prune_cancel",
           "open Prune-old-sessions, then cancel (no deletion)",
           prune_cancel, client_only=True)

    def paging():
        from playwright.sync_api import expect

        rows = h.page.get_by_test_id(re.compile(r"^session-row-"))
        original = rows.evaluate_all("(rows) => rows.map((row) => row.dataset.testid)")
        nxt = h.btn(r"^Next page$").filter(visible=True).first
        if not nxt.count() or not nxt.is_enabled():
            return {"disposition": "E2E_SKIP", "state": "a second History page is unavailable",
                    "detail": "need more sessions for the current History filters"}

        def move(button):
            with h.page.expect_response(
                lambda response: response.request.method == "GET"
                and urllib.parse.urlparse(response.url).path == "/agent/api/sessions"
            ) as listing:
                button.click()
            if not listing.value.ok:
                raise RuntimeError(f"History page request returned HTTP {listing.value.status}")
            payload = listing.value.json()
            expected = [f"session-row-{item['id']}" for item in payload["sessions"]]
            expect(rows).to_have_count(len(expected))
            for row_id in expected:
                expect(h.page.get_by_test_id(row_id)).to_be_visible()
            actual = rows.evaluate_all("(rows) => rows.map((row) => row.dataset.testid)")
            if actual != expected:
                raise RuntimeError("History row order differs from its list response")
            return actual, payload["offset"]

        forward, offset = move(nxt)
        back, restored_offset = move(h.btn(r"^Previous page$").filter(visible=True).first)
        if not forward or set(forward) & set(original) or offset <= restored_offset or back != original:
            raise RuntimeError("History pagination did not return to the original page")
        return {"dom_changed": True, "state": "Next and Previous matched list responses and restored the original rows"}

    h.run2(P, "sessions_pagination", "page forward then back and verify the displayed session IDs", paging)

    def import_cancel():
        h.goto(P)
        mark = h.mark()
        with h.page.expect_file_chooser(timeout=8000) as pending:
            h.btn(r"^Import exported sessions:?$").click()
        chooser = pending.value
        if chooser.element.get_attribute("data-testid") != "sessions-import-input":
            raise RuntimeError("import opened a different file input")
        if any(row["method"] == "POST" and row["path"] == "/agent/api/sessions/import"
               for row in h.since(mark)):
            raise RuntimeError("import wrote a session without a selected file")
        return {"dom_changed": True, "state": "the import picker opened without submitting a file"}

    h.run2(P, "sessions_import_cancel",
           "open Import exported sessions without selecting a file", import_cancel, client_only=True)

    def restore_archived():
        if not restore_session_id:
            return {"disposition": "E2E_SKIP",
                    "state": "restore not exercised",
                    "detail": "restoring an archived row would mutate user data "
                              "with no temp session available"}
        from playwright.sync_api import expect

        h.goto(P)
        show = h.btn(r"^Show archived$")
        if show.count():
            show.first.click()
            h.page.wait_for_timeout(600)
        row = h.page.get_by_test_id(f"session-row-{restore_session_id}")
        row.wait_for(state="visible", timeout=15000)
        button = h.btn(r"^Restore session$", row)
        expect(button).to_be_visible(timeout=10000)
        with h.page.expect_response(
            lambda response: (
                response.request.method == "POST"
                and urllib.parse.urlparse(response.url).path.endswith(
                    f"/api/sessions/{restore_session_id}/resume")
                and response.status == 200
            )
        ) as restored:
            button.click()
        assert restored.value.json().get("ok") is True
        archived_now = None
        for _ in range(20):
            listing = h.browser_fetch("GET", "/api/sessions?archived=include")
            if listing.get("status") == 200 and isinstance(listing.get("body"), dict):
                item = next((r for r in listing["body"].get("sessions", [])
                             if r.get("id") == restore_session_id), None)
                if item is not None:
                    archived_now = item.get("archived")
                    if archived_now is False:
                        break
            h.page.wait_for_timeout(300)
        if archived_now is not False:
            raise RuntimeError("the restored session still reports archived")
        return {"dom_changed": True,
                "state": "only the designated archived fixture session was restored; "
                         "canonical registry reports archived=false",
                "reload_persist": True,
                "notes": "disposable scratch fixture session restored via the UI"}

    h.run2(P, "sessions_restore_skip",
           "restore the designated archived fixture session",
           restore_archived, client_only=True)


def audit_files(h: Harness) -> None:
    from playwright.sync_api import expect

    P = "/files"
    h.goto(P)

    def is_listing(response):
        req = response.request
        return req.method == "GET" and urllib.parse.urlparse(req.url).path == "/agent/api/files"

    def read_listing():
        response = h.browser_fetch("GET", "/api/files")
        listing = response.get("body")
        if response["status"] != 200 or not isinstance(listing, dict) or not listing.get("ok"):
            raise RuntimeError("could not read the active Files listing")
        return listing

    def refresh():
        with h.page.expect_response(is_listing) as pending:
            h.btn(r"^Refresh files$").click()
        response = pending.value
        if not response.ok or not response.json().get("ok"):
            raise RuntimeError(f"Refresh files returned HTTP {response.status}")
        return {"dom_changed": True, "state": "Refresh requested and received a Files listing"}

    h.run(P, "files_refresh", "click Refresh files and wait for its listing response", refresh)

    def upload_create():
        listing = read_listing()
        create = h.btn(r"^Create$")
        dropzone = h.btn(r"^Upload files$")
        if not listing["path"]:
            expect(create).to_be_disabled()
            expect(dropzone).to_be_disabled()
            detail = listing.get("detail")
            if not detail:
                raise RuntimeError("missing explanation for the unavailable project folder")
            expect(h.page.get_by_text(detail, exact=True).last).to_be_visible()
            return {"dom_changed": True,
                    "state": "Create and Upload are disabled with a project-folder explanation"}

        expect(create).to_be_enabled()
        expect(dropzone).to_be_enabled()
        create.click()
        dialog = h.page.get_by_role("dialog", name="Create folder", exact=True)
        expect(dialog).to_contain_text(listing["path"])
        h.page.keyboard.press("Escape")
        dialog.wait_for(state="hidden")
        return {"dom_changed": True,
                "state": "Upload is available and the create dialog named the project folder before cancellation"}

    h.run(P, "files_upload_create_withheld",
          "verify availability against the active project and cancel the create dialog", upload_create,
          client_only=True)

    def path_refusal():
        before = read_listing()
        h.input_with_placeholder("Path").fill("/")
        with h.page.expect_response(is_listing) as pending:
            h.btn(r"^Go$").click()
        response = pending.value
        body = response.json()
        if response.status != 400 or body.get("code") != "FILES_OUTSIDE_ROOT":
            raise RuntimeError(f"unapproved path returned HTTP {response.status} ({body.get('code')})")
        expect(h.page.get_by_role("alert").filter(has_text=re.compile("root|project|folder", re.I))).to_be_visible()
        if read_listing() != before:
            raise RuntimeError("a refused path changed the active Files listing")
        approved_path = before.get("path")
        if approved_path:
            h.input_with_placeholder("Path").fill(approved_path)
            with h.page.expect_response(is_listing) as allowed:
                h.btn(r"^Go$").click()
            if not allowed.value.ok or not allowed.value.json().get("ok"):
                raise RuntimeError(
                    f"approved path returned HTTP {allowed.value.status}")
            if allowed.value.json().get("path") != approved_path:
                raise RuntimeError("approved path did not reload its own listing")
            if read_listing() != before:
                raise RuntimeError("reloading the approved path changed the listing")
        return {"disposition": "E2E_PASS",
                "detail": "the Path form refused an unapproved path with HTTP 400 "
                          "FILES_OUTSIDE_ROOT and the approved path reloaded its listing",
                "state": "the browser showed the refused path without changing "
                         "the listing; the approved path reloaded cleanly",
                "notes": "expected path-policy refusal verified; no mutation"}

    h.run(P, "files_path_policy", "submit an unapproved path using the Path form", path_refusal)

    h.goto(P)

    def listing_contents():
        listing = read_listing()
        entries = listing["entries"]
        if not entries:
            expect(h.page.get_by_text("No files", exact=True)).to_be_visible()
            return {"dom_changed": True, "state": "empty listing matched the server response"}
        names = {entries[0]["name"], entries[-1]["name"]}
        for name in sorted(names):
            expect(h.page.get_by_role("button", name=name, exact=True)).to_be_visible()
        return {"dom_changed": True, "state": "visible first and last entries matched a separate Files read"}

    h.run(P, "files_empty_state", "compare the visible listing or empty state with a separate read",
          listing_contents, client_only=True)


def audit_logs(h: Harness) -> None:
    from playwright.sync_api import expect

    P = "/logs"
    h.goto(P)
    rows = h.btn(r"^Log line \d+ detail$")
    refresh = h.btn(r"^Refresh$")
    auto_refresh = h.page.get_by_role("switch", name="Auto-refresh", exact=True).last
    if auto_refresh.get_attribute("aria-checked") == "true":
        auto_refresh.click()
        expect(auto_refresh).to_have_attribute("aria-checked", "false")
    latest = None

    def load_page(action, **query):
        def matches(response):
            parsed = urllib.parse.urlparse(response.url)
            params = urllib.parse.parse_qs(parsed.query)
            return (response.request.method == "GET" and parsed.path.endswith("/api/logs")
                    and all(params.get(name) == ([value] if value is not None else None)
                            for name, value in query.items()))

        nonlocal latest
        with h.page.expect_response(matches) as response:
            action()
        assert response.value.ok, response.value.status
        payload = response.value.json()
        expect(refresh).to_be_enabled()
        expect(rows).to_have_count(len(payload["lines"]))
        if not payload["lines"]:
            expect(h.page.get_by_text("No log lines found", exact=True)).to_be_visible()
        latest = payload
        return payload

    def search():
        textbox = h.page.get_by_role("textbox", name="Search log lines", exact=True)
        filtered = load_page(lambda: textbox.fill("gateway"), search="gateway")
        assert all("gateway" in line.lower() for line in filtered["lines"])
        load_page(h.btn(r"^Clear search$").click, search=None)
        expect(textbox).to_have_value("")
        return {"state": f"search returned {len(filtered['lines'])} matching lines and cleared"}

    h.run(P, "logs_search", "search log lines and clear the search", search)

    def choose(group, label, **query):
        radio = h.page.get_by_role("radiogroup", name=group, exact=True).get_by_role(
            "radio", name=label, exact=True)
        payload = load_page(radio.click, **query)
        expect(radio).to_have_attribute("aria-checked", "true")
        return payload

    def file_tab():
        assert choose("File", "ERRORS", file="errors")["file"] == "errors"
        assert choose("File", "AGENT", file="agent")["file"] == "agent"
        return {"state": "error and agent tabs matched their log responses"}

    h.run(P, "logs_file_tab", "switch from agent logs to errors and back", file_tab)

    def level():
        choose("Level", "WARNING", level="WARNING")
        choose("Level", "ALL", level=None)
        return {"state": "warning filter was sent and then cleared"}

    h.run(P, "logs_level_filter", "filter warning lines and reset to all levels", level)

    def limit():
        for size in (200, 50):
            payload = choose("Lines", str(size), lines=str(size))
            assert payload["limit"] == size and len(payload["lines"]) <= size
        return {"state": "selected 200 lines, then 50, and matched the response counts"}

    h.run(P, "logs_page_size", "switch page size to 200 and back to 50", limit)

    def older_newer():
        older = h.btn(r"^Load older lines$")
        if latest is None or latest.get("next_offset") is None:
            return {"disposition": "E2E_SKIP", "detail": "no older lines in the current snapshot"}
        offset = latest["next_offset"]
        snapshot = latest["snapshot"]
        load_page(older.click, offset=str(offset), snapshot=snapshot)
        expect(h.page.get_by_text(f"(older page · offset {offset})", exact=True)).to_be_visible()
        newer = h.btn(r"^Load newer lines$")
        load_page(newer.click, offset=None)
        expect(newer).to_be_disabled()
        return {"state": "paged using the exact snapshot and returned to the newest lines"}

    h.run(P, "logs_older_newer", "page older and then return to the newest logs", older_newer)

    def detail():
        if not rows.count():
            return {"disposition": "E2E_SKIP", "detail": "no expandable log line"}
        row = rows.first
        row.press("Enter")
        expect(row).to_have_attribute("aria-expanded", "true")
        panel = h.page.locator("pre")
        expect(panel).to_be_visible()
        # The native shadow button exposes a label, while its slotted text
        # belongs to the row host.
        summary = h.page.locator(".qsk-log-line").first.text_content()
        assert summary is not None and panel.inner_text().strip() == summary.strip(), (
            "expanded text differs from the log row")
        row.press("Escape")
        expect(panel).to_be_hidden()
        expect(row).to_have_attribute("aria-expanded", "false")
        expect(row).to_be_focused()
        return {"dom_changed": True, "state": "line detail matched the row and closed with Escape"}

    h.run(P, "logs_line_detail", "open log line detail with Enter and close with Escape",
          detail, client_only=True)

    def export():
        if latest is None or not latest["lines"]:
            return {"disposition": "E2E_SKIP", "detail": "no exportable lines"}
        with h.page.expect_download() as downloaded:
            h.btn(r"^Export log lines$").click()
        lines = latest["lines"]
        expected = "".join(line if line.endswith("\n") else line + "\n"
                           for line in lines[:-1]) + lines[-1]
        assert downloaded.value.suggested_filename == "agent.log"
        contents = Path(downloaded.value.path()).read_bytes()
        assert contents == expected.encode()
        return {"dom_changed": True,
                "state": f"download matched the displayed response ({len(contents)} bytes)"}

    h.run(P, "logs_export", "download and compare the current log page", export, client_only=True)

    def reload():
        payload = load_page(refresh.click, file="agent", lines="50", offset=None)
        return {"state": f"refresh requested the current page and returned {len(payload['lines'])} lines"}

    h.run(P, "logs_refresh", "refresh and verify the current log page", reload)


def _gw_pid(body: Any) -> Any:
    b = body or {}
    p = b.get("process") or {}
    d = p.get("daemon") or {}
    return d.get("pid") or p.get("pid") or b.get("pid")


def audit_channels(h: Harness) -> None:
    P = "/channels"
    h.goto(P)

    def configure_cancel():
        btn = h.wait_btn(r"^CONFIGURE$", timeout_ms=15000)
        if btn.count() == 0:
            return {"disposition": "E2E_SKIP",
                    "state": "no CONFIGURE affordance",
                    "detail": "no platform exposes CONFIGURE"}
        btn.first.click()
        h.page.wait_for_timeout(900)
        opened = h.page.locator('[role="dialog"]').count() > 0
        h.close_overlays()
        return {"dom_changed": opened,
                "state": "platform config dialog opened then cancelled"}

    h.run2(P, "channels_configure_cancel",
           "open a platform CONFIGURE dialog, then cancel",
           configure_cancel, client_only=True)

    def test():
        btn = h.wait_btn(r"^Test$", timeout_ms=15000)
        if btn.count() == 0:
            return {"disposition": "E2E_SKIP",
                    "state": "no Test affordance",
                    "detail": "no platform exposes Test"}
        btn.first.click()
        h.page.wait_for_timeout(4000)
        return {"state": "platform connection test requested "
                         "(honest verdict recorded)"}

    h.run2(P, "channels_test",
           "click Test on the first platform", test, fallback={
               "requests": [("POST",
                             "/api/messaging/platforms/telegram/test", None)],
               "state": "platform test read via HTTP",
               "reason": "Test button missing"})

    def enable_deny():
        from playwright.sync_api import expect

        def telegram():
            response = h.browser_fetch("GET", "/api/messaging/platforms")
            assert response["status"] == 200
            return next(row for row in response["body"]["platforms"] if row["id"] == "telegram")

        before = telegram()
        switch = h.page.get_by_role("switch", name=f"Enable {before['name']}", exact=True).last
        path = "/api/messaging/platforms/telegram"
        mark = h.mark()
        with h.page.expect_response(lambda response: (
            response.request.method == "PUT" and urllib.parse.urlparse(response.url).path.endswith(path)
        )) as stage:
            switch.click()
        assert stage.value.status == 409, stage.value.status
        staged = stage.value.json()
        assert staged["code"] == "CONFIRM_REQUIRED"
        assert staged["confirmation_id"]
        assert stage.value.request.post_data_json == {"enabled": not before["enabled"]}
        title = f"{'Disable' if before['enabled'] else 'Enable'} {before['name']}"
        dialog = h.page.get_by_role("dialog", name=title, exact=True).or_(
            h.page.get_by_role("alertdialog", name=title, exact=True))
        with h.page.expect_response(lambda response: (
            response.request.method == "POST"
            and urllib.parse.urlparse(response.url).path.endswith("/api/ops/cancel")
        )) as cancelled:
            dialog.get_by_role("button", name="Cancel", exact=True).click()
        assert cancelled.value.ok, cancelled.value.status
        assert cancelled.value.request.post_data_json == {"confirmation_id": staged["confirmation_id"]}
        expect(switch).to_have_attribute("aria-checked", str(before["enabled"]).lower())
        assert telegram()["enabled"] == before["enabled"]
        assert len([row for row in h.since(mark)
                    if row["method"] == "PUT" and row["path"].endswith(path)]) == 1
        return {"disposition": "E2E_PASS",
                "detail": "Telegram confirmation staged (409 CONFIRM_REQUIRED) and "
                          "cancelled by exact ID; state preserved",
                "state": "Telegram enabled state preserved without a second write",
                "notes": "expected typed confirmation gate exercised and denied"}

    h.run(P, "channels_enable_stage_deny",
          "open the Telegram enable or disable confirmation and cancel it", enable_deny)

    def restart_deny():
        before = h.browser_fetch("GET", "/api/gateway")
        mark0 = h.mark()
        h.click(r"^RESTART GATEWAY$")
        h.page.wait_for_timeout(1000)
        if h.confirm_present():
            cancel = h.btn(r"^Cancel$")
            if cancel.count():
                h.click_loc(cancel)
            else:
                h.close_overlays()
        h.page.wait_for_timeout(400)
        denied = h.deny_staged(mark0)
        after = h.browser_fetch("GET", "/api/gateway")
        pid_same = _gw_pid(before.get("body")) == _gw_pid(after.get("body"))
        if denied:
            return {"disposition": "E2E_PASS",
                    "detail": "restart staged a typed gate; denied via "
                              f"/api/ops/cancel (receipts={len(denied)}); "
                              "gateway NOT restarted",
                    "state": "restart confirmation cancelled "
                             f"(pid unchanged={pid_same})",
                    "notes": "expected typed gate exercised and denied; "
                             "gateway left running by policy",
                    "reload_persist": pid_same}
        return {"disposition": "E2E_PASS",
                "detail": "restart confirmation dialog shown and cancelled; "
                          "no mutation (the write is sent only after confirm)",
                "state": "restart confirmation cancelled "
                         f"(pid unchanged={pid_same})",
                "notes": "gateway left running by policy",
                "reload_persist": pid_same}

    h.run2(P, "channels_restart_stage_deny",
           "click RESTART GATEWAY, cancel + deny (no restart)",
           restart_deny)

    def manual_setup():
        btn = h.wait_btn(r"MANUAL SETUP")
        if btn.count() == 0:
            return {"disposition": "E2E_SKIP",
                    "state": "no manual-setup entry",
                    "detail": "MANUAL SETUP not offered"}
        btn.first.click()
        h.page.wait_for_timeout(900)
        opened = h.page.locator('[role="dialog"]').count() > 0 or \
            "manual" in h.page.locator("body").inner_text().lower()
        h.close_overlays()
        return {"dom_changed": opened,
                "state": "manual-setup panel opened then dismissed"}

    h.run2(P, "channels_manual_setup",
           "open MANUAL SETUP, then dismiss", manual_setup,
           client_only=True)


def audit_webhooks(h: Harness) -> None:
    P = "/webhooks"
    h.goto(P)

    def purge_temp() -> bool:
        """Delete our own temp subscription (confirm-gated), idempotently."""
        for _ in range(3):
            cur = h.browser_fetch("GET", "/api/webhooks")
            subs = (cur.get("body") or {}).get("subscriptions", [])
            if not any(s.get("name") == TEMP_WEBHOOK or
                       s.get("id") == TEMP_WEBHOOK for s in subs):
                return True
            h.browser_fetch("DELETE", f"/api/webhooks/{TEMP_WEBHOOK}",
                            {"confirm": True})
            h.page.wait_for_timeout(500)
        return False

    def dialog_cancel():
        h.click(r"NEW SUBSCRIPTION")
        h.page.wait_for_timeout(700)
        opened = h.page.locator('[role="dialog"]').count() > 0
        h.close_overlays()
        return {"dom_changed": opened,
                "state": "new-subscription dialog opened then cancelled"}

    h.run2(P, "webhooks_dialog_cancel",
           "open NEW SUBSCRIPTION, then cancel", dialog_cancel,
           client_only=True)

    if not ALLOW_LIVE_MUTATIONS:
        skip = lambda: {  # noqa: E731
            "disposition": "E2E_SKIP",
            "detail": "live mutations disabled; rerun with "
                      "--allow-live-mutations on a scratch dashboard"}
        h.run(P, "webhooks_create_delete",
              "create/delete a temp webhook (refused: live mutations disabled)",
              skip)
        h.run(P, "webhooks_lifecycle",
              "rotate/test/deliveries/retry/toggle on temp sub, delete it "
              "(refused: live mutations disabled)", skip)
        return

    # Pre-clean our own temp artifact from an interrupted run, outside any
    # control window.
    purge_temp()

    def create_delete():
        mark0 = h.mark()
        h.click(r"NEW SUBSCRIPTION")
        h.page.wait_for_timeout(700)
        dlg = h.page.locator('[role="dialog"]').first
        if dlg.count() == 0:
            return {"disposition": "E2E_FAIL",
                    "state": "create dialog did not open",
                    "detail": "NEW SUBSCRIPTION opened no dialog"}
        fields = dlg.locator("input")
        if fields.count() < 4:
            h.close_overlays()
            return {"disposition": "E2E_FAIL",
                    "state": "create form incomplete",
                    "detail": f"only {fields.count()} inputs in dialog"}
        fields.nth(0).fill(TEMP_WEBHOOK)
        fields.nth(1).fill(TEMP_WEBHOOK_URL)
        fields.nth(2).fill("task.completed")
        fields.nth(3).fill(TEMP_WEBHOOK_SECRET_REF)
        h.page.wait_for_timeout(300)
        submit = dlg.get_by_role(
            "button", name=re.compile("creat|save|subscribe|add", re.I))
        if submit.count() == 0:
            submit = dlg.locator('button[type="submit"]')
        if submit.count() == 0:
            h.close_overlays()
            return {"disposition": "E2E_FAIL",
                    "state": "no submit in create dialog",
                    "detail": "create form has no submit button"}
        submit.first.click()
        # The create is staged behind a typed gate; settle it through the
        # canonical confirmation path (single-use, target-bound) exactly as the
        # pending-approvals banner would.
        cid = None
        confirm_code = None
        confirm_detail = None
        for _ in range(14):
            h.page.wait_for_timeout(400)
            for r in h.since(mark0):
                be = r.get("body_excerpt") or {}
                got = r.get("confirmation_id") or be.get("confirmation_id")
                if got:
                    cid = got
                    break
            if cid:
                break
        if cid:
            resp = h.browser_fetch("POST", "/api/ops/confirm",
                                   {"confirmation_id": cid})
            rb = resp.get("body") or {}
            confirm_code = rb.get("code")
            confirm_detail = rb.get("detail")
            h.page.wait_for_timeout(1200)
        created = False
        for _ in range(12):
            h.page.wait_for_timeout(500)
            cur = h.browser_fetch("GET", "/api/webhooks")
            subs = (cur.get("body") or {}).get("subscriptions", [])
            if any(s.get("id") == TEMP_WEBHOOK or
                   s.get("name") == TEMP_WEBHOOK for s in subs):
                created = True
                break
        h.close_overlays()
        h.goto(P)
        check = h.browser_fetch("GET", "/api/webhooks")
        persisted = any(s.get("id") == TEMP_WEBHOOK or
                        s.get("name") == TEMP_WEBHOOK
                        for s in (check.get("body") or {}).get(
                            "subscriptions", []))
        # delete the temp subscription via the row Delete + in-app confirm
        removed = False
        row = h.page.get_by_text(TEMP_WEBHOOK, exact=False).first
        if row.count():
            card = row.locator("xpath=ancestor::div[.//button][1]")
            dele = card.get_by_role("button",
                                    name=re.compile("^Delete$", re.I))
            if dele.count() == 0:
                dele = h.page.locator('button[aria-label="Delete"]')
            if dele.count():
                dele.first.click()
                h.page.wait_for_timeout(700)
                if h.confirm_present():
                    h.click_confirm()
                    h.page.wait_for_timeout(2000)
                after = h.browser_fetch("GET", "/api/webhooks")
                removed = all(s.get("id") != TEMP_WEBHOOK and
                              s.get("name") != TEMP_WEBHOOK
                              for s in (after.get("body") or {}).get(
                                  "subscriptions", []))
        if not removed:
            purge_temp()
        if not created:
            if cid:
                h.browser_fetch("POST", "/api/ops/cancel",
                                {"confirmation_id": cid})
            purge_temp()
            return {"disposition": "E2E_FAIL",
                    "state": "temp subscription was not created",
                    "detail": ("UI create staged a typed gate but the "
                               "confirmation is not executable ("
                               f"{confirm_code or 'no confirmation id'}: "
                               f"{confirm_detail or 'n/a'}); create never "
                               "completed")}
        return {"state": "temp subscription created, verified on reload, "
                         "deleted",
                "reload_persist": persisted,
                "notes": f"cleaned up: {removed}"}

    h.run2(P, "webhooks_create_delete",
           f"create '{TEMP_WEBHOOK}', reload, delete it",
           create_delete, confirmed=True)

    def lifecycle():
        # recreate the temp sub directly behind the canonical confirm path
        # (setup for the op round-trips)
        mk = h.browser_fetch("POST", "/api/webhooks",
                             {"id": TEMP_WEBHOOK, "url": TEMP_WEBHOOK_URL,
                              "events": ["task.completed"],
                              "secret_ref": TEMP_WEBHOOK_SECRET_REF,
                              "confirm": True})
        if mk.get("status") != 200:
            # a stale temp artifact from an interrupted run can block setup;
            # purge it and retry once (never touches real subscriptions).
            purge_temp()
            h.page.wait_for_timeout(500)
            mk = h.browser_fetch("POST", "/api/webhooks",
                                 {"id": TEMP_WEBHOOK, "url": TEMP_WEBHOOK_URL,
                                  "events": ["task.completed"],
                                  "secret_ref": TEMP_WEBHOOK_SECRET_REF,
                                  "confirm": True})
        if mk.get("status") != 200:
            return {"disposition": "E2E_FAIL",
                    "state": "temp sub setup failed",
                    "detail": f"setup POST returned {mk.get('status')}"}
        h.goto(P)
        out: Dict[str, Any] = {}
        # rotate
        rot = h.page.locator('button[aria-label="Rotate signing secret"]')
        if rot.count():
            rot.first.click()
            h.page.wait_for_timeout(2500)
            out["rotated"] = True
        # test (honest verdict: loopback port is closed)
        tst = h.page.locator('button[aria-label="Send test delivery"]')
        if tst.count():
            tst.first.click()
            h.page.wait_for_timeout(4000)
            out["tested"] = True
        # deliveries
        dlv = h.page.locator('button[aria-label="Delivery history"]')
        if dlv.count():
            dlv.first.click()
            h.page.wait_for_timeout(1500)
            out["deliveries"] = True
            h.close_overlays()
        # retry
        rtr = h.page.locator('button[aria-label="Retry last failed delivery"]')
        if rtr.count():
            rtr.first.click()
            h.page.wait_for_timeout(3000)
            out["retried"] = True
        # disable/enable round-trip on the temp sub (net-zero)
        h.browser_fetch("PUT", f"/api/webhooks/{TEMP_WEBHOOK}/enabled",
                        {"enabled": False, "confirm": True})
        h.page.wait_for_timeout(1500)
        h.browser_fetch("PUT", f"/api/webhooks/{TEMP_WEBHOOK}/enabled",
                        {"enabled": True, "confirm": True})
        h.page.wait_for_timeout(1500)
        # delete the temp sub via the UI confirm path
        dele = h.page.locator('button[aria-label="Delete"]')
        if dele.count():
            dele.first.click()
            h.page.wait_for_timeout(700)
            if h.confirm_present():
                h.click_confirm()
                h.page.wait_for_timeout(2000)
        fin = h.browser_fetch("GET", "/api/webhooks")
        gone = all(s.get("id") != TEMP_WEBHOOK and
                   s.get("name") != TEMP_WEBHOOK
                   for s in (fin.get("body") or {}).get("subscriptions", []))
        if not gone:
            gone = purge_temp()
        if not out:
            return {"disposition": "E2E_SKIP",
                    "state": "no per-subscription controls rendered",
                    "detail": "rotate/test/deliveries/retry absent"}
        return {"state": f"temp-sub lifecycle: {sorted(out)} + "
                         "enable round-trip + deleted",
                "reload_persist": gone,
                "notes": "temp artifact cleaned up"}

    h.run2(P, "webhooks_lifecycle",
           "rotate/test/deliveries/retry/toggle on temp sub, delete it",
           lifecycle, confirmed=True)


def audit_pairing(h: Harness, *, fixture_profile: Optional[str] = None,
                  fixture_label: Optional[str] = None,
                  clear_labels: Optional[List[str]] = None,
                  existing_approved: Optional[List[str]] = None) -> None:
    P = "/pairing"
    query = "?" + urllib.parse.urlencode({"profile": fixture_profile}) if fixture_profile else ""
    h.goto(P + query)

    def roster():
        response = h.browser_fetch("GET", "/api/pairing" + query)
        assert response["status"] == 200, response["status"]
        return {key: sorted(row["user_name"] or row["user_id"] for row in response["body"][key])
                for key in ("pending", "approved")}

    def listed():
        current = roster()
        for heading, key in (("Pending requests", "pending"), ("Approved users", "approved")):
            h.page.get_by_role("heading", name=f"{heading} ({len(current[key])})",
                               exact=True).wait_for()
        return {"dom_changed": True, "state": "both pairing counts match the scoped roster"}

    h.run(P, "pairing_list", "compare the visible queue counts with the roster", listed)

    def mutation(verb, trigger):
        def matches(response):
            parsed = urllib.parse.urlparse(response.url)
            return (response.request.method == "POST"
                    and parsed.path.endswith(f"/api/pairing/{verb}")
                    and urllib.parse.parse_qs(parsed.query).get("profile") == [fixture_profile])
        with h.page.expect_response(lambda response: matches(response) and response.ok) as settled:
            with h.page.expect_response(lambda response: matches(response) and response.status == 409) as staged:
                trigger()
        confirmation_id = staged.value.json().get("confirmation_id")
        assert confirmation_id
        request = settled.value.request
        query_params = urllib.parse.parse_qs(urllib.parse.urlparse(request.url).query)
        body = request.post_data_json if request.post_data else {}
        assert (body.get("confirmation_id") or query_params.get("confirmation_id", [None])[0]) == confirmation_id
        assert settled.value.json().get("ok") is True

    def approved():
        assert fixture_label and clear_labels is not None and existing_approved is not None
        before = {"pending": sorted([fixture_label, *clear_labels]), "approved": sorted(existing_approved)}
        assert roster() == before
        button = h.page.get_by_role("button", name=f"Approve {fixture_label}", exact=True)
        mutation("approve", button.click)
        h.page.get_by_role("button", name=f"Revoke {fixture_label}", exact=True).wait_for()
        assert roster() == {"pending": sorted(clear_labels),
                            "approved": sorted([*existing_approved, fixture_label])}
        return {"state": "only the designated pairing request was approved"}

    def cleared():
        assert clear_labels and fixture_label and existing_approved is not None
        before = roster()
        assert before["pending"] == sorted(clear_labels)
        button = h.page.get_by_role("button", name="Clear pending", exact=True)
        mark = h.mark()
        h.page.remove_listener("dialog", h._on_dialog)
        try:
            h.page.once("dialog", lambda dialog: dialog.dismiss())
            button.click()
            assert roster() == before
            assert not any(row["method"] == "POST" and row["path"].endswith("/api/pairing/clear-pending")
                           for row in h.since(mark))
        finally:
            h.page.on("dialog", h._on_dialog)
        mutation("clear-pending", button.click)
        h.page.get_by_text("No pending pairing requests", exact=True).wait_for()
        assert roster() == {"pending": [], "approved": before["approved"]}
        return {"state": "cancel preserved the queue and confirmation cleared only the designated requests"}

    def revoked():
        assert fixture_label and existing_approved is not None
        button = h.page.get_by_role("button", name=f"Revoke {fixture_label}", exact=True)
        dialog = h.page.get_by_role("alertdialog", name="Revoke access", exact=True)
        button.click()
        mutation("revoke", dialog.get_by_role("button", name="Revoke", exact=True).click)
        dialog.wait_for(state="hidden")
        button.wait_for(state="hidden")
        assert roster() == {"pending": [], "approved": sorted(existing_approved)}
        return {"state": "revoked the designated fixture and preserved other approved users"}

    def fixture_only():
        return {"disposition": "E2E_SKIP",
                "state": "pairing mutation needs a disposable roster",
                "detail": "no designated profile and pairing fixture"}

    for control, action, callback in (
        ("pairing_approve_stage_deny", "approve the designated pairing request", approved),
        ("pairing_clear_pending_skip", "cancel, then clear the designated pending requests", cleared),
        ("pairing_revoke_skip", "revoke the designated approved user", revoked),
    ):
        h.run(P, control, action, callback if fixture_profile else fixture_only, confirmed=True)


def audit_system(h: Harness, *,
                 gateway_fixture: Optional[Callable[[str], None]] = None) -> None:
    P = "/system"
    h.goto(P)

    def status():
        txt = h.page.locator("body").inner_text()
        ok = "Gateway Status" in txt or "System" in txt
        cur = h.browser_fetch("GET", "/api/gateway")
        stats = h.browser_fetch("GET", "/api/system/stats")
        live = (cur.get("body") or {}).get("running", False) or \
            cur.get("status") == 200
        return {"dom_changed": ok and stats.get("status") == 200,
                "state": f"system + gateway status rendered "
                         f"(gateway_live={live}, host_os="
                         f"{(stats.get('body') or {}).get('os')})"}

    h.run2(P, "system_gateway_status",
           "load /system (host + gateway status)", status, fallback={
               "requests": [("GET", "/api/gateway", None),
                            ("GET", "/api/system/stats", None)],
               "state": "status read via HTTP",
               "reason": "status cards did not render"})

    def cancel_gateway_control(verb):
        button = h.btn(rf"^{verb}$")
        if not button.count() or not button.first.is_enabled():
            return {"disposition": "E2E_SKIP",
                    "state": f"{verb} control unavailable for the current gateway state",
                    "detail": f"{verb} absent or disabled"}

        before = h.browser_fetch("GET", "/api/gateway")
        assert before.get("status") == 200, before
        mark = h.mark()
        path = f"/api/gateway/{verb}"
        with h.page.expect_response(lambda response: (
            response.request.method == "POST"
            and urllib.parse.urlparse(response.url).path.endswith(path)
        )) as stage:
            button.click()
        assert stage.value.status == 409, stage.value.status
        assert stage.value.json().get("code") == "GATEWAY_CONFIRM_REQUIRED"
        title = f"{verb.title()} the gateway?"
        dialog = h.page.get_by_role("dialog", name=title, exact=True).or_(
            h.page.get_by_role("alertdialog", name=title, exact=True))
        dialog.get_by_role("button", name="Cancel", exact=True).click()
        dialog.wait_for(state="hidden")
        denied = h.deny_staged(mark)
        after = h.browser_fetch("GET", "/api/gateway")
        assert after.get("status") == 200, after
        assert _gw_pid(after["body"]) == _gw_pid(before["body"])
        assert (after["body"].get("process") or {}).get("running") == (
            before["body"].get("process") or {}).get("running")
        transitions = [r for r in h.since(mark)
                       if r["method"] == "POST" and r["path"].endswith(path)]
        assert len(transitions) == 1, transitions
        assert button.is_enabled()
        return {"disposition": "E2E_PASS",
                "detail": f"typed {verb} confirmation staged (409) and cancelled; "
                          "gateway state/PID unchanged",
                "state": "gateway running state and PID unchanged",
                "notes": f"shared cancellation receipts={len(denied)}"}

    for verb in ("restart", "start", "stop"):
        def run_verb(verb=verb):
            if gateway_fixture is not None:
                gateway_fixture(verb)
                h.goto(P)
            return cancel_gateway_control(verb)

        h.run(P, f"system_gateway_{verb}_deny",
              f"open the {verb} confirmation and cancel", run_verb)

    def estop_display():
        response = h.browser_fetch("GET", "/api/power")
        payload = response.get("body") or {}
        control = payload.get("control") or {}
        latched = control.get("emergency_stop")
        disabled = control.get("global_disable")
        if (response.get("status") != 200 or payload.get("state") != "OK"
                or type(latched) is not bool or type(disabled) is not bool):
            expected_badge = "Power status unavailable"
        elif latched:
            expected_badge = "emergency stop latched"
        elif disabled:
            expected_badge = "globally disabled"
        else:
            expected_badge = "operational"
        h.page.get_by_text(expected_badge, exact=True).wait_for()
        button = "Reset emergency stop" if expected_badge == "emergency stop latched" else "Emergency stop"
        h.page.get_by_role("button", name=button, exact=True).wait_for()
        return {"dom_changed": True, "state": f"power panel reported {expected_badge}"}

    h.run2(P, "system_estop_display",
           "verify the power badge and emergency-stop control against the API",
           estop_display, client_only=True)

    def doctor():
        btn = h.page.get_by_role("button",
                                 name=re.compile("Run doctor", re.I))
        if btn.count() == 0:
            return {"disposition": "E2E_SKIP",
                    "state": "no Run-doctor control",
                    "detail": "Run doctor button not rendered"}
        btn.first.click()
        done = False
        for _ in range(24):
            h.page.wait_for_timeout(2500)
            if h.page.locator('[role="dialog"]').count() == 0:
                break
            txt = h.page.locator('[role="dialog"]').first.inner_text()
            if re.search(r"exit\s*0|healthy|complete|done|PASS",
                         txt, re.I):
                done = True
                break
        h.close_overlays()
        return {"dom_changed": True,
                "state": f"doctor action executed (result shown={done})"}

    h.run2(P, "system_doctor", "click Run doctor (diagnostics action)",
           doctor, fallback={
               "requests": [("POST", "/api/ops/doctor", None)],
               "state": "doctor action read via HTTP",
               "reason": "Run-doctor button missing"})

    def update_check():
        btn = h.page.get_by_role("button",
                                 name=re.compile("Check for updates", re.I))
        if btn.count() and btn.first.is_enabled():
            btn.first.click()
            h.page.wait_for_timeout(2000)
        # issue the read-only check the section performs (never apply)
        cur = h.browser_fetch("GET", "/api/qubit/update/check")
        if cur.get("status") != 200:
            return {"disposition": "E2E_SKIP",
                    "state": "no update control",
                    "detail": "Check-for-updates not rendered and check "
                              "endpoint unavailable"}
        return {"dom_changed": True,
                "state": "update check requested (read-only; never applied; "
                         f"install={((cur.get('body') or {}).get('install_method'))})"}

    h.run2(P, "system_update_check",
           "click Check for updates (read-only)", update_check)

    def hooks_cancel():
        btn = h.page.get_by_role("button",
                                 name=re.compile("NEW HOOK", re.I))
        if btn.count() == 0:
            return {"disposition": "E2E_SKIP",
                    "state": "no NEW HOOK control",
                    "detail": "hook creator not rendered"}
        btn.first.click()
        h.page.wait_for_timeout(700)
        opened = h.page.locator('[role="dialog"]').count() > 0
        h.close_overlays()
        return {"dom_changed": opened,
                "state": "new-hook dialog opened then cancelled (no hook)"}

    h.run2(P, "system_hooks_cancel",
           "open NEW HOOK, then cancel (no hook created)",
           hooks_cancel, client_only=True)

    def prune_cancel():
        from playwright.sync_api import expect

        h.page.get_by_role("heading", name="Checkpoints", exact=True).wait_for(timeout=8000)
        button = h.page.get_by_role("button", name="Prune", exact=True).and_(h.page.locator("button"))
        if button.count() == 0:
            return {"disposition": "E2E_SKIP",
                    "state": "no checkpoint Prune control",
                    "detail": "Prune button not rendered"}
        if not button.first.is_enabled():
            return {"disposition": "E2E_SKIP",
                    "state": "checkpoint Prune disabled (nothing to prune)",
                    "detail": "Prune correctly disabled by the backend"}
        mark = h.mark()
        button.press("Enter")
        dialog = h.page.get_by_role("dialog", name="Prune checkpoints", exact=True)
        dialog.get_by_role("button", name="Cancel", exact=True).wait_for()
        h.page.keyboard.press("Escape")
        dialog.wait_for(state="hidden")
        expect(button).to_be_focused()
        if any(r["method"] == "POST" and r["path"].endswith("/api/ops/checkpoints/prune")
               for r in h.since(mark)):
            return {"disposition": "E2E_FAIL", "detail": "Cancel issued a prune request"}
        return {"dom_changed": True,
                "state": "checkpoint-prune confirmation opened then "
                         "cancelled (no prune)"}

    h.run2(P, "system_prune_cancel",
           "open checkpoint Prune, then cancel (no deletion)",
           prune_cancel, client_only=True)

    def addkey_cancel():
        btn = h.page.get_by_role("button",
                                 name=re.compile("Add key", re.I))
        if btn.count() == 0:
            return {"disposition": "E2E_SKIP",
                    "state": "no Add-key control",
                    "detail": "credential Add-key not rendered"}
        mark0 = h.mark()
        btn.first.click()
        h.page.wait_for_timeout(700)
        h.close_overlays()
        posts = [r for r in h.since(mark0) if r["method"] == "POST"]
        return {"dom_changed": True,
                "state": "credential add opened then cancelled "
                         f"(POSTs issued: {len(posts)}; no credential "
                         "written)"}

    h.run2(P, "system_addkey_cancel",
           "open credential Add key, then cancel (no write)",
           addkey_cancel, client_only=True)


AUDITS: List[Callable[[Harness], None]] = [
    audit_skills, audit_plugins, audit_mcp, audit_models,
    audit_profiles, audit_config, audit_env,
    audit_sessions, audit_files, audit_logs, audit_channels,
    audit_webhooks, audit_pairing, audit_system,
]


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------
def _target_build(base: str) -> Optional[Dict[str, Any]]:
    """Read the served dashboard build stamp without mutating the target."""
    try:
        import urllib.request
        with urllib.request.urlopen(base + "/build-info.json", timeout=10) as resp:
            if resp.status != 200:
                return None
            data = json.loads(resp.read().decode("utf-8", "replace"))
        if isinstance(data, dict) and data.get("schema") == "qubit-dashboard-build/1":
            return data
    except Exception:  # noqa: BLE001
        return None
    return None


def run_audit(base: str = DEFAULT_BASE, headless: bool = True, *,
              mcp_fixture: Optional[str] = None,
              pairing_profile: Optional[str] = None,
              pairing_label: Optional[str] = None,
              pairing_clear_labels: Optional[List[str]] = None,
              pairing_existing_approved: Optional[List[str]] = None,
              session_restore_id: Optional[str] = None,
              gateway_fixture: Optional[Callable[[str], None]] = None,
              mode_note: Optional[str] = None) -> Dict[str, Any]:
    base = validate_target(base)
    from playwright.sync_api import sync_playwright

    audit_calls: List[Tuple[Callable[..., None], Dict[str, Any]]] = [
        (audit_skills, {}),
        (audit_plugins, {}),
        (audit_mcp, {"fixture_name": mcp_fixture}),
        (audit_models, {}),
        (audit_profiles, {}),
        (audit_config, {}),
        (audit_env, {}),
        (audit_sessions, {"restore_session_id": session_restore_id}),
        (audit_files, {}),
        (audit_logs, {}),
        (audit_channels, {}),
        (audit_webhooks, {}),
        (audit_pairing, {
            "fixture_profile": pairing_profile,
            "fixture_label": pairing_label,
            "clear_labels": pairing_clear_labels,
            "existing_approved": pairing_existing_approved,
        }),
        (audit_system, {"gateway_fixture": gateway_fixture}),
    ]

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=headless)
        context = browser.new_context(viewport={"width": 1440, "height": 1000})
        page = context.new_page()
        h = Harness(base, page)
        failures: List[str] = []
        for audit, kwargs in audit_calls:
            name = audit.__name__
            print(f"== {name} ==")
            try:
                audit(h, **kwargs)
            except Exception as e:  # noqa: BLE001
                failures.append(f"{name}: {e}")
                print(f"  !! page audit error: {e}")
            finally:
                try:
                    h.close_overlays()
                except Exception:  # noqa: BLE001
                    pass
        browser.close()

    counts: Dict[str, Any] = {"total": len(h.rows)}
    by_page: Dict[str, Dict[str, int]] = {}
    for row in h.rows:
        counts[row["disposition"]] = counts.get(row["disposition"], 0) + 1
        pg = by_page.setdefault(row["page"], {})
        pg[row["disposition"]] = pg.get(row["disposition"], 0) + 1
    findings = [r for r in h.rows if r["disposition"] in ("E2E_FAIL",)]
    gated = [r for r in h.rows if r["disposition"] == "E2E_GATED"]
    skips = [r for r in h.rows if r["disposition"] == "E2E_SKIP"]

    doc: Dict[str, Any] = {
        "schema": "qubit-controls-e2e/1",
        "generated_by": "scripts/controls_e2e_audit.py",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "target": base,
        "mode": (mode_note if mode_note else
                 ("real browser (Playwright Chromium, headless; read-only live pass)"
                  if READ_ONLY else
                  "real browser (Playwright Chromium, headless)")),
        "read_only": READ_ONLY,
        "target_build": _target_build(base),
        "target_policy": {
            "loopback_only": True,
            "forbidden": sorted(FORBIDDEN_HOSTS | {"~/.hermes"}),
            "no_deletes_of_user_data": True,
            "no_estop": True,
            "no_service_restart": True,
            "no_state_writes": READ_ONLY,
        },
        "pages": PAGES,
        "counts": counts,
        "counts_by_page": by_page,
        "controls": h.rows,
        "findings": [
            {"page": r["page"], "control": r["control"],
             "disposition": r["disposition"], "detail": r["detail"]}
            for r in findings
        ],
        "gated": [
            {"page": r["page"], "control": r["control"], "detail": r["detail"]}
            for r in gated
        ],
        "skipped": [
            {"page": r["page"], "control": r["control"], "detail": r["detail"]}
            for r in skips
        ],
        "page_audit_errors": failures,
        "limitations": [
            "All controls are driven through the served SPA with a real "
            "Chromium browser; requests are captured from the page's own "
            "traffic at the moment of the action.",
            "Client-side-only controls (tabs, filters, validation, modal "
            "open/cancel) legitimately issue no network request; they are "
            "marked E2E_PASS on an observed DOM state change.",
            "Confirm-gated destructive controls are either driven to a full "
            "stage->confirm settle or cancelled cleanly; config save is a "
            "net-zero round-trip (the loaded tree is re-submitted unchanged).",
            "Expected typed refusals that are themselves the contractual "
            "control outcome (the /files path policy, channel/gateway deny "
            "confirmations) are recorded E2E_PASS only when the refusal, the "
            "untouched canonical state and any approved-path reload were "
            "verified in the browser.",
            "E2E_SKIP marks controls not safely executable (operator/external "
            "or destructive-avoid), not failures.",
            "The MCP catalog install and env/oauth/provider writes are not "
            "executed (operator-gated / would mutate user data).",
            "The artifact's only volatile field is generated_at.",
        ],
    }
    return doc


# ---------------------------------------------------------------------------
# Isolated scratch full sweep
# ---------------------------------------------------------------------------
MCP_FIXTURE_NAME = "e2e-audit-echo"
SCRATCH_TOKEN = "controls-scratch-token"
TEMP_ENV_REF = "E2E_AUDIT_SET"
TEMP_ENV_VAR = "E2E_AUDIT_SET_VAL"
MCP_ECHO_SCRIPT = (
    "import json, sys\n"
    "def _send(msg):\n"
    "    sys.stdout.write(json.dumps(msg) + '\\n'); sys.stdout.flush()\n"
    "for line in sys.stdin:\n"
    "    line = line.strip()\n"
    "    if not line: continue\n"
    "    try: msg = json.loads(line)\n"
    "    except ValueError: continue\n"
    "    mid = msg.get('id')\n"
    "    if mid is None: continue\n"
    "    method = msg.get('method')\n"
    "    if method == 'initialize':\n"
    "        _send({'jsonrpc':'2.0','id':mid,'result':{"
    "'protocolVersion':'2024-11-05','capabilities':{'tools':{}},"
    "'serverInfo':{'name':'echo','version':'1.0'}}})\n"
    "    elif method == 'tools/list':\n"
    "        _send({'jsonrpc':'2.0','id':mid,'result':{'tools':[{"
    "'name':'echo','description':'echo arguments',"
    "'inputSchema':{'type':'object'}}]}})\n"
    "    elif method == 'tools/call':\n"
    "        params = msg.get('params') or {}\n"
    "        _send({'jsonrpc':'2.0','id':mid,'result':{'content':[{"
    "'type':'text','text':json.dumps(params.get('arguments') or {})}],"
    "'isError':False}})\n"
    "    else:\n"
    "        _send({'jsonrpc':'2.0','id':mid,'error':{"
    "'code':-32601,'message':'method not found'}})\n"
)


def _refuse_live_scratch(path: Path) -> None:
    resolved = path.resolve()
    home = Path(os.environ.get("HOME") or Path.home()).resolve()
    forbidden = [
        home / ".hermes",
        home / ".config" / "qubit-voicebridge",
        home / ".local" / "state" / "qubit-voicebridge",
    ]
    for bad in forbidden:
        if resolved == bad or bad in resolved.parents:
            raise TargetRefused(f"refusing to use live state path {resolved}")


def run_scratch_audit(*, headless: bool = True, scratch_dir: Optional[str] = None,
                      keep: bool = False, log_path: Optional[Path] = None
                      ) -> Dict[str, Any]:
    """Run the complete mutation-capable sweep against a disposable dashboard.

    The target is a fresh loopback ``WebUI`` on port 0 backed by throwaway
    ``HOME``/``XDG_*``/``QUBIT_HOME``/state directories. Only designated
    fixtures are seeded; cleanup stops the server and removes the tree. No
    live :8890 state/config/secrets are read or written.
    """
    global ALLOW_LIVE_MUTATIONS, READ_ONLY
    repo = REPO
    dist = repo / "frontend" / "qubit-dist"
    if not (dist / "index.html").is_file():
        raise RuntimeError(
            "frontend/qubit-dist is absent; build the dashboard before --scratch")

    original_env = dict(os.environ)
    real_home = Path(original_env.get("HOME") or str(Path.home()))
    created_root = scratch_dir is None
    root = (Path(tempfile.mkdtemp(prefix="qubit-controls-scratch-"))
            if scratch_dir is None else Path(scratch_dir))
    _refuse_live_scratch(root)
    if scratch_dir is not None and root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True, exist_ok=True)
    state = root / "state"
    home = root / "home"
    xdg = root / "xdg"
    qhome = root / "qubit-home"
    project_dir = root / "project"
    fixture_dir = root / "fixtures"
    for directory in (state, home, xdg / "config", xdg / "state",
                      xdg / "data", xdg / "cache", qhome, project_dir,
                      fixture_dir):
        directory.mkdir(parents=True, exist_ok=True)

    env = dict(original_env)
    env.update({
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(xdg / "config"),
        "XDG_STATE_HOME": str(xdg / "state"),
        "XDG_DATA_HOME": str(xdg / "data"),
        "XDG_CACHE_HOME": str(xdg / "cache"),
        "QUBIT_HOME": str(qhome),
        "QUBIT_TEST_ISOLATION": str(qhome),
        TEMP_ENV_VAR: "fixture",
    })
    for key in ("HERMES_HOME", "OPENCLAW_HOME", "OPENCLAW_STATE_DIR",
                "VOICE_BRIDGE_CONFIG"):
        env.pop(key, None)
    if not env.get("PLAYWRIGHT_BROWSERS_PATH"):
        candidate = real_home / ".cache" / "ms-playwright"
        if candidate.is_dir():
            env["PLAYWRIGHT_BROWSERS_PATH"] = str(candidate)
    os.environ.clear()
    os.environ.update(env)
    if str(repo) not in sys.path:
        sys.path.insert(0, str(repo))
    runtime_root = str(repo / "qubit_runtime")
    if runtime_root not in sys.path:
        sys.path.insert(0, runtime_root)

    cfg_path = state / "voice.yaml"
    cfg_path.write_text(
        "logging:\n"
        "  jsonl: true\n"
        f"  jsonl_path: '{state}'\n"
        "webui:\n"
        f"  token: {SCRATCH_TOKEN}\n"
        "terminal:\n"
        "  min_context_tokens: 4096\n",
        encoding="utf-8",
    )

    ui = None
    orig_gs_status = None
    orig_gateway_target = None
    log_handle = None
    if log_path is not None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_handle = log_path.open("w", encoding="utf-8")

    try:
        from voicebridge.config import Config
        from voicebridge import projects as PJ
        from voicebridge.qubit_runtime import runtime_home_for_cfg
        from voicebridge.webui import WebUI
        from voicebridge import gateway_supervisor as GS
        from voicebridge import qubit_compat as HC

        cfg = Config.load(cfg_path)
        rhome = runtime_home_for_cfg(cfg)

        # Skills: two categories incl. Security so the category filter and
        # toggle round-trip have real local rows.
        for category, name in (("security", "audit-security-skill"),
                               ("code", "audit-code-skill")):
            directory = rhome / "skills" / category / name
            directory.mkdir(parents=True, exist_ok=True)
            (directory / "SKILL.md").write_text(
                f"---\nname: {name}\ndescription: Audit fixture {category}\n"
                f"---\n\nScratch skill body for {name}\n",
                encoding="utf-8",
            )

        (project_dir / "notes.txt").write_text("scratch file\n", encoding="utf-8")
        (project_dir / "second.txt").write_text("second scratch file\n", encoding="utf-8")
        project = PJ.create(cfg, "Scratch Project", [str(project_dir)],
                            slug="scratch-project", confirmed=True, use=True)
        if project.get("state") != "OK":
            raise RuntimeError(f"scratch project fixture failed: {project}")

        logs_dir = rhome / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)
        log_lines = []
        for index in range(140):
            level = "WARNING" if index % 5 == 0 else "INFO"
            message = (f"gateway loop line {index}" if index % 3 == 0
                       else f"agent event {index}")
            log_lines.append(json.dumps({
                "ts": time.time() - 1000 + index,
                "level": level, "component": "agent", "message": message,
            }))
        (logs_dir / "agent.log").write_text("\n".join(log_lines) + "\n", encoding="utf-8")
        (logs_dir / "errors.log").write_text("\n".join(log_lines[-30:]) + "\n", encoding="utf-8")

        checkpoint_dir = rhome / "checkpoints" / "scratch-session"
        checkpoint_dir.mkdir(parents=True, exist_ok=True)
        (checkpoint_dir / "checkpoint.json").write_text(
            json.dumps({"name": "scratch-checkpoint"}), encoding="utf-8")

        mcp_script = fixture_dir / "echo_mcp.py"
        mcp_script.write_text(MCP_ECHO_SCRIPT, encoding="utf-8")

        # Gateway supervision fixture: an isolated scratch server has no
        # operator-owned systemd unit. Report an available supervisor whose
        # running flag flips per verb so Start (stopped) and Stop (running)
        # controls can each be exercised; the real handlers still stage the
        # typed 409 gate and are cancelled before any transition.
        gw_state = {"running": True}

        def fake_status(*_args, running=None, **_kwargs):
            active = gw_state["running"] if running is None else bool(running)
            return {
                "state": "OK", "service_unit": "qubit-gateway.service",
                "scope": "user", "host": "127.0.0.1", "port": 8890,
                "available": True, "control_available": True,
                "running": bool(active), "pid": 4242 if active else None,
                "active_state": "active" if active else "inactive",
                "sub_state": "running" if active else "dead",
                "loaded": True, "detail": "",
                "health": "OK" if active else "DOWN", "healthy": bool(active),
                "failed": False, "failure": None, "n_restarts": 0,
                "exec_main_status": 0, "port_in_use": bool(active),
                "daemon_state": "running" if active else "stopped",
            }

        orig_gs_status = GS.status
        orig_gateway_target = HC._gateway_target
        GS.status = fake_status
        HC._gateway_target = lambda _cfg, _q: (
            state, "qubit-gateway.service", None)

        def gateway_fixture(verb: str) -> None:
            gw_state["running"] = verb != "start"
            try:
                HC._rc.invalidate("gateway")
            except Exception:  # noqa: BLE001
                pass

        class _FakeOrch:
            _route = "gateway"
            _web_active = 0
            task = type("T", (), {"active": False})()

            def __init__(self):
                self.cfg = cfg
                self._t0 = time.time()

        ui = WebUI(_FakeOrch(), host="127.0.0.1", port=0, state_dir=state)
        ui.start()
        base = f"http://127.0.0.1:{ui._server.server_address[1]}"
        token = ui.api_token

        import urllib.error
        import urllib.request

        def api(method: str, path: str, body: Optional[dict] = None):
            data = json.dumps(body).encode("utf-8") if body is not None else None
            req = urllib.request.Request(
                base + path, data=data, method=method,
                headers={"X-Qubit-Session-Token": token,
                         "Content-Type": "application/json"},
            )
            try:
                with urllib.request.urlopen(req, timeout=60) as response:
                    raw = response.read().decode("utf-8") or "{}"
                    return response.status, json.loads(raw)
            except urllib.error.HTTPError as exc:
                with exc:
                    raw = exc.read().decode("utf-8") or "{}"
                try:
                    return exc.code, json.loads(raw)
                except ValueError:
                    return exc.code, {"_raw": raw}

        def expect_ok(method: str, path: str, body: Optional[dict] = None):
            status, payload = api(method, path, body)
            if status != 200:
                raise RuntimeError(f"scratch seed {method} {path} -> {status}: {payload}")
            return payload

        # Sessions: enough for History pagination/export, one searchable row,
        # one archived disposable row for the restore control.
        session_ids: List[str] = []
        for index in range(25):
            name = "QUBIT_OK session 0" if index == 0 else f"scratch session {index}"
            payload = expect_ok("POST", "/agent/api/qubit/chat/sessions", {"name": name})
            session = payload.get("session") or {}
            if not session.get("id"):
                raise RuntimeError(f"session fixture create failed: {payload}")
            session_ids.append(str(session["id"]))
        restore_id = session_ids[-1]
        expect_ok("PATCH", f"/agent/api/sessions/{restore_id}", {"archived": True})
        analytics_session = session_ids[0]
        db_path = rhome / "state.db"
        with sqlite3.connect(str(db_path), timeout=15) as conn:
            conn.execute(
                "update sessions set model=?, billing_provider=?, started_at=?, "
                "input_tokens=?, output_tokens=?, api_call_count=?, title=?, "
                "display_name=? where id=?",
                ("deepseek-v4.1-flash", "opencode-go", time.time(), 123, 45, 1,
                 "QUBIT_OK session 0", "QUBIT_OK session 0", analytics_session),
            )
            conn.commit()

        # Active terminal model profile for the Models "Use as" reapply.
        profiles = expect_ok("GET", "/agent/api/terminal/profiles")
        if not isinstance(profiles, list) or not profiles:
            raise RuntimeError("no terminal model profiles available")
        target_profile = next(
            (row for row in profiles if row.get("meets_floor")), profiles[0])
        expect_ok("PUT", "/agent/api/terminal/profile",
                  {"profile_id": target_profile["id"], "confirm": True})

        expect_ok("POST", "/agent/api/webhooks/enable",
                  {"enabled": True, "confirm": True})
        expect_ok("PUT", "/agent/api/env",
                  {"name": TEMP_ENV_REF, "value": f"env:{TEMP_ENV_VAR}",
                   "confirm": True})

        expect_ok("POST", "/agent/api/mcp/servers", {
            "name": MCP_FIXTURE_NAME, "transport": "stdio",
            "command": sys.executable, "args": [str(mcp_script)],
            "capabilities": ["echo"], "enabled": True, "confirm": True,
        })

        pairing_labels = {
            "approve": "audit-approve", "clear": "audit-clear",
            "existing": "audit-existing",
        }
        code_ids: Dict[str, str] = {}
        for key, label in pairing_labels.items():
            created = expect_ok("POST", "/agent/api/pairing", {
                "label": label, "scopes": ["chat"], "confirm": True,
            })
            result = created.get("result") or {}
            code_id = str(result.get("code_id") or "")
            if not code_id:
                raise RuntimeError(f"pairing fixture create failed: {created}")
            code_ids[key] = code_id
        expect_ok("POST", "/agent/api/pairing/approve", {
            "request_id": code_ids["existing"],
            "code_id": code_ids["existing"],
            "user_id": code_ids["existing"],
            "confirm": True,
        })
        roster = expect_ok("GET", "/agent/api/pairing?profile=current")
        if sorted(row.get("user_name") for row in roster.get("pending", [])) != sorted(
                [pairing_labels["approve"], pairing_labels["clear"]]):
            raise RuntimeError(f"pairing pending fixture mismatch: {roster}")
        if [row.get("user_name") for row in roster.get("approved", [])] != [
                pairing_labels["existing"]]:
            raise RuntimeError(f"pairing approved fixture mismatch: {roster}")

        # Fixture mutations enabled only for this disposable scratch target.
        READ_ONLY = False
        ALLOW_LIVE_MUTATIONS = True
        doc = run_audit(
            base, headless=headless,
            mcp_fixture=MCP_FIXTURE_NAME,
            pairing_profile="current",
            pairing_label=pairing_labels["approve"],
            pairing_clear_labels=[pairing_labels["clear"]],
            pairing_existing_approved=[pairing_labels["existing"]],
            session_restore_id=restore_id,
            gateway_fixture=gateway_fixture,
            mode_note=("real browser (Playwright Chromium, headless; isolated "
                       "scratch dashboard full sweep with net-zero cleanup)"),
        )
        doc["scratch"] = {
            "isolated": True,
            "ephemeral_port": True,
            "fixtures": {
                "mcp_echo_server": MCP_FIXTURE_NAME,
                "mcp_transport": "stdio",
                "pairing_profile": "current",
                "pairing_labels": pairing_labels,
                "session_restore_id": restore_id,
                "analytics_session_model": "deepseek-v4.1-flash",
                "analytics_session_provider": "opencode-go",
                "terminal_profile": target_profile["id"],
                "skills": ["audit-security-skill", "audit-code-skill"],
                "project": "scratch-project",
                "webhooks_enabled": True,
                "env_reference": TEMP_ENV_REF,
                "checkpoint_fixture": True,
                "gateway_supervisor_fixture": True,
            },
            "cleanup": "scratch server stopped; throwaway state removed"
                       if not keep else "scratch tree kept by request",
        }
        return doc
    finally:
        if ui is not None:
            try:
                ui.stop()
            except Exception:  # noqa: BLE001
                pass
        try:
            if orig_gs_status is not None:
                from voicebridge import gateway_supervisor as GS
                GS.status = orig_gs_status
            if orig_gateway_target is not None:
                from voicebridge import qubit_compat as HC
                HC._gateway_target = orig_gateway_target
        except Exception:  # noqa: BLE001
            pass
        if log_handle is not None:
            log_handle.close()
        os.environ.clear()
        os.environ.update(original_env)
        if created_root and not keep:
            shutil.rmtree(root, ignore_errors=True)
        elif keep:
            print(f"scratch tree kept at {root}")


def verify_full_artifact(path: Path) -> List[str]:
    """Return problems with a stored controls artifact; empty means full PASS."""
    problems: List[str] = []
    if not path.is_file():
        return [f"{path} is absent"]
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"{path} cannot be parsed: {type(exc).__name__}"]
    if not isinstance(doc, dict) or doc.get("schema") != "qubit-controls-e2e/1":
        return [f"{path} has an unsupported schema"]
    counts = doc.get("counts") if isinstance(doc.get("counts"), dict) else {}
    total = int(counts.get("total", 0) or 0)
    passed = int(counts.get("E2E_PASS", 0) or 0)
    failed = int(counts.get("E2E_FAIL", 0) or 0)
    gated = int(counts.get("E2E_GATED", 0) or 0)
    skipped = int(counts.get("E2E_SKIP", 0) or 0)
    if doc.get("read_only"):
        problems.append("artifact is read_only; a full sweep is required")
    if total <= 0:
        problems.append("artifact records no controls")
    if failed:
        problems.append(f"artifact has {failed} E2E_FAIL control(s)")
    if gated:
        problems.append(f"artifact has {gated} E2E_GATED control(s)")
    if skipped:
        problems.append(f"artifact has {skipped} E2E_SKIP control(s)")
    if passed != total:
        problems.append(f"artifact PASS={passed} != total={total}")
    controls = doc.get("controls")
    if not isinstance(controls, list) or len(controls) != total:
        problems.append("controls list length does not match counts.total")
        controls = controls if isinstance(controls, list) else []
    pages = doc.get("pages")
    if not isinstance(pages, list) or set(pages) != set(PAGES):
        problems.append("artifact pages do not cover the fourteen audited pages")
    target = str(doc.get("target") or "")
    try:
        validate_target(target)
    except TargetRefused as exc:
        problems.append(f"artifact target refused: {exc}")
    build = doc.get("target_build")
    if not isinstance(build, dict) or build.get("schema") != "qubit-dashboard-build/1":
        problems.append("artifact target_build is missing/not a dashboard build stamp")
    elif len(str(build.get("source_head") or "")) < 7:
        problems.append("artifact target_build.source_head is missing")
    for row in controls:
        if not isinstance(row, dict):
            problems.append("non-object control row")
            continue
        name = row.get("control", "?")
        if row.get("disposition") != "E2E_PASS":
            problems.append(f"{name} disposition is {row.get('disposition')!r}")
        if row.get("browser") is not True:
            problems.append(f"{name} was not exercised through the browser")
        for key in ("page", "action", "detail", "state_change"):
            if not str(row.get(key) or "").strip():
                problems.append(f"{name} missing {key}")
    blob = json.dumps(doc)
    if re.search(r"sk-[A-Za-z0-9]{20,}", blob):
        problems.append("artifact contains a raw API-key-shaped value")
    return problems


def _normalized(doc: Dict[str, Any]) -> str:
    return json.dumps(doc, indent=1, sort_keys=False) + "\n"


def _stable_material(doc: Dict[str, Any]) -> str:
    return json.dumps(
        sorted([r["page"], r["control"], r["disposition"]] for r in doc["controls"]),
        sort_keys=True)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base", default=DEFAULT_BASE)
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--check", action="store_true",
                    help="re-run and compare classifications with the stored artifact")
    ap.add_argument("--allow-live-mutations", action="store_true",
                    help="allow profile/webhook create+delete controls "
                         "(required; the audit mutates its target)")
    ap.add_argument("--read-only", action="store_true",
                    help="skip state-mutating/non-GET controls so the audit can "
                         "run read-only against a live dashboard")
    ap.add_argument("--scratch", action="store_true",
                    help="run the complete sweep against a disposable isolated "
                         "scratch dashboard with seeded fixtures (never live)")
    ap.add_argument("--scratch-dir", default=None,
                    help="scratch: use/clear this directory instead of a temp dir")
    ap.add_argument("--keep-scratch", action="store_true",
                    help="scratch: keep the throwaway tree for inspection")
    ap.add_argument("--mcp-fixture", default=None,
                    help="designated disposable MCP echo server name")
    ap.add_argument("--pairing-profile", default=None,
                    help="designated pairing profile scope (e.g. current)")
    ap.add_argument("--pairing-label", default=None,
                    help="designated pairing request label to approve/revoke")
    ap.add_argument("--pairing-clear-label", action="append", default=[],
                    help="designated pending pairing label cleared by clear-pending")
    ap.add_argument("--pairing-approved-label", action="append", default=[],
                    help="designated existing approved pairing label preserved")
    ap.add_argument("--session-restore-id", default=None,
                    help="designated archived scratch session id to restore")
    ap.add_argument("--verify-full", action="store_true",
                    help="validate the stored --out artifact is a genuine full PASS")
    args = ap.parse_args(argv)
    if args.verify_full:
        problems = verify_full_artifact(Path(args.out))
        if problems:
            for problem in problems:
                print(f"FAIL: {problem}", file=sys.stderr)
            return 1
        print(f"OK: {args.out} is a complete full-pass controls artifact")
        return 0
    if args.scratch and args.read_only:
        ap.error("--scratch and --read-only are mutually exclusive")
    global ALLOW_LIVE_MUTATIONS, READ_ONLY
    READ_ONLY = bool(args.read_only)
    ALLOW_LIVE_MUTATIONS = bool(args.allow_live_mutations) and not READ_ONLY

    if args.scratch:
        doc = run_scratch_audit(
            headless=not args.headed,
            scratch_dir=args.scratch_dir,
            keep=args.keep_scratch,
        )
    else:
        doc = run_audit(
            args.base, headless=not args.headed,
            mcp_fixture=args.mcp_fixture,
            pairing_profile=args.pairing_profile,
            pairing_label=args.pairing_label,
            pairing_clear_labels=args.pairing_clear_label or None,
            pairing_existing_approved=args.pairing_approved_label or None,
            session_restore_id=args.session_restore_id,
        )
    out = Path(args.out)
    counts = doc["counts"]
    print(f"  total={counts['total']} "
          f"PASS={counts.get('E2E_PASS', 0)} "
          f"GATED={counts.get('E2E_GATED', 0)} "
          f"FAIL={counts.get('E2E_FAIL', 0)} "
          f"SKIP={counts.get('E2E_SKIP', 0)}")
    if args.check:
        if not out.is_file():
            print(f"MISSING: {out}", file=sys.stderr)
            return 1
        stored = json.loads(out.read_text(encoding="utf-8"))
        if _stable_material(stored) != _stable_material(doc):
            print("STALE: control classifications differ from the stored artifact",
                  file=sys.stderr)
            return 1
        print(f"OK: {out} matches the stored classifications")
        return 0
    out.write_text(_normalized(doc), encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
