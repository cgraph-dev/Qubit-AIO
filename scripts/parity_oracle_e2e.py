#!/usr/bin/env python3
"""Read-only behavior comparison against the local reference dashboard oracle.

Owner ruling 6 (``docs/DECISIONS.md``): everything that works at
``http://127.0.0.1:9119/?profile=default`` must work in Qubit and be
commandable by voice; the reference instance is read-only and must never be
modified.  ``scripts/parity_inventory.py`` records that URL as metadata and
``scripts/hermes_latest_parity_e2e.py`` verifies Qubit against the latest
Hermes checklist, but neither compares the live reference dashboard with the
live Qubit dashboard.  This harness is that bounded behavioral comparison.

What it does (read-only by construction):

* confirms the reference oracle answers a loopback GET (``/api/health``, then
  the root profile page when that route is absent); if it refuses connections
  or is unhealthy, the report is ``BLOCKED`` with ``ORACLE_UNAVAILABLE`` and
  no probes are fabricated;
* sends only GET requests to both loopback origins -- the reference URL path is
  mapped to Qubit's ``/agent/api/...`` authority for API probes; HTML pages stay
  at the same route;
* runs a bounded built-in probe set (shared dashboard pages + core read APIs),
  plus any reference GET route rows loaded from ``--inventory`` (a generated
  ``parity_inventory.json``), substituting missing sentinel ids for path
  parameters;
* classifies every probe: ``PARITY`` (reference 2xx and Qubit 2xx with a
  compatible page/API payload), ``MISSING`` (reference 2xx, Qubit 404/405/5xx or
  transport error), ``GATED`` (reference 2xx, Qubit typed refusal carrying a
  ``code``), ``DIVERGED`` (both 2xx but incompatible HTML/JSON payload),
  ``REFERENCE_NOT_OK`` / ``QUBIT_ONLY`` (the reference does not demonstrate a
  working capability, recorded for transparency), or ``REFERENCE_UNREACHABLE``.

Safety: loopback targets only; the reference is limited to GET; redirects off
loopback are refused; ``~/.hermes`` is never read or written; tokens are read
from environment variables / the Qubit ``/chat`` shell and never stored in the
report; no service is started, restarted or modified.

Exit codes: 0 = all comparable probes ``PARITY``; 1 = ``GAPS`` or no comparable
probes; 2 = usage error; 3 = ``BLOCKED`` (oracle or Qubit unavailable).

Usage::

    python scripts/parity_oracle_e2e.py --json
    python scripts/parity_oracle_e2e.py --out docs/generated/QUBIT_ORACLE_PARITY.json
    python scripts/parity_oracle_e2e.py --inventory /tmp/parity_inventory.json
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

REPO = Path(__file__).resolve().parents[1]
SCHEMA = "qubit-parity-oracle/1"
DEFAULT_REFERENCE = "http://127.0.0.1:9119/?profile=default"
DEFAULT_QUBIT = "http://127.0.0.1:8890"
DEFAULT_OUT = REPO / "docs" / "generated" / "QUBIT_ORACLE_PARITY.json"
REFERENCE_PORT = 9119
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]"}
TOKEN_RE = re.compile(
    r'window\.__QUBIT_SESSION_TOKEN__\s*=\s*["\']([^"\']+)["\']')
FORBIDDEN_REFERENCE_PATHS = ("~/.hermes",)

# Same shared pages `scripts/hermes_latest_parity_e2e.py` verifies on Qubit.
SHARED_PAGES: Tuple[str, ...] = (
    "/chat", "/sessions", "/files", "/analytics", "/models", "/logs",
    "/cron", "/skills", "/plugins", "/mcp", "/channels", "/webhooks",
    "/pairing", "/profiles", "/profiles/new", "/config", "/env", "/system",
    "/docs",
)
DEFAULT_PAGE_PROBES: Tuple[Tuple[str, str], ...] = (
    (("/?profile=default"), "page"),
    *((path, "page") for path in SHARED_PAGES),
)
# Safe read-only endpoints every latest Hermes/Qubit dashboard exposes.
DEFAULT_API_PROBES: Tuple[Tuple[str, str], ...] = (
    ("/api/status", "api"),
    ("/api/sessions", "api"),
    ("/api/files", "api"),
    ("/api/logs?file=agent&limit=5", "api"),
    ("/api/cron/jobs?profile=all", "api"),
    ("/api/skills", "api"),
    ("/api/dashboard/plugins", "api"),
    ("/api/mcp/servers", "api"),
    ("/api/messaging/platforms", "api"),
    ("/api/webhooks", "api"),
    ("/api/pairing", "api"),
    ("/api/profiles", "api"),
    ("/api/config", "api"),
    ("/api/env", "api"),
    ("/api/system/stats", "api"),
    ("/api/memory", "api"),
    ("/api/model/moa", "api"),
    ("/api/gateway", "api"),
    ("/api/analytics", "api"),
    ("/api/analytics/usage", "api"),
    ("/api/analytics/models", "api"),
)
REACHABILITY_PATHS: Tuple[Tuple[str, str], ...] = (
    ("/api/health", "api"),
    ("/?profile=default", "page"),
)
CLASSIFICATIONS = (
    "PARITY", "MISSING", "GATED", "DIVERGED", "REFERENCE_NOT_OK",
    "QUBIT_ONLY", "REFERENCE_UNREACHABLE",
)
PATH_PARAM_RE = re.compile(r"\{[^}]+\}")
SENTINEL_PATH_PARAM = "oracle-probe-missing"

EXIT_OK = 0
EXIT_GAPS = 1
EXIT_USAGE = 2
EXIT_BLOCKED = 3


class TargetRefused(RuntimeError):
    """Raised for a non-loopback or unsafe target."""


def validate_base(base: str, *, role: str) -> str:
    """Return the normalized loopback origin for *role* or raise."""
    parsed = urllib.parse.urlparse(base)
    if parsed.scheme not in ("http", "https"):
        raise TargetRefused(f"unsupported scheme {parsed.scheme!r}")
    if not parsed.netloc or not parsed.hostname:
        raise TargetRefused(f"{role} base has no host: {base!r}")
    host = parsed.hostname or ""
    if host not in LOOPBACK_HOSTS:
        raise TargetRefused(
            f"refusing non-loopback {role} target {host!r}; loopback only")
    try:
        port = parsed.port
    except ValueError as exc:
        raise TargetRefused(f"invalid {role} port: {exc}")
    if role == "qubit" and port == REFERENCE_PORT:
        raise TargetRefused(
            "refusing Qubit target on port 9119 (the reference dashboard)")
    return f"{parsed.scheme}://{parsed.netloc}"


def validate_reference_base(base: str) -> str:
    """Reference oracle target: loopback only (read-only GET client)."""
    return validate_base(base, role="reference")


def validate_qubit_base(base: str) -> str:
    """Qubit target: loopback only and never the reference dashboard port."""
    return validate_base(base, role="qubit")


class _LoopbackRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Refuse redirects that leave loopback."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        parsed = urllib.parse.urlparse(newurl)
        if (parsed.hostname or "") not in LOOPBACK_HOSTS:
            raise urllib.error.URLError(
                f"refusing redirect off loopback: {parsed.hostname!r}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


@dataclass
class Response:
    status: int
    body: Any = None
    text: str = ""
    content_type: str = ""
    error: str = ""
    url: str = ""


def _parse_body(text: str, content_type: str) -> Any:
    stripped = text.lstrip()
    if "json" in content_type.lower() or stripped.startswith(("{", "[")):
        try:
            return json.loads(text)
        except (TypeError, ValueError):
            return None
    return None


def _header_headers(token: str = "", *, role: str = "qubit") -> Dict[str, str]:
    """Request headers for a read-only probe; never includes an empty token."""
    headers: Dict[str, str] = {
        "Accept": "application/json, text/html;q=0.9, */*;q=0.8",
        "Cache-Control": "no-store",
    }
    if token:
        if role == "qubit":
            headers["X-Qubit-Session-Token"] = token
            headers["X-Hermes-Session-Token"] = token
        else:
            headers["Authorization"] = f"Bearer {token}"
            headers["X-Hermes-Session-Token"] = token
    return headers


class HttpClient:
    """Loopback GET-only client (no mutation method exists on purpose)."""

    def __init__(self, base: str, *, role: str = "qubit",
                 token: str = "", timeout: float = 15.0) -> None:
        if role not in ("qubit", "reference"):
            raise ValueError(f"unknown role {role!r}")
        self.role = role
        self.base = (validate_reference_base(base) if role == "reference"
                     else validate_qubit_base(base))
        self.token = token or ""
        self.timeout = timeout
        self._opener = urllib.request.build_opener(
            _LoopbackRedirectHandler())

    def headers(self) -> Dict[str, str]:
        return _header_headers(self.token, role=self.role)

    def get(self, path: str, timeout: Optional[float] = None) -> Response:
        if not path.startswith("/"):
            path = "/" + path
        url = self.base + path
        req = urllib.request.Request(url, method="GET", headers=self.headers())
        try:
            with self._opener.open(req, timeout=timeout or self.timeout) as resp:
                raw = resp.read()
                text = raw.decode("utf-8", "replace")
                ctype = resp.headers.get("Content-Type", "") if resp.headers else ""
                return Response(int(getattr(resp, "status", 200)),
                                _parse_body(text, ctype), text, ctype, "",
                                resp.geturl())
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
            return Response(int(exc.code), _parse_body(text, ctype), text,
                            ctype, "", getattr(exc, "url", url))
        except Exception as exc:
            return Response(-1, None, "", "", str(exc)[:240], url)


def scrape_session_token(client: Any) -> Tuple[Optional[str], str]:
    """Read the Qubit loopback session token from the served /chat shell."""
    try:
        resp = client.get("/chat")
    except Exception as exc:
        return None, f"GET /chat failed: {exc}"
    if not (200 <= resp.status < 300):
        return None, f"GET /chat -> HTTP {resp.status}"
    match = TOKEN_RE.search(resp.text or "")
    if not match:
        return None, "window.__QUBIT_SESSION_TOKEN__ not found in /chat HTML"
    return match.group(1), "scraped from /chat window.__QUBIT_SESSION_TOKEN__"


def _is_html(resp: Response) -> bool:
    ctype = (resp.content_type or "").lower()
    if "html" in ctype:
        return True
    head = (resp.text or "").lstrip()[:120].lower()
    return head.startswith(("<!doctype html", "<html"))


def _looks_json(resp: Response) -> bool:
    if isinstance(resp.body, (dict, list)):
        return True
    ctype = (resp.content_type or "").lower()
    stripped = (resp.text or "").lstrip()
    return "json" in ctype or stripped.startswith(("{", "["))


def classify_probe(kind: str, ref: Response, qubit: Response) -> str:
    """Classify one reference/Qubit read pair (pure; unit-tested)."""
    if ref.status < 0:
        return "REFERENCE_UNREACHABLE"
    ref_ok = 200 <= ref.status < 300
    q_ok = 200 <= qubit.status < 300
    if not ref_ok:
        return "QUBIT_ONLY" if q_ok else "REFERENCE_NOT_OK"
    if q_ok:
        if kind == "page":
            return "PARITY" if _is_html(ref) and _is_html(qubit) else "DIVERGED"
        # API probes: a Qubit SPA history fallback (HTML 200) is not a payload.
        if not _looks_json(ref) or not _looks_json(qubit):
            return "DIVERGED"
        if isinstance(ref.body, (dict, list)) and qubit.body is None:
            return "DIVERGED"
        return "PARITY"
    if qubit.status < 0 or qubit.status in (404, 405) or qubit.status >= 500:
        return "MISSING"
    if isinstance(qubit.body, dict) and qubit.body.get("code"):
        return "GATED"
    return "MISSING"


def _body_code(resp: Response) -> str:
    if isinstance(resp.body, dict):
        return str(resp.body.get("code") or "")
    return ""


def _body_keys(resp: Response) -> List[str]:
    if isinstance(resp.body, dict):
        return sorted(str(key) for key in resp.body)
    return []


def qubit_path_for(path: str, kind: str) -> str:
    """Map a reference path onto Qubit's compat authority."""
    if kind != "api":
        return path
    if path.startswith("/api/") or path == "/api":
        return "/agent" + path
    return path


def build_probes(inventory_path: Optional[Path] = None
                 ) -> List[Dict[str, str]]:
    """Return deterministic read-only probes (built-in + inventory GET routes).

    Inventory rows may carry ``qubit_route_path`` for an intentional brand
    rename (e.g. reference ``/api/hermes/update/check`` -> Qubit
    ``/api/qubit/update/check``). The reference side is still probed at the
    reference path; only the Qubit side uses the canonical renamed path.
    """
    probes: List[Dict[str, str]] = []
    seen: set = set()

    def add(path: str, kind: str, source: str,
            qubit_path: str = "") -> None:
        key = (path, kind, qubit_path)
        if key in seen:
            return
        seen.add(key)
        entry = {
            "id": f"GET {path}",
            "path": path,
            "kind": kind,
            "source": source,
        }
        if qubit_path:
            entry["qubit_path"] = qubit_path
        probes.append(entry)

    for path, kind in DEFAULT_PAGE_PROBES:
        add(path, kind, "builtin")
    for path, kind in DEFAULT_API_PROBES:
        add(path, kind, "builtin")

    if inventory_path is not None:
        doc = json.loads(Path(inventory_path).read_text(encoding="utf-8"))
        routes = []
        for row in doc.get("rows") or []:
            if row.get("surface") != "route" or row.get("side") != "reference":
                continue
            method = str(row.get("method") or "").upper()
            if method != "GET":
                continue
            rid = str(row.get("id") or "")
            _, _, template = rid.partition(" ")
            template = template.strip()
            if not template.startswith("/"):
                continue
            concrete = PATH_PARAM_RE.sub(SENTINEL_PATH_PARAM, template)
            canonical = str(row.get("qubit_route_path") or "").strip()
            concrete_q = (PATH_PARAM_RE.sub(SENTINEL_PATH_PARAM, canonical)
                          if canonical.startswith("/") else "")
            routes.append((concrete, concrete_q))
        for concrete, concrete_q in sorted(set(routes)):
            add(concrete, "api", "inventory", concrete_q)
    return probes


def _auth_blocker_commands(reference_url: str, qubit_base: str) -> List[str]:
    return [
        f"curl -fsS -o /dev/null -w '%{{http_code}}\\n' '{reference_url}'",
        "ss -ltnp | grep ':9119' || true",
        "python scripts/parity_oracle_e2e.py "
        f"--qubit {qubit_base} --reference {reference_url} --json",
    ]


def _blocked_report(*, code: str, detail: str, reference_url: str,
                    reference_base: str, qubit_base: str,
                    auth: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "schema": SCHEMA,
        "generated_by": "scripts/parity_oracle_e2e.py",
        "read_only": True,
        "reference": {
            "base": reference_base,
            "url": reference_url,
            "role": "behavioral_oracle",
        },
        "qubit": {"base": qubit_base},
        "target_policy": _target_policy(),
        "oracle": {
            "reachable": False,
            "status": "BLOCKED",
            "code": code,
            "detail": detail,
        },
        "auth": auth,
        "summary": {
            "total": 0,
            "counts": {name: 0 for name in CLASSIFICATIONS},
            "comparable": 0,
            "shape_drift": 0,
            "verdict": "BLOCKED",
            "missing_ids": [],
            "gated_ids": [],
            "diverged_ids": [],
        },
        "probes": [],
        "blockers": [f"{code}: {detail}"],
        "next_commands": _auth_blocker_commands(reference_url, qubit_base),
        "limitations": _limitations(),
    }


def _target_policy() -> Dict[str, Any]:
    return {
        "loopback_only": True,
        "reference_read_only": True,
        "http_methods_allowed": ["GET"],
        "reference_redirects_off_loopback": "refused",
        "no_reference_state_mutation": True,
        "never_reads_or_writes_hidden_reference_home": True,
        "no_service_restart_or_start": True,
        "tokens_recorded_in_report": False,
    }


def _limitations() -> List[str]:
    return [
        "bounded probe set: shared dashboard pages, core read APIs, and any "
        "reference GET routes from --inventory; not a full behavioral proof "
        "of every control or side effect",
        "verdict is a bounded comparison result, never a release claim",
        "the reference oracle is read-only GET-only; no mutation or state "
        "fixture is executed on either side",
        "Qubit API probes use the canonical /agent/api/* prefix; pages use "
        "the same route path",
        "reference token (optional QUBIT_PARITY_REF_TOKEN) and Qubit token "
        "are never written to the report",
    ]


def _normalize_probes(probes: Optional[Sequence[Any]]) -> List[Dict[str, str]]:
    if probes is None:
        return build_probes()
    out: List[Dict[str, str]] = []
    for item in probes:
        qubit_path = ""
        if isinstance(item, dict):
            path = str(item.get("path") or "")
            kind = str(item.get("kind") or "api")
            source = str(item.get("source") or "custom")
            qubit_path = str(item.get("qubit_path") or "")
        else:
            path, kind = item[0], item[1]
            path = str(path)
            kind = str(kind)
            source = "custom"
        if not path.startswith("/"):
            path = "/" + path
        entry = {
            "id": f"GET {path}", "path": path, "kind": kind,
            "source": source,
        }
        if qubit_path:
            entry["qubit_path"] = (qubit_path if qubit_path.startswith("/")
                                   else "/" + qubit_path)
        out.append(entry)
    return out


def _check_reference(reference_client: Any) -> Dict[str, Any]:
    """Probe oracle reachability; never fabricates a reachable result."""
    last_error = ""
    last_status = -1
    for path, kind in REACHABILITY_PATHS:
        resp = reference_client.get(path)
        last_status = resp.status
        if 0 < resp.status < 500:
            return {
                "reachable": True,
                "status": "REACHABLE",
                "code": "",
                "detail": f"GET {path} -> HTTP {resp.status}",
                "probe": path,
                "http_status": resp.status,
                "kind": kind,
            }
        last_error = resp.error or f"GET {path} -> HTTP {resp.status}"
    code = "ORACLE_UNAVAILABLE" if last_status < 0 else "ORACLE_UNHEALTHY"
    return {
        "reachable": False,
        "status": "BLOCKED",
        "code": code,
        "detail": last_error or "reference oracle did not answer",
        "probe": REACHABILITY_PATHS[0][0],
        "http_status": last_status,
        "kind": REACHABILITY_PATHS[0][1],
    }


def _check_qubit(qubit_client: Any) -> Dict[str, Any]:
    last_error = ""
    last_status = -1
    for path, kind in REACHABILITY_PATHS:
        q_path = qubit_path_for(path, kind)
        resp = qubit_client.get(q_path)
        last_status = resp.status
        if resp.status > 0 and resp.status < 500:
            return {
                "reachable": True,
                "status": "REACHABLE",
                "code": "",
                "detail": f"GET {path} -> HTTP {resp.status}",
                "probe": path,
                "http_status": resp.status,
                "kind": kind,
            }
        last_error = resp.error or f"GET {path} -> HTTP {resp.status}"
    code = "QUBIT_UNAVAILABLE" if last_status < 0 else "QUBIT_UNHEALTHY"
    return {
        "reachable": False,
        "status": "BLOCKED",
        "code": code,
        "detail": last_error or "Qubit dashboard did not answer",
        "probe": REACHABILITY_PATHS[0][0],
        "http_status": last_status,
        "kind": REACHABILITY_PATHS[0][1],
    }


def run_oracle(*, qubit_base: str = DEFAULT_QUBIT,
               reference_base: str = DEFAULT_REFERENCE,
               reference_token: Optional[str] = None,
               qubit_token: Optional[str] = None,
               inventory_path: Optional[Path] = None,
               timeout: float = 15.0,
               probes: Optional[Sequence[Any]] = None,
               reference_client: Any = None,
               qubit_client: Any = None,
               scrape_qubit_token: bool = True) -> Dict[str, Any]:
    """Compare the live reference oracle and Qubit over read-only GETs."""
    reference_base_norm = validate_reference_base(reference_base)
    qubit_base_norm = validate_qubit_base(qubit_base)
    ref_url = (reference_base.rstrip("/")
               if urllib.parse.urlparse(reference_base).path not in ("", "/")
               else f"{reference_base_norm}/?profile=default")

    if reference_token is None:
        reference_token = os.environ.get("QUBIT_PARITY_REF_TOKEN") or ""
    if reference_client is None:
        reference_client = HttpClient(
            reference_base_norm, role="reference", token=reference_token,
            timeout=timeout)
    if qubit_client is None:
        qubit_client = HttpClient(
            qubit_base_norm, role="qubit", token=qubit_token or "",
            timeout=timeout)

    auth: Dict[str, Any] = {
        "qubit_token_available": bool(qubit_token),
        "qubit_token_source": "provided" if qubit_token else "not consulted",
        "reference_token_env_present": bool(
            os.environ.get("QUBIT_PARITY_REF_TOKEN")),
        "tokens_recorded": False,
    }
    oracle = _check_reference(reference_client)
    if not oracle["reachable"]:
        return _blocked_report(
            code=oracle["code"], detail=oracle["detail"],
            reference_url=ref_url, reference_base=reference_base_norm,
            qubit_base=qubit_base_norm, auth=auth)

    qubit_check = _check_qubit(qubit_client)
    if not qubit_check["reachable"]:
        report = _blocked_report(
            code=qubit_check["code"], detail=qubit_check["detail"],
            reference_url=ref_url, reference_base=reference_base_norm,
            qubit_base=qubit_base_norm, auth=auth)
        report["oracle"] = oracle
        report["qubit"] = {"base": qubit_base_norm, "reachable": False,
                           "status": "BLOCKED",
                           "code": qubit_check["code"],
                           "detail": qubit_check["detail"]}
        return report

    if qubit_token is None and scrape_qubit_token:
        scraped, detail = scrape_session_token(qubit_client)
        auth["qubit_token_source"] = detail
        if scraped:
            auth["qubit_token_available"] = True
            if hasattr(qubit_client, "token"):
                qubit_client.token = scraped

    probe_list = (_normalize_probes(probes) if probes is not None
                  else build_probes(inventory_path))
    rows: List[Dict[str, Any]] = []
    counts = {name: 0 for name in CLASSIFICATIONS}
    shape_drift = 0
    for probe in probe_list:
        path = probe["path"]
        kind = probe["kind"]
        ref_resp = reference_client.get(path)
        q_target = probe.get("qubit_path") or path
        q_path = qubit_path_for(q_target, kind)
        q_resp = qubit_client.get(q_path)
        classification = classify_probe(kind, ref_resp, q_resp)
        counts[classification] = counts.get(classification, 0) + 1
        ref_keys = _body_keys(ref_resp)
        q_keys = _body_keys(q_resp)
        missing_keys = (sorted(set(ref_keys) - set(q_keys))
                        if ref_keys and q_keys else [])
        if classification == "PARITY" and missing_keys:
            shape_drift += 1
        detail = ""
        if classification in ("MISSING", "GATED", "DIVERGED"):
            if q_resp.error:
                detail = q_resp.error[:200]
            else:
                code = _body_code(q_resp)
                detail = (f"reference HTTP {ref_resp.status}, Qubit HTTP "
                          f"{q_resp.status}"
                          + (f" ({code})" if code else ""))
        elif classification == "REFERENCE_UNREACHABLE":
            detail = (ref_resp.error or "reference transport error")[:200]
        rows.append({
            "id": probe["id"],
            "path": path,
            "kind": kind,
            "source": probe.get("source", "builtin"),
            "qubit_path": q_path,
            "reference_status": ref_resp.status,
            "reference_code": _body_code(ref_resp),
            "qubit_status": q_resp.status,
            "qubit_code": _body_code(q_resp),
            "classification": classification,
            "missing_keys": missing_keys,
            "detail": detail,
        })

    comparable = (counts["PARITY"] + counts["MISSING"] + counts["GATED"]
                  + counts["DIVERGED"])
    if counts["MISSING"] or counts["DIVERGED"] or counts["GATED"]:
        verdict = "GAPS"
    elif comparable:
        verdict = "PROBES_MATCH"
    else:
        verdict = "NO_EVIDENCE"
    summary = {
        "total": len(rows),
        "counts": counts,
        "comparable": comparable,
        "shape_drift": shape_drift,
        "verdict": verdict,
        "missing_ids": [r["id"] for r in rows
                        if r["classification"] == "MISSING"],
        "gated_ids": [r["id"] for r in rows
                      if r["classification"] == "GATED"],
        "diverged_ids": [r["id"] for r in rows
                         if r["classification"] == "DIVERGED"],
    }
    blockers: List[str] = []
    for row in rows:
        if row["classification"] in ("MISSING", "GATED", "DIVERGED"):
            blockers.append(
                f"{row['classification']} {row['id']}: {row['detail']}")
    return {
        "schema": SCHEMA,
        "generated_by": "scripts/parity_oracle_e2e.py",
        "read_only": True,
        "reference": {
            "base": reference_base_norm,
            "url": ref_url,
            "role": "behavioral_oracle",
        },
        "qubit": {
            "base": qubit_base_norm,
            "reachable": True,
            "status": "REACHABLE",
            "detail": qubit_check["detail"],
        },
        "target_policy": _target_policy(),
        "oracle": oracle,
        "auth": auth,
        "summary": summary,
        "probes": rows,
        "blockers": blockers,
        "next_commands": ([
            "python scripts/parity_oracle_e2e.py "
            f"--qubit {qubit_base_norm} --reference {ref_url} --json"
        ] if verdict != "PROBES_MATCH" else []),
        "limitations": _limitations(),
    }


def dumps(report: Dict[str, Any]) -> str:
    return json.dumps(report, indent=2, sort_keys=True,
                      ensure_ascii=False) + "\n"


def exit_code(report: Dict[str, Any]) -> int:
    verdict = (report.get("summary") or {}).get("verdict")
    if verdict == "BLOCKED":
        return EXIT_BLOCKED
    if verdict == "PROBES_MATCH":
        return EXIT_OK
    return EXIT_GAPS


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--qubit", default=DEFAULT_QUBIT,
                    help=f"Qubit dashboard base (default {DEFAULT_QUBIT})")
    ap.add_argument("--reference", default=DEFAULT_REFERENCE,
                    help="read-only reference dashboard URL")
    ap.add_argument("--inventory", type=Path, default=None,
                    help="optional parity_inventory.json to add reference GET routes")
    ap.add_argument("--out", default=None,
                    help="write the JSON report to this path (optional)")
    ap.add_argument("--json", action="store_true",
                    help="print the JSON report to stdout")
    ap.add_argument("--timeout", type=float, default=15.0)
    args = ap.parse_args(argv)

    if args.inventory is not None and not args.inventory.is_file():
        print(f"parity oracle: inventory missing: {args.inventory}",
              file=sys.stderr)
        return EXIT_USAGE
    try:
        report = run_oracle(
            qubit_base=args.qubit, reference_base=args.reference,
            inventory_path=args.inventory, timeout=args.timeout)
    except TargetRefused as exc:
        print(f"parity oracle: {exc}", file=sys.stderr)
        return EXIT_USAGE

    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(dumps(report), encoding="utf-8")
    if args.json:
        print(dumps(report), end="")
    else:
        s = report["summary"]
        print(f"parity oracle: verdict={s['verdict']} "
              f"probes={s['total']} counts={s['counts']}")
        print(f"oracle: {report['oracle']['status']} "
              f"{report['oracle'].get('detail', '')}")
        for blocker in report.get("blockers", []):
            print(f"blocker: {blocker}")
        for cmd in report.get("next_commands", []):
            print(f"next: {cmd}")
    return exit_code(report)


if __name__ == "__main__":
    raise SystemExit(main())
