"""Bind a settings approval to the persisted fields it would change."""

import hashlib
import json
from pathlib import Path
from typing import Any


def field_revision(path: Path, fields: dict[str, Any], overrides: dict[str, Any]) -> str:
    from qubit_cli.config_backend import read_config_doc
    from qubit_cli.web_server_config import _normalize_config_for_web
    from .qubit_compat import _flatten_config

    try:
        raw = read_config_doc(path)
    except FileNotFoundError:
        raw = None
    runtime = _flatten_config(_normalize_config_for_web(raw if isinstance(raw, dict) else {}))
    selected = [
        {key: record[key] for key in fields if key in record}
        for record in (runtime, overrides)
    ]
    return hashlib.sha256(json.dumps(selected, sort_keys=True, default=str).encode()).hexdigest()


def conflict() -> tuple[int, dict[str, Any]]:
    return 409, {"ok": False, "code": "CONFIG_EDIT_CONFLICT",
                 "detail": "A setting in this save changed after approval was requested. Review the current values and save again."}
