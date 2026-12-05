"""Process-level KB delta tests with independent synthetic case expectations."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
CHECK = ROOT / ".codex/skills/doc-system-kb-builder/scripts/check_kb_delta.py"
spec = importlib.util.spec_from_file_location("delta_fixture", ROOT / "examples/kb-delta/make_fixture.py")
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)


def run_check(argv, status, code=None):
    run = subprocess.run([sys.executable, str(CHECK), *argv], cwd=ROOT.parent, capture_output=True, text=True)
    assert run.returncode == (1 if status == "blocked" else 0), (run.stdout, run.stderr)
    result = json.loads(run.stdout)
    assert result["status"] == status, result
    if code:
        assert result["findings"][0]["code"] == code, result
    if status != "blocked":
        assert result["render_check"]["status"] == "pass", result
        assert result["record_sha256"] and result["intake_sha256"] and result["review_sha256"], result
    return result


def args_for(parent, name, scenario="update", workspace=False):
    return fixture.build(parent / name, scenario, CHECK if workspace else None)


def option(argv, key, value=None):
    index = argv.index(key) + 1
    if value is not None:
        argv[index] = str(value)
    return argv[index]


def data(argv, name):
    return json.loads(Path(option(argv, f"--{name}")).read_text())


def save(argv, name, contents):
    path = Path(option(argv, f"--{name}"))
    sha = fixture.artifact(path, contents)
    if name != "record":
        option(argv, f"--{name}-sha256", sha)
    return sha


def bind_mutation(argv, record=None, intake=None, review=None):
    record = record if record is not None else data(argv, "record")
    review = review if review is not None else data(argv, "review")
    if intake is not None:
        record["intake_sha256"] = review["intake_sha256"] = save(argv, "intake", intake)
    review["record_sha256"] = save(argv, "record", record)
    save(argv, "review", review)


def test_delta_positive_and_no_update(parent):
    for scenario, expected in [("update", "complete"), ("execution", "no_update"), ("editorial", "no_update")]:
        argv = args_for(parent, scenario, scenario)
        repo = Path(option(argv, "--repo"))
        before = {path: path.read_bytes() for path in (repo / "kb").rglob("*") if path.is_file()}
        first = run_check(argv, expected)
        assert run_check(argv, expected) == first
        assert fixture.git(repo, "status", "--porcelain") == ""
        assert {path: path.read_bytes() for path in (repo / "kb").rglob("*") if path.is_file()} == before


def test_delta_omissions_and_false_no_update(parent):
    argv = args_for(parent, "omit-reader")
    record = data(argv, "record")
    record["targets"] = [target for target in record["targets"] if target["id"] != "reader"]
    record["changes"][0]["target_ids"].remove("reader")
    bind_mutation(argv, record=record)
    run_check(argv, "blocked", "KB-DELTA-TARGET")

    argv = args_for(parent, "omit-known-change")
    intake = data(argv, "intake")
    expected = intake["changes"][0]
    expected["paths"].remove("qa.txt")
    intake["changes"].append({**expected, "id": "separately-known", "paths": ["qa.txt"], "target_ids": []})
    bind_mutation(argv, intake=intake)
    run_check(argv, "blocked", "KB-DELTA-DENOMINATOR")

    argv = args_for(parent, "false-no-update")
    record = data(argv, "record")
    record["changes"][0]["outcome"] = "no_semantic_change"
    bind_mutation(argv, record=record)
    run_check(argv, "blocked", "KB-DELTA-DENOMINATOR")

    argv = args_for(parent, "missing-intake")
    Path(option(argv, "--intake")).unlink()
    run_check(argv, "blocked", "KB-DELTA-READ")

    argv = args_for(parent, "missing-record")
    Path(option(argv, "--record")).unlink()
    run_check(argv, "blocked", "KB-DELTA-READ")

    argv = args_for(parent, "pending")
    record = data(argv, "record")
    record["changes"][0]["outcome"] = "pending_evidence"
    bind_mutation(argv, record=record)
    run_check(argv, "blocked", "KB-DELTA-PENDING")


def test_delta_evidence_and_authority(parent):
    argv = args_for(parent, "same-number")
    intake = data(argv, "intake")
    wrong = Path(option(argv, "--repo")) / "decisions/other.md"
    raw = wrong.read_bytes()
    authority = next(item for item in intake["evidence"] if item["id"] == "authority")
    authority.update(path="decisions/other.md", sha256=fixture.digest(raw), excerpt="task-006")
    bind_mutation(argv, intake=intake)
    run_check(argv, "blocked", "KB-DELTA-AUTHORITY")

    argv = args_for(parent, "projected-authority")
    intake = data(argv, "intake")
    intake["authority_id"] = "projection-after"
    bind_mutation(argv, intake=intake)
    run_check(argv, "blocked", "KB-DELTA-AUTHORITY")

    argv = args_for(parent, "aliased-projection-authority")
    intake = data(argv, "intake")
    record = data(argv, "record")
    projection = next(item for item in intake["evidence"] if item["id"] == "projection-after")
    intake["evidence"].append({**projection, "id": "authority-alias", "role": "approved_contract"})
    intake["authority_id"] = record["changes"][0]["authority_id"] = "authority-alias"
    bind_mutation(argv, record=record, intake=intake)
    result = run_check(argv, "blocked", "KB-DELTA-AUTHORITY")
    assert "declared projection" in result["findings"][0]["message"], result

    argv = args_for(parent, "changed-anchor")
    intake = data(argv, "intake")
    intake["evidence"][0]["line"] = 999
    bind_mutation(argv, intake=intake)
    run_check(argv, "blocked", "KB-DELTA-EVIDENCE")

    argv = args_for(parent, "self-review")
    review = data(argv, "review")
    review["reviewer"] = data(argv, "record")["author"]
    bind_mutation(argv, review=review)
    run_check(argv, "blocked", "KB-DELTA-REVIEW")

    argv = args_for(parent, "record-replay")
    record = data(argv, "record")
    record["changes"][0]["rationale"] = "A different unreviewed rationale."
    save(argv, "record", record)
    run_check(argv, "blocked", "KB-DELTA-BINDING")


def test_delta_snapshot_and_adapter(parent):
    argv = args_for(parent, "snapshot-replay")
    repo = Path(option(argv, "--repo"))
    fixture.write(repo / "qa.txt", "New observed behavior.")
    run_check(argv, "blocked", "KB-DELTA-SNAPSHOT")
    fixture.git(repo, "add", "qa.txt")
    fixture.git(repo, "commit", "-qm", "Different candidate")
    run_check(argv, "blocked", "KB-DELTA-SNAPSHOT")

    argv = args_for(parent, "hidden-tracked-drift")
    repo = Path(option(argv, "--repo"))
    fixture.git(repo, "update-index", "--assume-unchanged", "comment.txt")
    fixture.write(repo / "comment.txt", "This modification should remain visible to validation.")
    assert fixture.git(repo, "status", "--porcelain") == ""
    run_check(argv, "blocked", "KB-DELTA-SNAPSHOT")

    argv = args_for(parent, "adapter-failure")
    index = argv.index("--render-check")
    argv[index + 1:] = [sys.executable, "-c", "raise SystemExit(9)"]
    result = run_check(argv, "blocked", "KB-DELTA-RENDER")
    assert result["render_check"]["exit_code"] == 9, result
    argv[index + 1:] = [str(parent / "missing-adapter")]
    assert run_check(argv, "blocked", "KB-DELTA-RENDER")["render_check"]["status"] == "failed"

    argv = args_for(parent, "workspace-renamed", workspace=True)
    repo = Path(option(argv, "--repo"))
    fixture.write(repo / "outside-scope.txt", "Independent untracked work.")
    fixture.write(repo / "comment.txt", "Independent tracked work.")
    run_check(argv, "complete")
    intake = data(argv, "intake")
    intake["changes"][0]["paths"].remove("notes/old-name.txt")
    bind_mutation(argv, intake=intake)
    run_check(argv, "blocked", "KB-DELTA-DENOMINATOR")
    intake["changes"][0]["paths"].append("notes/old-name.txt")
    bind_mutation(argv, intake=intake)
    fixture.write(repo / "notes/new-name.txt", "File changed after review.")
    run_check(argv, "blocked", "KB-DELTA-SNAPSHOT")


def test_delta_uses_section_and_case_anchors(parent):
    argv = args_for(parent, "section-granularity")
    intake = data(argv, "intake")
    record = data(argv, "record")
    review = data(argv, "review")
    formal = next(target for target in intake["targets"] if target["id"] == "formal")
    anchors = [item for item in intake["evidence"] if item["id"] in formal["before"] + formal["after"]]
    unchanged = [
        dict(item, id=item["id"] + "-definition", line=26,
             excerpt="A generated reader surface derived from durable structured truth.")
        for item in anchors
    ]
    separate = dict(formal, id="definition", before=[unchanged[0]["id"]], after=[unchanged[1]["id"]])
    intake["evidence"].extend(unchanged)
    intake["targets"].append(separate)
    intake["changes"][0]["target_ids"].append("definition")
    record["changes"][0]["target_ids"].append("definition")
    definition = dict(id="definition", action="kept_current", rationale="The definition is unchanged.")
    record["targets"].append(definition)
    review["targets"].append(dict(id="definition", conclusion="confirmed",
                                  rationale="The other section changed.", evidence_ids=separate["before"] + separate["after"]))
    bind_mutation(argv, record=record, intake=intake, review=review)
    run_check(argv, "complete")

    definition["action"] = "updated"
    intake["write_target_ids"].append("definition")
    bind_mutation(argv, record=record, intake=intake, review=review)
    run_check(argv, "blocked", "KB-DELTA-TARGET")

    definition["action"] = "kept_current"
    change = record["changes"][0]
    change["negative"]["evidence_id"] = change["positive"]["evidence_id"]
    bind_mutation(argv, record=record, intake=intake, review=review)
    run_check(argv, "blocked", "KB-DELTA-EVIDENCE")
