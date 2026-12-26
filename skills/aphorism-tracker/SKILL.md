---
name: aphorism-tracker
description: "Save text or image quotes and aphorisms to the BRAIN, or retrieve a random saved quote. Use this skill when the user shares a quote/aphorism to store or asks for a random quote."
version: 1.3.0
author: Rainbowbreeze
license: MIT
metadata:
  hermes:
    tags: [aphorisms, wisdom, rainbowskills]
    category: rainbowskills
required_environment_variables:
  - name: BRAIN_APHORISMS_PATH
    prompt: Folder to store aphorisms in the BRAIN knowledge repository
    help: Define where the aphorisms folder must be, generally /opt/data/BRAIN/aphorisms
    required_for: full functionality
---

# Aphorism Tracker Skill

Use this skill to process and save phrases, quotes, and aphorisms provided by the user.

## 1. Triggers
- **Save a quote:** When the user provides a quote/phrase in text or an image containing text, and indicates it should be saved or tracked.
- **Retrieve a random quote:** When the user asks for a random quote, aphorism, or phrase.

## 2. Processing Steps
1. **Environment & Bootstrapping Check**:
   - Verify `${BRAIN_APHORISMS_PATH}` is set and non-empty. If missing, stop immediately and ask the user to configure `${BRAIN_APHORISMS_PATH}` before continuing.
   - Ensure `${BRAIN_APHORISMS_PATH}/sources/` exists if saving an image (create it if absent). If `${BRAIN_APHORISMS_PATH}/aphorisms.json` does not exist yet, treat the existing archive as empty — the bundled script will create it automatically when saving.
2. **Extraction**:
   - **If text:** Identify the quote text, author(s), and source if provided.
   - **If dictated (voice transcript):** Carefully separate the actual quote from conversational wrappers (e.g., *"Save this quote..."*, *"Salva questa frase..."*). Fix missing punctuation, capitalization, and obvious speech-to-text misspellings before saving.
   - **If image:** Use the harness's image/vision reading capability to extract the text, identifying the quote and author(s), and clean up OCR artifacts or unexpected line breaks.
   - **OCR / Vision Fallback:** If no vision tool is available or the image text is illegible/ambiguous, do not guess — ask the user to confirm or type the quote text before saving.
3. **Translation**:
   - If the original quote is in a language other than Italian, translate it into Italian.
   - **Exception:** If the user explicitly instructs to keep the sentence in the original language, do not translate it.
4. **Deduplication**:
   - If `${BRAIN_APHORISMS_PATH}/aphorisms.json` exists, read it and compare the extracted/translated text against existing entries using semantic/fuzzy matching.
   - If a duplicate is found (matching meaning/key words), provide a brief message stating it's a duplicate, show the existing duplicate phrase, and DO NOT add it. No further explanation is needed.
5. **Image Handling (if applicable)**:
   - Generate a filename formatted as `YYYYMMDD-summary-of-the-aphorism.ext` (using the current date and a brief description of the quote).
   - Move or copy the provided image to `${BRAIN_APHORISMS_PATH}/sources/<filename>`.
6. **Save via Deterministic Script**:
   - Do **not** manually rewrite `${BRAIN_APHORISMS_PATH}/aphorisms.json`. Dynamically resolve `<path-to-skill>` relative to the installed skill directory and append atomically via `scripts/get_random_aphorism.py`:
     ```bash
     python3 <path-to-skill>/scripts/get_random_aphorism.py \
       --action add \
       --text "<EXTRACTED_OR_TRANSLATED_QUOTE>" \
       --author "<Author 1>" \
       --source "<Optional source context>" \
       --imagesrc "<Optional YYYYMMDD-summary-of-the-aphorism.ext>"
     ```
   - Repeat `--author` for multiple authors; omit `--author`, `--source`, or `--imagesrc` when not applicable. If the script exits non-zero, read `stderr` and report the failure clearly.
7. **Confirmation**:
   - Provide a very brief confirmation that the aphorism was added (e.g. "Frase aggiunta: "), and then the phrase. Do not display the parsed JSON data or explain the steps taken. Do not add comments or consideration on the added sentence.

## 3. Retrieving a Random Aphorism
When the user asks for a random aphorism:
1. Dynamically resolve `<path-to-skill>` relative to the installed skill directory and run (reads `${BRAIN_APHORISMS_PATH}/aphorisms.json` automatically):
   ```bash
   python3 <path-to-skill>/scripts/get_random_aphorism.py
   ```
2. Display the returned formatted text to the user exactly as it is outputted by the script (wrapping any URL in the `source` field in angle brackets, e.g., `<https://...>`, to suppress chat link previews). Do not add extra commentary.