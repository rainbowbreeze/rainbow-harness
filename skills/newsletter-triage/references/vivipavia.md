# Newsletter Rule: La newsletter di ViviPavia

## Scope & Match
- **Match (Title)**: Subject/title contains `"ViviPavia"` (case-insensitive).
- **Strict Scope**: Apply this rule **only** to `La newsletter di ViviPavia` emails.

## Special Handling

1. **Extract All Event URLs**:
   - Do **not** stop at the `Descrizione breve` shown inside the email body.
   - Extract the destination URL for every event card (`[Titolo | Scopri di più]`, `[Scopri di più]`, or `[Titolo]`).
   - If the email was read from a spillover cache file and event URLs are not visible in the plain-text body, re-run the bundled helper script with `--include-links` (dynamically resolving `<path-to-skill>` relative to the installed skill directory):
     ```bash
     python3 <path-to-skill>/scripts/extract_messages.py --file "<spillover-file>" --include-links
     ```
   - Do **not** treat non-event links/buttons as events:
     - `"Vai a tutti gli eventi"` (`comune.pavia.it/vivere-pavia`)
     - `"Vedi email nel browser"` *(use this only for the `Versione web` metadata field)*
     - Homepage (`comune.pavia.it/`)
     - Preference / unsubscribe links (`list-manage.com/profile`, `list-manage.com/unsubscribe`)

2. **Open and Read Every Event Page**:
   - For each event (you may skip fetching pages for events whose end date has already passed relative to the current date), open and read the full web page using `web_extract` (or the harness's web-fetching tool), following any Mailchimp click-tracking redirect (e.g., `list-manage.com/track/click`) to the final `comune.pavia.it/vivere-comune/eventi/...` page.
   - Do **not** fetch the same event twice (headline + button).
   - Extract key practical details from the full page: **luogo (`Dove`)**, **costo (`Costo` / gratuito)**, target audience (`A chi è rivolto`), and main program highlights.

3. **Sort Chronologically by Date**:
   - Under `#### Argomenti discussi`, list all events **strictly in chronological order by start date** (and by start time within the same day).
   - Group single-day events under their date heading (e.g., `**17 Dicembre 2026**`, `**18 Dicembre 2026**`) in ascending chronological order.
   - Group multi-day/ongoing exhibitions or festivals under `**Eventi in corso e su più giorni**`, also sorted chronologically by start date.

4. **Compact Enriched Format (1–2 Lines per Event)**:
   - This rule overrides the standard 4–6 bullets per topic so a 20+ event newsletter stays scannable.
   - For each event, write a concise Italian bullet including title, category, date/time, location, cost (when specified), key details from the full page, and **always** include the clickable final canonical URL wrapped in angle brackets (`<...>`):
     - `**[Titolo evento]** (*[Categoria]*, [Quando/Orario] — *[Luogo]*, *[Costo]*) — [1–2 frasi con i dettagli salienti dalla pagina]. <[URL]>`

5. **Fallback on Fetch Failure**:
   - If an event page returns `"Accesso negato"` (typical on `comune.pavia.it` once an event expires), 404, timeout, or another fetch error, do not halt the triage.
   - Fall back to the `Descrizione breve` from the email for that event, keep its `<URL>`, and note briefly that the detail page was unavailable.
