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
* **[events-manager](./events-manager/)**: Add, remove and query a list of events across different categories, like concerts, sports, social events, etc.
* **[events-report-pavia](./events-report-pavia/)**: Generates a structured daily report in Italian about upcoming events in Milan and Pavia using specific sources.
* **[food-habit-tracker](./food-habit-tracker/)**: Use when the user shares a food photo, describes a meal in text or voice, or asks for a weekly food summary. Identifies dishes and ingredients and logs them in Italian to weekly files under `${BRAIN_FOODTRACKER_PATH}`.
* **[gas-agentmail](./gas-agentmail/)**: Email management for the GAStronauti GAS via AgentMail. Allows reading, sending, and deleting emails from the gastronauti@agentmail.to inbox.
* **[gas-process-updates](./gas-process-updates/)**: Processes new GAS updates from emails, updates the BRAIN, deletes processed emails, and sends a summary on Discord.
* **[health-records](./health-records/)**: Management of the health record for family members: clinical picture, medical history, reports, medication reconciliation, and follow-ups.
* **[manage-projects](./manage-projects/)**: Use this skill when the user asks to list active projects, create a new project, archive an existing project, append ideas, tasks, or updates to a project, or ingest a meeting transcription of a project to extract discussion summaries, attendees, key facts, decisions, and action items.
* **[news-report-pavia](./news-report-pavia/)**: Generates a structured daily report in Italian about Pavia city and its province using specific sources.
* **[newsletter-triage](./newsletter-triage/)**: Reads unread newsletter emails from AgentMail, extracts key takeaways for each discussed topic, and generates a concise triage summary with title, arrival date, and author/sender so the user can quickly decide what to read in full.
* **[personal-journal](./personal-journal/)**: Use when processing, correcting, and formatting entries for the user's personal journal from either plain text messages or voice notes (including Hermes STT transcriptions), especially when triggered by phrases like 'Aggiungi al mio diario', 'Segna nel diario', 'Nota per il diario', 'Add to my journal', or 'Add to my diary'. Handles optional STT transcription errors, structures monthly log entries, and maintains durable facts.
* **[shopping-list](./shopping-list/)**: Use this skill when the user asks to add items to the shopping list, says something ran out, registers or saves habitual products into the catalog without adding them to the list, checks what needs to be bought, browses or updates recurring product preferences (brand, package size/format, store, estimated price, or multiple online URLs), filters by store, or closes a completed shopping trip.
* **[youtube-creators-summary](./youtube-creators-summary/)**: Use this skill when the user asks to generate a daily intelligence report of new YouTube videos from a specific list of technical and financial creators.

## Installation

To install these skills in Hermes Agent

Install the rainbowskills skills repo:
```bash
hermes skills tap add rainbowbreeze/rainbow-harness
```

Install the specific skill:
```bash
hermes skills install --category rainbowskills rainbowbreeze/rainbow-harness/health-records
```

Update all the skills if the version of the locally installed skill is lower than the version of the skill in this repo:
```bash
hermes skills update
```