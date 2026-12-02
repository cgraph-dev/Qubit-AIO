"""``qubit mcp`` subcommand parser."""

from __future__ import annotations

import argparse
from typing import Callable

from qubit_cli.subcommands._shared import add_accept_hooks_flag, add_source_preview


class _MovedServeFlag(argparse.Action):
    """The old ``mcp serve --tools`` spelling: argparse otherwise reports only "unrecognized"."""

    def __call__(self, parser, namespace, values, option_string=None):
        from qubit_cli.left_core_migration import moved_command_hint
        hint = moved_command_hint("qubit mcp", "serve")
        parser.error(hint or f"{option_string} is no longer accepted by `mcp serve`")


def build_mcp_parser(subparsers, *, cmd_mcp: Callable) -> None:
    """Attach the ``mcp`` subcommand to ``subparsers``."""
    mcp_parser = subparsers.add_parser(
        "mcp", help="Manage MCP servers and run Qubit as an MCP server",
        description="Manage MCP server connections and run Qubit as an MCP server.\n\n"
            "MCP servers provide additional tools via the Model Context Protocol.\n"
            "Use 'qubit mcp add' to connect to a new server, or\n"
            "'qubit mcp serve' to expose Qubit conversations over MCP.")
    mcp_sub = mcp_parser.add_subparsers(dest="mcp_action")
    add_source_preview(mcp_sub, kind="MCP servers", path_flag="--source-config")

    host = mcp_sub.add_parser("host-openclaw", help="Host selected OpenClaw JavaScript tools over stdio")
    host.add_argument("--plugin", required=True, help="Local plugin directory with its pinned SDK installed")
    host.add_argument("--tool", required=True, action="append", help="Declared tool to expose (repeatable)")

    mcp_serve_p = mcp_sub.add_parser(
        "serve", help="Run Qubit as an MCP server (expose conversations to other agents)")
    mcp_serve_p.add_argument(
        "-v", "--verbose", action="store_true", help="Enable verbose logging on stderr")
    # ``qubit mcp serve`` moved to the ``mcp-serve`` plugin; name where the old flag went.
    mcp_serve_p.add_argument("--tools", action=_MovedServeFlag, nargs="?", help=argparse.SUPPRESS)
    add_accept_hooks_flag(mcp_serve_p)

    mcp_add_p = mcp_sub.add_parser("add", help="Add an MCP server (discovery-first install)")
    mcp_add_p.add_argument("name", help="Server name (used as config key)")
    mcp_add_p.add_argument("--url", help="HTTP/SSE endpoint URL")
    # dest="mcp_command": the default dest="command" would clobber the top-level
    # subcommand name the dispatcher routes on (None when omitted → falls into chat).
    mcp_add_p.add_argument("--command", dest="mcp_command", help="Stdio command (e.g. npx)")
    mcp_add_p.add_argument(
        "--args", nargs=argparse.REMAINDER, default=[],
        help="Arguments for stdio command; must be the last option")
    mcp_add_p.add_argument("--auth", choices=["oauth", "header"], help="Auth method")
    mcp_add_p.add_argument("--preset", help="Known MCP preset name")
    mcp_add_p.add_argument(
        "--connect-timeout", type=float,
        help="Timeout in seconds for initial connection and tool discovery")
    mcp_add_p.add_argument(
        "--env", nargs="*", default=[], help="Environment variables for stdio servers (KEY=VALUE)")

    mcp_rm_p = mcp_sub.add_parser("remove", aliases=["rm"], help="Remove an MCP server")
    mcp_rm_p.add_argument("name", help="Server name to remove")

    mcp_sub.add_parser("list", aliases=["ls"], help="List configured MCP servers")

    mcp_test_p = mcp_sub.add_parser("test", help="Test MCP server connection")
    mcp_test_p.add_argument("name", help="Server name to test")

    mcp_cfg_p = mcp_sub.add_parser("configure", aliases=["config"], help="Toggle tool selection")
    mcp_cfg_p.add_argument("name", help="Server name to configure")

    mcp_login_p = mcp_sub.add_parser(
        "login", help="Force re-authentication for an OAuth-based MCP server")
    mcp_login_p.add_argument("name", help="Server name to re-authenticate")
    mcp_login_p.add_argument(
        "--flow", choices=["browser", "device"], default=None,
        help="OAuth flow (overrides oauth.flow): browser PKCE or RFC 8628 device code")

    mcp_reauth_p = mcp_sub.add_parser(
        "reauth", help="Re-authenticate one OAuth MCP server, or all of them (--all)")
    mcp_reauth_p.add_argument(
        "name", nargs="?", help="Server name to re-authenticate (omit with --all)")
    mcp_reauth_p.add_argument(
        "--all", action="store_true",
        help="Re-authenticate every OAuth server in config, one at a time")

    # Catalog (Qubit-approved MCPs shipped with the repo)
    mcp_sub.add_parser(
        "picker", help="Interactive catalog picker (also the default for `qubit mcp`)")
    mcp_sub.add_parser("catalog", help="List Qubit-approved MCPs available for one-click install")
    mcp_install_p = mcp_sub.add_parser(
        "install", help="Install a catalog MCP by name (e.g. `qubit mcp install deepwiki`)")
    mcp_install_p.add_argument("identifier", help="Catalog entry name (or `official/<name>`)")

    add_accept_hooks_flag(mcp_parser)
    mcp_parser.set_defaults(func=cmd_mcp)
