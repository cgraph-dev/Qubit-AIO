"""Item 15 integration with a real, disposable Unix pass store and GPG key."""

import hmac
import os
from pathlib import Path
import secrets
import shlex
import shutil
import subprocess
import sys
import tempfile

import pytest
import yaml

from voicebridge import env_store
from voicebridge.providers.credentials import redact_ref, resolve_key


@pytest.mark.skipif(
    os.name != "posix" or not all(shutil.which(x) for x in ("pass", "gpg", "gpgconf")),
    reason="requires Unix pass and GnuPG",
)
def test_encrypted_pass_rotation_and_removal(tmp_path, monkeypatch):
    owner = tmp_path / "owner"
    sibling = tmp_path / "sibling"
    owner.mkdir()
    sibling.mkdir()
    alias = "QUBIT_TEST_PASS_CREDENTIAL"
    ref = "vault:" + alias
    key = "QUBIT_TEST_PASS_ALIAS"
    monkeypatch.setenv(alias, "stale")
    monkeypatch.setenv(key, "stale")
    for profile in (owner, sibling):
        with env_store.profile_scope(profile):
            env_store.set_ref(None, key, ref)
            assert env_store.load(None)[key] == ref
    assert redact_ref(ref) == "vault:<redacted-reference>"
    # Short, private socket path. Never inspect the user's keyring or password store.
    with tempfile.TemporaryDirectory(prefix="qg-") as private:
        store = Path(private) / "store"
        env = dict(
            HOME=private,
            GNUPGHOME=private,
            PASSWORD_STORE_DIR=str(store),
            PATH=os.environ["PATH"],
            QUBIT_HOME=str(owner),
            HERMES_HOME=str(owner),
        )

        def run(*cmd, data=None):
            return subprocess.run(
                cmd, env=env, input=data, capture_output=True, check=True, timeout=30
            ).stdout

        try:
            run(
                "gpg",
                "--batch",
                "--pinentry-mode",
                "loopback",
                "--passphrase",
                "",
                "--quick-gen-key",
                "Qubit test <test@example.invalid>",
                "rsa2048",
                "encr",
                "1d",
            )
            run("pass", "init", "test@example.invalid")
            command = shlex.join(
                [
                    "env",
                    "-i",
                    *(f"{k}={v}" for k, v in env.items()),
                    "pass",
                    "show",
                    "qubit/test",
                ]
            )
            config = {"secrets": {"command": {"enabled": True, "command": command}}}
            (owner / "config.yaml").write_text(yaml.safe_dump(config))
            from qubit_cli.env_loader import reset_secret_source_cache

            def check(expected):
                reset_secret_source_cache(owner)
                value, code = resolve_key("test", ref, home=owner)
                assert hmac.compare_digest(value, expected)
                assert code == ("" if expected else "AUTH_MISSING")
                with env_store.profile_scope(owner):
                    assert env_store.is_resolved(ref) == bool(expected)
                    assert (key in env_store.resolved_names(None)) == bool(expected)
                    if expected:
                        assert expected not in env_store.store_path(None).read_text()
                with env_store.profile_scope(sibling):
                    assert key not in env_store.resolved_names(None)
                assert resolve_key("test", ref, home=sibling) == ("", "AUTH_MISSING")

            check("")
            for _ in range(2):
                credential = secrets.token_hex(32)
                run(
                    "pass",
                    "insert",
                    "-mf",
                    "qubit/test",
                    data=f"{alias}={credential}\n".encode(),
                )
                assert (
                    credential.encode() not in (store / "qubit/test.gpg").read_bytes()
                )
                check(credential)
                # Compare inside a new process without passing the key on argv or stdout.
                run(
                    sys.executable,
                    "-c",
                    "import hmac,sys; from pathlib import Path; "
                    "from voicebridge.providers.credentials import redact_ref, resolve_key; "
                    "v,c=resolve_key('test',sys.argv[1],home=Path(sys.argv[2])); "
                    "sys.exit(bool(c) or not hmac.compare_digest(v,sys.stdin.read()))",
                    ref,
                    str(owner),
                    data=credential.encode(),
                )
            run("pass", "rm", "-f", "qubit/test")
            check("")
            with env_store.profile_scope(owner):
                env_store.remove_ref(None, key)
                assert key not in env_store.load(None)
            with env_store.profile_scope(sibling):
                assert env_store.load(None)[key] == ref
            reset_secret_source_cache(owner)
        finally:
            subprocess.run(
                ["gpgconf", "--kill", "gpg-agent"],
                env=env,
                capture_output=True,
                timeout=10,
            )
