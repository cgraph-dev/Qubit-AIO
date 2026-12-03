import threading

import pytest

from qubit_cli import plugins_loader


@pytest.mark.parametrize("declares_tool", [False, True])
def test_dashboard_only_plugin_needs_no_agent_entry_point(tmp_path, declares_tool):
    from qubit_cli.plugins import PluginManager
    from qubit_cli.plugins_manifest import PluginManifest

    dashboard = tmp_path / "plugins" / "dashboard-fixture" / "dashboard"
    dashboard.mkdir(parents=True)
    (dashboard / "manifest.json").write_text('{"name": "dashboard-fixture"}', encoding="utf-8")
    manager = PluginManager(scope_key=str(tmp_path))
    manifest = PluginManifest(
        name="dashboard-fixture", source="user", path=str(dashboard.parent),
        provides_tools=["missing_tool"] if declares_tool else [],
    )
    manager._load_plugin(manifest)

    loaded = manager._plugins[manifest.name]
    assert loaded.module is None
    assert loaded.tools_registered == []
    if declares_tool:
        assert not loaded.enabled and "No __init__.py" in loaded.error
    else:
        assert loaded.enabled and loaded.error is None


def test_nested_plugin_load_runs_inline_on_deadline_worker(monkeypatch):
    monkeypatch.setattr(plugins_loader, "_resolve_plugin_load_timeout", lambda: 0.3)
    abandoned = []

    class Context:
        def __init__(self, name):
            self.name = name

        def _abandon_load(self):
            abandoned.append(self.name)

    observed_threads = []
    release = threading.Event()

    def outer_load():
        observed_threads.append(threading.current_thread())
        plugins_loader.run_with_load_deadline(
            "done", Context("done"), lambda: observed_threads.append(threading.current_thread()),
        )
        plugins_loader.run_with_load_deadline("hung", Context("hung"), release.wait)

    with pytest.raises(plugins_loader.PluginLoadTimeout):
        plugins_loader.run_with_load_deadline("outer", Context("outer"), outer_load)
    release.set()

    assert len(observed_threads) == 2
    assert observed_threads[0] is observed_threads[1]
    # The outer timeout abandons only contexts still loading, not a nested load that already finished.
    assert abandoned == ["outer", "hung"]
