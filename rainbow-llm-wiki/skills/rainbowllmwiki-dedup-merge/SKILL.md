---
name: rainbowllmwiki-dedup-merge
version: 4.0.0
description: Protocol for resolving split-brain duplicate entities, repairing all inbound references, and preserving absorbed duplicates in archive
author: Rainbowbreeze
metadata:
  hermes:
    category: rainbowskills
    tags: [wiki, llm-wiki, deduplication, merge]
required_environment_variables:
  - name: RAINBOW_WIKI_PATH
    prompt: Where are the wiki files stored?
    help: Full path to the dedicated wiki directory (e.g. /path/to/brain/wiki)
    required_for: full functionality
---

# Entity Deduplication & Merge Protocol

When two separate files exist for the same entity in `${RAINBOW_WIKI_PATH}/` (e.g. `people/j-smith.md` and `people/john-smith.md`), execute this exact protocol.

> **Invariant:** Entities are **never deleted**. The absorbed duplicate is always moved to `${RAINBOW_WIKI_PATH}/archive/` with `status: archived`.

---

## 1. Step-by-Step Merge Procedure

1. **Select Survivor**:
   - Choose the more complete file with the canonical lowercase kebab-case slug as the survivor.
2. **Merge Frontmatter Metadata (Deduplicated)**:
   - Merge the duplicate's `id`, `title` (if distinct), and `aliases` into the survivor's `aliases:` array (do **not** add emails or phones into `aliases`).
   - Merge and deduplicate `emails`, `phones`, `tags`, and `relations` (removing any self-relation created by the merge and omitting targets already declared in domain relation fields such as `owner`, `principal`, `digital_animator`, `contacts`, `participants`, `company` slug, or `lead_investor`).
   - Update `updated_at` on the survivor to today's ISO date (`YYYYMMDD`).
3. **Consolidate Compiled Truth (Above `---`)**:
   - Merge unique context, beliefs, contact details, and open threads from the duplicate into the survivor's Compiled Truth.
4. **Merge Timelines (Below `---`)**:
   - Copy all entries from the duplicate's `## Timeline` into the survivor's `## Timeline`, preserving reverse-chronological order (newest at top), and prepend a merge entry:
     `- **YYYYMMDD** | [Dedup Merge] — Merged duplicate \`<dir>/<dup-slug>.md\` into this canonical page.`
5. **Merge `.raw/` Sidecars (If Any)**:
   - Check `${RAINBOW_WIKI_PATH}/<dir>/.raw/` (or `${RAINBOW_WIKI_PATH}/<dir>/.raw/YYYY/` for chronological domains `meetings/` and `events/`) for files prefixed with `<dup-slug>-` or `<dup-slug>.` and rename them to use `<survivor-slug>` (and matching `YYYY/` folder) so no orphaned sidecars remain.
6. **Rewrite ALL Inbound References**:
   - Locate all frontmatter references via `query.py --backlinks` AND grep across `${RAINBOW_WIKI_PATH}/` for human-readable Markdown body links (since the graph indexes frontmatter only):
     ```bash
     python3 ${RAINBOW_WIKI_PATH}/.scripts/query.py --backlinks "<dir>/<dup-slug>" --json
     ```
   - Rewrite **every** reference across `${RAINBOW_WIKI_PATH}/` to point to the survivor:
     - Relative Markdown links (`../<dir>/<dup-slug>.md` and `../../<dir>/<dup-slug>.md` inside `meetings/YYYY/` and `events/YYYY/`)
     - Frontmatter `relations[].target` (`"<dir>/<dup-slug>"` $\to$ `"<dir>/<survivor-slug>"`)
     - Domain slug fields (`owner`, `participants`, `principal`, `digital_animator`, `contacts`, `company`, `lead_investor`)
7. **Move Duplicate to `archive/` (Never Delete)**:
   - Move the duplicate file into `${RAINBOW_WIKI_PATH}/archive/`.
   - If a file with that filename already exists in `archive/`, disambiguate with a date suffix (e.g. `archive/<dup-slug>-YYYYMMDD.md`) and update the archived file's `id` to match its new filename.
   - Set `status: archived` and `updated_at: "YYYYMMDD"` on the archived file, and prepend an archive note to its `## Timeline` referencing the survivor.
8. **Rebuild Index, Graph, Validate & Log**:
   ```bash
   python3 ${RAINBOW_WIKI_PATH}/.scripts/index.py
   python3 ${RAINBOW_WIKI_PATH}/.scripts/graph.py
   python3 ${RAINBOW_WIKI_PATH}/.scripts/lint.py
   ```
   - Append a `MERGE` record to `${RAINBOW_WIKI_PATH}/log.md`:
     `- **YYYYMMDD** | \`MERGE\` | \`<dir>/<survivor-slug>.md\` — Merged duplicate \`<dir>/<dup-slug>.md\` into \`<dir>/<survivor-slug>.md\` (archived duplicate).`
