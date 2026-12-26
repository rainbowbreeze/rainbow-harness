---
name: events-report-pavia
description: "Generates a structured daily report in Italian about upcoming events in Milan and Pavia from curated sources. Use this skill when the user or a cron job asks for the daily Pavia/Milan events digest."
version: 1.2.0
author: Rainbowbreeze
license: MIT
metadata:
  hermes:
    tags: [journalism, news, events, rainbowskills]
    category: rainbowskills
---

# Events Report Pavia Skill

This skill automates the generation of a daily report in Italian covering upcoming events in Milan and Pavia.

## Trigger
Use this skill when the user or a scheduled cron job asks for the daily report of upcoming events in Pavia and Milan.

## Sources

### Events (Pavia & Milan)
- **Source List**: Dynamically resolve `<path-to-skill>` relative to the installed skill directory and read `<path-to-skill>/assets/event-sources.json` for the complete list of event websites.

## Core Execution Workflow

1. **Prerequisite Check - Events Manager**:
   - Before starting any extraction, verify that the `events-manager` skill is available.
   - If the skill is missing or unavailable, immediately stop execution and report that the required skill is missing and event retrieval cannot be performed.

2. **Phase 1: Search and Store New Events**:
   - Compute today's date using the **`Europe/Rome` (CET/CEST)** timezone.
   - Read `<path-to-skill>/assets/event-sources.json` and check each configured source for events occurring in the Province of Pavia and the Metropolitan City of Milan over the next 30 days.
   - **Use Source Metadata**: Whenever an entry in `event-sources.json` defines an `rss` URL or `notes` (for example, MilanoToday's RSS feed with `filter items by link containing '/eventi/'`), prefer the RSS feed and follow its `notes`.
   - **External Source Fallbacks**: If a source URL returns 404, 403/bot-block, timeout, or an unreadable layout, try searching the source's main domain via `web_search` for upcoming events in Pavia/Milan; if it still fails, skip that source without halting the workflow and briefly note the unavailable source at the bottom of the report.
   - Extract: Live URL, Event Name, Precise Location, Start/End Date (`YYYY-MM-DD`), Time, Description, and Additional Info (folding event times and additional info concisely into the `description` field passed to `events-manager`).
   - **MANDATORY**: Call `events-manager` (`operation_mode="add"`, `event_category="social"`, `title`, `start_date`, `end_date`, `description`, `url`, `location`) for *every* discovered event.
   - **Deduplication Handling**: `events-manager` rejects already-stored events (matching slug or URL) with an error and does **not** overwrite them. Treat a duplicate error as expected, do not halt, and include **only** newly accepted additions in Section 1.

3. **Phase 2: Gather Upcoming Agenda**:
   - Query `events-manager` to retrieve **ALL** recorded events scheduled in the next 15 days (`operation_mode="query"`, `event_category="social"`, `start_date` = today in `Europe/Rome`, `end_date` = today + 15 days in `Europe/Rome`).
   - This phase ensures the final report contains a comprehensive look at the upcoming schedule, not just the events discovered today.

4. **Output Structure, Template & Delivery (STRICTLY ITALIAN)**:
   - **Language & Tone**: Strictly Italian, professional and journalistic. **Omit all conversational filler** (no greetings, preambles, or closing prompts) and deliver the report directly as the final response.
   - **Link Previews**: Wrap every URL in angle brackets (`<https://...>`) to suppress chat link previews.
   - **Strict Markdown Template** (omit empty sections; include the `⚠️ Fonti non raggiungibili` line only if one or more sources failed):
     ```markdown
     # 🎭 Eventi Pavia e Milano: [YYYY-MM-DD]

     ## 🆕 Nuovi Eventi Scoperti Oggi
     - **[Titolo Evento]** — [YYYY-MM-DD / dal YYYY-MM-DD al YYYY-MM-DD] — <[URL]>

     ## 📅 Agenda Prossimi 15 Giorni
     - **[Titolo Evento]** — [YYYY-MM-DD / dal YYYY-MM-DD al YYYY-MM-DD] — *[Luogo]*
       - [Descrizione con orari e dettagli principali]
       - **Link:** <[URL]>

     > ⚠️ **Fonti non raggiungibili:** [Nome fonte (motivo)]
     ```

## Pitfalls & Resilience

- **Cron Delivery & Silent Mode**: When running as a cron job, suppress delivery by responding with exactly `[SILENT]` and nothing else if **both** Phase 1 (newly discovered events) and Phase 2 (upcoming 15-day events) return no events.
