"""Editable dashboard settings metadata and field validation."""

import math
from typing import Any


_VAULT_TOKEN_ENV_FIELDS = {
    "secrets.bitwarden.access_token_env",
    "secrets.onepassword.service_account_token_env",
    "vault.onepassword.service_account_token_env",
}


def valid_vault_token_env_names(values: dict[str, Any]) -> bool:
    fields = _VAULT_TOKEN_ENV_FIELDS.intersection(values)
    if not fields:
        return True
    from agent.secret_sources.base import is_valid_env_name

    return all(isinstance(value, str) and (
        not value or value == value.strip() and is_valid_env_name(value)
    ) for value in (values[key] for key in fields))


def editable_schema(schema: Any) -> Any:
    from .qubit_compat import _is_secret_config_key

    if not isinstance(schema, dict) or not isinstance(schema.get("fields"), dict):
        return schema
    fields = {
        key: value for key, value in schema["fields"].items()
        if key not in {"terminal", "memory.provider", "gateway.multiplex_profiles"}
        and not key.startswith("terminal.")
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


def normalize_wake_input_device(values: dict[str, Any]) -> bool:
    key = "wake_word.input_device"
    if key not in values:
        return True
    device = values[key]
    if isinstance(device, str):
        values[key] = device.strip() or None
        return True
    return device is None or type(device) is int


def normalize_gateway_service_choice(values: dict[str, Any]) -> bool:
    key = "gateway.service_install_choice"
    if key not in values:
        return True
    choice = values[key]
    if choice == "":
        values[key] = None
        return True
    return choice in (None, "install", "decline")
