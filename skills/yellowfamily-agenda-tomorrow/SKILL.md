---
name: yellowfamily-agenda-tomorrow
description: "Generates the daily agenda for the YellowFamily, consolidating calendar events and BRAIN TODOs. Use this skill when the user asks for tomorrow's agenda, schedule, or upcoming tasks for the family."
version: 1.4.0
author: Rainbowbreeze
license: MIT
metadata:
  hermes:
    tags: [yellowfamily, agenda, calendar, todo, rainbowskills]
    category: rainbowskills
required_environment_variables:
  - name: YELLOWFAMILY_CALENDAR_ID
    prompt: What is the Calendar ID for the Yellow Family?
    help: Calendar ID for the Yellow Family
    required_for: full functionality
---

# YellowFamily Agenda Generation

Formalized workflow for producing the daily family agenda.

## Dependencies
- Requires a calendar tool, MCP server, or companion calendar skill configured in the harness capable of fetching events for a given calendar ID.
- Requires the `todos-manager` skill to retrieve active TODOs.
- If no calendar access tool is available or `todos-manager` is unavailable, stop and clearly report the missing dependency or access error to the user.

## Trigger
Use this skill when the user explicitly requests to see tomorrow's agenda, schedule, upcoming tasks, or calendar events for the YellowFamily.

## Resources
- **Yellow Family Calendar ID:** `${YELLOWFAMILY_CALENDAR_ID}`

## Workflow
1. **Fetch Calendar Events:**
   - Compute tomorrow's date (`today + 1`) using the **`Europe/Rome` (CET/CEST)** timezone.
   - Use the configured calendar tool, MCP server, or companion calendar skill to fetch all events covering the entire target day (`00:00:00` to `23:59:59` in `Europe/Rome`).
   - **Crucial:** Always query the shared Yellow Family calendar using `${YELLOWFAMILY_CALENDAR_ID}` rather than the account's default/primary calendar.
2. **Read Active TODOs:**
   - Delegate to the `todos-manager` skill to retrieve tasks (`operation_mode: query`).
   - Identify (using `Europe/Rome` dates):
     - **Urgent/Overdue:** Items with `due_date` in the past.
     - **Short-term Upcoming:** Items due today, tomorrow, or within the next 3 days. Ignore TODOs further out to keep the report concise.
3. **Consolidate and Report:**
   - Write the report in **Italian** using an ultra-minimalist format.
   - Omit entirely any section that is empty (e.g., if no calendar events, do not print the `🗓️ Eventi in Calendario` header).
   - For TODOs, strip out extra table data (creation date, source). Show only the action and a brief deadline note (do **not** invent an owner; mention a family member only if explicitly written in the task title/description).
   - Wrap any URL included in calendar events or TODOs in angle brackets (e.g., `<https://example.com>`) to suppress chat link previews.
   - Strictly follow this Italian Markdown template (omitting any empty section):
     ```markdown
     ## 🗓️ Eventi in Calendario
     - **[HH:MM–HH:MM | Tutto il giorno]** — **[Titolo Evento]** *(Luogo, se presente)*

     ## ⚠️ Scadenze Urgenti e Arretrati
     - **[Titolo TODO]** — *Scaduto il DD/MM* (o breve nota)

     ## 📝 Prossime Scadenze (3 giorni)
     - **[Titolo TODO]** — *Scade domani!* (o *Scade il DD/MM*)

     ## 💡 Nota del Maggiordomo
     - [Solo avvisi critici, es. sovrapposizioni di orario; nessun consiglio generico o saluto]
     ```
4. **Skip reasoning**
   - Produce EXCLUSIVELY the formatted agenda report. Do not include any reflections, progress updates, interim summaries, or preambles: the response must begin directly with the first header of the agenda.

## Cron Execution & Empty Agenda
- If **all** sections are empty (no calendar events, no urgent/overdue TODOs, no upcoming 3-day TODOs, and no critical warnings):
  - When running as a scheduled cron job, output exactly `[SILENT]` and nothing else.
  - When invoked interactively by the user, reply concisely in Italian: `Nessun evento o scadenza in programma per domani.`

## Pitfalls
- **Default Calendar:** The account's primary/default calendar is often empty; always query the shared "Yellow family" calendar (`${YELLOWFAMILY_CALENDAR_ID}`).
- **Date Format & Timezone:** Always use `Europe/Rome` offsets (`+01:00` in CET, `+02:00` in CEST — e.g., `YYYY-MM-DDT00:00:00+01:00` to `YYYY-MM-DDT23:59:59+01:00`), never UTC `Z`, so events near midnight do not shift across days.
- **Omit Empty Sections:** Do not write "Nessun appuntamento" or "Nessuna scadenza". Simply skip the section entirely to keep the report short.