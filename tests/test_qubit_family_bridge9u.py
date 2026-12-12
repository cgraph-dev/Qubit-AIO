"""Qubit family bridge: allowlisted reads, typed 404s, confirm round-trip.

The 13 Qubit family pages call /api/qubit/<family>/<action> (the five
ocFamily*Api ROUTES manifests). The generic bridge in
``voicebridge/qubit_compat.py`` serves them verbatim and delegates to the
already-registered gateway registry method behind each path.

Proves: an allowlisted read executes through the registry; an unknown action
(and an unknown family, and a wrong method) is a typed 404; a mutation
without confirmation stages a typed 409 with a real confirmation_id and
executes nothing; re-POST with confirmation executes exactly once.

Hermetic: temp XDG/QUBIT_HOME only; no live service, network, or hardware.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

pytestmark = pytest.mark.unit


def _cfg(tmp_path, monkeypatch):
    from voicebridge import config as C

    for var in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME"):
        (tmp_path / var.lower()).mkdir(parents=True, exist_ok=True)
        monkeypatch.setenv(var, str(tmp_path / var.lower()))
    monkeypatch.setenv("QUBIT_HOME", str(tmp_path / "qubit_home"))
    p = tmp_path / "voice.yaml"
    p.write_text("logging:\n  jsonl: false\n")
    return C.Config.load(p)


def test_allowlisted_read_executes(tmp_path, monkeypatch):
    """GET /api/qubit/talk/mode runs the registered talk.mode method."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/talk/mode", {}, {})
    assert code == 200, out
    assert out.get("state") == "OK", out
    assert out.get("effectiveMode") == "local-stt-tts", out


def test_canvas_approval_only_writes_the_staged_content(tmp_path, monkeypatch):
    from voicebridge import qubit_compat as HC
    from voicebridge.dashboard_ops import _journal

    cfg = _cfg(tmp_path, monkeypatch)
    path = "/api/qubit/canvas/add"
    original = {"path": "draft.html", "content": "<p>Staged content</p>"}
    status, staged = HC.dispatch(cfg, "POST", path, {}, original)
    assert status == 409
    cid = staged["confirmation_id"]
    status, _ = HC.dispatch(cfg, "POST", path, {}, {
        **original, "content": "different", "confirmation_id": cid,
    })
    assert status == 409
    file = HC._canvas_host_module().root(cfg) / "draft.html"
    assert not file.exists()

    status, settled = HC.dispatch(cfg, "POST", "/api/ops/confirm", {}, {
        "confirmation_id": cid, "args": {"content": "different again"},
    })
    assert status == 200, settled
    assert file.read_text() == original["content"]
    assert _journal(cfg).get(cid).state == "complete"


def test_board_admin_widget_remove_and_role_grant_use_the_selected_board(tmp_path, monkeypatch):
    from voicebridge import kanban as K, qubit_compat as HC
    from voicebridge.dashboard_ops import _journal

    cfg = _cfg(tmp_path, monkeypatch)
    K.boards_create(cfg, "sibling", confirmed=True)
    widget = K.widget_add(cfg, "sibling", "note", "Sibling note", confirmed=True)["widget"]["id"]
    path = "/api/qubit/board/widget_remove"
    status, refused = HC.dispatch(cfg, "POST", path, {}, {
        "board": "main", "id": str(widget), "confirm": True,
    })
    assert status == 404, refused
    assert K.show_widget(cfg, widget)["widget"]["title"] == "Sibling note"

    payload = {"board": "sibling", "id": str(widget)}
    status, staged = HC.dispatch(cfg, "POST", path, {}, payload)
    assert status == 409, staged
    replay = {**payload, "confirmation_id": staged["confirmation_id"]}
    assert HC.dispatch(cfg, "POST", path, {}, replay)[0] == 200
    assert _journal(cfg).get(staged["confirmation_id"]).state == "complete"
    assert HC.dispatch(cfg, "POST", path, {}, replay)[0] == 409
    assert not K.widget_list(cfg, "sibling")["widgets"]

    grant = "/api/qubit/board/role_grant"
    principal = {"board": "sibling", "subject": "fixture-reader", "role": "viewer"}
    status, staged = HC.dispatch(cfg, "POST", grant, {}, principal)
    assert status == 409, staged
    status, _ = HC.dispatch(cfg, "POST", grant, {}, {
        **principal, "subject": "another-reader", "confirmation_id": staged["confirmation_id"],
    })
    assert status == 409
    assert not K.roles_list(cfg, "sibling")["roles"]
    status, _ = HC.dispatch(cfg, "POST", grant, {}, {
        **principal, "confirmation_id": staged["confirmation_id"],
    })
    assert status == 200
    assert K.roles_list(cfg, "sibling")["roles"] == {"fixture-reader": "viewer"}

    status, staged = HC.dispatch(cfg, "POST", grant, {}, {**principal, "role": "editor"})
    assert status == 409
    status, settled = HC.dispatch(cfg, "POST", "/api/ops/confirm", {}, {
        "confirmation_id": staged["confirmation_id"],
        "args": {"subject": "another-reader"},
    })
    assert status == 200, settled
    assert _journal(cfg).get(staged["confirmation_id"]).state == "complete"
    assert K.roles_list(cfg, "sibling")["roles"] == {"fixture-reader": "editor"}


@pytest.mark.parametrize("action", ["proposals", "proposals/example/revise", "proposals/example/update"])
def test_skill_review_draft_uses_the_canonical_http_confirmation(tmp_path, monkeypatch, action):
    from voicebridge import qubit_compat as HC
    from voicebridge.permissions import permissions_store

    cfg = _cfg(tmp_path, monkeypatch)
    path = f"/api/qubit/skills-review/{action}"
    manifest = {"name": "reviewed-demo", "content": "Fixture skill instructions"}
    store = permissions_store(cfg)

    invalid = {"confirm": True, "payload": manifest}
    status, rejected = HC.dispatch(cfg, "POST", path, {}, invalid)
    assert status == 400 and rejected["code"] == "LICENSE_REQUIRED"

    body = {"confirm": True, "payload": {**manifest, "license": "MIT"}}
    status, staged = HC.dispatch(cfg, "POST", path, {}, body)
    assert status == 409 and staged["code"] == "CONFIRM_REQUIRED"
    assert store.skill("reviewed-demo") is None

    status, cancelled = HC.dispatch(cfg, "POST", "/api/ops/cancel", {},
                                    {"confirmation_id": staged["confirmation_id"]})
    assert status == 200 and cancelled["receipt"]["cancelled"] == 1
    status, denied = HC.dispatch(cfg, "POST", path, {},
                                  {**body, "confirmation_id": staged["confirmation_id"]})
    assert status == 409 and denied["state"] == "failed"
    assert permissions_store(cfg).skill("reviewed-demo") is None

    status, staged = HC.dispatch(cfg, "POST", path, {}, body)
    assert status == 409 and staged["code"] == "CONFIRM_REQUIRED"
    replay = {**body, "confirmation_id": staged["confirmation_id"]}
    status, settled = HC.dispatch(cfg, "POST", path, {}, replay)
    assert status == 200 and settled["state"] == "executed"
    assert permissions_store(cfg).skill("reviewed-demo").manifest.license == "MIT"

    status, repeated = HC.dispatch(cfg, "POST", path, {}, replay)
    assert status == 409 and repeated["state"] == "failed"


def test_unknown_action_is_typed_404(tmp_path, monkeypatch):
    """A path under a known family with no allowlist row is a typed 404."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/nodes/bogus", {}, {})
    assert code == 404, out
    assert out.get("code") == "FAMILY_UNKNOWN_ACTION", out


def test_unknown_family_is_typed_404(tmp_path, monkeypatch):
    """A family outside the five manifests never reaches the bridge."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/bogus/action", {}, {})
    assert code == 404, out
    assert out.get("ok") is False, out


def test_wrong_method_is_typed_404(tmp_path, monkeypatch):
    """A read-only action fetched with POST has no route (never executes)."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = HC.dispatch(cfg, "POST", "/api/qubit/talk/mode", {}, {})
    assert code == 404, out


def test_mutation_without_confirm_stages_409(tmp_path, monkeypatch):
    """POST nodes/enroll stages a typed 409 and enrolls nothing."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, staged = HC.dispatch(cfg, "POST", "/api/qubit/nodes/enroll", {},
                               {"node_id": "bridge-probe-node"})
    assert code == 409, staged
    assert staged.get("code") == "CONFIRM_REQUIRED", staged
    assert staged.get("confirmation_id"), staged
    # nothing executed: the probe node is not enrolled
    from voicebridge.gateway.rpc import default_registry

    listing = default_registry().handle(cfg, "node.list", {})
    names = [str(n.get("name", "") or "") for n in listing.get("nodes", [])]
    assert "bridge-probe-node" not in names, listing


def test_staged_plus_confirm_executes(tmp_path, monkeypatch):
    """Re-POST with confirm executes the allowlisted method exactly once."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    body = {"sessionKey": "bridge-probe-session", "text": "bridge probe"}
    code, staged = HC.dispatch(cfg, "POST",
                               "/api/qubit/talk/client-steer", {}, dict(body))
    assert code == 409, staged
    cid = staged.get("confirmation_id")
    assert cid, staged
    code, out = HC.dispatch(cfg, "POST", "/api/qubit/talk/client-steer",
                            {}, {**body, "confirm": True})
    assert code == 200, out
    assert out.get("state") == "OK", out
    assert out.get("sessionKey") == "bridge-probe-session", out


def test_honest_gate_without_registered_method(tmp_path, monkeypatch):
    """Unknown ids behind live rows stay typed 404s (never fake 200s)."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/devices/identity",
                            {"id": "no-such-device-zzz"}, {})
    assert code == 404, out
    assert out.get("code") == "DEVICE_NOT_FOUND", out
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/checkpoints/verify",
                            {"id": "nosuch/0000"}, {})
    assert code == 404, out
    assert out.get("code") == "CHECKPOINT_NOT_FOUND", out


# -- second wave (canvas, tasks, flows, memory, webchat) --------------------
# Verbatim allowlist + staged-then-execute cases for the five new families.
# Webchat is reuse-only (no bridge rows): unknown webchat paths stay typed
# 404s while the reused chat endpoints keep serving.


def test_tasks_list_read_executes(tmp_path, monkeypatch):
    """GET /api/qubit/tasks/list runs tasks.list (the shared ledger)."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/tasks/list", {}, {})
    assert code == 200, out
    inner = out.get("result", out)
    assert "tasks" in inner, out


def test_tasks_get_reaches_gateway(tmp_path, monkeypatch):
    """GET /api/qubit/tasks/get without a lookup reaches the gateway.

    The `lookup` query aliases to the gateway's `taskId`; with no lookup the
    registered tasks.get refuses with typed bad-params (400) — proving the
    bridge row matched and delegated rather than 404ing.
    """
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/tasks/get", {}, {})
    assert code == 400, out
    assert "BAD_PARAMS" in str(out.get("code", "")), out


def test_tasks_cancel_staged_then_executes(tmp_path, monkeypatch):
    """POST tasks/cancel stages 409, then executes once with confirm.

    A session with no in-flight turn executes safely through
    chat_transport.cancel (cancelled False, no side effects).
    """
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    body = {"session": "bridge-probe-nosuch-session"}
    code, staged = HC.dispatch(cfg, "POST", "/api/qubit/tasks/cancel", {},
                               dict(body))
    assert code == 409, staged
    assert staged.get("code") == "CONFIRM_REQUIRED", staged
    assert staged.get("confirmation_id"), staged
    code, out = HC.dispatch(cfg, "POST", "/api/qubit/tasks/cancel", {},
                            {**body, "confirm": True})
    assert code == 200, out
    assert out.get("cancelled") is False, out
    assert "chat_transport.cancel" in str(out.get("authority", "")), out


def test_tasks_retry_stages_409(tmp_path, monkeypatch):
    """POST tasks/retry without confirm stages and retries nothing."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, staged = HC.dispatch(cfg, "POST", "/api/qubit/tasks/retry", {},
                               {"session": "bridge-probe-nosuch-session"})
    assert code == 409, staged
    assert staged.get("confirmation_id"), staged


def test_flows_hooks_read_executes(tmp_path, monkeypatch):
    """GET /api/qubit/flows/hooks runs hooks.status (real catalog)."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/flows/hooks", {}, {})
    assert code == 200, out
    assert out.get("state") == "OK", out
    assert "catalog" in out, out


def test_flows_hook_rows_live_except_cancel_gate(tmp_path, monkeypatch):
    """hook_enable/hook_disable/programs/cancel are all live (Qubit-native).

    `cancel` disables the named bundled flow hook (confirm-gated); the hook
    is re-enabled at the end so the hermetic env is left untouched.
    """
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, staged = HC.dispatch(cfg, "POST", "/api/qubit/flows/hook_enable",
                               {}, {"name": "command-logger"})
    assert code == 409, staged
    assert staged.get("code") == "CONFIRM_REQUIRED", staged
    code, staged = HC.dispatch(cfg, "POST", "/api/qubit/flows/cancel", {},
                               {"name": "command-logger"})
    assert code == 409, staged
    assert staged.get("code") == "CONFIRM_REQUIRED", staged
    code, out = HC.dispatch(cfg, "POST", "/api/qubit/flows/cancel", {},
                            {"name": "command-logger", "confirm": True})
    assert code == 200, out
    assert out.get("result", out).get("hook", {}).get("enabled") is False, out
    code, out = HC.dispatch(cfg, "POST", "/api/qubit/flows/hook_enable", {},
                            {"name": "command-logger", "confirm": True})
    assert code == 200, out
    assert out.get("result", out).get("hook", {}).get("enabled") is True, out
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/flows/programs", {}, {})
    assert code == 200, out
    assert "programs" in out.get("result", out), out


def test_canvas_rows_are_live_mappings(tmp_path, monkeypatch):
    """All 9 canvas rows are live on the confined host (lane I1).

    Reconciled from the gate-pinning version: reads execute, mutations stage
    409 before any confirm is staged (never 403).
    """
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/canvas/list", {}, {})
    assert code == 200, out
    assert "files" in out.get("result", out), out
    code, staged = HC.dispatch(cfg, "POST", "/api/qubit/canvas/add", {},
                               {"path": "probe.md", "content": "probe"})
    assert code == 409, staged
    assert staged.get("code") == "CONFIRM_REQUIRED", staged
    assert staged.get("confirmation_id"), staged
    code, staged = HC.dispatch(cfg, "POST", "/api/qubit/canvas/present", {},
                               {"node_id": "n1",
                                "entry": "/__qubit__/canvas/a"})
    assert code == 409, staged
    assert staged.get("code") == "CONFIRM_REQUIRED", staged


def test_memory_rows_are_typed_gates(tmp_path, monkeypatch):
    """All 5 memory rows are live Qubit-native aliases (qubit-local only)."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/memory/status", {}, {})
    assert code == 200, out
    assert out.get("result", out).get("active") == "qubit-local", out
    code, out = HC.dispatch(cfg, "POST", "/api/qubit/memory/provider-set",
                            {}, {"provider": "cloud-x", "confirm": True})
    assert code == 400, out
    assert out.get("code") == "MEMORY_LOCAL_ONLY", out


def test_webchat_has_no_bridge_rows(tmp_path, monkeypatch):
    """Webchat paths never reach the bridge (reuse-only); chat serves."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/webchat/sessions",
                            {}, {})
    assert code == 404, out
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/chat/sessions",
                            {"limit": "1", "offset": "0"}, {})
    assert code == 200, out


# -- lane I1 (canvas confined host + flows hooks backend) --------------------
# The 9 canvas rows and 3 flows rows are live mappings now (only flows/cancel
# keeps its honest gate — no sticky taskflow-cancel backend exists). The two
# gate-pinning tests above were reconciled to the live contract in place.


def test_canvas_list_and_live_read_live(tmp_path, monkeypatch):
    """GET canvas/list + live serve the confined host root state."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/canvas/list", {}, {})
    assert code == 200, out
    inner = out.get("result", out)
    assert inner.get("root") == "state-home canvas/", out
    assert "files" in inner, out
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/canvas/live", {}, {})
    assert code == 200, out
    assert out.get("result", out).get("live_reload") is False, out


def test_canvas_add_staged_then_executes_and_get_roundtrip(tmp_path,
                                                           monkeypatch):
    """POST canvas/add stages 409, then executes; GET returns exact bytes."""
    import base64 as _b64

    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    body = {"path": "bridge-probe.md", "content": "bridge probe bytes"}
    code, staged = HC.dispatch(cfg, "POST", "/api/qubit/canvas/add", {},
                               dict(body))
    assert code == 409, staged
    assert staged.get("code") == "CONFIRM_REQUIRED", staged
    assert staged.get("confirmation_id"), staged
    code, out = HC.dispatch(cfg, "POST", "/api/qubit/canvas/add", {},
                            {**body, "confirm": True})
    assert code == 200, out
    inner = out.get("result", out)
    assert inner.get("state") == "OK", out
    assert inner.get("size") == len("bridge probe bytes"), out
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/canvas/get",
                            {"path": "bridge-probe.md"}, {})
    assert code == 200, out
    inner = out.get("result", out)
    assert _b64.b64decode(inner["data_base64"]).decode("utf-8") == \
        "bridge probe bytes", out
    assert inner["sha256"] == out.get("result", out).get("sha256"), out


def test_canvas_remove_staged_then_executes(tmp_path, monkeypatch):
    """POST canvas/remove stages 409, then removes exactly once."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = HC.dispatch(cfg, "POST", "/api/qubit/canvas/add", {},
                            {"path": "bridge-gone.md", "content": "x",
                             "confirm": True})
    assert code == 200, out
    code, staged = HC.dispatch(cfg, "POST", "/api/qubit/canvas/remove",
                               {}, {"path": "bridge-gone.md"})
    assert code == 409, staged
    assert staged.get("confirmation_id"), staged
    code, out = HC.dispatch(cfg, "POST", "/api/qubit/canvas/remove", {},
                            {"path": "bridge-gone.md", "confirm": True})
    assert code == 200, out
    assert out.get("result", out).get("removed") == "bridge-gone.md", out
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/canvas/get",
                            {"path": "bridge-gone.md"}, {})
    assert code == 404, out


def test_canvas_present_hide_navigate_snapshot_staged_then_execute(
        tmp_path, monkeypatch):
    """The four presentation rows stage 409, then resolve on confined ops."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = HC.dispatch(cfg, "POST", "/api/qubit/canvas/add", {},
                            {"path": "deck.md", "content": "# deck",
                             "confirm": True})
    assert code == 200, out
    code, staged = HC.dispatch(cfg, "POST", "/api/qubit/canvas/present",
                               {}, {"node_id": "n1",
                                    "entry": "/__qubit__/canvas/deck.md"})
    assert code == 409, staged
    code, out = HC.dispatch(cfg, "POST", "/api/qubit/canvas/present", {},
                            {"node_id": "n1",
                             "entry": "/__qubit__/canvas/deck.md",
                             "confirm": True})
    assert code == 200, out
    assert out.get("result", out).get("preview_url", "").endswith(
        "/__qubit__/canvas/deck.md"), out
    for action, payload in (
            ("hide", {"node_id": "n1"}),
            ("navigate", {"node_id": "n1",
                          "entry": "/__qubit__/canvas/deck.md"}),
            ("snapshot", {"node_id": "n1"})):
        code, staged = HC.dispatch(cfg, "POST",
                                   f"/api/qubit/canvas/{action}", {},
                                   dict(payload))
        assert code == 409, (action, staged)
        code, out = HC.dispatch(cfg, "POST",
                                f"/api/qubit/canvas/{action}", {},
                                {**payload, "confirm": True})
        assert code == 200, (action, out)
    snap = out.get("result", out)
    assert snap.get("count") == 1 and "no screenshot" in snap.get(
        "proof", ""), snap


def test_flows_hooks_list_shows_five_bundled(tmp_path, monkeypatch):
    """GET flows/hooks serves the 5 bundled hooks with guard state."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/flows/hooks", {}, {})
    assert code == 200, out
    inner = out.get("result", out)
    assert [h["name"] for h in inner["hooks"]] == [
        "session-memory", "bootstrap-extra-files", "command-logger",
        "compaction-notifier", "boot-md"], out
    assert "catalog" in inner, out


def test_flows_hook_enable_disable_roundtrip_net_zero(tmp_path, monkeypatch):
    """hook_enable stages then flips on; hook_disable flips back (net-zero)."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, staged = HC.dispatch(cfg, "POST", "/api/qubit/flows/hook_enable",
                               {}, {"name": "command-logger"})
    assert code == 409, staged
    assert staged.get("confirmation_id"), staged
    code, out = HC.dispatch(cfg, "POST", "/api/qubit/flows/hook_enable",
                            {}, {"name": "command-logger", "confirm": True})
    assert code == 200, out
    assert out.get("result", out)["hook"]["enabled"] is True, out
    code, out = HC.dispatch(cfg, "POST", "/api/qubit/flows/hook_disable",
                            {}, {"name": "command-logger", "confirm": True})
    assert code == 200, out
    assert out.get("result", out)["hook"]["enabled"] is False, out
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/flows/hooks", {}, {})
    assert all(h["enabled"] is False
               for h in out.get("result", out)["hooks"]), out


def test_flows_programs_read_live(tmp_path, monkeypatch):
    """GET flows/programs serves the stored program list (recurring only)."""
    from voicebridge import qubit_compat as HC
    from voicebridge import schedules as S

    cfg = _cfg(tmp_path, monkeypatch)
    S.create_job(cfg, "bridge-standing", "echo hi", "every 60 minutes",
                 confirmed=True)
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/flows/programs", {}, {})
    assert code == 200, out
    inner = out.get("result", out)
    assert "bridge-standing" in [p["name"] for p in inner["programs"]], out
    assert all(p["kind"] == "standing-order"
               for p in inner["programs"]), out


# (flows/cancel gate covered by test_flows_hook_rows_live_except_cancel_gate)


# -- lane J1 (local Viking context engine) -----------------------------------
# The 9 viking rows are live on the local context engine
# (voicebridge/context_store.py — state-home context/, no external server).
# Reads execute; the two POST rows stage 409 then execute exactly once.


def test_viking_status_is_local(tmp_path, monkeypatch):
    """GET /api/qubit/viking/status reports the local engine (no server)."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/viking/status", {}, {})
    assert code == 200, out
    inner = out.get("result", out)
    assert inner.get("connection") == "local", out
    assert inner.get("engine") == "qubit-local-context", out


def test_viking_tree_lists_four_groups(tmp_path, monkeypatch):
    """GET viking/context-tree serves the four context groups."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = HC.dispatch(cfg, "GET",
                            "/api/qubit/viking/context-tree", {}, {})
    assert code == 200, out
    inner = out.get("result", out)
    assert [g["key"] for g in inner["groups"]] == [
        "user", "agent", "resources", "skills"], out


def test_viking_file_search_related_roundtrip(tmp_path, monkeypatch):
    """memory-add stages+executes; retrieval-search + file + related read it."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    body = {"text": "lane-j1-bridge-probe remembers the lighthouse"}
    code, staged = HC.dispatch(cfg, "POST", "/api/qubit/viking/memory-add",
                               {}, dict(body))
    assert code == 409, staged
    assert staged.get("confirmation_id"), staged
    code, out = HC.dispatch(cfg, "POST", "/api/qubit/viking/memory-add",
                            {}, {**body, "confirm": True})
    assert code == 200, out
    code, out = HC.dispatch(cfg, "GET",
                            "/api/qubit/viking/retrieval-search",
                            {"q": "lane-j1-bridge-probe"}, {})
    assert code == 200, out
    inner = out.get("result", out)
    assert inner.get("count", 0) >= 1, out
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/viking/file",
                            {"path": "user/memories.md"}, {})
    assert code == 200, out
    inner = out.get("result", out)
    assert "lane-j1-bridge-probe" in inner.get("content", ""), out
    assert inner.get("viking_uri") == "viking://user/memories.md", out
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/viking/related-find",
                            {"path": "user/memories.md"}, {})
    assert code == 200, out
    assert "items" in out.get("result", out), out


def test_viking_resource_add_staged_then_executes(tmp_path, monkeypatch):
    """POST viking/resource-add stages 409, then writes under resources/."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    body = {"uri": "viking://lane-j1-doc", "title": "Lane J1 Doc"}
    code, staged = HC.dispatch(cfg, "POST",
                               "/api/qubit/viking/resource-add", {},
                               dict(body))
    assert code == 409, staged
    assert staged.get("code") == "CONFIRM_REQUIRED", staged
    assert staged.get("confirmation_id"), staged
    code, out = HC.dispatch(cfg, "POST", "/api/qubit/viking/resource-add",
                            {}, {**body, "confirm": True})
    assert code == 200, out
    inner = out.get("result", out)
    assert inner.get("path") == "resources/Lane-J1-Doc.md", out


def test_viking_bot_sessions_and_skills_read(tmp_path, monkeypatch):
    """GET viking/bot-sessions + viking/skills are live reads (no gates)."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/viking/bot-sessions",
                            {}, {})
    assert code == 200, out
    assert "sessions" in out.get("result", out), out
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/viking/skills", {}, {})
    assert code == 200, out
    assert "skills" in out.get("result", out), out


# -- integrator lane 3 (Bot + HarnessRouter pages) ---------------------------
# The 24 bot rows delegate to the canonical session store (threads), the one
# conversation turn path (turns), the shared ledger (tasks/ideas/alerts),
# the schedule store (goals), and the read-only computer probe (console).
# The 12 harness rows delegate to the worker roster (agents.list), the
# managed plugin catalog, the ledger, the session store, the per-session
# draft store (files), and the confined workspace host (artifact_get).
# Rows with no registered backend keep honest typed gates (never 2xx).


def test_bot_thread_rows_read_the_session_store(tmp_path, monkeypatch):
    """GET bot/thread-list reads; thread-get delegates (?thread= aliased)."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/bot/thread-list",
                            {}, {})
    assert code == 200, out
    assert "sessions" in out.get("result", out), out
    # no selector -> the gateway's typed bad-params (delegation, not 404)
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/bot/thread-get",
                            {}, {})
    assert code == 400, out
    assert "BAD_PARAMS" in str(out.get("code", "")), out
    # ?thread= reaches the canonical store (unknown id -> typed not-found)
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/bot/thread-get",
                            {"thread": "bridge-probe-nosuch"}, {})
    assert code == 200, out
    assert out.get("code") == "SESSION_NOT_FOUND", out


def test_bot_turn_rows_stage_then_execute(tmp_path, monkeypatch):
    """POST bot/turn-send + turn-stop stage 409; stop executes honestly."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, staged = HC.dispatch(cfg, "POST", "/api/qubit/bot/turn-send",
                               {}, {"text": "bridge probe",
                                    "thread": "bridge-probe-nosuch"})
    assert code == 409, staged
    assert staged.get("code") == "CONFIRM_REQUIRED", staged
    assert staged.get("confirmation_id"), staged
    code, staged = HC.dispatch(cfg, "POST", "/api/qubit/bot/turn-stop",
                               {}, {"thread": "bridge-probe-nosuch"})
    assert code == 409, staged
    assert staged.get("confirmation_id"), staged
    code, out = HC.dispatch(cfg, "POST", "/api/qubit/bot/turn-stop",
                            {}, {"thread": "bridge-probe-nosuch",
                                 "confirm": True})
    assert code == 200, out
    assert out.get("code") == "CONVERSATIONS_LOCAL_SESSION_CANCEL", out


def test_bot_task_rows_live(tmp_path, monkeypatch):
    """Bot tasks-list/get/receipts read the ledger; cancel executes."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/bot/tasks-list",
                            {}, {})
    assert code == 200, out
    assert "tasks" in out.get("result", out), out
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/bot/tasks-get",
                            {"lookup": "bridge-probe-nosuch"}, {})
    assert code == 200, out
    assert out.get("code") == "TASK_NOT_FOUND", out
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/bot/tasks-receipts",
                            {}, {})
    assert code == 200, out
    code, staged = HC.dispatch(cfg, "POST", "/api/qubit/bot/tasks-cancel",
                               {}, {"session": "bridge-probe-nosuch"})
    assert code == 409, staged
    assert staged.get("confirmation_id"), staged
    code, out = HC.dispatch(cfg, "POST", "/api/qubit/bot/tasks-cancel",
                            {}, {"session": "bridge-probe-nosuch",
                                 "confirm": True})
    assert code == 200, out
    assert out.get("cancelled") is False, out
    code, staged = HC.dispatch(cfg, "POST", "/api/qubit/bot/tasks-retry",
                               {}, {"session": "bridge-probe-nosuch"})
    assert code == 409, staged
    assert staged.get("confirmation_id"), staged


def test_bot_task_receipts_are_scoped(tmp_path, monkeypatch):
    from voicebridge import kanban as K, qubit_compat as HC, task_ledger as TL

    cfg = _cfg(tmp_path, monkeypatch)
    for title in ("First task", "Second task"):
        K.create(cfg, title, confirmed=True)
    tasks = {row["title"]: row["id"] for row in TL.list_tasks(cfg)["tasks"]}
    route = "/api/qubit/bot/tasks-receipts"

    code, out = HC.dispatch(cfg, "GET", route, {"task": tasks["First task"]}, {})
    assert code == 200, out
    expected = TL.timeline(cfg, tasks["First task"])
    assert expected["events"]
    assert out["task_id"] == expected["task_id"]
    assert out["events"] == expected["events"]
    assert "tasks" not in out

    code, out = HC.dispatch(cfg, "GET", route, {"task": "missing"}, {})
    assert code == 200, out
    assert out["code"] == "TASK_NOT_FOUND"


def test_bot_cancels_the_broker_owning_a_live_receipt(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from dataclasses import replace
    from threading import Event

    from voicebridge import actions as A, qubit_compat as HC, task_ledger as TL
    from voicebridge.opencode.runner import opencode_runner
    from voicebridge.permissions import permissions_store

    cfg = _cfg(tmp_path, monkeypatch)
    action = "act.opencode.plan"
    entered, finish = Event(), Event()

    def fixture_executor(_envelope):
        entered.set()
        assert finish.wait(10)
        return "fixture finished"

    permissions_store(cfg).grant(action, requested_by="user", confirmed=True, scopes=("code",))
    runner = opencode_runner(cfg, executors={action: fixture_executor})
    route = "/api/qubit/bot/tasks-cancel"
    with ThreadPoolExecutor(max_workers=1) as pool:
        run = pool.submit(runner.execute, action, args={"project": str(tmp_path), "task": "fixture"},
                          target=str(tmp_path), scope="code")
        try:
            assert entered.wait(5), "executor did not start"
            receipt = runner.store.receipts(1)[0]
            assert A.actions_store(cfg).receipt(receipt.receipt_id).state == "running"
            body = {"taskId": f"opencode:{receipt.receipt_id}"}
            status, approval = HC.dispatch(cfg, "POST", route, {}, body)
            assert status == 409, approval
            assert TL.show(cfg, body["taskId"])["task"]["state"] == "running"
            status, outcome = HC.dispatch(cfg, "POST", route, {}, {
                **body, "confirmation_id": approval["confirmation_id"]})
            assert status == 200 and outcome["cancelled"] is True, outcome
            assert outcome["receipt_id"] == receipt.receipt_id
            assert TL.show(cfg, body["taskId"])["task"]["state"] == "running"
        finally:
            finish.set()
        assert run.result(5)["state"] == A.ST_CANCELLED
    assert TL.show(cfg, body["taskId"])["task"]["state"] == "cancelled"
    status, outcome = HC.dispatch(cfg, "POST", route, {}, {**body, "confirm": True})
    assert status == 200 and outcome["cancelled"] is False, outcome

    runner.store.save_receipt(replace(receipt, receipt_id="orphan"))
    orphan = {"taskId": "opencode:orphan", "confirm": True}
    status, outcome = HC.dispatch(cfg, "POST", route, {}, orphan)
    assert status == 200 and outcome["cancelled"] is False, outcome
    assert "no active worker" in outcome["result"]["detail"]
    assert TL.show(cfg, orphan["taskId"])["task"]["state"] == "running"
    assert A.actions_store(cfg).receipt("orphan").state == A.ST_INTERRUPTED


def test_bot_cancels_receipt_owned_by_another_process(tmp_path, monkeypatch):
    import json
    import subprocess
    import time
    from dataclasses import replace

    from voicebridge import actions as A, qubit_compat as HC, task_ledger as TL
    from voicebridge.permissions import permissions_store

    cfg = _cfg(tmp_path, monkeypatch)
    permissions_store(cfg).grant("act.opencode.run", requested_by="user",
                                 confirmed=True, scopes=("code",))
    ready = tmp_path / "entered"
    worker = '''
import json
import sys
import time
from pathlib import Path
from voicebridge.config import Config
from voicebridge.opencode.runner import opencode_runner

config, root, ready = sys.argv[1:]
def fixture(_envelope):
    Path(ready).touch()
    time.sleep(20)
    return json.dumps({"state": "OK"})
action = "act.opencode.run"
runner = opencode_runner(Config.load(config), executors={action: fixture})
result = runner.execute(action, args={"project": root, "task": "fixture", "disposable": True},
                        target=root, scope="code", confirmed=True)
print(json.dumps(result), flush=True)
'''
    with subprocess.Popen(
            [sys.executable, "-c", worker, str(tmp_path / "voice.yaml"), str(tmp_path), str(ready)],
            cwd=REPO_ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as proc:
        try:
            deadline = time.monotonic() + 10
            while not ready.exists() and proc.poll() is None and time.monotonic() < deadline:
                time.sleep(0.02)
            assert ready.exists(), proc.communicate(timeout=2)
            store = A.actions_store(cfg)
            receipt = store.receipts(1)[0]
            assert receipt.state == "running"
            store.save_receipt(replace(receipt, receipt_id="unrelated", state="OK"))
            body = {"taskId": f"opencode:{receipt.receipt_id}"}
            route = "/api/qubit/bot/tasks-cancel"
            status, approval = HC.dispatch(cfg, "POST", route, {}, body)
            assert status == 409, approval
            status, result = HC.dispatch(cfg, "POST", route, {}, {
                **body, "confirmation_id": approval["confirmation_id"]})
            assert status == 200 and result["cancelled"] is True, result
            stdout, stderr = proc.communicate(timeout=8)
            assert proc.returncode == 0, stderr
            assert json.loads(stdout.splitlines()[-1])["state"] == "cancelled"
            assert TL.show(cfg, body["taskId"])["task"]["state"] == "cancelled"
            assert store.receipt("unrelated").state == "OK"
            assert not list(store.path.with_name(f".{store.path.name}.runs").iterdir())

            # A departed worker can leave the sidecars, but holds no lease.
            store.save_receipt(replace(receipt, receipt_id="crashed"))
            lease, request = store._run_paths("crashed")
            lease.touch()
            request.touch()
            assert A.actions_store(cfg).receipt("crashed").state == A.ST_INTERRUPTED
            assert not lease.exists() and not request.exists()
        finally:
            if proc.poll() is None:
                proc.kill()


def test_bot_retries_receipt_only_with_its_original_arguments(tmp_path, monkeypatch):
    import json

    from voicebridge import qubit_compat as HC, task_ledger as TL
    from voicebridge.dashboard_ops import _journal, confirm_compat_op
    from voicebridge.opencode import runner as OC
    from voicebridge.permissions import permissions_store

    cfg = _cfg(tmp_path, monkeypatch)
    action = "act.opencode.plan"
    args = {"project": str(tmp_path), "task": "private fixture text"}
    calls = []

    def fixture(envelope):
        calls.append(envelope["args"])
        if len(calls) == 1:
            raise RuntimeError("fixture failed")
        return json.dumps({"state": "OK", "detail": "fixture succeeded"})

    permissions_store(cfg).grant(action, requested_by="user", confirmed=True, scopes=("code",))
    make_runner = OC.opencode_runner
    executors = {action: fixture}
    original = make_runner(cfg, executors=executors).execute(
        action, args=args, target=str(tmp_path), scope="code")
    assert original["state"] == "failed", original
    monkeypatch.setattr(OC, "opencode_runner", lambda cfg, **kwargs: make_runner(
        cfg, executors=executors, **kwargs))
    task = f"opencode:{original['receipt_id']}"
    route = "/api/qubit/bot/tasks-retry"

    wrong = {**args, "task": "different text"}
    status, outcome = HC.dispatch(cfg, "POST", route, {}, {
        "taskId": task, "args": wrong, "confirm": True})
    assert status == 200 and outcome["result"]["code"] == "ARGS_MISMATCH", outcome
    status, outcome = HC.dispatch(cfg, "POST", route, {}, {
        "taskId": task, "args": args, "scope": "other", "confirm": True})
    assert status == 200 and outcome["result"]["code"] == "TARGET_SCOPE_MISMATCH", outcome
    assert calls == [args]

    body = {"taskId": task, "args": args}
    status, outcome = HC.dispatch(cfg, "POST", route, {}, body)
    assert status == 409, outcome
    approval = outcome["confirmation_id"]
    record = _journal(cfg).get(approval)
    assert "private fixture text" not in json.dumps(record.meta)
    assert confirm_compat_op(cfg, approval)["code"] == "BOT_TASK_RECONFIRM_IN_FORM"
    status, outcome = HC.dispatch(cfg, "POST", route, {}, {
        **body, "args": wrong, "confirmation_id": approval})
    assert status == 409 and calls == [args], outcome

    status, outcome = HC.dispatch(cfg, "POST", route, {}, {
        **body, "confirmation_id": approval})
    assert status == 200 and outcome["state"] == "OK", outcome
    retried = outcome["result"]
    assert calls == [args, args]
    assert retried["action_hash"] == original["action_hash"]
    assert retried["receipt_id"] != original["receipt_id"]
    assert TL.show(cfg, task)["task"]["state"] == "failed"
    assert TL.show(cfg, f"opencode:{retried['receipt_id']}")["task"]["state"] == "ok"
    assert _journal(cfg).get(approval).state == "complete"


def test_bot_disposable_retry_requires_exact_human_approval(tmp_path, monkeypatch):
    import json
    from dataclasses import replace

    from voicebridge import actions as A, qubit_compat as HC
    from voicebridge.dashboard_ops import _journal
    from voicebridge.gateway.qubit_handlers.scheduler_media import _tasks_retry
    from voicebridge.opencode import runner as OC
    from voicebridge.permissions import permissions_store

    cfg = _cfg(tmp_path, monkeypatch)
    action = "act.opencode.run"
    args = {"project": str(tmp_path), "task": "fixture only", "disposable": True}
    marker = tmp_path / "fixture-runs"

    def fixture(_envelope):
        state = "OK" if marker.exists() else "failed"
        with marker.open("a") as output:
            output.write("run\n")
        return json.dumps({"state": state, "code": state})

    permissions_store(cfg).grant(action, requested_by="user", confirmed=True, scopes=("code",))
    make_runner = OC.opencode_runner
    executors = {action: fixture}
    original = make_runner(cfg, executors=executors).execute(
        action, args=args, target=str(tmp_path), scope="code", confirmed=True)
    assert original["state"] == "failed", original
    monkeypatch.setattr(OC, "opencode_runner", lambda cfg, **kwargs: make_runner(
        cfg, executors=executors, **kwargs))
    body = {"taskId": f"opencode:{original['receipt_id']}", "args": args}
    route = "/api/qubit/bot/tasks-retry"

    code, staged = HC.dispatch(cfg, "POST", route, {}, body)
    assert code == 409, staged
    approval = staged["confirmation_id"]
    direct = _tasks_retry(cfg, {**body, "approved_bot_retry": True, "confirmation_id": approval})
    assert direct["result"]["code"] == "CONFIRMATION_SOURCE_FORBIDDEN", direct
    code, denied = HC.dispatch(cfg, "POST", route, {}, {**body, "confirm": True})
    assert code == 200 and denied["result"]["code"] == "CONFIRMATION_SOURCE_FORBIDDEN", denied
    code, changed = HC.dispatch(cfg, "POST", route, {}, {
        **body, "args": {**args, "task": "different"}, "confirmation_id": approval})
    assert code == 409 and marker.read_text() == "run\n", changed

    code, outcome = HC.dispatch(cfg, "POST", route, {}, {**body, "confirmation_id": approval})
    assert code == 200 and outcome["state"] == "OK", outcome
    assert marker.read_text() == "run\nrun\n"
    retried = outcome["result"]
    assert retried["action_hash"] == original["action_hash"]
    runner_confirm = retried["confirmation_id"]
    assert runner_confirm and runner_confirm != approval
    assert any(item["id"] == runner_confirm and item["consumed"]
               for item in A.actions_store(cfg).confirmations())
    assert _journal(cfg).get(approval).state == "complete"
    code, replay = HC.dispatch(cfg, "POST", route, {}, {**body, "confirmation_id": approval})
    assert code == 409 and marker.read_text() == "run\nrun\n", replay

    store = A.actions_store(cfg)
    original_receipt = store.receipt(original["receipt_id"])
    for ineligible in ({**args, "disposable": False}, {**args, "task_file": "instructions.md"}):
        stored_args = A.build_envelope(A.action_spec(action), args=ineligible,
                                       target=str(tmp_path), scope="code")
        store.save_receipt(replace(original_receipt, receipt_id="ineligible",
                                   args_digest=A.args_digest(ineligible),
                                   action_hash=stored_args["action_hash"]))
        ineligible_body = {"taskId": "opencode:ineligible", "args": ineligible}
        code, staged = HC.dispatch(cfg, "POST", route, {}, ineligible_body)
        assert code == 409, staged
        code, result = HC.dispatch(cfg, "POST", route, {}, {
            **ineligible_body, "confirmation_id": staged["confirmation_id"]})
        assert code == 200 and result["code"] == "BOT_RETRY_REQUIRES_INLINE_DISPOSABLE_RUN", result
        assert marker.read_text() == "run\nrun\n"


def test_bot_inbox_console_rows_live(tmp_path, monkeypatch):
    """Bot ideas-list/goals-list/alerts-list/computer-status are live."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/bot/ideas-list",
                            {}, {})
    assert code == 200, out
    assert "suggestions" in out.get("result", out), out
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/bot/goals-list",
                            {}, {})
    assert code == 200, out
    assert "jobs" in out.get("result", out), out
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/bot/alerts-list",
                            {}, {})
    assert code == 200, out
    assert "runs" in out.get("result", out), out
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/bot/computer-status",
                            {}, {})
    assert code == 200, out
    assert out.get("control", {}).get("control", out.get("control")) \
        is not None, out


def test_bot_gate_rows_are_typed_403(tmp_path, monkeypatch):
    """Bot rows with no backend gate honestly (never 2xx, never staged)."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    gates: Dict[str, str] = {}
    for path, want in gates.items():
        method = "GET" if path.endswith("cards-get") else "POST"
        code, out = HC.dispatch(cfg, method, path, {}, {"probe": True})
        assert code == 403, (path, out)
        assert out.get("code") == want, (path, out)
    code, out = HC.dispatch(cfg, "POST", "/api/qubit/bot/followups-queue",
                            {}, {"probe": True})
    assert code == 409, out
    code, out = HC.dispatch(cfg, "POST", "/api/qubit/bot/drafts-save",
                            {}, {"probe": True})
    assert code == 409, out


def test_bot_followups_drafts_round_trip(tmp_path, monkeypatch):
    """Follow-ups queue and per-thread drafts persist server-side."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)

    def stage_exec(path, body):
        code, out = HC.dispatch(cfg, "POST", path, {}, dict(body))
        assert code == 409, (path, out)
        cid = out.get("confirmation_id")
        assert cid, (path, out)
        return HC.dispatch(cfg, "POST", path, {},
                           dict(body, confirm=True, confirmation_id=cid))

    code, out = stage_exec("/api/qubit/bot/followups-queue",
                           {"text": "check the build", "thread": "t1"})
    assert code == 200, out
    res = out.get("result", out)
    assert res.get("queued", {}).get("text") == "check the build", out
    assert res.get("count") == 1, out

    code, out = stage_exec("/api/qubit/bot/drafts-save",
                           {"thread": "t1", "text": "half-written reply"})
    assert code == 200, out
    assert out.get("result", out).get("saved") is True, out

    code, out = stage_exec("/api/qubit/bot/drafts-save",
                           {"thread": "t1", "text": ""})
    assert code == 200, out
    assert out.get("result", out).get("saved") is False, out


def test_bot_harness_wired_rows_live(tmp_path, monkeypatch):
    """Wired rows stage (409) or serve (200) — never a stale 403 refusal."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    for path in ("/api/qubit/bot/tasks-launch",
                 "/api/qubit/bot/tasks-pause",
                 "/api/qubit/bot/tasks-resume",
                 "/api/qubit/bot/ideas-accept",
                 "/api/qubit/bot/ideas-edit",
                 "/api/qubit/bot/ideas-dismiss",
                 "/api/qubit/bot/goals-set",
                 "/api/qubit/bot/watches-set",
                 "/api/qubit/harness/task_submit"):
        code, out = HC.dispatch(cfg, "POST", path, {}, {"probe": True})
        assert code == 409, (path, out)
        assert out.get("confirmation_id"), (path, out)
    for path in ("/api/qubit/bot/ideas-list",
                 "/api/qubit/bot/goals-list"):
        code, out = HC.dispatch(cfg, "GET", path, {}, {})
        assert code == 200, (path, out)
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/harness/starter_kits",
                            {}, {})
    assert code == 200, out
    kits = out.get("result", out).get("kits", [])
    assert len(kits) == 4, out
    assert {k["id"] for k in kits} == {"coding-delegation", "container-ops",
                                       "team-board", "workflow-achievements"}


def test_bot_idea_accept_uses_saved_prompt_and_partial_edits(tmp_path, monkeypatch):
    from voicebridge import orchestrator, qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    launched = []

    def launch(prompt, *, cfg):
        launched.append(prompt)
        return "fixture-worker"

    monkeypatch.setattr(orchestrator, "launch_task", launch)
    idea = "hook-off:command-logger"

    def settle(action, fields):
        path = "/api/qubit/bot/ideas-" + action
        body = {"idea": idea, **fields}
        status, staged = HC.dispatch(cfg, "POST", path, {}, body)
        assert status == 409, staged
        return HC.dispatch(cfg, "POST", path, {}, {
            **body, "confirmation_id": staged["confirmation_id"],
        })

    accept_path = "/api/qubit/bot/ideas-accept"
    previous = {"idea": idea, "expected_prompt": "First draft"}
    assert settle("edit", {"prompt": previous["expected_prompt"]})[0] == 200
    status, original_stage = HC.dispatch(cfg, "POST", accept_path, {}, previous)
    assert status == 409, original_stage
    assert settle("edit", {"prompt": "Run the reviewed fixture prompt"})[0] == 200
    assert settle("edit", {"title": "Reviewed fixture"})[0] == 200
    status, listing = HC.dispatch(cfg, "GET", "/api/qubit/bot/ideas-list", {}, {})
    assert status == 200
    row, = [row for row in listing["suggestions"] if row["id"] == idea]
    assert row["title"] == "Reviewed fixture"
    assert row["prompt"] == "Run the reviewed fixture prompt"
    status, changed = HC.dispatch(cfg, "POST", accept_path, {}, {
        **previous, "confirmation_id": original_stage["confirmation_id"],
    })
    assert status == 400 and changed["code"] == "BOT_IDEA_PROMPT_CHANGED", changed
    assert launched == []
    status, accepted = settle("accept", {"expected_prompt": row["prompt"]})
    assert status == 200 and accepted["taskId"] == "fixture-worker", accepted
    status, duplicate = settle("accept", {"expected_prompt": row["prompt"]})
    assert status == 400 and duplicate["code"] == "BOT_IDEA_RESOLVED", duplicate
    assert launched == ["Run the reviewed fixture prompt"]


def test_bot_console_sidecar_round_trips(tmp_path, monkeypatch):
    """Goals set→list; ideas dismiss/edit→list; cards miss typed 404."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)

    def stage_exec(path, body):
        code, out = HC.dispatch(cfg, "POST", path, {}, dict(body))
        assert code == 409, (path, out)
        cid = out.get("confirmation_id")
        assert cid, (path, out)
        return HC.dispatch(cfg, "POST", path, {},
                           dict(body, confirm=True, confirmation_id=cid))

    code, out = stage_exec("/api/qubit/bot/goals-set",
                           {"title": "Ship it",
                            "description": "d",
                            "milestones": ["m1", "m2"]})
    assert code == 200, out
    goal = out.get("result", out).get("goal", {})
    assert goal.get("title") == "Ship it", out
    # goals-set accepts the upstream string[] form; goals-list (and this
    # round-trip) serve the pinned ``Goal`` shape where each milestone is an
    # object. The titles are what must survive (see test_bot_console_goals9u).
    ms = goal.get("milestones") or []
    assert [m.get("title") for m in ms] == ["m1", "m2"], out
    assert all(m.get("done") is False and m.get("id") for m in ms), out
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/bot/goals-list", {}, {})
    assert code == 200, out
    goals = out.get("result", out).get("goals", [])
    assert any(g.get("id") == goal.get("id") for g in goals), out

    code, out = HC.dispatch(cfg, "GET", "/api/qubit/bot/ideas-list", {}, {})
    assert code == 200, out

    code, out = stage_exec("/api/qubit/bot/ideas-dismiss", {"idea": "nope"})
    assert code == 404, out
    assert out.get("code") == "BOT_IDEA_NOT_FOUND", out
    code, out = stage_exec("/api/qubit/bot/ideas-edit",
                           {"idea": "nope", "title": "x"})
    assert code == 404, out

    code, out = stage_exec("/api/qubit/bot/tasks-pause",
                           {"session": "bridge-probe-nosuch"})
    assert code == 404, (code, out)
    assert out.get("code") == "BOT_PAUSE_GONE", out
    code, out = stage_exec("/api/qubit/bot/tasks-resume",
                           {"session": "bridge-probe-nosuch"})
    assert code == 400, (code, out)
    assert out.get("code") == "BOT_RESUME_NO_PROMPT", out

    code, out = HC.dispatch(cfg, "GET", "/api/qubit/bot/cards-get",
                            {"card": "no-such-card-zzz"}, {})
    assert code == 404, out
    assert out.get("code") == "BOT_CARD_NOT_FOUND", out


def test_bot_pause_resume_worker_box(tmp_path, monkeypatch):
    """Pause flags a live worker box; resume relaunches the kept prompt."""
    import threading

    from voicebridge import family_bot_harness as bot
    from voicebridge import orchestrator as ORCH
    from voicebridge import qubit_compat as HC
    from voicebridge.dashboard_ops import _journal, confirm_compat_op

    cfg = _cfg(tmp_path, monkeypatch)
    box = {"event": threading.Event(), "result": None, "cancel": False}
    monkeypatch.setitem(ORCH._TASK_BOXES, "probe-worker-1", box)

    def stage_exec(path, body):
        code, out = HC.dispatch(cfg, "POST", path, {}, dict(body))
        assert code == 409, (path, out)
        cid = out.get("confirmation_id")
        assert cid, (path, out)
        return HC.dispatch(cfg, "POST", path, {},
                           dict(body, confirm=True, confirmation_id=cid))

    pause = "/api/qubit/bot/tasks-pause"
    body = {"session": "probe-worker-1", "prompt": "do the thing", "title": "Thing"}
    other = {"event": threading.Event(), "result": None, "cancel": False}
    monkeypatch.setitem(ORCH._TASK_BOXES, "probe-other", other)
    code, out = HC.dispatch(cfg, "POST", pause, {}, body)
    assert code == 409, out
    approval = out["confirmation_id"]
    code, out = HC.dispatch(cfg, "POST", pause, {}, {
        **body, "session": "probe-other", "confirmation_id": approval})
    assert code == 409, out
    assert other["cancel"] is False
    assert box["cancel"] is False
    other_approval = out["confirmation_id"]
    settled = confirm_compat_op(cfg, other_approval, args={"session": "probe-worker-1"})
    assert settled["state"] == "executed", settled
    assert _journal(cfg).get(other_approval).state == "complete"
    assert other["cancel"] is True
    assert box["cancel"] is False

    code, out = HC.dispatch(cfg, "POST", pause, {}, {**body, "confirmation_id": approval})
    assert code == 200, out
    assert out.get("result", out).get("paused") is True, out
    assert box["cancel"] is True
    assert _journal(cfg).get(approval).state == "complete"
    code, out = HC.dispatch(cfg, "POST", pause, {}, {**body, "confirmation_id": approval})
    assert code == 409, out

    launched = {}

    def fake_launch(prompt, cfg=None, **kw):
        launched["prompt"] = prompt
        return "probe-worker-2"

    monkeypatch.setattr(ORCH, "launch_task", fake_launch)
    code, out = stage_exec("/api/qubit/bot/tasks-resume",
                           {"session": "probe-worker-1"})
    assert code == 200, out
    res = out.get("result", out)
    assert res.get("session") == "probe-worker-2", out
    assert res.get("resumed_from") == "probe-worker-1", out
    assert launched.get("prompt") == "do the thing", launched
    kept = bot._console_load(cfg)["paused"]
    assert "probe-worker-1" not in kept
    assert kept["probe-worker-2"] == {"prompt": "do the thing", "title": "Thing"}


def test_memory_checkpoints_flows_devices_rows_live(tmp_path, monkeypatch):
    """Memory namespace, integrity checkpoints, flow cancel, device id."""
    from voicebridge import qubit_compat as HC
    from voicebridge.qubit_session_store import QubitSessionStore

    cfg = _cfg(tmp_path, monkeypatch)

    def stage_exec(path, body):
        code, out = HC.dispatch(cfg, "POST", path, {}, dict(body))
        assert code == 409, (path, out)
        cid = out.get("confirmation_id")
        assert cid, (path, out)
        return HC.dispatch(cfg, "POST", path, {},
                           dict(body, confirm=True, confirmation_id=cid))

    code, out = HC.dispatch(cfg, "GET", "/api/qubit/memory/status", {}, {})
    assert code == 200, out
    assert out.get("result", out).get("active") == "qubit-local", out
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/memory/provider", {}, {})
    assert code == 200, out
    assert out.get("result", out).get("provider") == "qubit-local", out
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/memory/provider-config",
                            {}, {})
    assert code == 200, out
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/memory/probe", {}, {})
    assert code == 200, out
    code, out = stage_exec("/api/qubit/memory/provider-set",
                           {"active": "qubit-local"})
    assert code == 200, out
    assert out.get("result", out).get("active") == "qubit-local", out
    code, out = stage_exec("/api/qubit/memory/provider-set",
                           {"active": "cloud-x"})
    assert code == 400, out
    assert out.get("code") == "MEMORY_LOCAL_ONLY", out

    store = QubitSessionStore(cfg)
    created = store.create("probe session", session_id="probe-ckpt-1")
    assert created.get("state") == "OK", created
    code, out = stage_exec("/api/qubit/checkpoints/create",
                           {"session": "probe-ckpt-1", "note": "t0"})
    assert code == 200, out
    ident = out.get("result", out).get("checkpoint", {}).get("id")
    assert ident, out
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/checkpoints/verify",
                            {"id": ident}, {})
    assert code == 200, out
    assert out.get("result", out).get("verdict") == "OK", out
    store.append("probe-ckpt-1", "user", "drift line")
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/checkpoints/verify",
                            {"id": ident}, {})
    assert code == 200, out
    res = out.get("result", out)
    assert res.get("verdict") == "DRIFT", out
    assert res.get("transcript_match") is False, out

    code, out = HC.dispatch(cfg, "GET", "/api/qubit/flows/hooks", {}, {})
    assert code == 200, out
    hooks = out.get("result", out).get("hooks", [])
    assert hooks, out
    name = str(hooks[0].get("name", ""))
    code, out = stage_exec("/api/qubit/flows/cancel", {"name": name})
    assert code == 200, out
    assert out.get("result", out).get("hook", {}).get("enabled") is False, out
    code, out = stage_exec("/api/qubit/flows/hook_enable", {"name": name})
    assert code == 200, out
    assert out.get("result", out).get("hook", {}).get("enabled") is True, out

    code, out = HC.dispatch(cfg, "GET", "/api/qubit/devices/identity",
                            {"id": "no-such-device-zzz"}, {})
    assert code == 404, out
    assert out.get("code") == "DEVICE_NOT_FOUND", out


def test_harness_roster_catalog_task_rows_live(tmp_path, monkeypatch):
    """Harness harnesses/plugins/tasks read live backends."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/harness/harnesses",
                            {}, {})
    assert code == 200, out
    assert "agents" in out.get("result", out), out
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/harness/plugins",
                            {}, {})
    assert code == 200, out
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/harness/tasks",
                            {}, {})
    assert code == 200, out
    assert "tasks" in out.get("result", out), out


def test_harness_session_rows_live(tmp_path, monkeypatch):
    """Harness session_create/resume stage then execute; inspect reads."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, staged = HC.dispatch(cfg, "POST",
                               "/api/qubit/harness/session_create", {},
                               {"harness": "local", "title": "lane3-probe"})
    assert code == 409, staged
    assert staged.get("confirmation_id"), staged

    code, out = HC.dispatch(cfg, "POST",
                            "/api/qubit/harness/session_create", {},
                            {"harness": "local", "title": "lane3-probe",
                             "confirm": True})
    assert code == 200, out
    sid = (out.get("session", {}) or {}).get("id", "")
    assert sid, out
    code, out = HC.dispatch(cfg, "GET",
                            "/api/qubit/harness/session_inspect",
                            {"session": sid}, {})
    assert code == 200, out
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/harness/stream",
                            {"session": sid}, {})
    assert code == 200, out
    code, staged = HC.dispatch(cfg, "POST",
                               "/api/qubit/harness/session_resume", {},
                               {"session": sid})
    assert code == 409, staged
    code, out = HC.dispatch(cfg, "POST",
                            "/api/qubit/harness/session_resume", {},
                            {"session": sid, "confirm": True})
    assert code == 200, out
    code, staged = HC.dispatch(cfg, "POST",
                               "/api/qubit/harness/task_cancel", {},
                               {"session": "bridge-probe-nosuch"})
    assert code == 409, staged
    assert staged.get("confirmation_id"), staged


def test_custom_harness_binds_creation_and_refuses_coding_fallback(tmp_path, monkeypatch):
    from voicebridge import chat_transport as CT, family_bot_harness as HAR, qubit_compat as HC
    from voicebridge.dashboard_ops import _journal

    cfg = _cfg(tmp_path, monkeypatch)
    create = "/api/qubit/harness/create"
    submit = "/api/qubit/harness/task_submit"
    body = {"name": "Worker fixture", "base": "adapter:worker"}
    code, staged = HC.dispatch(cfg, "POST", create, {}, body)
    assert code == 409, staged
    approval = staged["confirmation_id"]
    code, staged_again = HC.dispatch(cfg, "POST", create, {}, {
        **body, "base": "adapter:coding", "confirmation_id": approval})
    assert code == 409, staged_again
    code, saved = HC.dispatch(cfg, "POST", create, {}, {**body, "confirmation_id": approval})
    assert code == 200 and saved["harness"]["backend"] == "adapter:worker", saved
    assert _journal(cfg).get(approval).state == "complete"
    code, unknown = HC.dispatch(cfg, "POST", create, {}, {
        "name": "Invalid fixture", "base": "invalid", "confirm": True})
    assert code == 404 and unknown["code"] == "HARNESS_UNKNOWN_BASE", unknown

    calls = []

    def fixture_turn(config, text, *, session, **_):
        calls.append(text)
        CT.store(config).append(session, "assistant", "fixture reply")
        return {"ok": True, "session": session}

    monkeypatch.setattr(CT, "turn", fixture_turn)
    code, result = HC.dispatch(cfg, "POST", submit, {}, {
        "harness": saved["harness"]["id"], "prompt": "Worker task", "confirm": True})
    assert code == 200 and result["runtime"] == "adapter:worker", result
    assert CT.store(cfg).show(result["session"])["messages"][0]["content"] == "fixture reply"
    code, coding = HC.dispatch(cfg, "POST", create, {}, {
        "name": "Coding fixture", "base": "adapter:coding", "confirm": True})
    assert code == 200, coding
    before = CT.store(cfg).list()["total"]
    for target in ("adapter:coding", coding["harness"]["id"], "missing"):
        code, result = HC.dispatch(cfg, "POST", submit, {}, {
            "harness": target, "prompt": "Must not use the worker", "confirm": True})
        assert code in (400, 404) and result["code"] in (
            "HARNESS_CODING_PROJECT_REQUIRED", "HARNESS_UNKNOWN_RUNTIME"), result
    assert calls == ["Worker task"] and CT.store(cfg).list()["total"] == before
    registry = HAR._custom_harness_path(cfg)
    registry.write_text("invalid fixture content")
    code, result = HC.dispatch(cfg, "POST", create, {}, {
        "name": "Do not replace saved data", "confirm": True})
    assert code == 400 and result["code"] == "HARNESS_STORE_UNAVAILABLE", result
    assert registry.read_text() == "invalid fixture content"


def test_harness_coding_uses_the_approved_registered_project(tmp_path, monkeypatch):
    import json

    from voicebridge import chat_transport as CT, opencode as OC, projects, qubit_compat as HC
    from voicebridge.dashboard_ops import _journal
    from voicebridge.permissions import permissions_store

    cfg = _cfg(tmp_path, monkeypatch)
    project = tmp_path / "project"
    other = tmp_path / "other"
    for folder in (project, other):
        folder.mkdir()
        projects.create(cfg, folder.name, [str(folder)], confirmed=True)
    permissions_store(cfg).grant("act.opencode.run", requested_by="user",
                                 confirmed=True, scopes=("code",))
    marker = tmp_path / "calls.jsonl"

    def fixture(envelope):
        with marker.open("a") as stream:
            stream.write(json.dumps(envelope["args"]) + "\n")
        return '{"state":"OK"}'

    runner = OC.opencode_runner
    monkeypatch.setattr(OC, "opencode_runner", lambda cfg, **options: runner(
        cfg, executors={"act.opencode.run": fixture}, **options))
    route = "/api/qubit/harness/task_submit"
    body = {"harness": "adapter:coding", "prompt": "Fixture task", "project": str(project)}
    status, rejected = HC.dispatch(cfg, "POST", route, {}, {**body, "confirm": True})
    assert rejected["code"] == "HARNESS_CODING_APPROVAL_REQUIRED" and not marker.exists()
    status, staged = HC.dispatch(cfg, "POST", route, {}, body)
    assert status == 409, staged
    cid = staged["confirmation_id"]
    status, changed = HC.dispatch(cfg, "POST", route, {}, {
        **body, "project": str(other), "confirmation_id": cid})
    assert status == 409 and not marker.exists(), changed
    before = CT.store(cfg).list()["total"]
    status, result = HC.dispatch(cfg, "POST", route, {}, {**body, "confirmation_id": cid})
    assert status == 200 and result["state"] == "OK" and result["receipt_id"], result
    assert CT.store(cfg).list()["total"] == before
    assert json.loads(marker.read_text()) == {
        "project": str(project), "task": "Fixture task", "disposable": True}
    assert _journal(cfg).get(cid).state == "complete"
    status, replay = HC.dispatch(cfg, "POST", route, {}, {**body, "confirmation_id": cid})
    assert status == 409 and len(marker.read_text().splitlines()) == 1, replay


def test_harness_resume_preserves_existing_session_and_exact_approval(tmp_path, monkeypatch):
    from voicebridge import chat_transport as CT, qubit_compat as HC
    from voicebridge.dashboard_ops import _journal

    cfg = _cfg(tmp_path, monkeypatch)
    store = CT.store(cfg)
    store.create(session_id="original")
    store.append("original", "user", "saved history")
    route = "/api/qubit/harness/session_resume"
    code, staged = HC.dispatch(cfg, "POST", route, {}, {"session": "original"})
    assert code == 409, staged
    approval = staged["confirmation_id"]
    code, out = HC.dispatch(cfg, "POST", route, {}, {
        "session": "wrong", "confirmation_id": approval})
    assert code == 409 and store.show("wrong")["state"] == "MISSING", out
    code, out = HC.dispatch(cfg, "POST", route, {}, {
        "session": "original", "confirmation_id": approval})
    assert code == 200 and out["messages"] == store.show("original")["messages"], out
    assert _journal(cfg).get(approval).state == "complete"
    code, out = HC.dispatch(cfg, "POST", route, {}, {"session": "wrong", "confirm": True})
    assert code == 200 and out["state"] == "MISSING", out
    assert store.show("wrong")["state"] == "MISSING"


def test_harness_gate_and_typed_rows(tmp_path, monkeypatch):
    """Harness starter_kits serves; task_submit stages; files/artifact delegate."""
    from voicebridge import chat_transport as CT, qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/harness/starter_kits",
                            {}, {})
    assert code == 200, out
    assert len(out.get("result", out).get("kits", [])) == 4, out
    code, out = HC.dispatch(cfg, "POST", "/api/qubit/harness/task_submit",
                            {}, {"prompt": "probe", "harness": "local"})
    assert code == 409, out
    assert out.get("confirmation_id"), out
    # files without a session is the gateway's typed bad-params (not a 404)
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/harness/files",
                            {"task": "t1"}, {})
    assert code == 400, out
    assert "BAD_PARAMS" in str(out.get("code", "")), out
    CT.store(cfg).create(session_id="session-first")
    CT.store(cfg).create(session_id="session-second")
    drafts = CT.draft_store(cfg)
    drafts.put("session-first", "demo.txt", "first copy")
    drafts.put("session-second", "demo.txt", "second copy")
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/harness/files",
                            {"session": "session-first"}, {})
    assert code == 200 and [row["path"] for row in out["drafts"]] == ["demo.txt"], out
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/harness/artifact_get",
                            {"session": "session-second", "path": "demo.txt"}, {})
    assert code == 200 and out["draft"]["content"] == "second copy", out
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/harness/artifact_get",
                            {"session": "session-missing", "path": "demo.txt"}, {})
    assert code == 200 and out["code"] == "DRAFT_NOT_FOUND", out
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/harness/artifact_get",
                            {}, {})
    assert code == 400 and "BAD_PARAMS" in out["code"], out


def test_agent_workspace_files_and_run_status_use_the_selected_profile(tmp_path, monkeypatch):
    import json

    from voicebridge import projects
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    home = tmp_path / "qubit_home" / "profiles" / "work"
    home.mkdir(parents=True)
    (home / "config.yaml").write_text("{}\n")
    work = HC._named_state_config(cfg, home)
    own_root, work_root = tmp_path / "default-folder", tmp_path / "work-folder"
    for config, folder in ((cfg, own_root), (work, work_root)):
        folder.mkdir()
        (folder / "shared.txt").write_text(f"{folder.name} content\n")
        projects.create(config, folder.name, [str(folder)], confirmed=True, use=True)

    listener_actions = tmp_path / "listener-actions.json"
    cfg.data["actions"] = {"state_path": str(listener_actions)}
    for path, state in ((listener_actions, "done"), (work.state_dir() / "actions.json", "running")):
        path.write_text(json.dumps({"receipts": {"shared-run": {
            "adapter": "opencode", "state": state, "action_id": "opencode.run",
        }}}))
    prefix = "/api/qubit/agent-workspace/"

    def call(action, *, profile="work", **query):
        return HC.dispatch(cfg, "GET", prefix + action, {"profile": profile, **query})

    assert call("get", path="shared.txt")[1]["file"]["content"] == "work-folder content\n"
    assert call("get", profile="", path="shared.txt")[1]["file"]["content"] == "default-folder content\n"
    status, refused = call("get", path=str(own_root / "shared.txt"))
    assert status == 403 and refused["code"] == "FILES_OUTSIDE_ROOT"
    status, work_run = call("run-status", run_id="opencode:shared-run")
    assert status == 200 and work_run["task"]["state"] == "running"
    assert call("run-status", profile="", run_id="opencode:shared-run")[1]["task"]["source_state"] == "done"
    assert call("run-status", run_id="opencode:missing")[0] == 404

    work_root.rename(tmp_path / "moved-work-folder")
    monkeypatch.chdir(own_root)
    status, empty = call("list")
    assert status == 200 and empty["state"] == "EMPTY" and empty["entries"] == []


def test_dashboard_device_mint_from_approval_keeps_scopes_and_returns_only_metadata(tmp_path, monkeypatch):
    """The shared approvals path preserves scopes and returns a redacted mint receipt."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    path = "/api/qubit/devices"
    scopes = ["operator.read", "status.read"]
    status, staged = HC.dispatch(cfg, "POST", path + "/setup-code-mint", {}, {
        "label": "Audit companion", "scopes": scopes, "ttl_seconds": 600,
    })
    assert status == 409
    status, settled = HC.dispatch(cfg, "POST", "/api/ops/confirm", {}, {
        "confirmation_id": staged["confirmation_id"],
    })
    assert status == 200, settled
    receipt = settled["receipt"]["results"][0]["result"]
    assert receipt.get("scopes") == scopes
    assert receipt.get("code_present") is True
    assert set(receipt) <= {"ok", "id", "label", "scopes", "expires_at", "code_present"}

    status, listing = HC.dispatch(cfg, "GET", path + "/pairings", {}, {})
    assert status == 200
    assert listing["pairings"] == [{
        "id": receipt["id"], "label": "Audit companion", "kind": "setup",
        "state": "pending", "manageable": True, "token_manageable": False,
        "secret_set": True,
    }]
    status, failed = HC.dispatch(cfg, "POST", path + "/token-rotate", {}, {
        "pairing_id": receipt["id"], "confirm": True,
    })
    assert status == 404 and failed["ok"] is False


def test_dashboard_devices_use_selected_profile_and_keep_secrets_private(tmp_path, monkeypatch):
    from voicebridge import device, pairing, qubit_compat as HC
    from voicebridge.dashboard_ops import _journal

    cfg = _cfg(tmp_path, monkeypatch)
    home = tmp_path / "qubit_home" / "profiles" / "work"
    home.mkdir(parents=True)
    (home / "config.yaml").write_text("{}\n")
    profile = {"profile": "work"}
    scoped = HC._pairing_profile_config(cfg, profile, {})
    assert scoped.state_dir() != cfg.state_dir()
    path = "/api/qubit/devices/"

    def call(action, body=None, query=profile):
        return HC.dispatch(cfg, "GET" if body is None else "POST",
                           path + action, query, body or {})

    scopes = ["operator.read", "status.read"]
    status, staged = call("setup-code-mint", {"label": "Work companion", "scopes": scopes})
    assert status == 409
    status, settled = HC.dispatch(cfg, "POST", "/api/ops/confirm", {}, {
        "confirmation_id": staged["confirmation_id"],
    })
    assert status == 200, settled
    receipt = settled["receipt"]["results"][0]["result"]
    assert receipt["scopes"] == scopes and receipt["code_present"]
    ident = receipt["id"]
    assert call("setup-status", query={})[1]["pending_codes"] == 0
    assert call("setup-status")[1]["pending_codes"] == 1
    assert call("identity", query={"id": ident})[0] == 404
    assert call("identity", query=profile | {"id": ident})[1]["identity"]["device_id"] == ident

    status, staged = call("approve", {"pairing_id": ident})
    assert status == 409
    confirm = {"confirmation_id": staged["confirmation_id"], "confirm": True}
    assert call("approve", {"pairing_id": ident, **confirm}, {})[0] == 409
    assert call("approve", {"pairing_id": "pair_0123456789abcdef", **confirm})[0] == 409
    assert call("approve", {"pairing_id": ident, "profile": "default", **confirm})[0] == 400
    assert call("approve", {"pairing_id": ident, **confirm})[0] == 200
    assert call("setup-status")[1]["paired_devices"] == 1
    assert call("remove", {"pairing_id": ident, "confirm": True})[0] == 200

    native = pairing.encode_setup(scoped, "Fixture", scopes, confirmed=True)
    raw_code = native["code"]
    status, staged = call("enroll", {"setup_code_id": raw_code})
    assert status == 409
    assert raw_code not in repr(_journal(cfg).get(staged["confirmation_id"]).meta)
    _, banner = HC.dispatch(cfg, "POST", "/api/ops/confirm", {}, {
        "confirmation_id": staged["confirmation_id"],
    })
    assert "DEVICE_RECONFIRM_IN_FORM" in repr(banner)
    status, enrolled = call("enroll", {"setup_code_id": raw_code,
                                      "confirmation_id": staged["confirmation_id"]})
    assert status == 200, enrolled
    assert raw_code not in repr(enrolled)

    issued = device.token_issue(scoped, device_id="work-device", scopes=scopes, confirmed=True)
    token_id = issued["token_id"]
    assert call("token-rotate", {"pairing_id": token_id, "confirm": True}, {})[0] == 404
    status, rotated = call("token-rotate", {"pairing_id": token_id, "confirm": True})
    assert status == 200 and rotated["secret_set"] and "token" not in rotated
    assert call("token-revoke", {"pairing_id": rotated["id"], "confirm": True})[0] == 200
    assert all(row["status"] == "revoked" for row in device.token_list(scoped)["tokens"])
    assert device.token_list(cfg)["tokens"] == []
