"""Operations and approval requests shared by the dashboard transports."""
from __future__ import annotations

from contextlib import closing
from functools import wraps
import json
import logging
import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import read_cache as _rc
from .qubit_compat_responses import (
    _fail, _gate, _mutation_envelope, _ok, _redact, _res, _staged,
)
from .redaction import redact_obj

_ACTION_STATUS: Dict[Tuple[Path, str, str], Dict[str, Any]] = {}
_ACTION_STATUS_LOCK = threading.Lock()
_ACTION_STATUS_CAP = 64
_ACTION_RECEIPT_DB = "dashboard-operation-receipts.db"
_ACTION_TERMINAL_STATES = ("executed", "failed", "blocked", "cancelled",
                           "rejected")
_PROFILE_OPERATIONS = frozenset({
    "kanban_boards", "kanban_boards_create", "kanban_stats", "kanban_log",
    "kanban_list", "kanban_show", "kanban_current",
    "kanban_create", "kanban_edit", "kanban_move", "kanban_assign",
    "kanban_claim", "kanban_reassign", "kanban_reclaim", "kanban_complete",
    "kanban_block", "kanban_unblock", "kanban_archive", "kanban_restore",
    "kanban_comment", "kanban_link", "kanban_unlink",
})
_PROFILE_OPERATIONS_SESSION = "dashboard:operations"


def operations_profile_config(cfg: Any, query: Dict[str, str]) -> Any:
    from .qubit_compat import _named_state_config, settings_profile_home

    home = settings_profile_home(cfg, query)
    return cfg if home is None else _named_state_config(cfg, home)


def _profiled_operations(handler):
    @wraps(handler)
    def scoped(cfg, q, b, p):
        from .qubit_compat import _settings_profile_error

        try:
            cfg = operations_profile_config(cfg, q)
        except Exception as exc:
            return _settings_profile_error(exc)
        return handler(cfg, q, b, p)

    return scoped


def _named_operations(cfg: Any) -> bool:
    return getattr(cfg, "scoped_profile_home", None) is not None


def _profile_operation_approval(item: Any) -> bool:
    if item is None:
        return False
    prefix, _, operation = str(item.capability).partition(".")
    return prefix == "voice" and operation in _PROFILE_OPERATIONS and (
        (item.meta or {}).get("session") == _PROFILE_OPERATIONS_SESSION
    )


def _named_approval_failure(journal: Any, cid: Optional[str]) -> Optional[Dict[str, Any]]:
    from .approvals import IN_PROGRESS

    item = journal.get(cid) if cid else None
    if not _profile_operation_approval(item) or item.state != IN_PROGRESS:
        return {"state": "failed", "code": "NO_CONFIRMATION",
                "detail": "No matching pending approval in this profile."}
    if item.expires_at <= time.time():
        return {"state": "failed", "code": "APPROVAL_EXPIRED",
                "detail": "This approval expired. Run the operation again to request a new approval."}
    return None


def _persist_action_receipt(scope: Path, name: str, confirmation_id: str,
                            status: Dict[str, Any]) -> None:
    """Keep recent exact receipts in the same profile as their approval journal."""
    path = scope / _ACTION_RECEIPT_DB
    try:
        scope.mkdir(parents=True, exist_ok=True)
        os.close(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600))
        with closing(sqlite3.connect(path, timeout=1.0)) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS receipts (
                    seq INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    confirmation_id TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    UNIQUE (name, confirmation_id)
                )
            """)
            db.execute(
                "INSERT OR IGNORE INTO receipts (name, confirmation_id, payload) VALUES (?, ?, ?)",
                (name, confirmation_id, json.dumps(status)),
            )
            db.execute(
                "DELETE FROM receipts WHERE seq IN "
                "(SELECT seq FROM receipts ORDER BY seq DESC LIMIT -1 OFFSET ?)",
                (_ACTION_STATUS_CAP,),
            )
    except (OSError, sqlite3.Error):
        # The operation has already settled. Keep the listener's receipt available.
        logging.getLogger(__name__).warning("Could not save an Operations receipt")


def record_action_status(cfg: Any, name: str, out: Dict[str, Any],
                         *, confirmation_id: str = "") -> None:
    """Record the real terminal outcome of one named dashboard action."""
    name = str(name or "").strip()
    state = str((out or {}).get("state") or "")
    if not name or state not in _ACTION_TERMINAL_STATES:
        return
    lines: List[str] = []
    detail = _redact(str(out.get("speech") or out.get("detail") or ""))
    if detail:
        lines.append(detail)
    code = out.get("code")
    if code:
        lines.append(f"code: {code}")
    result = out.get("result")
    if result is not None:
        try:
            lines.append(json.dumps(redact_obj(result), indent=2, sort_keys=True)[:8000])
        except (TypeError, ValueError):
            lines.append(_redact(str(result))[:8000])
    status = {
        "name": name, "running": False,
        "exit_code": 0 if state == "executed" else 1,
        "pid": None, "state": state, "code": code, "lines": lines,
    }
    if confirmation_id:
        status["confirmation_id"] = confirmation_id
    scope = Path(cfg.state_dir()).resolve()
    if confirmation_id:
        _persist_action_receipt(scope, name, confirmation_id, status)
    with _ACTION_STATUS_LOCK:
        keys = [(scope, name, "")]
        if confirmation_id:
            keys.insert(0, (scope, name, confirmation_id))
        for key in keys:
            _ACTION_STATUS.pop(key, None)
            _ACTION_STATUS[key] = status
        while len(_ACTION_STATUS) > _ACTION_STATUS_CAP:
            _ACTION_STATUS.pop(next(iter(_ACTION_STATUS)))


def read_action_status(cfg: Any, name: str, confirmation_id: str) -> Optional[Dict[str, Any]]:
    """Read the recorded outcome for this listener and exact action."""
    key = (Path(cfg.state_dir()).resolve(), name, confirmation_id)
    with _ACTION_STATUS_LOCK:
        cached = _ACTION_STATUS.get(key)
    if cached is not None or not confirmation_id:
        return cached
    path = key[0] / _ACTION_RECEIPT_DB
    if not path.is_file():
        return None
    try:
        with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=1.0)) as db:
            match = db.execute(
                "SELECT payload FROM receipts WHERE name = ? AND confirmation_id = ?",
                (name, confirmation_id),
            ).fetchone()
        return json.loads(match[0]) if match else None
    except (OSError, sqlite3.Error, ValueError):
        return None


def h_ops(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    from . import dashboard_ops as OPS
    name = p.get("name", "")
    mapping = {
        "doctor": ("doctor", {}), "dump": ("diagnostics", {}),
        "backup": ("backup_create", {}),
        "prompt-size": ("prompt_budget", {}), "security-audit": ("security", {}),
        "import": ("backup_restore", {}),
        "config-migrate": ("product_migrate", {}),
        "kanban": ("kanban_list", {}), "boards": ("kanban_boards", {}),
        "boards-create": ("kanban_boards_create", {}),
        "cards-create": ("kanban_create", {}),
        "cards-move": ("kanban_move", {}),
        "cards-complete": ("kanban_complete", {}),
        "gateways": ("gateway", {}),
        "gateway-add": ("gateway_add", {}),
        "gateway-show": ("gateway_show", {}),
        "gateway-link": ("gateway_link", {}),
        "gateway-remove": ("gateway_remove", {}),
        "msg-accounts": ("msg_accounts", {}),
        "msg-account-add": ("msg_account_add", {}),
        "msg-account-show": ("msg_account_show", {}),
        "msg-account-remove": ("msg_account_remove", {}),
        "runtime": ("runtime_status", {}),
    }
    if name not in mapping:
        return _gate("OPS_UNKNOWN", f"unknown ops endpoint {name!r}",
                     "use the Qubit operations console (/ops) or CLI", 404)
    op_id, args = mapping[name]
    if b and name in ("checkpoints", "hooks", "import", "backup",
                      "boards-create",
                      "cards-create", "cards-move", "cards-complete",
                      "kanban", "boards", "gateways",
                      "gateway-add", "gateway-show", "gateway-link",
                      "gateway-remove", "msg-accounts",
                      "msg-account-add", "msg-account-show",
                      "msg-account-remove"):
        args = {k: v for k, v in b.items() if isinstance(v, (str, int, float, bool))}
        # ``confirm`` is the pipeline signal, not an op arg.
        args.pop("confirm", None)
        if name == "backup":
            args.pop("output", None)
        if name == "import":
            # The dashboard sends ``{archive, force}``; the canonical
            # backup_restore op takes ``{bundle, passphrase, apply}``.
            if "archive" in args and "bundle" not in args:
                args["bundle"] = args.pop("archive")
            if "force" in args and "apply" not in args:
                args["apply"] = "true" if args.pop("force") else "false"
    if q and name in ("kanban", "boards", "gateways",
                      "gateway-show", "gateway-link", "msg-accounts",
                      "msg-account-show"):
        # Filtered reads: ?board= / ?gateway_id= / ?account_id= (validated
        # by run_op against the voice arg specs; unknown keys fail typed).
        for k, v in q.items():
            if isinstance(v, str) and v:
                args[k] = v
    out = OPS.run_op(cfg, op_id, args, actor="dashboard:user", session="dashboard")
    # B-08: an explicit dashboard action (backup/import) that arrives with
    # ``confirm`` settles its own staged confirmation, re-supplying only the
    # secret args (passphrase) that were withheld from the journal. Without
    # this the control staged a confirmation the UI could never settle.
    if name in ("backup", "import") and b.get("confirm") \
            and out.get("confirmation_id") \
            and out.get("state") != "executed":
        sensitive = {k: b[k] for k in (out.get("sensitive_required") or [])
                     if k in b}
        out = OPS.confirm_op(cfg, str(out["confirmation_id"]),
                             actor="dashboard:user", session="dashboard",
                             sensitive=sensitive)
    ok = out.get("state") == "executed"
    record_action_status(cfg, op_id, out)
    record_action_status(cfg, name, out)
    if out.get("confirmation_id") and not ok:
        return _staged(_redact(out.get("speech", ""))[:300],
                       out["confirmation_id"])
    # B-08/B-15: the Operations console keys its action-log viewer off the
    # response ``name``; return the resolved op id so it renders.
    return (200 if ok else 400), {"ok": ok, "name": op_id, "action": name,
                                  "result": _res(out),
                                  "state": out.get("state"), "code": out.get("code"),
                                  "detail": _redact(out.get("speech", out.get("detail", "")))[:400]}


@_profiled_operations
def h_ops_catalog(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                  p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """Machine-readable operations catalog (same registry as CLI/voice).

    Backs the Qubit-shell operations console: every entry carries its
    group, args schema, and confirmation flag so the React page can render
    real forms and settle staged mutations on the shared journal.
    """
    from . import dashboard_ops as OPS
    try:
        ops = OPS.catalog()
        if _named_operations(cfg):
            ops = [op for op in ops if op["id"] in _PROFILE_OPERATIONS]
    except Exception as exc:
        return _fail(exc)
    return _ok(ops=ops, count=len(ops))


def _ops_result(out: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    ok = out.get("state") == "executed"
    if out.get("confirmation_id") and not ok:
        return _staged(_redact(out.get("speech", ""))[:300],
                       out["confirmation_id"])
    return (200 if ok else 400), {
        "ok": ok, "result": _res(out), "state": out.get("state"),
        "code": out.get("code"),
        "detail": _redact(out.get("speech", out.get("detail", "")))[:400]}


def ops_run_request(cfg: Any, body: Dict[str, Any]) -> Dict[str, Any]:
    """Canonical ``POST /api/ops/run`` execution.

    The single request-parsing/dispatch implementation behind both the classic
    dashboard surface (``webui``) and the SPA compat route: it calls the shared
    ``dashboard_ops.run_op`` operation contract the CLI and voice surfaces use,
    and returns the raw ``dashboard_ops`` envelope. Each transport adapts that
    envelope to its own wire shape (audit ``finding.same_path_dup_8``).
    """
    from . import dashboard_ops as OPS
    if not isinstance(body, dict):
        return {"state": "failed", "code": "MALFORMED", "detail": "body must be an object"}
    op_id = str(body.get("id", "") or "").strip()
    if not op_id:
        return {"state": "failed", "code": "MALFORMED",
                "detail": "id required"}
    raw_args = body.get("args")
    if raw_args is None:
        raw_args = {}
    if not isinstance(raw_args, dict):
        return {"state": "failed", "code": "MALFORMED",
                "detail": "args must be an object"}
    if any(isinstance(value, (dict, list)) for value in raw_args.values()):
        return {"state": "failed", "code": "MALFORMED", "detail": "operation arguments must be scalar values"}
    args = {k: v for k, v in raw_args.items()
            if isinstance(v, (str, int, float, bool))}
    session = "dashboard"
    if _named_operations(cfg):
        if op_id not in _PROFILE_OPERATIONS:
            return {"state": "failed", "code": "OP_PROFILE_UNSUPPORTED",
                    "detail": "This operation is unavailable in the selected profile."}
        session = _PROFILE_OPERATIONS_SESSION
    out = OPS.run_op(cfg, op_id, args, actor="dashboard:user", session=session)
    record_action_status(cfg, op_id, out)
    return out


def _run_catalog_op(cfg: Any, op_id: str,
                    args: Optional[Dict[str, Any]] = None
                    ) -> Tuple[int, Dict[str, Any]]:
    """Run one operation-catalog id on the shared broker.

    The desktop/browser compat routes below are thin adapters: they forward to
    the SAME canonical op id in ``dashboard_ops`` the CLI and voice read, so
    confirmation staging, the emergency stop, and audit stay on one path.
    """
    try:
        out = ops_run_request(cfg, {"id": op_id, "args": args or {}})
    except Exception as exc:
        return _fail(exc)
    if str(out.get("code")) == "MALFORMED":
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": _redact(str(out.get("detail", "")))[:300]}
    return _ops_result(out)


def ops_confirm_request(cfg: Any, body: Dict[str, Any]) -> Dict[str, Any]:
    """Canonical ``POST /api/ops/confirm`` execution.

    One implementation for the classic and SPA surfaces; returns the raw
    ``dashboard_ops`` envelope (audit ``finding.same_path_dup_8``)."""
    from . import dashboard_ops as OPS
    cid = str(body.get("confirmation_id", body.get("id", "")) or "")
    if not cid:
        return {"state": "failed", "code": "MALFORMED",
                "detail": "confirmation_id required"}
    if _named_operations(cfg):
        failure = _named_approval_failure(OPS._journal(cfg), cid)
        if failure is not None:
            return failure
        out = OPS.confirm_registry_op(cfg, cid, session=_PROFILE_OPERATIONS_SESSION)
    else:
        sensitive = body.get("sensitive")
        out = OPS.confirm_op(
            cfg, cid, actor="dashboard:user", session="dashboard",
            sensitive=dict(sensitive) if isinstance(sensitive, dict) else None)
    receipt = out.get("receipt") or {}
    if receipt.get("confirmation_id") == cid:
        op = receipt.get("entry") or receipt.get("op")
        if op:
            record_action_status(cfg, op, out, confirmation_id=cid)
    return out


def ops_cancel_request(cfg: Any, body: Dict[str, Any]) -> Dict[str, Any]:
    """Cancel through the broker and record the targeted operation's outcome."""
    from . import dashboard_ops as OPS
    from .approvals import DENIED

    cid = str(body.get("confirmation_id", body.get("id", "")) or "") or None
    if _named_operations(cfg):
        failure = _named_approval_failure(OPS._journal(cfg), cid)
        if failure is not None:
            return failure
        out = OPS.cancel_registry_op(cfg, cid, session=_PROFILE_OPERATIONS_SESSION)
    else:
        out = OPS.cancel_op(cfg, cid, actor="dashboard:user", session="dashboard")
    if cid and out.get("state") == "executed":
        try:
            item = OPS._journal(cfg).get(cid)
        except Exception:
            return out
        prefix, _, op = str(getattr(item, "capability", "")).partition(".")
        if op and prefix in ("voice", "dashboard") and item.state == DENIED:
            record_action_status(cfg, op, {**out, "state": "cancelled"}, confirmation_id=cid)
    return out


@_profiled_operations
def h_ops_run(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
              p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """Run any catalog operation on the shared broker (same path as CLI/voice).

    Body: ``{"id": <op-id>, "args": {...}}``. Reads execute immediately;
    confirmed mutations stage a single-use confirmation on the shared
    journal and answer 409 (never a fabricated 2xx).
    """
    try:
        out = ops_run_request(cfg, b)
    except Exception as exc:
        return _fail(exc)
    if str(out.get("code", "")) == "MALFORMED":
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": _redact(str(out.get("detail", "")))[:300]}
    return _ops_result(out)


_APPROVAL_DISPLAY_FIELDS = ("action", "risk", "requested_by", "session",
                            "op", "name", "target")


def _approval_display_meta(approval: Any) -> Dict[str, str]:
    """Safe, redacted display metadata for a pending approval row.

    The journal's ``meta`` carries whatever the staging channel needed to
    settle the record (staged args, sensitive-field NAMES, payloads, digests).
    None of that belongs on the read surface: it is either secret-bearing or
    meaningless to a reviewer. Only the bounded, human-meaningful keys are
    projected, and every value passes the same redaction as the summary.
    """
    meta = getattr(approval, "meta", {}) or {}
    if not isinstance(meta, dict):
        return {}
    out: Dict[str, str] = {}
    for key in _APPROVAL_DISPLAY_FIELDS:
        value = meta.get(key)
        if value in (None, "", []):
            continue
        out[key] = _redact(str(value))[:64]
    # ``action`` reads ``op`` on dashboard confirmations; expose one canonical
    # field so the UI does not have to know each channel's spelling.
    if "action" not in out and "op" in out:
        out["action"] = out["op"]
    # ``requested_by`` falls back to the actor/issuer the channel recorded.
    if "requested_by" not in out:
        for alias in ("actor", "issued_by", "requested_by"):
            value = meta.get(alias)
            if value not in (None, ""):
                out["requested_by"] = _redact(str(value))[:64]
                break
    return out


@_profiled_operations
def h_approvals_list(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                     p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    """Pending confirmations on the SHARED journal (same records CLI
    `qubit approvals`, voice yes/no, and the classic dashboard settle).
    The pending-approvals banner polls this; confirm/cancel below settle
    through the same OPS journal path — one permission/confirmation path.

    Each row additionally carries bounded, redacted DISPLAY metadata (action,
    risk, requested_by, session) pulled from the journal record's own meta so
    a reviewer can see what is being asked. Raw staged args/payloads/digests
    are never projected.
    """
    from .approvals import ApprovalJournal
    journal_path = Path(cfg.state_dir()) / "approvals.jsonl"
    named = _named_operations(cfg)
    cache_key = _rc.cfg_key(cfg, "approvals", _rc.stamp_of(journal_path), named)
    cached = _rc.get(cache_key)
    if cached is not None and all(
        row["expires_at"] > time.time() for row in cached[1]["approvals"]
    ):
        return cached[0], cached[1]
    try:
        journal = ApprovalJournal(journal_path, default_ttl_s=120.0)
        items = []
        for a in journal.pending():
            if named and not _profile_operation_approval(a):
                continue
            row = {"id": a.id, "capability": str(a.capability or ""),
                   "summary": _redact(a.summary)[:300],
                   "created_at": a.created_at, "expires_at": a.expires_at,
                   "state": a.state}
            row.update(_approval_display_meta(a))
            if row["capability"] in {
                "qubit.pairing.approve", "qubit.pairing.clear_pending",
                "qubit.pairing.create", "qubit.pairing.revoke",
            }:
                # The pairing journal keeps a proof of the form inputs.
                row["confirm_in_form"] = True
            items.append(row)
    except Exception as exc:
        return _fail(exc)
    result = _ok(approvals=items, count=len(items))
    # The journal is append-only; its stamp invalidates the entry as soon as a
    # confirmation is staged or settled (in this process or another).
    _rc.put(cache_key, result, _rc.ttl_seconds("approvals", 30.0))
    return result


def _confirm_payload(out: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    ok = out.get("state") == "executed"
    return (200 if ok else 400), {
        "ok": ok, "state": out.get("state"), "code": out.get("code"),
        "detail": _redact(out.get("speech", out.get("detail", "")))[:400],
        "receipt": out.get("receipt")}


@_profiled_operations
def h_ops_confirm(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                  p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    cid = str(b.get("confirmation_id", b.get("id", "")) or "").strip()
    if cid and not _named_operations(cfg):
        # The canonical skill/toolset mutation contracts own their journal ids;
        # try them before the dashboard-ops registry so /api/ops/confirm is the
        # ONE standard settle for every staged mutation. Foreign ids return
        # ``None`` and fall through unchanged.
        from .verified_skills import mutations as SM
        owned = SM.settle_skill_mutation_if_owned(
            cfg, cid, actor="dashboard:user", session="dashboard")
        if owned is not None:
            return _mutation_envelope(owned)
        from . import toolsets as TS
        owned = TS.settle_toolset_mutation_if_owned(
            cfg, cid, actor="dashboard:user", session="dashboard")
        if owned is not None:
            return _mutation_envelope(owned)
    out = ops_confirm_request(cfg, b)
    if str(out.get("code", "")) == "MALFORMED":
        return 400, {"ok": False, "code": "MALFORMED",
                     "detail": _redact(str(out.get("detail", "")))[:300]}
    return _confirm_payload(out)


@_profiled_operations
def h_ops_cancel(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                 p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    return _confirm_payload(ops_cancel_request(cfg, b))
