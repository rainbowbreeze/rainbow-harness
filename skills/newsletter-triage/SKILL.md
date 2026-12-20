---
name: newsletter-triage
description: "Reads unread newsletter emails from AgentMail, extracts key takeaways for each discussed topic, and generates a concise triage summary so the user can quickly decide what to read in full. Use this skill when the user or a cronjob ask to triage, summarize, review, or digest recent newsletters."
version: 1.12.0
author: Rainbowbreeze
license: MIT
metadata:
  hermes:
    tags: [newsletter, email, agentmail, triage, summary]
    category: rainbowskills
required_environment_variables:
  - name: AGENTMAIL_API_KEY
    prompt: What is the AgentMail API key for reading the newsletter inbox?
    help: API key used by the AgentMail MCP server to access the newsletter mailbox
    required_for: full functionality
---

# Newsletter Triage

This skill reads unread newsletter emails from an AgentMail inbox, extracts the key takeaways for every discussed topic, and produces a scannable triage summary (including title, arrival date, and author/sender) so the user can decide at a glance which newsletters are worth reading in full.

## Dependencies
- Requires the **AgentMail MCP server** configured in the harness (authenticated via `${AGENTMAIL_API_KEY}`) to list, read, mark as read, and delete emails.
- If the AgentMail MCP server or its tools are unavailable, stop immediately and report to the user that you cannot access the email mailbox.

## Trigger
Use this skill when:
- The user asks to triage, summarize, digest, or review newsletters (e.g., *"riassumi le newsletter"*, *"fammi il triage delle newsletter"*, *"analizza le newsletter"*, *"controlla le newsletter arrivate"*, *"triage my newsletters"*, *"summarize my newsletters"*).
- A scheduled cron job triggers automated newsletter triage.

## Workflow

1. **Retrieve Unread Newsletters from AgentMail**:
   - Use the configured **AgentMail MCP server** to read all **unread emails** from AgentMail.
   - Fetch the **full content/body** of each unread message (do not rely solely on list previews or snippets) along with its metadata (subject, sender, received timestamp).
   - **Handling Oversized / Spilled MCP Responses (Deterministic Script)**:
     - Newsletter HTML payloads frequently exceed tool-output size limits and are written by Hermes to local spillover cache files (e.g., `.../spillover/call_*.txt`).
     - **Do NOT use `execute_code` or write ad-hoc inline Python scripts** to read those spillover files.
     - Always extract metadata and clean body text deterministically with the bundled stdlib-only script `scripts/extract_messages.py` (dynamically resolving `<path-to-skill>` relative to the installed skill directory):
       ```bash
       python3 <path-to-skill>/scripts/extract_messages.py \
         --file "<spillover-file-1>" \
         --file "<spillover-file-2>"
       ```
     - If the script exits non-zero, read `stderr` and report the failure clearly.
   - **Mailbox Access Error**: If the AgentMail MCP server is unavailable or returns an error, stop immediately and reply that you cannot access the email mailbox.
   - **Empty Inbox (No Unread Emails)**:
     - Skip Steps 2–5 and **jump directly to Step 6**, continuing through any subsequent steps in the workflow.
     - Once all remaining steps complete:
       - If running as a scheduled cron job, output exactly `[SILENT]` and nothing else.
       - If invoked interactively, output strictly **in English** (even if the user asked in Italian) the exact message `No unread newsletters found.` and nothing else.

2. **Clean and Filter Content**:
   - Ignore non-editorial noise: unsubscribe footers, legal disclaimers, email headers/forwarding clutter, social media button bars, referral widgets, tracking pixels, and paid advertisements/sponsors (e.g., sections marked *"Sponsored"*, *"Ad"*, *"In partnership with"*, *"Partner"*).
   - If a newsletter contains only promotional material or no substantive editorial topics, do not fabricate topics; state clearly in the short summary (**In breve** / **In brief**) that the email is purely promotional or has no editorial content.

3. **Extract Metadata and Key Takeaways by Topic**:
   - **Check `## Newsletter-Specific Rules (Lazy-Loaded)` first**: Compare the email's **title** and **sender** against the routing table below. If an entry matches, dynamically resolve and read **only** that `<path-to-skill>/references/<file>.md` file on demand and follow its custom instructions for that email. If nothing matches, do **not** read any file in `references/` and summarize strictly from the email body without opening external links.
   - Process **each newsletter separately** and extract:
     - **Title**: The email subject or primary issue headline (remove noise prefixes such as `Fwd:` or `Re:`).
     - **Author / Source**: Author name and newsletter/publication name when available (e.g., `Author Name — Newsletter Name`). Use the localized equivalent of `Not available` (e.g., `Non disponibile` in Italian) if neither is present.
     - **Received Date**: Arrival/sent timestamp in `YYYY-MM-DD HH:MM` format (or `YYYY-MM-DD` if the time is unavailable). Use the localized equivalent of `Not available` (e.g., `Non disponibile` in Italian) if missing from the input.
     - **Web Version Link (Optional)**: Look for a "view in browser" / "read online" / "vedi email nel browser" / "versione web" link (also surfaced automatically as `WEB_VERSION_URL` by `scripts/extract_messages.py`). If present, include it in the header so the user can open and read the full newsletter; if absent, omit that line completely.
   - Identify every distinct editorial **topic** discussed in the newsletter, preserving its logical flow.
   - For each topic, extract **4 to 6 concrete, high-signal bullet points**:
     - Capture concrete facts, numbers, announcements, core arguments, or practical takeaways.
     - Avoid vague meta-descriptions (e.g., write *"The author argues that X cuts costs by 30% via Y"* instead of *"Discusses costs"*).
   - For roundup/link-aggregator newsletters with many brief links, group items by theme under coherent topics and keep 1 concise bullet per notable item.
   - **Always include clickable source links when available**: Whenever a news item, event, or topic has a direct article/event URL, include it cleanly wrapped in angle brackets (e.g., `<https://example.com>`) so the user can click through for details while suppressing chat link previews. Remove obvious tracking query parameters (like `utm_*`) when safe.

4. **Output the Triage Summary (MATCH ORIGINAL LANGUAGE)**:
   - **Strictly match each newsletter's own language (ignore the prompt language)**: Determine the output language exclusively from the body text of **that individual newsletter**, completely ignoring whether the user invoked this skill in Italian, English, or another language.
   - **Zero language mixing within a newsletter block**: Write **every part** of a newsletter's block — all Markdown field labels, headings, missing-value placeholders (`Non disponibile` vs. `Not available`), topic names, short summary, and bullet points — in the **same language as that newsletter**:
     - **Italian newsletter** → 100% Italian (`Autore / Fonte`, `Data di arrivo`, `Versione web`, `In breve`, `Argomenti discussi`, `Non disponibile`, Italian bullets).
     - **English newsletter** → 100% English (`Author / Source`, `Received`, `Web version`, `In brief`, `Topics Discussed`, `Not available`, English bullets).
     - **Mixed-language inbox**: Adapt each newsletter block independently to its own source language (keep only proper nouns, brand/product names, and standard technical terms unchanged).
   - **Omit all conversational filler**: do not add introductory greetings, explanations, or closing prompts.
   - Separate multiple newsletters with a horizontal rule (`---`).
   - Strictly follow the localized Markdown template matching each newsletter's language (for languages other than Italian or English, translate all field labels and headings naturally into that newsletter's language; omit the `Versione web` / `Web version` line if the newsletter has no web-version URL):

   **Italian newsletter template:**
```markdown
### [Titolo della Newsletter]
- **Autore / Fonte:** [Nome Autore — Nome Newsletter]
- **Data di arrivo:** [YYYY-MM-DD HH:MM]
- **Versione web:** <[URL versione web, se presente]>
- **In breve:** [1–2 frasi dirette per valutare a colpo d'occhio se leggerla per intero]

#### Argomenti discussi
- **[Argomento 1]**
  - [Punto saliente 1]
  - [Punto saliente 2]
  - **Link:** <[URL articolo/evento, se disponibile]>
- **[Argomento 2]**
  - [Punto saliente 1]
  - [Punto saliente 2]
```

   **English newsletter template:**
```markdown
### [Newsletter Title]
- **Author / Source:** [Author Name — Newsletter Name]
- **Received:** [YYYY-MM-DD HH:MM]
- **Web version:** <[Web version URL, if present]>
- **In brief:** [1–2 direct sentences to judge at a glance whether the issue is worth reading in full]

#### Topics Discussed
- **[Topic 1]**
  - [Key takeaway 1]
  - [Key takeaway 2]
  - **Link:** <[Article/event URL, if available]>
- **[Topic 2]**
  - [Key takeaway 1]
  - [Key takeaway 2]
```

5. **Post-Processing — Mark Processed Emails as Read**:
   - Run this step only **after** all unread newsletters for the current run have been analyzed and summarized.
   - Using the AgentMail MCP server, mark every processed newsletter email as **read** (for example, by removing the `unread` label or invoking the MCP update/mark-as-read tool) so it will not be processed again on the next run.

6. **30-Day Cleanup**:
   - Check the AgentMail inbox via the MCP server, identify all emails/threads whose received date is **older than 30 days** from the current date, and delete them.
   - **Preserve Recent Emails (≤ 30 days)**: Do **not** delete emails received within the last 30 days, and do not delete any email whose received date cannot be reliably determined.

## Newsletter-Specific Rules (Lazy-Loaded)

> [!IMPORTANT]
> **Strict Scoping & Lazy Loading**: Do **not** load any file under `references/` upfront. Evaluate the table top-to-bottom (**first match wins**), read a reference file **only** when an unread email matches its **Title** or **Sender** (resolving `<path-to-skill>/references/<file>.md` relative to the installed skill directory), and apply its rules exclusively to that matching email.

| Match (Title or Sender, case-insensitive) | Reference File |
| --- | --- |
| Title contains `"ViviPavia"` | `references/vivipavia.md` |
| Sender is `Comune di Pavia` (`@comune.pv.it` / `@comune.pavia.it`, excluding `bonetta@comune.pv.it` and `"ViviPavia"`), OR Title contains `"Notizie dal Comune di Pavia"` / `"Novità dal Comune di Pavia"` | `references/comune-di-pavia.md` |

## Support Files
- `scripts/extract_messages.py`: Stdlib-only CLI helper that deterministically unwraps AgentMail MCP spillover JSON files and extracts message metadata (`SUBJECT`, `FROM`, `TIMESTAMP`, `WEB_VERSION_URL`), clean plain-text bodies without raw HTML bloat, and (when `--include-links` is passed) HTML button/anchor URLs.
- `references/comune-di-pavia.md`: Lazy-loaded handling rules for `Comune di Pavia` newsletters (`Notizie / Novità dal Comune di Pavia` and single-topic alerts/notices).
- `references/vivipavia.md`: Lazy-loaded handling rules for `La newsletter di ViviPavia`.

## Cron Execution
When running as a scheduled job:
- If no unread newsletters are available to triage in AgentMail, skip Steps 2–5, jump to Step 6 (continuing through any subsequent steps), and then respond with exactly `[SILENT]` and nothing else.

## Pitfalls & Edge Cases
- **Spilled MCP Responses**: Never generate ad-hoc `execute_code` Python snippets to read oversized AgentMail spillover files. Always run `python3 <path-to-skill>/scripts/extract_messages.py --file ...`.
- **Language Leakage from User Prompt**: Never summarize an English newsletter in Italian just because the user triggered the skill in Italian (and never summarize an Italian newsletter in English just because the prompt or skill instructions are in English). Both the summary text and every template label (`Autore / Fonte` vs. `Author / Source`, `Argomenti discussi` vs. `Topics Discussed`, etc.) must strictly match that newsletter's original language.
- **Snippets vs. Full Message Body**: Listing messages via AgentMail often returns only short snippets; always fetch the full email body for every unread message before summarizing.
- **Safe Post-Processing & 30-Day Deletion**: Mark processed emails as read and delete emails older than 30 days only after the triage summary is complete to prevent losing unread state or data on partial failures. Always compare the email's received timestamp against the current date before deleting.
- **Never Guess Missing Metadata**: If arrival date or author/sender cannot be determined from the email text or metadata, write the localized equivalent of `Not available` (e.g., `Non disponibile` in Italian) rather than inventing a value.
- **Anti-Spam Link Previews**: Never emit bare URLs or standard `[text](url)` links that trigger bulky chat previews in Discord, Slack, or Telegram. Always wrap URLs in angle brackets (`<https://...>`).
- **Sponsor Disguised as Content**: Many newsletters format paid placements identically to editorial blocks; check for sponsorship markers before including a section under the topics list.
- **Empty, Image-Only, or Truncated Emails**: If the email body is empty, consists solely of images without alt text, or is visibly truncated, explicitly report the limitation in the short summary (**In breve** / **In brief**) instead of extrapolating missing content.
