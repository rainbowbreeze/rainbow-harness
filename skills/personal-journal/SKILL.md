---
name: personal-journal
description: "Use when processing, correcting, and formatting entries for the user's personal journal from either plain text messages or voice notes (including Hermes STT transcriptions), especially when triggered by phrases like 'Aggiungi al mio diario', 'Segna nel diario', 'Nota per il diario', 'Add to my journal', or 'Add to my diary'. Handles optional STT transcription errors, structures monthly log entries, and maintains durable facts."
version: 1.6.0
author: Rainbowbreeze
license: MIT
metadata:
  hermes:
    tags: [journal, diary, text, transcription, voice-notes, personal, rainbowskills]
    category: rainbowskills
required_environment_variables:
  - name: BRAIN_PERSONALJOURNAL_PATH
    prompt: Personal Journal folder in the BRAIN knowledge repository
    help: Define where the personal journal notes folder should be, generally /opt/data/BRAIN/personal-journal
    required_for: full functionality
---

# Personal Journal Processing & Management

## Overview
This skill guides the processing of the user's personal journal, accepting **both plain text messages and voice notes**. Because Hermes transcribes incoming audio via local speech-to-text (STT) and forwards the resulting text through the normal message queue, the agent cannot always reliably tell whether an entry was typed or spoken. To preserve strict privacy, all transcription and processing remain local. The primary goal is to turn incoming entries — whether clean written text or raw, phonetically distorted STT transcriptions — into accurate, polished Italian journal entries while updating chronological monthly logs and extracting durable life facts.

## When to Use
- When the user sends a journal entry as **plain text, a voice message, or an STT-transcribed message** (with or without a gateway voice-message marker), including explicit trigger phrases such as *"Aggiungi al mio diario"*, *"Segna nel diario"*, *"Nota per il diario"*, *"Add to my journal"*, or *"Add to my diary"*.
- When the user asks "Puoi processare queste note?" or similar "catch-up" requests without explicitly providing the content (implying earlier text messages or gateway-transcribed voice notes are waiting to be logged).
- When reviewing, updating, or maintaining the personal journal directory structure under `${BRAIN_PERSONALJOURNAL_PATH}/`.
- When updating `${BRAIN_PERSONALJOURNAL_PATH}/life_facts.md`.

## Workflow & Guidelines

**Input-Agnostic Rule:** Because Hermes passes STT output into the normal text queue, do **not** rely on distinguishing voice notes from typed text unless an explicit signal is present (e.g., a gateway marker such as `[The user sent a voice message~ Here's what they said: "..."]`, an empty-text placeholder, or obvious phonetic STT distortions). Run both typed text and transcribed audio through the same journal workflow, and apply audio/STT-specific rules (Sections 2 and 4) **only when those signals are present** — never over-correct or rewrite clean, intentional text.

Execute the steps below in order:

### 1. Environment Check & Bootstrapping
- Verify that `${BRAIN_PERSONALJOURNAL_PATH}` is set and non-empty. If missing, stop immediately and ask the user to configure `${BRAIN_PERSONALJOURNAL_PATH}` before continuing.
- Ensure `${BRAIN_PERSONALJOURNAL_PATH}/logs/` and `${BRAIN_PERSONALJOURNAL_PATH}/images/` exist (creating them if absent), and initialize `${BRAIN_PERSONALJOURNAL_PATH}/life_facts.md` using the template in Section 5 if it does not yet exist.

### 2. Input Guardrails (Hallucinations, Accidental Inputs & Fragment Merging)
Evaluate these guardrails **before** writing anything to disk:
- **Whisper Hallucinations (Silent/Low Audio)**: When a voice message is silent or contains only background noise, local Whisper models often emit fixed Italian phrases such as *«Sottotitoli e revisione a cura di QTSS»* or *«Sottotitoli creati dalla comunità Amara.org»*. If the incoming text matches these phrases with no surrounding journal content, do **NOT** treat it as a journal entry and do **NOT** write anything to `logs/` or `life_facts.md`. Reply briefly and politely noting it looked like an empty-audio Whisper hallucination and invite the user to repeat.
- **Accidental / Ultra-Short Inputs**: Treat an input of **no more than 6 words** as accidental **only** when it contains no meaningful journal content, complete thought, mood, fact, narrative fragment, or explicit journal command with content (e.g., a stray greeting, filler/noise, or a single clipped word — especially with a voice-message marker). Do **not** discard short intentional entries (e.g., *"Oggi sono davvero stanco"*, *"Giornata pesante ma produttiva"*) or explicit commands with content (e.g., *"Aggiungi al diario: giornata fantastica"*). Ignore accidental inputs completely without writing to disk, and briefly invite the user to resend if it was intentional.
- **Fragmented / Cut-Off Messages**: If a short message ends mid-sentence or with a narrative hook (e.g., *"martedì l'ho passato praticamente a..."*, *"volevo dirti che..."*) or is a bare routing phrase (*"Aggiungi al mio diario"*), hold it in context. When the user sends the continuation (e.g., *"Dicevo che..."*, *"Stavo dicendo..."*), **merge** both messages into a single polished Italian entry and record them together as one unified log entry.

### 3. State Recovery (Handling catch-up requests)
If the user asks to "process these notes" but no new notes are in the immediate turn:
- **Search Sessions**: Use `session_search()` with recent queries or date-based terms to find recent text messages or transcribed voice notes that might have been received but not yet written to the logs (often due to mid-turn interruptions).
- **Verify Files**: Cross-reference the found notes with the latest entries in `${BRAIN_PERSONALJOURNAL_PATH}/logs/YYYY-MM.md` to ensure you don't create duplicates.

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

### 5. File Updates and Structure
The personal journal lives in `${BRAIN_PERSONALJOURNAL_PATH}/`. Every new entry requires:

#### Monthly Log (`logs/YYYY-MM.md`)
Append the entry under the correct date. 

**Date Resolution Fallback Hierarchy:**
1. **Explicit Dates**: Use explicit dates mentioned in the text (e.g., "ieri", "il 5 ottobre").
2. **Context**: Use context from previous related notes via `session_search()`.
3. **Midnight Boundary**: If system time is 00:00 - 04:00 AM, treat "oggi" or "stasera" as yesterday.
4. **Ask User**: If ambiguity remains, stop and explicitly ask the user for the correct date *before* writing.

**Standard Template for Log Entries (`${BRAIN_PERSONALJOURNAL_PATH}/logs/YYYY-MM.md`):**
```markdown
## [YYYY-MM-DD] [Optional Day of Week]

**[HH:MM]** 
> «[Original Input / Raw Transcription Text]»
*(Interpretazione corretta: «[Polished Italian Text]»)*

[Context, reflection, or summary of the entry]

![Optional Image Description](../images/YYYY/YYYYMMDD-nome-breve.ext)
```

- **When the input was corrected, phonetically decoded, or translated into Italian:** keep the original raw input verbatim in `> «...»`, and put the polished, routing-phrase-stripped Italian text in `*(Interpretazione corretta: «...»)*`.
- **When the input is already clean Italian:** strip only any leading routing command phrase, place the user's exact text in `> «...»`, and omit the redundant `*(Interpretazione corretta: ...)*` line.

#### Image Attachments (`images/`)
If the user uploaded/attached an image, save it completely unmodified (no AI processing, no visual edits):
- Inquire/extract the current date: `YYYYMMDD`.
- Infer a short, hyphenated, descriptive name in Italian (e.g., `visita-reggia-di-venaria`, `cena-famiglia`) strictly from the accompanying transcription/text notes of that session—never use AI vision models on the image itself.
- Rename and copy/move the image to `${BRAIN_PERSONALJOURNAL_PATH}/images/YYYY/YYYYMMDD-nome-breve.ext` (where `YYYY` is the current year, maintaining the original extension).
- Add a standard markdown link to the image in the monthly log under the entry (e.g., `![Descrizione breve](../images/YYYY/YYYYMMDD-nome-breve.ext)`).

#### Life Facts (`life_facts.md`)
Check if any *durable, long-term facts* emerged. Extract and append them. This skill only writes inside `${BRAIN_PERSONALJOURNAL_PATH}/` and never copies private journal entries or personal facts to external stores.

**Standard Template for `${BRAIN_PERSONALJOURNAL_PATH}/life_facts.md`:**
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

### 6. Response Format & Tone
- Always start your reply with the resolved date and the original input text verbatim (if Hermes wrapped it in a voice-message marker, quote the inner text verbatim), stripping any leading routing command phrase (e.g., *"Aggiungi al mio diario:"*, *"Segna nel diario:"*, *"Nota per il diario:"*, *"Add to my journal:"*) from the polished/saved text:
  ```markdown
  **Data Rilevata:** YYYY-MM-DD (Giorno, DD Mese YYYY)
  > «[Original Input / Raw Transcription Text]»
  *(Interpretazione corretta: «[Polished Italian Text — include ONLY if decoded, corrected, or translated]»)*
  ```
- **Realistic, Concise & Professional**: Maintain a warm, grounded tone without effusive praise or hyped validation (e.g., avoid *"brilliant insight"*). Focus on substance and keep confirmation concise.

## Common Pitfalls
1. **Failing to include the original input:** The user needs to verify the original text or raw transcript to spot any misunderstanding or STT error. Always supply it in your response.
2. **Accepting nonsensical STT transcriptions literally — or over-correcting clean text:** Phonetically decode and correct distorted Italian words when STT anomalies appear, but preserve clean, coherent text without unnecessary rewrites or redundant `*(Interpretazione corretta: ...)*` lines.
3. **Assuming every input is a voice note (or ignoring plain text):** Hermes passes STT output through the normal text queue, so accept both typed text and transcribed audio through the same workflow and trigger audio-specific steps (Sections 2 and 4) only when the input shows those signals.
4. **Blindly trusting system time:** Do not automatically log entries under today's date. Always apply the Date Resolution Fallback Hierarchy to ensure the entry is placed on the actual day the events occurred.
5. **Writing too much narration:** Keep the conversation concise, warm, emotionally intelligent, but focused. The user prefers a direct and professional tone.

## Verification Checklist
- [ ] Resolved date and original input (typed text or raw STT transcript) included at the start of the response.
- [ ] Leading routing phrase stripped from the saved/polished entry; `*(Interpretazione corretta: ...)*` included only when the input required decoding, correction, or translation into Italian.
- [ ] Log entry appended to the correct `${BRAIN_PERSONALJOURNAL_PATH}/logs/YYYY-MM.md` file following the template.
- [ ] Durable facts extracted to `${BRAIN_PERSONALJOURNAL_PATH}/life_facts.md` following the template (if applicable).
