#!/usr/bin/env python3
"""Bounded non-destructive live probe matrix for 18-gate Gates 6-10.

This harness records what can be proven against the running Qubit dashboard
without mutating live configuration, secrets, durable state, or restarting any
service. It never opens ``/chat`` (no PTY child), never writes live config or
profiles, and never records session/provider credentials or audio bytes.

Live probes:

* loopback GET reads of voice/model/audio status and the served chat shells;
* ``voice_commandability_e2e`` and (when the reference oracle answers) the
  read-only ``parity_oracle_e2e`` comparison, plus local reference-inventory
  coverage when ``--inventory`` is supplied;
* local provider round-trip through the existing live audio APIs:
  ``POST /agent/api/audio/speak`` (piper) -> ``POST /agent/api/audio/transcribe``
  (sherpa-parakeet), with the returned audio held in memory only;
* real local/API model-provider requests and isolated model/speech profile
  switches performed in a temporary copy of the live config/profiles state.
  Only temporary files are written; live config/state file hashes are checked
  before and after.

Gate statuses stay honest: an operator/hardware step that was not exercised is
reported as ``BLOCKED`` even when the feasible checks pass. The report is
measurement evidence, never a release verdict.

Exit codes: 0 report produced with no failed check, 1 at least one executed
check failed, 2 usage/IO or refused target.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = Path(__file__).resolve().parent
for _path in (str(REPO), str(REPO / "qubit_runtime"), str(SCRIPTS)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import parity_oracle_e2e as ORACLE  # noqa: E402
import voice_commandability_e2e as VOICE_E2E  # noqa: E402
import voice_inventory_coverage as VOICE_COVERAGE  # noqa: E402

SCHEMA = "qubit-live-gates6-10-matrix/1"
DEFAULT_QUBIT = "http://127.0.0.1:8890"
DEFAULT_REFERENCE = "http://127.0.0.1:9119/?profile=default"
DEFAULT_INVENTORY = REPO / "docs" / "generated" / "parity_inventory.json"
AUDIO_PROMPT = "Qubit local speech round trip check."
PROVIDER_PROMPT = "Reply with the single word: pong"
EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2

_SECRET_RE = re.compile(
    r"(sk-[A-Za-z0-9_-]{6,}|Bearer\s+\S+|env:[A-Z0-9_]+)",
    re.IGNORECASE)


def _redact_snippet(value: Any, limit: int = 240) -> str:
    text = str(value or "")
    text = _SECRET_RE.sub("<redacted>", text)
    if "data:" in text and ";base64," in text:
        text = text.split("data:", 1)[0] + "data:<redacted>"
    return text[:limit]


def _file_fingerprints() -> Dict[str, str]:
    from voicebridge import config as C

    live = C.Config.load()
    files = {
        "voice_config": Path(live.path) if live.path else None,
        "profiles": C.canonical_state_dir() / "profiles.json",
        "runtime_config": C.canonical_runtime_home() / "config.yaml",
        "runtime_env": C.canonical_runtime_env_path(),
    }
    out: Dict[str, str] = {}
    for name, path in files.items():
        if path is None or not path.is_file():
            out[name] = "absent"
            continue
        try:
            out[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            out[name] = "unreadable"
    return out


def _json_body(resp: Any) -> Dict[str, Any]:
    body = getattr(resp, "body", None)
    return body if isinstance(body, dict) else {}


def _safe_status(label: str, resp: Any) -> Dict[str, Any]:
    body = _json_body(resp)
    status = int(getattr(resp, "status", -1))
    if body and "ok" in body:
        ok = bool(body.get("ok"))
    else:
        ok = 200 <= status < 300
    return {
        "label": label,
        "http_status": status,
        "ok": ok,
        "keys": sorted(body.keys())[:30] if body else [],
    }


def _post_json(base: str, path: str, token: str, payload: Dict[str, Any],
               timeout: float = 120.0) -> Dict[str, Any]:
    url = base.rstrip("/") + path
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "X-Qubit-Session-Token": token,
        "X-Hermes-Session-Token": token,
    }
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"), method="POST",
        headers=headers)
    opener = urllib.request.build_opener(ORACLE._LoopbackRedirectHandler())
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read()
            text = raw.decode("utf-8", "replace")
            try:
                parsed = json.loads(text)
            except ValueError:
                parsed = {}
            return {"status": int(getattr(resp, "status", 200)),
                    "body": parsed if isinstance(parsed, dict) else {}}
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
        try:
            parsed = json.loads(raw.decode("utf-8", "replace"))
        except ValueError:
            parsed = {}
        return {"status": int(exc.code or 0),
                "body": parsed if isinstance(parsed, dict) else {}}
    except Exception as exc:
        return {"status": -1, "body": {}, "error": str(exc)[:200]}


def audio_roundtrip(base: str, token: str, text: str = AUDIO_PROMPT,
                    timeout: float = 120.0) -> Dict[str, Any]:
    """Run the live local TTS -> ASR round trip without recording audio."""
    speak = _post_json(base, "/agent/api/audio/speak", token,
                       {"text": text}, timeout=timeout)
    speak_body = speak.get("body") or {}
    data_url = str(speak_body.get("data_url") or "")
    out: Dict[str, Any] = {
        "status": "FAIL",
        "speak": {
            "http_status": speak.get("status"),
            "ok": speak_body.get("ok") is True,
            "provider": str(speak_body.get("provider") or ""),
            "mime_type": str(speak_body.get("mime_type") or ""),
            "has_audio": bool(data_url.startswith("data:") and "," in data_url),
            "code": str(speak_body.get("code") or ""),
            "detail": _redact_snippet(speak_body.get("detail", "")),
            "error": _redact_snippet(speak.get("error", "")),
        },
        "transcribe": {},
        "roundtrip": False,
        "audio_bytes_recorded": False,
    }
    if not (speak.get("status") == 200 and speak_body.get("ok") is True
            and data_url):
        return out
    transcribe = _post_json(
        base, "/agent/api/audio/transcribe", token,
        {"data_url": data_url,
         "mime_type": str(speak_body.get("mime_type") or "audio/wav")},
        timeout=timeout)
    tbody = transcribe.get("body") or {}
    transcript = str(tbody.get("transcript") or "")
    expected = {w.strip(".,!?").lower() for w in text.split() if w.strip(".,!?")}
    got = {w.strip(".,!?").lower() for w in transcript.split() if w.strip(".,!?")}
    overlap = sorted(expected & got)
    out["transcribe"] = {
        "http_status": transcribe.get("status"),
        "ok": tbody.get("ok") is True,
        "provider": str(tbody.get("provider") or ""),
        "transcript": _redact_snippet(transcript, 240),
        "language": str(tbody.get("language") or ""),
        "confidence": tbody.get("confidence"),
        "duration_s": tbody.get("duration_s"),
        "code": str(tbody.get("code") or ""),
        "detail": _redact_snippet(tbody.get("detail", "")),
        "error": _redact_snippet(transcribe.get("error", "")),
    }
    out["expected_text"] = text
    out["token_overlap"] = overlap
    out["roundtrip"] = bool(
        transcribe.get("status") == 200 and tbody.get("ok") is True
        and transcript and overlap)
    if out["roundtrip"]:
        out["status"] = "PASS"
    return out


def _clone_live_config(live_cfg: Any, tmpdir: Path):
    from voicebridge import config as C

    state = tmpdir / "state"
    state.mkdir(parents=True, exist_ok=True)
    live_profiles = C.canonical_state_dir() / "profiles.json"
    if live_profiles.is_file():
        shutil.copyfile(live_profiles, state / "profiles.json")
    data = copy.deepcopy(live_cfg.data)
    data.setdefault("logging", {})["jsonl"] = True
    data["logging"]["jsonl_path"] = str(state)
    if isinstance(data.get("webui"), dict):
        data["webui"]["token"] = ""
    cfg_path = tmpdir / "voice.yaml"
    cfg = C.Config(data=data, path=cfg_path)
    cfg_path.write_text(cfg.as_yaml(), encoding="utf-8")
    return cfg, state


def _select_profiles(cfg: Any, *, local_profile: str = "",
                     api_profile: str = "") -> Dict[str, Any]:
    from voicebridge.providers import resolver as R

    profiles = R.load_profiles(cfg)
    locals_ = [p for p in profiles
               if p.kind == R.LOCAL and p.enabled and p.base_url]
    apis = [p for p in profiles
            if p.kind == R.API and p.enabled and p.base_url and p.key_ref]
    local_pick = next((p for p in locals_ if p.id == local_profile), None)
    if local_pick is None:
        local_pick = next((p for p in locals_ if p.provider == "strata"), None)
    if local_pick is None and locals_:
        local_pick = locals_[0]
    api_pick = next((p for p in apis if p.id == api_profile), None)
    if api_pick is None:
        active = R.get_active_profile(cfg).get("profile") or {}
        active_id = str(active.get("id") or "")
        api_pick = next((p for p in apis if p.id == active_id), None)
    if api_pick is None and apis:
        api_pick = apis[0]
    return {
        "local": local_pick,
        "api": api_pick,
        "local_count": len(locals_),
        "api_count": len(apis),
    }


def _request_row(cfg: Any, profile_id: str, prompt: str,
                 timeout: float) -> Dict[str, Any]:
    from voicebridge.providers import gateway as GW

    t0 = time.monotonic()
    res = GW.run_role(prompt, cfg, profile_id=profile_id,
                      max_tokens=64, timeout_s=timeout)
    return {
        "ok": bool(res.ok),
        "provider": res.provider,
        "model": res.model,
        "identity": res.identity,
        "code": res.code,
        "latency_ms": int((time.monotonic() - t0) * 1000),
        "text": _redact_snippet(res.text, 160),
        "message": _redact_snippet(res.message, 200),
    }


def provider_switch_matrix(live_cfg: Any, *, timeout: float = 60.0,
                           local_profile: str = "",
                           api_profile: str = "") -> Dict[str, Any]:
    """Switch local/API model profiles in isolated state and send real requests."""
    from voicebridge import logging_setup
    from voicebridge.providers import endpoints as EP, resolver as R

    logging_setup.setup(jsonl=False)
    rows: List[Dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="qubit-gates6-10-switch-") as td:
        cfg, state = _clone_live_config(live_cfg, Path(td))
        picks = _select_profiles(cfg, local_profile=local_profile,
                                 api_profile=api_profile)
        local_p = picks.get("local")
        api_p = picks.get("api")
        out: Dict[str, Any] = {
            "status": "BLOCKED",
            "isolated_state_only": True,
            "live_runtime_switch_performed": False,
            "local_profile": ({"id": local_p.id, "provider": local_p.provider,
                               "model": local_p.model, "base_url": local_p.base_url}
                              if local_p else None),
            "api_profile": ({"id": api_p.id, "provider": api_p.provider,
                             "model": api_p.model} if api_p else None),
            "switches": rows,
        }
        if local_p is None or api_p is None:
            out["blocker"] = ("no executable local or API model profile in the "
                              "copied registry")
            return out
        sequence = [
            ("switch_to_api", api_p, "local->api"),
            ("switch_to_local", local_p, "api->local"),
            ("switch_back_to_api", api_p, "local->api"),
        ]
        for label, target, direction in sequence:
            selected = EP.select_model(cfg, target.provider, target.model,
                                       confirm=True)
            row: Dict[str, Any] = {
                "label": label,
                "direction": direction,
                "target_profile": target.id,
                "select_ok": bool(selected.get("ok")),
                "select_code": str(selected.get("code") or ""),
                "select_detail": _redact_snippet(selected.get("detail", "")),
                "request": None,
                "status": "FAIL",
            }
            if selected.get("ok"):
                eff = R.resolve(cfg)
                ident = R.model_identity(cfg)
                row["resolved"] = {
                    "profile_id": eff.profile_id,
                    "provider": eff.provider,
                    "model": eff.model,
                    "kind": eff.kind,
                    "source": eff.source,
                }
                row["identity"] = {
                    "state": ident.get("state"),
                    "code": ident.get("code"),
                }
                row["request"] = _request_row(
                    cfg, eff.profile_id, PROVIDER_PROMPT, timeout)
                row["status"] = ("PASS"
                                 if row["request"].get("ok") else "FAIL")
            rows.append(row)
        out["status"] = ("PASS" if rows and all(
            r.get("status") == "PASS" for r in rows) else "FAIL")
        out["temp_state_files"] = sorted(
            str(p.relative_to(Path(td))) for p in Path(td).rglob("*")
            if p.is_file())[:20]
        return out


def speech_profile_matrix(live_cfg: Any) -> Dict[str, Any]:
    """Exercise STT/TTS/realtime profile switching in isolated state."""
    from voicebridge import logging_setup
    from voicebridge.providers import resolver as R, speech as SP

    logging_setup.setup(jsonl=False)
    with tempfile.TemporaryDirectory(prefix="qubit-gates6-10-speech-") as td:
        cfg, _state = _clone_live_config(live_cfg, Path(td))
        frontier = cfg.data.setdefault("intent", {}).setdefault("frontier", {})
        frontier["enabled"] = True
        allow = list(frontier.get("allowlist") or [])
        if "openai/gpt-4o-mini-realtime-preview" not in allow:
            allow.append("openai/gpt-4o-mini-realtime-preview")
        frontier["allowlist"] = allow

        checks: Dict[str, Any] = {}
        defaults = {
            "speech_in": R.resolve_speech_in(cfg).to_public_dict(),
            "speech_out": R.resolve_speech_out(cfg).to_public_dict(),
            "realtime": R.resolve_realtime(cfg).to_public_dict(),
        }
        checks["defaults"] = {
            "speech_in": {"profile_id": defaults["speech_in"]["profile_id"],
                          "provider": defaults["speech_in"]["provider"],
                          "executable": defaults["speech_in"]["executable"]},
            "speech_out": {"profile_id": defaults["speech_out"]["profile_id"],
                           "provider": defaults["speech_out"]["provider"],
                           "voice": defaults["speech_out"]["voice"],
                           "executable": defaults["speech_out"]["executable"]},
            "realtime": {"profile_id": defaults["realtime"]["profile_id"],
                         "locality": defaults["realtime"]["locality"],
                         "executable": defaults["realtime"]["executable"]},
        }
        created: List[Dict[str, Any]] = []

        stt = SP.SpeechProfile(
            id="matrix-stt-moonshine", kind=SP.SPEECH_IN, provider="sherpa",
            model="moonshine", engine="moonshine", locality="local",
            egress_consent="deny",
            rollback_to=SP.DEFAULT_SPEECH_IDS[SP.SPEECH_IN])
        up_stt = R.upsert_speech_profile(cfg, stt, confirm=True)
        created.append({"id": stt.id, "state": up_stt.get("state"),
                        "code": up_stt.get("code")})
        sel_stt = SP.set_session_speech_profile(
            cfg, "matrix-session", SP.SPEECH_IN, stt.id, confirm=True)
        eff_stt = R.resolve_speech_in(cfg, session="matrix-session")

        tts = SP.SpeechProfile(
            id="matrix-tts-lessac", kind=SP.SPEECH_OUT, provider="piper",
            voice="en_US-lessac-medium", locality="local",
            egress_consent="deny",
            rollback_to=SP.DEFAULT_SPEECH_IDS[SP.SPEECH_OUT])
        up_tts = R.upsert_speech_profile(cfg, tts, confirm=True)
        created.append({"id": tts.id, "state": up_tts.get("state"),
                        "code": up_tts.get("code")})
        sel_tts = SP.set_session_speech_profile(
            cfg, "matrix-session", SP.SPEECH_OUT, tts.id, confirm=True)
        eff_tts = R.resolve_speech_out(cfg, session="matrix-session")

        rt = SP.SpeechProfile(
            id="matrix-realtime-gpt", kind=SP.REALTIME, provider="openai",
            model="gpt-4o-mini-realtime-preview", locality="external",
            egress_consent="allow", key_ref="env:OPENAI_API_KEY",
            rollback_to=SP.DEFAULT_SPEECH_IDS[SP.REALTIME])
        up_rt = R.upsert_speech_profile(cfg, rt, confirm=True)
        created.append({"id": rt.id, "state": up_rt.get("state"),
                        "code": up_rt.get("code")})
        sel_rt = SP.set_session_speech_profile(
            cfg, "matrix-session", SP.REALTIME, rt.id, confirm=True)
        eff_rt = R.resolve_realtime(cfg, session="matrix-session")

        cleared = SP.clear_session_speech_profile(
            cfg, "matrix-session")
        restored = {
            "speech_in": R.resolve_speech_in(cfg, session="matrix-session").profile_id,
            "speech_out": R.resolve_speech_out(cfg, session="matrix-session").profile_id,
            "realtime": R.resolve_realtime(cfg, session="matrix-session").profile_id,
        }
        checks["switch_in"] = {
            "upsert_state": up_stt.get("state"),
            "session_select_state": sel_stt.get("state"),
            "resolved_profile_id": eff_stt.profile_id,
            "resolved_engine": eff_stt.settings.get("engine"),
            "resolved_source": eff_stt.source,
            "executable": eff_stt.executable,
        }
        checks["switch_out"] = {
            "upsert_state": up_tts.get("state"),
            "session_select_state": sel_tts.get("state"),
            "resolved_profile_id": eff_tts.profile_id,
            "resolved_voice": eff_tts.voice,
            "resolved_source": eff_tts.source,
            "executable": eff_tts.executable,
        }
        checks["switch_realtime"] = {
            "upsert_state": up_rt.get("state"),
            "session_select_state": sel_rt.get("state"),
            "resolved_profile_id": eff_rt.profile_id,
            "resolved_model": eff_rt.model,
            "resolved_source": eff_rt.source,
            "egress_allowed": eff_rt.egress_allowed,
            "allowlisted": eff_rt.allowlisted,
            "executable": eff_rt.executable,
        }
        checks["cleared"] = cleared
        checks["restored"] = restored
        ok = (
            checks["switch_in"]["resolved_profile_id"] == stt.id
            and checks["switch_in"]["executable"] is True
            and checks["switch_out"]["resolved_profile_id"] == tts.id
            and checks["switch_out"]["executable"] is True
            and checks["switch_realtime"]["resolved_profile_id"] == rt.id
            and checks["switch_realtime"]["executable"] is True
            and restored["speech_in"] == SP.DEFAULT_SPEECH_IDS[SP.SPEECH_IN]
            and restored["speech_out"] == SP.DEFAULT_SPEECH_IDS[SP.SPEECH_OUT]
            and restored["realtime"] == SP.DEFAULT_SPEECH_IDS[SP.REALTIME]
        )
        return {
            "status": "PASS" if ok else "FAIL",
            "isolated_state_only": True,
            "live_runtime_switch_performed": False,
            "created": created,
            "checks": checks,
        }


def _coverage_summary(inventory: Optional[Path]) -> Dict[str, Any]:
    out: Dict[str, Any] = {"status": "BLOCKED", "source_present": False}
    try:
        if inventory is not None and Path(inventory).is_file():
            inv_path = Path(inventory)
            doc = VOICE_COVERAGE.load_inventory(inv_path)
            report = VOICE_COVERAGE.build_report(doc, source_present=True)
            out["inventory_path"] = str(inv_path)
            out["inventory_sha256"] = hashlib.sha256(
                inv_path.read_bytes()).hexdigest()
            out["inventory_counts"] = doc.get("counts")
            out["reference_source"] = (
                (doc.get("generated_from") or {}).get("reference") or "")
            out["e2e_verified"] = doc.get("e2e_verified")
        else:
            report = VOICE_COVERAGE.build_report(
                VOICE_COVERAGE._fallback_inventory(), source_present=False)
    except Exception as exc:
        out["error"] = _redact_snippet(exc, 200)
        return out
    summary = report.get("summary") or {}
    out.update({
        "source_present": bool(report.get("source_present")),
        "schema": report.get("schema"),
        "rows": summary.get("rows", 0),
        "real": summary.get("real", 0),
        "guard": summary.get("guard", 0),
        "unresolved": summary.get("unresolved", 0),
        "real_pct": summary.get("real_pct", 0.0),
        "surfaces": report.get("surfaces"),
        "registry": report.get("registry"),
        "status": ("PASS" if report.get("source_present")
                   and summary.get("unresolved", 0) == 0
                   and (report.get("registry") or {}).get("dead_backends") == 0
                   else "FAIL" if (report.get("registry") or {}).get(
                       "dead_backends", 0) else "PARTIAL"),
    })
    return out


def run_matrix(*, qubit_base: str = DEFAULT_QUBIT,
               reference_base: str = DEFAULT_REFERENCE,
               reference_token: Optional[str] = None,
               inventory: Optional[Path] = None,
               timeout: float = 20.0,
               provider_timeout: float = 60.0,
               skip_audio: bool = False,
               skip_provider: bool = False,
               local_profile: str = "",
               api_profile: str = "") -> Dict[str, Any]:
    from voicebridge import config as C

    base = ORACLE.validate_qubit_base(qubit_base)
    before_hashes = _file_fingerprints()
    client = ORACLE.HttpClient(base, role="qubit", timeout=timeout)
    report: Dict[str, Any] = {
        "schema": SCHEMA,
        "generated_by": "scripts/live_gates6_10_matrix.py",
        "qubit": {"base": base, "loopback_only": True},
        "safety": {
            "live_config_write": False,
            "live_state_write": False,
            "service_restart": False,
            "ptys_or_chat_sessions_opened": False,
            "tokens_recorded": False,
            "audio_bytes_recorded": False,
            "live_http_methods": ["GET"],
            "live_non_destructive_posts": [],
            "provider_requests_in_isolated_state": False,
        },
        "gates": {},
        "summary": {},
    }
    health = client.get("/agent/api/health")
    if health.status < 0 or health.status >= 500:
        report["qubit"].update({
            "reachable": False,
            "error": _redact_snippet(health.error or health.text, 200),
        })
        report["summary"] = {"verdict": "BLOCKED", "failed_checks": 0,
                             "blocked_gates": [6, 7, 8, 9, 10]}
        return report
    report["qubit"]["reachable"] = True
    token, token_source = ORACLE.scrape_session_token(client)
    if token and hasattr(client, "token"):
        client.token = token
    report["qubit"]["session_token_available"] = bool(token)
    report["qubit"]["session_token_source"] = _redact_snippet(token_source, 120)
    if not token:
        report["summary"] = {"verdict": "BLOCKED", "failed_checks": 0,
                             "blocked_gates": [6, 7, 8, 9, 10]}
        return report

    status_paths = [
        ("model_info", "/agent/api/model/info"),
        ("model_options", "/agent/api/model/options"),
        ("model_auxiliary", "/agent/api/model/auxiliary"),
        ("audio_status", "/agent/api/audio/status"),
        ("audio_list", "/agent/api/audio/list"),
        ("audio_stt_status", "/agent/api/audio/stt/status"),
        ("audio_voice_config", "/agent/api/audio/voice-config"),
        ("audio_voice_live", "/agent/api/audio/voice-live/status"),
        ("voice_edit_status", "/agent/api/voice-edit/status"),
        ("chat_shell", "/chat"),
        ("qubit_chat_shell", "/qubit-chat"),
    ]
    statuses: Dict[str, Any] = {}
    bodies: Dict[str, Any] = {}
    for label, path in status_paths:
        resp = client.get(path)
        statuses[label] = _safe_status(label, resp)
        if path.startswith("/agent/") and isinstance(resp.body, dict):
            bodies[label] = resp.body
    report["live_status"] = statuses
    model_info = bodies.get("model_info") or {}
    audio_status = bodies.get("audio_status") or {}
    stt_status = bodies.get("audio_stt_status") or {}
    voice_config = bodies.get("audio_voice_config") or {}
    voice_live = bodies.get("audio_voice_live") or {}

    cmd_report = VOICE_E2E.run_check(
        qubit_base=base, client=client, timeout=timeout,
        scrape_qubit_token=False)
    coverage = _coverage_summary(inventory)
    oracle_report: Dict[str, Any] = {"status": "BLOCKED"}
    try:
        oracle_report = ORACLE.run_oracle(
            qubit_base=base, reference_base=reference_base,
            reference_token=reference_token,
            qubit_token=token, inventory_path=None,
            timeout=timeout, scrape_qubit_token=False)
    except Exception as exc:
        oracle_report = {"summary": {"verdict": "BLOCKED"},
                         "error": _redact_snippet(exc, 200)}
    oracle_verdict = (oracle_report.get("summary") or {}).get("verdict", "")
    oracle_counts = (oracle_report.get("summary") or {}).get("counts") or {}
    extended_oracle: Dict[str, Any] = {"status": "SKIPPED"}
    if inventory is not None and Path(inventory).is_file():
        try:
            ext = ORACLE.run_oracle(
                qubit_base=base, reference_base=reference_base,
                reference_token=reference_token,
                qubit_token=token, inventory_path=Path(inventory),
                timeout=timeout, scrape_qubit_token=False)
            ext_summary = ext.get("summary") or {}
            ext_counts = ext_summary.get("counts") or {}
            extended_oracle = {
                "status": ("PASS" if not ext_counts.get("MISSING")
                           and not ext_counts.get("DIVERGED") else "FAIL"),
                "verdict": ext_summary.get("verdict", ""),
                "counts": ext_counts,
                "missing_ids": ext_summary.get("missing_ids") or [],
                "diverged_ids": ext_summary.get("diverged_ids") or [],
                "gated_ids": ext_summary.get("gated_ids") or [],
            }
        except Exception as exc:
            extended_oracle = {"status": "FAIL",
                               "error": _redact_snippet(exc, 200)}

    audio = ({}
             if skip_audio else audio_roundtrip(base, token, timeout=120.0))
    if not skip_audio:
        report["safety"]["live_non_destructive_posts"].extend([
            "POST /agent/api/audio/speak",
            "POST /agent/api/audio/transcribe",
        ])

    live_cfg = C.Config.load()
    if skip_provider:
        provider_matrix = {
            "status": "SKIPPED",
            "isolated_state_only": True,
            "live_runtime_switch_performed": False,
        }
        speech_matrix = {
            "status": "SKIPPED",
            "isolated_state_only": True,
            "live_runtime_switch_performed": False,
        }
    else:
        report["safety"]["provider_requests_in_isolated_state"] = True
        provider_matrix = provider_switch_matrix(
            live_cfg, timeout=provider_timeout,
            local_profile=local_profile, api_profile=api_profile)
        speech_matrix = speech_profile_matrix(live_cfg)

    after_hashes = _file_fingerprints()
    report["live_state_unchanged"] = {
        "unchanged": before_hashes == after_hashes,
        "before": before_hashes,
        "after": after_hashes,
    }

    def gate(gid: int, slug: str, title: str, checks: Dict[str, Any],
             blockers: Sequence[str]) -> None:
        failed = [k for k, v in checks.items()
                  if isinstance(v, dict) and v.get("status") == "FAIL"]
        blocked = [k for k, v in checks.items()
                   if isinstance(v, dict) and v.get("status") == "BLOCKED"]
        report["gates"][str(gid)] = {
            "id": gid, "slug": slug, "title": title,
            "status": ("FAIL" if failed else
                       "BLOCKED" if blockers or blocked else "PASS"),
            "checks": checks,
            "failed_checks": failed,
            "blockers": list(blockers),
        }

    mic_state = ((audio_status.get("mic") or {}).get("state")
                 if isinstance(audio_status.get("mic"), dict) else "")
    audio_checks = {
        "audio_status": {
            "status": "BLOCKED" if mic_state == "MISSING" else "PASS",
            "mic": audio_status.get("mic"),
            "output": audio_status.get("output"),
        },
        "stt_status": {
            "status": ("PASS" if (stt_status.get("ok") and
                                  stt_status.get("engine")) else "FAIL"),
            "engine": stt_status.get("engine"),
            "streaming_engine": stt_status.get("streaming_engine"),
            "cached_loaded_count": (stt_status.get("cached") or {}).get(
                "loaded_count") if isinstance(stt_status.get("cached"), dict)
            else None,
        },
        "voice_config": {
            "status": "PASS" if voice_config.get("ok") else "FAIL",
            "stt": voice_config.get("stt"),
            "tts": voice_config.get("tts"),
        },
        "voice_live": {
            "status": "PASS" if voice_live.get("ok") else "FAIL",
            "mode": voice_live.get("mode"),
            "available": voice_live.get("available"),
            "model": voice_live.get("model"),
        },
        "local_tts_asr_roundtrip": {
            "status": ("SKIPPED" if skip_audio
                       else "PASS" if audio.get("roundtrip") else "FAIL"),
            "speak_provider": (audio.get("speak") or {}).get("provider"),
            "asr_provider": (audio.get("transcribe") or {}).get("provider"),
            "transcript": (audio.get("transcribe") or {}).get("transcript"),
            "token_overlap": audio.get("token_overlap"),
            "detail": (audio.get("speak") or {}).get("detail")
            or (audio.get("transcribe") or {}).get("detail", ""),
        },
    }
    cmd_summary = cmd_report.get("summary") or {}
    cmd_verdict = cmd_summary.get("verdict", "BLOCKED")
    cov_status = coverage.get("status")
    gate(
        6, "voice_coverage", "Full voice coverage",
        {
            "voice_commandability_live": {
                "status": "PASS" if cmd_verdict == "PASS" else "FAIL",
                "verdict": cmd_verdict,
                "gaps": cmd_summary.get("gaps"),
                "voice_ops": cmd_summary.get("voice_ops"),
                "voice_real": cmd_summary.get("voice_real"),
                "voice_guard": cmd_summary.get("voice_guard"),
                "voice_unresolved": cmd_summary.get("voice_unresolved"),
            },
            "reference_oracle_comparison": {
                "status": ("PASS" if oracle_verdict == "PROBES_MATCH"
                           else "BLOCKED" if oracle_verdict in ("",
                                                               "BLOCKED")
                           else "FAIL"),
                "verdict": oracle_verdict or "BLOCKED",
                "counts": oracle_counts,
            },
            "reference_inventory_route_probes": extended_oracle,
            "voice_coverage_report": {
                "status": ("PASS" if cov_status == "PASS"
                           else "FAIL" if cov_status == "FAIL"
                           else "BLOCKED"),
                "source_present": coverage.get("source_present"),
                "rows": coverage.get("rows"),
                "real": coverage.get("real"),
                "guard": coverage.get("guard"),
                "unresolved": coverage.get("unresolved"),
                "real_pct": coverage.get("real_pct"),
                "surfaces": coverage.get("surfaces"),
                "inventory_path": coverage.get("inventory_path"),
                "inventory_sha256": coverage.get("inventory_sha256"),
                "inventory_counts": coverage.get("inventory_counts"),
                "reference_source": coverage.get("reference_source"),
                "e2e_verified": coverage.get("e2e_verified"),
                "error": coverage.get("error"),
            },
            "live_voice_matrix": {
                "status": "BLOCKED",
                "detail": ("supported STT/TTS/realtime configurations have "
                           "not all been exercised on live hardware/audio "
                           "devices; local TTS->ASR API roundtrip is separate "
                           "evidence only"),
            },
        },
        [
            "live STT/TTS/realtime matrix across every supported "
            "configuration still needs operator hardware/credentials and logs",
            "reference inventory coverage remains partial where "
            "unresolved > 0 (Qubit controls are fully resolved; reference "
            "page/route heuristics include non-voice helper rows)",
        ])

    api_req = next(
        (row.get("request") for row in provider_matrix.get("switches", [])
         if row.get("label") == "switch_to_api" and row.get("request")),
        None)
    gate(
        7, "chat_terminal", "/chat terminal verification",
        {
            "chat_shell_served": {
                "status": "PASS" if statuses.get("chat_shell", {}).get(
                    "http_status") == 200 else "FAIL",
                "http_status": statuses.get("chat_shell", {}).get(
                    "http_status"),
                "session_token_available": bool(token),
            },
            "terminal_model_profile": {
                "status": ("PASS" if model_info.get("ok")
                           and model_info.get("provider") else "FAIL"),
                "model": model_info.get("model"),
                "provider": model_info.get("provider"),
                "effective_context_length": model_info.get(
                    "effective_context_length"),
                "identity_match": model_info.get("identity_match"),
            },
            "real_provider_request_current_api_model": {
                "status": ("SKIPPED" if skip_provider
                           else "PASS" if api_req and api_req.get("ok")
                           else "FAIL" if api_req else "BLOCKED"),
                "request": api_req,
                "isolated_state_only": True,
            },
            "live_chat_pty_real_provider_session": {
                "status": "BLOCKED",
                "detail": ("not run in this non-destructive lane: opening "
                           "/chat spawns a live PTY/session and can persist "
                           "state; operator must run the live session after "
                           "deploying the frontier refusal fix"),
            },
        },
        [
            "live /chat PTY real-provider session has not been run on the "
            "live service; the frontier CONTENT_REFUSED bug found in this "
            "lane must be deployed before that session",
        ])

    provider_checks = {
        "qubit_chat_shell_served": {
            "status": "PASS" if statuses.get("qubit_chat_shell", {}).get(
                "http_status") == 200 else "FAIL",
            "http_status": statuses.get("qubit_chat_shell", {}).get(
                "http_status"),
        },
        "local_brain4_provider_request": {
            "status": ("SKIPPED" if skip_provider else "PASS"
                       if provider_matrix.get("status") == "PASS" else "FAIL"),
            "matrix": {
                "local_profile": provider_matrix.get("local_profile"),
                "status": provider_matrix.get("status"),
                "switches": [
                    {"label": r.get("label"),
                     "status": r.get("status"),
                     "request": r.get("request")}
                    for r in provider_matrix.get("switches", [])
                    if r.get("label") == "switch_to_local"
                ],
            },
        },
        "local_tts_asr_roundtrip": audio_checks[
            "local_tts_asr_roundtrip"],
        "audio_device_status": audio_checks["audio_status"],
        "live_voice_adapter_status": audio_checks["voice_live"],
        "live_qubitchat_brain4_speech_in_out": {
            "status": "BLOCKED",
            "detail": ("real microphone speech-in and speaker speech-out "
                       "through /qubit-chat Brain4 were not exercised; live "
                       "/agent/api/audio/status reports the configured mic "
                       "pin missing"),
        },
    }
    gate(
        8, "qubitchat_brain4_voice", "/qubit-chat Brain4 voice verification",
        provider_checks,
        [
            "live /qubit-chat Brain4 speech-in/speech-out through audio "
            "devices has not been run; live audio status reports mic "
            + (mic_state or "UNKNOWN"),
        ])

    gate(
        9, "model_switching", "Local/API model switching",
        {
            "isolated_model_switch_matrix": {
                "status": ("SKIPPED" if skip_provider else
                           provider_matrix.get("status", "FAIL")),
                "isolated_state_only": True,
                "live_runtime_switch_performed": False,
                "matrix": provider_matrix,
            },
            "live_runtime_switch_matrix": {
                "status": "BLOCKED",
                "detail": ("switching the live main model profile was not "
                           "performed because the lane must not mutate live "
                           "config/active profile state; the same canonical "
                           "selector/real provider requests passed in a "
                           "temporary copy"),
            },
        },
        [
            "live runtime local/API model switches on the live backend were "
            "not performed (non-destructive lane constraint); operator "
            "switch matrix log remains required",
        ])

    gate(
        10, "stt_tts_realtime_switching", "STT/TTS/realtime switching",
        {
            "isolated_speech_profile_matrix": {
                "status": ("SKIPPED" if skip_provider else
                           speech_matrix.get("status", "FAIL")),
                "isolated_state_only": True,
                "live_runtime_switch_performed": False,
                "matrix": speech_matrix,
            },
            "local_tts_asr_roundtrip": audio_checks[
                "local_tts_asr_roundtrip"],
            "stt_status": audio_checks["stt_status"],
            "voice_config": audio_checks["voice_config"],
            "live_runtime_stt_tts_realtime_switch_matrix": {
                "status": "BLOCKED",
                "detail": ("live component switching and verified speaker/mic "
                           "audio output were not exercised; isolated "
                           "registry switches and the local TTS->ASR API "
                           "roundtrip are the feasible evidence here"),
            },
        },
        [
            "live STT/TTS/realtime component switching with audio hardware "
            "output/microphone verification has not been run",
        ])

    failed_checks = 0
    blocked_gates: List[int] = []
    for gid, g in report["gates"].items():
        if g["status"] == "FAIL":
            failed_checks += len(g.get("failed_checks") or [1])
        elif g["status"] == "BLOCKED":
            blocked_gates.append(int(gid))
    unchanged = report["live_state_unchanged"]["unchanged"]
    if not unchanged:
        failed_checks += 1
    report["summary"] = {
        "verdict": ("FAIL" if failed_checks else
                    "BLOCKED" if blocked_gates else "PASS"),
        "failed_checks": failed_checks,
        "blocked_gates": sorted(blocked_gates),
        "gate_statuses": {gid: g["status"]
                          for gid, g in report["gates"].items()},
        "live_state_unchanged": unchanged,
    }
    return report


def dumps(report: Dict[str, Any]) -> str:
    return json.dumps(report, indent=2, sort_keys=True,
                      ensure_ascii=False) + "\n"


def exit_code(report: Dict[str, Any]) -> int:
    return (EXIT_FAILED
            if (report.get("summary") or {}).get("verdict") == "FAIL"
            else EXIT_OK)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--qubit", default=DEFAULT_QUBIT)
    ap.add_argument("--reference", default=DEFAULT_REFERENCE)
    ap.add_argument("--inventory", type=Path, default=None,
                    help="optional parity_inventory.json for reference coverage")
    ap.add_argument("--timeout", type=float, default=20.0)
    ap.add_argument("--provider-timeout", type=float, default=60.0)
    ap.add_argument("--local-profile", default="")
    ap.add_argument("--api-profile", default="")
    ap.add_argument("--skip-audio", action="store_true")
    ap.add_argument("--skip-provider", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    if args.inventory is None and DEFAULT_INVENTORY.is_file():
        args.inventory = DEFAULT_INVENTORY
    reference_token = None
    try:
        report = run_matrix(
            qubit_base=args.qubit, reference_base=args.reference,
            reference_token=reference_token, inventory=args.inventory,
            timeout=args.timeout, provider_timeout=args.provider_timeout,
            skip_audio=args.skip_audio, skip_provider=args.skip_provider,
            local_profile=args.local_profile, api_profile=args.api_profile)
    except ORACLE.TargetRefused as exc:
        print(f"live gates 6-10 matrix: {exc}", file=sys.stderr)
        return EXIT_USAGE
    payload = dumps(report)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(payload, encoding="utf-8")
    if args.json:
        print(payload, end="")
    else:
        s = report.get("summary") or {}
        print(f"live gates 6-10 matrix: verdict={s.get('verdict')} "
              f"failed={s.get('failed_checks')} "
              f"blocked_gates={s.get('blocked_gates')} "
              f"state_unchanged={s.get('live_state_unchanged')}")
        for gid, g in sorted((report.get("gates") or {}).items(),
                             key=lambda kv: int(kv[0])):
            print(f"gate {gid} {g.get('slug')}: {g.get('status')}")
            for blocker in g.get("blockers") or []:
                print(f"  blocker: {blocker}")
    return exit_code(report)


if __name__ == "__main__":
    raise SystemExit(main())
