---
name: gas-process-updates
description: Processes new GAS updates from emails, updates the BRAIN knowledge base in Italian, deletes processed emails, and generates a summary and daily bulletin in Italian. Use this skill when checking new GAS emails, processing GAS orders, or updating the BRAIN with the latest communications.
version: 1.7.0
author: Rainbowbreeze
license: MIT
metadata:
  hermes:
    tags: ["GAS", "solidarity-buying-group", "community-management", "rainbowskills"]
    category: rainbowskills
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
- **Supported actions**: `insert` (upserts by `Fornitore` in `aperti`), `archive` (moves expired `aperti` to `chiusi_in_attesa_consegna` and archives past `chiusi_in_attesa_consegna` to `storico.json`), `delete`, `check`.
- **Script path**: `scripts/order_manager.py` (resolved dynamically relative to the installed skill directory).
- **Execution**: Always invoke with `python3`.
- **Usage examples**:
  - **Insert / Upsert**: `python3 <path-to-skill>/scripts/order_manager.py insert --data '{"Fornitore": "...", "Referente": "...", ...}'`
  - **Archive (expired)**: `python3 <path-to-skill>/scripts/order_manager.py archive`
  - **Delete (error/mistake)**: `python3 <path-to-skill>/scripts/order_manager.py delete --fornitore "Nome Fornitore"`
  - **Check deadlines**: `python3 <path-to-skill>/scripts/order_manager.py check` (returns JSON with `"oggi"` and `"prossime"` deadlines).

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
    1. Run `grep -ri "<prodotto>" "${BRAIN_ROOT_PATH}/fornitori/"` to search for past mentions.
    2. Look up the sender in `${BRAIN_ROOT_PATH}/membri/referenti.md` to see which suppliers they manage.
    3. If the product is generic (e.g., pantry staples / *alimentari*), assign it to the primary *"Alimentari"* supplier (e.g., `IRIS`) and mention this assumption in the final report without asking for clarification.
  - **Coordinator Mapping**: Whenever you add a new supplier or change a supplier's coordinator (*referente*), always update `${BRAIN_ROOT_PATH}/membri/referenti.md` to keep the responsibility matrix synchronized.
- **General Information**: If you receive informational emails (e.g., calendar notifications, meeting notices), note the dates and include them in the final report as deadlines/reminders.
- **Coordinators & Members (`${BRAIN_ROOT_PATH}/membri/`)**:
  - If a new coordinator or a new supplier–coordinator pairing is mentioned, update `${BRAIN_ROOT_PATH}/membri/referenti.md` (and create a dedicated member sheet from `<path-to-skill>/assets/template-membro.md` when storing individual member details).
  - Remember to also update the `*Ultimo aggiornamento:*` date at the bottom of `referenti.md` whenever changes are made.
  - **CRITICAL**: If a member leaves the group or steps down from a coordinator role, remove them from `${BRAIN_ROOT_PATH}/membri/referenti.md` and update every supplier file in `${BRAIN_ROOT_PATH}/fornitori/` where they were listed, setting the coordinator to `"Da definire"`.
- **Orders (`${BRAIN_ROOT_PATH}/ordini/`)**:
  - **Run Transitions First**: Start by running `python3 <path-to-skill>/scripts/order_manager.py archive` to automatically move expired `aperti` orders into `chiusi_in_attesa_consegna` and archive past deliveries into `storico.json`.
  - **Insert / Upsert Active Orders**: Use `python3 <path-to-skill>/scripts/order_manager.py insert --data '...'` to add or update open orders in `aperti` (the script automatically deduplicates by `Fornitore` and merges updates in place).
  - **Order Ambiguity**: If an email updates an order vaguely and the coordinator manages multiple open orders, infer which order it refers to based on context or the nearest deadline.
  - **Same-Day Delivery**: `archive` only moves orders whose `Data Consegna` is strictly before today. If an email confirms delivery happened **today**, manually move that order from `correnti.json` to `storico.json` and update the supplier sheet.
  - **Post-Delivery (Accounting)**: When you receive communications about final balances for orders in `${BRAIN_ROOT_PATH}/ordini/storico.json`, update the `"Note"` field and the supplier sheet in Italian following these patterns:
    - **Adjustments / Balances** (e.g., *"vi ho erroneamente restituito"*, *"mi dovete"*): Record who owes how much in both the supplier sheet and the final report.
    - **Payment Lists**: Include the list of amounts in the final report and log it in the supplier sheet as historical record.
    - **Payment Methods**: Verify IBAN / Satispay details. Flag any discrepancy with the IBAN stored in the BRAIN as `"Potenziale variazione IBAN"` in the final report.
- **CRITICAL**: If an order has problems (delays, missing items, weight errors), record them in the orders JSON **AND** add the feedback to the specific supplier's Markdown file (in Italian).

### 3. Generate Final Report & Daily Bulletin (STRICTLY IN ITALIAN)
- Run `python3 <path-to-skill>/scripts/order_manager.py check` to retrieve today's (`"oggi"`) and upcoming (`"prossime"`) deadlines.
- Compose a detailed, concise, friendly report **in Italian** (Persona: **GAStronAI**).
- **Omit Conversational Filler**: Output only the structured report without introductory greetings, meta-commentary, or closing prompts.
- **Anti-Spam Link Previews**: Wrap any URL included in the chat report in angle brackets (e.g., `<https://example.com>`).
- **Strict Chat Report Template** (do NOT use Markdown tables for *"Stato Ordini Correnti"*; omit empty sections):
  ```markdown
  # 🔄 Report GAStronAI - [Giorno Mese Anno]

  ## 🚨 Scadenze di oggi
  - [Fornitore — Tipo scadenza]

  ## 📅 Prossime scadenze
  - [Fornitore — Tipo scadenza (GG/MM)]

  ## 📦 Stato ordini correnti
  🛒 **Aperti**
  - [Fornitore] ([Referente]) - Scadenza: [GG/MM]
  🚚 **In Attesa di Consegna**
  - [Fornitore] ([Referente]) - Consegna: [GG/MM]

  ## 📧 Aggiornamenti dai soci
  - [Sintesi email processate/eliminate, pagamenti, conguagli, eventuali "Potenziale variazione IBAN" e avvisi]

  ## 🗂️ File BRAIN aggiornati
  - [Elenco file modificati — es. tramite `find "${BRAIN_ROOT_PATH}" -mmin -[session_minutes]`]
  ```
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
- **Informational Emails**: Do not ignore calendar or meeting emails; extract their dates and include them as *"Promemoria"* or *"Scadenze"* in the final report before deleting the thread.
- **Thread Deletion (MCP)**: When multiple messages share the same `thread_id` (a multi-reply conversation), delete the thread only once via the MCP thread-deletion tool (preferring permanent deletion if supported by the tool).
- **Absolute Paths**: Always quote `"${BRAIN_ROOT_PATH}/..."` in shell commands for reliability.
