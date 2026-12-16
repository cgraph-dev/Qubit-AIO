"""Loopback health lookup for the standalone Office dashboard launcher."""

import http.client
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
