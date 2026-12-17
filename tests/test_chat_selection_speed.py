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
