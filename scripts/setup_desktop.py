"""Install the pinned desktop sources for the current user, outside the repo."""
from pathlib import Path
import argparse
import shlex
import shutil
import subprocess
import sys

ROOT = Path.home() / ".local/share/qubit-desktop"
REVISIONS = {
    "lymvista/DeskDive": "34faa2074a81c32d6c8fcd74bb1b57bcab453415",
    "saadkamal/opensky": "8ffbe2c883efc585fba64ecfbaec617b4bfb1991",
}


VOICE_SOURCE = {"saadkamal/monstarx-studio": "6871e0854d824d7c326ca765500d61972e07ecc1"}


def install_voice(path):
    if sys.platform != "linux" or not shutil.which("systemctl"):
        raise SystemExit("Local voice helper setup requires Linux with systemd.")
    node = shutil.which("node")
    if not node:
        raise SystemExit("Install Node.js 22.18+ first.")
    node = subprocess.check_output([node, "-p", "process.execPath"], text=True).strip()
    whisper = Path.home() / ".monstarx-studio/opensky/whisper-v1"
    if not ((whisper / "whisper-server").is_file() and (whisper / "models/ggml-base.bin").is_file()):
        subprocess.run([node, "scripts/setup-opensky.mjs", "whisper"], check=True, cwd=path)
    unit = Path.home() / ".config/systemd/user/qubit-opensky-voice.service"
    unit.parent.mkdir(parents=True, exist_ok=True)

    def quote(arg):
        return '"' + str(arg).replace('\\', '\\\\').replace('"', '\\"').replace('%', '%%') + '"'

    content = (
        "[Unit]\nDescription=Opensky local Whisper server\n[Service]\n"
        f"ExecStart=:{quote(node)} --experimental-strip-types {quote(path / 'scripts/run-opensky.mjs')} whisper\n"
        "StandardOutput=null\nStandardError=null\n"
    )
    if unit.exists() and unit.read_text() != content:
        raise SystemExit(f"Review existing unit before replacing {unit}")
    unit.write_text(content)
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "--user", "start", unit.name], check=True)


def install(voice_only=False, auto=False):
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    config = ROOT / "local.toml"
    if not voice_only and not config.exists():
        with config.open("x", encoding="utf-8") as file:
            file.write("""[routing]
speech = "disabled"
brain = "vision"
motor = "direct"
verify = "os"

[profiles.vision]
adapter = "openai-compat"
model = "qwen4-35b-a3b-gsq-rco-iq2_s"
endpoint = "http://127.0.0.1:8090/v1"
""")
    for repo, sha in (VOICE_SOURCE if voice_only else REVISIONS).items():
        path = ROOT / repo.split("/")[1]

        def run(*cmd):
            subprocess.run(cmd, check=True, cwd=path)

        if not path.exists():
            path.mkdir()
            run("git", "init")
            run("git", "fetch", "--depth=1", f"https://github.com/{repo}.git", sha)
            run("git", "checkout", "--detach", sha)
        if subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=path, text=True).strip() != sha:
            raise SystemExit(f"Unexpected revision at {path}. Move it aside before installing.")
        run("git", "diff", "--exit-code", "HEAD", "--quiet")
        if voice_only:
            install_voice(path)
        elif path.name == "DeskDive":
            flags = ["--features", "wayland"] if sys.platform == "linux" else []
            binary = "deskdive.exe" if sys.platform == "win32" else "deskdive"
            if not auto or not (path / "target/release" / binary).is_file():
                run("cargo", "build", "--release", "--locked", *flags)
            if sys.platform == "darwin":
                entry = ROOT / "DeskDive.command"
                entry.write_text("#!/bin/sh\nexec " + shlex.join([str(path / "target/release/deskdive"), "run", "--config", str(config)]) + "\n")
                entry.chmod(0o700)
        else:
            if sys.platform == "linux":
                subprocess.run([sys.executable, str(Path(__file__).with_name("opensky_setup.py").resolve()), str(path)], check=True)
            if auto and (path / "node_modules/electron/path.txt").is_file():
                exe = (path / "node_modules/electron/path.txt").read_text().strip()
                if exe and (path / "node_modules/electron/dist" / exe).is_file():
                    continue
            run("node", "scripts/check-lockfile.js")
            run(shutil.which("npm") or "npm", "ci", "--ignore-scripts")
            run("node", "node_modules/electron/install.js")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--opensky-voice", action="store_true", help="Install the optional Linux Whisper companion only")
    parser.add_argument("--auto", action="store_true", help="Install missing apps and Linux voice support")
    args = parser.parse_args()
    install(args.opensky_voice, args.auto)
    if args.auto and sys.platform == "linux" and shutil.which("systemctl"):
        install(voice_only=True)
