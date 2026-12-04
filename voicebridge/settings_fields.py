"""Editable dashboard settings metadata and field validation."""

import math
from typing import Any


def editable_schema(schema: Any) -> Any:
    from .qubit_compat import _is_secret_config_key

    if not isinstance(schema, dict) or not isinstance(schema.get("fields"), dict):
        return schema
    fields = {
        key: value for key, value in schema["fields"].items()
        if key not in {"terminal", "memory.provider"} and not key.startswith("terminal.")
        and not _is_secret_config_key(key)
    }
    return {**schema, "fields": fields}


def normalize_compression_timeout(values: dict[str, Any]) -> bool:
    key = "auxiliary.compression.no_progress_timeout"
    if key not in values:
        return True
    timeout = values[key]
    if isinstance(timeout, str):
        try:
            timeout = float(timeout) if timeout.strip() else None
        except ValueError:
            return False
    if timeout is not None and (
        type(timeout) not in (int, float) or timeout <= 0
        or (type(timeout) is float and not math.isfinite(timeout))
    ):
        return False
    values[key] = timeout
    return True
