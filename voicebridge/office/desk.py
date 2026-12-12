"""Owner controls for the Office messages assigned to a single seat."""

import logging
from threading import Lock, Thread
from typing import Any

from . import dispatch, runner, store, work

_active: set[tuple[str, int]] = set()
_lock = Lock()
log = logging.getLogger(__name__)


def messages(cfg: Any, agent_id: int, *, task_id: int | None = None) -> list[dict[str, Any]]:
    """Read recent queue and review states without copying prompt text."""
    runner._seat(cfg, agent_id)
    path = str(store.db_path(cfg))
    with _lock:
        active = {task for database, task in _active if database == path}
    placeholders = ",".join("?" for _ in active) or "NULL"
    conn = store.connect(cfg)
    try:
        store.migrate(conn)
        rows = [dict(row) for row in conn.execute(
            "SELECT t.id, t.status, t.turns_used, t.reviewer_id,"
            " (SELECT body FROM office_task_event"
            " WHERE task_id=t.id AND kind='office_run_result' ORDER BY id DESC LIMIT 1) AS run_result"
            " FROM office_message m JOIN office_task t ON t.id=m.task_id"
            " WHERE m.agent_id=? AND m.status='delivered'"
            " AND (t.assignee_id IS NULL OR t.assignee_id=?)"
            " AND (? IS NULL OR t.id=?)"
            f" ORDER BY CASE WHEN t.id IN ({placeholders}) THEN 0"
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
        row["active"] = row["id"] in active
    return rows


def start(cfg: Any, agent_id: int, task_id: int) -> tuple[int, dict[str, Any]]:
    """Schedule one explicitly approved task using the native metered runner."""
    row = next(iter(messages(cfg, agent_id, task_id=task_id)), None)
    if row is None:
        return 404, {"ok": False, "code": "OFFICE_TASK_NOT_FOUND"}
    if row["status"] not in ("open", "running", "fixing") or row["turns_used"]:
        return 409, {"ok": False, "code": "OFFICE_TASK_NOT_RUNNABLE"}
    key = (str(store.db_path(cfg)), task_id)
    with _lock:
        if key in _active:
            return 409, {"ok": False, "code": "OFFICE_TASK_ACTIVE"}
        _active.add(key)
    try:
        Thread(target=_run, args=(cfg, agent_id, task_id, key), daemon=True,
               name=f"qubit-office-task-{task_id}").start()
    except Exception:
        with _lock:
            _active.discard(key)
        raise
    return 202, {"ok": True, "task_id": task_id}


def _run(cfg: Any, agent_id: int, task_id: int, key: tuple[str, int]) -> None:
    try:
        result = dispatch.dispatch(
            cfg, confirmed=True, rounds=1, pool=[agent_id], message_task_id=task_id,
            unmetered=False, requested_by="dashboard:office",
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
            _active.discard(key)
