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

## Language Convention & Audit Logs
- Write all generated documentation, frontmatter, headings, meeting notes, and updates in **English** (even if the user's prompt or meeting transcript is in another language).
- **Immutable `## Logs` Rule:** Every create, update, archive, or ingestion appends a new line to `## Logs` (strictly append-only—never edit or delete past entries) using **today's date (`YYYY-MM-DD`)** and the user's verbatim prompt in their **original language**:
  `- **[YYYY-MM-DD]**: [Exact user prompt in original language]`
  For meeting transcriptions, append `(Meeting note: meetings/YYYYMMDD-<meeting-slug>.md)`; if a long raw transcript was pasted inline, log only the user's framing instruction verbatim (or a brief original-language audit note if none was given).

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
Project types grow organically in the `## Project Types` section of `${BRAIN_PROJECTS_PATH}/projects.md` as a deduplicated lowercase `kebab-case` bullet list (e.g., `- blogpost`, `- tutorial`). If an existing `projects.md` lacks this section, append it (seeded from existing `README.md` `project_type` values, or empty if none exist).

When creating a project:
1. Read `## Project Types` in `${BRAIN_PROJECTS_PATH}/projects.md`.
2. **If empty:** Infer a `kebab-case` type from the context provided so far, propose it, and ask the user to confirm or adjust it.
3. **If types exist:** Match an existing type first (propose it for confirmation, or accept it if explicitly named by the user); if none fit, propose a new inferred `kebab-case` type and ask the user to confirm creating it (or pick an existing one).
4. **Never silently add a new type.** Once confirmed, append `- <project-type>` to `## Project Types` in `projects.md`. Keep types in `projects.md` even when projects are archived.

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
- Move `${BRAIN_PROJECTS_PATH}/<folder_name>` to `${BRAIN_PROJECTS_PATH}/archive/<folder_name>`.
- In the project's `README.md`, set `project_status` to `archived` and append an entry to `## Logs` (per `## Language Convention & Audit Logs`).
- **CRITICAL:** Update the project's row in `${BRAIN_PROJECTS_PATH}/projects.md` (preserving the description):
  ```markdown
  | [YYYYMM-project_slug](./archive/YYYYMM-project_slug/) | archived | Brief project description (max 1 sentence) | ./archive/YYYYMM-project_slug/ |
  ```

### 4. Update an Existing Project
- **Project Selection:** If no exact slug/folder is specified, inspect `${BRAIN_PROJECTS_PATH}/projects.md` to identify the target project; ask for clarification if ambiguous.
- Locate `${BRAIN_PROJECTS_PATH}/<folder_name>/README.md` (or under `archive/` if archived) and update the appropriate section(s) in English:
  - **Ideas** (`## Ideas`), **Scope & Objectives** (`## Scope & Objectives`), **Tasks** (`## Tasks & Next Steps` — append or check off), **Meetings** (`## Meetings` — create above `## Logs` if missing).
  - **Resources** (`## Resources & References`): save any attached files in `resources/` with a `YYYYMMDD-` prefix (per `## Project Directory Structure`) and link them relatively.
- Append an entry to `## Logs` (per `## Language Convention & Audit Logs`) and reply with a brief summary of what changed.

### 5. Ingest a Meeting Transcription
Use this workflow when the user provides a meeting transcription (pasted inline, uploaded file, or file path). Each transcription maps to a **single target project**. Follow these steps in order:

1. **Validate Input, Resolve Project & Read Context:**
   - **Input Check:** If a file path is missing, empty, or binary/non-text (e.g., raw audio), stop and report a clear error. If the transcript is truncated or multi-part, wait until all parts arrive.
   - **Project Lookup:** Identify the target project via `${BRAIN_PROJECTS_PATH}/projects.md` (checking `archive/` if no active project matches):
     - *Ambiguous:* list candidate projects in Step 3.
     - *Archived match:* ask in Step 3 whether to attach as archived or reactivate it.
     - *No match:* propose creating a new project via Capability 2 in Step 3 (proposing Name, Description, Start Date, and `Project Type` via `## Project Types` upfront).
   - **Existing Context:** Read the target/candidate project's `README.md` (and scan `meetings/` if present) to match known full names, spot duplicate/completed/changed tasks or superseded decisions, and detect an existing same-day meeting note (ask to merge vs. create separate in Step 3).
   - **Metadata:** Extract `meeting_date` (`YYYY-MM-DD`) and title from the prompt, transcript, or filename; if unclear, propose a date (e.g., today) for confirmation.

2. **Analyze & Extract Key Information:**
   Filter out casual banter and extract the following in English (preserving proper names and acronyms):
   - **Attendees & User Identity:** Separate *confirmed attendees*, which speaker is the user (**Me** — from first-person statements or speaker labels), *unresolved speakers* (`Speaker 1`, partial names matched against existing project files when possible), and *people merely mentioned*.
   - **What Was Discussed:** Concise bulleted summary of topics and open points.
   - **Key Decisions, Project Facts & Reconciliation:** Concrete decisions (distinguished from tentative brainstorming), milestones, scope/idea/resource updates, scheduled next meetings, and updates to existing `README.md` tasks or decisions.
   - **Action Items (Who, What, When):** For each commitment, extract:
     - **Owner:** `Me`, a named owner, joint owners (`Me & Alice`), or `Ambiguous/TBD` (e.g., *"we should..."* — propose a guess and ask *"Is this for you, for [Name], or shared?"*).
     - **When:** Resolve relative dates against `meeting_date` and flag missing/vague deadlines or already-elapsed dates on older transcripts (done, overdue, or rescheduled?).
     - **Tracking:** For others' tasks, propose whether to add them to `README.md` as `Waiting on [Owner]` or keep them only in the meeting note.
   - **Unclear Points & Sensitivity:** Flag garbled STT phrases, unclear acronyms, contradictions, or potentially sensitive/off-the-record remarks to confirm or omit.

3. **Propose & Clarify Before Writing (Human-in-the-Loop Gate):**
   - **Do NOT write any files yet.** Present your extraction as a concrete proposal using the template below (omit conversational filler), proposing best-guess defaults wherever possible:

   ```markdown
   ### Proposed Meeting Ingestion

   - **Target Project:** [YYYYMM-project_slug | "Needs confirmation — candidates: ..." | "No match — propose new project: Name / Description / Type (new or existing)"]
   - **Meeting Title:** [Proposed Title]
   - **Meeting Date:** [YYYY-MM-DD — Confirmed / Proposed]
   - **Existing Note Match:** [None | "Found meetings/YYYYMMDD-<slug>.md — merge or create new?"]

   #### Proposed Attendees
   - [Name] ([Optional role] — Confirmed / Proposed as "Me" / Unresolved speaker / Mentioned only?)

   #### What Was Discussed
   - [Topic: concise summary]

   #### Key Decisions, Project Facts & `README.md` Updates
   - [Decision or fact — mark *(Tentative?)* if unclear]
   - *(If applicable)* **Reconciliation:** [Existing task to check off/update, or superseded decision]

   #### Proposed Action Items & Next Steps
   | Owner | Action Item | When | Tracking (`README.md`) |
   |---|---|---|---|
   | [Me / Name / Shared / TBD?] | [Task description] | [YYYY-MM-DD / Past? / TBD?] | [My task / Waiting on? / Note only] |

   #### Clarifications Needed Before Saving
   1. **Project / Date:** [Omit if clear; confirm project, archive/new handling, date, or merge vs. new note.]
   2. **Attendees:** [Confirm which speaker is you, unresolved speakers, or mentioned-only people.]
   3. **Next Steps:** [Confirm ambiguous owners (you vs. others vs. shared), vague/elapsed deadlines, and whether to track others' tasks as `Waiting on` in `README.md`.]
   4. **Unclear Facts / Sensitivity:** [Confirm tentative decisions, unclear terms/STT artifacts, or remarks to omit.]
   ```

   - Wait for the user's confirmation/corrections before Step 4.
   - *Override:* Only skip this gate if the user explicitly asks to save directly **and** the target project, meeting date, and absence of a duplicate note are unambiguous (marking missing details `TBD`/`Unconfirmed`).

4. **Persist Confirmed Notes & Update Project Files:**
   Apply all user clarifications and write in English (except `## Logs`):
   - **Project Pre-Step (if approved):** Create a new project via Capability 2, or reactivate an archived project by moving it back to `${BRAIN_PROJECTS_PATH}/<folder_name>` and restoring `active` status in `README.md` and `projects.md`.
   - **Save or Update Meeting Note:** Ensure `meetings/` exists and write (or merge into) `${BRAIN_PROJECTS_PATH}/<folder_name>/meetings/YYYYMMDD-<meeting-slug>.md` (following `## Project Directory Structure` naming/collision rules):
     ```markdown
     ---
     project_slug: "YYYYMM-project_slug"
     meeting_title: "[Meeting Title]"
     meeting_date: "[YYYY-MM-DD]"
     attendees:
       - "[Attendee 1]"
     source_transcript: "[Relative link to archived transcript, or 'inline']"
     ---

     # [Meeting Title] — [YYYY-MM-DD]

     ## Attendees
     - [Name] ([Optional role/note])

     ## What Was Discussed
     - **[Topic]:** [Summary]

     ## Key Decisions & Project Facts
     - [Confirmed decision or fact]

     ## Action Items
     | Owner | Action Item | Due Date / When |
     |---|---|---|
     | [Owner / Shared] | [Task description] | [YYYY-MM-DD or Timeframe] |

     ## Open Questions & Follow-ups
     - [Unresolved items, scheduled next meeting, or "None"]
     ```
   - **Optional Raw Transcript Archival:** If uploaded as a file or requested by the user, save it unmodified as `meetings/YYYYMMDD-<meeting-slug>.transcript.<ext>` and link it in `source_transcript`.
   - **Update `README.md` (`${BRAIN_PROJECTS_PATH}/<folder_name>/README.md`):**
     - **`## Meetings`** (create above `## Logs` if missing):
       `- **[YYYY-MM-DD] — [Meeting Title](meetings/YYYYMMDD-<meeting-slug>.md)**: Attendees: [Names]. [1-sentence outcome].`
     - **`## Tasks & Next Steps`:** Check off/update reconciled existing tasks (no duplicates) and append new tracked items:
       - User / shared: `- [ ] **[Owner]** — [Action item] *(Due: [YYYY-MM-DD or Timeframe]; from [Meeting Title](meetings/YYYYMMDD-<meeting-slug>.md))*`
       - Delegated (if tracked in `README.md`): `- [ ] **[Waiting on Owner]** — [Action item] *(Due: [YYYY-MM-DD or Timeframe]; from [Meeting Title](meetings/YYYYMMDD-<meeting-slug>.md))*`
     - **`## Ideas` / `## Scope & Objectives` / `## Resources & References`:** Propagate confirmed ideas, scope/fact updates (marking superseded points), or resources.
     - **`## Logs`:** Append an entry per `## Language Convention & Audit Logs`.

5. **Final Confirmation Summary:**
   Reply concisely using this template (omit conversational filler):
   ```markdown
   ### Meeting Ingested

   - **Project:** `[YYYYMM-project_slug]`
   - **Meeting Note:** `meetings/YYYYMMDD-<meeting-slug>.md`
   - **Attendees Recorded:** [Count] ([Names])
   - **Action Items Recorded:** [Total in note] ([Count added/updated in `README.md`])
   - **Other `README.md` Sections Updated:** [Sections updated]
   ```