---
name: yellowfamily-inbox-triage
description: "Scans YellowFamily emails to distinguish between appointments (calendar events) and tasks (TODOs). Trigger this skill when the user asks to triage, check, or process the family emails or inbox."
version: 1.4.0
author: Rainbowbreeze
license: MIT
metadata:
  hermes:
    tags: [yellowfamily, email, reminders, calendar, archiving, autonomous, automation, rainbowskills]
    category: rainbowskills
required_environment_variables:
  - name: YELLOWFAMILY_CALENDAR_ID
    prompt: What is the Calendar ID for the Yellow Family?
    help: Calendar ID for the Yellow Family
    required_for: full functionality
---

# YellowFamily Inbox Triage

This skill automates the process of checking family emails to distinguish between appointments (calendar events) and tasks (TODOs).

## Dependencies
- Requires an email tool, MCP server, or companion email skill configured in the harness capable of searching/reading unread emails and applying labels or tags.
- Requires a calendar tool, MCP server, or companion calendar skill configured in the harness capable of creating events on `${YELLOWFAMILY_CALENDAR_ID}`.
- Requires the `todos-manager` skill for managing tasks.
- If any required email, calendar, or task-management tool/skill is unavailable, stop immediately and clearly report the missing dependency or access error to the user.

## Trigger
Use this skill when the user asks to "triage family emails", "check the YellowFamily inbox", "process new emails for the family", or when a cron job runs to triage the YellowFamily inbox automatically.

## Resources
- **Yellow Family Calendar ID**: `${YELLOWFAMILY_CALENDAR_ID}`

## Instructions

1. Use the configured email tool, MCP server, or companion email skill to search for recent unread emails that do **not** yet have the `Processed` label/tag (e.g., query `is:unread -label:Processed` or the equivalent filter supported by your email tool).
2. **Apply Global Skip Rules First**: Before creating any calendar event or TODO, check whether the email falls into any excluded category below. If it does, apply **only** the `Processed` label/tag and move to the next email:
   - **Basketball & Volleyball Matches**: Notices, schedules, or convocation emails for basketball or volleyball games/matches (e.g., *"Partita di basket"*, *"Partita di pallavolo"*, *"Convocazione"*, campionati sportivi di basket/pallavolo).
   - **Auto-Paid Bills & Notices**: Bills, invoices, and automated school payment notices (e.g., tuition/rette, mensa, school fees) paid automatically via SDD/RID (Direct Debit), Domiciliazione, or recurring credit card payments (school payments, Octopus Energy, TIM, utility bills, etc.).
   - **Receipts & Order Confirmations**: Informational receipts and order confirmations (e.g., *"Ricevuta pagamento"*, *"Conferma ordine"*).
   - **Routine School Notices**: Generic school newsletters, informational circulars, automated school payment reminders, or optional school uniform reorders (e.g., *"Mailing classe"*, *"Documento di valutazione"*, *"Consigli di Classe"*, *"Avviso di pagamento"*, *"Riordino divise/uniformi"*) — **unless** a clear mandatory manual action is demanded (e.g., *"Sign and return"*, *"Buy these specific books"*).
   - **Utility Promos**: Utility promotional or informational notices (e.g., Octopus Power Up free energy periods) unless they require manual account action.
3. **Classify & Process Actionable Emails**: For each remaining email, classify it as an **Appointment**, a **Task**, or informational-only, and always apply the `Processed` label/tag (plus the sub-label below when an item is created):
   - **Appointments**: Create an event in the shared "Yellow family" calendar (`${YELLOWFAMILY_CALENDAR_ID}`) using the configured calendar tool, MCP server, or companion calendar skill. Apply both `Processed` and `Processed/Appointment` to the email.
   - **Tasks**: Delegate task creation to the `todos-manager` skill with:
     - `operation_mode`: `add`
     - `source`: `email`
     - `title`: A concise title extracted from the email subject or content.
     - `description`: Relevant details and context from the email body.
     - `due_date`: (Optional) The deadline in `YYYY-MM-DD` format, if specified in the email.
     After delegating, apply both `Processed` and `Processed/Reminder` to the email.
   - **Informational Only**: If no appointment or manual action is needed, apply only `Processed`.
   - *Note*: Triaged emails may remain marked as `UNREAD` in the inbox; always filter out messages already labeled/tagged `Processed` to avoid re-processing.
4. **Cleanup Expired Tasks**:
   - Query existing tasks via the `todos-manager` skill (`operation_mode: query`).
   - Identify any task older than 15 days from the current date (`Europe/Rome`), checking the `YYYYMMDD` creation date prefix in the `slug` or a `due_date` that passed more than 15 days ago (provided it does not have a `due_date` in the future or within the last 15 days).
   - Remove each expired task via `todos-manager` (`operation_mode: remove` with its `slug`).
5. **Output Summary (Non-Empty Runs)**:
   - Omit conversational filler. When one or more emails were triaged, respond concisely using this template (omitting empty sections):
     ```markdown
     ### Triage YellowFamily
     - **Appuntamenti aggiunti:** [Titolo — YYYY-MM-DD HH:MM]
     - **TODO aggiunti:** [Titolo — Scadenza YYYY-MM-DD, se presente]
     - **Email archiviate/ignorate:** [Numero]
     - **TODO scaduti rimossi:** [Numero]
     ```

## Pitfalls
- **Empty Email Body**: Some automated emails (like those from school systems) may return an empty plain-text body from the email tool. In these cases, rely on the message snippet/preview from the search result, inspect the HTML body if available, or check the message metadata.
- **Attachments Policy**: The triage process cannot directly read PDF or image attachments. Never create generic `"Verify [Subject]"` tasks for skipped/routine emails (such as school circulars, receipts, or sports notices). Only when a **non-skipped actionable** email explicitly states that mandatory instructions or an event schedule are exclusively inside an unreadable attachment, create a `"Verify [Subject]"` task via `todos-manager` rather than guessing the details.
- **Search Verification**: If searching for unread emails without the `Processed` label returns no messages, you can inspect the labels/tags of the most recent message in the inbox using the configured email tool to confirm the filter is working as expected.
- **Opaque Label IDs**: Prefer label/tag names (`Processed`, `Processed/Reminder`, `Processed/Appointment`) when supported by the configured email tool; only if the tool requires account-specific label IDs, dynamically resolve `<path-to-skill>` relative to the installed skill directory and consult `<path-to-skill>/references/label-ids.md`.

## Cron Execution
When running as a scheduled job:
- Even if there are no new emails to triage, still run Step 4 (`Cleanup Expired Tasks`), and then output exactly `[SILENT]` and nothing else to suppress unnecessary delivery.

## Appointments Strategy
- **Multi-day Events**: For emails describing recurring or multi-day activities with consistent daily times (e.g., "Summer School 8:30-16:30, June 22-26"), create a separate calendar event for each day to ensure accuracy in daily agendas.
- **Timezones**: Always use the **`Europe/Rome`** timezone offset (`+01:00` for CET in winter, `+02:00` for CEST in summer) in the ISO 8601 strings when creating calendar events via the configured calendar tool.

## References
- `<path-to-skill>/references/label-ids.md` — Optional fallback label IDs for the YellowFamily mailbox when an email tool/API requires opaque IDs instead of label names.
