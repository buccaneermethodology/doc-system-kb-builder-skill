---
name: doc-system-kb-builder
description: Build, incrementally maintain, or migrate maintainable documentation knowledge bases with structured JSON as durable truth and deterministic Markdown as projection. Use when Codex needs to inventory project sources, separate stable knowledge from execution state, establish a doc-as-data layout, render or drift-check docs, preserve conflicts and provenance, plan a source-first migration, or reconcile stable knowledge and reader surfaces after a task changes real behavior, contracts, authority, or provenance.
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

## 任务结束前核对知识变化

已维护 KB 的项目在实际候选就绪后使用[增量流程和只读检查](references/KB-DELTA.md)。任务改了行为、诊断、适用条件、实现覆盖、跨工件关系、权威或来源，即使只改了代码或测试，也要核对知识。先取得批准范围、基线到候选的实际差异和项目验证入口，再沿影响链检查正式 JSON、阅读版、CLI 示例、索引、策略与历史。批准设计、实际行为和 KB 当前表述分别写出前后变化及正反例。按授权更新正式 JSON 并用项目原有工具渲染。范围不明、缺证或待授权时保留待处置理由。

由独立复核者回读实际证据和全部承载位置。用本技能目录内的 `scripts/check_kb_delta.py` 对照受信任务范围、逐项处置及独立复核。正常入口也适用于普通 Git 项目。通过时会输出 `complete` 或有证的 `no_update`，被阻断时输出 `blocked`。输出可供 SGE 收尾读取。

## Boundaries

- Treat generated Markdown as a projection, not a second writable authority.
- Do not promote an exploratory note merely because it is newer.
- Do not infer approval from schema validity or renderer consistency.
- Do not hide implementation lag by weakening an approved target design.
- Do not overwrite canonical JSON with an automated Markdown migration; migration output remains `draft` until reviewed.

## Packaged implementation

When working in this repository, use `scripts/render_kb.py --repo <kb-root>` to render and `scripts/render_kb.py --repo <kb-root> --check` to detect drift. Use `scripts/migrate_markdown.py --input <legacy.md> --output <draft.json>` only to create a provenance-bearing draft.

Read [references/REFERENCE.md](references/REFERENCE.md) for source contracts, finding codes, examples, migration guidance, failure modes, and the evidence ceiling.
