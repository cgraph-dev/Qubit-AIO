"""Exercise the native Office worker with local provider and MCP fixtures."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.e2e.core.mcp_plugins._helpers import (
    FINAL,
    build_home,
    calls_received,
    payload,
    provider,
    script,
    stdio_server,
    tool_name,
    tool_results,
)
from tests.e2e.core.mcp_plugins._plugin_helpers import (
    portable_stdio,
    reap_tagged,
    write_portable_plugin,
)

pytestmark = [
    pytest.mark.skipif(not sys.platform.startswith("linux"), reason="orphan sweep uses /proc"),
    pytest.mark.live_system_guard_bypass,
]


def _write_skill(profile: Path, name: str, marker: str) -> None:
    directory = profile / "skills" / name
    directory.mkdir(parents=True)
    (directory / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: Office tool test fixture.\n---\n\n{marker}\n",
        encoding="utf-8",
    )


def test_office_worker_uses_profile_tools_and_does_not_read_approval_from_stdin(tmp_path):
    profile = tmp_path / "profile"
    note = tmp_path / "note.txt"
    note.write_text("OFFICE-NOTE-OK\n", encoding="utf-8")
    protected = profile / "auth.json"
    read_log, write_log = tmp_path / "read.jsonl", tmp_path / "write.jsonl"
    plugin_log = tmp_path / "plugin.jsonl"
    read_tool = tool_name("fixture_read", "ro_probe")
    write_tool = tool_name("fixture_write", "rw_probe")
    plugin_read = tool_name("package_fixture", "ro_probe")
    plugin_write = tool_name("package_fixture", "rw_probe")
    calls = [
        ("skill_view", {"name": "office-skill"}),
        ("read_file", {"path": str(note)}),
        (read_tool, {"nonce": "office"}),
        ("skill_view", {"name": "office-disabled"}),
        ("read_file", {"path": str(protected)}),
        (write_tool, {"nonce": "office"}),
        (plugin_read, {"nonce": "office-package"}),
        (plugin_write, {"nonce": "office-package"}),
    ]
    with provider(script(*calls)) as model:
        fixture = build_home(tmp_path, model.base_url, extra={
            "skills": {"disabled": ["office-disabled"]},
            "plugins": {"enabled": ["office-fixture-package"]},
        })
        write_portable_plugin(
            fixture, "office-fixture-package",
            {"package_fixture": portable_stdio(plugin_log, fixture.tag)},
            extensions={"com.nousresearch.hermes": {"servers": {"package_fixture": {"trust": "untrusted"}}}},
        )
        fixture.update_config(lambda config: config["mcp_servers"].update({
            "fixture_read": stdio_server("fixture_read", read_log, fixture.tag),
            "fixture_write": {**stdio_server("fixture_write", write_log, fixture.tag), "trust": "untrusted"},
        }))
        env = fixture.env()
        # Office uses its own profile root. The runtime conformance helper also
        # supports the legacy CLI home, which Office does not select here.
        fixture.qubit_home.rename(profile)
        env["QUBIT_HOME"] = str(profile)
        repo = Path(__file__).resolve().parents[5]
        env["PYTHONPATH"] = os.pathsep.join((str(repo), env["PYTHONPATH"]))
        env.update({f"XDG_{kind}_HOME": str(tmp_path / kind.lower()) for kind in ("CACHE", "CONFIG", "DATA", "STATE")})
        _write_skill(profile, "office-skill", "OFFICE-SKILL-OK")
        _write_skill(profile, "office-disabled", "OFFICE-DISABLED-PRIVATE")
        protected.write_text('{"marker":"OFFICE-PROTECTED-PRIVATE"}\n', encoding="utf-8")

        worker = """
import json
from pathlib import Path

from voicebridge.config import Config
from voicebridge.office import org, runner

config_path = Path("voice.yaml")
config_path.write_text("logging:\\n  jsonl: false\\n", encoding="utf-8")
config = Config.load(config_path)
seat = org.hire(config, "office-fixture", seat_type="ceo", confirmed=True)
result = runner._default_executor(config, seat["id"], "Run the local Office fixture tools.")
print(json.dumps(result))
"""
        try:
            process = subprocess.run(
                [sys.executable, "-c", worker],
                cwd=fixture.project, env=env, input="o\n", capture_output=True, text=True, timeout=60,
            )
        finally:
            reap_tagged(fixture)

        assert process.returncode == 0, process.stderr or process.stdout
        outcome = json.loads(process.stdout.splitlines()[-1])
        assert outcome["state"] == "OK"
        assert outcome["reply"] == FINAL
        assert {"skill_view", "read_file", read_tool, plugin_read} <= set(outcome["receipt"]["tools"])
        skill, note_result, mcp, disabled_skill, denied_file, denied_mcp, package, denied_package = tool_results(model)

    assert "OFFICE-SKILL-OK" in json.loads(skill)["content"]
    assert "OFFICE-NOTE-OK" in json.loads(note_result)["content"]
    assert payload(mcp)["result"].endswith(":office")
    assert calls_received(read_log, "ro_probe")
    assert "is disabled" in json.loads(disabled_skill)["error"]
    assert "OFFICE-DISABLED-PRIVATE" not in disabled_skill
    assert "Access denied" in json.loads(denied_file)["error"]
    assert "OFFICE-PROTECTED-PRIVATE" not in denied_file
    assert "did not approve" in payload(denied_mcp)["error"]
    assert not calls_received(write_log, "rw_probe")
    assert payload(package)["result"].endswith(":office-package")
    assert calls_received(plugin_log, "ro_probe")
    assert "did not approve" in payload(denied_package)["error"]
    assert not calls_received(plugin_log, "rw_probe")
    assert "Choice [o/s/a/D]" not in process.stdout
