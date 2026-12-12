"""Owner controls for the Office messages assigned to a single seat."""

import logging
from dataclasses import dataclass, field
from threading import Event, Lock, Thread
from typing import Any

from filelock import FileLock, Timeout

from . import dispatch, receipts, runner, store, work
from .errors import OfficeError


@dataclass
class _Run:
    agent_id: int
    preview: str = ""
    stop: Event = field(default_factory=Event)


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
        active = {task for database, task in _active if database == path}
        stopping = {task for (database, task), run in _active.items() if database == path and run.stop.is_set()}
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
    linked = any(row["receipt_status"] and not row["turns_used"] for row in rows)
    dispatch_busy = False
    if linked:
        try:
            with FileLock(str(dispatch.dispatch_lock_path(cfg)), timeout=0):
                pass
        except Timeout:
            dispatch_busy = True
    for row in rows:
        row["active"] = row["id"] in active
        row["stopping"] = row["id"] in stopping
        row["recovery"] = None
        if row["receipt_status"] and not row["turns_used"] and not row["active"]:
            row["recovery"] = "processing" if dispatch_busy else "interrupted"
    return rows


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
        try:
            return runner._default_executor(turn_cfg, worker, prompt, stream_delta=delta,
                                            cancel=run.stop)
        finally:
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
