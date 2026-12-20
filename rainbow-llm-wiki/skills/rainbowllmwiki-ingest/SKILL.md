---
name: rainbowllmwiki-ingest
version: 4.0.0
description: Ingestion protocol for capturing notes, meetings, articles, events, deals, schools, projects, writing, and raw data into the Rainbow LLM Wiki
author: Rainbowbreeze
metadata:
  hermes:
    category: rainbowskills
    tags: [wiki, llm-wiki, ingest, capture]
required_environment_variables:
  - name: RAINBOW_WIKI_PATH
    prompt: Where are the wiki files stored?
    help: Full path to the dedicated wiki directory (e.g. /path/to/brain/wiki)
    required_for: full functionality
---

# Ingestion Protocol

Guidelines for capturing raw inputs and turning them into structured knowledge inside `${RAINBOW_WIKI_PATH}/`.

---

## 1. Routing Input Sources

Always consult `${RAINBOW_WIKI_PATH}/RESOLVER.md` before creating a file. Route each incoming source as follows:

1. **Meeting Transcripts & Calendar Invites**:
   - Save synthesis, decisions, action items, `## Timeline`, and a relative link to the raw transcript sidecar below `---` into `${RAINBOW_WIKI_PATH}/meetings/YYYY/YYYYMMDD-title.md` (year-partitioned; use `../../` for relative links to other domains).
   - **Archive the raw transcript as a year-partitioned sidecar**: **move** (`mv`) the original source file into `${RAINBOW_WIKI_PATH}/meetings/.raw/YYYY/<meeting-id>.<ext>` (creating `meetings/.raw/YYYY/` if needed, e.g. `meetings/.raw/2026/20261118-sync.txt`) and link it under `## Full Transcript / Raw Notes` as `- [Full Transcript](../.raw/YYYY/<meeting-id>.<ext>)`. If the transcript was pasted directly in chat with no source file on disk, save it to `${RAINBOW_WIKI_PATH}/meetings/.raw/YYYY/<meeting-id>.txt`. Never leave a raw pointer to an external staging path outside `meetings/.raw/YYYY/`.
   - List attendees in `participants:` (automatically extracted as graph relations — do not duplicate them in `relations:`).
   - Extract attendee metadata (emails, phone numbers, affiliations, roles).
   - Trigger `${WORKSPACE_ROOT}/skills/rainbowllmwiki-enrich/SKILL.md` for all meeting attendees and referenced organizations.
2. **Emails, Messages & Contact Notes**:
   - Extract sender/recipient emails, phone numbers, titles, and company or school affiliations.
   - Trigger `${WORKSPACE_ROOT}/skills/rainbowllmwiki-enrich/SKILL.md` for all involved entities.
3. **Schools & Educational Institutions**:
   - File school complexes, campuses, and educational institutes into `${RAINBOW_WIKI_PATH}/schools/school-name-city.md` (evaluated before `companies/`).
   - Trigger `${WORKSPACE_ROOT}/skills/rainbowllmwiki-enrich/SKILL.md` for principals, digital animators, and key school contacts.
4. **Deals, Term Sheets & Financial Transactions**:
   - Capture investment rounds, term sheets, or commercial partnerships into `${RAINBOW_WIKI_PATH}/deals/company-round-year.md`.
   - Link to the target company and lead investors, triggering `${WORKSPACE_ROOT}/skills/rainbowllmwiki-enrich/SKILL.md` as needed.
5. **Active Projects & Specifications**:
   - Capture active builds, repos, or assigned initiatives into `${RAINBOW_WIKI_PATH}/projects/project-name.md`.
   - If promoting an existing idea from `${RAINBOW_WIKI_PATH}/ideas/`, move it to `projects/`, update `type: project` and `status: in-progress`, rewrite inbound links/relations, and log `GRADUATE` in `log.md`.
6. **Long-Form Essays, Articles & Drafts (Original Writing)**:
   - Save original essays, speeches, or narrative prose drafts into `${RAINBOW_WIKI_PATH}/writing/title-or-topic.md` (keeping `## Draft Content` above `---` and `## Timeline` below `---`).
7. **Quick Notes & Fleeting Thoughts**:
   - Walk `${RAINBOW_WIKI_PATH}/RESOLVER.md`. If destination is unambiguous (e.g. unbuilt idea $\to$ `${RAINBOW_WIKI_PATH}/ideas/`, teachable mental model $\to$ `${RAINBOW_WIKI_PATH}/concepts/`), write directly to destination.
   - If ambiguous, write to `${RAINBOW_WIKI_PATH}/inbox/slug.md` using the `inbox/README.md` template.
8. **External Articles, Research & Bulk Snapshots**:
   - Extract core concepts into `${RAINBOW_WIKI_PATH}/concepts/` or ideas into `${RAINBOW_WIKI_PATH}/ideas/`.
   - Store large/immutable reference snapshots or bulk exports in `${RAINBOW_WIKI_PATH}/sources/source-name-YYYYMMDD.md`.
9. **Per-Entity Raw Dumps (vCards, API dumps, CSVs)**:
   - Move per-person or per-company raw files into `${RAINBOW_WIKI_PATH}/people/.raw/` or `${RAINBOW_WIKI_PATH}/companies/.raw/` prefixed with `<entity-id>-` (and meeting transcripts into `${RAINBOW_WIKI_PATH}/meetings/.raw/YYYY/<meeting-id>.<ext>`).
   - Trigger `${WORKSPACE_ROOT}/skills/rainbowllmwiki-enrich/SKILL.md` to parse contact metadata into structured dossiers.
10. **Conferences, Summits & Events**:
    - Save event overview, agenda highlights, connections made, and takeaways into `${RAINBOW_WIKI_PATH}/events/YYYY/YYYYMMDD-event-name.md` (year-partitioned; use `../../` for relative links to other domains).
    - Trigger `${WORKSPACE_ROOT}/skills/rainbowllmwiki-enrich/SKILL.md` for speakers, organizers, and contacts met.

---

## 2. Ingest Checklist

- [ ] Check `${RAINBOW_WIKI_PATH}/RESOLVER.md` for the single canonical target directory (using `meetings/YYYY/` and `events/YYYY/` for chronological domains).
- [ ] Run `python3 ${RAINBOW_WIKI_PATH}/.scripts/query.py --lookup "<name-or-contact>"` before creating a new entity to prevent duplicates.
- [ ] Include all 8 mandatory YAML frontmatter fields (`type`, `id`, `title`, `aliases`, `status` from the binding 6-value enum, `tags`, `relations`, `updated_at`).
- [ ] Do NOT duplicate `emails`/`phones` inside `aliases`, and do NOT duplicate domain relation fields (`owner`, `principal`, `digital_animator`, `contacts`, `participants`, `company` slug, `lead_investor`) inside `relations:` — they are extracted automatically into the graph.
- [ ] Follow Two-Layer structure: Compiled Truth above `---`, and `## Timeline` (newest entry prepended at top) below `---`.
- [ ] Trigger reciprocal cross-links on referenced entities when appropriate.
- [ ] Rebuild indexes, graph, and validate:
  ```bash
  python3 ${RAINBOW_WIKI_PATH}/.scripts/index.py
  python3 ${RAINBOW_WIKI_PATH}/.scripts/graph.py
  python3 ${RAINBOW_WIKI_PATH}/.scripts/lint.py
  ```
- [ ] Append an `INGEST` entry to `${RAINBOW_WIKI_PATH}/log.md`:
  `- **YYYYMMDD** | \`INGEST\` | \`<dir>/<slug>.md\` — Concise summary of ingested source.`
