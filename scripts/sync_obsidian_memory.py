"""One-way local AI_Brain mirror. Dry run by default. Never delete or prune."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = "viking://user/default/memories/"


def digest(text):
    return hashlib.sha256(text.strip().encode()).hexdigest()


def notes(folder):
    for path in sorted(folder.rglob("*.md")):
        parts = path.relative_to(folder).parts
        if any(p.startswith(".") or p in {"archive", "scripts", "node_modules"} for p in parts):
            continue
        if path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(folder):
            yield path


def save(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as tmp:
        json.dump(data, tmp)
    os.replace(tmp.name, path)


def mirror(folder, state, read, write, apply=False):
    ledger = json.loads(state.read_text()) if state.exists() else {}
    files = list(notes(folder))
    counts = Counter(p.name.casefold() for p in files)
    reserved = {v["name"].casefold() for v in ledger.values()}
    stats = Counter()
    for path in files:
        relative = path.relative_to(folder).as_posix()
        old = ledger.get(relative, {})
        name = old.get("name", path.name)
        text = path.read_text(encoding="utf-8")
        if not text.strip():
            stats["empty"] += 1
            continue
        if any(c in name for c in "/\\?#%"):
            stats["conflicts"] += 1
            continue
        shared = not old and counts[name.casefold()] > 1
        existing = read(ROOT + name) if shared else None
        matches = existing is not None and digest(existing) in {
            digest(text), digest(text.replace("20_Areas/AI_Brain/", ""))
        }
        if not old and ((shared and not matches) or name.casefold() in reserved):
            name = hashlib.sha256(relative.encode()).hexdigest()[:16] + "-" + name
        if not old and name.casefold() in reserved:
            stats["conflicts"] += 1
            continue
        reserved.add(name.casefold())
        uri = ROOT + name
        remote = read(uri)
        if remote is not None and digest(remote) == digest(text):
            stats["current"] += 1
        elif (remote is None and old) or (remote is not None and
              digest(remote) != old.get("hash") and
              digest(remote) != digest(text.replace("20_Areas/AI_Brain/", ""))):
            stats["conflicts"] += 1
            continue
        else:
            stats["create" if remote is None else "update"] += 1
            if not apply:
                continue
            write(uri, text, "create" if remote is None else "replace")
            if digest(read(uri)) != digest(text):
                raise RuntimeError("Memory readback mismatch")
        if apply and old.get("hash") != digest(text):
            ledger[relative] = {"name": name, "hash": digest(text)}
            save(state, ledger)
    return dict(stats)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    folder = args.folder.resolve(strict=True)
    if folder.name != "AI_Brain" or not folder.is_dir():
        parser.error("Choose the AI_Brain directory only")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "qubit_runtime"))
    from plugins.memory.openviking import _VikingClient, _OpenVikingHTTPError, OpenVikingMemoryProvider

    client = _VikingClient("http://127.0.0.1:1933")

    def read(uri):
        try:
            response = client.get("/api/v1/content/read", params={"uri": uri})
        except _OpenVikingHTTPError as exc:
            if exc.status_code == 404:
                return None
            raise
        return OpenVikingMemoryProvider._extract_text_content(response, strict=True)

    def write(uri, text, mode):
        client.post("/api/v1/content/write", {
            "uri": uri, "content": text, "mode": mode, "wait": True,
            "processing_mode": "vectors_only",
        }, timeout=120)

    state = Path.home() / ".local/state/qubit-voicebridge" / ("vault-" + digest(str(folder)) + ".json")
    stats = mirror(folder, state, read, write, args.apply)
    print("Applied" if args.apply else "Dry run", stats)
    return 1 if stats.get("conflicts") else 0


if __name__ == "__main__":
    sys.exit(main())
