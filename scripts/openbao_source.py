#!/usr/bin/python3
"""Profile-scoped Qubit command source. Stdout carries secrets unless --check is set."""

import argparse
import http.client
import json
from pathlib import Path
import re
import ssl
import stat
import sys


def entries(data):
    if not isinstance(data, dict):
        raise ValueError("invalid KV record")
    lines = []
    for key, value in data.items():
        if not re.fullmatch(r"QUBIT_BAO_[A-Z0-9_]+", key):
            raise ValueError("unexpected key")
        if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_./+@:=~-]+", value):
            raise ValueError("unsupported token format")
        lines.append(f"{key}={value}")
    return lines


def fetch(home):
    token = home / ".config/qubit-openbao/reader.token"
    info = token.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
        raise PermissionError("private token required")
    context = ssl.create_default_context(cafile=str(home / ".local/share/qubit-openbao/tls.crt"))
    conn = http.client.HTTPSConnection("127.0.0.1", 8200, timeout=3, context=context)
    try:
        conn.request("GET", "/v1/qubit/data/profiles/default",
                     headers={"X-Vault-Token": token.read_text().strip()})
        response = conn.getresponse()
        if response.status == 404:
            return []
        if response.status != 200:
            raise OSError("read failed")
        return entries(json.loads(response.read(1048576))["data"]["data"])
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="show only the entry count")
    args = parser.parse_args()
    if sys.stdout.isatty() and not args.check:
        parser.error("Use --check in a terminal")
    try:
        lines = fetch(Path.home())
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError):
        print("OpenBao read failed. Check service, seal, TLS, token and KV format.", file=sys.stderr)
        return 1
    if args.check:
        print(f"OpenBao entries available: {len(lines)}")
    elif lines:
        print(*lines, sep="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
