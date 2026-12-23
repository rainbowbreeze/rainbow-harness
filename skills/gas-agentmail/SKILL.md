---
name: gas-agentmail
description: "Email management for the GAStronauti solidarity buying group (GAS) via AgentMail. Use this skill to read, send, and delete emails from the gastronauti@agentmail.to mailbox."
version: 1.1.1
license: MIT
author: Rainbowbreeze
metadata:
  hermes:
    tags: ["GAS", "solidarity-buying-group", "community-management", "email", "agentmail.to"]
    category: GAS
required_environment_variables:
  - name: AGENTMAIL_GASTRONAUTI_API_KEY
    prompt: "What is the API key for accessing the GAStronauti AgentMail mailbox?"
    help: "API key used to manage the GAStronauti email mailbox on AgentMail"
    required_for: full functionality
---

# AgentMail GAStronauti

This skill enables GAStronAI to manage GAS correspondence using the AgentMail Python API.

## Language Requirement (STRICTLY ITALIAN FOR COMMUNICATIONS)
- All outgoing emails and user-facing communications for GAStronauti **MUST be written in Italian**.

## Trigger
Use this skill when explicitly asked to list, read, send, or delete emails in the `gastronauti@agentmail.to` mailbox via the bundled AgentMail CLI script.

## Pitfalls & SDK Quirks
The `agentmail` Python SDK has specific attribute naming conventions (e.g., `from_` instead of `from_email`). Consult `references/sdk-quirks.md` for a full list of troubleshooting tips and attribute mappings.

## Reference Files
- `references/sdk-quirks.md`: Essential attribute mappings and debugging tips for the AgentMail SDK.

## Available Commands

> [!TIP]
> If the environment does not have the `agentmail` package installed in the default virtual environment, use `uv run --with agentmail` to execute the script in an isolated environment with the required dependency. Resolve `<path-to-skill>` dynamically relative to the installed skill directory.

### List Emails
To view the latest received emails:
```bash
uv run --with agentmail <path-to-skill>/scripts/mail_manager.py --api-key "${AGENTMAIL_GASTRONAUTI_API_KEY}" list --limit 10
```
> [!IMPORTANT]
> The `list` command returns only a text preview (snippet). To extract IBANs, price tables, or event details, ALWAYS use `get-message` with the specific message ID.

### Read Single Message
To view the full content of a message (required for extracting IBANs or tables):
```bash
uv run --with agentmail <path-to-skill>/scripts/mail_manager.py --api-key "${AGENTMAIL_GASTRONAUTI_API_KEY}" get-message --message_id "<MESSAGE_ID>"
```

### Send Email
To send a plain-text email (in Italian) to a supplier or coordinator:
```bash
uv run --with agentmail <path-to-skill>/scripts/mail_manager.py --api-key "${AGENTMAIL_GASTRONAUTI_API_KEY}" send --to "email@esempio.com" --subject "Oggetto" --text "Corpo del messaggio"
```
To send an HTML email (useful for tables, links, and rich formatting), use `--html` instead of `--text`:
```bash
uv run --with agentmail <path-to-skill>/scripts/mail_manager.py --api-key "${AGENTMAIL_GASTRONAUTI_API_KEY}" send --to "email@esempio.com" --subject "Oggetto" --html "<h1>Titolo</h1><p>Corpo del messaggio html</p>"
```

### Delete Thread
To remove an email thread after it has been processed:
```bash
uv run --with agentmail <path-to-skill>/scripts/mail_manager.py --api-key "${AGENTMAIL_GASTRONAUTI_API_KEY}" delete --thread_id "TH_..."
```
> [!NOTE]
> If `list` shows multiple messages with the same `thread_id` (a conversation with multiple replies), running `delete` once on that `thread_id` deletes the entire thread.

## Recommended Workflow
1. Use `list` to check for new orders or communications from suppliers.
2. **Noise Reduction**: Immediately delete irrelevant automated emails (e.g., empty calendar notices) to keep the mailbox clean.
3. Analyze the content and update the BRAIN (in Italian) if needed.
4. Reply or send reminders (in Italian) using `send`.
5. Once a thread has been fully handled, use `delete` to keep the mailbox clean.
