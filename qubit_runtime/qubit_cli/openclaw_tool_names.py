"""Compatibility for OpenClaw's documented MCP probe names."""

import re
from collections.abc import Iterable


def _fragment(value: str, fallback: str) -> str:
    # OpenClaw replaces unsupported UTF-16 code units individually.
    value = re.sub(r"[^\x00-\uffff]", "--", value.strip())
    clean = re.sub(r"[^A-Za-z0-9_-]", "-", value) or fallback
    return clean if clean[0].isalpha() else f"{fallback}-{clean}"


def openclaw_server_prefix(name: str) -> str:
    return _fragment(name, "mcp")[:30]


def openclaw_server_prefixes(names: Iterable[str]) -> dict[str, str]:
    """Keep the original declaration order when server prefixes collide."""
    used = set()
    result = {}
    for name in names:
        base = openclaw_server_prefix(name)
        candidate = base
        attempt = 2
        while candidate.lower() in used:
            suffix = f"-{attempt}"
            candidate = base[:30 - len(suffix)] + suffix
            attempt += 1
        used.add(candidate.lower())
        result[name] = candidate
    return result


def resolve_openclaw_exact_names(
    entries: set[str], raw_names: set[str], prefix: str, *, exclude: bool,
) -> set[str]:
    """Expand literal probe names against the complete unfiltered inventory."""
    selected = entries & raw_names
    namespace = f"{prefix}__"
    width = 64 - len(namespace)
    fragments = {name: _fragment(name, "tool") for name in raw_names}
    for entry in entries - raw_names:
        if "*" in entry or len(entry) > 64 or not entry.startswith(namespace):
            continue
        alias = entry[len(namespace):]
        number = re.search(r"-([0-9]+)$", alias)
        attempt = int(number[1]) if number else 1
        suffix = f"-{attempt}" if attempt >= 2 else ""
        unsuffixed = {name for name, fragment in fragments.items() if fragment[:width] == alias}
        owners = unsuffixed
        if suffix and alias.endswith(suffix):
            owners = unsuffixed | {
                name for name, fragment in fragments.items()
                if fragment[:max(1, width - len(suffix))] + suffix == alias
            }
        if exclude:
            selected.update(owners)
        elif len(owners) == 1:
            selected.update(unsuffixed)
    return selected
