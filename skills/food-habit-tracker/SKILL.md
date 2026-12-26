---
name: food-habit-tracker
description: "Use when the user shares a food photo, describes a meal in text or voice (e.g., 'Segna nei pasti', 'Ho mangiato...', 'Log this meal', 'Track this food'), or asks for a weekly food summary. Identifies dishes and ingredients and logs them in Italian to weekly files under ${BRAIN_FOODTRACKER_PATH}."
version: 1.2.0
author: Rainbowbreeze
license: MIT
metadata:
  hermes:
    tags: [nutrition, habits, vision, tracking, logging, rainbowskills]
    category: rainbowskills
required_environment_variables:
  - name: BRAIN_FOODTRACKER_PATH
    prompt: "Where can I store food habit tracking files?"
    help: "Folder in the BRAIN knowledge repository, generally /opt/data/BRAIN/food-tracker"
    required_for: full functionality
---

# Food Habit Tracker

## Overview
This skill maintains an objective weekly food log in Italian under `${BRAIN_FOODTRACKER_PATH}/` from meal photos or text/voice descriptions, using a deterministic, stdlib-only CLI script (`scripts/log_meal.py`).

## When to Use
- When the user uploads a photo of a meal or snack.
- When the user describes what they ate in text or voice (e.g., *"Segna nei pasti"*, *"Ho mangiato..."*, *"Log this meal"*, *"Track this food"*).
- When the user asks for a summary of their eating habits for the current week or a past week (e.g., *"Come ho mangiato questa settimana?"*, *"Weekly food summary"*).
- **Scope:** This skill writes objective nutritional logs strictly inside `${BRAIN_FOODTRACKER_PATH}/`.

## Logging Workflow

> [!IMPORTANT]
> **Always use `scripts/log_meal.py`** to write entries. Do **not** edit weekly Markdown files manually and do **not** modify the skill scripts. Because you may be invoked from any working directory, dynamically resolve `<path-to-skill>/scripts/log_meal.py` before running it.

Follow these steps in order:

1. **Verify `${BRAIN_FOODTRACKER_PATH}`:**
   - Ensure `${BRAIN_FOODTRACKER_PATH}` is set and non-empty. If missing, halt and ask the user to configure it.

2. **Identify the Meal & Ingredients (in Italian):**
   - **If a photo was uploaded:** Call `vision_analyze(image_url=..., question="Identifica i piatti principali, gli ingredienti visibili e le porzioni approssimative in italiano.")`. If image quality is too low to identify the dish reliably, ask the user for clarification instead of guessing. **Fallback:** If `vision_analyze` is unavailable or returns an error, report the issue clearly and ask the user to briefly describe the meal in text so it can still be logged.
   - **If text or voice description:** Extract a concise Italian meal summary and individual menu items. If portion sizes are missing and meaningful for the entry, ask briefly before finalizing.
   - **Nutritional metrics:** Include estimated calories/macros via `--notes` **only** when the user explicitly requests nutritional metrics.

3. **Resolve Date, Time, and Meal Type:**
   - **Explicit date/time:** If the user states when they ate (e.g., *"pranzo di ieri"*, *"cena di martedì"*), resolve the exact ISO 8601 datetime (`YYYY-MM-DDTHH:MM:SS`) against the live system date and pass `--date` (plus `--meal-type` if stated).
   - **Deferred / ambiguous photo uploads:** Chat platforms often strip EXIF metadata. If a photo arrives without context at an unusual time (e.g., 03:00 or 16:00), **ask the user to confirm the meal date/time and meal type** before logging instead of blindly trusting the file modification time.
   - **Default meal-type windows (`Europe/Rome`):** `05:00–10:30` → `Colazione`, `12:00–14:30` → `Pranzo`, `19:00–22:30` → `Cena`, otherwise `Snack`.

4. **Execute `scripts/log_meal.py` (stdlib only — always use `python3`):**
   - **Text-only meal:**
     ```bash
     python3 <path-to-skill>/scripts/log_meal.py \
       --summary "Pasta al pomodoro e insalata mista" \
       --item "Pasta al pomodoro" \
       --item "Insalata mista" \
       --meal-type "Pranzo" \
       --date "2026-12-18T13:15:00"
     ```
   - **Photo meal (extracts EXIF timestamp from JPEG/PNG/WebP/TIFF via stdlib, falling back to file modification time):**
     ```bash
     python3 <path-to-skill>/scripts/log_meal.py \
       --image "<path-to-image>" \
       --summary "Risotto ai funghi porcini" \
       --item "Risotto ai funghi porcini" \
       --notes "Porzione media"
     ```
   - Omit `--meal-type`, `--date`, `--image`, `--item`, or `--notes` when not applicable.
   - If the script exits non-zero, read `stderr` and report the exact error to the user.

5. **Confirm Concisely:**
   - Reply in the user's language with a brief, neutral confirmation (date/time, meal type, and logged items). Do not dump raw JSON or add judgmental commentary.

## Weekly Summary Workflow
When the user asks for a food summary (current week or a specific past week):

1. Compute the target ISO week (`YYYY-Www`) using live system date in `Europe/Rome`.
2. Read `${BRAIN_FOODTRACKER_PATH}/YYYY-Www.md`. If the file does not exist or has no entries, inform the user plainly and stop.
3. Respond in **Italian** using this exact template (omit conversational filler):

```markdown
## Riepilogo Alimentare — Settimana [WW] ([YYYY])

- **Pasti registrati:** [Totale] ([Colazioni], [Pranzi], [Cene], [Snack])
- **Giorni coperti:** [Elenco breve o conteggio]

### Osservazioni Principali
- [Pattern oggettivo 1, es. frequenza di pasti fatti in casa / fuori]
- [Pattern oggettivo 2, es. varietà di verdure, proteine, carboidrati]

### Dettaglio Giornaliero
- **[YYYY-MM-DD]:** [Riepilogo sintetico dei pasti del giorno]
```

## Common Pitfalls
1. **Hardcoding skill paths:** Never assume a fixed profile directory like `/opt/data/profiles/...`; always resolve `<path-to-skill>/scripts/log_meal.py` dynamically.
2. **Stripped EXIF on chat uploads:** Discord and messaging apps usually strip EXIF metadata from images, so `image_utils.py` falls back to file modification time. Ask the user when upload time looks deferred.
3. **Container timezone mismatch:** Containers often run in UTC; keep `--timezone Europe/Rome` (the script default) so meal-type windows and ISO week rollovers match local Italian time.
4. **Manual edits to weekly files:** Always append through `scripts/log_meal.py` to preserve UTF-8 encoding, ISO week filenames (`YYYY-Www.md`), and consistent entry formatting.

## Verification Checklist
- [ ] Meal items identified cleanly in Italian (via `vision_analyze` for photos, or extracted from text/voice).
- [ ] Date/time and meal type resolved accurately (asked user if a photo upload looked deferred or ambiguous).
- [ ] Entry appended via `scripts/log_meal.py` to `${BRAIN_FOODTRACKER_PATH}/YYYY-Www.md` with exit code `0`.
- [ ] Concise, objective confirmation sent to the user (no raw JSON dump).
