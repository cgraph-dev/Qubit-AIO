"""``qubit claw`` subcommand parser."""

from __future__ import annotations

import argparse
from typing import Callable

from qubit_cli.subcommands._shared import add_yes_flag


def build_claw_parser(subparsers, *, cmd_claw: Callable) -> None:
    """Attach the ``claw`` subcommand to ``subparsers``."""
    claw_parser = subparsers.add_parser(
        "claw", help="OpenClaw migration tools",
        description="Migrate settings, memories, skills, and API keys from OpenClaw to Qubit")
    claw_subparsers = claw_parser.add_subparsers(dest="claw_action")

    # claw migrate
    claw_migrate = claw_subparsers.add_parser(
        "migrate", help="Migrate from OpenClaw to Qubit",
        description="Import settings, memories, skills, and API keys from an OpenClaw installation. "
        "Always shows a preview before making changes.")
    add_openclaw_migrate_options(claw_migrate)

    # claw cleanup
    claw_cleanup = claw_subparsers.add_parser(
        "cleanup", aliases=["clean"], help="Archive leftover OpenClaw directories after migration",
        description="Scan for and archive leftover OpenClaw directories to prevent state fragmentation",
    )
    claw_cleanup.add_argument("--source", help="Path to a specific OpenClaw directory to clean up")
    claw_cleanup.add_argument(
        "--dry-run", action="store_true",
        help="Preview what would be archived without making changes")
    add_yes_flag(claw_cleanup, "Skip confirmation prompts")
    claw_parser.set_defaults(func=cmd_claw)


def add_openclaw_migrate_options(parser) -> None:
    """Share migration options between the two OpenClaw spellings."""
    parser.add_argument("--source", help="Path to OpenClaw directory (default: ~/.openclaw)")
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Preview only — stop after showing what would be migrated")
    parser.add_argument(
        "--preset", choices=["user-data", "full"], default="full",
        help="Migration preset (default: full). Neither preset imports secrets — "
        "pass --migrate-secrets to include API keys.")
    parser.add_argument(
        "--overwrite", action="store_true",
        help="Overwrite existing files (default: refuse to apply when the plan has conflicts)")
    parser.add_argument(
        "--migrate-secrets", action="store_true",
        help="Include allowlisted secrets (TELEGRAM_BOT_TOKEN, API keys, etc.). "
        "Required even under --preset full.")
    parser.add_argument(
        "--no-backup", action="store_true",
        help="Skip the pre-migration snapshot of the Qubit profile (by default a "
        "single restore-point archive is written to the profile backups directory "
        "before apply; restorable with 'qubit import').")
    parser.add_argument(
        "--workspace-target", help="Absolute path to copy workspace instructions into")
    parser.add_argument(
        "--skill-conflict", choices=["skip", "overwrite", "rename"], default="skip",
        help="How to handle skill name conflicts (default: skip)")
    add_yes_flag(parser, "Skip confirmation prompts")


def register_hosted_openclaw_cli(subparsers, command: str | None) -> bool:
    """Expose the bundled CLI for the reviewed importer without loading plugin code."""
    if command not in {"claw", "import-agent"}:
        return False
    from qubit_cli.plugin_isolation import ISOLATION_HOST, isolation_mode

    if isolation_mode() != ISOLATION_HOST:
        return False

    from agent.safe_worker_policy import safe_worker_enabled
    from qubit_cli.plugin_catalog import get_catalog_entry
    from qubit_cli.plugins_cmd_git import _read_install_metadata, pinned_revision
    from qubit_cli.plugins_discovery import (
        _get_disabled_plugins, _get_enabled_plugins, collect_directory_manifests,
        gate_manifest, plugin_discovery_suppressed, resolve_manifest_winners,
    )
    from qubit_cli.plugins_manifest import requires_qubit_error
    from qubit_constants import get_qubit_home
    from utils import env_var_enabled

    if safe_worker_enabled() or plugin_discovery_suppressed() or env_var_enabled("HERMES_SAFE_MODE"):
        return False
    key = "agent-importers"
    catalog = get_catalog_entry(key)
    if catalog is None or catalog.version != "1.1.0" or not catalog.sha:
        return False
    metadata = _read_install_metadata()
    if pinned_revision(key, metadata) != catalog.sha:
        return False
    provenance = metadata[key].get("catalog")
    if not isinstance(provenance, dict) or (
        provenance.get("name"), provenance.get("repo"), provenance.get("sha")
    ) != (key, catalog.repo, catalog.sha):
        return False
    manifest = resolve_manifest_winners(collect_directory_manifests()).get(key)
    if (manifest is None or manifest.source != "user" or manifest.portable
            or manifest.version != catalog.version
            or manifest.path != str(get_qubit_home() / "plugins" / key)
            or requires_qubit_error(manifest)
            or gate_manifest(manifest, _get_disabled_plugins(), _get_enabled_plugins()).action != "load"):
        return False

    if command == "claw":
        from functools import partial
        from qubit_cli.openclaw_migration_legacy import claw_command

        build_claw_parser(subparsers, cmd_claw=partial(claw_command, bundled_only=True))
    else:
        parser = subparsers.add_parser("import-agent", help="Import OpenClaw in plugin host mode")
        parser.add_argument("agent", nargs="?", choices=["openclaw"],
                            help="OpenClaw source type (auto-detected when omitted)")
        add_openclaw_migrate_options(parser)
        parser.add_argument("--from-setup", action="store_true", help=argparse.SUPPRESS)
        parser.set_defaults(func=_hosted_openclaw_import)
    return True


def _hosted_openclaw_import(args) -> int:
    from pathlib import Path
    from qubit_cli.agent_import_legacy import detect_agents
    from qubit_cli.openclaw_migration_legacy import _cmd_migrate, _find_openclaw_dirs

    if args.agent is None:
        if not _find_openclaw_dirs():
            print("No OpenClaw setup found. Pass openclaw --source to select a custom directory.")
            return 2
        if args.source is None and (detect_agents() or (Path.home() / ".cursor").is_dir()):
            print("Multiple agent setups detected. Specify openclaw to select this importer.")
            return 2
    return _cmd_migrate(args, bundled_only=True)
