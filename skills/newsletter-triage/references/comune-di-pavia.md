# Newsletter Rule: Comune di Pavia (Notizie, Novità & Avvisi Singoli)

## Scope & Match
- **Match (Title or Sender)**: Sender is `Comune di Pavia` / `@comune.pv.it` / `@comune.pavia.it` **excluding** `bonetta@comune.pv.it` and **excluding** emails whose subject/title contains `"ViviPavia"`, OR subject/title contains `"Notizie dal Comune di Pavia"` / `"Novità dal Comune di Pavia"` (case-insensitive).
- **Covers**: Multi-item digests (`Notizie dal Comune di Pavia`, `Novità dal Comune di Pavia`) as well as single-topic alerts, notices, or special event announcements sent by Comune di Pavia with a custom subject (e.g., *"Attive le misure temporanee di primo livello..."*, *"Aspettando la Milano-Sanremo 2026"*).
- **Strict Scope**: Apply this rule **only** to matching Comune di Pavia emails (never to `La newsletter di ViviPavia`, `bonetta@comune.pv.it`, or unrelated newsletters — `bonetta@comune.pv.it` uses the standard email-only triage workflow without fetching linked pages).

## Special Handling

1. **Do Not Stop at the Email Preview**:
   - Each card in this newsletter shows only a short headline, a `Descrizione breve`, and a link to the full page on `comune.pavia.it`.
   - Depending on the issue layout, the article URL is attached either to **both the headline and a `"Scopri di più"` button**, or **only to the headline itself** (with no `"Scopri di più"` button).

2. **Extract Individual Article URLs**:
   - If the email was read from a spillover cache file and article URLs are not visible in the plain-text body, re-run the bundled helper script with `--include-links` (dynamically resolving `<path-to-skill>` relative to the installed skill directory):
     ```bash
     python3 <path-to-skill>/scripts/extract_messages.py --file "<spillover-file>" --include-links
     ```
   - In `--- LINKS ---`, individual items appear merged as `[Titolo Notizia | Scopri di più]`, as `[Scopri di più]`, or directly as `[Titolo Notizia]` when no button is present.

3. **Fetch Only Individual News Articles or Event Pages**:
   - Open and read the full web page for each item using `web_extract` (or the harness's web-fetching tool), following any Mailchimp click-tracking redirect (e.g., `list-manage.com/track/click`) to the final `comune.pavia.it` page (typically under `/novita/notizie/...`, `/novita/avvisi/...`, `/novita/comunicati/...`, or `/vivere-comune/eventi/...`).
   - Do **not** fetch the same item twice (headline + button).
   - Do **not** fetch non-article links such as:
     - `"Vai a tutte le novità"` (`comune.pavia.it/novita`)
     - `"Vai a tutti gli eventi"` (`comune.pavia.it/vivere-pavia`)
     - `"Vedi email nel browser"` *(use this only for the `Versione web` metadata field)*
     - Homepage (`comune.pavia.it/`)
     - Preference / unsubscribe links (`list-manage.com/profile`, `list-manage.com/unsubscribe`)

4. **Summarize Using the Full Page Content**:
   - Present each fetched news article as one of the topics under `#### Argomenti discussi` in the newsletter's Italian triage summary.
   - Extract **4 to 6 concrete takeaways** from the full page content.
   - **Always** include the clickable final canonical article URL wrapped in angle brackets (`<https://...>`) rather than a Mailchimp tracking redirect URL.

5. **Fallback on Fetch Failure**:
   - If a specific linked article page fails to load (e.g., 404, timeout, or access error), do not halt the entire triage.
   - Fall back to the short headline and `Descrizione breve` from the email for that item, keep its `<URL>`, and note briefly that the linked page could not be retrieved.
