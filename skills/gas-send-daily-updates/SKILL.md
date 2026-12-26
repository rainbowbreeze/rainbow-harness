---
name: gas-send-daily-updates
description: Reads today's Italian daily bulletin from the BRAIN and emails it in HTML format to the GAS members via AgentMail MCP. Use this skill when distributing daily GAS communications, order statuses, and deadlines.
version: 1.7.0
author: Rainbowbreeze
license: MIT
metadata:
  hermes:
    tags: ["GAS", "solidarity-buying-group", "communications", "rainbowskills"]
    category: rainbowskills
required_environment_variables:
  - name: BRAIN_ROOT_PATH
    prompt: Where is the root of the BRAIN knowledge base?
    help: Path to the BRAIN knowledge base directory
    required_for: full functionality
  - name: GASTRONAUTI_RECIPIENT_EMAIL
    prompt: What is the destination email for the GAS mailing list?
    help: Email address to send the daily updates to
    required_for: full functionality
  - name: AGENTMAIL_API_KEY
    prompt: What is the AgentMail API key for accessing the GAS mailbox?
    help: API key used by the AgentMail MCP server to send emails from the GAS mailbox
    required_for: full functionality
---

# 📤 Send GAS Daily Updates

## Dependencies
- Requires the **AgentMail MCP server** configured in the harness (authenticated via `${AGENTMAIL_API_KEY}`) to send HTML emails.
- If the AgentMail MCP server or its tools are unavailable, stop immediately and report an explicit error message to the user (in Italian).

## Language Requirement (STRICTLY ITALIAN FOR EMAILS & COMMUNICATIONS)
- The bulletin file, the outgoing HTML email (subject and body), and all user-facing messages **MUST remain strictly in Italian**. Do **not** translate the bulletin content when converting it from Markdown to HTML.

## Trigger
Use this skill during the day (e.g., via a cron job) or when the user asks to send today's daily summary of activities, orders, and deadlines to GAS members.

## Workflow

1. **Validate Environment & Check Daily Bulletin**:
   - Verify that `${BRAIN_ROOT_PATH}` and `${GASTRONAUTI_RECIPIENT_EMAIL}` are set and non-empty. If either is missing, stop immediately and report an explicit error message to the user (in Italian).
   - Check whether `${BRAIN_ROOT_PATH}/bulletin/YYYY-MM-DD-bulletin.md` exists for today's date using the **`Europe/Rome` (CET/CEST)** timezone.
   - If the file does not exist or is empty/whitespace-only, there are no updates for today. Output exactly `[SILENT]` and nothing else (do not send any email) and stop execution.

2. **Read and Send**:
   - Read the contents of `${BRAIN_ROOT_PATH}/bulletin/YYYY-MM-DD-bulletin.md`.
   - Convert the bulletin content from Markdown to HTML (preserving the original Italian text verbatim) following these rules:
     - Ignore horizontal rules (e.g., `---` or similar).
     - Convert standard Markdown elements (headings, lists, bold text, line breaks) into their corresponding HTML tags.
     - **Tables**: convert Markdown tables into unordered lists (`<ul>`), where each row becomes a list item (`<li>`) concatenating the contents of the columns in that row.
   - Use the **AgentMail MCP server** to send the email from the mailbox configured in the MCP server, passing the content in the MCP tool's **HTML** parameter/field (and not as plain text only) so it is rendered properly as HTML.
   - **Recipient**: `${GASTRONAUTI_RECIPIENT_EMAIL}`
   - **Subject (in Italian)**: `"Aggiornamenti GAS del [Giorno] [Mese]"` (e.g., `"Aggiornamenti GAS del 20 Agosto"`).
   - **Message Body (HTML, in Italian)**: The bulletin content converted to HTML.
   - **Error Handling**: If the AgentMail MCP server returns an error while sending, stop execution and display an explicit error message (in Italian).

3. **Post-Send**:
   - Leave the bulletin file untouched in its original location. Do not delete or move it.
   - Omit conversational filler and confirm delivery concisely in Italian: `Bollettino GAS del [Giorno Mese] inviato a ${GASTRONAUTI_RECIPIENT_EMAIL}.`
