"""``qubit logs`` — view and filter Qubit log files.

Supports tailing, following, session filtering, level filtering,
component filtering, and relative time ranges.  All log files live
under ``~/.qubit/logs/``.

Usage examples::

    qubit logs                    # last 50 lines of agent.log
    qubit logs -f                 # follow agent.log in real time
    qubit logs errors             # last 50 lines of errors.log
    qubit logs gateway -n 100    # last 100 lines of gateway.log
    qubit logs gui -f            # follow gui.log (dashboard/pty/ws)
    qubit logs desktop -f        # follow desktop.log (Electron app boot/backend)
    qubit logs update            # last 50 lines of update.log (qubit update mirror)
    qubit logs handoff           # last 50 lines of desktop-update-handoff.log
    qubit logs --level WARNING    # only WARNING+ lines
    qubit logs --session abc123   # filter by session ID substring
    qubit logs --component tools  # only tool-related lines
    qubit logs --since 1h         # lines from the last hour
    qubit logs --since 30m -f     # follow, starting 30 min ago
"""

import hashlib
import os
import re
from collections import deque
from contextlib import ExitStack
from dataclasses import dataclass
from itertools import chain, islice
import stat
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import BinaryIO, Optional, Sequence

from qubit_constants import get_qubit_home, display_qubit_home, get_default_qubit_root

# Known log files (name → filename)
LOG_FILES = {
    "agent": "agent.log",
    "errors": "errors.log",
    "gateway": "gateway.log",
    "gui": "gui.log",
    "desktop": "desktop.log",
    # Full stdout/stderr mirror of the last `qubit update` runs (written by
    # qubit_cli.main's _UpdateOutputStream; append-only across runs). When a
    # Desktop-driven update fails at the Electron rebuild the ONLY artifacts
    # holding the root cause are this file and the hand-off log below, so
    # `qubit logs list` (a directory scan) showing them without readable
    # keys was an inconsistency of its own.
    "update": "update.log",
    # Desktop-driven update hand-off (scripts/desktop-update/windows.ps1 +
    # posix.sh): stage log including the `desktop --force-build --build-only`
    # retry stderr.
    "handoff": "desktop-update-handoff.log",
    # Every stdio MCP subprocess's stderr (tools/mcp_tool.py redirects it
    # here, with per-server session markers) — the "MCP output channel".
    "mcp": "mcp-stderr.log",
}

# "2026-04-05 22:35:00[,123]" at the start of a line; update.log /
# desktop-update-handoff.log stamp with the shell's ISO-8601 "T" shape
# ("2026-09-29T21:36:18+08:00", "=== qubit update started 2026-09-29T21:36:18 ===").
_TS_RE = re.compile(r"(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2})")
_LEVEL_RE = re.compile(r"\s(DEBUG|INFO|WARNING|ERROR|CRITICAL)\s")
# Logger name: the token before ":" after the level and optional "[session]" tag,
# e.g. "INFO gateway.run:" or "INFO [sess_abc] tools.terminal_tool:".
_LOGGER_NAME_RE = re.compile(r"\s(?:DEBUG|INFO|WARNING|ERROR|CRITICAL)(?:\s+\[.*?\])?\s+(\S+):")
_LEVEL_ORDER = {"DEBUG": 0, "INFO": 1, "WARNING": 2, "ERROR": 3, "CRITICAL": 4}

# The update/refresh mirrors are written under the ROOT Qubit home, not the active
# profile home (they describe the checkout, which every profile shares).
ROOT_HOME_LOGS = frozenset({"update", "handoff"})


def log_file_path(log_name: str) -> Optional[Path]:
    """Where *log_name* lives (doesn't check existence); None for an unknown name."""
    filename = LOG_FILES.get(log_name)
    if filename is None:
        return None
    home = get_default_qubit_root() if log_name in ROOT_HOME_LOGS else get_qubit_home()
    return home / "logs" / filename


def _parse_since(since_str: str) -> Optional[datetime]:
    """Parse a relative time like '1h', '30m', '2d' into a cutoff; None if unparseable."""
    match = re.match(r"^(\d+)\s*([smhd])$", since_str.strip().lower())
    if not match:
        return None
    unit = {"s": "seconds", "m": "minutes", "h": "hours", "d": "days"}[match.group(2)]
    return datetime.now() - timedelta(**{unit: int(match.group(1))})


def _parse_line_timestamp(line: str) -> Optional[datetime]:
    m = _TS_RE.search(line)
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1).replace("T", " "), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def _extract_level(line: str) -> Optional[str]:
    m = _LEVEL_RE.search(line)
    return m.group(1) if m else None


def _extract_logger_name(line: str) -> Optional[str]:
    m = _LOGGER_NAME_RE.search(line)
    return m.group(1) if m else None


def _line_matches_component(line: str, prefixes: Sequence[str]) -> bool:
    name = _extract_logger_name(line)
    return name is not None and name.startswith(tuple(prefixes))


def _matches_filters(
    line: str,
    *,
    min_level: Optional[str] = None,
    session_filter: Optional[str] = None,
    since: Optional[datetime] = None,
    component_prefixes: Optional[Sequence[str]] = None,
) -> bool:
    """Whether one line passes all active filters (a line without a timestamp/level passes those);
    ``_LineFilter`` decides for unstamped continuation lines."""
    if since is not None:
        ts = _parse_line_timestamp(line)
        if ts is not None and ts < since:
            return False
    if min_level is not None:
        level = _extract_level(line)
        if level is not None and _LEVEL_ORDER.get(level, 0) < _LEVEL_ORDER.get(min_level, 0):
            return False
    if session_filter is not None and session_filter not in line:
        return False
    return component_prefixes is None or _line_matches_component(line, component_prefixes)


class _LineFilter:
    """Stateful ``_matches_filters`` over consecutive lines of one file. A line with no stamp continues
    the record above it (traceback frames, multi-line messages), so it takes that record's verdict."""

    def __init__(self, **filters):
        self._filters = filters
        self._carry: Optional[bool] = None

    def __call__(self, line: str) -> bool:
        if _parse_line_timestamp(line) is not None:
            self._carry = _matches_filters(line, **self._filters)
        elif self._carry is None:
            # Before the first stamp: this record's time and level are unknown.
            timed = self._filters.get("since") is not None or self._filters.get("min_level") is not None
            return not timed and _matches_filters(line, **self._filters)
        return self._carry


def tail_log(
    log_name: str = "agent",
    *,
    num_lines: int = 50,
    follow: bool = False,
    level: Optional[str] = None,
    session: Optional[str] = None,
    since: Optional[str] = None,
    component: Optional[str] = None,
) -> None:
    """Read and display log lines, optionally following in real time.

    Parameters
    ----------
    log_name
        Which log to read: ``"agent"``, ``"errors"``, ``"gateway"``, ``"gui"``,
        ``"desktop"``, ``"update"``, ``"handoff"``.
    num_lines
        Number of recent lines to show (before follow starts).
    follow
        If True, keep watching for new lines (Ctrl+C to stop).
    level
        Minimum log level to show (e.g. ``"WARNING"``).
    session
        Session ID substring to filter on.
    since
        Relative time string (e.g. ``"1h"``, ``"30m"``).
    component
        Component name to filter by (e.g. ``"gateway"``, ``"tools"``).
    """
    filename = LOG_FILES.get(log_name)
    if filename is None:
        print(f"Unknown log: {log_name!r}. Available: {', '.join(sorted(LOG_FILES))}")
        sys.exit(1)

    log_path = log_file_path(log_name)
    if not log_path.exists():
        print(f"Log file not found: {log_path}")
        print("(Logs are created when Qubit runs — try 'qubit chat' first)")
        sys.exit(1)

    since_dt = None
    if since:
        since_dt = _parse_since(since)
        if since_dt is None:
            print(f"Invalid --since value: {since!r}. Use format like '1h', '30m', '2d'.")
            sys.exit(1)

    min_level = level.upper() if level else None
    if min_level and min_level not in _LEVEL_ORDER:
        print(f"Invalid --level: {level!r}. Use DEBUG, INFO, WARNING, ERROR, or CRITICAL.")
        sys.exit(1)

    component_prefixes = None
    if component:
        from qubit_logging import COMPONENT_PREFIXES
        component_lower = component.lower()
        if component_lower not in COMPONENT_PREFIXES:
            available = ", ".join(sorted(COMPONENT_PREFIXES))
            print(f"Unknown component: {component!r}. Available: {available}")
            sys.exit(1)
        component_prefixes = COMPONENT_PREFIXES[component_lower]

    filters = dict(min_level=min_level, session_filter=session,
                   since=since_dt, component_prefixes=component_prefixes)
    has_filters = any(v is not None for v in filters.values())

    try:
        lines = _read_tail(log_path, num_lines, has_filters=has_filters, **filters)
    except PermissionError:
        print(f"Permission denied: {log_path}")
        sys.exit(1)

    filter_parts = [
        f"{label}={value}" for label, value in
        (("level>", min_level), ("session", session), ("component", component), ("since", since))
        if value
    ]
    filter_desc = f" [{', '.join(filter_parts)}]" if filter_parts else ""
    mode = "Ctrl+C to stop" if follow else f"last {num_lines}"
    print(f"--- {display_qubit_home()}/logs/{filename}{filter_desc} ({mode}) ---")

    for line in lines:
        print(line, end="")

    if not follow:
        return
    try:
        _follow_log(log_path, **filters)
    except KeyboardInterrupt:
        print("\n--- stopped ---")


class LogSnapshotExpired(ValueError):
    """The log file changed identity or was truncated between page requests."""


def _snapshot_fingerprint(stream, end: int) -> str:
    """Sample the captured extent without reading any bytes appended after it."""
    width = min(4096, end)
    stream.seek(0)
    head = stream.read(width)
    if len(head) != width:
        raise LogSnapshotExpired
    digest = hashlib.blake2s(head, digest_size=16)
    if end > width:
        tail_start = max(width, end - width)
        stream.seek(tail_start)
        tail = stream.read(end - tail_start)
        if len(tail) != end - tail_start:
            raise LogSnapshotExpired
        digest.update(tail)
    return digest.hexdigest()


@dataclass
class _LogExtent:
    path: Path
    stream: BinaryIO
    identity: tuple[int, int]
    end: int
    fingerprint: str


def _log_snapshot_paths(path: Path) -> list[Path]:
    """Find numbered rotations in newest-first order, with the active log first."""
    prefix = path.name + "."
    archives = []
    try:
        with os.scandir(path.parent) as entries:
            for entry in entries:
                suffix = entry.name.removeprefix(prefix)
                if (entry.name.startswith(prefix) and suffix.isascii() and suffix.isdecimal()
                        and not suffix.startswith("0") and entry.is_file(follow_symlinks=False)):
                    archives.append((len(suffix), suffix, path.parent / entry.name))
    except FileNotFoundError:
        pass
    return [path, *(archive for _, _, archive in sorted(archives))]


def _open_log_archive(path: Path) -> BinaryIO:
    flags = getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    return open(path, "rb", opener=lambda name, mode: os.open(name, mode | flags))


def _capture_log_extents(path: Path, paths: list[Path], stack: ExitStack,
                         active_end: Optional[int]) -> list[_LogExtent]:
    extents = []
    for candidate in paths:
        try:
            stream = stack.enter_context(
                candidate.open("rb") if candidate == path else _open_log_archive(candidate),
            )
        except FileNotFoundError:
            if candidate != path:
                raise LogSnapshotExpired from None
            continue
        st = os.fstat(stream.fileno())
        if not stat.S_ISREG(st.st_mode):
            raise LogSnapshotExpired
        end = active_end if candidate == path and active_end is not None else st.st_size
        if end > st.st_size:
            raise LogSnapshotExpired
        extents.append(_LogExtent(candidate, stream, (st.st_dev, st.st_ino), end,
                                  _snapshot_fingerprint(stream, end)))
    return extents


def _check_log_extents(path: Path, paths: list[Path], extents: list[_LogExtent]) -> None:
    if _log_snapshot_paths(path) != paths:
        raise LogSnapshotExpired
    for extent in extents:
        try:
            st = extent.path.stat(follow_symlinks=extent.path == path)
        except FileNotFoundError:
            raise LogSnapshotExpired from None
        if ((st.st_dev, st.st_ino) != extent.identity
                or st.st_size < extent.end
                or (extent.path != path and st.st_size != extent.end)
                or _snapshot_fingerprint(extent.stream, extent.end) != extent.fingerprint):
            raise LogSnapshotExpired
    if not any(extent.path == path for extent in extents) and path.exists():
        raise LogSnapshotExpired


def _reverse_snapshot_lines(stream, end: int):
    """Yield physical lines from the end of an already opened log snapshot."""
    pending = b""
    tail = True
    while end:
        size = min(65536, end)
        end -= size
        stream.seek(end)
        chunk = stream.read(size)
        if len(chunk) != size:
            raise LogSnapshotExpired
        parts = (chunk + pending).split(b"\n")
        pending = parts.pop(0)
        if tail and parts and not parts[-1]:
            parts.pop()
        tail = False
        for line in reversed(parts):
            yield line.rstrip(b"\r").decode("utf-8", errors="replace") + "\n"
    if not tail:
        yield pending.decode("utf-8-sig", errors="replace") + "\n"


def read_log_page(path: Path, *, limit: int, offset: int, snapshot: str = "",
                  level: Optional[str] = None, component: Optional[str] = None,
                  search: Optional[str] = None, redact=None) -> dict:
    """Page through the active log and numbered rotations while writes continue."""
    from qubit_logging import COMPONENT_PREFIXES

    min_level = level.upper() if level else None
    if min_level == "ALL":
        min_level = None
    if min_level and min_level not in _LEVEL_ORDER:
        raise ValueError(f"Unknown log level: {level}")
    prefix = None
    if component and component.lower() != "all":
        prefix = COMPONENT_PREFIXES.get(component.lower())
        if prefix is None:
            raise ValueError(f"Unknown component: {component}")
    page = {"lines": [], "offset": offset, "limit": limit, "returned": 0,
            "has_more": False, "next_offset": None, "snapshot": None}
    with ExitStack() as stack:
        active_end = None
        if snapshot:
            try:
                version, end, _ = snapshot.split(":", 2)
                active_end = int(end, 16)
                if version != "logs1" or active_end < 0:
                    raise ValueError
            except ValueError:
                raise LogSnapshotExpired from None
        paths = _log_snapshot_paths(path)
        extents = _capture_log_extents(path, paths, stack, active_end)
        if not extents:
            if snapshot:
                raise LogSnapshotExpired
            return page
        active_end = next((extent.end for extent in extents if extent.path == path), 0)
        manifest = [(e.path.name, e.identity, e.end, e.fingerprint) for e in extents]
        digest = hashlib.blake2s(repr(manifest).encode("utf-8"), digest_size=16).hexdigest()
        page["snapshot"] = f"logs1:{active_end:x}:{digest}"
        if snapshot and snapshot != page["snapshot"]:
            raise LogSnapshotExpired
        if not limit or offset >= sum(extent.end for extent in extents):
            return page

        if search or min_level or prefix:
            from qubit_cli.log_search import newest_matching_page

            needle = (search or "").casefold()

            def matching_lines():
                for extent in reversed(extents):
                    extent.stream.seek(0)
                    keep = _LineFilter(min_level=min_level, component_prefixes=prefix)
                    remaining = extent.end
                    while remaining:
                        raw = extent.stream.readline(remaining)
                        if not raw:
                            raise LogSnapshotExpired
                        codec = "utf-8-sig" if remaining == extent.end else "utf-8"
                        remaining -= len(raw)
                        line = raw.decode(codec, errors="replace").replace("\r\n", "\n")
                        if keep(line):
                            display = redact(line) if redact else line
                            if not needle or needle in display.casefold():
                                yield display

            lines, has_more = newest_matching_page(matching_lines, offset=offset, limit=limit)
        else:
            reverse_lines = chain.from_iterable(_reverse_snapshot_lines(e.stream, e.end) for e in extents)
            newest = list(islice(reverse_lines, offset, offset + limit + 1))
            has_more = len(newest) > limit
            lines = newest[:limit][::-1]
            if redact:
                lines = [redact(line) for line in lines]
        _check_log_extents(path, paths, extents)
        page.update(lines=lines, returned=len(lines), has_more=has_more,
                    next_offset=offset + len(lines) if has_more else None)
        return page


def _read_tail(path: Path, num_lines: int, *, has_filters: bool = False, **filters) -> list:
    """Read the last *num_lines* matching lines; ``filters`` are ``_matches_filters`` kwargs."""
    if num_lines <= 0:
        return []
    if not has_filters:
        return _read_last_n_lines(path, num_lines)
    keep = _LineFilter(**filters)
    with path.open(encoding="utf-8-sig", errors="replace") as stream:
        return list(deque((line for line in stream if keep(line)), maxlen=num_lines))


def _read_all_lines(path: Path) -> list:
    with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
        return f.readlines()


def _read_last_n_lines(path: Path, n: int) -> list:
    """Read the last N lines; files over 1MB are read in growing chunks from the end."""
    try:
        size = path.stat().st_size
        if size == 0:
            return []
        if size <= 1_048_576:
            return _read_all_lines(path)[-n:]

        with open(path, "rb") as f:
            chunk_size = 8192
            lines = []
            pos = size
            while pos > 0 and len(lines) <= n + 1:
                read_size = min(chunk_size, pos)
                pos -= read_size
                f.seek(pos)
                chunk_lines = f.read(read_size).split(b"\n")
                if lines:
                    # Join the chunk's trailing partial line with our leading partial line.
                    lines[0] = chunk_lines[-1] + lines[0]
                    lines = chunk_lines[:-1] + lines
                else:
                    lines = chunk_lines
                chunk_size = min(chunk_size * 2, 65536)
            decoded = [raw.decode("utf-8", errors="replace") + "\n" for raw in lines if raw.strip()]
            return decoded[-n:]
    except Exception:
        return _read_all_lines(path)[-n:]


def _follow_log(path: Path, **filters) -> None:
    """Poll a log file for new content and print matching lines."""
    keep = _LineFilter(**filters)
    with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
        # Seek to end
        f.seek(0, 2)
        while True:
            line = f.readline()
            if not line:
                time.sleep(0.3)
            elif keep(line):
                print(line, end="")
                sys.stdout.flush()


def _size_label(size: int) -> str:
    if size < 1024:
        return f"{size}B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f}KB"
    return f"{size / (1024 * 1024):.1f}MB"


def _age_label(mtime: datetime) -> str:
    age_s = (datetime.now() - mtime).total_seconds()
    if age_s < 60:
        return "just now"
    if age_s < 3600:
        return f"{int(age_s / 60)}m ago"
    if age_s < 86400:
        return f"{int(age_s / 3600)}h ago"
    return mtime.strftime("%Y-%m-%d")


def list_logs() -> None:
    """Print available log files with sizes (plus the root home's update logs under a profile)."""
    log_dir = get_qubit_home() / "logs"
    root_logs = [path for name in sorted(ROOT_HOME_LOGS)
                 if (path := log_file_path(name)).parent != log_dir and path.is_file()]
    if not log_dir.exists() and not root_logs:
        print(f"No logs directory at {display_qubit_home()}/logs/")
        return

    print(f"Log files in {display_qubit_home()}/logs/:\n")
    found = False
    entries = sorted(log_dir.iterdir()) if log_dir.exists() else []
    for entry in [*entries, *root_logs]:
        if entry.is_file() and entry.suffix == ".log":
            st = entry.stat()
            age_str = _age_label(datetime.fromtimestamp(st.st_mtime))
            label = entry.name if entry.parent == log_dir else f"{entry.name} (root)"
            print(f"  {label:<25} {_size_label(st.st_size):>8}   {age_str}")
            found = True

    if not found:
        print("  (no log files yet — run 'qubit chat' to generate logs)")
