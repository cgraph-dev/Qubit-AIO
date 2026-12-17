from types import SimpleNamespace

import pytest

from voicebridge import chat_speed, chat_transport, qubit_compat
from voicebridge.providers import resolver


def test_decode_speed_rejects_unrelated_or_ambiguous_measurements():
    row = dict(id="r", prompt_tokens=200, output_tokens=20, decode_ms=400)
    usage = dict(prompt_tokens=200, completion_tokens=20)
    before = ("model", [])
    after = ("model", [row])
    rate = chat_speed.decode_rate
    assert rate(before, after, "model", usage) == 50
    assert rate(after, after, "model", usage) is None
    assert rate(before, after, "other", usage) is None
    assert rate(before, after, "model", dict(usage, prompt_tokens=100)) is None
    assert rate(before, ("model", [row, dict(row, id="s")]), "model", usage) is None
    assert chat_speed.snapshot(dict(provider="strata", base_url="https://example.org")) is None


def test_pin_selects_matching_provider_and_preserves_policy(monkeypatch):
    store = SimpleNamespace(session_record=lambda sid: {"model": "same", "provider": sid})
    monkeypatch.setattr(chat_transport, "store", lambda cfg: store)
    profiles = [SimpleNamespace(model="same", provider=p, id=p+"-id", roles=["chat"])
                for p in ("strata", "other")]
    monkeypatch.setattr(resolver, "load_profiles", lambda cfg: profiles)
    monkeypatch.setattr(resolver, "resolve_model", lambda cfg, pid, **kw:
                        {"ok": pid == "strata-id", "profile_id": pid})
    assert chat_transport.resolve_route({}, session="strata")["ok"]
    assert chat_transport.resolve_route({}, session="other") == {"ok": False, "profile_id": "other-id"}


@pytest.mark.parametrize("before,expected", [(True, ["hello"]), (False, ["hello", "answer"])])
def test_branch_copies_only_dialogue_through_boundary(monkeypatch, before, expected):
    copied = []
    rows = [dict(role=role, content=text, meta={"id": i}) for i, (role, text) in enumerate([
        ("user", "hello"), ("tool", "private"), ("assistant", "answer"), ("user", "later")])]
    store = SimpleNamespace(
        meta_get=lambda sid: {"meta": {"reasoning": "high"}},
        meta_patch=lambda sid, patch: {"state": "OK" if patch == {"reasoning": "high"} else "FAILED"},
        show=lambda sid: {"session": {"id": sid, "model": "local"}, "messages": rows},
        create=lambda name, model: {"state": "OK", "session": {"id": "new"}},
        append=lambda sid, role, text: copied.append(text) or {"state": "OK"},
    )
    monkeypatch.setattr(qubit_compat, "_chat_lifecycle_routed", lambda: False)
    monkeypatch.setattr(qubit_compat, "_chat_session_store", lambda cfg: store)
    assert qubit_compat._branch_chat({}, dict(branch_from="old", message_id=10))[0] == 409
    assert qubit_compat._branch_chat({}, dict(branch_from="old", message_id=2, before=before))[0] == 200
    assert copied == expected
    copied.clear()
    edit = dict(branch_from="old", message_id=2, edited_answer="corrected")
    assert qubit_compat._branch_chat({}, edit)[0] == 200
    assert copied == ["hello", "corrected"]
    assert rows[2]["content"] == "answer"
    assert qubit_compat._branch_chat({}, {**edit, "message_id": 0})[0] == 400


@pytest.mark.parametrize("level,wire", [
    ("none", None), ("minimal", "low"), ("low", "low"), ("medium", "high"),
    ("high", "high"), ("max", "xhigh"),
])
def test_strata_qwen4_effort_is_per_request(level, wire):
    from voicebridge.agent import _strata_thinking_options as options

    local = {"provider": "strata"}
    model = "qwen4-35b-a3b-gsq-rco-iq2_s"
    template = options(local, model, level)["request_overrides"]["extra_body"]["chat_template_kwargs"]
    assert template == ({"enable_thinking": True, "reasoning_effort": wire}
                        if wire else {"enable_thinking": False})
    assert options(local, model, None) == {}
    assert options(local, "other", level) == {}
    assert options({"provider": "custom"}, model, level) == {}


def test_multi_call_context_does_not_sum_tool_prompts():
    from voicebridge.agent import _vendor_usage

    agent = SimpleNamespace(session_total_tokens=73788, session_prompt_tokens=73750,
                            session_api_calls=2, _last_prompt_size_tokens=36908)
    usage = _vendor_usage(agent, "strata", "qwen4")
    assert usage["context_tokens"] == 36908
    assert usage["prompt_tokens"] == 73750
    del agent._last_prompt_size_tokens
    assert _vendor_usage(agent, "strata", "qwen4")["context_tokens"] == 0


def test_tool_loop_rate_uses_all_matching_decode_intervals():
    rows = [dict(id="a", prompt_tokens=300, output_tokens=25, decode_ms=500),
            dict(id="b", prompt_tokens=400, output_tokens=5, decode_ms=250)]
    usage = dict(prompt_tokens=700, completion_tokens=30, api_calls=2)
    assert chat_speed.decode_rate(("m", []), ("m", rows), "m", usage) == 40
    rows.append(dict(rows[0], id="other"))
    assert chat_speed.decode_rate(("m", []), ("m", rows), "m", usage) is None


def test_quick_history_is_bounded_and_text_only():
    from voicebridge.quick_chat import messages
    history = [{"role": "user", "content": str(i)} for i in range(20)]
    history.extend([{"role": "tool", "content": "private"}, {"role": "system", "content": "private"}])
    rows = messages(history, "now")
    assert len(rows[0]["content"]) < 400
    assert [r["content"] for r in rows[1:]] == [str(i) for i in range(8, 20)] + ["now"]
    assert len(messages([{"role": "user", "content": "a" * 12001}], "now")) == 2


def test_quick_stream_separates_strata_thought_and_answer(monkeypatch):
    from voicebridge.quick_chat import QuickChat
    from contextlib import nullcontext
    answer, thoughts = [], []
    client = QuickChat({"provider": "strata", "base_url": "http://127.0.0.1:8090/v1"},
                       "qwen4-test", {}, answer.append, thoughts.append)
    def create(**kwargs):
        assert "tools" not in kwargs
        def chunk(thought, text):
            delta = SimpleNamespace(content=text, reasoning_content=thought)
            return SimpleNamespace(choices=[SimpleNamespace(delta=delta)], usage=None)
        return nullcontext([chunk("sample", None), chunk(None, "hello")])
    monkeypatch.setattr(client.client.chat.completions, "create", create)
    try:
        assert client.run_conversation("hi") == {"final_response": "hello"}
        assert answer == ["hello"] and thoughts == ["sample"]
    finally:
        client.close()


@pytest.mark.parametrize("url", ["http://localhost@external.test", "http://127.0.0.1.example.org"])
def test_quick_rejects_remote(url):
    from voicebridge.quick_chat import QuickChat
    with pytest.raises(ValueError):
        QuickChat({"provider": "strata", "base_url": url}, "model", {}, print)


def test_quick_image_is_sent_on_current_turn_only(monkeypatch):
    from voicebridge.quick_chat import messages
    monkeypatch.setattr(qubit_compat, "_vendored_runtime", lambda cfg: None)
    import base64, io
    from PIL import Image
    buf = io.BytesIO()
    Image.new('RGB', (32, 32), 'blue').save(buf, format='PNG')
    image = 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode()
    check = qubit_compat._valid_stream_attachment
    assert check(None, dict(quick=True, image_data_url=image))
    assert not check(None, dict(quick=False, image_data_url=image))
    assert not check(None, dict(quick=True, image_data_url="https://example.org/a.png"))
    assert check(None, dict(quick=True, image_data_url=[image, image]))
    for invalid in ([], [image] * 7, [image, "bad"], [image, None]):
        assert not check(None, dict(quick=True, image_data_url=invalid))
    parts = messages([], "compare", [image, image])[-1]["content"]
    assert [part["image_url"]["url"] for part in parts[1:]] == [image, image]
    turn = messages([], "describe", image)
    assert turn[-1]["content"] == [
        {"type": "text", "text": "describe"},
        {"type": "image_url", "image_url": {"url": image}},
    ]
    assert image not in str(messages(turn, "next"))
