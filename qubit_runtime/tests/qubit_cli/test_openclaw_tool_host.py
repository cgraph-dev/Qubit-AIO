import asyncio
import sys

import pytest

from qubit_cli import openclaw_tool_host


def test_worker_response_is_one_json_document():
    command = [sys.executable, "-c", "import sys; sys.stdout.write(sys.stdin.read())"]
    assert asyncio.run(openclaw_tool_host._exchange(command, {"op": "list"})) == {"op": "list"}


def test_worker_output_cannot_inject_an_mcp_message():
    command = [sys.executable, "-c", 'print("{}"); print("{}")']
    with pytest.raises(ValueError, match="invalid JSON"):
        asyncio.run(openclaw_tool_host._exchange(command, {"op": "list"}))


def test_worker_response_is_bounded(monkeypatch):
    monkeypatch.setattr(openclaw_tool_host, "_IPC_LIMIT", 128)
    command = [sys.executable, "-c", "import sys; sys.stdout.write('x' * 1000000)"]
    with pytest.raises(ValueError, match="response exceeds"):
        asyncio.run(openclaw_tool_host._exchange(command, {"op": "list"}))


def test_worker_timeout_closes_child(monkeypatch):
    monkeypatch.setattr(openclaw_tool_host, "_TIMEOUT", 0.1)
    command = [sys.executable, "-c", "import time; time.sleep(30)"]
    with pytest.raises(TimeoutError):
        asyncio.run(asyncio.wait_for(openclaw_tool_host._exchange(command, {"op": "list"}), timeout=3))
