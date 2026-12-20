# schema.md — Knowledge Base Schema & Conventions

> **Edition:** Pure Local Markdown Edition (canonical framework version tracked in `version.json` / `${RAINBOW_WIKI_PATH}/.version`).
> This specification defines the structural conventions, frontmatter schemas, two-layer page architecture, event log format, and epistemic discipline for all knowledge files in the wiki.

---

## 1. The Two-Layer Page Architecture

Every entity page in this knowledge base is split into two distinct structural layers by a horizontal rule (`---`), with a `## Timeline` section always present below `---`:

```markdown
---
[YAML Frontmatter]
---

# Page Title

> Executive summary: 1-2 sentence core distillation.

## State
[Structured key-value fields and current status]

## [Domain-Specific Sections]
[Compiled Truth & Synthesis]

## Open Threads
- Active items, follow-ups, pending questions

## See Also
- [Related Entity](../category/slug.md)

---

## Timeline
- **YYYYMMDD** | [Source Type: Source Name] — Dated, immutable evidence log.
```

### Above the Line: Compiled Truth (Synthesis)
- **Mutable & Pre-computed**: Updated and rewritten whenever new information arrives.
- **Executive Summary**: The first blockquote above the first `## ` heading must provide immediate context so anyone reading the top 5 lines understands the current state of play.
- **State & Beliefs**: Contains high-signal structured assessments and current operational status.
- **Open Threads**: Active items currently requiring action. When resolved, they are removed from here and recorded in `## Timeline` below.

### Below the Line: Timeline (Evidence Log)
- **Immutable**: Never delete or rewrite past timeline entries.
- **Reverse Chronological (Prepend at Top)**: Always **prepend** new entries at the very top of `## Timeline` so the newest entry appears first.
- **Mandatory Across All Domains**: Every entity page (including `meetings/`, `writing/`, `sources/`, `inbox/`, and `archive/`) MUST contain a `## Timeline` heading below `---`. Domains with raw attachments — such as `meetings/` transcripts (`meetings/.raw/YYYY/<meeting-id>.<ext>`) or ingested images/posters/flyers (`events/.raw/YYYY/<event-id>[-<descriptor>].<ext>` for chronological domains, or `<domain>/.raw/<entity-id>-YYYYMMDD[-<descriptor>].<ext>` for non-chronological domains) — link them in a separate heading below `## Timeline` (e.g. `## Full Transcript / Raw Notes` or `## Attachments / Raw Sources`).
- **Format**: `- **YYYYMMDD** | [Source Type: Source Description] — Clear description of what happened or what was observed.`

---

## 2. Universal Base Frontmatter Schema (MANDATORY)

Every entity file in this knowledge base—whether a built-in standard domain or a newly created custom domain—**MUST** include **all 8 core fields** below. All 8 fields are strictly enforced as errors by `lint.py`:

```yaml
---
type: "<domain_singular>"   # e.g., person, company, school, project, concept, idea, meeting, event, deal, writing, source
id: "<canonical-slug>"      # matches filename without .md (lowercase, kebab-case)
title: "<Human Readable Title>"
aliases: ["<Variant 1>", "<Variant 2>"] # array of alternate names, nicknames, abbreviations, or handles (use [] if none)
status: active              # BINDING ENUM: active | draft | in-progress | on-hold | closed | archived
tags: ["tag1", "tag2"]      # categorization tags (use [] if none)
relations:                  # typed links to other entities (use [] if none)
  - target: "<directory>/<target-slug>"
    type: "<relationship-type>" # e.g., founder, collaborator, investor, parent-project, depends-on
updated_at: "YYYYMMDD"    # valid ISO calendar date of last modification
---
```

> [!IMPORTANT]
> **Binding `status` Enum:** The `status` field is strictly restricted to the 6 values:
> `active` | `draft` | `in-progress` | `on-hold` | `closed` | `archived`.
> No other status values are permitted in any domain; `lint.py` fails on any out-of-enum value.

### Domain-Specific Fields & Single Source of Truth for Relations
The knowledge graph (`graph.py`, `stats.py`, `query.py`) uses **frontmatter as the Single Source of Truth**:
- **Auto-extracted Domain Relation Fields**: `owner`, `principal`, `digital_animator`, `contacts`, `participants`, `company` (when formatted as a `<dir>/<slug>` path), and `lead_investor` are automatically extracted as typed edges and validated by `lint.py`. **Do NOT duplicate these targets inside `relations:`**.
- **`relations:` Array**: Use `relations:` strictly for additional typed relationships not covered by a dedicated domain field (e.g., `founder`, `sponsor`, `keynote-speaker`, `manifesto-subscriber`, `review-target`).
- **Markdown Body Links**: Links inside the Markdown body (e.g., `[Ada Lovelace](../people/ada-lovelace.md)`) are for human readability and navigation only (validated against broken paths by `lint.py`, not double-counted as graph edges).

Domain-specific fields are additive extensions on top of the Universal Base Schema:
- **Person**: `role`, `company`, `emails`, `phones`, `location`, `website`
- **Company**: `stage`, `industry`, `website`
- **School**: `city`, `addresses`, `class_levels`, `principal`, `digital_animator`, `contacts`, `patti_digitali_pavesi`, `patti_digitali_subscribed_at`
- **Project**: `owner`, `repo`
- **Meeting**: `date`, `participants`
- **Event**: `start_date`, `end_date`, `location`, `url`
- **Deal**: `company`, `stage`, `amount`, `lead_investor`
- **Concept**: `domain`
- **Idea**: `target_domain`
- **Source**: `source_type`, `acquired_at`, `origin_url`
- **Custom Domains** (e.g. `hiring`, `personal`, `household`): define domain-specific keys in addition to the 8 mandatory base fields.

---

## 3. Epistemic Discipline Rules

Contextual assertions and personality assessments are high-value but prone to hallucination or drift. Adhere strictly to these rules:

1. **Explicit Source Citation**: Every subjective claim must cite where it was learned.
2. **Three Source Types**:
   - `observed`: Directly witnessed by you or the user (e.g., in a meeting, email, or direct dialogue).
   - `self-described`: Stated by the subject themselves (e.g., in an interview, bio, podcast, or tweet).
   - `inferred`: Deductions or patterns analyzed across multiple data points.
3. **Confidence Scoring**:
   - `high`: 5+ direct interactions, corroborated by multiple primary sources, or direct user correction.
   - `medium`: 2–4 interactions or single reliable primary source.
   - `low`: 1 brief mention, second-hand report, or speculative inference.
4. **Primacy of User Corrections**: Direct user corrections override any inference immediately without requiring corroboration (follow `rainbowllmwiki-correct`).

Example format:
```markdown
## What They Believe
- Believes distributed teams outperform centralized offices — observed: [Team Sync, 20260312], confidence: high
- Skeptical of closed LLM API lock-in — self-described: [Blog Post, 20260115], confidence: high
- Likely seeking Series B lead investor in Q3 — inferred: [Hiring freeze + runway signals], confidence: medium
```

---

## 4. Canonical Slugs, Aliases & Strict Lookup Uniqueness

1. **Canonical Slugs (`id`)**:
   - Must be lowercase kebab-case (`/^[a-z0-9]+(?:-[a-z0-9]+)*$/`) and exactly match the filename without `.md`.
   - People: `first-last.md` (e.g., `ada-lovelace.md`, `alan-turing.md`)
   - Companies: `company-name.md` (e.g., `acme-corp.md`, `openai.md`)
   - Collision resolution: If two entities share a name, disambiguate with domain or company: `john-smith-acme.md`, `john-smith-venture.md`.
2. **Aliases vs. Contact Fields (Single Source of Truth)**:
   - List alternate names, nicknames, abbreviations, official codes, and social handles (`@handle`) in `aliases`.
   - **Do NOT duplicate `emails` or `phones` into `aliases`.** Both `index.py` and `lint.py` automatically index and validate uniqueness across `id`, `title`, `aliases`, `emails`, and normalized `phones`.
   - Every lookup identifier (`id`, `title`, `aliases`, `emails`, normalized `phones`) MUST be globally unique across all active entities; collisions fail `lint.py`.
   - Before creating any new entity, run `python3 ${RAINBOW_WIKI_PATH}/.scripts/query.py --lookup "<name-or-contact>"` to prevent duplicates.

---

## 5. Entity YAML Frontmatter Schemas

### Person (`people/first-last.md`)
```yaml
---
type: person
id: ada-lovelace
title: Ada Lovelace
aliases: ["Augusta Ada King", "Countess of Lovelace", "@adalovelace"]
status: active
tags: [computing, algorithm-design, pioneer]
relations:
  - target: "companies/analytical-engine-corp"
    type: "collaborator"
role: Mathematician & Computing Pioneer
company: Analytical Engine Corp
emails: ["ada@example.com", "ada.lovelace@analytical.org"]
phones: ["+44 20 7946 0991"]
location: "London, UK"
website: "https://example.com/ada"
updated_at: "20260813"
---
```

### Company (`companies/company-name.md`)
```yaml
---
type: company
id: acme-corp
title: Acme Corporation
aliases: ["Acme Inc", "Acme Labs", "acme.com"]
status: active
tags: [devtools, infrastructure]
relations:
  - target: "people/jane-doe"
    type: "founder"
stage: Series A
industry: Developer Tools
website: "https://acme.example.com"
updated_at: "20260813"
---
```

### School (`schools/school-name-city.md`)
```yaml
---
type: school
id: ic-corso-cavour-pavia
title: Istituto Comprensivo Corso Cavour
aliases: ["IC Cavour", "Scuola Media Cavour", "PVIC82600E"]
status: active
tags: [school, pavia, elementary, middle-school]
city: "Pavia"
addresses:
  - "Via Corso Cavour 25, Pavia"
  - "Piazza Leonardo da Vinci 1, Pavia"
class_levels:
  - infant
  - elementary
  - middle
principal: "people/mario-rossi"
digital_animator: "people/anna-bianchi"
contacts:
  - "people/claudio-verdi"
patti_digitali_pavesi: true
patti_digitali_subscribed_at: "20241015"
relations:
  - target: "concepts/patti-digitali-pavesi"
    type: "manifesto-subscriber"
updated_at: "20260815"
---
```

### Project (`projects/project-name.md`)
```yaml
---
type: project
id: knowledge-engine
title: Knowledge Engine
aliases: ["kb-engine"]
status: in-progress
tags: [knowledge-base, markdown, ai]
relations: []
owner: "people/first-last"
repo: "https://github.com/org/repo"
updated_at: "20260813"
---
```

### Concept (`concepts/concept-name.md`)
```yaml
---
type: concept
id: mece-principle
title: MECE Principle
aliases: ["Mutually Exclusive Collectively Exhaustive", "MECE"]
status: active
tags: [mental-model, taxonomy, structuring]
relations: []
domain: Knowledge Architecture
updated_at: "20260813"
---
```

### Idea (`ideas/idea-name.md`)
```yaml
---
type: idea
id: automated-backlink-linter
title: Automated Backlink Linter
aliases: []
status: draft
tags: [linter, graph, markdown]
relations: []
target_domain: Developer Tools
updated_at: "20260813"
---
```

### Meeting (`meetings/YYYY/YYYYMMDD-title.md`)
```yaml
---
type: meeting
id: 20260813-architecture-review
title: Knowledge Base Architecture Review
aliases: []
status: closed
tags: [architecture, review]
relations:
  - target: "projects/knowledge-engine"
    type: "review-target"
date: "20260813"
participants:
  - "people/first-last"
updated_at: "20260813"
---
```

### Event (`events/YYYY/YYYYMMDD-event-name.md`)
```yaml
---
type: event
id: 20261012-ai-developer-summit
title: AI Developer Summit 2026
aliases: ["AI Dev Summit", "#AIDev2026"]
status: active
tags: [conference, ai, devtools]
relations:
  - target: "companies/organizer-slug"
    type: "organizer"
  - target: "people/speaker-slug"
    type: "speaker"
start_date: "20261012"
end_date: "20261014"
location: "San Francisco, CA"
url: "https://example.com/event"
updated_at: "20260814"
---
```

### Deal (`deals/company-round-year.md`)
```yaml
---
type: deal
id: acme-series-a-2026
title: Acme Corp Series A
aliases: []
status: closed
tags: [venture-capital, series-a]
relations: []
company: "companies/acme-corp"
stage: Series A
amount: "$15M"
lead_investor: "people/investor-name"
updated_at: "20260813"
---
```

### Writing (`writing/title-or-topic.md`)
```yaml
---
type: writing
id: zero-database-knowledge-systems
title: Zero-Database Knowledge Systems for AI Agents
aliases: []
status: draft
tags: [essays, architecture, ai-memory]
relations: []
updated_at: "20260813"
---
```

### Source (`sources/source-name-YYYYMMDD.md`)
```yaml
---
type: source
id: industry-report-20260813
title: Industry Report 2026
aliases: []
status: active
tags: [source, reference]
relations: []
source_type: pdf-extract
acquired_at: "20260813"
origin_url: "https://example.com/report"
updated_at: "20260813"
---
```

---

## 6. Event Log Format (`log.md`)

`${RAINBOW_WIKI_PATH}/log.md` is an **append-only chronological** audit trail of wiki operations (newest entries appended at the bottom). Every entry MUST follow this exact single-line format:

```markdown
- **YYYYMMDD** | `EVENT_TYPE` | `<target-rel-path-or-.>` — Concise 1-line summary.
```

Canonical `EVENT_TYPE` values:
- `SYSTEM_INIT` — Initial wiki setup
- `SYSTEM_UPGRADE` — Framework upgrade
- `MIGRATE` — Versioned schema/data migration applied across wiki files
- `INGEST` — New source, meeting, event, or note captured
- `ENRICH` — Entity dossier updated with new intelligence
- `CORRECT` — Direct user fact correction applied
- `MERGE` — Duplicate entity merged into survivor
- `GRADUATE` — Entity promoted across domains (e.g., `ideas/` $\to$ `projects/`)
- `MAINTAIN` — Health audit, inbox triage, or cleanup completed

Example:
```markdown
- **20260815** | `ENRICH` | `people/ada-lovelace.md` — Added contact details and updated beliefs from meeting notes.
- **20260816** | `MERGE` | `people/ada-lovelace.md` — Merged duplicate `people/a-lovelace.md` into `people/ada-lovelace.md`.
```

---

## 7. Creating Custom Domains & User Customizations (`.custom/`)

All user-specific framework customizations belong in `${RAINBOW_WIKI_PATH}/.custom/` (created empty on installation and **never overwritten** by framework upgrades). Never edit files inside `${RAINBOW_WIKI_PATH}/.scripts/`.

When creating a new custom entity directory (e.g., `${RAINBOW_WIKI_PATH}/hiring/` or `${RAINBOW_WIKI_PATH}/personal/`):
1. Create directory `${RAINBOW_WIKI_PATH}/<domain>/`.
2. Create `${RAINBOW_WIKI_PATH}/<domain>/README.md` defining:
   - Section 1: **What Goes Here**
   - Section 2: **What Does NOT Go Here**
   - Section 3: **Page Template** using all 8 mandatory Universal Base Frontmatter fields, the binding `status` enum, and `---` + `## Timeline`.
3. All scripts in `${RAINBOW_WIKI_PATH}/.scripts/` automatically discover non-hidden custom domain directories via `lib.py`. To customize their display titles or ordering without losing changes on upgrade, create `${RAINBOW_WIKI_PATH}/.custom/domains.json`:
   ```json
   {
     "domains": [
       { "dir": "hiring", "title": "Hiring (`hiring/`)" },
       { "dir": "personal", "title": "Personal (`personal/`)" }
     ]
   }
   ```
