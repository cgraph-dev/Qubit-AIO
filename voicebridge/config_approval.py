"""Bind a settings approval to the persisted fields it would change."""

import hashlib
import json
from pathlib import Path
from collections.abc import Iterable
from typing import Any


def config_layers(path: Path, overrides: dict[str, Any]) -> tuple[dict[str, Any], ...]:
    from qubit_cli.config_backend import read_config_doc
    from qubit_cli.web_server_config import _normalize_config_for_web
    from .qubit_compat import _flatten_config

    try:
        raw = read_config_doc(path)
    except FileNotFoundError:
        raw = None
    runtime = _flatten_config(_normalize_config_for_web(raw if isinstance(raw, dict) else {}))
    return runtime, overrides


def revision(layers: tuple[dict[str, Any], ...], fields: Iterable[str]) -> str:
    selected = [{key: record[key] for key in fields if key in record} for record in layers]
    return hashlib.sha256(json.dumps(selected, sort_keys=True, default=str).encode()).hexdigest()


def field_revision(path: Path, fields: dict[str, Any], overrides: dict[str, Any]) -> str:
    return revision(config_layers(path, overrides), fields)


def draft_layers(cfg: Any, home: Path | None) -> tuple[dict[str, Any], ...]:
    from .qubit_compat import _config_overrides_read_path, _load_json_store
    from .qubit_runtime import ensure_path, runtime_home_for_cfg

    ensure_path()
    overrides = {} if home is not None else _load_json_store(_config_overrides_read_path(cfg))
    return config_layers((home or runtime_home_for_cfg(cfg)) / "config.yaml", overrides)


def draft_response(config: dict[str, Any], layers: tuple[dict[str, Any], ...]) -> dict[str, Any]:
    from .qubit_compat import _flatten_config, _is_secret_config_key

    safe = _public_layers(layers)
    return {"config": config, "field_versions": {
        key: revision(safe, (key,)) for key in _flatten_config(config)
        if not _is_secret_config_key(key)
    }, "missing_version": revision(safe, ())}


def _public_layers(layers: tuple[dict[str, Any], ...]) -> tuple[dict[str, Any], ...]:
    from .qubit_compat import _redact_config_tree
    from .webui import _redact_served

    return tuple(_redact_served(_redact_config_tree(layer)) for layer in layers)


def changed_draft_fields(layers: tuple[dict[str, Any], ...],
                         fields: dict[str, Any], versions: dict[str, str]) -> bool:
    safe = _public_layers(layers)
    return any(versions.get(key) != revision(safe, (key,)) for key in fields)


def conflict() -> tuple[int, dict[str, Any]]:
    return 409, {"ok": False, "code": "CONFIG_EDIT_CONFLICT",
                 "detail": "A setting in this save changed while you were editing. Review the current values and save again."}
