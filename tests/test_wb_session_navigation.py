"""Regression tests for the handler wired to both workbench URL prefixes."""

from unittest.mock import patch

from voicebridge.workbench_ui_routes import h_wb_session


def read(result, **params):
    with patch("voicebridge.qubit_session_store.QubitSessionStore") as store:
        store.return_value.show.return_value = result
        response = h_wb_session(None, {"session_id": "test", **params}, {}, {})
        store.return_value.show.assert_called_once_with("test")
        return response


def test_only_confirmed_missing_session_signals_cleanup():
    status, data = read({"state": "MISSING"})
    assert status == 404 and data["code"] == "WB_SESSION_NOT_FOUND"
    status, data = read({"state": "UNAVAILABLE"})
    assert status == 502 and data["code"] == "WB_SESSION_READ_FAILED"


def test_header_and_paging_restore_original_transcript():
    rows = [{"role": "user", "content": str(i)} for i in range(7)]
    original = {"state": "OK", "messages": rows}
    status, header = read(original, messages="0")
    assert status == 200 and header["session"]["message_count"] == 7
    assert (
        header["session"]["messages"] == header["messages"] == header["entries"] == []
    )
    restored = []
    for before, offset in [("", 4), ("4", 1), ("1", 0)]:
        status, page = read(original, messages="1", msg_limit="3", msg_before=before)
        session = page["session"]
        assert status == 200 and session["message_count"] == len(rows)
        assert session["_messages_offset"] == offset
        assert session["_messages_truncated"] == bool(offset)
        assert session["messages"] == page["entries"] == page["messages"]
        restored[:0] = session["messages"]
    assert restored == rows == read(original, msg_limit="all")[1]["messages"]
    assert read(original, msg_limit="3", msg_before="0")[1]["messages"] == []
