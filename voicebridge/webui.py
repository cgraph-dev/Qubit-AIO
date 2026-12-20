"""Voice Dashboard — Qubit Agent web UI for Qubit VoiceBridge.

Talk from any browser on the LAN (PC or phone), watch live activity, and
get spoken replies that are ALWAYS the local model's short summary — never
the raw tool output.

Endpoints
---------
GET  /                chat page (PTT button, mic capture, transcript)
GET  /activity        dashboard page (live activity feed)
POST /api/talk        raw Int16 PCM @16k mono body -> JSON:
                          {text, route, summary, events[], audio_b64}
                      audio_b64 = WAV (piper TTS) of the full spoken reply
GET  /api/activity    recent activity feed (JSON)
GET  /api/status      bridge health (JSON)

Browser audio path: MediaRecorder-free — AudioContext(16000) +
ScriptProcessorNode yields raw Int16 PCM, POSTed as binary. No codecs,
no ffmpeg, no new server deps (stdlib http.server only).

The server runs INSIDE the bridge process (a daemon thread started by
Orchestrator.start()) so it shares templates, classifier, TTS and task
state; it uses its OWN ASR instance so the mic loop and the phone never
contend on the recognizer.

Only stdlib + the bridge's own packages.
"""
from __future__ import annotations

import base64
import gzip
import hmac
import json
import os
import re
import struct
import threading
import time
import uuid
from collections import OrderedDict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional

from .logging_setup import log_event, get_logger
from .redaction import redact_obj, redact_text
from . import resources

log = get_logger()

PCM_RATE = 16000
PCM_WIDTH = 2  # Int16

# SSE keepalive cadence: a `: ping` comment is written at least this often
# even while real events flow, so proxies/browsers never reap an
# idle-looking event-stream socket.
_SSE_HEARTBEAT_S = 15.0

#: Where a plugin's bundled HTML application is served from. Kept as one
#: constant because the route, the auth predicate that trusts a Referer from it,
#: and the vendoring script's rewrite target must agree — three copies of this
#: string is three chances to drift.
OFFICE_APP_PREFIX = "/plugin-apps/"

#: Built dashboard paths served as static files rather than the SPA shell.
#: `/sakuga-vfx/` is the vendored VFX engine and its control scripts; without
#: this prefix the request fell through to the shell and every script was
#: refused as `text/html`.
DASHBOARD_ASSET_PREFIXES: tuple[str, ...] = (
    "/assets/",
    "/fonts/",
    "/fonts-dashboard/",
    "/fonts-terminal/",
    "/media/",
    "/plugins/",
    "/sakuga-vfx/",
    # Manga skin SVGs (including the generated /manga-ui/zip pack) are root
    # static files. Without this prefix the SPA shell answers them as HTML and
    # every <img> in the sidebar renders as a broken image.
    "/manga-ui/",
)


def is_dashboard_asset_path(path: str) -> bool:
    """True when a GET path names a built dashboard asset (not the SPA shell)."""
    return any(path.startswith(prefix) for prefix in DASHBOARD_ASSET_PREFIXES)

#: The ported workbench's canonical public path. `/wb` is its short alias —
#: upstream's own JS and its shim assume that shorter form, so both are routed
#: to the same tree. Keep them in sync with `workbench_ui_routes.MOUNT`.
WORKBENCH_MOUNT = "/qubit-workbench"

# --------------------------------------------------------------------------
# Transport-boundary redaction (Wave 5, G2).
#
# Secrets are masked when a response is serialized, NOT on the internal
# receipt object: the CLI / dashboard / voice backend-parity tests compare
# ``dashboard_ops.run_op(...)["receipt"]["result"]`` byte-for-byte against the
# direct backend dict, so the receipt must stay intact. Only the served JSON is
# scrubbed.
#
# Unlike ``redaction.redact_obj`` this walk does not cap container item counts
# (the operations catalog is 500+ entries and must be served whole); it is
# depth-bounded and cycle-safe. String values are gated cheaply so ordinary
# prose is untouched, and a *string* value under a credential-named key is
# masked even when it is not itself secret-shaped (``{"password": "hunter2"}``).
# Non-string values under such keys (e.g. the catalog's ``"secret": false``
# schema flag) are schema, not credentials, and pass through.
# --------------------------------------------------------------------------
_SERVED_SECRET_GATE = re.compile(
    r"(?i)(sk-|eyJ|bearer[ \t]|basic[ \t]|token|secret|password|passwd|"
    r"api[_-]?key|authorization|cookie|://)")
_SERVED_SECRET_KEY = re.compile(
    r"(?i)(?:^|[._\- ])(?:secrets?|passwords?|passwd|tokens?|credentials?|"
    r"api[_-]?key|apikey|access[_-]?key|private[_-]?key|client[_-]?secret|"
    r"authorization|cookie|preview|redacted)(?:$|[._\- ])")
_SERVED_REDACT_DEPTH = 12


def _redact_served(obj: Any, _depth: int = 0,
                   _path: Optional[set] = None) -> Any:
    """Recursively mask secret-shaped strings for a served response.

    ``_path`` tracks the ``id()`` of the containers on the *current* recursion
    path (added before descending, discarded after), so only a true
    ancestor/descendant cycle is redacted. A global seen-set would redact
    acyclic *aliased* data — e.g. the MCP capability reader serves the same
    list under both its ``result.<key>`` and top-level ``<key>`` names, which
    is a legitimate sharing, not a cycle.
    """
    if _depth > _SERVED_REDACT_DEPTH:
        return "[REDACTED]"
    if isinstance(obj, str):
        # A binary data URL (base64 audio/image) is a payload, not user text:
        # the secret-shaped substrings base64 randomly contains must not be
        # redacted (which also truncated long audio at the 10k text cap).
        if obj[:5] == "data:" and ";base64," in obj[:64]:
            return obj
        return redact_text(obj) if _SERVED_SECRET_GATE.search(obj) else obj
    if isinstance(obj, dict):
        if _path is None:
            _path = set()
        oid = id(obj)
        if oid in _path:
            return "[REDACTED]"
        _path.add(oid)
        try:
            out: Dict[Any, Any] = {}
            for key, value in obj.items():
                if (isinstance(key, str) and isinstance(value, str)
                        and _SERVED_SECRET_KEY.search(key)):
                    out[key] = "[REDACTED]"
                else:
                    out[key] = _redact_served(value, _depth + 1, _path)
            return out
        finally:
            _path.discard(oid)
    if isinstance(obj, (list, tuple)):
        # Return a plain list: JSON treats tuples as arrays, and a tuple
        # subclass (namedtuple) cannot be rebuilt from a single iterable.
        if _path is None:
            _path = set()
        oid = id(obj)
        if oid in _path:
            return "[REDACTED]"
        _path.add(oid)
        try:
            return [_redact_served(v, _depth + 1, _path) for v in obj]
        finally:
            _path.discard(oid)
    return obj


def _redact_settings_response(obj: Any) -> Any:
    safe = _redact_served(obj)
    if not isinstance(obj, dict) or not isinstance(safe, dict):
        return safe
    # Restore only declared selector labels after ordinary secret redaction.
    selectors = (
        ("proxy", "credential_source", ("env", "bitwarden")),
        ("desktop", "password_store", ("auto", "gnome-libsecret", "kwallet", "kwallet5", "kwallet6", "basic")),
    )
    for section, field, choices in selectors:
        raw_section, safe_section = obj.get(section), safe.get(section)
        if isinstance(raw_section, dict) and isinstance(safe_section, dict):
            value = raw_section.get(field)
            if isinstance(value, str) and value in choices:
                safe_section[field] = value
    return safe


def correct_mcp_test_verdict(method: str, api_path: str, code: int,
                             out: Any) -> Any:
    """Serve the honest MCP test verdict (audit 2026-09-29, fix-mcp).

    The compat handler ``h_mcp_test_local`` wraps the canonical probe result in
    ``_ok(ok=True)`` unconditionally, so an unreachable server (``connected:
    false`` / ``state: UNREACHABLE`` / code ``MCP_CONNECT_FAILED``) still served
    ``ok: true`` and McpPage's toast keyed on ``result.ok`` reported a
    fabricated "0 tool(s)" success. Re-derive the verdict here from the probe's
    own truth fields — the same boundary-correction pattern as the ``/api/env``
    ``is_set`` upgrade in ``_qubit_api``. The canonical one-line handler fix is
    filed as a patch-spec (``qubit_compat.py`` is coordinator-owned); this keeps
    the served payload honest either way and is idempotent with that fix.
    """
    if method == "POST" and code == 200 and isinstance(out, dict) \
            and api_path.startswith("/api/mcp/servers/") \
            and api_path.rstrip("/").endswith("/test"):
        if not bool(out.get("connected")):
            out["ok"] = False
            if not out.get("error"):
                out["error"] = str(out.get("detail") or out.get("code")
                                   or "MCP connection failed")
    return out


def _fill_config_defaults(served: Any) -> Any:
    """Ensure the Qubit-owned ``voice`` section the fork payload omits is served.

    The default runtime proxies ``/api/config`` to the vendored fork, whose
    payload omits Qubit-owned keys such as ``voice.input_engine`` (defined in
    ``voicebridge.config.DEFAULTS``), so the Settings form and the voice UI read
    a setting that is never served. Only the canonical ``voice`` section is
    filled: it is Qubit-owned, carries no secret-shaped leaves, and any value the
    fork did serve wins. Other fork keys are left byte-for-byte untouched so the
    served shape (and the ``config_save`` secret-skip comparison) is unchanged.
    """
    from . import config as C

    if not isinstance(served, dict):
        return served
    canonical = C.DEFAULTS.get("voice")
    if not isinstance(canonical, dict):
        return served
    out = dict(served)
    current = out.get("voice")
    if isinstance(current, dict):
        merged = dict(canonical)
        merged.update(current)
        out["voice"] = merged
    else:
        out["voice"] = dict(canonical)
    return out


def _workspace_cwd(raw: Any) -> str:
    """Validate the ``/chat`` workspace from ``?cwd=`` (absolute + existing dir).

    Mirrors the reference: the picked workspace only applies to a FRESH chat;
    an invalid path is ignored (the server default cwd is used) rather than
    spawning the terminal in an attacker-chosen directory.
    """
    text = str(raw or "").strip()
    if not text:
        return ""
    try:
        p = Path(text)
        if not p.is_absolute() or not p.is_dir():
            return ""
    except (OSError, ValueError):
        return ""
    return text


# --------------------------------------------------------------------------
# Fork read-proxy branding seam
# --------------------------------------------------------------------------
# URL/provenance fields whose hosts are explicitly allowlisted; never rebranded
# so a docs link stays a real URL instead of a broken "Qubit-agent" host.
_PROXY_UNREBRANDED_KEYS = {
    "docs_url", "url", "source", "install_url", "homepage", "repository",
    "repo", "git_url", "base_url", "endpoint",
}


def _rebrand_proxied_json(value: Any, key: str = "") -> Any:
    """Rebrand upstream product names in free-text values of a proxied payload.

    The cutover read-proxy returns the vendored fork's JSON verbatim, which
    authors upstream product names in platform/toolset/MCP copy. Rebrand only
    free-text fields (never URL/provenance fields), and map the gateway command
    to the Qubit launcher so the dashboard shows the real Qubit command.
    """
    if isinstance(value, dict):
        return {k: _rebrand_proxied_json(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [_rebrand_proxied_json(v, key) for v in value]
    if isinstance(value, str) and key not in _PROXY_UNREBRANDED_KEYS:
        from . import qubit_plugins as _HP
        if key == "gateway_start_command":
            return re.sub(r"(?i)\bhermes\b", "qubit", value)
        return _HP._rebrand_product(value)
    return value


# --------------------------------------------------------------------------
# Activity feed (ring buffer) + persistence through events.jsonl
# --------------------------------------------------------------------------

class ActivityFeed:
    """Recent activity items shared with the dashboard (in-memory ring)."""

    def __init__(self, maxlen: int = 200) -> None:
        self._items: Deque[Dict[str, Any]] = deque(maxlen=maxlen)
        self._lock = threading.Lock()

    def push(self, item: Dict[str, Any]) -> None:
        item.setdefault("ts", time.time())
        item.setdefault("id", uuid.uuid4().hex[:12])
        with self._lock:
            self._items.appendleft(item)

    def recent(self, limit: int = 100, since: float = 0.0) -> List[Dict[str, Any]]:
        """Newest-first items, optionally only those newer than `since`
        (delta polling — STEAL_LIST item 5: fewer bytes per poll)."""
        with self._lock:
            if since > 0:
                return [it for it in self._items
                        if float(it.get("ts") or 0) > since][:limit]
            return list(self._items)[:limit]

    def get(self, item_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            for it in self._items:
                if it.get("id") == item_id:
                    return dict(it)
        return None

    def clear(self) -> None:
        with self._lock:
            self._items.clear()

    def load_history(self, events_path: Path, limit: int = 200) -> None:
        """Seed the feed from the persisted event journal (events.jsonl) so
        the dashboard reflects EVERYTHING the bridge did — mic loop, duplex
        taps, typed tasks, web — including activity from before this process
        started (the ring buffer alone only covers this process's lifetime)."""
        # Bound the scan by BYTES, not just by line count: the journal can be
        # hundreds of megabytes and ``readlines()`` copied all of it into
        # memory before slicing off the newest 4,000 lines.
        from .journal_io import tail_lines
        lines = tail_lines(events_path, max_bytes=4_000_000)
        for line in lines[-4000:]:  # ring keeps newest `limit`
            try:
                ev = json.loads(line)
            except Exception:
                continue
            item = _event_to_feed_item(ev)
            if item is None:
                continue
            item.setdefault("ts", ev.get("ts") or time.time())
            with self._lock:
                self._items.appendleft(item)  # newest stays at index 0


# Event journal -> activity feed item. Return None for noise (personaplex
# lane text, hotkeys, TTS, ASR internals, memory notes...).
def _event_to_feed_item(ev: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    evt = ev.get("event", "")
    if evt == "routing.input":
        return {"kind": "user", "text": ev.get("text", ""),
                "route": ev.get("source", "mic"),
                "conf": ev.get("confidence")}
    if evt == "routing.decision":
        return {"kind": "routing", "text": ev.get("text", ""),
                "route": ev.get("kind", ""),
                "conf": ev.get("confidence"),
                "detail": ev.get("reason", "")}
    if evt == "routing.template":
        return {"kind": "routing", "text": ev.get("text", ""),
                "route": f"template:{ev.get('name', '')}",
                "detail": ev.get("kind", "")}
    if evt == "webui.utterance":
        return {"kind": "user", "text": ev.get("text", ""), "route": "web"}
    if evt == "local_script.summary":
        return {"kind": "summary", "text": ev.get("name", "local script"),
                "summary": ev.get("summary", ""), "route": "local-script",
                "detail": f"{ev.get('raw_len', '')} chars raw"}
    if evt == "worker.dispatch":
        return {"kind": "status", "text": "dispatched to the worker",
                "route": "worker",
                "detail": str(ev.get("task", ""))[:300]}
    if evt == "worker.session.started":
        return {"kind": "status", "text": "worker session started",
                "route": "worker",
                "detail": str(ev.get("session_key", ""))[:120]}
    if evt == "worker.result":
        return {"kind": "status",
                "text": f"task {ev.get('status', 'done')}",
                "route": "worker",
                "detail": f"elapsed {ev.get('elapsed_s', '')}s"}
    if evt == "worker.summary":
        return {"kind": "summary", "text": "Worker task",
                "summary": ev.get("summary", ""), "route": "worker"}
    if evt == "worker.error" or evt == "worker.denied":
        return {"kind": "fail", "text": "Worker task",
                "route": "worker",
                "detail": str(ev.get("error", ev.get("detail", "")))[:300]}
    if evt == "worker.status" or evt == "worker.progress":
        return {"kind": "status", "text": "Worker running",
                "route": "worker",
                "detail": f"elapsed {ev.get('elapsed_s', '')}s"}
    if evt == "worker.abort" or evt == "worker.continue":
        return {"kind": "status", "text": evt.replace(".", " "),
                "route": "worker",
                "detail": str(ev.get("session_key", ""))[:120]}
    if evt == "agent.task":
        return {"kind": "status", "text": "Agent task dispatched",
                "route": "agent", "detail": str(ev.get("task", ""))[:300]}
    if evt == "agent.summary":
        return {"kind": "summary", "text": "Agent task",
                "summary": ev.get("summary", ""), "route": "agent"}
    if evt == "agent.error" or evt == "agent.unavailable" or evt == "agent.denied":
        return {"kind": "fail", "text": "Agent task",
                "route": "agent", "detail": str(ev.get("error", ev.get("detail", "")))[:300]}
    if evt == "agent.result.discarded":
        return {"kind": "status", "text": "Agent task interrupted",
                "route": "agent", "detail": ev.get("why", "")}
    if evt == "agent.session" or evt == "agent.turn":
        return {"kind": "status", "text": "Agent turn",
                "route": "agent",
                "detail": f"elapsed {ev.get('elapsed_s', '')}s"}
    if evt == "openclaw.dispatch":
        return {"kind": "status", "text": "dispatched to the agent runtime",
                "route": "worker",
                "detail": str(ev.get("task", ""))[:300]}
    if evt == "openclaw.result":
        return {"kind": "status",
                "text": f"task {ev.get('status', 'done')}",
                "route": "worker",
                "detail": f"elapsed {ev.get('elapsed_s', '')}s · {ev.get('reply_len', '')} chars"}
    if evt == "openclaw.summary":
        return {"kind": "summary", "text": "Agent task",
                "summary": ev.get("summary", ""), "route": "worker"}
    if evt == "openclaw.request.failed" or evt == "openclaw.request.exception":
        return {"kind": "fail", "text": "Agent request",
                "route": "worker",
                "detail": str(ev.get("error", ev.get("reason", "")))[:300]}
    if evt == "safety.verdict":
        return {"kind": "routing", "text": str(ev.get("text", ""))[:160],
                "route": "safety",
                "detail": "allowed" if ev.get("allowed") else "denied"}
    if evt == "webui.talk.error" or evt == "webui.type.error":
        return {"kind": "fail", "text": evt.replace(".", " "),
                "route": "webui", "detail": str(ev.get("error", ""))[:300]}
    if evt == "conversation.local.summary":
        # new: text=what user SAID (transcription), summary=bot reply — lets the
        # operator verify ASR: the activity card shows "You: How are you?" next to the reply
        return {"kind": "summary", "text": ev.get("text", ""),
                "summary": ev.get("summary", ""), "route": "local",
                "detail": "conversation"}
    if evt == "conversation.fallback.summary":
        return {"kind": "summary", "text": ev.get("text", ""),
                "summary": ev.get("summary", ""), "route": "fallback",
                "detail": "conversation"}
    if evt == "conversation.local":
        # legacy journal items (before text field was added): show the reply chars
        # these will appear as e.g. "conversation · 21 chars" so old history still renders
        return {"kind": "summary", "text": ev.get("text", "") or "conversation",
                "summary": f"({ev.get('chars','?')} chars reply)", "route": "local",
                "detail": f"{ev.get('model','local')} · {ev.get('elapsed_s','?')}s"}
    if evt == "local.action.summary":
        return {"kind": "summary", "text": f"local:{ev.get('action','')}",
                "summary": ev.get("summary",""), "route": "local",
                "detail": str(ev.get("text",""))[:160]}
    if evt == "hermes.summary":
        return {"kind": "summary", "text": "Voice task",
                "summary": ev.get("summary",""), "route": "agent"}
    if evt == "hermes.task":
        return {"kind": "status", "text": "Voice task dispatched",
                "route": "agent", "detail": str(ev.get("task",""))[:300]}
    if evt == "system.command":
        cmd = ev.get("command","") or "system"
        return {"kind": "status", "text": f"system:{cmd}",
                "route": "system", "detail": cmd}
    if evt == "hermes.result.discarded":
        return {"kind": "status", "text": "Voice task interrupted",
                "route": "agent", "detail": ev.get("why","")}
    if evt == "openclaw.error":
        return {"kind": "fail", "text": "Agent error",
                "route": "worker", "detail": str(ev.get("error",""))[:300]}
    if evt == "openclaw.status":
        return {"kind": "status", "text": "Agent runtime running",
                "route": "worker", "detail": f"elapsed {ev.get('elapsed_s','')}s"}
    if evt == "openclaw.progress":
        return {"kind": "status", "text": "Agent progress",
                "route": "worker", "detail": f"elapsed {ev.get('elapsed_s','')}s"}
    if evt == "hermes.error":
        return {"kind": "fail", "text": "Voice error",
                "route": "agent", "detail": str(ev.get("error",""))[:300]}
    if evt == "boss_talk":
        return {"kind": "status", "text": ev.get("phrase","boss talk"),
                "route": ev.get("target",""), "detail": str(ev.get("task",""))[:160]}
    if evt == "humming":
        return {"kind": "status", "text": ev.get("phrase","humming"),
                "route": ev.get("target","humming"), "detail": f"elapsed {ev.get('elapsed_s','')}s"}
    return None


# --------------------------------------------------------------------------
# PCM helpers
# --------------------------------------------------------------------------

def pcm_to_wav(pcm: bytes, rate: int = PCM_RATE) -> bytes:
    """Wrap raw Int16 mono PCM in a WAV container (16-bit PCM)."""
    buf = bytearray()
    def _w(s: bytes) -> None:
        buf.extend(s)
    _w(b"RIFF")
    _w(struct.pack("<I", 36 + len(pcm)))
    _w(b"WAVE")
    _w(b"fmt ")
    _w(struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * PCM_WIDTH, PCM_WIDTH, 16))
    _w(b"data")
    _w(struct.pack("<I", len(pcm)))
    _w(pcm)
    return bytes(buf)


def _power_policy(cfg):
    """Return the shared 8O PowerPolicy for the bridge config (one per process)."""
    from . import power as PW
    return PW.power_policy(cfg)


def parse_audio_rate(raw: Any) -> int:
    """Parse the browser's ACTUAL AudioContext sample-rate header.

    Chrome does NOT always honor ``AudioContext({sampleRate:16000})`` — it
    commonly delivers 48 kHz. The backend must never assume 16 kHz. Valid rates
    are bounded to [8000, 48000]; anything else degrades to ``PCM_RATE``.
    """
    try:
        rate = int(raw)
    except (TypeError, ValueError):
        return PCM_RATE
    if not (8000 <= rate <= 48000):
        return PCM_RATE
    return rate


def resample_pcm_int16(pcm: bytes, src_rate: int, dst_rate: int = PCM_RATE) -> bytes:
    """Resample raw Int16 mono PCM from ``src_rate`` to ``dst_rate``.

    Interpreting 48 kHz samples as 16 kHz corrupts duration/pitch and lets
    near-silence be transcribed as invented speech. Linear interpolation is fine
    for 48k->16k speech (same as the capture path). Pure resampling never
    amplifies or creates signal.
    """
    import numpy as np
    if src_rate == dst_rate or not pcm:
        return pcm
    from .audio.vad import resample_linear
    samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    out = resample_linear(samples, src_rate, dst_rate)
    return (np.clip(out, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()


def pcm_rms(pcm: bytes) -> float:
    """RMS of raw Int16 mono PCM in float [-1,1] scale (bounded)."""
    import numpy as np
    if not pcm or len(pcm) % 2:
        return 0.0
    samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    if samples.size == 0:
        return 0.0
    return float(np.sqrt((samples ** 2).mean()))


def normalize_int16_bounded(pcm: bytes, *, target: float = 0.35,
                            max_gain: float = 8.0) -> bytes:
    """Peak-normalize REAL speech with a bounded gain; never amplifies silence.

    Callers gate on energy first (near-silence is rejected before this runs),
    so this only ever boosts genuine speech. The gain cap prevents hiss from
    being amplified into a false transcript.
    """
    import numpy as np
    samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    peak = float(np.max(np.abs(samples))) if samples.size else 0.0
    if peak <= 0.001 or peak >= 0.98:
        return pcm
    scale = min(target / peak, max_gain)
    return (np.clip(samples * scale, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()


# --------------------------------------------------------------------------
# The dashboard pages (static, self-contained)
# --------------------------------------------------------------------------

CHAT_PAGE = """<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Qubit Agent — Talk (offline fallback)</title>
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; }
  body { margin:0; font: 16px/1.5 system-ui, sans-serif;
         background:#0d1117; color:#e6edf3; min-height:100vh; }
  .wrap { max-width:720px; margin:0 auto; padding:16px; }
  header { display:flex; align-items:baseline; justify-content:space-between;
           gap:8px; margin-bottom:8px; }
  h1 { font-size:20px; margin:0; }
  .status { font-size:13px; color:#8b949e; }
  .status.live { color:#3fb950; }
  #pulse { width:10px; height:10px; border-radius:50%; background:#f85149;
           display:inline-block; vertical-align:middle; margin-right:6px; }
  #pulse.on { background:#3fb950; animation: blink 1s infinite; }
  @keyframes blink { 50% { opacity:.35; } }
  .ptt { width:100%; padding:36px 0; margin:24px 0; font-size:20px;
         border:2px solid #30363d; border-radius:16px; background:#161b22;
         color:#e6edf3; cursor:pointer; user-select:none; -webkit-user-select:none;
         touch-action:none; transition: background .08s; }
  .ptt:active, .ptt.hold { background:#1f6feb; border-color:#1f6feb; color:#fff; }
  .ptt[disabled] { opacity:.4; cursor:wait; }
  .hint { text-align:center; color:#8b949e; font-size:13px; margin-top:-16px; }
  #transcript { margin-top:20px; }
  .msg { padding:10px 12px; border-radius:10px; margin:8px 0; white-space:pre-wrap; }
  .msg.user { background:#1f6feb22; border:1px solid #1f6feb44; }
  .msg.assistant { background:#161b22; border:1px solid #30363d; }
  .msg.meta { background:#0d1117; color:#8b949e; font-size:13px; border:none; }
  .err { color:#f85149; }
  a { color:#58a6ff; text-decoration:none; }
  .row { display:flex; gap:8px; align-items:center; }
</style></head><body>
<div class="wrap">
  <header>
    <h1>🎙 Voice Dashboard</h1>
    <div class="row">
      <span class="status" id="st">connecting…</span>
      <a href="/activity">activity →</a>
    </div>
  </header>

  <button class="ptt" id="ptt">Hold to talk</button>
  <div class="hint">tap = toggle · release = send · esc = stop</div>

  <div id="transcript"></div>
</div>

<script>
const ptt = document.getElementById('ptt');
const st = document.getElementById('st');
const transcript = document.getElementById('transcript');
let ctx=null, source=null, processor=null, chunks=[], recording=false, busy=false;
let pushMode = 'hold';  // 'hold' = press-and-hold, 'tap' = one-tap toggle
let sampleRate = 16000; // the REAL AudioContext rate, sent to the backend

function addMsg(cls, text) {
  const d = document.createElement('div');
  d.className = 'msg ' + cls;
  d.textContent = text;
  transcript.prepend(d);
}
function setStatus(t, live=false) {
  st.textContent = t;
  st.className = 'status' + (live ? ' live' : '');
}
function setPulse(on) {
  document.getElementById('pulse').style.display = 'none'; // unused fallback
}

function micError(err) {
  const n = err && err.name;
  if (n === 'NotAllowedError' || n === 'SecurityError')
    return 'Microphone permission denied — allow mic access in the browser and retry.';
  if (n === 'NotFoundError' || n === 'OverconstrainedError')
    return 'No microphone found or it is unavailable — check the mic and retry.';
  if (n === 'NotReadableError')
    return 'Microphone is busy or blocked — close other apps using it and retry.';
  return 'Mic error: ' + (err && err.message ? err.message : err);
}

async function startRec() {
  if (recording) return;
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: {
      channelCount: 1, echoCancellation: true, noiseSuppression: true }});
    // Ask for 16k, but Chrome does NOT reliably honor it — record the REAL
    // rate and send it so the backend never misreads 48 kHz as 16 kHz.
    ctx = new (window.AudioContext || window.webkitAudioContext)({ sampleRate: 16000 });
    sampleRate = ctx.sampleRate || 16000;
    if (ctx.state === 'suspended') {
      try { await ctx.resume(); } catch (_) {}
    }
    source = ctx.createMediaStreamSource(stream);
    processor = ctx.createScriptProcessor(4096, 1, 1);
    processor.onaudioprocess = (e) => {
      if (!recording) return;
      const ch = e.inputBuffer.getChannelData(0);
      const buf = new Int16Array(ch.length);
      for (let i = 0; i < ch.length; i++) buf[i] = Math.max(-1, Math.min(1, ch[i])) * 32767;
      chunks.push(buf);
    };
    source.connect(processor);
    processor.connect(ctx.destination);
    recording = true;
    setStatus('listening…', true);
  } catch (err) {
    addMsg('err', micError(err));
    setStatus('mic error');
  }
}

async function stopRec() {
  if (!recording) return;
  recording = false;
  const total = chunks.reduce((a, c) => a + c.length, 0);
  const out = new Int16Array(total);
  let off = 0;
  for (const c of chunks) { out.set(c, off); off += c.length; }
  chunks = [];
  try { source.disconnect(); processor.disconnect(); ctx.close(); } catch (_) {}
  source = processor = ctx = null;
  setStatus('thinking…');
  const minSamples = Math.round((sampleRate || 16000) * 0.1); // 100ms
  if (total < minSamples) {  // <0.1s of audio = accidental tap
    setStatus('too short — try again');
    setTimeout(() => setStatus('ready'), 1500);
    return;
  }
  await sendAudio(out.buffer, sampleRate);
}

async function sendAudio(pcm, rate) {
  busy = true;
  ptt.disabled = true;
  ptt.textContent = 'listening to result…';
  let rid;
  try {
    // 1. submit -> instant request_id (the bridge acks immediately)
    const res = await fetch('/api/talk', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/octet-stream',
        'X-Audio-Rate': String(rate || 16000),
      },
      body: pcm,
    });
    if (!res.ok) throw new Error('HTTP ' + res.status);
    const data = await res.json();
    rid = data.request_id;
    setStatus('working…', true);
    // 2. poll the result until done
    while (true) {
      await new Promise(r => setTimeout(r, 900));
      const r = await fetch('/api/result/' + rid);
      const poll = await r.json();
      if (poll.status === 'done') {
        await playResult(poll);
        break;
      } else if (poll.status === 'unknown') {
        addMsg('err', 'Request lost (bridge restarted?). Try again.');
        break;
      }
    }
  } catch (err) {
    addMsg('err', 'Request failed: ' + err.message);
    setStatus('error');
  } finally {
    busy = false;
    ptt.disabled = false;
    ptt.textContent = 'Hold to talk';
    setStatus('ready');
  }
}

async function playResult(data) {
  addMsg('user', data.text || (data.reason === 'NO_SPEECH'
    ? '(no speech detected)' : '(no speech recognized)'));
  if (data.summary) addMsg('assistant', data.summary);
  else if (data.error) addMsg('err', data.error);
  if (data.audio_b64) {
    const audio = new Audio('data:audio/wav;base64,' + data.audio_b64);
    setStatus('speaking…', true);
    await audio.play();
    await new Promise(r => audio.onended = r);
  }
}

// ---- PTT: hold on desktop / toggle on touch ----
let holdTimer = null;
ptt.addEventListener('pointerdown', (e) => {
  e.preventDefault();
  if (busy) return;
  if (pushMode === 'hold') {
    holdTimer = setTimeout(() => { pushMode = 'toggle'; startRec(); }, 120);
  } else {
    startRec();
  }
});
ptt.addEventListener('pointerup', (e) => {
  e.preventDefault();
  if (holdTimer) { clearTimeout(holdTimer); holdTimer = null; }
  if (pushMode === 'hold' && !recording) { pushMode = 'toggle'; }
  if (recording) stopRec();
});
window.addEventListener('keydown', (e) => {
  if (e.code === 'Escape') { if (recording) stopRec(); }
});

setStatus('ready');
fetch('/api/status').then(r => r.json()).then(d => {
  if (d.bridge === 'up') setStatus('bridge up · ' + d.route, true);
  else setStatus('bridge: ' + (d.bridge || 'unknown'));
}).catch(() => setStatus('bridge offline'));
</script>
</body></html>
"""

ACTIVITY_PAGE = r"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Qubit Agent — Activity (offline fallback)</title>
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; }
  body { margin:0; font: 14px/1.5 system-ui, sans-serif;
         background:#0d1117; color:#e6edf3; min-height:100vh; }
  .wrap { max-width:820px; margin:0 auto; padding:16px; }
  header { display:flex; align-items:baseline; justify-content:space-between;
           margin-bottom:12px; }
  h1 { font-size:18px; margin:0; }
  a { color:#58a6ff; text-decoration:none; }
  #conn { font-size:12px; color:#8b949e; }
  #conn.live { color:#3fb950; }
  .item { border:1px solid #21262d; border-radius:10px; padding:10px 12px;
          margin:8px 0; background:#0d1117; }
  .item .t { font-size:11px; color:#8b949e; margin-bottom:4px;
             display:flex; flex-wrap:wrap; gap:4px 10px; align-items:center; }
  .badge { display:inline-block; padding:0 7px; border-radius:10px;
           font-size:10px; font-weight:600; text-transform:uppercase;
           letter-spacing:.03em; }
  .b-user    { background:#1f6feb33; color:#58a6ff; border:1px solid #1f6feb66; }
  .b-routing { background:#d2992233; color:#d29922; border:1px solid #d2992266; }
  .b-status  { background:#8b949e22; color:#8b949e; border:1px solid #8b949e55; }
  .b-summary { background:#3fb95022; color:#3fb950; border:1px solid #3fb95066; }
  .b-done    { background:#3fb95022; color:#3fb950; border:1px solid #3fb95066; }
  .b-fail, .b-error { background:#f8514922; color:#f85149; border:1px solid #f8514966; }
  .route { color:#d29922; }
  .conf { color:#8b949e; }
  .lat  { color:#8b949e; }
  .item .text { white-space:pre-wrap; margin-top:4px; }
  .item .summary { color:#c9d1d9; background:#161b22; border-radius:6px;
                   padding:6px 8px; margin-top:6px; }
  .item .err { color:#f85149; background:#f8514911; border-radius:6px;
               padding:6px 8px; margin-top:6px; }
  .item details { margin-top:6px; }
  .item summary { font-size:11px; color:#8b949e; cursor:pointer; }
  .item .raw { color:#8b949e; background:#161b22; border-radius:6px;
               padding:6px 8px; margin-top:4px; white-space:pre-wrap;
               font-size:12px; max-height:220px; overflow:auto; }
  #empty { color:#8b949e; text-align:center; margin-top:40px; }
  #errbox { color:#f85149; text-align:center; margin-top:16px; }
</style></head><body>
<div class="wrap">
  <header>
    <h1>📋 Voice Dashboard — Agent Activity</h1>
    <span id="conn">connecting…</span>
  </header>
  <a href="/">← talk</a>
  <div id="feed"><div id="empty">waiting for activity…</div></div>
</div>
<script>
const BASE = (localStorage.getItem('vdb_api') || '').replace(/\/$/, '');
// Packet 8L contract: an attacker-controlled ?api= query string is NEVER
// honored (it could redirect the stored token); the base is changed only
// through the explicit Settings/Pairing action, which validates the origin
// and tests the token before saving.
// Packet 1B: tokens come from localStorage only; ?token= URLs are rejected server-side.
const TOKEN = localStorage.getItem('vdb_token') || '';
function hdrs(extra) { const h = Object.assign({}, extra || {}); if (TOKEN) h['X-Api-Token'] = TOKEN; return h; }

const feed = document.getElementById('feed');
const conn = document.getElementById('conn');
function esc(s){ return (s||'').replace(/[&<>]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;'}[c])); }
function fmt(ts){
  if (!ts) return '';
  const d = new Date(ts * 1000);
  const p = n => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth()+1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}
function render(items){
  feed.innerHTML = items.map(it => {
    const kind = it.kind || 'status';
    const badge = `<span class="badge b-${esc(kind)}">${esc(kind)}</span>`;
    const route = it.route ? ` · <span class="route">${esc(it.route)}</span>` : '';
    const conf = it.conf ? ` · <span class="conf">conf ${esc(it.conf)}</span>` : '';
    const lat = it.latency_s != null ? ` · <span class="lat">${esc(it.latency_s)}s</span>` : '';
    const detail = it.detail ? ` · <span class="lat">${esc(it.detail)}</span>` : '';
    const text = it.text ? `<div class="text">${esc(it.text)}</div>` : '';
    const summary = it.summary ? `<div class="summary">${esc(it.summary)}</div>` : '';
    const err = it.error ? `<div class="err">${esc(it.error)}</div>` : '';
    const raw = it.raw ? `<details><summary>raw output</summary><div class="raw">${esc(it.raw)}</div></details>` : '';
    return `<div class="item">
      <div class="t"><span>${fmt(it.ts)}</span>${badge}${route}${conf}${lat}${detail}</div>
      ${text}${summary}${err}${raw}</div>`;
  }).join('');
  if (!items.length) feed.innerHTML = '<div id="empty">no activity yet</div>';
}
async function refresh(){
  try {
    const r = await fetch(BASE + '/api/activity?limit=200', { headers: hdrs() });
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const d = await r.json();
    conn.textContent = 'live · ' + (d.items || []).length + ' items';
    conn.className = 'live';
    render(d.items || []);
  } catch (_) {
    conn.textContent = 'bridge offline';
    conn.className = '';
  }
}
setInterval(refresh, 2000);
refresh();
</script>
</body></html>
"""


# --------------------------------------------------------------------------
# Qubit SPA routes (rebrand wave 2, owner gate)
# --------------------------------------------------------------------------
# The vendored dashboard is served from the ROOT. Every normal public route
# renders the SPA shell and the client router resolves the page; nothing is
# served from, and nothing redirects into, an upstream-named prefix. This set
# is the single source of truth for which public paths render the shell.
SPA_ROUTE_PATHS = (
    # canonical SPA workspaces (real client routes)
    "/chat", "/sessions", "/files", "/models", "/analytics", "/logs",
    "/cron", "/skills", "/plugins", "/mcp", "/channels", "/webhooks",
    "/pairing", "/profiles", "/config", "/env", "/system", "/docs",
    "/agents", "/voice-edit", "/qubit-tv", "/qubit-memory",
    # Additional fixed client routes, including browser-handled aliases.
    "/model", "/providers", "/model-providers", "/models/providers",
    "/gateway", "/keys", "/profiles/new", "/guide", "/agent-workspace",
    "/nodes", "/session-ops", "/worktrees", "/checkpoints", "/qubit-board-admin",
    "/qubit-task-inbox", "/qubit-talk", "/qubit-scheduler", "/canvas",
    "/admin/skills-review", "/admin/mcp-calls", "/admin/users",
    "/qubit-taskflows", "/qubit-tasks", "/webchat", "/qubit-bot",
    "/qubit-harness-router", "/open-viking", "/open-viking/retrieval",
    "/open-viking/uploads", "/open-viking/agent-hub", "/open-viking/resources",
    "/open-viking/context-store", "/computer", "/agent-cards", "/kitchen",
    "/omniroute", "/sakuga-gallery",
    # Bundled fleet plugin tabs (real client routes; catch-all also serves
    # unknown SPA paths, but these are explicit so the allowlist cannot drift)
    "/achievements", "/kanban",
    # Qubit overlay plugin tabs (real client routes)
    "/reports", "/operations", "/devices", "/memory", "/qubit-approvals",
    "/qubit-boards", "/qubit-brand", "/qubit-chat", "/qubit-gateway",
    "/qubit-models", "/qubit-office",
    "/qubit-runtime", "/qubit-hud", "/qubit-workbench", "/wb",
)
SPA_ROUTE_SET = frozenset(SPA_ROUTE_PATHS)
# First path segment of every shell route, for SPA deep links such as
# ``/sessions/<id>`` or ``/profiles/new``.
SPA_ROUTE_ROOTS = frozenset(
    p.strip("/").split("/")[0] for p in SPA_ROUTE_PATHS)

# Qubit family aliases -> the real root SPA route they render. A request for a
# non-identity alias is redirected to its Qubit-owned target (never into an
# upstream-named prefix).
PUBLIC_ROUTE_ALIASES = {
    "/activity": "/logs",
    "/ops": "/operations",
    "/approvals": "/qubit-approvals",
    "/security": "/qubit-approvals",
    "/settings": "/config",
    "/setup": "/system",
    "/projects": "/files",
    "/tasks": "/cron",
    "/messages": "/channels",
}

# Internal compatibility identifier: the old alias table is retained under
# its historical name so callers/scripts that import it keep working. Values
# are root-served Qubit client routes; no value carries an upstream name.
QUBIT_ROUTE_ALIASES = ({p: p for p in SPA_ROUTE_PATHS}
                        | dict(PUBLIC_ROUTE_ALIASES))


def _normalize_route(path: str) -> str:
    clean = path.split("?", 1)[0].rstrip("/")
    if clean.endswith(".html") and clean != "/index.html":
        clean = clean.removesuffix(".html")
    return clean or "/"

def qubit_alias_target(path: str) -> Optional[str]:
    """Return the root SPA route served for a normal dashboard path, or None.

    Internal compatibility identifier (historical name). A canonical route maps
    to itself; a Qubit family alias maps to its real Qubit target. ``/api/*``,
    ``/agent/*`` and any ``/hermes`` path are never shell routes. The
    ``/hermes`` upstream mount is a compatibility identifier: it must stay a
    hard 404, never a shell route (rebrand allowlist).
    """
    if (path.startswith("/api/") or path == "/agent"
            or path.startswith("/agent/") or path.startswith("/hermes")):
        return None
    clean = _normalize_route(path)
    if clean in QUBIT_ROUTE_ALIASES:
        return QUBIT_ROUTE_ALIASES[clean]
    # SPA deep link (/sessions/<id>, /profiles/new, ...).
    seg = clean.strip("/").split("/")[0]
    if seg in SPA_ROUTE_ROOTS:
        return clean
    return None


# Public-route resolver, same behavior under the Qubit name.
spa_route_target = qubit_alias_target


# Qubit-authoritative reads (isolated-sweep fix): these compat handlers read the
# SAME store the matching writes / CLI / voice use, so they must never be
# shadowed by the vendored fork proxy even when the fork declares the path.
# Without this the cron/skills/toolset read path returned the fork's empty
# store while the write path wrote the Qubit store (read/write split-brain).
QUBIT_READ_AUTHORITY: tuple = (
    # The office tower is the Qubit office store authority; never read the
    # upstream Habblaud backend's unrelated organization.
    "/api/office/tower",
    # The deterministic 100-floor world projection is built from the shipped
    # Qubit role/floor templates; the vendored fork has no such tower.
    "/api/office/world",
    # The office theme payload is Qubit's local, data-only theme contract
    # (voicebridge.office.theme). Proxying it would serve the fork's unrelated
    # theme/overlay store; the compat handler is the authority.
    "/api/office/theme",
    # Business OS (War Room / roles / agent controls): the durable local
    # business.db is the authority. Proxying these reads would serve the
    # vendored runtime's unrelated business/memory configuration.
    "/api/office/business",
    # The 100-floor tower room scenes come from Qubit's own world model, not
    # the vendored Habblaud backend's unrelated organization.
    "/api/office/world",
    # Public liveness for port/health checks and the reference dashboard's
    # ``GET /api/health`` contract. The compat handler is the authority.
    "/api/health",
    "/api/cron/jobs",
    "/api/logs",
    "/api/skills",
    "/api/tools/toolsets",
    # Model identity is a Qubit provider-routing concern: the canonical
    # provider/model comes from the Qubit resolver, not the vendored runtime's
    # (unconfigured) model home. Without this quarantine the fork proxy serves a
    # blank model to /chat and /qubit-chat, so the model line renders "—".
    "/api/model/info",
    "/api/model/options",
    # Remote media proxy (reference ``GET /api/media/proxy``): the Qubit compat
    # handler is the authority because it enforces the allowlist + per-hop SSRF
    # checks. Proxying it to the vendored route would (a) answer 401 for the
    # tokenless in-process call and (b) bypass the Qubit fetch policy.
    "/api/media/proxy",
    # MoA: the compat handler owns this read so the Models card and the model
    # picker share ONE gate. The vendored GET would serve the merged
    # DEFAULT_CONFIG preset even for a profile that never opted in (the picker
    # would not offer it), and Qubit does not proxy MoA writes. The handler
    # therefore returns the profile's REAL presets once `moa.presets` is
    # enabled, and an explicit opt-in refusal otherwise. See
    # voicebridge.qubit_compat.h_model_moa.
    "/api/model/moa",
    # The canonical conversation history lives in the ONE chat-session
    # authority (state.db via QubitSessionStore, C7). Serving the Sessions
    # surface from a separate store split-brained the dashboard: 26 Qubit chats
    # showed on /qubit-chat while /sessions said "No sessions yet".
    "/api/sessions",
    # The DocsPage browser reads the Qubit-branded OpenAPI document generated
    # from the canonical compat route table (no fork /openapi.json proxy, no
    # upstream branding in the served doc).
    "/openapi.json",
    # PRB-01: the canonical MCP server registry (voicebridge.mcp_servers) backs
    # GET/POST/DELETE/test/auth/invoke; the read must come from the same store
    # the writes use, not the fork's ``config.yaml mcp_servers`` via the proxy.
    "/api/mcp/servers",
    # The catalog must be served by the Qubit handler so its installed/enabled
    # flags are reconciled against the Qubit registry. Proxied to the fork, the
    # 65-entry manifest catalog reported every entry installed:false and omitted
    # the installed ``cgraph-graft`` — a catalogue/list split-brain (audit D-5).
    "/api/mcp/catalog",
    # PRB-03: the canonical webhook subscription registry
    # (voicebridge.webhooks) backs GET/POST/DELETE/enable; without this the
    # read is served by the fork proxy's empty store while enable/add/delete
    # write the Qubit store (read/write split-brain: a successful enable still
    # rendered "disabled" and subscription lists never updated).
    "/api/webhooks",
    # PRB-02: the canonical env reference registry backs GET/PUT/DELETE; the
    # read must come from the same store the writes use, not the fork's ``.env``
    # via the proxy.
    "/api/env",
    # Pairing read/write split-brain (audit 2026-09-23 D-1): GET was proxied to
    # the vendored fork's gateway PairingStore (always empty) while the
    # mutations wrote ``voicebridge.pairing``. Serve GET from the same Qubit
    # handler (``h_pairing_list``) the writes, CLI, and voice use, so a created
    # or approved request is actually visible on /pairing.
    "/api/pairing",
    # Channels read/write split-brain (audit 2026-09-23): GET was proxied to the
    # vendored fork's static platform catalog while PUT enable/disable wrote
    # the Qubit account registry (``voicebridge.messaging``), so toggling a
    # platform 404'd MSG_NOT_FOUND. Serve GET from the same handler
    # (``h_platforms``) the writes use. The sibling ``/signature`` route shares
    # the prefix; ``/api/messaging/catalog`` is Qubit's curated available-row
    # read and must reach the compat handler too.
    "/api/messaging/platforms",
    "/api/messaging/catalog",
    # PRB-09: the profile list/show route must serve the Qubit shape (redacted,
    # canonical active selection) instead of the fork's raw profile records,
    # which expose absolute runtime paths.
    "/api/profiles",
    # PRA-03: the debug overlay's ``api.getRuntime()`` is rewritten by the SPA
    # prefix seam to ``/agent/api/runtime``. The compat handler must serve the
    # canonical runtime inventory on that path (same function as the classic
    # ``/api/runtime`` branch), or the overlay 404s and renders nothing.
    "/api/runtime",
    # Gateway supervision authority: the sidebar status + System gateway card
    # read the Qubit service supervision (systemd + port probe) from
    # ``h_status``. Without this the fork proxy serves the fork's own status
    # whose gateway fields describe the unsupervised fork gateway (nulls),
    # so the dashboard permanently reads Off. The classic raw ``/api/status``
    # branch (bridge health for the fallback page/CLI) is untouched — this
    # only affects the ``/agent/api/*`` SPA prefix.
    "/api/status",
    # Wave 4: the portal read must be served by the Qubit compat handler so its
    # payload is de-branded at the Qubit boundary (the fork proxy would return
    # the upstream portal host verbatim; BRAND.md requires zero legacy brand on
    # the served surface).
    "/api/portal",
    # Qubit Cloud machines/agents: the compat handlers own the install login,
    # gateway-connections sync and machine-pass cache; never fork-proxied.
    "/api/cloud",
    # Custom provider endpoints: the confirmed compat write persists to
    # ``qubit_custom_endpoints.json``, but GET was fork-proxied (the vendored
    # config_env router serves config.yaml ``providers``), so a saved endpoint
    # never appeared on reload — a write/read split-brain found by the route E2E
    # audit. Serve GET from the same compat store the writes use.
    "/api/providers/custom-endpoints",
    # Update surface (SURFACES unification): the SPA System page's
    # ``GET /api/qubit/update/check`` must be served by the canonical Qubit
    # update handler (``h_qubit_update_check`` -> ``update_manager.check``), the
    # SAME backend the CLI `qubit update`, the dashboard POST, and the voice
    # intents call. Without this the read is proxied to the fork's own updater
    # while the Qubit POST/CLI/voice drive the Qubit manager — the read/write
    # split-brain this workstream exists to remove.
    "/api/qubit/update",
    # Chat workspace picker (v0.21.5). The canonical Qubit project registry
    # (voicebridge.projects, the store ``qubit project`` + the voice
    # ``chat_workspaces`` entry manage) must back the picker: proxied to the
    # fork's per-profile ``projects.db``, a workspace created through the CLI
    # or voice never appeared on /chat — the same read/write split-brain as the
    # entries above. Serve GET from ``h_chat_workspaces``; the handler honestly
    # reports ``repos=[]`` / ``scan_enabled=false`` because Qubit runs no
    # git-root scanner.
    "/api/chat/workspaces",
    # Unified slash catalog for /qubit-chat (parity with the /chat terminal
    # palette). Qubit-owned read over the canonical slash registry plus the
    # skills/plugins/mcp/toolset list authorities — never fork-proxied, so a
    # fork route of the same name cannot shadow the Qubit aggregation.
    "/api/chat/slash-commands",
    # Curator pause/run read/write split-brain (UI audit 2026-09-29): PUT
    # /api/curator/paused writes ``curator_control.json`` (the compat store),
    # but GET was fork-proxied and always reported paused:false, so the badge
    # reset on reload while run correctly refused CURATOR_PAUSED. Serve GET from
    # the same Qubit handler (``h_curator``) the write uses.
    "/api/curator",
    # M4: the office tower read. Served from the Qubit boundary so the page
    # reads the SAME store the `qubit office` CLI writes (no split-brain).
    "/api/office/tower",
    # Host version read (UI audit 2026-09-29): the fork-proxied
    # ``/api/system/stats`` emitted only ``hermes_version`` (a legacy label),
    # so ``SystemPage``'s ``v{stats.qubit_version}`` row rendered blank and a
    # legacy token reached the served surface. The compat handler emits the
    # Qubit product version (``qubit_version``); serve it from the Qubit
    # boundary.
    "/api/system/stats",
    # Memory-wiki read surface (installed user dashboard plugin). The plugin's
    # own FastAPI route scans every recent session's messages per request; on a
    # populated profile that exceeded the dashboard timeout and stalled the
    # page. The compat handlers call the plugin's own core against a read-only
    # state.db with a bounded message window and a short response cache, so the
    # page loads in seconds and repeated loads are instant. Same queries/shapes
    # as the plugin (no reimplementation of its aggregation).
    "/api/plugins/memory-wiki",
    # Profile-local dashboard UI preferences. The reference route name is
    # served by the Qubit compat handler so the store is the active profile's,
    # never the machine root's (no cross-profile read/write leak).
    "/api/ui-preferences",
    # Webapp access/status and one-use handoff ticket routes (latest upstream
    # parity): served by the Qubit compat handlers over the runtime config and
    # local ticket store, never fork-proxied.
    "/api/webapp-access/status",
    "/api/webapp-access",
    "/api/webapp",
    # Desktop-plugin reads: the vendored routes exist but the dashboard
    # surface's policy keeps them off, so the fork proxy always answers 404.
    # The compat handlers call the same audited vendored helpers over the host
    # tree (read-only; reconcile is a typed refusal).
    "/api/desktop-plugins",
)


def qubit_read_authority(path: str) -> bool:
    """True when ``path`` must be served by the Qubit compat handler.

    Segment-aware: ``/api/cron/jobs`` matches itself and any child route
    (``/api/cron/jobs/1/runs``) but not an unrelated ``/api/cron/jobsX``.
    """
    clean = path.split("?")[0]
    if len(clean) > 1:
        clean = clean.rstrip("/")
    if clean in (
        "/api/gateway",
        "/api/gateway/status",
        "/api/actions/gateway-start/status",
        "/api/actions/gateway-stop/status",
        "/api/actions/gateway-restart/status",
        "/api/actions/gateway-recover/status",
    ):
        return True
    for prefix in QUBIT_READ_AUTHORITY:
        if clean == prefix or clean.startswith(prefix + "/"):
            return True
    return False


def query_params(path: str) -> Dict[str, str]:
    """Parse a request path's query string into a flat string map."""
    raw = path.split("?", 1)[1] if "?" in path else ""
    out: Dict[str, str] = {}
    for kv in raw.split("&"):
        if "=" in kv:
            k, v = kv.split("=", 1)
            out[k] = __import__("urllib.parse").parse.unquote_plus(v)
    return out


def parse_multipart_form(raw: bytes,
                         content_type: str) -> Optional[Dict[str, Any]]:
    """Parse a ``multipart/form-data`` body into a compat request dict.

    The Qubit API dispatcher is JSON-first; file uploads (``/files``) send
    ``multipart/form-data`` instead (the SPA's ``uploadFile`` uses FormData),
    so an unconditional ``json.loads`` answered every upload with a bare
    ``400 bad json body`` before any handler ran (audit 2026-09-23 D-3 for
    /files). This parses the body into the same dict the JSON path produces:
    text fields decode to ``str``; file fields are delivered as ``bytes``
    under their field name with metadata under ``_files``. The first file
    field is the upload payload: its raw bytes are exposed as
    ``content_binary`` and, for the broker capability contract, base64-encoded
    as ``content_base64``; ``content`` is set only when those bytes decode as
    UTF-8 so the confined text-upload handler keeps its text path while a
    genuinely-binary upload reaches ``local.files_upload`` unmodified (audit
    2026-09-23 /files binary upload). Returns ``None`` when the boundary
    is missing or the body is unparseable, so the caller can answer 400.
    """
    boundary = ""
    for part in str(content_type or "").split(";")[1:]:
        name, _, value = part.strip().partition("=")
        if name.strip().lower() == "boundary":
            boundary = value.strip().strip('"')
            break
    if not boundary:
        return None
    try:
        from email.parser import BytesParser
        from email.policy import default as _email_policy
        header = (f"Content-Type: multipart/form-data; "
                  f"boundary={boundary}\r\nMIME-Version: 1.0\r\n\r\n").encode()
        msg = BytesParser(policy=_email_policy).parsebytes(header + raw)
    except Exception:  # noqa: BLE001 - malformed multipart -> caller 400s
        return None
    out: Dict[str, Any] = {}
    files: Dict[str, Any] = {}
    for part in msg.iter_parts():
        if "form-data" not in str(
                part.get("content-disposition", "")).lower():
            continue
        field = str(part.get_param("name", header="content-disposition")
                    or "")
        if not field:
            continue
        payload = part.get_payload(decode=True) or b""
        filename = part.get_filename()
        if filename is not None:
            files[field] = {"filename": str(filename),
                            "content_type": part.get_content_type(),
                            "size": len(payload)}
            out[field] = payload
        else:
            charset = part.get_content_charset() or "utf-8"
            out[field] = payload.decode(charset, "replace")
    if files:
        out["_files"] = files
        first = next(iter(files))
        blob = out.get(first)
        if isinstance(blob, bytes):
            import base64 as _b64
            # The binary-upload contract: ``content_binary`` is the exact
            # bytes; ``content_base64`` is the bounded JSON-scalar form the
            # ``local.files_upload`` broker capability consumes. Both are set
            # unconditionally for the upload payload so a non-UTF-8 file is
            # never dropped; ``content`` (text) stays UTF-8-only.
            out.setdefault("content_binary", blob)
            out.setdefault("content_base64", _b64.b64encode(blob).decode())
            try:
                out.setdefault("content", blob.decode("utf-8"))
            except UnicodeDecodeError:
                pass
        meta = files.get(first) or {}
        out.setdefault("_upload", {
            "field": first,
            "filename": meta.get("filename", ""),
            "content_type": meta.get("content_type", ""),
            "size": meta.get("size", 0),
        })
    return out


# --------------------------------------------------------------------------
# Qubit WebSocket refusal (audit 2026-09-11 §1D)
# --------------------------------------------------------------------------
# Qubit keeps a single event path (SSE + ops); the vendored Qubit
# dashboard's WebSocket endpoints must never hang or raise a bare
# connection error. An ``Upgrade: websocket`` request for one of these
# paths gets an HTTP 426 + typed JSON envelope carrying the existing GATED
# codes from ``voicebridge.qubit_compat`` (never a new dialect, never a
# WS server). Keys are the API path with the Qubit SPA API prefix
# ``/agent`` stripped, so ``/agent/api/*`` resolves to the protected
# ``/api/*`` path. Public ``/qubit/*`` requests are not gated here: they
# fall through to a plain 404.
QUBIT_WS_GATE_CODES: Dict[str, str] = {
    "/api/pty": "PTY_NO_SHELL",
    "/api/console": "PTY_NO_SHELL",
    "/api/host-terminal": "PTY_NO_SHELL",
    "/api/ws": "WS_SINGLE_PATH",
    # ``/api/events`` is NOT gated: it is served as a real WebSocket
    # (``_maybe_events_upgrade``) because the dashboard sidebar dials it with
    # unmodified upstream client code. Only the raw tui_gateway RPC dialect
    # stays refused.
    "/api/pub": "WS_SINGLE_PATH",
    "/api/audio/speak-stream": "WS_SINGLE_PATH",
    "/api/plugins/kanban/events": "WS_SINGLE_PATH",
    # Raw RFB Bot Desktop viewer: needs a display.observe ticket + an Xvnc host
    # bridge this listener does not run. Typed refusal, never a fake stream.
    "/api/display/ws": "WS_DESKTOP_CLIENT_ONLY",
}

QUBIT_WS_GATE_DETAIL: Dict[str, str] = {
    "PTY_NO_SHELL": (
        "Qubit forbids raw shell/PTY spawn; the xterm mirror cannot attach. "
        "Use Qubit Chat (streaming agent turns) or the TUI live board."),
    "WS_SINGLE_PATH": (
        "The upstream tui_gateway WebSocket dialect is not served; Qubit keeps "
        "one event path (SSE feed + ops). Chat uses Qubit Chat."),
    "WS_DESKTOP_CLIENT_ONLY": (
        "The raw RFB display stream is a Qubit Desktop client surface: it "
        "needs a single-use display.observe ticket and a live Xvnc host "
        "bridge, neither of which this web listener runs."),
}

QUBIT_WS_GATE_COUNTERPART: Dict[str, str] = {
    "PTY_NO_SHELL": "overlay Qubit Chat tab (POST /api/qubit/chat) + CLI `qubit tui`",
    "WS_SINGLE_PATH": "GET /api/events/stream (SSE) + POST /api/qubit/chat",
    "WS_DESKTOP_CLIENT_ONLY": (
        "Qubit Desktop Bot-screen viewer (display.observe + bot-desktop lease)"),
}

QUBIT_WS_OWNER = "qubit-policy"
QUBIT_WS_ROLLBACK = "nothing started; nothing to roll back"


def qubit_ws_gate_code(path: str) -> Optional[str]:
    """Return the GATED code for a WebSocket-upgrade API path, or None.

    Pure path lookup (query string ignored); used by the request handler and
    directly testable. Only the six upstream WS endpoints are listed. The
    Qubit SPA API prefix ``/agent`` is stripped; an upstream ``/qubit`` path
    is deliberately NOT recognized (it has no public route).
    """
    clean = path.split("?")[0]
    if clean == "/agent" or clean.startswith("/agent/"):
        clean = clean[len("/agent"):]
    if len(clean) > 1:
        clean = clean.rstrip("/")
    return QUBIT_WS_GATE_CODES.get(clean)


# --------------------------------------------------------------------------
# HTTP server
# --------------------------------------------------------------------------

# The dashboard theme's customCSS is injected client-side into a single
# ``<style>`` tag whose canonical Qubit id is ``qubit-theme-custom-css``. A
# legacy comment inside the overlay theme asset still names the old
# ``hermes-theme-custom-css`` id; normalize it in the served shell so no
# dashboard response carries a stale legacy visual reference. Wire/API
# identifiers (``__QUBIT_SESSION_TOKEN__``, ``__QUBIT_BASE_PATH__``,
# ``X-Qubit-Session-Token``) are load-bearing and are NOT touched here.
LEGACY_THEME_CSS_STYLE_ID = "hermes-theme-custom-css"
QUBIT_THEME_CSS_STYLE_ID = "qubit-theme-custom-css"


def debrand_theme_style_id(markup: str) -> str:
    """Rewrite the stale legacy theme ``<style>`` id to the canonical Qubit id.

    Only the theme style id is rewritten here; the session wire identifiers
    are owned by :meth:`_qubit_token_ok` / :meth:`_serve_qubit_index`.
    """
    return markup.replace(LEGACY_THEME_CSS_STYLE_ID, QUBIT_THEME_CSS_STYLE_ID)


#: The dashboard ROUTES allowed to be framed on the SAME ORIGIN, and only those.
#:
#: `security_headers` emits `X-Frame-Options: DENY` and `frame-ancestors 'none'`
#: for every document, and `_serve_qubit_index` grants the SAMEORIGIN exception
#: for the paths listed here — no others, and by EXACT match, so a future route
#: that merely shares a prefix does not inherit the grant. Today that is one
#: entry: the HUD (`/qubit-hud`), framed by the Office page's HUD dock so the
#: operator can read the vitals without leaving the room they belong to.
#: Same-origin framing only (`'self'`); no other origin can frame the page, and
#: every other route keeps refusing frames.
HUD_FRAME_ROUTE = frozenset({"/qubit-hud"})


def security_headers(*, allow_same_origin_frame: bool = False,
                     studio_frame_origin: str = "") -> list:
    """Browser hardening headers emitted on every ``_send`` response.

    The dashboard is a local-first SPA. Its built shell carries two inline
    bootstrap blocks (the pre-hydration splash style/script and the server
    token injector), so ``script-src``/``style-src`` must permit inline code;
    everything executable is otherwise same-origin. The external font
    stylesheet the theme presets load is the only third-party style source,
    and its font files are the only third-party font source.

    ``allow_same_origin_frame`` is granted to exactly TWO documents, both
    first-party and both same-origin only:

      * the plugin application HTML (Office), which the dashboard embeds in a
        same-origin iframe (``_serve_plugin_app``);
      * ``HUD_FRAME_ROUTE`` (``/qubit-hud``), which the Office page's HUD dock
        frames (``_serve_qubit_index``).

    Emitting ``DENY`` there would break those intentional embeddings, so they
    get ``SAMEORIGIN`` + ``frame-ancestors 'self'`` instead. Every other
    response refuses framing outright, and ``'self'`` means no other ORIGIN
    can frame them either.
    """
    frame_ancestors = "'self'" if allow_same_origin_frame else "'none'"
    x_frame_options = "SAMEORIGIN" if allow_same_origin_frame else "DENY"
    csp = (
        "default-src 'self'; "
        "base-uri 'self'; "
        "object-src 'none'; "
        "form-action 'self'; "
        f"frame-ancestors {frame_ancestors}; "
        "script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' data: https://fonts.gstatic.com; "
        "img-src 'self' data: blob:; "
        "media-src 'self' data: blob:; "
        "connect-src 'self' http://127.0.0.1:4747 http://localhost:4747; "
        "worker-src 'self' blob:; "
        "frame-src 'self' https://www.youtube.com https://www.youtube-nocookie.com"
    )
    if studio_frame_origin:
        csp += f" {studio_frame_origin}"
    return [
        ("Content-Security-Policy", csp),
        ("X-Frame-Options", x_frame_options),
        ("X-Content-Type-Options", "nosniff"),
        ("Referrer-Policy", "strict-origin-when-cross-origin"),
    ]


#: Process-wide cache of gzip-compressed static bodies, keyed by
#: (path, mtime_ns, size). Compression is deterministic per input, so a cached
#: body is byte-identical to a fresh compress; the cache only removes repeated
#: CPU work for immutable dashboard chunks that are re-requested (a reload, a
#: new tab, or a lazy route the operator revisits). Bounded in both bytes and
#: entry count so a large tree cannot pin memory.
_GZIP_CACHE_MAX_BYTES = 24 * 1024 * 1024
_GZIP_CACHE_MAX_ENTRIES = 512
_GZIP_CACHE: "OrderedDict[tuple[str, int, int], bytes]" = OrderedDict()
_GZIP_CACHE_BYTES = 0
_GZIP_CACHE_LOCK = threading.Lock()


def _gzip_cache_get(key: tuple[str, int, int]) -> Optional[bytes]:
    with _GZIP_CACHE_LOCK:
        body = _GZIP_CACHE.get(key)
        if body is not None:
            _GZIP_CACHE.move_to_end(key)
        return body


def _gzip_cache_put(key: tuple[str, int, int], body: bytes) -> None:
    global _GZIP_CACHE_BYTES
    with _GZIP_CACHE_LOCK:
        old = _GZIP_CACHE.pop(key, None)
        if old is not None:
            _GZIP_CACHE_BYTES -= len(old)
        _GZIP_CACHE[key] = body
        _GZIP_CACHE_BYTES += len(body)
        while _GZIP_CACHE and (
                _GZIP_CACHE_BYTES > _GZIP_CACHE_MAX_BYTES
                or len(_GZIP_CACHE) > _GZIP_CACHE_MAX_ENTRIES):
            _, evicted = _GZIP_CACHE.popitem(last=False)
            _GZIP_CACHE_BYTES -= len(evicted)


#: Proxy-first reads that are expensive enough to snapshot. ``/api/config``
#: re-normalizes the whole runtime config on every request; the rest of the
#: proxy-first reads also start the in-process ASGI bridge, which the prewarm
#: below absorbs. Only exact paths are listed so no credential-bearing read is
#: ever cached.
_PROXIED_READ_CACHE_PATHS = frozenset({"/api/config"})


def _proxied_read_cache_key(cfg: Any, method: str, path: str,
                            query: Dict[str, str]) -> Any:
    """Profile/home-scoped identity for one proxied read.

    Shares the ``config`` namespace with the compat settings read so the
    config-save invalidation clears both, and folds in the config stores so a
    write from another process changes the key.
    """
    from . import read_cache as RC

    extra = []
    try:
        from . import qubit_runtime as QR
        home = QR.runtime_home_for_cfg(cfg)
        if home is not None:
            extra.append(Path(home) / "config.yaml")
    except Exception:  # noqa: BLE001
        pass
    try:
        from . import qubit_compat as _HC
        extra.append(Path(_HC._config_overrides_read_path(cfg)))
    except Exception:  # noqa: BLE001
        pass
    try:
        from .config import preferred_config_dir
        extra.append(preferred_config_dir() / "voice.yaml")
    except Exception:  # noqa: BLE001
        pass
    clean = path.split("?", 1)[0].rstrip("/") or "/"
    return RC.cfg_key(cfg, "config", "proxied", method.upper(), clean,
                      tuple(sorted(query.items())), RC.stamp_of(*extra))


def _proxied_read_cache_get(cfg: Any, method: str, path: str,
                            query: Dict[str, str]) -> Optional[Any]:
    from . import read_cache as RC

    if method.upper() != "GET":
        return None
    clean = path.split("?", 1)[0].rstrip("/") or "/"
    if clean not in _PROXIED_READ_CACHE_PATHS:
        return None
    return RC.get(_proxied_read_cache_key(cfg, method, clean, query))


def _proxied_read_cache_put(cfg: Any, method: str, path: str,
                            query: Dict[str, str], code: int,
                            hdrs: Dict[str, str], body: bytes) -> None:
    from . import read_cache as RC

    if method.upper() != "GET":
        return
    clean = path.split("?", 1)[0].rstrip("/") or "/"
    if clean not in _PROXIED_READ_CACHE_PATHS:
        return
    if not (200 <= int(code) < 400):
        return
    RC.put(_proxied_read_cache_key(cfg, method, clean, query),
           (int(code), dict(hdrs), bytes(body)),
           RC.ttl_seconds("config", 300.0))


class WebUIHandler(BaseHTTPRequestHandler):
    server_version = "VoiceDashboard/1.0"

    #: HTTP/1.1 lets a browser reuse one TCP connection for the dashboard shell,
    #: its JSON API and every static asset instead of dialing a fresh socket per
    #: request (the HTTP/1.0 default closes at the end of every response). This
    #: is only safe because every response is now framed — ``_send`` /
    #: ``_send_file_ranged`` / ``_redirect`` / OPTIONS all emit a
    #: ``Content-Length``, and ``end_headers`` below downgrades any response that
    #: cannot guarantee framing to ``Connection: close`` rather than leaving a
    #: persistent client waiting for a body that will never end.
    protocol_version = "HTTP/1.1"

    #: Keep-alive turns many small request/response round-trips into one
    #: socket. Without TCP_NODELAY, Nagle + delayed ACK adds a ~40 ms stall to
    #: the next request on a persistent connection (measurable on loopback);
    #: http.server enables this flag by setting TCP_NODELAY in setup().
    disable_nagle_algorithm = True

    @property
    def app(self) -> "WebUI":
        return self.server.app  # type: ignore[attr-defined]

    # -- HTTP/1.1 framing -------------------------------------------------
    def setup(self) -> None:
        super().setup()
        conn = getattr(self, "connection", None)
        registry = getattr(self.server, "_active_connections", None)
        lock = getattr(self.server, "_active_lock", None)
        if conn is not None and registry is not None and lock is not None:
            with lock:
                registry.add(conn)

    def finish(self) -> None:
        conn = getattr(self, "connection", None)
        registry = getattr(self.server, "_active_connections", None)
        lock = getattr(self.server, "_active_lock", None)
        try:
            super().finish()
        finally:
            if conn is not None and registry is not None and lock is not None:
                with lock:
                    registry.discard(conn)

    def handle_one_request(self) -> None:
        # A handler instance now serves several requests on a keep-alive
        # socket. Per-request flags must be reset here: `do_HEAD` sets
        # `_head_only` on the instance, and without this reset the next GET on
        # the same connection would send a Content-Length with no body and
        # hang the client.
        self._head_only = False
        self._response_status = None
        super().handle_one_request()

    def send_response(self, code, message=None):  # noqa: D401 - stdlib override
        # Remember the status for the end_headers framing audit. Everything
        # else stays exactly as BaseHTTPRequestHandler defines it.
        self._response_status = code
        super().send_response(code, message)

    def _has_response_header(self, name: bytes) -> bool:
        needle = name.lower() + b":"
        for line in getattr(self, "_headers_buffer", None) or []:
            if line.lower().startswith(needle):
                return True
        return False

    def end_headers(self) -> None:
        """Emit headers, refusing keep-alive when the body is not framed.

        HTTP/1.1 assumes a persistent connection. A response without
        ``Content-Length`` or ``Transfer-Encoding`` is delimited by connection
        close, so advertising keep-alive for it would hang the next request on
        the same socket. 1xx/204/304 have no body and are therefore framed.
        """
        status = int(getattr(self, "_response_status", 200) or 200)
        bodyless = status < 200 or status in (204, 304)
        framed = (bodyless
                  or self._has_response_header(b"content-length")
                  or self._has_response_header(b"transfer-encoding"))
        if not framed:
            self.close_connection = True
        if self.close_connection and not self._has_response_header(b"connection"):
            self.send_header("Connection", "close")
        super().end_headers()

    # -- helpers ---------------------------------------------------------
    def _send(self, code: int, body: bytes, ctype: str = "text/plain",
              extra_headers: Optional[list] = None,
              cache_control: str = "no-store", *,
              studio_frame_origin: str = "") -> None:
        try:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache_control)
            for k, v in security_headers(
                    allow_same_origin_frame=getattr(
                        self, "_allow_same_origin_frame", False),
                    studio_frame_origin=studio_frame_origin):
                self.send_header(k, v)
            # Caller-supplied headers (e.g. the office nonce Set-Cookie). Kept
            # explicit and narrow so the general response shape is unchanged.
            for k, v in (extra_headers or []):
                self.send_header(k, v)
            # CORS (Packet 1B): only exact configured origins; no wildcard.
            origin = self.headers.get("Origin", "")
            for k, v in cors_headers_for(self.app.allowed_origins, origin):
                self.send_header(k, v)
            self.end_headers()
            if getattr(self, "_head_only", False):
                return  # HEAD: same status/headers as GET, no body
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass  # client disconnected (refresh/cancel/navigate) — not an error

    def _api_token_ok(self) -> bool:
        """Packet 1B contract: query-string tokens are ALWAYS rejected; a
        configured token must arrive via the X-Api-Token header. With no
        configured token, non-loopback peers are refused (fail closed)."""
        cfg = self.app.api_token
        qp = "token=" in self.path.split("?", 1)[-1]
        ok, _reason = token_ok(cfg, self.headers.get("X-Api-Token", ""), qp)
        if not ok:
            return False
        if not cfg:
            peer = self.client_address[0] if self.client_address else ""
            if peer not in ("127.0.0.1", "::1", "localhost"):
                return False
        return True

    def _json(self, obj: Any, code: int = 200, *, settings: bool = False,
              config_draft: Optional[Tuple[Dict[str, Any], ...]] = None,
              redact: bool = True) -> None:
        # G2: redact at the transport/JSON boundary so a served response can
        # never carry a secret, while the internal receipt stays intact.
        redactor = (_redact_settings_response if settings else _redact_served) if redact else (lambda value: value)
        payload = redactor(obj)
        if config_draft is not None and code == 200:
            from .config_approval import draft_response

            payload = draft_response(payload, config_draft)
        self._send(code, json.dumps(payload).encode(),
                   "application/json")

    def _html(self, page: str, code: int = 200) -> None:
        self._send(code, page.encode(), "text/html; charset=utf-8")

    @staticmethod
    def _file_etag(st: Any) -> str:
        # Weak validator: the gzip and identity forms are semantically the same
        # document and share an ETag, so a revalidation never has to know which
        # wire encoding the browser cached.
        return 'W/"%x-%x"' % (st.st_mtime_ns, st.st_size)

    @staticmethod
    def _http_last_modified(st: Any) -> str:
        from email.utils import formatdate
        return formatdate(st.st_mtime, usegmt=True)

    def _request_not_modified(self, etag: str, mtime: float) -> bool:
        """Honour the validators on a cacheable static response."""
        headers = getattr(self, "headers", None) or {}
        inm = str(headers.get("If-None-Match", "") or "")
        if inm:
            def _norm(value: str) -> str:
                value = str(value).strip()
                return value[2:].strip() if value[:2].lower() == "w/" else value
            target = _norm(etag)
            for part in inm.split(","):
                if part.strip() == "*" or _norm(part) == target:
                    return True
            return False
        ims = str(headers.get("If-Modified-Since", "") or "")
        if ims:
            from email.utils import parsedate_to_datetime
            try:
                since = parsedate_to_datetime(ims).timestamp()
            except (TypeError, ValueError, OverflowError):
                return False
            return int(mtime) <= int(since)
        return False

    def _file(self, path: Path, ctype: str,
              cache_control: str = "no-store") -> None:
        try:
            st = path.stat()
        except OSError:
            self._send(404, b"not found")
            return
        if ctype.startswith(("video/", "audio/")) or st.st_size > 4 * 1024 * 1024:
            self._send_file_ranged(path, ctype, cache_control=cache_control)
            return
        try:
            body = path.read_bytes()
        except OSError:
            self._send(404, b"not found")
            return
        cacheable = cache_control != "no-store"
        etag = last_modified = None
        if cacheable:
            etag = self._file_etag(st)
            last_modified = self._http_last_modified(st)
            if self._request_not_modified(etag, st.st_mtime):
                self._send(304, b"", ctype,
                           extra_headers=[("ETag", etag),
                                          ("Last-Modified", last_modified)],
                           cache_control=cache_control)
                return
        # Gzip is negotiated per request and only affects the wire form: the
        # browser decodes to the identical bytes, so the UI cannot change.
        wire, gzipped = self._gzip_if_wanted(body, path)
        extra = []
        if gzipped:
            extra = [("Content-Encoding", "gzip"), ("Vary", "Accept-Encoding")]
        if cacheable:
            extra = extra + [("ETag", etag), ("Last-Modified", last_modified)]
        self._send(200, wire, ctype, extra_headers=extra or None,
                   cache_control=cache_control)

    # Text assets that compress well. Images, video, audio, fonts and maps are
    # already compressed (or binary) — gzipping them burns CPU for no wire win.
    _COMPRESSIBLE = (
        ".js", ".mjs", ".css", ".html", ".json", ".svg", ".txt", ".xml",
        ".webmanifest",
    )

    # Never gzip something so small the header overhead cancels the win.
    _MIN_GZIP_BYTES = 1024

    def _accepts_gzip(self) -> bool:
        wildcard = False
        for item in self.headers.get("Accept-Encoding", "").lower().split(","):
            coding, _, params = item.strip().partition(";")
            if coding.strip() not in ("gzip", "*"):
                continue
            quality = 1.0
            for param in params.split(";"):
                name, _, value = param.strip().partition("=")
                if name.strip() == "q":
                    try:
                        quality = float(value)
                    except ValueError:
                        quality = 0.0
            allowed = 0 < quality <= 1
            if coding.strip() == "gzip":
                return allowed
            wildcard = allowed
        return wildcard

    def _send_dynamic_html(self, html: str, *, studio_frame_origin: str = "") -> None:
        # The bootstrap can vary per request, so use uncached compression.
        body = html.encode("utf-8")
        extra = [("Vary", "Accept-Encoding")]
        if len(body) >= self._MIN_GZIP_BYTES and self._accepts_gzip():
            try:
                body = gzip.compress(body, 6)
            except OSError:
                pass
            else:
                extra.append(("Content-Encoding", "gzip"))
        self._send(200, body, "text/html; charset=utf-8",
                   extra_headers=extra, studio_frame_origin=studio_frame_origin)

    def _gzip_if_wanted(self, body: bytes, path: Path) -> tuple[bytes, bool]:
        """Wire-only compression for text assets.

        A dashboard hard-refresh re-downloads every JS/CSS chunk; gzip cuts
        that transfer roughly 3-4x on the wire without touching the bytes the
        browser ends up executing, so nothing looks different. Small bodies stay
        uncompressed (header overhead would cancel the win), and anything not on
        the compressible list is passed through untouched.

        Returns ``(wire_bytes, was_gzipped)``. The caller emits the matching
        headers: a request handler must never write headers here, because
        ``send_header`` before ``send_response`` puts raw header bytes on the
        socket ahead of the status line and the browser rejects the response
        outright (``ERR_INVALID_HTTP_RESPONSE``).
        """
        if (
            len(body) < self._MIN_GZIP_BYTES
            or path.suffix.lower() not in self._COMPRESSIBLE
            or not self._accepts_gzip()
        ):
            return body, False
        key: Optional[tuple[str, int, int]] = None
        try:
            st = path.stat()
            key = (str(path), st.st_mtime_ns, st.st_size)
        except OSError:
            # Tests and callers may compress an in-memory body whose path does
            # not exist; cache it under the body length instead.
            key = (str(path), 0, len(body))
        cached = _gzip_cache_get(key)
        if cached is not None:
            return cached, True
        try:
            wire = gzip.compress(body, 6)
        except Exception:  # noqa: BLE001 - never fail a request over gzip
            return body, False
        _gzip_cache_put(key, wire)
        return wire, True

    def _send_file_ranged(self, path: Path, ctype: str,
                          cache_control: str = "public, max-age=3600") -> None:
        """Stream a media file, honouring a single ``Range`` request.

        `_file` reads the whole body into memory and offers no `Accept-Ranges`,
        which is fine for a CSS chunk and wrong for the ambient video: HTML5
        video scrubs and loops through byte ranges, and a server that answers
        every range with a full 200 makes the element refetch the whole file on
        each seek. One range is enough for `<video>`; multi-range requests fall
        back to the full body, which is still valid HTTP.
        """
        try:
            st = path.stat()
            size = st.st_size
        except OSError:
            self._send(404, b"not found")
            return
        cacheable = cache_control != "no-store"
        etag = last_modified = None
        if cacheable:
            etag = self._file_etag(st)
            last_modified = self._http_last_modified(st)
            if self._request_not_modified(etag, st.st_mtime):
                self._send(304, b"", ctype,
                           extra_headers=[("ETag", etag),
                                          ("Last-Modified", last_modified)],
                           cache_control=cache_control)
                return
        start, end = 0, size - 1
        status = 200
        match = re.fullmatch(r"bytes=(\d*)-(\d*)", (self.headers.get("Range") or "").strip())
        if match and size:
            first, last = match.group(1), match.group(2)
            if first:
                start = int(first)
                end = int(last) if last else size - 1
            elif last:
                start = max(0, size - int(last))
            if start > end or start >= size:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            end = min(end, size - 1)
            status = 206
        length = end - start + 1
        try:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(length))
            self.send_header("Accept-Ranges", "bytes")
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Cache-Control", cache_control)
            if cacheable:
                self.send_header("ETag", etag)
                self.send_header("Last-Modified", last_modified)
            self.end_headers()
            if getattr(self, "_head_only", False):
                return
            with path.open("rb") as fh:
                fh.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = fh.read(min(65536, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass

    def _redirect(self, location: str) -> None:
        try:
            body = ("Redirecting to %s\n" % location).encode()
            self.send_response(302)
            self.send_header("Location", location)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if getattr(self, "_head_only", False):
                return  # HEAD: advertise the redirect, send no body
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass

    def _frontend_file(self, name: str) -> Optional[Path]:
        """Resolve a frontend file inside one of the two frontend roots.

        `name` arrives from request paths (`/static/...`, `/classic/...`) and is
        untrusted. Reject absolute paths, traversal, encoded traversal, and
        symlinks that resolve outside the root before opening anything.
        """
        from urllib.parse import unquote

        raw = unquote(str(name or "")).strip().replace("\\", "/")
        if not raw or raw.startswith("/") or ".." in Path(raw).parts:
            return None
        for root in (self.app._frontend_dir, REPO_FRONTEND):
            try:
                base = Path(root).resolve()
                candidate = (base / raw).resolve()
                if candidate.is_relative_to(base) and candidate.is_file():
                    return candidate
            except (OSError, RuntimeError, ValueError):
                continue
        return None

    def do_OPTIONS(self) -> None:  # noqa: N802  (CORS preflight)
        self.send_response(204)
        origin = self.headers.get("Origin", "")
        hdrs_ = cors_headers_for(self.app.allowed_origins, origin)
        for k, v in hdrs_:
            self.send_header(k, v)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _events_stream(self) -> None:  # noqa: N802 (GET /api/events/stream)
        """SSE loop with journal-backed replay (Packet 2B).

        Frame contract: ``id: <journal seq>`` + ``data: <AG-UI wire json>``
        (R1 framing); heartbeat as ``: ping`` comments; overflow asks the
        client to reconnect — replay then comes from the journal, so no event
        is lost or duplicated across reconnects.
        """
        hub = self.app._events_hub
        if hub is None:
            self._send(503, b"event stream unavailable")
            return
        last_id = self.headers.get("Last-Event-ID", "")
        try:
            q = self.path.split("?", 1)[-1]
            if not last_id and "last_seq=" in q:
                last_id = q.split("last_seq=")[1].split("&")[0]
        except Exception:
            last_id = ""
        run_filter = None
        if "run_id=" in self.path:
            run_filter = self.path.split("run_id=")[1].split("&")[0] or None
        cursor = int(last_id) if str(last_id).isdigit() else None

        # This SSE body has no Content-Length: it is delimited by connection
        # close. Keep HTTP/1.1 (the handler default) for the status line and
        # advertise `Connection: close`, so a client never mistakes the feed for
        # a persistent response whose body is still being framed.
        self.close_connection = True  # SSE is one response per connection

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("Connection", "close")
        for k, v in cors_headers_for(self.app.allowed_origins,
                                     self.headers.get("Origin", "")):
            self.send_header(k, v)
        self.end_headers()
        if getattr(self, "_head_only", False):
            return  # HEAD: headers only; never open the SSE loop
        sub = hub.subscribe(last_event_id=cursor, run_id=run_filter)
        try:
            self.wfile.write(b"retry: 3000\n\n")
            self.wfile.flush()
            # Wall-clock heartbeat: `drain` only blocks when the queue is
            # empty, so a busy feed would otherwise never emit a ping and
            # intermediaries would reap the idle-looking socket. Ping on a
            # fixed cadence regardless of traffic.
            heartbeat_due = time.monotonic() + _SSE_HEARTBEAT_S
            while not sub.closed and self.app._server is not None:
                items = sub.drain(timeout=15.0)
                out = []
                # Track the last seq actually flushed to THIS client. Overflow
                # drops the oldest queue entries but the client's cursor still
                # advances with every delivered frame, so a non-gap overflow is
                # healed by simply continuing — only a dropped seq ABOVE this
                # cursor (a genuine gap the client cannot replay from) earns a
                # resync marker. This is what stops the old resync→reconnect
                # flap under high-volume feeds (e.g. subagent.text floods).
                for rec in items:
                    seq = rec.get("seq")
                    if isinstance(seq, int):
                        cursor = max(cursor or 0, seq)
                if sub.take_gap(cursor or 0):
                    out.append(resync_frame())
                out.extend(hub.wire_frame(rec) for rec in items)
                if not out or time.monotonic() >= heartbeat_due:
                    out.append(": ping\n\n")
                    heartbeat_due = time.monotonic() + _SSE_HEARTBEAT_S
                self.wfile.write("".join(out).encode("utf-8"))
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass  # client disconnected — normal lifecycle, not an error
        finally:
            hub.unsubscribe(sub)


    def do_HEAD(self) -> None:  # noqa: N802  (some browsers preload with HEAD)
        # HEAD mirrors GET: same routing/status/headers, never a body. The
        # ``_head_only`` flag makes the shared senders suppress the body, so a
        # gated HEAD returns the SAME typed envelope status as its GET (e.g.
        # HEAD /agent/api/files/stream -> 403 FILES_BINARY_STREAM) instead of a
        # bare 404.
        path = self.path.split("?")[0]
        if path.startswith("/static/"):
            name = path.split("/", 2)[-1]
            if name == "theme.css":
                try:
                    from . import themes as _TH
                    body = _TH.css(self.app.orch.cfg).encode("utf-8")
                except Exception:
                    body = (b"/* Qubit theme: fallback to app.css as shipped */\n")
                self.send_response(200)
                self.send_header("Content-Type", "text/css")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                return
            fpath = self._frontend_file(name)
            if fpath is not None:
                low = name.lower()
                if low.endswith(".gif"): ctype = "image/gif"
                elif low.endswith(".png"): ctype = "image/png"
                elif low.endswith(".jpg") or low.endswith(".jpeg"): ctype = "image/jpeg"
                elif low.endswith(".svg"): ctype = "image/svg+xml"
                elif low.endswith(".css"): ctype = "text/css"
                elif low.endswith(".js"): ctype = "application/javascript"
                else: ctype = "application/octet-stream"
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(fpath.stat().st_size))
                self.send_header("Cache-Control", "public, max-age=86400")
                self.end_headers()
                return
        self._head_only = True
        if path.startswith("/agent/"):
            # The SPA API prefix must reach the SAME dispatcher as GET so the
            # typed gate (or real read) answers.
            self._qubit_api("HEAD")
            return
        # Everything else reuses the GET path logic with the body suppressed.
        self.do_GET()

    def log_message(self, format: str, *args: Any) -> None:  # silence noise
        pass

    # -- Qubit dashboard compat (owner amendment 2026-09-11) ------------
    # Serves the vendored dashboard build (frontend/qubit-dist/, built from
    # frontend/qubit-web/) from Qubit-owned root paths with the loopback
    # session token + base path injected server-side. The SPA API lives under
    # the Qubit-owned ``/agent`` prefix and dispatches through
    # voicebridge/qubit_compat.py on the same backend modules as CLI/voice.
    def _qubit_token_ok(self) -> bool:
        # Primary wire identity is Qubit-owned. The legacy header is accepted
        # as a read-only fallback so bundles cached before the rename keep
        # working; it is never emitted (see _serve_qubit_index).
        qubit_tok = (self.headers.get("X-Qubit-Session-Token", "") or
                     self.headers.get("X-Hermes-Session-Token", ""))
        if qubit_tok:
            qp = "token=" in self.path.split("?", 1)[-1]
            ok, _reason = token_ok(self.app.api_token, qubit_tok, qp)
            if not ok:
                return False
            if not self.app.api_token:
                peer = self.client_address[0] if self.client_address else ""
                if peer not in ("127.0.0.1", "::1", "localhost"):
                    return False
            return True
        return self._api_token_ok()

    #: Name of the HttpOnly cookie that carries the office app's load nonce. A
    #: browser attaches it to every same-origin request the iframe makes — FETCH
    #: and EventSource alike — so the app never has to attach a header itself.
    OFFICE_NONCE_COOKIE = "qubit_office_nonce"

    #: A nonce lives long enough for a page load plus its first fetches and the
    #: SSE stream, and no longer. Refreshing the office tab mints a new one.
    OFFICE_NONCE_TTL_SECONDS = 12 * 3600

    def _issue_office_nonce(self) -> str:
        """Mint a fresh office-app load nonce and remember it until it expires.

        Called only when the office DOCUMENT is served to a loopback peer. The
        value is random (``secrets``), single-purpose, and stored in-process
        with a TTL; expired entries are pruned on every issue so the map cannot
        grow without bound.
        """
        import secrets
        import time as _time
        nonce = secrets.token_urlsafe(32)
        now = _time.monotonic()
        app = self.app
        if getattr(app, "_office_nonce_lock", None) is None:
            app._office_nonces = {}
            app._office_nonce_lock = threading.Lock()
        with app._office_nonce_lock:
            dead = [n for n, exp in app._office_nonces.items() if exp < now]
            for n in dead:
                app._office_nonces.pop(n, None)
            app._office_nonces[nonce] = now + self.OFFICE_NONCE_TTL_SECONDS
        return nonce

    def _office_nonce_ok(self) -> bool:
        """True when the request carries a LIVE office-app load nonce cookie.

        THIS IS THE FIX for the forged-Referer reads. ``Referer`` (and
        ``Origin`` / ``Sec-Fetch-*``) are caller-supplied, so a bare
        ``curl -H 'Referer: .../plugin-apps/qubit-office/habblaud/'`` proved
        nothing and read real office transcripts. The cookie is issued by THIS
        server when it serves the office document and is unguessable, so the
        one-line forgery no longer authorises anything.

        HONEST LIMIT: this is NOT cryptographic proof that the caller is the
        iframe. A local process that performs the full handshake — GET the
        office document, keep the ``Set-Cookie``, replay it — still passes. What
        it removes is the *blind* forgery the brief measured: the attacker must
        now run the real bootstrap, hold a live per-load nonce, and it expires.
        Every header a client can send is replayable by a client that speaks
        HTTP; no header scheme can do better, which is why this is a nonce and
        not another header comparison.
        """
        import time as _time
        raw = self.headers.get("Cookie", "") or ""
        if not raw:
            return False
        presented = ""
        for part in raw.split(";"):
            k, _, v = part.strip().partition("=")
            if k == self.OFFICE_NONCE_COOKIE:
                presented = v
                break
        if not presented:
            return False
        now = _time.monotonic()
        app = self.app
        lock = getattr(app, "_office_nonce_lock", None)
        if lock is None:
            return False
        with lock:
            exp = getattr(app, "_office_nonces", {}).get(presented)
            if exp is None:
                return False
            if exp < now:
                app._office_nonces.pop(presented, None)
                return False
        return True

    def _office_app_caller_ok(self, *, blind_probe: bool = False) -> bool:
        """Auth for the vendored office app's routes.

        WHY THIS IS NOT ``_qubit_token_ok``
        -----------------------------------
        That check requires a header the caller cannot send: the app opens the
        stream with ``new EventSource('/api/stream')``, and EventSource has no
        API for headers. A token in the query string is rejected by
        ``token_ok(..., qp=True)`` on purpose, because a query token leaks into
        logs and Referer. So the app could never connect, and it rendered its
        "server isn't responding" state over a working renderer — which is what
        a black office screen actually was.

        The predicate is deliberately TIGHT rather than a token bypass:

          1. LOOPBACK ONLY. A non-local peer is refused outright, so this can
             never widen the network exposure of the office.
          2. SAME-ORIGIN ONLY. Host must be this server's own address, so a page
             on another origin cannot ride the exemption.
          3. THE CALLER MUST BE OUR OWN APP. Referer must point at the vendored
             app's directory, so an arbitrary script on the local machine
             cannot read the office store through this route.

        A header token still works and is still checked first. A query token
        still works for the stream (the app puts one on its stream URL because
        EventSource cannot set headers).

        ``blind_probe`` — WHY IT EXISTS
        -------------------------------
        The app's FIRST request is ``fetch('/api/access')`` from the bundle's
        module body, which runs before the parent can bridge fetch into the
        iframe's realm. That request cannot carry a token. Permit only this
        access-capability read under the loopback + same-origin + own-app
        Referer triple. Other reads, including agent details, require a valid
        session header. The stream's EventSource uses a dedicated query-token
        exception, scoped to the stream route; query-token auth on ordinary APIs
        remains rejected by ``token_ok``.
        """
        # A supplied token is always validated and never falls through to the
        # constrained no-header path if it is wrong. Keep the normal API's
        # query-token rejection in force; only the legacy stream route accepts
        # a query credential because EventSource cannot send request headers.
        query_token_present = "token=" in self.path.split("?", 1)[-1]
        if query_token_present:
            if (self.path.split("?", 1)[0].rstrip("/")
                    not in ("/api/stream", "/api/snapshot")):
                return False
            try:
                from urllib.parse import parse_qs, urlsplit
                query_token = (parse_qs(urlsplit(self.path).query).get("token") or [""])[0]
            except (TypeError, ValueError):
                return False
            configured_token = str(getattr(self.app, "api_token", "") or "")
            if not configured_token or not query_token:
                return False
            try:
                return hmac.compare_digest(
                    str(query_token).encode("utf-8"),
                    configured_token.encode("utf-8"))
            except (TypeError, ValueError, UnicodeError):
                return False

        configured_token = getattr(self.app, "api_token", "") or ""
        if self._qubit_token_ok():
            return True

        peer = self.client_address[0] if self.client_address else ""
        if peer not in ("127.0.0.1", "::1", "localhost"):
            return False

        host = (self.headers.get("Host", "") or "").split(":")[0]
        if host not in ("127.0.0.1", "localhost", "::1"):
            return False

        # THE FORGED-HEADER CLOSE. Until this change the ONLY remaining proof
        # was `OFFICE_APP_PREFIX in Referer`, which is caller-supplied: a bare
        # `curl -H 'Referer: .../plugin-apps/qubit-office/habblaud/'` read real
        # office transcripts (measured: /api/agents/ceo → 200 with history).
        # The Referer is still REQUIRED (it keeps off-app documents out), but it
        # is no longer SUFFICIENT: the caller must also present the live,
        # server-issued load nonce the office document carried as a cookie. A
        # header-only forgery cannot mint that nonce, so the one-line bypass is
        # closed while the app's own fetches and SSE stream (which send the
        # cookie automatically) keep working.
        referer = self.headers.get("Referer", "") or ""
        if OFFICE_APP_PREFIX not in referer:
            return False
        if not self._office_nonce_ok():
            return False
        # The capability bootstrap fetch is issued at module evaluation before
        # the iframe is navigated/bridged. Keep this exception confined to that
        # read endpoint and its own-app loopback document context.
        if blind_probe and self.path.split("?", 1)[0].rstrip("/") != "/api/access":
            return False
        # `access` is only capability discovery; keep its tokenless bootstrap
        # narrowly constrained to the loopback app document. It exposes no
        # store data or mutation authority. All other routes require a valid
        # configured credential; no-token configurations retain loopback-only
        # operation for the local app.
        return blind_probe or not configured_token

    #: The exact literal ``/api/*`` prefixes the shipped office bundle requests
    #: (grep of app-U4Pwh2XA.js / ptypane-DxPqTDKo.js / daystats-CUw1NUBG.js).
    #: Kept as an ALLOWLIST so this front door can only ever answer the office
    #: client's own dialect and never shadows a Qubit-owned API path.
    #:
    #: NOTE the BARE ``/api/permissions`` is Qubit's OWN Packet 7E route
    #: (``GET /api/permissions`` returns the permission profile + grants +
    #: skills under token auth). The office client does ask for
    #: ``/api/permissions/<id>`` and ``/api/permissions/<id>/decision``, so the
    #: root must stay in this list — but matching the bare root would shadow
    #: Qubit's route and answer it with a 401, so the front door requires a
    #: sub-path here (see ``_is_office_client_path``).
    OFFICE_CLIENT_ROOTS: tuple = (
        "/api/sessions", "/api/timeline", "/api/spawn", "/api/deliveries",
        "/api/permissions", "/api/messages", "/api/agents", "/api/rooms",
        "/api/updates", "/api/remote", "/api/stats", "/api/dictation",
        "/api/pty", "/api/demo",
    )

    #: Roots under which Qubit owns the BARE path itself, so only a sub-path may
    #: be claimed by the office front door.
    OFFICE_CLIENT_SUBPATH_ONLY: tuple = ("/api/permissions",)

    def _is_office_client_path(self, path: str) -> bool:
        """True when ``path`` is one the vendored office client asks for.

        An explicit allowlist of the client's literal dialect, so a request for
        an unrelated ``/api/*`` path is left to the normal server flow rather
        than being funnelled through the office compat family.

        A root matches ONLY itself or a ``/``-sub-path of itself
        (``/api/sessions`` bare is Qubit's own authority and stays untouched;
        ``/api/sessions/recent`` is the client's read). The query string is not
        part of the match — the caller passes a path with the query stripped.
        """
        bare = path or "/api"
        for root in self.OFFICE_CLIENT_ROOTS:
            if bare == root:
                # Qubit owns the bare route under these roots; the office
                # client's dialect is the ``/:id`` sub-path only.
                return root not in self.OFFICE_CLIENT_SUBPATH_ONLY
            if bare.startswith(root + "/"):
                return True
        return False

    def _office_client_read_ok(self) -> bool:
        """Auth for the vendored office client's LITERAL ``/api/*`` reads.

        WHY THIS EXISTS (the silent-404 gap)
        ------------------------------------
        The full vendored app is served in the iframe as a plain document and
        its ``fetch`` is the browser's NATIVE fetch: the host adapter that
        would rewrite ``/api/<x>`` onto ``/agent/api/office/habblaud/<x>`` is
        installed on the iframe's ``contentWindow`` BEFORE ``src`` is set, and
        the navigation replaces that realm, so the patch is discarded. The live
        page therefore asks for the upstream dialect verbatim — ``/api/agents/3``,
        ``/api/timeline/days``, ``/api/stats/days``, ``/api/spawn/folders``,
        ``/api/dictation``, ``/api/deliveries`` — and every one of them used to
        land on ``do_GET``'s fallthrough as a bare 404 (or, for the agent read,
        a 401). A silent 404 is exactly what "unsupported capabilities must be
        visibly unavailable" forbids.

        The request carries no token (there is no bridge to attach one), so it
        cannot pass ``_office_app_caller_ok``. This predicate is the same TIGHT
        triple that route already uses for its ``access`` bootstrap — loopback
        peer, same-origin Host, own-app Referer — applied to the client's
        READ-ONLY office routes. It is deliberately NOT a token bypass:

          * a supplied query token is never accepted here (the only query-token
            exception in this server stays ``/api/stream``);
          * a chosen-body request (POST) is REFUSED outright — this gate can
            only ever authorise reads, so it cannot widen mutation authority;
          * a valid session header still works and is tried first.

        The capability that answers is confined to the office client's own
        compat family: real Qubit office data for reads, typed refusals for the
        rest. Nothing here reaches the general API surface or the fork proxy.
        """
        if self.command != "GET":
            return False
        if "token=" in self.path.split("?", 1)[-1]:
            return False
        # A SUPPLIED token is always validated and never falls through to the
        # constrained no-header path when it is wrong — the same rule
        # ``_office_app_caller_ok`` follows. Otherwise a bogus credential would
        # be silently upgraded to the loopback exemption.
        if self.headers.get("X-Qubit-Session-Token", "") or \
                self.headers.get("X-Api-Token", ""):
            # A VALID normal token means this is NOT the office client: that
            # client has no bridge token to attach (see the docstring above).
            # Returning True here routed authenticated callers into the office
            # status document and dropped the classic bridge-status contract
            # (measured: /api/status answered 'qubit-office-habblaud-status/1'
            # with no "bridge" key, failing test_api_remains_header_token_
            # authenticated). This gate only ever AUTHORISES the office client;
            # a real caller keeps the documented route below.
            return False
        peer = self.client_address[0] if self.client_address else ""
        if peer not in ("127.0.0.1", "::1", "localhost"):
            return False
        host = (self.headers.get("Host", "") or "").split(":")[0]
        if host not in ("127.0.0.1", "localhost", "::1"):
            return False
        referer = self.headers.get("Referer", "") or ""
        if OFFICE_APP_PREFIX not in referer:
            return False
        # THE FORGED-HEADER CLOSE (S2). The Referer alone is caller-supplied and
        # gave a bare `curl -H 'Referer: .../plugin-apps/qubit-office/habblaud/'`
        # the office client's read surface (measured: /api/agents/ceo → 200 with
        # real transcript, /api/sessions/recent, /api/stats → 200). Require the
        # live server-issued load nonce cookie in addition; the app's same-origin
        # fetches send it automatically, so the front door still answers the app.
        return self._office_nonce_ok()

    def _office_client_mutation_ok(self) -> bool:
        """Auth for the vendored office client's LITERAL ``/api/*`` mutations.

        The SAME tight boundary as the read gate — loopback peer, same-origin
        Host, own-app Referer, and the live server-issued load nonce — with the
        method restriction removed. It is deliberately not a token bypass:

          * a supplied header token is always validated (a wrong one is refused
            and never falls through to the loopback exemption);
          * a query token is never accepted here;
          * a non-loopback peer or foreign Host is refused outright.

        The capability that answers is still confined to the office compat
        family, and every org mutation it reaches is either settled through the
        shared confirmation journal or a typed refusal. So this widens the
        *verbs* the real app can send, not the network or the authority.
        """
        if "token=" in self.path.split("?", 1)[-1]:
            return False
        if self.headers.get("X-Qubit-Session-Token", "") or \
                self.headers.get("X-Api-Token", ""):
            return self._qubit_token_ok() or self._api_token_ok()
        peer = self.client_address[0] if self.client_address else ""
        if peer not in ("127.0.0.1", "::1", "localhost"):
            return False
        host = (self.headers.get("Host", "") or "").split(":")[0]
        if host not in ("127.0.0.1", "localhost", "::1"):
            return False
        referer = self.headers.get("Referer", "") or ""
        if OFFICE_APP_PREFIX not in referer:
            return False
        return self._office_nonce_ok()

    def _serve_office_client_api(self, method: str) -> None:
        """The vendored office client's LITERAL ``/api/*`` front door.

        Maps each path the shipped bundle actually requests onto its Qubit
        compat counterpart under ``/api/office/habblaud/<suffix>`` and dispatches
        it through the ONE compat route table (``qubit_compat.dispatch``). A read
        answers real Qubit office state; a mutation is answered by the compat
        rows exactly as the bridge path answers it (C4-staged or a typed
        refusal). A path with no compat row is a **typed JSON refusal**
        (``ok:false`` + a code), never a bare 404 — that is the whole point of
        this route.

        The rewrite is a single, uniform prefix substitution: the bundle's
        ``/api/<suffix>`` and the compat family's ``/api/office/habblaud/<suffix>``
        carry the SAME suffix (verified against every literal path in the three
        served chunks), so there is no per-route table to drift here. The suffix
        allowlist keeps the front door on the office family and out of the
        general API.
        """
        from . import qubit_compat as HC

        if method == "GET":
            if not self._office_client_read_ok():
                self._send(401, b"unauthorized")
                return
        elif not self._office_client_mutation_ok():
            self._send(401, b"unauthorized")
            return

        raw = self.path
        bare = raw.split("?", 1)[0].rstrip("/") or "/api"
        suffix = bare[len("/api"):]
        query = query_params(raw)
        body: Dict[str, Any] = {}
        if method != "GET":
            try:
                length = int(self.headers.get("Content-Length", 0) or 0)
            except ValueError:
                length = 0
            if length:
                try:
                    raw_bytes = self.rfile.read(length)
                except (BrokenPipeError, ConnectionResetError, OSError):
                    raw_bytes = b""
                try:
                    body = json.loads(raw_bytes.decode("utf-8", "replace")
                                      or "{}")
                except ValueError:
                    self._json({"ok": False, "code": "MALFORMED",
                                "state": "FAILED",
                                "detail": "request body is not JSON"}, 400)
                    return
                if not isinstance(body, dict):
                    body = {"_list": body}

        target = "/api/office/habblaud" + suffix
        # Only the office family is reachable through this front door; anything
        # else the client invents is a typed refusal naming the capability.
        route, _params = HC.match(method, target)
        if route is None:
            self._json({
                "ok": False, "state": "UNAVAILABLE",
                "code": "OFFICE_CAPABILITY_UNBOUND",
                "capability": f"{method} {bare}",
                "detail": ("this office capability is not bound in Qubit "
                           "Office; Qubit exposes no matching store or "
                           "authority for it."),
                "qubit_counterpart": "Qubit Chat + dashboard /ops + approvals",
            }, 501)
            return
        code, out = HC.dispatch(self.app.orch.cfg, method, target,
                                query=query, body=body)
        self._json(out, code)

    def _qubit_dist(self) -> "Path":
        # Resolve the built Qubit dashboard from package data first (a clean
        # wheel install ships frontend/qubit-dist under voicebridge/_data/),
        # then from the checkout. This is the single resolution point so an
        # isolated install serves the real dashboard.
        from . import resources as _resources
        return _resources.resource_path("frontend/qubit-dist")

    def _serve_qubit_index(self) -> None:
        dist = self._qubit_dist()
        fp = dist / "index.html"
        if not fp.is_file():
            self._send(404, b"dashboard not built (see "
                            b"frontend/qubit-app/README.md)")
            return
        try:
            html = fp.read_text(encoding="utf-8")
        except OSError:
            self._send(404, b"dashboard unreadable")
            return
        token = self.app.api_token or ""
        safe = json.dumps(token)
        # Inject the active theme so the FIRST paint already uses it — otherwise
        # the SPA paints the default palette and snap-flips to the saved theme
        # after an async fetch (a visible refresh flash). The overlay theme
        # carries its full definition; built-ins resolve locally by name.
        theme_name = "default"
        theme_def = None
        try:
            from . import qubit_compat as _HC
            _o = getattr(self.app, "orch", None)
            if _o is not None:
                _tinfo = _HC.themes_response(_o.cfg)
                theme_name = str(_tinfo.get("active") or "default")
                for _t in _tinfo.get("themes", []) or []:
                    if _t.get("name") == theme_name and _t.get("definition"):
                        theme_def = _t["definition"]
                        break
        except Exception:  # noqa: BLE001 - theme boost is best-effort
            pass
        # THE OFFICE HOST THEME GLOBAL.
        #
        # The Qubit shell AROUND the office iframe (our Agents/HUD docks) needs
        # the SAME resolved office-theme payload the iframe document gets. A
        # first-paint fetch would be an auth/timing gap: the payload can come
        # from config/env with no `?theme=` at all. So the server injects the
        # validated payload as a global on the office route only. Classic is
        # included too (small JSON), and there is no file map or filesystem
        # path. Pack-provided text is JSON-encoded AND inline-script escaped
        # (`<`/`>`/`&`/U+2028/9) so a label can never break out of <script>.
        office_theme_script = ""
        try:
            route = (self.path.split("?", 1)[0].rstrip("/") or "/")
            if route == "/qubit-office":
                from urllib.parse import parse_qs
                raw_query = self.path.split("?", 1)[1] if "?" in self.path else ""
                requested = (parse_qs(raw_query).get("theme") or [""])[0] or None
                from .office import theme as _OT
                _cfg = getattr(getattr(self.app, "orch", None), "cfg", None)
                _payload = _OT.theme_payload(_cfg, requested=requested)
                _host_payload = {
                    "id": _payload.get("id", "classic"),
                    "label": _payload.get("label", "Classic"),
                    "active": bool(_payload.get("active")),
                    "version": _payload.get("version", ""),
                    "credit": _payload.get("credit", ""),
                    "license": _payload.get("license", ""),
                    "templateVersion": _payload.get("templateVersion"),
                    # Route URLs (the validated asset base and atlas/index),
                    # never a filesystem path.
                    "assetBase": _payload.get("assetBase", ""),
                    "atlas": _payload.get("atlas"),
                    "index": _payload.get("index"),
                    "bodies": _payload.get("bodies") or {
                        "atlas": None, "index": None,
                        "size": None, "frame": None,
                    },
                    "tokens": _payload.get("tokens") or {},
                    "slices": _payload.get("slices") or {},
                }
                _json = json.dumps(_host_payload)
                _json = (_json.replace("<", "\\u003c")
                         .replace(">", "\\u003e")
                         .replace("&", "\\u0026")
                         .replace("\u2028", "\\u2028")
                         .replace("\u2029", "\\u2029"))
                office_theme_script = (
                    "<script>window.__QUBIT_OFFICE_THEME__=%s;</script>"
                    % _json)
        except Exception as exc:  # noqa: BLE001 - never fail the shell
            log.warning("office host theme global skipped: %s", exc)
        # THE TOKEN IS INJECTED FOR LOOPBACK CALLERS ONLY — same rule as
        # `_serve_app_html`, and for the same reason. This injector had NO peer
        # guard, so it was the WIDER leak: a non-local peer fetching `/chat`
        # (or `/`, which 302s here) received the live session token in the body,
        # and that token then authenticated `/agent/api/office/tower` from the
        # LAN. Measured: `curl http://<lan-ip>:8890/chat` → 200 with the token;
        # `curl -H "X-Qubit-Session-Token: <scraped>" .../agent/api/office/tower`
        # → 200. Fixing only the plugin-app route left this one open.
        #
        # A non-local caller still gets the SPA SHELL — it is a static asset —
        # but without the credential, so it lands on the login gate instead of
        # being handed API access. Loopback is unchanged, which is the only
        # deployment this dashboard is meant to serve (it is a local-first tool;
        # `webui.host` may be 0.0.0.0 for LAN convenience, but the token is not
        # a LAN credential).
        bootstrap_ok = self._peer_is_loopback() and self._token_bootstrap_allowed()
        inject = ('<script>window.__QUBIT_SESSION_TOKEN__=%s;'
                  'window.__QUBIT_BASE_PATH__="";'
                  'window.__QUBIT_API_PREFIX__="/agent";'
                  'window.__QUBIT_THEME__=%s;'
                  'window.__QUBIT_THEME_DEF__=%s;</script>'
                  % (safe if bootstrap_ok else "\"\"",
                     json.dumps(theme_name), json.dumps(theme_def)))
        # Paint the pre-hydration splash in the ACTIVE theme, not the hardcoded
        # default teal. The splash is visible for 1-2 s while the SPA chunks
        # load; leaving it teal/amber makes a midnight/cyberpunk install flash
        # the old palette before React applies the saved theme.
        _boot_palettes = {
            "default": ("#041c1c", "#0a2e2e", "#7dd3c8"),
            "q1-l": ("#041c1c", "#0a2e2e", "#7dd3c8"),
            "q2": ("#0a0a1f", "#171033", "#d4c8ff"),
            "q2-l": ("#0a0a1f", "#171033", "#d4c8ff"),
            "q3": ("#0e0e0e", "#1a1a1a", "#eaeaea"),
            "q3-l": ("#0e0e0e", "#1a1a1a", "#eaeaea"),
            "g3": ("#040608", "#07140b", "#9bffcf"),
            "g3-l": ("#040608", "#07140b", "#9bffcf"),
            "q5": ("#000000", "#0b0b0b", "#e8ff8f"),
            "q5-l": ("#000000", "#0b0b0b", "#e8ff8f"),
        }
        _boot_bg, _boot_mid, _boot_fg = _boot_palettes.get(
            theme_name, ("#041c1c", "#0a2e2e", "#7dd3c8"))
        try:
            _bp = (theme_def or {}).get("palette", {})
            _boot_bg = (_bp.get("background") or {}).get("hex") or _boot_bg
            _boot_fg = (_bp.get("midground") or {}).get("hex") or _boot_fg
        except Exception:
            pass
        boot_style = (
            '<style id="qubit-boot-theme">'
            'html,body{background:%s !important;}'
            '#qubit-boot{background:radial-gradient(ellipse at 50%% 60%%, %s 0%%, %s 70%%) !important;color:%s !important;}'
            '#qubit-boot button{color:%s !important;background:%s !important;}'
            '</style>' % (_boot_bg, _boot_mid, _boot_bg, _boot_fg, _boot_bg, _boot_fg)
        )
        inject = office_theme_script + boot_style + inject
        if "</head>" in html:
            html = html.replace("</head>", inject + "</head>", 1)
        else:
            html = inject + html
        # Qubit rebrand (server-side template; vendored index.html untouched):
        # any residual upstream asset prefix in the served markup is rewritten
        # to the Qubit root so no public URL exposes the upstream name.
        # Upstream names remain only in legal notices, attribution, provenance,
        # and compat records.
        #
        # The product title is NOT rewritten here: the built dashboard already
        # carries it from frontend/qubit-web/index.html, and overriding it per
        # request silently reverted a rebuilt title back to a stale hard-coded
        # string. Title ownership belongs to the build.
        html = html.replace('"/hermes/', '"/')
        html = debrand_theme_style_id(html)
        # TWO same-origin documents may be framed, and only these two:
        #
        #  1. The Office plugin app (`/plugin-apps/qubit-office/...`), served by
        #     `_serve_app_html` — NOT by this method. It gets SAMEORIGIN so the
        #     dashboard's intentional full-bleed embed keeps working.
        #  2. `HUD_FRAME_ROUTE` (`/qubit-hud`), framed by the Office page's HUD
        #     dock (`frontend/qubit-app/plugins/qubit-office/game/ui/
        #     HudPanel.ts`) so the operator reads the vitals without leaving the
        #     room they belong to. Without the grant the browser refuses the
        #     frame (measured: `X-Frame-Options: DENY`,
        #     `frame-ancestors 'none'`) and the dock can only say so.
        #
        # WHY THIS IS NARROW AND WHY IT IS SAFE. `SAMEORIGIN` + `frame-ancestors
        # 'self'` names the framing ORIGIN, not "anyone": no other origin can
        # frame the page, and same-origin framing adds no privilege a
        # same-origin page does not already have (it can read this document via
        # `window.open`, or fetch it with the same credentials). The grant is
        # keyed on the REQUEST PATH as an EXACT match, so every other SPA route
        # — `/sessions`, `/qubit-workbench`, the catch-all deep links — still
        # answers DENY, and a future route that merely shares the prefix
        # (`/qubit-hud-anything`) does not inherit it. It is set immediately
        # before the response and cleared in `finally`, so it cannot leak onto
        # the next request on a keep-alive socket.
        if (self.path.split("?", 1)[0].rstrip("/") or "/") in HUD_FRAME_ROUTE:
            self._allow_same_origin_frame = True
        try:
            from .viking_studio import studio_frame_origin

            self._send_dynamic_html(html, studio_frame_origin=studio_frame_origin())
        finally:
            self._allow_same_origin_frame = False

    # Office theme packs live outside the built dashboard. URLs carry ``?v=``,
    # so an hour of caching is safe and matches other stable-name assets.
    _THEME_STATIC_PREFIX = "plugins/qubit-office/themes/"
    _THEME_CTYPES = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".json": "application/json",
        ".txt": "text/plain; charset=utf-8",
    }

    def _serve_qubit_static(self, sub: str) -> None:
        from urllib.parse import unquote

        # The route suffix is request-controlled. Decode once, normalise the
        # separators, then confine the resolved real path to the build root so
        # encoded traversal and a symlink planted in the dist tree cannot read
        # outside it.
        rel = unquote(str(sub or "")).split("?")[0].replace("\\", "/").lstrip("/")
        if not rel or ".." in rel.split("/"):
            self._send(404, b"not found")
            return
        # Office theme packs are NOT part of the built dashboard: the full pack
        # lives only under ``$QUBIT_HOME/office/themes/<id>`` and is served from
        # there. This branch runs before the dist resolution so an unknown or
        # classic id 404s instead of falling back to a dist copy.
        if rel.startswith(self._THEME_STATIC_PREFIX):
            self._serve_theme_static(rel)
            return
        dist = self._qubit_dist()
        try:
            base = Path(dist).resolve()
            fp = (base / rel).resolve()
            if not fp.is_relative_to(base) or not fp.is_file():
                self._send(404, b"not found")
                return
        except (OSError, RuntimeError, ValueError):
            self._send(404, b"not found")
            return
        low = fp.name.lower()
        if low.endswith(".js"): ctype = "application/javascript"
        elif low.endswith(".css"): ctype = "text/css"
        elif low.endswith(".html"): ctype = "text/html; charset=utf-8"
        elif low.endswith(".json"): ctype = "application/json"
        elif low.endswith(".svg"): ctype = "image/svg+xml"
        elif low.endswith(".png"): ctype = "image/png"
        elif low.endswith(".jpg") or low.endswith(".jpeg"): ctype = "image/jpeg"
        elif low.endswith(".ico"): ctype = "image/x-icon"
        elif low.endswith(".woff2"): ctype = "font/woff2"
        elif low.endswith(".woff"): ctype = "font/woff"
        # Ambient background media. Without the video types the browser gets
        # application/octet-stream and refuses to play the backdrop.
        elif low.endswith(".mp4"): ctype = "video/mp4"
        elif low.endswith(".webm"): ctype = "video/webm"
        elif low.endswith(".webp"): ctype = "image/webp"
        elif low.endswith(".avif"): ctype = "image/avif"
        elif low.endswith(".map"): ctype = "application/json"
        else: ctype = "application/octet-stream"
        # Content-hashed Vite assets under /assets/ are safe to cache forever:
        # a changed file gets a new hash, so a stale hit cannot shadow a fix.
        # Stable-name assets (media, plugin bundles) get a short cache so an
        # update becomes visible within the hour. index.html is never routed
        # here; it stays no-store because it carries the one-shot session token.
        if rel.startswith("assets/"):
            cache_control = "public, max-age=31536000, immutable"
        else:
            cache_control = "public, max-age=3600"
        self._file(fp, ctype, cache_control=cache_control)

    def _serve_theme_static(self, rel: str) -> None:
        """Serve one file from a local office theme pack, or answer 404.

        ``voicebridge.office.theme.theme_asset_path`` owns every rule (id must
        resolve through ``find_theme``; the path is relative, suffix-allowlisted,
        symlink-free and confined to the pack root). Nothing is ever read from
        the build tree, so a classic/unknown id is a 404 rather than a fallback.
        """
        from .office import theme as OT

        rest = rel[len(self._THEME_STATIC_PREFIX):]
        theme_id, _, asset_rel = rest.partition("/")
        if asset_rel == "theme.css":
            self._serve_theme_host_css(theme_id)
            return
        path = OT.theme_asset_path(theme_id, asset_rel)
        if path is None:
            self._send(404, b"not found")
            return
        ctype = self._THEME_CTYPES.get(
            path.suffix.lower(), "application/octet-stream")
        self._file(path, ctype, cache_control="public, max-age=3600")

    def _serve_theme_host_css(self, theme_id: str) -> None:
        """Serve the dashboard host's generated theme stylesheet.

        This is a VIRTUAL file: it does not exist in the pack and no pack CSS
        is ever served (packs may not contain ``.css`` at all). The CSS is
        generated from the same validated tokens the office document receives,
        scoped to the host element (``:root[data-office-theme="<id>"]``), so
        Task 7's dock rules inherit the variables without a second token map in
        TypeScript. The URL carries ``?v=<version>``, so an hour of caching is
        safe. A classic/unknown/invalid pack is a 404, never a fallback.
        """
        from .office import theme as OT

        if not isinstance(theme_id, str) or not OT._ID_RE.fullmatch(theme_id):
            self._send(404, b"not found")
            return
        theme_dir = OT.user_theme_root() / theme_id
        if not (theme_dir / "theme.json").is_file():
            self._send(404, b"not found")
            return
        try:
            theme = OT.load_theme(theme_dir)
            css = OT.host_token_css(
                theme.tokens, theme.id, theme.version, theme.slices,
                asset_base=f"{OT.ASSET_BASE}/{theme.id}")
        except (OT.ThemeError, ValueError, OSError, RuntimeError):
            self._send(404, b"not found")
            return
        if not css:
            self._send(404, b"not found")
            return
        self._send(200, css.encode("utf-8"), "text/css; charset=utf-8",
                   cache_control="public, max-age=3600")

    def _office_floor_scope(self) -> str:
        """The floor the office document asked to render, if any.

        The iframe carries ``?floor=live:<n>``. EventSource cannot add a query
        of its own, so the floor is read from the document URL in ``Referer``
        (with this request's own query as the fallback for direct callers).
        """
        from urllib.parse import parse_qs, urlparse

        for query in (
            urlparse(self.headers.get("Referer") or "").query,
            urlparse(self.path or "").query,
        ):
            values = parse_qs(query).get("floor") or []
            if values and values[0]:
                return str(values[0])
        return ""

    def _serve_office_stream(self) -> None:
        """GET /api/stream — the office client's live feed.

        WHY THIS ROUTE EXISTS
        ---------------------
        The vendored office client (the full pixel-art app under
        `/plugin-apps/qubit-office/habblaud/`) was written against a server that
        streams SSE from `/api/stream`. Qubit serves one office route — a
        read-only tower snapshot — so without this the client renders its
        "server isn't responding" state over a perfectly good renderer.

        It is a TRANSLATION, not a second source of truth: each snapshot is a
        fresh read of the same tower report `GET /api/office/tower` returns, so
        the page, that route, and the C7 test cannot disagree about the office.

        `/api/access` reports only local view/action capabilities. Per-agent
        transcripts (`/api/agents/:id`) are not yet joined to Qubit sessions.
        Permission decisions and messages require org authority and are not
        exposed as unconfirmed writes from this embedded view.

        The authenticated dashboard shell supplies the session token to the
        Habblaud document. EventSource cannot set headers, so its dedicated
        route accepts the token through the app's restricted stream auth
        predicate; no token is exposed in the document URL.
        """
        from . import office_stream as OS
        from .office import tower as TWR

        if not self._office_app_caller_ok():
            self._send(401, b"unauthorized")
            return
        # The config lives on the orchestrator, exactly as every other compat
        # handler reads it (`self.app.orch.cfg`).
        cfg = self.app.orch.cfg
        fx_mode = OS.fx_mode_for(cfg)

        # HTTP/1.1 + CHUNKED is the shape a browser's EventSource actually
        # consumes. The previous response was length-less with
        # `Connection: keep-alive` and no `Transfer-Encoding`: curl streamed it,
        # but a browser waited for framing that never came, fired `open`, and
        # then stayed on "Connecting to the office…" forever because no
        # `snapshot` event was ever delivered. Each frame is one chunk; the
        # terminating chunk is written when the stream loop ends.
        self.protocol_version = "HTTP/1.1"
        self.close_connection = True

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("Transfer-Encoding", "chunked")
        self.send_header("Connection", "close")
        self.end_headers()
        if getattr(self, "_head_only", False):
            return

        def write_frame(frame: bytes) -> None:
            self.wfile.write(("%X\r\n" % len(frame)).encode("ascii")
                             + frame + b"\r\n")
            self.wfile.flush()

        start = time.time()
        revision = 0
        scope = self._office_floor_scope()
        deadline = time.monotonic() + OS.STREAM_MAX_SECONDS
        try:
            while time.monotonic() < deadline and self.app._server is not None:
                try:
                    tower = None
                    if scope.startswith("floor-"):
                        tower = OS.template_tower(scope)
                    if tower is None:
                        tower = OS.scope_tower(TWR.state(cfg), scope)
                except Exception as exc:  # noqa: BLE001 - a read must not 500
                    # Report the failure AS A NOTICE rather than closing: the
                    # client keeps its last good snapshot and shows the reason,
                    # instead of blanking the office on a transient store error.
                    # The frame carries the client's full toast contract
                    # (`level` + `at`), not just `{kind, text}` -- a notice with
                    # no `level` arms no dismissal timer and sticks forever.
                    write_frame(OS.sse("notice", OS.notice(
                        f"the office store could not be read: {str(exc)[:200]}",
                        level="warn", kind="error")))
                    time.sleep(OS.SNAPSHOT_INTERVAL_SECONDS)
                    continue

                revision += 1
                for frame in OS.stream_frames(
                        tower, revision, start, fx_mode=fx_mode,
                        business_events=OS.business_fx_events(cfg)):
                    write_frame(frame)
                # Every frame comes from office_stream's explicit client schema.
                # The raw tower report and its internal field names stay server-side.
                time.sleep(OS.SNAPSHOT_INTERVAL_SECONDS)
        except (BrokenPipeError, ConnectionResetError):
            # The client navigated away or reconnected. Not an error.
            return
        # Close the chunked body cleanly so an idle client's reader completes.
        try:
            self.wfile.write(b"0\r\n\r\n")
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass

    def _serve_office_snapshot(self) -> None:
        """GET /api/snapshot — the same snapshot as one JSON document.

        `/api/stream` is the live SSE feed; this is its one-shot form. It is a
        read, never a mutation, and uses the same loopback/own-app/nonce gate as
        the other office reads (or a valid header token). A client whose
        EventSource is blocked can poll this and still settle.
        """
        from . import office_stream as OS
        from .office import tower as TWR

        if not (self._office_client_read_ok() or self._office_app_caller_ok()):
            self._send(401, b"unauthorized")
            return
        cfg = self.app.orch.cfg
        try:
            scope = self._office_floor_scope()
            tower = (OS.template_tower(scope)
                     if scope.startswith("floor-") else None)
            if tower is None:
                tower = OS.scope_tower(TWR.state(cfg), scope)
            snap = OS.to_snapshot(
                tower, 1, time.time(), fx_mode=OS.fx_mode_for(cfg),
                business_events=OS.business_fx_events(cfg))
        except Exception as exc:  # noqa: BLE001 - a read must not 500
            self._json({"ok": False, "code": "OFFICE_TOWER_UNAVAILABLE",
                        "detail": f"the office store could not be read: "
                                  f"{str(exc)[:200]}"}, 503)
            return
        snap["ok"] = True
        self._json(snap)

    def _serve_office_access(self) -> None:
        """Capability discovery for Habblaud.

        The vendored client enables actions from this response. It must not
        infer that Qubit supports upstream agent/session operations just
        because an endpoint is absent. The write verbs Qubit DOES own are
        reported here (permission decisions settle through the shared approval
        journal; messages become real seat tasks; spawn queues a real office
        task). Raw terminal/PTY stays false because Qubit refuses it by policy.
        """
        if not self._office_app_caller_ok(blind_probe=True):
            self._send(401, b"unauthorized")
            return
        self._json({
            "remote": False,
            "local": True,
            "permissions": True,
            "messages": True,
            "terminal": False,
            "spawn": True,
        })

    def _serve_office_agent(self, agent_id: str) -> None:
        """Return a grounded read-only Qubit office agent profile.

        Habblaud's agent drawer consumes this route for identity and activity
        details. Qubit's office event ledger is the source: no transcript or
        upstream session is invented when there is no linked Qubit conversation.
        """
        if not self._office_app_caller_ok():
            self._send(401, b"unauthorized")
            return
        try:
            ident = int(agent_id)
        except (TypeError, ValueError):
            self._send(404, b"not found")
            return
        from .office import store as OfficeStore
        cfg = self.app.orch.cfg
        try:
            conn = OfficeStore.connect(cfg)
            try:
                OfficeStore.migrate(conn)
                seat = conn.execute(
                    "SELECT id, slug, name, seat_type, department_id, supervisor_id, status "
                    "FROM office_agent WHERE id=? AND status!='terminated'", (ident,)
                ).fetchone()
                if seat is None:
                    self._send(404, b"not found")
                    return
                events = [dict(r) for r in conn.execute(
                    "SELECT id, ts, kind, payload FROM office_event WHERE agent_id=? "
                    "ORDER BY id DESC LIMIT 20", (ident,))]
            finally:
                conn.close()
        except Exception as exc:  # noqa: BLE001 - a read must not fail the app
            self._json({"error": "office agent unavailable", "detail": str(exc)[:160]}, 503)
            return
        activities = []
        for row in reversed(events):
            try:
                detail = json.loads(row.get("payload") or "{}")
            except (TypeError, ValueError):
                detail = {}
            activities.append({
                "id": str(row["id"]), "kind": row["kind"],
                "text": str(detail.get("text") or detail.get("detail") or row["kind"]),
                "at": int(float(row["ts"]) * 1000),
            })
        self._json({
            "id": str(seat["id"]), "name": seat["name"], "slug": seat["slug"],
            "role": seat["seat_type"], "departmentId": seat["department_id"],
            "supervisorId": seat["supervisor_id"], "status": seat["status"],
            "recent": activities,
            "conversation": None,
        })

    def _serve_plugin_app(self, sub: str) -> None:
        """Serve a plugin's bundled HTML application.

        WHY THIS IS A SEPARATE ROUTE FROM ``/dashboard-plugins/``
        ---------------------------------------------------------
        That route serves a single SCRIPT ASSET: it caps the path at three
        segments and allows only .js/.json/.css. A whole application needs
        ``<name>/<app>/index.html``, ``.../bundle/<hash>.js`` and
        ``.../assets/<icon>.png`` — deeper, and with file types the asset route
        refuses by design. Widening the asset route would have loosened a
        narrow, security-relevant allowlist to fit a different job; a second
        route keeps each one's rule intact.

        CONFINEMENT: the path must resolve INSIDE the plugin directory the first
        segment names. ``..`` is rejected outright, and the resolved real path
        is re-checked against the plugin root so a symlink cannot escape either.
        """
        from . import resources as _resources
        from urllib.parse import parse_qs

        raw_sub = sub.lstrip("/")
        rel, _, raw_query = raw_sub.partition("?")
        requested_theme = (parse_qs(raw_query).get("theme") or [""])[0]
        parts = [p for p in rel.split("/") if p not in ("", ".")]
        if not parts or ".." in parts:
            self._send(404, b"not found")
            return
        # Extensionless licence/notice files, allowed BY BASENAME (not by
        # dropping the allowlist): the vendored MIT app ships `LICENSE` at the
        # tree root, and MIT requires the copyright + permission notice to be
        # "included in all copies" — a copy served over HTTP without it is a
        # notice omission. The file has no suffix, so the suffix map below
        # would 404 it. Named explicitly so a bare `find`-style path cannot
        # become servable by accident.
        NOTICE_NAMES = {
            "license", "licence", "license.txt", "licence.txt",
            "notice", "notice.txt", "copying",
        }
        # Default document for a directory request. An extensionless NOTICE
        # basename is a FILE, not a directory: appending index.html here made
        # the NOTICE_NAMES branch below unreachable and 404'd the vendored
        # LICENSE (measured live at /plugin-apps/qubit-office/habblaud/LICENSE).
        if parts[-1] == "" or ("." not in parts[-1]
                               and parts[-1].lower() not in NOTICE_NAMES):
            parts = parts + ["index.html"]

        root = _resources.resource_path("frontend/qubit-app/plugins")
        plugin_dir = root.joinpath(parts[0])
        try:
            resolved_root = plugin_dir.resolve()
            if plugin_dir.resolve().parent != root.resolve() and not str(
                    plugin_dir.resolve()).startswith(str(root.resolve())):
                self._send(404, b"not found")
                return
        except OSError:
            self._send(404, b"not found")
            return
        target = plugin_dir.joinpath(*parts[1:]).resolve()
        if not str(target).startswith(str(resolved_root) + "/") or not target.is_file():
            self._send(404, b"not found")
            return

        suffix = target.suffix.lower()
        if target.name.lower() in NOTICE_NAMES:
            self._file(target, "text/plain; charset=utf-8")
            return
        ctype = {
            ".html": "text/html; charset=utf-8",
            ".js": "application/javascript",
            ".mjs": "application/javascript",
            ".css": "text/css",
            ".json": "application/json",
            ".webmanifest": "application/manifest+json",
            ".txt": "text/plain; charset=utf-8",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".gif": "image/gif",
            ".svg": "image/svg+xml",
            ".ico": "image/x-icon",
            ".woff": "font/woff",
            ".woff2": "font/woff2",
            ".ttf": "font/ttf",
            ".wasm": "application/wasm",
            ".map": "application/json",
        }.get(suffix)
        if ctype is None:
            # An allowlist, not a denylist: an unexpected type is refused rather
            # than guessed at, so nothing new becomes servable by accident.
            self._send(404, b"not found")
            return
        if suffix == ".html":
            # The vendored app is a SEPARATE same-origin DOCUMENT: the host
            # shell's ``window.__QUBIT_SESSION_TOKEN__`` injection lands on the
            # dashboard page, never on this iframe's own document. Without the
            # token here the app's ``fetch('/api/access')`` carries no credential
            # and Qubit's gate answers 401, which the client reads as "go to
            # /login" — the office silently becomes the Sessions page. Inject the
            # SAME token the shell already injects, under the SAME global, so the
            # iframe is authenticated exactly like its parent. Loopback and
            # non-loopback callers are treated identically: the token is only in
            # the response body of a route the caller already fetched, and the
            # gate itself is unchanged.
            self._serve_app_html(
                target, office=(parts[0] == "qubit-office"),
                requested_theme=requested_theme)
            return
        self._file(target, ctype)

    def _peer_is_loopback(self) -> bool:
        """True when the request comes from this machine (peer AND Host).

        ONE definition, because the rule was hand-copied at four call sites and
        a five-site drift is how a loopback-only guard silently stops being one.
        Both halves matter: the PEER address is who actually connected, and the
        Host header is which name they used — a request arriving on the LAN
        address with a `localhost` Host still came from off-box.
        """
        peer = self.client_address[0] if self.client_address else ""
        if peer not in ("127.0.0.1", "::1", "localhost"):
            return False
        host = (self.headers.get("Host", "") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost", "::1")

    def _token_bootstrap_allowed(self) -> bool:
        """Whether this request may receive the dashboard session token in HTML.

        Loopback is necessary but not sufficient in a browser: a cross-site
        subresource request can reach 127.0.0.1 and would be handed the token in
        the body even though it cannot read a normal JSON API response. Fetch
        Metadata lets the browser declare the initiator, so a request a browser
        marks as cross-site is served the shell without the credential. A
        header-less local client (curl, the TUI/dashboard launcher) keeps
        working: absence is not evidence of a cross-site origin, and such a
        client already has local access.

        This is not an OS authentication boundary. A same-UID local process,
        or a non-browser client that forges these headers, can still obtain the
        token; loopback TCP exposes no peer-UID primitive. See the security
        note in ``docs/STATUS.md`` for the owner decision and residual risk.
        """
        headers = getattr(self, "headers", None) or {}
        site = str(headers.get("Sec-Fetch-Site", "") or "").strip().lower()
        if site and site not in ("none", "same-origin"):
            return False
        mode = str(headers.get("Sec-Fetch-Mode", "") or "").strip().lower()
        if mode and mode not in ("navigate", "no-cors", "same-origin"):
            return False
        origin = str(headers.get("Origin", "") or "").strip()
        if origin:
            from urllib.parse import urlsplit
            try:
                parsed = urlsplit(origin)
            except ValueError:
                return False
            if parsed.scheme not in ("http", "https"):
                return False
            if (parsed.hostname or "").lower() not in ("127.0.0.1", "localhost", "::1"):
                return False
        return True

    def _serve_app_html(self, target: Path, *, office: bool = False,
                        requested_theme: Optional[str] = None) -> None:
        """Serve a plugin-app HTML document with the session token injected.

        ``office`` marks the ONE plugin app the dashboard embeds as the Qubit
        Office. Only that document receives the theme style; every other plugin
        app is served byte-for-byte as its own HTML (the theme is a Qubit
        contract, not an upstream one). The style is generated from the
        validated theme payload by ``voicebridge.office.theme.theme_style_html``
        and inserted after the app's own stylesheet link (immediately before
        ``</head>``), so it overrides Habblaud's ``.ui-root`` variables without
        a client-side race. ``classic``/invalid ids produce no style at all.

        THE TOKEN IS INJECTED FOR LOOPBACK CALLERS ONLY. The earlier revision
        injected for every caller, on the premise that "the token is ALSO
        injected into the dashboard shell for any caller". That premise is FALSE
        on this deployment: the dashboard root answers 302 to /login and never
        reaches its injector, so this route was the ONLY way a non-local peer
        could obtain the token. Measured: `curl http://192.168.1.135:8890/
        plugin-apps/qubit-office/habblaud/` returned 200 with the live token in
        the body, and that token then authenticated `/agent/api/status` (200) and
        `/agent/api/office/tower` (200, live data) from the LAN address.

        A non-local caller still gets the app's HTML — it is a static asset and
        the office stays viewable — but WITHOUT the credential. It then renders
        its own "not authenticated" state, which is the honest outcome, rather
        than being handed the keys to the API.

        Loopback behaviour is unchanged, so the app is unaffected in the intended
        deployment.
        """
        try:
            html = target.read_text(encoding="utf-8")
        except OSError:
            self._send(404, b"not found")
            return
        token = getattr(self.app, "api_token", "") or ""
        extra_headers: list = []
        loopback = self._peer_is_loopback()
        bootstrap_ok = loopback and self._token_bootstrap_allowed()
        if loopback:
            # Issue the office load nonce for the document the iframe is about
            # to evaluate. The browser attaches this HttpOnly cookie to every
            # same-origin request the app makes — FETCH and EventSource alike —
            # so the app never attaches a header, and the forged-Referer bypass
            # has nothing to replay. Issued EVEN with no configured token: the
            # office gates now require the nonce regardless.
            nonce = self._issue_office_nonce()
            extra_headers.append(("Set-Cookie",
                "%s=%s; Path=/; HttpOnly; SameSite=Strict"
                % (self.OFFICE_NONCE_COOKIE, nonce)))
        if token and bootstrap_ok:
            from urllib.parse import quote
            stream_url = "/api/stream?token=" + quote(token, safe="")
            inject = (
                "<script>window.__QUBIT_SESSION_TOKEN__=%s;"
                "window.__QUBIT_OFFICE_STREAM_URL__=%s;"
                "window.__QUBIT_OFFICE_APP__=true;</script>"
                % (json.dumps(token), json.dumps(stream_url))
            )
            if "</head>" in html:
                html = html.replace("</head>", inject + "</head>", 1)
            else:
                html = inject + html
        if office:
            # Only the Qubit Office document gets the theme. The style carries
            # allowlisted variables only (no slices, so no ``url(``); a classic
            # or invalid theme yields "" and nothing is injected.
            cfg = getattr(getattr(self.app, "orch", None), "cfg", None)
            style_html = ""
            try:
                from .office import theme as _office_theme
                style_html = _office_theme.theme_style_html(
                    cfg, requested=requested_theme)
            except Exception as exc:  # noqa: BLE001 - a broken theme must not break the app
                log.warning("office theme style skipped: %s", exc)
                _office_theme = None
            # The iframe is a SEPARATE same-origin document, so the host
            # shell's theme global does not reach it. Emit the same resolved
            # payload here as ``window.__QUBIT_OFFICE_THEME__`` so the vendored
            # client can read real floor surfaces. Classic is included (small
            # JSON); the payload carries URLs, never the file/hash map. Pack
            # text is JSON-encoded and inline-script escaped, so a label cannot
            # close the <script> element.
            script_html = ""
            if _office_theme is not None:
                try:
                    script_html = _office_theme.office_document_script(
                        cfg, requested=requested_theme)
                except Exception as exc:  # noqa: BLE001 - never break the app
                    log.warning("office theme global skipped: %s", exc)
                    script_html = ""
            if script_html:
                if "</head>" in html:
                    html = html.replace("</head>", script_html + "</head>", 1)
                else:
                    html = script_html + html
            # The host shell's stylesheet is scoped to
            # `:root[data-office-theme="<id>"]`, but the iframe is a SEPARATE
            # document: the host's attribute does not cross that boundary. The
            # vendored client and the visual contract read the marker from the
            # app document itself, so the server sets it on `documentElement`
            # here. Classic (or an invalid/unknown override) sets nothing, so
            # the attribute stays absent exactly as before.
            marker_html = ""
            if _office_theme is not None:
                try:
                    _payload = _office_theme.theme_payload(
                        cfg, requested=requested_theme)
                    _theme_id = str(_payload.get("id") or "")
                    if _payload.get("active") and _theme_id:
                        marker_html = (
                            "<script>document.documentElement.dataset."
                            "officeTheme=%s;</script>"
                            % json.dumps(_theme_id))
                except Exception as exc:  # noqa: BLE001 - never break the app
                    log.warning("office theme marker skipped: %s", exc)
            if marker_html:
                if "</head>" in html:
                    html = html.replace("</head>", marker_html + "</head>", 1)
                else:
                    html = marker_html + html
            # The in-iframe Sakuga controls have an env rollback. The client
            # treats an absent global as ON, so this only needs to emit the
            # value when it is explicitly disabled.
            _sakuga_off = os.environ.get(
                "QUBIT_OFFICE_SAKUGA", "1").strip().lower() in (
                    "0", "false", "off", "no")
            if _sakuga_off:
                sakuga_html = (
                    "<script>window.__QUBIT_OFFICE_SAKUGA__=false;</script>")
                if "</head>" in html:
                    html = html.replace("</head>", sakuga_html + "</head>", 1)
                else:
                    html = sakuga_html + html
            if style_html:
                if "</head>" in html:
                    html = html.replace("</head>", style_html + "</head>", 1)
                else:
                    html = style_html + html
        # This document is the ONE same-origin iframe the dashboard embeds
        # (the Office plugin app). It gets SAMEORIGIN rather than DENY so the
        # intentional embedding keeps working; everything else refuses frames.
        self._allow_same_origin_frame = True
        try:
            self._send(200, html.encode("utf-8"), "text/html; charset=utf-8",
                       extra_headers=extra_headers)
        finally:
            self._allow_same_origin_frame = False

    def _serve_qubit_plugin(self, sub: str) -> None:
        from . import resources as _resources
        rel = sub.lstrip("/").split("?")[0]
        parts = [p for p in rel.split("/") if p not in ("", ".")]
        # Overlay plugin bundles first (the SPA's own plugins).
        if parts and ".." not in parts and len(parts) <= 3:
            plugdir = _resources.resource_path("frontend/qubit-app/plugins")
            try:
                resolved = plugdir.joinpath(*parts).resolve()
                if (plugdir.resolve() in resolved.parents and resolved.is_file()
                        and resolved.suffix in (".js", ".json", ".css")):
                    ctype = {"js": "application/javascript",
                             "json": "application/json",
                             "css": "text/css"}[resolved.suffix.lstrip(".")]
                    self._file(resolved, ctype)
                    return
            except OSError:
                pass
        # Vendored user/bundled dashboard plugins: the same resolution the
        # ``/agent`` compat route uses (activation gate, path confinement,
        # suffix allowlist), served raw for the browser's ``<script src>``.
        from . import qubit_compat as HC
        status, ctype, body, _meta = HC.resolve_plugin_asset(
            parts[0] if parts else "", "/".join(parts[1:]))
        if body is None:
            self._send(status, b"not found")
            return
        self._send(status, body, ctype)

    def _device_enroll_impl(self, body: Dict[str, Any]) -> None:
        """Confirmed, audited device enrollment (one authority).

        Shared by the classic token route (``/api/device/enroll``) and the SPA
        prefix route (``/agent/api/device/enroll``). A bare POST is staged
        through the shared confirmation contract (e-stop + journal) and answers
        a typed 409; enrollment only runs after an explicit ``confirm`` (or a
        consumed ``confirmation_id``) and always writes a ``device.enroll``
        audit receipt. The old unconditional
        ``require_new_authorization=False`` bypass is gone.
        """
        from . import qubit_compat as HC
        guard = HC._compat_confirm(
            self.app.orch.cfg, "device.enroll",
            "device enrollment requires explicit authorization: re-POST with "
            "{\"confirm\": true}", query_params(self.path), body)
        if guard is not None:
            code, out = guard
            self._json(out, code)
            return
        try:
            from . import device as Dev
            alias = str(body.get("model_alias", "") or "").strip() or None
            rec = Dev.enroll(self.app.orch.cfg, model_alias=alias,
                             require_new_authorization=False)
            HC.audit_event("device.enroll", "dashboard:user", {
                "machine_id": str(rec.get("machine_id", ""))[:64],
                "model_alias": str(rec.get("model_alias", ""))[:80],
                "via": "dashboard"})
            self._json({"ok": True, "enrolled": True,
                        "detail": "device enrolled",
                        "machine_id": rec.get("machine_id")})
        except Exception as exc:
            self._json({"ok": False, "enrolled": False,
                        "code": "DEVICE_ENROLL_FAILED",
                        "detail": redact_obj(str(exc))[:160]}, 403)

    def _serve_office_bridge(self, method: str, path: str, query: str) -> None:
        from . import office_bridge

        body = {}
        if method == "POST":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 32768:
                    raise ValueError("invalid body length")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("invalid body")
            except ValueError:
                self.close_connection = True
                self._json({"ok": False, "code": "OFFICE_BRIDGE_BAD_BODY"}, 400)
                return
        try:
            status, payload = office_bridge.dispatch(
                self.app.orch.cfg, peer=self.client_address[0],
                origin=self.headers.get("Origin", ""),
                token=self.headers.get(office_bridge.TOKEN_HEADER, ""),
                path=path, query=query, method=method, body=body,
            )
        except Exception:
            self._json({"ok": False, "code": "OFFICE_BRIDGE_UNAVAILABLE"}, 503)
            return
        self._json(payload, status)

    def _webapp_request_context(self) -> Dict[str, Any]:
        headers = self.headers
        origin_values = None
        if hasattr(headers, "get_all"):
            try:
                origin_values = [str(v) for v in (headers.get_all("Origin") or [])]
            except Exception:
                origin_values = None
        peer = self.client_address[0] if self.client_address else ""
        return {
            "client_host": peer,
            "headers": headers,
            "origin_values": origin_values,
            "host_header": str(headers.get("Host", "") or ""),
            "scheme": "http",
            "peer_is_loopback": peer in ("127.0.0.1", "::1", "localhost"),
            "authenticated": True,
        }

    def _webapp_page_local(self) -> bool:
        from . import webapp_compat as WC

        ctx = self._webapp_request_context()
        return (WC.context_is_loopback(ctx)
                and WC.host_is_loopback(ctx.get("host_header")))

    def _send_webapp_page(self, html: str, nonce: str) -> None:
        body = html.encode("utf-8")
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header(
                "Content-Security-Policy",
                f"default-src 'none'; script-src 'nonce-{nonce}'; connect-src 'self'; "
                "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.end_headers()
            if not getattr(self, "_head_only", False):
                self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass

    def _serve_webapp_handoff_page(self, route: str) -> None:
        from . import webapp_compat as WC

        if not self._webapp_page_local():
            self._send(404, b"not found")
            return
        html, nonce = (WC.render_window_page()
                       if route.rstrip("/") == "/webapp/window"
                       else WC.render_launch_page())
        self._send_webapp_page(html, nonce)

    def _webapp_compat_cfg(self) -> Any:
        orch = getattr(getattr(self, "app", None), "orch", None)
        return (getattr(self.server, "wb_cfg", None)
                or (getattr(orch, "cfg", None) if orch is not None else None))

    def _serve_webapp_window_session(self) -> None:
        from . import qubit_compat as HC
        from . import webapp_compat as WC

        self.close_connection = True
        context = self._webapp_request_context()
        cfg = self._webapp_compat_cfg()
        if cfg is None:
            self._json({"ok": False, "state": "UNAVAILABLE",
                        "code": "WEBAPP_CONFIG_UNAVAILABLE",
                        "detail": "Dashboard configuration is unavailable."}, 503)
            return
        if not WC.context_is_loopback(context):
            self._json({"ok": False, "state": "UNAVAILABLE",
                        "code": "WEBAPP_HANDOFF_LOCAL_ONLY",
                        "detail": "Webapp window handoff is available only on this computer."}, 403)
            return
        ticket = (WC.header_first(context, "X-Qubit-Window-Ticket")
                  or WC.header_first(context, "X-Hermes-Window-Ticket"))
        try:
            HC._vendored_runtime(cfg)
            status, payload = WC.window_session_response(cfg, context, ticket)
        except Exception as exc:
            self._json({"ok": False, "state": "UNAVAILABLE",
                        "code": "WEBAPP_HANDOFF_ERROR",
                        "detail": redact_obj(str(exc))[:200]}, 500)
            return
        if status != 200:
            self._json(payload, status)
            try:
                from .logging_setup import log_event
                log_event("webui.webapp.window_session", outcome="refused",
                          code=str(payload.get("code") or ""))
            except Exception:
                pass
            return
        body = json.dumps({"token": payload["token"]}).encode("utf-8")
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        try:
            from .logging_setup import log_event
            log_event("webui.webapp.window_session", outcome="granted")
        except Exception:
            pass

    def _qubit_api(self, method: str) -> None:
        bridge_path, _, bridge_query = self.path.removeprefix("/agent").partition("?")
        if bridge_path.startswith("/api/office/v1/"):
            self._serve_office_bridge(method, bridge_path, bridge_query)
            return
        ticket_authed = False
        if method in ("GET", "HEAD") and "ticket=" in self.path:
            raw_for_ticket = self.path
            api_for_ticket = raw_for_ticket.split("?", 1)[0]
            if api_for_ticket.startswith("/agent/"):
                api_for_ticket = api_for_ticket[len("/agent"):]
            from . import qubit_compat as _HC_ticket
            ticket_authed = _HC_ticket.redeem_file_ticket(
                method, api_for_ticket, raw_for_ticket)
        if not ticket_authed and not self._qubit_token_ok():
            self._send(401, b"unauthorized")
            return
        raw = self.path
        # Qubit SPA API prefix: ``/agent/api/<x>`` -> compat ``/api/<x>``.
        # Callers only reach here for ``/agent/`` paths (the SPA prefix); the
        # upstream ``/qubit`` mount is refused with 404 in ``do_GET``.
        if raw == "/agent" or raw.startswith("/agent/"):
            sub = raw[len("/agent"):]
        else:
            sub = raw
        api_path = sub.split("?")[0]
        query: Dict[str, str] = {}
        if "?" in raw:
            import urllib.parse as _up
            for k, v in _up.parse_qsl(raw.split("?", 1)[1], keep_blank_values=True):
                query[k] = v
        body: Dict[str, Any] = {}
        if method in ("POST", "PUT", "PATCH", "DELETE"):
            # DELETE bodies are parsed too: the confirm-gated delete handlers
            # (cron/schedules, sessions, ...) read ``{"confirm": true}`` from
            # the body; skipping it made every documented DELETE uninterruptible.
            try:
                length = int(self.headers.get("Content-Length", 0))
            except ValueError:
                length = 0
            # Chat upload routes carry bounded bodies (same ceilings as the
            # vendored upload limit middleware): refuse an oversized declared
            # body before reading/spooling it. Authentication already passed
            # above; multipart parsing still runs below for the file route.
            _upload_route = api_path.rstrip("/")
            if _upload_route in (
                    "/api/chat/file-upload", "/api/chat/image-upload",
                    "/api/chat/media-upload"):
                from . import chat_uploads as _CU

                _upload_cap = {
                    "/api/chat/file-upload": _CU.CHAT_FILE_BODY_MAX_BYTES,
                    "/api/chat/image-upload": _CU.CHAT_IMAGE_BODY_MAX_BYTES,
                    "/api/chat/media-upload": _CU.CHAT_MEDIA_BODY_MAX_BYTES,
                }[_upload_route]
                if length < 0:
                    self.close_connection = True
                    self._json({"ok": False, "code": "UPLOAD_BAD_LENGTH",
                                "detail": "Invalid upload request length."},
                                400)
                    return
                if length > _upload_cap:
                    self.close_connection = True
                    self._json({"ok": False, "code": "UPLOAD_TOO_LARGE",
                                "detail": "Upload request is too large"},
                                413)
                    return
            if api_path.rstrip("/") == "/api/qubit/kitchen/analyze":
                from .kitchen import MAX_UPLOAD_BODY_BYTES

                if length < 0:
                    self.close_connection = True
                    self._json({"ok": False, "code": "KITCHEN_BAD_LENGTH",
                                "detail": "Invalid Kitchen request length."}, 400)
                    return
                if length > MAX_UPLOAD_BODY_BYTES:
                    self.close_connection = True
                    self._json({"ok": False, "code": "KITCHEN_BODY_TOO_LARGE",
                                "detail": "The Kitchen request is too large."}, 413)
                    return
            if api_path.rstrip("/") == "/api/webapp/experiments/evaluate":
                if length > 2048:
                    self.close_connection = True
                    self._json({"ok": False, "state": "INVALID",
                                "code": "WEBAPP_EXPERIMENTS_TOO_LARGE",
                                "detail": "Experiment evaluation request body is too large."}, 413)
                    return
            # A ``multipart/form-data`` upload (the SPA's /files uploader) is
            # parsed into the same dict the JSON path produces; only a JSON
            # body that fails to parse is the typed 400. Without this branch
            # every multipart request died at ``json.loads`` before any handler
            # ran (audit 2026-09-23 /files upload ``400 bad json body``).
            ctype = str(self.headers.get("Content-Type", "") or "")
            if length:
                try:
                    raw_bytes = self.rfile.read(length)
                except (BrokenPipeError, ConnectionResetError, OSError):
                    raw_bytes = b""
                if ctype.lower().split(";", 1)[0].strip() == \
                        "multipart/form-data":
                    parsed_form = parse_multipart_form(raw_bytes, ctype)
                    if parsed_form is None:
                        self._send(400, b"bad multipart body")
                        return
                    body = parsed_form
                else:
                    try:
                        raw_body = raw_bytes.decode("utf-8", "replace")
                        body = json.loads(raw_body) if raw_body.strip() else {}
                    except ValueError:
                        self._send(400, b"bad json body")
                        return
                    if not isinstance(body, dict):
                        body = {"_list": body}
        # System-wide voice typing / edit surface (additive). Reuses the one
        # provider gateway, e-stop, audit, and session authority; adds no
        # listener. Authenticated by the checks above (SPA session token or
        # X-Api-Token). Disabled by default at the feature-flag level.
        if api_path.rstrip("/") == "/api/voice-edit" or \
                api_path.startswith("/api/voice-edit/"):
            from .voice_edit import routes as _VE
            routed = _VE.handle(self.app.orch.cfg, method, api_path, body)
            if routed is not None:
                status, payload = routed
                self._json(payload, status)
                return
        # Qubit device surface (audit 2026-09-23 item 6): the classic
        # ``/api/device/*`` handlers are X-Api-Token gated and unreachable from
        # the SPA prefix, so ``/agent/api/device*`` 404'd. Serve the SAME device
        # authority under the SPA session token (already authenticated above)
        # instead of a dead end. Enrollment shares the confirmed, audited path.
        _device_path = api_path.rstrip("/")
        if _device_path in ("/api/device", "/api/device/status",
                            "/api/device/current"):
            if method not in ("GET", "HEAD"):
                self._json({"ok": False, "code": "METHOD_NOT_ALLOWED",
                            "detail": "GET only"}, 405)
                return
            from . import device as Dev
            try:
                self._json({"ok": True, **Dev.profile(self.app.orch.cfg)})
            except Exception as exc:
                self._json({"ok": False, "code": "DEVICE_ERROR",
                            "detail": redact_obj(str(exc))[:160]}, 500)
            return
        if _device_path == "/api/device/enroll":
            if method != "POST":
                self._json({"ok": False, "code": "METHOD_NOT_ALLOWED",
                            "detail": "POST only"}, 405)
                return
            self._device_enroll_impl(body)
            return
        # Embedded OpenViking Studio (the /open-viking page's iframe): its two
        # backend reads live beside the voice-edit and device families. The
        # health route probes OpenViking SERVER-SIDE (browser CORS/reachability
        # are not the truth) and the wiring route reads memory.provider from the
        # effective user config. Same ``(status, payload)`` module-handler shape
        # as voice_edit/routes.py; no new listener, no second authority.
        if api_path.rstrip("/") in ("/api/qubit/viking/studio-health",
                                    "/api/qubit/viking/studio-wiring"):
            from . import viking_studio as _VS
            routed = _VS.handle(self.app.orch.cfg, method, api_path, body)
            if routed is not None:
                status, payload = routed
                self._json(payload, status)
                return
        # Kitchen: decompose a staged source and map its capabilities (stages
        # 1-2 of the four-stage pipeline the page states). The analysis engine
        # is REA, used ONLY here. Clones go to a confined runtime dir and are
        # removed in a finally block; stages 3-4 are reported unimplemented
        # rather than implied.
        if api_path.rstrip("/") == "/api/qubit/kitchen/analyze":
            if method != "POST":
                self._json({"ok": False, "code": "METHOD_NOT_ALLOWED",
                            "detail": "POST only"}, 405)
                return
            from . import kitchen as _K
            try:
                status, payload = _K.handle(self.app.orch.cfg, query, body, {})
            except Exception as exc:
                self._json({"ok": False, "code": "KITCHEN_ERROR",
                            "detail": redact_obj(str(exc))[:200]}, 500)
                return
            self._json(payload, status)
            return
        # Raw-YAML config save (audit 2026-09-23 D-6). The generic secret gate
        # answers a *save* with ``SECRET_NEVER_SERVED`` and a credential-status
        # counterpart, so the ConfigPage YAML editor only ever returned a
        # misleading "secret" error (a dead control). Qubit policy keeps the
        # raw-config GET gate (the raw document can carry secret material), but
        # a save is a brokered write: refuse it with an accurate, actionable
        # typed refusal naming the working confirm-gated path. The canonical
        # compat gate (``HC.dispatch``) is untouched, so route parity holds.
        if method == "PUT" and _device_path == "/api/config/raw":
            self._json({
                "ok": False, "state": "UNAVAILABLE", "code": "WRITE_BROKERED",
                "detail": "Raw-YAML config saves are refused; settings run "
                          "through the confirm-gated Config form.",
                "qubit_counterpart": "dashboard Config form Save "
                                     "(PUT /api/config) / CLI `qubit config set`",
                "owner": "qubit-policy",
                "rollback": "read-only; nothing to roll back"}, 403)
            return
        # Short-lived, single-use, scoped PTY ticket. The long-lived API token
        # is never accepted on the WebSocket URL; the browser mints a ticket
        # over this authenticated HTTP route and presents it once.
        if method == "POST" and api_path.rstrip("/") == "/api/auth/ws-ticket":
            from .pty_ws import SCOPE_PTY, terminal_management_scope
            from .gateway.rpc_ws import SCOPE_RPC
            from .stt_ws import SCOPE_STT
            scope = str(body.get("scope", "") or SCOPE_PTY).strip().lower()
            if scope not in (SCOPE_PTY, SCOPE_RPC, SCOPE_STT):
                scope = SCOPE_PTY
            # /chat context floor: surface the typed configuration error here so
            # the terminal UI can display it (a WS-upgrade body is not visible
            # to JS). Production spawn only; injected test doubles are exempt.
            # The RPC-dialect scope does not spawn a terminal, so it is exempt.
            # The client's requested Qubit model profile is threaded through so
            # an unknown id is a typed refusal, never a silent substitution.
            requested_profile = str(body.get("profile", "") or "")
            management_profile = (str(body.get("management_profile") or "").strip()
                                  if scope == SCOPE_PTY else "")
            resume_session = str(
                body.get("session", "") or body.get("resume", "") or "")
            guard: Optional[Dict[str, Any]] = None
            if scope == SCOPE_PTY:
                from fastapi import HTTPException
                try:
                    with terminal_management_scope(management_profile):
                        guard = self.app.pty_ws._resolve_guard(
                            requested_profile, session_id=resume_session)
                except HTTPException as exc:
                    self._json({"ok": False, "code": "CHAT_PROFILE_INVALID",
                                "detail": str(exc.detail)}, code=exc.status_code)
                    return
                if isinstance(guard, dict) and guard.get("ok") is False:
                    self.app.pty_ws.journal_context_refusal(
                        guard, requested_profile=requested_profile,
                        via="ws-ticket",
                        session=str(body.get("session", "") or ""),
                        owner=str(body.get("owner", "") or "dashboard:user"),
                        target=str(body.get("target", "") or ""))
                    refusal: Dict[str, Any] = {
                        "ok": False, "state": "UNAVAILABLE",
                        "code": str(guard.get("code")
                                    or "TERMINAL_CONTEXT_BELOW_MINIMUM"),
                        "detail": str(guard.get("detail") or ""),
                        "owner": "qubit-policy",
                        "rollback": "nothing started; nothing to roll back",
                    }
                    # Non-secret verification provenance so the terminal UI can
                    # explain a refusal (e.g. real window smaller than declared).
                    for _k in ("context_verification", "context_window_source",
                               "context_verified", "real_context_tokens",
                               "declared_context_tokens"):
                        if guard.get(_k) is not None:
                            refusal[_k] = guard[_k]
                    # Mirror the pre-spawn ``serve`` status mapping so the
                    # ws-ticket gate and the WS gate agree: an unverifiable
                    # window is 503, every other context/policy refusal is 409.
                    _status = (503 if refusal["code"]
                               == "TERMINAL_CONTEXT_UNVERIFIED" else 409)
                    self._json(refusal, code=_status)
                    return
            ticket, ttl = self.app.pty_ws.tickets.mint(
                scope=scope,
                session=str(body.get("session", "") or ""),
                owner=str(body.get("owner", "") or "dashboard:user"),
                target=str(body.get("target", "") or ""),
                management_profile=management_profile,
                model_profile=requested_profile,
                resume=resume_session)
            # The ticket is returned exactly once and never logged or audited.
            # The non-secret model profile is surfaced so the terminal shows the
            # active model/context and a switch is visible.
            payload: Dict[str, Any] = {"ok": True, "ticket": ticket,
                                       "expires_in": ttl, "scope": scope}
            if scope == SCOPE_PTY and isinstance(guard, dict):
                payload.update({
                    "profile_id": str(guard.get("profile_id") or ""),
                    "provider": str(guard.get("provider") or ""),
                    "model": str(guard.get("model") or ""),
                    "context_tokens": int(guard.get("context_tokens") or 0),
                    "min_context_tokens": int(
                        guard.get("min_context_tokens") or 0),
                })
                # Surface whether the declared window was cross-checked against
                # the vendored resolver's real window. An unverified window
                # (when_available with no cache/resolve) must be visible in the
                # terminal chrome, never silently trusted. References only:
                # never key_ref or base_url.
                for _k in ("context_verification", "context_window_source",
                           "context_verified", "real_context_tokens"):
                    if guard.get(_k) is not None:
                        payload[_k] = guard[_k]
                # A resumed session keeps its stored model, not the current
                # default: surface the pin so the MODEL card can explain why
                # it differs from a fresh chat (never key_ref or base_url).
                for _k in ("session_pinned", "resumed_session",
                           "default_provider", "default_model"):
                    if guard.get(_k) is not None:
                        payload[_k] = guard[_k]
            self._json(payload)
            return
        # Qubit-safe streaming chat (no raw PTY): SSE over the same agent.turn
        # backend the non-streaming /api/qubit/chat and CLI/voice use. The path
        # is declared ONCE in the compat route authority
        # (qubit_compat.ROUTES, disposition "stream"); this dispatcher owns the
        # socket and iterates the registered handler, so there is no second
        # route table and no duplicated preflight. Raw /api/pty stays typed.
        from . import qubit_compat as HC
        if method == "POST":
            _route, _rparams = HC.match(method, api_path.rstrip("/") or "/")
        else:
            _route = None
        if method == "POST" and _route is not None \
                and _route.get("disposition") == "stream":
            status, frames = HC.prepare_chat_stream(self.app.orch.cfg, query, body)
            if status != 200:
                self._json(frames, status)
                return
            # Streaming body: no Content-Length, so the response is delimited
            # by connection close and must never advertise keep-alive.
            self.close_connection = True
            self.send_response(200)
            self.send_header("Content-Type",
                             "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Accel-Buffering", "no")
            self.send_header("Connection", "close")
            for k, v in cors_headers_for(self.app.allowed_origins,
                                         self.headers.get("Origin", "")):
                self.send_header(k, v)
            self.end_headers()
            try:
                for frame in frames:
                    self.wfile.write(frame.encode("utf-8"))
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            finally:
                close = getattr(frames, "close", None)
                if close is not None:
                    close()
            return
        # Cutover stage 2b (docs/archive/2026-09-21/QUBIT_HERMES_CUTOVER_MIGRATION.md): non-gated
        # reads are proxy-first to the fork (the Qubit-owned Qubit runtime), so
        # the preserved Qubit dashboard keeps real data. Qubit stays
        # authoritative only for its explicitly gated surfaces -- sensitive
        # prefixes (raw config, auth, secrets, confined fs/files) and the
        # Qubit-owned dashboard/ops prefixes -- plus the narrow
        # ``QUBIT_READ_AUTHORITY`` exempt list of handlers whose store would
        # otherwise split-brain against the matching Qubit write. The former
        # "all implemented handlers are no-proxy" rule is retired; ``gated_path``
        # is still checked explicitly so a Qubit-gated path can never reach the
        # fork proxy even if the allow/route tables change underneath it.
        is_read = method in ("GET", "HEAD")
        settings_read = is_read and api_path.rstrip("/") in ("/api/config", "/api/config/defaults")
        editable_schema = (is_read and api_path.rstrip("/") == "/api/config/schema"
                           and query.get("editable") == "1")
        draft = None
        if is_read and api_path.rstrip("/") == "/api/config":
            try:
                settings_home = HC.settings_profile_home(self.app.orch.cfg, query)
                if query.get("draft") == "1":
                    from . import config_approval

                    draft = config_approval.draft_layers(self.app.orch.cfg, settings_home)
            except Exception as exc:
                code, payload = HC._settings_profile_error(exc)
                self._json(payload, code)
                return
            if settings_home is not None:
                # Named writes go to this profile's native config. Read it
                # here too, including Qubit settings omitted by the proxy.
                code, payload = HC.h_config(self.app.orch.cfg, query, {}, {})
                self._json(payload, code, settings=True, config_draft=draft)
                return
        if is_read and self._qubit_backend_enabled() and not qubit_read_authority(api_path):
            try:
                from . import qubit_asgi as HA
                if not HA.gated_path(api_path) and \
                        HA.safe_to_proxy(method, api_path):
                    cached = None if draft is not None else _proxied_read_cache_get(
                        self.app.orch.cfg, method, api_path, query)
                    if cached is not None:
                        code, hdrs, rbody = cached
                    else:
                        code, hdrs, rbody = HA.call(
                            method, api_path, query=query,
                            headers={"accept": "application/json"})
                        _proxied_read_cache_put(
                            self.app.orch.cfg, method, api_path, query,
                            code, hdrs, rbody)
                    # A 422 is the fork refusing to serve the read because the
                    # request shape does not match its own route contract (e.g.
                    # `/api/git/worktrees`, whose vendored route requires a
                    # `path` query the dashboard roster page does not send).
                    # That is a "not served" answer exactly like 404/405, so it
                    # degrades to the Qubit compat handler; serving the raw 422
                    # leaked the fork's validation error onto the page
                    # (docs/generated QUBIT_OPEN_CLOSURE records the same
                    # probe). Only a served response (2xx/3xx) is used.
                    if 200 <= code < 400:
                        ctype = hdrs.get("content-type", "application/json")
                        if "json" in ctype:
                            try:
                                parsed = json.loads(rbody.decode("utf-8"))
                                # The vendored runtime is the canonical
                                # Qubit-compatible reader, but its payloads can
                                # carry credential material (env
                                # ``redacted_value``, config ``secrets``,
                                # oauth ``token_preview``). Redact at the served
                                # boundary so the populated page never leaks a
                                # secret, then rebrand free-text product names.
                                if api_path.rstrip("/") == "/api/config":
                                    # Reflect confirm-gated dashboard config
                                    # overrides on the served runtime record so
                                    # the Settings save round-trips.
                                    try:
                                        from . import qubit_compat as _HC
                                        parsed = _HC._merge_config_overrides(self.app.orch.cfg, parsed)
                                    except Exception:
                                        pass
                                    # Serve Qubit-owned keys the fork payload
                                    # omits (e.g. `voice.input_engine`) from the
                                    # canonical defaults, so the Settings form
                                    # and the voice UI see the real setting on
                                    # the default proxy-first runtime.
                                    parsed = _fill_config_defaults(parsed)
                                # B-03: redact AFTER the override merge, so a
                                # persisted secret leaf can never be re-served
                                # unredacted by the merge.
                                redact = _redact_settings_response if settings_read else _redact_served
                                parsed = redact(parsed)
                                parsed = _rebrand_proxied_json(parsed)
                                if editable_schema:
                                    from . import settings_fields

                                    parsed = settings_fields.editable_schema(parsed)
                                if draft is not None and isinstance(parsed, dict):
                                    parsed = config_approval.draft_response(parsed, draft)
                                rbody = json.dumps(parsed).encode()
                            except (ValueError, UnicodeDecodeError):
                                pass
                        self._send(code, rbody, ctype)
                        return
                    log_event("webui.qubit_backend.degraded",
                              path=api_path[:120], status=code)
            except Exception as exc:
                log_event("webui.qubit_backend.fallback",
                          path=api_path[:120], error=str(exc)[:160])
        # Cutover stage 3 (docs/archive/2026-09-21/QUBIT_HERMES_CUTOVER_MIGRATION.md): when
        # `webui.hermes_writes` is on, a mutating request that the operator has
        # explicitly allowlisted runs the Qubit policy middleware first (e-stop
        # + typed compat gate + audit) and only then executes in the fork. The
        # allowlist is empty by default, so writes fall through to the Qubit
        # compat path unchanged -- a reversible, fail-closed stage.
        if method in ("POST", "PUT", "PATCH", "DELETE") and \
                self._qubit_writes_enabled():
            try:
                from . import qubit_asgi as HA
                allowed, refusal = HA.write_policy(
                    self.app.orch.cfg, method, api_path)
                if refusal is not None:
                    self._json(refusal[1], refusal[0])
                    return
                if allowed and HA.safe_write_to_proxy(method, api_path):
                    payload = json.dumps(body).encode("utf-8")
                    code, hdrs, rbody = HA.call(
                        method, api_path, query=query,
                        headers={"accept": "application/json",
                                 "content-type": "application/json"},
                        body=payload)
                    if 200 <= code < 400:
                        log_event("webui.hermes_writes.proxied",
                                  path=api_path[:120], status=code)
                        ctype = hdrs.get("content-type", "application/json")
                        self._send(code, rbody, ctype)
                        return
                    log_event("webui.hermes_writes.degraded",
                              path=api_path[:120], status=code)
            except Exception as exc:
                log_event("webui.hermes_writes.fallback",
                          error=str(exc)[:160])
        try:
            from . import qubit_compat as HC
            code, out = HC.dispatch(self.app.orch.cfg, method, api_path,
                                    query, body,
                                    context=self._webapp_request_context())
        except Exception as exc:
            self._json({"ok": False, "code": "EXECUTOR_ERROR",
                        "detail": redact_obj(str(exc))[:200]}, 500)
            return
        out = correct_mcp_test_verdict(method, api_path, code, out)
        if editable_schema and code == 200:
            from . import settings_fields

            out = settings_fields.editable_schema(out)
        self._json(out, code, settings=settings_read, config_draft=draft,
                   redact=not HC.cloud_token_response_ok(method, api_path, code))

    def _qubit_backend_enabled(self) -> bool:
        """Cutover flag: serve safe dashboard reads from the vendored Qubit
        backend. Stage 2 default is on: the vendored runtime is the runtime
        authority for safe reads. Set ``webui.qubit_backend: false`` (or
        revert the Stage 2 commit) to fall back to the compatibility layer."""
        try:
            return bool(self.app.orch.cfg.get("webui", "qubit_backend",
                                              default=True))
        except Exception:
            return True

    def _qubit_writes_enabled(self) -> bool:
        """Cutover stage 3 flag: run the Qubit write-policy middleware before
        an allowlisted mutation executes in the fork. Default off (writes take
        the Qubit compat path); set ``webui.hermes_writes: true`` to enable the
        middleware for routes the operator has added to
        ``qubit_asgi.WRITE_PROXY_ALLOWLIST``."""
        try:
            return bool(self.app.orch.cfg.get("webui", "hermes_writes",
                                              default=False))
        except Exception:
            return False

    # -- public read-only session share ----------------------------------
    def _public_share(self, path: str) -> None:
        """GET /share/<share_id>?token=... — public, token-scoped read-only
        session transcript share.

        Authentication is the share token in the query string, NEVER the
        dashboard token. Unknown/expired/revoked/bad tokens fail closed with
        a typed code; one share can never read another session.
        """
        raw = path
        target = raw.split("?", 1)[0]
        query: Dict[str, str] = {}
        if "?" in raw:
            import urllib.parse as _up
            query = dict(_up.parse_qsl(raw.split("?", 1)[1],
                                       keep_blank_values=True))
        try:
            from . import qubit_compat as HC
            code, out = HC.dispatch(self.app.orch.cfg, "GET", target,
                                    query, {})
        except Exception as exc:
            self._json({"ok": False, "code": "EXECUTOR_ERROR",
                        "detail": redact_obj(str(exc))[:200]}, 500)
            return
        self._json(out, code)

    # -- signed inbound webhook ingress ----------------------------------
    def _webhook_ingress(self, path: str) -> None:
        """POST /hooks/<sub_id>.

        Authenticated by HMAC signature over the subscription's configured
        ``env:``/``file:`` secret — NOT by the dashboard session token. An
        unsigned or unknown request fails closed with a typed code. The body
        is read bounded; secret values never leave the vault or appear in
        receipts.
        """
        from . import webhooks as WH

        prefix = "/hooks/"
        sub_id = path[len(prefix):].strip("/")
        if not sub_id or "/" in sub_id:
            self._json({"state": "failed", "code": WH.BAD_INPUT_CODE,
                        "detail": "subscription id required"}, 400)
            return
        try:
            length = int(self.headers.get("Content-Length", 0) or 0)
        except (TypeError, ValueError):
            length = 0
        if length < 0:
            length = 0
        if length > WH.MAX_BODY_BYTES:
            self._json({"state": "failed", "code": WH.TOO_LARGE_CODE,
                        "detail": f"body exceeds {WH.MAX_BODY_BYTES} byte cap"},
                       413)
            return
        body = self.rfile.read(length) if length else b""
        try:
            out = WH.ingest(self.app.orch.cfg, sub_id, body, self.headers)
            self._json(out, 200)
        except WH.WebhookError as exc:
            status = {
                WH.NOT_FOUND_CODE: 404,
                WH.BAD_SIGNATURE_CODE: 401,
                WH.AUTH_CODE: 401,
                WH.STALE_CODE: 401,
                WH.REPLAY_CODE: 409,
                WH.TOO_LARGE_CODE: 413,
                WH.BAD_INPUT_CODE: 400,
                WH.CORRUPT_CODE: 500,
            }.get(exc.code, 400)
            self._json({"state": "failed", "code": exc.code,
                        "detail": redact_obj(exc.detail)[:200]}, status)

    def _first_header(self, names):
        for name in names:
            try:
                value = self.headers.get(name)
            except Exception:
                value = None
            if value:
                return value
        return ""

    def _channel_ingress(self, path: str) -> None:
        """Verify signed channel requests and dispatch Qubit delivery envelopes."""
        from . import channels_inbound as CI
        from .communications import ingress as IG

        prefix = "/channels/"
        channel_id = path[len(prefix):].strip("/")
        if not channel_id or "/" in channel_id:
            self._json({"state": "failed", "code": CI.BAD_INPUT_CODE,
                        "detail": "channel id required"}, 400)
            return
        try:
            length = int(self.headers.get("Content-Length", 0) or 0)
        except (TypeError, ValueError):
            length = 0
        if length < 0:
            length = 0
        if length > CI.MAX_BODY_BYTES:
            self._json({"state": "failed", "code": CI.TOO_LARGE_CODE,
                        "detail": f"body exceeds {CI.MAX_BODY_BYTES} byte cap"},
                       413)
            return
        body = self.rfile.read(length) if length else b""
        signature = self._first_header(CI.SIGNATURE_HEADERS)
        timestamp = self._first_header(CI.TIMESTAMP_HEADERS)
        try:
            cfg = self.app.orch.cfg
            envelope = IG.channel_http_envelope(body, channel_id)
            if envelope is None:
                out = CI.receive(
                    cfg, channel=channel_id, payload=body,
                    signature=signature, timestamp=timestamp or None,
                    delivery_id=self._first_header(CI.DELIVERY_HEADERS),
                    sender=self.headers.get("X-Qubit-Sender", "") or "",
                    event=self.headers.get("X-Qubit-Event", "") or "message")
            else:
                out = IG.ChannelListener(cfg).deliver(
                    channel=channel_id, payload=body, signature=signature,
                    timestamp=timestamp or None, source="channel-http", **envelope)
            self._json(out, 200)
        except (CI.ChannelError, IG.IngressError) as exc:
            status = {
                CI.UNKNOWN_CODE: 404,
                CI.NOT_FOUND_CODE: 404,
                CI.BAD_SIGNATURE_CODE: 401,
                CI.STALE_CODE: 401,
                CI.NO_CREDENTIAL_CODE: 401,
                CI.REPLAY_CODE: 409,
                CI.ESTOP_CODE: 409,
                CI.UNAVAILABLE_CODE: 409,
                CI.TOO_LARGE_CODE: 413,
                CI.BAD_INPUT_CODE: 400,
                CI.EVENT_REFUSED_CODE: 400,
                CI.CORRUPT_CODE: 500,
                IG.DM_DENIED_CODE: 403,
                IG.NO_POLICY_CODE: 403,
                IG.ESTOP_CODE: 409,
                IG.TOO_LARGE_CODE: 413,
                IG.RECEIPT_UNAVAILABLE_CODE: 503,
            }.get(exc.code, 400)
            self._json({"state": "failed", "code": exc.code,
                        "detail": redact_obj(exc.detail)[:200]}, status)

    def _maybe_pty_upgrade(self) -> bool:
        """Serve the one WebSocket upgrade Qubit owns: ``/agent/api/pty``.

        Returns True when the request was a PTY upgrade and was handled (either
        accepted or rejected with a typed HTTP status). Returns False for every
        other path / non-upgrade request so normal HTTP routing and the
        single-event-path WS refusal stay authoritative. No second listener.
        """
        if self.headers.get("Upgrade", "").strip().lower() != "websocket":
            return False
        api_path = self.path.split("?")[0]
        if api_path.startswith("/agent"):
            api_path = api_path[len("/agent"):]
        if api_path.rstrip("/") != "/api/pty":
            return False
        from . import pty_ws as P
        q = query_params(self.path)

        def _int(name: str, default: int) -> int:
            try:
                return max(1, min(int(q.get(name, "")), 1000))
            except Exception:
                return default

        self.app.pty_ws.serve(
            self, ticket_value=q.get("ticket", ""),
            cols=_int("cols", 80), rows=_int("rows", 24),
            resume=q.get("resume", ""), profile=q.get("profile", ""),
            origin_ok=P.origin_allowed(self, self.app.allowed_origins),
            peer_ok=P.peer_allowed(self),
            workspace_cwd=_workspace_cwd(q.get("cwd", "")),
            attach=q.get("attach", ""),
            # Forced-fresh intent (New chat / "Start new session"). The vendored
            # reference sends `fresh=1` and turns it into resume=None + an
            # unlink of the channel's active-session file so a fresh press can
            # never re-adopt a detached terminal (chat_ws.py:465-475). Accept
            # the same truthy spellings.
            fresh=str(q.get("fresh", "")).strip().lower() in
            {"1", "true", "yes", "on"})
        return True

    def _maybe_stt_upgrade(self) -> bool:
        """Serve the streaming-STT WebSocket: ``/agent/api/audio/stt/ws``.

        One more upgrade path on the existing listener, sharing the same
        single-use ticket authority (scope ``stt``) and origin/peer/e-stop
        checks as the PTY and RPC sockets. No second listener, no second
        speech backend. Returns True when handled (accepted or typed-rejected).
        """
        if self.headers.get("Upgrade", "").strip().lower() != "websocket":
            return False
        api_path = self.path.split("?")[0]
        if api_path.startswith("/agent"):
            api_path = api_path[len("/agent"):]
        if api_path.rstrip("/") != "/api/audio/stt/ws":
            return False
        # Honour the canonical switch: when streaming STT is turned off, the
        # socket is not served (the legacy whole-utterance transcribe route
        # stays available).
        orch = getattr(self.app, "orch", None)
        cfg = getattr(orch, "cfg", None)
        try:
            enabled = cfg.get("voice", "stt_streaming", "enabled",
                              default=True) if cfg is not None else True
        except Exception:
            enabled = True
        if not enabled:
            return False
        from . import pty_ws as P
        q = query_params(self.path)
        self.app.stt_ws.serve(
            self, ticket_value=q.get("ticket", ""),
            origin_ok=P.origin_allowed(self, self.app.allowed_origins),
            peer_ok=P.peer_allowed(self))
        return True

    def _maybe_events_upgrade(self) -> bool:
        """Serve the dashboard events WebSocket: ``/agent/api/events``.

        Upstream parity: hermes-agent serves ``/api/events`` as a WebSocket
        (``hermes_cli/web_routers/chat_ws.py``) and the React sidebar's
        ``eventsFeedClient.ts`` dials exactly that URL. Refusing it left the
        sidebar retrying forever (the "events feed disconnected — reconnecting
        in 30s" loop).

        Auth follows upstream's ``_ws_auth_reason``: a browser cannot set a
        header on a WS upgrade, so the credential rides the query string. A
        ``?ticket=`` is consumed when present; otherwise a ``?token=`` is
        accepted **only** on a loopback peer and only when it matches the
        listener's session token (constant-time). ``token_ok`` cannot be used
        here — it rejects every query token by design (Packet 1B, the REST
        rule), which is exactly why this socket never connected. Overwriting
        that rule for REST is not in scope; the WS leg gets upstream's own
        contract. Returns True when handled.
        """
        if self.headers.get("Upgrade", "").strip().lower() != "websocket":
            return False
        api_path = self.path.split("?")[0]
        if api_path.startswith("/agent"):
            api_path = api_path[len("/agent"):]
        if api_path.rstrip("/") != "/api/events":
            return False
        q = query_params(self.path)
        from . import pty_ws as P
        peer_ok = P.peer_allowed(self)
        self.app.events_ws.serve(
            self, ticket_value=q.get("ticket", ""),
            origin_ok=P.origin_allowed(self, self.app.allowed_origins),
            peer_ok=peer_ok,
            token_ok=self._events_query_token_ok(q, peer_ok=peer_ok))
        return True

    def _events_query_token_ok(self, q: Dict[str, str], *,
                               peer_ok: bool) -> bool:
        """Loopback ``?token=`` acceptance for the events WS (upstream parity).

        Accepted only when the peer is loopback AND the presented token
        equals the listener's own session token. A listener with no configured
        token (``api_token`` empty) is the loopback-open case: peer already
        proves local, so no token is required. Comparison is constant-time.
        """
        if not peer_ok:
            return False
        configured = str(getattr(self.app, "api_token", "") or "")
        presented = str(q.get("token", "") or "")
        if not configured:
            return True
        if not presented:
            return False
        try:
            import hmac
            return hmac.compare_digest(presented, configured)
        except Exception:  # noqa: BLE001 - fail closed on any comparison error
            return False

    def _maybe_gateway_rpc_upgrade(self) -> bool:
        """Serve the Qubit-dialect RPC WebSocket: ``/agent/api/gateway/ws``.

        Owner decision 2026-09-18 (D2): the RPC/WS capability runs on the
        existing single listener, sharing the one ticket authority and the
        origin/peer/e-stop checks. Returns True when handled (accepted or
        typed-rejected); False for any other path so normal routing and the
        single-event-path WS refusal stay authoritative.
        """
        if self.headers.get("Upgrade", "").strip().lower() != "websocket":
            return False
        api_path = self.path.split("?")[0]
        if api_path.startswith("/agent"):
            api_path = api_path[len("/agent"):]
        if api_path.rstrip("/") != "/api/gateway/ws":
            return False
        from . import pty_ws as P
        q = query_params(self.path)
        self.app.rpc_ws.serve(
            self, ticket_value=q.get("ticket", ""),
            origin_ok=P.origin_allowed(self, self.app.allowed_origins),
            peer_ok=P.peer_allowed(self))
        return True

    def _refuse_qubit_ws(self) -> bool:
        """Typed HTTP 426 refusal for a Qubit WebSocket upgrade (audit §1D).

        Returns True when the request was an ``Upgrade: websocket`` for a
        gated Qubit path and the typed envelope was written. No WS server is
        started; the connection is closed cleanly. Auth is intentionally not
        consulted: browser WebSocket clients cannot attach the session-token
        header, and a policy refusal is not secret — requiring auth would
        replace the typed answer with a bare 401.
        """
        if self.headers.get("Upgrade", "").strip().lower() != "websocket":
            return False
        api_path = self.path.split("?")[0]
        if api_path.startswith("/agent"):
            api_path = api_path[len("/agent"):]
        if len(api_path) > 1:
            api_path = api_path.rstrip("/")
        code = QUBIT_WS_GATE_CODES.get(api_path)
        if not code:
            return False
        detail = QUBIT_WS_GATE_DETAIL.get(code, "")
        counterpart = QUBIT_WS_GATE_COUNTERPART.get(code, "")
        # One policy source: reuse the GATED row's detail/counterpart when the
        # same GET path already carries this code (pty/console/ws).
        try:
            from . import qubit_compat as HC
            route, _ = HC.match("GET", api_path)
            if route and route.get("disposition") == "gated":
                gate = route.get("gate") or {}
                if gate.get("code") == code:
                    detail = gate.get("detail") or detail
                    counterpart = gate.get("counterpart") or counterpart
        except Exception:
            pass
        self.close_connection = True
        self._json({"ok": False, "state": "UNAVAILABLE", "code": code,
                    "detail": detail, "owner": QUBIT_WS_OWNER,
                    "rollback": QUBIT_WS_ROLLBACK, "ws": "single-sse",
                    "qubit_counterpart": counterpart}, 426)
        # Route through the handler's log hook (no-op here by design) and the
        # audit journal. Only the path + code — never headers or query tokens.
        self.log_message("qubit websocket refused: %s code=%s", api_path, code)
        log_event("webui.hermes.ws_refused", path=api_path, code=code,
                  state="UNAVAILABLE")
        return True

    def _serve_workbench_ui(self, method: str) -> bool:
        """Serve the ported workbench UI (``/wb/*``). True when this handled it.

        Two surfaces under one prefix, mirroring how the office app is served:

        * ``/wb/api/<sub>`` — the shim. Rewritten to the compat authority's
          ``h_wb_gateway``, which routes each sub-path to the shim module; the
          same session token and the same auth gate as every other API call.
        * ``/wb/<file>`` — one file from the ported static tree, confined to
          ``voicebridge/workbench_ui/static`` by ``serve_asset``'s own
          ``resolve()``. ``/wb`` and ``/wb/`` serve the app's index.

        Declared here rather than inline in ``do_GET`` so ``do_POST`` can share
        the API half without duplicating the parse.
        """
        path = self.path.split("?")[0]
        # Two prefixes, one surface: /qubit-workbench is the page the sidebar
        # links to, /wb is the short alias upstream's own JS assumes. Both serve
        # the same tree and the same shim, so a link from either works.
        mount = next((m for m in (WORKBENCH_MOUNT, "/wb")
                      if path == m or path.startswith(m + "/")), "")
        if not mount:
            return False
        from . import workbench_ui_routes as R

        app = getattr(self.server, "app", None)
        token = str(getattr(app, "api_token", "") or "")
        if path.startswith(mount + "/api/"):
            from urllib.parse import parse_qs, urlsplit

            sub = path[len(mount) + len("/api/"):].strip("/")
            query = {k: v[0] for k, v in parse_qs(
                urlsplit(self.path).query, keep_blank_values=True).items()}
            if sub in R.CHECKPOINT_ROUTES and not self._qubit_token_ok():
                self._json({"ok": False, "code": "AUTH_REQUIRED"}, 401)
                return True
            if query.get("profile"):
                from .workbench_ui.workspace_family import PROFILE_ROUTES

                if (sub in PROFILE_ROUTES or sub in {"session", "sessions", "sessions/search"}) \
                        and not self._qubit_token_ok():
                    self._json({"ok": False, "code": "AUTH_REQUIRED"}, 401)
                    return True
            body: Dict[str, Any] = {}
            if method != "GET":
                try:
                    length = int(self.headers.get("Content-Length", 0) or 0)
                except ValueError:
                    length = 0
                if length:
                    try:
                        parsed = json.loads(
                            self.rfile.read(length).decode("utf-8", "replace")
                            or "{}")
                    except ValueError:
                        parsed = {}
                    body = parsed if isinstance(parsed, dict) else {}
            # The config lives on the orchestrator, exactly as every other compat
            # handler reads it. `wb_cfg` was never set on the server object, so
            # every handler that needed a real config (the approval journal, the
            # cron store, the session store) was handed None and answered a 503
            # with "AttributeError: 'NoneType' object has no attribute
            # 'state_dir'". The live probe caught it on /api/approval/pending.
            _orch = getattr(getattr(self, "app", None), "orch", None)
            cfg = (getattr(self.server, "wb_cfg", None)
                   or (getattr(_orch, "cfg", None) if _orch is not None else None))
            if (R.stream_kind(sub) and cfg is not None
                    and str(query.get("probe") or "") not in ("1", "true", "yes")):
                R.stream_sse(self, sub, cfg, query)
                return True
            # ``/api/file/raw`` is a BYTES route: the browser assigns it to an
            # ``<img>``/``<iframe>``/download anchor (``workspace.js:291``), so
            # it needs a body + content type, not a ``(status, json)`` tuple.
            # Claimed here, before the JSON dispatcher, exactly like the SSE
            # routes above.
            raw = R.raw_handler(sub)
            if raw is not None:
                raw(self, cfg, query)
                return True
            # The git/worktree families run ``git``. This listener serves
            # several threads, but an endpoint that blocks is still wrong on
            # one: it holds a thread for the whole command, and the same
            # handlers are reachable from an event-loop context. Handing the
            # blocking families to a worker is the vendored dashboard's own
            # pattern (``qubit_cli/web_routers/git.py::_git_op`` uses
            # ``run_in_executor`` for exactly this).
            run = R.h_wb_gateway
            if R.is_blocking(sub):
                from concurrent.futures import ThreadPoolExecutor

                with ThreadPoolExecutor(max_workers=1,
                                        thread_name_prefix="wb-git") as pool:
                    status, payload = pool.submit(
                        run, cfg, query, body,
                        {"sub": sub, "method": method}).result()
            else:
                status, payload = run(
                    cfg, query, body, {"sub": sub, "method": method})
            self._json(payload, status)
            return True
        R.serve_asset(self, "/" if path == mount else path[len(mount):],
                      token=token, base_path=mount)
        return True

    # -- routes ----------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        if self._maybe_pty_upgrade():
            return
        if self._maybe_stt_upgrade():
            return
        if self._maybe_events_upgrade():
            return
        if self._maybe_gateway_rpc_upgrade():
            return
        if self._refuse_qubit_ws():
            return
        path, separator, query = self.path.partition("?")
        if path.rstrip("/") in ("/webapp/launch", "/webapp/window"):
            self._serve_webapp_handoff_page(path)
            return
        if path.rstrip("/") == "/webapp/window-session":
            self._json({"ok": False, "state": "UNAVAILABLE",
                        "code": "METHOD_NOT_ALLOWED",
                        "detail": "POST /webapp/window-session only"}, 405)
            return
        if path.startswith("/api/office/v1/"):
            self._serve_office_bridge("GET", path, query)
            return
        if path.rstrip("/") == "/api/office/launcher":
            from .office_launcher import launcher

            self._json(launcher(self.app.orch.cfg))
            return
        # The ported workbench (upstream's own HTML/CSS/JS) is what
        # /qubit-workbench now serves, and /wb stays as its short alias. The
        # static tree wins over the React page it replaced: the React route and
        # its sidebar entry point here, so there is ONE workbench and this is it.
        if path.rstrip("/") in ("/api/health", f"{WORKBENCH_MOUNT}/health", "/wb/health"):
            # Workbench probes health relative to its mount.
            path = "/api/health"
        elif self._serve_workbench_ui("GET"):
            return
        if path.rstrip("/") in ("", "/index.html"):
            # Ruling 3 → Option A: the root lands on the Qubit chat workspace.
            self._redirect("/chat" + separator + query)
            return
        if path == "/hermes" or path.startswith("/hermes/"):
            # The upstream mount is gone: no route at all, no redirect. A
            # remaining public /hermes/... route is a gate failure.
            self._send(404, b"not found")
            return
        if path.startswith("/agent/"):
            # Qubit-owned SPA API prefix -> native compat dispatch
            # (``/agent/api/<x>`` is rewritten to ``/api/<x>``).
            self._qubit_api("GET")
            return
        if path.rstrip("/") in ("/api/ui-preferences",
                                "/api/webapp-access/status",
                                "/api/host-terminal"):
            # Reference-literal reads on the classic API prefix. The same
            # compat authority serves the SPA's ``/agent/api`` alias.
            self._qubit_api("GET")
            return
        # Built dashboard assets are served from Qubit-owned root paths.
        if is_dashboard_asset_path(path):
            self._serve_qubit_static(path)
            return
        # Root-level files of the built dashboard. These do not sit under one of
        # the asset prefixes above, so without this branch /build-info.json and
        # /favicon.svg fell through to the SPA shell and were answered with the
        # dashboard HTML — a JSON consumer got HTML with a 200. build-info.json
        # is exactly what the stale-bundle check reads
        # (tests/test_qbpv2_agent3_branding.py compares served bytes to disk).
        # Serving is confined to files that really exist in the dist root, so a
        # unknown root path still reaches the shell for SPA routing.
        if path.count("/") == 1 and path != "/":
            _dist = self._qubit_dist()
            if (Path(_dist) / path.lstrip("/")).is_file():
                self._serve_qubit_static(path)
                return
        if path.startswith("/dashboard-plugins/"):
            self._serve_qubit_plugin(path[len("/dashboard-plugins/"):])
            return
        # A plugin's own bundled APPLICATION (an HTML page plus its chunks and
        # assets), as opposed to a single script asset. `/dashboard-plugins/`
        # cannot serve one: it caps at 3 path segments and allows only
        # .js/.json/.css, so an app with `bundle/*.js`, `assets/*.png` and an
        # index.html has no way through it.
        #
        # The BARE `/plugin-apps` (no trailing slash) is matched explicitly and
        # refused. `_serve_plugin_app` always needs at least a plugin segment:
        # `/plugin-apps` alone has none, so it can never name a real app — and
        # without this branch the request fell through every `/plugin-apps/`
        # check and was answered by the SPA SHELL, which made the bare prefix a
        # public alias of the dashboard rather than a not-found. Refusing it
        # keeps the route's meaning exact: only `/plugin-apps/<plugin>/...`
        # resolves, and the shell has exactly one URL.
        if path == "/plugin-apps" or path.startswith("/plugin-apps?"):
            self._send(404, b"not found")
            return
        if path.startswith("/plugin-apps/"):
            # Pass the RAW path: its query carries `?theme=` to the office app
            # document. `_serve_plugin_app` still strips the query before
            # resolving the static file, so path confinement is unchanged.
            self._serve_plugin_app(self.path[len("/plugin-apps/"):])
            return
        # A Vite preload helper in the vendored Habblaud client can turn a
        # correctly-origin-qualified path into `/http://<host>/plugin-apps/...`
        # when its URL resolver double-resolves an absolute string. Confine this
        # compatibility alias to that exact same-host plugin-app prefix; never
        # serve arbitrary path-embedded URLs or rewrite other API paths.
        app_path = f"/http://{self.headers.get('Host', '')}/plugin-apps/"
        if path.startswith(app_path):
            # Raw path again, so the office `?theme=` survives to the document.
            self._serve_plugin_app(self.path[len(app_path):])
            return
        # The office client's live feed. `/api/stream` is what the vendored app
        # asks for; Qubit's own API lives under `/agent/api/`, so this one path
        # is served directly rather than through the compat dispatch (which
        # returns JSON bodies, not a stream). `/api/snapshot` is the one-shot
        # JSON form of the same translation, NOT a second stream.
        if path == "/api/stream":
            self._serve_office_stream()
            return
        if path == "/api/snapshot":
            self._serve_office_snapshot()
            return
        # Runtime image may be a packaged wheel with its own _data tree; expose
        # these source checkout-only read routes only when the implementation
        # is actually present in the loaded handler process.
        if path.split("?")[0] == "/api/access":
            self._serve_office_access()
            return
        if (self.command == "GET" and path.startswith("/api/agents/")):
            # The client's agent read (the drawer/transcript). Served by the
            # office-client front door, which maps it onto the compat family's
            # ``agents/<id>`` row — the SAME office store the bridge path reads,
            # so the two never disagree. An unknown id is a typed answer, never
            # a bare 404. This replaces the old direct ``_serve_office_agent``
            # call, which required a session header the tokenless iframe cannot
            # send and so answered the live drawer with a 401.
            self._serve_office_client_api("GET")
            return
        # The vendored office client's remaining LITERAL ``/api/*`` reads:
        # ``/api/sessions/recent``, ``/api/timeline/days``, ``/api/stats/days``,
        # ``/api/spawn/folders``, ``/api/dictation``, ``/api/deliveries``, ...
        # The full app asks for the upstream dialect verbatim (its fetch is the
        # browser's native fetch — the host's rewrite bridge is discarded by the
        # iframe navigation), so these used to fall through to a bare 404. The
        # front door maps each onto the Qubit office compat family and answers a
        # TYPED refusal for anything unbound. It never shadows a Qubit-owned API
        # path: those live under ``/agent/`` and the office/stream/access reads
        # above. Capability is read-only (GET); mutations go through ``do_POST``.
        if self.command == "GET" and self._is_office_client_path(path):
            self._serve_office_client_api("GET")
            return
        # Root-level icon files are served from the built dashboard rather than
        # through the SPA fallback. This was previously hardcoded to
        # ``/favicon.ico`` only, so any additional icon (an SVG, an
        # apple-touch-icon) silently received the HTML shell: the browser never
        # loaded it, fell back to the .ico, and the tab kept showing the stale
        # icon. Serving every root icon by extension keeps that from recurring.
        _root_icon = path.strip("/")
        if (
            "/" not in _root_icon
            and _root_icon.startswith(("favicon", "apple-touch-icon"))
            and _root_icon.rsplit(".", 1)[-1].lower() in ("ico", "svg", "png")
        ):
            self._serve_qubit_static(_root_icon)
            return
        # Every canonical public dashboard route renders the root-served SPA
        # shell; Qubit family aliases redirect to their real Qubit route. No
        # redirect into an upstream-named prefix, ever.
        _alias = qubit_alias_target(path)
        if _alias is not None:
            normalized = _normalize_route(path)
            # Strip the legacy suffix only for registered page links. A deep
            # link can legitimately contain a session ID ending in ".html".
            legacy_html = path.rstrip("/").endswith(".html") and normalized in QUBIT_ROUTE_ALIASES
            if _alias != normalized or legacy_html:
                self._redirect(_alias + separator + query)
            else:
                self._serve_qubit_index()
            return
        if path == "/classic/" or path == "/classic/index.html":
            fp = self._frontend_file("index.html")
            if fp is not None:
                self._file(fp, "text/html; charset=utf-8")
            elif self.app._use_frontend_dir:
                self._send(404, b"index not found")
            else:
                self._html(CHAT_PAGE)
        elif path.startswith("/classic/"):
            # Explicit legacy fallback: /classic/<page> serves the old
            # static page of that name. Nothing links here.
            _name = path[len("/classic/"):].strip("/")
            if not _name.endswith(".html"):
                _name += ".html"
            fp = self._frontend_file(_name)
            if fp is not None:
                self._file(fp, "text/html; charset=utf-8")
            else:
                self._send(404, b"classic page not found")
        elif path.rstrip("/") in ("/token-setup", "/token-setup.html"):
            # No-auth BY DESIGN: storing a token grants nothing by itself; the
            # API still rejects every request lacking the correct header.
            fp = self._frontend_file("token-setup.html")
            if fp is not None:
                self._file(fp, "text/html; charset=utf-8")
            else:
                self._send(404, b"token-setup page not found")
        elif path == "/approvals" or path == "/approvals.html":
            fp = self._frontend_file("approvals.html")
            if fp is not None:
                self._file(fp, "text/html; charset=utf-8")
            else:
                self._send(404, b"approvals page not found")
        elif path == "/reports" or path == "/reports.html":
            fp = self._frontend_file("reports.html")
            if fp is not None:
                self._file(fp, "text/html; charset=utf-8")
            else:
                self._send(404, b"reports page not found")
        elif path == "/settings" or path == "/settings.html":
            # Packet 7D/8E: beginner/advanced control center (every control
            # calls a real /api/* endpoint; no frontend-only state).
            fp = self._frontend_file("settings.html")
            if fp is not None:
                self._file(fp, "text/html; charset=utf-8")
            else:
                self._send(404, b"settings page not found")
        elif path == "/setup" or path == "/setup.html":
            # Packet 8T: one-click setup + health page (every control calls
            # a real /api/setup/* endpoint; no frontend-only state).
            fp = self._frontend_file("setup.html")
            if fp is not None:
                self._file(fp, "text/html; charset=utf-8")
            else:
                self._send(404, b"setup page not found")
        elif path == "/docs" or path == "/docs.html":
            fp = self._frontend_file("docs.html")
            if fp is not None:
                self._file(fp, "text/html; charset=utf-8")
            else:
                self._send(404, b"docs page not found")
        elif path == "/api/docs" or path.startswith("/api/docs/"):
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            doc_id = path[len("/api/docs"):].strip("/")
            if not doc_id:
                self._json(user_docs_index())
                return
            try:
                self._json(user_doc(doc_id))
            except KeyError:
                self._send(404, b"unknown doc")
            except FileNotFoundError:
                self._json({"state": "UNAVAILABLE", "code": "DOCS_NOT_SHIPPED",
                            "detail": "user guide is not in this install; "
                                      "see the repository docs/"},
                           503)
        elif path == "/api/health":
            # Unauthenticated liveness (same public contract as the reference
            # dashboard). The payload carries no secrets; the compat handler is
            # the single health authority shared with /agent/api/health.
            from . import qubit_compat as _HC
            code, out = _HC.h_health(self.app.orch.cfg,
                                     query_params(self.path), {}, {})
            self._json(out, code)
        elif path == "/api/media/proxy":
            # The reference dashboard calls the literal `/api/media/proxy`;
            # the SPA reaches the same handler through `/agent/api`. Auth is
            # the Qubit session token (or X-Api-Token), never a query token.
            # The handler itself is an allowlisted, per-hop-SSRF-checked,
            # size-capped image fetch — not an open proxy.
            if not self._qubit_token_ok():
                self._send(401, b"unauthorized")
                return
            from . import qubit_compat as _HC
            code, out = _HC.h_media_proxy(self.app.orch.cfg,
                                          query_params(self.path), {}, {})
            self._json(out, code)
        elif path == "/api/model/moa":
            # Reference-literal MoA read; the SPA reaches the same handler
            # through `/agent/api/model/moa`. Same session/token gate as the
            # other dashboard API reads.
            if not self._qubit_token_ok():
                self._send(401, b"unauthorized")
                return
            from . import qubit_compat as _HC
            code, out = _HC.h_model_moa(self.app.orch.cfg,
                                        query_params(self.path), {}, {})
            self._json(out, code)
        elif path == "/api/status" and self._office_client_read_ok():
            # The vendored office client asks for its own status document at
            # this literal path. Only a request carrying the office nonce
            # (loopback + same-origin + own-app Referer) is routed here; every
            # other caller keeps the classic bridge-status contract below.
            self._serve_office_client_api("GET")
        elif path == "/api/status":
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            # B-01R: the classic ``/api/status`` is the native Qubit runtime
            # contract (``bridge``/``route``/``busy``/``web_active``/
            # ``uptime_s``/``awaiting_input``/``tts``) that terminal status and
            # health, the CLI, and the classic dashboard poll. The
            # Qubit-compatible status document lives on the SPA prefix
            # (``/agent/api/status`` -> ``qubit_compat.h_status`` / fork
            # proxy), so both contracts coexist under one authority each.
            self._json(self.app.status())
        elif path == "/api/runtime":
            # Backend-authoritative runtime inventory (product, agent
            # runtime, voice, broker latch, approvals, adapters,
            # providers). Read-only; typed states.
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            from .runtime_inventory import runtime_inventory
            self._json(runtime_inventory(self.app.orch.cfg))
        elif path == "/api/activity":
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            limit = int(self.path.split("limit=")[1].split("&")[0]) if "limit=" in self.path else 100
            # ?since=<unix ts> -> only items newer than the client's watermark
            # (delta polling); ETag/If-None-Match short-circuits unchanged polls.
            since = 0.0
            if "since=" in self.path:
                try:
                    since = float(self.path.split("since=")[1].split("&")[0])
                except Exception:
                    since = 0.0
            items = self.app.feed.recent(min(limit, 300), since=since)
            etag = 'W/"%d-%d"' % (len(items),
                                  int(float(items[0].get("ts") or 0) * 1000)
                                  if items else 0)
            inm = self.headers.get("If-None-Match", "")
            try:
                if inm == etag:
                    self.send_response(304)
                    self.send_header("ETag", etag)
                    for k, v in cors_headers_for(self.app.allowed_origins,
                        self.headers.get("Origin", "")):
                        self.send_header(k, v)
                    self.end_headers()
                    return
                body = json.dumps({"items": items}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("ETag", etag)
                for k, v in cors_headers_for(self.app.allowed_origins,
                    self.headers.get("Origin", "")):
                    self.send_header(k, v)
                self.end_headers()
                if not getattr(self, "_head_only", False):
                    self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
        elif path == "/api/events/stream":
            # Packet 2B: typed event stream over the EXISTING server. Replay
            # from the durable journal via Last-Event-ID header or ?last_seq=
            # (id is not a secret; query-string TOKENS stay forbidden).
            # This is an SPA route: the dashboard SPA authenticates with its
            # canonical ``X-Qubit-Session-Token`` header (see
            # frontend/qubit-web/src/lib/events-sse.ts), the same identity
            # every ``/agent/api/*`` route accepts. Gate with ``_qubit_token_ok``
            # (SPA header, legacy ``X-Hermes-Session-Token``, and the raw
            # ``X-Api-Token`` fallback for CLI/voice) — gating on
            # ``_api_token_ok`` alone rejected the SPA's own header with 401,
            # which surfaced as "events feed disconnected — reconnecting…".
            if not self._qubit_token_ok():
                self._send(401, b"unauthorized")
                return
            self._events_stream()

        elif path.startswith("/api/result/"):
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            rid = path.rsplit("/", 1)[-1]
            self._json(self.app.result(rid))
        elif path.startswith("/api/item/"):
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            iid = path.rsplit("/", 1)[-1].split("?")[0]
            item = self.app.item(iid)
            if item is None:
                self._send(404, b"not found")
                return
            self._json(item)
        elif path == "/ops" or path == "/ops.html":
            # Packet 8T-F: operations console — every registry capability
            # plus explicit extras, each calling the same backend as the
            # CLI and voice surfaces. No frontend-only state.
            fp = self._frontend_file("ops.html")
            if fp is not None:
                self._file(fp, "text/html; charset=utf-8")
            else:
                self._send(404, b"ops page not found")
        elif path in ("/sessions", "/projects", "/models", "/skills",
                      "/skills.html", "/tasks", "/tasks.html", "/security",
                      "/security.html", "/devices", "/devices.html",
                      "/messages", "/messages.html", "/memory",
                      "/memory.html", "/system", "/system.html",
                      "/sessions.html", "/projects.html", "/models.html"):
            # Qubit family workspaces: catalog-driven controls over the
            # same /api/ops backend as CLI and voice. No frontend-only
            # state; every control needs a backend receipt to succeed.
            name = path.strip("/").replace(".html", "") + ".html"
            fp = self._frontend_file(name)
            if fp is not None:
                self._file(fp, "text/html; charset=utf-8")
            else:
                self._send(404, b"family page not found")
        elif path == "/api/ops":
            # Packet 8T-F: machine-readable operations catalog (Tier 1
            # voice-registry ops + Tier 2 extras with honest interfaces).
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            try:
                from . import dashboard_ops as OPS
                self._json({"state": "OK", "ops": OPS.catalog()})
            except Exception as exc:
                self._json({"state": "degraded",
                            "detail": redact_obj(str(exc))[:200]}, 500)
        elif path == "/api/approvals":
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            if self.app.approvals is None:
                self._json({"items": []})
                return
            items = [{"id": a.id, "capability": a.capability, "summary": a.summary,
                      "state": a.state, "created_at": a.created_at,
                      "expires_at": a.expires_at}
                     for a in self.app.approvals.pending()]
            self._json({"items": items})
        elif path == "/api/lessons":
            # Packet 6A: learned preferences with stored provenance, plus the
            # review/staged items. Explanations come from the ledger, never
            # invented by the model.
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            led = getattr(getattr(self.app, "orch", None), "learning", None)
            if led is None:
                self._json({"lessons": [], "reviews": []})
                return
            self._json({
                "lessons": led.lessons(),
                "reviews": led.reviews(),
            })
        elif path == "/api/reports" or path.startswith("/api/reports/"):
            # Packet 8C: canonical report bundle index / detail / asset / export.
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            try:
                from .communications.reports import ReportStore, ReportStoreError
                rstore = ReportStore(self.app.orch.cfg.state_dir() / "reports")
                sub = path[len("/api/reports"):].strip("/")
                if not sub:
                    qs = self.path.split("?", 1)[1] if "?" in self.path else ""
                    params = {}
                    for kv in qs.split("&"):
                        if "=" in kv:
                            k, v = kv.split("=", 1)
                            params[k] = __import__("urllib.parse").parse.unquote_plus(v)
                    out = rstore.index(q=params.get("q", ""),
                                       platform=params.get("platform", ""),
                                       limit=int(params.get("limit", "100") or 100))
                    self._json({"state": "OK", **out})
                    return
                parts = sub.split("/")
                if parts[0] == "export" and len(parts) == 2:
                    blob = rstore.export(parts[1])
                    if blob is None:
                        self._json({"state": "MISSING", "detail": "no such report"}, 404)
                        return
                    self._send(200, blob, "application/zip")
                    return
                if len(parts) == 2 and parts[1] == "html":
                    # self-contained bundle HTML for the print / read view
                    hp = rstore.bundle_dir(parts[0]) / "index.html"
                    if not hp.exists():
                        self._json({"state": "MISSING", "detail": "no such report"}, 404)
                        return
                    self._send(200, hp.read_bytes(), "text/html")
                    return
                if len(parts) == 3 and parts[1] == "assets":
                    got = rstore.asset(parts[0], parts[2])
                    if got is None:
                        self._json({"state": "MISSING", "detail": "asset unavailable"},
                                   404)
                        return
                    data, mime = got
                    self._send(200, data, mime)
                    return
                if len(parts) == 1:
                    det = rstore.detail(parts[0])
                    if det is None:
                        self._json({"state": "MISSING", "detail": "no such report"},
                                   404)
                        return
                    self._json({"state": "OK", "report": det})
                    return
                self._json({"state": "failed", "detail": "unknown reports path"}, 400)
            except ReportStoreError as exc:
                self._json({"state": "failed", "detail": str(exc)[:160]}, 400)
            except Exception as exc:
                self._json({"state": "degraded", "detail": str(exc)[:200]})
        elif path == "/api/notifications":
            # Packet 8D: recent deduplicated monitor notifications (redacted).
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            try:
                from .communications.adapters.registry import communications_store
                store = communications_store(self.app.orch.cfg)
                self._json({"state": "OK",
                            "pending": store.pending_notifications(),
                            "notifications": store.recent_notifications(limit=50)})
            except Exception as exc:
                self._json({"state": "degraded", "detail": str(exc)[:160]})
        elif path.startswith("/api/cloud/"):
            # Cloud machines/agents on the classic prefix as well as /agent/api.
            # ``_qubit_api`` enforces the session token gate (either header).
            self._qubit_api("GET")
        elif path == "/api/profiles":
            # PRB-09 one authority: the Qubit handler serves the redacted
            # profile shape + canonical active selection; `/api/profiles` is in
            # QUBIT_READ_AUTHORITY, so both prefixes resolve to it (never the
            # fork's raw profile records, which expose absolute paths).
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            self._qubit_api("GET")
        elif path == "/api/profiles/check":
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            from . import profiles as P
            kind = None
            pid = None
            qs = self.path.split("?", 1)[1] if "?" in self.path else ""
            for kv in qs.split("&"):
                if kv.startswith("kind="):
                    kind = kv.split("=", 1)[1]
                if kv.startswith("profile="):
                    pid = kv.split("=", 1)[1]
            if kind not in ("brain", "stt", "tts", "voice", "audio"):
                self._json({"state": "MISSING", "detail": "kind required"}, 400)
                return
            self._json(P.profile_check(self.app.orch.cfg, kind, pid))
        elif path == "/api/audio/status" or path == "/api/audio/list":
            # Packet 7D: audio settings contract exposed to the dashboard.
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            from .audio import settings as AS
            try:
                if path.endswith("/status"):
                    self._json(AS.status(self.app.orch.cfg))
                else:
                    devs = AS.list_devices()
                    self._json({"inputs": [{"stable_id": d.stable_id,
                                            "name": d.name, "backend": d.backend,
                                            "is_default": d.is_default}
                                           for d in devs["inputs"]],
                                "outputs": [{"stable_id": d.stable_id,
                                             "name": d.name, "backend": d.backend,
                                             "is_default": d.is_default}
                                            for d in devs["outputs"]]})
            except AS.AudioSettingsError as exc:
                self._json({"state": "MISSING", "detail": str(exc)[:200]}, 503)
        elif path == "/api/permissions" and self.command == "GET":
            # Packet 7E: permission profiles + scoped grants + skills. Read-only
            # here; mutating actions go through POST with explicit confirmation.
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            try:
                from . import permissions as P
                from .broker import build_host_broker
                store = P.permissions_store(self.app.orch.cfg)
                mode, scopes, expires = store.mode()
                grants = [g.to_dict() for g in store.grants()]
                policy = P.PermissionPolicy(store,
                                            registry=build_host_broker().registry)
                effective = {
                    g["capability"]: policy.effective(
                        g["capability"], tuple(g["scopes"])) for g in grants}
                self._json({
                    "state": "OK",
                    "mode": mode, "mode_scopes": scopes,
                    "mode_expires_at": expires,
                    "grants": grants,
                    "skills": [s.to_dict() for s in store.skills()],
                    "audit": store.audit(30),
                    "effective": effective,
                    # 7D-compatible review list (capability/tier view)
                    "items": [{"capability": g["capability"],
                               "tier": "granted", "scopes": g["scopes"]}
                              for g in grants],
                    "source": "permissions store",
                })
            except Exception as exc:
                self._json({"state": "degraded",
                            "detail": str(exc)[:200], "items": []})
        elif path == "/api/websites":
            # Packet 8E: website-integration onboarding/observability (read-only
            # here; mutations go through POST). Never leaks page text/secrets.
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            try:
                from . import permissions as P
                from . import websites as W
                store = W.website_integrations_store(self.app.orch.cfg)
                perms = P.permissions_store(self.app.orch.cfg)
                qs = self.path.split("?", 1)[1] if "?" in self.path else ""
                params = {}
                for kv in qs.split("&"):
                    if "=" in kv:
                        k, v = kv.split("=", 1)
                        params[k] = __import__("urllib.parse").parse.unquote_plus(v)
                if params.get("logs"):
                    rows = store.logs(params["logs"],
                                      tail=max(1, min(int(params.get("tail", "50") or 50), 500)))
                    self._json({"state": "OK", "logs": rows})
                    return
                if params.get("id"):
                    rec = store.lookup(params["id"])
                    if rec is None:
                        self._json({"state": "MISSING",
                                    "detail": "no such integration"}, 404)
                        return
                    self._json({"state": "OK", "integration": rec.to_dict(),
                                "effective": W.effective_permissions(
                                    perms, store, rec)})
                    return
                self._json({"state": "OK", "mode": perms.mode()[0],
                            "integrations": [r.to_dict()
                                             for r in store.integrations()],
                            "skills": [{"skill_id": s.skill_id,
                                        "status": s.status,
                                        "version": s.manifest.version,
                                        "license": s.manifest.license,
                                        "compatibility":
                                            s.manifest.compatibility}
                                       for s in perms.skills()]})
            except W.WebsiteIntegrationError as exc:
                self._json({"state": "failed", "detail": str(exc)[:200]})
            except Exception as exc:
                self._json({"state": "degraded", "detail": str(exc)[:200]})
        elif path == "/api/actions":
            # Packet 8F: typed action layer (read-only here; mutations go
            # through POST). Same backend as the CLI/voice. Never leaks
            # secrets or private content.
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            try:
                from . import actions as A
                runner = A.action_runner(self.app.orch.cfg,
                                         power=_power_policy(
                                             self.app.orch.cfg))
                qs = self.path.split("?", 1)[1] if "?" in self.path else ""
                params = {}
                for kv in qs.split("&"):
                    if "=" in kv:
                        k, v = kv.split("=", 1)
                        params[k] = __import__("urllib.parse").parse.unquote_plus(v)
                if params.get("id"):
                    self._json({"state": "OK",
                                "action": runner.show(params["id"])})
                    return
                if params.get("check"):
                    self._json(runner.check(params["check"],
                                            params.get("scope", "")))
                    return
                if params.get("receipt"):
                    try:
                        self._json({"state": "OK",
                                    "receipt": runner.receipt(params["receipt"])})
                    except A.ActionError as exc:
                        self._json({"state": "MISSING", "detail": str(exc)}, 404)
                    return
                limit = max(1, min(int(params.get("receipts", "0") or "0"),
                                   200))
                out = {"state": "OK",
                       "mode": runner.perms.mode()[0],
                       "state_path": str(runner.store.path),
                       "actions": runner.actions()}
                if limit:
                    out["receipts"] = runner.receipts(limit)["receipts"]
                self._json(out)
            except A.ActionError as exc:
                self._json({"state": "failed", "detail": str(exc)[:200]})
            except Exception as exc:
                self._json({"state": "degraded", "detail": str(exc)[:200]})
        elif path == "/api/ghost":
            # Packet 8N: read-only Ghost adapter status/parity (GET). Mutations
            # are never exposed here; the CLI/authenticated dashboard use the
            # same backend and typed states. No live launch ever happens.
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            try:
                from . import ghost as G
                runner = G.ghost_runner(self.app.orch.cfg,
                                        power=_power_policy(
                                            self.app.orch.cfg))
                qs = self.path.split("?", 1)[1] if "?" in self.path else ""
                params = {}
                for kv in qs.split("&"):
                    if "=" in kv:
                        k, v = kv.split("=", 1)
                        params[k] = __import__("urllib.parse").parse.unquote_plus(v)
                if params.get("id"):
                    spec = G.ghost_spec(params["id"])
                    if spec is None:
                        self._json({"state": "MISSING",
                                    "detail": "unknown Ghost capability"}, 404)
                        return
                    self._json({"state": "OK", "action": spec.to_dict()})
                    return
                if params.get("check"):
                    self._json(runner.check(params["check"],
                                            params.get("scope", "")))
                    return
                out = runner.ghost_status()
                out["capabilities"] = runner.ghost_actions()
                self._json(out)
            except G.ActionError as exc:
                self._json({"state": "failed", "detail": str(exc)[:200]})
            except Exception as exc:
                self._json({"state": "degraded", "detail": str(exc)[:200]})
        elif path == "/api/opencode":
            # Packet 8R: read-only OpenCode adapter status/parity (GET).
            # Mutations (grant/prepare/execute/enable) are CLI-only behind the
            # same runner/broker; nothing here ever spawns a subprocess.
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            try:
                from . import opencode as OC
                runner = OC.opencode_runner(
                    self.app.orch.cfg,
                    power=_power_policy(self.app.orch.cfg))
                qs = self.path.split("?", 1)[1] if "?" in self.path else ""
                params = {}
                for kv in qs.split("&"):
                    if "=" in kv:
                        k, v = kv.split("=", 1)
                        params[k] = __import__("urllib.parse").parse.unquote_plus(v)
                if params.get("id"):
                    spec = OC.opencode_spec(params["id"])
                    if spec is None:
                        self._json({"state": "MISSING",
                                    "detail": "unknown OpenCode capability"},
                                   404)
                        return
                    self._json({"state": "OK", "action": spec.to_dict()})
                    return
                if params.get("check"):
                    self._json(runner.check(params["check"],
                                            params.get("scope", "code") or
                                            "code"))
                    return
                out = runner.status()
                out["capabilities"] = runner.opencode_actions()
                self._json(out)
            except OC.OpenCodeError as exc:
                self._json({"state": "failed", "detail": str(exc)[:200]})
            except Exception as exc:
                self._json({"state": "degraded", "detail": str(exc)[:200]})
        elif path == "/api/power":
            # Packet 8O: one authenticated policy path. Delegates to the SAME
            # compat handler the SPA's /agent/api/power reaches, so the classic
            # dashboard and the SPA share one power/e-stop implementation.
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            from . import qubit_compat as _HC
            code, out = _HC.h_power(self.app.orch.cfg,
                                    query_params(self.path), {}, {})
            self._json(out, code)
        elif path == "/api/device/status":
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            try:
                from . import device as Dev
                self._json(Dev.profile(self.app.orch.cfg))
            except Exception as exc:
                self._json({"enrolled": False, "detail": str(exc)[:120]})
        elif path == "/api/branding":
            # Packet 7D: Qubit branding plan/verify (read-only; rollback via POST).
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            from . import profiles as P
            self._json(P.branding_verify(self.app.orch.cfg))
        elif path == "/api/logs":
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            # B-01 one authority: the fork's LogsResponse (``{file, lines}``)
            # the SPA expects, served on both prefixes (the old classic
            # ``{items}`` branch was the conflicting shadow).
            self._qubit_api("GET")
        elif path == "/api/shared":
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            # ?limit=60 — recent cross-provider history
            try:
                lim = int(self.path.split("limit=")[1].split("&")[0]) if "limit=" in self.path else 60
            except Exception:
                lim = 60
            lim = max(1, min(lim, 200))
            try:
                items = self.app.orch.shared.recent(limit=lim) if hasattr(self.app.orch, "shared") else []
            except Exception:
                items = []
            self._json({"items": items})
        elif path == "/api/setup/health":
            # Packet 8T: backend-authoritative installation inventory
            # (redacted; same backend as `voicebridge setup health`).
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            from . import lifecycle as LC
            offline = "offline=1" in (self.path.split("?", 1)[1]
                                      if "?" in self.path else "")
            self._json(LC.health_inventory(self.app.orch.cfg,
                                           offline=offline))
        elif path == "/api/setup/checklist":
            # Packet 8T: resumable staged checklist (read-only).
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            from . import lifecycle as LC
            offline = "offline=1" in (self.path.split("?", 1)[1]
                                      if "?" in self.path else "")
            self._json(LC.checklist(self.app.orch.cfg, offline=offline))
        elif path == "/api/setup/diagnostics":
            # Packet 8T: redacted diagnostic bundle (never includes secrets).
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            from . import lifecycle as LC
            self._json(LC.diagnostic_bundle(self.app.orch.cfg))

        elif path.startswith("/share/"):
            # Public read-only session share: auth is the share token in the
            # query, never the dashboard token (owner directive: public share
            # URL). Typed gates; no cross-session access.
            self._public_share(path)
        elif path.startswith("/static/"):
            name = path.split("/", 2)[-1]
            if name == "theme.css":
                # Dynamic Qubit theme override (state-driven, after app.css).
                # Best-effort: any failure falls back to app.css as shipped.
                try:
                    from . import themes as _TH
                    body = _TH.css(self.app.orch.cfg).encode("utf-8")
                except Exception:
                    body = (b"/* Qubit theme: fallback to app.css as shipped */\n")
                self._send(200, body, "text/css")
                return
            fp = self._frontend_file(name)
            if fp is None:
                self._send(404, b"not found")
                return
            # correct MIME so browsers cache and render images properly
            low = name.lower()
            if low.endswith(".gif"): ctype = "image/gif"
            elif low.endswith(".png"): ctype = "image/png"
            elif low.endswith(".jpg") or low.endswith(".jpeg"): ctype = "image/jpeg"
            elif low.endswith(".svg"): ctype = "image/svg+xml"
            elif low.endswith(".css"): ctype = "text/css"
            elif low.endswith(".js"): ctype = "application/javascript"
            else: ctype = "application/octet-stream"
            self._file(fp, ctype)
        else:
            # Unknown non-API path: a client-side SPA route (plugin tab such
            # as /achievements or /kanban, or a deep link). Serve the shell;
            # the client router resolves it or renders its own not-found. The
            # API/compat namespaces stay honest 404s.
            if (path.startswith(("/api/", "/hermes")) or path == "/agent"
                    or path.startswith("/agent/")):
                self._send(404, b"not found")
            else:
                self._serve_qubit_index()

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?")[0]
        if path.rstrip("/") == "/webapp/window-session":
            self._serve_webapp_window_session()
            return
        if path == "/api/office/launcher":
            import re as host_pattern
            from .office_launcher import launcher
            if (self.client_address[0] not in ("127.0.0.1", "::1")
                    or not host_pattern.fullmatch(r"(?:127\.0\.0\.1|localhost|\[::1\])(?::\d+)?", self.headers.get("Host", ""))
                    or self.headers.get("X-Qubit-Office") != "start"
                    or self.headers.get("Origin") != "http://" + self.headers.get("Host", "")
                    or not self._api_token_ok()):
                self._send(403, b"forbidden")
                return
            self._json(launcher(self.app.orch.cfg, start=True))
            return
        if path.startswith("/api/office/v1/"):
            self._serve_office_bridge("POST", path, self.path.partition("?")[2])
            return
        if self._serve_workbench_ui("POST"):
            return
        if path == "/api/permissions":
            # Packet 7E: mutating permission/skill actions (explicit confirm).
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            try:
                from . import permissions as P
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(length).decode() or "{}")
                store = P.permissions_store(self.app.orch.cfg)
                action = str(body.get("action", ""))
                confirmed = bool(body.get("confirmed", False))
                actor = "dashboard"
                if action == "set-mode":
                    out = store.set_mode(
                        str(body.get("mode")), requested_by=actor,
                        confirmed=confirmed,
                        scopes=tuple(body.get("scopes") or ()),
                        ttl_s=body.get("ttl"))
                elif action == "grant":
                    g = store.grant(
                        str(body.get("capability")), requested_by=actor,
                        confirmed=confirmed,
                        scopes=tuple(body.get("scopes") or ()),
                        ttl_s=body.get("ttl"),
                        note=str(body.get("note", ""))[:200])
                    out = {"state": "OK", "grant": g.to_dict()}
                elif action == "revoke":
                    g = store.revoke(str(body.get("grant_id")),
                                     requested_by=actor, confirmed=confirmed)
                    out = {"state": "OK", "revoked": g.to_dict()}
                elif action == "reset":
                    out = store.reset(requested_by=actor, confirmed=confirmed)
                elif action == "skill-install":
                    man = P.SkillManifest.from_dict(body.get("manifest") or {})
                    rec = store.install_skill(man, requested_by=actor,
                                              confirmed=confirmed)
                    out = {"state": "OK", "staged": rec.status,
                           "skill": rec.to_dict()}
                elif action == "skill-enable":
                    rec = store.enable_skill(str(body.get("skill_id")),
                                             requested_by=actor,
                                             confirmed=confirmed)
                    out = {"state": "OK", "status": rec.status,
                           "skill_id": rec.skill_id}
                elif action == "skill-disable":
                    rec = store.disable_skill(str(body.get("skill_id")),
                                              requested_by=actor,
                                              confirmed=confirmed)
                    out = {"state": "OK", "status": rec.status,
                           "skill_id": rec.skill_id}
                elif action == "skill-remove":
                    rec = store.remove_skill(str(body.get("skill_id")),
                                             requested_by=actor,
                                             confirmed=confirmed)
                    out = {"state": "OK", "removed": rec.skill_id}
                elif action == "skill-rollback":
                    rec = store.rollback_skill(str(body.get("skill_id")),
                                               requested_by=actor,
                                               confirmed=confirmed)
                    out = {"state": "OK", "status": rec.status,
                           "skill_id": rec.skill_id}
                else:
                    self._json({"state": "failed",
                                "detail": f"unknown action {action}"}, 400)
                    return
                self._json(out)
            except P.ConfirmationRequiredError as exc:
                self._json({"state": "denied", "code": "CONFIRMATION_REQUIRED",
                            "detail": str(exc)})
            except (P.PermissionError, P.SkillValidationError) as exc:
                self._json({"state": "failed", "detail": str(exc)})
            except Exception as exc:
                self._json({"state": "failed", "detail": str(exc)[:200]})
            return
        if path == "/api/websites":
            # Packet 8E: mutating website-integration actions (explicit confirm).
            # "add" persists a PENDING/disabled proposal and grants nothing.
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            try:
                from . import permissions as P
                from . import websites as W
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(length).decode() or "{}")
                store = W.website_integrations_store(self.app.orch.cfg)
                perms = P.permissions_store(self.app.orch.cfg)
                action = str(body.get("action", ""))
                confirmed = bool(body.get("confirmed", False))
                actor = "dashboard"
                ident = str(body.get("id_or_url") or body.get("id") or "")
                if action == "add":
                    if bool(body.get("dry_run")):
                        out = W.add_preview(str(body.get("url", "")),
                                            name=str(body.get("name", "")))
                    else:
                        rec = store.add(str(body.get("url", "")),
                                        requested_by=actor,
                                        display_name=str(body.get("name", "")))
                        out = {"state": "OK", "status": rec.status,
                               "granted": False,
                               "integration": rec.to_dict()}
                elif action == "inspect":
                    rec = store.lookup(ident)
                    if rec is None:
                        self._json({"state": "MISSING",
                                    "detail": "no such integration"}, 404)
                        return
                    rec2 = store.run_discovery(rec.integration_id,
                                               requested_by=actor)
                    out = {"state": "OK", "status": rec2.status,
                           "reason": rec2.health.get("reason_code", ""),
                           "integration": rec2.to_dict()}
                elif action == "check":
                    out = store.check(ident, requested_by=actor, perms=perms)
                elif action == "enable":
                    rec = store.enable(ident, requested_by=actor,
                                       confirmed=confirmed, perms=perms)
                    out = {"state": "OK", "status": rec.status,
                           "enabled": rec.enabled, "integration": rec.to_dict()}
                elif action == "manifest-link":
                    rec = store.link_manifest(
                        ident, skill_id=str(body.get("skill_id", "")),
                        requested_by=actor, confirmed=confirmed, perms=perms)
                    out = {"state": "OK", "manifest_link": rec.manifest_link,
                           "license": rec.license,
                           "content_hash": rec.content_hash,
                           "integration": rec.to_dict()}
                elif action == "disable":
                    rec = store.disable(ident, requested_by=actor,
                                        confirmed=confirmed)
                    out = {"state": "OK", "status": rec.status,
                           "enabled": rec.enabled, "integration": rec.to_dict()}
                elif action == "grant":
                    out = store.grant(ident, requested_by=actor,
                                      confirmed=confirmed,
                                      capabilities=tuple(
                                          body.get("capabilities") or ()),
                                      ttl_s=body.get("ttl"), perms=perms)
                elif action == "revoke":
                    out = store.revoke(ident, requested_by=actor,
                                       confirmed=confirmed, perms=perms)
                elif action == "remove":
                    out = store.remove(ident, requested_by=actor,
                                       confirmed=confirmed, perms=perms)
                elif action == "rollback":
                    out = store.rollback(ident, requested_by=actor,
                                         confirmed=confirmed)
                else:
                    self._json({"state": "failed",
                                "detail": f"unknown action {action}"}, 400)
                    return
                self._json(out)
            except W.ConfirmationRequiredError as exc:
                self._json({"state": "denied", "code": "CONFIRMATION_REQUIRED",
                            "detail": str(exc)})
            except (W.WebsiteIntegrationError, W.WebsiteValidationError) as exc:
                self._json({"state": "failed", "detail": str(exc)})
            except (P.PermissionError, P.SkillValidationError) as exc:
                self._json({"state": "failed", "detail": str(exc)})
            except Exception as exc:
                self._json({"state": "failed", "detail": str(exc)[:200]})
            return
        if path == "/api/actions":
            # Packet 8F: mutating action operations (explicit confirm).
            # Sending/publishing/purchasing/deleting/account/system actions
            # require confirmed=True (fresh human confirmation) or a
            # confirmation id from `prepare`; the backend refuses anything else.
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            try:
                from . import actions as A
                from pathlib import Path as _Path
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(length).decode() or "{}")
                action = str(body.get("action", ""))
                confirmed = bool(body.get("confirmed", False))
                confirmation = body.get("confirmation") or None
                actor = "dashboard"
                executors: Dict[str, Any] = {}
                fixture = body.get("fixture") or None
                if fixture:
                    fdir = (_Path(__file__).resolve().parents[1]
                            / "tests" / "fixtures" / "actions")
                    fpath = _Path(str(fixture)).expanduser()
                    try:
                        fpath.resolve().relative_to(fdir.resolve())
                    except Exception:
                        self._json({"state": "denied",
                                    "code": "FIXTURE_OUT_OF_BOUNDS",
                                    "detail": "dashboard fixtures must live "
                                              "under tests/fixtures/actions"},
                                   403)
                        return
                    if not fpath.is_file():
                        self._json({"state": "failed",
                                    "detail": f"fixture not found: "
                                              f"{fpath.name}"}, 404)
                        return
                    executors = A.make_fixture_executors(
                        A.load_fixture_outcomes(fpath))
                runner = A.action_runner(self.app.orch.cfg,
                                     executors=executors,
                                     power=_power_policy(
                                         self.app.orch.cfg))
                if action == "preview":
                    out = runner.preview(
                        str(body.get("action_id", "")),
                        body.get("args") or {},
                        target=str(body.get("target", "")),
                        account_scope=str(body.get("account_scope", "")),
                        scope=str(body.get("scope", "")),
                        idempotency_key=str(body.get("idempotency_key", "")))
                elif action == "prepare":
                    out = runner.prepare(
                        str(body.get("action_id", "")),
                        body.get("envelope") or {}, issued_by=actor)
                elif action == "execute":
                    out = runner.execute(
                        str(body.get("action_id", "")),
                        args=body.get("args"),
                        envelope=body.get("envelope"),
                        target=str(body.get("target", "")),
                        session=str(body.get("session", "")),
                        account_scope=str(body.get("account_scope", "")),
                        scope=str(body.get("scope", "")),
                        idempotency_key=str(body.get("idempotency_key", "")),
                        source="user", confirmation_id=confirmation,
                        confirmed=confirmed,
                        dry_run=bool(body.get("dry_run", False)),
                        expected_hash=str(body.get("expected_hash", "")))
                elif action == "cancel":
                    out = runner.cancel(str(body.get("receipt_id", "")))
                elif action == "retry":
                    out = runner.retry(
                        str(body.get("receipt_id", "")),
                        args=body.get("args") or {},
                        target=str(body.get("target", "")),
                        scope=str(body.get("scope", "")),
                        account_scope=str(body.get("account_scope", "")),
                        source="user", confirmation_id=confirmation,
                        confirmed=confirmed)
                elif action == "recover":
                    out = runner.recover(str(body.get("receipt_id", "")),
                                         confirmation_id=confirmation,
                                         confirmed=confirmed)
                else:
                    self._json({"state": "failed",
                                "detail": f"unknown action {action}"}, 400)
                    return
                self._json(out)
            except (A.ActionError, A.ActionValidationError,
                    A.ActionDeniedError) as exc:
                code = getattr(exc, "code", None) or "ACTION_ERROR"
                self._json({"state": "failed", "code": code,
                            "detail": str(exc)[:200]})
            except Exception as exc:
                self._json({"state": "failed", "detail": str(exc)[:200]})
            return
        if path in ("/api/ops/run", "/api/ops/confirm", "/api/ops/cancel",
                     "/api/approvals/respond"):
            # Packet 8T-F: operations console execution. Same backend fns,
            # same confirmation journal, same emergency stop, same audit and
            # redaction as the CLI (`voice say`) and microphone paths.
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            try:
                from . import dashboard_ops as OPS
                from . import qubit_compat as HC
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(length).decode() or "{}")
                cfg = self.app.orch.cfg
                # One canonical operation path: the classic surface and the
                # SPA compat route share these helpers (same dashboard_ops
                # contract, same journal), so /api/ops/run and /api/ops/confirm
                # are implemented once (audit finding.same_path_dup_8).
                if path == "/api/ops/run":
                    out = HC.ops_run_request(cfg, body)
                    if out.get("code") == "MALFORMED":
                        self._json(out, 400)
                        return
                elif path == "/api/ops/confirm":
                    out = HC.ops_confirm_request(cfg, body)
                elif path == "/api/approvals/respond":
                    # Approvals page: approve executes the staged backend
                    # exactly once (same path as ops confirm + CLI
                    # approvals respond); deny settles without executing.
                    # The record's own session is honored so items staged
                    # by voice, CLI, or dashboard all settle identically.
                    cid = str(body.get("id") or
                              body.get("confirmation_id") or "")
                    decision = str(body.get("decision") or "")
                    session = OPS.record_session(cfg, cid)
                    if decision == "deny":
                        out = OPS.cancel_op(cfg, cid or None,
                                            actor="dashboard:user",
                                            session=session)
                    else:
                        sensitive = body.get("sensitive")
                        out = OPS.confirm_op(
                            cfg, cid, actor="dashboard:user",
                            session=session,
                            sensitive=dict(sensitive)
                            if isinstance(sensitive, dict) else None)
                else:
                    out = HC.ops_cancel_request(cfg, body)
                self._json(out)
            except Exception as exc:
                self._json({"state": "failed",
                            "detail": redact_obj(str(exc))[:200]}, 500)
            return
        if path == "/api/talk":
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            length = int(self.headers.get("Content-Length", 0))
            pcm = self.rfile.read(length) if length else b""
            if not pcm:
                self._json({"error": "no audio"}, 400)
                return
            try:
                # async: return a request_id immediately (fast ack), the
                # result (audio) is fetched via /api/result/<id>. The browser
                # sends its ACTUAL AudioContext sample rate — Chrome does not
                # reliably honor the requested 16 kHz.
                rate = parse_audio_rate(self.headers.get("X-Audio-Rate"))
                rid = self.app.submit_talk(pcm, rate=rate)
                self._json({"request_id": rid})
            except Exception as exc:  # keep the phone page alive on bridge errors
                log.exception("webui /api/talk failed")
                log_event("webui.talk.error", error=str(exc)[:200])
                self._json({"error": str(exc)[:300]}, 500)
        elif path == "/api/interrupt":
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length) if length else b"{}"
            try:
                mode = json.loads(body or b"{}").get("mode", "interrupt")
            except Exception:
                mode = "interrupt"
            try:
                self.app.interrupt(mode=mode)
                self._json({"ok": True, "mode": mode})
            except Exception as exc:
                log.exception("webui /api/interrupt failed")
                self._json({"error": str(exc)[:200]}, 500)
        elif path.startswith("/api/runs/") and path.endswith("/cancel"):
            # Packet 2B: cancellation emits exactly ONE terminal event per run
            # (idempotent across restarts via the journal) and best-effort
            # aborts the active orchestrator task when the ids match.
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            run_id = path[len("/api/runs/"):-len("/cancel")]
            if not run_id or self.app.runs is None:
                self._json({"error": "run coordinator unavailable"}, 503)
                return
            try:
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(length).decode() or "{}") \
                    if length else {}
            except Exception:
                body = {}
            emitted = self.app.runs.cancel(
                run_id, reason=str(body.get("reason") or "user"))
            self._json({"ok": True, "run_id": run_id,
                        "terminal_emitted": bool(emitted)})
        elif path == "/api/profiles/apply":
            # Packet 7D: explicit, confirmed profile activation (dry-run or
            # apply via body). Never trusts a provider without gates.
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            from . import profiles as P
            try:
                body = json.loads(
                    self.rfile.read(int(self.headers.get("Content-Length", 0))
                                    if self.headers.get("Content-Length") else 0)
                    or b"{}")
            except Exception:
                self._json({"state": "FAILED", "detail": "bad JSON body"}, 400)
                return
            kind = body.get("kind")
            profile = body.get("profile")
            if kind not in ("brain", "stt", "tts", "voice", "audio") or not profile:
                self._json({"state": "MISSING",
                            "detail": "kind + profile required"}, 400)
                return
            dry = bool(body.get("dry_run", True))
            confirm = bool(body.get("confirm", False))
            out = P.apply_profile(self.app.orch.cfg, kind, profile,
                                  dry_run=dry, require_confirmation=not confirm)
            code = 200 if out["state"] in ("OK", "DENIED", "PARTIAL") else \
                (400 if out["state"] == "MISSING" else 409)
            self._json(out, code)
        elif path == "/api/profiles/reset":
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            from . import profiles as P
            try:
                body = json.loads(
                    self.rfile.read(int(self.headers.get("Content-Length", 0))
                                    if self.headers.get("Content-Length") else 0)
                    or b"{}")
            except Exception:
                self._json({"state": "FAILED", "detail": "bad JSON body"}, 400)
                return
            kind = body.get("kind")
            if kind not in ("brain", "stt", "tts", "voice", "audio"):
                self._json({"state": "MISSING", "detail": "kind required"}, 400)
                return
            out = P.reset_profile(self.app.orch.cfg, kind,
                                  dry_run=not bool(body.get("apply", False)))
            self._json(out, 200 if out["state"] == "OK" else 409)
        elif path == "/api/profiles/upgrade":
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            from . import profiles as P
            try:
                body = json.loads(
                    self.rfile.read(int(self.headers.get("Content-Length", 0))
                                    if self.headers.get("Content-Length") else 0)
                    or b"{}")
            except Exception:
                self._json({"state": "FAILED", "detail": "bad JSON body"}, 400)
                return
            kind = body.get("kind")
            profile = body.get("profile")
            if kind not in ("brain", "stt", "tts", "voice", "audio"):
                self._json({"state": "MISSING", "detail": "kind required"}, 400)
                return
            out = P.upgrade_profile(self.app.orch.cfg, kind, profile or "",
                                    dry_run=not bool(body.get("apply", False)))
            self._json(out, 200 if out["state"] == "OK" else 409)
        elif path == "/api/profiles/rollback":
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            from . import profiles as P
            try:
                body = json.loads(
                    self.rfile.read(int(self.headers.get("Content-Length", 0))
                                    if self.headers.get("Content-Length") else 0)
                    or b"{}")
            except Exception:
                self._json({"state": "FAILED", "detail": "bad JSON body"}, 400)
                return
            kind = body.get("kind")
            if kind not in ("brain", "stt", "tts", "voice", "audio"):
                self._json({"state": "MISSING", "detail": "kind required"}, 400)
                return
            out = P.rollback_profile(self.app.orch.cfg, kind,
                                     dry_run=not bool(body.get("apply", False)),
                                     backup=None)
            self._json(out, 200 if out["state"] == "OK" else 409)
        elif path == "/api/profiles/remove":
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            from . import profiles as P
            try:
                body = json.loads(
                    self.rfile.read(int(self.headers.get("Content-Length", 0))
                                    if self.headers.get("Content-Length") else 0)
                    or b"{}")
            except Exception:
                self._json({"state": "FAILED", "detail": "bad JSON body"}, 400)
                return
            kind = body.get("kind")
            profile = body.get("profile")
            if kind not in ("brain", "stt", "tts", "voice", "audio") or not profile:
                self._json({"state": "MISSING",
                            "detail": "kind + profile required"}, 400)
                return
            out = P.remove_profile(self.app.orch.cfg, kind, profile,
                                   dry_run=not bool(body.get("apply", False)))
            self._json(out, 200 if out["state"] == "OK" else 409)
        elif path == "/api/audio/reset":
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            from .audio import settings as AS
            try:
                bak = AS.reset_to_defaults(self.app.orch.cfg)
                self._json({"state": "OK", "detail": "reset to OS defaults",
                            "backup": str(bak)})
            except Exception as exc:
                self._json({"state": "FAILED", "detail": str(exc)[:160]}, 409)
        elif path == "/api/power":
            # Packet 8O: mutating power-control/grant actions (explicit
            # confirm). Delegates to the SAME compat handler the SPA's
            # /agent/api/power reaches: one power/e-stop authority.
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            try:
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(length).decode() or "{}")
            except ValueError:
                self._json({"state": "failed", "code": "MALFORMED",
                            "detail": "bad json body"}, 400)
                return
            from . import qubit_compat as _HC
            code, out = _HC.power_action(self.app.orch.cfg, {}, body, {})
            self._json(out, code)
            return
        elif path == "/api/device/enroll":
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            body: Dict[str, Any] = {}
            try:
                length = int(self.headers.get("Content-Length", 0))
            except (TypeError, ValueError):
                length = 0
            if length:
                try:
                    parsed = json.loads(
                        self.rfile.read(length).decode("utf-8", "replace")
                        or "{}")
                except ValueError:
                    parsed = {}
                if isinstance(parsed, dict):
                    body = parsed
            # Same confirmed, audited authority as the SPA prefix route; the
            # old unconditional enrollment bypass is gone.
            self._device_enroll_impl(body)
        elif path == "/api/setup/run":
            # Packet 8T: staged setup run. Dry-run preview by default;
            # mutations need explicit {"apply": true, "confirm": true}.
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            from . import lifecycle as LC
            try:
                body = json.loads(
                    self.rfile.read(int(self.headers.get("Content-Length", 0))
                                    if self.headers.get("Content-Length") else 0)
                    or b"{}")
            except Exception:
                self._json({"state": "FAILED", "detail": "bad JSON body"}, 400)
                return
            raw = body.get("steps") or []
            # Pass the raw list through: unknown steps must fail closed in
            # the backend, never be silently dropped here.
            wanted = [str(s) for s in raw] or None
            out = LC.setup_run(
                steps=wanted,
                dry_run=not bool(body.get("apply", False)),
                confirm=bool(body.get("confirm", False)))
            code = 200 if out["state"] in ("SUCCESS", "PENDING") else 409
            self._json(out, code)
        elif path == "/api/setup/export":
            # Packet 8T: redacted config-profile export behind the same
            # backend contract as the CLI (preview unless apply+confirm).
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            from . import lifecycle as LC
            try:
                body = json.loads(
                    self.rfile.read(int(self.headers.get("Content-Length", 0))
                                    if self.headers.get("Content-Length") else 0)
                    or b"{}")
            except Exception:
                self._json({"state": "FAILED", "detail": "bad JSON body"}, 400)
                return
            raw_out = body.get("out")
            try:
                state_dir = self.app.orch.cfg.state_dir()
            except Exception:
                state_dir = None
            if raw_out:
                try:
                    from pathlib import Path as _P
                    cand = _P(str(raw_out))
                    if not cand.is_absolute() and state_dir is not None:
                        cand = _P(str(state_dir)) / cand
                    ok = (state_dir is not None
                          and _P(str(state_dir)).resolve() in
                          cand.resolve().parents)
                    if not ok:
                        self._json({"state": "DENIED",
                                    "detail": "export path must stay inside "
                                              "the state directory"}, 403)
                        return
                    dest = cand
                except Exception:
                    self._json({"state": "FAILED",
                                "detail": "unusable export path"}, 400)
                    return
            else:
                from pathlib import Path as _P
                dest = _P(str(state_dir)) / "config-profile.json" \
                    if state_dir else _P("config-profile.json")
            out = LC.config_export(self.app.orch.cfg, dest,
                                   dry_run=not bool(body.get("apply", False)),
                                   confirm=bool(body.get("confirm", False)))
            code = 200 if out["state"] in ("SUCCESS", "PENDING") else \
                (403 if out["state"] == "DENIED" else 409)
            self._json(out, code)
        elif path == "/api/export-state":
            # Packet 7D: dashboard export calls the real encrypted exporter.
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            try:
                from . import portable as P
                from . import device as Dev
                try:
                    Dev.require_enrolled(self.app.orch.cfg)
                except Dev.DeviceNotEnrolledError as exc:
                    self._json({"state": "DENIED",
                                "detail": str(exc)[:160]}, 403)
                    return
                out = self.app.orch.cfg.state_dir() / \
                    f"portable-{int(__import__('time').time())}.vbp"
                # explicit passphrase: read from the request, never stored
                try:
                    body = json.loads(
                        self.rfile.read(int(self.headers.get("Content-Length", 0))
                                        if self.headers.get("Content-Length") else 0)
                        or b"{}")
                except Exception:
                    body = {}
                pw = str(body.get("passphrase") or "")
                if not pw:
                    self._json({"state": "DENIED",
                                "detail": "passphrase required"}, 403)
                    return
                bundle = P.export_bundle(self.app.orch.cfg, pw)
                out.write_bytes(bundle)
                self._json({"state": "OK", "detail": str(out)})
            except Exception as exc:
                self._json({"state": "FAILED", "detail": str(exc)[:160]}, 409)
        elif path == "/api/import-state":
            # Packet 7D: dashboard import — restore a portable-state bundle
            # (b64 in the body) with an explicit passphrase; dry-run by
            # default, --apply/apply:true performs a real (backed-up, atomic,
            # rollback-safe) restore after the enrollment + integrity gates.
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            from . import portable as P
            from . import device as Dev
            try:
                body = json.loads(
                    self.rfile.read(int(self.headers.get("Content-Length", 0))
                                    if self.headers.get("Content-Length") else 0)
                    or b"{}")
            except Exception:
                self._json({"state": "FAILED", "detail": "bad JSON body"}, 400)
                return
            b64 = body.get("bundle_b64")
            pw = str(body.get("passphrase") or "")
            if not b64 or not pw:
                self._json({"state": "DENIED",
                            "detail": "bundle + passphrase required"}, 403)
                return
            try:
                import base64 as _b64
                bundle = _b64.b64decode(b64)
            except Exception:
                self._json({"state": "FAILED", "detail": "bundle not base64"},
                           400)
                return
            try:
                try:
                    Dev.require_enrolled(self.app.orch.cfg)
                except Dev.DeviceNotEnrolledError as exc:
                    self._json({"state": "DENIED", "detail": str(exc)[:160]},
                               403)
                    return
                payload = P.read_bundle(bundle, pw)
                apply = bool(body.get("apply", False))
                if not apply:
                    plan = P.plan_restore(self.app.orch.cfg, payload,
                                          dry_run=True)
                    self._json({"state": "OK", "dry_run": True,
                                "detail": "preview", "actions": plan.actions})
                    return
                result = P.restore_state(self.app.orch.cfg, payload,
                                         dry_run=False)
                self._json({"state": "OK", "detail": "restored",
                            "backup": result.get("backup")})
            except P.WrongPassphraseError:
                self._json({"state": "FAILED",
                            "detail": "wrong passphrase"}, 403)
            except P.CorruptedBundleError as exc:
                self._json({"state": "FAILED", "detail": str(exc)[:160]}, 400)
            except P.UnsupportedSchemaError as exc:
                self._json({"state": "FAILED", "detail": str(exc)[:160]}, 400)
            except P.LowDiskError as exc:
                self._json({"state": "FAILED", "detail": str(exc)[:160]}, 409)
            except Exception as exc:
                self._json({"state": "FAILED", "detail": str(exc)[:160]}, 409)
        elif path == "/api/prune":
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            try:
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)) if self.headers.get("Content-Length") else 0) or b"{}"
                data = __import__("json").loads(body or b"{}")
                days = int(data.get("days", 90))
            except Exception:
                days = 90
            removed = self.app._prune_old_events(max_age_days=days)
            self._json({"ok": True, "removed": removed, "days": days})
        elif path == "/api/reports/prune":
            # Packet 8C: report-bundle retention (dry-run by default; `apply`
            # actually removes EXPIRED bundles only). Never touches cursors,
            # memory, evidence, legacy .md files, or user data.
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            try:
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)) if self.headers.get("Content-Length") else 0) or b"{}"
                data = __import__("json").loads(body or b"{}")
                days = int(data.get("days", 90))
                apply_ = bool(data.get("apply", False))
            except Exception:
                days, apply_ = 90, False
            from .communications.reports import ReportStore
            rstore = ReportStore(self.app.orch.cfg.state_dir() / "reports")
            out = rstore.retention(dry_run=not apply_, retention_days=days)
            # propagate the REAL retention state (OK/BLOCKED/FAILED/DEGRADED) —
            # never a top-level OK when the operation failed or was blocked.
            self._json(out)
        elif path.startswith("/api/reports/") and path.endswith("/ack"):
            # Packet 8C: acknowledge a report (atomic manifest flag).
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            report_id = path[len("/api/reports/"):-len("/ack")]
            from .communications.reports import ReportStore, ReportStoreError
            rstore = ReportStore(self.app.orch.cfg.state_dir() / "reports")
            try:
                ok = rstore.acknowledge(report_id)
            except ReportStoreError as exc:
                self._json({"state": "failed", "detail": str(exc)[:160]}, 400)
                return
            self._json({"state": "OK" if ok else "MISSING",
                        "acknowledged": ok})
        elif path == "/api/type":
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length) if length else b""
            try:
                data = json.loads(body or b"{}")
                text = str(data.get("text", "")).strip()
            except Exception:
                text = ""
            if not text:
                self._json({"error": "no text"}, 400)
                return
            try:
                rid = self.app.submit_text(text)
                self._json({"request_id": rid})
            except Exception as exc:
                log_event("webui.type.error", error=str(exc)[:200])
                self._json({"error": str(exc)[:300]}, 500)
        elif path in ("/api/lessons/remove", "/api/lessons/promote"):
            # Packet 6A: explicit lesson removal / promotion. Only review or
            # staged model-inference items can be promoted; everything is
            # tombstoned with stored provenance, never deleted wholesale.
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            length = int(self.headers.get("Content-Length", 0))
            try:
                data = json.loads(self.rfile.read(length).decode() or "{}")
            except Exception:
                data = {}
            lid = str(data.get("lesson_id") or "").strip()
            led = getattr(getattr(self.app, "orch", None), "learning", None)
            if led is None or not lid:
                self._json({"error": "unknown lesson id"}, 404)
                return
            if path.endswith("/remove"):
                if not led.remove(lid):
                    self._json({"error": "unknown lesson id"}, 404)
                    return
                log_event("lessons.remove", lesson_id=lid[:16])
                self._json({"ok": True, "lesson_id": lid})
            else:
                promoted = led.promote(lid)
                if promoted is None:
                    self._json({"error": "unknown lesson id"}, 404)
                    return
                log_event("lessons.promote", lesson_id=lid[:16])
                self._json({"ok": True, "lesson_id": lid,
                            "lesson": promoted})
        elif path == "/api/feedback":
            # CLHF: user rates the last answer (good/bad) or offers a correction.
            if not self._api_token_ok():
                self._send(401, b"unauthorized")
                return
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length) if length else b""
            try:
                data = json.loads(body or b"{}")
            except Exception:
                data = {}
            fb = str(data.get("feedback", "")).lower()
            if fb not in ("good", "bad", "correction"):
                self._json({"error": "feedback must be good|bad|correction"}, 400)
                return
            try:
                _orch = getattr(self.app, "orch", None)
                if _orch is not None and hasattr(_orch, "learning"):
                    _orch.learning.record(
                        user_text=str(data.get("user", ""))[:300],
                        answer=str(data.get("answer", ""))[:500],
                        feedback=fb,
                        corrected=str(data.get("corrected", ""))[:500])
                # Packet 6B: every correction/rating is also a structured
                # task outcome (approval/retry/correction/completion), the raw
                # material for the private held-out evaluation set.
                _oc = getattr(_orch, "task_outcomes", None)
                if _oc is not None:
                    try:
                        _oc.record(
                            request_id=str(data.get("request_id", ""))[:64],
                            intent_kind="conversation", route="conversation",
                            tool_status="",
                            approval="",
                            correction=(fb == "correction"),
                            completed=(fb == "good"),
                            outcome=fb,
                            user_text=str(data.get("user", ""))[:300],
                        )
                    except Exception:
                        pass
                # rich log line so the dashboard Logs view shows WHAT was rated
                log_event("feedback.recorded", feedback=fb,
                          user=str(data.get("user", ""))[:80],
                          answer=str(data.get("answer", ""))[:120],
                          corrected=bool(str(data.get("corrected", "")).strip()))
                self._json({"ok": True, "feedback": fb})
            except Exception as exc:
                log_event("feedback.error", error=str(exc)[:160])
                self._json({"error": str(exc)[:200]}, 500)
        elif path.startswith("/hooks/"):
            # Signed inbound webhook delivery. Authentication is the HMAC
            # signature, never the dashboard token; unsigned/unknown requests
            # fail closed with a typed code.
            self._webhook_ingress(path)
        elif path.startswith("/channels/"):
            # Signed inbound channel delivery (same kernel as webhooks).
            # Authentication is the per-channel HMAC signature, never the
            # dashboard token; unsigned/unknown requests fail closed typed.
            self._channel_ingress(path)
        elif path.startswith("/agent/"):
            # Qubit SPA POST backend (compat, same modules as CLI/voice).
            # Auth: X-Qubit-Session-Token or X-Api-Token.
            self._qubit_api("POST")
        elif (path.startswith("/api/webapp/") or path.startswith("/api/webapp-access/")
              or path.startswith("/api/cloud/")):
            # Classic-prefix Webapp/access and Cloud routes (same compat handlers as /agent/api).
            self._qubit_api("POST")
        elif self._is_office_client_path(path):
            # The vendored office client's LITERAL ``/api/*`` mutations
            # (``POST /api/rooms/rename``, ``/api/spawn``, ``/api/messages``,
            # ``/api/permissions/:id/decision``, ...). Routed through the office
            # compat family, which C4-stages an org mutation or answers a TYPED
            # refusal — never a bare 404. Auth is the office-app gate (token or
            # the loopback own-app triple), so no anonymous mutation is possible.
            self._serve_office_client_api("POST")
        else:
            self._send(404, b"not found")

    def do_PUT(self) -> None:  # noqa: N802
        path = self.path.split("?")[0]
        if path.startswith("/agent/"):
            self._qubit_api("PUT")
        elif path.rstrip("/") == "/api/ui-preferences":
            self._qubit_api("PUT")
        elif self._is_office_client_path(path):
            # Office-client mutations under PUT (e.g. the character edit) are
            # routed the same way POST is: C4-staged or a typed refusal.
            self._serve_office_client_api("PUT")
        else:
            self._send(404, b"not found")

    def do_PATCH(self) -> None:  # noqa: N802
        path = self.path.split("?")[0]
        if path.startswith("/agent/"):
            self._qubit_api("PATCH")
        elif path.rstrip("/") == "/api/ui-preferences":
            self._qubit_api("PATCH")
        elif self._is_office_client_path(path):
            self._serve_office_client_api("PATCH")
        else:
            self._send(404, b"not found")

    def do_DELETE(self) -> None:  # noqa: N802
        path = self.path.split("?")[0]
        if path.startswith("/agent/"):
            self._qubit_api("DELETE")
        elif self._is_office_client_path(path):
            self._serve_office_client_api("DELETE")
        else:
            self._send(404, b"not found")


REPO_FRONTEND = resources.resource_path("frontend")


# Curated user guide for the dashboard /docs page (Qubit DocsPage
# equivalent). Allowlisted files only: user-facing, secret-scanned, no
# machine-specific paths. Served from the installed package data when
# present, else the repository docs/ checkout; absent in minimal
# installs -> typed UNAVAILABLE (503), never a fabricated page.
USER_DOCS = (
    ("howto", "How to use Qubit", "HowTo.md"),
    ("audio", "Audio setup", "AUDIO_SETUP.md"),
    ("system", "VoiceBridge system", "VOICE_BRIDGE_SYSTEM.md"),
    ("migration", "Migration guide", "QUBIT_MIGRATION.md"),
)

MAX_DOC_BYTES = 65536


def _docs_dir() -> Optional[Path]:
    installed = resources.package_data_root() / "docs"
    try:
        if (installed / "HowTo.md").is_file():
            return installed
    except OSError:
        pass
    repo = (Path(__file__).resolve().parents[1] / "docs"
            / "archive" / "2026-09-21")
    try:
        if (repo / "HowTo.md").is_file():
            return repo
    except OSError:
        pass
    return None


def user_docs_index() -> Dict[str, Any]:
    docs = [{"id": doc_id, "title": title} for doc_id, title, _ in USER_DOCS]
    here = _docs_dir()
    return {"docs": docs,
            "state": "OK" if here is not None else "UNAVAILABLE"}


def user_doc(doc_id: str) -> Dict[str, Any]:
    for want_id, title, filename in USER_DOCS:
        if want_id == doc_id:
            break
    else:
        raise KeyError(doc_id)
    here = _docs_dir()
    if here is None:
        raise FileNotFoundError(doc_id)
    text = (here / filename).read_text(encoding="utf-8",
                                       errors="replace")[:MAX_DOC_BYTES + 1]
    truncated = len(text) > MAX_DOC_BYTES
    return {"id": want_id, "title": title,
            "markdown": text[:MAX_DOC_BYTES], "truncated": truncated}


def _frontend_version(frontend_dir: Path) -> str:
    """Read a frontend checkout's VERSION marker (empty when absent)."""
    try:
        return (Path(frontend_dir) / "VERSION").read_text().strip()
    except OSError:
        return ""


def resolve_frontend_dir(explicit: Optional[str]):
    """Resolve the ACTIVE dashboard frontend directory (Packet 8E serving fix).

    Returns ``(active_path, serves_index)`` — the active path after the
    stale/version check (a stale or unversioned external checkout falls back to
    the repository frontend). Use ``frontend_status`` for the full state.
    """
    p, serves, _stale, _ver, _active = frontend_status(explicit)
    return p, serves


def frontend_status(explicit: Optional[str]):
    """Full frontend resolution state (Packet 8E serving fix).

    Order:
      - the repository ``frontend/`` is the canonical current UI and carries a
        ``VERSION`` marker;
      - an explicit ``webui.frontend_dir`` is honored ONLY when it serves
        ``index.html`` AND carries a ``VERSION`` marker equal to the repository
        version (i.e. it is a current checkout). A stale, unversioned, or
        version-mismatched external checkout is NOT served: we safely fall back
        to the repository frontend and report ``stale=True`` so the operator can
        update the external checkout or remove the override. The external
        checkout itself is never modified or overwritten.

    Returns ``(path, serves_index, stale, version, active)`` where ``active`` is
    ``"repo"`` or ``"external"``.
    """
    repo_version = _frontend_version(REPO_FRONTEND)
    if explicit:
        p = Path(explicit).expanduser()
        try:
            if (p / "index.html").is_file():
                ext_version = _frontend_version(p)
                if ext_version and repo_version and ext_version == repo_version:
                    return p, True, False, repo_version, "external"
                # stale / unversioned / mismatched external checkout -> safe
                # repository fallback (never serve an outdated UI).
                return REPO_FRONTEND, True, True, repo_version, "repo"
        except OSError:
            pass
    return REPO_FRONTEND, (REPO_FRONTEND / "index.html").is_file(), \
        False, repo_version, "repo"


#: Session-token global the served dashboard shell injects
#: (``_serve_qubit_index``). A shipped bundle that cannot see it sends no
#: credential and every API read 401s — the exact outage a stale dist caused.
_QUBIT_BUNDLE_TOKEN_GLOBAL = "__QUBIT_SESSION_TOKEN__"
#: Pre-rebrand global the server no longer emits. Any shipped chunk still
#: reading it is older than the rename: it can never authenticate.
_QUBIT_BUNDLE_LEGACY_GLOBAL = "__HERMES_SESSION_TOKEN__"
#: Upper bound per scanned chunk so the boot check stays in the millisecond
#: range even as the bundle grows.
_QUBIT_BUNDLE_SCAN_LIMIT = 15 * 1024 * 1024


def _repo_head_for_bundle_check() -> str:
    """Current source HEAD for the bundle-freshness comparison, else ``""``."""
    try:
        import subprocess as _sp
        root = Path(__file__).resolve().parents[1]
        out = _sp.run(["git", "rev-parse", "HEAD"], cwd=str(root),
                      capture_output=True, text=True, timeout=10)
        head = (out.stdout or "").strip()
        return head if out.returncode == 0 and len(head) == 40 else ""
    except Exception:
        return ""


#: Frontend source trees that make a bundle stale when they change after
#: the build. Backend-only commits must never flag the bundle.
_QUBIT_BUNDLE_SOURCE_PATHS = ("frontend/qubit-web/src", "frontend/qubit-web/public",
                              "frontend/qubit-app", "frontend/qubit-shared")


def _frontend_changed_since(build_head: str) -> bool:
    """True when frontend sources changed between *build_head* and HEAD.

    Fail-open: any git error means "unknown", treated as unchanged — the
    token-global and asset checks above are the hard signals; HEAD drift
    without them is not worth paging the operator.
    """
    try:
        import subprocess as _sp
        root = Path(__file__).resolve().parents[1]
        out = _sp.run(["git", "diff", "--name-only", build_head, "HEAD", "--",
                       *_QUBIT_BUNDLE_SOURCE_PATHS],
                      cwd=str(root), capture_output=True, text=True, timeout=15)
        if out.returncode != 0:
            return False
        return bool((out.stdout or "").strip())
    except Exception:
        return False


def _strip_js_comments(text: str) -> str:
    """Remove ``//`` and ``/* */`` comments, respecting string literals.

    The bundle check looks for shipped CODE references (a comment merely
    mentioning a retired global must not flag the bundle). URLs inside
    strings (``https://…``) survive because comment starts are only honored
    outside quotes; template-literal interpolations are not parsed — a hit
    inside ``${…}`` still counts, which is the safe direction.
    """
    out: List[str] = []
    i, n = 0, len(text)
    quote = ""
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if quote:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(nxt)
                i += 2
                continue
            if ch == quote:
                quote = ""
            i += 1
            continue
        if ch in ("'", '"', "`"):
            quote = ch
            out.append(ch)
            i += 1
            continue
        if ch == "/" and nxt == "/":
            while i < n and text[i] != "\n":
                i += 1
            continue
        if ch == "/" and nxt == "*":
            i += 2
            while i < n and not (text[i] == "*" and i + 1 < n and text[i + 1] == "/"):
                i += 1
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def check_qubit_bundle(dist_dir) -> Dict[str, Any]:
    """Inspect the served Qubit dashboard bundle for serving hazards.

    Pure function of the directory (no server state) so tests can drive it
    against fixture trees. Flags: a missing/unreadable ``index.html``,
    referenced ``assets/*`` files absent from disk, shipped ``*.js`` still
    reading the retired session-token global (cannot authenticate — rebuild
    from current source), no shipped chunk reading the current global, and a
    ``build-info.json`` source HEAD that differs from this checkout
    (best-effort; skipped when git is unavailable).
    """
    issues: List[str] = []
    dist = Path(dist_dir)
    index = dist / "index.html"
    try:
        html = index.read_text(encoding="utf-8")
    except OSError:
        return {"ok": False,
                "issues": [f"dashboard bundle has no readable index.html at {index}"],
                "has_token_global": False, "has_legacy_global": False,
                "missing_assets": [], "build_head": "", "repo_head": ""}
    import re as _re
    refs = sorted(set(_re.findall(r'''(?:src|href)=["']([^"']+)["']''', html)))
    missing = [r.lstrip("/") for r in refs
               if r.startswith(("assets/", "/assets/"))
               and not (dist / r.lstrip("/")).is_file()]
    if missing:
        issues.append(f"bundle index references {len(missing)} missing asset(s): "
                      + ", ".join(missing[:5]))
    legacy_hits: List[str] = []
    token_hits = 0
    for chunk in sorted(dist.rglob("*.js")):
        if chunk.suffixes[-2:] == [".js", ".map"] or chunk.name.endswith(".map"):
            continue
        try:
            if chunk.stat().st_size > _QUBIT_BUNDLE_SCAN_LIMIT:
                continue
            text = chunk.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        code = _strip_js_comments(text)
        if _QUBIT_BUNDLE_LEGACY_GLOBAL in code:
            try:
                rel = str(chunk.relative_to(dist))
            except ValueError:
                rel = chunk.name
            legacy_hits.append(rel)
        if _QUBIT_BUNDLE_TOKEN_GLOBAL in code:
            token_hits += 1
    if legacy_hits:
        issues.append(f"bundle predates the session-token rename "
                      f"({_QUBIT_BUNDLE_LEGACY_GLOBAL} in "
                      + ", ".join(legacy_hits[:5]) + "): it cannot authenticate; "
                      "rebuild frontend/qubit-web")
    if not token_hits:
        issues.append(f"no shipped chunk reads {_QUBIT_BUNDLE_TOKEN_GLOBAL}: "
                      "the dashboard cannot authenticate; rebuild frontend/qubit-web")
    build_head = ""
    try:
        import json as _json
        info = _json.loads((dist / "build-info.json").read_text(encoding="utf-8"))
        if isinstance(info, dict):
            build_head = str(info.get("source_head") or "")
    except (OSError, ValueError):
        build_head = ""
    repo_head = _repo_head_for_bundle_check()
    if build_head and build_head != "unknown" and repo_head and build_head != repo_head:
        # Backend-only commits must not flag the bundle: compare only the
        # frontend sources. (2026-10-17: a webui.py-only fix commit kept
        # warning after a fresh build.)
        if _frontend_changed_since(build_head):
            issues.append(f"bundle built from {build_head[:12]} but frontend "
                          f"sources changed since (checkout {repo_head[:12]}): "
                          "rebuild frontend/qubit-web")
    return {"ok": not issues, "issues": issues,
            "has_token_global": token_hits > 0,
            "has_legacy_global": bool(legacy_hits),
            "missing_assets": missing, "build_head": build_head,
            "repo_head": repo_head}


def token_ok(cfg_token: str, header_token: str,
             query_token_present: bool) -> tuple[bool, str]:
    """Packet 1B auth contract. Query-string tokens are ALWAYS rejected.
    With no configured token only loopback callers may pass (caller checks
    peer address); with a configured token the X-Api-Token header must match.

    The comparison is constant-time: a byte-by-byte early-exit comparison on a
    credential leaks its matching prefix through timing to a caller that can
    make repeated requests. ``hmac.compare_digest`` compares the full value
    regardless of where the first difference is.
    """
    if query_token_present:
        return False, "query-token-rejected"
    if not cfg_token:
        return True, "loopback-open"
    try:
        ok = hmac.compare_digest(
            str(header_token or "").encode("utf-8"),
            str(cfg_token).encode("utf-8"))
    except (TypeError, ValueError, UnicodeError):
        ok = False
    return ok, ("ok" if ok else "bad-or-missing-header")


def cors_headers_for(allowed_origins, request_origin: str) -> list:
    """Configured-origin CORS: no header without an exact configured match."""
    origins = [o for o in (allowed_origins or []) if o and o != "*"]
    if request_origin and request_origin in origins:
        return [("Access-Control-Allow-Origin", request_origin),
                ("Access-Control-Allow-Headers", "Content-Type, X-Api-Token"),
                ("Access-Control-Allow-Methods", "GET, POST, OPTIONS"),
                ("Vary", "Origin")]
    return []


#: The live listener, published so the SIGTERM handler can reach it and
#: detach in-flight PTYs before shutdown destroys a running turn.
CURRENT_SERVER: Optional["WebUI"] = None


class WebUI:
    """Thin HTTP layer around the orchestrator's processing pipeline."""

    def __init__(self, orchestrator: Any, host: Optional[str] = None, port: int = 8890,
                 asr_factory: Any = None, tts: Any = None,
                 state_dir: Optional[Path] = None) -> None:
        self.orch = orchestrator
        cfg = getattr(orchestrator, "cfg", None) if orchestrator is not None else None
        cfg_host = cfg.get("webui", "host") if cfg is not None else None
        allow_lan = cfg.get("webui", "allow_lan", default=False) if cfg is not None else False
        requested_host = host or cfg_host or "127.0.0.1"
        # Safe default: a non-loopback bind is honoured only after an explicit
        # ``webui.allow_lan: true`` opt-in. A copied/stale ``host: 0.0.0.0``
        # alone must never expose the session-token bootstrap to the LAN.
        from . import config as _config_mod
        self.host = _config_mod.resolve_webui_bind_host(requested_host, allow_lan)
        if self.host != requested_host:
            log.warning(
                "webui.host %r is not loopback and webui.allow_lan is not true; "
                "binding %s instead (set webui.allow_lan: true and webui.token "
                "to opt in to LAN access)", requested_host, self.host)
            log_event("webui.host.loopback_default",
                      requested=str(requested_host), bound=self.host)
        self.port = port
        self.feed = ActivityFeed()
        self._asr_factory = asr_factory or _default_asr_factory(orchestrator)
        self._tts = tts
        self._state_dir = state_dir or Path("/tmp")
        # Point the vendored Qubit backend at the single Qubit-owned runtime
        # home for THIS instance's config (``cfg.state_dir()/runtime``) before
        # the in-process bridge starts. Never the operator's real ~/.hermes and
        # never a second ``<state>/qubit`` home: the CLI, dashboard bridge, and
        # voice must all open the exact same state.db/kanban.db (audit A8),
        # and PRB-03 requires the home to follow ``cfg.state_dir()``.
        try:
            from . import qubit_asgi as _HA
            from . import qubit_runtime as _HR
            _HA.set_home(str(_HR.runtime_home_for_cfg(
                getattr(self.orch, "cfg", None))))
        except Exception:
            pass
        # pre-seed the live feed from the persisted event journal so the
        # dashboard reflects everything (mic loop, taps, typed, web, history)
        self.feed.load_history(self._state_dir / "events.jsonl", limit=200)
        self._asr = None
        self._asr_lock = threading.Lock()
        self._server: Optional[ThreadingHTTPServer] = None
        #: Accepted sockets for keep-alive connections. ThreadingHTTPServer's
        #: handler threads are daemons, so server_close() does not join them and
        #: an idle persistent socket would survive stop(); tracking lets
        #: WebUI.stop() shut those sockets down and let the threads exit.
        self._active_connections: set = set()
        self._active_lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._pending: Dict[str, Dict[str, Any]] = {}
        self._pending_lock = threading.Lock()
        self._results: Dict[str, Dict[str, Any]] = {}
        self._result_lock = threading.Lock()
        # Dashboard frontend: optional webui.frontend_dir config key is honored
        # ONLY when it is a current (VERSION-matched) checkout; a stale or
        # unversioned external frontend safely falls back to the repository
        # frontend so the current Packet 8E Websites/Permissions UI is served.
        self._frontend_dir, self._use_frontend_dir, self._frontend_stale, \
            self._frontend_version, self._frontend_active = frontend_status(
                orchestrator.cfg.get("webui", "frontend_dir")
                if orchestrator is not None else None)
        if getattr(self, "_frontend_stale", False):
            log_event("webui.frontend.stale",
                      configured=bool(orchestrator is not None and
                                      orchestrator.cfg.get("webui", "frontend_dir")),
                      version=self._frontend_version, active="repo",
                      detail="configured webui.frontend_dir is stale, unversioned, "
                              "or version-mismatched; serving the repository "
                              "frontend (Packet 8E safe fallback)")
        # Served Qubit bundle freshness: a dist built from pre-rename source
        # reads a session-token global the server no longer emits, so every
        # API read 401s (and pages render empty) with no server-side error.
        # Fail-open serving with a loud boot record, never a silent outage.
        # The whole block is guarded: a guard that can kill boot is worse
        # than no guard (2026-10-17: self._qubit_dist() is a HANDLER method,
        # absent on WebUI — calling it here threw AttributeError out of
        # __init__ and the dashboard never listened).
        try:
            from . import resources as _bundle_resources
            _bundle_dist = _bundle_resources.resource_path("frontend/qubit-dist")
            self._bundle_check = check_qubit_bundle(_bundle_dist)
            if not self._bundle_check.get("ok"):
                _bundle_detail = "; ".join(
                    self._bundle_check.get("issues", []))[:500]
                log.warning("webui.dashboard_bundle STALE/BROKEN: %s",
                            _bundle_detail)
                log_event("webui.dashboard_bundle.stale",
                          detail=_bundle_detail, dist=str(_bundle_dist))
        except Exception as _exc:  # noqa: BLE001 - the check must not break boot
            import traceback as _tb
            self._bundle_check = {"ok": False, "issues": [
                f"bundle check failed: {type(_exc).__name__}: {_exc}"]}
            log.warning("webui.dashboard_bundle check errored (serving anyway): %s",
                        _tb.format_exc(limit=3)[-300:])
        # optional shared secret for tunneled/external access (config: webui.token)
        self.api_token: str = orchestrator.cfg.get("webui", "token", default="") if orchestrator is not None else ""
        # Office-app load nonce (the forged-Referer close). A Referer header is
        # caller-supplied, so `Referer: .../plugin-apps/qubit-office/habblaud/`
        # on a bare curl read real office transcripts. The nonce is a
        # server-issued, per-document, expiring secret delivered as an
        # HttpOnly cookie when the office document is served, and echoed back
        # automatically on the app's own same-origin fetches AND its
        # EventSource (both send cookies). A blind local process with no live
        # nonce is refused; see `_issue_office_nonce` / `_office_nonce_ok`.
        self._office_nonces: Dict[str, float] = {}
        self._office_nonce_lock = threading.Lock()
        self.allowed_origins = orchestrator.cfg.get("webui", "allowed_origins", default=[]) if orchestrator is not None else []
        # Qubit terminal WebSocket (/agent/api/pty): one upgrade path on THIS
        # listener, no second server. Lazily constructed so the module (and the
        # vendored fork) load only when /chat actually opens a terminal.
        self._pty_ws: Optional[Any] = None
        # Qubit-dialect RPC WebSocket (/agent/api/gateway/ws): the D2 adapter
        # on the SAME listener, sharing the one ticket authority. Lazy.
        self._rpc_ws: Optional[Any] = None
        self._events_ws: Optional[Any] = None
        # Streaming-STT WebSocket (/agent/api/audio/stt/ws): live local
        # transcription on the SAME listener + ticket authority. Lazy.
        self._stt_ws: Optional[Any] = None
        _sd = state_dir or Path("/tmp")
        try:
            from .approvals import ApprovalJournal
            self.approvals = ApprovalJournal(_sd / "approvals.jsonl")
        except Exception:
            self.approvals = None
        # Packet 2B: typed event stream (journal + hub + run coordination).
        # Additive: the legacy events.jsonl activity journal is untouched.
        self._events_hub: Optional[Any] = None
        try:
            from .events import EventHub, EventJournal, make_event, resync_frame
            from .events.runs import RunCoordinator, StateTracker
            typed = EventJournal(_sd / "typed-events.jsonl")
            self._events_hub = EventHub(typed)
            # Hand the hub to the shared ``cfg`` so a ``/qubit-chat`` turn
            # (chat_transport -> agent.run_agent_turn) can republish the
            # vendored tool-progress feed as CUSTOM frames without a second
            # mechanism: the same object reaches dispatch, the turn, and here.
            # Best-effort — a cfg that forbids attributes just skips the panel.
            try:
                if orchestrator is not None:
                    orchestrator.cfg._qubit_chat_hub = self._events_hub
                    orchestrator.cfg._qubit_chat_make_event = make_event
            except Exception:  # noqa: BLE001 - producer wiring is optional
                log.debug("chat progress sink attach failed", exc_info=True)
            self.runs = RunCoordinator(
                self._events_hub,
                abort_hook=self._abort_hook_for_cancel())
            self.state_tracker = StateTracker(self._events_hub)
            if self.approvals is not None:
                hub = self._events_hub

                def _approval_sink(name: str, item: Any) -> None:
                    hub.publish(make_event(
                        "CUSTOM", name=name,
                        value={"approval_id": item.id,
                               "capability": item.capability,
                               "state": item.state,
                               "decision": item.decision}))

                self.approvals.event_sink = _approval_sink
        except Exception:
            log.exception("typed event stream init failed; SSE disabled")
            self._events_hub = None
            self.runs = None
            self.state_tracker = None

    def _abort_hook_for_cancel(self):
        """Best-effort hook: dashboard cancel also aborts the active task."""
        orch = self.orch

        def _hook(run_id: str) -> None:
            task = getattr(orch, "task", None)
            if task is not None and getattr(task, "run_id", None) == run_id \
                    and getattr(task, "active", False):
                abort = getattr(orch, "_abort_task", None)
                if abort is not None:
                    abort("dashboard-cancel")
        return _hook

    # -- Packet 2B repair: orchestrator -> typed stream integration hooks --

    def typed_task_started(self, session_key: str, run_id: str,
                           description: str = "", **_extra: Any) -> None:
        """RUN_STARTED + baseline snapshot for a real dispatched task."""
        if self.runs is None or not run_id:
            return
        self.runs.start(run_id, thread_id=session_key or "task")
        self.state_tracker.snapshot(
            run_id, {"stage": "running", "description": description[:200]})

    def typed_task_finished(self, session_key: str, run_id: str,
                            description: str = "", status: str = "ok",
                            detail: str = "", **_extra: Any) -> None:
        """Terminal event + final state delta for a real task result."""
        if self.runs is None or not run_id:
            return
        ok = status == "ok"
        self.state_tracker.update(run_id, {
            "stage": "done" if ok else "failed", "status": status})
        if ok:
            self.runs.finish(run_id, result={"status": status,
                                             "reply_len": len(detail)})
        else:
            self.runs.fail(run_id, message=detail[:300] or f"task {status}",
                           code=status)

    def typed_task_cancelled(self, session_key: str, run_id: str,
                             reason: str = "user", **_extra: Any) -> None:
        """Idempotent RUN_CANCELLED (single terminal, restart-safe)."""
        if self.runs is None:
            return
        self.runs.cancel(run_id, reason=reason)

    @property
    def pty_ws(self) -> Any:
        """The single PTY-WebSocket authority for this listener (lazy)."""
        srv = getattr(self, "_pty_ws", None)
        if srv is None:
            from . import pty_ws as _pty
            srv = _pty.PtyWsServer(
                cfg=(self.orch.cfg if self.orch is not None else None))
            self._pty_ws = srv
        return srv

    @property
    def rpc_ws(self) -> Any:
        """The single Qubit-dialect RPC-WebSocket authority (D2).

        Shares the listener's one PTY ticket store (single-use, single
        authority) so an RPC socket consumes a scoped ticket minted over the
        authenticated HTTP route; no second listener or ticket authority."""
        srv = getattr(self, "_rpc_ws", None)
        if srv is None:
            from .gateway import rpc_ws as _rw
            srv = _rw.RpcWsServer(
                cfg=(self.orch.cfg if self.orch is not None else None),
                tickets=self.pty_ws.tickets)
            self._rpc_ws = srv
        return srv

    @property
    def events_ws(self) -> Any:
        """The ``/api/events`` subscriber WebSocket authority for this listener.

        Upstream parity: the dashboard sidebar dials ``/api/events`` as a
        WebSocket. It fans out the SAME typed event records the SSE feed
        (``/api/events/stream``) carries, from the one EventHub, so both
        transports share a single durable order. Shares the listener's one
        ticket store for the ticket-auth path."""
        srv = getattr(self, "_events_ws", None)
        if srv is None:
            from .events_ws import EventsWsServer
            srv = EventsWsServer(
                hub=getattr(self, "_events_hub", None),
                tickets=self.pty_ws.tickets,
                estop=self._estop_engaged_probe)
            self._events_ws = srv
        return srv

    def _estop_engaged_probe(self) -> bool:
        """Best-effort e-stop read, matching ``stt_ws``'s authority.

        Fails CLOSED to "not engaged" only when the broker itself is
        unimportable; a broker that answers is authoritative."""
        try:
            from .broker import estop_engaged
            cfg = self.orch.cfg if self.orch is not None else None
            return bool(estop_engaged(cfg))
        except Exception:  # noqa: BLE001 - a missing broker never blocks a socket
            return False

    @property
    def stt_ws(self) -> Any:
        """The single streaming-STT WebSocket authority for this listener.

        Shares the listener's one ticket store (single-use, single authority);
        the socket drives the same local ASR backend as the HTTP transcribe
        route, so there is no second speech authority."""
        srv = getattr(self, "_stt_ws", None)
        if srv is None:
            from .stt_ws import SttWsServer
            srv = SttWsServer(
                cfg=(self.orch.cfg if self.orch is not None else None),
                tickets=self.pty_ws.tickets)
            self._stt_ws = srv
        return srv

    # -- lifecycle --------------------------------------------------------
    def start(self) -> None:
        loopback = self.host in ("127.0.0.1", "localhost", "::1")
        if not loopback and not self.api_token:
            raise RuntimeError(
                "webui refuses to start: non-loopback host "
                f"'{self.host}' requires webui.token (Packet 1B fail-closed)")
        handler = type("W", (WebUIHandler,), {})  # subclass per instance
        handler.app = self  # type: ignore[attr-defined]  # keep for direct class access
        self._server = ThreadingHTTPServer((self.host, self.port), handler)
        # FIX: 'W' object has no attribute 'feed' crash (2026-08-23 02:23:13)
        # WebUIHandler.app property returns self.server.app, not handler.app.
        # Without this, /api/reports -> self.app.feed fails with AttributeError.
        self._server.app = self  # type: ignore[attr-defined]
        self._thread = threading.Thread(target=self._server.serve_forever,
                                        daemon=True, name="webui-http")
        self._thread.start()
        if self.port:
            from .office_discovery import publish

            try:
                self._office_discovery = publish(self.orch.cfg, self.host, self.port)
            except Exception:
                log.warning("Qubit Office discovery could not start", exc_info=True)
        # Start the PTY reaper up front, not lazily on the first connect: the
        # terminals it retires are orphans whose browser is already gone, and
        # those never connect. Only when the PTY server already exists — this
        # must not spawn one just to reap it.
        pty = getattr(self, "_pty_ws", None)
        if pty is not None:
            try:
                pty.start_reaper()
            except Exception:
                log.exception("webui.start: pty start_reaper failed")
        log_event("webui.started", host=self.host, port=self.port)
        log.info("voice dashboard listening on http://%s:%s", self.host, self.port)
        self._prewarm_stt()
        self._prewarm_reads()

    def _prewarm_reads(self) -> None:
        """Warm the expensive read-only dashboard inventories after boot.

        The first browser load asks for skills/status/terminal profiles/model
        options/MCP/office and the System/Settings cards (gateway, approvals,
        model info, toolsets, update check, config) together. Those reads are
        cached for the poll window, but the first call is cold and can take
        seconds on a large profile (a 1.9 MB approvals journal, a full runtime
        config normalize, a systemd read, a model-metadata probe). Prime them
        in the background so the first page load does not pay that one-time
        scan. The proxy-first ``/api/config`` read is warmed through the same
        handler/bridge the browser uses, so starting the in-process ASGI bridge
        also moves off the request path. Never blocks the listener and never
        runs under pytest.
        """
        if os.environ.get("PYTEST_CURRENT_TEST"):
            return
        if os.environ.get("QUBIT_WEBUI_PREWARM", "1").strip().lower() in {"0", "off", "false", "no"}:
            return
        orch = self.orch
        if orch is None:
            return
        cfg = orch.cfg

        def _run() -> None:
            import time as _time
            from . import qubit_compat as compat

            # ``live`` checks answer a process/service snapshot that an
            # operator expects to move within seconds; they are refreshed on a
            # short cadence and cached with a slightly longer TTL so the next
            # page load always finds a hit. The ``slow`` inventories re-walk
            # files/registries and only need the long cadence.
            checks = (
                ("skills", compat.h_skills, "slow"),
                ("status", compat.h_status, "slow"),
                ("terminal_profiles", compat.h_terminal_profiles, "slow"),
                ("model_options", compat.h_model_options, "slow"),
                ("mcp_servers", compat.h_mcp_servers, "slow"),
                ("office_tower", compat.h_office_tower, "slow"),
                ("gateway", compat.h_gateway, "live"),
                ("approvals", compat.h_approvals_list, "live"),
                ("model_info", compat.h_model_info, "slow"),
                ("toolsets", compat.h_toolsets, "slow"),
                ("update_check", compat.h_qubit_update_check, "slow"),
                ("config", compat.h_config, "slow"),
            )
            interval = 240.0
            raw = os.environ.get("QUBIT_WEBUI_PREWARM_INTERVAL_S")
            if raw is not None:
                try:
                    interval = max(0.0, float(raw))
                except ValueError:
                    interval = 240.0
            live_interval = 20.0
            raw = os.environ.get("QUBIT_WEBUI_PREWARM_LIVE_INTERVAL_S")
            if raw is not None:
                try:
                    live_interval = max(0.0, float(raw))
                except ValueError:
                    live_interval = 20.0
            # A zero interval still runs the group once (the old contract),
            # then disables only that group; negative is treated as zero.
            slow_pending = True
            live_pending = True
            next_slow = 0.0
            next_live = 0.0
            while True:
                now = _time.monotonic()
                run_slow = slow_pending or (interval > 0 and now >= next_slow)
                run_live = live_pending or (
                    live_interval > 0 and now >= next_live)
                timings = {}
                for name, handler, group in checks:
                    if group == "live" and not run_live:
                        continue
                    if group == "slow" and not run_slow:
                        continue
                    started = _time.monotonic()
                    try:
                        handler(cfg, {}, {}, {})
                    except Exception:  # noqa: BLE001 - prewarm is best-effort
                        log.debug("webui.prewarm.reads %s failed", name, exc_info=True)
                    timings[name] = round((_time.monotonic() - started) * 1000, 1)
                if run_slow:
                    # The browser reads ``/api/config`` through the proxy-first
                    # vendored backend, not the compat handler; warm that exact
                    # path (and start the ASGI bridge off the request path).
                    try:
                        _backend_enabled = bool(cfg.get("webui", "qubit_backend",
                                                       default=True))
                    except Exception:  # noqa: BLE001 - config-less prewarm still runs
                        _backend_enabled = True
                    if _backend_enabled:
                        started = _time.monotonic()
                        try:
                            from . import qubit_asgi as _HA
                            if _HA.safe_to_proxy("GET", "/api/config") and \
                                    _proxied_read_cache_get(
                                        cfg, "GET", "/api/config", {}) is None:
                                _code, _hdrs, _body = _HA.call(
                                    "GET", "/api/config", query={},
                                    headers={"accept": "application/json"})
                                _proxied_read_cache_put(
                                    cfg, "GET", "/api/config", {},
                                    _code, _hdrs, _body)
                        except Exception:  # noqa: BLE001 - prewarm is best-effort
                            log.debug("webui.prewarm.reads config_proxy failed",
                                      exc_info=True)
                        timings["config_proxy"] = round(
                            (_time.monotonic() - started) * 1000, 1)
                if timings:
                    log_event("webui.prewarm.reads", timings=timings)
                if run_slow:
                    slow_pending = False
                    if interval > 0:
                        next_slow = now + interval
                if run_live:
                    live_pending = False
                    if live_interval > 0:
                        next_live = now + live_interval
                if interval <= 0 and live_interval <= 0:
                    return
                now = _time.monotonic()
                waits = []
                if interval > 0:
                    waits.append(max(0.05, next_slow - now))
                if live_interval > 0:
                    waits.append(max(0.05, next_live - now))
                _time.sleep(min(waits))

        threading.Thread(target=_run, daemon=True, name="read-prewarm").start()

    def _prewarm_stt(self) -> None:
        """Warm the configured STT engine in the background (non-blocking).

        Loading a streaming model is a one-time cost (Moonshine ~1 s,
        Nemotron 0.6B ~8 s); doing it at startup keeps the first utterance warm
        without delaying the listener. Policy: ``asr.prewarm`` (auto|false|<engine>).
        """
        orch = self.orch
        if orch is None:
            return
        try:
            policy = orch.cfg.get("asr", "prewarm", default="auto")
        except Exception:
            policy = "auto"
        if policy in (False, "false", "off", "none", ""):
            return

        def _run() -> None:
            try:
                from .asr.streaming import prewarm
                engine = None if policy in (True, "true", "auto") else str(policy)
                result = prewarm(orch.cfg, engine)
                log_event("stt.prewarm", ok=bool(result.get("ok")),
                          engine=str(result.get("engine") or engine or "auto"),
                          load_ms=result.get("load_ms"),
                          code=str(result.get("code") or ""))
            except Exception:
                log.exception("stt prewarm failed (non-fatal)")
            # A native abort inside sherpa-onnx/ONNX Runtime is NOT a Python
            # exception, so the handler above cannot catch it: the call has been
            # observed to kill the whole process ("Fatal Python error: Aborted"
            # inside OnlineRecognizer.from_transducer) when the load runs under
            # heavy load. Running it on a bare thread means ANY process that
            # constructs WebUI -- including a pytest run -- is abortable by a
            # background warm-up. Threads do not contain a hard abort, so the
            # only durable containment is to not start the warm-up where it is
            # not wanted.
            except BaseException as exc:  # noqa: BLE001 - widen beyond Exception
                log.warning("stt prewarm aborted: %s", exc)

        try:
            from . import qubit_runtime as _HR
            _under_test = _HR.under_test()
        except Exception:
            _under_test = False
        if _under_test:
            # Tests assert behaviour; a background model load adds nothing and
            # can abort the interpreter (native crash), taking the whole suite
            # with it. Opt in with QUBIT_STT_PREWARM_TEST=1 when deliberately
            # exercising the real engine.
            import os as _os
            if _os.environ.get("QUBIT_STT_PREWARM_TEST") != "1":
                log_event("stt.prewarm", ok=True, engine="skipped",
                          code="UNDER_TEST")
                return

        threading.Thread(target=_run, daemon=True, name="stt-prewarm").start()

    def _close_active_connections(self) -> None:
        """Shut down accepted sockets so keep-alive handler threads exit."""
        import socket as _socket

        with self._active_lock:
            conns = list(self._active_connections)
            self._active_connections.clear()
        for conn in conns:
            try:
                conn.shutdown(_socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                conn.close()
            except OSError:
                pass

    def stop(self) -> None:
        office_discovery = getattr(self, "_office_discovery", None)
        if office_discovery is not None:
            self._office_discovery = None
            try:
                office_discovery.close()
            except Exception:
                log.warning("Qubit Office discovery could not stop cleanly", exc_info=True)
        # Packet 8K closure: wake and close every event-stream subscriber FIRST
        # so in-flight SSE handler threads exit their drain loop instead of
        # blocking server_close() (ThreadingHTTPServer joins handler threads
        # when block_on_close is set; an open stream would otherwise stall the
        # accept loop and the test suite in selectors.py).
        pty = getattr(self, "_pty_ws", None)
        if pty is not None:
            try:
                # Detach, do not cancel: a terminal whose turn is still running
                # (unattended work) must outlive this listener so the operator
                # finds it continued instead of having to retype `continue`.
                pty.detach_all()
            except Exception:
                log.exception("webui.stop: pty detach_all failed")
            # Detaching is only half the contract: the detached terminal is
            # retired by the idle reaper, and a stopped listener accepts no
            # connections to trigger it. Without this the reaper thread keeps
            # the terminals (and their session leases) alive for the life of
            # the process.
            try:
                pty.stop_reaper()
            except Exception:
                log.exception("webui.stop: pty stop_reaper failed")
        hub = getattr(self, "_events_hub", None)
        if hub is not None:
            try:
                hub.close_all()
            except Exception:
                log.exception("webui.stop: event hub close_all failed")
        if self._server is not None:
            self._server.shutdown()
            # Persistent (HTTP/1.1 keep-alive) handler threads block waiting for
            # the next request on their accepted socket. They are daemons, so
            # server_close() will not join them and the sockets would linger.
            # Shut them down explicitly; a blocked read wakes with EOF.
            self._close_active_connections()
            # server_close() is required to actually release the listening
            # socket; shutdown() alone leaves it open (ResourceWarning + a real
            # fd leak across start/stop cycles in a long-lived process).
            self._server.server_close()
        th = getattr(self, "_thread", None)
        if th is not None and th is not threading.current_thread():
            th.join(timeout=2.0)

    # -- public API -------------------------------------------------------
    def status(self) -> Dict[str, Any]:
        task = self.orch.task
        busy = bool(getattr(task, "active", False)) or bool(getattr(self.orch, "_web_active", 0))
        shared_len = 0
        sticky = ""
        try:
            shared_len = len(self.orch.shared.recent(limit=200)) if hasattr(self.orch, "shared") else 0
        except Exception:
            pass
        try:
            sticky = self.orch.sticky_route.target() if hasattr(self.orch, "sticky_route") else ""
        except Exception:
            pass
        return {
            "bridge": "up",
            "route": getattr(self.orch, "_route", "unknown"),
            "task_active": bool(getattr(task, "active", False)),
            "busy": busy,
            "web_active": int(getattr(self.orch, "_web_active", 0)),
            "port": self.port,
            "uptime_s": round(time.time() - getattr(self.orch, "_t0", time.time()), 1),
            "shared_items": shared_len,
            "sticky_route": sticky,
            "tts": getattr(getattr(self.orch, "_tts", None), "name", "") if hasattr(self.orch, "_tts") else "",
            "awaiting_input": bool(self.orch._needs_answer()) if hasattr(self.orch, "_needs_answer") else False,
            # Mic signal self-check from startup (typed HEALTHY/SILENT/DEGRADED/
            # UNAVAILABLE) so the dashboard shows a silent mic at a glance.
            "mic": getattr(self.orch, "_mic_selfcheck", None),
            "frontend": {
                "version": getattr(self, "_frontend_version", ""),
                "active": getattr(self, "_frontend_active", "repo"),
                "stale": bool(getattr(self, "_frontend_stale", False)),
                "configured": bool(getattr(getattr(self.orch, "cfg", None), "get", None) and
                                  self.orch.cfg.get("webui", "frontend_dir")),
                "bundle": getattr(self, "_bundle_check", {"ok": True, "issues": []}),
            },
        }

    def interrupt(self, mode: str = "interrupt") -> None:
        """Dashboard interrupt (tap the orb while assistant is speaking or
        a task is running). Mirrors the Ctrl-key barge-in.

        mode='interrupt' — single tap: stops TTS, pauses the task, announces
                           'Paused. Go ahead.' so the user can re-direct.
        mode='stop'     — double tap: full stop without announcement (like Esc).
        """
        self.orch._interrupt_task(announce=(mode == "interrupt"))

    def submit_text(self, text: str) -> str:
        """Type-in path: same pipeline as voice but no ASR step."""
        rid = uuid.uuid4().hex[:12]
        with self._pending_lock:
            self._pending[rid] = {"created": time.time()}
        self.feed.push({"kind": "user", "text": text, "route": "input"})

        def _run() -> None:
            try:
                t0 = time.time()
                result = self.orch.process_web_utterance(text)
                result["latency_s"] = round(time.time() - t0, 2)
                # conversation/local replies are "spoken" through speak() which
                # records into _web_spoken in web mode — surface that text
                # (same fallback as the voice path).
                # Prefer per-request spoken (isolated, no race) over legacy global _web_spoken
                _ctx = self.orch._cur_ctx() if hasattr(self.orch, "_cur_ctx") else None
                spoken = list(_ctx.spoken) if _ctx is not None and getattr(_ctx, "spoken", None) else (getattr(self.orch, "_web_spoken", None) or [])
                spoken_text = " ".join(x for x in spoken if x).strip()
                if not result.get("summary") and spoken_text:
                    # spoken_text IS the reply when _WebCtx already has summary (avoid overwrite)
                    if _ctx is not None and getattr(_ctx, "summary", None):
                        result["summary"] = _ctx.summary
                        result["reply"] = _ctx.summary
                    else:
                        result["summary"] = spoken_text
                        result["reply"] = spoken_text
                # synthesize the reply audio (same as the voice path)
                summary = result.get("summary") or ""
                # If the bridge speaks on the PC speakers (speak_web_locally), do NOT
                # also hand the browser an audio_b64 to play -> that's the "responds
                # twice" bug. The dashboard shows the text only.
                speak_locally = self._speak_locally()
                if summary and not speak_locally:
                    try:
                        wav = self._synthesize(summary)
                        result["audio_b64"] = base64.b64encode(wav).decode()
                    except Exception as exc:
                        log_event("webui.tts.failed", error=str(exc)[:160])
                else:
                    result["audio_b64"] = None
                result["awaiting_input"] = bool(self.orch._needs_answer()) if hasattr(self.orch, "_needs_answer") else False
            except Exception as exc:
                log.exception("webui type worker failed")
                log_event("webui.type.error", error=str(exc)[:200])
                result = {"text": text, "route": "error",
                          "summary": "Something went wrong.",
                          "reply": "", "events": [],
                          "audio_b64": None, "latency_s": 0.0}
            with self._result_lock:
                self._results[rid] = result
            with self._pending_lock:
                self._pending.pop(rid, None)
            self._prune_results()

        threading.Thread(target=_run, daemon=True, name=f"webui-type-{rid}").start()
        return rid

    def submit_talk(self, pcm: bytes, rate: int = PCM_RATE) -> str:
        """Start a voice roundtrip in the background; returns a request id.

        The browser gets the id instantly (fast ack), then polls
        /api/result/<id>. The heavy work (ASR -> route -> worker
        -> local summary -> TTS) runs on a worker thread so the phone UI
        never blocks on a 30s Perplexity search. ``rate`` is the browser's
        ACTUAL AudioContext sample rate (defaults to the 16 kHz contract).
        """
        rid = uuid.uuid4().hex[:12]
        with self._pending_lock:
            self._pending[rid] = {"created": time.time()}

        def _run() -> None:
            try:
                result = self.handle_talk(pcm, rate=rate)
            except Exception as exc:
                log.exception("webui talk worker failed")
                log_event("webui.talk.error", error=str(exc)[:200])
                result = {"text": "", "route": "error",
                          "summary": "Something went wrong.",
                          "reply": "", "events": [],
                          "audio_b64": None, "latency_s": 0.0}
            with self._result_lock:
                self._results[rid] = result
            with self._pending_lock:
                self._pending.pop(rid, None)
            self._prune_results()

        threading.Thread(target=_run, daemon=True, name=f"webui-talk-{rid}").start()
        return rid

    def _prune_results(self, keep: int = 50) -> None:
        """Bound the in-memory result map so the web server never grows unbounded."""
        with self._result_lock:
            if len(self._results) > keep:
                for k in list(self._results)[:-keep]:
                    self._results.pop(k, None)

    def result(self, rid: str) -> Dict[str, Any]:
        """Poll endpoint: pending -> {"status": "pending"} until done."""
        with self._pending_lock:
            pending = rid in self._pending
        if pending:
            return {"status": "pending", "request_id": rid}
        with self._result_lock:
            r = self._results.get(rid)
        if r is None:
            return {"status": "unknown", "request_id": rid}
        return {"status": "done", "request_id": rid, **r}

    def item(self, item_id: str) -> Optional[Dict[str, Any]]:
        return self.feed.get(item_id)

    def _prune_old_events(self, max_age_days: int = 90) -> int:
        """Delete events.jsonl entries older than max_age_days. Returns removed count."""
        import time
        path = self.orch.cfg.state_dir() / "events.jsonl" if self.orch and self.orch.cfg else Path("/tmp") / "events.jsonl"
        # Stream line-by-line instead of materialising the whole journal: a
        # 361 MB journal used to be copied into memory (twice) just to drop
        # old rows.
        from .journal_io import iter_lines
        cutoff = time.time() - max_age_days * 86400
        removed = 0
        tmp = path.with_suffix(".tmp")
        try:
            with tmp.open("w", errors="replace") as out:
                for l in iter_lines(path):
                    try:
                        ev = __import__("json").loads(l)
                        ts = float(ev.get("ts") or 0)
                        if ts and ts < cutoff:
                            removed += 1
                            continue
                    except Exception:
                        pass
                    out.write(l + "\n")
            if removed:
                tmp.replace(path)
                try:
                    self.feed.load_history(path, limit=200)
                except Exception:
                    pass
            else:
                try:
                    tmp.unlink()
                except OSError:
                    pass
        except OSError:
            try:
                tmp.unlink()
            except OSError:
                pass
            return 0
        return removed

    def logs(self, limit: int = 200, q: str = "", since: float = 0.0) -> List[Dict[str, Any]]:
        path = self.orch.cfg.state_dir() / "events.jsonl" if self.orch and self.orch.cfg else Path("/tmp") / "events.jsonl"
        from .journal_io import tail_lines
        # Read a bounded tail: enough for the requested page even with a query
        # filter, without copying the full journal into memory.
        want = max(limit * 6, 6000)
        lines = tail_lines(path, max_bytes=max(2_000_000, want * 400),
                           limit=want)
        out: List[Dict[str, Any]] = []
        ql = q.lower() if q else ""
        for l in lines:
            try:
                ev = json.loads(l)
            except Exception:
                continue
            if since and float(ev.get("ts") or 0) <= since:
                continue   # exclusive watermark: never re-send the boundary item
            if ql and ql not in json.dumps(ev).lower():
                continue
            out.append(ev)
        return out[-limit:]

    def handle_talk(self, pcm: bytes, rate: int = PCM_RATE) -> Dict[str, Any]:
        """Full voice roundtrip: PCM -> text -> route -> summary -> TTS.

        ``rate`` is the browser's ACTUAL AudioContext sample rate. The audio is
        resampled to the 16 kHz ASR contract when needed, gated for energy
        (near-silence is rejected before ASR so it cannot hallucinate text), and
        only genuine speech is bounded-normalized.
        """
        t0 = time.time()
        if rate != PCM_RATE:
            try:
                pcm = resample_pcm_int16(pcm, rate)
            except Exception as exc:
                log_event("webui.talk.resample.error", error=str(exc)[:120])
                rate = PCM_RATE
        n_samples = len(pcm) // 2
        min_samples = max(800, int(PCM_RATE * 0.1))  # 100ms @16k
        if n_samples < min_samples:
            return self._typed_talk(
                "I didn't catch that. The recording was too short — please try again.",
                "SHORT", t0, push=True)
        rms = pcm_rms(pcm)
        if rms < self._web_min_rms():
            # Bounded energy/silence gate BEFORE ASR: pure or near-silent audio
            # must never reach the recognizer (it invents "thank you" on noise).
            log_event("webui.talk.no_speech", rms=round(rms, 5),
                      samples=n_samples)
            return self._typed_talk(
                "No speech detected. Please speak clearly into the microphone "
                "and try again.", "NO_SPEECH", t0, push=True, rms=rms)
        # Only real speech is normalized, with a bounded gain (never amplify
        # silence into speech — silence was already rejected above).
        pcm = normalize_int16_bounded(pcm)
        wav = pcm_to_wav(pcm)
        wav_path = self._state_dir / f"webui-{uuid.uuid4().hex[:10]}.wav"
        wav_path.write_bytes(wav)
        try:
            transcript = self._transcribe(wav_path)
        finally:
            try:
                wav_path.unlink(missing_ok=True)
            except Exception:
                pass
        text = (transcript.text or "").strip() if transcript else ""
        self.feed.push({"kind": "user", "text": text or "(no speech)", "route": "input"})
        if not text:
            return self._typed_talk("I couldn't hear you. Try again.",
                                    "NO_TRANSCRIPT", t0, push=False)
        result = self.orch.process_web_utterance(text)
        self.feed.push({"kind": "routing", "text": text, "route": result.get("route", ""),
                        "conf": result.get("confidence", "")})
        # summarize + speak the FINAL reply (never the raw tool output).
        # Prefer the text the orchestrator actually "spoke" in web mode
        # (recorded in _web_spoken — acks, summaries, fallbacks); fall back
        # to the routing result.
        # Per-request spoken: isolated so concurrent EN/RO don't swap
        _ctx2 = self.orch._cur_ctx() if hasattr(self.orch, "_cur_ctx") else None
        spoken2 = list(_ctx2.spoken) if _ctx2 is not None and getattr(_ctx2, "spoken", None) else (getattr(self.orch, "_web_spoken", None) or [])
        spoken_text = " ".join(x for x in spoken2 if x).strip()
        summary = (_ctx2.summary if _ctx2 is not None and getattr(_ctx2, "summary", None) else "") or result.get("summary") or result.get("reply") or spoken_text or text
        audio_b64 = None
        events: List[Dict[str, Any]] = []
        # If the bridge speaks on the PC speakers (speak_web_locally), don't also
        # hand the browser audio_b64 -> that's the "responds twice" bug.
        speak_locally = self._speak_locally()
        if summary and not speak_locally:
            events.append({"kind": "meta", "text": result.get("route", "route")})
            try:
                wav = self._synthesize(summary)
                audio_b64 = base64.b64encode(wav).decode()
            except Exception as exc:
                log_event("webui.tts.failed", error=str(exc)[:160])
        self.feed.push({"kind": "done", "text": text, "summary": summary,
                        "route": result.get("route", ""),
                        "latency_s": round(time.time() - t0, 2)})
        awaiting = bool(self.orch._needs_answer()) if hasattr(self.orch, "_needs_answer") else False
        return {
            "text": text,
            "route": result.get("route", ""),
            "confidence": result.get("confidence", ""),
            "summary": summary,
            "events": events,
            "audio_b64": audio_b64,
            "latency_s": round(time.time() - t0, 2),
            "awaiting_input": awaiting,
        }

    # -- internals ---------------------------------------------------------
    def _web_min_rms(self) -> float:
        """Energy floor for the dashboard PCM gate (float [-1,1] RMS scale)."""
        try:
            return float(self.orch.cfg.get("asr", "web_min_rms", default=0.0008))
        except Exception:
            return 0.0008

    def _typed_talk(self, summary: str, reason: str, t0: float, *,
                    push: bool, rms: Optional[float] = None) -> Dict[str, Any]:
        """Typed no-speech / too-short result with a clear recovery message.

        ``push`` records a redacted feed entry so the user sees a reason, and
        ``reason`` gives the dashboard a machine-readable typed outcome.
        """
        if push:
            self.feed.push({"kind": "user", "text": "(no speech)",
                            "route": "input", "reason": reason})
        out: Dict[str, Any] = {
            "text": "", "route": "none", "summary": summary, "reason": reason,
            "events": [], "audio_b64": None,
            "latency_s": round(time.time() - t0, 2),
        }
        if rms is not None:
            out["rms"] = round(rms, 5)
        return out

    def _speak_locally(self) -> bool:
        """True when the bridge plays TTS on the PC speakers (webui.speak_web_locally).
        When true, the dashboard must NOT also autoplay audio_b64 (responds twice)."""
        try:
            return bool(self.orch.cfg.get("webui", "speak_web_locally", default=False))
        except Exception:
            return True

    def _transcribe(self, wav_path: Path):
        with self._asr_lock:
            # Reuse the bridge's OWN ASR instance when it's loaded: the model
            # (parakeet, ~640MB) is already warm and thread-safe (internal
            # lock) — avoids loading a second copy from disk (~10s on the
            # slow Kingston SSD + extra RAM). Fall back to a private instance
            # only when the bridge has no ASR (mic-only edge cases).
            orch_asr = getattr(self.orch, "_asr", None)
            if orch_asr is not None and getattr(orch_asr, "_recognizer", None) is not None:
                return orch_asr.transcribe(wav_path)
            if self._asr is None:
                self._asr = self._asr_factory()
                self._asr.load()
            return self._asr.transcribe(wav_path)

    def _synthesize(self, text: str) -> bytes:
        if self._tts is None:
            self._tts = getattr(self.orch, "_tts", None)
        if self._tts is None:
            raise RuntimeError("no TTS provider")
        out = self._state_dir / f"webui-{uuid.uuid4().hex[:10]}.wav"
        try:
            try:
                self._tts.synthesize(text, out)
            except Exception as exc:
                # Hot-fallback for dashboard audio too (OpenAI -> Piper)
                from .logging_setup import log_event as _le2
                _le2("webui.tts.fallback", provider=getattr(self._tts, "name", "unknown"), error=str(exc)[:160])
                if getattr(self._tts, "name", "") == "openai":
                    from .tts.piper import PiperTTS as _WebFallbackPiper
                    _fb2 = _WebFallbackPiper(model_dir=self.orch.cfg.model_dir(), voice=self.orch.cfg.get("tts", "voice", default="en_US-amy-medium"))
                    _fb2.load()
                    _fb2.synthesize(text, out)
                else:
                    raise
            return out.read_bytes()
        finally:
            try:
                out.unlink(missing_ok=True)
            except Exception:
                pass


def _default_asr_factory(orchestrator: Any):
    """Build a standalone SherpaASR mirroring the bridge's ASR config."""
    from .asr.sherpa import SherpaASR
    cfg = orchestrator.cfg
    return lambda: SherpaASR(
        engine=cfg.get("asr", "engine", default="parakeet"),
        model_dir=cfg.model_dir(),
        provider=cfg.get("asr", "provider_ep", default="cpu"),
        num_threads=int(cfg.get("asr", "num_threads", default=4)),
        language=cfg.get("asr", "language", default="en"),
        hotwords=cfg.get("asr", "hotwords", default=""),
        hotwords_score=float(cfg.get("asr", "hotwords_score", default=1.5)),
    )
