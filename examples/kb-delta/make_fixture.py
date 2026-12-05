#!/usr/bin/env python3
"""Create one synthetic KB delta and emit its read-only check arguments as JSON."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]
TASK = "example:governance:delivery:task-006:optional-evidence"
OLD = "The old command embeds validation evidence and has no optional report file."
NEW = "The old command can write a separate report with --report. Without it evidence stays embedded."
DESIGN = "The successor design mandates independent decision and validation artifacts."
HISTORY = "For example release 0.9 only, validation evidence was embedded."
POSITIVE = "old --report writes a separate optional report"
NEGATIVE = "old without --report writes no separate report"
ORACLE = {
    "update": ["complete", "formal JSON and its reader projection both change", "successor design stays the same"],
    "execution": ["no_update", "isolated trial is execution evidence", "the formal knowledge tree stays byte-identical"],
    "editorial": ["no_update", "spacing in a sample comment changes", "both readers describe the same rule"],
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def git(repo, *args, date="2026-01-15T12:00:00+00:00"):
    env = {**os.environ, "GIT_AUTHOR_NAME": "Example", "GIT_AUTHOR_EMAIL": "example@example.invalid",
           "GIT_COMMITTER_NAME": "Example", "GIT_COMMITTER_EMAIL": "example@example.invalid",
           "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date, "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_CONFIG_GLOBAL": os.devnull, "GIT_DEFAULT_HASH": "sha1"}
    return subprocess.check_output(["git", "-C", str(repo), *args], env=env, text=True).strip()


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data + "\n", encoding="utf-8")


def artifact(path, data):
    write(path, json.dumps(data, ensure_ascii=False, indent=2))
    return digest(path.read_bytes())


def renderer_args():
    return [sys.executable, str(ROOT / "scripts/render_kb.py"), "--repo", "kb", "--check"]


def build(folder, scenario, checker=None):
    repo = folder / "project"
    repo.mkdir(parents=True)
    git(repo, "init", "-q")
    shutil.copytree(ROOT / "examples/sample-kb", repo / "kb")
    source = repo / "kb/data/architecture.json"
    doc = json.loads(source.read_text(encoding="utf-8"))

    def render(text):
        doc["sections"][0]["body"] = text
        artifact(source, doc)
        subprocess.run(renderer_args()[:-1], cwd=repo, check=True, capture_output=True)

    render(OLD)
    write(repo / "decisions/approved.md", f"{TASK} | maintainer-approved bounded example scope\n{DESIGN}")
    write(repo / "decisions/other.md", "example:governance:other:task-006 | unrelated but approved")
    write(repo / "qa.txt", "old command embeds validation evidence")
    write(repo / "reader.txt", OLD)
    write(repo / "history/0.9.txt", HISTORY)
    write(repo / "trial.txt", "A controlled trial is local execution evidence only.")
    comment = "# Reports are optional."
    if scenario == "editorial":
        comment += "\n# Without --report the CLI writes no separate report."
    write(repo / "comment.txt", comment)
    if checker:
        write(repo / "notes/old-name.txt", "Approved fixture note.")
    git(repo, "add", "--all")
    git(repo, "commit", "-qm", "Example baseline")
    baseline = git(repo, "rev-parse", "HEAD")
    if scenario == "update":
        render(NEW)
        write(repo / "reader.txt", NEW)
        write(repo / "qa.txt", f"{POSITIVE}\n{NEGATIVE}")
    elif scenario == "execution":
        write(repo / "trial.txt", "A controlled trial is local execution evidence only.\nOne isolated store passed.")
    else:
        write(repo / "comment.txt", "#  Reports are optional.\n# Without --report the CLI writes no separate report.")
    workspace_paths = []
    if checker:
        (repo / "notes/old-name.txt").rename(repo / "notes/new-name.txt")
        workspace_paths = ["kb", "qa.txt", "reader.txt", "decisions", "history", "notes"]
        snapshot_args = [value for path in workspace_paths for value in ("--workspace-path", path)]
        snapshot = json.loads(subprocess.check_output(
            [sys.executable, str(checker), "--repo", str(repo), "--snapshot", "--baseline", baseline, *snapshot_args],
            text=True,
        ))
        candidate = snapshot["candidate"]
        paths = snapshot["changed_paths"]
    else:
        git(repo, "add", "--all")
        git(repo, "commit", "-qm", f"Example {scenario}", date="2026-01-16T12:00:00+00:00")
        candidate = git(repo, "rev-parse", "HEAD")
        paths = git(repo, "diff", "--name-only", "--no-renames", baseline, candidate).splitlines()
    identity = dict(schema_version="1.0", task_key=TASK, baseline=baseline, candidate=candidate)
    evidence = []

    def cite(ident, path, snapshot, role, excerpt):
        commit = identity[snapshot]
        if checker and snapshot == "candidate":
            raw = (repo / path).read_bytes()
        else:
            raw = subprocess.check_output(["git", "-C", str(repo), "show", f"{commit}:{path}"])
        line = next(index for index, text in enumerate(raw.decode().splitlines(), 1) if excerpt in text)
        evidence.append(dict(id=ident, path=path, snapshot=snapshot, role=role,
                             sha256=digest(raw), line=line, excerpt=excerpt))
        return ident

    cite("authority", "decisions/approved.md", "candidate", "approved_contract", TASK)
    targets = []
    resolutions = []
    target_reviews = []
    if scenario == "update":
        for ident, path, role in [
            ("formal", "kb/data/architecture.json", "formal_json"),
            ("projection", "kb/docs/architecture.md", "projection"),
            ("reader", "reader.txt", "reader_entry"),
            ("legacy", "history/0.9.txt", "history"),
        ]:
            historical = role == "history"
            before = cite(f"{ident}-before", path, "baseline", role, HISTORY if historical else OLD)
            after = cite(f"{ident}-after", path, "candidate", role, HISTORY if historical else "The old command can write")
            targets.append(dict(id=ident, path=path, role=role, before=[before], after=[after],
                                applicability="example release 0.9 only" if historical else "current old command"))
            resolutions.append(dict(id=ident, action="retained_history" if historical else "updated",
                                    rationale="Preserves the 0.9 wording." if historical else "Reflects the optional report flag."))
            target_reviews.append(dict(id=ident, conclusion="confirmed", evidence_ids=[before, after],
                                       rationale="Both anchors match the version scope and the reader role."))
        before = cite("behavior-before", "qa.txt", "baseline", "verification", "embeds validation evidence")
        positive = cite("positive", "qa.txt", "candidate", "verification", POSITIVE)
        negative = cite("negative", "qa.txt", "candidate", "verification", NEGATIVE)
        kind, outcome = "knowledge_change", "updated"
        behavior = dict(before=OLD, after=NEW)
        claim = behavior.copy()
        cases = [POSITIVE, NEGATIVE]
    else:
        is_execution = scenario == "execution"
        path = "trial.txt" if is_execution else "comment.txt"
        role = "execution" if is_execution else "implementation"
        earlier = "A controlled trial" if is_execution else "# Reports are optional."
        later = "One isolated store" if is_execution else "#  Reports are optional."
        before = cite("behavior-before", path, "baseline", role, earlier)
        positive = cite("positive", path, "candidate", role, later)
        negative = cite("negative", path, "candidate", role, "execution evidence only" if is_execution else "Without --report the CLI writes no separate report.")
        kind = "execution_only" if is_execution else "editorial"
        outcome = "execution_only" if is_execution else "no_semantic_change"
        behavior = dict(before=earlier, after=later)
        claim = dict(before=OLD, after=OLD)
        cases = [later, "The existing rule stays within the documented scope."]
    change_evidence = [before, positive, negative]
    if checker:
        change_evidence += [
            cite("renamed-before", "notes/old-name.txt", "baseline", "history", "Approved fixture note."),
            cite("renamed-after", "notes/new-name.txt", "candidate", "history", "Approved fixture note."),
        ]
    target_ids = [target["id"] for target in targets]
    intake = {
        **identity, "author": "fixture-maintainer", "scope": "Synthetic optional-report task only.",
        "authority_id": "authority", "scan_notes": "Read commit diff, KB source and projection, reader and versioned history.",
        "kb_roots": ["kb"], "workspace_paths": workspace_paths, "write_target_ids": [target["id"] for target in resolutions if target["action"] == "updated"],
        "evidence": evidence, "targets": targets,
        "changes": [dict(id="delta-1", kind=kind, paths=paths, target_ids=target_ids,
                         evidence_ids=change_evidence)],
    }
    intake_hash = artifact(folder / "intake.json", intake)
    record = {
        **identity, "author": "fixture-writer", "intake_sha256": intake_hash, "targets": resolutions,
        "changes": [dict(id="delta-1", outcome=outcome, rationale=ORACLE[scenario][1],
                         applicability="This example, current CLI and bounded evidence.",
                         target_design=dict(before=DESIGN, after=DESIGN), observed_behavior=behavior, kb_claim=claim,
                         authority_id="authority", target_ids=target_ids, positive=dict(expected=cases[0], evidence_id=positive),
                         negative=dict(expected=cases[1], evidence_id=negative))],
    }
    record_hash = artifact(folder / "record.json", record)
    # These fixed example assessments model the separate human lane. They confer no project approval.
    review = {
        **identity, "reviewer": "synthetic-independent-review", "record_sha256": record_hash, "intake_sha256": intake_hash,
        "verdict": "confirmed", "scope_assessment": "Checked the Git delta, authority scope, both examples and reverse-reader scope.",
        "changes": [dict(id="delta-1", conclusion="confirmed", evidence_ids=change_evidence,
                         rationale="; ".join(ORACLE[scenario][1:]))],
        "targets": target_reviews, "findings": [],
    }
    review_hash = artifact(folder / "review.json", review)
    return [
        "--repo", str(repo), "--record", str(folder / "record.json"), "--intake", str(folder / "intake.json"),
        "--review", str(folder / "review.json"), "--task-key", TASK, "--baseline", baseline, "--candidate", candidate,
        "--intake-sha256", intake_hash, "--review-sha256", review_hash, "--render-check", *renderer_args(),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--scenario", choices=ORACLE, default="update")
    parser.add_argument("--workspace-checker", type=Path, help="exercise the same update with a scoped uncommitted snapshot")
    args = parser.parse_args()
    if args.workspace_checker and args.scenario != "update":
        parser.error("--workspace-checker requires the update scenario")
    print(json.dumps(build(args.out.resolve(), args.scenario,
                           args.workspace_checker.resolve() if args.workspace_checker else None)))


if __name__ == "__main__":
    main()
