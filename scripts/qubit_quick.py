#!/usr/bin/env python3
"""Stream a local Strata Quick conversation saved in Qubit Chat."""
import argparse
import http.client
import json
import re
import sys

BASE = "http://127.0.0.1:8890"
CHAT = "/agent/api/qubit/chat"


def request(path, data=None, token=None, method=None, port=8890):
    # No proxies or redirects. Keep dashboard credentials on loopback.
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=120)
    headers = {"Content-Type": "application/json"}
    if token:
        headers.update({"X-Api-Token": token, "X-Qubit-Session-Token": token, "Origin": BASE})
    conn.request(method or ("GET" if data is None else "POST"), path,
                 None if data is None else json.dumps(data), headers)
    response = conn.getresponse()
    if response.status != 200 and response.status != 201:
        raise RuntimeError(f"{path} returned HTTP {response.status}")
    return response


def reply(stream):
    for line in stream:
        if not line.startswith(b"data:"):
            continue
        event = json.loads(line[5:])
        if event.get("event") == "delta":
            yield re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", "", event["text"])
        elif event.get("ok") is True:
            return
        elif event.get("event") == "error" or event.get("ok") is False:
            raise RuntimeError(event.get("code") or "Quick chat failed")
    raise RuntimeError("Quick chat disconnected before completion")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prompt", nargs="*", help="omit for interactive chat")
    args = parser.parse_args()
    with request("/qubit-chat") as page:
        match = re.search(rb"""__QUBIT_SESSION_TOKEN__\s*=\s*["']([^"']+)""", page.read())
        if not match:
            raise RuntimeError("Start the local Qubit dashboard on port 8890.")
        token = match[1].decode()
    with request("/v1/models", port=8090) as response:
        models = json.load(response)["data"]
        if len(models) != 1:
            raise RuntimeError("Expected one local Strata model on port 8090.")
        model = models[0]["id"]
    session = None
    while True:
        prompt = " ".join(args.prompt) if args.prompt else input("You › ")
        if not prompt.strip() or prompt.strip() == "/exit":
            return
        if session is None:
            with request(CHAT + "/sessions", {"name": "Terminal Quick"}, token) as response:
                session = json.load(response)["session"]["id"]
            with request(CHAT + "/sessions/" + session, {"model": model, "provider": "strata"},
                         token, "PATCH") as response:
                saved = json.load(response)["session"]
                if saved.get("provider") != "strata" or saved.get("model") != model:
                    raise RuntimeError("Could not select Strata for this session.")
        with request(CHAT + "/stream", {"session": session, "text": prompt, "quick": True}, token) as stream:
            for chunk in reply(stream):
                print(chunk, end="", flush=True)
            print()
        if args.prompt:
            return


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print()
    except (OSError, ValueError, KeyError, RuntimeError, http.client.HTTPException) as exc:
        sys.exit(f"Qubit Quick could not finish. {exc}")
