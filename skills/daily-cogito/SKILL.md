---
name: daily-cogito
description: "Use this skill when the user wants to extract wisdom or add a new thought (from a text snippet or a YouTube video) to their archive, or when they ask to retrieve a random thought or wisdom from the archive."
author: Rainbowbreeze
license: MIT
version: 1.1.0
metadata:
  hermes:
    tags: [wisdom, thoughts, youtube, archive, rainbowskills]
    category: rainbowskills
required_environment_variables:
  - name: BRAIN_WISDOMDB_PATH
    prompt: Where should the thoughts archive be stored?
    help: Absolute path to the JSON file where the thoughts are stored.
    required_for: full functionality
---

# Daily Cogito

This skill manages an archive of thoughts. It can add thoughts from a provided text snippet or a YouTube video, summarizing them into key topics and extracting any aphorisms or quotes. It also allows retrieving a random thought from the archive.

## Trigger Conditions
Use this skill when:
- The user asks to extract wisdom from a text or a YouTube video.
- The user asks to add a thought from text.
- The user asks to add a thought from a YouTube URL.
- The user asks to retrieve a random thought.

## Workflow for Adding a YouTube Video
1. **Check if Already Added**: First, dynamically resolve `<path-to-skill>` relative to the installed skill directory and check if the video is already in the archive by running `python3 <path-to-skill>/scripts/manage_archive.py --action check --url "<VIDEO_URL>"`. If the script returns `EXISTS`, inform the user that the video is already in the archive and abort the workflow. If it returns `NOT_FOUND`, proceed to the next step.
2. **Summarize Video**: Delegate summarization to the YouTube/video summarization skill or transcript tool configured in the harness (e.g., `youtube-video-summarizer`). If no video summarization skill/tool is available or extraction fails, stop immediately and inform the user clearly instead of guessing the video content. Instruct it to extract exactly five key topics and any aphorisms or quotes from philosophers or authors (detailed, but concise).
3. **Present for Review**: Present the draft using this Markdown template:
   ```markdown
   ### Temi Principali
   1. **[Tema 1]**: [Sintesi]
   2. **[Tema 2]**: [Sintesi]
   3. **[Tema 3]**: [Sintesi]
   4. **[Tema 4]**: [Sintesi]
   5. **[Tema 5]**: [Sintesi]

   ### Citazioni e Aforismi
   - *"[Citazione]"* — [Autore]
   ```
4. **Ask for Confirmation**: Ask the user for confirmation to store it, cancel, or edit before saving. Wait for the user's reply.
5. **Store Thought**: Once approved or modified by the user, prefer passing multiline/quoted content safely via `--body-file` (or stdin `--body-file -`) rather than raw shell-quoted `--body`:
   ```bash
   python3 <path-to-skill>/scripts/manage_archive.py --action add --body-file - --url "<VIDEO_URL>" <<'EOF'
   <FINALIZED_BODY>
   EOF
   ```
   Ensure `${BRAIN_WISDOMDB_PATH}` is set.
6. **Confirm Success**: Confirm success concisely to the user.

## Workflow for Adding Text
1. **Summarize Text**: Analyze the provided text and summarize it into exactly five key topics plus any aphorisms or quotes.
2. **Present for Review**: Present the draft using the same Markdown template as Step 3 above (`### Temi Principali` + `### Citazioni e Aforismi`).
3. **Ask for Confirmation**: Ask the user for confirmation to store it, cancel, or edit before saving. Wait for the user's reply.
4. **Store Thought**: Once approved, dynamically resolve `<path-to-skill>` and pass the body via `--body-file -` (including `--url "<SOURCE_URL>"` if a URL was provided). Ensure `${BRAIN_WISDOMDB_PATH}` is set.
5. **Confirm Success**: Confirm success concisely to the user.

## Workflow for Retrieving a Random Thought
1. **Retrieve Thought**: Dynamically resolve `<path-to-skill>` relative to the installed skill directory and run `python3 <path-to-skill>/scripts/manage_archive.py --action random`. Ensure `${BRAIN_WISDOMDB_PATH}` is set.
2. **Present Thought**: Omit conversational filler and output strictly using this template (omitting the `Fonte` line if no URL is present; always wrapping URLs in angle brackets `<URL>` to suppress chat link previews):
   ```markdown
   [Body]

   **Fonte:** <[URL]>
   ```
