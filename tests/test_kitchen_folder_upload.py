import base64

import pytest

from voicebridge import kitchen


def _entry(path, data=b"fixture"):
    return {"path": path, "content": base64.b64encode(data).decode("ascii")}


def test_folder_upload_preserves_nested_files_and_cleans_up(tmp_path, monkeypatch):
    staging = tmp_path / "staging"
    monkeypatch.setattr(kitchen, "CLONE_ROOT", staging)
    monkeypatch.setattr(kitchen, "_capabilities", lambda: {"ok": True, "available": []})
    files = [_entry("README.md"), _entry("nested/pyproject.toml", b"[project]\n")]

    status, result = kitchen.handle(b={"mode": "folder", "source": "fixture", "files": files})

    assert status == 200 and result["ok"]
    assert result["root"] == ""
    stage = result["stage1_decompose"]
    assert stage["inventory"]["file_count"] == 2
    assert stage["inventory"]["total_bytes"] == 17
    assert {row["path"] for row in stage["entry_points"]} == {"README.md", "nested/pyproject.toml"}
    assert not list(staging.iterdir())


@pytest.mark.parametrize("files", [
    [_entry("safe.txt"), _entry("safe.txt")],
    [_entry("safe.txt"), _entry("../outside.txt")],
    [_entry("safe.txt"), _entry("NUL.txt")],
    [_entry("safe.txt"), _entry(".. /outside.txt")],
    [_entry("safe.txt"), {"path": "invalid.txt", "content": "not-base64"}],
])
def test_invalid_folder_cleans_up_staged_files(tmp_path, monkeypatch, files):
    staging = tmp_path / "staging"
    monkeypatch.setattr(kitchen, "CLONE_ROOT", staging)

    status, result = kitchen.handle(b={"mode": "folder", "source": "fixture", "files": files})

    assert status == 400
    assert result["code"] == "KITCHEN_BAD_FOLDER"
    assert not list(staging.iterdir())


def test_javascript_analysis_uses_extensions_outside_the_displayed_inventory(tmp_path, monkeypatch):
    staging = tmp_path / "staging"
    monkeypatch.setattr(kitchen, "CLONE_ROOT", staging)
    monkeypatch.setattr(kitchen, "_capabilities", lambda: {"ok": True})
    analyzed = []

    def analyze(root):
        analyzed.append((root / "index.js").read_bytes())
        return {"ok": True}

    monkeypatch.setattr(kitchen, "_rea_analyze_js", analyze)
    javascript = b"export const greeting = 'hello';"
    files = [_entry("index.js", javascript)]
    for index in range(16):
        files.extend([_entry(f"a.fixture{index}"), _entry(f"b.fixture{index}")])

    status, result = kitchen.handle(b={"mode": "folder", "source": "fixture", "files": files})

    assert status == 200 and result["stage2_map_capabilities"]["rea_javascript"]["ok"]
    assert analyzed == [javascript]
    extensions = result["stage1_decompose"]["inventory"]["by_extension"]
    assert len(extensions) == 15
    assert all(row["ext"] != ".js" for row in extensions)
    assert not list(staging.iterdir())
