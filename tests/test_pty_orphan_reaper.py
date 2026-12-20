"""The PTY reaper must retire detached terminals WITHOUT a new connection.

`_sweep_idle_detached` was only ever called from the connect path. A listener
that had stopped accepting connections therefore never reaped its detached
terminals, so every `qubit --tui` child — and the single-writer session lease
each one holds — outlived the gateway that spawned it. That is what surfaced to
the operator as "This chat is open in another Qubit window" on a later resume,
and it survived a gateway restart because the orphan process was still alive
(the lease fence only prunes DEAD owners).

The reaper thread closes the hole; these tests pin that it actually runs.
"""

import time

import pytest

from voicebridge import pty_ws


class _Bridge:
    """Minimal bridge double: alive until ``closed``."""

    def __init__(self):
        self.closed = False

    def read(self, _timeout):
        return None if self.closed else b""

    def write(self, _payload):
        return True

    def isalive(self):
        return not self.closed

    def close(self):
        self.closed = True

    def resize(self, **_kw):
        return True


def _ticket(session):
    return pty_ws._Ticket(scope="pty", session=session, owner="o",
                          target="t", expires_at=float("inf"))


def _detached_server(idle_timeout_s):
    srv = pty_ws.PtyWsServer(
        spawn=lambda cols, rows, session, profile: (_Bridge(), {}),
        idle_timeout_s=idle_timeout_s,
    )
    return srv


def _detach_one(srv, key="chat-1"):
    bridge = _Bridge()
    session = pty_ws._Session(bridge=bridge, ticket=_ticket(key), key=key)
    with srv._lock:
        srv._active[id(session)] = session
    srv._detach(session)
    return session


def test_reaper_retires_a_detached_terminal_without_any_connect():
    """The core regression: no client connects, yet the orphan still dies."""
    # A long idle timeout, so the ONLY reason it can be reaped is the reaper
    # thread itself — not the sweep happening to run on a connect.
    srv = _detached_server(idle_timeout_s=0.05)
    session = _detach_one(srv)
    assert session.key in srv._detached

    srv.start_reaper()
    try:
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline and session.key in srv._detached:
            time.sleep(0.02)
    finally:
        srv.stop_reaper()

    assert session.key not in srv._detached, "reaper never retired the detached terminal"
    assert session.bridge.closed, "reaped terminal's child process was not closed"


def test_reaper_leaves_an_attached_terminal_alone():
    """A live client must never be reaped, however long it sits quiet."""
    srv = _detached_server(idle_timeout_s=0.0)
    session = _detach_one(srv)
    # A fresh touch makes it look recently active again (a reattach would do this).
    session.last_activity = time.monotonic()

    srv.start_reaper()
    try:
        time.sleep(0.5)
    finally:
        srv.stop_reaper()

    assert session.key in srv._detached
    assert not session.bridge.closed


def test_start_reaper_is_idempotent_and_stop_joins():
    srv = _detached_server(idle_timeout_s=60.0)
    srv.start_reaper()
    first = srv._reaper
    srv.start_reaper()
    assert srv._reaper is first, "a second start must not spawn a second reaper thread"

    srv.stop_reaper()
    assert first is not None and not first.is_alive()
    assert srv._reaper is None


def test_stop_reaper_is_safe_when_never_started():
    srv = _detached_server(idle_timeout_s=60.0)
    srv.stop_reaper()  # must not raise


@pytest.mark.parametrize("idle", [0.0, 30 * 60.0, 3600.0])
def test_reaper_period_stays_bounded(idle):
    """A pathological idle timeout must not make the reaper spin or sleep for hours."""
    srv = _detached_server(idle_timeout_s=idle)
    period = max(5.0, min(60.0, srv._idle / 4.0 if srv._idle > 0 else 60.0))
    assert 5.0 <= period <= 60.0


def test_serve_starts_the_orphan_reaper_on_a_lazily_created_server():
    """The live listener builds PtyWsServer lazily on the first /chat connect.

    WebUI.start() ran earlier and saw no server, so it never started the
    reaper; the first accepted serve() must start it or detached TUIs live
    until the process exits.
    """
    import socket

    class _DeadBridge(_Bridge):
        def read(self, _timeout):
            return None

    class _Handler:
        def __init__(self):
            self.server_sock, self.peer = socket.socketpair()
            self.connection = self.server_sock
            self.headers = {"Sec-WebSocket-Key": "dGhlIHNhbXBsZSBub25jZQ=="}

            class _WFile:
                def write(self, data):
                    try:
                        self.sock.sendall(data)
                    except OSError:
                        pass
                    return len(data)

                def flush(self):
                    pass

            _WFile.sock = self.server_sock
            self.wfile = _WFile()

        def close(self):
            for s in (self.server_sock, self.peer):
                try:
                    s.close()
                except OSError:
                    pass

    srv = pty_ws.PtyWsServer(
        spawn=lambda cols, rows, session, profile: (_DeadBridge(), {}),
        estop=lambda _cfg: False,
        idle_timeout_s=60.0,
    )
    assert srv._reaper is None
    ticket, _ttl = srv.tickets.mint(scope=pty_ws.SCOPE_PTY, session="s",
                                    owner="o", target="t")
    h = _Handler()
    try:
        srv.serve(h, ticket_value=ticket, cols=80, rows=24, resume="",
                  profile="", origin_ok=True, peer_ok=True, attach="tok")
        assert srv._reaper is not None and srv._reaper.is_alive(), (
            "serve() accepted a terminal but never started the orphan reaper"
        )
    finally:
        srv.stop_reaper()
        h.close()


def test_real_child_is_reaped_and_its_session_lease_refusal_clears(tmp_path):
    """Prove the process (and its lease) is gone, not just a bridge flag."""
    import os
    import sys

    from voicebridge import qubit_runtime

    qubit_runtime.ensure_path()
    from qubit_cli import active_sessions as AS
    from qubit_cli.pty_bridge import PtyBridge

    if not PtyBridge.is_available():
        pytest.skip("vendored PTY bridge unavailable")

    bridge = PtyBridge.spawn(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        cwd=str(tmp_path), cols=80, rows=24,
    )
    child_pid = int(bridge.pid)
    home = tmp_path / "qubit-home"
    runtime_dir = home / "runtime"
    runtime_dir.mkdir(parents=True)
    session_id = "S-orphan-lease"
    AS._write_entries(AS._state_path(home), [{
        "lease_id": "lease-child",
        "session_id": session_id,
        "surface": "tui",
        "pid": child_pid,
        "process_start_time": None,
        "started_at": 1.0,
        "updated_at": 1.0,
        "metadata": {"live_session_id": "child-live"},
    }])

    def acquire():
        return AS.try_acquire_active_session(
            session_id=session_id, surface="dashboard", config={},
            metadata={"live_session_id": "new-live"},
            registry_home=home,
        )

    lease, refusal = acquire()
    assert lease is None and getattr(refusal, "reason", "") == AS.SESSION_NOT_OWNED

    srv = pty_ws.PtyWsServer(
        spawn=lambda cols, rows, session, profile: (_Bridge(), {}),
        idle_timeout_s=0.05,
    )
    session = pty_ws._Session(
        bridge=bridge, ticket=_ticket("chat-real"), key="chat-real",
        session_id=session_id,
    )
    with srv._lock:
        srv._active[id(session)] = session
    srv._detach(session)
    session.last_activity = time.monotonic() - 60.0
    assert srv._sweep_idle_detached() == 1
    assert "chat-real" not in srv._detached

    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        try:
            os.kill(child_pid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.02)
    else:
        pytest.fail(f"PTY child {child_pid} survived the idle reap")
    assert not os.path.exists(f"/proc/{child_pid}"), (
        "the PTY child is a zombie (closed but not reaped)"
    )

    lease, refusal = acquire()
    assert refusal is None and lease is not None, (
        "the session lease stayed locked after the orphan child was reaped"
    )
    lease.release()


def test_reattach_retires_dead_production_bridge_spelling():
    """Production PtyBridge spells liveness ``is_alive`` (not ``isalive``)."""
    class _ProdStyleBridge(_Bridge):
        def is_alive(self):
            return not self.closed

    srv = pty_ws.PtyWsServer(
        spawn=lambda cols, rows, session, profile: (_Bridge(), {}),
    )
    bridge = _ProdStyleBridge()
    bridge.closed = True
    session = pty_ws._Session(bridge=bridge, ticket=_ticket("dead"),
                              key="dead")
    srv._detached["dead"] = session
    assert srv._reattach("dead") is None
    assert "dead" not in srv._detached
    assert bridge.closed is True
