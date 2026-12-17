"""Loopback health lookup for the standalone Office dashboard launcher."""

import http.client
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
import json
from typing import Any
from urllib.parse import urlsplit

DEFAULT_URL = "http://127.0.0.1:4747/"


def status(cfg: Any) -> dict[str, Any]:
    configured = str(cfg.get("office", "url", default=DEFAULT_URL) or DEFAULT_URL)
    try:
        target = urlsplit(configured)
        host = target.hostname
        port = target.port if target.port is not None else 80
        if (
            target.scheme != "http"
            or port == 0
            or host not in ("127.0.0.1", "::1", "localhost")
            or target.username is not None
            or target.path not in ("", "/")
            or target.query
            or target.fragment
        ):
            raise ValueError("invalid Office URL")
    except ValueError:
        return {"state": "invalid", "url": None}

    url = f"http://{target.netloc}/"
    connection = http.client.HTTPConnection(host, port, timeout=1.5)
    try:
        connection.request("GET", "/health")
        response = connection.getresponse()
        health = json.loads(response.read(8192)) if response.status == 200 else {}
        running = isinstance(health, dict) and health.get("name") == "Qubit Office" and health.get("ok") is True
    except (OSError, ValueError, http.client.HTTPException):
        running = False
    finally:
        connection.close()
    return {"state": "running" if running else "stopped", "url": url}


_SOURCE = "https://github.com/cgraph-dev/Qubit-Office.git"
_REV = "2e62abeacc3d31fd0f549f75c8a1698f216eb350"
_lock = threading.Lock()
_job = None
_process = None
_error = None


def _prepare(root, env, log):
    sibling = Path(__file__).resolve().parents[2] / "Qubit-Office"
    folder = root / "Qubit-Office"
    if (sibling / "package.json").is_file():
        folder = sibling

    def run(directory, *args):
        subprocess.run(args, cwd=directory, env=env, stdin=subprocess.DEVNULL,
                       stdout=log, stderr=subprocess.STDOUT, check=True, timeout=600)

    if not folder.exists():
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            stage = Path(tmp) / "office"
            stage.mkdir()
            run(stage, "git", "init")
            run(stage, "git", "fetch", "--depth=1", _SOURCE, _REV)
            run(stage, "git", "checkout", "--detach", _REV)
            stage.rename(folder)
    if json.loads((folder / "package.json").read_text(encoding="utf-8")).get("name") != "qubit-office":
        raise RuntimeError("Unexpected Office directory. Check " + str(folder))
    ready = (folder / "dist/server/index.js").is_file()
    deps = (folder / "node_modules").is_dir()
    if not ready or not deps:
        npm = shutil.which("npm", path=env["PATH"])
        if not npm:
            raise RuntimeError("Install npm with Node.js 22.12 or newer and retry.")
        if not deps:
            run(folder, npm, "ci", "--include=dev", "--no-audit", "--no-fund")
        run(folder, npm, "run", "build")
    return folder


def _launch(cfg, url):
    global _error, _process
    root = Path.home() / ".local/share/qubit-desktop"
    logfile = root / "office-launch.log"
    try:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        env = {k: os.environ[k] for k in ("PATH", "HOME", "USER", "USERPROFILE", "APPDATA",
               "LOCALAPPDATA", "SYSTEMROOT", "TEMP", "TMP", "XDG_RUNTIME_DIR", "LANG",
               "QUBIT_HOME", "CODEX_HOME", "CLAUDE_CONFIG_DIR") if k in os.environ}
        env.update(QUBIT_OFFICE_PORT=str(urlsplit(url).port or 80), GIT_TERMINAL_PROMPT="0")
        with logfile.open("ab") as log:
            folder = _prepare(root, env, log)
            if status(cfg)["state"] == "running":
                return
            _process = subprocess.Popen(["node", "dist/server/index.js"], cwd=folder, env=env,
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            for _ in range(60):
                if _process.poll() is not None:
                    break
                time.sleep(.5)
                if status(cfg)["state"] == "running":
                    return
            raise RuntimeError(f"Office did not become ready. Check the port and {logfile}.")
    except FileNotFoundError as exc:
        _error = f"Missing {Path(exc.filename or 'file').name}. Check Git, Node.js 22.12+ and npm."
    except RuntimeError as exc:
        _error = str(exc)
    except Exception as exc:
        _error = f"Office setup failed ({type(exc).__name__}). See {logfile}."


def launcher(cfg: Any, *, start=False):
    global _job, _error
    result = status(cfg)
    if result["state"] != "stopped":
        return result
    with _lock:
        if _job and _job.is_alive():
            return dict(result, busy=True)
        if start and (_process is None or _process.poll() is not None):
            _error = None
            _job = threading.Thread(target=_launch, args=(cfg, result["url"]), daemon=True)
            _job.start()
            return dict(result, busy=True)
        return dict(result, error=_error) if _error else result
