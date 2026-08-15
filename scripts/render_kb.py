#!/usr/bin/env python3
"""Validate JSON KB sources and deterministically render Markdown projections."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path, PurePosixPath
from typing import Any


REQUIRED_DOC_FIELDS = {"doc_id", "doc_type", "title", "version", "status", "output_path", "metadata", "sections"}
REQUIRED_METADATA_FIELDS = {"owner", "updated_at", "source_scope", "depends_on_docs"}
ALLOWED_DOC_TYPES = {"canonical", "strategy", "evolution"}
EXECUTION_KEYS = {"task_status", "priority", "blocker", "blockers", "active_work", "assignee", "sprint"}


class KBError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def fail(code: str, message: str) -> None:
    raise KBError(code, message)


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        fail("KB-INVALID-SOURCE", f"{path}: {exc}")


def contains_execution_key(value: Any) -> str | None:
    if isinstance(value, dict):
        for key, child in value.items():
            if key.lower().replace("-", "_") in EXECUTION_KEYS:
                return key
            found = contains_execution_key(child)
            if found:
                return found
    elif isinstance(value, list):
        for child in value:
            found = contains_execution_key(child)
            if found:
                return found
    return None


def validate_manifest(manifest: Any, path: Path) -> dict[str, Any]:
    if not isinstance(manifest, dict):
        fail("KB-INVALID-SOURCE", f"{path}: manifest must be an object")
    required = {"kb_id", "title", "version", "source_glob", "docs_dir", "index_path"}
    missing = sorted(required - set(manifest))
    if missing:
        fail("KB-INVALID-SOURCE", f"{path}: missing fields: {', '.join(missing)}")
    if manifest["source_glob"] != "data/*.json":
        fail("KB-INVALID-SOURCE", f"{path}: source_glob must be data/*.json")
    if manifest["docs_dir"] != "docs" or manifest["index_path"] != "docs/README.md":
        fail("KB-INVALID-SOURCE", f"{path}: docs_dir/index_path must be docs and docs/README.md")
    return manifest


def validate_doc(raw: Any, path: Path) -> dict[str, Any]:
    if not isinstance(raw, dict):
        fail("KB-INVALID-SOURCE", f"{path}: document must be an object")
    missing = sorted(REQUIRED_DOC_FIELDS - set(raw))
    if missing:
        fail("KB-INVALID-SOURCE", f"{path}: missing fields: {', '.join(missing)}")
    for field in ("doc_id", "doc_type", "title", "version", "status", "output_path"):
        if not isinstance(raw[field], str) or not raw[field].strip():
            fail("KB-INVALID-SOURCE", f"{path}: {field} must be a non-empty string")
    if raw["doc_type"] not in ALLOWED_DOC_TYPES:
        if raw["doc_type"] == "execution_state":
            fail("KB-EXECUTION-STATE-IN-CANONICAL", f"{path}: execution state belongs outside the KB")
        fail("KB-INVALID-SOURCE", f"{path}: unsupported doc_type {raw['doc_type']!r}")
    metadata = raw["metadata"]
    if not isinstance(metadata, dict):
        fail("KB-INVALID-SOURCE", f"{path}: metadata must be an object")
    metadata_missing = sorted(REQUIRED_METADATA_FIELDS - set(metadata))
    if metadata_missing:
        fail("KB-INVALID-SOURCE", f"{path}: metadata missing fields: {', '.join(metadata_missing)}")
    if not isinstance(metadata["source_scope"], list) or not metadata["source_scope"]:
        fail("KB-INVALID-SOURCE", f"{path}: metadata.source_scope must be a non-empty list")
    if not isinstance(metadata["depends_on_docs"], list):
        fail("KB-INVALID-SOURCE", f"{path}: metadata.depends_on_docs must be a list")
    if not isinstance(raw["sections"], list):
        fail("KB-INVALID-SOURCE", f"{path}: sections must be a list")
    contaminated_key = contains_execution_key(raw)
    if contaminated_key:
        fail("KB-EXECUTION-STATE-IN-CANONICAL", f"{path}: execution-state key {contaminated_key!r} is not canonical truth")
    output = PurePosixPath(raw["output_path"])
    if output.is_absolute() or ".." in output.parts or len(output.parts) < 2 or output.parts[0] != "docs" or output.suffix != ".md":
        fail("KB-INVALID-SOURCE", f"{path}: output_path must be a relative docs/*.md path")
    return raw


def escape_cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def render_section(section: Any, source: Path) -> list[str]:
    if not isinstance(section, dict) or not isinstance(section.get("kind"), str) or not isinstance(section.get("heading"), str):
        fail("KB-INVALID-SOURCE", f"{source}: every section needs string kind and heading")
    lines = [f"## {section['heading']}", ""]
    kind = section["kind"]
    if kind == "narrative":
        body = section.get("body")
        if not isinstance(body, str):
            fail("KB-INVALID-SOURCE", f"{source}: narrative section needs body")
        lines.extend([body, ""])
    elif kind == "definition":
        if not isinstance(section.get("term"), str) or not isinstance(section.get("definition"), str):
            fail("KB-INVALID-SOURCE", f"{source}: definition section needs term and definition")
        lines.extend([f"**{section['term']}** — {section['definition']}", ""])
    elif kind == "table":
        columns, rows = section.get("columns"), section.get("rows")
        if not isinstance(columns, list) or not columns or not isinstance(rows, list):
            fail("KB-INVALID-SOURCE", f"{source}: table section needs non-empty columns and rows")
        if any(not isinstance(row, list) or len(row) != len(columns) for row in rows):
            fail("KB-INVALID-SOURCE", f"{source}: table row width must match columns")
        lines.append("| " + " | ".join(escape_cell(cell) for cell in columns) + " |")
        lines.append("| " + " | ".join("---" for _ in columns) + " |")
        lines.extend("| " + " | ".join(escape_cell(cell) for cell in row) + " |" for row in rows)
        lines.append("")
    else:
        fail("KB-INVALID-SOURCE", f"{source}: unsupported section kind {kind!r}")
    return lines


def render_doc(doc: dict[str, Any], source: Path) -> str:
    metadata = doc["metadata"]
    lines = [
        f"# {doc['title']}",
        "",
        "<!-- Generated from JSON. Do not edit this file directly. -->",
        "",
        f"- Document ID: `{doc['doc_id']}`",
        f"- Type: `{doc['doc_type']}`",
        f"- Version: `{doc['version']}`",
        f"- Status: `{doc['status']}`",
        f"- Owner: `{metadata['owner']}`",
        f"- Updated: `{metadata['updated_at']}`",
        "- Source scope: " + "; ".join(str(item) for item in metadata["source_scope"]),
        "- Depends on: " + (", ".join(f"`{item}`" for item in metadata["depends_on_docs"]) or "none"),
        "",
    ]
    for section in doc["sections"]:
        lines.extend(render_section(section, source))
    return "\n".join(lines).rstrip() + "\n"


def render_index(manifest: dict[str, Any], docs: list[dict[str, Any]]) -> str:
    lines = [
        f"# {manifest['title']}",
        "",
        "<!-- Generated from JSON. Do not edit this file directly. -->",
        "",
        f"KB ID: `{manifest['kb_id']}`",
        f"Version: `{manifest['version']}`",
        "",
        "## Documents",
        "",
    ]
    for doc in sorted(docs, key=lambda item: item["doc_id"]):
        relative = PurePosixPath(doc["output_path"]).relative_to("docs")
        lines.append(f"- [{doc['title']}]({relative.as_posix()}) — `{doc['doc_type']}` / `{doc['status']}`")
    return "\n".join(lines).rstrip() + "\n"


def build(repo: Path) -> dict[Path, str]:
    manifest_path = repo / "kb.json"
    manifest = validate_manifest(load_json(manifest_path), manifest_path)
    source_paths = sorted((repo / "data").glob("*.json"))
    if not source_paths:
        fail("KB-INVALID-SOURCE", f"{repo / 'data'}: no JSON sources found")
    docs: list[dict[str, Any]] = []
    seen: dict[str, Path] = {}
    seen_outputs: dict[str, Path] = {}
    outputs: dict[Path, str] = {}
    for source_path in source_paths:
        doc = validate_doc(load_json(source_path), source_path)
        if doc["doc_id"] in seen:
            fail("KB-DUPLICATE-DOC-ID", f"{source_path}: doc_id {doc['doc_id']!r} already defined by {seen[doc['doc_id']]}")
        if doc["output_path"] in seen_outputs:
            fail("KB-INVALID-SOURCE", f"{source_path}: output_path {doc['output_path']!r} already defined by {seen_outputs[doc['output_path']]}")
        seen[doc["doc_id"]] = source_path
        seen_outputs[doc["output_path"]] = source_path
        docs.append(doc)
        outputs[repo / doc["output_path"]] = render_doc(doc, source_path)
    known_ids = set(seen)
    for doc in docs:
        missing_dependencies = sorted(set(doc["metadata"]["depends_on_docs"]) - known_ids)
        if missing_dependencies:
            fail("KB-INVALID-SOURCE", f"{doc['doc_id']}: unknown dependencies: {', '.join(missing_dependencies)}")
    outputs[repo / manifest["index_path"]] = render_index(manifest, docs)
    return outputs


def run(repo: Path, check: bool) -> int:
    try:
        outputs = build(repo)
        if check:
            drift = []
            for path, expected in sorted(outputs.items(), key=lambda item: str(item[0])):
                if not path.exists() or path.read_text(encoding="utf-8") != expected:
                    drift.append(str(path.relative_to(repo)))
            docs_dir = repo / "docs"
            expected_paths = set(outputs)
            unexpected = sorted(str(path.relative_to(repo)) for path in docs_dir.rglob("*.md") if path not in expected_paths) if docs_dir.exists() else []
            drift.extend(unexpected)
            if drift:
                fail("KB-RENDER-DRIFT", "generated Markdown differs: " + ", ".join(sorted(set(drift))))
            print(json.dumps({"verdict": "pass", "documents": len(outputs) - 1, "mode": "check"}, sort_keys=True))
            return 0
        for path, content in outputs.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        print(json.dumps({"verdict": "pass", "documents": len(outputs) - 1, "mode": "render"}, sort_keys=True))
        return 0
    except KBError as exc:
        print(json.dumps({"verdict": "error", "finding_code": exc.code, "message": exc.message}, sort_keys=True), file=sys.stderr)
        return 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path, help="KB root containing kb.json and data/")
    parser.add_argument("--check", action="store_true", help="compare generated output without writing")
    args = parser.parse_args()
    return run(args.repo.resolve(), args.check)


if __name__ == "__main__":
    raise SystemExit(main())
