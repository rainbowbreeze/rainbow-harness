---
name: yellowfamily-agenda-tomorrow
description: "Generates the daily agenda for the YellowFamily, consolidating calendar events and BRAIN TODOs. Use this skill when the user asks for tomorrow's agenda, schedule, or upcoming tasks for the family."
version: 1.3.0
author: Rainbowbreeze
license: MIT
metadata:
  hermes:
    tags: [yellowfamily, agenda, calendar, todo]
    category: yellowfamily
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
   - Use the configured calendar tool, MCP server, or companion calendar skill to fetch events for the target day.
   - **Crucial:** Always query the shared Yellow Family calendar using `${YELLOWFAMILY_CALENDAR_ID}` rather than the account's default/primary calendar.
2. **Read Active TODOs:** 
   - Delegate to the `todos-manager` skill to retrieve tasks.
   - Invoke `todos-manager` with `operation_mode: query`.
   - Identify:
     - **Urgent/Overdue:** Items with dates in the past.
     - **Short-term Upcoming:** Items due today, tomorrow, or within the next 3 days. Ignore TODOs further out to keep the report concise.
3. **Consolidate and Report:**
   - Write the report in **Italian** using an ultra-minimalist format.
   - Omit entirely any section that is empty (e.g., if no calendar events, do not print the "🗓️ Eventi in Calendario" header).
   - For TODOs, strip out extra table data (creation date, source). Only show the essentials: Action, Owner, and a brief deadline note (e.g., "🚗 **Rinnovare assicurazione auto** (*Mamma* - Scade domani!)").
   - Use the following sections *only if they have content*:
     - `🗓️ Eventi in Calendario`
     - `⚠️ Scadenze Urgenti e Arretrati`
     - `📝 Prossime Scadenze (3 giorni)`
     - `💡 Nota del Maggiordomo` (Include ONLY if there are critical warnings, like scheduling conflicts. Do not add general tips, greetings, or fluff).
4. **Skip reasoning**
   - Produce EXCLUSIVELY the formatted agenda report. Do not include any reflections, progress updates, interim summaries, or preambles: the response must begin directly with the first header of the agenda.

## Pitfalls
- **Default Calendar:** The account's primary/default calendar is often empty; always query the shared "Yellow family" calendar (`${YELLOWFAMILY_CALENDAR_ID}`).
- **Date Format:** Ensure start/end timestamps passed to the configured calendar tool match its expected format (e.g., ISO 8601 `YYYY-MM-DDT00:00:00Z`) and cover the entire target day.
- **Omit Empty Sections:** Do not write "Nessun appuntamento" or "Nessuna scadenza". Simply skip the section entirely to keep the report short.