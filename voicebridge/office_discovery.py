"""Publish a same-user Office connection over a private Unix socket."""

import json
import os
import secrets
import socketserver
import stat
import tempfile
import threading
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any

from . import office_bridge


def discovery_dir() -> Path:
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    state = os.environ.get("XDG_STATE_HOME")
    base = Path(runtime) if runtime else Path(state) if state else Path.home() / ".local" / "state"
    return base / "qubit-office-bridge"


def publish(cfg: Any, host: str, port: int) -> "Discovery | None":
    if (not hasattr(os, "geteuid") or not hasattr(socketserver, "ThreadingUnixStreamServer")
            or os.environ.get("QUBIT_OFFICE_DISCOVERY") == "0"
            or host not in ("127.0.0.1", "localhost", "::1")):
        return None
    profile = office_bridge.listener_profile(cfg)
    if not profile:
        return None
    root = discovery_dir()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    parent = root.parent.stat()
    if parent.st_uid != os.geteuid() or parent.st_mode & 0o022:
        raise PermissionError("Office discovery parent must be controlled by the local user")
    metadata = root.lstat()
    if not stat.S_ISDIR(metadata.st_mode) or metadata.st_uid != os.geteuid() or metadata.st_mode & 0o077:
        raise PermissionError("Office discovery directory must be private")
    return Discovery(cfg, profile, root, host, port)


class Discovery:
    def __init__(self, cfg: Any, profile: str, root: Path, host: str, port: int):
        name = f"q-{os.getpid()}-{secrets.token_hex(4)}"
        self.socket = root / f"{name}.sock"
        self.descriptor = root / f"{name}.json"

        class Handler(BaseHTTPRequestHandler):
            timeout = 5

            def do_GET(self):
                self.dispatch()

            def do_POST(self):
                self.dispatch()

            def dispatch(self):
                path, _, query = self.path.partition("?")
                body = None
                if self.headers.get("Origin") or not path.startswith(office_bridge.PREFIX):
                    self.send_json(*office_bridge.failure(403, "OFFICE_BRIDGE_LOCAL_ONLY"))
                    return
                if self.command == "POST":
                    try:
                        length = int(self.headers.get("Content-Length", "0"))
                        if not 0 < length <= 32768:
                            raise ValueError("invalid length")
                        body = json.loads(self.rfile.read(length))
                        if not isinstance(body, dict):
                            raise ValueError("expected an object")
                    except ValueError:
                        self.send_json(*office_bridge.failure(400, "OFFICE_BRIDGE_BAD_BODY"))
                        return
                try:
                    code, response = office_bridge.dispatch_profile(
                        cfg, profile, path=path, query=query, method=self.command, body=body,
                    )
                except Exception:
                    code, response = office_bridge.failure(503, "OFFICE_BRIDGE_UNAVAILABLE")
                self.send_json(code, response)

            def send_json(self, code, payload):
                from .webui import _redact_served

                encoded = json.dumps(_redact_served(payload)).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(encoded)

            def log_message(self, *_):
                pass

        self.server = socketserver.ThreadingUnixStreamServer(str(self.socket), Handler)
        self.server.daemon_threads = True
        temp_path = None
        try:
            self.socket.chmod(0o600)
            hostname = f"[{host}]" if ":" in host else host
            with tempfile.NamedTemporaryFile(mode="w", dir=root, delete=False) as stream:
                temp_path = Path(stream.name)
                json.dump({"version": 1, "profile": profile, "socket": self.socket.name,
                           "url": f"http://{hostname}:{port}/"}, stream)
            temp_path.replace(self.descriptor)
            self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True,
                                           name="office-discovery")
            self.thread.start()
        except BaseException:
            self.server.server_close()
            self.socket.unlink(missing_ok=True)
            self.descriptor.unlink(missing_ok=True)
            if temp_path:
                temp_path.unlink(missing_ok=True)
            raise

    def close(self) -> None:
        self.descriptor.unlink(missing_ok=True)
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.socket.unlink(missing_ok=True)
