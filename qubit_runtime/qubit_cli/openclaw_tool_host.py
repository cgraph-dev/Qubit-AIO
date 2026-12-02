"""Expose explicitly selected OpenClaw JavaScript tools to Qubit over stdio MCP."""

import asyncio
import json
from pathlib import Path
import shutil
import sys

_IPC_LIMIT = 256 * 1024
_TIMEOUT = 15
_SDK_VERSION = "2026.7.1-2"


def _sandbox_command(plugin: Path, tools: list[str]) -> list[str]:
    node, bwrap = shutil.which("node"), shutil.which("bwrap")
    if sys.platform != "linux" or not node or not bwrap:
        raise ValueError("OpenClaw tool hosting requires Linux, bubblewrap and Node 22 or newer.")
    if not plugin.is_dir() or not (plugin / "openclaw.plugin.json").is_file():
        raise ValueError("Select an OpenClaw plugin package directory.")
    sdk = plugin / "node_modules" / "openclaw" / "package.json"
    if not sdk.resolve().is_relative_to(plugin) or not sdk.is_file():
        raise ValueError("Install the pinned OpenClaw SDK inside the selected package.")
    worker = Path(__file__).resolve().with_name("data") / "openclaw_tool_worker.mjs"
    command = [bwrap, "--unshare-all", "--die-with-parent", "--clearenv", "--cap-drop", "ALL"]
    for lib_dir in ("/usr/lib", "/lib", "/lib64"):
        if Path(lib_dir).is_dir():
            command.extend(["--ro-bind", lib_dir, lib_dir])
    return [
        *command,
        "--ro-bind", str(Path(node).resolve()), "/node",
        "--ro-bind", str(plugin), "/plugin",
        "--ro-bind", str(worker), "/worker.mjs",
        "--chdir", "/plugin",
        "/node", "--permission", "--allow-fs-read=/plugin", "--allow-fs-read=/worker.mjs",
        "/worker.mjs", _SDK_VERSION, *tools,
    ]


async def _exchange(command: list[str], message: dict):
    payload = json.dumps(message, ensure_ascii=False).encode()
    if len(payload) > _IPC_LIMIT:
        raise ValueError("OpenClaw tool input exceeds the host limit.")
    async with asyncio.timeout(_TIMEOUT):
        process = await asyncio.create_subprocess_exec(
            *command, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, env={},
        )
        try:
            process.stdin.write(payload)
            await process.stdin.drain()
            process.stdin.close()
            try:
                await process.stdout.readexactly(_IPC_LIMIT + 1)
            except asyncio.IncompleteReadError as eof:
                if await process.wait() == 0:
                    try:
                        return json.loads(eof.partial)
                    except (UnicodeError, ValueError):
                        raise ValueError("OpenClaw worker returned invalid JSON.") from None
                raise ValueError("OpenClaw worker failed. Check the pinned SDK and tool registration.") from None
            raise ValueError("OpenClaw worker response exceeds the host limit.")
        finally:
            if process.returncode is None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
                # Drain the bounded pipe after killing the sandbox, even if an
                # MCP cancellation interrupted the request.
                from anyio import CancelScope
                with CancelScope(shield=True):
                    await process.communicate()


async def _serve(command: list[str], allowed: list[str]) -> None:
    from mcp import types
    from mcp.server.lowlevel import Server
    from mcp.server.stdio import stdio_server

    schemas = await _exchange(command, {"op": "list"})
    if not isinstance(schemas, list):
        raise ValueError("OpenClaw worker returned an invalid tool list.")
    parsed_tools = [types.Tool.model_validate(row) for row in schemas]
    tools = {tool.name: tool for tool in parsed_tools}
    if len(schemas) != len(tools) or set(tools) != set(allowed):
        raise ValueError("OpenClaw worker did not register the exact selected tool set.")

    async def list_tools(_ctx, _params):
        return types.ListToolsResult(tools=list(tools.values()))

    async def call_tool(ctx, params):
        if params.name not in tools:
            raise ValueError("The OpenClaw tool was not selected for this host.")
        result = await _exchange(command, {
            "op": "call", "name": params.name, "args": params.arguments or {},
            "id": str(ctx.request_id),
        })
        return types.CallToolResult.model_validate(result)

    server = Server(
        "qubit-openclaw-tools", version="1", on_list_tools=list_tools, on_call_tool=call_tool,
        get_tool_input_schema=lambda name: tools[name].input_schema if name in tools else None,
    )
    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


def run_openclaw_tool_host(args) -> int:
    """Run a tool-only host after the operator selects a local package and tool names."""
    try:
        if sys.stdin.isatty():
            raise ValueError("Run the OpenClaw host as a configured stdio MCP server.")
        command = _sandbox_command(Path(args.plugin).expanduser().resolve(strict=True), args.tool)
        asyncio.run(_serve(command, args.tool))
    except (ImportError, OSError, TypeError, ValueError, TimeoutError) as exc:
        print(f"OpenClaw tool host: {exc}", file=sys.stderr)
        return 2
    return 0
