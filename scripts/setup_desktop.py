"""Install the pinned desktop sources for the current user, outside the repo."""
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

ROOT = Path.home() / ".local/share/qubit-desktop"
REVISIONS = {
    "lymvista/DeskDive": "34faa2074a81c32d6c8fcd74bb1b57bcab453415",
    "saadkamal/opensky": "8ffbe2c883efc585fba64ecfbaec617b4bfb1991",
}


def install():
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    config = ROOT / "local.toml"
    if not config.exists():
        with config.open("x", encoding="utf-8") as file:
            file.write("""[routing]
speech = "disabled"
brain = "vision"
motor = "direct"
verify = "os"

[profiles.vision]
adapter = "ollama"
model = "qubit-brain:latest"
endpoint = "http://127.0.0.1:11434"
""")
    for repo, sha in REVISIONS.items():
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
        if path.name == "DeskDive":
            flags = ["--features", "wayland"] if sys.platform == "linux" else []
            run("cargo", "build", "--release", "--locked", *flags)
            if sys.platform == "darwin":
                entry = ROOT / "DeskDive.command"
                entry.write_text("#!/bin/sh\nexec " + shlex.join([str(path / "target/release/deskdive"), "--config", str(config), "run"]) + "\n")
                entry.chmod(0o700)
        else:
            run("node", "scripts/check-lockfile.js")
            run(shutil.which("npm") or "npm", "ci", "--ignore-scripts")
            run("node", "node_modules/electron/install.js")


if __name__ == "__main__":
    install()
