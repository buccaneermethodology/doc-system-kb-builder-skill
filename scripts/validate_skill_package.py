#!/usr/bin/env python3
"""Offline structural check for the installable Skill directory."""

from __future__ import annotations

import re
import sys
from pathlib import Path


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: validate_skill_package.py <skill-directory>", file=sys.stderr)
        return 2
    root = Path(sys.argv[1])
    skill = root / "SKILL.md"
    agent = root / "agents" / "openai.yaml"
    reference = root / "references" / "REFERENCE.md"
    missing = [str(path) for path in (skill, agent, reference) if not path.is_file()]
    if missing:
        print("missing required files: " + ", ".join(missing), file=sys.stderr)
        return 1
    text = skill.read_text(encoding="utf-8")
    match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    if not match or "name: doc-system-kb-builder" not in match.group(1) or "description:" not in match.group(1):
        print("invalid SKILL.md frontmatter", file=sys.stderr)
        return 1
    yaml_text = agent.read_text(encoding="utf-8")
    if "$doc-system-kb-builder" not in yaml_text:
        print("agents/openai.yaml default_prompt must mention $doc-system-kb-builder", file=sys.stderr)
        return 1
    print("skill package structure: pass")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
