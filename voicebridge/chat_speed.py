"""Correlate a local Strata turn without attributing another client's speed."""
from http.client import HTTPConnection, HTTPException
import json
from urllib.parse import urlsplit


def snapshot(runtime):
    if runtime.get("provider") != "strata":
        return None
    try:
        address = urlsplit(runtime.get("base_url") or "")
    except ValueError:
        return None
    if address.scheme != "http" or address.hostname not in ("127.0.0.1", "localhost", "::1"):
        return None
    conn = None
    try:
        conn = HTTPConnection(address.hostname, address.port, timeout=.35)
        conn.request("GET", "/metrics")
        response = conn.getresponse()
        if response.status == 200:
            payload = json.loads(response.read(256 * 1024))
            return payload["engine"]["model"], payload["requests"]
    except (HTTPException, OSError, ValueError, KeyError, TypeError):
        return None
    finally:
        if conn:
            conn.close()


def decode_rate(before, after, model, usage):
    if not before or not after or before[0] != model or after[0] != model:
        return None
    previous = {row["id"] for row in before[1]}
    fresh = [row for row in after[1] if row["id"] not in previous]
    if len(fresh) != 1:
        return None
    row = fresh[0]
    count = row.get("output_tokens")
    if not count or count != usage.get("completion_tokens") or row.get("prompt_tokens") != usage.get("prompt_tokens"):
        return None
    if row.get("decode_ms", 0) > 0:
        return round(count * 1000 / row["decode_ms"], 1)
    return None
