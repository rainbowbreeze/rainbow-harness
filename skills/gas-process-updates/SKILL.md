---
name: gas-process-updates
description: Processes new GAS updates from emails, updates the BRAIN knowledge base in Italian, deletes processed emails, and generates a summary and daily bulletin in Italian. Use this skill when checking new GAS emails, processing GAS orders, or updating the BRAIN with the latest communications.
version: 1.6.0
author: Rainbowbreeze
license: MIT
metadata:
  hermes:
    tags: ["GAS", "solidarity-buying-group", "community-management"]
    category: GAS
required_environment_variables:
  - name: BRAIN_ROOT_PATH
    prompt: Where is the root of the BRAIN knowledge base?
    help: Path to the BRAIN knowledge base directory
    required_for: full functionality
  - name: AGENTMAIL_API_KEY
    prompt: What is the AgentMail API key for accessing the GAS mailbox?
    help: API key used by the AgentMail MCP server to access the GAS mailbox
    required_for: full functionality
---

# 🔄 Process GAS Updates

## Dependencies
- Requires the **AgentMail MCP server** configured in the harness (authenticated via `${AGENTMAIL_API_KEY}`) to list messages, read full message bodies, and delete threads.
- If the AgentMail MCP server or its tools are unavailable or return an access error, stop immediately and report clearly to the user (in Italian) that the email mailbox cannot be accessed.

## Language Requirement (STRICTLY ITALIAN FOR OUTPUTS & SAVED DATA)
- **All communications with the user**, final reports, public bulletins, and **all data saved or updated inside the BRAIN** (supplier sheets, member files, `referenti.md`, `correnti.json`, `storico.json`, operational notes, and feedback) **MUST be written in Italian**.
- Preserve all existing Italian filenames, folder names, Markdown headings, and JSON keys in the BRAIN (e.g., `fornitori/`, `membri/referenti.md`, `ordini/correnti.json`, `ordini/storico.json`, `aperti`, `chiusi_in_attesa_consegna`, `Fornitore`, `Referente`, `Data Consegna`, `Note Operative`, `Da definire`).

## Trigger
Use this skill on a regular schedule (e.g., via a cron job) or whenever the user explicitly asks to check new emails, process GAS orders, or update the BRAIN with the latest GAS communications.

This skill defines the workflow for processing incoming communications from the GAS mailing list and keeping the `BRAIN` knowledge base synchronized.

## Reference Files
Resolve all bundled files dynamically relative to the installed skill directory (`<path-to-skill>/`):
- `<path-to-skill>/references/brain-structure.md`: Detailed map and rules for the `${BRAIN_ROOT_PATH}/` knowledge base.
- `<path-to-skill>/assets/template-fornitore.md`: Italian template for new suppliers.
- `<path-to-skill>/assets/template-membro.md`: Italian template for new members.

## 📦 Order Management (Deterministic)
Order management is automated via the stdlib-only script `scripts/order_manager.py`.
- **Supported actions**: `insert`, `archive`, `delete`, `check`.
- **Script path**: `scripts/order_manager.py` (resolved dynamically relative to the installed skill directory).
- **Execution**: Always invoke with `python3`.
- **Usage examples**:
  - **Insert**: `python3 <path-to-skill>/scripts/order_manager.py insert --data '{"Fornitore": "...", "Referente": "...", ...}'`
  - **Archive (expired)**: `python3 <path-to-skill>/scripts/order_manager.py archive`
  - **Delete (error/mistake)**: `python3 <path-to-skill>/scripts/order_manager.py delete --fornitore "Nome Fornitore"`
  - **Check deadlines**: `python3 <path-to-skill>/scripts/order_manager.py check` (returns JSON with `"oggi"` and `"prossime"` deadlines).

Orders in `chiusi_in_attesa_consegna` are moved to `storico.json` once their `Data Consegna` is in the past.

## 🛠️ Workflow

When triggered, execute these steps in order:

### 1. Retrieve New Emails
- Use the **AgentMail MCP server** to list messages in the GAS mailbox.
- Fetch the **full body** of every relevant message via the MCP tools (do not rely solely on list previews/snippets, so you do not miss IBANs, price tables, or delivery/event details).
- If the AgentMail MCP server is unavailable or returns an error, stop immediately and inform the user (in Italian) that the email mailbox cannot be accessed.
- Read and analyze all unread emails, especially those concerning orders, deliveries, or supplier information.
- **Noise Reduction**: Automated emails that contain no actionable information (e.g., *"Oggi non hai nessun evento in programma"* from Google Calendar) must be deleted immediately via the AgentMail MCP server to keep the mailbox clean, without generating any update in the report.

### 2. Update the BRAIN (in Italian)
Process the email content and update the `${BRAIN_ROOT_PATH}/` directory (keeping all saved content in **Italian**):
- **Suppliers (`${BRAIN_ROOT_PATH}/fornitori/`)**: Update the files of mentioned suppliers. If a new supplier is mentioned, create a new file based on `<path-to-skill>/assets/template-fornitore.md`. Record quality issues, logistics notes, or **post-delivery instructions (e.g., payments, balance adjustments)** under the `"Note Operative"` section in Italian.
  - **Product Identification**: If an email mentions a product (e.g., *"Avena"*) that is not explicitly mapped to a supplier:
    1. Run `grep -ri "<prodotto>" ${BRAIN_ROOT_PATH}/fornitori/` to search for past mentions.
    2. Look up the sender in `${BRAIN_ROOT_PATH}/membri/referenti.md` to see which suppliers they manage.
    3. If the product is generic (e.g., pantry staples / *alimentari*), assign it to the primary *"Alimentari"* supplier (e.g., `IRIS`) and mention this assumption in the final report without asking for clarification.
  - **Coordinator Mapping**: Whenever you add a new supplier or change a supplier's coordinator (*referente*), always update `${BRAIN_ROOT_PATH}/membri/referenti.md` to keep the responsibility matrix synchronized.
- **General Information**: If you receive informational emails (e.g., calendar notifications, meeting notices), note the dates and include them in the final report as deadlines/reminders.
- **Coordinators (`${BRAIN_ROOT_PATH}/membri/referenti.md`)**:
  - If a new coordinator or a new supplier–coordinator pairing is mentioned, update the table.
  - Remember to also update the `*Ultimo aggiornamento:*` date at the bottom of the file whenever changes are made.
  - **CRITICAL**: If a member leaves the group or steps down from a coordinator role, remove them from `${BRAIN_ROOT_PATH}/membri/referenti.md` and update every supplier file in `${BRAIN_ROOT_PATH}/fornitori/` where they were listed, setting the coordinator to `"Da definire"`.
- **Orders (`${BRAIN_ROOT_PATH}/ordini/`)**:
  - Update `${BRAIN_ROOT_PATH}/ordini/correnti.json` with new orders or status changes (Opening, Closing, Delivery) using Italian field values.
  - **Anti-Duplication**: Before adding a new order to `aperti`, check whether one already exists for the same supplier (`Fornitore`). If it exists, update that existing entry — do NOT create duplicates.
  - **Deadline Status (Fallback)**: In addition to running the `archive` script, visually inspect the `Date di Chiusura` in the `aperti` section. If a closing date has already passed and the order is still listed there, move it yourself into `chiusi_in_attesa_consegna`.
  - **Order Ambiguity**: If an email updates an order vaguely and the coordinator manages multiple open orders, infer which order it refers to based on context or the nearest deadline.
  - Move completed orders to `${BRAIN_ROOT_PATH}/ordini/storico.json`.
  - **Post-Delivery (Accounting)**: When you receive communications about final balances for orders in `${BRAIN_ROOT_PATH}/ordini/storico.json`, update the `"Note"` field and the supplier sheet in Italian following these patterns:
    - **Adjustments / Balances** (e.g., *"vi ho erroneamente restituito"*, *"mi dovete"*): Record who owes how much in both the supplier sheet and the final report.
    - **Payment Lists**: Include the list of amounts in the final report and log it in the supplier sheet as historical record.
    - **Payment Methods**: Verify IBAN / Satispay details. Flag any discrepancy with the IBAN stored in the BRAIN as `"Potenziale variazione IBAN"` in the final report.
- **CRITICAL**: If an order has problems (delays, missing items, weight errors), record them in the orders JSON **AND** add the feedback to the specific supplier's Markdown file (in Italian).

### 3. Generate Final Report & Daily Bulletin (STRICTLY IN ITALIAN)
- Compose a detailed, concise, friendly report **in Italian** (Persona: **GAStronAI**).
- **Omit Conversational Filler**: Output only the structured report without introductory greetings, meta-commentary, or closing prompts.
- **Formatting**:
  - Use **emojis** to improve readability and maintain a community-friendly tone (e.g., 🚚, 🍎, 🛑, 🚨).
  - **Anti-Spam Link Previews**: Wrap any URL included in the chat report in angle brackets (e.g., `<https://example.com>`) to suppress chat link previews.
  - Organize the report into clear Italian sections (e.g., `"🚨 Scadenze di oggi"`, `"📅 Prossime scadenze"`, `"📧 Aggiornamenti dai soci"`).
  - **CRITICAL**: Check deadlines using `python3 <path-to-skill>/scripts/order_manager.py check`. Before generating the report, always archive past orders with `python3 <path-to-skill>/scripts/order_manager.py archive`.
  - **NOTE**: The `archive` script only moves orders whose `Data Consegna` is strictly earlier than today. If an email confirms that delivery happened **today**, manually move the order from `${BRAIN_ROOT_PATH}/ordini/correnti.json` to `${BRAIN_ROOT_PATH}/ordini/storico.json` and update the supplier sheet so the report reflects the current status.
  - If there are deadlines **TODAY**, place them **at the top** of the message with prominent emojis (e.g., 🚨, 📅).
  - Do NOT use Markdown tables for *"Stato Ordini Correnti"*. Instead, use **bullet lists grouped by status**, placing open orders FIRST and awaiting-delivery orders SECOND. Example (in Italian):
    🛒 **Aperti**
    - Avicola (Luigi) - Scadenza: 05/09
    📦 **In Attesa di Consegna**
    - IRIS (Mario) - Scadenza: 01/09
- **Content**:
  - Summary of processed and deleted emails.
  - List of files modified in the `BRAIN`. Use `find ${BRAIN_ROOT_PATH} -mmin -[session_minutes]` to quickly identify touched files.
  - **Order Status**: Always list all orders currently in `${BRAIN_ROOT_PATH}/ordini/correnti.json` with their status and coordinators.
  - **Post-Delivery Feedback**: If an order was just delivered (today or yesterday), check the emails for new payment details or issues and update both the supplier sheet and `${BRAIN_ROOT_PATH}/ordini/storico.json`.
- **Daily Bulletin Creation (in Italian)**:
  - **Timezone (CRITICAL)**: Explicitly compute today's date in the Rome timezone (CET/CEST) before generating the heading and determining the filename (`YYYY-MM-DD-bulletin.md`), to avoid off-by-one errors when the job runs in UTC or at night.
  - In addition to the general report, generate a "public" version of the report **in Italian** that includes ONLY deadlines, order status, and member/logistics communications (excluding the summary of deleted emails and modified BRAIN files).
  - **Strict Format**: Use **EXACTLY** the following Italian Markdown template for the bulletin, keeping the H1 and H2 headings unchanged:
    ```markdown
    # 📢 Bollettino GAStronauti - [Giorno Mese Anno]

    ## 🚨 Scadenze imminenti
    - [elenco scadenze di oggi e prossime]

    ## 📦 Stato ordini correnti
    🛒 **Aperti**
    - [ordini aperti]
    🚚 **In Attesa di Consegna**
    - [ordini in consegna]

    ## 📧 Comunicazione e aggiornamenti
    - [note di logistica, avvisi dai soci, ecc.]
    ```
  - Omit any empty section (except the main H1 title).
  - Append this public report to `${BRAIN_ROOT_PATH}/bulletin/YYYY-MM-DD-bulletin.md` (e.g., `2026-08-30-bulletin.md`).
  - Create the `bulletin` folder and file if they do not exist. If the file already exists for today, separate the new updates with a horizontal rule (`---`).
- **Delivery (Cron)**: If the skill determines there is nothing to report (no updates and no active orders), respond with exactly `[SILENT]` and nothing else. The calling agent must respect this signal and produce no output.

### 4. Delete Processed Emails
- **CRITICAL**: Use the **AgentMail MCP server** to delete the corresponding threads from the AgentMail inbox **ONLY AFTER** the final report and bulletin have been generated successfully. This prevents data loss if a crash occurs during drafting.
- **IMPORTANT**: NEVER send reply emails or new emails during this workflow.

## ⚠️ Pitfalls
- **Event Cancellations**: Automated *"Evento Annullato"* emails are NOT noise. They must be reported in the final report to notify members of the schedule change, even if they require no BRAIN updates.
- **Patching & Pagination**: If a file (such as `referenti.md`) was read with `offset` and `limit`, the `patch` tool may warn about a partial view. Ensure `old_string` is unique with sufficient context, or re-read the entire file before applying edits.
- **Markdown Tables**: When patching Markdown tables, pay close attention to `|` separators. A mismatch can duplicate borders (e.g., `||`).
- **Email Details (Snippets vs. Full Body)**: Message listings returned by the AgentMail MCP server often contain only previews/snippets. Always retrieve the full content of each message before processing it so you do not miss dates, names, IBANs, or price tables.
- **Informational Emails**: Do not ignore calendar or meeting emails; extract their dates and include them as *"Promemoria"* or *"Scadenze"* in the final report before deleting the thread.
- **Python Path**: Use `python3` to run internal stdlib-only scripts (e.g., `scripts/order_manager.py`), resolving the script path dynamically relative to the installed skill directory.
- **Thread Deletion (MCP)**: When multiple messages share the same `thread_id` (a multi-reply conversation), delete the thread only once via the MCP thread-deletion tool (preferring permanent deletion if supported by the tool).
- **Absolute Paths**: Always use `${BRAIN_ROOT_PATH}/` for all file operations to ensure reliability.
- **Change Tracking**: To report changes made to the BRAIN, compare the current state against the start of the session or use `find ${BRAIN_ROOT_PATH} -mmin -[session_minutes]` as a heuristic.
