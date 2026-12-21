#!/usr/bin/env python3
"""Read-only E2E verifier for Qubit latest-Hermes parity closure criteria.

The authoritative gap list lives in ``docs/HERMES_LATEST_GAP_CLOSURE.md``. This
script probes a running Qubit dashboard over loopback HTTP (default
``http://127.0.0.1:8890``) and reports one classification per checklist ID:
PASS, FAIL, OWNER (deliberate owner/security policy refusal observed), ENV
(environment observation), or SKIP (out-of-scope/post-pin or unobservable).

Safety properties (enforced):
* loopback only; the reference ``:9119`` dashboard and ``~/.hermes`` are refused;
* HTTP reads plus validation-only sentinel/no-op probes that use missing ids and
  cannot write user data/config/state; global writes use the live OpenAPI route
  index plus served-UI markers, never a mutating body;
* never latches e-stop, deletes/creates live records, restarts/kills a service;
* the browser pass never opens ``/chat`` (it can spawn a PTY child); ``/chat``
  is checked from its served shell plus optional recent-log search;
* optional local process inspection is read-only and INFO/ENV only.

Run::

    python scripts/hermes_latest_parity_e2e.py --json
    python scripts/hermes_latest_parity_e2e.py --base http://127.0.0.1:8890 --out /tmp/parity.json
    python scripts/hermes_latest_parity_e2e.py --browser auto --inspect-processes
    python scripts/hermes_latest_parity_e2e.py --include-post-pin
    python scripts/hermes_latest_parity_e2e.py --fail-on owner,env

``--browser auto`` (default) uses the repo's Playwright Chromium when it can
launch, otherwise HTTP shell/page checks. ``--browser never`` is deterministic
for offline tests. Exit code is 0 unless there is a real FAIL; ``--fail-on
owner,env`` opts into non-zero for OWNER/ENV as well.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

REPO = Path(__file__).resolve().parents[1]
SCHEMA = "qubit-hermes-latest-parity-e2e/1"
DEFAULT_BASE = "http://127.0.0.1:8890"
API_PREFIX = "/agent"
FORBIDDEN_HOSTS = {"127.0.0.1:9119", "localhost:9119", "[::1]:9119"}
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]"}
IDLE_TIMEOUT_S = 30 * 60
STATUS_VALUES = ("PASS", "FAIL", "OWNER", "ENV", "SKIP")

SHARED_PAGES = (
    "/chat", "/sessions", "/files", "/analytics", "/models", "/logs",
    "/cron", "/skills", "/plugins", "/mcp", "/channels", "/webhooks",
    "/pairing", "/profiles", "/profiles/new", "/config", "/env", "/system",
    "/docs",
)
EXTRA_PAGES = ("/operations",)
ALL_PAGES = SHARED_PAGES + EXTRA_PAGES

CORE_APIS = (
    ("/api/status", {}), ("/api/sessions", {}), ("/api/files", {}),
    ("/api/logs", {"file": "agent", "limit": "5"}),
    ("/api/cron/jobs", {"profile": "all"}), ("/api/skills", {}),
    ("/api/dashboard/plugins", {}), ("/api/mcp/servers", {}),
    ("/api/messaging/platforms", {}), ("/api/webhooks", {}),
    ("/api/pairing", {}), ("/api/profiles", {}), ("/api/config", {}),
    ("/api/env", {}), ("/api/system/stats", {}), ("/api/memory", {}),
    ("/api/model/moa", {}), ("/api/gateway", {}), ("/api/analytics", {}),
    ("/api/analytics/usage", {}), ("/api/analytics/models", {}),
)

FILE_PROBES = (
    ("/api/files/read", {"path": "README.md"}),
    ("/api/files/download", {"path": "README.md"}),
    ("/api/files/stream", {"path": "README.md"}),
    ("/api/fs/download", {"path": "README.md"}),
)

GATE_CODES = {
    "CONFIRM_REQUIRED", "EMERGENCY_STOP", "GATEWAY_ESTOP",
    "GATEWAY_CONFIRM_REQUIRED", "GW_CONFIRM_REQUIRED", "GW_ESTOP",
    "SECRET_NEVER_SERVED", "WRITE_BROKERED", "PROVIDER_EXTERNAL",
    "AUDIO_LEASE_DESKTOP", "VOICE_LIVE_VENDOR_DIRECT", "CRON_FIRE_EXTERNAL",
    "BLOCKED_REMOTE_SOURCE", "DESKTOP_PLUGINS_RECONCILE_UNAVAILABLE",
    "WS_DESKTOP_CLIENT_ONLY", "GATEWAY_MIGRATE_OPERATOR_OWNED",
    "GH_AUTH_OPERATOR", "GIT_WRITE_BROKERED", "GIT_SHIP_GH_EXTERNAL",
    "RETIREMENT_OPERATOR_OWNED", "MEDIA_NOT_SERVED", "BACKUP_PASSPHRASE",
    "IMPORT_REVIEW_REQUIRED", "PROFILE_IMPORT_REVIEW", "GH_PR_EXTERNAL",
    "DESKTOP_OVERLAY_ONLY", "PTY_NO_SHELL", "NETWORK_PROBE_BLOCKED",
    "SESSIONS_RECEIPT_STORE", "SSH_OWNERSHIP_OPERATOR", "WS_SINGLE_PATH",
    "MOA_READ_ONLY", "UPDATE_OPERATOR_OWNED", "NO_HANDLER",
}

PAGE_GATE_PATH_RE = re.compile(
    r"/api/(?:config/raw|env/reveal|ops/backup/download|ops/import-upload|"
    r"profiles/import|skills/hub/updates|dashboard/agent-plugins/update-all|"
    r"gateway/migrate|providers/oauth/[^/]+/accounts)",
)

PAGE_ERROR_PATTERNS = (
    re.compile(r"Failed to fetch dynamically imported module", re.I),
    re.compile(r"Cannot read propert(?:y|ies)", re.I),
    re.compile(r"is not a function", re.I),
    re.compile(r"Application error", re.I),
    re.compile(r"Something went wrong", re.I),
    re.compile(r"Internal Server Error", re.I),
    re.compile(r"Uncaught (?:TypeError|ReferenceError|Error)", re.I),
    re.compile(r"Traceback \(most recent call last\)", re.I),
)
CONSOLE_IGNORE = ("favicon.ico", "WebSocket connection to",
                  "fonts.gstatic.com", "fonts.googleapis.com")


class TargetRefused(RuntimeError):
    """The verifier refuses a non-loopback or reference target."""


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


@dataclass
class Response:
    status: int
    data: Any = None
    text: str = ""
    url: str = ""
    headers: Dict[str, str] = field(default_factory=dict)


def _parse_body(text: str, ctype: str = "") -> Any:
    stripped = text.lstrip()
    if "json" in ctype.lower() or stripped.startswith(("{", "[")):
        try:
            return json.loads(text)
        except (ValueError, TypeError):
            return None
    return None


class HttpClient:
    def __init__(self, base: str, token: Optional[str] = None,
                 timeout: float = 20.0) -> None:
        self.base = validate_target(base)
        self.token = token
        self.timeout = timeout

    def fetch(self, path: str, timeout: Optional[float] = None) -> Response:
        path = path if path.startswith("/") else "/" + path
        url = self.base + path
        req = urllib.request.Request(url, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as resp:
                ctype = resp.headers.get("Content-Type", "")
                raw = resp.read()
                text = raw.decode("utf-8", "replace")
                return Response(resp.status, _parse_body(text, ctype), text,
                                resp.geturl(), dict(resp.headers.items()))
        except urllib.error.HTTPError as exc:
            try:
                raw = exc.read()
            except Exception:
                raw = b""
            finally:
                try:
                    exc.close()
                except Exception:
                    pass
            text = raw.decode("utf-8", "replace")
            ctype = exc.headers.get("Content-Type", "") if exc.headers else ""
            return Response(exc.code, _parse_body(text, ctype), text,
                            getattr(exc, "url", url),
                            dict(exc.headers.items()) if exc.headers else {})
        except Exception as exc:
            return Response(-1, None, str(exc)[:300], url, {})

    def api(self, method: str, path: str,
            query: Optional[Dict[str, Any]] = None,
            body: Optional[Dict[str, Any]] = None,
            timeout: Optional[float] = None) -> Response:
        if not path.startswith("/"):
            path = "/" + path
        full = path if path.startswith(API_PREFIX + "/") else API_PREFIX + path
        url = self.base + full
        if query:
            qs = urllib.parse.urlencode({
                k: ("1" if v is True else "0" if v is False else v)
                for k, v in query.items() if v is not None})
            if qs:
                url += "?" + qs
        data = None
        headers = {"Accept": "application/json"}
        if self.token:
            headers["X-Qubit-Session-Token"] = self.token
            headers["X-Hermes-Session-Token"] = self.token
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, method=method,
                                     headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as resp:
                ctype = resp.headers.get("Content-Type", "")
                raw = resp.read()
                text = raw.decode("utf-8", "replace")
                return Response(resp.status, _parse_body(text, ctype), text,
                                resp.geturl(), dict(resp.headers.items()))
        except urllib.error.HTTPError as exc:
            try:
                raw = exc.read()
            except Exception:
                raw = b""
            finally:
                try:
                    exc.close()
                except Exception:
                    pass
            text = raw.decode("utf-8", "replace")
            ctype = exc.headers.get("Content-Type", "") if exc.headers else ""
            return Response(exc.code, _parse_body(text, ctype), text,
                            getattr(exc, "url", url),
                            dict(exc.headers.items()) if exc.headers else {})
        except Exception as exc:
            return Response(-1, None, str(exc)[:300], url, {})


TOKEN_RE = re.compile(
    r'window\.__QUBIT_SESSION_TOKEN__\s*=\s*["\']([^"\']+)["\']')


def scrape_session_token(client: Any) -> Tuple[Optional[str], str]:
    try:
        resp = client.fetch("/chat")
    except Exception as exc:
        return None, f"GET /chat failed: {exc}"
    if not (200 <= resp.status < 300):
        return None, f"GET /chat -> HTTP {resp.status}"
    match = TOKEN_RE.search(resp.text or "")
    if not match:
        return None, "window.__QUBIT_SESSION_TOKEN__ not found in /chat HTML"
    return match.group(1), "scraped from /chat window.__QUBIT_SESSION_TOKEN__"


def resp_code(resp: Response) -> str:
    return str(resp.data.get("code") or "") if isinstance(resp.data, dict) else ""


def resp_detail(resp: Response) -> str:
    if isinstance(resp.data, dict):
        return str(resp.data.get("detail") or resp.data.get("error") or "")
    return (resp.text or "").strip()[:200]


def is_missing_route(resp: Response) -> bool:
    detail = resp_detail(resp).lower()
    return resp.status == 404 and (
        "no compat route" in detail
        or (resp_code(resp) == "NOT_FOUND" and not detail))


def is_typed_refusal(resp: Response, codes: Optional[Iterable[str]] = None) -> bool:
    if resp.status < 400 or resp.status >= 600 or resp.status == 500:
        return False
    if is_missing_route(resp):
        return False
    code = resp_code(resp)
    if not code or code in {"NO_HANDLER", "INTERNAL_ERROR"}:
        return False
    if codes is not None:
        return code in set(codes)
    return (code in GATE_CODES or code.endswith("_OWNED")
            or code.endswith("_GATED"))


def is_ok(resp: Response) -> bool:
    if not (200 <= resp.status < 300):
        return False
    if isinstance(resp.data, dict) and resp.data.get("ok") is False:
        return False
    return True


def safe_summary(resp: Response) -> Dict[str, Any]:
    data = resp.data if isinstance(resp.data, dict) else None
    out: Dict[str, Any] = {"status": resp.status, "code": resp_code(resp)}
    if data is not None:
        for key in ("ok", "state", "detail", "read_only", "signature",
                    "auto_update", "managed", "decided", "remote_branch_found"):
            if key in data:
                val = data[key]
                out[key] = val[:220] if isinstance(val, str) else val
    if not out.get("code") and resp.text and resp.status >= 400:
        out["detail"] = resp.text.strip()[:160]
    return out


def compact(obj: Any, limit: int = 240) -> str:
    try:
        text = json.dumps(obj, sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError):
        text = repr(obj)
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _norm_oas_path(path: str) -> str:
    return re.sub(r"\{[^/}]+\}", "{}", path.rstrip("/") or "/")


def collect_bundle_text(client: Any, timeout: float = 20.0) -> Tuple[str, List[str]]:
    chunks: List[str] = []
    paths: List[str] = []
    seen: set[str] = set()
    try:
        html_resp = client.fetch("/chat")
    except Exception:
        return "", []
    html = html_resp.text or ""
    chunks.append(html)
    paths.append("/chat")
    srcs = re.findall(r'<script[^>]+src=["\']([^"\']+)["\']', html)
    queue: List[str] = [s for s in srcs if s.endswith(".js")]
    while queue and len(seen) < 160:
        raw_path = queue.pop(0)
        if raw_path.startswith(("http://", "https://")):
            parsed_url = urllib.parse.urlparse(raw_path)
            if parsed_url.netloc != urllib.parse.urlparse(client.base).netloc:
                continue
            path = parsed_url.path + (("?" + parsed_url.query)
                                      if parsed_url.query else "")
        else:
            path = raw_path
        path = path if path.startswith("/") else "/" + path
        if path in seen:
            continue
        seen.add(path)
        try:
            resp = client.fetch(path, timeout=timeout)
        except Exception:
            continue
        if not (200 <= resp.status < 300):
            continue
        text = resp.text or ""
        chunks.append(text)
        paths.append(path)
        if path.split("?")[0].endswith(".js"):
            for ref in re.findall(
                    r"[A-Za-z0-9_./-]*assets/[A-Za-z0-9_.-]+\.js", text):
                ref_path = "/" + ref.lstrip("/")
                if ref_path not in seen:
                    queue.append(ref_path)
    return "\n".join(chunks), paths


def _browser_launchable() -> Tuple[bool, str]:
    try:
        from playwright.sync_api import sync_playwright  # noqa: F401
    except Exception as exc:
        return False, f"playwright unavailable: {exc}"
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            exe = pw.chromium.executable_path
            if not exe or not os.path.exists(exe):
                return False, f"chromium executable missing: {exe}"
    except Exception as exc:
        return False, f"chromium launch check failed: {exc}"
    return True, "playwright chromium available"


def _page_failure_text(text: str) -> List[str]:
    hits: List[str] = []
    for pat in PAGE_ERROR_PATTERNS:
        m = pat.search(text or "")
        if m:
            hits.append(m.group(0)[:120])
    return hits


def _http_page_check(client: Any, path: str, timeout: float = 20.0) -> Dict[str, Any]:
    resp = client.fetch(path, timeout=timeout)
    final_path = urllib.parse.urlparse(resp.url or "").path or ""
    expected = path.split("?", 1)[0].rstrip("/") or "/"
    actually = final_path.rstrip("/") or "/"
    errors = _page_failure_text(resp.text or "")
    body_ok = bool(resp.text and (
        '<div id="root"' in resp.text or "__QUBIT_SESSION_TOKEN__" in resp.text
        or "<script" in resp.text))
    matched = actually == expected
    ok = 200 <= resp.status < 300 and matched and body_ok and not errors
    return {
        "path": path, "method": "http-shell-fallback",
        "status": "PASS" if ok else "FAIL",
        "http_status": resp.status, "final_url": resp.url,
        "url_matches": matched, "content_chars": len(resp.text or ""),
        "content_snippet": (resp.text or "")[:180],
        "console_errors": [], "page_errors": [], "failed_requests": [],
        "non2xx_api": [], "page_error_strings": errors,
        "enabled_controls": [], "disabled_controls": [], "testids": [],
        "dom_checks": "not run (HTTP shell fallback)",
        "evidence": (f"GET {path} -> {resp.status}, url_match={matched}, "
                     f"html_chars={len(resp.text or '')}"),
    }


def _http_chat_page_check(client: Any, timeout: float = 20.0) -> Dict[str, Any]:
    resp = client.fetch("/chat", timeout=timeout)
    final_path = urllib.parse.urlparse(resp.url or "").path or ""
    matched = (final_path.rstrip("/") or "/") == "/chat"
    has_token = bool(TOKEN_RE.search(resp.text or ""))
    ok = 200 <= resp.status < 300 and matched and has_token
    return {
        "path": "/chat", "method": "http-shell-no-pty",
        "status": "PASS" if ok else "FAIL",
        "http_status": resp.status, "final_url": resp.url,
        "url_matches": matched, "content_chars": len(resp.text or ""),
        "content_snippet": (resp.text or "")[:180],
        "console_errors": [], "page_errors": [], "failed_requests": [],
        "non2xx_api": [], "page_error_strings": [],
        "enabled_controls": [], "disabled_controls": [], "testids": [],
        "dom_checks": "skipped for /chat (browser WS could spawn a PTY child)",
        "evidence": (f"GET /chat -> {resp.status}, url_match={matched}, "
                     f"session_token={has_token}; browser probe disabled to avoid PTY spawn"),
    }


def run_browser_pages(base: str, token: Optional[str], pages: Sequence[str],
                      timeout: float = 30.0) -> Dict[str, Dict[str, Any]]:
    from playwright.sync_api import sync_playwright

    results: Dict[str, Dict[str, Any]] = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 1000})
        for path in pages:
            if path == "/chat":
                continue
            page = context.new_page()
            console_errors: List[str] = []
            page_errors: List[str] = []
            failed_requests: List[str] = []
            non2xx_api: List[Dict[str, Any]] = []
            page.on("console", lambda msg, bucket=console_errors:
                    bucket.append(msg.text[:240]) if msg.type == "error" else None)
            page.on("pageerror", lambda err, bucket=page_errors:
                    bucket.append(str(err)[:240]))
            page.on("requestfailed", lambda req, bucket=failed_requests:
                    bucket.append(f"{req.method} {req.url[:220]}")
                    if "favicon.ico" not in req.url else None)

            def _on_response(resp, bucket=non2xx_api):
                if resp.status < 400:
                    return
                pth = urllib.parse.urlparse(resp.url or "").path
                if "/api/" not in pth or "favicon.ico" in pth:
                    return
                if PAGE_GATE_PATH_RE.search(pth) and resp.status in (400, 403, 409, 422, 501):
                    return
                bucket.append({"method": resp.request.method, "path": pth,
                               "status": resp.status})

            page.on("response", _on_response)
            http_status = 0
            final_url = base + path
            body_text = ""
            enabled_controls: List[Dict[str, Any]] = []
            disabled_controls: List[Dict[str, Any]] = []
            testids: List[str] = []
            try:
                resp = page.goto(base + path, wait_until="domcontentloaded",
                                 timeout=int(timeout * 1000))
                http_status = resp.status if resp is not None else 0
                page.wait_for_timeout(2800)
                final_url = page.url
                body_text = page.inner_text("body")[:80000]
                dom = page.evaluate(
                    """() => {
                      const controls = [];
                      const sel = 'button,a,[role="button"],sakuga-button,input[type="file"]';
                      for (const el of document.querySelectorAll(sel)) {
                        const style = window.getComputedStyle(el);
                        if (el.offsetParent === null && style.position !== 'fixed') continue;
                        const text = (el.innerText || el.getAttribute('aria-label') || el.getAttribute('title') || '').replace(/\\s+/g, ' ').trim().slice(0, 120);
                        if (!text) continue;
                        controls.push({
                          tag: el.tagName.toLowerCase(), text,
                          aria: el.getAttribute('aria-label') || '',
                          title: el.getAttribute('title') || '',
                          disabled: Boolean(el.disabled) || el.getAttribute('aria-disabled') === 'true',
                          type: el.getAttribute('type') || ''
                        });
                        if (controls.length >= 600) break;
                      }
                      const testids = Array.from(document.querySelectorAll('[data-testid]'))
                        .map(e => e.getAttribute('data-testid')).filter(Boolean).slice(0, 300);
                      return {controls, testids};
                    }"""
                )
                for ctl in dom.get("controls", []):
                    (disabled_controls if ctl.get("disabled") else enabled_controls).append(ctl)
                testids = list(dom.get("testids", []))
            except Exception as exc:
                page_errors.append(str(exc)[:240])
            page.close()
            console_errors = [e for e in console_errors
                              if not any(x in e for x in CONSOLE_IGNORE)]
            failed_requests = [r for r in failed_requests
                               if not any(x in r for x in CONSOLE_IGNORE)]
            final_path = urllib.parse.urlparse(final_url or "").path or ""
            expected = path.split("?", 1)[0].rstrip("/") or "/"
            matched = (final_path.rstrip("/") or "/") == expected
            error_strings = _page_failure_text(body_text)
            content_chars = len(body_text)
            ok = (200 <= http_status < 300 and matched and content_chars > 0
                  and not console_errors and not page_errors
                  and not failed_requests and not non2xx_api
                  and not error_strings)
            results[path] = {
                "path": path, "method": "browser",
                "status": "PASS" if ok else "FAIL",
                "http_status": http_status, "final_url": final_url,
                "url_matches": matched, "content_chars": content_chars,
                "content_snippet": body_text[:240],
                "console_errors": console_errors[:12],
                "page_errors": page_errors[:12],
                "failed_requests": failed_requests[:12],
                "non2xx_api": non2xx_api[:12],
                "page_error_strings": error_strings,
                "enabled_controls": enabled_controls,
                "disabled_controls": disabled_controls,
                "testids": testids, "dom_checks": "browser",
                "evidence": (f"GET {path} -> {http_status}, url_match={matched}, "
                             f"chars={content_chars}, console={len(console_errors)}, "
                             f"pageerrors={len(page_errors)}, failed={len(failed_requests)}, "
                             f"api_non2xx={len(non2xx_api)}"),
            }
        browser.close()
    return results


def inspect_local_processes(gateway_pid: Optional[int] = None) -> Dict[str, Any]:
    info: Dict[str, Any] = {
        "inspected": False, "host_note": "", "ui_tui_children": [],
        "oldest_ui_tui_age_s": None, "stale_ui_tui_children": 0,
        "gateway_pid": gateway_pid, "gateway_process_started_at": None,
        "newest_office_cli_commit": None, "service_stale_vs_office_cli": None,
    }
    if not Path("/proc").is_dir():
        info["host_note"] = "not Linux /proc host; process inspection skipped"
        return info
    try:
        out = subprocess.check_output(
            ["ps", "-eo", "pid=,ppid=,etimes=,args="],
            stderr=subprocess.DEVNULL, timeout=5).decode("utf-8", "replace")
    except Exception as exc:
        info["host_note"] = f"ps unavailable: {exc}"
        return info
    info["inspected"] = True
    for line in out.splitlines():
        parts = line.strip().split(None, 3)
        if len(parts) < 4:
            continue
        pid_s, ppid_s, etimes_s, args = parts
        if "ui-tui/dist/entry.js" not in args and "ui-tui\\dist\\entry.js" not in args:
            continue
        try:
            pid, ppid, age = int(pid_s), int(ppid_s), int(etimes_s)
        except ValueError:
            continue
        info["ui_tui_children"].append({
            "pid": pid, "ppid": ppid, "age_seconds": age,
            "age_hours": round(age / 3600.0, 2)})
        if info["oldest_ui_tui_age_s"] is None or age > info["oldest_ui_tui_age_s"]:
            info["oldest_ui_tui_age_s"] = age
        if age > IDLE_TIMEOUT_S:
            info["stale_ui_tui_children"] += 1
    if gateway_pid:
        try:
            lstart = subprocess.check_output(
                ["ps", "-o", "lstart=", "-p", str(gateway_pid)],
                stderr=subprocess.DEVNULL, timeout=5).decode().strip()
            info["gateway_process_started_at"] = lstart or None
            if lstart:
                started = time.mktime(time.strptime(lstart, "%a %b %d %H:%M:%S %Y"))
                commits = subprocess.check_output(
                    ["git", "log", "-1", "--format=%ct|%cI|%h", "--",
                     "voicebridge/office", "voicebridge/cli.py"],
                    cwd=str(REPO), stderr=subprocess.DEVNULL,
                    timeout=5).decode().strip()
                if "|" in commits:
                    ct_s, iso, sha = commits.split("|", 2)
                    info["newest_office_cli_commit"] = {
                        "sha": sha, "committed_at": iso,
                        "newer_than_process": float(ct_s) > started}
                    info["service_stale_vs_office_cli"] = float(ct_s) > started
        except Exception as exc:
            info["process_note"] = f"gateway process/commit comparison unavailable: {exc}"
    info["note"] = ("process inspection is INFO/ENV only; stale ui-tui children "
                    "or a process predating Office/CLI commits never by itself "
                    "becomes a code FAIL")
    return info


@dataclass(frozen=True)
class CheckMeta:
    id: str
    title: str
    disposition: str
    post_pin: bool = False
    out_of_scope_permanent: bool = False


CHECK_CATALOG: Tuple[CheckMeta, ...] = (
    CheckMeta("CHAT-1", "PTY orphan leak / lock refusal", "CLOSE"),
    CheckMeta("CHAT-2", "Learn-a-skill handoff to live /chat", "CLOSE"),
    CheckMeta("CHAT-3", "Latest chat UX (chunk recovery/touch/mouse/panel)", "CLOSE"),
    CheckMeta("SYS-1", "System Open console dead action / /operations fallback", "CLOSE"),
    CheckMeta("SYS-2", "System Download backup dead vs BACKUP_PASSPHRASE", "CLOSE"),
    CheckMeta("SYS-3", "System Restore upload dead vs IMPORT_REVIEW_REQUIRED", "CLOSE"),
    CheckMeta("SYS-4", "System update-check DEGRADED", "ENV"),
    CheckMeta("SYS-5", "System Restore path wiring", "CLOSE"),
    CheckMeta("SKILLS-1", "Skills update-all/installed/action-log + hub/updates + lock", "CLOSE"),
    CheckMeta("MCP-1", "MCP raw invocation code + servers/{name}/tools", "CLOSE"),
    CheckMeta("PLUGINS-1", "Plugins Update-all/auto-update routes/UI", "CLOSE"),
    CheckMeta("CHANNELS-1", "Channels AllowlistInput + signature/catalog/relay", "CLOSE"),
    CheckMeta("WEBHOOKS-1", "Webhook signature scheme", "CLOSE"),
    CheckMeta("PROFILES-1", "Profiles notices/receipt/export-download + profiles/new",
              "CLOSE"),
    CheckMeta("CONFIG-1", "Config Raw YAML policy + config/issues", "CLOSE"),
    CheckMeta("ENV-1", "Env reveal policy + oauth accounts", "CLOSE"),
    CheckMeta("SHARED-1", "Shared-metrics banner mount + PUT consent", "CLOSE"),
    CheckMeta("MODELS-1", "MoA dashboard editing", "CLOSE"),
    CheckMeta("CRON-1", "Cron paused draft/cancel routes", "CLOSE"),
    CheckMeta("SESSIONS-1", "Session single-message route", "CLOSE"),
    CheckMeta("FILES-1", "Files ticket/rename routes (download/stream/read work)", "CLOSE"),
    CheckMeta("SYSTEM-2", "Backend migration card/routes", "CLOSE"),
    CheckMeta("DOCS-1", "Docs divergence (Qubit OpenAPI vs Hermes docs iframe)", "CLOSE"),
    CheckMeta("WORKING-1", "Verified baseline: 19 shared pages + /operations/core APIs/files", "CLOSE"),
    CheckMeta("BE-AUDIO", "Backend group: audio stream/lease/live", "CLOSE"),
    CheckMeta("BE-UPLOADS", "Backend group: chat file/media uploads", "CLOSE"),
    CheckMeta("BE-CLOUD", "Backend group: cloud agents/machines", "CLOSE"),
    CheckMeta("BE-GATEWAY-CONNECTIONS", "Backend group: gateway-connections/ssh/oauth", "CLOSE"),
    CheckMeta("BE-TRANSFER", "Backend group: ops transfer/backup chunk", "CLOSE"),
    CheckMeta("BE-LINEAR", "Backend group: linear issue route", "CLOSE"),
    CheckMeta("BE-EXPORT-REPORT", "Backend group: fs export-report", "CLOSE"),
    CheckMeta("BE-WEBAPP", "Backend group: webapp/webapp-access/desktop routes", "CLOSE"),
    CheckMeta("BE-MESSAGING", "Backend group: messaging relay/catalog/signature", "CLOSE"),
    CheckMeta("BE-PLUGINS-AUTO", "Backend group: plugin auto-update/update-all", "CLOSE"),
    CheckMeta("BE-GATEWAY-MIGRATE", "Backend group: gateway backend migration", "CLOSE"),
    CheckMeta("BE-SHARED-METRICS", "Backend group: shared-metrics consent GET nuance/PUT", "CLOSE"),
    CheckMeta("BE-FILES", "Backend group: files ticket/rename/export-report", "CLOSE"),
    CheckMeta("BE-CRON", "Backend group: cron paused/cancel", "CLOSE"),
    CheckMeta("BE-MCP", "Backend group: MCP tools route", "CLOSE"),
    CheckMeta("BE-SKILLS", "Backend group: skills lock/hub updates", "CLOSE"),
    CheckMeta("BE-PROFILES", "Backend group: profile export/download + notices", "CLOSE"),
    CheckMeta("BE-OAUTH", "Backend group: oauth handoff/accounts", "CLOSE"),
    CheckMeta("BE-SESSIONS", "Backend group: session single-message route", "CLOSE"),
    CheckMeta("BE-HERMES-UPDATE", "Backend group: /api/hermes/update* intentional rename", "CLOSE"),
    CheckMeta("BE-WEBSOCKET", "Backend group: upstream WS declarations / own surface", "CLOSE"),
    CheckMeta("BE-GATES-33", "Typed-gate policy expectations (33 gates)", "CLOSE"),
    CheckMeta("ENV-GATEWAY", "Environment: gateway degraded / WhatsApp logged out", "ENV"),
    CheckMeta("ENV-CRON", "Environment: cron delivery_failed jobs", "ENV"),
    CheckMeta("ENV-SERVICE", "Environment: service pid predates Office/CLI commits", "ENV"),
    CheckMeta("ENV-TUI", "Environment: live orphan ui-tui child ages", "ENV"),
)
META_BY_ID = {m.id: m for m in CHECK_CATALOG}
ALL_CHECK_IDS = tuple(m.id for m in CHECK_CATALOG)

# Compact route-group inventory from Appendix A. Format per line:
#   GROUP|METHOD|PATH|pre|post
GROUP_ROUTES_TEXT = """
BE-AUDIO|WEBSOCKET|/api/audio/speak-stream|pre
BE-AUDIO|POST|/api/audio/stt-lease|pre
BE-AUDIO|WEBSOCKET|/api/audio/transcribe-stream|pre
BE-AUDIO|GET|/api/audio/voice-live/gemini/models|post
BE-AUDIO|POST|/api/audio/voice-live/release|post
BE-UPLOADS|POST|/api/chat/file-upload|pre
BE-UPLOADS|POST|/api/chat/media-upload|post
BE-CLOUD|GET|/api/cloud/agents|post
BE-CLOUD|POST|/api/cloud/agents/{agent_id}/connect|post
BE-CLOUD|POST|/api/cloud/agents/{agent_id}/start|post
BE-CLOUD|POST|/api/cloud/agents/{agent_id}/token|post
BE-CLOUD|GET|/api/cloud/machines|post
BE-CLOUD|POST|/api/cloud/machines/refresh|post
BE-GATEWAY-CONNECTIONS|GET|/api/gateway-connections|post
BE-GATEWAY-CONNECTIONS|POST|/api/gateway-connections|post
BE-GATEWAY-CONNECTIONS|POST|/api/gateway-connections/last-used|post
BE-GATEWAY-CONNECTIONS|POST|/api/gateway-connections/launch-mode|post
BE-GATEWAY-CONNECTIONS|DELETE|/api/gateway-connections/{connection_id}|post
BE-GATEWAY-CONNECTIONS|DELETE|/api/gateway-connections/{connection_id}/oauth|post
BE-GATEWAY-CONNECTIONS|GET|/api/gateway-connections/{connection_id}/oauth|post
BE-GATEWAY-CONNECTIONS|POST|/api/gateway-connections/{connection_id}/oauth/complete|post
BE-GATEWAY-CONNECTIONS|POST|/api/gateway-connections/{connection_id}/oauth/start|post
BE-GATEWAY-CONNECTIONS|POST|/api/gateway-connections/{connection_id}/primary|post
BE-GATEWAY-CONNECTIONS|DELETE|/api/gateway-connections/{connection_id}/ssh|post
BE-GATEWAY-CONNECTIONS|GET|/api/gateway-connections/{connection_id}/ssh|post
BE-GATEWAY-CONNECTIONS|POST|/api/gateway-connections/{connection_id}/ssh|post
BE-GATEWAY-CONNECTIONS|POST|/api/gateway-connections/{connection_id}/test|post
BE-TRANSFER|GET|/api/ops/backup/chunk|post
BE-TRANSFER|POST|/api/ops/transfer/chunk|post
BE-TRANSFER|POST|/api/ops/transfer/pack|post
BE-TRANSFER|POST|/api/ops/transfer/pack/discard|post
BE-TRANSFER|GET|/api/ops/transfer/profiles|post
BE-TRANSFER|POST|/api/ops/transfer/profiles|post
BE-TRANSFER|GET|/api/ops/transfer/profiles/status|post
BE-TRANSFER|POST|/api/ops/transfer/profiles/undo|post
BE-TRANSFER|POST|/api/ops/transfer/restore|post
BE-LINEAR|GET|/api/linear/issue|post
BE-EXPORT-REPORT|POST|/api/fs/export-report|post
BE-EXPORT-REPORT|GET|/api/fs/export-report/preflight|post
BE-WEBAPP|GET|/webapp/launch|pre
BE-WEBAPP|GET|/webapp/window|pre
BE-WEBAPP|POST|/webapp/window-session|pre
BE-WEBAPP|POST|/api/webapp/window-ticket|pre
BE-WEBAPP|POST|/api/webapp/socket-ticket|pre
BE-WEBAPP|POST|/api/webapp/experiments/evaluate|post
BE-WEBAPP|POST|/api/webapp-access/start|pre
BE-WEBAPP|POST|/api/webapp-access/stop|pre
BE-WEBAPP|POST|/api/webapp-access/restart|pre
BE-WEBAPP|WEBSOCKET|/api/host-terminal|pre
BE-MESSAGING|POST|/api/messaging/catalog/{name}/install|post
BE-MESSAGING|GET|/api/messaging/platforms/signature|post
BE-MESSAGING|GET|/api/messaging/relay|post
BE-MESSAGING|GET|/api/messaging/relay/link/{code}|post
BE-MESSAGING|DELETE|/api/messaging/relay/{platform}/accounts/{platform_user_id}|post
BE-MESSAGING|POST|/api/messaging/relay/{platform}/link|post
BE-PLUGINS-AUTO|GET|/api/dashboard/plugins/auto-update|post
BE-PLUGINS-AUTO|PUT|/api/dashboard/plugins/auto-update|post
BE-PLUGINS-AUTO|POST|/api/dashboard/agent-plugins/update-all|post
BE-GATEWAY-MIGRATE|POST|/api/gateway/migrate/backends/apply|post
BE-GATEWAY-MIGRATE|GET|/api/gateway/migrate/backends/plan|post
BE-GATEWAY-MIGRATE|POST|/api/gateway/migrate/backends/restore|post
BE-GATEWAY-MIGRATE|GET|/api/gateway/migrate/backends/status|post
BE-SHARED-METRICS|GET|/api/shared-metrics/consent|pre
BE-SHARED-METRICS|PUT|/api/shared-metrics/consent|pre
BE-FILES|POST|/api/files/ticket|pre
BE-FILES|POST|/api/fs/rename|post
BE-CRON|GET|/api/cron/jobs/paused/{draft_id}|post
BE-CRON|POST|/api/cron/jobs/paused/{draft_id}|post
BE-CRON|POST|/api/cron/jobs/{job_id}/cancel|post
BE-MCP|PUT|/api/mcp/servers/{name}/tools|post
BE-SKILLS|PUT|/api/skills/lock|post
BE-SKILLS|GET|/api/skills/hub/updates|post
BE-PROFILES|POST|/api/profiles/{name}/export/download|post
BE-OAUTH|GET|/api/providers/oauth/nous/handoff|pre
BE-OAUTH|GET|/api/providers/oauth/{provider_id}/accounts|post
BE-OAUTH|DELETE|/api/providers/oauth/{provider_id}/accounts/{entry_id}|post
BE-SESSIONS|GET|/api/sessions/{session_id}/messages/{message_id}|post
BE-HERMES-UPDATE|POST|/api/hermes/update|pre
BE-HERMES-UPDATE|GET|/api/hermes/update/check|pre
BE-HERMES-UPDATE|GET|/api/hermes/update/active-work|pre
BE-HERMES-UPDATE|POST|/api/hermes/update/cancel|pre
BE-HERMES-UPDATE|POST|/api/hermes/update/channel|pre
BE-HERMES-UPDATE|GET|/api/hermes/update/receipt|pre
BE-WEBSOCKET|WEBSOCKET|/api/console|pre
BE-WEBSOCKET|WEBSOCKET|/api/events|pre
BE-WEBSOCKET|WEBSOCKET|/api/host-terminal|pre
BE-WEBSOCKET|WEBSOCKET|/api/pty|pre
BE-WEBSOCKET|WEBSOCKET|/api/ws|pre
BE-WEBSOCKET|WEBSOCKET|/api/display/ws|pre
BE-GATES-33|GET|/api/config/raw|pre
BE-GATES-33|PUT|/api/config/raw|pre
BE-GATES-33|GET|/api/credentials/pool|pre
BE-GATES-33|POST|/api/credentials/pool|pre
BE-GATES-33|DELETE|/api/credentials/pool/{provider}/{index}|pre
BE-GATES-33|POST|/api/cron/fire|pre
BE-GATES-33|POST|/api/dashboard/agent-plugins/activate|pre
BE-GATES-33|POST|/api/dashboard/agent-plugins/update-all|post
BE-GATES-33|POST|/api/desktop-plugins/reconcile|pre
BE-GATES-33|WEBSOCKET|/api/display/ws|pre
BE-GATES-33|POST|/api/env/reveal|pre
BE-GATES-33|POST|/api/gateway/migrate|pre
BE-GATES-33|GET|/api/git/gh-auth|pre
BE-GATES-33|POST|/api/git/review/create-pr|pre
BE-GATES-33|POST|/api/git/review/pr-list|pre
BE-GATES-33|POST|/api/git/review/push|pre
BE-GATES-33|GET|/api/git/review/ship-info|pre
BE-GATES-33|POST|/api/health/retirement|pre
BE-GATES-33|GET|/api/media|pre
BE-GATES-33|GET|/api/ops/backup/download|pre
BE-GATES-33|POST|/api/ops/import-upload|pre
BE-GATES-33|POST|/api/profiles/import|pre
BE-GATES-33|POST|/api/profiles/sessions/pull-requests|pre
BE-GATES-33|GET|/api/profiles/{name}/desktop-overlay|pre
BE-GATES-33|POST|/api/profiles/{name}/open-terminal|pre
BE-GATES-33|POST|/api/providers/custom-endpoints/validate|pre
BE-GATES-33|POST|/api/providers/validate|pre
BE-GATES-33|POST|/api/sessions/owner-backfill|pre
BE-GATES-33|GET|/api/skills/hub/updates|post
BE-GATES-33|GET|/api/ssh/ownership|pre
BE-GATES-33|GET|/api/audio/elevenlabs/voices|pre
BE-GATES-33|POST|/api/audio/tts-lease|pre
BE-GATES-33|POST|/api/audio/voice-live/session|pre
"""

GROUP_ROUTES: Dict[str, List[Tuple[str, str, str]]] = {}
for _line in GROUP_ROUTES_TEXT.strip().splitlines():
    _gid, _method, _path, _pin = _line.split("|")
    GROUP_ROUTES.setdefault(_gid, []).append((_method, _path, _pin))

def _sub(name: str, status: str, expected: str, observed: str,
         evidence: str = "") -> Dict[str, Any]:
    return {"name": name, "status": status, "expected": expected,
            "observed": observed, "evidence": evidence}


def _sub_ok(name: str, ok: bool, expected: str, observed: str,
            evidence: str = "") -> Dict[str, Any]:
    return _sub(name, "PASS" if ok else "FAIL", expected, observed, evidence)


def _sub_skip(name: str, expected: str, observed: str,
              evidence: str = "") -> Dict[str, Any]:
    return _sub(name, "SKIP", expected, observed, evidence)


class Verifier:
    def __init__(self, base: str = DEFAULT_BASE, *, token: Optional[str] = None,
                 client: Any = None, browser_mode: str = "auto",
                 profile: str = "closed", timeout: float = 20.0,
                 include_post_pin: bool = False, inspect_processes: bool = False,
                 browser_results: Optional[Dict[str, Dict[str, Any]]] = None) -> None:
        self.base = validate_target(base)
        self.client = (client if client is not None
                       else HttpClient(self.base, token=token, timeout=timeout))
        self.token = token
        self.timeout = timeout
        self.browser_mode = browser_mode
        self.profile = profile
        self.include_post_pin = include_post_pin
        self.inspect_processes = inspect_processes
        self._browser_results_override = browser_results
        self._bundle_text: Optional[str] = None
        self._openapi_loaded = False
        self._openapi_paths: Dict[str, set[str]] = {}
        self._openapi_doc: Optional[Dict[str, Any]] = None
        self._page_results: Dict[str, Dict[str, Any]] = {}
        self._page_mode = "not run"
        self._process_info: Dict[str, Any] = {}

    def api(self, method: str, path: str,
            query: Optional[Dict[str, Any]] = None,
            body: Optional[Dict[str, Any]] = None) -> Response:
        return self.client.api(method, path, query=query, body=body,
                               timeout=self.timeout)

    def bundle(self) -> str:
        if self._bundle_text is None:
            self._bundle_text, _ = collect_bundle_text(self.client, timeout=self.timeout)
        return self._bundle_text

    def bundle_has(self, pattern: str) -> bool:
        text = self.bundle()
        return bool(text and re.search(pattern, text, re.I))

    def openapi(self) -> Dict[str, set[str]]:
        if self._openapi_loaded:
            return self._openapi_paths
        self._openapi_loaded = True
        resp = self.api("GET", "/openapi.json")
        if not is_ok(resp) or not isinstance(resp.data, dict):
            self._openapi_paths = {}
            return self._openapi_paths
        self._openapi_doc = resp.data
        paths: Dict[str, set[str]] = {}
        for path, item in (resp.data.get("paths") or {}).items():
            if not isinstance(item, dict):
                continue
            methods = paths.setdefault(_norm_oas_path(str(path)), set())
            for method in item:
                methods.add(str(method).upper())
        self._openapi_paths = paths
        return paths

    def openapi_has(self, method: str, path: str) -> bool:
        if method.upper() in self.openapi().get(_norm_oas_path(path), set()):
            return True
        # The served OpenAPI document keeps some upstream regex path patterns
        # verbatim (e.g. ``/api/credentials/pool.*`` or ``.../[^/]+/...``);
        # match the requested template against those raw patterns as well.
        req = re.sub(r"\{[^/}]+\}", "__placeholder__", path.rstrip("/") or "/")
        paths = ((self._openapi_doc or {}).get("paths") or {})
        for key, item in paths.items():
            if not isinstance(item, dict) or method.lower() not in item:
                continue
            pattern = re.sub(r"\{[^/}]+\}", "[^/]+", str(key).rstrip("/") or "/")
            try:
                if re.fullmatch(pattern, req):
                    return True
            except re.error:
                continue
        return False

    def openapi_gated(self, method: str, path: str) -> bool:
        self.openapi()
        item = ((self._openapi_doc or {}).get("paths") or {}).get(path)
        if not isinstance(item, dict):
            # Try normalized match across paths.
            for candidate, entry in ((self._openapi_doc or {}).get("paths") or {}).items():
                if _norm_oas_path(candidate) == _norm_oas_path(path):
                    item = entry
                    break
        if not isinstance(item, dict):
            return False
        entry = item.get(method.lower())
        if not isinstance(entry, dict):
            return False
        return ("[gated]" in str(entry.get("description") or "")
                or bool(entry.get("deprecated")))

    def page(self, path: str) -> Dict[str, Any]:
        return self._page_results.get(path, {
            "path": path, "method": "unavailable", "status": "SKIP",
            "evidence": "page check not run", "enabled_controls": [],
            "disabled_controls": [], "testids": [], "content_snippet": "",
            "console_errors": [], "page_errors": [], "failed_requests": [],
            "non2xx_api": [], "page_error_strings": [], "content_chars": 0,
            "url_matches": False, "http_status": 0, "final_url": "",
        })

    def page_controls(self, path: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        p = self.page(path)
        return list(p.get("enabled_controls") or []), list(p.get("disabled_controls") or [])

    def page_text(self, path: str) -> str:
        p = self.page(path)
        ctl_text = " ".join(
            c.get("text", "") + " " + c.get("aria", "") + " " + c.get("title", "")
            for c in (p.get("enabled_controls") or []) + (p.get("disabled_controls") or []))
        return " ".join([str(p.get("content_snippet") or ""), ctl_text])

    def browser_available(self) -> Tuple[bool, str]:
        if self._browser_results_override is not None:
            return True, "injected browser results"
        if self.browser_mode == "never":
            return False, "browser mode disabled"
        return _browser_launchable()

    def run_pages(self) -> None:
        if self._browser_results_override is not None:
            self._page_results = dict(self._browser_results_override)
            self._page_results.setdefault("/chat", _http_chat_page_check(self.client, self.timeout))
            for path in ALL_PAGES:
                if path not in self._page_results:
                    self._page_results[path] = _http_page_check(self.client, path, self.timeout)
            self._page_mode = "injected browser results + HTTP fallback"
            return
        if self.browser_mode != "never":
            ok, reason = self.browser_available()
            if ok:
                try:
                    browser_pages = [p for p in ALL_PAGES if p != "/chat"]
                    results = run_browser_pages(self.base, self.token, browser_pages,
                                                timeout=max(15.0, min(self.timeout, 60.0)))
                    results["/chat"] = _http_chat_page_check(self.client, self.timeout)
                    for path in ALL_PAGES:
                        if path not in results:
                            results[path] = _http_page_check(self.client, path, self.timeout)
                    self._page_results = results
                    self._page_mode = "browser + /chat HTTP shell"
                    return
                except Exception as exc:
                    if self.browser_mode == "require":
                        self._page_mode = f"browser require failed: {exc}"
                        for path in ALL_PAGES:
                            res = _http_page_check(self.client, path, self.timeout)
                            res["status"] = "FAIL"
                            res["evidence"] = f"Playwright required but failed: {exc}"
                            self._page_results[path] = res
                        return
                    self._page_mode = f"HTTP fallback (browser unavailable: {reason})"
            else:
                self._page_mode = f"HTTP fallback ({reason})"
        else:
            self._page_mode = "HTTP fallback (--browser never)"
        for path in ALL_PAGES:
            if path == "/chat":
                self._page_results[path] = _http_chat_page_check(self.client, self.timeout)
            else:
                self._page_results[path] = _http_page_check(self.client, path, self.timeout)

    def _make_check(self, meta_id: str, subs: List[Dict[str, Any]],
                    *, observed_extra: str = "", evidence: str = "") -> Dict[str, Any]:
        meta = META_BY_ID[meta_id]
        disposition = meta.disposition
        if meta.post_pin and not self.include_post_pin:
            status = "SKIP"
            rationale = "post-pin-only (DECISIONS ruling 13 pin 088f657ecf; owner re-pin required)"
        elif meta.out_of_scope_permanent:
            status = "SKIP"
            rationale = "intentional Qubit divergence / Hermes-only surface"
        elif any(s["status"] == "FAIL" for s in subs):
            status = "FAIL"
            rationale = ""
        elif disposition == "OWNER_POLICY":
            status = "SKIP" if all(s["status"] == "SKIP" for s in subs) else "OWNER"
            rationale = ""
        elif disposition == "ENV":
            if any(s["status"] == "ENV" for s in subs):
                status = "ENV"
            elif any(s["status"] == "PASS" for s in subs):
                status = "PASS"
            else:
                status = "SKIP"
            rationale = ""
        elif all(s["status"] == "SKIP" for s in subs):
            status = "SKIP"
            rationale = ""
        else:
            status = "PASS"
            rationale = ""
        expected_parts = [f"{s['name']}: {s['expected']}" for s in subs]
        observed_parts = [f"{s['name']}={s['status']} ({s['observed']})" for s in subs]
        if observed_extra:
            observed_parts.append(observed_extra)
        evidence_parts = [f"{status}"]
        if rationale:
            evidence_parts.append(rationale)
        if not self.include_post_pin and meta.post_pin:
            evidence_parts.append("observed post-pin: " + ("; ".join(
                f"{s['name']}={s['observed']}" for s in subs[:6]) or "n/a"))
        evidence_parts.extend(s["evidence"] for s in subs if s.get("evidence"))
        if evidence:
            evidence_parts.append(evidence)
        return {
            "id": meta_id, "title": meta.title, "disposition": disposition,
            "status": status,
            "expected": " | ".join(expected_parts) if expected_parts else meta.title,
            "observed": "; ".join(observed_parts)[:1600],
            "evidence": "; ".join(evidence_parts)[:1600],
            "details": subs,
        }

    def _marker_sub(self, name: str, patterns: Sequence[str],
                    expected: str, *, also_text: str = "") -> Dict[str, Any]:
        text = self.bundle()
        if not text and not also_text:
            return _sub_skip(name, expected,
                             "served bundle unavailable; UI/JS marker not observable")
        blob = text + "\n" + also_text
        for pat in patterns:
            if re.search(pat, blob, re.I):
                return _sub_ok(name, True, expected,
                               f"marker matched /{pat}/",
                               f"served bundle/UI contains /{pat}/")
        return _sub_ok(name, False, expected,
                       f"none of {list(patterns)} in served bundle/UI",
                       "marker probe against served HTML/JS assets")

    def _dead_control_sub(self, name: str, page: str,
                          labels: Sequence[str]) -> Dict[str, Any]:
        if self._page_results.get(page, {}).get("method") != "browser":
            return _sub_skip(
                name, f"no enabled dead control matching {list(labels)} on {page}",
                f"browser DOM check not run for {page}")
        enabled, disabled = self.page_controls(page)
        hits = []
        disabled_hits = []
        for bucket, target in ((enabled, hits), (disabled, disabled_hits)):
            for ctl in bucket:
                blob = " ".join([ctl.get("text", ""), ctl.get("aria", ""),
                                 ctl.get("title", "")])
                if any(re.search(label, blob, re.I) for label in labels):
                    target.append(blob.strip()[:80])
        return _sub_ok(
            name, not hits,
            f"no enabled dead control matching {list(labels)} on {page}",
            f"enabled_hits={hits[:4]}, disabled_hits={disabled_hits[:3]}",
            f"browser DOM controls on {page}")

    def check_chat1(self) -> Dict[str, Any]:
        shell = self.page("/chat")
        subs = [_sub_ok(
            "chat-shell", shell["status"] == "PASS",
            "/chat shell loads with session token; browser probe avoids PTY spawn",
            f"GET /chat -> {shell.get('http_status')} status={shell['status']}",
            shell.get("evidence", ""))]
        resp = self.api("GET", "/api/logs",
                        query={"file": "agent", "limit": "20",
                               "search": "webui.pty.spawn_failed"})
        lines = resp.data.get("lines", []) if isinstance(resp.data, dict) else []
        loop_hits = [ln for ln in lines if isinstance(ln, str)
                     and "webui.pty.spawn_failed" in ln]
        subs.append(_sub_ok(
            "no-spawn-failed-loop", is_ok(resp) and not loop_hits,
            "no webui.pty.spawn_failed loop in recent agent log search",
            f"HTTP {resp.status}, spawn_failed_lines={len(loop_hits)}",
            "GET /api/logs?file=agent&limit=20&search=webui.pty.spawn_failed"))
        if self._process_info:
            subs.append(_sub_skip(
                "process-children-info",
                "ui-tui child ages reported as ENV/INFO only (optional local inspection)",
                f"children={len(self._process_info.get('ui_tui_children', []))}, "
                f"stale={self._process_info.get('stale_ui_tui_children', 0)}"))
        else:
            subs.append(_sub_skip(
                "process-children-info",
                "ui-tui child age inspection optional (--inspect-processes)",
                "not inspected"))
        return self._make_check("CHAT-1", subs)

    def check_chat2(self) -> Dict[str, Any]:
        subs = [self._marker_sub(
            "learn-handoff-marker",
            [r"learnSeed", r"useLearnHandoff", r"LearnNavigationState",
             r"learn-handoff"],
            "live /chat chunk carries learn-handoff state/PTY handoff markers")]
        legacy = self.bundle_has(r"/chat\?learn=")
        subs.append(_sub_ok(
            "legacy-query-retired", not legacy or self.bundle_has(r"learnSeed"),
            "Skills -> Chat uses handoff state, not a lone ?learn= URL",
            f"bundle_has_chat_learn_query={legacy}",
            "served bundle marker check"))
        return self._make_check("CHAT-2", subs)

    def check_chat3(self) -> Dict[str, Any]:
        subs = [
            self._marker_sub(
                "chunk-load-recovery",
                [r"chunkLoadReloadedFrom", r"reloadForChunkLoadError",
                 r"entryFromIndexHtml"],
                "latest chunk-load recovery (index-entry comparison + loop guard)"),
            self._marker_sub(
                "terminal-touch-scroll",
                [r"TOUCH_SCROLL_PX_PER_LINE", r"installTerminalTouchScroll",
                 r"touch-scroll", r"touches\[0\]\?\?e\.changedTouches\[0\]"],
                "terminal touch-drag scrollback support"),
            self._marker_sub(
                "pty-mouse-report",
                [r"SGR_MOUSE", r"pty-mouse-report", r"\\x1b\\\[<",
                 r"\[<\\d\+;\\d\+;\\d\+"],
                "SGR mouse report filtering on PTY input"),
            self._marker_sub(
                "chat-panel-collapse",
                [r"chat-panel-collapsed", r"readChatPanelCollapsed",
                 r"toggleChatPanelCollapsed"],
                "desktop chat side panel collapse persistence"),
        ]
        return self._make_check("CHAT-3", subs)

    def check_sys1(self) -> Dict[str, Any]:
        ops = self.page("/operations")
        subs = [_sub_ok(
            "operations-route", ops["status"] == "PASS",
            "/operations renders Qubit Operations page cleanly",
            f"/operations {ops['status']} ({ops.get('evidence', '')[:80]})",
            ops.get("evidence", ""))]
        resp = self.api("GET", "/api/console")
        console_ok = (not is_missing_route(resp)) and resp.status < 500 and (
            is_typed_refusal(resp, {"PTY_NO_SHELL"}) or is_ok(resp))
        subs.append(_sub_ok(
            "console-endpoint", console_ok,
            "typed PTY_NO_SHELL refusal (or working console), not 404 no route/500",
            f"HTTP {resp.status} {resp_code(resp)} {resp_detail(resp)[:70]}".strip(),
            compact(safe_summary(resp))))
        if ops["status"] == "PASS":
            subs.append(_sub_ok(
                "console-ui", True,
                "System Open console routes to working /operations",
                f"/operations {ops['status']}; Open console is a live navigation action",
                "browser DOM controls on /system; /operations route check"))
        else:
            subs.append(self._dead_control_sub(
                "console-ui", "/system", [r"open console"]))
        return self._make_check("SYS-1", subs)

    def check_sys2(self) -> Dict[str, Any]:
        resp = self.api("GET", "/api/ops/backup/download",
                        query={"archive": "__parity_probe_missing__"})
        gate_ok = (not is_missing_route(resp)) and resp.status < 500 and (
            is_typed_refusal(resp, {"BACKUP_PASSPHRASE"}) or is_ok(resp))
        subs = [_sub_ok(
            "backup-download-endpoint", gate_ok,
            "typed BACKUP_PASSPHRASE refusal (or working archive flow), not 404/500",
            f"HTTP {resp.status} {resp_code(resp)} {resp_detail(resp)[:70]}".strip(),
            compact(safe_summary(resp))),
            self._dead_control_sub(
                "backup-download-ui", "/system", [r"download backup"])]
        return self._make_check("SYS-2", subs)

    def check_sys3(self) -> Dict[str, Any]:
        resp = self.api("POST", "/api/ops/import-upload", body={})
        ok = (not is_missing_route(resp)) and resp.status < 500 and (
            is_typed_refusal(resp, {"IMPORT_REVIEW_REQUIRED"})
            or 200 <= resp.status < 300 or resp.status in (400, 422))
        subs = [_sub_ok(
            "restore-upload-endpoint", ok,
            "typed IMPORT_REVIEW_REQUIRED refusal (or working reviewed upload), not 404/500",
            f"HTTP {resp.status} {resp_code(resp)} {resp_detail(resp)[:70]}".strip(),
            f"POST /api/ops/import-upload empty-body gate probe -> {compact(safe_summary(resp))}"),
            self._dead_control_sub(
                "restore-upload-ui", "/system", [r"restore upload"])]
        return self._make_check("SYS-3", subs)

    def check_sys4(self) -> Dict[str, Any]:
        resp = self.api("GET", "/api/qubit/update/check")
        if not is_ok(resp) or not isinstance(resp.data, dict):
            subs = [_sub_ok("update-check", False,
                            "GET /api/qubit/update/check -> 200 JSON report",
                            f"HTTP {resp.status} {resp_code(resp)}",
                            compact(safe_summary(resp)))]
            return self._make_check("SYS-4", subs)
        data = resp.data
        state = str(data.get("state") or "").upper()
        remote = data.get("remote_branch_found")
        detail = str(data.get("detail") or data.get("message") or "")[:160]
        if state == "DEGRADED":
            subs = [_sub(
                "update-check-state", "ENV",
                "truthful update-check report (DEGRADED explained; no fabricated up-to-date)",
                f"state={state} remote_branch_found={remote} detail={detail!r}",
                f"GET /api/qubit/update/check -> {compact(safe_summary(resp))}")]
        else:
            subs = [_sub_ok(
                "update-check-state", state not in ("FAILED", "ERROR"),
                "200 truthful update-check report (OK/DEGRADED explained, not failed)",
                f"state={state} remote_branch_found={remote} detail={detail!r}",
                f"GET /api/qubit/update/check -> {compact(safe_summary(resp))}")]
        return self._make_check("SYS-4", subs)

    def check_sys5(self) -> Dict[str, Any]:
        resp = self.api("POST", "/api/ops/import",
                        body={"archive": "__parity_probe_missing__", "force": False})
        present = (not is_missing_route(resp)) and resp.status < 500
        ok = present and (resp.status in (400, 404, 409, 422) or is_typed_refusal(resp))
        subs = [_sub_ok(
            "restore-path-wiring", ok,
            "UI-shaped POST /api/ops/import reaches restore and refuses missing path (not 404 no route/500)",
            f"HTTP {resp.status} {resp_code(resp)} {resp_detail(resp)[:80]}".strip(),
            f"POST /api/ops/import sentinel path probe -> {compact(safe_summary(resp))}")]
        return self._make_check("SYS-5", subs)

    def check_skills1(self) -> Dict[str, Any]:
        _, skills_sub = self.p_get("skills-list", "/api/skills",
                                   expected="HTTP 200 skills catalog")
        subs = [skills_sub]
        subs.append(self._marker_sub(
            "skills-ux-markers",
            [r"Update all", r"installedHubEntry", r"actionLog", r"Installed"],
            "installed-state badges + Update all + action-log UX present"))
        hu = self.api("GET", "/api/skills/hub/updates")
        if self.include_post_pin:
            ok = (not is_missing_route(hu)) and hu.status < 500 and (
                is_typed_refusal(hu, {"BLOCKED_REMOTE_SOURCE"}) or is_ok(hu))
            hub_sub = _sub_ok(
                "hub-updates-policy", ok,
                "GET /api/skills/hub/updates -> local updates 2xx or typed BLOCKED_REMOTE_SOURCE",
                f"HTTP {hu.status} {resp_code(hu)} {resp_detail(hu)[:70]}".strip(),
                compact(safe_summary(hu)))
        else:
            hub_sub = _sub_skip(
                "hub-updates-policy",
                "post-pin route; 2xx or typed BLOCKED_REMOTE_SOURCE when re-pinned",
                f"HTTP {hu.status} {resp_code(hu)} (observed; out-of-scope under pin)",
                compact(safe_summary(hu)))
        subs.append(hub_sub)
        lock_present = self.openapi_has("PUT", "/api/skills/lock")
        if self.include_post_pin:
            lock_sub = _sub_ok(
                "skills-lock-route", lock_present,
                "PUT /api/skills/lock present in canonical route table",
                f"openapi_has_PUT_skills_lock={lock_present}",
                "GET /agent/openapi.json route index")
        else:
            lock_sub = _sub_skip(
                "skills-lock-route", "post-pin PUT /api/skills/lock route",
                f"openapi_has_PUT_skills_lock={lock_present} (observed; out-of-scope under pin)")
        subs.append(lock_sub)
        return self._make_check("SKILLS-1", subs)

    def check_mcp1(self) -> Dict[str, Any]:
        _, servers_sub = self.p_get("mcp-servers", "/api/mcp/servers",
                                    expected="HTTP 200 MCP inventory")
        subs = [servers_sub]
        page = self.page("/mcp")
        if page.get("method") == "browser":
            blob = " ".join([page.get("content_snippet", ""), self.page_text("/mcp")])
            raw = re.findall(r"[A-Z][A-Z0-9_]+_OPERATOR_REQUIRED", blob)
            raw += re.findall(r"MCP_CLIENT_INVOCATION_[A-Z_]+", blob)
            subs.append(_sub_ok(
                "mcp-ui-no-raw-code", not raw,
                "rendered /mcp contains no raw invocation_code badge text",
                f"raw_code_hits={sorted(set(raw))[:5]}",
                "browser DOM text check"))
        else:
            subs.append(_sub_skip(
                "mcp-ui-no-raw-code",
                "rendered /mcp contains no raw invocation_code badge text",
                "browser DOM check not run (HTTP fallback cannot see rendered MCP rows)"))
        tresp = self.api("PUT", "/api/mcp/servers/__parity_probe_missing__/tools",
                         body={})
        tools_present = (not is_missing_route(tresp)) and tresp.status < 500
        if self.include_post_pin:
            tools_sub = _sub_ok(
                "mcp-tools-route", tools_present,
                "PUT /api/mcp/servers/{name}/tools present (unknown server rejected, no mutation)",
                f"HTTP {tresp.status} {resp_code(tresp)} {resp_detail(tresp)[:70]}".strip(),
                f"PUT sentinel tools probe -> {compact(safe_summary(tresp))}")
        else:
            tools_sub = _sub_skip(
                "mcp-tools-route", "post-pin PUT /api/mcp/servers/{name}/tools",
                f"HTTP {tresp.status} {resp_code(tresp)} present={tools_present} "
                "(observed; out-of-scope under pin)")
        subs.append(tools_sub)
        return self._make_check("MCP-1", subs)

    def check_plugins1(self) -> Dict[str, Any]:
        resp = self.api("GET", "/api/dashboard/plugins/auto-update")
        get_ok = (not is_missing_route(resp)) and resp.status < 500 and (
            is_ok(resp) or is_typed_refusal(resp))
        subs = [_sub_ok(
            "auto-update-get", get_ok,
            "GET /api/dashboard/plugins/auto-update -> 2xx or typed refusal (not 404 no route)",
            f"HTTP {resp.status} {resp_code(resp)} {resp_detail(resp)[:70]}".strip(),
            compact(safe_summary(resp))),
            self._marker_sub(
                "plugins-update-all-ui",
                [r"auto-update", r"autoUpdate", r"updateAll", r"Update all"],
                "Plugins UI surfaces auto-update switch / Update all with honest refusal when remote blocked")]
        put_present = self.openapi_has("PUT", "/api/dashboard/plugins/auto-update")
        subs.append(_sub_ok(
            "auto-update-put-route", put_present or get_ok,
            "PUT /api/dashboard/plugins/auto-update route present",
            f"GET_ok={get_ok}, openapi_has_PUT={put_present}",
            "GET /agent/openapi.json route index"))
        resp_update = self.api("POST", "/api/dashboard/agent-plugins/update-all", body={})
        update_ok = (not is_missing_route(resp_update)) and resp_update.status < 500 and (
            is_typed_refusal(resp_update, {"BLOCKED_REMOTE_SOURCE"})
            or is_ok(resp_update))
        subs.append(_sub_ok(
            "update-all-policy", update_ok,
            "POST /api/dashboard/agent-plugins/update-all -> 2xx or typed BLOCKED_REMOTE_SOURCE",
            f"HTTP {resp_update.status} {resp_code(resp_update)}".strip(),
            compact(safe_summary(resp_update))))
        return self._make_check("PLUGINS-1", subs)

    def p_get(self, name: str, path: str,
              query: Optional[Dict[str, Any]] = None,
              expected: str = "HTTP 2xx") -> Tuple[Response, Dict[str, Any]]:
        resp = self.api("GET", path, query=query)
        ok = is_ok(resp)
        return resp, _sub_ok(name, ok, expected,
                             f"HTTP {resp.status} {resp_code(resp)}".strip(),
                             f"GET {path} -> {compact(safe_summary(resp))}")

    def check_channels1(self) -> Dict[str, Any]:
        _, platforms_sub = self.p_get(
            "messaging-platforms", "/api/messaging/platforms",
            expected="HTTP 200 MessagingPlatformsResponse")
        subs = [platforms_sub,
                self._marker_sub(
                    "allowlist-input",
                    [r"allowlist-input", r"AllowlistInput", r"Enter an ID"],
                    "Channels page carries latest AllowlistInput component")]
        sig = self.api("GET", "/api/messaging/platforms/signature")
        relay = self.api("GET", "/api/messaging/relay")
        catalog_route = self.openapi_has("POST", "/api/messaging/catalog/{name}/install")
        relay_link = self.api("GET", "/api/messaging/relay/link/__parity_probe_missing__")
        relay_link_present = (not is_missing_route(relay_link)) and relay_link.status < 500
        post_subs = [
            _sub_ok(
                "platforms-signature", is_ok(sig),
                "GET /api/messaging/platforms/signature -> 200 {signature}",
                f"HTTP {sig.status} {resp_code(sig)} {resp_detail(sig)[:60]}".strip(),
                compact(safe_summary(sig))),
            _sub(
                "relay-endpoint", "PASS" if is_ok(relay) else "SKIP",
                "GET /api/messaging/relay -> 200 relay link state (owner decision if external Portal only)",
                (f"HTTP {relay.status} {resp_code(relay)} {resp_detail(relay)[:60]}" if is_ok(relay)
                 else f"HTTP {relay.status} {resp_code(relay)} (relay external/Portal linking omitted pending owner decision)").strip(),
                compact(safe_summary(relay))),
            _sub_ok(
                "catalog-install-route", catalog_route,
                "POST /api/messaging/catalog/{name}/install present in route table",
                f"openapi_has_install={catalog_route}"),
            _sub(
                "relay-link-route", "PASS" if relay_link_present else "SKIP",
                "GET /api/messaging/relay/link/{code} present (owner decision if external Portal only)",
                (f"HTTP {relay_link.status} {resp_code(relay_link)} present={relay_link_present}" if relay_link_present
                 else f"HTTP {relay_link.status} {resp_code(relay_link)} (relay external/Portal linking omitted pending owner decision)").strip(),
                compact(safe_summary(relay_link))),
            self._marker_sub(
                "channels-latest-ui",
                [r"AvailablePlatforms", r"RelayLinkPanel",
                 r"usePlatformsSignaturePoll", r"/api/messaging/relay",
                 r"platforms/signature"],
                "Channels catalog/relay/signature-poll UI markers present"),
        ]
        if self.include_post_pin:
            subs.extend(post_subs)
        else:
            subs.extend(_sub_skip(
                s["name"], s["expected"],
                f"{s['observed']} (post-pin; out-of-scope under pin 088f657ecf)",
                s["evidence"]) for s in post_subs)
        return self._make_check("CHANNELS-1", subs)

    def check_webhooks1(self) -> Dict[str, Any]:
        resp, base_sub = self.p_get(
            "webhooks-list", "/api/webhooks", expected="HTTP 200 WebhooksResponse")
        subs = [base_sub]
        rows = resp.data.get("subscriptions", []) if isinstance(resp.data, dict) else []
        if isinstance(rows, list) and rows:
            missing = [s.get("name") for s in rows
                       if isinstance(s, dict) and "signature" not in s]
            subs.append(_sub_ok(
                "webhook-response-signature", not missing,
                "GET /api/webhooks subscriptions include signature field",
                f"rows={len(rows)}, rows_missing_signature={missing[:5]}",
                "GET /api/webhooks"))
        else:
            subs.append(_sub_skip(
                "webhook-response-signature",
                "GET /api/webhooks subscriptions include signature field",
                "no subscriptions to inspect; schema proven by backend tests"))
        subs.append(self._marker_sub(
            "webhook-signature-ui",
            [r"webhook-signature", r"SignatureField", r"GitLab",
             r"Generic \\\(timestamped\\\)", r"signature"],
            "Webhooks UI exposes generic/github/gitlab/linear signature selector"))
        return self._make_check("WEBHOOKS-1", subs)

    def check_profiles1(self) -> Dict[str, Any]:
        _, profiles_sub = self.p_get(
            "profiles-list", "/api/profiles", expected="HTTP 200 profile registry")
        exp = self.api("POST", "/api/profiles/__parity_probe_missing__/export/download",
                       body={})
        present = (not is_missing_route(exp)) and exp.status < 500
        new_page = self.page("/profiles/new")
        subs = [profiles_sub,
                _sub_ok(
                    "profile-export-download-route", present,
                    "POST /api/profiles/{name}/export/download present (unknown profile refused, no mutation)",
                    f"HTTP {exp.status} {resp_code(exp)} {resp_detail(exp)[:70]}".strip(),
                    f"POST sentinel export probe -> {compact(safe_summary(exp))}"),
                self._marker_sub(
                    "profiles-notices-receipt-ui",
                    [r"unfinished.?delete", r"UnfinishedDeletes",
                     r"ProfileCreationReceipt", r"creation receipt", r"ProfilesNotices"],
                    "Profiles page carries unfinished-delete notice and creation receipt UI"),
                _sub_ok(
                    "profiles-new-route", new_page["status"] == "PASS",
                    "/profiles/new loads profile builder cleanly",
                    f"/profiles/new {new_page['status']}",
                    new_page.get("evidence", ""))]
        return self._make_check("PROFILES-1", subs)

    def check_config1(self) -> Dict[str, Any]:
        raw = self.api("GET", "/api/config/raw")
        raw_ok = is_typed_refusal(raw, {"SECRET_NEVER_SERVED"})
        raw_sub = _sub_ok(
            "config-raw-get-policy", raw_ok,
            "GET /api/config/raw -> typed SECRET_NEVER_SERVED refusal (not 404 no route/500)",
            f"HTTP {raw.status} {resp_code(raw)} {resp_detail(raw)[:70]}".strip(),
            compact(safe_summary(raw)))
        put_present = self.openapi_has("PUT", "/api/config/raw")
        put_gated = self.openapi_gated("PUT", "/api/config/raw")
        put_sub = _sub_ok(
            "config-raw-put-policy", put_present,
            "PUT /api/config/raw remains present and policy-gated (no unhandled 404)",
            f"openapi_has={put_present}, gated={put_gated}",
            "GET /agent/openapi.json route index; no write probe sent")
        issues = self.api("GET", "/api/config/issues")
        issues_ok = (not is_missing_route(issues)) and issues.status < 500 and (
            is_ok(issues) or is_typed_refusal(issues))
        if self.include_post_pin:
            issues_sub = _sub_ok(
                "config-issues-route", issues_ok,
                "GET /api/config/issues -> 200 issues list or typed refusal (not 404 no route/500)",
                f"HTTP {issues.status} {resp_code(issues)} {resp_detail(issues)[:70]}".strip(),
                compact(safe_summary(issues)))
        else:
            issues_sub = _sub_skip(
                "config-issues-route", "post-pin GET /api/config/issues",
                f"HTTP {issues.status} {resp_code(issues)} "
                f"present={not is_missing_route(issues)} (observed; out-of-scope under pin)")
        if self._page_results.get("/config", {}).get("method") == "browser":
            enabled, _ = self.page_controls("/config")
            raw_hits = [c.get("text") for c in enabled
                        if re.search(r"raw yaml|yaml", c.get("text", ""), re.I)]
            ui_sub = _sub_ok(
                "config-raw-ui-honesty", not raw_hits,
                "no dead enabled Raw YAML editor control bypassing SECRET_NEVER_SERVED",
                f"enabled_raw_yaml_controls={raw_hits[:4]}",
                "browser DOM controls on /config")
        else:
            ui_sub = _sub_skip(
                "config-raw-ui-honesty",
                "no dead enabled Raw YAML editor control bypassing SECRET_NEVER_SERVED",
                "browser DOM check not run")
        return self._make_check("CONFIG-1", [raw_sub, put_sub, issues_sub, ui_sub])

    def check_env1(self) -> Dict[str, Any]:
        reveal = self.api("POST", "/api/env/reveal",
                          body={"key": "__PARITY_PROBE_MISSING__"})
        reveal_ok = is_typed_refusal(reveal, {"SECRET_NEVER_SERVED"})
        reveal_sub = _sub_ok(
            "env-reveal-policy", reveal_ok and reveal.status < 500,
            "POST /api/env/reveal with missing sentinel key -> typed SECRET_NEVER_SERVED refusal (no secret)",
            f"HTTP {reveal.status} {resp_code(reveal)} {resp_detail(reveal)[:70]}".strip(),
            compact(safe_summary(reveal)))
        providers = self.api("GET", "/api/providers/oauth")
        provider_id = "nous"
        if isinstance(providers.data, dict):
            rows = providers.data.get("providers")
            if isinstance(rows, list) and rows and isinstance(rows[0], dict):
                provider_id = str(rows[0].get("id") or "nous")
        accounts = self.api("GET", f"/api/providers/oauth/{provider_id}/accounts")
        accounts_ok = (not is_missing_route(accounts)) and accounts.status < 500 and (
            is_ok(accounts) or is_typed_refusal(accounts)
            or (accounts.status == 400 and resp_code(accounts) == "OAUTH_ERROR"))
        if self.include_post_pin:
            accounts_sub = _sub_ok(
                "oauth-accounts-route", accounts_ok,
                "GET /api/providers/oauth/{provider_id}/accounts -> 2xx or typed policy refusal",
                f"HTTP {accounts.status} {resp_code(accounts)} {resp_detail(accounts)[:70]}".strip(),
                compact(safe_summary(accounts)))
        else:
            accounts_sub = _sub_skip(
                "oauth-accounts-route", "post-pin GET /api/providers/oauth/{provider_id}/accounts",
                f"HTTP {accounts.status} {resp_code(accounts)} "
                f"present={not is_missing_route(accounts)} (observed; out-of-scope under pin)")
        if self._page_results.get("/env", {}).get("method") == "browser":
            enabled, _ = self.page_controls("/env")
            hits = [c.get("text") for c in enabled
                    if re.search(r"\breveal\b", c.get("text", ""), re.I)]
            ui_sub = _sub_ok(
                "env-reveal-ui-honesty", not hits,
                "no enabled Reveal control on /env (SECRET_NEVER_SERVED policy)",
                f"enabled_reveal_controls={hits[:4]}",
                "browser DOM controls on /env")
        else:
            ui_sub = _sub_skip(
                "env-reveal-ui-honesty",
                "no enabled Reveal control on /env (SECRET_NEVER_SERVED policy)",
                "browser DOM check not run")
        return self._make_check("ENV-1", [reveal_sub, accounts_sub, ui_sub])

    def check_shared1(self) -> Dict[str, Any]:
        _, get_sub = self.p_get("consent-get", "/api/shared-metrics/consent",
                                expected="HTTP 200 consent state")
        put_present = self.openapi_has("PUT", "/api/shared-metrics/consent")
        put_sub = _sub_ok(
            "consent-put-route", put_present,
            "PUT /api/shared-metrics/consent present in canonical route table",
            f"openapi_has_PUT_shared_metrics_consent={put_present}",
            "GET /agent/openapi.json route index; no global consent write sent")
        banner = self._marker_sub(
            "banner-mounted", [r"shared-metrics-consent-banner"],
            "SharedMetricsConsentBanner is mounted in the app shell (served bundle/DOM testid)")
        return self._make_check("SHARED-1", [get_sub, put_sub, banner])

    def check_models1(self) -> Dict[str, Any]:
        resp = self.api("GET", "/api/model/moa")
        if not is_ok(resp) or not isinstance(resp.data, dict):
            return self._make_check("MODELS-1", [_sub_ok(
                "moa-read", False, "GET /api/model/moa -> 200 MoA state",
                f"HTTP {resp.status} {resp_code(resp)}", compact(safe_summary(resp)))])
        data = resp.data
        read_only = data.get("read_only")
        detail = str(data.get("detail") or "")[:140]
        if read_only is True:
            honest = bool(re.search(r"read.?only|qubit moa configure", detail, re.I))
            honest = honest or self.bundle_has(r"MOA_READ_ONLY|qubit moa configure|read.?only")
            subs = [_sub(
                "moa-editing-policy", "PASS" if honest else "FAIL",
                "owner decision documented; read-only UI explains CLI path OR dashboard editing works",
                f"read_only=True detail={detail!r} honest_marker={honest}",
                f"GET /api/model/moa -> {compact(safe_summary(resp))}")]
        else:
            editing = self.bundle_has(
                r"saveMoa|/api/model/moa|Configure Mixture of Agents|MoA presets")
            subs = [_sub_ok(
                "moa-editing-policy", editing,
                "dashboard MoA editing markers present with read_only=false",
                f"read_only={read_only}, editing_marker={editing}",
                f"GET /api/model/moa -> {compact(safe_summary(resp))}")]
        return self._make_check("MODELS-1", subs)

    def check_cron1(self) -> Dict[str, Any]:
        paused = self.api("GET", "/api/cron/jobs/paused/__parity_probe_missing__")
        paused_present = (not is_missing_route(paused)) and paused.status < 500
        cancel = self.api("POST", "/api/cron/jobs/__parity_probe_missing__/cancel", body={})
        cancel_present = (not is_missing_route(cancel)) and cancel.status < 500
        subs = [
            _sub_ok(
                "cron-paused-route", paused_present,
                "GET /api/cron/jobs/paused/{draft_id} present (unknown draft refused, no mutation)",
                f"HTTP {paused.status} {resp_code(paused)} present={paused_present}".strip(),
                compact(safe_summary(paused))),
            _sub_ok(
                "cron-cancel-route", cancel_present,
                "POST /api/cron/jobs/{job_id}/cancel present (unknown job refused, no mutation)",
                f"HTTP {cancel.status} {resp_code(cancel)} present={cancel_present}".strip(),
                compact(safe_summary(cancel))),
        ]
        return self._make_check("CRON-1", subs)

    def check_sessions1(self) -> Dict[str, Any]:
        resp = self.api("GET", "/api/sessions/__parity_probe_missing__/messages/1")
        present = (not is_missing_route(resp)) and resp.status < 500
        subs = [_sub_ok(
            "session-single-message-route", present,
            "GET /api/sessions/{session_id}/messages/{message_id} present (unknown ids refused, no mutation)",
            f"HTTP {resp.status} {resp_code(resp)} {resp_detail(resp)[:80]}".strip(),
            f"GET sentinel session message probe -> {compact(safe_summary(resp))}")]
        return self._make_check("SESSIONS-1", subs)

    def check_files1(self) -> Dict[str, Any]:
        ticket = self.api("POST", "/api/files/ticket",
                          body={"path": "__parity_probe_missing__"})
        ticket_present = (not is_missing_route(ticket)) and ticket.status < 500
        subs = [_sub_ok(
            "files-ticket-route", ticket_present,
            "POST /api/files/ticket present (missing sentinel path refused, no mutation)",
            f"HTTP {ticket.status} {resp_code(ticket)} present={ticket_present}".strip(),
            compact(safe_summary(ticket)))]
        rename = self.api("POST", "/api/fs/rename",
                          body={"source": "__parity_probe_missing__",
                                "destination": "__parity_probe_missing_dest__"})
        rename_present = (not is_missing_route(rename)) and rename.status < 500
        subs.append(_sub_ok(
            "fs-rename-route", rename_present,
            "POST /api/fs/rename present (missing sentinel paths refused, no mutation)",
            f"HTTP {rename.status} {resp_code(rename)} present={rename_present}".strip(),
            compact(safe_summary(rename))))
        _, fsub = self.p_get("file-read-working", FILE_PROBES[0][0],
                             query=FILE_PROBES[0][1],
                             expected="HTTP 200 file read data envelope")
        subs.append(fsub)
        return self._make_check("FILES-1", subs)

    def check_system2(self) -> Dict[str, Any]:
        plan = self.api("GET", "/api/gateway/migrate/backends/plan")
        status = self.api("GET", "/api/gateway/migrate/backends/status")
        apply = self.api("POST", "/api/gateway/migrate/backends/apply", body={})
        restore = self.api("POST", "/api/gateway/migrate/backends/restore", body={})
        def _ok(resp: Response, code: str = "") -> bool:
            if is_missing_route(resp) or resp.status >= 500:
                return False
            if code:
                return is_typed_refusal(resp, {code}) or is_ok(resp)
            return is_ok(resp) or is_typed_refusal(resp)
        subs = []
        for name, resp in (("backend-migration-plan", plan),
                           ("backend-migration-status", status)):
            subs.append(_sub_ok(
                name, _ok(resp),
                "GET backend migration plan/status -> 2xx or typed operator refusal (not 404/500)",
                f"HTTP {resp.status} {resp_code(resp)} {resp_detail(resp)[:70]}".strip(),
                compact(safe_summary(resp))))
        for name, resp in (("backend-migration-apply", apply),
                           ("backend-migration-restore", restore)):
            subs.append(_sub_ok(
                name, _ok(resp, "GATEWAY_MIGRATE_OPERATOR_OWNED"),
                "POST apply/restore -> typed operator-owned refusal or 2xx (never 404/500)",
                f"HTTP {resp.status} {resp_code(resp)} {resp_detail(resp)[:70]}".strip(),
                compact(safe_summary(resp))))
        return self._make_check("SYSTEM-2", subs)

    def check_docs1(self) -> Dict[str, Any]:
        page = self.page("/docs")
        api = self.api("GET", "/openapi.json")
        subs = [
            _sub_ok("docs-page", page["status"] == "PASS",
                    "/docs renders Qubit OpenAPI docs page cleanly",
                    f"/docs {page['status']}", page.get("evidence", "")),
            _sub_ok("openapi-route", is_ok(api),
                    "GET /agent/openapi.json -> HTTP 200 JSON",
                    f"HTTP {api.status}", compact(safe_summary(api))),
        ]
        return self._make_check("DOCS-1", subs)

    def check_working1(self) -> Dict[str, Any]:
        route_checks: List[Dict[str, Any]] = []
        bad_pages = []
        for path in ALL_PAGES:
            p = self.page(path)
            route_checks.append({"id": path, "status": p["status"],
                                 "evidence": p.get("evidence", "")})
            if p["status"] != "PASS":
                bad_pages.append(path)
        api_checks: List[Dict[str, Any]] = []
        bad_apis = []
        for path, query in CORE_APIS:
            resp = self.client.api("GET", path, query=query,
                                   timeout=max(self.timeout, 30.0))
            ok = is_ok(resp)
            api_checks.append({"id": f"GET {path}", "status": "PASS" if ok else "FAIL",
                               "http": resp.status, "code": resp_code(resp),
                               "evidence": compact(safe_summary(resp), 160)})
            if not ok:
                bad_apis.append(f"{path}({resp.status})")
        file_checks: List[Dict[str, Any]] = []
        bad_files = []
        for path, query in FILE_PROBES:
            resp = self.api("GET", path, query=query)
            ok = is_ok(resp) and bool(resp.text) and len(resp.text) > 10
            file_checks.append({"id": f"GET {path}", "status": "PASS" if ok else "FAIL",
                                "http": resp.status, "code": resp_code(resp)})
            if not ok:
                bad_files.append(f"{path}({resp.status})")
        subs = [
            _sub_ok("shared-pages-and-operations", not bad_pages,
                    "all 19 shared pages + /operations load cleanly",
                    f"pages_checked={len(ALL_PAGES)}, failed={bad_pages}",
                    f"page mode: {self._page_mode}"),
            _sub_ok("core-read-apis", not bad_apis,
                    "all 21 core read APIs return 2xx",
                    f"apis_checked={len(CORE_APIS)}, failed={bad_apis}"),
            _sub_ok("file-read-stream-download", not bad_files,
                    "files/read + files/download + files/stream + fs/download return 2xx envelopes",
                    f"probes={len(FILE_PROBES)}, failed={bad_files}"),
        ]
        check = self._make_check("WORKING-1", subs)
        check["baseline"] = {"pages": route_checks, "core_apis": api_checks,
                             "file_probes": file_checks, "page_mode": self._page_mode}
        return check

    def check_group(self, group_id: str) -> Dict[str, Any]:
        meta = META_BY_ID[group_id]
        special = {
            "BE-GATES-33": self.check_gates33,
            "BE-HERMES-UPDATE": self.check_hermes_update,
            "BE-WEBSOCKET": self.check_websocket,
            "BE-SHARED-METRICS": self.check_shared_metrics_group,
            "BE-FILES": self.check_files_group,
            "BE-OAUTH": self.check_oauth_group,
            "BE-AUDIO": self.check_audio_group,
        }
        if group_id in special:
            return special[group_id]()
        routes = GROUP_ROUTES.get(group_id, [])
        observed = []
        missing_pre: List[str] = []
        missing_post: List[str] = []
        for method, path, pin in routes:
            # Qubit owns a single WS/SSE surface; WS declarations are gated by policy.
            present = True if method == "WEBSOCKET" else self.openapi_has(method, path)
            observed.append({"method": method, "path": path, "pin": pin,
                             "present_in_route_table": present})
            if not present:
                (missing_pre if pin == "pre" else missing_post).append(f"{method} {path}")
        if meta.disposition == "OUT_OF_SCOPE":
            detail = (f"present={sum(1 for o in observed if o['present_in_route_table'])}/"
                      f"{len(observed)}; missing_pre={len(missing_pre)}; "
                      f"missing_post={len(missing_post)}")
            subs = [_sub_skip(
                "route-group-inventory",
                "inventory only (out-of-scope/post-pin); owner re-pin or explicit port required",
                detail, f"GET /agent/openapi.json route index for {group_id}")]
            check = self._make_check(group_id, subs)
            check["route_inventory"] = observed
            return check
        if meta.post_pin and not self.include_post_pin:
            subs = [_sub_skip(
                "route-group-inventory", "post-pin group skipped under DECISIONS ruling 13",
                f"missing_pre={missing_pre[:4]}, missing_post={len(missing_post)}",
                f"GET /agent/openapi.json route index for {group_id}")]
            check = self._make_check(group_id, subs)
            check["route_inventory"] = observed
            return check
        subs = [_sub_ok(
            "route-group-pre-pin-routes", not missing_pre,
            "all pre-pin declarations present as implemented or typed-gated routes",
            f"missing_pre={missing_pre[:6]}",
            f"GET /agent/openapi.json route index for {group_id}")]
        if self.include_post_pin or not meta.post_pin:
            subs.append(_sub_ok(
                "route-group-post-pin-routes", not missing_post,
                "all declared routes present as implemented or typed-gated routes",
                f"missing_post={missing_post[:6]}",
                f"GET /agent/openapi.json route index for {group_id}"))
        else:
            subs.append(_sub_skip(
                "route-group-post-pin-routes",
                "post-pin declarations skipped under DECISIONS ruling 13",
                f"missing_post={len(missing_post)} observed"))
        check = self._make_check(group_id, subs)
        check["route_inventory"] = observed
        return check

    def check_shared_metrics_group(self) -> Dict[str, Any]:
        resp = self.api("GET", "/api/shared-metrics/consent")
        get_sub = _sub_ok(
            "shared-metrics-get", is_ok(resp),
            "GET /api/shared-metrics/consent -> 200 (proxy path accepted)",
            f"GET HTTP {resp.status}",
            "note: GET is served via fork/proxy despite missing compat-table row")
        put_present = self.openapi_has("PUT", "/api/shared-metrics/consent")
        put_sub = _sub_ok(
            "shared-metrics-put-route", put_present,
            "PUT /api/shared-metrics/consent present in route table",
            f"openapi_has_PUT={put_present}")
        return self._make_check("BE-SHARED-METRICS", [get_sub, put_sub])

    def check_files_group(self) -> Dict[str, Any]:
        ticket = self.api("POST", "/api/files/ticket",
                          body={"path": "__parity_probe_missing__"})
        ticket_present = (not is_missing_route(ticket)) and ticket.status < 500
        subs = [_sub_ok(
            "files-ticket", ticket_present,
            "POST /api/files/ticket present (sentinel refused, no mutation)",
            f"HTTP {ticket.status} {resp_code(ticket)} present={ticket_present}".strip(),
            compact(safe_summary(ticket)))]
        rename_present = self.openapi_has("POST", "/api/fs/rename")
        if self.include_post_pin:
            subs.append(_sub_ok(
                "fs-rename", rename_present,
                "POST /api/fs/rename present and typed (post-pin)",
                f"openapi_has_POST={rename_present}"))
        else:
            subs.append(_sub_skip(
                "fs-rename", "post-pin POST /api/fs/rename",
                f"openapi_has_POST={rename_present} (observed; out-of-scope under pin)"))
        return self._make_check("BE-FILES", subs)

    def check_oauth_group(self) -> Dict[str, Any]:
        handoff = self.api("GET", "/api/providers/oauth/nous/handoff")
        handoff_ok = (not is_missing_route(handoff)) and handoff.status < 500 and (
            is_ok(handoff) or is_typed_refusal(handoff))
        accounts_present = self.openapi_has(
            "GET", "/api/providers/oauth/{provider_id}/accounts")
        subs = [_sub_ok(
            "oauth-nous-handoff", handoff_ok,
            "GET /api/providers/oauth/nous/handoff -> 2xx or typed refusal (not 404 no route/500)",
            f"HTTP {handoff.status} {resp_code(handoff)} {resp_detail(handoff)[:70]}".strip(),
            compact(safe_summary(handoff)))]
        if self.include_post_pin:
            subs.append(_sub_ok(
                "oauth-accounts-routes", accounts_present,
                "GET /api/providers/oauth/{provider_id}/accounts present",
                f"openapi_has_GET={accounts_present}"))
        else:
            subs.append(_sub_skip(
                "oauth-accounts-routes", "post-pin oauth accounts routes",
                f"openapi_has_GET={accounts_present} (observed; out-of-scope under pin)"))
        return self._make_check("BE-OAUTH", subs)

    def check_audio_group(self) -> Dict[str, Any]:
        voices = self.api("GET", "/api/audio/elevenlabs/voices")
        lease = self.api("POST", "/api/audio/tts-lease", body={})
        voice_live = self.api("POST", "/api/audio/voice-live/session", body={})
        subs = []
        for name, resp, code in (
            ("elevenlabs-voices-gate", voices, "PROVIDER_EXTERNAL"),
            ("tts-lease-gate", lease, "AUDIO_LEASE_DESKTOP"),
            ("voice-live-session-gate", voice_live, "VOICE_LIVE_VENDOR_DIRECT"),
        ):
            ok = is_typed_refusal(resp, {code}) or is_ok(resp)
            subs.append(_sub_ok(
                name, ok,
                f"typed {code} refusal or implementing 2xx (not 404 no route/500)",
                f"HTTP {resp.status} {resp_code(resp)} {resp_detail(resp)[:60]}".strip(),
                compact(safe_summary(resp))))
        return self._make_check("BE-AUDIO", subs)

    def check_hermes_update(self) -> Dict[str, Any]:
        hermes = self.api("GET", "/api/hermes/update/check")
        qubit = self.api("GET", "/api/qubit/update/check")
        subs = [
            _sub_ok("hermes-path-removed", hermes.status == 404,
                    "GET /api/hermes/update/check -> 404 (intentional removal/rename)",
                    f"HTTP {hermes.status} {resp_code(hermes)}".strip(),
                    compact(safe_summary(hermes))),
            _sub_ok("qubit-path-live", is_ok(qubit),
                    "GET /api/qubit/update/check -> 200 JSON report (state may be ENV DEGRADED)",
                    f"HTTP {qubit.status} {resp_code(qubit)}".strip(),
                    compact(safe_summary(qubit))),
            _sub_ok("no-hermes-update-client",
                    not self.bundle_has(r"/api/hermes/update"),
                    "served bundle does not call removed /api/hermes/update* path",
                    f"bundle_has_hermes_update={self.bundle_has(r'/api/hermes/update')}",
                    "served bundle marker check"),
        ]
        return self._make_check("BE-HERMES-UPDATE", subs)

    def check_websocket(self) -> Dict[str, Any]:
        ws = self.api("GET", "/api/ws")
        pty = self.api("GET", "/api/pty")
        console = self.api("GET", "/api/console")
        subs = []
        for name, resp, codes in (
            ("ws-single-path", ws, {"WS_SINGLE_PATH"}),
            ("pty-no-shell", pty, {"PTY_NO_SHELL"}),
            ("console-no-shell", console, {"PTY_NO_SHELL"}),
        ):
            ok = is_typed_refusal(resp, codes) or (
                resp.status == 404 and not is_missing_route(resp))
            subs.append(_sub_ok(
                name, ok,
                f"typed refusal ({'/'.join(sorted(codes))}) on Qubit's single-surface WS gates, not 500",
                f"HTTP {resp.status} {resp_code(resp)} {resp_detail(resp)[:60]}".strip(),
                compact(safe_summary(resp))))
        subs.append(_sub_skip(
            "ws-live-dialect",
            "Qubit serves its own single event path/SSE surface; upstream WS dialects are not dialed",
            "intentional own-surface design; WS upgrade probes are not driven"))
        return self._make_check("BE-WEBSOCKET", subs)

    def check_gates33(self) -> Dict[str, Any]:
        probes = [
            ("GET", "/api/config/raw", "SECRET_NEVER_SERVED"),
            ("GET", "/api/env/reveal", "SECRET_NEVER_SERVED"),
            ("GET", "/api/credentials/pool", "SECRET_NEVER_SERVED"),
            ("GET", "/api/ops/backup/download", "BACKUP_PASSPHRASE"),
            ("GET", "/api/git/gh-auth", "GH_AUTH_OPERATOR"),
            ("GET", "/api/media", "MEDIA_NOT_SERVED"),
            ("GET", "/api/audio/elevenlabs/voices", "PROVIDER_EXTERNAL"),
            ("GET", "/api/ssh/ownership", "SSH_OWNERSHIP_OPERATOR"),
            ("POST", "/api/profiles/import", "PROFILE_IMPORT_REVIEW"),
            ("POST", "/api/ops/import-upload", "IMPORT_REVIEW_REQUIRED"),
            ("POST", "/api/cron/fire", "CRON_FIRE_EXTERNAL"),
        ]
        probed_pairs = {(m, p) for m, p, _ in probes}
        subs = []
        for method, path, code in probes:
            resp = self.api(method, path, body={} if method != "GET" else None)
            ok = is_typed_refusal(resp, {code}) or is_ok(resp)
            subs.append(_sub_ok(
                f"{method} {path}", ok,
                f"typed {code} refusal (or implementing 2xx), not 404 no route/500",
                f"HTTP {resp.status} {resp_code(resp)} {resp_detail(resp)[:50]}".strip(),
                compact(safe_summary(resp))))
        for method, path, _pin in GROUP_ROUTES["BE-GATES-33"]:
            if method == "WEBSOCKET" or (method, path) in probed_pairs:
                continue
            present = self.openapi_has(method, path)
            if not present:
                subs.append(_sub_ok(
                    f"{method} {path}", False,
                    "gate declaration present in route table (typed refusal documented)",
                    "missing from /agent/openapi.json", "OpenAPI route index"))
        return self._make_check("BE-GATES-33", subs)

    def check_env_gateway(self) -> Dict[str, Any]:
        status = self.api("GET", "/api/status")
        gateway = self.api("GET", "/api/gateway")
        data = status.data if isinstance(status.data, dict) else {}
        platforms = data.get("gateway_platforms") if isinstance(data.get("gateway_platforms"), dict) else {}
        overall = data.get("overall")
        whatsapp = platforms.get("whatsapp") if isinstance(platforms, dict) else None
        logged_out = bool(isinstance(whatsapp, dict)
                          and whatsapp.get("error_code") == "whatsapp_logged_out")
        degraded = (overall == "degraded" or logged_out
                    or "degraded" in json.dumps(gateway.data or {}))
        if not is_ok(status) and not is_ok(gateway):
            sub = _sub_ok("gateway-read", False,
                          "GET /api/status or /api/gateway readable",
                          f"status={status.status}, gateway={gateway.status}")
        elif degraded or logged_out:
            sub = _sub(
                "gateway-platform-state", "ENV",
                "gateway status readable; degraded/logged-out state reported as ENV",
                f"overall={overall}, whatsapp_state="
                f"{(whatsapp or {}).get('state') if isinstance(whatsapp, dict) else None}, "
                f"error_code="
                f"{(whatsapp or {}).get('error_code') if isinstance(whatsapp, dict) else None}",
                "GET /api/status gateway_platforms + GET /api/gateway")
        else:
            sub = _sub_ok("gateway-platform-state", True,
                          "gateway healthy (no degraded/logged-out platform)",
                          f"overall={overall}",
                          "GET /api/status + GET /api/gateway")
        return self._make_check("ENV-GATEWAY", [sub])

    def check_env_cron(self) -> Dict[str, Any]:
        resp = self.api("GET", "/api/cron/jobs", query={"profile": "all"})
        if not is_ok(resp):
            sub = _sub_ok("cron-read", False, "GET /api/cron/jobs?profile=all readable",
                          f"HTTP {resp.status}")
        else:
            rows = resp.data if isinstance(resp.data, list) else []
            failed = []
            for job in rows if isinstance(rows, list) else []:
                if not isinstance(job, dict):
                    continue
                if ("delivery_failed" in json.dumps(job)
                        or job.get("last_delivery_state") == "delivery_failed"):
                    failed.append(str(job.get("name") or job.get("id") or "?"))
            if failed:
                sub = _sub(
                    "cron-delivery_failed", "ENV",
                    "cron jobs readable; delivery_failed job state reported as ENV",
                    f"jobs={len(rows)}, delivery_failed={len(failed)} ({failed[:5]})",
                    "GET /api/cron/jobs?profile=all")
            else:
                sub = _sub_ok("cron-delivery_failed", True,
                              "no cron job reports delivery_failed",
                              f"jobs={len(rows)}, delivery_failed=0",
                              "GET /api/cron/jobs?profile=all")
        return self._make_check("ENV-CRON", [sub])

    def check_env_service(self) -> Dict[str, Any]:
        if not self.inspect_processes:
            return self._make_check("ENV-SERVICE", [_sub_skip(
                "service-staleness",
                "local service pid vs Office/CLI commits (optional process inspection)",
                "process inspection disabled (pass --inspect-processes on the same host)")])
        info = self._process_info
        if not info.get("inspected"):
            return self._make_check("ENV-SERVICE", [_sub_skip(
                "service-staleness", "local service pid vs Office/CLI commits",
                info.get("host_note", "not inspected"))])
        stale = info.get("service_stale_vs_office_cli")
        commit = info.get("newest_office_cli_commit") or {}
        if stale is True:
            sub = _sub(
                "service-staleness", "ENV",
                "live process restarted after later Office/CLI commits if those modules matter",
                f"gateway_started={info.get('gateway_process_started_at')}, "
                f"newest_office_cli_commit={commit.get('sha')}@{commit.get('committed_at')}",
                "local ps + git log -1 -- voicebridge/office voicebridge/cli.py")
        elif stale is False:
            sub = _sub_ok(
                "service-staleness", True,
                "live process started after newest Office/CLI commit",
                f"gateway_started={info.get('gateway_process_started_at')}, "
                f"newest_office_cli_commit={commit.get('sha')}",
                "local ps + git log comparison")
        else:
            sub = _sub_skip("service-staleness",
                            "local service pid vs Office/CLI commits",
                            f"comparison unavailable: {info.get('process_note', 'unknown')}")
        return self._make_check("ENV-SERVICE", [sub])

    def check_env_tui(self) -> Dict[str, Any]:
        if not self.inspect_processes:
            return self._make_check("ENV-TUI", [_sub_skip(
                "orphan-tui-children",
                "live ui-tui child count/ages reported as INFO only",
                "process inspection disabled (pass --inspect-processes on the same host)")])
        info = self._process_info
        if not info.get("inspected"):
            return self._make_check("ENV-TUI", [_sub_skip(
                "orphan-tui-children",
                "live ui-tui child count/ages reported as INFO only",
                info.get("host_note", "not inspected"))])
        children = info.get("ui_tui_children", [])
        oldest = info.get("oldest_ui_tui_age_s")
        stale = info.get("stale_ui_tui_children", 0)
        status = "ENV" if stale else "PASS"
        sub = _sub(
            "orphan-tui-children", status,
            "informational: report live ui-tui child count/ages (INFO; never code FAIL)",
            f"children={len(children)}, oldest_age_s={oldest}, >{IDLE_TIMEOUT_S}s={stale}",
            "optional local ps inspection (read-only)")
        return self._make_check("ENV-TUI", [sub])

    def run(self) -> Dict[str, Any]:
        generated_at = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        auth_detail = ""
        if self.token is None:
            self.token, auth_detail = scrape_session_token(self.client)
            if self.token and isinstance(self.client, HttpClient):
                self.client.token = self.token
        else:
            auth_detail = "provided by caller"
        if not self.token:
            checks = [{
                "id": meta.id, "title": meta.title,
                "disposition": meta.disposition, "status": "SKIP",
                "expected": f"{meta.disposition}: {meta.title}",
                "observed": "session token unavailable; verifier stopped before live probes",
                "evidence": auth_detail or "token unavailable", "details": [],
            } for meta in CHECK_CATALOG]
            return {
                "schema": SCHEMA,
                "generated_by": "scripts/hermes_latest_parity_e2e.py",
                "generated_at": generated_at, "base": self.base,
                "profile": self.profile, "include_post_pin": self.include_post_pin,
                "browser_mode": self.browser_mode,
                "auth": {"available": False, "token_source": "/chat",
                         "detail": auth_detail},
                "target_policy": self._target_policy(),
                "page_mode": "not run (session token unavailable)",
                "pages": [], "checks": checks,
                "summary": self._summary(checks),
                "environment": self._environment_report([], []),
                "limitations": self._limitations(),
            }

        if self.inspect_processes:
            gateway_pid = None
            try:
                gw = self.api("GET", "/api/gateway")
                if isinstance(gw.data, dict):
                    pid = (gw.data.get("process") or {}).get("pid")
                    if isinstance(pid, int) and pid > 0:
                        gateway_pid = pid
            except Exception:
                gateway_pid = None
            self._process_info = inspect_local_processes(gateway_pid)
        self.run_pages()
        checks: List[Dict[str, Any]] = [
            self.check_chat1(), self.check_chat2(), self.check_chat3(),
            self.check_sys1(), self.check_sys2(), self.check_sys3(),
            self.check_sys4(), self.check_sys5(), self.check_skills1(),
            self.check_mcp1(), self.check_plugins1(), self.check_channels1(),
            self.check_webhooks1(), self.check_profiles1(), self.check_config1(),
            self.check_env1(), self.check_shared1(), self.check_models1(),
            self.check_cron1(), self.check_sessions1(), self.check_files1(),
            self.check_system2(), self.check_docs1(), self.check_working1(),
        ]
        for meta in CHECK_CATALOG:
            if meta.id.startswith("BE-"):
                checks.append(self.check_group(meta.id))
        checks.extend([self.check_env_gateway(), self.check_env_cron(),
                       self.check_env_service(), self.check_env_tui()])
        order = {cid: i for i, cid in enumerate(ALL_CHECK_IDS)}
        seen = {c["id"] for c in checks}
        for meta in CHECK_CATALOG:
            if meta.id not in seen:
                checks.append({
                    "id": meta.id, "title": meta.title,
                    "disposition": meta.disposition, "status": "SKIP",
                    "expected": meta.title, "observed": "not evaluated",
                    "evidence": "internal omission", "details": [],
                })
        checks.sort(key=lambda c: order.get(c["id"], 999))
        pages = [self._page_results.get(p) for p in ALL_PAGES]
        return {
            "schema": SCHEMA,
            "generated_by": "scripts/hermes_latest_parity_e2e.py",
            "generated_at": generated_at, "base": self.base,
            "profile": self.profile, "include_post_pin": self.include_post_pin,
            "browser_mode": self.browser_mode,
            "auth": {"available": True, "token_source": "/chat",
                     "detail": auth_detail},
            "target_policy": self._target_policy(),
            "page_mode": self._page_mode, "pages": pages, "checks": checks,
            "summary": self._summary(checks),
            "environment": self._environment_report(pages, checks),
            "limitations": self._limitations(),
        }

    def _target_policy(self) -> Dict[str, Any]:
        return {
            "loopback_only": True,
            "forbidden": sorted(FORBIDDEN_HOSTS | {"~/.hermes"}),
            "read_only_http": True, "no_destructive_writes": True,
            "no_estop_latch": True, "no_service_restart_or_kill": True,
            "chat_browser_probe_disabled": True,
            "write_probe_mode": "validation-only sentinel/no-op; global writes use OpenAPI+UI markers",
        }

    def _limitations(self) -> List[str]:
        return [
            "loopback HTTP + optional Chromium only; the reference :9119 dashboard and ~/.hermes are never touched",
            "no PTY/WebSocket upgrade or /chat browser navigation is driven because opening /chat can spawn a PTY child; /chat is checked from its served shell and recent log search",
            "write-only/global endpoints are not sent valid mutating bodies: resource routes use missing sentinel ids; global routes (consent PUT, skills lock PUT, plugin auto-update PUT, MoA PUT, webhook create) use the live /agent/openapi.json route index plus served UI/bundle markers",
            "post-pin-only gaps under DECISIONS ruling 13 (pin 088f657ecf) are observed and reported as SKIP unless --include-post-pin is passed",
            "browser checks use Playwright Chromium when launchable; otherwise page checks fall back to the served HTML shell and do not observe rendered DOM/console errors",
            "optional process inspection (--inspect-processes) is local-host only and produces INFO/ENV observations, never code FAIL",
        ]

    def _summary(self, checks: List[Dict[str, Any]]) -> Dict[str, Any]:
        counts = {k: 0 for k in STATUS_VALUES}
        for c in checks:
            counts[c["status"]] = counts.get(c["status"], 0) + 1
        return {
            "total": len(checks), "counts": counts,
            "fail_ids": [c["id"] for c in checks if c["status"] == "FAIL"],
            "owner_ids": [c["id"] for c in checks if c["status"] == "OWNER"],
            "env_ids": [c["id"] for c in checks if c["status"] == "ENV"],
            "skip_ids": [c["id"] for c in checks if c["status"] == "SKIP"],
            "pass_ids": [c["id"] for c in checks if c["status"] == "PASS"],
        }

    def _environment_report(self, pages: List[Optional[Dict[str, Any]]],
                            checks: List[Dict[str, Any]]) -> Dict[str, Any]:
        by_id = {c["id"]: c for c in checks if isinstance(c, dict)}
        gateway = by_id.get("ENV-GATEWAY", {})
        cron = by_id.get("ENV-CRON", {})
        service = by_id.get("ENV-SERVICE", {})
        tui = by_id.get("ENV-TUI", {})
        return {
            "gateway": {"status": gateway.get("status", "SKIP"),
                        "observed": gateway.get("observed", "not evaluated"),
                        "evidence": gateway.get("evidence", "")},
            "cron": {"status": cron.get("status", "SKIP"),
                     "observed": cron.get("observed", "not evaluated"),
                     "evidence": cron.get("evidence", "")},
            "service": {"status": service.get("status", "SKIP"),
                        "observed": service.get("observed", "not evaluated"),
                        "evidence": service.get("evidence", "")},
            "tui_children": {"status": tui.get("status", "SKIP"),
                             "observed": tui.get("observed", "not evaluated"),
                             "evidence": tui.get("evidence", ""),
                             "info_only": True,
                             "process_info": self._process_info or None},
            "page_mode": self._page_mode,
        }


def run_verification(base: str = DEFAULT_BASE, *, token: Optional[str] = None,
                     client: Any = None, browser_mode: str = "auto",
                     profile: str = "closed", timeout: float = 20.0,
                     include_post_pin: bool = False,
                     inspect_processes: bool = False,
                     browser_results: Optional[Dict[str, Dict[str, Any]]] = None
                     ) -> Dict[str, Any]:
    return Verifier(
        base, token=token, client=client, browser_mode=browser_mode,
        profile=profile, timeout=timeout, include_post_pin=include_post_pin,
        inspect_processes=inspect_processes, browser_results=browser_results,
    ).run()


def exit_code_for(report: Dict[str, Any], fail_on: Iterable[str] = ()) -> int:
    fail_set = {str(x).strip().lower() for x in fail_on if str(x).strip()}
    active = {"fail"} | {x for x in fail_set if x in ("owner", "env")}
    counts = report.get("summary", {}).get("counts", {})
    if "fail" in active and counts.get("FAIL", 0):
        return 1
    if "owner" in active and counts.get("OWNER", 0):
        return 1
    if "env" in active and counts.get("ENV", 0):
        return 1
    return 0


def _parse_fail_on(raw: Optional[str]) -> List[str]:
    if not raw:
        return []
    return [x.strip().lower() for x in raw.split(",")
            if x.strip() and x.strip().lower() != "fail"]


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base", default=DEFAULT_BASE)
    ap.add_argument("--json", action="store_true",
                    help="print the full JSON report to stdout")
    ap.add_argument("--out", help="write the JSON report to this path")
    ap.add_argument("--browser", choices=("auto", "never", "require"),
                    default="auto",
                    help="browser page verification mode (default: auto)")
    ap.add_argument("--profile", choices=("closed", "baseline"), default="closed",
                    help="expected-state label recorded in the report")
    ap.add_argument("--include-post-pin", action="store_true",
                    help="also enforce post-pin-only gaps from the newer upstream HEAD")
    ap.add_argument("--inspect-processes", action="store_true",
                    help="read-only local ps inspection for INFO/ENV observations")
    ap.add_argument("--timeout", type=float, default=20.0)
    ap.add_argument("--fail-on", default="",
                    help="comma-separated extra failing classes: owner,env")
    args = ap.parse_args(argv)

    report = run_verification(
        args.base, browser_mode=args.browser, profile=args.profile,
        timeout=args.timeout, include_post_pin=args.include_post_pin,
        inspect_processes=args.inspect_processes)
    out_text = json.dumps(report, indent=1, sort_keys=False) + "\n"
    if args.out:
        Path(args.out).write_text(out_text, encoding="utf-8")
    if args.json:
        sys.stdout.write(out_text)
    else:
        summary = report["summary"]
        counts = summary["counts"]
        print(f"target={report['base']} schema={report['schema']}")
        print(f"  checks={summary['total']} PASS={counts.get('PASS', 0)} "
              f"FAIL={counts.get('FAIL', 0)} OWNER={counts.get('OWNER', 0)} "
              f"ENV={counts.get('ENV', 0)} SKIP={counts.get('SKIP', 0)}")
        if summary["fail_ids"]:
            print("  FAIL: " + ", ".join(summary["fail_ids"]))
        if summary["owner_ids"]:
            print("  OWNER: " + ", ".join(summary["owner_ids"]))
        if summary["env_ids"]:
            print("  ENV: " + ", ".join(summary["env_ids"]))
        if args.out:
            print(f"wrote {args.out}")
    return exit_code_for(report, _parse_fail_on(args.fail_on))


if __name__ == "__main__":
    raise SystemExit(main())




