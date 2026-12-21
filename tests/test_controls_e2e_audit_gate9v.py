"""Regression: the live-controls audit must not mutate by default.

The 2026-11-10 incident came from running `scripts/controls_e2e_audit.py`
against the operator dashboard: its profile delete controls removed
`e2e-audit-prof` and the gateway lost its `state.db` generation guard.  The
mutating audits are now gated behind `--allow-live-mutations`.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path


def _load_audit():
    path = Path(__file__).resolve().parents[1] / "scripts" / "controls_e2e_audit.py"
    spec = importlib.util.spec_from_file_location("controls_e2e_audit9v", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class _FakeHarness:
    def __init__(self):
        self.rows = []
        self.gotos = []

    def run(self, page_path, control, action, fn, **kwargs):
        self.rows.append((page_path, control, action, fn, kwargs))

    def run2(self, page_path, control, action, fn, **kwargs):
        self.run(page_path, control, action, fn, **kwargs)

    def goto(self, path):
        self.gotos.append(path)


def _assert_one_skip(module, audit, control):
    module.ALLOW_LIVE_MUTATIONS = False
    harness = _FakeHarness()
    audit(harness)
    assert harness.gotos == []
    assert len(harness.rows) == 1
    page_path, got_control, action, fn, _kwargs = harness.rows[0]
    assert got_control == control
    assert "refused" in action
    result = fn()
    assert result["disposition"] == "E2E_SKIP"
    assert "--allow-live-mutations" in result["detail"]


def test_profile_mutations_are_skipped_by_default():
    module = _load_audit()
    module.ALLOW_LIVE_MUTATIONS = False
    harness = _FakeHarness()
    module.audit_profiles(harness)
    assert harness.gotos == ["/profiles"]
    checks = {control: (fn, opts) for _, control, _, fn, opts in harness.rows}
    skip, _ = checks.pop("profiles_create_delete")
    assert skip()["disposition"] == "E2E_SKIP"
    assert set(checks) == {
        "profiles_build_navigate", "profiles_actions_menu",
        "profiles_soul_editor", "profiles_desc_editor",
    }
    assert all(opts["client_only"] for _, opts in checks.values())


def test_webhook_mutations_are_skipped_by_default():
    module = _load_audit()
    module.ALLOW_LIVE_MUTATIONS = False
    harness = _FakeHarness()
    module.audit_webhooks(harness)
    assert harness.gotos == ["/webhooks"]
    checks = {control: (fn, opts) for _, control, _, fn, opts in harness.rows}
    assert set(checks) == {
        "webhooks_dialog_cancel", "webhooks_create_delete", "webhooks_lifecycle",
    }
    assert checks["webhooks_dialog_cancel"][1]["client_only"] is True
    for control in ("webhooks_create_delete", "webhooks_lifecycle"):
        result = checks[control][0]()
        assert result["disposition"] == "E2E_SKIP"
        assert "--allow-live-mutations" in result["detail"]


def test_read_only_mode_skips_writing_controls_without_clicking():
    module = _load_audit()
    module.READ_ONLY = True
    try:
        harness = module.Harness.__new__(module.Harness)
        harness.rows = []
        harness.traffic = []
        assert module.READ_ONLY_SKIPPED_CONTROLS >= {
            "skills_toggle_roundtrip", "plugins_catalog_toggle",
            "channels_enable_stage_deny", "system_doctor",
        }
        assert harness._read_only_skip(
            "/skills", "skills_toggle_roundtrip", "flip a skill") is True
        row = harness.rows[-1]
        assert row["disposition"] == "E2E_SKIP"
        assert row["browser"] is False
        assert "not written" in row["detail"]
        assert harness._read_only_skip(
            "/skills", "skills_search", "search installed skills") is False
        assert len(harness.rows) == 1
        assert "env_toggle_advanced" not in module.READ_ONLY_SKIPPED_CONTROLS
    finally:
        module.READ_ONLY = False
