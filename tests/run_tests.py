#!/usr/bin/env python3
"""Integration and fail-closed tests for the bundled KB tools."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# The integration suite writes its fixtures only inside temporary directories.
sys.dont_write_bytecode = True

from kb_delta_cases import (
    test_delta_evidence_and_authority,
    test_delta_omissions_and_false_no_update,
    test_delta_positive_and_no_update,
    test_delta_snapshot_and_adapter,
    test_delta_uses_section_and_case_anchors,
)


ROOT = Path(__file__).resolve().parents[1]
RENDER = ROOT / "scripts" / "render_kb.py"
MIGRATE = ROOT / "scripts" / "migrate_markdown.py"
SAMPLE = ROOT / "examples" / "sample-kb"


def run(*args: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, *(str(arg) for arg in args)], text=True, capture_output=True, check=False)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def clone_sample(parent: Path) -> Path:
    target = parent / "sample-kb"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(SAMPLE, target)
    return target


def expect_code(result: subprocess.CompletedProcess[str], code: str) -> None:
    require(result.returncode != 0, f"expected failure {code}, got success: {result.stdout}")
    require(code in result.stderr, f"expected {code}, got: {result.stderr}")


def test_render_and_check(parent: Path) -> None:
    repo = clone_sample(parent / "positive")
    require(run(RENDER, "--repo", repo).returncode == 0, "render should pass")
    require(run(RENDER, "--repo", repo, "--check").returncode == 0, "check should pass after render")


def test_drift(parent: Path) -> None:
    repo = clone_sample(parent / "drift")
    require(run(RENDER, "--repo", repo).returncode == 0, "render setup should pass")
    (repo / "docs" / "architecture.md").write_text("manual edit\n", encoding="utf-8")
    expect_code(run(RENDER, "--repo", repo, "--check"), "KB-RENDER-DRIFT")


def test_invalid_source(parent: Path) -> None:
    repo = clone_sample(parent / "invalid")
    path = repo / "data" / "architecture.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["metadata"]["owner"]
    path.write_text(json.dumps(data), encoding="utf-8")
    expect_code(run(RENDER, "--repo", repo), "KB-INVALID-SOURCE")


def test_duplicate_id(parent: Path) -> None:
    repo = clone_sample(parent / "duplicate")
    original = json.loads((repo / "data" / "architecture.json").read_text(encoding="utf-8"))
    original["output_path"] = "docs/duplicate.md"
    (repo / "data" / "duplicate.json").write_text(json.dumps(original), encoding="utf-8")
    expect_code(run(RENDER, "--repo", repo), "KB-DUPLICATE-DOC-ID")


def test_execution_state_contamination(parent: Path) -> None:
    repo = clone_sample(parent / "contamination")
    path = repo / "data" / "architecture.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["metadata"]["priority"] = "urgent"
    path.write_text(json.dumps(data), encoding="utf-8")
    expect_code(run(RENDER, "--repo", repo), "KB-EXECUTION-STATE-IN-CANONICAL")


def test_migration_provenance(parent: Path) -> None:
    source = ROOT / "examples" / "legacy" / "architecture-notes.md"
    output = parent / "migration" / "draft.json"
    result = run(MIGRATE, "--input", source, "--output", output)
    require(result.returncode == 0, f"migration should pass: {result.stderr}")
    draft = json.loads(output.read_text(encoding="utf-8"))
    provenance = draft.get("metadata", {}).get("source_provenance", {})
    require(draft.get("status") == "draft", "migration output must remain draft")
    require(provenance.get("source_path") == source.as_posix(), "source path provenance missing")
    require(len(provenance.get("source_sha256", "")) == 64, "source digest provenance missing")
    require(provenance.get("migration_mode") == "draft-only", "migration mode provenance missing")
    missing = run(MIGRATE, "--input", parent / "does-not-exist.md", "--output", parent / "missing.json")
    expect_code(missing, "KB-MIGRATION-PROVENANCE-MISSING")


def test_public_package_contract(parent: Path) -> None:
    del parent
    manifest = json.loads((ROOT / "skill-package.json").read_text(encoding="utf-8"))
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    require(re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", version) is not None, "VERSION must use major.minor.patch")
    require(manifest.get("version") == version, "package version must match VERSION")
    require(manifest.get("license") == "MIT", "package license must be MIT")
    required = [
        ROOT / "LICENSE",
        ROOT / "README.md",
        ROOT / ".github" / "workflows" / "validate.yml",
        ROOT / ".codex" / "skills" / "doc-system-kb-builder" / "SKILL.md",
        ROOT / ".codex" / "skills" / "doc-system-kb-builder" / "agents" / "openai.yaml",
        ROOT / ".codex" / "skills" / "doc-system-kb-builder" / "references" / "REFERENCE.md",
    ]
    require(all(path.is_file() for path in required), "public package skeleton is incomplete")


def main() -> int:
    tests = [
        test_render_and_check,
        test_drift,
        test_invalid_source,
        test_duplicate_id,
        test_execution_state_contamination,
        test_migration_provenance,
        test_public_package_contract,
        test_delta_positive_and_no_update,
        test_delta_omissions_and_false_no_update,
        test_delta_evidence_and_authority,
        test_delta_snapshot_and_adapter,
        test_delta_uses_section_and_case_anchors,
    ]
    with tempfile.TemporaryDirectory(prefix="doc-system-kb-builder-tests-") as temp:
        parent = Path(temp)
        for test in tests:
            test(parent)
            print(f"PASS {test.__name__}")
    print(f"PASS all {len(tests)} tests")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AssertionError as exc:
        print(f"FAIL {exc}", file=sys.stderr)
        raise SystemExit(1)
