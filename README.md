# Doc System KB Builder Skill

`doc-system-kb-builder` helps Codex turn approved source material into a small doc-as-data knowledge base. Durable truth lives in validated JSON; Markdown is a deterministic reader projection. Execution state stays in a dashboard or task tracker.

## Install

Copy the Skill directory into a Codex skills directory:

```bash
cp -R .codex/skills/doc-system-kb-builder "${CODEX_HOME:-$HOME/.codex}/skills/doc-system-kb-builder"
```

Invoke it with `$doc-system-kb-builder` when creating a KB, resolving documentation authority, checking generated-doc drift, or migrating hand-written Markdown into reviewable source-first drafts.

## Quick start

The repository includes a self-contained sample KB and standard-library-only tools:

```bash
python3 scripts/render_kb.py --repo examples/sample-kb
python3 scripts/render_kb.py --repo examples/sample-kb --check
python3 scripts/migrate_markdown.py --input examples/legacy/architecture-notes.md --output /tmp/architecture-notes.draft.json
python3 tests/run_tests.py
```

`render_kb.py` validates source metadata and blocks duplicate document IDs or execution-state contamination before writing. `--check` never repairs drift; it reports `KB-RENDER-DRIFT` and exits nonzero.

## 增量知识检查

任务改了实际行为、适用版本、权限或来源时，使用技能附带的 `scripts/check_kb_delta.py`。它只读核对 Git 差异、知识处置、独立复核与项目校验结果，可供 SGE 或普通项目调用。参见[增量流程、JSON 合同和调用示例](.codex/skills/doc-system-kb-builder/references/KB-DELTA.md)。

## Repository layout

```text
.codex/skills/doc-system-kb-builder/   Installable Codex Skill and full reference
examples/sample-kb/            JSON sources and generated Markdown
examples/legacy/               Migration input example
scripts/                       Deterministic renderer and draft migrator
tests/run_tests.py              Positive and fail-closed tests
```

See [the full reference](.codex/skills/doc-system-kb-builder/references/REFERENCE.md) for the data contract, authority model, finding codes, migration sequence, failure modes, compatibility policy, and evidence boundary.

## Evidence boundary

Passing these checks proves only that the bundled data satisfies the documented structural rules and that its Markdown projection is consistent. It does not approve the content, establish semantic truth, prove production readiness, or show that the approach fits every project.
