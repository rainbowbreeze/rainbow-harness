---
name: rainbowllmwiki-enrich
version: 3.0.0
description: Tiered intelligence enrichment protocol for people, companies, schools, projects, deals, and events in the Rainbow LLM Wiki
author: Rainbowbreeze
metadata:
  hermes:
    category: rainbowskills
    tags: [wiki, llm-wiki, enrichment, intelligence]
required_environment_variables:
  - name: RAINBOW_WIKI_PATH
    prompt: Where are the wiki files stored?
    help: Full path to the dedicated wiki directory (e.g. /path/to/brain/wiki)
    required_for: full functionality
---

# Tiered Entity Enrichment Protocol

Enrich entity pages (`people/`, `companies/`, `schools/`, `projects/`, `deals/`, `events/YYYY/`) in `${RAINBOW_WIKI_PATH}/` to create comprehensive intelligence dossiers rather than shallow directory scrapes.

---

## 1. Enrichment Tiers

Calibrate research depth to the entity's importance:

| Tier | Category | Effort | Target Depth |
|---|---|---|---|
| **Tier 1 (Key)** | Close collaborators, key founders, partners, core schools/projects | Deep | Full profile: Beliefs, What They're Building, Motivations, Communication Style, Contact Info (all emails/phones/locations), Relationships, Open Threads |
| **Tier 2 (Notable)** | Industry figures, portfolio leaders, frequent contacts, active events/deals | Moderate | Core state, beliefs/strategy, current ships, verified emails, phone numbers, handles, location |
| **Tier 3 (Minor)** | Brief mentions, occasional contacts | Light | Role, affiliation, basic connection, verified email(s)/phone(s), one-line executive summary |

---

## 2. The 7-Step Enrichment Procedure

### Step 1: Extract Entities, Slugs & Metadata
- Identify entity type and canonical directory via `${RAINBOW_WIKI_PATH}/RESOLVER.md` (`people/`, `schools/`, `companies/`, `projects/`, `deals/`, `events/YYYY/`).
- Extract domain metadata:
  - **People**: `role`, `company`, all `emails` (work, personal, academic), all `phones` (mobile, office, WhatsApp/Signal with country code), `location` & timezone, `website`, social handles (`@handle`).
  - **Companies**: `stage`, `industry`, `website`, key people, metrics.
  - **Schools**: `city`, `addresses`, `class_levels`, `principal`, `digital_animator`, `contacts`, `patti_digitali_pavesi`, `patti_digitali_subscribed_at`.
  - **Projects / Deals / Events**: `owner`/`repo`, `stage`/`amount`/`lead_investor`, `start_date`/`end_date`/`location`/`url`.
- Generate canonical lowercase kebab-case slug (e.g. `john-doe.md`, `acme-corp.md`, `ic-corso-cavour-pavia.md`).

### Step 2: Check Wiki State & Deduplicate (Fuzzy & Normalized)
- Before creating any page, run the query CLI across name, alternate spellings/accents, every email address, and every phone number:
  ```bash
  python3 ${RAINBOW_WIKI_PATH}/.scripts/query.py --lookup "<name-or-email-or-phone>" --json
  ```
- Phone numbers are automatically normalized (stripping spaces, dashes, and parentheses), so `+1-555-0199` and `+1 (555) 0199` match the same entity. Also check normalized/unaccented name variants and email username variants.
- If a match exists, **UPDATE the existing file** (merging newly discovered emails, phone numbers, aliases, and relations).
- If two separate files already exist for the same entity, stop and run `${WORKSPACE_ROOT}/skills/rainbowllmwiki-dedup-merge/SKILL.md`.
- If no match exists, **CREATE a new file** using the domain's `README.md` template.

### Step 3: Extract Signal & Epistemic Attribution
- Classify subjective or contextual claims into:
  - `observed` (from direct meetings, emails, or messages)
  - `self-described` (from interviews, bios, public writing)
  - `inferred` (synthesized patterns)
- Assign confidence rating (`high`, `medium`, `low`) and explicit source citation per `${RAINBOW_WIKI_PATH}/schema.md`.

### Step 4: Update Compiled Truth (Above `---`)
- Update/rewrite the Executive Summary blockquote (above the first `## ` heading).
- Update YAML frontmatter ensuring all 8 mandatory base fields are valid (`type`, `id`, `title`, `aliases`, `status` from the binding enum `active | draft | in-progress | on-hold | closed | archived`, `tags`, `relations`, `updated_at`):
  - Merge all known email addresses into `emails: ["..."]`.
  - Merge all phone numbers into `phones: ["..."]`.
  - Put alternate names, nicknames, official codes, and `@handles` in `aliases: ["..."]`.
  - **Do NOT duplicate `emails` or `phones` into `aliases`** — `index.py`, `lint.py`, and `query.py` automatically index and validate `emails` and `phones`.
  - **Single Source of Truth for Relations**: Do NOT duplicate targets already declared in domain relation fields (`owner`, `principal`, `digital_animator`, `contacts`, `participants`, `company` slug, `lead_investor`) inside `relations:`; use `relations:` only for additional typed relationships. Markdown body links remain for human reading.
- Update `## State` and domain-specific sections (e.g., `## Contact & Personal Info`, `## What They Believe`, `## What They're Building`, `## Open Threads`, `## See Also`).

### Step 5: Prepend to Timeline (Below `---`)
- **Prepend** a new entry at the **top** of `## Timeline` (reverse chronological — newest first, never rewrite or delete past entries):
  `- **YYYY-MM-DD** | [Source Type: Source Name] — Summary of event/observation.`

### Step 6: Maintain Bidirectional Links
- When adding a link or typed `relations:` entry to another entity (e.g. linking `people/jane-doe.md` to `companies/acme-corp.md`), add the reciprocal link/relation in the related entity's page when appropriate.

### Step 7: Rebuild Index, Graph, Validate & Log
```bash
python3 ${RAINBOW_WIKI_PATH}/.scripts/index.py
python3 ${RAINBOW_WIKI_PATH}/.scripts/graph.py
python3 ${RAINBOW_WIKI_PATH}/.scripts/lint.py
```
- Append a 1-line `ENRICH` record to `${RAINBOW_WIKI_PATH}/log.md`:
  `- **YYYY-MM-DD** | \`ENRICH\` | \`<dir>/<slug>.md\` — Concise summary of enrichment.`
