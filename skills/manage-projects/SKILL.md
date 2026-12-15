---
name: manage-projects
description: >-
  Use this skill when the user asks to list active projects, create a new project, archive an existing project, append ideas, tasks, or updates to a project, or ingest a meeting transcription of a project to extract discussion summaries, attendees, key facts, decisions, and action items.
version: 1.3.0
author: Rainbowbreeze
license: MIT
metadata:
  hermes:
    tags: [project-management]
    category: rainbowskills
required_environment_variables:
  - name: BRAIN_PROJECTS_PATH
    prompt: Projects folder in the BRAIN knowledge repository 
    help: Define where the projects folder should be, generally /opt/data/BRAIN/projects
    required_for: full functionality
---

# Manage Projects

This skill handles the lifecycle of projects located at the path defined by the `${BRAIN_PROJECTS_PATH}` environment variable.

## When to Use
Invoke this skill when the user asks to:
- List active projects or check for discrepancies between project folders and `projects.md`.
- Create a new project folder and register it in the projects index.
- Archive an existing project.
- Append or update ideas, scope/objectives, tasks, resources, or status notes on an existing project.
- Ingest a meeting transcription (pasted text, uploaded file, or file path) to extract what was discussed, attendees, key facts/decisions, and action items (owners and due dates) into a project.

## Language Convention
- All generated documentation, frontmatter, section headings, meeting notes, and project updates must be written in **English** (even if the source prompt or meeting transcription is in another language).
- **Exception (`## Logs` Section):** The `## Logs` audit section always uses the **action/ingestion date (`YYYY-MM-DD`, today)** and records the exact sentence/prompt provided by the user in their **original language** without translation. For ingested meeting transcriptions, append `(Meeting note: meetings/YYYYMMDD-<meeting-slug>.md)`; if the user pasted a long raw transcript inline, log their verbatim framing instruction (or a brief original-language audit line if no framing instruction was provided) rather than copying the full transcript body into `## Logs`.

## Capability Bootstrapping
Before performing any operation, resolve the environment variable `${BRAIN_PROJECTS_PATH}`. If `${BRAIN_PROJECTS_PATH}` is not set or empty, explicitly ask the user for the path or to set `${BRAIN_PROJECTS_PATH}` before continuing.

Once `${BRAIN_PROJECTS_PATH}` is resolved, verify that the directory exists. If missing or uninitialized:
- Create `${BRAIN_PROJECTS_PATH}/` and `${BRAIN_PROJECTS_PATH}/archive/`.
- Initialize `${BRAIN_PROJECTS_PATH}/projects.md` with the following skeleton if it does not exist:
  ```markdown
  # Projects Index

  | Project Slug | Status | Description | Project Folder |
  |---|---|---|---|

  ## Project Types
  ```

## Project Directory Structure
All active and archived projects under `${BRAIN_PROJECTS_PATH}/` follow this minimal layout:

```text
${BRAIN_PROJECTS_PATH}/
├── projects.md                                        # Master index of active and archived projects
├── archive/                                           # Completed or paused project folders (same inner structure)
│   └── YYYYMM-archived_project_slug/
└── YYYYMM-project_slug/                               # Active project folder
    ├── README.md                                      # Main file with all project information & logs
    ├── meetings/                                      # On-demand: meeting notes & optional raw transcriptions
    │   ├── YYYYMMDD-<meeting-slug>.md
    │   └── YYYYMMDD-<meeting-slug>.transcript.<ext>
    └── resources/                                     # On-demand: all other project files (docs, PDFs, images, etc.)
        └── YYYYMMDD-<file-slug>.<ext>
```

### Folder & File Conventions
- **On-Demand Subfolders:** Keep the structure flat and minimal—only `meetings/` and `resources/` are used inside a project folder. Do **not** pre-create empty subfolders when initializing a new project; create them only when saving a file of that type.
- **Mandatory Date Prefix:** Every file saved inside a project folder (other than `README.md`) **must** be prepended with the date in `YYYYMMDD-` format followed by a lowercase hyphenated slug (`YYYYMMDD-<file-slug>.<ext>`), appending `-2`, `-3`, etc., if a filename collision occurs on the same date.
- **`README.md` as Single Hub:** Whenever a file is added under `meetings/` or `resources/`, link to it using a relative Markdown link from the appropriate section of `README.md` (`## Meetings` or `## Resources & References`).

## Project Types
Project types are not hardcoded upfront—the taxonomy is built organically over time and stored in the `## Project Types` section of `${BRAIN_PROJECTS_PATH}/projects.md` as a deduplicated bulleted list of lowercase `kebab-case` slugs (e.g., `- blogpost`, `- tutorial`, `- public-speaking`).

- **Backward Compatibility:** If an existing `${BRAIN_PROJECTS_PATH}/projects.md` does not yet have a `## Project Types` section, create it at the bottom of the file (seeding it from any `project_type` values already present in existing project `README.md` files, or leaving it empty if none exist).
- **Type Resolution Workflow (when creating a new project):**
  1. **Read Existing Types:** Inspect the `## Project Types` list in `${BRAIN_PROJECTS_PATH}/projects.md`.
  2. **Empty List (Zero Projects / No Types Yet):** Infer an appropriate `kebab-case` project type from the project name, description, or context provided so far, propose it to the user, and ask them to confirm or adjust it.
  3. **Existing Types Available:**
     - First try to match the new project to one of the existing types in `## Project Types` (propose the best match for confirmation, or accept it directly if the user explicitly specified that existing type).
     - If no existing type fits, infer and propose a new `kebab-case` type from the context and explicitly ask the user to confirm creating this new type (or choose an existing one instead).
  4. **Confirmation & Registration:** Never silently invent or add a new project type without explicit user confirmation. Once a new type is confirmed, append `- <project-type>` under `## Project Types` in `${BRAIN_PROJECTS_PATH}/projects.md`. Keep existing types in `## Project Types` even when projects are archived so future projects can reuse them.

---

## Capabilities

### 1. List Active Projects
- Scan `${BRAIN_PROJECTS_PATH}/`, excluding the `archive/` directory.
- Cross-reference folders with `${BRAIN_PROJECTS_PATH}/projects.md` and read `project_type` from each project's `README.md` frontmatter to provide a clear, formatted summary (e.g., Markdown table showing Project Slug, Status, Description, Project Folder, and Type; display `Unknown` if `project_type` is missing).
- **Discrepancy Check:** Explicitly report any active project folders on disk that are missing from `projects.md`, or stale entries in `projects.md` that lack a corresponding folder.

### 2. Create a New Project
- **Prerequisite Gathering:** Before creating the project, ensure the user has provided ALL of the following information:
  1. Project Name
  2. Project Description
  3. Project Start Date (defaults to current date if omitted)
  4. Project Status (defaults to 'active')
  5. Project Type (resolved via `## Project Types`: match an existing type in `${BRAIN_PROJECTS_PATH}/projects.md` first, or propose a newly inferred `kebab-case` type for user confirmation)
- If any essential information is missing, explicitly ask the user for the missing details and wait for their response. Do NOT create the project until all required fields are collected.
- **Slugification & Collision Check:**
  - Format the folder slug as `YYYYMM-project_slug` (lowercase, alphanumeric, spaces replaced with hyphens or underscores).
  - Verify that `${BRAIN_PROJECTS_PATH}/<folder_name>` does not already exist. If it exists, alert the user.
- Create the directory: `${BRAIN_PROJECTS_PATH}/<folder_name>` (do not pre-create empty subfolders; create `meetings/` or `resources/` only on demand per `## Project Directory Structure`).
- Create the main markdown file (`README.md`) inside the new project folder with the following structure:
  ```markdown
  ---
  project_name: "[Name]"
  project_slug: "YYYYMM-project_slug"
  project_description: "[Description]"
  project_status: active
  project_type: "[Type]"
  project_start_date: "[YYYY-MM-DD]"
  project_target_date: "[YYYY-MM-DD]" # optional
  ---

  # [Name]

  [Description]

  ## Ideas

  ## Scope & Objectives

  ## Tasks & Next Steps

  ## Resources & References

  ## Meetings

  ## Logs
  - **[YYYY-MM-DD]**: [Exact sentence/prompt used by user to create the project in original language]
  ```
- **CRITICAL:** Update `${BRAIN_PROJECTS_PATH}/projects.md`:
  - Register the new project in the table using a brief description (maximum one sentence):
    ```markdown
    | [YYYYMM-project_slug](./YYYYMM-project_slug/) | active | Brief project description (max 1 sentence) | ./YYYYMM-project_slug/ |
    ```
  - If the confirmed `project_type` is new (not already listed under `## Project Types` in `${BRAIN_PROJECTS_PATH}/projects.md`), append `- <project-type>` to `## Project Types`.

### 3. Archive a Project
- Move the target project folder from `${BRAIN_PROJECTS_PATH}/<folder_name>` to `${BRAIN_PROJECTS_PATH}/archive/<folder_name>`.
- Locate the project's `README.md`:
  - Update its YAML frontmatter to change `project_status` to `archived`.
  - Append an immutable entry to `## Logs`:
    `- **[YYYY-MM-DD]**: [Exact sentence/prompt used by user to archive the project in original language]`
- **CRITICAL:** Update `${BRAIN_PROJECTS_PATH}/projects.md`:
  - Locate the row corresponding to the project in the table.
  - Update the `Status` column to `archived`.
  - Update the `Project Folder` column to `./archive/YYYYMM-project_slug/` while preserving the description:
    ```markdown
    | [YYYYMM-project_slug](./archive/YYYYMM-project_slug/) | archived | Brief project description (max 1 sentence) | ./archive/YYYYMM-project_slug/ |
    ```

### 4. Update an Existing Project
- **Project Selection:** If the user does not specify the exact folder path or slug when asking to append information, inspect `${BRAIN_PROJECTS_PATH}/projects.md` and use the project slugs and brief descriptions to decide which project to target. If ambiguous or multiple projects fit the description, ask the user to clarify before proceeding.
- Locate the target project folder in `${BRAIN_PROJECTS_PATH}/` (or `${BRAIN_PROJECTS_PATH}/archive/` if archived).
- Target the project's main markdown file (`README.md`).
- Based on the user's request, append or update information in the appropriate section (written in English):
  - **Ideas:** Append bullet points under `## Ideas`.
  - **Scope & Objectives:** Update or append under `## Scope & Objectives`.
  - **Tasks:** Append or check off tasks under `## Tasks & Next Steps`.
  - **Resources:** Append links or references under `## Resources & References`. If saving project files or attachments, place them in `resources/` with a `YYYYMMDD-` date prefix per `## Project Directory Structure` and link to them relatively from `README.md`.
  - **Meetings:** Append or update entries under `## Meetings` (creating the section directly above `## Logs` if missing).
- **Immutable Log Rule:** Whenever any project modification is made, append a new line to the `## Logs` section at the end of the file. This section is strictly append-only (never modify or delete existing log lines):
  ```markdown
  - **[YYYY-MM-DD]**: [Exact sentence/prompt provided by user in their original language without translation]
  ```
- **User Response Summary:** Once the project file is updated, provide a brief reply to the user summarizing the specific actions performed (e.g., new task added, idea logged or converted, milestone achieved, or status updated).

### 5. Ingest a Meeting Transcription
Use this workflow when the user provides a meeting transcription (pasted inline, uploaded as a file, or referenced by path) to extract and record project knowledge. Each transcription is scoped to a **single target project**. Follow these steps in order:

1. **Validate Input & Resolve Target Project / Context:**
   - **Input Check:** If a referenced transcript file does not exist, is empty, or is a non-text/binary file (e.g., raw audio instead of a transcript), halt and report a clear error to the user rather than guessing. If the transcript appears truncated or the user indicates more parts are coming, wait until all parts are provided before proposing updates.
   - **Project Lookup:** Inspect `${BRAIN_PROJECTS_PATH}/projects.md` to identify the single target project if the user did not specify an exact slug or folder:
     - If no active project matches, also check archived entries in `projects.md` / `${BRAIN_PROJECTS_PATH}/archive/`. If an archived project matches, ask in Step 3 whether to attach the meeting to the archived project or reactivate it.
     - If the target project is ambiguous (multiple candidates), list the candidates in Step 3 and ask the user to choose one.
     - If no existing project matches, offer in Step 3 to create a new project (via Capability 2) and propose the required fields (`Project Name`, `Project Description`, `Project Type` resolved via `## Project Types`—matching an existing type from `projects.md` first or proposing a new inferred one—and `Project Start Date`) upfront so the user can approve creation and meeting ingestion together.
   - **Read Existing Project Context:** Once a target project (or primary candidate) is identified, read its `README.md` (and check existing filenames/attendees in `meetings/` if present) to:
     - Match partial names against known full names of recurring collaborators.
     - Detect existing tasks that may be duplicated, completed, reassigned, or rescheduled by the meeting, as well as decisions that modify or supersede existing `## Scope & Objectives` or `## Ideas`.
     - Check whether a meeting note for the same `YYYYMMDD` and topic already exists (if so, ask in Step 3 whether to update/merge into the existing note or create a separate note).
   - **Meeting Metadata:** Determine the **meeting date** (`YYYY-MM-DD`) and **meeting title/topic** from the user's message, transcript header, or filename. Never silently fabricate a date if it is missing or ambiguous—propose a date (e.g., today's date) and ask the user to confirm.

2. **Analyze & Extract Key Information:**
   Carefully parse the transcription, filtering out casual banter and off-topic small talk, and extract the following structured elements (written in English while preserving proper names, acronyms, and key terms accurately):
   - **Attendees (People Present) & User Identity:** Identify participants from speaker labels, introductions, or direct dialogue. Clearly distinguish between:
     - *Confirmed attendees* explicitly identified in the transcript.
     - *Speaker-to-user mapping:* If the transcript uses first-person statements (*"I'll handle it"*) or generic labels (`Speaker 1`), identify or propose which speaker is the user (**Me**).
     - *Unresolved speakers* (e.g., `Speaker 2`, initials, or ambiguous first names—propose full names from existing project files when available).
     - *People merely mentioned* in discussion who may or may not have been present.
   - **What Was Discussed:** Summarize the main discussion topics, context, and open points concisely.
   - **Key Decisions, Project Facts & Reconciliation:** Extract concrete decisions, milestones, scope/objective updates, constraints, risks, new ideas, referenced resources, and any scheduled next meeting. Distinguish tentative brainstorming from agreed decisions, and explicitly note any existing `README.md` tasks completed/modified or prior decisions superseded.
   - **Action Items & Next Steps (Who, What, When):** Extract every commitment or follow-up with:
     - **Owner (Who):** Clearly classify as:
       - *User (`Me`)* or a *confirmed single owner*.
       - *Joint / shared owners* (e.g., `Me & Alice`, `Alice & Bob`) when explicitly shared.
       - *Ambiguous / Unassigned* (e.g., *"we should..."* or unclear whether it belongs to the user, another attendee, or multiple people) — propose a best guess and ask explicitly in Step 3 (*"Is this for you, for [Name], or shared?"*).
     - **Action (What):** Clear, actionable description of the task (flagging duplicates of existing tasks in `README.md`).
     - **Due Date / Timeframe (When):** Resolve relative time references (e.g., *"next Friday"*, *"by end of week"*) against the `meeting_date` when possible. Flag missing or vague deadlines (e.g., *"soon"*, *"TBD"*). If the transcript is retroactive and a resolved deadline is **already in the past**, flag it explicitly so the user can clarify whether it is overdue, already completed, or rescheduled.
     - **`README.md` Tracking Scope:** For tasks owned by other people, propose whether to track them in `README.md` under `## Tasks & Next Steps` as `Waiting on [Owner]` or keep them only in the meeting note.
   - **Unclear Points, STT Artifacts & Sensitivity:** Note any garbled STT phrases, ambiguous acronyms, contradictory statements, or potentially off-the-record/sensitive remarks that should be confirmed or excluded before saving.

3. **Propose & Clarify Before Writing (Human-in-the-Loop Gate):**
   - **Do NOT create or modify any project files yet.**
   - Present your extracted findings as a concrete **proposal** using the exact template below (omit conversational filler), explicitly asking the user to confirm the target project (if unclear), attendees and speaker mapping, next steps (owners, deadlines, and tracking of others' tasks), existing-task updates, and any unclear key facts. Propose best-guess answers wherever possible so the user can confirm or correct quickly.

   ```markdown
   ### Proposed Meeting Ingestion

   - **Target Project:** [YYYYMM-project_slug | "Needs confirmation — candidates: ..." | "No match — propose creating new project: Name / Description / Type"]
   - **Meeting Title:** [Proposed Title]
   - **Meeting Date:** [YYYY-MM-DD — Confirmed / Proposed]
   - **Existing Note Match:** [None | "Found meetings/YYYYMMDD-<slug>.md — update/merge or create new?"]

   #### Proposed Attendees
   - [Name] ([Role if known] — Confirmed / Proposed as "Me" / Proposed from speaker label / Mentioned only?)

   #### What Was Discussed
   - [Topic 1: concise summary]
   - [Topic 2: concise summary]

   #### Key Decisions, Project Facts & Updates to Existing Docs
   - [Decision or fact — mark as *(Tentative / Needs confirmation)* if unclear]
   - *(If applicable)* **Reconciliation with `README.md`:** [Existing task to check off/update, or scope/decision superseded]

   #### Proposed Action Items & Next Steps
   | Owner | Action Item | When / Due Date | `README.md` Tracking | Status |
   |---|---|---|---|---|
   | [Me / Name / Shared / TBD] | [Task description] | [YYYY-MM-DD / Timeframe / Past date? / TBD] | [My task / Waiting on / Meeting note only] | [Confirmed / Needs confirmation] |

   #### Clarifications Needed Before Saving
   1. **Project / Date:** [Omit if clear; otherwise ask to confirm target project, archived/new handling, date, or merge vs. new note.]
   2. **Attendees & Speaker Identity:** [e.g., Confirm which speaker is you; were X and Y present or only mentioned? Who is `Speaker 2`?]
   3. **Next Steps, Ownership & Deadlines:** [e.g., Is task A for you, for [Name], or shared? Confirm deadline or whether elapsed date YYYY-MM-DD is done/overdue; should [Name]'s tasks go into `README.md` as `Waiting on` or stay in the meeting note only?]
   4. **Unclear Key Facts & Sensitivity:** [e.g., Confirm whether X is a final decision or open option; clarify term/acronym Y; confirm whether to omit off-the-record remark Z.]
   ```

   - Wait for the user's response and incorporate all corrections, confirmed names, ownership/tracking choices, adjusted deadlines, and clarified facts before proceeding to Step 4.
   - *Override Exception:* Only if the user explicitly asks to skip confirmation and save directly **and** the target project, meeting date, and absence of an existing duplicate meeting note are all unambiguous, proceed to Step 4 while explicitly marking any unverified or missing details as `TBD` / `Unconfirmed` rather than guessing.

4. **Persist Confirmed Meeting Notes & Update Project Files:**
   Once the user confirms and clarifies the details, write all content in **English** (except `## Logs`):
   - **Create or Reactivate Project First (if approved):**
     - If the user approved creating a new project, follow Capability 2 before writing the meeting note.
     - If the user approved reactivating an archived project, move its folder from `${BRAIN_PROJECTS_PATH}/archive/<folder_name>` back to `${BRAIN_PROJECTS_PATH}/<folder_name>`, set `project_status` to `active` in its `README.md`, and update its `Status` and `Project Folder` columns in `${BRAIN_PROJECTS_PATH}/projects.md`.
   - **Create Meetings Folder:** Ensure `${BRAIN_PROJECTS_PATH}/<folder_name>/meetings/` exists (create it if missing).
   - **Save or Update Structured Meeting Note:** Create `${BRAIN_PROJECTS_PATH}/<folder_name>/meetings/YYYYMMDD-<meeting-slug>.md` (lowercase hyphenated slug; if creating a separate meeting on the same date, append `-2`, `-3`, etc.; if the user chose to update/merge an existing note, update it in place). Use this exact structure:
     ```markdown
     ---
     project_slug: "YYYYMM-project_slug"
     meeting_title: "[Meeting Title]"
     meeting_date: "[YYYY-MM-DD]"
     attendees:
       - "[Attendee 1]"
       - "[Attendee 2]"
     source_transcript: "[Relative link to saved transcript file if archived, or 'inline']"
     ---

     # [Meeting Title] — [YYYY-MM-DD]

     ## Attendees
     - [Name] ([Optional role/note])

     ## What Was Discussed
     - **[Topic 1]:** [Summary]
     - **[Topic 2]:** [Summary]

     ## Key Decisions & Project Facts
     - [Confirmed decision or key project fact]

     ## Action Items
     | Owner | Action Item | Due Date / When |
     |---|---|---|
     | [Owner / Shared] | [Task description] | [YYYY-MM-DD or Timeframe] |

     ## Open Questions & Follow-ups
     - [Any remaining unresolved items, scheduled next meeting, or "None"]
     ```
   - **Optional Raw Transcript Archival:** If the user uploaded a transcript file or explicitly asks to keep the raw transcript, save it unmodified in `${BRAIN_PROJECTS_PATH}/<folder_name>/meetings/YYYYMMDD-<meeting-slug>.transcript.<ext>` and link it in the `source_transcript` frontmatter field.
   - **Update Project `README.md` (`${BRAIN_PROJECTS_PATH}/<folder_name>/README.md`):**
     - **`## Meetings`:** Append a concise bullet linking to the new meeting note (if `## Meetings` does not yet exist in an older project's `README.md`, create it directly above `## Logs`):
       `- **[YYYY-MM-DD] — [Meeting Title](meetings/YYYYMMDD-<meeting-slug>.md)**: Attendees: [Names]. [1-sentence summary of key outcome].`
     - **`## Tasks & Next Steps`:**
       - Check off or update any confirmed existing tasks reconciled from the meeting (without duplicating tasks already listed).
       - Append confirmed new action items selected for `README.md` tracking, distinguishing the user's own tasks from delegated ones:
         - User / shared task: `- [ ] **[Owner]** — [Action item] *(Due: [YYYY-MM-DD or Timeframe]; from [Meeting Title](meetings/YYYYMMDD-<meeting-slug>.md))*`
         - Delegated / external task (when user opts to track in `README.md`): `- [ ] **[Waiting on Owner]** — [Action item] *(Due: [YYYY-MM-DD or Timeframe]; from [Meeting Title](meetings/YYYYMMDD-<meeting-slug>.md))*`
     - **`## Ideas` / `## Scope & Objectives` / `## Resources & References`:** Propagate confirmed new ideas, scope/objective updates (marking superseded points clearly), key project facts, or shared links/documents into their respective sections.
     - **`## Logs` (Immutable Log Rule):** Append a new line using **today's date (ingestion date)** in the user's original language without altering previous entries:
       `- **[YYYY-MM-DD]**: [Exact triggering sentence/prompt in original language, or brief original-language audit line if only a raw transcript was pasted] (Meeting note: meetings/YYYYMMDD-<meeting-slug>.md)`

5. **Final Confirmation Summary:**
   After saving, reply concisely using this template (omit conversational filler):
   ```markdown
   ### Meeting Ingested

   - **Project:** `[YYYYMM-project_slug]`
   - **Meeting Note:** `meetings/YYYYMMDD-<meeting-slug>.md`
   - **Attendees Recorded:** [Count] ([Names])
   - **Action Items Recorded:** [Total in meeting note] ([Count added/updated in `README.md`])
   - **Other `README.md` Sections Updated:** [e.g., Meetings, Scope & Objectives, Ideas, Resources & References, Logs]
   ```