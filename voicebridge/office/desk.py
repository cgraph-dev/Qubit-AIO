"""Owner controls for the Office messages assigned to a single seat."""

import logging
from dataclasses import dataclass, field
from threading import Event, Lock, Thread
from typing import Any
from uuid import uuid4

from filelock import FileLock, Timeout

from . import dispatch, receipts, runner, store, work
from .errors import OfficeError


@dataclass
class _Run:
    agent_id: int
    preview: str = ""
    stop: Event = field(default_factory=Event)
    approval_key: str = field(default_factory=lambda: f"office:{uuid4().hex}")


_active: dict[tuple[str, int], _Run] = {}
_lock = Lock()
log = logging.getLogger(__name__)


def preview(cfg: Any, agent_id: int) -> str:
    """Return only the current answer segment for this desk and seat."""
    from ..qubit_compat import _redact

    path = str(store.db_path(cfg))
    with _lock:
        text = next(
            (run.preview for (database, _), run in _active.items()
             if database == path and run.agent_id == agent_id and run.preview), "",
        )
    return _redact(text)


def unsettled_receipts(cfg: Any) -> list[dict[str, Any]]:
    conn = store.connect(cfg)
    try:
        store.migrate(conn)
        return [dict(row) for row in conn.execute(
            "SELECT r.run_id, r.started_at, r.model, r.cap_cents, a.name AS agent_name"
            " FROM office_run_receipts r LEFT JOIN office_agent a ON a.id=r.agent_id"
            " WHERE r.status!='settled' ORDER BY r.started_at, r.run_id LIMIT 10"
        )]
    finally:
        conn.close()


def settle_receipt(cfg: Any, run_id: str, cents: int, attested_as: str) -> tuple[int, dict[str, Any]]:
    """Keep operator settlement out of the window where a run is recording usage."""
    try:
        with FileLock(str(dispatch.dispatch_lock_path(cfg)), timeout=0):
            receipt = receipts.settle(cfg, run_id, cents=cents, attested_as=attested_as)
    except Timeout:
        return 409, {"ok": False, "code": "OFFICE_DISPATCH_BUSY",
                     "detail": "Wait for the Office worker to finish before recording a charge."}
    return 200, {"ok": True, "run_id": receipt["run_id"]}


def messages(cfg: Any, agent_id: int, *, task_id: int | None = None) -> list[dict[str, Any]]:
    """Read recent queue and review states without copying prompt text."""
    runner._seat(cfg, agent_id)
    path = str(store.db_path(cfg))
    with _lock:
        active = {task: run for (database, task), run in _active.items()
                  if database == path and run.agent_id == agent_id}
    placeholders = ",".join("?" for _ in active) or "NULL"
    conn = store.connect(cfg)
    try:
        store.migrate(conn)
        rows = [dict(row) for row in conn.execute(
            "SELECT t.id, t.status, t.turns_used, t.reviewer_id, t.run_id,"
            " receipt.status AS receipt_status,"
            " (SELECT body FROM office_task_event"
            " WHERE task_id=t.id AND kind='office_run_result' ORDER BY id DESC LIMIT 1) AS run_result"
            " FROM office_message m JOIN office_task t ON t.id=m.task_id"
            " LEFT JOIN office_run_receipts receipt ON receipt.run_id=t.run_id"
            " WHERE m.agent_id=? AND m.status='delivered'"
            " AND (t.assignee_id IS NULL OR t.assignee_id=?)"
            " AND (? IS NULL OR t.id=?)"
            f" ORDER BY CASE WHEN t.id IN ({placeholders}) OR (t.turns_used=0 AND receipt.run_id IS NOT NULL) THEN 0"
            " WHEN t.status='review' THEN 1"
            " WHEN m.id=(SELECT max(id) FROM office_message"
            " WHERE agent_id=m.agent_id AND status='delivered') THEN 2"
            " WHEN t.turns_used=0 AND t.status IN ('open','running','fixing') THEN 3 ELSE 4 END,"
            " CASE WHEN t.turns_used=0 AND t.status IN ('open','running','fixing')"
            " THEN m.id ELSE -m.id END LIMIT 20",
            (agent_id, agent_id, task_id, task_id, *active),
        )]
    finally:
        conn.close()
    for row in rows:
        run = active.get(row["id"])
        row["active"] = run is not None
        row["stopping"] = run is not None and run.stop.is_set()
        row["recovery"] = None
        if row["receipt_status"] and not row["turns_used"] and not row["active"]:
            try:
                with FileLock(str(dispatch.message_lock_path(cfg, row["id"])), timeout=0):
                    row["recovery"] = "interrupted"
            except Timeout:
                row["recovery"] = "processing"
    return rows


def approvals(cfg: Any, agent_id: int) -> list[dict[str, Any]]:
    from .. import qubit_runtime
    from ..redaction import redact_text

    path = str(store.db_path(cfg))
    with _lock:
        runs = [(task_id, run) for (database, task_id), run in _active.items()
                if database == path and run.agent_id == agent_id and not run.stop.is_set()]
    if not runs:
        return []
    qubit_runtime.ensure_path()
    from tools.approval import list_gateway_approvals

    return [
        {"task_id": task_id, "request_id": request["request_id"],
         "description": redact_text(str(request.get("description") or "Tool requires approval"))[:500],
         "command": redact_text(str(request.get("command") or ""))[:2000]}
        for task_id, run in runs for request in list_gateway_approvals(run.approval_key)
    ]


def decide_approval(cfg: Any, agent_id: int, task_id: int,
                    request_id: str, decision: str) -> tuple[int, dict[str, Any]]:
    from .. import qubit_runtime

    qubit_runtime.ensure_path()
    from tools.approval import resolve_gateway_approval

    with _lock:
        run = _active.get((str(store.db_path(cfg)), task_id))
        if run and run.agent_id == agent_id and not run.stop.is_set():
            if resolve_gateway_approval(run.approval_key, decision, request_id=request_id):
                return 200, {"ok": True, "request_id": request_id}
    return 409, {"ok": False, "code": "OFFICE_TOOL_APPROVAL_STALE"}


def start(cfg: Any, agent_id: int, task_id: int) -> tuple[int, dict[str, Any]]:
    """Schedule one explicitly approved task using the native metered runner."""
    row = next(iter(messages(cfg, agent_id, task_id=task_id)), None)
    if row is None:
        return 404, {"ok": False, "code": "OFFICE_TASK_NOT_FOUND"}
    if row["status"] not in ("open", "running", "fixing") or row["turns_used"] or row["run_id"]:
        return 409, {"ok": False, "code": "OFFICE_TASK_NOT_RUNNABLE"}
    from ..redaction import redact_text

    try:
        runner.preflight(cfg, agent_id)
        remaining = work.turn_budget(cfg, agent_id=agent_id).get("remaining")
        if remaining is not None and remaining <= 0:
            return 409, {"ok": False, "code": "OFFICE_TURN_BUDGET_EXHAUSTED",
                         "detail": "This seat has used its turn budget for today."}
    except OfficeError as error:
        return 409, {"ok": False, "code": error.code, "detail": redact_text(error.detail)[:300]}
    key = (str(store.db_path(cfg)), task_id)
    with _lock:
        if key in _active:
            return 409, {"ok": False, "code": "OFFICE_TASK_ACTIVE"}
        run = _Run(agent_id)
        _active[key] = run
    try:
        Thread(target=_run, args=(cfg, agent_id, task_id, key, run), daemon=True,
               name=f"qubit-office-task-{task_id}").start()
    except Exception:
        with _lock:
            _active.pop(key, None)
        raise
    return 202, {"ok": True, "task_id": task_id}


def stop(cfg: Any, agent_id: int, task_id: int) -> tuple[int, dict[str, Any]]:
    """Request the native stop of the exact Office-started turn."""
    key = (str(store.db_path(cfg)), task_id)
    with _lock:
        run = _active.get(key)
        if run is None or run.agent_id != agent_id:
            return 409, {"ok": False, "code": "OFFICE_TASK_NOT_ACTIVE"}
        run.stop.set()
        run.preview = ""
    return 202, {"ok": True, "task_id": task_id}


def _run(cfg: Any, agent_id: int, task_id: int, key: tuple[str, int], run: _Run) -> None:
    def delta(chunk: str | None) -> None:
        with _lock:
            if not run.stop.is_set():
                # The native runtime marks a boundary before tool calls with None.
                run.preview = "" if chunk is None else (run.preview + chunk)[-8192:]

    def execute(turn_cfg: Any, worker: int, prompt: str) -> dict[str, Any]:
        from .. import qubit_runtime

        qubit_runtime.ensure_path()
        from gateway.session_context import clear_session_vars, set_session_vars
        from tools.approval import register_gateway_notify, unregister_gateway_notify
        from tools.approval_context import reset_qubit_interactive_context, set_qubit_interactive_context

        tokens = set_session_vars(platform="local", source="local", session_key=run.approval_key)
        interactive = set_qubit_interactive_context(False)
        # Office polls the existing native approval queue. The notifier marks
        # this session as having a human approval surface.
        register_gateway_notify(run.approval_key, lambda _: None)
        try:
            return runner._default_executor(turn_cfg, worker, prompt, stream_delta=delta,
                                            cancel=run.stop, approval_key=run.approval_key)
        finally:
            unregister_gateway_notify(run.approval_key)
            reset_qubit_interactive_context(interactive)
            clear_session_vars(tokens)
            delta(None)

    try:
        result = dispatch.dispatch(
            cfg, confirmed=True, rounds=1, pool=[agent_id], message_task_id=task_id,
            executor=execute, unmetered=False, requested_by="dashboard:office",
        )
        line = next(iter(result["results"]), {})
        work._trail(
            cfg, task_id, actor="office:dispatch", kind="office_run_result",
            body=line.get("code") or line.get("run_state") or line.get("state") or result["state"],
        )
    except Exception:
        log.exception("Office task %d could not be dispatched", task_id)
        work._trail(cfg, task_id, actor="office:dispatch", kind="office_run_result", body="FAILED")
    finally:
        with _lock:
            _active.pop(key, None)
