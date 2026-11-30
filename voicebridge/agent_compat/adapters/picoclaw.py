"""PicoClaw workspace skills and MCP configuration conventions."""

import json
import os
from pathlib import Path

from ..framework import ForeignAdapter


ADAPTER = ForeignAdapter(
    name="picoclaw",
    skill_roots=("~/.picoclaw/workspace/skills",),
    mcp_config_paths=("~/.picoclaw/config.json",),
    mcp_config_keys=("tools.mcp.servers",),
    mcp_enabled_key="tools.mcp.enabled",
    mcp_require_enabled=True,
    mcp_discovery_key="tools.mcp.discovery.enabled",
)


def config_override() -> str | None:
    return os.environ.get("PICOCLAW_CONFIG") or None


def skill_root() -> Path:
    """Resolve the configured workspace's skill directory for preview."""
    workspace = os.environ.get("PICOCLAW_AGENTS_DEFAULTS_WORKSPACE")
    if not workspace:
        path = Path(config_override() or ADAPTER.mcp_config_paths[0]).expanduser()
        try:
            config = json.loads(path.read_text(encoding="utf-8-sig"))
            workspace = config["agents"]["defaults"]["workspace"]
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            workspace = None
    if isinstance(workspace, str) and workspace:
        return Path(workspace).expanduser() / "skills"
    home = Path(os.environ.get("PICOCLAW_HOME") or "~/.picoclaw").expanduser()
    return home / "workspace" / "skills"
