# AGENTS.md — Master Agent Operating Protocol

> **Core Purpose:** This file governs how autonomous AI agents (Hermes, Cursor, Codex, Gemini CLI, Claude Code, Aider, OpenClaw) read, write, enrich, correct, and maintain this 100% local, zero-database Markdown knowledge base.

---

## 1. System Overview & Directory Structure
This repository implements an LLM-maintained, interlinked wiki organized along MECE (Mutually Exclusive, Collectively Exhaustive) principles. All wiki files are isolated inside the dedicated `${RAINBOW_WIKI_PATH}/` directory (e.g. `/path/to/wiki`), cleanly separating wiki data from repository/workspace skills.

```text
.
├── AGENTS.md            — Operational instructions for all AI agents (this file)
├── INSTALL_FOR_AGENTS.md — Self-contained install & upgrade guide
├── version.json         — Single source of truth for the framework SemVer version
├── tests/               — Zero-dependency automated test suite (python3 -m unittest)
├── skills/              — Agent skill SOPs (${WORKSPACE_ROOT}/skills/)
│   ├── RESOLVER.md                 — Master Dispatcher / Skill router
│   ├── rainbowllmwiki-enrich/      — 7-step tiered entity enrichment protocol
│   ├── rainbowllmwiki-ingest/      — Ingestion protocol for meetings, notes, articles, events, deals, schools
│   ├── rainbowllmwiki-query/       — CLI-assisted retrieval, lookup, and backlink traversal protocol
│   ├── rainbowllmwiki-correct/     — Immediate user fact correction and propagation protocol
│   ├── rainbowllmwiki-dedup-merge/ — Alias search, reference repair, and entity merge protocol
│   ├── rainbowllmwiki-maintain/    — Knowledge base health, version check, linting, and audit protocol
│   └── rainbowllmwiki-update/      — Upstream install & upgrade protocol
└── ${RAINBOW_WIKI_PATH}/           — Dedicated Wiki Data Plane root folder (repo template: BRAIN/)
    ├── .scripts/        — Zero-dependency Python 3.10+ stdlib validation, indexing, graph, stats, query, migration, and version utilities
    ├── .custom/         — User-owned customization folder (empty on install; never overwritten on upgrade; e.g. domains.json)
    ├── RESOLVER.md      — Master decision tree for routing notes and entities
    ├── schema.md        — Page formatting schemas, frontmatter specs, log format, epistemic rules
    ├── index.md         — Catalog of all entities grouped by category
    ├── log.md           — Append-only chronological record of ingests, enrichments, corrections, merges, upgrades
    ├── graph.json       — Auto-generated complete machine-readable relationship graph & mtime cache
    ├── graph.md         — Auto-generated bounded Mermaid hub diagram (top 60 connected entities grouped by domain)
    ├── aliases.json     — Fast-lookup sorted map of all canonical slugs, titles, aliases, emails, and phones
    └── [Domain Dirs]    — people/, schools/, companies/, deals/, events/YYYY/, meetings/YYYY/, projects/, ideas/, concepts/, writing/, sources/, inbox/, archive/
```

---

## 2. Core Invariants & Golden Rules (Inviolable)
1. **Execution Plane vs. Data Plane**: Agent skills and protocols live in `${WORKSPACE_ROOT}/skills/` and `${WORKSPACE_ROOT}/AGENTS.md`. All wiki data lives exclusively inside `${RAINBOW_WIKI_PATH}/` (resolved explicitly via the `RAINBOW_WIKI_PATH` environment variable). Never create raw entity files in the workspace root, and never put skills inside the wiki.
2. **Mandatory Resolver Consultation & Chronological Year Partitioning**: Always read `${RAINBOW_WIKI_PATH}/RESOLVER.md` before creating or moving any file. Never guess directory placement (`schools/` is evaluated before `companies/`; `meetings/` and `events/` MUST be partitioned into `YYYY/` subfolders, e.g. `meetings/2026/20260813-sync.md` and `events/2026/20261012-summit.md`, using `../../` for cross-domain relative Markdown links; raw meeting transcripts and ingested images/posters/flyers are archived in the primary entity's `.raw/` folder — `<domain>/.raw/YYYY/<entity-id>[-<descriptor>].<ext>` for `meetings/` and `events/` linked via `../.raw/YYYY/...`, and `<domain>/.raw/<entity-id>-YYYYMMDD[-<descriptor>].<ext>` for non-chronological domains linked via `.raw/...`).
3. **Strict Two-Layer Separation & Timeline Mandate**: Maintain the horizontal rule `---` dividing mutable Compiled Truth (above) from `## Timeline` (below). Every entity page MUST contain `## Timeline` below `---`, with new immutable entries **prepended at the top** (reverse chronological).
4. **Search Before Write & Strict Lookup Uniqueness**: Before creating any entity page, run `python3 ${RAINBOW_WIKI_PATH}/.scripts/query.py --lookup "<name-or-contact>"` to prevent duplicates. Every lookup identifier (`id`, `title`, `aliases`, `emails`, normalized `phones`) must be globally unique across active entities. **Do NOT duplicate `emails` or `phones` into `aliases`** (`index.py`, `lint.py`, and `query.py` index them automatically).
5. **Universal Base Schema, Binding Status Enum & Single Source of Truth for Relations**: All entity files MUST include all **8 mandatory base fields** (`type`, `id`, `title`, `aliases`, `status`, `tags`, `relations`, `updated_at`), enforced as errors by `lint.py`. `status` is strictly restricted to the binding 6-value enum: `active | draft | in-progress | on-hold | closed | archived`. The knowledge graph extracts typed edges strictly from frontmatter (**Single Source of Truth**): domain relation fields (`owner`, `principal`, `digital_animator`, `contacts`, `participants`, `company` slug, `lead_investor`) are extracted and validated automatically — **do NOT duplicate them in `relations:`**, and use Markdown body links purely for human reading.
6. **Epistemic Discipline**: Always tag contextual/subjective claims with `observed`, `self-described`, or `inferred`, accompanied by source and confidence level as defined in `${RAINBOW_WIKI_PATH}/schema.md`.
7. **Primacy of User Corrections**: If the user corrects a fact or assessment, immediately execute `${WORKSPACE_ROOT}/skills/rainbowllmwiki-correct/SKILL.md` (update Compiled Truth, set `observed: [User Correction, YYYYMMDD], confidence: high`, propagate to connected pages, prepend Timeline, and log `CORRECT`).
8. **Continuous Enrichment**: Enrich entities upon encountering any signal rather than deferring to batch jobs.
9. **No Entity Deletion**: Entities are **never deleted**. Absorbed duplicates (during `rainbowllmwiki-dedup-merge`) are moved to `${RAINBOW_WIKI_PATH}/archive/` with `status: archived`.
10. **No Unprompted Git Commits**: Do not execute `git commit` or stage changes unless explicitly instructed by the user.

---

## 3. Universal Base Frontmatter Contract
Every entity file in `${RAINBOW_WIKI_PATH}/` MUST include all 8 fields:
```yaml
---
type: "<domain_singular>"   # e.g., person, school, company, project, concept, idea, meeting, event, deal, writing, source
id: "<canonical-slug>"      # matches filename without .md (lowercase kebab-case)
title: "<Human Readable Title>"
aliases: ["<Variant 1>", "<Variant 2>"] # alternate names, nicknames, codes, @handles (do NOT duplicate emails/phones)
status: active              # BINDING ENUM: active | draft | in-progress | on-hold | closed | archived
tags: ["tag1", "tag2"]
relations:
  - target: "<directory>/<target-slug>"
    type: "<relationship-type>"
updated_at: "YYYYMMDD"      # valid compact ISO 8601 calendar date
---
```

---

## 4. Standard Operating Procedures (SOPs)
For detailed step-by-step instructions on specific tasks, read the corresponding skill under `${WORKSPACE_ROOT}/skills/`:

| Task / Trigger | Protocol Reference |
|---|---|
| Ingest meeting, email, article, event, deal, school, or quick note | [`${WORKSPACE_ROOT}/skills/rainbowllmwiki-ingest/SKILL.md`](skills/rainbowllmwiki-ingest/SKILL.md) |
| Enrich a person, company, school, project, deal, or event | [`${WORKSPACE_ROOT}/skills/rainbowllmwiki-enrich/SKILL.md`](skills/rainbowllmwiki-enrich/SKILL.md) |
| Search, lookup, open threads, or traverse relationships | [`${WORKSPACE_ROOT}/skills/rainbowllmwiki-query/SKILL.md`](skills/rainbowllmwiki-query/SKILL.md) |
| Apply an immediate user fact correction and propagate changes | [`${WORKSPACE_ROOT}/skills/rainbowllmwiki-correct/SKILL.md`](skills/rainbowllmwiki-correct/SKILL.md) |
| Merge duplicate entities and repair all inbound links & relations | [`${WORKSPACE_ROOT}/skills/rainbowllmwiki-dedup-merge/SKILL.md`](skills/rainbowllmwiki-dedup-merge/SKILL.md) |
| Routine wiki health, version check, linting, and audit | [`${WORKSPACE_ROOT}/skills/rainbowllmwiki-maintain/SKILL.md`](skills/rainbowllmwiki-maintain/SKILL.md) |
| Install or upgrade the wiki framework | [`${WORKSPACE_ROOT}/skills/rainbowllmwiki-update/SKILL.md`](skills/rainbowllmwiki-update/SKILL.md) |

---

## 5. Pre-Flight Checklist, Tooling Commands & Known Limitations
All zero-dependency utilities in `${RAINBOW_WIKI_PATH}/.scripts/` run on **Python `>= 3.10`** using the Standard Library only (no `pip install`, no virtual environment, and bytecode writes disabled via `sys.dont_write_bytecode = True` to keep the Data Plane free of `__pycache__`). They share path resolution (`resolve_brain.py`, honoring explicit `RAINBOW_WIKI_PATH` first, then `<wiki>/.scripts` parent directory) and shared primitives in `lib.py` (full indentation-aware YAML frontmatter parser with indent-0 lists/flow objects/multiline arrays/block scalars, code-block-aware Markdown link extractor, strict lookup key collector, collision-free FNV-1a Mermaid IDs, unified `build_graph_model`, and `.custom/domains.json` custom domain support).

Framework installation and upgrades follow [`INSTALL_FOR_AGENTS.md`](INSTALL_FOR_AGENTS.md): requires explicit `RAINBOW_WIKI_PATH` (fails immediately if unset), validates `python3 >= 3.10`, dynamically discovers domain templates, creates `${RAINBOW_WIKI_PATH}/.custom/` empty for user-owned overrides, overwrites framework-owned workspace files (`AGENTS.md`, `skills/RESOLVER.md`, `skills/rainbowllmwiki-*`, `.scripts/*.py`), removes obsolete v2.x `.scripts/*.mjs` files on upgrade, and cleans up temporary staging automatically.

Before finalizing any changes to the knowledge base, run the appropriate scripts from `${WORKSPACE_ROOT}` using `python3`:
- **Version Check**: `python3 ${RAINBOW_WIKI_PATH}/.scripts/version.py` (checks installed version against `update_channel` — default `"main"`, independent of pinned install `ref`; consistent behavior across text and `--json` modes; supports `--offline` / `--no-check` and `--ref <ref>`).
- **Versioned Migrations**: `python3 ${RAINBOW_WIKI_PATH}/.scripts/migrate.py` (extensible SemVer-gated migration runner; runs pending migrations from `MIGRATIONS` registry between installed `schema_version` and target version, tracks `applied_migrations` in `.version`, supports `--dry-run`, `--list`, `--all`, `--from`, `--to`, `--json`; invoked automatically during upgrades in `INSTALL_FOR_AGENTS.md`).
- **Validation**: `python3 ${RAINBOW_WIKI_PATH}/.scripts/lint.py` (strictly enforces all 8 mandatory base fields, binding `status` enum, `type` $\leftrightarrow$ directory coherence, lowercase kebab-case `id`, real `YYYYMMDD` calendar dates, strict lookup uniqueness across `id`/`title`/`aliases`/`emails`/normalized `phones`, path containment, `---` + `## Timeline`, misplaced root `.md` files, `.raw/` partitioning & orphans, and `inbox/` backlog).
- **Indexing**: `python3 ${RAINBOW_WIKI_PATH}/.scripts/index.py` (refreshes `${RAINBOW_WIKI_PATH}/index.md` with domain-aware fallback summaries and deterministically sorted `${RAINBOW_WIKI_PATH}/aliases.json`).
- **Relationship Graph**: `python3 ${RAINBOW_WIKI_PATH}/.scripts/graph.py` (generates complete `${RAINBOW_WIKI_PATH}/graph.json` with mtime cache plus bounded Mermaid `${RAINBOW_WIKI_PATH}/graph.md` grouped by domain subgraphs and capped at `--max-nodes 60` hubs by default for 500–1,000+ entity scalability).
- **Health/Stats**: `python3 ${RAINBOW_WIKI_PATH}/.scripts/stats.py` (reports domain counts with dynamic alignment, timeline event totals strictly under `## Timeline`, unified graph edges, link density, orphan count, and inbox backlog).
- **Query CLI**: `python3 ${RAINBOW_WIKI_PATH}/.scripts/query.py` (`--lookup <term>`, `--truth <entity>` [Compiled Truth only], `--search <keyword> [--scope truth|all] [--domain <dir>] [--tag <tag>] [--limit <N>]`, `--backlinks <entity>`, `--neighbors <entity>`, `--open-threads`, `--tag <tag>`, `--domain <dir>`, `--orphans`, `--json`; automatically reuses fresh `graph.json` cache for topology queries).
- **Automated Tests (Repository Dev)**: `python3 -B -m unittest discover -s tests -p "test_*.py" -v` — execute after any change to scripts, templates, schemas, or skills.
- **Logging**: Always append a single-line summary to [`${RAINBOW_WIKI_PATH}/log.md`](${RAINBOW_WIKI_PATH}/log.md) using the canonical format defined in `schema.md`:
  `- **YYYYMMDD** | \`EVENT_TYPE\` | \`<target-rel-path-or-.>\` — Concise 1-line summary.`

> [!NOTE]
> **Known Limitations (Atomicity & Concurrency):** This version does **not** support atomic multi-file updates or concurrent write access. Do not run scheduled maintenance (`rainbowllmwiki-maintain`) or framework upgrades (`rainbowllmwiki-update`) concurrently with active ingest/enrich/correct sessions on the same `${RAINBOW_WIKI_PATH}`.
