"""On-demand desktop providers. No background screen or microphone polling."""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path.home() / ".local/share/qubit-desktop"
APPS = ("deskdive", "opensky")


def deskdive_binary():
    for profile in ("release", "debug"):
        exe = ROOT / "DeskDive/target" / profile / ("deskdive.exe" if sys.platform == "win32" else "deskdive")
        if exe.is_file():
            return exe
    return None


def command(app):
    if app == "opensky":
        base = ROOT / "opensky"
        binary = {"darwin": "Electron.app/Contents/MacOS/Electron",
                  "win32": "electron.exe"}.get(sys.platform, "electron")
        exe = base / "node_modules/electron/dist" / binary
        if exe.is_file() and (base / "app/main.js").is_file():
            args = [str(exe)]
            if os.getenv("WAYLAND_DISPLAY") and "gnome" in os.getenv("XDG_CURRENT_DESKTOP", "").lower():
                args.append("--ozone-platform=x11")
            return [*args, str(base)]
    if app == "deskdive":
        if sys.platform == "darwin":
            entry = ROOT / "DeskDive.command"
            return ["/usr/bin/open", str(entry)] if entry.is_file() else None
        exe = deskdive_binary()
        if not exe:
            return None
        args = [str(exe), "run"]
        if (ROOT / "local.toml").is_file():
            args.extend(["--config", str(ROOT / "local.toml")])
        if sys.platform == "win32":
            return args
        for term in ("gnome-terminal", "x-terminal-emulator", "kitty", "xterm"):
            if path := shutil.which(term):
                return [path, "--" if term == "gnome-terminal" else "-e", *args]
    return None


def launch(app, target):
    argv = command(app)
    if not argv or target != "desktop":
        return {"ok": False, "detail": "Check the desktop installation and local target."}
    env = desktop_environment()
    options = ({"creationflags": subprocess.CREATE_NEW_CONSOLE} if sys.platform == "win32"
               else {"start_new_session": True, "stdin": subprocess.DEVNULL,
                     "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL})
    process = subprocess.Popen(argv, cwd=ROOT, env=env, **options)
    try:
        ok = process.wait(timeout=0.25) == 0
    except subprocess.TimeoutExpired:
        ok = True
    return {"ok": ok, "detail": "Launch requested" if ok else "Desktop process failed at startup"}


def capture(region=(0, 0, 1, 1)):
    """Opensky single-output capture and DeskDive normalized inclusive pixel bounds."""
    from PIL import Image, ImageGrab

    left, top, right, bottom = region
    if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
        raise ValueError("Invalid normalized capture region")
    if sys.platform == "linux" and os.getenv("HYPRLAND_INSTANCE_SIGNATURE"):
        monitors = json.loads(subprocess.check_output(["hyprctl", "-j", "monitors"], timeout=3))
        if len(monitors) != 1:
            raise RuntimeError("Hyprland capture requires one active output")
        raw = subprocess.check_output(["grim", "-o", monitors[0]["name"], "-t", "png", "-l", "1", "-"], timeout=8)
        image = Image.open(io.BytesIO(raw))
    else:
        image = ImageGrab.grab()

    def pixel(value, size):
        return int(value * (size - 1) + 0.5)

    w, h = image.size
    crop = image.crop((pixel(left, w), pixel(top, h), pixel(right, w) + 1, pixel(bottom, h) + 1))
    output = io.BytesIO()
    crop.save(output, "PNG")
    return output.getvalue()


def launcher_for(app):
    return launch if str(app).strip().lower() in APPS else None


def desktop_environment():
    # Allow desktop session variables only. Never pass the gateway's provider keys.
    allowed = set("HOME USER LOGNAME PATH LANG TMP TEMP TMPDIR DISPLAY WAYLAND_DISPLAY XAUTHORITY "
                  "DBUS_SESSION_BUS_ADDRESS HYPRLAND_INSTANCE_SIGNATURE XDG_RUNTIME_DIR XDG_SESSION_TYPE "
                  "XDG_CURRENT_DESKTOP XDG_CONFIG_HOME XDG_DATA_HOME XDG_DATA_DIRS XDG_CACHE_HOME "
                  "SYSTEMROOT WINDIR USERPROFILE PROGRAMDATA APPDATA LOCALAPPDATA HOMEDRIVE HOMEPATH "
                  "COMSPEC PATHEXT PROGRAMFILES PROGRAMFILES(X86)".split())
    env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
    tools = ROOT / "tools/usr/bin"
    if tools.is_dir():
        env["PATH"] = os.pathsep.join([env.get("PATH") or os.defpath, str(tools)])
    return env


def run_task(cfg, app, prompt, confirmed):
    """One local operator request. Keep upstream approval prompts on the terminal."""
    from . import computer_use as cu

    if cu._estop(cfg) or not confirmed:
        raise PermissionError("Requires --confirm and an unlatched emergency stop")
    if not prompt.strip() or len(prompt) > 2000 or len(prompt.splitlines()) != 1 or prompt.lstrip().startswith("/"):
        raise ValueError("Provide one plain text request")
    if app == "deskdive":
        exe = deskdive_binary()
        config = ROOT / "local.toml"
        if not exe or not config.is_file():
            raise FileNotFoundError("DeskDive requires a build and local.toml")
        cmd = [str(exe), "--config", str(config), "run", "--text-only"]
    elif app == "opensky":
        cmd = ["node", str(ROOT / "opensky/bin/opensky-cli.js"), "--provider", "ollama",
               "--model", "qubit-brain:latest"]
    else:
        raise ValueError("Unknown desktop assistant")
    cu._audit("desktop.request", "cli:user", {"app": app})
    return subprocess.run(cmd, input=(prompt.strip() + "\n").encode(), cwd=ROOT,
                          env=desktop_environment(), check=False).returncode


def probe_assistants():
    """Check the installed interfaces without requesting input or observing a screen."""
    report = {}
    for app in APPS:
        try:
            if app == "deskdive":
                binary = deskdive_binary()
                if not binary or not (ROOT / "local.toml").is_file():
                    raise FileNotFoundError
                frames = [
                    {"id": 1, "method": "initialize", "params": {
                        "protocolVersion": "2025-03-26", "capabilities": {},
                        "clientInfo": {"name": "Qubit", "version": "1"}}},
                    {"method": "notifications/initialized"},
                    {"id": 2, "method": "tools/list", "params": {}},
                ]
                payload = "".join(json.dumps({"jsonrpc": "2.0", **f}) + "\n" for f in frames)
                args = [str(binary), "mcp", "--headless", "--config", str(ROOT / "local.toml")]
            else:
                args = ["node", str(ROOT / "opensky/bin/opensky-cli.js"), "--help"]
                payload = ""
            result = subprocess.run(args, input=payload.encode(), capture_output=True,
                                    cwd=ROOT, env=desktop_environment(), timeout=12, check=True)
            if app == "deskdive":
                replies = [json.loads(row) for row in result.stdout.splitlines() if row.strip()]
                tools = [t["name"] for r in replies if r.get("id") == 2 for t in r["result"]["tools"]]
                if not {"desktop_observe", "desktop_act"}.issubset(tools):
                    raise ValueError
                report[app] = {"mcp_tools": tools}
            else:
                if b"opensky-cli" not in result.stdout + result.stderr:
                    raise ValueError
                report[app] = {"cli": True}
            report[app]["launcher"] = bool(command(app))
        except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError, AttributeError) as exc:
            report[app] = {"error": type(exc).__name__}
    ok = all(row.get("launcher") for row in report.values())
    return {"state": "OK" if ok else "FAILED", "apps": report}
