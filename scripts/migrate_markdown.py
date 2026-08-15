#!/usr/bin/env python3
"""Convert legacy Markdown into a provenance-bearing draft JSON source."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "migrated-document"


def parse_markdown(text: str) -> tuple[str, list[dict[str, str]]]:
    title = "Migrated document"
    sections: list[dict[str, str]] = []
    heading = "Imported content"
    body: list[str] = []
    for line in text.splitlines():
        if line.startswith("# ") and title == "Migrated document":
            title = line[2:].strip() or title
            continue
        if line.startswith("## "):
            if any(item.strip() for item in body):
                sections.append({"kind": "narrative", "heading": heading, "body": "\n".join(body).strip()})
            heading = line[3:].strip() or "Untitled section"
            body = []
        else:
            body.append(line)
    if any(item.strip() for item in body):
        sections.append({"kind": "narrative", "heading": heading, "body": "\n".join(body).strip()})
    return title, sections


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        raw = args.input.read_bytes()
    except OSError as exc:
        print(json.dumps({"verdict": "error", "finding_code": "KB-MIGRATION-PROVENANCE-MISSING", "message": str(exc)}, sort_keys=True), file=sys.stderr)
        return 1
    text = raw.decode("utf-8")
    title, sections = parse_markdown(text)
    if not sections:
        sections = [{"kind": "narrative", "heading": "Imported content", "body": ""}]
    draft = {
        "doc_id": slugify(title),
        "doc_type": "evolution",
        "title": title,
        "version": "0.1.0-draft",
        "status": "draft",
        "output_path": f"docs/{slugify(title)}.md",
        "metadata": {
            "owner": "unassigned-reviewer",
            "updated_at": "review-required",
            "source_scope": ["legacy Markdown migration candidate"],
            "depends_on_docs": [],
            "source_provenance": {
                "source_path": args.input.as_posix(),
                "source_sha256": hashlib.sha256(raw).hexdigest(),
                "migration_mode": "draft-only"
            }
        },
        "sections": sections
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(draft, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"verdict": "pass", "status": "draft", "output": str(args.output)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
