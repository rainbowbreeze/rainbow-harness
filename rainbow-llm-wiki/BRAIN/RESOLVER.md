# RESOLVER.md — Master Decision Tree

> **CRITICAL AGENT INSTRUCTION:**
> You **MUST** read this file before creating, moving, or refiling any page in the knowledge base.
> Knowledge bases rot when the same entity or concept lives in multiple places.
> This decision tree guarantees that every piece of knowledge lands in exactly **one primary directory**.

---

## The Master Filing Decision Tree

Follow this numbered decision tree in order from top to bottom. File in the **first** matching category:

```mermaid
graph TD
    Start([Incoming Information / Entity]) --> Q1{Is it an individual person?}
    Q1 -- Yes --> People[people/]
    Q1 -- No --> Q2{Is it an educational institution or school complex?}
    Q2 -- Yes --> Schools[schools/]
    Q2 -- No --> Q3{Is it a non-educational company, fund, startup, or organization?}
    Q3 -- Yes --> Companies[companies/]
    Q3 -- No --> Q4{Is it a financial deal, term sheet, or transaction?}
    Q4 -- Yes --> Deals[deals/]
    Q4 -- No --> Q5{Is it a conference, summit, hackathon, or meetup?}
    Q5 -- Yes --> Events[events/]
    Q5 -- No --> Q6{Is it a 1:1, team sync, call, or meeting transcript?}
    Q6 -- Yes --> Meetings[meetings/]
    Q6 -- No --> Q7{Is someone actively building or executing it?}
    Q7 -- Yes --> Projects[projects/]
    Q7 -- No --> Q8{Could you build it, but nobody is working on it yet?}
    Q8 -- Yes --> Ideas[ideas/]
    Q8 -- No --> Q9{Could you teach it as a mental model or framework?}
    Q9 -- Yes --> Concepts[concepts/]
    Q9 -- No --> Q10{Is it long-form prose, essay, or philosophical draft?}
    Q10 -- Yes --> Writing[writing/]
    Q10 -- No --> Q11{Is it bulk raw data, export, or reference snapshot?}
    Q11 -- Yes --> Sources[sources/]
    Q11 -- No --> Q12{Is it dead, superseded, or obsolete?}
    Q12 -- Yes --> Archive[archive/]
    Q12 -- No --> Inbox[inbox/]
```

### Detailed Decision Steps

1. **Is it an individual human being?**
   --> `people/` (Slug: `first-last.md`)
   *Check `aliases.json` or run `python3 ${RAINBOW_WIKI_PATH}/.scripts/query.py --lookup "<name>"` before creating.*

2. **Is it an educational institution, university, or school complex?**
   --> `schools/` (Slug: `school-name-city.md`)
   *Evaluated before `companies/` so educational institutions are never misrouted into corporate organizations.*

3. **Is it a non-educational organization, company, startup, VC fund, or brand?**
   --> `companies/` (Slug: `company-name.md`)

4. **Is it a specific financial transaction, term sheet, investment, or acquisition?**
   --> `deals/` (Slug: `entity-round-year.md` or `company-partner-deal.md`)

5. **Is it an industry conference, developer summit, hackathon, demo day, workshop, or meetup?**
   --> `events/YYYY/` (Path: `events/YYYY/YYYYMMDD-event-name.md`; archive ingested posters/flyers/images in `events/.raw/YYYY/<event-id>[-<descriptor>].<ext>` and link via `../.raw/YYYY/...`; use `../../` for cross-domain relative links)

6. **Is it a record, summary, action items, or transcript of a specific meeting/call?**
   --> `meetings/YYYY/` (Path: `meetings/YYYY/YYYYMMDD-topic-or-participants.md`; move raw transcript file to `meetings/.raw/YYYY/YYYYMMDD-topic-or-participants.<ext>` and link via `../.raw/YYYY/...`; use `../../` for cross-domain relative links)

7. **Is it an active initiative with a repository, specification, assigned owner, or active build?**
   --> `projects/` (Slug: `project-name.md`)

8. **Is it a raw possibility or product feature that could be built, but has no active work?**
   --> `ideas/` (Slug: `idea-name.md`)

9. **Is it a reusable mental model, design pattern, framework, or concept you could teach?**
   --> `concepts/` (Slug: `concept-name.md`)

10. **Is it developed prose, essay, article, or narrative writing?**
    --> `writing/` (Slug: `title-or-topic.md`)

11. **Is it a bulk export, large dataset snapshot, or immutable external archive?**
    --> `sources/` (Slug: `source-name-YYYYMMDD.md`)

12. **Is it a retired, dead, or superseded note preserved solely for history?**
    --> `archive/`

13. **Ambiguous / Unclassified / Quick Capture?**
    --> `inbox/` (Temporary staging. Flagged for categorization during linting).

---

## Disambiguation Rules (Breaking Ties)

When an entity or idea sits on the boundary between two directories:

- **School vs. Company / Organization:**
  - An educational institution or school complex offering academic classes (`elementary`, `middle`, etc.) with specialized roles (`principal`, `digital_animator`) --> `schools/`
  - A non-educational commercial company, VC fund, SaaS org, or private corporation --> `companies/`
- **Event vs. Meeting:**
  - A multi-person public or industry gathering, summit, hackathon, or conference with dates, venue/URL, speakers, and broader themes --> `events/`
  - A focused 1:1, internal team sync, board meeting, or customer interview call with specific attendees, transcripts, and immediate action items --> `meetings/`
- **Event vs. Project:**
  - The gathering/conference/launch event itself --> `events/`
  - The ongoing codebase, product spec, or software being built and showcased --> `projects/`
  - *Rule:* File under `events/` and cross-link to the relevant `projects/` entity.
- **Concept vs. Idea:**
  - Could you *teach* it as a mental model or universal framework? --> `concepts/`
  - Could you *build* or implement it as a software feature/product? --> `ideas/`
- **Idea vs. Project:**
  - Is anyone actively writing code, assigning tasks, or executing? --> `projects/`
  - Is it purely hypothetical or awaiting prioritization? --> `ideas/`
  - *Graduation moment:* When work starts on an idea, move the file from `ideas/` to `projects/`, update `type: project` and `status: in-progress`, rewrite inbound frontmatter references (`relations[].target` and domain relation fields via `python3 ${RAINBOW_WIKI_PATH}/.scripts/query.py --backlinks`) and Markdown body links (via grep, including `../../` inside `meetings/YYYY/` and `events/YYYY/`), rebuild indexes/graph, and log a `GRADUATE` entry in `log.md`. Entities are never deleted.
- **Concept vs. Writing:**
  - A concept page is concise, structured compiled truth ($\sim$200–500 words). --> `concepts/`
  - A writing page is long-form prose, narrative, or developed argumentation. --> `writing/`
- **Person vs. Company / School:**
  - Focuses on the human, their career arc, beliefs, and interactions. --> `people/`
  - Focuses on the organization, metrics, market position, or campus. --> `companies/` or `schools/`
  - *Rule:* Create both pages and cross-link them with typed relationships.
- **Meeting vs. Project / Person:**
  - A meeting file captures the chronological event, raw transcript, and specific action items. --> `meetings/`
  - Action items and insights from meetings must be extracted to enrich the relevant `people/`, `companies/`, `schools/`, or `projects/` pages.
- **Sources vs. `.raw/` sidecars:**
  - Data specific to a single person or company (API payload, LinkedIn scrape) --> `people/.raw/slug-YYYYMMDD.json` or `companies/.raw/slug-YYYYMMDD.json`
  - Meeting transcripts / raw call recordings notes --> move original file to `meetings/.raw/YYYY/YYYYMMDD-title.<ext>` and link from `meetings/YYYY/YYYYMMDD-title.md`
  - Ingested images, posters, flyers, and screenshots --> archive in the primary entity's `.raw/` folder using the compact `YYYYMMDD` date and entity-slug prefix:
    - Chronological domains (`events/`, `meetings/`) --> `<domain>/.raw/YYYY/<entity-id>[-<descriptor>].<ext>` (linked via `../.raw/YYYY/...`)
    - Non-chronological domains (`people/`, `schools/`, `companies/`, `projects/`, `deals/`, etc.) --> `<domain>/.raw/<entity-id>-YYYYMMDD[-<descriptor>].<ext>` (linked via `.raw/...`)
  - Multi-entity bulk datasets, chat exports, or book PDFs --> `sources/`

---

## MECE Directory Map

| Directory | Resolver Summary | Primary Entity | Slug Convention |
|---|---|---|---|
| [`people/`](people/README.md) | Individual human beings | Person | `first-last.md` |
| [`schools/`](schools/README.md) | Educational institutions, school complexes | School | `school-name-city.md` |
| [`companies/`](companies/README.md) | Non-educational organizations, startups, VC funds | Company / Org | `company-name.md` |
| [`deals/`](deals/README.md) | Financial rounds, investments, term sheets | Deal | `company-round-year.md` |
| [`events/`](events/README.md) | Conferences, summits, hackathons, demo days, meetups | Event | `YYYY/YYYYMMDD-event-name.md` (raw in `.raw/YYYY/`) |
| [`meetings/`](meetings/README.md) | Records, transcripts, and action items of calls | Meeting | `YYYY/YYYYMMDD-title.md` (raw in `.raw/YYYY/`) |
| [`projects/`](projects/README.md) | Active builds with specs, repos, or owners | Project | `project-name.md` |
| [`ideas/`](ideas/README.md) | Possibilities not yet in development | Idea | `idea-name.md` |
| [`concepts/`](concepts/README.md) | Frameworks, mental models, reusable patterns | Concept | `concept-name.md` |
| [`writing/`](writing/README.md) | Essays, articles, drafts, philosophy | Writing | `title-or-topic.md` |
| [`sources/`](sources/README.md) | Bulk raw inputs, snapshots, reference data | Source Data | `source-name-YYYYMMDD.md` |
| [`inbox/`](inbox/README.md) | Unsorted quick captures (temporary) | Staging Note | `slug.md` |
| [`archive/`](archive/README.md) | Retired or superseded files | Obsolete Record | `original-slug.md` |
