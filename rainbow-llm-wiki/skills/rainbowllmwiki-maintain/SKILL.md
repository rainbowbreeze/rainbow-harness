---
name: rainbowllmwiki-maintain
version: 4.0.0
description: Knowledge base health, linting, dead link detection, version inspection, and audit protocol for the Rainbow LLM Wiki
author: Rainbowbreeze
metadata:
  hermes:
    category: rainbowskills
    tags: [wiki, llm-wiki, maintain, lint, audit]
required_environment_variables:
  - name: RAINBOW_WIKI_PATH
    prompt: Where are the wiki files stored?
    help: Full path to the dedicated wiki directory (e.g. /path/to/brain/wiki)
    required_for: full functionality
---

# Knowledge Base Health & Maintenance Protocol

Regular maintenance procedures to ensure the `${RAINBOW_WIKI_PATH}/` knowledge base stays clean, consistent, and error-free.

> **Concurrency Note:** This version does not support atomic multi-file updates or concurrent writers. Do not run maintenance concurrently with active ingest/enrich sessions.

---

## 1. Automated Health Audit Checklist

Run the full validation, indexing, and inspection suite:
```bash
python3 ${RAINBOW_WIKI_PATH}/.scripts/version.py
python3 ${RAINBOW_WIKI_PATH}/.scripts/lint.py
python3 ${RAINBOW_WIKI_PATH}/.scripts/index.py
python3 ${RAINBOW_WIKI_PATH}/.scripts/graph.py
python3 ${RAINBOW_WIKI_PATH}/.scripts/stats.py
```

The automated suite verifies:
1. **Framework Version**: Checks installed `.version` against the upstream update channel.
2. **Frontmatter Integrity & Partitioning**: All entity files include all **8 mandatory Universal Base fields** (`type`, `id`, `title`, `aliases`, `status`, `tags`, `relations`, `updated_at`), valid binding `status` enum (`active | draft | in-progress | on-hold | closed | archived`), `type` $\leftrightarrow$ directory coherence, `YYYY/` year-partitioning for `meetings/` and `events/`, lowercase kebab-case `id`, and real calendar dates (`YYYYMMDD`).
3. **Strict Identifier Uniqueness**: Detects collisions across active entities for `id`, `title`, `aliases`, `emails`, and normalized `phones`.
4. **Single Source of Truth Relations & Links**: Validates domain relation fields (`owner`, `principal`, `digital_animator`, `contacts`, `participants`, `company` slug, `lead_investor`), explicit `relations:`, and human-readable Markdown links (catching broken paths, self-references, redundant `relations:` duplicates, and path traversal escaping `${RAINBOW_WIKI_PATH}`).
5. **Two-Layer & Timeline Compliance**: Confirms the presence of `---` followed by `## Timeline` on every active entity page.
6. **Hygiene & Cache Checks**: Validates `.version` and `graph.json` integrity, and flags misplaced `.md` files in the wiki root, mispartitioned or orphaned `.raw/` sidecars, and unclassified items waiting in `${RAINBOW_WIKI_PATH}/inbox/`.

---

## 2. Manual Maintenance Tasks

- **Empty Inbox**: Review `${RAINBOW_WIKI_PATH}/inbox/` files, walk `${RAINBOW_WIKI_PATH}/RESOLVER.md`, refile them into permanent directories, and confirm `${RAINBOW_WIKI_PATH}/log.md` exists and follows the canonical log format.
- **Prune Open Threads**: List all active threads via CLI:
  ```bash
  python3 ${RAINBOW_WIKI_PATH}/.scripts/query.py --open-threads
  ```
  Remove resolved items from `## Open Threads` and prepend resolution entries to `## Timeline`.
- **Orphan Page Linking**: Identify completely isolated active pages (zero incoming **and** zero outgoing links):
  ```bash
  python3 ${RAINBOW_WIKI_PATH}/.scripts/query.py --orphans
  ```
  Link isolated pages to their relevant projects, companies, schools, people, or concepts. *(Note: newly logged pages with outgoing links and zero incoming backlinks are normal and are not considered orphans.)*
- **Log Maintenance Run**: Append a `MAINTAIN` entry to `${RAINBOW_WIKI_PATH}/log.md`:
  `- **YYYYMMDD** | \`MAINTAIN\` | \`.\` — Completed health audit (0 lint errors; <summary of actions>).`
