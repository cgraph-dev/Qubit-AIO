"""Voice-commandability coverage is measured from live Qubit capabilities.

The parity-inventory/voice-coverage generators used to probe every Qubit
catalog op with a heuristic phrase derived from its id (``qubit bot goal set``)
while the production registry declares different spoken aliases (``qubit, set
bot goal ...``).  That produced 40 false ``unresolved`` rows even though each
op had a real registry entry or audited guard.  These tests pin:

* every Qubit-side catalog row carries a canonical production utterance and
  resolves to a bound backend (``real``) or an audited refusal/guidance
  (``guard``), never ``unresolved``;
* the coverage generator works in a fresh worktree where the gitignored
  ``docs/generated/parity_inventory.json`` is absent by rendering the local
  Qubit control catalog in memory;
* an explicit ``--inventory`` path is still required to exist (no silent
  fallback over an operator typo);
* ``--check`` with neither the default inventory nor a stored artifact present
  validates the in-memory render without writing the repository.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

SCRIPTS = REPO_ROOT / "scripts"


def _load_coverage():
    name = "voice_inventory_coverage_voice_oracle"
    spec = importlib.util.spec_from_file_location(
        name, SCRIPTS / "voice_inventory_coverage.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_qubit_control_voice_intents_resolve_to_real_or_guard():
    from scripts import parity_inventory as pi

    coverage = _load_coverage()
    rows = [row for row in pi.build_controls() if row.get("side") == "qubit"]
    assert rows, "Qubit control catalog produced no rows"

    from voicebridge import voice_commands as VC

    by_id = {row["id"]: row for row in rows}
    # Formerly false-unresolved rows spanning Tier-1, Tier-2 guard, and
    # canonical voice_guard mappings.
    expected = {
        "op bot_goal_set": "bot_goal_set",
        "op browser_open": "browser_open",
        "op kanban_role_grant": "kanban_role_grant_voice",
        "op sync_accept": "guard_sync_accept",
        "op brain_onboard_apply": "guard_brain_onboard_apply",
        "op msg_send": "msg_send",
    }
    for row_id, entry_id in expected.items():
        row = by_id[row_id]
        resolution, got, _kind = coverage._classify(
            VC, row["voice_intent"])
        assert resolution in ("real", "guard"), (row_id, resolution, got)
        assert got == entry_id, (row_id, got, entry_id)

    unresolved = []
    seen_intents = {}
    for row in rows:
        intent = row["voice_intent"]
        if intent not in seen_intents:
            seen_intents[intent] = coverage._classify(VC, intent)
        resolution, entry_id, kind = seen_intents[intent]
        if resolution == "unresolved":
            unresolved.append((row["id"], intent, entry_id, kind))
    assert unresolved == [], (
        f"Qubit catalog controls have no resolvable voice surface: {unresolved[:10]}"
    )


def test_missing_default_inventory_falls_back_to_live_qubit_controls(
        tmp_path, monkeypatch):
    coverage = _load_coverage()

    fallback = coverage._fallback_inventory()
    assert fallback["rows"], "fallback inventory is empty"
    assert all(row.get("side") == "qubit" for row in fallback["rows"])

    # Production default path is absent in this fresh worktree; simulate the
    # repo root pointing at an empty directory so main() must take the fallback.
    first_row = fallback["rows"][0]
    monkeypatch.setattr(coverage, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(
        coverage, "_fallback_inventory",
        lambda: {"schema": fallback["schema"], "rows": [first_row]})
    rc = coverage.main(["--check"])
    assert rc == 0
    assert not (tmp_path / "docs" / "generated" / "parity_inventory.json").exists()
    assert not (tmp_path / "docs" / "generated" / "voice_coverage.json").exists()


def test_coverage_resolution_ignores_host_l1_5_config(monkeypatch):
    from voicebridge import voice_commands as VC

    coverage = _load_coverage()
    seen = {"called": False}

    def _boom():
        seen["called"] = True
        raise AssertionError("host L1.5 config must not be read by coverage")

    from voicebridge.router import l1_5
    monkeypatch.setattr(l1_5, "_load_cfg", _boom)
    l1_5.reset_for_tests()
    resolution, entry_id, kind = coverage._classify(VC, "qubit, xyzzy")
    assert resolution == "unresolved", (resolution, entry_id, kind)
    assert entry_id is None
    assert seen["called"] is False


def test_explicit_missing_inventory_is_an_error(tmp_path):
    coverage = _load_coverage()
    missing = tmp_path / "does-not-exist.json"
    rc = coverage.main(["--inventory", str(missing), "--check"])
    assert rc == 1
