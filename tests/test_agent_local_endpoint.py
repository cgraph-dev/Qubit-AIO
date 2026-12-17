"""Model pins must not switch local servers during agent startup."""
from types import SimpleNamespace

import pytest

from voicebridge import agent, chat_transport
from voicebridge.providers import resolver


@pytest.mark.parametrize("provider,url,expected", [
    ("strata", "http://127.0.0.1:8090/v1", "http://127.0.0.1:8090/v1"),
    ("vllm", "http://localhost:8100", "http://localhost:8100/v1"),
    ("ollama", "http://localhost:11777/api", "http://localhost:11777/v1"),
    ("custom", "http://localhost:8080/proxy/v1/models", "http://localhost:8080/proxy/v1"),
    ("custom", "https://example.org/v1", None),
    ("custom", "http://secret@localhost:8090/v1", None),
    ("vllm", "", None),
])
def test_local_runtime(monkeypatch, provider, url, expected):
    profile = SimpleNamespace(enabled=True, kind="local", base_url=url, key_ref="")
    monkeypatch.setattr(resolver, "get_profile", lambda cfg, pid: profile)
    monkeypatch.setattr(chat_transport, "resolve_route", lambda cfg, name: {
        "ok": True, "kind": "local", "model": "actual", "provider": provider,
        "profile_id": "selected",
    })
    runtime = agent._local_model_runtime({}, "selected")
    if expected is None:
        assert runtime is None
    else:
        assert runtime["base_url"] == expected
        assert runtime["provider"] == provider
        assert runtime["model"] == "actual"
