"""Check repository entry points with Python and PyYAML from the project environment."""
import json
from pathlib import Path

import yaml


def main():
    root = Path(__file__).resolve().parents[1]
    config = json.loads((root / "opencode.json").read_text())
    inputs = ["AGENTS.md", *config["instructions"]]
    if len(set(inputs)) != len(inputs):
        raise SystemExit("Duplicate OpenCode startup instructions")
    size = sum((root / item).stat().st_size for item in inputs)
    if size > 8192:
        raise SystemExit(f"Startup instructions total {size} bytes. Move history to Git.")
    if "@AGENTS.md" not in (root / "CLAUDE.md").read_text().splitlines():
        raise SystemExit("Missing Claude import")
    for path in (root / "qubit_runtime").rglob("AGENTS.md"):
        if "ENGINEERING.md" in path.read_text() and (
            path.stat().st_size > 1024 or not path.with_name("ENGINEERING.md").is_file()
        ):
            raise SystemExit(f"Check scoped guide {path}")
    skills = set()
    for provider in [".agents", ".claude", ".opencode"]:
        folder = root / provider / "skills"
        for skill in folder.glob("*/SKILL.md"):
            _, header, body = skill.read_text().split("---", 2)
            fields = yaml.safe_load(header)
            if fields.get("name") != skill.parent.name or not fields.get("description") or not body.strip():
                raise SystemExit(f"Invalid skill {skill}")
            skills.add(skill.resolve())
        for name in ["sakuga-vfx", "qubit-memory"]:
            if not (folder / name / "SKILL.md").samefile(root / ".agents/skills" / name / "SKILL.md"):
                raise SystemExit(f"Skill differs across clients: {name}")
    for path in (root / ".opencode/agents").glob("qubit-*.md"):
        _, header, _ = path.read_text().split("---", 2)
        if yaml.safe_load(header)["permission"]["edit"] != "deny":
            raise SystemExit(f"Audit role can edit files: {path.name}")
    print(f"OpenCode instructions {size} bytes, {len(skills)} unique skills")


if __name__ == "__main__":
    main()
