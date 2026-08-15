---
name: doc-system-kb-builder
description: Build or migrate maintainable documentation knowledge bases with structured JSON as durable truth and deterministic Markdown as projection. Use when Codex needs to inventory project sources, separate stable knowledge from execution state, establish a doc-as-data layout, render or drift-check docs, preserve conflicts and provenance, or plan a source-first migration from hand-written Markdown.
---

# Doc System KB Builder

Build documentation as a governed data product: classify source authority first, write durable truth as JSON, and generate reader-facing Markdown deterministically.

## Workflow

1. Read repository rules, existing documentation, approved architecture or contracts, and the current task tracker.
2. Classify each source as canonical truth, strategy, evolution, or execution state.
3. Keep task status, priorities, active work, and transient blockers outside canonical KB sources.
4. Record the source hierarchy, ownership, status, version, dependencies, conflicts, and implementation gaps in JSON before rendering Markdown.
5. Prove the path with one small document before converting a large corpus.
6. Render Markdown deterministically and run the renderer in `--check` mode to detect manual drift.
7. Put replaced designs and unresolved conflicts in evolution records; do not silently merge them into current truth.
8. Review whether stable truth belongs in the KB and whether execution state belongs in the project tracker.

## Boundaries

- Treat generated Markdown as a projection, not a second writable authority.
- Do not promote an exploratory note merely because it is newer.
- Do not infer approval from schema validity or renderer consistency.
- Do not hide implementation lag by weakening an approved target design.
- Do not overwrite canonical JSON with an automated Markdown migration; migration output remains `draft` until reviewed.

## Packaged implementation

When working in this repository, use `scripts/render_kb.py --repo <kb-root>` to render and `scripts/render_kb.py --repo <kb-root> --check` to detect drift. Use `scripts/migrate_markdown.py --input <legacy.md> --output <draft.json>` only to create a provenance-bearing draft.

Read [references/REFERENCE.md](references/REFERENCE.md) for source contracts, finding codes, examples, migration guidance, failure modes, and the evidence ceiling.
