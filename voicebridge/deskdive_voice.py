"""Opt-in Linux DeskDive voice session using the installed Opensky Whisper build."""
import argparse
import http.client
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

from .native_desktop import ROOT, deskdive_binary, desktop_environment


def wait_ready(server, port):
    for _ in range(150):
        if server.poll() is not None:
            raise SystemExit("Local Whisper exited before startup.")
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
        try:
            conn.request("GET", "/health")
            if conn.getresponse().status == 200 and server.poll() is None:
                return
        except (OSError, http.client.HTTPException):
            pass
        finally:
            conn.close()
        time.sleep(0.1)
    raise SystemExit("Timed out waiting for local Whisper.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Run doctor without starting a voice session")
    args = parser.parse_args()
    base = Path.home() / ".monstarx-studio/opensky/whisper-v1"
    exe, model = base / "whisper-server", base / "models/ggml-base.bin"
    client = deskdive_binary()
    if sys.platform != "linux" or not client or not exe.is_file() or not model.is_file():
        raise SystemExit("Run Set up for Linux in Desktop assistants first.")
    profile = (ROOT / "local.toml").read_text(encoding="utf-8")
    if profile.count('speech = "disabled"') != 1:
        raise SystemExit("Expected the standard text-only local.toml speech setting.")
    # Opensky needs /inference. Leave its running server and configuration alone.
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    profile = profile.replace('speech = "disabled"', 'speech = "local_voice"')
    profile += f"""
[profiles.local_voice]
adapter = "openai-transcribe"
model = "whisper-1"
endpoint = "http://127.0.0.1:{port}/v1"
"""
    env = desktop_environment()
    with tempfile.TemporaryDirectory() as directory:
        config = Path(directory) / "voice.toml"
        config.write_text(profile, encoding="utf-8")
        server = subprocess.Popen(
            [exe, "--host", "127.0.0.1", "--port", str(port), "--model", model,
             "--inference-path", "/v1/audio/transcriptions", "-l", "auto"],
            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            wait_ready(server, port)
            return subprocess.call([client, "doctor" if args.check else "run",
                                    "--config", config], env=env)
        finally:
            server.terminate()
            try:
                server.wait(timeout=3)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


if __name__ == "__main__":
    sys.exit(main())
