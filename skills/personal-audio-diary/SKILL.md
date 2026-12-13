---
name: personal-audio-diary
description: "Use when processing, correcting, and formatting entries for the user's personal diary from either plain text messages or voice notes (including Hermes STT transcriptions), especially when triggered by phrases like 'Aggiungi al mio diario', 'Segna nel diario', 'Nota per il diario', or 'Add to my diary'. Handles optional STT transcription errors, structures monthly log entries, and maintains durable facts."
version: 1.4.0
author: Rainbowbreeze
license: MIT
metadata:
  hermes:
    tags: [diary, text, transcription, voice-notes, personal]
    category: rainbowskills
required_environment_variables:
  - name: BRAIN_PERSONALDIARY_PATH
    prompt: Personal Diary folder in the BRAIN knowledge repository 
    help: Define where the personal diary notes folder should be, generally /opt/data/BRAIN/personal-diary
    required_for: full functionality
---

# Personal Diary Processing & Management

## Overview
This skill guides the processing of Alfredo's personal diary, accepting **both plain text messages and voice notes**. Because Hermes transcribes incoming audio via local speech-to-text (STT) and forwards the resulting text through the normal message queue, the agent cannot always reliably tell whether an entry was typed or spoken. To preserve strict privacy, all transcription and processing remain local. The primary goal is to turn incoming entries — whether clean written text or raw, phonetically distorted STT transcriptions — into accurate, polished Italian diary entries while updating chronological monthly logs and extracting durable life facts.

## When to Use
- When Alfredo sends a diary entry as **plain text, a voice message, or an STT-transcribed message** (with or without a gateway voice-message marker), including explicit trigger phrases such as *"Aggiungi al mio diario"*, *"Segna nel diario"*, *"Nota per il diario"*, or *"Add to my diary"* (or requests targeting both the diary and another pillar, e.g., *"Aggiungi al diario e alla wiki"*).
- When Alfredo asks "Puoi processare queste note?" or similar "catch-up" requests without explicitly providing the content (implying earlier text messages or gateway-transcribed voice notes are waiting to be logged).
- When reviewing, updating, or maintaining the personal diary directory structure under `${BRAIN_PERSONALDIARY_PATH}/`.
- When updating `${BRAIN_PERSONALDIARY_PATH}/life_facts.md`.
- **Non-diary inputs:** If a message (text or voice note) targets *only* another pillar (e.g., *"Aggiungi alla wiki"*), do **not** write to any diary files (skip Section 6). You may still reuse Sections 4 and 5 (phonetic decoding and local transcription fallback) when STT cleanup or audio recovery is needed before handing the text off to the target skill.

## Workflow & Guidelines

**Input-Agnostic Rule:** Because Hermes passes STT output into the normal text queue, do **not** rely on distinguishing voice notes from typed text unless an explicit signal is present (e.g., a gateway marker such as `[The user sent a voice message~ Here's what they said: "..."]`, an empty-text placeholder, a cached `.ogg` file, or obvious phonetic STT distortions). Run both typed text and transcribed audio through the same diary workflow, and apply audio/STT-specific rules (Sections 4, 5, 8, and 9) **only when those signals are present** — never over-correct or rewrite clean, intentional text.

### 1. Verification of Original Input
- Always include the resolved date and the original input text (the user's typed text or raw STT transcript; if Hermes wrapped it in a voice-message marker, quote the inner text verbatim) at the very beginning of your response for the user's verification.
- Format the date and original input like this:
  **Data Rilevata:** [YYYY-MM-DD] (e.g. "Mercoledì, 24 Agosto 2026")
  > «[Original Input / Raw Transcription Text]»
- Keep the quoted original input verbatim in your response, and strip any leading routing command phrase (e.g., *"Aggiungi al mio diario:"*, *"Segna nel diario:"*, *"Aggiungi al diario e alla wiki:"*) from the polished/saved diary text.
- **If the input needed phonetic decoding, grammar/typo correction, or translation into Italian** (typical of STT transcripts or non-Italian messages), provide the polished Italian interpretation right below the quote. Example:
  *(Interpretazione corretta: «Ieri siamo stati a Torino...»)*
- **If the input is already clean, coherent Italian** (needing no changes beyond optionally stripping a leading routing phrase), preserve the user's wording and **omit** the redundant `*(Interpretazione corretta: ...)*` line.

### 2. Tone and Style
- **Realistic & Professional**: Maintain a warm but grounded and professional tone. 
- **Substance over Validation**: Avoid effusive praise or "hyped" language (e.g., "brilliant insight", "incredibly smart move"). Focus on the content of the reflection rather than exaggerated validation.
- **Conciseness**: Keep interpretations and context descriptions focused and substantive.

### 3. State Recovery (Handling catch-up requests)
If the user asks to "process these notes" but no new notes are in the immediate turn:
- **Check Gateway Logs**: Run `strings ${HERMES_HOME}/logs/gateway.log | grep "inbound message"` to identify recent timestamps of received messages.
- **Search Sessions**: Use `session_search()` with recent queries or date-based terms to find recent text messages or transcribed voice notes that might have been received but not yet written to the logs (often due to mid-turn interruptions).
- **Verify Files**: Cross-reference the found notes with the latest entries in `${BRAIN_PERSONALDIARY_PATH}/logs/YYYY-MM.md` to ensure you don't create duplicates.
- **Gateway Errors**: If voice notes fail to reach the agent, check `${HERMES_HOME}/logs/gateway.log` for "unpack" errors. See [references/gateway-log-recovery.md](references/gateway-log-recovery.md) and [references/gateway-transcription-error-unpack.md](references/gateway-transcription-error-unpack.md).

### 4. Phonetic Decoding of STT Anomalies (When Applicable)
Apply this step **only when the input shows signs of STT transcription** (such as a gateway voice-message marker, missing/odd punctuation, or nonsensical/phonetically distorted Italian words). If the message reads as clean, coherent text, preserve intentional words, names, and slang as written (e.g., do not rewrite a real person named "Domenico" into "domenica" when the sentence already makes sense).

Local STT transcription models frequently produce phonetic misspellings of names, places, and cultural references in Italian. When those anomalies appear, actively cross-reference them:
- **Names / Brands / Artists / Nicknames:** Look up context (e.g. "egie restolidese" -> "Elio e le Storie Tese", "Cloudy" -> "i fiati" or "i flauti", "Fighters" -> "Foo Fighters", "le parche" / "parche" -> "I Pachi", which is the nickname of Simone and Eleonora, "l'evo" -> "Leo", "avrò anche venire salita, sarà Giuliani" -> "sia venuta anche Sara Giuliani").
- **Locations / Events / Landmarks:** Search for matching local events, landmarks, or news (e.g. "atturino al Concerto dei Rockie mille" -> "a Torino al concerto dei Rockin' 1000", "fiumi alticino" -> "fiume Ticino", "ponte delle parche" -> "Ponte delle Barche", "grillo bar" -> "Grillo Verde", "Trascini" -> "[Teatro] Fraschini", "canottieri" -> "Canottieri").
- **Common Words / Expressions:** Pay attention to phonetic mishearings of everyday vocabulary:
  - "rifuso" -> "rifugio" (in the context of friends meeting up at a regular spot)
  - "pirra" -> "birra"
  - "picañha" -> "picanha" (Brazilian beef cut)
  - "lucidori" or "cintori" -> "genitori"
  - "figura di pigmento" -> "figura di riferimento"
  - "un volo" -> "un ruolo"
  - "donate" -> "tornati"
  - "entrare al pene" -> "entrare al pelo" (fitting perfectly/exactly in an angle or space)
  - "lignine" or "vigine" -> "glicine" (wisteria climbing plant) or "confine" (border) / "vicino" (neighbor)
  - "comiriccio" -> "pomeriggio" (afternoon)
  - "dopo paura" -> "dopo un'ora" (after an hour)
  - "l'olio è un punto" -> "non in un punto" (not in a point)
  - "sopra il dubbio" -> "sopraffatto dal sonno" (overcome by sleep)
  - "16 centimetri" -> "16 millimetri" (when discussing domestic garden irrigation tubes, where centimeter ranges are unrealistic)
  - "sornata" -> "giornata" (day)
  - "costino" -> "Costantino" (neighbor's name)
  - "al tornegu' un chiaro" -> "Antonello e Chiara" (neighbors' names)
  - "sabbono" -> "sabato" (Saturday)
  - "Domenico" -> "domenica" (Sunday - watch for context where the day is personified or misheard as a name)
  - "10 giorni super braccia" -> "10 ore sulle braci" (10 hours on the coals - contextual for BBQ/slow-cooking)
  - "fenmentino inudile" -> "filmettino inutile" (useless little movie)
  - "pur et pork" -> "pulled pork"
- **Verification Rule:** Always ask or check facts (using local search tools or past session context) if a segment sounds nonsensical or out of context.

### 5. Local Transcription Fallback (Plan B — Audio Only)
Run this fallback **only** when there is evidence of an untranscribed voice note (never for normal text messages) — specifically if the gateway logs show "The user sent a message with no text content", an audio attachment arrived without text, or no transcription is found in `session_search()` for a recent voice note:
1. **Locate the Audio**: Check `${HERMES_HOME}/audio_cache/` for the most recent `.ogg` file (`ls -ltr ${HERMES_HOME}/audio_cache/ | tail`).
2. **Local Inference**: Use `execute_code` to run `faster_whisper` (which is installed in the environment) on the file. Use `model_size="base"` for a balance of speed and accuracy.
3. **Merge & Process**: Once the transcript is obtained, proceed with the standard polishing and logging workflow.

### 6. File Updates and Structure
The personal diary lives in `${BRAIN_PERSONALDIARY_PATH}/`. Every new entry requires:

#### Monthly Log (`logs/YYYY-MM.md`)
Append the entry under the correct date. 

**Date Resolution Fallback Hierarchy:**
1. **Explicit Dates**: Use explicit dates mentioned in the text (e.g., "ieri", "il 5 ottobre").
2. **Context**: Use context from previous related notes via `session_search()`.
3. **Midnight Boundary**: If system time is 00:00 - 04:00 AM, treat "oggi" or "stasera" as yesterday.
4. **Ask User**: If ambiguity remains, stop and explicitly ask the user for the correct date *before* writing.

**Standard Template for Log Entries (`${BRAIN_PERSONALDIARY_PATH}/logs/YYYY-MM.md`):**
```markdown
## [YYYY-MM-DD] [Optional Day of Week]

**[HH:MM]** 
> «[Original Input / Raw Transcription Text]»
*(Interpretazione corretta: «[Polished Italian Text]»)*

[Context, reflection, or summary of the entry]

![[Optional Image Description]](../images/YYYY/YYYYMMDD-nome-breve.ext)
```

- **When the input was corrected, phonetically decoded, or translated into Italian:** keep the original raw input verbatim in `> «...»`, and put the polished, routing-phrase-stripped Italian text in `*(Interpretazione corretta: «...»)*`.
- **When the input is already clean Italian:** strip only any leading routing command phrase, place the user's exact text in `> «...»`, and omit the redundant `*(Interpretazione corretta: ...)*` line.

#### Image Attachments (`images/`)
If the user uploaded/attached an image, save it completely unmodified (no AI processing, no visual edits):
- Inquire/extract the current date: `YYYYMMDD`.
- Infer a short, hyphenated, descriptive name in Italian (e.g., `visita-reggia-di-venaria`, `cena-famiglia`) strictly from the accompanying transcription/text notes of that session—never use AI vision models on the image itself.
- Rename and copy/move the image to `${BRAIN_PERSONALDIARY_PATH}/images/YYYY/YYYYMMDD-nome-breve.ext` (where `YYYY` is the current year, maintaining the original extension).
- Add a standard markdown link to the image in the monthly log under the entry (e.g., `![[Descrizione breve]](../images/YYYY/YYYYMMDD-nome-breve.ext)`).

#### Life Facts (`life_facts.md`)
Check if any *durable, long-term facts* emerged. Extract and append them. (Note: This skill itself only writes to `${BRAIN_PERSONALDIARY_PATH}/` and must keep strictly private diary reflections and personal facts out of the LLM Wiki. However, this does **not** block the agent from also invoking `llm-wiki` on the same entry (text or voice note) for community-relevant facts — such as events, conferences, meetings, people, and action items — when the user explicitly requests both pillars or confirms a multi-pillar update.)

**Standard Template for `${BRAIN_PERSONALDIARY_PATH}/life_facts.md`:**
```markdown
# Personal Life Facts

## 📋 Informazioni Personali e Abitudini
- [YYYY-MM-DD] [Fact details, e.g., Uses Proxmox/Ollama for local AI]

## 👥 Persone e Relazioni
- [YYYY-MM-DD] [Fact details, e.g., Emanuele has two kids]

## 🎯 Obiettivi e Decisioni
- [YYYY-MM-DD] [Fact details, e.g., Started focusing on 'Consapevolezza Genitoriale']

## 📈 Cronologia dei Cambiamenti di Stato
- [YYYY-MM-DD] [Significant daily milestone]
```

### 7. Privacy & Test Session Cleanup (Hygiene)
When Alfredo runs tests (voice or text) or requests a privacy-based cleanup of a session or test messages ("cancella le memorie", "non lasciare tracce", etc.), execute a thorough purge of all transient traces:
- **Audio Cache:** If any exist (applicable to voice-note tests), scan `${HERMES_HOME}/audio_cache/` for recently created `.ogg` files (e.g. within the hour or linked to the session) and delete them.
- **Log Files:** Scan `${HERMES_HOME}/logs/agent.log`, `${HERMES_HOME}/logs/gateway.log`, and `${HERMES_HOME}/logs/errors.log`. Replace any lines containing the active test `session_id` or exact text/transcript substrings of test messages with `[LOG ENTRY REDACTED FOR PRIVACY]`.
- **Database Messages:** Open `${HERMES_HOME}/state.db` using Python's `sqlite3` module. Locate the messages for the test session in the `messages` table and delete them (FTS search indexes will be automatically updated by SQLite triggers).

### 8. Whisper Hallucinations (Silent/Low Audio)
When a voice message is silent, contains only sighs, breathing, or background noise, the local Whisper model frequently hallucinates specific fixed Italian phrases (which arrive as normal text in the queue):
- *«Sottotitoli e revisione a cura di QTSS»*
- *«Sottotitoli creati dalla comunità Amara.org»*
- **Handling:** If the incoming text matches these phrases exactly (with no surrounding diary content), do NOT treat it as actual user input. Address it humorously and politely as a known Whisper hallucination due to silence or background noise, ask the user if they'd like to repeat, and log the event as a system/silent test rather than an actual diary entry.

### 9. Accidental / Ultra-short Inputs & Fragment Merging
Sometimes Alfredo might accidentally record a voice note on Discord (pressing the record button and lifting his finger immediately) or send a cut-off message. Because short **typed** messages can be completely valid diary entries — and audio arrives as text — apply this rule conservatively:
- **Rule for Accidental Inputs**: Treat an input of **no more than 6 words** (ultra-short) as an accidental recording/message **only** when it contains no meaningful diary content, complete thought, mood, fact, narrative fragment, or explicit routing command with content (e.g., just a stray greeting, filler/noise, or a single clipped word — especially when accompanied by a voice-message marker). Do **not** discard short, intentional entries that express a complete thought or fact (e.g., *"Oggi sono davvero stanco"*, *"Giornata pesante ma produttiva"*) or carry an explicit routing command plus content (e.g., *"Aggiungi al diario: giornata fantastica"*, *"Aggiungi alla wiki: incontrato Marco"*). A bare routing phrase with no content (e.g., *"Aggiungi al mio diario"*) should still be treated as an incomplete fragment (wait/ask for the content) or accidental input.
- **Handling of Accidental Inputs**: Ignore these inputs completely. Do not write them to the monthly logs, do not update `life_facts.md`, and do not save any associated files. If appropriate, politely and briefly acknowledge that the message/recording looked too short or accidental, and invite the user to resend or continue if it was intentional.
- **Rule for Fragmented / Cut-off Messages**: If an ultra-short message (voice or text) contains an incomplete sentence or narrative hook (e.g., "martedì l'ho passato praticamente a...", "volevo dirti che...") and the user immediately follows up with a continuation message (often beginning with "Dicevo che...", "Stavo dicendo...", "Sì, ..."), do NOT treat them as separate or ignorable events.
- **Handling of Fragmented Messages**: Hold the first fragment in context. Once the continuation is received, **merge** both inputs, provide a single clean/polished Italian entry (adding `*(Interpretazione corretta: ...)*` only if decoding/correction/translation was needed), and record them together under a single, unified log entry for that day. This keeps the monthly diary cohesive and preserves the original narrative flow.

## Common Pitfalls
1. **Failing to include the original input:** The user needs to verify the original text or raw transcript to spot any misunderstanding or STT error. Always supply it in your response.
2. **Accepting nonsensical STT transcriptions literally — or over-correcting clean text:** Phonetically decode and correct distorted Italian words when STT anomalies appear, but preserve clean, coherent text without unnecessary rewrites or redundant `*(Interpretazione corretta: ...)*` lines.
3. **Assuming every input is a voice note (or ignoring plain text):** Hermes passes STT output through the normal text queue, so accept both typed text and transcribed audio through the same workflow and trigger audio-specific steps (Sections 4, 5, 8, and 9) only when the input shows those signals.
4. **Blindly trusting system time:** Do not automatically log entries under today's date. Always apply the Date Resolution Fallback Hierarchy to ensure the entry is placed on the actual day the events occurred.
5. **Writing too much narration:** Keep the conversation concise, warm, emotionally intelligent, but focused. Alfredo prefers a direct and professional tone.

## Verification Checklist
- [ ] Resolved date and original input (typed text or raw STT transcript) included at the start of the response.
- [ ] Leading routing phrase stripped from the saved/polished entry; `*(Interpretazione corretta: ...)*` included only when the input required decoding, correction, or translation into Italian.
- [ ] Log entry appended to the correct `${BRAIN_PERSONALDIARY_PATH}/logs/YYYY-MM.md` file following the template (skipped if the input targeted only another pillar).
- [ ] Durable facts extracted to `${BRAIN_PERSONALDIARY_PATH}/life_facts.md` following the template (if applicable).
- [ ] If the entry also targets (or was confirmed for) the Community Wiki, the cleaned/polished text's community-relevant facts were handed off to `llm-wiki` (in English), without copying strictly private diary reflections.
