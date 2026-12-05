#!/usr/bin/env python3
"""Check a KB delta against independently supplied project evidence without writing files."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys


SCHEMAS = Path(__file__).resolve().parents[1] / "references" / "contracts"
VERSION = "1.0"
COMMIT = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
SHA = re.compile(r"[0-9a-f]{64}")
IDENTITY = ("schema_version", "task_key", "baseline", "candidate")
KINDS = {
    "knowledge_change": {"updated", "reviewed_current", "authorized_deferral"},
    "execution_only": {"execution_only"},
    "editorial": {"no_semantic_change"},
}
CASE_ROLES = {"implementation", "verification", "execution"}


class Finding(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def require(condition, code, message):
    if not condition:
        raise Finding(code, message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def json_bytes(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode()


def unique_keys(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj, "KB-DELTA-SCHEMA", f"duplicate JSON key {key!r}")
        obj[key] = value
    return obj


def read_json(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique_keys)


def shape(value, schema, defs, at="$"):
    """Validate the keywords used by the packaged schemas."""
    if "$ref" in schema:
        shape(value, defs[schema["$ref"].removeprefix("#/$defs/")], defs, at)
        return
    checks = {"object": dict, "array": list, "string": str, "integer": int, "null": type(None)}
    types = schema["type"]
    if isinstance(types, str):
        types = [types]
    require(type(value) in [checks[kind] for kind in types], "KB-DELTA-SCHEMA", f"{at}: expected {types}")
    code = "KB-DELTA-SCHEMA"
    require("enum" not in schema or value in schema["enum"], code, f"{at}: value outside enum")
    if isinstance(value, str):
        require(len(value) >= schema.get("minLength", 0) and bool(value.strip()), code, f"{at}: empty string")
        require("pattern" not in schema or re.fullmatch(schema["pattern"], value), code, f"{at}: malformed identity")
    elif isinstance(value, int):
        require(value >= schema.get("minimum", value), code, f"{at}: value below minimum")
    elif isinstance(value, list):
        require(len(value) >= schema.get("minItems", 0), code, f"{at}: too few items")
        require(len({json_bytes(item) for item in value}) == len(value), code, f"{at}: duplicate array item")
        for index, item in enumerate(value):
            shape(item, schema["items"], defs, f"{at}[{index}]")
    elif isinstance(value, dict):
        expected = set(schema["required"])
        require(set(value) == expected, code, f"{at}: missing {sorted(expected - value.keys())}, extra {sorted(value.keys() - expected)}")
        for key, item in value.items():
            shape(item, schema["properties"][key], defs, f"{at}.{key}")


def read_artifact(name, path, result, expected=None):
    raw = path.read_bytes()
    actual = digest(raw)
    result[f"{name}_sha256"] = actual
    require(expected is None or actual == expected, "KB-DELTA-BINDING", f"{name}: supplied digest differs")
    schema = read_json((SCHEMAS / f"kb-delta-{name}-v1.schema.json").read_bytes())
    value = read_json(raw)
    shape(value, schema, schema.get("$defs", {}), name)
    require(all(value[key] == result[key] for key in IDENTITY), "KB-DELTA-BINDING", f"{name}: different task or snapshots")
    return value


def path_string(value):
    path = PurePosixPath(value)
    require(
        bool(path.parts) and not path.is_absolute() and path.as_posix() == value
        and not {"..", ".git"}.intersection(path.parts) and "\\" not in value
        and not any(ord(char) < 32 for char in value),
        "KB-DELTA-PATH", f"unsupported project path {value!r}",
    )
    return value


def within(path, roots):
    return any(path == root or path.startswith(root + "/") for root in roots)


def by_id(items, label):
    indexed = {item["id"]: item for item in items}
    require(len(indexed) == len(items), "KB-DELTA-DENOMINATOR", f"{label}: duplicate identity")
    return indexed


class Snapshot:
    def __init__(self, repo, baseline, roots):
        self.repo = repo.resolve(strict=True)
        self.baseline = baseline
        self.roots = sorted(path_string(path) for path in roots)
        self.workspace_files = set()
        require(len(set(self.roots)) == len(self.roots), "KB-DELTA-SNAPSHOT", "duplicate workspace scope")
        self.env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0", "GIT_NO_REPLACE_OBJECTS": "1",
                    "GIT_LITERAL_PATHSPECS": "1", "PYTHONDONTWRITEBYTECODE": "1"}
        for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_PREFIX"):
            self.env.pop(key, None)
        require(Path(os.fsdecode(self.git("rev-parse", "--show-toplevel").strip())) == self.repo,
                "KB-DELTA-SNAPSHOT", "repo must be the project Git root")
        self.assert_commit(baseline)

    def git(self, *args):
        completed = subprocess.run(["git", "-C", str(self.repo), *args], check=False,
                                   capture_output=True, env=self.env, timeout=60)
        require(completed.returncode == 0, "KB-DELTA-SNAPSHOT",
                f"Git {args[0]} failed: {completed.stderr.decode(errors='replace').strip()}")
        return completed.stdout

    def assert_commit(self, commit):
        require(COMMIT.fullmatch(commit), "KB-DELTA-SNAPSHOT", "full Git commit required")
        require(self.git("rev-parse", "--verify", commit + "^{commit}").decode().strip() == commit,
                "KB-DELTA-SNAPSHOT", "identity must name a commit object")

    def live_file(self, path):
        current = self.repo / path_string(path)
        require(current.resolve() == current, "KB-DELTA-PATH", f"symbolic link in snapshot path {path}")
        try:
            meta = current.lstat()
        except (FileNotFoundError, NotADirectoryError):
            return None
        require(stat.S_ISREG(meta.st_mode), "KB-DELTA-PATH", f"regular file required: {path}")
        mode = "100755" if meta.st_mode & stat.S_IXUSR else "100644"
        return mode, current.read_bytes()

    def tree(self, commit):
        entries = {}
        for entry in self.git("ls-tree", "-r", "-z", commit, "--", *self.roots).split(b"\0"):
            if entry:
                header, path = entry.split(b"\t", 1)
                mode, kind, obj = header.decode().split()
                require(kind == "blob" and mode in {"100644", "100755"}, "KB-DELTA-PATH",
                        f"scope requires regular tracked files: {os.fsdecode(path)}")
                entries[os.fsdecode(path)] = (mode, digest(self.git("cat-file", "blob", obj)))
        return entries

    def workspace(self):
        require(self.roots, "KB-DELTA-SNAPSHOT", "workspace snapshot requires explicit scope paths")
        require(not self.git("ls-files", "-u", "-z", "--", *self.roots), "KB-DELTA-SNAPSHOT",
                "unresolved Git entries in workspace scope")
        names = self.git("ls-files", "--cached", "--others", "--exclude-standard", "-z", "--", *self.roots)
        entries = {}
        for path in sorted({os.fsdecode(name) for name in names.split(b"\0") if name}):
            if (item := self.live_file(path)) is not None:
                mode, raw = item
                entries[path] = (mode, digest(raw))
        return entries

    def workspace_id(self, entries):
        return "worktree:" + digest(json_bytes([self.baseline, self.roots, entries]))

    def changed(self, candidate, kb_roots):
        if self.roots:
            live = self.workspace()
            require(self.workspace_id(live) == candidate, "KB-DELTA-SNAPSHOT", "workspace candidate differs")
            before = self.tree(self.baseline)
            self.workspace_files = set(live)
            return {path for path in before.keys() | live.keys() if before.get(path) != live.get(path)}
        self.assert_commit(candidate)
        require(self.git("rev-parse", "HEAD").decode().strip() == candidate,
                "KB-DELTA-SNAPSHOT", "current HEAD differs from the final candidate")
        index_flags = self.git("ls-files", "-v", "-z").split(b"\0")
        require(not any(entry and (entry[:1].islower() or entry.startswith(b"S ")) for entry in index_flags),
                "KB-DELTA-SNAPSHOT", "index suppresses tracked files; use a scoped workspace snapshot")
        require(not self.git("diff", "--no-ext-diff", "--name-only", "-z", candidate, "--"),
                "KB-DELTA-SNAPSHOT", "tracked working files differ from the final candidate")
        require(not self.git("ls-files", "--others", "--exclude-standard", "-z", "--", *kb_roots),
                "KB-DELTA-SNAPSHOT", "untracked files under a declared KB root")
        names = self.git("diff", "--no-ext-diff", "--name-only", "--no-renames", "-z", self.baseline, candidate, "--")
        return {os.fsdecode(name) for name in names.split(b"\0") if name}

    def reference(self, ref, candidate):
        path = path_string(ref["path"])
        if ref["snapshot"] == "baseline":
            return self.git("show", f"{self.baseline}:{path}")
        active = self.live_file(path)
        require(active is not None, "KB-DELTA-EVIDENCE", f"{path}: missing candidate file")
        raw = active[1]
        if self.roots:
            require(path in self.workspace_files, "KB-DELTA-EVIDENCE", f"{path}: candidate evidence absent from workspace snapshot")
        else:
            require(raw == self.git("show", f"{candidate}:{path}"), "KB-DELTA-EVIDENCE", f"{path}: checked-out bytes drift")
        return raw


def verify_evidence(snapshot, candidate, evidence, task):
    anchored_lines = {}
    for ref in evidence.values():
        raw = snapshot.reference(ref, candidate)
        lines = raw.decode("utf-8").splitlines()
        line = ref["line"]
        require(digest(raw) == ref["sha256"] and line <= len(lines) and ref["excerpt"] in lines[line - 1],
                "KB-DELTA-EVIDENCE", f"{ref['id']}: file bytes or source locator drift")
        anchored_lines[ref["id"]] = lines[line - 1]
        if ref["role"] in {"approved_contract", "approved_deferral"}:
            require(re.search(r"(?<![\w:/.-])" + re.escape(task) + r"(?![\w:/.-])", lines[line - 1]),
                    "KB-DELTA-AUTHORITY", f"{ref['id']}: source locator lacks the full task identity")
        if ref["role"] == "formal_json":
            require(ref["path"].endswith(".json") and isinstance(read_json(raw), dict),
                    "KB-DELTA-AUTHORITY", f"{ref['id']}: formal source must be object JSON")
    return anchored_lines


def get_refs(ids, evidence, label):
    require(set(ids) <= evidence.keys(), "KB-DELTA-EVIDENCE", f"{label}: unknown source IDs")
    return [evidence[ident] for ident in ids]


def verify_targets(intake, record, reviewed, evidence, anchored_lines, changed_paths, roots, snapshot):
    targets = by_id(intake["targets"], "intake targets")
    actual = by_id(record["targets"], "record targets")
    require(targets.keys() == actual.keys() == reviewed.keys(),
            "KB-DELTA-TARGET", "target coverage differs from intake or review")
    writable = set(intake["write_target_ids"])
    require(writable <= targets.keys(), "KB-DELTA-TARGET", "write scope names an unknown target")
    edited_paths = set()
    for ident, target in targets.items():
        path = path_string(target["path"])
        action = actual[ident]["action"]
        anchors = target["before"] + target["after"]
        require(anchors, "KB-DELTA-TARGET", f"{ident}: no source anchors")
        sections = {}
        for side, version in (("before", "baseline"), ("after", "candidate")):
            refs = get_refs(target[side], evidence, ident)
            require(all(ref["snapshot"] == version and ref["path"] == path and ref["role"] == target["role"] for ref in refs),
                    "KB-DELTA-TARGET", f"{ident}: misplaced source anchor")
            line_numbers = [ref["line"] for ref in refs]
            require(len(set(line_numbers)) == len(line_numbers), "KB-DELTA-TARGET",
                    f"{ident}: repeated line in {side} target evidence")
            sections[side] = [anchored_lines[ref["id"]] for ref in sorted(refs, key=lambda ref: ref["line"])]
        review_ids = set(reviewed[ident]["evidence_ids"])
        require(set(anchors) <= review_ids, "KB-DELTA-REVIEW", f"{ident}: review lacks target anchors")
        get_refs(review_ids, evidence, ident)
        if action in {"updated", "removed"}:
            require(path in changed_paths and ident in writable and target["role"] != "history",
                    "KB-DELTA-TARGET", f"{ident}: write lacks change, permission or active role")
            edited_paths.add(path)
            if action == "updated":
                require(target["after"] and sections["before"] != sections["after"], "KB-DELTA-TARGET",
                        f"{ident}: updated target lacks a changed anchored section")
            else:
                require(target["before"] and not target["after"] and snapshot.live_file(path) is None,
                        "KB-DELTA-TARGET", f"{ident}: removed target must be absent in the candidate")
        else:
            require(target["before"] and target["after"] and sections["before"] == sections["after"],
                    "KB-DELTA-TARGET", f"{ident}: retained section changed or lost its anchors")
            require((action == "retained_history") == (target["role"] == "history"),
                    "KB-DELTA-TARGET", f"{ident}: history needs an explicit retained-history action")
        require(action != "pending", "KB-DELTA-PENDING", f"{ident}: pending target")
    require({path for path in changed_paths if within(path, roots)} <= edited_paths,
            "KB-DELTA-TARGET", "changed KB path is missing an authorized target")
    return actual


def verify_changes(intake, record, reviewed, evidence, changed_paths, targets):
    expected = by_id(intake["changes"], "intake changes")
    actual = by_id(record["changes"], "record changes")
    require(expected.keys() == actual.keys() == reviewed.keys(),
            "KB-DELTA-DENOMINATOR", "known change coverage differs from intake or review")
    declared_paths = {path_string(path) for change in expected.values() for path in change["paths"]}
    require(declared_paths == changed_paths, "KB-DELTA-DENOMINATOR",
            f"actual path coverage differs: omitted {sorted(changed_paths - declared_paths)}, extra {sorted(declared_paths - changed_paths)}")
    target_ids = set()
    deferred_targets = set()
    target_roles = {item["id"]: item["role"] for item in intake["targets"]}
    for ident, declared in expected.items():
        change = actual[ident]
        outcome = change["outcome"]
        require(outcome not in {"pending_authority", "pending_evidence"},
                "KB-DELTA-PENDING", f"{ident}: {outcome}")
        require(outcome in KINDS[declared["kind"]], "KB-DELTA-DENOMINATOR", f"{ident}: disposition conflicts with input kind")
        related = set(change["target_ids"])
        require(related == set(declared["target_ids"]) and related <= targets.keys(),
                "KB-DELTA-TARGET", f"{ident}: affected targets differ from the independent intake")
        target_ids.update(related)
        actions = {targets[target]["action"] for target in related}
        edited_projection = any(target_roles[target] == "projection" and targets[target]["action"] in {"updated", "removed"}
                                for target in related)
        require(not edited_projection or any(target_roles[target] == "formal_json" for target in related),
                "KB-DELTA-AUTHORITY", f"{ident}: projection edit lacks its formal JSON authority")
        refs = get_refs(declared["evidence_ids"], evidence, ident)
        require({"baseline", "candidate"} <= {ref["snapshot"] for ref in refs},
                "KB-DELTA-EVIDENCE", f"{ident}: actual change needs both snapshots")
        require(set(declared["paths"]) <= {ref["path"] for ref in refs} | {t["path"] for t in intake["targets"] if t["id"] in related},
                "KB-DELTA-EVIDENCE", f"{ident}: a changed path lacks a source anchor or target")
        case_ids = {change[case]["evidence_id"] for case in ("positive", "negative")}
        cases = get_refs(case_ids, evidence, ident)
        require(len({(ref["path"], ref["line"]) for ref in cases}) == 2,
                "KB-DELTA-EVIDENCE", f"{ident}: positive and negative examples need distinct source locations")
        require(case_ids <= set(declared["evidence_ids"])
                and all(ref["role"] in CASE_ROLES for ref in cases),
                "KB-DELTA-EVIDENCE", f"{ident}: positive or negative example lacks observed evidence")
        review_ids = set(reviewed[ident]["evidence_ids"])
        require(case_ids <= review_ids, "KB-DELTA-REVIEW", f"{ident}: independent review lacks example evidence")
        get_refs(review_ids, evidence, ident)
        authority = get_refs([change["authority_id"]], evidence, ident)[0]
        if outcome == "authorized_deferral":
            require(declared["paths"] and "deferred" in actions and authority["role"] == "approved_deferral"
                    and authority["snapshot"] == "candidate" and authority["id"] in set(declared["evidence_ids"]) & review_ids,
                    "KB-DELTA-AUTHORITY", f"{ident}: missing explicit deferral authority or deferred targets")
            deferred_targets.update(target for target in related if targets[target]["action"] == "deferred")
        else:
            require(authority["id"] == intake["authority_id"] and "deferred" not in actions,
                    "KB-DELTA-AUTHORITY", f"{ident}: different authority or implicit deferral")
        if outcome == "updated":
            require(actions & {"updated", "removed"}, "KB-DELTA-TARGET", f"{ident}: no updated or removed target")
        elif outcome == "reviewed_current":
            require("kept_current" in actions and not actions & {"updated", "removed"},
                    "KB-DELTA-TARGET", f"{ident}: no existing current target verified")
        elif outcome in {"execution_only", "no_semantic_change"}:
            require(declared["paths"] and not actions & {"updated", "removed"} and
                    all(change[key]["before"] == change[key]["after"] for key in ("kb_claim", "target_design")),
                    "KB-DELTA-DENOMINATOR", f"{ident}: no-update lacks a real diff or equal knowledge claims")
    require(target_ids == targets.keys(), "KB-DELTA-TARGET", "orphan target without a change")
    require(deferred_targets == {ident for ident, item in targets.items() if item["action"] == "deferred"},
            "KB-DELTA-PENDING", "unapproved deferred target")
    return "complete" if any(change["kind"] == "knowledge_change" for change in expected.values()) else "no_update"


def run_check(args, result):
    paths = {"intake": args.intake, "record": args.record, "review": args.review}
    intake = read_artifact("intake", args.intake, result, args.intake_sha256)
    record = read_artifact("record", args.record, result)
    review = read_artifact("review", args.review, result, args.review_sha256)
    require(record["intake_sha256"] == review["intake_sha256"] == result["intake_sha256"]
            and review["record_sha256"] == result["record_sha256"],
            "KB-DELTA-BINDING", "review, intake and record digests do not agree")
    require(review["reviewer"] not in {record["author"], intake["author"]}
            and review["verdict"] == "confirmed" and not review["findings"],
            "KB-DELTA-REVIEW", "independent review absent or has blocking findings")

    roots = [path_string(path) for path in intake["kb_roots"]]
    snapshot = Snapshot(args.repo, args.baseline, intake["workspace_paths"])
    if snapshot.roots:
        require(all(within(root, snapshot.roots) for root in roots),
                "KB-DELTA-SNAPSHOT", "uncovered KB root in workspace scope")
    changed_paths = snapshot.changed(args.candidate, roots)
    evidence = by_id(intake["evidence"], "evidence")
    projection_paths = {ref["path"] for ref in evidence.values() if ref["role"] == "projection"}
    projection_paths.update(item["path"] for item in intake["targets"] if item["role"] == "projection")
    require(not any(ref["path"] in projection_paths
                    and ref["role"] in {"approved_contract", "approved_deferral", "formal_json"}
                    for ref in evidence.values()),
            "KB-DELTA-AUTHORITY", "a declared projection cannot serve as source authority")
    anchored_lines = verify_evidence(snapshot, args.candidate, evidence, args.task_key)
    authority = get_refs([intake["authority_id"]], evidence, "intake authority")[0]
    require(authority["role"] == "approved_contract" and authority["snapshot"] == "candidate",
            "KB-DELTA-AUTHORITY", "current approved authority required")
    targets = verify_targets(intake, record, by_id(review["targets"], "review targets"),
                             evidence, anchored_lines, changed_paths, roots, snapshot)
    status = verify_changes(intake, record, by_id(review["changes"], "review changes"), evidence, changed_paths, targets)
    try:
        rendered = subprocess.run(args.render_check, cwd=snapshot.repo, capture_output=True, check=False,
                                  env=snapshot.env, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        result["render_check"]["status"] = "failed"
        raise Finding("KB-DELTA-RENDER", f"project check unavailable: {exc}") from exc
    result["render_check"].update(status="pass" if rendered.returncode == 0 else "failed",
                                  exit_code=rendered.returncode, stdout_sha256=digest(rendered.stdout),
                                  stderr_sha256=digest(rendered.stderr))
    require(rendered.returncode == 0, "KB-DELTA-RENDER", f"project check failed ({rendered.returncode})")
    require(snapshot.changed(args.candidate, roots) == changed_paths,
            "KB-DELTA-SNAPSHOT", "project snapshot drifted during verification")
    verify_evidence(snapshot, args.candidate, evidence, args.task_key)
    for name, path in paths.items():
        require(digest(path.read_bytes()) == result[f"{name}_sha256"], "KB-DELTA-BINDING", f"{name}: changed during verification")
    return status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--snapshot", action="store_true", help="print a scoped worktree snapshot")
    parser.add_argument("--workspace-path", action="append", default=[], help="literal file or subtree for --snapshot")
    parser.add_argument("--record", type=Path)
    parser.add_argument("--intake", type=Path)
    parser.add_argument("--review", type=Path)
    parser.add_argument("--task-key")
    parser.add_argument("--candidate")
    parser.add_argument("--intake-sha256")
    parser.add_argument("--review-sha256")
    parser.add_argument("--render-check", nargs=argparse.REMAINDER, help="trusted project check argv, given last")
    args = parser.parse_args()
    if not COMMIT.fullmatch(args.baseline):
        parser.error("--baseline must be a full Git commit")
    if args.snapshot:
        if not args.workspace_path or any((args.record, args.intake, args.review, args.task_key, args.candidate,
                                           args.intake_sha256, args.review_sha256, args.render_check)):
            parser.error("--snapshot accepts only --repo, --baseline and one or more --workspace-path")
        try:
            snapshot = Snapshot(args.repo, args.baseline, args.workspace_path)
            live = snapshot.workspace()
            old = snapshot.tree(args.baseline)
            changed = sorted(path for path in old.keys() | live.keys() if old.get(path) != live.get(path))
            print(json.dumps({"schema_version": VERSION, "baseline": args.baseline,
                              "candidate": snapshot.workspace_id(live), "paths": snapshot.roots, "changed_paths": changed},
                             sort_keys=True))
            return 0
        except (Finding, OSError, UnicodeError, ValueError, subprocess.SubprocessError) as exc:
            print(exc, file=sys.stderr)
            return 1
    if args.workspace_path or not all((args.record, args.intake, args.review, args.task_key,
                                       args.candidate, args.intake_sha256, args.review_sha256, args.render_check)):
        parser.error("check mode requires task, complete evidence and --render-check argv")
    if not (COMMIT.fullmatch(args.candidate) or re.fullmatch(r"worktree:[0-9a-f]{64}", args.candidate)):
        parser.error("--candidate must be a full Git commit or worktree digest")
    if not SHA.fullmatch(args.intake_sha256) or not SHA.fullmatch(args.review_sha256):
        parser.error("intake and review SHA-256 must be lowercase hex")
    result = dict(schema_version=VERSION, task_key=args.task_key, baseline=args.baseline, candidate=args.candidate,
                  status="blocked", record_sha256=None, intake_sha256=None, review_sha256=None, findings=[],
                  render_check=dict(status="skipped", argv_sha256=digest(json_bytes(args.render_check)),
                                    exit_code=None, stdout_sha256=None, stderr_sha256=None))
    try:
        result["status"] = run_check(args, result)
    except Finding as exc:
        result["findings"].append(dict(code=exc.code, message=str(exc)))
    except (OSError, UnicodeError, ValueError, subprocess.SubprocessError) as exc:
        result["findings"].append(dict(code="KB-DELTA-READ", message=str(exc)))
    print(json.dumps(result, sort_keys=True))
    return 1 if result["status"] == "blocked" else 0


if __name__ == "__main__":
    sys.exit(main())
