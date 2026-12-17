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
    # A turn can span several tool calls. Weight by total decode time and
    # reject concurrent traffic, missing rows and partial timing samples.
    if not fresh or len(fresh) != (usage.get("api_calls") or 1):
        return None
    if len({row["id"] for row in fresh}) != len(fresh):
        return None
    if any(not row.get("output_tokens") or not row.get("decode_ms") for row in fresh):
        return None
    count = sum(row["output_tokens"] for row in fresh)
    if count != usage.get("completion_tokens"):
        return None
    if sum(row.get("prompt_tokens", 0) for row in fresh) != usage.get("prompt_tokens"):
        return None
    duration = sum(row["decode_ms"] for row in fresh)
    return round(count * 1000 / duration, 1) if duration > 0 else None
