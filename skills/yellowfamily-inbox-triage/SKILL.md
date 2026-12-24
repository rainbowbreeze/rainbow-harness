---
name: yellowfamily-inbox-triage
description: "Scans YellowFamily emails to distinguish between appointments (calendar events) and tasks (TODOs). Trigger this skill when the user asks to triage, check, or process the family emails or inbox."
version: 1.3.0
author: Rainbowbreeze
license: MIT
metadata:
  hermes:
    tags: [email, reminders, calendar, archiving, autonomous, automation]
    category: yellowfamily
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
2. Analyze the email content to classify it as an **Appointment** or a **Task**.
3. For every email analyzed:
   - Apply the label/tag `Processed` to indicate it has been triaged.
   - Note: Triaged emails may still remain marked as `UNREAD` in the inbox; always filter out messages already labeled/tagged `Processed` to avoid re-processing.
4. If an item is identified:
   - **Appointments**: Create an event in the shared "Yellow family" calendar (`${YELLOWFAMILY_CALENDAR_ID}`) using the configured calendar tool, MCP server, or companion calendar skill. Apply the label/tag `Processed/Appointment` to the email.
     - **Exception**: Skip notices, schedules, or convocation emails for basketball or volleyball games/matches (e.g., "Partita di basket", "Partita di pallavolo", "Convocazione", campionati sportivi di basket/pallavolo). Do not create calendar events for them; just label the email `Processed` and move on.
   - **Tasks**: Delegate task creation to the `todos-manager` skill. You must provide the following parameters to the skill:
     - `operation_mode`: `add`
     - `source`: `email`
     - `title`: A concise title extracted from the email subject or content.
     - `description`: Relevant details and context from the email body.
     - `due_date`: (Optional) The deadline in `YYYY-MM-DD` format, if one is specified in the email.
     After delegating, apply the label/tag `Processed/Reminder` to the email.
     - **Exception**: Skip bills, invoices, and automated school payment notices (e.g., tuition/rette, mensa, school fees) that are paid automatically via SDD/RID (Direct Debit), Domiciliazione, or recurring credit card payments (e.g., school payments, Octopus Energy, TIM, utility bills, etc.). These are handled automatically by the bank, do not require manual intervention, and must not be added to the TODO list. Just label the email `Processed` and move on.
     - **Exception**: Skip informational receipts and order confirmations (e.g., "Ricevuta pagamento", "Conferma ordine").
     - **Exception**: Skip generic school newsletters, informational circulars, automated school payment reminders/notices, or school uniform reordering notices (e.g., "Mailing classe", "Documento di valutazione", "Consigli di Classe", "Avviso di pagamento", "Riordino divise/uniformi"). Since school payments are managed via bank RID and uniform reorders are optional, only create tasks for school emails if a clear mandatory manual action is demanded (e.g., "Sign and return", "Buy these specific books"). Do not create generic "Verify [Subject]" tasks for every email with an attachment.
     - **Exception**: Skip utility promotional or informational notices (e.g., Octopus Power Up free energy periods) unless they require manual account action.
     - **Exception**: Skip notices, schedules, or convocation emails for basketball or volleyball games/matches (e.g., "Partita di basket", "Partita di pallavolo", "Convocazione"). Do not create tasks or "Verify [Subject]" TODOs for them; just label the email `Processed` and move on.
5. **Cleanup Expired Tasks**:
   - Query existing tasks via the `todos-manager` skill (`operation_mode: query`).
   - Identify any task older than 15 days from the current date (checking the `YYYYMMDD` creation date prefix in the `slug` or a `due_date` that passed more than 15 days ago, provided it does not have a `due_date` in the future or within the last 15 days).
   - Remove each expired task by delegating to the `todos-manager` skill with `operation_mode: remove` and the corresponding `slug`.

## Pitfalls
- **Empty Email Body**: Some automated emails (like those from school systems) may return an empty plain-text body from the email tool. In these cases, rely on the message snippet/preview from the search result, inspect the HTML body if available, or check the message metadata.
- **Attachments**: Currently, the triage process cannot directly read PDF or image attachments. If an email indicates that crucial information (like a schedule) is in an attachment, create a "Verify [Subject]" task via the `todos-manager` rather than attempting to guess the details.
- **Search Verification**: If searching for unread emails without the `Processed` label returns no messages, you can inspect the labels/tags of the most recent message in the inbox using the configured email tool to confirm the filter is working as expected.
- **Opaque Label IDs**: Prefer label/tag names (`Processed`, `Processed/Reminder`, `Processed/Appointment`) when supported by the configured email tool; only if the tool requires account-specific label IDs, consult `references/label-ids.md`.

## Cron Execution
When running as a scheduled job:
- If there are no new emails to triage, the final response must be exactly `[SILENT]` to suppress unnecessary delivery.

## Appointments Strategy
- **Multi-day Events**: For emails describing recurring or multi-day activities with consistent daily times (e.g., "Summer School 8:30-16:30, June 22-26"), create a separate calendar event for each day to ensure accuracy in daily agendas.
- **Timezones**: Always include the timezone offset (e.g., `+02:00` for CEST) in the ISO 8601 strings when creating calendar events via the configured calendar tool.

## References
- `references/label-ids.md` — Optional fallback label IDs for the YellowFamily mailbox when an email tool/API requires opaque IDs instead of label names.
