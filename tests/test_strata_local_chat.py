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
