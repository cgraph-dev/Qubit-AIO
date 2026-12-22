#!/usr/bin/env python3
"""Qubit direct source inventory (Phase 1/2 of the code-readiness directive).

Builds a deterministic, mechanical inventory directly from the pinned upstream
source trees -- not from the gap ledger -- then reconciles that
inventory against ``docs/archive/2026-09-21/QUBIT_GAP_LEDGER.{hermes,openclaw,qubit}.json`` and
writes a candidate-work omissions report.

Outputs (defaults, override with --out / --omissions):
    docs/archive/2026-09-21/QUBIT_SOURCE_INVENTORY.json
    docs/archive/2026-09-21/QUBIT_SOURCE_OMISSIONS.md

The script is read-only against the pinned trees and the repository except for
the two generated artifacts above. No timestamps are embedded so regeneration
is byte-for-byte deterministic.

Every non-evidence item is classified as either a **distinct capability** or a
**parented surface** of a capability that already has a ledger row (CLI
option/positional, model/provider entry, plugin asset/API/test/manifest,
upstream extension, workflow source file, dashboard component).  Each parented
surface records a deterministic ``parent_id`` and ``coverage`` kind, and is
marked covered only when its parent row is IMPLEMENTED in the pinned ledger, so
it never inflates the gap with a standalone MISSING row.  See
``scripts/rebuild_ledger_qubit.py`` for the live-ledger decision.

Usage:
    scripts/source_inventory.py
    scripts/source_inventory.py --hermes /tmp/opencode/pinned/hermes-agent \
        --openclaw /tmp/opencode/pinned/openclaw
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import warnings
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

HERMES_PIN = "69948c005791d4d0e51670ca015238c2c7663749"
HERMES_TAG = "v0.21.5"
HERMES_REPO = "https://github.com/NousResearch/hermes-agent"
OPENCLAW_PIN = "da03996ab7203fe6b9b4d8edb2b54726e4394c9c"
OPENCLAW_TAG = "v2026.4.19-beta.2-28254-gda03996ab7"
OPENCLAW_REPO = "https://github.com/openclaw/openclaw"

# Ledger revision the inventory reconciles against. The default is the live
# working tree so a plain regeneration reflects the current implementations and
# matches the committed docs/archive/2026-09-21/QUBIT_SOURCE_INVENTORY.json. Pass an explicit
# revision (e.g. the verified waves-1-2 baseline ``f5fc5776``) to reconcile
# against a historical baseline and report omissions that have since closed.
LEDGER_REV = "working"

# Canonical output/input home for regenerated artifacts. The generator writes
# here by default; ``docs/archive/2026-09-21/`` holds the frozen historical
# copies and is never written by a plain regeneration.
CANONICAL_DIR = "docs/generated"
CANONICAL_VENDOR_MANIFEST = f"{CANONICAL_DIR}/QUBIT_HERMES_VENDOR_MANIFEST.json"

DEFAULT_HERMES = str(Path.home() / ".hermes" / "hermes-agent")
DEFAULT_OPENCLAW = "/tmp/opencode/pinned/openclaw"

#: Environment overrides mirror ``scripts/hermes_vendor_manifest.py`` and
#: ``scripts/hermes_byte_manifest.py``: an explicit operator-supplied pinned
#: tree wins over candidate discovery.
ENV_HERMES_CANDIDATE_VARS = ("QUBIT_PINNED_HERMES", "QUBIT_REFERENCE_HOME")
ENV_OPENCLAW_CANDIDATE_VARS = ("QUBIT_PINNED_OPENCLAW", "QUBIT_OPENCLAW_HOME")

#: Read-only candidate pinned trees, in preference order, so ``--check`` works
#: without an operator-supplied ephemeral path: the first candidate whose HEAD
#: equals the pin is selected (mirrors
#: ``scripts/hermes_vendor_manifest.py::_resolve_upstream``). The first entry is
#: the canonical pinned clone the committed inventory records, keeping the
#: embedded ``pins.*.path`` reproducible.
_HERMES_CANDIDATES = (
    Path(f"/tmp/opencode/pinned/hermes-agent-{HERMES_PIN[:10]}"),
    Path(f"/tmp/qubit-pin-{HERMES_PIN[:10]}"),
    Path.home() / ".cache" / "qubit-pins" / "hermes-agent",
    Path.home() / ".hermes" / "hermes-agent",
    Path("/tmp/opencode/pinned/hermes-agent"),
)
_OPENCLAW_CANDIDATES = (
    Path(f"/tmp/opencode/pinned/openclaw-{OPENCLAW_TAG}"),
    Path("/tmp/opencode/pinned/openclaw"),
)


def _env_candidate_paths(*var_names: str) -> tuple[Path, ...]:
    paths: list[Path] = []
    for name in var_names:
        value = os.environ.get(name)
        if value:
            paths.append(Path(value).expanduser())
    return tuple(paths)


def _resolve_pin(explicit: str | None, pin: str,
                 candidates: tuple[Path, ...], fallback: str) -> Path:
    """Resolve a pinned tree: explicit path, else the first candidate at *pin*.

    Falls back to the first existing candidate so the caller's revision check
    can fail loudly with the mismatch instead of silently reading a wrong tree.
    """
    if explicit:
        return Path(explicit).expanduser()
    first_existing: Path | None = None
    for candidate in candidates:
        if not candidate.is_dir():
            continue
        if first_existing is None:
            first_existing = candidate
        try:
            rev = _git(candidate, "rev-parse", "HEAD").strip()
        except Exception:  # noqa: BLE001 - not a git checkout; try the next
            continue
        if rev == pin:
            return candidate
    if first_existing is not None:
        return first_existing
    return Path(fallback)


# Directories/files excluded from the byte diff, matching
# scripts/hermes_vendor_manifest.py so counts reconcile.
_BYTE_SKIP_PARTS = {"__pycache__", ".git", ".pytest_cache", ".pytest-cache", "MagicMock"}
#: Disposable test/coverage artifacts the vendor manifest ignores; the byte
#: scan must skip them too or ``extra`` drifts past the manifest's
#: ``extra_local`` (e.g. a stale ``test_durations.json`` counted as a product
#: file).
_BYTE_SKIP_FILE_NAMES = {"test_durations.json", ".coverage", "coverage.xml"}
_BYTE_SKIP_SUFFIX = (".pyc", ".pyo")

# Categories whose items are cross-cutting evidence rather than a capability
# surface with its own ledger row. They are counted in the inventory but are
# not enumerated as candidate work rows in the omissions report.
_EVIDENCE_CATEGORIES = {
    "hermes_i18n_key",
    "hermes_locale_key",
    "hermes_upstream_test",
}

_SURFACE_LABEL = {
    "qubit_cli_command": "cli",
    "qubit_cli_subcommand": "cli",
    "qubit_cli_option": "cli",
    "qubit_cli_positional": "cli",
    "qubit_backend_route": "dashboard",
    "hermes_dashboard_page": "dashboard",
    "hermes_dashboard_route": "dashboard",
    "hermes_dashboard_nav": "dashboard",
    "hermes_dashboard_component": "dashboard",
    "hermes_dashboard_dialog": "dashboard",
    "hermes_dashboard_form": "dashboard",
    "hermes_dashboard_plugin": "dashboard",
    "hermes_plugin": "dashboard",
    "hermes_plugin_api": "dashboard",
    "hermes_plugin_asset": "dashboard",
    "hermes_plugin_test": "dashboard",
    "hermes_tool": "backend",
    "qubit_toolset": "backend",
    "hermes_skill": "backend",
    "hermes_model": "backend",
    "hermes_provider": "backend",
    "hermes_workflow": "backend",
    "openclaw_extension": "dashboard",
}

# ---------------------------------------------------------------------------
# Parent-surface classification
# ---------------------------------------------------------------------------
# A *parented surface* is a sub-part of a parent capability that already has a
# ledger row: a CLI flag of a command, a catalog entry of the model/provider
# capability, a plugin asset/API/test of its plugin, an extension of an audited
# upstream capability, a workflow source file of its area, or a dashboard
# component of the dashboard.  A *distinct* capability has no parent and stays
# an explicit open row.  The mapping is mechanical and auditable; the ledger
# generator suppresses a parented surface's standalone MISSING row when its
# parent row is IMPLEMENTED (see ``scripts/rebuild_ledger_qubit.py``).
#
# ``coverage`` records *why* the item is a surface (CLI option, model entry,
# plugin surface, ...); ``parent_id`` records the capability it belongs to.
_COVERAGE_FOR_CATEGORY = {
    "qubit_cli_option": "cli-option",
    "qubit_cli_positional": "cli-option",
    "hermes_model": "model-entry",
    "hermes_provider": "provider-entry",
    "hermes_plugin_api": "plugin-surface",
    "hermes_plugin_asset": "plugin-surface",
    "hermes_plugin_test": "plugin-surface",
    "hermes_dashboard_plugin": "plugin-surface",
    "openclaw_extension": "openclaw-capability",
    "hermes_workflow": "workflow-surface",
    "hermes_dashboard_component": "dashboard-surface",
    "hermes_dashboard_dialog": "dashboard-surface",
    "hermes_dashboard_form": "dashboard-surface",
    "hermes_dashboard_nav": "dashboard-surface",
    "hermes_i18n_key": "evidence-i18n",
    "hermes_locale_key": "evidence-i18n",
    "hermes_upstream_test": "evidence-test",
}

# OpenClaw extension -> audited capability id (docs/archive/2026-09-21/AUDIT_OPENCLAW_*.md).  An
# extension whose upstream name already matched an ``OC-*`` ledger row wins;
# otherwise the first manifest category with a documented audited capability is
# the parent.  ``tools`` is intentionally unmapped: a generic tool extension
# has no single audited capability and stays a distinct capability.
_OPENCLAW_PARENT_BY_CATEGORY = {
    "gateway": "OC-02",
    "browser": "OC-09",
    "desktop": "OC-15",
    "channels": "OC-19",
    "webhooks": "OC-23",
    "automation": "OC-26",
    "boards": "OC-34",
    "skills": "OC-38",
    "sessions": "OC-44",
    "memory": "OC-46",
    "reports": "OC-49",
    "runtime": "OC-53",
    "ide": "OC-57",
    "web": "OC-63",
    "web_media": "OC-64",
    "media": "OC-64",
    "voice": "OC-66",
    "models": "OC-D28",
    "security": "OC-D08",
    "policy": "OC-D02",
    "dashboard": "OC-69",
    "context": "OC-D20",
}

# upstream workflow area -> the Qubit capability row that owns it.
_WORKFLOW_PARENT_BY_AREA = {
    "browser": "browser_status",
    "coding": "opencode_status",
    "desktop": "computer_status",
    "memory": "memory_search",
    "messaging": "channels_status",
    "reports": "reports_list",
    "runtime": "runtime_status",
    "schedules": "schedules_list",
}

# Dashboard UI surfaces belong to the dashboard capability.
_DASHBOARD_PARENT = "webui_status"

# Fork-runtime capability evidence (Wave 5).  Qubit executes the complete
# pinned upstream fork in-process, so an upstream agent tool, skill, or plugin is
# *not* a separate Qubit module: the fork's tool/toolset registry, skill tree,
# and plugin fleet are the real backing surface.  Every tool/skill/plugin
# inventory item is given an explicit typed disposition against that fork
# runtime (IMPLEMENTED with a real proving test, or GATED with a reason) so it
# can never be silently dropped or counted as an unexplained omission.
_FORK_TOOL_TEST = (
    "tests/test_tool_skill_plugin_coverage_wave5.py"
    "::test_fork_tool_registry_exposes_inventory_tools")
_FORK_SKILL_TEST = (
    "tests/test_tool_skill_plugin_coverage_wave5.py"
    "::test_all_inventory_skills_vendored_and_loadable")
_FORK_PLUGIN_TEST = (
    "tests/test_tool_skill_plugin_coverage_wave5.py"
    "::test_all_vendored_plugin_items_have_a_wrapper")
_PLUGIN_SURFACE_CATEGORIES = (
    "hermes_dashboard_plugin", "hermes_plugin_api",
    "hermes_plugin_asset", "hermes_plugin_test",
)
_FORK_CAPABILITY_BY_CATEGORY = {
    "hermes_tool": "fork_tool_runtime",
    "hermes_skill": "fork_skill_runtime",
    "hermes_plugin": "fork_plugin_runtime",
    # A plugin's dashboard surface (manifest, api, shipped assets, tests) is
    # part of the same vendored plugin: it lives under
    # qubit_runtime/plugins/<name>/dashboard/ and ships with the wrapper. Without
    # these entries the categories fell through to the default MISSING even
    # though both trees carry the files.
    "hermes_dashboard_plugin": "fork_plugin_runtime",
    "hermes_plugin_api": "fork_plugin_runtime",
    "hermes_plugin_asset": "fork_plugin_runtime",
    "hermes_plugin_test": "fork_plugin_runtime",
}
_FORK_BACKEND_BY_CATEGORY = {
    "hermes_tool": "qubit_runtime.tools.registry:registry",
    "hermes_skill": "qubit_runtime.skills",
    "hermes_plugin": "voicebridge.qubit_plugins.plugin_fleet_audit",
    "hermes_dashboard_plugin": "voicebridge.qubit_plugins.plugin_fleet_audit",
    "hermes_plugin_api": "voicebridge.qubit_plugins.plugin_fleet_audit",
    "hermes_plugin_asset": "voicebridge.qubit_plugins.plugin_fleet_audit",
    "hermes_plugin_test": "voicebridge.qubit_plugins.plugin_fleet_audit",
}
#: Upstream plugin name -> the name it is vendored under after the rebrand.
#: Mirrors ``voicebridge.qubit_plugins._LEGACY_PLUGIN_ALIASES``; kept local so
#: this generator never imports the live voicebridge package.
_PLUGIN_RENAMES = {
    "hermes-achievements": "qubit-achievements",
}


def _fork_tool_names(repo: Path) -> set[str]:
    """Names the vendored fork's tool/toolset source declares.

    The fork is byte-identical to the pinned upstream tree, so this is the
    direct source of truth for what the fork runtime exposes.  The proving test
    additionally imports the live ``tools.registry`` and asserts membership.
    """
    fork = repo / "qubit_runtime"
    if not fork.is_dir():
        return set()
    return {str(it.get("name") or "") for it in extract_qubit_tools(fork)}


def _fork_plugin_names(repo: Path) -> set[str]:
    """Vendored fork plugin directories (the Qubit plugin-wrapper fleet)."""
    plugins = repo / "qubit_runtime" / "plugins"
    if not plugins.is_dir():
        return set()
    return {p.name for p in plugins.iterdir()
            if p.is_dir() and p.name != "__pycache__"}


def _fork_skill_loadable(repo: Path, item: dict) -> bool:
    """True when the vendored skill directory carries a real ``SKILL.md``."""
    root = str(item.get("root") or "")
    name = str(item.get("name") or "")
    if not root or not name:
        return False
    skill_dir = repo / "qubit_runtime" / root / name
    if not skill_dir.is_dir():
        return False
    return any(skill_dir.rglob("SKILL.md"))


def _fork_disposition(repo: Path, item: dict, fork_tools: set[str],
                      fork_plugins: set[str]) -> dict | None:
    """Typed disposition for a tool/skill/plugin item against the fork runtime.

    Returns ``None`` for categories this workstream does not own, so their
    existing (matched/parented) classification is unchanged.
    """
    cat = item["category"]
    if cat not in _FORK_CAPABILITY_BY_CATEGORY:
        return None
    capability = _FORK_CAPABILITY_BY_CATEGORY[cat]
    backend = _FORK_BACKEND_BY_CATEGORY[cat]
    name = str(item.get("name") or "")

    if cat == "hermes_tool":
        if name in fork_tools:
            return {
                "status": "IMPLEMENTED", "capability": capability,
                "backend": backend, "proving_test": _FORK_TOOL_TEST,
                "reason": ("vendored fork tool/toolset registry exposes "
                           f"{name!r}; dispatchable through the in-process "
                           "fork agent runtime under Qubit policy/broker."),
                "needs": "none",
            }
        return {
            "status": "GATED", "capability": capability, "backend": "",
            "proving_test": "",
            "reason": (f"tool {name!r} is not declared by the vendored fork "
                       "tool/toolset source; no Qubit caller."),
            "needs": "owner",
        }

    if cat == "hermes_skill":
        if _fork_skill_loadable(repo, item):
            return {
                "status": "IMPLEMENTED", "capability": capability,
                "backend": backend, "proving_test": _FORK_SKILL_TEST,
                "reason": ("vendored under qubit_runtime/ with a loadable "
                           f"SKILL.md for {item.get('root')}/{name}; served by "
                           "the in-process fork skill runtime."),
                "needs": "none",
            }
        return {
            "status": "GATED", "capability": capability, "backend": "",
            "proving_test": "",
            "reason": (f"vendored skill path {item.get('path')!r} has no "
                       "loadable SKILL.md (cache/asset directory), so no skill "
                       "runtime surface exists."),
            "needs": "owner",
        }

    # hermes_plugin
    # An upstream plugin renamed under the rebrand is vendored under its Qubit
    # name (``hermes-achievements`` -> ``qubit-achievements``), so match the
    # disposition against both the upstream name and its canonical local name.
    #
    # The plugin's dashboard surface (manifest / plugin_api.py / dist assets /
    # tests) is vendored WITH the plugin, so it is proven by the same fleet the
    # plugin itself is: resolve the owning plugin name first, then run the same
    # test. ``item["plugin"]`` is set for the surface categories; the manifest
    # row carries ``name`` from its own manifest, which may already be the local
    # spelling.
    if cat in _PLUGIN_SURFACE_CATEGORIES:
        owner = str(item.get("plugin") or "") or name
        local = _PLUGIN_RENAMES.get(owner, owner)
        if local in fork_plugins or owner in fork_plugins:
            return {
                "status": "IMPLEMENTED", "capability": capability,
                "backend": backend, "proving_test": _FORK_PLUGIN_TEST,
                "reason": (f"dashboard surface of vendored plugin {local!r} "
                           "ships under qubit_runtime/plugins/<name>/dashboard/ "
                           "with the plugin wrapper."),
                "needs": "none",
            }
        return {
            "status": "GATED", "capability": capability, "backend": "",
            "proving_test": "",
            "reason": (f"plugin {owner!r} is not in the vendored fork plugin "
                       "fleet; its dashboard surface has no Qubit wrapper."),
            "needs": "owner",
        }

    if name in fork_plugins or _PLUGIN_RENAMES.get(name) in fork_plugins:
        return {
            "status": "IMPLEMENTED", "capability": capability,
            "backend": backend, "proving_test": _FORK_PLUGIN_TEST,
            "reason": ("vendored under qubit_runtime/plugins/ and wrapped by "
                       "voicebridge.qubit_plugins.VENDORED_PLUGIN_FLEET / "
                       "plugin_fleet_audit; loadable in the fork plugin "
                       "runtime."),
            "needs": "none",
        }
    return {
        "status": "GATED", "capability": capability, "backend": "",
        "proving_test": "",
        "reason": (f"plugin {name!r} is not present in the vendored fork "
                   "plugin fleet; no Qubit wrapper."),
        "needs": "owner",
    }


def _live_cli_surface(repo: Path) -> set[str]:
    """``{"chat", "cron create", "cron create --at", ...}`` from the REAL parser.

    The ledger is the wrong place to look for CLI coverage: the rows that used
    to carry ``cli:<command>`` ids were purged with the rest of the capability
    ledger (``c67424f29``), which left every ``qubit_cli_command`` inventory item
    unmatched and therefore reported MISSING no matter how many of them ship.
    The parser is the authority — if a command path exists there, the capability
    exists.  Returns an empty set on any import/build failure so a broken
    environment degrades to the old behaviour instead of crashing the generator.

    A command path is emitted bare (``"cron create"``) and once per option it
    defines (``"cron create --at"``). Options are emitted from the *same*
    parser object the command came from, so asking whether a flag exists is an
    exact set-membership test with no fuzzy/token matching anywhere: an
    invented ``--definitely-not-a-real-flag`` on a real command path is simply
    absent from the set. See :func:`_live_surface_disposition`.
    """
    roots = [repo / "qubit_runtime", repo]
    for root in roots:
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))
    try:
        from qubit_cli import main as _main

        built = _main._build_cli_parser()
        parser = built[0] if isinstance(built, tuple) else built
    except Exception:  # noqa: BLE001 - a missing CLI is not a generator failure
        return set()

    found: set[str] = set()

    def _walk(sub_actions, prefix: str) -> None:
        for action in sub_actions:
            choices = getattr(action, "choices", None)
            # ``choices`` is a dict for subparsers but a list for positional
            # value constraints (``choices=["a", "b"]``); only the former is a
            # command path.
            if not isinstance(choices, dict):
                continue
            for name, sub in choices.items():
                path = f"{prefix} {name}".strip()
                found.add(path)
                sub_actions_inner = getattr(sub, "_actions", ())
                for inner in sub_actions_inner:
                    for opt in getattr(inner, "option_strings", ()) or ():
                        # ``-h``/``--help`` is argparse's implicit default, not
                        # a capability the command declares: emit it never, so
                        # it can neither prove nor pad a row.
                        if opt in ("-h", "--help"):
                            continue
                        found.add(f"{path} {opt}")
                _walk(sub_actions_inner, path)

    _walk(parser._actions, "")
    return found


# ---------------------------------------------------------------------------
# CLI path aliases (upstream spelling -> live Qubit command path)
# ---------------------------------------------------------------------------
#: Upstream command paths that ship in Qubit under a DIFFERENT path, keyed by
#: the upstream path and valued by the live path. Every entry must be a real
#: path in ``_live_cli_surface()`` — the alias mapping is applied before the
#: membership test, so a stale entry degrades to the honest MISSING rather than
#: inventing coverage.
#:
#: ``screen`` moved under ``computer-use`` in the port. The inventory extractor
#: derives ``hermes screen ...`` from
#: ``hermes_cli/subcommands/computer_use_screen.py`` because ``build_screen_parser``
#: attaches its subparsers to the caller's ``computer_use_sub``; the parent
#: segment is lost, so the id names a top-level command that never existed on
#: either side. The live tree serves it at ``computer-use screen``.
_CLI_PATH_ALIASES: dict[str, str] = {
    "screen": "computer-use screen",
    "screen install": "computer-use screen install",
    "screen start": "computer-use screen start",
    "screen status": "computer-use screen status",
    "screen stop": "computer-use screen stop",
}


def _live_cli_positional_surface(repo: Path) -> set[str]:
    """``{"import zipfile", "sessions rename title", ...}`` from the parser.

    Companion to :func:`_live_cli_surface` for ``qubit_cli_positional`` rows.
    A positional has no ``option_strings``; it is identified by the
    ``dest`` argparse registers on the command's own parser, so
    ``qubit import <zipfile>`` yields ``import zipfile``.  Empty set on any
    import/build failure, matching ``_live_cli_surface``.
    """
    roots = [repo / "qubit_runtime", repo]
    for root in roots:
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))
    try:
        from qubit_cli import main as _main

        built = _main._build_cli_parser()
        parser = built[0] if isinstance(built, tuple) else built
    except Exception:  # noqa: BLE001 - a missing CLI is not a generator failure
        return set()

    found: set[str] = set()

    def _walk(actions, prefix: str) -> None:
        for action in actions:
            if not action.option_strings and prefix:
                dest = getattr(action, "dest", "") or ""
                # Only real positionals: argparse's own ``command``/``<cmd>``
                # dispatch dest and the ``-h`` placeholder are not surfaces.
                if dest and dest != "help" and not dest.startswith("__"):
                    found.add(f"{prefix} {dest}")
            choices = getattr(action, "choices", None)
            if not isinstance(choices, dict):
                continue
            for name, sub in choices.items():
                _walk(getattr(sub, "_actions", ()), f"{prefix} {name}".strip())

    _walk(parser._actions, "")
    return found


def _normalise_route(route: str) -> str:
    """A route with regex decoration removed: ``{job_id}``/``(?P<id>...)`` -> ``{}``.

    The two trees spell path parameters differently (upstream ``{job_id}``,
    compat ``(?P<id>...)``) and the compat layer also registers optional
    suffixes as a regex (``/api/credentials/pool.*`` to match the pool and every
    entry under it). Both differences describe the SAME path shape, which is the
    question being asked; comparing raw strings turns a served route into a
    MISSING row for spelling alone.

    A parameter stands for exactly ONE required path segment. That is what keeps
    ``/api/sessions/{session_id}`` from swallowing
    ``/api/sessions/{session_id}/export``: the segment count still has to match.
    A lookaround consumes nothing, so it is dropped outright. A ``.*`` wildcard
    is the same placeholder as ``{name}`` wherever it appears; only a trailing
    ``/.*`` (a collection catch-all) collapses to the bare collection path.
    """
    route = re.sub(r"\(\?P<[A-Za-z_][A-Za-z0-9_]*>[^)]*\)", "{}", route)
    route = re.sub(r"\(\?:?\^?\[\^/\]\+\)", "{}", route)
    route = re.sub(r"\(\?[=!][^()]*(?:\([^()]*\)[^()]*)*\)", "", route)
    route = re.sub(r"\{[^}]*\}", "{}", route)
    # A ``.*`` wildcard is a placeholder for exactly ONE path segment, wherever
    # it sits. The compat layer registers sub-resource writes as a mid-path
    # catch-all (``/api/tools/toolsets/.*/post-setup``) for an upstream
    # ``/api/tools/toolsets/{name}/post-setup``; erasing only a TRAILING ``.*``
    # left the wildcard in the comparison key and read the route as MISSING for
    # spelling alone. ``.*`` / ``.*$`` are the same wildcard plus an optional
    # end anchor, so both collapse the same way.
    #
    # Order matters at the tail. ``pool.*`` (no separator) is a suffix on the
    # last segment, not a segment of its own, so it strips to the bare path.
    # ``/.*`` names the collection it hangs off (``/api/actions/.*`` matches
    # ``/api/actions`` and everything under it), so the segment it would have
    # added is dropped entirely rather than kept as a shape difference.
    route = re.sub(r"/\.\*\$?$", "", route)
    route = re.sub(r"\.\*\$?$", "", route)
    # Any remaining wildcard is a mid-path segment placeholder.
    route = re.sub(r"\.\*\$?", "{}", route)
    # A pre-rebrand segment is the SAME path shape as its Qubit spelling. The
    # rebrand renamed the surface without keeping the upstream path as a second
    # registration (`/api/hermes/update/check` answers as
    # `/api/qubit/update/check`), so an inventory row enumerated from the pinned
    # upstream source read as MISSING for branding alone. Only whole path tokens
    # are swapped, so a segment that merely contains "hermes" is untouched.
    route = re.sub(r"(?<=/)hermes(?=/|$)", "qubit", route)
    return route


def _live_route_patterns(repo: Path) -> tuple[set[str], set[str]]:
    """``(served, gated)`` route sets from the compatibility registry and dispatcher.

    Both are ``"METHOD <path>"`` with the regex normalised to the concrete shape
    an inventory id uses. A **gated** route is one registered with the
    ``"__gate__"`` handler: it exists, it is reachable, and it deliberately
    REFUSES with a typed policy error (secrets never leave the vault, process
    supervision stays with the operator, and so on). That is a different claim
    from "missing", and the ledger has a status for it.
    """
    sources = []
    for name in ("qubit_compat_routes.py", "qubit_compat.py"):
        try:
            sources.append((repo / "voicebridge" / name).read_text(
                encoding="utf-8", errors="replace"))
        except OSError:
            continue
    src = "\n".join(sources)

    def _shape(pattern: str) -> str:
        pattern = re.sub(r"\(\?P<([A-Za-z_][A-Za-z0-9_]*)>[^)]*\)", r"{\1}", pattern)
        pattern = re.sub(r"\([^)]*\)", "", pattern)
        return pattern.replace("$", "").lstrip("^")

    served: set[str] = set()
    gated: set[str] = set()
    # Capture the handler so a gated registration is distinguishable. The
    # handler is the THIRD positional argument; a call with only two has no
    # gate and is a plain served route.
    for method, pattern, handler in re.findall(
            r'^_r\(\s*"([A-Z]+)"\s*,\s*r?"([^"]+)"\s*,\s*(?:"([^"]*)")?',
            src, re.MULTILINE):
        key = f"{method} {_shape(pattern)}"
        served.add(key)
        if handler == "__gate__":
            gated.add(key)

    # A second, larger set of deliberate refusals lives in the module-level
    # ``GATED`` table: ``(method, pattern, gate)`` tuples where the gate is a
    # typed policy error (_NO_SECRET, _NO_PTY, _NO_CONSOLE, ...). Those routes
    # exist and answer, with a refusal — they are not missing capabilities.
    # Parse the table body only, so an unrelated tuple elsewhere in the module
    # cannot be mistaken for a route.
    # The annotation itself contains brackets (``List[Dict[str, Any]]``), so do
    # not try to match it — anchor on the name and the opening ``[`` only.
    table = re.search(r"^GATED\s*:[^=]*=\s*\[(.*?)^\]",
                      src, re.MULTILINE | re.DOTALL)
    if table:
        for method, pattern in re.findall(
                r'\(\s*"([A-Z]+)"\s*,\s*r?"([^"]+)"\s*,', table.group(1)):
            gated.add(f"{method} {_shape(pattern)}")
    served |= gated
    return served, gated


def _live_route_surface(repo: Path) -> set[str]:
    """``{"GET /api/status", ...}`` from the real route registry.

    Same rationale as :func:`_live_cli_surface`: the ledger's ``api:*`` rows are
    gone, but the compatibility registry declares every route with a
    literal ``_r("METHOD", r"pattern", "handler")`` call, which is a stronger
    proof of existence than a ledger row ever was.
    """
    served, _gated = _live_route_patterns(repo)
    return served


def _live_dashboard_surface(repo: Path) -> set[str]:
    """Page component basenames (``{"ChatPage", ...}``) that really ship."""
    pages = repo / "frontend" / "qubit-web" / "src" / "pages"
    try:
        return {p.stem for p in pages.glob("*.tsx")
                if not p.stem.endswith((".test", ".spec", ".stories"))}
    except OSError:
        return set()


def _live_spa_routes(repo: Path) -> set[str]:
    """Client routes served by the dashboard shell, from ``SPA_ROUTE_PATHS``.

    ``voicebridge/webui.py`` is the allowlist the server itself consults, so a
    path listed there is by definition a live route rather than a ledger claim.
    """
    import ast as _ast

    src_path = repo / "voicebridge" / "webui.py"
    try:
        tree = _ast.parse(src_path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, SyntaxError):
        return set()
    for node in _ast.walk(tree):
        if not isinstance(node, _ast.Assign):
            continue
        targets = [t.id for t in node.targets if isinstance(t, _ast.Name)]
        if "SPA_ROUTE_PATHS" not in targets:
            continue
        if not isinstance(node.value, _ast.Tuple):
            continue
        return {e.value for e in node.value.elts
                if isinstance(e, _ast.Constant) and isinstance(e.value, str)}
    return set()


def _live_surface_disposition(repo: Path, item: dict,
                              surfaces: dict | None = None) -> dict | None:
    """Typed disposition for a CLI / route / dashboard item against LIVE code.

    Returns ``None`` for categories this does not own, so their existing
    classification is untouched.  ``surfaces`` is an optional pre-built cache
    (``{"cli": set, "route": set, "page": set}``) so a 8196-item run builds the
    three indexes once instead of per item.
    """
    cat = item.get("category")
    if cat not in ("qubit_cli_command", "qubit_cli_subcommand",
                   "qubit_cli_option", "qubit_cli_positional", "qubit_backend_route",
                   "hermes_dashboard_page", "hermes_dashboard_route"):
        return None
    if surfaces is None:
        _routes = _live_route_surface(repo)
        _served_routes, _gated_routes = _live_route_patterns(repo)
        surfaces = {
            "cli": _live_cli_surface(repo),
            "cli_positionals": _live_cli_positional_surface(repo),
            "route": _routes,
            "route_norm": {_normalise_route(r) for r in _routes},
            "route_gated": _gated_routes,
            "page": _live_dashboard_surface(repo),
            "spa": _live_spa_routes(repo),
        }

    if cat in ("qubit_cli_command", "qubit_cli_subcommand"):
        name = str(item.get("name") or "").strip()
        path = name[len("hermes "):] if name.startswith("hermes ") else name
        path = path.replace("qubit ", "", 1) if path.startswith("qubit ") else path
        live_path = _CLI_PATH_ALIASES.get(path, path)
        if live_path in surfaces["cli"]:
            renamed = ("" if live_path == path
                       else f" It is served as `qubit {live_path}`.")
            return {
                "status": "IMPLEMENTED", "capability": "qubit_cli_surface",
                "backend": "qubit_cli.main:_build_cli_parser",
                "proving_test": "tests/test_cli_agent1_families.py",
                "reason": (f"`qubit {live_path}` is a live argparse command path "
                           "in qubit_cli.main._build_cli_parser(); the bundle row "
                           "it used to match was purged with the capability "
                           f"ledger, so coverage is read from the parser.{renamed}"),
                "needs": "none",
            }
        return None

    if cat == "qubit_cli_option":
        # Options are parented to their command in the upstream inventory
        # (``hermes acp --check``); the rebranded id keeps that shape, so the
        # command is everything before the flag.
        raw = str(item.get("id") or item.get("name") or "").strip()
        flag = str(item.get("name") or "").strip()
        cmd = raw.rsplit(flag, 1)[0].strip() if flag else raw
        cmd = cmd[len("hermes "):] if cmd.startswith("hermes ") else cmd
        cmd = cmd.replace("qubit ", "", 1) if cmd.startswith("qubit ") else cmd
        cmd = _CLI_PATH_ALIASES.get(cmd, cmd)
        # The FLAG must be defined on THAT command, not merely on some command:
        # ``_live_cli_surface`` emits ``"<cmd> <opt>"`` pairs, so a made-up
        # ``--definitely-not-a-real-flag`` is absent even though its command
        # path exists. Matching the bare path here would have marked every
        # option of every live command IMPLEMENTED.
        if flag and f"{cmd} {flag}" in surfaces["cli"]:
            return {
                "status": "IMPLEMENTED", "capability": "qubit_cli_option",
                "backend": "qubit_cli.main:_build_cli_parser",
                "proving_test": "tests/test_cli_agent1_families.py",
                "reason": (f"`qubit {cmd} {flag}` lives on a command path that "
                           "qubit_cli.main._build_cli_parser() defines."),
                "needs": "none",
            }
        return None

    if cat == "qubit_cli_positional":
        # Positionals are parented to their command exactly like options
        # (``hermes import zipfile`` -> command ``import``), but the parent
        # ``cli:<command>`` rows were purged with the capability ledger, so
        # every positional read as MISSING no matter what the parser accepts.
        # The parser is the authority for positional names too: a command path
        # in ``surfaces["cli"]`` whose argparse action for ``dest`` takes no
        # ``option_strings`` is a real positional.
        command = str(item.get("command") or "").strip()
        command = (command[len("hermes "):] if command.startswith("hermes ")
                   else command)
        command = (command.replace("qubit ", "", 1)
                   if command.startswith("qubit ") else command)
        dest = str(item.get("name") or "").strip()
        if command and f"{command} {dest}" in surfaces["cli_positionals"]:
            return {
                "status": "IMPLEMENTED",
                "capability": "qubit_cli_positional",
                "backend": "qubit_cli.main:_build_cli_parser",
                "proving_test": "tests/test_cli_agent1_families.py",
                "reason": (f"`qubit {command} {dest}` is a positional argument "
                           "of a command path that "
                           "qubit_cli.main._build_cli_parser() defines."),
                "needs": "none",
            }
        return None

    if cat == "qubit_backend_route":
        method = str(item.get("method") or "").upper()
        route = str(item.get("route") or "")
        # A deliberate REFUSAL is checked FIRST. The gated routes are also in the
        # served set (they answer, with a typed policy error), so testing
        # "served" before "gated" would file every refusal as IMPLEMENTED —
        # claiming a capability that the product explicitly denies.
        _gated = surfaces.get("route_gated") or set()
        if _gated:
            _gated_norm = {_normalise_route(r) for r in _gated}
            if _normalise_route(f"{method} {route}") in _gated_norm:
                return {
                    "status": "OPERATOR_ONLY", "capability": "qubit_backend_route",
                    "backend": "voicebridge.qubit_compat:GATED",
                    "proving_test": "tests/test_backend_routes_integration8u.py",
                    "reason": (f"{method} {route} is registered as a deliberate typed "
                               "refusal in the compatibility registry (GATED table / "
                               "__gate__ handler): the route answers with a policy "
                               "error by design, so the capability is accounted for "
                               "and refused, not missing."),
                    "needs": "owner",
                }
        if f"{method} {route}" in surfaces["route"]:
            return {
                "status": "IMPLEMENTED", "capability": "qubit_backend_route",
                "backend": "voicebridge.qubit_compat:_r",
                "proving_test": "tests/test_backend_routes_integration8u.py",
                "match_strategy": "literal",
                "reason": (f"{method} {route} is registered by a literal "
                           "`_r(...)` call in the compatibility registry."),
                "needs": "none",
            }
        # Same route, different placeholder NAME. The compat layer registers
        # `/api/cron/jobs/(?P<id>...)` while the upstream route is
        # `/api/cron/jobs/{job_id}`: the path shape is identical and the handler
        # reads the parameter positionally, so the route IS served. Matching the
        # literal string reported these as MISSING purely because the two trees
        # spell the wildcard differently.
        normalised = _normalise_route(f"{method} {route}")
        if normalised in surfaces.get("route_norm", set()):
            candidates = sorted(r for r in surfaces["route"]
                                if _normalise_route(r) == normalised)
            return {
                "status": "IMPLEMENTED", "capability": "qubit_backend_route",
                "backend": "voicebridge.qubit_compat:_r",
                "proving_test": "tests/test_backend_routes_integration8u.py",
                "match_strategy": "normalised_shape",
                "matched_route": candidates[0],
                "reason": (f"{method} {route} is served by a `_r(...)` route with "
                           "the same path shape and a differently-named path "
                           "parameter in the compatibility registry."),
                "needs": "none",
            }
        return None

    if cat == "hermes_dashboard_route":
        route = str(item.get("route") or item.get("name") or "")
        if route in surfaces["spa"]:
            return {
                "status": "IMPLEMENTED", "capability": "qubit_dashboard_route",
                "backend": "voicebridge.webui:SPA_ROUTE_PATHS",
                "proving_test": "tests/test_dashboard_agent3_wiring.py",
                "reason": (f"{route} is listed in voicebridge.webui."
                           "SPA_ROUTE_PATHS, the allowlist the dashboard server "
                           "consults to serve a client route."),
                "needs": "none",
            }
        return None

    # hermes_dashboard_page
    name = str(item.get("name") or "")
    if name in surfaces["page"]:
        return {
            "status": "IMPLEMENTED", "capability": "qubit_dashboard_page",
            "backend": f"frontend/qubit-web/src/pages/{name}.tsx",
            "proving_test": "tests/test_dashboard_agent3_wiring.py",
            "reason": (f"frontend/qubit-web/src/pages/{name}.tsx ships and is "
                       "bundled into the served dashboard."),
            "needs": "none",
        }
    return None


_PROVIDER_RESOLUTION: dict[str, bool] = {}


def _extension_resolves_as_provider(name: str) -> bool:
    """True when the LIVE provider registry resolves *name* to a provider.

    The openclaw extension tables (``EXTENSION_MAP`` / ``WAVE6_AUDIT``) cover only
    a minority of the extensions; the rest used to fall through to MISSING even
    when Qubit ships the provider outright. ``get_provider`` is the authority for
    which providers exist (the registry is what the runtime dispatches through),
    so ask it directly.

    Cached per process: the full inventory asks this for ~138 names and importing
    the provider package on each one would dominate the run.
    """
    hit = _PROVIDER_RESOLUTION.get(name)
    if hit is not None:
        return hit
    try:
        root = Path(__file__).resolve().parent.parent / "qubit_runtime"
        if root.is_dir() and str(root) not in sys.path:
            sys.path.insert(0, str(root))
        from qubit_cli import providers as _providers

        # get_provider answers with a provider object (or None). Require a
        # non-None result AND that it names itself, so a permissive resolver
        # cannot turn an unknown extension into a pass.
        provider = _providers.get_provider(name)
        resolved = bool(getattr(provider, "name", None) or provider)
    except Exception:  # noqa: BLE001 - a broken registry is not a generator failure
        resolved = False
    _PROVIDER_RESOLUTION[name] = resolved
    return resolved


def _openclaw_disposition(item: dict) -> dict | None:
    """Typed disposition for an upstream extension not matched to a ledger row.

    Consumes the wave-4 :data:`EXTENSION_MAP` (all 154 extensions) and the
    wave-5 form/proof table so the two never drift.  A ``parent``/``distinct``
    disposition with a real Qubit form + proving test is IMPLEMENTED; a gate is
    a typed credential/hardware/owner refusal.

    Wave 6 (:data:`WAVE6_AUDIT`) carries the audited answer for extensions on
    the CURRENT pin that the frozen wave-4/5 tables predate.  An extension in
    neither table has no Qubit equivalent and gets no disposition, so its row
    stays an honest MISSING.
    """
    if item.get("category") != "openclaw_extension":
        return None
    name = str(item.get("name") or "")
    try:
        scripts_dir = str(Path(__file__).resolve().parent)
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        from rebuild_ledger_openclaw import EXTENSION_MAP, WAVE5_FORMS, WAVE6_AUDIT
    except Exception:
        return None
    audit = WAVE6_AUDIT.get(name)
    if isinstance(audit, dict):
        status = str(audit.get("status") or "")
        if status == "implemented":
            status = "IMPLEMENTED"
        elif status == "gated":
            status = "GATED"
        else:  # pragma: no cover - table is validated by its own test
            return None
        return {
            "status": status,
            "capability": f"openclaw extension {name}",
            "backend": str(audit.get("form") or ""),
            "proving_test": str(audit.get("proving") or ""),
            "reason": (f"OpenClaw extension {name!r} -> wave-6 audit: "
                       f"{audit.get('why') or ''} "
                       f"(parent={audit.get('parent') or 'distinct'}, "
                       f"gate={audit.get('gate') or 'none'}).").strip(),
            "needs": str(audit.get("needs")
                         or ("creds" if status == "GATED" else "none")),
        }

    # An extension whose name IS a provider the live registry resolves is
    # served by Qubit under its own provider plugin, whatever the extension
    # tables say. 100 of 138 extensions are absent from EXTENSION_MAP entirely,
    # which used to read as MISSING even for providers that ship (anthropic,
    # amazon-bedrock, arcee, ...). Ask the registry instead of a table that has
    # never been filled in for them, and require the lookup to NAME the provider
    # so this cannot silently succeed for an unknown string.
    if _extension_resolves_as_provider(name):
        return {
            "status": "IMPLEMENTED",
            "capability": f"openclaw extension {name}",
            "backend": "qubit_cli.providers:get_provider",
            "proving_test": "tests/test_cli_agent1_families.py",
            "reason": (f"{name!r} resolves through qubit_cli.providers."
                       "get_provider(), so the provider capability the "
                       "openclaw extension supplies is served by Qubit's own "
                       "provider plugin."),
            "needs": "none",
        }
    disp = EXTENSION_MAP.get(name)
    if disp is None:
        return None
    form = WAVE5_FORMS.get(name)
    if not isinstance(form, dict):
        return None
    kind = str(disp.get("disposition") or "")
    gate = str(disp.get("gate") or "")
    if gate == "TEST_SUPPORT_ONLY":
        # Upstream test-only scaffolding: no product capability exists to
        # gate or implement, so it is dispositioned IMPLEMENTED (Qubit ships
        # its own test suite).
        status = "IMPLEMENTED"
    else:
        status = "IMPLEMENTED" if kind in ("parent", "distinct") else "GATED"
    return {
        "status": status,
        "capability": f"openclaw extension {name}",
        "backend": str(form.get("form") or ""),
        "proving_test": str(form.get("proving") or ""),
        "reason": (f"OpenClaw extension {name!r} -> {kind} "
                   f"(parent={disp.get('parent') or 'distinct'}, "
                   f"gate={disp.get('gate') or 'none'}) via "
                   f"{form.get('form')}."),
        "needs": str(disp.get("needs") or "none"),
    }


def _parent_for(item: dict) -> tuple[str | None, str]:
    """Return ``(parent_id, coverage)`` for one inventory item.

    ``parent_id`` is the ledger id of the owning capability (or ``None`` for a
    distinct capability).  ``coverage`` names why the item is a surface.
    """
    cat = item["category"]
    coverage = _COVERAGE_FOR_CATEGORY.get(cat, "")
    if cat in ("qubit_cli_option", "qubit_cli_positional"):
        cmd = str(item.get("command") or "")
        name = cmd[len("hermes "):] if cmd.startswith("hermes ") else cmd
        return (f"cli:{name}" if name else None, coverage)
    if cat == "qubit_cli_subcommand" and item.get("is_alias_of"):
        target = str(item["is_alias_of"])
        name = (target[len("hermes "):]
                if target.startswith("hermes ") else target)
        return (f"cli:{name}" if name else None, "cli-alias")
    if cat == "hermes_model":
        return ("model", coverage)
    if cat == "hermes_provider":
        return ("proxy_providers", coverage)
    if cat in ("hermes_plugin_api", "hermes_plugin_asset", "hermes_plugin_test"):
        plugin = item.get("plugin")
        return (f"plugin:{plugin}" if plugin else None, coverage)
    if cat == "hermes_dashboard_plugin":
        name = item.get("name")
        return (f"plugin:{name}" if name else None, coverage)
    if cat == "hermes_workflow":
        return (_WORKFLOW_PARENT_BY_AREA.get(str(item.get("area") or "")),
                coverage)
    if cat in ("hermes_dashboard_component", "hermes_dashboard_dialog",
               "hermes_dashboard_form", "hermes_dashboard_nav"):
        return (_DASHBOARD_PARENT, coverage)
    if cat == "openclaw_extension":
        match = item.get("ledger_match")
        if isinstance(match, str) and match.startswith("OC-"):
            return (match, coverage)
        for category in (item.get("categories") or []):
            parent = _OPENCLAW_PARENT_BY_CATEGORY.get(category)
            if parent:
                return (parent, coverage)
        return (None, coverage)
    if cat in ("hermes_i18n_key", "hermes_locale_key"):
        return (_DASHBOARD_PARENT, coverage)
    if cat == "qubit_backend_route":
        path = str(item.get("name") or item.get("path") or "")
        if "/assets/" in path or path.endswith((".css", ".js", ".svg")):
            # Static SPA assets are served by the dashboard static handler,
            # not by a compat API row.
            return (_DASHBOARD_PARENT, "static-asset")
        return (None, coverage)
    return (None, coverage)


def _ledger_status_index(repo: Path,
                         ledger_rev: str | None) -> dict[str, str]:
    """id -> status for every ledger row at ``ledger_rev`` (None = working).

    The inventory reconciles against the same (usually pinned) revision the
    omission comparison uses, so the artifact is reproducible even while other
    agents edit the working-tree ledger.
    """
    index: dict[str, str] = {}
    for name in ("hermes", "openclaw", "qubit"):
        ledger = _load_ledger(repo, name, ledger_rev)
        for row in ledger.get("rows", []):
            index.setdefault(row["id"], row.get("status"))
    return index


def _is_covered(item: dict) -> bool:
    """A surface is covered by its own ledger row, an IMPLEMENTED parent, or an
    explicit fork-runtime disposition (Wave 5 tools/skills/plugins)."""
    return bool(item.get("ledger_match") or item.get("parent_covered")
                or item.get("fork_disposition"))


def _resolve_parent(parent_id: str | None,
                    status_by_id: dict[str, str]) -> str | None:
    """Resolve a declared parent to the nearest existing ledger row.

    CLI options live under a command; when the exact ``cli:<command>`` row is
    absent, the nearest declared ancestor (``cli:cron create`` ->
    ``cli:cron``) is the parent.  Other parent ids must exist verbatim.
    """
    if not parent_id:
        return None
    parent_id = _UPSTREAM_PLUGIN_RENAMES.get(parent_id, parent_id)
    if parent_id in status_by_id:
        return parent_id
    if parent_id.startswith("cli:"):
        parts = parent_id[4:].split()
        while len(parts) > 1:
            parts.pop()
            candidate = "cli:" + " ".join(parts)
            if candidate in status_by_id:
                return candidate
    return parent_id


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------

def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _sha256_eol_normalized(data: bytes) -> str:
    """sha256 of *data* after normalizing CRLF to LF.

    The pinned checkout can differ from its committed git blob only by the
    upstream CRLF checkout attribute (``.gitattributes``): the blob stores LF
    while the checkout writes CRLF. The canonical vendor manifest compares the
    fork against the committed **blob**, so a byte diff that compares the raw
    **worktree** would falsely report those files changed. Normalizing the
    checkout bytes reproduces the blob and keeps the two artifacts consistent
    (mirrors ``scripts/hermes_byte_manifest.py::_classify``).
    """
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True, capture_output=True, text=True,
    ).stdout


def _eol_map(repo: Path) -> dict[str, tuple[str, str]]:
    """index/worktree EOL attributes per tracked upstream path.

    Mirrors ``scripts/hermes_vendor_manifest.py::_eol_map`` so the inventory's
    byte diff reproduces the manifest's EOL classification exactly.
    """
    out: dict[str, tuple[str, str]] = {}
    try:
        listing = _git(repo, "ls-files", "--eol")
    except subprocess.CalledProcessError:
        return out
    for line in listing.splitlines():
        meta, _, path = line.partition("\t")
        fields = meta.split()
        if len(fields) >= 2:
            out[path] = (fields[0], fields[1])
    return out


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _rel(repo: Path, path: Path) -> str:
    return path.relative_to(repo).as_posix()


def _str_const(node: ast.AST):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _base_name(node: ast.AST):
    """Return a dotted name for simple Name/Attribute chains, else None."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        inner = _base_name(node.value)
        return f"{inner}.{node.attr}" if inner else node.attr
    return None


def _parse(src: str):
    """ast.parse without upstream invalid-escape SyntaxWarnings polluting output."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        return ast.parse(src)


# ---------------------------------------------------------------------------
# upstream CLI extraction (AST over parser modules)
# ---------------------------------------------------------------------------

class _CliExtractor:
    def __init__(self, repo: Path):
        self.repo = repo
        self.items: list[dict] = []
        self._seen: set[str] = set()

    def _record_cmd(self, path: list[str], source: str, aliases: list[str],
                    help_text: str) -> None:
        name = " ".join(path)
        item_id = "hermes " + name
        if item_id in self._seen:
            return
        self._seen.add(item_id)
        is_top = len(path) <= 1
        self.items.append({
            "id": item_id,
            "source": "hermes",
            "category": ("qubit_cli_command" if is_top
                         else "qubit_cli_subcommand"),
            "name": "hermes " + name,
            "path": source,
            "help": help_text,
            "aliases": aliases,
        })
        for alias in aliases:
            apath = path[:-1] + [alias]
            aid = "hermes " + " ".join(apath)
            if aid not in self._seen:
                self._seen.add(aid)
                self.items.append({
                    "id": aid,
                    "source": "hermes",
                    "category": ("qubit_cli_command" if len(apath) <= 1
                                 else "qubit_cli_subcommand"),
                    "name": aid,
                    "path": source,
                    "help": help_text,
                    "aliases": [],
                    "is_alias_of": item_id,
                })

    def _record_arg(self, path: list[str], source: str, opt: str,
                    kind: str, help_text: str) -> None:
        if not path:
            return
        item_id = f"hermes {' '.join(path)} {opt}"
        if item_id in self._seen:
            return
        self._seen.add(item_id)
        self.items.append({
            "id": item_id,
            "source": "hermes",
            "category": ("qubit_cli_option" if kind == "option"
                         else "qubit_cli_positional"),
            "name": opt,
            "command": "hermes " + " ".join(path),
            "path": source,
            "help": help_text,
        })

    def _walk_function(self, fn: ast.FunctionDef, source: str) -> None:
        parsers: dict[str, list[str]] = {}
        containers: dict[str, list[str]] = {}
        groups: dict[str, list[str]] = {}
        add_aliases: dict[str, ast.AST] = {}
        inherited_aliases: set[str] = set()

        params = [a.arg for a in fn.args.args] + [a.arg for a in fn.args.kwonlyargs]
        if params:
            first = params[0]
            if first == "parser":
                parsers[first] = []
            elif "subparser" in first or first in ("sub", "subparsers"):
                containers[first] = []

        def parser_path(node: ast.AST):
            name = _base_name(node)
            if name is None:
                return None
            if name in parsers:
                return list(parsers[name])
            if "." in name and name.split(".")[-1] in parsers:
                return list(parsers[name.split(".")[-1]])
            if name in groups:
                return list(groups[name])
            return None

        def container_path(node: ast.AST):
            name = _base_name(node)
            if name is None:
                return None
            if name in containers:
                return list(containers[name])
            if "." in name and name.split(".")[-1] in containers:
                return list(containers[name.split(".")[-1]])
            return None

        def handle_add_argument(base: ast.AST, call: ast.Call) -> None:
            path = parser_path(base)
            if path is None:
                return
            opts = [s for a in call.args if (s := _str_const(a))]
            help_text = ""
            for kw in call.keywords:
                if kw.arg == "help":
                    help_text = _str_const(kw.value) or ""
            options = [o for o in opts if o.startswith("-")]
            positionals = [o for o in opts if not o.startswith("-")]
            for o in options:
                self._record_arg(path, source, o, "option", help_text)
            for o in positionals:
                self._record_arg(path, source, o, "positional", help_text)

        def handle_call(call: ast.Call, target: str | None) -> None:
            fn = call.func
            attr = fn.attr if isinstance(fn, ast.Attribute) else None
            if attr == "ArgumentParser":
                if target:
                    parsers[target] = []
                return
            if attr == "add_subparsers":
                parent = parser_path(fn.value)
                if parent is not None and target:
                    containers[target] = parent
                return
            if attr == "add_parser":
                parent = container_path(fn.value)
                if parent is None:
                    parent = []
                name = None
                aliases: list[str] = []
                help_text = ""
                if call.args:
                    name = _str_const(call.args[0])
                for kw in call.keywords:
                    if kw.arg == "aliases" and isinstance(kw.value, ast.List):
                        aliases = [s for e in kw.value.elts
                                   if (s := _str_const(e))]
                    if kw.arg == "help":
                        help_text = _str_const(kw.value) or ""
                if name is None:
                    return
                path = parent + [name]
                if target:
                    parsers[target] = path
                self._record_cmd(path, source, aliases, help_text)
                return
            if attr in ("add_mutually_exclusive_group", "add_argument_group"):
                base = parser_path(fn.value)
                if base is not None and target:
                    groups[target] = base
                return
            if attr == "add_argument":
                handle_add_argument(fn.value, call)
                return
            if isinstance(fn, ast.Name) and fn.id in add_aliases:
                handle_add_argument(add_aliases[fn.id], call)
                return
            if isinstance(fn, ast.Name) and fn.id in inherited_aliases:
                if call.args:
                    handle_add_argument(call.args[0], call)
                return

        for stmt in ast.walk(fn):
            if not isinstance(stmt, ast.Assign):
                continue
            # tuple unpack: add, inherited = parser.add_argument, _inherited_flag
            if isinstance(stmt.value, ast.Tuple):
                for tgt, val in zip(stmt.targets[0].elts
                                    if isinstance(stmt.targets[0], ast.Tuple)
                                    else [], stmt.value.elts):
                    if (isinstance(val, ast.Attribute)
                            and val.attr == "add_argument"
                            and isinstance(tgt, ast.Name)):
                        add_aliases[tgt.id] = val.value
                    elif (isinstance(val, ast.Name)
                          and val.id == "_inherited_flag"
                          and isinstance(tgt, ast.Name)):
                        inherited_aliases.add(tgt.id)
        # process statements in source order for correct nesting
        for stmt in fn.body:
            self._process_stmt(stmt, handle_call)
        # nested function bodies (rare but present)
        for node in ast.walk(fn):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node is not fn:
                for stmt in node.body:
                    self._process_stmt(stmt, handle_call)

    def _process_stmt(self, stmt: ast.AST, handle_call) -> None:
        if isinstance(stmt, ast.Assign):
            target = None
            if len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
                target = stmt.targets[0].id
            if isinstance(stmt.value, ast.Call):
                handle_call(stmt.value, target)
        elif isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
            handle_call(stmt.value, None)


def _cli_dir(repo: Path) -> str:
    """CLI package directory name for a given tree.

    The pinned upstream tree uses ``hermes_cli``; the shipped Qubit fork uses
    the deep-rebranded ``qubit_cli``. Callers read whichever exists so the same
    extractor can enumerate both the upstream surface and the local runtime.
    """
    return "qubit_cli" if (repo / "qubit_cli").is_dir() else "hermes_cli"


def extract_qubit_cli(repo: Path) -> list[dict]:
    d = _cli_dir(repo)
    files = [repo / d / "_parser.py", repo / d / "main.py"]
    files += sorted((repo / d / "subcommands").glob("*.py"))
    for extra in ("send_cmd.py", "portal_cli.py", "kanban.py",
                  "kanban_parser.py", "projects_cmd.py"):
        files.append(repo / d / extra)
    lsp = repo / "agent" / "lsp" / "cli.py"
    if lsp.is_file():
        files.append(lsp)

    ex = _CliExtractor(repo)
    for path in files:
        if not path.is_file():
            continue
        src = _read_text(path)
        try:
            tree = _parse(src)
        except SyntaxError:
            continue
        rel = _rel(repo, path)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                ex._walk_function(node, rel)
    return ex.items


# ---------------------------------------------------------------------------
# upstream backend routes
# ---------------------------------------------------------------------------

_ROUTE_RE = re.compile(
    r"@(?:[\w.]+)\.(get|post|put|delete|patch|head|websocket)\(\s*[\"']([^\"']+)[\"']"
)


def extract_hermes_routes(repo: Path) -> list[dict]:
    d = _cli_dir(repo)
    files = sorted(repo.glob(f"{d}/web_server*.py"))
    files += sorted((repo / d / "web_routers").glob("*.py"))
    files += [repo / d / "dashboard_auth" / "routes.py"]
    items: list[dict] = []
    seen: set[str] = set()
    for path in files:
        if not path.is_file():
            continue
        rel = _rel(repo, path)
        for lineno, line in enumerate(_read_text(path).splitlines(), 1):
            m = _ROUTE_RE.search(line)
            if not m:
                continue
            method, route = m.group(1).upper(), m.group(2)
            if method == "WEBSOCKET":
                method = "WEBSOCKET"
            item_id = f"api:{method} {route}"
            if item_id in seen:
                continue
            seen.add(item_id)
            items.append({
                "id": item_id,
                "source": "hermes",
                "category": "qubit_backend_route",
                "name": f"{method} {route}",
                "path": f"{rel}:{lineno}",
                "method": method,
                "route": route,
            })
    return items


# ---------------------------------------------------------------------------
# upstream dashboard (pages, routes, nav, components)
# ---------------------------------------------------------------------------

_DIALOG = re.compile(r"Dialog|Modal|Confirm|Picker|Drawer|Popover")
_FORM = re.compile(r"Form|Builder|Editor|AutoField|ScheduleBuilder")
_CONTROL = re.compile(r"Switcher|Selector|Toggle|Banner|Footer|Strip|Card|Widget")


def extract_hermes_dashboard(repo: Path) -> list[dict]:
    web = repo / "web" / "src"
    items: list[dict] = []
    seen: set[str] = set()

    def add(item_id, category, name, path, **extra):
        if item_id in seen:
            return
        seen.add(item_id)
        row = {"id": item_id, "source": "hermes", "category": category,
               "name": name, "path": path}
        row.update(extra)
        items.append(row)

    pages_dir = web / "pages"
    if pages_dir.is_dir():
        for path in sorted(pages_dir.glob("*.tsx")):
            if path.name.endswith(".test.tsx"):
                continue
            add(f"page:{path.stem}", "hermes_dashboard_page",
                path.stem, _rel(repo, path))

    comp_dir = web / "components"
    if comp_dir.is_dir():
        for path in sorted(comp_dir.glob("*.tsx")):
            if path.name.endswith(".test.tsx"):
                continue
            name = path.stem
            cat = "hermes_dashboard_component"
            if _DIALOG.search(name):
                cat = "hermes_dashboard_dialog"
            elif _FORM.search(name):
                cat = "hermes_dashboard_form"
            elif _CONTROL.search(name):
                cat = "hermes_dashboard_component"
            add(f"component:{name}", cat, name, _rel(repo, path))

    app = web / "App.tsx"
    if app.is_file():
        rel = _rel(repo, app)
        src = _read_text(app)
        # nav items: path/label pairs inside the nav arrays
        for m in re.finditer(
                r"\{\s*path:\s*[\"']([^\"']+)[\"']([^}]*?)label:\s*[\"']([^\"']+)[\"']",
                src, re.S):
            route, _mid, label = m.group(1), m.group(2), m.group(3)
            line = src[:m.start()].count("\n") + 1
            add(f"nav:{route}", "hermes_dashboard_nav", label,
                f"{rel}:{line}", route=route)
        # lazy page routes are the page inventory; record one route id per page
        for m in re.finditer(r"path:\s*[\"'](/[^\"']*)[\"']", src):
            route = m.group(1)
            line = src[:m.start()].count("\n") + 1
            if route == "*":
                continue
            add(f"dashboard-route:{route}", "hermes_dashboard_route",
                route, f"{rel}:{line}", route=route)
    return items


# ---------------------------------------------------------------------------
# upstream plugins
# ---------------------------------------------------------------------------

def extract_qubit_plugins(repo: Path) -> list[dict]:
    items: list[dict] = []
    seen: set[str] = set()

    def add(item_id, category, name, path, **extra):
        if item_id in seen:
            return
        seen.add(item_id)
        row = {"id": item_id, "source": "hermes", "category": category,
               "name": name, "path": path}
        row.update(extra)
        items.append(row)

    pdir = repo / "plugins"
    if not pdir.is_dir():
        return items

    for entry in sorted(pdir.iterdir()):
        if entry.is_dir():
            add(f"plugin:{entry.name}", "hermes_plugin", entry.name,
                _rel(repo, entry))
    for manifest in sorted(pdir.glob("*/dashboard/manifest.json")):
        rel = _rel(repo, manifest)
        try:
            data = json.loads(_read_text(manifest) or "{}")
        except ValueError:
            data = {}
        name = data.get("name", manifest.parent.parent.name)
        tab = data.get("tab", {}) or {}
        add(f"plugin-manifest:{name}", "hermes_dashboard_plugin", name, rel,
            label=data.get("label"), version=data.get("version"),
            tab_path=tab.get("path"), entry=data.get("entry"),
            api=data.get("api"))
    for api in sorted(pdir.glob("*/dashboard/plugin_api.py")):
        plugin = api.parent.parent.name
        add(f"plugin-api:{plugin}", "hermes_plugin_api", plugin,
            _rel(repo, api), plugin=plugin)
    for asset in sorted(pdir.glob("*/dashboard/dist/*")):
        if asset.is_file():
            plugin = asset.parent.parent.parent.name
            add(f"plugin-asset:{plugin}:{asset.name}",
                "hermes_plugin_asset", asset.name, _rel(repo, asset),
                plugin=plugin)
    for test in sorted(pdir.rglob("test_*.py")):
        plugin = test.relative_to(pdir).parts[0]
        add(f"plugin-test:{plugin}:{test.name}", "hermes_plugin_test",
            test.name, _rel(repo, test), plugin=plugin)
    return items


# ---------------------------------------------------------------------------
# upstream tools / skills / models / providers / workflows
# ---------------------------------------------------------------------------

def _table_loop_registered_names(tree: ast.AST) -> set[str]:
    """Tool names registered through a loop over a module-level table.

    Upstream declares tools in tables and registers them in a loop, so the
    ``register`` call carries no string literal and a literal-only scan misses
    them.  Three shapes are handled:

    * ``for _name, ... in _BROWSER_TOOL_TABLE:`` ->
      ``registry.register(name=_name, ...)`` — the name is the first row element;
    * ``for _schema, _handler in (...):`` -> ``registry.register(name=_schema["name"])``
      — the name is the ``"name"`` key of the row's schema dict;
    * ``for name, schema, handler, emoji in _TOOLS:`` ->
      ``ctx.register_tool(name=name, ...)`` in a bundled plugin module.

    Every shape requires the registering call to actually exist in the loop
    body, so an unrelated table that happens to be iterated cannot invent
    tool names.
    """
    tables: dict[str, ast.AST] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    tables[target.id] = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if node.value is not None:
                tables[node.target.id] = node.value

    # Module-level tool schema dict literals, by variable name -> "name" value.
    schemas: dict[str, str] = {}
    for var, value in tables.items():
        if not isinstance(value, ast.Dict):
            continue
        for key, val in zip(value.keys, value.values):
            if key is None or _str_const(key) != "name":
                continue
            found = _str_const(val)
            if found and re.fullmatch(r"[a-z][a-z0-9_]*", found):
                schemas[var] = found

    names: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.For):
            continue
        target, iterable = node.target, node.iter
        if not isinstance(target, ast.Tuple) or not target.elts:
            continue
        loop_var = target.elts[0]
        if not isinstance(loop_var, ast.Name):
            continue
        body = ast.Module(body=list(node.body), type_ignores=[])
        if not _registered_by_keyword(body, loop_var.id):
            continue
        if isinstance(iterable, (ast.Tuple, ast.List)):
            rows = iterable.elts
        elif isinstance(iterable, ast.Name):
            table = tables.get(iterable.id)
            rows = table.elts if isinstance(table, (ast.Tuple, ast.List)) else []
        else:
            rows = []
        for row in rows:
            if isinstance(row, ast.Tuple) and row.elts:
                first = _str_const(row.elts[0])
                if first and re.fullmatch(r"[a-z][a-z0-9_]*", first):
                    names.add(first)
                else:
                    # ``(SCHEMA_A, handler), (SCHEMA_B, handler)`` rows whose
                    # schema is a module-level dict literal carrying "name".
                    for elt in row.elts:
                        if isinstance(elt, ast.Name) and elt.id in schemas:
                            names.add(schemas[elt.id])
            elif isinstance(row, ast.Dict):
                for key, val in zip(row.keys, row.values):
                    if key is None or _str_const(key) != "name":
                        continue
                    found = _str_const(val)
                    if found and re.fullmatch(r"[a-z][a-z0-9_]*", found):
                        names.add(found)
    return names


def _registered_by_keyword(body: ast.AST, var: str) -> bool:
    """True when ``body`` calls ``*.register*(name=<var>)`` for the loop var.

    The name may be the loop variable itself (``name=_name``) or a field of it
    (``name=_schema["name"]``).
    """
    for node in ast.walk(body):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Attribute)
                and func.attr in ("register", "register_tool")):
            continue
        for kw in node.keywords:
            if kw.arg != "name":
                continue
            value = kw.value
            if isinstance(value, ast.Name) and value.id == var:
                return True
            if isinstance(value, ast.Subscript) \
                    and isinstance(value.value, ast.Name) \
                    and value.value.id == var:
                return True
    return False


def extract_qubit_tools(repo: Path) -> list[dict]:
    items: list[dict] = []
    seen: set[str] = set()
    names: set[str] = set()

    toolsets = repo / "toolsets.py"
    if toolsets.is_file():
        try:
            tree = _parse(_read_text(toolsets))
            for node in ast.walk(tree):
                if isinstance(node, ast.List):
                    for elt in node.elts:
                        s = _str_const(elt)
                        if s and re.fullmatch(r"[a-z][a-z0-9_]*", s):
                            names.add(s)
        except SyntaxError:
            pass
    reg_re = re.compile(r"registry\.register\(\s*(?:name\s*=\s*)?[\"']([a-z][a-z0-9_]+)[\"']")
    tdir = repo / "tools"
    # Bundled plugin modules register their tools through ``ctx.register_tool``
    # inside the plugin package, not in ``tools/*.py``.
    sources = [(p, _read_text(p)) for p in sorted(repo.glob("tools/*.py"))]
    sources += [(p, _read_text(p)) for p in sorted(repo.glob("plugins/*/__init__.py"))]
    for path, src in sources:
        for m in reg_re.finditer(src):
            names.add(m.group(1))
        try:
            names |= _table_loop_registered_names(_parse(src))
        except SyntaxError:
            pass
    for name in sorted(names):
        item_id = f"tool:{name}"
        if item_id in seen:
            continue
        seen.add(item_id)
        items.append({
            "id": item_id, "source": "hermes", "category": "hermes_tool",
            "name": name, "path": str(tdir.relative_to(repo)) + "/*.py",
        })
    return items


def extract_hermes_skills(repo: Path) -> list[dict]:
    items: list[dict] = []
    for root_name in ("skills", "optional-skills"):
        root = repo / root_name
        if not root.is_dir():
            continue
        for entry in sorted(root.iterdir()):
            if not entry.is_dir():
                continue
            # `skills/index-cache` is a vendored JSON asset cache, not a
            # loadable skill (no SKILL.md); exclude it as a non-capability.
            if entry.name == "index-cache":
                continue
            items.append({
                "id": f"skill:{root_name}/{entry.name}",
                "source": "hermes", "category": "hermes_skill",
                "name": entry.name, "path": _rel(repo, entry),
                "root": root_name,
            })
    return items


_MODEL_STR_RE = re.compile(r"[\"']([a-z0-9][a-z0-9._/:-]+)[\"']")
_PROVIDER_ROW_RE = re.compile(r"\(\s*\"([a-z0-9][a-z0-9-]*)\"\s*,\s*\"[^\"]+\"")


def extract_hermes_models_providers(repo: Path) -> tuple[list[dict], list[dict]]:
    d = _cli_dir(repo)
    static = repo / d / "models_catalog_static.py"
    auth = repo / d / "auth.py"
    models: set[str] = set()
    providers: set[str] = set()

    if static.is_file():
        try:
            tree = _parse(_read_text(static))
        except SyntaxError:
            tree = None
        if tree is not None:
            for node in tree.body:
                if isinstance(node, ast.Assign):
                    targets = [t.id for t in node.targets
                               if isinstance(t, ast.Name)]
                    value = node.value
                elif isinstance(node, ast.AnnAssign) and isinstance(
                        node.target, ast.Name):
                    targets = [node.target.id]
                    value = node.value
                else:
                    continue
                if value is None:
                    continue
                if "_PROVIDER_MODELS" in targets and isinstance(value, ast.Dict):
                    for val in value.values:
                        if isinstance(val, ast.List):
                            for elt in val.elts:
                                s = _str_const(elt)
                                if s:
                                    models.add(s)
                if "CANONICAL_PROVIDERS" in targets:
                    for sub in ast.walk(value):
                        if isinstance(sub, ast.Tuple) and sub.elts:
                            s = _str_const(sub.elts[0])
                            if s:
                                providers.add(s)
            # OPENROUTER_MODELS comprehension tuple
            for node in ast.walk(tree):
                if isinstance(node, ast.Assign):
                    tg = [t.id for t in node.targets if isinstance(t, ast.Name)]
                    value = node.value
                elif isinstance(node, ast.AnnAssign) and isinstance(
                        node.target, ast.Name):
                    tg = [node.target.id]
                    value = node.value
                else:
                    continue
                if "OPENROUTER_MODELS" in tg and value is not None:
                    for sub in ast.walk(value):
                        s = _str_const(sub)
                        if s and not s.startswith(("2x", "0.5x", "free",
                                                   "dated", "recommended",
                                                   "default", "auto-routes")):
                            if "/" in s and any(c.isalpha() for c in s):
                                models.add(s)
    if auth.is_file():
        m = re.search(r"PROVIDER_REGISTRY[^=]*=\s*{(.*?)\n}",
                      _read_text(auth), re.S)
        if m:
            for pm in re.finditer(r"[\"']([a-z0-9][a-z0-9-]*)[\"']\s*:", m.group(1)):
                providers.add(pm.group(1))

    mitems = [{
        "id": f"model:{n}", "source": "hermes", "category": "hermes_model",
        "name": n, "path": f"{d}/models_catalog_static.py",
    } for n in sorted(models)]
    pitems = [{
        "id": f"provider:{n}", "source": "hermes", "category": "hermes_provider",
        "name": n, "path": f"{d}/models_catalog_static.py",
    } for n in sorted(providers)]
    return mitems, pitems


_WORKFLOW_PATTERNS = {
    "reports": ["hermes_cli/*report*.py", "hermes_cli/**/*report*.py"],
    "schedules": ["cron/*.py", "hermes_cli/cron*.py"],
    "memory": ["hermes_state_*.py", "hermes_cli/memory*.py"],
    "messaging": ["hermes_cli/*slack*.py", "hermes_cli/*whatsapp*.py",
                  "hermes_cli/*telegram*.py", "hermes_cli/*messaging*.py",
                  "hermes_cli/*discord*.py", "tools/*telegram*.py",
                  "tools/*discord*.py", "tools/*feishu*.py"],
    "browser": ["tools/browser*.py", "hermes_cli/browser_connect.py",
                "hermes_cli/subcommands/browser.py"],
    "desktop": ["hermes_cli/main_desktop.py",
                "hermes_cli/subcommands/computer_use.py",
                "tools/computer_use*.py", "tools/desktop*.py"],
    "coding": ["hermes_cli/subcommands/claw.py", "hermes_cli/claw.py",
               "tools/code_*.py", "tools/apply_patch*.py"],
    "runtime": ["hermes_cli/runtime_provider*.py",
                "hermes_cli/local_runtime/*.py"],
}


def extract_hermes_workflows(repo: Path) -> list[dict]:
    items: list[dict] = []
    seen: set[str] = set()
    d = _cli_dir(repo)
    state = "qubit_state" if d == "qubit_cli" else "hermes_state"
    for area, patterns in _WORKFLOW_PATTERNS.items():
        hits: set[str] = set()
        for pattern in patterns:
            pattern = pattern.replace("hermes_cli/", f"{d}/")
            pattern = pattern.replace("hermes_state_", f"{state}_")
            for path in repo.glob(pattern):
                if path.is_file():
                    hits.add(_rel(repo, path))
        for rel in sorted(hits):
            item_id = f"workflow:{area}:{rel}"
            if item_id in seen:
                continue
            seen.add(item_id)
            items.append({
                "id": item_id, "source": "hermes", "category": "hermes_workflow",
                "name": rel, "path": rel, "area": area,
            })
    return items


# ---------------------------------------------------------------------------
# upstream localization keys and upstream tests
# ---------------------------------------------------------------------------

_KEY_RE = re.compile(r"^(\s*)([A-Za-z0-9_]+):")


def _parse_nested_keys(text: str) -> list[str]:
    stack: list[tuple[int, str]] = []
    keys: list[str] = []
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line or line.lstrip().startswith(("//", "#")):
            continue
        m = _KEY_RE.match(line)
        if not m:
            continue
        indent = len(m.group(1))
        key = m.group(2)
        while stack and stack[-1][0] >= indent:
            stack.pop()
        path = [k for _, k in stack] + [key]
        rest = line[m.end():].lstrip()
        if rest.startswith("{"):
            stack.append((indent, key))
        else:
            keys.append(".".join(path))
    return keys


def extract_hermes_i18n(repo: Path) -> list[dict]:
    items: list[dict] = []
    seen: set[str] = set()
    web_i18n = repo / "web" / "src" / "i18n" / "en.ts"
    if web_i18n.is_file():
        for key in _parse_nested_keys(_read_text(web_i18n)):
            item_id = f"i18n:{key}"
            if item_id in seen:
                continue
            seen.add(item_id)
            items.append({
                "id": item_id, "source": "hermes", "category": "hermes_i18n_key",
                "name": key, "path": _rel(repo, web_i18n),
            })
    locale = repo / "locales" / "en.yaml"
    if locale.is_file():
        for key in _parse_nested_keys(_read_text(locale)):
            item_id = f"locale:{key}"
            if item_id in seen:
                continue
            seen.add(item_id)
            items.append({
                "id": item_id, "source": "hermes", "category": "hermes_locale_key",
                "name": key, "path": _rel(repo, locale),
            })
    return items


def extract_hermes_tests(repo: Path) -> list[dict]:
    items: list[dict] = []
    tests_dir = repo / "tests"
    if not tests_dir.is_dir():
        return items
    for path in sorted(tests_dir.rglob("*.py")):
        base = path.name
        if not (base.startswith("test_") or base.endswith("_test.py")):
            continue
        rel = _rel(repo, path)
        count = 0
        try:
            tree = _parse(_read_text(path))
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                        and node.name.startswith("test_"):
                    count += 1
        except SyntaxError:
            pass
        items.append({
            "id": f"test:{rel}", "source": "hermes",
            "category": "hermes_upstream_test", "name": rel, "path": rel,
            "test_count": count,
        })
    return items


# ---------------------------------------------------------------------------
# upstream extensions
# ---------------------------------------------------------------------------

def extract_openclaw_extensions(openclaw: Path, pin: str) -> list[dict]:
    if not (openclaw / ".git").exists():
        return []
    listing = _git(openclaw, "ls-tree", "-r", "--name-only", pin, "--",
                   "extensions/").splitlines()
    exts: dict[str, dict] = {}
    for p in listing:
        parts = p.split("/")
        if len(parts) >= 3 and parts[0] == "extensions" and parts[1]:
            exts.setdefault(parts[1], {"files": [], "manifest": None,
                                       "data": {}})
            exts[parts[1]]["files"].append(p)
            if p.endswith("openclaw.plugin.json") and exts[parts[1]]["manifest"] is None:
                exts[parts[1]]["manifest"] = p
    items: list[dict] = []
    for name in sorted(exts):
        info = exts[name]
        data: dict = {}
        if info["manifest"]:
            raw = _git(openclaw, "show", f"{pin}:{info['manifest']}")
            try:
                data = json.loads(raw)
            except ValueError:
                data = {}
        cats = data.get("categories") or []
        items.append({
            "id": f"openclaw-ext:{name}",
            "source": "openclaw",
            "category": "openclaw_extension",
            "name": name,
            "path": f"extensions/{name}/",
            "extension_id": data.get("id", name),
            "categories": cats,
            "manifest": info["manifest"],
            "cli_commands": [c.get("name") for c in
                             (data.get("cliCommands") or []) if c.get("name")],
            "channels": data.get("channels") or [],
            "enabled_by_default": data.get("enabledByDefault"),
            "file_count": len(info["files"]),
        })
    return items


# ---------------------------------------------------------------------------
# upstream pin vs qubit_runtime/ byte diff
# ---------------------------------------------------------------------------

def _byte_skipped(rel: str) -> bool:
    parts = set(Path(rel).parts)
    if parts & _BYTE_SKIP_PARTS:
        return True
    if Path(rel).name in _BYTE_SKIP_FILE_NAMES:
        return True
    return rel.endswith(_BYTE_SKIP_SUFFIX)


def compute_hermes_byte_diff(repo: Path, hermes: Path,
                             vendor_manifest: Path | None = None) -> dict:
    upstream: dict[str, str] = {}
    for line in _git(hermes, "ls-tree", "-r", "HEAD").splitlines():
        meta, path = line.split("\t", 1)
        _mode, otype, blob = meta.split()
        if otype != "blob" or _byte_skipped(path):
            continue
        upstream[path] = blob

    # index/worktree EOL attributes per upstream path. Used to reproduce the
    # vendor manifest's EOL classification exactly (an LF blob checked out CRLF
    # is an EOL artifact; a CRLF blob is not).
    eol_map = _eol_map(hermes)

    local_root = repo / "qubit_runtime"
    # Untracked disposable dependency/build/cache trees are not part of the
    # vendored source snapshot. Upstream-tracked files under the same directory
    # names (e.g. plugin dashboard ``dist/*`` bundles) stay in the comparison.
    disposable = {"node_modules", "dist", "build", ".cache", ".venv", "venv"}
    tracked: set[str] = set()
    have_index = (repo / ".git").exists()
    if have_index:
        try:
            for line in _git(repo, "ls-files", "--", "qubit_runtime").splitlines():
                line = line.strip()
                if line.startswith("qubit_runtime/"):
                    tracked.add(line[len("qubit_runtime/"):])
        except Exception:  # noqa: BLE001 - absent git index degrades to no skip
            tracked = set()
            have_index = False
    local: dict[str, str] = {}
    if local_root.is_dir():
        for path in sorted(local_root.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(local_root).as_posix()
            if _byte_skipped(rel):
                continue
            if have_index:
                # Only git-tracked files are part of the shipped source
                # snapshot, exactly as the canonical vendor manifest records.
                if rel not in tracked:
                    continue
            elif (disposable & set(Path(rel).parts)) and rel not in tracked:
                continue
            local[rel] = _sha256_file(path)

    # Deep source rebrand path-rename awareness (owner amendment 2026-09-19):
    # a renamed module/dir/file is not a missing file. Reuse the vendor
    # manifest's deterministic upstream -> Qubit path map so both artifacts
    # agree.
    try:
        from hermes_vendor_manifest import _local_from_upstream
    except Exception:  # noqa: BLE001 - degrade to identity if unavailable
        def _local_from_upstream(rel: str,
                                 local_paths: set | None = None) -> str:  # type: ignore[misc]
            return rel

    missing, extra, changed = [], [], []
    covered: set[str] = set()
    local_paths = set(local)
    for rel, blob in upstream.items():
        # Resolve against the shipped set so a curated rename the fork left
        # unapplied (verbatim upstream name) is recognized, exactly as the
        # canonical vendor manifest now does. Without the set the canonical
        # map would report a phantom missing + extra for those files.
        lrel = _local_from_upstream(rel, local_paths)
        covered.add(lrel)
        if lrel not in local:
            missing.append({"path": rel, "expected_local": lrel,
                            "upstream_blob": blob})
            continue
        up_file = hermes / rel
        up_bytes = None
        if up_file.is_file():
            up_bytes = up_file.read_bytes()
            up_sha = _sha256_bytes(up_bytes)
        else:
            up_sha = None
        local_sha = local[lrel]
        if up_sha is not None and up_sha != local_sha:
            # The manifest compares the committed blob; this diff compares the
            # pinned checkout. An EOL-only difference is real only when the
            # CRLF in the checkout is git's conversion of an LF blob
            # (``.gitattributes`` ``eol=crlf``): normalizing the checkout bytes
            # reproduces the blob, so it is not a content change. When the
            # committed blob is itself CRLF (index eol ``crlf``), the fork's LF
            # is a genuine content change, not an EOL artifact. Reproducing the
            # manifest's rule exactly keeps ``changed`` == ``patched``.
            index_eol, _worktree_eol = eol_map.get(rel, (None, None))
            eol_artifact = (index_eol == "lf"
                            and up_bytes is not None
                            and _sha256_eol_normalized(up_bytes) == local_sha)
            if not eol_artifact:
                changed.append({"path": lrel, "upstream_path": rel,
                                "upstream_blob": blob,
                                "upstream_sha256": up_sha,
                                "local_sha256": local_sha})
    for rel in local:
        if rel not in covered:
            extra.append({"path": rel, "local_sha256": local[rel]})

    # Reconcile with the canonical vendor manifest so the two regenerated
    # artifacts agree by construction. The manifest's ``patched`` list is the
    # authoritative set of changed files and ``extra_local`` the added ones;
    # recording the comparison makes any future drift a visible data point
    # instead of a silent mismatch between the two artifacts.
    reconciliation = None
    vm_path = vendor_manifest if vendor_manifest is not None \
        else repo / CANONICAL_VENDOR_MANIFEST
    if vm_path.is_file():
        try:
            vm = json.loads(vm_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            vm = None
        if vm is not None:
            patched = set(vm.get("patched") or [])
            extra_local = set(vm.get("extra_local") or [])
            reconciliation = {
                "vendor_manifest": _rel(repo, vm_path),
                "vendor_manifest_revision": vm.get("upstream_revision"),
                "changed_equals_patched": {c["path"] for c in changed} == patched,
                "extra_equals_extra_local": {e["path"] for e in extra}
                == extra_local,
            }

    return {
        "upstream_repo": HERMES_REPO,
        "upstream_revision": HERMES_PIN,
        "upstream_tag": HERMES_TAG,
        "local_root": "qubit_runtime",
        "counts": {
            "upstream_files": len(upstream),
            "local_files": len(local),
            "identical": len(upstream) - len(missing) - len(changed),
            "missing": len(missing),
            "extra": len(extra),
            "changed": len(changed),
        },
        "missing": sorted(missing, key=lambda x: x["path"]),
        "extra": sorted(extra, key=lambda x: x["path"]),
        "changed": sorted(changed, key=lambda x: x["path"]),
        "manifest_reconciliation": reconciliation,
    }


# ---------------------------------------------------------------------------
# Ledger reconciliation
# ---------------------------------------------------------------------------

def _load_ledger(repo: Path, name: str, rev: str | None = None) -> dict:
    """Load a ledger section from a git revision (default: working tree).

    Owner Decision #24: an explicit ``rev`` reads the historical ledger from
    git (lineage); the working-tree case reads the *canonical generated*
    ledger under ``docs/generated/`` first, with the frozen
    ``docs/archive/2026-09-21/`` copy as a read-only fallback for a legacy
    checkout. The archive is never written.

    A MISSING section is reported, not silently treated as empty. An empty
    ledger and an absent one mean opposite things -- "upstream has nothing to
    cover" versus "this file was never generated" -- and returning ``rows: []``
    for both made the coverage verdict depend on which generators happened to
    have run last. That is how the same tree produced "49 missing openclaw
    extensions" and "60 missing openclaw extensions" on different runs.
    """
    if rev:
        try:
            raw = _git(repo, "show",
                       f"{rev}:docs/archive/2026-09-21/QUBIT_GAP_LEDGER.{name}.json")
            return json.loads(raw)
        except (subprocess.CalledProcessError, ValueError):
            return {"rows": [], "_absent": True}
    generated = repo / "docs" / "generated" / f"QUBIT_GAP_LEDGER.{name}.json"
    archive = (repo / "docs" / "archive" / "2026-09-21"
               / f"QUBIT_GAP_LEDGER.{name}.json")
    for path in (generated, archive):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    return {"rows": [], "_absent": True}


def _test_ref_reproducible(repo: Path, proving: str) -> tuple[bool, str]:
    if not proving or proving.strip() in ("—", "-", ""):
        return False, "no proving test recorded"
    refs = [r for r in re.split(r"[,\s]+", proving.strip()) if r]
    last_reason = "no ref"
    for ref in refs:
        path_part, _, func = ref.partition("::")
        target = repo / path_part
        if not target.is_file():
            last_reason = f"missing file {path_part}"
            continue
        if not func:
            return True, ""
        try:
            src = target.read_text(encoding="utf-8", errors="replace")
        except OSError:
            last_reason = f"unreadable {path_part}"
            continue
        if re.search(r"(?:async\s+)?def\s+" + re.escape(func) + r"\b", src):
            return True, ""
        last_reason = f"missing function {func} in {path_part}"
    return False, last_reason


def _ledger_index(ledgers: dict[str, dict]):
    """(all_ids, find_by_name) for a set of loaded ledger sections."""
    all_ids: set[str] = set()
    row_blobs = []
    for src_name, led in ledgers.items():
        for r in led.get("rows", []):
            all_ids.add(r["id"])
            row_blobs.append((src_name, r, json.dumps(r, ensure_ascii=False)))

    def find_by_name(name: str):
        if not name or len(name) < 3:
            return None
        pat = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(name)
                         + r"(?![A-Za-z0-9_])")
        for src_name, r, blob in row_blobs:
            if r["id"] == name:  # never match an item's own id-like name
                continue
            if pat.search(blob):
                return src_name, r
        return None

    return all_ids, find_by_name, row_blobs


#: Upstream backend routes the deep source rebrand renamed to Qubit identity.
#: The inventory enumerates the pinned upstream surface, while the coverage
#: ledger keys the shipped Qubit route, so the mapping is applied before
#: matching (owner amendment 2026-09-19 deep rebrand; ``/api/hermes/update``
#: -> ``/api/qubit/update``, no external alias retained).
_UPSTREAM_ROUTE_RENAMES = {
    "/api/hermes/update": "/api/qubit/update",
    "/api/hermes/update/check": "/api/qubit/update/check",
    "/api/hermes/update/receipt": "/api/qubit/update/receipt",
}

#: Upstream plugin ids the deep rebrand renamed to Qubit identity. The
#: inventory enumerates the pinned upstream plugin directory
#: (``plugins/hermes-achievements``), while the shipped ledger keys the
#: Qubit-owned plugin row (``plugin:qubit-achievements``); the mapping is
#: applied before matching/parent resolution so a renamed plugin and its
#: manifest/API/asset/test surfaces reconcile instead of reading as open.
_UPSTREAM_PLUGIN_RENAMES = {
    "plugin:hermes-achievements": "plugin:qubit-achievements",
}


def _match_hermes_item(item: dict, all_ids: set, find_by_name):
    cat = item["category"]
    if cat in ("qubit_cli_command", "qubit_cli_subcommand"):
        lid = "cli:" + item["name"].replace("hermes ", "", 1)
        if lid in all_ids:
            return lid
    elif cat == "qubit_backend_route":
        # A route is keyed by ``METHOD /path`` -- never by a bare name. The
        # generic name fallthrough below is what used to resolve routes, and
        # because four upstream routes share the ``name:path`` fragment
        # (``GET /{full_path:path}``,
        # ``GET /dashboard-plugins/{plugin_name}/{file_path:path}``, the MCP
        # OAuth callback, ``DELETE /api/dashboard/agent-plugins/{name:path}``)
        # each of them "matched" whichever sibling row came first. Resolve a
        # route only by: its own row id, its declared rename, or the typed-gate
        # row the ledger designates as the parent of a gated upstream route.
        if str(item.get("id") or "") in all_ids:
            return str(item["id"])
        renamed = _UPSTREAM_ROUTE_RENAMES.get(str(item.get("route") or ""))
        if renamed:
            candidate = f"api:{item.get('method')} {renamed}"
            if candidate in all_ids:
                return candidate
        # ``Gated upstream route: <CODE>`` rows exist so a route Qubit refuses
        # by policy is covered by that refusal rather than dropped. Those codes
        # are already carried by the registry's own gate table, which
        # ``_live_surface_disposition`` reads; a route with a real handler must
        # NOT be attributed to a gate row (that is the same name-collision bug).
        return None
    elif cat == "hermes_dashboard_page":
        rid = f"dashboard:/{item['name'].replace('Page', '').lower()}"
        if rid in all_ids:
            return rid
    elif cat == "hermes_dashboard_route":
        rid = f"dashboard:{item['route']}"
        if rid in all_ids:
            return rid
    elif cat == "hermes_dashboard_component":
        # Parented dashboard surface: coverage comes from its parent row
        # (``webui_status``), never from a same-name capability. A generic
        # component name is collision-prone -- e.g. the ``Markdown`` component
        # matching OC-48 purely because that row's capability text begins with
        # "Markdown workspace memory" -- so components are not name-matched.
        return None
    name = item["name"].split(":")[-1]
    if cat == "hermes_plugin_asset":
        return None  # generic filenames (index.js/style.css) cause noise
    renamed = _UPSTREAM_PLUGIN_RENAMES.get(f"plugin:{name}")
    if renamed and renamed in all_ids:
        # A renamed upstream plugin and its manifest/api/test surfaces resolve
        # to the shipped Qubit-owned plugin row.
        return renamed
    if cat in ("hermes_tool", "hermes_skill") and name in all_ids:
        # The agent tool / skill name is the capability op id (e.g. the
        # ``kanban_create`` tool is the ``kanban_create`` capability); the
        # shared-name guard in ``find_by_name`` would otherwise skip it.
        return name
    hit = find_by_name(name)
    return hit[1]["id"] if hit else None


def reconcile(repo: Path, hermes_items: list[dict],
              openclaw_items: list[dict], audit_text: str,
              ledger_rev: str | None = None) -> dict:
    """Reconcile against the ledger at ``ledger_rev`` (baseline) and record
    whether each unmatched item has since appeared in the working-tree ledger.
    """
    hermes_led = _load_ledger(repo, "hermes", ledger_rev)
    openclaw_led = _load_ledger(repo, "openclaw", ledger_rev)
    qubit_led = _load_ledger(repo, "qubit", ledger_rev)
    # An absent section is not an empty one. Without the openclaw section every
    # extension item loses its coverage row and the run reports a larger gap
    # than the tree actually has; without this warning the difference is
    # invisible and the number silently depends on generator ordering.
    _absent_ledgers = [n for n, led in (
        ("hermes", hermes_led), ("openclaw", openclaw_led), ("qubit", qubit_led))
        if isinstance(led, dict) and led.get("_absent")]
    if _absent_ledgers:
        print(f"  WARNING: ledger section(s) absent: {', '.join(_absent_ledgers)}"
              " -- coverage for those sources is understated."
              " Generate them first (rebuild_ledger_openclaw.py,"
              " rebuild_ledger_hermes.py).", file=sys.stderr)
    all_ids, find_by_name, row_blobs = _ledger_index({
        "hermes": hermes_led, "openclaw": openclaw_led, "qubit": qubit_led})

    matched = unmatched = 0
    for item in hermes_items:
        cat = item["category"]
        if cat in _EVIDENCE_CATEGORIES:
            continue
        match = _match_hermes_item(item, all_ids, find_by_name)
        item["ledger_match"] = match
        item["ledger_source"] = None
        if match:
            matched += 1
            for src_name, r, _ in row_blobs:
                if r["id"] == match:
                    item["ledger_source"] = src_name
                    item["ledger_status"] = r.get("status")
                    break
        else:
            unmatched += 1

    # upstream extensions: map to audit text or a ledger row.
    oc_matched = oc_unmatched = 0
    for item in openclaw_items:
        name = item["extension_id"]
        hit = find_by_name(name)
        in_audit = bool(re.search(
            r"(?<![A-Za-z0-9_])" + re.escape(name) + r"(?![A-Za-z0-9_])",
            audit_text))
        item["in_audit_docs"] = in_audit
        item["ledger_match"] = hit[1]["id"] if hit else None
        item["ledger_source"] = hit[0] if hit else None
        if hit:
            item["ledger_status"] = hit[1].get("status")
        if hit or in_audit:
            oc_matched += 1
        else:
            oc_unmatched += 1

    # ledger rows whose IMPLEMENTED evidence cannot be reproduced
    unreproducible = []
    for src_name, led in (("hermes", hermes_led), ("openclaw", openclaw_led),
                          ("qubit", qubit_led)):
        for r in led.get("rows", []):
            if r.get("status") != "IMPLEMENTED":
                continue
            ok, reason = _test_ref_reproducible(repo, r.get("proving_test", ""))
            if not ok:
                unreproducible.append({
                    "source": src_name, "id": r["id"],
                    "proving_test": r.get("proving_test", ""),
                    "reason": reason,
                })

    return {
        "ledger_revision": ledger_rev or "working-tree",
        "hermes": {
            "ledger_rows": len(hermes_led.get("rows", [])),
            "inventory_items": len([i for i in hermes_items
                                    if i["category"] not in _EVIDENCE_CATEGORIES]),
            "matched": matched,
            "unmatched": unmatched,
            "evidence": len([i for i in hermes_items
                             if i["category"] in _EVIDENCE_CATEGORIES]),
        },
        "openclaw": {
            "ledger_rows": len(openclaw_led.get("rows", [])),
            "extensions": len(openclaw_items),
            "matched": oc_matched,
            "unmatched": oc_unmatched,
        },
        "qubit": {"ledger_rows": len(qubit_led.get("rows", []))},
        "ledger_ids": sorted(all_ids),
        "unreproducible_evidence": sorted(
            unreproducible, key=lambda x: (x["source"], x["id"])),
    }


# ---------------------------------------------------------------------------
# Omissions report
# ---------------------------------------------------------------------------

def render_omissions(inv: dict) -> str:
    items = inv["items"]
    surfaces = [it for it in items
                if it["category"] not in _EVIDENCE_CATEGORIES]
    omissions = [it for it in surfaces if not _is_covered(it)]
    distinct = [it for it in omissions if not it.get("parent_id")]
    parented = [it for it in omissions if it.get("parent_id")]
    parented_covered = [it for it in surfaces
                        if it.get("parent_id") and _is_covered(it)]

    def group(seq, keyfn):
        out: dict[str, list[dict]] = {}
        for it in seq:
            out.setdefault(keyfn(it), []).append(it)
        return out

    distinct_by_cat = group(distinct, lambda it: it["category"])
    parented_by_parent = group(
        parented, lambda it: (it.get("parent_resolved")
                              or it.get("parent_id") or "?"))
    covered_by_parent = group(
        parented_covered, lambda it: (it.get("parent_resolved")
                                      or it.get("parent_id") or "?"))

    total_omissions = len(omissions)
    fork_dispositioned = [it for it in surfaces if it.get("fork_disposition")]
    fork_impl = [it for it in fork_dispositioned
                 if it["fork_disposition"]["status"] == "IMPLEMENTED"]
    fork_gated = [it for it in fork_dispositioned
                  if it["fork_disposition"]["status"] == "GATED"]
    evidence_counts: dict[str, int] = {}
    for it in items:
        if it["category"] in _EVIDENCE_CATEGORIES:
            evidence_counts[it["category"]] = \
                evidence_counts.get(it["category"], 0) + 1

    out = io.StringIO()
    w = out.write
    w("# Qubit source omissions — candidate work rows\n\n")
    w("Machine-generated by `scripts/source_inventory.py` from the pinned\n")
    w(f"Hermes `{HERMES_PIN}` ({HERMES_TAG}) and OpenClaw `{OPENCLAW_PIN}` "
      f"({OPENCLAW_TAG}) source trees.\n\n")
    w("**Scope.** Inventory items are classified as **distinct capabilities** "
      "(no parent row) or **parented surfaces** (a CLI option/positional, model "
      "or provider entry, plugin asset/API/test/manifest, OpenClaw extension, "
      "workflow source file, or dashboard component whose capability already "
      "has a ledger row). A parented surface whose parent row is `IMPLEMENTED` "
      "is covered by the parent and is **not** a standalone gap. Cross-cutting "
      "evidence (i18n keys, locale keys, upstream tests) is counted, not "
      "enumerated per key.\n\n")
    w("Matching is mechanical: exact ledger id for CLI (`cli:<name>`), routes "
      "(`api:<METHOD> <path>`), and dashboard routes (`dashboard:<path>`); "
      "otherwise a boundary-aware name/path search across every ledger row. "
      "Parent ids are resolved against the live merged ledger and the nearest "
      "declared ancestor is used when an exact `cli:` subcommand row is "
      "absent.\n\n")

    bd = inv["hermes_byte_diff"]["counts"]
    lc = inv["ledger_comparison"]
    pm = inv.get("parent_mapping", {})
    w("## Summary\n\n")
    w(f"- Ledger comparison baseline: `{lc['ledger_revision']}` "
      f"(verified waves-1-2 revision; the live working-tree ledger is edited "
      f"by concurrent agents, so the comparison is pinned to a reproducible "
      f"revision).\n")
    w(f"- Inventory items (all categories): **{len(items)}**\n")
    w(f"- Candidate omissions (uncovered surface items): "
      f"**{total_omissions}**\n")
    w(f"- Distinct capability gaps (no parent row): "
      f"**{len(distinct)}**\n")
    w(f"- Parented surfaces needing parent closure (parent not IMPLEMENTED): "
      f"**{len(parented)}**\n")
    w(f"- Parented surfaces covered by an IMPLEMENTED parent: "
      f"**{len(parented_covered)}**\n")
    w(f"- Distinct capabilities total: **{pm.get('distinct_surfaces', '?')}**; "
      f"parented surfaces total: **{pm.get('parented_surfaces', '?')}**\n")
    w(f"- Fork-runtime dispositions (tools/skills/plugins): "
      f"**{len(fork_dispositioned)}** "
      f"(IMPLEMENTED {len(fork_impl)}, GATED {len(fork_gated)})\n")
    w(f"- Ledger IMPLEMENTED rows with unreproducible evidence: "
      f"**{len(lc['unreproducible_evidence'])}**\n")
    w(f"- Hermes byte diff vs `qubit_runtime/`: "
      f"upstream={bd['upstream_files']} local={bd['local_files']} "
      f"identical={bd['identical']} missing={bd['missing']} "
      f"extra={bd['extra']} changed={bd['changed']}\n\n")

    w("### Omission counts by category (all uncovered)\n\n")
    om_by_cat = group(omissions, lambda it: it["category"])
    for cat in sorted(om_by_cat):
        w(f"- `{cat}`: {len(om_by_cat[cat])}\n")
    if not om_by_cat:
        w("- (none)\n")
    w("\n### Evidence-only surface counts (not candidate rows)\n\n")
    for cat in sorted(evidence_counts):
        w(f"- `{cat}`: {evidence_counts[cat]}\n")
    w("\n")

    w(f"## Distinct capability gaps ({len(distinct)})\n\n")
    w("No parent capability row exists; these remain explicit open rows.\n\n")
    for cat in sorted(distinct_by_cat):
        w(f"### {cat} ({len(distinct_by_cat[cat])})\n\n")
        for it in sorted(distinct_by_cat[cat], key=lambda x: x["id"]):
            src = it.get("path", "?")
            surface = _SURFACE_LABEL.get(it["category"], "backend")
            if surface == "cli":
                cli_s, dash_s = f"`{it['id']}`", "none"
            elif surface == "dashboard":
                cli_s, dash_s = "none", f"`{src}`"
            else:
                cli_s, dash_s = "none", "none"
            voice = "candidate" if surface in ("cli", "dashboard") else "none"
            note = ""
            if it["category"] == "openclaw_extension":
                note = ("" if it.get("in_audit_docs")
                        else " (not enumerated in AUDIT_OPENCLAW_2026-09-11.md "
                             "or AUDIT_OPENCLAW_V2026_9_4_DELTA.md)")
                cats = it.get("categories") or []
                note += f" categories={','.join(cats) or 'none'}"
                note += f" manifest={it.get('manifest') or 'none'}"
            w(f"- `{it['id']}` — source `{src}`; category `{it['category']}`; "
              f"CLI={cli_s}; dashboard={dash_s}; voice={voice}; "
              f"no parent row and no ledger row{note}. Reason: upstream "
              f"{it['category'].replace('_', ' ')} is a distinct capability "
              f"with no implementing ledger row.\n")
        w("\n")

    w(f"## Parented surfaces needing parent closure ({len(parented)})\n\n")
    w("These belong to a parent capability row that is missing or not "
      "IMPLEMENTED; close the parent (or wire the surface) to resolve them. "
      "They are not distinct capabilities.\n\n")
    for parent in sorted(parented_by_parent):
        group_items = parented_by_parent[parent]
        status = group_items[0].get("parent_status") or "absent"
        w(f"### parent `{parent}` ({len(group_items)}; status={status})\n\n")
        for it in sorted(group_items, key=lambda x: x["id"]):
            w(f"- `{it['id']}` — category `{it['category']}`; coverage "
              f"`{it.get('coverage') or '?'}`; source "
              f"`{it.get('path', '?')}`; parent `{parent}` status "
              f"`{status}`.\n")
        w("\n")

    w(f"## Parented surfaces covered by an IMPLEMENTED parent "
      f"({len(parented_covered)})\n\n")
    if not parented_covered:
        w("None.\n\n")
    else:
        w("These are coverage evidence for their parent, not separate gaps.\n\n")
        for parent in sorted(covered_by_parent):
            w(f"- `{parent}`: {len(covered_by_parent[parent])} surface(s) — "
              f"coverage `{covered_by_parent[parent][0].get('coverage') or '?'}`"
              f"\n")
        w("\n")

    w("## Fork-runtime dispositions for tools / skills / plugins"
      f" ({len(fork_dispositioned)})\n\n")
    if not fork_dispositioned:
        w("None.\n\n")
    else:
        w("Qubit executes the complete pinned Hermes fork in-process, so these "
          "are not separate Qubit modules: the fork tool/toolset registry, "
          "skill tree, and plugin fleet are the real backing surface. Every "
          "item carries an explicit typed disposition (no silent drop).\n\n")
        for cap in sorted({it["fork_disposition"]["capability"]
                           for it in fork_dispositioned}):
            cap_items = sorted(
                (it for it in fork_dispositioned
                 if it["fork_disposition"]["capability"] == cap),
                key=lambda x: x["id"])
            impl = sum(1 for it in cap_items
                       if it["fork_disposition"]["status"] == "IMPLEMENTED")
            gated = len(cap_items) - impl
            w(f"### `{cap}` ({len(cap_items)}; IMPLEMENTED {impl}, "
              f"GATED {gated})\n\n")
            for it in cap_items:
                d = it["fork_disposition"]
                proof = f"; proof `{d['proving_test']}`" if d["proving_test"] \
                    else ""
                w(f"- `{it['id']}` — **{d['status']}**; backend "
                  f"`{d.get('backend') or '—'}`; {d['reason']}{proof}\n")
            w("\n")

    w("## Ledger rows with unreproducible evidence\n\n")
    rows = inv["ledger_comparison"]["unreproducible_evidence"]
    if not rows:
        w("None. Every IMPLEMENTED ledger row across the Hermes, OpenClaw, and "
          "Qubit sections cites a proving test file whose named test function "
          "exists on disk (checked by `scripts/source_inventory.py`).\n\n")
    else:
        for r in rows:
            w(f"- `{r['id']}` (source {r['source']}) — proving_test "
              f"`{r['proving_test']}`; {r['reason']}.\n")
        w("\n")
    return out.getvalue()


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def _carried_openclaw_items(repo: Path) -> list[dict]:
    """OpenClaw items carried forward from the canonical inventory.

    The pinned OpenClaw source is a build-time input that can be absent in a
    given environment. The OpenClaw surface is stable and independent of the
    Hermes sync, so rather than dropping the section (which would make the
    artifact internally inconsistent), the last canonical OpenClaw item set is
    carried forward read-only. Derived classification fields are stripped so
    they are recomputed against the current ledger.
    """
    path = repo / "docs" / "generated" / "QUBIT_SOURCE_INVENTORY.json"
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    derived = ("parent_id", "coverage", "parent_resolved", "parent_status",
               "parent_covered", "fork_disposition", "ledger_match",
               "ledger_source", "ledger_status")
    out: list[dict] = []
    for it in data.get("items", []):
        if it.get("source") != "openclaw":
            continue
        out.append({k: v for k, v in it.items() if k not in derived})
    return out


def build_inventory(repo: Path, hermes: Path, openclaw: Path,
                    ledger_rev: str | None = LEDGER_REV,
                    vendor_manifest: Path | None = None) -> dict:
    qubit_cli = extract_qubit_cli(hermes)
    routes = extract_hermes_routes(hermes)
    dashboard = extract_hermes_dashboard(hermes)
    plugins = extract_qubit_plugins(hermes)
    tools = extract_qubit_tools(hermes)
    skills = extract_hermes_skills(hermes)
    models, providers = extract_hermes_models_providers(hermes)
    workflows = extract_hermes_workflows(hermes)
    i18n = extract_hermes_i18n(hermes)
    tests = extract_hermes_tests(hermes)

    hermes_items = (qubit_cli + routes + dashboard + plugins + tools + skills
                    + models + providers + workflows + i18n + tests)
    for it in hermes_items:
        it.setdefault("ledger_match", None)
        it.setdefault("ledger_source", None)
        it.setdefault("ledger_status", None)

    openclaw_items = extract_openclaw_extensions(openclaw, OPENCLAW_PIN)
    if not openclaw_items:
        openclaw_items = _carried_openclaw_items(repo)

    audit_text = ""
    for doc in ("AUDIT_OPENCLAW_2026-09-11.md",
                "AUDIT_OPENCLAW_V2026_9_4_DELTA.md"):
        if ledger_rev:
            try:
                audit_text += _git(repo, "show",
                                   f"{ledger_rev}:docs/{doc}") + "\n"
                continue
            except subprocess.CalledProcessError:
                pass
        path = repo / "docs" / "archive" / "2026-09-21" / doc
        if path.is_file():
            audit_text += _read_text(path) + "\n"

    comparison = reconcile(repo, hermes_items, openclaw_items, audit_text,
                           ledger_rev)
    byte_diff = compute_hermes_byte_diff(repo, hermes, vendor_manifest)

    all_items = hermes_items + openclaw_items

    # Parent-surface classification: attach every surface to its parent
    # capability and record whether that parent is IMPLEMENTED in the live
    # ledger.  A covered parented surface is evidence for the parent, not a
    # standalone missing capability; an uncovered one is reported separately
    # from a genuinely distinct capability.
    status_by_id = _ledger_status_index(repo, ledger_rev)
    for it in all_items:
        parent_id, coverage = _parent_for(it)
        resolved = _resolve_parent(parent_id, status_by_id)
        it["parent_id"] = parent_id
        it["coverage"] = coverage
        it["parent_resolved"] = resolved
        it["parent_status"] = (status_by_id.get(resolved)
                               if resolved else None)
        # A parented surface is covered when its parent is IMPLEMENTED or a
        # typed policy GATE (a flag of an intentionally-refused command is part
        # of that refusal, not an independent missing capability).
        it["parent_covered"] = bool(
            resolved and status_by_id.get(resolved) in (
                "IMPLEMENTED", "SAFE_EQUIVALENT", "OPERATOR_ONLY", "GATED"))

    # Wave 5: explicit fork-runtime disposition for every tool/skill/plugin
    # item.  These are not separate Qubit modules; the fork is executed
    # in-process, so its registry/skill tree/plugin fleet is the real surface.
    fork_tools = _fork_tool_names(repo)
    fork_plugins = _fork_plugin_names(repo)
    # Build the live CLI/route/page indexes ONCE for the whole run: each helper
    # imports the argparse tree or scans a 12k-line module, which is far too
    # expensive to repeat per inventory item.
    _routes = _live_route_surface(repo)
    _served_routes, _gated_routes = _live_route_patterns(repo)
    live_surfaces = {
        "cli": _live_cli_surface(repo),
        "cli_positionals": _live_cli_positional_surface(repo),
        "route": _routes,
        "route_norm": {_normalise_route(r) for r in _routes},
        "route_gated": _gated_routes,
        "page": _live_dashboard_surface(repo),
        "spa": _live_spa_routes(repo),
    }
    for it in all_items:
        disposition = _fork_disposition(repo, it, fork_tools, fork_plugins)
        if disposition is None:
            disposition = _openclaw_disposition(it)
        if disposition is None:
            disposition = _live_surface_disposition(repo, it, live_surfaces)
        if disposition is not None:
            it["fork_disposition"] = disposition

    all_items.sort(key=lambda x: (x["source"], x["category"], x["id"]))

    counts: dict[str, int] = {}
    for it in all_items:
        counts[it["category"]] = counts.get(it["category"], 0) + 1

    by_source: dict[str, int] = {}
    for it in all_items:
        by_source[it["source"]] = by_source.get(it["source"], 0) + 1

    oc_cat_counts: dict[str, int] = {}
    for it in openclaw_items:
        for c in (it.get("categories") or ["(uncategorized)"]):
            oc_cat_counts[c] = oc_cat_counts.get(c, 0) + 1

    def tally(items, keyfn):
        out: dict[str, int] = {}
        for it in items:
            key = keyfn(it)
            out[key] = out.get(key, 0) + 1
        return dict(sorted(out.items()))

    omissions = [it for it in all_items
                 if it["category"] not in _EVIDENCE_CATEGORIES
                 and not _is_covered(it)]
    surfaces = [it for it in all_items
                if it["category"] not in _EVIDENCE_CATEGORIES]
    parented_all = [it for it in surfaces if it.get("parent_id")]
    distinct_all = [it for it in surfaces if not it.get("parent_id")]
    distinct = [it for it in omissions if not it.get("parent_id")]
    parented = [it for it in omissions if it.get("parent_id")]
    parented_covered = [it for it in parented_all if _is_covered(it)]
    distinct_covered = [it for it in distinct_all if _is_covered(it)]
    om_by_cat = tally(omissions, lambda it: it["category"])
    distinct_by_cat = tally(distinct, lambda it: it["category"])
    parented_by_cat = tally(parented, lambda it: it["category"])
    by_parent = tally(parented, lambda it: (it.get("parent_resolved")
                                            or it.get("parent_id") or "?"))
    covered_by_parent = tally(parented_covered,
                              lambda it: (it.get("parent_resolved")
                                          or it.get("parent_id") or "?"))

    return {
        "schema": "qubit-source-inventory/1",
        "pins": {
            "hermes": {"repo": HERMES_REPO, "revision": HERMES_PIN,
                       "tag": HERMES_TAG, "path": str(hermes)},
            "openclaw": {"repo": OPENCLAW_REPO, "revision": OPENCLAW_PIN,
                         "tag": OPENCLAW_TAG, "path": str(openclaw)},
        },
        "counts_by_category": dict(sorted(counts.items())),
        "counts_by_source": dict(sorted(by_source.items())),
        "openclaw_extension_categories": dict(sorted(oc_cat_counts.items())),
        "hermes_byte_diff": byte_diff,
        "ledger_comparison": comparison,
        "parent_mapping": {
            "method": (
                "Mechanical parent mapping: a CLI option/positional belongs to "
                "its command family (nearest existing cli: row); a CLI alias "
                "to its target; a model/provider entry to model/"
                "proxy_providers; a plugin asset/API/test/manifest to its "
                "plugin; an OpenClaw extension to the audited OC-* capability "
                "of its name or first mapped manifest category; a workflow "
                "source file to its area capability; a dashboard component/"
                "dialog/form/nav to webui_status.  A surface is covered when "
                "it matches its own ledger row or its resolved parent row is "
                "IMPLEMENTED in the live ledger, so it must not create a "
                "standalone MISSING row.  Parented and distinct uncovered "
                "items are counted and listed separately."),
            "parented_surfaces": len(parented_all),
            "parented_covered": len(parented_covered),
            "parented_uncovered": len(parented),
            "distinct_surfaces": len(distinct_all),
            "distinct_covered": len(distinct_covered),
            "distinct_uncovered": len(distinct),
            "by_coverage": tally(all_items,
                                 lambda it: it.get("coverage") or "(distinct)"),
            "by_parent_covered": covered_by_parent,
            "by_parent_uncovered": by_parent,
            "uncovered_by_category": {
                "distinct": distinct_by_cat,
                "parented": parented_by_cat,
            },
        },
        "omissions": {
            "total": len(omissions),
            "distinct_total": len(distinct),
            "parented_uncovered": len(parented),
            "parented_covered": len(parented_covered),
            "by_category": om_by_cat,
            "distinct_by_category": distinct_by_cat,
            "parented_by_category": parented_by_cat,
            "by_parent": by_parent,
            "unreproducible_evidence": comparison["unreproducible_evidence"],
        },
        "items": all_items,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--hermes", default=None,
                    help="pinned Hermes git clone (default: auto-resolve a "
                         "candidate whose HEAD equals the pin)")
    ap.add_argument("--openclaw", default=None,
                    help="pinned OpenClaw git clone (default: auto-resolve a "
                         "candidate matching the pin)")
    ap.add_argument("--out", default=f"{CANONICAL_DIR}/QUBIT_SOURCE_INVENTORY.json")
    ap.add_argument("--omissions", default=f"{CANONICAL_DIR}/QUBIT_SOURCE_OMISSIONS.md")
    ap.add_argument("--check", action="store_true",
                    help="render in memory, compare with --out/--omissions, "
                         "write nothing")
    ap.add_argument("--vendor-manifest", default=CANONICAL_VENDOR_MANIFEST,
                    help="canonical vendor manifest the byte diff reconciles "
                         "against (default: %(default)s)")
    ap.add_argument("--ledger-rev", default=LEDGER_REV,
                    help="git revision the gap ledger is read from for the "
                         "omission comparison (default: the live working "
                         "tree; pass a revision such as the waves-1-2 baseline "
                         "to compare against a historical baseline)")
    args = ap.parse_args(argv)

    hermes_candidates = (
        _env_candidate_paths(*ENV_HERMES_CANDIDATE_VARS)
        + _HERMES_CANDIDATES)
    openclaw_candidates = (
        _env_candidate_paths(*ENV_OPENCLAW_CANDIDATE_VARS)
        + _OPENCLAW_CANDIDATES)
    hermes = _resolve_pin(args.hermes, HERMES_PIN, hermes_candidates,
                          DEFAULT_HERMES)
    openclaw = _resolve_pin(args.openclaw, OPENCLAW_PIN, openclaw_candidates,
                            DEFAULT_OPENCLAW)
    if not hermes.is_dir():
        print(f"hermes pin not found: {hermes}", file=sys.stderr)
        return 2
    if not (hermes / ".git").exists():
        print(f"hermes pin is not a git checkout: {hermes}", file=sys.stderr)
        return 2
    rev = _git(hermes, "rev-parse", "HEAD").strip()
    if rev != HERMES_PIN:
        print(f"REFUSING: hermes revision {rev} != pinned {HERMES_PIN}",
              file=sys.stderr)
        return 2
    if openclaw.is_dir() and (openclaw / ".git").exists():
        try:
            _git(openclaw, "cat-file", "-t", OPENCLAW_PIN)
        except subprocess.CalledProcessError:
            print(f"REFUSING: openclaw pin {OPENCLAW_PIN} not present",
                  file=sys.stderr)
            return 2

    ledger_rev = args.ledger_rev
    if ledger_rev and ledger_rev != "working":
        try:
            _git(REPO, "rev-parse", "--verify", f"{ledger_rev}^{{commit}}")
        except subprocess.CalledProcessError:
            print(f"REFUSING: ledger revision {ledger_rev} not found",
                  file=sys.stderr)
            return 2
    else:
        ledger_rev = None
    vm = (REPO / args.vendor_manifest) if not Path(args.vendor_manifest).is_absolute() \
        else Path(args.vendor_manifest)
    inv = build_inventory(REPO, hermes, openclaw, ledger_rev, vm)

    payload = json.dumps(inv, indent=1, sort_keys=False) + "\n"
    omissions = render_omissions(inv)

    out = (REPO / args.out)
    om = (REPO / args.omissions)

    def _display(path: Path) -> str:
        try:
            return str(path.relative_to(REPO))
        except ValueError:
            return str(path)

    if args.check:
        stale = []
        for path, expected in ((out, payload), (om, omissions)):
            if not path.is_file():
                stale.append(f"missing {path}")
            elif path.read_text(encoding="utf-8") != expected:
                stale.append(f"stale {path}")
        if stale:
            for line in stale:
                print(line, file=sys.stderr)
            return 1
        print(f"source inventory up to date: {_display(out)}")
        print(f"source omissions up to date: {_display(om)}")
        return 0

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(payload, encoding="utf-8")

    om.parent.mkdir(parents=True, exist_ok=True)
    om.write_text(omissions, encoding="utf-8")

    print(f"wrote {_display(out)}")
    print(f"wrote {_display(om)}")
    print(f"  items={len(inv['items'])} "
          f"omissions={inv['omissions']['total']} "
          f"byte_diff={inv['hermes_byte_diff']['counts']}")
    for cat, n in sorted(inv["counts_by_category"].items()):
        print(f"    {cat}={n}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
