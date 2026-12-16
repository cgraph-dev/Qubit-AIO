# OpenBao for Qubit

OpenBao stores tokens in an encrypted local database. A Qubit profile reads one
KV v2 record at startup using a restricted reader. The dashboard can reference
a key by name. Strata runs locally without a paid API key and does not need
OpenBao. Installing the reader does not move existing provider keys.

## Check this workstation

Run these commands as the user who runs Qubit.

```bash
D="$HOME/.local/share/qubit-openbao"
R="$HOME/.config/qubit-openbao"
. "$D/env"
systemctl --user status qubit-openbao.service --no-pager
bao status
"$D/source" --check
```

The service uses HTTPS on 127.0.0.1 port 8200 and single-node Raft storage
under `$D/data`. Zero entries is normal before you add a key. Always use
`--check` for diagnostics. The helper's normal output is secret material.

After a reboot or OpenBao restart, check `bao status`. If sealed, run
`bao operator unseal` and enter the unseal share at the prompt. On this
workstation `"$D/unseal"` can also read the local recovery file while present.
Restart the consumers when idle after unsealing or rotating a key.

```bash
systemctl --user restart qubit-gateway.service qubit-voicebridge.service
```

**Protect recovery material.** This local setup uses one share and one
initial admin token in `$R/recovery.json`. Store a verified encrypted copy
offline and move the original off this machine. Losing the share can permanently
lock the store. A process with your account's access can read local files.
The reader policy alone cannot protect against that. Keep recovery data,
reader token, TLS private key and config backups out of Git. Renew the local
TLS certificate before expiry and update the helper's trusted certificate.
This workstation setup has no replicated failover.

## Add a first token

With an authorized admin session in a private Bash terminal, use a hidden
prompt. The create-only check prevents replacing an existing record.

```bash
(
  read -rsp 'OpenBao admin token ' BAO_TOKEN
  export BAO_TOKEN
  echo
  read -rsp 'Provider token ' key
  echo
  printf '%s' "$key" | bao kv put -cas=0 -mount=qubit profiles/default QUBIT_BAO_EXAMPLE=-
)
"$D/source" --check
```

For an existing record use `bao kv patch -mount=qubit profiles/default QUBIT_BAO_EXAMPLE=-`
with the same input pipe and patch permission. A plain put replaces the whole
record. In a provider field that accepts a vault reference, enter
`vault:QUBIT_BAO_EXAMPLE`. Restart the consumers and test the provider before
removing any old credential. Shell and profile environment values take precedence.

## Reinstall or rotate the reader

The workstation has OpenBao 2.7.3. On another Linux host first configure a
loopback TLS listener with a certificate for 127.0.0.1, [initialize the
server](https://openbao.org/docs/commands/operator/init/), unseal it, and
set BAO_ADDR and BAO_CACERT. Enable KV v2 once with
`bao secrets enable -path=qubit -version=2 kv`. From the repository root,
with D and R set as above and an authorized admin session, run

```bash
(
  set -eu
  umask 077
  mkdir -p "$D" "$R"
  install -m 700 scripts/openbao_source.py "$D/source"
  bao policy write qubit-reader - <<'POLICY'
path "qubit/data/profiles/default" { capabilities = ["read"] }
POLICY
  tmp=$(mktemp "$R/reader.XXXXXX")
  bao token create -orphan -no-default-policy -policy=qubit-reader -ttl=720h -field=token > "$tmp"
  mv "$tmp" "$R/reader.token"
  "$D/source" --check
)
```

The reader requests a 30-day lifetime, subject to server limits. Reissue it
before expiration. The helper trusts `$D/tls.crt` and requires a private
reader file. It accepts names prefixed with QUBIT_BAO_ containing uppercase
letters, digits and underscores, and single-line token values using letters,
digits or `_./+@:=~-`. One invalid entry rejects the record. A sealed server
or expired token causes a failed read. A missing record returns zero entries.

Merge this into the owning runtime config.yaml under the existing secrets
mapping. Use the actual absolute path. Only enable it for this profile.

```yaml
secrets:
  command:
    enabled: true
    command: /home/YOUR_USER/.local/share/qubit-openbao/source
    override_existing: false
```

To disconnect, disable only this command source and restart the consumers.
Keep the database and recovery material until all dependent credentials have
been replaced.
