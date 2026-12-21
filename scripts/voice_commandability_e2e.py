#!/usr/bin/env python3
"""Read-only live voice-commandability verification for the Qubit dashboard.

Owner ruling 6 and the capability contract require every dashboard capability
to be commandable by voice through the same canonical operation.  The unit
registry/coverage tests prove the local mapping; this bounded verifier checks
the live Qubit HTTP surface without mutating anything:

* GET/HEAD-free read-only loopback client: only GET requests, never the
  reference dashboard port, never a token in the report;
* reads the authenticated ``/agent/api/ops`` catalog and compares every
  voice-capable row's production example/alias resolution against the local
  ``voice_commands`` registry (bound backend, real vs audited guard);
* checks every non-voice catalog row has a typed ``interface_reason`` and a
  resolvable declared guard;
* reads ``/agent/api/voice-edit/commands`` and fails on blank or unverified
  advertised examples;
* never touches audio hardware, STT/TTS models, config, secrets or live state.

A PASS is only "the live HTTP catalog and local voice-resolution agree"; it is
never a release verdict and never claims the live STT/TTS audio path was
exercised.

Exit codes: 0 = PASS, 1 = GAPS, 2 = usage/target refused, 3 = BLOCKED.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = Path(__file__).resolve().parent
for _path in (str(REPO), str(REPO / "qubit_runtime"), str(SCRIPTS)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import parity_oracle_e2e as ORACLE  # noqa: E402
import voice_inventory_coverage as COVERAGE  # noqa: E402

SCHEMA = "qubit-voice-commandability/1"
DEFAULT_QUBIT = "http://127.0.0.1:8890"
EXIT_OK = 0
EXIT_GAPS = 1
EXIT_USAGE = 2
EXIT_BLOCKED = 3


def _json_dict(resp: Any) -> Dict[str, Any]:
    body = getattr(resp, "body", None)
    return body if isinstance(body, dict) else {}


def _response_ok(resp: Any) -> bool:
    return 200 <= int(getattr(resp, "status", -1)) < 300


def _local_catalog() -> List[Dict[str, Any]]:
    from voicebridge import dashboard_ops as OPS

    return list(OPS.catalog())


def _row_signature(row: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "tier": row.get("tier"),
        "interfaces": list(row.get("interfaces") or []),
        "interface_reason": str(row.get("interface_reason") or ""),
        "voice_guard": str(row.get("voice_guard") or ""),
        "parity": list(row.get("parity") or []),
    }


def compare_catalogs(live_rows: Sequence[Dict[str, Any]],
                     local_rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    live_by_id = {str(r.get("id") or ""): r for r in live_rows
                  if r.get("id")}
    local_by_id = {str(r.get("id") or ""): r for r in local_rows
                   if r.get("id")}
    missing_live = sorted(set(local_by_id) - set(live_by_id))
    extra_live = sorted(set(live_by_id) - set(local_by_id))
    field_mismatches: List[Dict[str, Any]] = []
    for op_id in sorted(set(live_by_id) & set(local_by_id)):
        live_sig = _row_signature(live_by_id[op_id])
        local_sig = _row_signature(local_by_id[op_id])
        if live_sig != local_sig:
            fields = sorted(k for k in live_sig
                            if live_sig[k] != local_sig[k])
            field_mismatches.append({
                "id": op_id,
                "fields": fields,
                "live": live_sig,
                "local": local_sig,
            })
    return {
        "live_count": len(live_by_id),
        "local_count": len(local_by_id),
        "missing_in_live": missing_live,
        "extra_in_live": extra_live,
        "field_mismatches": field_mismatches,
        "match": not (missing_live or extra_live or field_mismatches),
    }


def check_ops_rows(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    from scripts import parity_inventory as PI
    from voicebridge import voice_commands as VC

    voice_total = 0
    real = 0
    guard = 0
    unresolved: List[Dict[str, Any]] = []
    canonical_missing: List[str] = []
    non_voice_total = 0
    missing_reason: List[str] = []
    missing_guard: List[str] = []
    non_voice_guards: Dict[str, str] = {}

    for row in rows:
        op_id = str(row.get("id") or "")
        interfaces = list(row.get("interfaces") or [])
        if "voice" in interfaces:
            voice_total += 1
            intent = PI._voice_intent_for_control(row)
            if not str(intent or "").strip():
                canonical_missing.append(op_id)
                continue
            resolution, entry_id, kind = COVERAGE._classify(VC, intent)
            if resolution == "real":
                real += 1
            elif resolution == "guard":
                guard += 1
            else:
                unresolved.append({
                    "id": op_id,
                    "intent": intent,
                    "entry": entry_id,
                    "kind": kind,
                })
            continue

        non_voice_total += 1
        if not str(row.get("interface_reason") or "").strip():
            missing_reason.append(op_id)
        candidates: List[str] = []
        declared = str(row.get("voice_guard") or "").strip()
        if declared:
            candidates.append(declared)
        candidates.extend([
            f"{op_id}_refusal", f"{op_id}_voice", f"guard_{op_id}",
        ])
        entry = None
        chosen = ""
        for candidate in candidates:
            entry = VC._lookup_entry(candidate)
            if entry is not None:
                chosen = candidate
                break
        if entry is None:
            missing_guard.append(op_id)
            continue
        example = (str(entry.examples[0]) if entry.examples
                   else str(entry.aliases[0]) if entry.aliases else "")
        if not example:
            missing_guard.append(op_id)
            continue
        resolution, resolved_id, _kind = COVERAGE._classify(VC, example)
        if resolution == "unresolved" or resolved_id != entry.id:
            missing_guard.append(op_id)
            continue
        non_voice_guards[op_id] = chosen

    return {
        "voice_ops": {
            "total": voice_total,
            "real": real,
            "guard": guard,
            "unresolved": len(unresolved) + len(canonical_missing),
            "unresolved_rows": unresolved,
            "canonical_missing_ids": sorted(canonical_missing),
        },
        "non_voice_ops": {
            "total": non_voice_total,
            "missing_reason_ids": sorted(missing_reason),
            "missing_guard_ids": sorted(missing_guard),
            "guard_ids": non_voice_guards,
        },
    }


def check_voice_edit_catalog(payload: Dict[str, Any]) -> Dict[str, Any]:
    from voicebridge.voice_edit.custom_commands import CUSTOM_ACTIONS

    groups = payload.get("groups")
    blank: List[str] = []
    unverified: List[str] = []
    examples: List[str] = []
    if not isinstance(groups, list):
        return {
            "available": False,
            "groups": 0,
            "examples": 0,
            "blank_ids": [],
            "unverified_ids": [],
            "custom_actions_match": False,
            "error": "groups is not a list",
        }
    for group in groups:
        if not isinstance(group, dict):
            continue
        gid = str(group.get("id") or "")
        for item in group.get("items") or []:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "")
            label = f"{gid}.{name}" if gid else name
            for example in item.get("examples") or []:
                if not isinstance(example, dict):
                    blank.append(label)
                    continue
                text = str(example.get("text") or "").strip()
                if not text:
                    blank.append(label)
                    continue
                examples.append(text)
                if example.get("verified") is not True:
                    unverified.append(label)
    actions = payload.get("custom_actions")
    actions_match = (isinstance(actions, list)
                     and set(map(str, actions)) == set(CUSTOM_ACTIONS))
    return {
        "available": True,
        "groups": len(groups),
        "examples": len(examples),
        "blank_ids": sorted(set(blank)),
        "unverified_ids": sorted(set(unverified)),
        "custom_actions_match": actions_match,
        "error": "",
    }


def _blocked_report(*, code: str, detail: str, base: str,
                    auth: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "schema": SCHEMA,
        "generated_by": "scripts/voice_commandability_e2e.py",
        "read_only": True,
        "qubit": {
            "base": base,
            "reachable": False,
            "status": "BLOCKED",
            "code": code,
            "detail": detail,
        },
        "target_policy": _target_policy(),
        "auth": auth,
        "checks": {},
        "summary": {"verdict": "BLOCKED", "gaps": 0},
        "blockers": [f"{code}: {detail}"],
        "next_commands": _next_commands(base),
        "limitations": _limitations(),
    }


def _target_policy() -> Dict[str, Any]:
    return {
        "loopback_only": True,
        "http_methods_allowed": ["GET"],
        "no_config_or_state_mutation": True,
        "no_audio_hardware_or_models": True,
        "no_service_restart_or_start": True,
        "tokens_recorded_in_report": False,
    }


def _next_commands(base: str) -> List[str]:
    return [
        "curl -fsS -o /dev/null -w '%{http_code}\\n' 'http://127.0.0.1:8890/chat'",
        f"python scripts/voice_commandability_e2e.py --qubit {base} --json",
    ]


def _limitations() -> List[str]:
    return [
        "verifies the live HTTP operations catalog and voice-edit example "
        "catalog against the local production registry/resolution pipeline",
        "does not exercise live STT/TTS audio hardware, microphone capture, "
        "wake word, provider credentials, or mutation execution",
        "a PASS is bounded commandability evidence, never a release verdict",
        "tokens scraped from the served /chat shell are used only for GET "
        "headers and never written to the report",
    ]


def run_check(*, qubit_base: str = DEFAULT_QUBIT,
              client: Any = None,
              timeout: float = 15.0,
              scrape_qubit_token: bool = True,
              local_rows: Optional[Sequence[Dict[str, Any]]] = None
              ) -> Dict[str, Any]:
    base = ORACLE.validate_qubit_base(qubit_base)
    if client is None:
        client = ORACLE.HttpClient(base, role="qubit", timeout=timeout)
    auth: Dict[str, Any] = {
        "qubit_token_available": bool(getattr(client, "token", "")),
        "qubit_token_source": "provided" if getattr(client, "token", "")
        else "not consulted",
        "tokens_recorded": False,
    }

    health = client.get("/agent/api/health")
    if getattr(health, "status", -1) < 0 or int(health.status) >= 500:
        return _blocked_report(
            code="QUBIT_UNAVAILABLE",
            detail=(getattr(health, "error", "")
                    or f"GET /agent/api/health -> HTTP {health.status}"),
            base=base, auth=auth)

    if not getattr(client, "token", "") and scrape_qubit_token:
        token, detail = ORACLE.scrape_session_token(client)
        auth["qubit_token_source"] = detail
        if token:
            auth["qubit_token_available"] = True
            if hasattr(client, "token"):
                client.token = token
    if not getattr(client, "token", ""):
        return _blocked_report(
            code="QUBIT_AUTH_UNAVAILABLE",
            detail=auth["qubit_token_source"],
            base=base, auth=auth)

    ops_resp = client.get("/agent/api/ops")
    if not _response_ok(ops_resp):
        code = ("QUBIT_AUTH_UNAVAILABLE"
                if int(ops_resp.status) in (401, 403) else "OPS_UNAVAILABLE")
        return _blocked_report(
            code=code,
            detail=(getattr(ops_resp, "error", "")
                    or f"GET /agent/api/ops -> HTTP {ops_resp.status}"),
            base=base, auth=auth)
    ops_payload = _json_dict(ops_resp)
    live_rows = ops_payload.get("ops")
    if not isinstance(live_rows, list) or not live_rows:
        return _blocked_report(
            code="OPS_BAD_RESPONSE",
            detail="GET /agent/api/ops returned no ops catalog",
            base=base, auth=auth)

    local = list(local_rows) if local_rows is not None else _local_catalog()
    catalog = compare_catalogs(live_rows, local)
    ops = check_ops_rows(live_rows)

    voice_edit_resp = client.get("/agent/api/voice-edit/commands")
    if _response_ok(voice_edit_resp):
        voice_edit = check_voice_edit_catalog(_json_dict(voice_edit_resp))
    else:
        voice_edit = {
            "available": False,
            "groups": 0,
            "examples": 0,
            "blank_ids": [],
            "unverified_ids": [],
            "custom_actions_match": False,
            "error": (getattr(voice_edit_resp, "error", "")
                      or f"GET /agent/api/voice-edit/commands -> HTTP "
                         f"{voice_edit_resp.status}"),
        }

    blockers: List[str] = []
    if not catalog["match"]:
        if catalog["missing_in_live"]:
            blockers.append(
                "OPS_CATALOG_MISSING_IN_LIVE: "
                + ", ".join(catalog["missing_in_live"]))
        if catalog["extra_in_live"]:
            blockers.append(
                "OPS_CATALOG_EXTRA_IN_LIVE: "
                + ", ".join(catalog["extra_in_live"]))
        if catalog["field_mismatches"]:
            ids = [m["id"] for m in catalog["field_mismatches"]]
            blockers.append(
                "OPS_CATALOG_FIELD_MISMATCH: " + ", ".join(ids[:10])
                + (f" (+{len(ids) - 10} more)" if len(ids) > 10 else ""))
    voice_ops = ops["voice_ops"]
    if voice_ops["canonical_missing_ids"]:
        blockers.append(
            "VOICE_INTENT_MISSING: "
            + ", ".join(voice_ops["canonical_missing_ids"]))
    if voice_ops["unresolved_rows"]:
        blockers.append(
            "VOICE_INTENT_UNRESOLVED: "
            + ", ".join(r["id"] for r in voice_ops["unresolved_rows"]))
    non_voice = ops["non_voice_ops"]
    if non_voice["missing_reason_ids"]:
        blockers.append(
            "VOICE_INTERFACE_REASON_MISSING: "
            + ", ".join(non_voice["missing_reason_ids"]))
    if non_voice["missing_guard_ids"]:
        blockers.append(
            "VOICE_GUARD_MISSING: "
            + ", ".join(non_voice["missing_guard_ids"]))
    if not voice_edit["available"]:
        blockers.append(
            "VOICE_EDIT_CATALOG_UNAVAILABLE: " + voice_edit["error"])
    else:
        if voice_edit["blank_ids"]:
            blockers.append(
                "VOICE_EDIT_BLANK_EXAMPLES: "
                + ", ".join(voice_edit["blank_ids"]))
        if voice_edit["unverified_ids"]:
            blockers.append(
                "VOICE_EDIT_UNVERIFIED_EXAMPLES: "
                + ", ".join(voice_edit["unverified_ids"]))
        if not voice_edit["custom_actions_match"]:
            blockers.append("VOICE_EDIT_CUSTOM_ACTIONS_MISMATCH")

    verdict = "GAPS" if blockers else "PASS"
    return {
        "schema": SCHEMA,
        "generated_by": "scripts/voice_commandability_e2e.py",
        "read_only": True,
        "qubit": {
            "base": base,
            "reachable": True,
            "status": "REACHABLE",
            "detail": f"GET /agent/api/health -> HTTP {health.status}",
        },
        "target_policy": _target_policy(),
        "auth": auth,
        "checks": {
            "ops_catalog": catalog,
            "ops_voice": ops,
            "voice_edit_catalog": voice_edit,
        },
        "summary": {
            "verdict": verdict,
            "gaps": len(blockers),
            "voice_ops": voice_ops["total"],
            "voice_real": voice_ops["real"],
            "voice_guard": voice_ops["guard"],
            "voice_unresolved": voice_ops["unresolved"],
            "non_voice_ops": non_voice["total"],
            "voice_edit_examples": voice_edit["examples"],
            "ops_catalog_match": catalog["match"],
        },
        "blockers": blockers,
        "next_commands": ([] if verdict == "PASS"
                          else _next_commands(base)),
        "limitations": _limitations(),
    }


def dumps(report: Dict[str, Any]) -> str:
    return json.dumps(report, indent=2, sort_keys=True,
                      ensure_ascii=False) + "\n"


def exit_code(report: Dict[str, Any]) -> int:
    verdict = (report.get("summary") or {}).get("verdict")
    if verdict == "BLOCKED":
        return EXIT_BLOCKED
    if verdict == "PASS":
        return EXIT_OK
    return EXIT_GAPS


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--qubit", default=DEFAULT_QUBIT,
                    help=f"Qubit dashboard base (default {DEFAULT_QUBIT})")
    ap.add_argument("--out", default=None,
                    help="write the JSON report to this path (optional)")
    ap.add_argument("--json", action="store_true",
                    help="print the JSON report to stdout")
    ap.add_argument("--timeout", type=float, default=15.0)
    args = ap.parse_args(argv)
    try:
        report = run_check(qubit_base=args.qubit, timeout=args.timeout)
    except ORACLE.TargetRefused as exc:
        print(f"voice commandability: {exc}", file=sys.stderr)
        return EXIT_USAGE
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(dumps(report), encoding="utf-8")
    if args.json:
        print(dumps(report), end="")
    else:
        s = report["summary"]
        print(f"voice commandability: verdict={s['verdict']} "
              f"gaps={s['gaps']} ops={s.get('voice_ops', 0)} "
              f"real={s.get('voice_real', 0)} guard={s.get('voice_guard', 0)}")
        for blocker in report.get("blockers", []):
            print(f"blocker: {blocker}")
        for cmd in report.get("next_commands", []):
            print(f"next: {cmd}")
    return exit_code(report)


if __name__ == "__main__":
    raise SystemExit(main())
