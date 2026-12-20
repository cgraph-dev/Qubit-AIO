"""Webapp access state, one-use handoff tickets and handoff pages.

Bridges the latest-upstream Webapp routes onto Qubit's local listener using the
vendored runtime ``config.yaml`` ``webapp:`` block and runtime helpers. Tickets
are opaque, short-lived and single-use; the browser session token is never put
in a URL, log line or ticket store.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import secrets
import threading
import time
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Tuple
from urllib.parse import urlsplit

WINDOW_TICKET_TTL_SECONDS = 30
LAUNCH_TICKET_TTL_SECONDS = 60
SOCKET_TICKET_TTL_SECONDS = 30
MAX_WINDOW_TICKETS = 128
MAX_SOCKET_TICKETS = 1024
MAX_BATCH_SOCKET_TICKETS = 32

SOCKET_TICKETS: Dict[str, bool] = {
    "gateway": True,
    "host-terminal": False,
    "speak-stream": False,
    "transcribe-stream": False,
    "relay": False,
    "plugin": True,
}

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_lock = threading.Lock()
_window_tickets: Dict[str, Dict[str, Tuple[float, str, bool]]] = {}
_socket_tickets: Dict[str, Dict[str, Tuple[float, str, str, Optional[str]]]] = {}


class WebappTicketError(Exception):
    def __init__(self, code: str, status: int, detail: str) -> None:
        super().__init__(detail)
        self.code = code
        self.status = status
        self.detail = detail


def session_token(cfg: Any) -> str:
    try:
        value = cfg.get("webui", "token", default="")
    except Exception:
        value = getattr(cfg, "api_token", "")
    return str(value or "")


def token_generation(token: str) -> str:
    return hashlib.sha256(str(token or "").encode("utf-8")).hexdigest()


def _home_key(home: Any) -> str:
    try:
        return str(Path(home).expanduser().resolve(strict=False))
    except OSError:
        return str(home)


def _prune_window_locked(store: Dict[str, Tuple[float, str, bool]],
                         now: float, generation: str) -> None:
    for key in [k for k, (expiry, recorded, _launch) in store.items()
                if expiry <= now or not hmac.compare_digest(recorded, generation)]:
        store.pop(key, None)


def _prune_socket_locked(store: Dict[str, Tuple[float, str, str, Optional[str]]],
                         now: float, generation: str) -> None:
    for key in [k for k, (expiry, recorded, _socket, _profile) in store.items()
                if expiry <= now or not hmac.compare_digest(recorded, generation)]:
        store.pop(key, None)


def mint_window_ticket(home: Any, token: str, *, launch: bool = False,
                       ttl: Optional[float] = None) -> str:
    if not token:
        raise WebappTicketError(
            "WEBAPP_TOKEN_NOT_CONFIGURED", 403,
            "The dashboard session token is not configured, so a window handoff cannot be minted.")
    lifetime = float(LAUNCH_TICKET_TTL_SECONDS if launch else WINDOW_TICKET_TTL_SECONDS
                     if ttl is None else ttl)
    generation = token_generation(token)
    now = time.monotonic()
    with _lock:
        store = _window_tickets.setdefault(_home_key(home), {})
        _prune_window_locked(store, now, generation)
        if len(store) >= MAX_WINDOW_TICKETS:
            raise WebappTicketError(
                "WEBAPP_TOO_MANY_WINDOWS", 429,
                "Too many pending Webapp windows; try again shortly")
        ticket = secrets.token_urlsafe(32)
        store[ticket] = (now + lifetime, generation, bool(launch))
    return ticket


def mint_launch_ticket(home: Any, token: str) -> str:
    return mint_window_ticket(home, token, launch=True)


def mint_printed_launch_ticket(home: Any, token: str) -> str:
    return mint_window_ticket(home, token, launch=False)


def redeem_window_ticket(home: Any, token: str, ticket: str, *,
                         peer_is_server_user: Optional[bool] = None) -> Optional[str]:
    if not ticket or not token:
        return None
    generation = token_generation(token)
    entry: Optional[Tuple[float, str, bool]] = None
    with _lock:
        store = _window_tickets.get(_home_key(home))
        if store is None:
            return None
        entry = store.get(ticket)
        if entry is None:
            return None
        if entry[2] and peer_is_server_user is False:
            return None
        # Single use: pop under the lock before validating generation/expiry.
        store.pop(ticket, None)
    expiry, recorded, _launch = entry
    if expiry <= time.monotonic():
        return None
    if not hmac.compare_digest(recorded, generation):
        return None
    return token


def mint_socket_ticket(home: Any, token: str, socket: str, *,
                       profile_home: Optional[str] = None,
                       ttl: Optional[float] = None) -> str:
    if socket not in SOCKET_TICKETS:
        raise WebappTicketError("WEBAPP_SOCKET_INVALID", 400, "Unknown socket")
    lifetime = float(SOCKET_TICKET_TTL_SECONDS if ttl is None else ttl)
    generation = token_generation(token)
    now = time.monotonic()
    with _lock:
        store = _socket_tickets.setdefault(_home_key(home), {})
        _prune_socket_locked(store, now, generation)
        if len(store) >= MAX_SOCKET_TICKETS:
            store.pop(next(iter(store)))
        ticket = secrets.token_urlsafe(32)
        store[ticket] = (now + lifetime, generation, socket, profile_home)
    return ticket


def consume_socket_ticket(home: Any, token: str, socket: str,
                          ticket: str) -> Optional[Dict[str, Any]]:
    if not ticket:
        return None
    generation = token_generation(token)
    with _lock:
        store = _socket_tickets.get(_home_key(home))
        if store is None:
            return None
        entry = store.pop(ticket, None)
    if entry is None:
        return None
    expiry, recorded, recorded_socket, profile_home = entry
    if expiry <= time.monotonic():
        return None
    if not hmac.compare_digest(recorded, generation):
        return None
    if recorded_socket != socket:
        return None
    return {"socket": recorded_socket, "profile_home": profile_home}


def reset_for_tests() -> None:
    with _lock:
        _window_tickets.clear()
        _socket_tickets.clear()


def context_get(context: Any, key: str, default: Any = None) -> Any:
    if context is None:
        return default
    if isinstance(context, Mapping):
        return context.get(key, default)
    return getattr(context, key, default)


def header_values(context: Any, name: str) -> list[str]:
    if not context:
        return []
    lower = name.lower()
    origin_values = context_get(context, "origin_values")
    if lower == "origin" and origin_values is not None:
        return [str(value) for value in (origin_values or [])]
    headers = context_get(context, "headers")
    if headers is None:
        return []
    get_all = getattr(headers, "get_all", None)
    if callable(get_all):
        try:
            return [str(value) for value in (get_all(name) or [])]
        except Exception:
            return []
    if isinstance(headers, Mapping):
        for key, value in headers.items():
            if str(key).lower() != lower:
                continue
            if isinstance(value, (list, tuple)):
                return [str(item) for item in value]
            return [str(value)]
    return []


def header_first(context: Optional[Mapping[str, Any]], name: str) -> str:
    values = header_values(context, name)
    return values[0] if values else ""


def context_is_loopback(context: Any) -> bool:
    if context is None:
        return True
    peer_flag = context_get(context, "peer_is_loopback")
    if peer_flag is not None:
        return bool(peer_flag)
    host = str(context_get(context, "client_host") or context_get(context, "peer") or "").strip()
    if not host:
        return True
    if host in _LOOPBACK_HOSTS:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def host_is_loopback(host_header: Optional[str]) -> bool:
    host = str(host_header or "").strip()
    if not host:
        return False
    try:
        parsed = urlsplit(f"http://{host}")
        hostname = parsed.hostname or ""
    except ValueError:
        return False
    if hostname in _LOOPBACK_HOSTS:
        return True
    try:
        return ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        return False


def _normal_origin(origin: str) -> Optional[Tuple[str, str, int]]:
    try:
        parsed = urlsplit(str(origin or "").strip())
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return None
        if parsed.username is not None or parsed.password is not None:
            return None
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        return parsed.scheme.lower(), parsed.hostname.lower(), int(port)
    except (ValueError, TypeError):
        return None


def validate_window_session_context(context: Any) -> Optional[Tuple[int, str, str]]:
    if context is None:
        return None
    if not context_is_loopback(context):
        return 403, "WEBAPP_HANDOFF_LOCAL_ONLY", "Webapp window handoff is available only on this computer."
    host_header = str(context_get(context, "host_header") or header_first(context, "Host") or "").strip()
    if not host_header or not host_is_loopback(host_header):
        return 400, "WEBAPP_HOST_INVALID", "Webapp window handoff requires a loopback Host."
    origins = header_values(context, "Origin")
    if len(origins) != 1:
        return 403, "WEBAPP_ORIGIN_REQUIRED", "Webapp window handoff requires one same-origin request."
    scheme = str(context_get(context, "scheme") or "http").lower()
    target = _normal_origin(f"{scheme}://{host_header}")
    origin = _normal_origin(origins[0])
    if target is None or origin is None or origin != target:
        return 403, "WEBAPP_ORIGIN_MISMATCH", "Webapp window handoff requires a same-origin request."
    return None


def home_for_cfg(cfg: Any) -> Path:
    from . import qubit_runtime as QR

    QR.ensure_path()
    home = QR.runtime_home_for_cfg(cfg)
    QR.assert_safe_test_home(Path(home))
    return Path(home)


def _ensure_runtime_path() -> None:
    from . import qubit_runtime as QR

    QR.ensure_path()


def access_status(home: Any) -> Dict[str, Any]:
    _ensure_runtime_path()
    from gateway.webapp_listener import webapp_settings
    from qubit_cli import webapp_access
    from qubit_cli.web_server_profiles import _qubit_home_scope

    home_path = Path(home)
    with _qubit_home_scope(home_path):
        status = dict(webapp_access.access_status())
        settings = webapp_settings(home_path)
    status["reason"] = settings.reason
    status["host"] = settings.host
    return status


def validate_public_url(public_url: Any) -> str:
    _ensure_runtime_path()
    from qubit_cli import webapp_access

    try:
        return webapp_access._public_url(public_url if isinstance(public_url, str) else None)
    except webapp_access.WebappAccessError:
        raise
    except Exception as exc:
        raise webapp_access.WebappAccessError(str(exc)) from exc


def start_access(home: Any, mode: str, public_url: Optional[str] = None) -> Dict[str, Any]:
    _ensure_runtime_path()
    from qubit_cli import webapp_access
    from qubit_cli.web_server_profiles import _qubit_home_scope

    home_path = Path(home)
    with _qubit_home_scope(home_path):
        if mode == "local":
            webapp_access.serve("127.0.0.1", "", None)
        elif mode == "lan":
            webapp_access.serve("0.0.0.0", "", None)
        elif mode == "public":
            url = webapp_access._public_url(public_url if isinstance(public_url, str) else None)
            webapp_access.serve("127.0.0.1", url, None)
        else:
            raise webapp_access.WebappAccessError(f"Unknown access mode {mode!r}.")
    return access_status(home_path)


def stop_access(home: Any) -> Dict[str, Any]:
    _ensure_runtime_path()
    from qubit_cli import webapp_access
    from qubit_cli.web_server_profiles import _qubit_home_scope

    home_path = Path(home)
    with _qubit_home_scope(home_path):
        webapp_access.turn_off()
    return access_status(home_path)


_LAUNCH_SCRIPT = r"""
const basePath = __BASE_PATH__;
const params = new URLSearchParams(location.hash.slice(1));
history.replaceState(null, '', location.pathname);
const ticket = params.get('ticket') || '';
const show = message => { document.getElementById('status').textContent = message; };
const fail = () => show('This launch link was already used or has expired. Run qubit webapp again for a new one.');
if (!/^[A-Za-z0-9_-]{43}$/.test(ticket)) {
  fail();
} else {
  fetch(`${basePath}/webapp/window-session`, {
    method: 'POST', credentials: 'same-origin', headers: {'X-Qubit-Window-Ticket': ticket}
  }).then(response => response.ok ? response.json() : Promise.reject()).then(({token}) => {
    if (typeof token !== 'string' || !token) throw new Error();
    try {
      sessionStorage.setItem(`hermes.webapp.session.v1:${JSON.stringify([location.origin, basePath])}`, token);
    } catch {
      show('This browser does not let Qubit keep its sign-in in this tab. Allow site data for this '
        + 'address, then run qubit webapp again.');
      return;
    }
    const target = new URL(`${basePath}/`, location.origin);
    target.search = params.get('query') || '';
    location.replace(target.href);
  }).catch(fail);
}
"""

_WINDOW_SCRIPT = r"""
const basePath = __BASE_PATH__;
const params = new URLSearchParams(location.hash.slice(1));
history.replaceState(null, '', location.pathname);
const id = params.get('channel') || '';
const status = document.getElementById('status');
if (!/^[a-f0-9-]{36}$/.test(id)) {
  status.textContent = 'Open this window from an authorized Qubit Webapp tab.';
} else {
  const channel = new BroadcastChannel(`hermes.webapp.window:${id}`);
  let receiving = false;
  let finished = false;
  const controller = new AbortController();
  const fail = message => {
    if (finished) return;
    finished = true;
    controller.abort();
    status.textContent = message;
    channel.postMessage({type: 'error'});
    channel.close();
    clearTimeout(timeout);
  };
  const timeout = setTimeout(() => fail('This window link expired. Open a new window from the original tab.'), 30000);
  channel.onmessage = async event => {
    if (receiving) return;
    if (event.data?.error) { fail(event.data.error); return; }
    const ticket = event.data?.ticket;
    if (typeof ticket !== 'string' || !/^[A-Za-z0-9_-]{43}$/.test(ticket)) return;
    receiving = true;
    try {
      const response = await fetch(`${basePath}/webapp/window-session`, {
        method: 'POST', credentials: 'same-origin',
        headers: {'X-Qubit-Window-Ticket': ticket}, signal: controller.signal
      });
      if (!response.ok) throw new Error('Window authorization expired. Open a new window from the original tab.');
      const {token} = await response.json();
      if (finished) return;
      if (typeof token !== 'string' || !token) throw new Error('Invalid window authorization.');
      sessionStorage.setItem(`hermes.webapp.session.v1:${JSON.stringify([location.origin, basePath])}`, token);
      const target = new URL(`${basePath}/`, location.origin);
      target.search = params.get('query') || '';
      target.hash = params.get('route') || '/';
      channel.postMessage({type: 'done'});
      finished = true;
      clearTimeout(timeout);
      channel.close();
      location.replace(target.href);
    } catch (error) { fail(error.message || 'Could not authorize this window. Open it again from the original tab.'); }
  };
  channel.postMessage({type: 'ready'});
}
"""


def render_handoff_page(title: str, status: str, script: str) -> Tuple[str, str]:
    prefix = ""
    nonce = secrets.token_urlsafe(16)
    script = script.replace("__BASE_PATH__", json.dumps(prefix).replace("</", "<\\/"))
    html = (
        '<!doctype html><meta charset="utf-8"><meta name="referrer" content="no-referrer">'
        f'<title>{title}</title><p id="status">{status}</p>'
        f'<script nonce="{nonce}">{script}</script>'
    )
    return html, nonce


def render_launch_page() -> Tuple[str, str]:
    return render_handoff_page("Opening Qubit", "Opening Qubit Webapp…", _LAUNCH_SCRIPT)


def render_window_page() -> Tuple[str, str]:
    return render_handoff_page("Opening Qubit", "Authorizing this Qubit window…", _WINDOW_SCRIPT)


def window_session_response(cfg: Any, context: Any,
                            ticket: str) -> Tuple[int, Dict[str, Any]]:
    if context is not None:
        failure = validate_window_session_context(context)
        if failure is not None:
            status, code, detail = failure
            return status, {"ok": False, "state": "UNAVAILABLE", "code": code,
                            "detail": detail, "owner": "qubit-policy",
                            "rollback": "nothing granted; nothing to roll back"}
    token = session_token(cfg)
    home = home_for_cfg(cfg)
    granted = redeem_window_ticket(home, token, ticket,
                                   peer_is_server_user=True if context is None else None)
    if granted is None:
        return 403, {"ok": False, "state": "UNAVAILABLE",
                     "code": "WEBAPP_WINDOW_EXPIRED",
                     "detail": "Webapp window link expired or was already used; open a new window",
                     "owner": "qubit-policy",
                     "rollback": "nothing granted; nothing to roll back"}
    return 200, {"token": granted}
