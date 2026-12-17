import io
import json

from voicebridge import local_llm as local


def test_v1_local_retry(monkeypatch):
    calls = []

    def send(url, payload, timeout, cancel):
        calls.append(url)
        assert payload["max_tokens"] == 256
        assert "options" not in payload
        msg = {"reasoning_content": "private"}
        if len(calls) == 2:
            msg["content"] = "Hello."
        return json.dumps({"choices": [{"message": msg}]}).encode()

    monkeypatch.setattr(local, "_post_chat", send)
    assert local.chat_local("Hello", url="http://localhost:8090/v1/", max_tokens=256) == "Hello."
    assert calls == ["http://localhost:8090/v1/chat/completions"] * 2


def test_v1_local_stream(monkeypatch):
    def open_stream(req, **kwargs):
        assert req.full_url.endswith("/v1/chat/completions")
        assert json.loads(req.data)["stream"]
        return io.BytesIO(
            b'data: {"choices":[{"delta":{"reasoning_content":"private"}}]}\n\n'
            b'data: {"choices":[{"delta":{"content":"Hello"}}]}\n\n'
            b'data: {"choices":[{"delta":{"content":"."}}]}\n\n'
            b'data: [DONE]\n\n'
        )

    monkeypatch.setattr(local.urllib.request, "urlopen", open_stream)
    spoken = []
    assert local.chat_local_stream("Hi", url="http://localhost:8090/v1",
                                   on_sentence=spoken.append) == "Hello."
    assert spoken == ["Hello."]


def test_preserve_ollama():
    body = {"options": {"num_ctx": 4096}}
    assert local._local_request("http://localhost:11434", body) == (
        "http://localhost:11434/api/chat", body)
    assert local._extract_reply({"message": {"content": "OK"}}) == "OK"


def test_v1_structured_generation():
    url, req = local._local_request("http://localhost:8090/v1", {
        "prompt": "Hi", "system": "Classify", "stream": False, "model": "local",
        "think": False, "format": {"type": "object"},
        "options": {"num_predict": 128, "temperature": 0.1},
    })
    assert url.endswith("/v1/chat/completions")
    assert [m["role"] for m in req["messages"]] == ["system", "user"]
    assert req["response_format"]["json_schema"]["schema"] == {"type": "object"}
    assert req["chat_template_kwargs"]["enable_thinking"] is False


def test_saved_strata_session_ignores_changed_global_provider(monkeypatch):
    from voicebridge import agent, qubit_compat as api

    monkeypatch.setattr(api, "_chat_lifecycle_routed", lambda: False)
    monkeypatch.setattr(api._rc, "get", lambda key: None)
    monkeypatch.setattr(api._rc, "put", lambda *args: None)
    monkeypatch.setattr(api, "_model_info_cache_key", lambda *args: "test")
    monkeypatch.setattr(api, "_resolved_model", lambda cfg: dict(
        model="deepseek", provider="opencode-go", ctx=131072))
    monkeypatch.setattr(agent, "_local_model_runtime", lambda cfg, model, selected_provider=None: dict(
        model=model, provider="strata", base_url="http://127.0.0.1:8090/v1"))
    monkeypatch.setattr(api, "_vendored_runtime", lambda cfg: None)
    monkeypatch.setattr(api, "_auto_context_length", lambda model, url, provider:
                        65536 if url.endswith("8090/v1") else 0)
    info = api.h_model_info.__wrapped__
    _, local_info = info(None, {"model": "qwen"}, {}, {})
    assert local_info["provider"] == "strata"
    assert local_info["effective_context_length"] == 65536
    _, pinned = info(None, {"model": "qwen", "provider": "strata"}, {}, {})
    assert pinned["effective_context_length"] == 65536
    _, explicit = info(None, {"model": "qwen", "provider": "opencode-go"}, {}, {})
    assert explicit["provider"] == "opencode-go"
