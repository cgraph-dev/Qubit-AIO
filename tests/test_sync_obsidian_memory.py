from scripts.sync_obsidian_memory import ROOT, mirror


def test_vault_sync_preserves_collisions_and_handles_conflicts(tmp_path):
    vault = tmp_path / "AI_Brain"
    state = tmp_path / "ledger.json"
    for folder in ["Daily", "Business", "archive", "scripts", ".pytest_cache"]:
        path = vault / folder
        path.mkdir(parents=True)
        (path / "index.md").write_text(folder)
    remote = {ROOT + "index.md": "Daily"}
    calls = []

    def write(uri, text, mode):
        calls.append(mode)
        remote[uri] = text

    def sync(apply=True):
        return mirror(vault, state, remote.get, write, apply)

    assert sync(False) == {"create": 1, "current": 1}
    assert not calls and not state.exists()
    assert sync() == {"create": 1, "current": 1}
    assert set(remote.values()) == {"Daily", "Business"}
    assert sync() == {"current": 2}
    (vault / "Daily/index.md").write_text("new")
    assert sync()["update"] == 1
    assert remote[ROOT + "index.md"] == "new"
    remote[ROOT + "index.md"] = "remote edit"
    assert sync()["conflicts"] == 1
    assert remote[ROOT + "index.md"] == "remote edit"
    (vault / "Daily/index.md").unlink()
    assert sync() == {"current": 1}
    assert calls == ["create", "replace"]


def test_vault_sync_allows_only_known_link_migration(tmp_path):
    (tmp_path / "one.md").write_text("[[20_Areas/AI_Brain/test]]")
    (tmp_path / "two.md").write_text("new")
    remote = {ROOT + "one.md": "[[test]]", ROOT + "two.md": "other"}
    assert mirror(tmp_path, tmp_path / "state", remote.get, None) == {
        "update": 1, "conflicts": 1
    }
