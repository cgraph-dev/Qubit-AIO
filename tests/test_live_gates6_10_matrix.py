"""Focused hermetic tests for ``scripts/live_gates6_10_matrix.py``.

These tests use fake HTTP responses/temp state only: no network, no live
service, no audio device, and no live config/state mutation.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "scripts"))

import live_gates6_10_matrix as M  # noqa: E402


def test_qubit_reference_port_is_refused():
    with pytest.raises(M.ORACLE.TargetRefused):
        M.run_matrix(qubit_base="http://127.0.0.1:9119")


def test_audio_roundtrip_keeps_audio_out_of_report(monkeypatch):
    audio_data_url = "data:audio/wav;base64,UklGR" + "A" * 200

    def fake_post(base, path, token, payload, timeout=120.0):
        assert base == "http://127.0.0.1:8890"
        assert token == "session-secret"
        if path == "/agent/api/audio/speak":
            return {"status": 200, "body": {
                "ok": True, "data_url": audio_data_url,
                "mime_type": "audio/wav", "provider": "piper"}}
        if path == "/agent/api/audio/transcribe":
            assert payload["data_url"] == audio_data_url
            return {"status": 200, "body": {
                "ok": True, "provider": "sherpa-parakeet",
                "transcript": "Qubit local speech round trip check.",
                "language": "en", "confidence": 1.0}}
        raise AssertionError(path)

    monkeypatch.setattr(M, "_post_json", fake_post)
    out = M.audio_roundtrip("http://127.0.0.1:8890", "session-secret")
    assert out["status"] == "PASS"
    assert out["roundtrip"] is True
    assert out["audio_bytes_recorded"] is False
    encoded = json.dumps(out)
    assert "UklGR" not in encoded
    assert "tc2Vzc2lvbi1zZWNyZXQ" not in encoded
    assert "session-secret" not in encoded


def test_audio_roundtrip_failure_does_not_record_base64(monkeypatch):
    def fake_post(base, path, token, payload, timeout=120.0):
        return {"status": 200, "body": {
            "ok": True, "data_url": "data:audio/wav;base64,SECRETBYTES",
            "mime_type": "audio/wav", "provider": "piper"}}

    monkeypatch.setattr(M, "_post_json", fake_post)
    out = M.audio_roundtrip("http://127.0.0.1:8890", "tok")
    assert out["status"] == "FAIL"
    assert "SECRETBYTES" not in json.dumps(out)


def test_clone_live_config_clears_webui_token_and_uses_temp_state(tmp_path):
    from voicebridge import config as C

    live = C.Config(data={
        "webui": {"token": "live-secret-token", "port": 8890},
        "logging": {"jsonl": True},
        "asr": {"provider": "sherpa", "engine": "parakeet"},
    }, path=tmp_path / "live.yaml")
    cfg, state = M._clone_live_config(live, tmp_path / "clone")
    assert cfg.data["webui"]["token"] == ""
    assert live.data["webui"]["token"] == "live-secret-token"
    assert Path(cfg.data["logging"]["jsonl_path"]) == state
    assert "live-secret-token" not in Path(cfg.path).read_text()
    assert state.is_dir()


def test_speech_profile_matrix_switches_in_isolated_state(tmp_path):
    from voicebridge import config as C

    live = C.Config(data={
        "logging": {"jsonl": True},
        "asr": {"provider": "sherpa", "engine": "parakeet"},
        "tts": {"provider": "piper", "voice": "en_US-amy-medium"},
    }, path=tmp_path / "live.yaml")
    out = M.speech_profile_matrix(live)
    assert out["status"] == "PASS", out
    assert out["isolated_state_only"] is True
    assert out["live_runtime_switch_performed"] is False
    checks = out["checks"]
    assert checks["switch_in"]["resolved_profile_id"] == "matrix-stt-moonshine"
    assert checks["switch_out"]["resolved_profile_id"] == "matrix-tts-lessac"
    assert checks["switch_realtime"]["resolved_profile_id"] == "matrix-realtime-gpt"
    assert checks["switch_realtime"]["executable"] is True
    assert checks["restored"]["speech_in"] == "sherpa-parakeet-local"
    assert checks["restored"]["speech_out"] == "piper-amy-local"
    assert checks["restored"]["realtime"] == "openai-realtime-lane"


def test_coverage_summary_reports_reference_rows(tmp_path):
    inv = tmp_path / "inventory.json"
    inv.write_text(json.dumps({"schema": "qubit-parity-inventory/1", "rows": []}))
    out = M._coverage_summary(inv)
    assert out["source_present"] is True
    assert out["rows"] == 0
    assert out["registry"]["dead_backends"] == 0
    fallback = M._coverage_summary(None)
    assert fallback["source_present"] is False
    assert fallback["rows"] > 0
