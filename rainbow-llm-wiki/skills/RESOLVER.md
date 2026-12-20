# Skills Resolver — Dispatcher for Agent Operations

> **Purpose:** Maps user queries, background events, and triggers to specific Standard Operating Procedures (`SKILL.md`) under `${WORKSPACE_ROOT}/skills/`.
> Read the indicated skill file before executing an operation.

---

## Skill Dispatch Table

| Intent / Trigger Phrases | Target Skill | Primary Purpose |
|---|---|---|
| "enrich", "who is", "update company", "update school", "new person", "research contact", "dossier" | [`${WORKSPACE_ROOT}/skills/rainbowllmwiki-enrich/SKILL.md`](rainbowllmwiki-enrich/SKILL.md) | 7-step tiered intelligence enrichment for people, companies, schools, projects, deals & events |
| "ingest", "capture note", "save meeting transcript", "store article", "ingest image/poster/flyer", "quick capture", "inbox" | [`${WORKSPACE_ROOT}/skills/rainbowllmwiki-ingest/SKILL.md`](rainbowllmwiki-ingest/SKILL.md) | Capturing and structuring raw inputs (including images, posters, and transcripts) into MECE categories |
| "what do we know about", "search", "who is connected to", "find connections", "backlinks", "open threads" | [`${WORKSPACE_ROOT}/skills/rainbowllmwiki-query/SKILL.md`](rainbowllmwiki-query/SKILL.md) | CLI-assisted lookup, backlink traversal, and multi-file synthesis |
| "that's wrong", "actually", "correction", "fix fact", "update wrong info" | [`${WORKSPACE_ROOT}/skills/rainbowllmwiki-correct/SKILL.md`](rainbowllmwiki-correct/SKILL.md) | Immediate user fact correction, epistemic override, and propagation |
| "merge pages", "duplicate person", "combine entities", "same person", "dedup" | [`${WORKSPACE_ROOT}/skills/rainbowllmwiki-dedup-merge/SKILL.md`](rainbowllmwiki-dedup-merge/SKILL.md) | Merging split-brain entity pages and repairing all references |
| "lint", "check brain", "check wiki", "broken links", "audit health", "validate frontmatter", "wiki stats" | [`${WORKSPACE_ROOT}/skills/rainbowllmwiki-maintain/SKILL.md`](rainbowllmwiki-maintain/SKILL.md) | Knowledge base integrity validation, version check, and health maintenance |
| "update wiki", "upgrade wiki", "install wiki", "check version", "new version" | [`${WORKSPACE_ROOT}/skills/rainbowllmwiki-update/SKILL.md`](rainbowllmwiki-update/SKILL.md) | Safe installation and upstream SemVer upgrades into `${RAINBOW_WIKI_PATH}` |

---

## Chaining Skills

Skills are designed to chain cleanly:
- **Ingestion $\to$ Enrichment**: When ingesting a meeting transcript, email, or event with `${WORKSPACE_ROOT}/skills/rainbowllmwiki-ingest/SKILL.md`, extract mentioned entities and trigger `${WORKSPACE_ROOT}/skills/rainbowllmwiki-enrich/SKILL.md` for any new or thin profiles.
- **User Correction $\to$ Propagation**: When a user corrects any fact, execute `${WORKSPACE_ROOT}/skills/rainbowllmwiki-correct/SKILL.md` to update Compiled Truth, propagate across neighbors, and verify with `lint.py`.
- **Deduplication $\to$ Maintenance**: After merging duplicate pages with `${WORKSPACE_ROOT}/skills/rainbowllmwiki-dedup-merge/SKILL.md`, run `${WORKSPACE_ROOT}/skills/rainbowllmwiki-maintain/SKILL.md` to verify all backlinks, relations, and indexes are clean.
- **Post-Upgrade Audit**: After upgrading via `${WORKSPACE_ROOT}/skills/rainbowllmwiki-update/SKILL.md`, run `${WORKSPACE_ROOT}/skills/rainbowllmwiki-maintain/SKILL.md` to verify schema compliance and rebuild indexes.
