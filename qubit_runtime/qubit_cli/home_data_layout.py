"""Machine-specific state excluded from portable home transfers."""
from __future__ import annotations


# Dependency generations, downloaded tools, and partial transfers belong to this machine.
PM_RUNTIME_ROOT_DIRS = frozenset({"installs", "tools", "cache"})

# `qubit proxy start`'s caller token and the ``.proxy_token.<random>.tmp`` file it stages beside it
# (qubit_cli.proxy.cli). Valid only for the proxy that wrote it, so a backup neither archives nor restores them.
PROXY_TOKEN_FILE = "proxy_token"
# The home's dotenv files: provider secrets, and the 1Password service-account token that
# load_qubit_dotenv() bootstraps from (it resolves every op:// reference the account can read).
HOME_ENV_FILES = (".env", ".op.env")


def profile_root_entry(parts: tuple[str, ...]) -> str | None:
    """Locate a home-root entry without excluding same-named skill/plugin data."""
    if len(parts) >= 3 and parts[0] == "profiles":
        return parts[2]
    return parts[0] if parts else None


def is_proxy_token_path(parts: tuple[str, ...]) -> bool:
    """True for a home-relative path inside the proxy token or its staging file, at the Qubit root
    or a ``profiles/<name>/`` root; other ``.tmp`` names and same-named entries deeper in a tree are
    not matched. Case-folded like the profile credential paths: on a case-insensitive filesystem
    ``Profiles/work/PROXY_TOKEN`` IS the token."""
    folded = tuple(part.casefold() for part in parts)
    name = folded[2] if len(folded) >= 3 and folded[0] == "profiles" else (folded[0] if folded else "")
    return name == PROXY_TOKEN_FILE or (name.startswith(f".{PROXY_TOKEN_FILE}.") and name.endswith(".tmp"))
