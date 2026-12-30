# Skills Repository

This repository contains a collection of the skills I created and my agents use, organized with one skill per subfolder. 

## Common Principles

Across all skills in this repository, the following design principles and conventions apply:
- **Centralized Knowledge Base (`BRAIN`)**: All skills that need to memorize or retrieve information rely on a common `BRAIN` folder. Inside this folder, information is organized into dedicated subfolders for each specific skill's domain.
- **Metadata Compatibility**: The `SKILL.md` frontmatter for every skill must be compatible with both the **AgentSkills.io** standard and the **Hermes Agent** specific format metadata.
- **Consistent Design**: The `AGENTS.md` file in this root folder enforces common design principles and conventions to ensure all skills are built and behave in a unified, consistent way.


## Available Skills

* **[aphorism-tracker](./aphorism-tracker/)**: Use to save text/image quotes or aphorisms to the BRAIN.
* **[collect-links](./collect-links/)**: Use this skill when the user provides one or more web links/URLs to store, save, bookmark, or summarize, or asks to save a link to the BRAIN links repository.
* **[daily-cogito](./daily-cogito/)**: Use this skill when the user wants to extract wisdom or add a new thought (from a text snippet or a YouTube video) to their archive, or retrieve a random saved thought.
* **[events-manager](./events-manager/)**: Manage a categorized local database of events (add, remove, query, and archive) across concerts, sports, cultural, and social events.
* **[events-report-pavia](./events-report-pavia/)**: Generates a structured daily report in Italian about upcoming events in Milan and Pavia using specific sources.
* **[food-habit-tracker](./food-habit-tracker/)**: Use when the user shares a food photo, describes a meal in text or voice, or asks for a weekly food summary. Identifies dishes and ingredients and logs them in Italian to weekly files under `${BRAIN_FOODTRACKER_PATH}`.
* **[gas-process-updates](./gas-process-updates/)**: Processes new GAS updates from GAS' mailing list, updates the BRAIN knowledge base, and generates a summary and daily bulletin.
* **[gas-send-daily-updates](./gas-send-daily-updates/)**: Reads today's daily bulletin from the BRAIN and emails it to the GAS members.
* **[healthdossier-ingest](./healthdossier-ingest/)**: Dedicated ingestion and maintenance skill for the `healthdossier` domain: manages multi-person family health dossiers.
* **[healthdossier-status](./healthdossier-status/)**: Read-only query and synthesis skill for the `healthdossier` domain: inspects a patient's clinical state, therapies, pending follow-ups, diary history, report summaries, pre-visit briefs, and family overview.
* **[manage-projects](./manage-projects/)**: Use this skill when the user asks to list active projects, create a new project, archive an existing project, append ideas, tasks, or updates to a project, or ingest a meeting transcription of a project to extract discussion summaries, attendees, key facts, decisions, and action items.
* **[manga-survive-as-barbarian](./manga-survive-as-barbarian/)**: Check ToonGod for newly released chapters of *Surviving The Game as a Barbarian* and download them into `${BRAIN_MANGA_PATH}` with state tracking and optional zero-token Hermes cron scheduling.
* **[news-report-pavia](./news-report-pavia/)**: Generates a structured daily report in Italian about Pavia city and its province using specific sources.
* **[newsletter-triage](./newsletter-triage/)**: Reads unread newsletter emails from the configured email inbox, extracts key takeaways for each discussed topic, and generates a concise triage summary with title, arrival date, and author/sender so the user can quickly decide what to read in full.
* **[octopus-energy-rate-check](./octopus-energy-rate-check/)**: Fetches the latest Octopus Energy Italy fixed electricity tariff and compares it against the user's reference contract rate stored in memory.
* **[personal-journal](./personal-journal/)**: Use when processing, correcting, and formatting entries for the user's personal journal from either plain text messages or voice notes (including Hermes STT transcriptions), especially when triggered by phrases like 'Aggiungi al mio diario', 'Segna nel diario', 'Nota per il diario', 'Add to my journal', or 'Add to my diary'. Handles optional STT transcription errors, structures monthly log entries, and maintains durable facts.
* **[personalfinance-ingest](./personalfinance-ingest/)**: Ingestion and LLM Wiki maintenance skill for the `personalfinance` domain: cleans ads from raw transcripts into `transcripts/`, updates the RAG index via the `kb-personalfinance` MCP server, and builds/lints the Personal Finance LLM Wiki (`episodes/`, `sources/`, `concepts/`, `comparisons/`).
* **[personalfinance-kb](./personalfinance-kb/)**: Read-only personal finance podcast Q&A skill backed by the `kb-personalfinance` MCP server and LLM Wiki, enforcing two-lane retrieval and a strict two-level epistemic boundary.
* **[shopping-list](./shopping-list/)**: Use this skill when the user asks to add items to the shopping list, says something ran out, registers or saves habitual products into the catalog without adding them to the list, checks what needs to be bought, browses or updates recurring product preferences (brand, package size/format, store, estimated price, or multiple online URLs), filters by store, or closes a completed shopping trip.
* **[todos-manager](./todos-manager/)**: Manage a local to-do list (add, remove, update, and query tasks) stored in the BRAIN repository.
* **[yellowfamily-agenda-tomorrow](./yellowfamily-agenda-tomorrow/)**: Generates the daily agenda in Italian for the YellowFamily, consolidating calendar events and BRAIN TODOs.
* **[yellowfamily-inbox-triage](./yellowfamily-inbox-triage/)**: Scans YellowFamily emails to distinguish between appointments (calendar events) and tasks (TODOs) and cleans up expired tasks.
* **[youtube-creators-summary](./youtube-creators-summary/)**: Use this skill when the user asks to generate a daily intelligence report of new YouTube videos from a specific list of technical and financial creators.

## Installation

To install these skills in Hermes Agent

Install the rainbowskills skills repo:
```bash
hermes skills tap add rainbowbreeze/rainbow-harness
```

Install the specific skill:
```bash
hermes skills install --category rainbowskills rainbowbreeze/rainbow-harness/healthdossier-ingest
```

Update all the skills if the version of the locally installed skill is lower than the version of the skill in this repo:
```bash
hermes skills update
```