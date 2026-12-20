---
name: rainbowllmwiki-query
version: 4.1.0
description: CLI-assisted search, Compiled Truth retrieval, backlink traversal, and synthesis protocol across pure Markdown files in the Rainbow LLM Wiki
author: Rainbowbreeze
metadata:
  hermes:
    category: rainbowskills
    tags: [wiki, llm-wiki, query, search, retrieval]
required_environment_variables:
  - name: RAINBOW_WIKI_PATH
    prompt: Where are the wiki files stored?
    help: Full path to the dedicated wiki directory (e.g. /path/to/brain/wiki)
    required_for: full functionality
---

# Pure-Markdown Query & Retrieval Protocol

How to answer complex user questions and trace entity relationships efficiently on large wikis (500–1,000+ entities) without blowing up the context window.

---

## 1. Search Strategies (CLI-First)

Always use `${RAINBOW_WIKI_PATH}/.scripts/query.py` (supports `--json` for compact machine-readable output) before opening full Markdown files, `index.md`, or `graph.md`:

1. **Exact, Alias, Email & Phone Lookup**:
   ```bash
   python3 ${RAINBOW_WIKI_PATH}/.scripts/query.py --lookup "Augusta Ada King" --json
   ```
   - Matches `id`, `title`, `aliases`, `emails`, and normalized `phones` (exact matches first, then partial matches).
   - Example: Looking up `"Augusta Ada King"` or `"+442079460991"` resolves directly to `people/ada-lovelace.md`.
2. **Read Compiled Truth Only (Context-Window Safe)**:
   ```bash
   python3 ${RAINBOW_WIKI_PATH}/.scripts/query.py --truth "people/ada-lovelace" --json
   ```
   - Returns ONLY frontmatter + Compiled Truth above `---` (plus a count of Timeline events below `---`), omitting long Timelines and links to raw meeting transcript sidecars. Read the full file (or linked `.raw/YYYY/` transcript) only when historical chronology or verbatim transcript evidence is specifically needed.
3. **Full-Text Search Across Active Entities**:
   ```bash
   python3 ${RAINBOW_WIKI_PATH}/.scripts/query.py --search "poetic science" --json
   python3 ${RAINBOW_WIKI_PATH}/.scripts/query.py --search "roadmap" --domain meetings --scope all --limit 10 --json
   ```
   - Excludes `archive/` automatically; defaults to `--scope truth` (frontmatter + Compiled Truth) to avoid noisy hits inside raw transcripts and old timelines; pass `--scope all` to include content below `---`. Combine with `--domain <dir>`, `--tag <tag>`, and `--limit <N>`.
4. **Backlink & Relationship Traversal (Uses Fresh `graph.json` Cache)**:
   ```bash
   python3 ${RAINBOW_WIKI_PATH}/.scripts/query.py --backlinks "people/ada-lovelace" --json
   python3 ${RAINBOW_WIKI_PATH}/.scripts/query.py --neighbors "people/ada-lovelace" --json
   ```
   - Automatically reuses `${RAINBOW_WIKI_PATH}/graph.json` when fresh (mtime-verified), falling back to a live scan if any file changed.
5. **Domain, Tag & Open Threads Filtering**:
   ```bash
   python3 ${RAINBOW_WIKI_PATH}/.scripts/query.py --tag "ai" --json
   python3 ${RAINBOW_WIKI_PATH}/.scripts/query.py --domain "schools" --json
   python3 ${RAINBOW_WIKI_PATH}/.scripts/query.py --open-threads --json
   ```
6. **Deep Semantic Synthesis**:
   - Pull Compiled Truth via `--truth` for matched entities and inspect `## Timeline` only when provenance or chronology is requested.
   - Combine disparate threads into a coherent executive briefing.

---

## 2. Response Standards

When answering queries about people, companies, schools, or projects:
- Cite specific files using clickable Markdown links: `[Ada Lovelace](file://${RAINBOW_WIKI_PATH}/people/ada-lovelace.md)`.
- Distinguish clearly between current state (Compiled Truth above `---`) and historical background (Timeline evidence below `---`).
- Highlight epistemic source types and confidence levels for subjective claims.
- Highlight any active `Open Threads`.
