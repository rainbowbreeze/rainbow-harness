---
name: news-report-pavia
description: "Generates a structured daily news report in Italian for Pavia and its province from curated local sources. Use this skill when the user or a cron job asks for today's Pavia news digest or local press summary."
version: 1.4.0
author: Rainbowbreeze
license: MIT
metadata:
  hermes:
    tags: [journalism, news, rainbowskills]
    category: rainbowskills
---

# News Report Pavia Skill

This skill automates the generation of a daily report in Italian covering local news for Pavia and its province.

## Trigger
Use this skill when the user or a scheduled cron job asks for the daily Pavia news report, local press digest, or recent news from Pavia and its province.

## Sources

### News (Pavia & Province)
- **Source List**: Dynamically resolve `<path-to-skill>` relative to the installed skill directory and read `<path-to-skill>/assets/news-sources.json` for the complete list of news websites and their respective RSS feeds.

## Core Execution Workflow

1. **Information Gathering - News (Last 24h)**:
   - **Primary Method**: Dynamically resolve `<path-to-skill>` relative to the installed skill directory and run:
     ```bash
     python3 <path-to-skill>/scripts/parse_rss.py --sources "<path-to-skill>/assets/news-sources.json"
     ```
     This script processes all RSS-enabled sources from `news-sources.json` and outputs a JSON map of articles from the last 24 hours. For the remaining sources in the JSON file that do *not* have an RSS feed, directly use web scraping (`web_extract` or `web_search`).
   - **Summarization**: Do NOT rely solely on the short description provided by the RSS feed. For each valid news article you intend to include in the report, you MUST use the `web_extract` tool on the article's URL to fetch the full text, read it, and use that full content to write your summary.
   - **Primary Focus**: Pavia city.
   - **Volume Limits**: Target at least 10 news items (with a maximum of 3 items from the wider province). If fewer than 10 valid articles exist in the last 24 hours after applying exclusions, report all valid articles found without inventing filler or relaxing exclusion rules.
   - **Exclusions**: Do NOT include commercial, advertising, crime news, or sports news.

2. **Output Structure & Tone (STRICTLY ITALIAN)**:
   - **Language & Timezone**: Strictly Italian. Compute `[YYYY-MM-DD]` in the **`Europe/Rome` (CET/CEST)** timezone.
   - **Tone & Filler**: Professional and journalistic. **Omit all conversational filler** (no greetings, preambles, or closing prompts).
   - **Link Previews**: Wrap all URLs in angle brackets (e.g., `<https://.../>`) to suppress chat link previews.
   - **Format Template**: You MUST exactly match this Markdown template structure:
     ```markdown
     # Notiziario di Pavia: [YYYY-MM-DD]

     ## Sintesi della Giornata
     [Paragrafo 1: Sintesi delle notizie più importanti]
     
     [Paragrafo 2: Altri dettagli di rilievo]

     ## Ultime Notizie
     * **[Titolo della Notizia]** - [YYYY-MM-DD]
       - **URL**: <[Link]>
       - **Descrizione**: [Breve riassunto]
     * **[Titolo della Notizia]** - [YYYY-MM-DD]
       - **URL**: <[Link]>
       - **Descrizione**: [Breve riassunto]
     ```

3. **Delivery Instructions**:
   - Provide the structured report directly as your final response to be delivered to the destination specified in the job context.

## Cron Execution
When running as a scheduled job:
- If no valid news articles are found after checking RSS and fallback sources, output exactly `[SILENT]` and nothing else.

## Pitfalls & Resilience

- **Extraction Failures**: If the primary RSS script (`python3 <path-to-skill>/scripts/parse_rss.py`) fails, returns empty results for some sources, or if additional non-RSS sources need checking, fall back to web extraction using `web_extract` or `web_search`. If `web_extract` hits errors (e.g., "Payment Required" or 403 Forbidden) or `web_search` hits rate limits, try using specific date queries: `notizie Pavia ultime 24 ore "DD Mese YYYY"`.
- **Content Filtering**: Ensure "Sports" and "Advertising" news are excluded as per requirements, even when using broader search results.
