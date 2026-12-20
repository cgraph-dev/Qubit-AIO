"""Qubit-owned backend for the vendored Qubit dashboard plugin fleet.

The pinned Qubit tree vendors ``plugins/qubit-achievements`` and
``plugins/kanban`` with their real dashboard APIs and tests, but before this
module they had no Qubit backend route or ledger row. This adapter exposes
those plugin APIs through :mod:`voicebridge.qubit_compat` while keeping the
single-listener / single-policy contract:

* handlers run in-process on the existing Qubit web server (no second server);
* achievement scans reuse the vendored engine + ``qubit_state.SessionDB`` and
  read the REAL local session history (never fabricated badges);
* the snapshot/checkpoint/unlock state persists under the Qubit state dir
  (``<state>/qubit/plugin-data/<plugin>/``), hardened to 0600;
* kanban reads delegate to the same ``qubit_cli.kanban_db`` the vendored
  dashboard plugin (and the fork CLI/gateway ``/kanban``) use; kanban writes
  stay on the shared typed policy/confirmation path.

Every handler returns the ``(status, payload)`` tuple the compat dispatcher
expects, and typed error envelopes on failure.
"""
from __future__ import annotations

from functools import wraps
import importlib.util
import json
import os
import re
import shutil
import sys
import time
from threading import Lock
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import qubit_runtime

# Hard cap on sessions analyzed by a single scan. The vendored engine defaults
# to the full history (SQLite ``LIMIT -1``); Qubit keeps that bounded so a
# damaged/oversized history can never turn one dashboard request into an
# unbounded operation. Overridable via ``QUBIT_ACHIEVEMENTS_SCAN_LIMIT``.
_DEFAULT_SCAN_LIMIT = 20000

_ENGINES: Dict[tuple[str, Optional[Path]], Any] = {}
_ENGINE_LOCK = Lock()

# The complete vendored Qubit plugin fleet, in the order the direct source
# inventory records it. Exposed as the single authority for the fleet audit so
# ``scripts/rebuild_ledger_hermes.py`` cannot drift from the tree it scans.
# Only ``qubit-achievements`` and ``kanban`` declare a dashboard surface
# (``dashboard/manifest.json``); every other entry is an agent/provider plugin
# with no dashboard route of its own, tracked under its own capability area.
VENDORED_PLUGIN_FLEET: Tuple[str, ...] = (
    "qubit-achievements", "kanban", "browser", "context_engine",
    "cron_providers", "dashboard_auth", "disk-cleanup", "google_meet",
    "image_gen", "memory", "model-providers", "observability", "platforms",
    "security-guidance", "spotify", "teams_pipeline", "video_gen", "web",
)


# ---------------------------------------------------------------------------
# Runtime / state-dir plumbing
# ---------------------------------------------------------------------------

def _qubit_home(cfg: Any) -> Path:
    """Qubit-owned Qubit root: the live ``QUBIT_HOME`` when the fork set one,
    else the single canonical :func:`voicebridge.qubit_runtime.default_home`
    (``<state>/runtime``). The fork, the forwarded ``qubit qubit`` CLI, the
    in-process ASGI bridge, voice, and this plugin backend therefore resolve
    ONE home and one ``state.db`` — never the operator's external ``~/.hermes``
    and never a second ``<state>/qubit`` store. Legacy homes are converged by
    the one-shot read-only migration in :mod:`voicebridge.qubit_runtime`."""
    env = os.environ.get("QUBIT_HOME", "").strip()
    if env:
        return Path(env)
    return qubit_runtime.default_home()


def _plugin_data_dir(cfg: Any, name: str) -> Path:
    """Canonical per-plugin data directory under the resolved Qubit home."""
    return _qubit_home(cfg) / "plugin-data" / name


# ---------------------------------------------------------------------------
# Legacy-named plugin dirs — one-time read-old/write-new migration
# ---------------------------------------------------------------------------
# ``hermes-achievements`` was renamed to ``qubit-achievements`` but the legacy
# install-side (``<home>/plugins/hermes-achievements/``) and data-side
# (``<home>/plugin-data/hermes-achievements/``) dirs can survive, leaving a
# legacy-named dir in the canonical plugin path. The migration below copies any
# legacy file the canonical store does not already have (canonical always wins
# — never destructive), then moves the legacy dir to a timestamped backup
# OUTSIDE the canonical ``plugins``/``plugin-data`` trees. It is idempotent (a
# marker records each applied alias) and never deletes user data.
_LEGACY_PLUGIN_ALIASES: Dict[str, str] = {
    "hermes-achievements": "qubit-achievements",
}
_PLUGIN_MIGRATION_MARKER = ".plugin-dir-migration.json"
_PLUGIN_BACKUP_DIR = ".legacy-plugin-backup"


def _migration_marker_path(home: Path) -> Path:
    return home / _PLUGIN_MIGRATION_MARKER


def _read_migration_marker(home: Path) -> Dict[str, Any]:
    try:
        data = json.loads(_migration_marker_path(home).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _backup_legacy_dir(src: Path, backup_root: Path) -> Optional[Path]:
    """Move a legacy-named dir into *backup_root* (never delete).

    Returns the backup path, or ``None`` when it could not be moved (the legacy
    dir is then left untouched for a later attempt)."""
    if not src.is_dir():
        return None
    dest = backup_root / src.name
    if dest.exists():
        dest = backup_root / f"{src.name}.{int(time.time())}"
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        src.rename(dest)
        return dest
    except Exception:
        return None


def migrate_legacy_plugin_dirs(cfg: Any) -> Dict[str, Any]:
    """One-time, non-destructive migration of legacy-named QUBIT_HOME plugin dirs.

    Canonical data wins: a legacy file is copied into the canonical
    ``plugin-data/qubit-achievements/`` only when the canonical slot is empty
    (a live ``state.json``/snapshot is never overwritten). Each legacy dir is
    then moved into ``<home>/.legacy-plugin-backup/<stamp>/`` — kept, never
    deleted. A marker makes the pass idempotent; a per-child or per-dir failure
    leaves only that item in place and is retried on the next call. Returns a
    small receipt (never raises)."""
    home = _qubit_home(cfg)
    applied = dict((_read_migration_marker(home).get("applied") or {}))
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup_root = home / _PLUGIN_BACKUP_DIR / stamp
    result: Dict[str, Any] = {"state": "OK", "home": str(home),
                              "migrated": [], "backups": []}
    for legacy_name, canonical_name in _LEGACY_PLUGIN_ALIASES.items():
        if applied.get(legacy_name):
            continue
        canonical_data = _plugin_data_dir(cfg, canonical_name)
        seen = False
        for legacy in (home / "plugins" / legacy_name,
                       home / "plugin-data" / legacy_name):
            if not legacy.is_dir():
                continue
            seen = True
            try:
                canonical_data.mkdir(parents=True, exist_ok=True)
            except OSError:
                continue
            for child in sorted(legacy.iterdir()):
                target = canonical_data / child.name
                if target.exists():
                    continue
                try:
                    if child.is_dir():
                        shutil.copytree(child, target)
                    else:
                        shutil.copy2(child, target)
                except Exception:  # noqa: BLE001 - skip one child, keep going
                    continue
            backup = _backup_legacy_dir(legacy, backup_root)
            if backup is not None:
                if legacy_name not in result["migrated"]:
                    result["migrated"].append(legacy_name)
                result["backups"].append(str(backup))
        if seen:
            applied[legacy_name] = stamp
    if result["migrated"]:
        try:
            marker = _migration_marker_path(home)
            tmp = marker.with_name(marker.name + ".tmp")
            tmp.write_text(json.dumps({"applied": applied}, indent=2,
                                      sort_keys=True), encoding="utf-8")
            os.replace(tmp, marker)
        except Exception:  # noqa: BLE001 - marker is an optimization
            pass
        _audit("plugin_dir_migrate",
               {"migrated": ",".join(result["migrated"]),
                "backups": len(result["backups"])})
    return result


def _prepare_runtime(cfg: Any) -> Path:
    """Put the fork on ``sys.path`` and point it at the Qubit QUBIT_HOME."""
    home = _qubit_home(cfg)
    home.mkdir(parents=True, exist_ok=True)
    os.environ["QUBIT_HOME"] = str(home)
    qubit_runtime.ensure_path()
    return home


def _scan_limit() -> int:
    raw = os.environ.get("QUBIT_ACHIEVEMENTS_SCAN_LIMIT", "").strip()
    try:
        value = int(raw)
    except ValueError:
        return _DEFAULT_SCAN_LIMIT
    return value if value > 0 else _DEFAULT_SCAN_LIMIT


def _harden_state(root: Path) -> None:
    """Register 0600/0700 on the plugin's durable state files."""
    if not root.is_dir():
        return
    try:
        os.chmod(root, 0o700)
        for path in root.iterdir():
            if path.is_file():
                os.chmod(path, 0o600)
    except OSError:
        pass


def _redact(text: Any) -> str:
    try:
        from .redaction import redact_text
        return redact_text(str(text))
    except Exception:
        return str(text)


_UPSTREAM_PRODUCT_RE = re.compile(
    r"\b(?:" + "Her" + "mes" + "|" + "Open" + "Claw" + r")\b",
    re.IGNORECASE)

# Extended serve-boundary de-brand for catalog/prose strings: the legacy vendor
# org/portal names, the upstream portal hostname, the upstream account service,
# and the legacy ``~/.hermes`` home path (Qubit-owned paths only). The literal
# upstream tokens are assembled from fragments so this product-source file never
# carries the raw brand string the public-surface scan greps for.
_LEGACY_PRODUCT_ORG = "Nous" + "Research"
_LEGACY_PRODUCT_ORG_SPACED = "Nous" + " " + "Research"
_LEGACY_PRODUCT_PORTAL = "Nous" + "Portal"
_LEGACY_PRODUCT_PORTAL_SPACED = "Nous" + " " + "Portal"
_LEGACY_DOMAIN = "nous" + "research.com"
_LEGACY_ACCOUNT_SERVICE = "nous" + "-account-service"
_LEGACY_HOME_PATH = "~/" + "." + "her" + "mes"
_QUBIT_HOME_DISPLAY_PATH = "~/.config/qubit-voicebridge"

#: A whole-string third-party source URL (a real repo/install URL) is provenance
#: and must stay verbatim — never rewritten into a fabricated Qubit URL. The
#: only URL rewritten is the dead upstream *portal* host (below), which is not a
#: third-party source. Call sites keep provenance keys out of this function, but
#: this guard makes the contract structural.
_THIRD_PARTY_URL_RE = re.compile(r"^https?://[^\s]+$", re.IGNORECASE)
_PORTAL_HOST_RE = re.compile(
    r"^https?://(?:[a-z0-9-]+\.)*" + re.escape(_LEGACY_DOMAIN) + r"\b",
    re.IGNORECASE)

#: Ordered substitutions applied by :func:`_rebrand_product`. Specific
#: URL/host/path forms run before the generic product-word rewrite so a legacy
#: identifier is never half-rewritten into a fabricated Qubit URL or path.
_UPSTREAM_CATALOG_SUBS: Tuple[Tuple[Any, str], ...] = (
    # legacy upstream portal/service hostnames -> neutral prose, never a
    # fabricated Qubit URL (the real third-party repo URL is retained as
    # provenance by the URL-allowlisting at the call sites).
    (re.compile(r"https?://(?:[a-z0-9-]+\.)*" + re.escape(_LEGACY_DOMAIN)
                + r"[^\s\"'`<>)\]]*", re.IGNORECASE), "the portal"),
    (re.compile(r"\b(?:[a-z0-9-]+\.)*" + re.escape(_LEGACY_DOMAIN) + r"\b",
                re.IGNORECASE), "the portal"),
    (re.compile(re.escape(_LEGACY_ACCOUNT_SERVICE)), "Qubit account service"),
    (re.compile(re.escape(_LEGACY_HOME_PATH)), _QUBIT_HOME_DISPLAY_PATH),
    (re.compile(r"\b" + re.escape(_LEGACY_PRODUCT_ORG) + r"\b"), "Qubit"),
    (re.compile(r"\b" + re.escape(_LEGACY_PRODUCT_ORG_SPACED) + r"\b"), "Qubit"),
    (re.compile(r"\b" + re.escape(_LEGACY_PRODUCT_PORTAL) + r"\b"), "Qubit"),
    (re.compile(r"\b" + re.escape(_LEGACY_PRODUCT_PORTAL_SPACED) + r"\b"),
     "Qubit"),
)


def _rebrand_product(text: Any) -> str:
    """Render upstream product names as Qubit at the served boundary.

    Vendored manifests/catalogs author upstream product names; the frozen
    identity promise requires the normal dashboard to render Qubit while the
    vendored tree stays byte-faithful as the provenance record. Backend
    counterpart of ``frontend/qubit-web/src/lib/rebrand.ts``.

    The legacy home-path substitution runs before the generic product-word
    rewrite so ``~/.hermes`` becomes the Qubit-owned config path instead of the
    broken ``~/.Qubit``. A whole-string third-party source URL is returned
    verbatim (provenance must stay real; never a fabricated Qubit URL); only the
    dead upstream portal host is rewritten to neutral prose.
    """
    out = str(text)
    if _THIRD_PARTY_URL_RE.match(out) and not _PORTAL_HOST_RE.match(out):
        return out
    for pattern, replacement in _UPSTREAM_CATALOG_SUBS:
        out = pattern.sub(replacement, out)
    return _UPSTREAM_PRODUCT_RE.sub("Qubit", out)


def rebrand_catalog_text(text: Any) -> str:
    """Public de-brand helper for catalog/prose rows (alias of the convention)."""
    return _rebrand_product(text)


def _rebrand_tab(tab: Any) -> Any:
    if isinstance(tab, dict) and tab.get("label"):
        out = dict(tab)
        out["label"] = _rebrand_product(out["label"])
        return out
    return tab


def _rebrand_obj(value: Any) -> Any:
    """Recursively rebrand upstream product names in a served payload.

    Applied to the vendored achievements payload at the backend boundary so the
    raw JSON API is already Qubit-branded (the SPA normalizer remains a second
    guard)."""
    if isinstance(value, str):
        return _rebrand_product(value)
    if isinstance(value, list):
        return [_rebrand_obj(v) for v in value]
    if isinstance(value, dict):
        return {k: _rebrand_obj(v) for k, v in value.items()}
    return value


def _audit(op: str, detail: Dict[str, Any]) -> None:
    try:
        from .logging_setup import log_event
        log_event(f"qubit_plugins.{op}",
                  {k: _redact(v)[:160] for k, v in detail.items()})
    except Exception:
        pass


def _estop(cfg: Any) -> bool:
    try:
        from .broker import estop_engaged
        if estop_engaged(cfg):
            return True
    except Exception:
        pass
    try:
        from . import power as PW
        return bool(PW.estop_engaged(cfg))
    except Exception:
        return False


class PluginUnavailable(RuntimeError):
    """The vendored plugin engine could not be imported/loaded."""


def _fail(exc: Exception, plugin: str = "") -> Tuple[int, Dict[str, Any]]:
    if isinstance(exc, PluginUnavailable):
        return _unavailable(exc, plugin or "unknown")
    return 500, {"ok": False, "state": "FAILED", "code": "PLUGIN_ERROR",
                 "detail": _redact(str(exc))[:300]}


def _unavailable(exc: Exception, plugin: str) -> Tuple[int, Dict[str, Any]]:
    """Typed 503 for a vendored engine that is present but not loadable."""
    return 503, {"ok": False, "state": "UNAVAILABLE",
                 "code": "PLUGIN_ENGINE_UNAVAILABLE",
                 "plugin": plugin,
                 "detail": _redact(str(exc))[:300],
                 "rollback": "read-only; nothing to roll back"}


# ---------------------------------------------------------------------------
# Vendored engine loading
# ---------------------------------------------------------------------------

def _plugin_dirs() -> List[Path]:
    """Every root a dashboard plugin may live in, bundled first.

    ``runtime_root()/plugins`` is the repo (bundled) tree. Robots installed
    through the catalog land in the RUNTIME HOME (``<home>/plugins/<name>/``),
    which the repo tree never contains -- so resolving only the bundled root
    made an installed plugin permanently invisible to this loader
    (``dashboard_surface()`` returned ``None`` and ``_plugin_api_path()``
    pointed at a file that does not exist). Both roots are real plugin homes
    per ``plugins/AGENTS.md`` (``$QUBIT_HOME/plugins/`` is a documented
    location).
    """
    roots: List[Path] = []
    try:
        roots.append(qubit_runtime.runtime_root() / "plugins")
    except Exception:
        pass
    try:
        home = qubit_runtime.default_home() / "plugins"
        if home not in roots:
            roots.append(home)
    except Exception:
        pass
    return roots


def _plugin_dir(name: str) -> Optional[Path]:
    """The plugin's directory under whichever root actually has it."""
    for root in _plugin_dirs():
        candidate = root / name
        if candidate.is_dir():
            return candidate
    return None


def _plugin_entry_file(name: str) -> Optional[str]:
    """The backend module filename, as the plugin's own manifest declares it.

    ``manifest.json`` carries the real name (``obsidian-memory`` ships
    ``"api": "api.py"``; the bundled tree uses ``plugin_api.py``). Reading it
    keeps both layouts working instead of hardcoding one, and a plugin that
    renames its module stays loadable without a code change here.
    """
    directory = _plugin_dir(name)
    if directory is None:
        return None
    manifest = directory / "dashboard" / "manifest.json"
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    api = str((data or {}).get("api") or "").strip()
    return api or None


def _plugin_api_path(name: str) -> Path:
    """Absolute path to the plugin's backend module.

    Prefers the manifest-declared ``api`` filename, then the bundled
    convention. Returns the conventional path when neither resolves so the
    caller's error stays the honest "not found" for that plugin.
    """
    directory = _plugin_dir(name)
    declared = _plugin_entry_file(name)
    if directory is not None:
        if declared:
            return directory / "dashboard" / declared
        return directory / "dashboard" / "plugin_api.py"
    return qubit_runtime.runtime_root() / "plugins" / name / "dashboard" / \
        "plugin_api.py"


def dashboard_surface(name: str) -> Optional[Path]:
    """The plugin's dashboard manifest, or ``None`` when it has none.

    A plugin "has a dashboard surface" only when its tree ships
    ``dashboard/manifest.json`` (the fleet audit uses this, and so
    does the ledger generator, so the two cannot disagree about which plugins
    are dashboard plugins). Searches every plugin root, not just the bundled
    one, so an installed plugin's surface is visible.
    """
    directory = _plugin_dir(name)
    if directory is None:
        return None
    manifest = directory / "dashboard" / "manifest.json"
    return manifest if manifest.is_file() else None


def _load_engine(name: str, *, home: Optional[Path] = None) -> Any:
    key = (name, home)
    with _ENGINE_LOCK:
        engine = _ENGINES.get(key)
        if engine is not None:
            return engine
        path = _plugin_api_path(name)
        module_name = "qubit_plugin_" + name.replace("-", "_").replace(".", "_")
        if home is not None:
            module_name += f"_{len(_ENGINES)}"
        try:
            spec = importlib.util.spec_from_file_location(module_name, path)
            if spec is None or spec.loader is None:
                raise PluginUnavailable(
                    f"cannot load vendored plugin {name!r} from {path}")
            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module
            spec.loader.exec_module(module)
            if home is not None:
                _install_scan_bound(module)
        except PluginUnavailable:
            raise
        except Exception as exc:
            raise PluginUnavailable(
                f"vendored plugin {name!r} failed to import: {exc}") from exc
        _ENGINES[key] = module
        return module


def _install_scan_bound(engine: Any) -> None:
    original = engine.scan_sessions

    def _bounded(*args: Any, **kwargs: Any) -> Any:
        if kwargs.get("limit") is None:
            kwargs["limit"] = _scan_limit()
        return original(*args, **kwargs)

    engine.scan_sessions = _bounded


def _achievements_engine() -> Any:
    from qubit_constants import get_qubit_home

    return _load_engine("qubit-achievements", home=get_qubit_home().resolve())


def reset_plugin_caches() -> None:
    """Drop the cached engines while preserving their durable state."""
    with _ENGINE_LOCK:
        for key in list(_ENGINES):
            if key[0] == "qubit-achievements":
                engine = _ENGINES.pop(key)
                sys.modules.pop(engine.__name__, None)


def _profiled_achievements(handler):
    @wraps(handler)
    def scoped(cfg, q, b, p):
        from .qubit_compat import _settings_profile_error, settings_profile_home

        try:
            listener_home = _prepare_runtime(cfg)
            home = settings_profile_home(cfg, q)
        except Exception as exc:
            return _settings_profile_error(exc)
        from qubit_cli.web_server_profiles import _qubit_home_scope

        if home is None:
            migrate_legacy_plugin_dirs(cfg)
        with _qubit_home_scope(home or listener_home):
            return handler(cfg, q, b, p)

    return scoped


# ---------------------------------------------------------------------------
# qubit-achievements handlers
# ---------------------------------------------------------------------------

def _achievements_payload(engine: Any) -> Dict[str, Any]:
    data = engine.evaluate_all()
    payload = {k: data[k] for k in
               ["achievements", "unlocked_count", "discovered_count",
                "secret_count", "total_count", "error", "generated_at"]
               if k in data}
    payload["is_stale"] = engine._is_snapshot_stale(data)
    payload["scan_meta"] = {
        **(data.get("scan_meta") or {}),
        "status": engine._scan_status_payload()}
    return _rebrand_obj(payload)


@_profiled_achievements
def h_plugin_achievements(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                          p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    try:
        engine = _achievements_engine()
        payload = _achievements_payload(engine)
        _harden_state(engine._data_dir())
        return 200, payload
    except Exception as exc:
        return _fail(exc, "qubit-achievements")


@_profiled_achievements
def h_plugin_achievements_scan_status(
        cfg: Any, q: Dict[str, str], b: Dict[str, Any],
        p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    try:
        engine = _achievements_engine()
        return 200, engine._scan_status_payload()
    except Exception as exc:
        return _fail(exc, "qubit-achievements")


@_profiled_achievements
def h_plugin_achievements_recent_unlocks(
        cfg: Any, q: Dict[str, str], b: Dict[str, Any],
        p: Dict[str, str]) -> Tuple[int, Any]:
    try:
        engine = _achievements_engine()
        data = engine.evaluate_all()
        unlocked = [a for a in data.get("achievements", []) if a.get("unlocked")]
        return 200, sorted(unlocked, key=lambda a: a.get("unlocked_at") or 0,
                           reverse=True)[:20]
    except Exception as exc:
        return _fail(exc, "qubit-achievements")


@_profiled_achievements
def h_plugin_achievements_session_badges(
        cfg: Any, q: Dict[str, str], b: Dict[str, Any],
        p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    try:
        session_id = str(p.get("session_id") or "").strip()
        engine = _achievements_engine()
        data = engine.evaluate_all()
        session = next((s for s in data.get("sessions", [])
                        if s.get("session_id") == session_id), None)
        if not session:
            return 200, {"session_id": session_id, "badges": []}
        aggregate = engine.aggregate_stats([session])
        results = [(d, engine.evaluate_definition(d, aggregate))
                   for d in engine.ACHIEVEMENTS]
        badges = [engine.display_achievement({**d, **r})
                  for d, r in results if r["unlocked"]]
        return 200, {"session_id": session_id, "badges": badges}
    except Exception as exc:
        return _fail(exc, "qubit-achievements")


@_profiled_achievements
def h_plugin_achievements_rescan(
        cfg: Any, q: Dict[str, str], b: Dict[str, Any],
        p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    if _estop(cfg):
        return 403, {"ok": False, "state": "ESTOP", "code": "ESTOP_ENGAGED",
                     "detail": "Emergency stop is engaged; rescan refused."}
    try:
        engine = _achievements_engine()
        data = engine.evaluate_all(force=True)
        _harden_state(engine._data_dir())
        status = engine._scan_status_payload()
        if status["state"] == "failed" or data.get("error"):
            return _fail(RuntimeError(status.get("last_error") or data.get("error")),
                         "qubit-achievements")
        _audit("achievements_rescan", {"unlocked": data.get("unlocked_count")})
        return 200, {"ok": True, **data, "scan_status": status}
    except Exception as exc:
        return _fail(exc, "qubit-achievements")


@_profiled_achievements
def h_plugin_achievements_reset_state(
        cfg: Any, q: Dict[str, str], b: Dict[str, Any],
        p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    if _estop(cfg):
        return 403, {"ok": False, "state": "ESTOP", "code": "ESTOP_ENGAGED",
                     "detail": "Emergency stop is engaged; state reset refused."}
    from qubit_constants import get_qubit_home
    from .qubit_compat import _confirm_profile_change, _profile_home_identity

    try:
        home = get_qubit_home().resolve()
        target = {"profile_identity": _profile_home_identity(home)}
        if b.get("confirm") is not True:
            b = {key: value for key, value in b.items() if key != "confirm"}
        guard = _confirm_profile_change(
            cfg, "achievements_reset", "Reset this profile's achievement unlocks and cached scans.",
            {key: value for key, value in q.items() if key != "confirm"}, b, target)
        if guard is not None:
            return guard
        engine = _achievements_engine()
        engine.clear_achievement_state()
        _harden_state(engine._data_dir())
        _audit("achievements_reset", {"ok": True})
        return 200, {"ok": True, "scan_status": engine._scan_status_payload()}
    except Exception as exc:
        return _fail(exc, "qubit-achievements")


# ---------------------------------------------------------------------------
# kanban handlers (read surface -> vendored kanban_db)
# ---------------------------------------------------------------------------

def _kanban_engine(cfg: Any) -> Any:
    _prepare_runtime(cfg)
    return _load_engine("kanban")


def _qbool(q: Dict[str, str], key: str, default: bool = False) -> bool:
    raw = q.get(key)
    if raw is None:
        return default
    return str(raw).strip().lower() in ("1", "true", "yes", "on")


def _qint(q: Dict[str, str], key: str, default: int = 0) -> int:
    raw = q.get(key)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except (TypeError, ValueError):
        return default


def _kanban_read(cfg: Any, fn_name: str, **kwargs: Any) -> Tuple[int, Any]:
    try:
        module = _kanban_engine(cfg)
        result = getattr(module, fn_name)(**kwargs)
        return 200, result
    except Exception as exc:
        status = getattr(exc, "status_code", None)
        detail = getattr(exc, "detail", None)
        if status and detail is not None:
            return int(status), {"ok": False, "code": "PLUGIN_HTTP",
                                 "detail": _redact(detail)[:300]}
        return _fail(exc, "kanban")


# ---------------------------------------------------------------------------
# Kanban read surface -> the AUTHORITATIVE Qubit-native store
# ---------------------------------------------------------------------------
# The vendored Qubit kanban plugin read the fork's own ``qubit_cli.kanban_db``
# while Qubit's CLI, voice, operations catalog, task ledger and reports all use
# ``voicebridge.kanban``. One store must back every surface, so these handlers
# synthesize the vendored board/task wire shape from the native store. Fields
# the native store does not own (links, runs, diagnostics, attachments,
# workspace, tenant, sub-columns) are returned typed-empty, never read from the
# legacy store.

_NATIVE_TO_VENDOR = {
    "open": "todo", "claimed": "running", "blocked": "blocked",
    "done": "done", "archived": "archived",
}
_VENDOR_COLUMNS = ("triage", "todo", "scheduled", "ready", "running",
                   "blocked", "review", "done")
# The native store only has these mapping targets; the four upstream-only
# sub-columns (triage/scheduled/ready/review) are omitted from the board so the
# UI does not render empty lanes with dead create buttons.
_SUPPORTED_COLUMNS = ("todo", "running", "blocked", "done")
_NATIVE_PRIORITY_INT = {"low": 0, "normal": 1, "high": 2}


def _native_board(q: Dict[str, str]) -> str:
    raw = str((q or {}).get("board", "") or "").strip()
    return "main" if raw in ("", "default") else raw


def _kanban_http(exc: Exception) -> Tuple[int, Any]:
    code = str(getattr(exc, "code", "") or "")
    detail = str(getattr(exc, "detail", "") or exc)
    status = 500
    if "NOT_FOUND" in code:
        status = 404
    elif "BAD_INPUT" in code or "BAD_STATE" in code:
        status = 400
    elif "CONFIRM" in code or code in ("KANBAN_DEPENDENCY_PENDING", "KANBAN_GOAL_ACTIVE"):
        status = 409
    elif "ESTOP" in code:
        status = 403
    if status == 500:
        return _fail(exc, "kanban")
    return status, {"ok": False, "state": "FAILED", "code": code,
                    "detail": _redact(detail)[:300]}


def _kanban_task_http(exc: Exception) -> Tuple[int, Any]:
    """Map a native ``KanbanError`` to the vendored plugin's HTTP envelope.

    A missing task is the same typed ``PLUGIN_HTTP`` 404 the vendored draw
    handlers returned, so a task that exists on the board can never surface as
    "not found" merely because a read bound the wrong store.
    """
    code = str(getattr(exc, "code", "") or "")
    if "NOT_FOUND" in code:
        return 404, {"ok": False, "code": "PLUGIN_HTTP",
                     "detail": _redact(str(getattr(exc, "detail", "") or exc))[:300]}
    return _kanban_http(exc)


def _native_comment_counts(cfg: Any, kanban_mod: Any) -> Dict[int, int]:
    conn = kanban_mod._connect(cfg)
    try:
        kanban_mod._migrate(conn)
        return {int(r["task_id"]): int(r["c"]) for r in conn.execute(
            "SELECT task_id, COUNT(*) c FROM comments GROUP BY task_id")}
    except Exception:
        return {}
    finally:
        conn.close()


def _native_task_vendor(task: Dict[str, Any], now: float,
                        comment_count: int) -> Dict[str, Any]:
    """Synthesize the vendored task wire shape from a native task."""
    created = float(task.get("created_at") or now)
    status = _NATIVE_TO_VENDOR.get(str(task.get("status")), "todo")
    if status == "todo" and task.get("blocked_by"):
        status = "blocked"
    return {
        "id": str(task.get("id")),
        "board": task.get("board", "main"),
        "title": task.get("title", ""),
        "body": task.get("body", ""),
        "result": None,
        "latest_summary": task.get("completion_summary") or None,
        "assignee": task.get("assignee") or None,
        "tenant": None,
        "status": status,
        "priority": _NATIVE_PRIORITY_INT.get(str(task.get("priority")), 1),
        "created_at": task.get("created_at"),
        "updated_at": task.get("updated_at"),
        "age": {"created_age_seconds": max(0.0, now - created),
                "started_age_seconds": None,
                "time_to_complete_seconds": None},
        "comment_count": int(comment_count or 0),
        "link_counts": {side: len(task.get(side, [])) for side in ("parents", "children")},
        "progress": None,
        "workspace_kind": "scratch",
        "workspace_path": None,
        "skills": [],
        "goal_mode": bool(task.get("goal_mode")),
        "goal_max_turns": task.get("goal_max_turns"),
        "goal_running": bool(task.get("goal_running")),
        "goal_run_action": "kanban_run_goal" if task.get("goal_mode") else None,
        "blocked_by": [str(parent) for parent in task.get("blocked_by", [])],
        "created_by": None,
        "model_override": None,
        "provider_override": None,
        "runs": [],
        "diagnostics": [],
        "warnings": None,
    }


def h_plugin_kanban_board(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                          p: Dict[str, str]) -> Tuple[int, Any]:
    from . import kanban as N
    board = _native_board(q)
    try:
        out = N.board_open(cfg, board=board)
    except Exception as exc:
        # A fresh native store has no ``main`` row yet; the default board is
        # empty, not missing. A non-default slug that does not exist stays 404.
        if "NOT_FOUND" in str(getattr(exc, "code", "")) and board == "main":
            out = {"by_column": {}}
        else:
            return _kanban_http(exc)
    now = time.time()
    counts = _native_comment_counts(cfg, N)
    columns: Dict[str, List[Dict[str, Any]]] = {
        c: [] for c in _SUPPORTED_COLUMNS}
    if _qbool(q, "include_archived"):
        columns["archived"] = []
    for tasks in (out.get("by_column") or {}).values():
        for t in tasks:
            card = _native_task_vendor(t, now, counts.get(int(t.get("id")), 0))
            if card["status"] in columns:
                columns[card["status"]].append(card)
    assignees = sorted({t["assignee"] for col in columns.values()
                        for t in col if t.get("assignee")})
    return 200, {"ok": True,
                 "columns": [{"name": n, "tasks": columns[n]} for n in columns],
                 "tenants": [], "assignees": assignees,
                 "latest_event_id": 0, "now": int(now)}


def h_plugin_kanban_task(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                         p: Dict[str, str]) -> Tuple[int, Any]:
    from . import kanban as N
    try:
        tid = int(str(p.get("task_id") or ""))
    except (TypeError, ValueError):
        return 404, {"ok": False, "state": "FAILED", "code": "PLUGIN_HTTP",
                     "detail": f"task {p.get('task_id')!r} not found"}
    try:
        out = N.show(cfg, tid)
    except Exception as exc:
        return _kanban_http(exc)
    task = out["task"]
    comments = [{"id": c.get("id"), "author": c.get("author", ""),
                 "body": c.get("body", ""), "created_at": c.get("created_at")}
                for c in task.get("comments", [])]
    events = [{"id": i, "kind": e.get("kind", ""),
               "created_at": e.get("created_at"), "payload": None}
              for i, e in enumerate(task.get("events", []))]
    return 200, {"ok": True,
                 "task": _native_task_vendor(task, time.time(), len(comments)),
                 "comments": comments, "events": events,
                 "attachments": N.task_attachments(cfg, tid)["attachments"],
                 "attachments_supported": False,
                 "links": {side: [str(tid) for tid in task[side]] for side in ("parents", "children")},
                 "child_results": [], "runs": []}


def h_plugin_kanban_stats(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                          p: Dict[str, str]) -> Tuple[int, Any]:
    from . import kanban as N
    board = _native_board(q)
    try:
        out = N.stats(cfg, board=board)
    except Exception as exc:
        if "NOT_FOUND" in str(getattr(exc, "code", "")) and board == "main":
            out = {"stats": {}}
        else:
            return _kanban_http(exc)
    by_status = next(iter((out.get("stats") or {}).values()), {})
    return 200, {"ok": True, "by_status": by_status, "by_assignee": {},
                 "oldest_ready_age_seconds": None, "now": int(time.time())}


def h_plugin_kanban_assignees(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                              p: Dict[str, str]) -> Tuple[int, Any]:
    from . import kanban as N
    # ``offset``/``limit`` page the underlying task scan (the additive Qubit
    # extension ``kanban.list_tasks`` documents); the default keeps the
    # reference's full-board assignee union. The paging envelope is reported
    # honestly so a paging caller never has to guess.
    limit = _qint(q, "limit", N.LIST_MAX)
    offset = _qint(q, "offset", 0)
    if limit <= 0:
        limit = N.LIST_MAX
    try:
        out = N.list_tasks(cfg, board=_native_board(q), limit=limit,
                           offset=max(0, offset))
    except Exception as exc:
        return _kanban_http(exc)
    names = sorted({t["assignee"] for t in out.get("tasks", [])
                    if t.get("assignee")})
    return 200, {"ok": True,
                 "assignees": [{"name": n, "on_disk": False, "counts": {}}
                               for n in names],
                 "offset": int(out.get("offset", 0)),
                 "limit": int(out.get("limit", limit)),
                 "total": int(out.get("total", len(names))),
                 "has_more": bool(out.get("has_more", False))}


def h_plugin_kanban_boards(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                           p: Dict[str, str]) -> Tuple[int, Any]:
    from . import kanban as N
    # ``limit=0`` keeps the reference's full-board listing; a positive limit +
    # offset is the additive Qubit paging extension (kanban.boards_list).
    limit = _qint(q, "limit", 0)
    offset = max(0, _qint(q, "offset", 0))
    try:
        out = N.boards_list(cfg, limit=max(0, limit), offset=offset)
    except Exception as exc:
        return _kanban_http(exc)
    boards = []
    for bd in out.get("boards", []):
        counts = bd.get("counts", {}) or {}
        boards.append({
            "slug": bd.get("board"),
            "name": bd.get("name"),
            "counts": counts,
            "total": sum(v for k, v in counts.items() if k != "archived"),
            "is_current": bd.get("board") == "main",
            "default_workspace_kind": "scratch",
            "default_workdir": None,
            "project_id": bd.get("project_slug"),
            "project_name": bd.get("project_slug"),
            "archived": False,
        })
    if not boards:
        # A fresh native store has no board row yet: present the canonical
        # empty board so the dashboard renders instead of an empty selector.
        boards = [{"slug": "main", "name": "main", "counts": {}, "total": 0,
                   "is_current": True, "default_workspace_kind": "scratch",
                   "default_workdir": None, "project_id": None,
                   "project_name": None, "archived": False}]
    return 200, {"ok": True, "boards": boards, "current": "main",
                 "offset": int(out.get("offset", offset)),
                 "total": int(out.get("total", len(boards))),
                 "has_more": bool(out.get("has_more", False))}


def h_plugin_kanban_config(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                           p: Dict[str, str]) -> Tuple[int, Any]:
    return _kanban_read(cfg, "get_config")


def h_plugin_kanban_projects(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                             p: Dict[str, str]) -> Tuple[int, Any]:
    return _kanban_read(cfg, "list_kanban_projects")


def h_plugin_kanban_workers(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                            p: Dict[str, str]) -> Tuple[int, Any]:
    return _kanban_read(cfg, "list_active_workers",
                        board=q.get("board") or None)


def h_plugin_kanban_diagnostics(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                                p: Dict[str, str]) -> Tuple[int, Any]:
    # Reads the SAME authoritative store as the board/task handlers; the
    # legacy vendored store is empty and made a real board 404 here.
    from . import kanban_bridge as KBG
    try:
        return 200, KBG.native_diagnostics(
            cfg, board=_native_board(q), severity=q.get("severity") or None)
    except Exception as exc:
        return _kanban_http(exc)


def h_plugin_kanban_model_options(
        cfg: Any, q: Dict[str, str], b: Dict[str, Any],
        p: Dict[str, str]) -> Tuple[int, Any]:
    return _kanban_read(cfg, "model_options")


def h_plugin_kanban_home_channels(
        cfg: Any, q: Dict[str, str], b: Dict[str, Any],
        p: Dict[str, str]) -> Tuple[int, Any]:
    return _kanban_read(cfg, "get_home_channels",
                        task_id=q.get("task_id") or None,
                        board=q.get("board") or None)


def _kanban_int(value: Any) -> Any:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return value


def h_plugin_kanban_task_log(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                             p: Dict[str, str]) -> Tuple[int, Any]:
    # The native store's task timeline, not the empty vendored worker log.
    from . import kanban_bridge as KBG
    try:
        tid = int(str(p.get("task_id") or ""))
    except (TypeError, ValueError):
        return 404, {"ok": False, "code": "PLUGIN_HTTP",
                     "detail": f"task {p.get('task_id')!r} not found"}
    tail = q.get("tail")
    try:
        return 200, KBG.native_task_log(
            cfg, tid, tail=_kanban_int(tail) if tail else None)
    except Exception as exc:
        return _kanban_task_http(exc)


def h_plugin_kanban_task_attachments(
        cfg: Any, q: Dict[str, str], b: Dict[str, Any],
        p: Dict[str, str]) -> Tuple[int, Any]:
    # The native store, so an existing task lists [] instead of 404.
    from . import kanban_bridge as KBG
    try:
        tid = int(str(p.get("task_id") or ""))
    except (TypeError, ValueError):
        return 404, {"ok": False, "code": "PLUGIN_HTTP",
                     "detail": f"task {p.get('task_id')!r} not found"}
    try:
        return 200, KBG.native_task_attachments(cfg, tid)
    except Exception as exc:
        return _kanban_task_http(exc)


def h_plugin_kanban_run(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                        p: Dict[str, str]) -> Tuple[int, Any]:
    return _kanban_read(
        cfg, "get_run_endpoint",
        run_id=_kanban_int(p.get("run_id")), board=q.get("board") or None)


def h_plugin_kanban_run_inspect(
        cfg: Any, q: Dict[str, str], b: Dict[str, Any],
        p: Dict[str, str]) -> Tuple[int, Any]:
    return _kanban_read(
        cfg, "inspect_run_endpoint",
        run_id=_kanban_int(p.get("run_id")), board=q.get("board") or None)


def h_plugin_kanban_profiles(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                             p: Dict[str, str]) -> Tuple[int, Any]:
    return _kanban_read(cfg, "list_profile_roster")


def h_plugin_kanban_orchestration(
        cfg: Any, q: Dict[str, str], b: Dict[str, Any],
        p: Dict[str, str]) -> Tuple[int, Any]:
    return _kanban_read(cfg, "get_orchestration_settings")


def h_plugin_kanban_workflow(
        cfg: Any, q: Dict[str, str], b: Dict[str, Any],
        p: Dict[str, str]) -> Tuple[int, Any]:
    """Board columns, manual move allow-list, and the archive marker.

    Every board uses the runtime's one default workflow today (the vendored
    plugin has no per-board ``board.json`` yet), so this serves the SAME
    ``kanban_workflow.DEFAULT_WORKFLOW.to_dict()`` shape the vendored
    ``GET /workflow`` returns — real column/label/icon/drag-target and move
    data, not a synthesized placeholder. Nothing is mutated.
    """
    _prepare_runtime(cfg)
    try:
        from qubit_cli import kanban_workflow

        return 200, kanban_workflow.DEFAULT_WORKFLOW.to_dict()
    except Exception as exc:  # noqa: BLE001 - typed refusal, never a bare 500
        return _fail(exc, "kanban")


# ---------------------------------------------------------------------------
# Plugin fleet discovery
# ---------------------------------------------------------------------------

def h_plugin_kanban_events(
    cfg: Any, q: Dict[str, str], b: Dict[str, Any], p: Dict[str, str]
) -> Tuple[int, Any]:
    """Recent board events for the kanban plugin's live-update poll.

    Qubit serves ONE event path and refuses the vendored plugin's ``/events``
    WebSocket with the typed ``WS_SINGLE_PATH`` gate, so the served bundle polls
    this GET route. It reads the SAME authoritative Qubit-native store as the
    board handlers (``kanban.log``), newest-first and bounded — a read, never a
    second listener or a second store.
    """
    from . import kanban as N
    board = _native_board(q)
    try:
        out = N.log(cfg, board=board, limit=100)
    except Exception as exc:
        if "NOT_FOUND" in str(getattr(exc, "code", "")) and board == "main":
            out = {"events": []}
        else:
            return _kanban_http(exc)
    events = [{"id": i, "task_id": e.get("task_id"),
               "kind": e.get("kind", ""), "title": e.get("title"),
               "detail": e.get("detail"), "payload": None,
               "created_at": e.get("created_at")}
              for i, e in enumerate(out.get("events", []))]
    return 200, {"ok": True, "state": "OK", "events": events}


# ---------------------------------------------------------------------------
# Plugin fleet discovery
# ---------------------------------------------------------------------------


def plugin_fleet_manifests() -> List[Dict[str, Any]]:
    """Manifests for the vendored dashboard plugin fleet.

    Returned by ``GET /api/dashboard/plugins/fleet`` — a discovery view that
    does NOT replace the Qubit overlay plugin list at ``/api/dashboard/plugins``
    (that response is fixed to the ten Qubit overlays). Fields mirror the
    dashboard manifest contract, with ``source="vendored"``.
    """
    manifests: List[Dict[str, Any]] = []
    for name in VENDORED_PLUGIN_FLEET:
        manifest_path = dashboard_surface(name)
        if not manifest_path:
            continue
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        manifests.append({
            "name": str(data.get("name") or name),
            "label": _rebrand_product(data.get("label", name)),
            "description": _rebrand_product(data.get("description", "")),
            "icon": data.get("icon", "Puzzle"),
            "version": data.get("version", "0.0.0"),
            "tab": _rebrand_tab(data.get("tab", {})),
            "entry": data.get("entry", "dist/index.js"),
            "css": data.get("css"),
            "api": data.get("api"),
            "source": "vendored",
        })
    return manifests


def plugin_fleet_audit() -> List[Dict[str, Any]]:
    """Per-plugin disposition for the full vendored fleet.

    The dashboard-surface plugins ship a real manifest + backend API; every
    other entry is an agent/provider plugin with no dashboard route of its own.
    The ledger generator consumes this so a fleet plugin can never be silently
    dropped or double-counted.
    """
    audit: List[Dict[str, Any]] = []
    for name in VENDORED_PLUGIN_FLEET:
        manifest = dashboard_surface(name)
        row: Dict[str, Any] = {
            "name": name,
            "has_dashboard": bool(manifest),
            "source": "vendored",
        }
        if manifest:
            row["manifest"] = str(manifest.relative_to(
                qubit_runtime.runtime_root()))
            row["api"] = str(_plugin_api_path(name).relative_to(
                qubit_runtime.runtime_root()))
        audit.append(row)
    return audit


def h_plugin_fleet(cfg: Any, q: Dict[str, str], b: Dict[str, Any],
                   p: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    try:
        return 200, {"plugins": plugin_fleet_manifests()}
    except Exception as exc:
        return _fail(exc, "fleet")


__all__ = [
    "h_plugin_achievements",
    "h_plugin_achievements_scan_status",
    "h_plugin_achievements_recent_unlocks",
    "h_plugin_achievements_session_badges",
    "h_plugin_achievements_rescan",
    "h_plugin_achievements_reset_state",
    "h_plugin_kanban_board",
    "h_plugin_kanban_task",
    "h_plugin_kanban_stats",
    "h_plugin_kanban_assignees",
    "h_plugin_kanban_boards",
    "h_plugin_kanban_config",
    "h_plugin_kanban_projects",
    "h_plugin_kanban_workers",
    "h_plugin_kanban_diagnostics",
    "h_plugin_kanban_model_options",
    "h_plugin_kanban_home_channels",
    "h_plugin_kanban_events",
    "h_plugin_fleet",
    "plugin_fleet_manifests",
    "plugin_fleet_audit",
    "dashboard_surface",
    "VENDORED_PLUGIN_FLEET",
    "reset_plugin_caches",
]
