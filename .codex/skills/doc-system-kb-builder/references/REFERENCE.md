# Doc System KB Builder Reference

## 1. Purpose and fit

This Skill helps build a maintainable documentation knowledge base when project knowledge is scattered across architecture notes, contracts, decisions, generated reports, and task trackers. It is appropriate when readers need stable documentation while tools need machine-readable provenance and deterministic regeneration.

Use it for a new doc-as-data KB, a source-authority cleanup, generated-Markdown drift detection, explicit conflict/evolution records, or a staged migration from hand-written documents. Do not use it as an approval engine, a general task tracker, a substitute for domain review, or a way to turn every note into canonical truth.

## 2. Authority model and non-collapsible boundaries

Classify sources before writing:

| Class | Meaning | Destination |
| --- | --- | --- |
| Canonical | Approved current architecture, contracts, terminology, and artifact semantics | JSON source with `doc_type: canonical` |
| Strategy | Durable guidance for applying or evolving current truth | JSON source with `doc_type: strategy` |
| Evolution | Replaced designs, conflicts, gaps, and unresolved questions | JSON source with `doc_type: evolution` |
| Execution state | Tasks, priorities, assignees, active work, and transient blockers | External dashboard or tracker |

Do not collapse JSON truth into generated Markdown, schema validity into content approval, migration output into canonical truth, an implementation gap into a weaker target design, or a new note into an approved decision. A Markdown file can be readable and perfectly synchronized while the underlying claim remains wrong or unapproved.

## 3. End-to-end workflow

1. Intake: identify the requested outcome, source owners, approval surfaces, readers, and excluded execution state.
2. Inventory: list candidate sources and label authority, recency, approval status, conflicts, and gaps.
3. Hierarchy: choose which approved source wins when claims conflict; keep unsupported choices open.
4. Contract: establish `kb.json`, the document source shape, allowed section kinds, output paths, and finding policy.
5. Pilot: write one small JSON source and render it before converting a corpus.
6. Expansion: add canonical, strategy, and evolution sources with explicit provenance and dependencies.
7. Render: generate the Markdown index and documents in a stable order.
8. Check: run `--check` in CI; repair drift by updating JSON or regenerating, never by blessing hand edits.
9. Review: obtain the domain or governance approval that the renderer cannot supply.
10. Closeout: record what became stable truth, what stayed execution state, known gaps, evidence, and the claim ceiling.

For incremental upkeep after a task, use the [KB delta workflow and versioned check](KB-DELTA.md).

## 4. Repository and file contracts

The repository has exactly one installable Skill source at `.codex/skills/doc-system-kb-builder/`. README installation, package metadata, CI, tests, and Skill validation all resolve that same path; there is no second `skill/` copy that can drift.

The sample KB has this shape:

```text
examples/sample-kb/
├── kb.json
├── data/
│   ├── architecture.json
│   └── evolution.json
└── docs/
    ├── README.md
    ├── architecture.md
    └── evolution.md
```

`kb.json` declares `kb_id`, `title`, `version`, the fixed `data/*.json` source glob, `docs_dir`, and `index_path`. Each document source contains:

| Field | Contract |
| --- | --- |
| `doc_id` | Non-empty stable identity, unique across the KB |
| `doc_type` | `canonical`, `strategy`, or `evolution` |
| `title` | Reader-facing document title |
| `version` | Source contract/content version |
| `status` | Content lifecycle label such as `approved`, `current`, or `draft` |
| `output_path` | Relative `docs/*.md` projection path without traversal |
| `metadata.owner` | Accountable source owner, not a transient assignee |
| `metadata.updated_at` | Source revision date or review marker |
| `metadata.source_scope` | Non-empty list naming the evidence/decision scope |
| `metadata.depends_on_docs` | List of existing `doc_id` dependencies |
| `sections` | Ordered typed sections |

The bundled renderer supports `narrative`, `definition`, and `table` section kinds. A new kind is a contract extension: add explicit validation and deterministic rendering before using it.

## 5. Commands and outputs

Render the sample from any working directory:

```bash
python3 /path/to/repo/scripts/render_kb.py --repo /path/to/repo/examples/sample-kb
```

Check without writing:

```bash
python3 /path/to/repo/scripts/render_kb.py --repo /path/to/repo/examples/sample-kb --check
```

Create a reviewable migration draft:

```bash
python3 /path/to/repo/scripts/migrate_markdown.py \
  --input /path/to/legacy.md \
  --output /path/to/staging/legacy.draft.json
```

Successful renderer output is a small JSON status object. Errors are emitted to stderr with a stable finding code and a nonzero exit status. Migration records the source path, SHA-256 digest, and `draft-only` mode; it never edits an existing KB source automatically.

## 6. Finding codes and failure policy

| Code | Blocking condition | Typical repair |
| --- | --- | --- |
| `KB-INVALID-SOURCE` | Invalid JSON, missing metadata, unsafe output path, unsupported section, or unresolved dependency | Repair the JSON contract or source |
| `KB-DUPLICATE-DOC-ID` | Two sources claim the same stable document identity | Resolve identity/ownership explicitly |
| `KB-EXECUTION-STATE-IN-CANONICAL` | A source carries tracker fields or uses execution-state document type | Move the state to the tracker; retain only stable truth |
| `KB-RENDER-DRIFT` | Generated Markdown is missing, unexpected, or differs from JSON projection | Review source, then regenerate |
| `KB-MIGRATION-PROVENANCE-MISSING` | Migration input cannot be read, so a traceable draft cannot be produced | Supply a readable, attributable source |

All five are blocking for the bundled operation. Content-review advice—unclear terminology, weak source authority, missing approval—is not silently converted into a renderer success. Projects may add advisory checks, but should not downgrade these core errors.

## 7. Positive and negative examples

The bundled `examples/sample-kb` is a positive structural fixture. Rendering creates two documents and an index; a second `--check` succeeds byte-for-byte.

`tests/run_tests.py` creates isolated copies and exercises the negative shapes:

- manual Markdown modification produces `KB-RENDER-DRIFT`;
- missing owner metadata produces `KB-INVALID-SOURCE`;
- a repeated `doc_id` produces `KB-DUPLICATE-DOC-ID`;
- a canonical source containing a `priority` key produces `KB-EXECUTION-STATE-IN-CANONICAL`;
- a missing migration input produces `KB-MIGRATION-PROVENANCE-MISSING`.

These failures show that the tool fails closed on its documented structure. They do not show that an approved owner agrees with every sentence.

## 8. Migration from hand-written Markdown

Adopt source-first documentation incrementally:

1. Freeze mass editing and inventory which Markdown files are current, generated, historical, or tracker-like.
2. Select one low-risk document with a known owner and approval source.
3. Run `migrate_markdown.py` into a staging directory, not the canonical `data/` directory.
4. Review the draft `doc_type`, identity, status, ownership, source scope, dependencies, and section boundaries.
5. Split conflicts and replaced designs into evolution sources rather than flattening them into current truth.
6. After human review, copy the corrected JSON into `data/`, render Markdown, and compare the reader result.
7. Mark generated Markdown clearly and enable `--check` in CI.
8. Repeat in bounded batches; retain provenance and review decisions for each batch.

Compatibility can be maintained temporarily by rendering to existing Markdown paths. That does not make legacy Markdown an input authority. Avoid bidirectional synchronization: two writable authorities make conflicts ambiguous.

## 9. Provenance, evidence, and claim ceiling

Every durable source names its owner, update marker, source scope, dependencies, type, status, and version. Migration adds byte-level source provenance. Evolution documents preserve disagreements and implementation gaps instead of hiding them in narrative edits.

The package is generalized from bounded project practice and includes representative fixtures. Passing the tests demonstrates executable structural behavior for those fixtures: validation runs, output is deterministic, drift is detected, core contamination is rejected, and migration provenance is retained.

It does **not** prove semantic correctness, content approval, completeness of a real repository inventory, production readiness, security fitness, or universal maturity. Approval remains with the named human/project authority; the renderer is consistency evidence only.

## 10. Maintenance, extension, and compatibility

- Treat `doc_id` and finding codes as public compatibility surfaces; change them only with a documented version decision.
- Add section kinds with validation, rendering, positive examples, negative tests, and deterministic ordering.
- Prefer additive optional metadata in minor versions; reserve new mandatory fields or changed failure semantics for a major version.
- Keep scripts compatible with the supported Python standard library and runnable through explicit paths from arbitrary working directories.
- Keep detailed method material here and concise triggering/workflow guidance in `SKILL.md`.
- Re-run tests, renderer `--check`, Python compilation, Skill validation, private-path scanning, and whitespace checks before release.
- Record execution priorities and release work outside the canonical KB.

When a project needs richer schema validation, localization, search indexes, or signed provenance, add them as explicit extensions. Do not describe an extension as part of the core contract until its implementation and tests ship together.
