"""Local Viking context engine: layout, confinement, tiers, commit, find.

Proves the Qubit-owned context store (``voicebridge/context_store.py``):
everything runs locally under ``<state_dir>/context`` (Qubit state home),
seed copies never touch live originals, traversal is refused, tier files
render, session commit appends and reads back, find returns seeded content,
and the ``/api/qubit/viking/*`` bridge rows stage-then-execute through the
one broker path (unknown actions stay typed 404s).

Hermetic: temp XDG/QUBIT_HOME only; no live service, network, or hardware.
"""
from __future__ import annotations

import sys
from pathlib import Path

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


def test_layout_groups_and_tier_files_render(tmp_path, monkeypatch):
    """ensure() creates the four groups with L0/L1 tier files."""
    from voicebridge import context_store as CS

    cfg = _cfg(tmp_path, monkeypatch)
    out = CS.ensure(cfg)
    assert out.get("state") == "OK", out
    assert out.get("groups") == ["user", "agent", "resources", "skills"], out
    base = Path(cfg.state_dir()) / "context"
    for group in ("user", "agent", "resources", "skills"):
        assert (base / group).is_dir()
        tiers = CS.tier_files(cfg, group)
        assert tiers["abstract"].strip(), tiers
        assert tiers["overview"].strip(), tiers
        assert tiers["levels"] == ["L0", "L1", "L2"], tiers


def test_confinement_traversal_refused(tmp_path, monkeypatch):
    """Reads/writes outside the context root are typed refusals."""
    from voicebridge import context_store as CS

    cfg = _cfg(tmp_path, monkeypatch)
    CS.ensure(cfg)
    for bad in ("../voice.yaml", "../../etc/passwd", "/abs/path.md",
                "user/../../x", "bogus/file.md"):
        with pytest.raises(CS.ContextError) as exc:
            CS.read_file(cfg, bad)
        assert exc.value.code in ("VIKING_BAD_PATH", "VIKING_NOT_FOUND"), bad
    # resource-add takes a *name*, not a path: traversal tokens are slugged
    # away and the write still lands confined under resources/.
    out = CS.add_resource(cfg, "../../evil", content="x", confirmed=True)
    assert out["path"] == "resources/evil.md", out
    assert (Path(cfg.state_dir()) / "context" / out["path"]).is_file()


def test_seed_copies_never_move_originals(tmp_path, monkeypatch):
    """Seed copies USER.md/MEMORY.md; the live originals stay byte-identical."""
    from voicebridge import context_store as CS

    cfg = _cfg(tmp_path, monkeypatch)
    mem = Path(cfg.state_dir()) / "memories"
    mem.mkdir(parents=True, exist_ok=True)
    (mem / "USER.md").write_text("# seed user\n", encoding="utf-8")
    (mem / "MEMORY.md").write_text("# seed memory\n", encoding="utf-8")
    before = {(mem / n).read_bytes() for n in ("USER.md", "MEMORY.md")}
    out = CS.ensure(cfg)
    assert "USER.md" in out["seeded"]["copied"], out
    assert "MEMORY.md" in out["seeded"]["copied"], out
    after = {(mem / n).read_bytes() for n in ("USER.md", "MEMORY.md")}
    assert before == after
    base = Path(cfg.state_dir()) / "context" / "user"
    assert (base / "USER.md").read_text() == "# seed user\n"
    # second ensure never overwrites user content
    (base / "USER.md").write_text("# edited\n", encoding="utf-8")
    CS.ensure(cfg)
    assert (base / "USER.md").read_text() == "# edited\n"


def test_add_memory_then_read_back_then_find(tmp_path, monkeypatch):
    """add-memory appends; read-back shows it; find returns the seeded term."""
    from voicebridge import context_store as CS

    cfg = _cfg(tmp_path, monkeypatch)
    CS.ensure(cfg)
    with pytest.raises(CS.ContextError) as exc:
        CS.add_memory(cfg, "unconfirmed note")
    assert exc.value.code == "VIKING_CONFIRM_REQUIRED"
    out = CS.add_memory(cfg, "qubit-seed-term-9u remembers the harbor",
                        confirmed=True)
    assert out.get("state") == "OK", out
    assert out.get("viking_uri") == "viking://user/memories.md", out
    back = CS.read_file(cfg, "user/memories.md", mode="source")
    assert "qubit-seed-term-9u" in back["content"], back
    found = CS.search(cfg, "qubit-seed-term-9u")
    assert found.get("count", 0) >= 1, found
    assert any(h["id"] == "user/memories.md"
               for h in found["hits"]), found


def test_commit_appends_and_reads_back(tmp_path, monkeypatch):
    """commit_session appends the transcript slice + note; both read back."""
    from voicebridge import context_store as CS

    cfg = _cfg(tmp_path, monkeypatch)
    CS.ensure(cfg)
    transcript = [{"role": "user", "content": "hello qubit"},
                  {"role": "assistant", "content": "hello back"}]
    with pytest.raises(CS.ContextError) as exc:
        CS.commit_session(cfg, "probe-session-9u", transcript)
    assert exc.value.code == "VIKING_CONFIRM_REQUIRED"
    out = CS.commit_session(cfg, "probe-session-9u", transcript,
                            note="probe experience note", confirmed=True)
    assert out.get("state") == "OK", out
    assert out.get("turns") == 2, out
    body = CS.read_file(cfg, "agent/sessions/probe-session-9u.md",
                        mode="source")["content"]
    assert "hello qubit" in body and "hello back" in body, body
    exp = CS.read_file(cfg, "agent/experience.md",
                       mode="source")["content"]
    assert "probe experience note" in exp, exp


def test_resource_add_confined_and_preview_source(tmp_path, monkeypatch):
    """resource-add writes under resources/; preview truncates, source is full."""
    from voicebridge import context_store as CS

    cfg = _cfg(tmp_path, monkeypatch)
    CS.ensure(cfg)
    out = CS.add_resource(cfg, "viking://probe-doc", title="Probe Doc",
                          notes="n", content="A" * 6000, confirmed=True)
    assert out.get("state") == "OK", out
    assert out["path"] == "resources/Probe-Doc.md", out
    preview = CS.read_file(cfg, out["path"])
    assert preview["truncated"] is True, preview
    source = CS.read_file(cfg, out["path"], mode="source")
    assert source["truncated"] is False and len(source["content"]) > 6000


def test_context_tree_and_related_skip_entries_outside_the_store(tmp_path, monkeypatch):
    from voicebridge import context_store as CS

    cfg = _cfg(tmp_path, monkeypatch)
    CS.ensure(cfg)
    folder = CS.group_dir(cfg, "resources")
    (folder / "current.md").write_text("orchard note")
    (folder / "sibling.md").write_text("orchard sibling")
    outside = tmp_path / "outside.md"
    outside.write_text("orchard outside")
    (folder / "linked.md").symlink_to(outside)

    nodes = next(group["nodes"] for group in CS.tree(cfg)["groups"] if group["key"] == "resources")
    assert all(row["path"] != "resources/linked.md" for row in nodes)
    hits = CS.search(cfg, "orchard")["hits"]
    assert any(hit["path"] == "resources/sibling.md" for hit in hits)
    assert all("outside" not in hit.get("snippet", "") for hit in hits)
    related = CS.related(cfg, "resources/current.md")["items"]
    assert any(row["path"] == "resources/sibling.md" for row in related)
    assert all(row["path"] != "resources/linked.md" for row in related)


def test_context_search_finds_a_path_without_a_content_match(tmp_path, monkeypatch):
    from voicebridge import context_store as CS

    cfg = _cfg(tmp_path, monkeypatch)
    CS.ensure(cfg)
    (CS.group_dir(cfg, "resources") / "Calendar-Archive.md").write_text("Saved reference")

    hits = CS.search(cfg, "calendar-archive")["hits"]
    assert [row["path"] for row in hits] == ["resources/Calendar-Archive.md"]


def test_context_search_reads_matching_session_history(tmp_path, monkeypatch):
    from voicebridge import chat_transport, context_store as CS

    cfg = _cfg(tmp_path, monkeypatch)
    session = chat_transport.store(cfg)
    session.ensure("retrieval-fixture")
    session.append("retrieval-fixture", "user", "The porcelain lighthouse is blue.")

    hits = CS.search(cfg, "porcelain lighthouse")["hits"]
    assert [row["id"] for row in hits] == ["session:retrieval-fixture"]
    assert hits[0]["source"] == "session-fts"
    assert "porcelain lighthouse is blue" in hits[0]["snippet"]


def test_viking_bridge_reads_execute(tmp_path, monkeypatch):
    """GET viking/status + context-tree execute through the bridge."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/viking/status", {}, {})
    assert code == 200, out
    assert out.get("connection") == "local", out
    code, out = HC.dispatch(cfg, "GET",
                            "/api/qubit/viking/context-tree", {}, {})
    assert code == 200, out
    inner = out.get("result", out)
    assert "groups" in inner, out


def test_viking_bridge_staged_then_executes(tmp_path, monkeypatch):
    """POST viking/memory-add stages 409, then executes once with confirm."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    body = {"text": "bridge-probe-memory-9u"}
    code, staged = HC.dispatch(cfg, "POST", "/api/qubit/viking/memory-add",
                               {}, dict(body))
    assert code == 409, staged
    assert staged.get("code") == "CONFIRM_REQUIRED", staged
    assert staged.get("confirmation_id"), staged
    code, out = HC.dispatch(cfg, "POST", "/api/qubit/viking/memory-add",
                            {}, {**body, "confirm": True})
    assert code == 200, out
    inner = out.get("result", out)
    assert inner.get("state") == "OK", out
    assert inner.get("path") == "user/memories.md", out


@pytest.mark.parametrize(("action", "intent", "different", "path", "expected"), [
    ("resource-add", {"uri": "https://example.test/original", "title": "Original"},
     {"uri": "https://example.test/different"}, "resources/Original.md", "https://example.test/original"),
    ("memory-add", {"text": "original note"}, {"text": "different note"},
     "user/memories.md", "original note"),
])
def test_viking_approval_preserves_exact_upload(tmp_path, monkeypatch, action, intent, different, path, expected):
    from voicebridge import context_store as CS, qubit_compat as HC
    from voicebridge.dashboard_ops import _journal

    cfg = _cfg(tmp_path, monkeypatch)
    endpoint = f"/api/qubit/viking/{action}"
    status, staged = HC.dispatch(cfg, "POST", endpoint, {}, intent)
    assert status == 409
    approval = staged["confirmation_id"]
    status, _ = HC.dispatch(cfg, "POST", endpoint, {}, {
        **intent, **different, "confirmation_id": approval,
    })
    assert status == 409
    assert not (CS.root(cfg) / path).exists()
    status, _ = HC.dispatch(cfg, "POST", "/api/ops/confirm", {}, {
        "confirmation_id": approval, "args": different,
    })
    assert status == 200
    assert _journal(cfg).get(approval).state == "complete"
    assert CS.read_file(cfg, path, mode="source")["content"].count(expected) == 1
    assert HC.dispatch(cfg, "POST", endpoint, {}, {
        **intent, "confirmation_id": approval,
    })[0] == 409
    assert CS.read_file(cfg, path, mode="source")["content"].count(expected) == 1


def test_viking_unknown_action_is_typed_404(tmp_path, monkeypatch):
    """Unknown viking actions (and wrong methods) never execute."""
    from voicebridge import qubit_compat as HC

    cfg = _cfg(tmp_path, monkeypatch)
    code, out = HC.dispatch(cfg, "GET", "/api/qubit/viking/bogus", {}, {})
    assert code == 404, out
    assert out.get("code") == "FAMILY_UNKNOWN_ACTION", out
    code, out = HC.dispatch(cfg, "POST", "/api/qubit/viking/status", {}, {})
    assert code == 404, out


def test_bot_sessions_read_the_canonical_runtime_database(tmp_path, monkeypatch):
    from voicebridge import chat_transport, context_store
    from voicebridge.qubit_session_store import qubit_state_db_path

    cfg = _cfg(tmp_path, monkeypatch)
    assert qubit_state_db_path(cfg).parent != cfg.state_dir()
    store = chat_transport.store(cfg)
    store.ensure("viking-hub-conversation")
    store.rename("viking-hub-conversation", "Recorded conversation")
    store.append("viking-hub-conversation", "user", "Stored in the runtime database.")

    rows = context_store.bot_sessions(cfg)["sessions"]
    assert [(row["id"], row["title"]) for row in rows] == [
        ("viking-hub-conversation", "Recorded conversation"),
    ]
