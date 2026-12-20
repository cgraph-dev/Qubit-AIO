import contextvars

import pytest

from agent import prompt_builder as pb


@pytest.fixture(autouse=True)
def clean_context(monkeypatch):
    monkeypatch.setattr(pb, "_config_readonly", lambda *args: {})
    pb.drain_truncation_warnings()
    yield
    pb.drain_truncation_warnings()


@pytest.mark.parametrize("limit", [1, 4, 120, 512, 2048])
def test_marker_and_headings_fit_limit(limit):
    content = ("# " + "x" * 400 + "\n") * 20
    assert len(pb._truncate_content(content, "test.md", max_chars=limit)) <= limit


def test_nested_project_preserves_root_and_local_rules(tmp_path):
    (tmp_path / ".git").mkdir()
    child = tmp_path / "sub"
    child.mkdir()
    (tmp_path / "AGENTS.md").write_text("ROOT RULE\n" + "a" * 20000)
    (child / "AGENTS.md").write_text("LOCAL RULE")
    body = pb._load_agents_md(child, 8192)
    assert "ROOT RULE" in body and "LOCAL RULE" in body
    assert len(body) <= int(8192 * 4 * .06)


def test_parent_warning_survives_child_drain():
    pb._truncate_content("x" * 200, "parent.md", max_chars=100)
    ctx = contextvars.copy_context()
    ctx.run(pb._truncate_content, "x" * 200, "child.md", max_chars=100)
    ctx.run(pb.drain_truncation_warnings)
    messages = pb.drain_truncation_warnings()
    assert len(messages) == 1 and "parent.md" in messages[0]


def test_middle_scope_survives_two_large_guides(tmp_path):
    (tmp_path / ".git").mkdir()
    child = tmp_path / "pkg" / "src"
    child.mkdir(parents=True)
    for folder, rule in [(tmp_path, "ROOT"), (child.parent, "PACKAGE"), (child, "MODULE")]:
        (folder / "AGENTS.md").write_text(rule + "\n" + "x" * 8000)
    prompt = pb._load_agents_md(child, 4096)
    assert prompt.index("ROOT") < prompt.index("PACKAGE") < prompt.index("MODULE")
    assert len(prompt) <= int(4096 * 4 * .06)
