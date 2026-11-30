"""Shared argparse helpers for the ``qubit_cli/subcommands/*`` builders.

Import-cycle-free (no ``main`` import); ``main.py`` re-exports for compatibility.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def add_accept_hooks_flag(parser: argparse.ArgumentParser) -> None:
    """Attach ``--accept-hooks`` (shared by every agent subparser so it works in any position)."""
    parser.add_argument(
        "--accept-hooks", action="store_true", default=argparse.SUPPRESS,
        help="Auto-approve unseen shell hooks without a TTY prompt "
            "(equivalent to HERMES_ACCEPT_HOOKS=1 / hooks_auto_accept: true).")


def add_yes_flag(parser: argparse.ArgumentParser, help: str = "Skip confirmation prompt") -> None:
    """Attach ``--yes/-y`` (store_true) with the given help text."""
    parser.add_argument("--yes", "-y", action="store_true", help=help)


def add_json_flag(parser: argparse.ArgumentParser, help: str) -> None:
    """Attach ``--json`` (store_true) with the given help text."""
    parser.add_argument("--json", action="store_true", help=help)


def add_source_preview(subparsers, *, kind: str, path_flag: str) -> None:
    """Attach the read-only foreign inventory command to a native family."""
    parser = subparsers.add_parser("inspect-source", help=f"Preview {kind} from a foreign agent")
    parser.add_argument("source", choices=("hermes", "openclaw", "openjarvis", "picoclaw"))
    parser.add_argument(path_flag, type=Path)
    parser.set_defaults(func=_run_source_preview)


def _run_source_preview(args: argparse.Namespace) -> int:
    try:
        from voicebridge.cli import _cmd_mcp_inspect_source, _cmd_skills_inspect_source
    except ModuleNotFoundError as exc:
        if exc.name != "voicebridge":
            raise
        print(json.dumps({"source": args.source, "state": "SOURCE_INSPECTION_UNAVAILABLE",
                          "detail": "Source preview requires the Qubit VoiceBridge package."}))
        return 2
    if args.command == "mcp":
        return _cmd_mcp_inspect_source(args)
    return _cmd_skills_inspect_source(args)
