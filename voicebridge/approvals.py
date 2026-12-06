"""Durable human-in-the-loop approval journal (Packet 1B).

Adapts the pinned CopilotKit state machine (InProgress -> Executing -> Complete,
respond exposed only while executing, settle exactly once, abort settles
pending work as an explicit outcome) to a restart-safe Python store backed by
an append-only JSONL journal. Divergence from upstream (documented in
docs/archive/2026-09-21/UPSTREAM_REUSE.md R2): records survive bridge restarts; CopilotKit's hook
is in-memory only.
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from filelock import FileLock

IN_PROGRESS = "in_progress"      # awaiting user response (respond available)
EXECUTING = "executing"          # approved, target action running
COMPLETE = "complete"
ABORTED = "aborted"
DENIED = "denied"
TERMINAL = {COMPLETE, ABORTED, DENIED}


def _invalidate_read_cache() -> None:
    """Drop the dashboard's pending-approvals snapshot after a transition.

    The read cache is an optional dashboard optimization (disabled under
    pytest); importing lazily keeps this durable journal free of a hard
    dependency on it and never fails a state transition if the cache module is
    unavailable.
    """
    try:
        from . import read_cache

        read_cache.invalidate("approvals")
    except Exception:  # noqa: BLE001 - cache invalidation is never fatal
        pass


@dataclass
class Approval:
    id: str
    capability: str
    summary: str
    created_at: float
    expires_at: float
    state: str = IN_PROGRESS
    decision: Optional[str] = None     # approve | deny | abort
    settled_at: Optional[float] = None
    meta: Dict[str, Any] = field(default_factory=dict)


class ApprovalJournal:
    """Settle-once approvals durable across restarts.

    Packet 2B: ``event_sink`` is an optional callback ``(name, approval)``
    invoked after each durable state transition (required / settled /
    finished / aborted) so the typed event stream mirrors approvals.
    Durability never depends on the sink: sink exceptions are logged and
    swallowed AFTER the journal append, never before it.
    """

    def __init__(self, path: Path, clock: Any = None,
                 default_ttl_s: float = 600.0,
                 event_sink: Optional[Any] = None):
        self.path = Path(path)
        self._clock = clock or time.time
        self._ttl = float(default_ttl_s)
        self.event_sink = event_sink
        self._lock = threading.Lock()
        self._file_lock = FileLock(f"{self.path}.lock")
        self._items: Dict[str, Approval] = {}
        self._loaded_version = None
        self._refresh()

    def _emit(self, name: str, item: Approval) -> None:
        if self.event_sink is None:
            return
        try:
            self.event_sink(name, item)
        except Exception as exc:  # noqa: BLE001 - observability boundary
            import logging
            logging.getLogger(__name__).warning(
                "approval event sink failed (%s/%s): %s", name, item.id, exc)

    # ------------------------------------------------------------ persistence
    def _version(self) -> Optional[Tuple[int, int, int, int]]:
        try:
            stat = self.path.stat()
        except FileNotFoundError:
            return None
        return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns

    def _refresh(self) -> None:
        version = self._version()
        if version == self._loaded_version:
            return
        items: Dict[str, Approval] = {}
        if version is not None:
            try:
                with self.path.open(encoding="utf-8", errors="replace") as journal:
                    for line in journal:
                        try:
                            item = Approval(**json.loads(line))
                            if not isinstance(item.id, str):
                                continue
                            previous = items.get(item.id)
                            if (previous is None or
                                    (item.settled_at or 0) >= (previous.settled_at or 0)):
                                items[item.id] = item
                        except (TypeError, ValueError):
                            continue  # torn record
            except FileNotFoundError:
                version = None
        self._items = items
        self._loaded_version = version

    @contextmanager
    def _write(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock, self._file_lock:
            self._refresh()
            yield

    def _append(self, item: Approval) -> None:
        """Write and publish a record under the journal's write lock."""
        record = (json.dumps(asdict(item), separators=(",", ":")) + "\n").encode("utf-8")
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a+b") as journal:
            if journal.tell():
                journal.seek(-1, os.SEEK_END)
                if journal.read(1) != b"\n":
                    # Isolate a torn tail from the next durable transition.
                    record = b"\n" + record
            journal.write(record)
            journal.flush()
            os.fsync(journal.fileno())
        self._items[item.id] = item
        self._loaded_version = self._version()

    # ------------------------------------------------------------- operations
    def create(self, capability: str, summary: str, *,
               ttl_s: Optional[float] = None, **meta: Any) -> Approval:
        now = self._clock()
        ttl = float(ttl_s) if ttl_s is not None else self._ttl
        item = Approval(id=uuid.uuid4().hex, capability=capability,
                        summary=summary[:300], created_at=now,
                        expires_at=now + max(1.0, min(ttl, 86400.0)), meta=meta)
        with self._write():
            self._append(item)
        self._emit("approval.required", item)
        _invalidate_read_cache()
        return item

    def get(self, approval_id: str) -> Optional[Approval]:
        with self._lock:
            self._refresh()
            return self._items.get(approval_id)

    def pending(self) -> List[Approval]:
        now = self._clock()
        with self._lock:
            self._refresh()
            live = [a for a in self._items.values() if a.state == IN_PROGRESS]
        return [a for a in live if a.expires_at > now]

    def history(self, *, kind: str = "", limit: int = 50, offset: int = 0
                ) -> Dict[str, Any]:
        """Terminal approval records (settled/aborted/denied/expired), newest
        first. *kind* filters by capability prefix; *limit*/*offset* page."""
        now = self._clock()
        with self._lock:
            self._refresh()
            items = [a for a in self._items.values()
                     if a.state in TERMINAL
                     or (a.state == IN_PROGRESS and a.expires_at <= now)]
        prefix = str(kind or "").strip()
        if prefix:
            items = [a for a in items if str(a.capability).startswith(prefix)]
        items.sort(key=lambda a: a.created_at, reverse=True)
        total = len(items)
        start = max(0, int(offset))
        page = items[start:start + max(1, int(limit))]
        next_cursor = start + len(page) if start + len(page) < total else None
        return {"items": page, "total": total, "next_cursor": next_cursor}

    def respond(self, approval_id: str, decision: str) -> Approval:
        """Use the first response and return it again for later responses."""
        item, _ = self._respond(approval_id, decision)
        return item

    def respond_pending(self, approval_id: str, decision: str) -> Optional[Approval]:
        """Respond only if this request made the durable transition."""
        item, changed = self._respond(approval_id, decision)
        return item if changed else None

    def _respond(self, approval_id: str, decision: str) -> Tuple[Approval, bool]:
        if decision not in ("approve", "deny"):
            raise ValueError("decision must be 'approve' or 'deny'")
        with self._write():
            item = self._items[approval_id]
            if item.state != IN_PROGRESS:
                return item, False
            now = self._clock()
            if item.expires_at <= now:
                item = replace(item, state=ABORTED, decision="abort", settled_at=now)
                event = "approval.aborted"
            else:
                item = replace(item, state=EXECUTING if decision == "approve" else DENIED,
                               decision=decision, settled_at=now if decision == "deny" else None)
                event = "approval.settled"
            self._append(item)
        self._emit(event, item)
        _invalidate_read_cache()
        return item, True

    def finish(self, approval_id: str) -> Approval:
        """Move an approved/EXECUTING record to COMPLETE (single terminal)."""
        with self._write():
            item = self._items[approval_id]
            if item.state == COMPLETE:
                return item
            if item.state != EXECUTING:
                raise AssertionError(f"finish on {item.state}")
            item = replace(item, state=COMPLETE, settled_at=self._clock())
            self._append(item)
        self._emit("approval.finished", item)
        _invalidate_read_cache()
        return item

    def abort(self, approval_id: str) -> Approval:
        """Abort path: pending -> ABORTED; executing -> ABORTED (explicit)."""
        with self._write():
            item = self._items[approval_id]
            if item.state in TERMINAL:
                return item
            item = replace(item, state=ABORTED, decision="abort", settled_at=self._clock())
            self._append(item)
        self._emit("approval.aborted", item)
        _invalidate_read_cache()
        return item

    def sweep_expired(self) -> int:
        now = self._clock()
        n = 0
        swept: List[Approval] = []
        with self._write():
            for item in self._items.values():
                if item.state == IN_PROGRESS and item.expires_at <= now:
                    item = replace(item, state=ABORTED, decision="abort", settled_at=now)
                    self._append(item)
                    swept.append(item)
                    n += 1
        for item in swept:
            self._emit("approval.aborted", item)
        if n:
            _invalidate_read_cache()
        return n
