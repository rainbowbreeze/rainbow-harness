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

## Capability Bootstrapping & Deterministic CLI
Before performing any operation, verify that `${BRAIN_PROJECTS_PATH}` is set and non-empty. If missing, ask the user for the path or to set `${BRAIN_PROJECTS_PATH}` before continuing.

This skill includes a deterministic, stdlib-only Python CLI at `scripts/projects_manager.py` that reads `${BRAIN_PROJECTS_PATH}` automatically.
- **Always use `scripts/projects_manager.py`** for bootstrapping, listing/discrepancy checks, creating, archiving, reactivating, saving resources, saving/merging meeting notes, and appending `## Logs`. **Do not manually edit `projects.md`, move project folders, or edit `project_status` frontmatter.**
- Reserve direct edits to `README.md` strictly for narrative/list content (`## Ideas`, `## Scope & Objectives`, `## Tasks & Next Steps`, `## Resources & References`).
- **Execution:** Dynamically resolve the absolute path to `scripts/projects_manager.py` (relative to this skill directory) and run it with `uv run <path-to-skill>/scripts/projects_manager.py <command> ...` (fallback to `python3` only if `uv` is unavailable). All subcommands automatically bootstrap `${BRAIN_PROJECTS_PATH}/`, `archive/`, and `projects.md` (with `## Project Types`), and print errors to `stderr` on failure.
  - Explicit bootstrap check: `uv run <path-to-skill>/scripts/projects_manager.py init`

## Project Directory Structure
All active and archived projects under `${BRAIN_PROJECTS_PATH}/` follow this minimal layout:

```text
${BRAIN_PROJECTS_PATH}/
├── projects.md                                        # Master index of active and archived projects + ## Project Types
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
- **On-Demand Subfolders:** Keep the structure flat and minimal—only `meetings/` and `resources/` are used inside a project folder. Do **not** pre-create empty subfolders when initializing a new project; create them only via `save-meeting` or `save-resource`.
- **Mandatory Date Prefix:** Every file saved inside a project folder (other than `README.md`) **must** be prepended with `YYYYMMDD-` followed by a lowercase hyphenated slug (`YYYYMMDD-<file-slug>.<ext>`), with `-2`, `-3` collision suffixes—enforced automatically by `save-meeting` and `save-resource`.
- **`README.md` as Single Hub:** Whenever a file is added under `meetings/` or `resources/`, link to it using a relative Markdown link from `## Meetings` or `## Resources & References`.

## Project Types
Project types grow organically in the `## Project Types` section of `${BRAIN_PROJECTS_PATH}/projects.md` as a deduplicated lowercase `kebab-case` bullet list (e.g., `- blogpost`, `- tutorial`). If an existing `projects.md` lacks this section, `projects_manager.py` creates and seeds it automatically from existing `README.md` `project_type` values.

When creating a project:
1. Run `list` and inspect `project_types` in the JSON output.
2. **If empty:** Infer a `kebab-case` type from the context provided so far, propose it, and ask the user to confirm or adjust it.
3. **If types exist:** Match an existing type first (propose it for confirmation, or accept it if explicitly named by the user); if none fit, propose a new inferred `kebab-case` type and ask the user to confirm creating it (or pick an existing one).
4. **Enforced Guard:** `create` refuses any type not yet in `## Project Types` unless `--allow-new-type` is explicitly passed. Pass `--allow-new-type` **only after** explicit user confirmation. Types are retained in `projects.md` even when projects are archived.

---

## Capabilities

### 1. List Active Projects
1. Run `uv run <path-to-skill>/scripts/projects_manager.py list` (pass `--include-archived` if the user also asks for archived projects).
2. Format the returned JSON `projects` array as a clean Markdown table (`Project Slug`, `Status`, `Type`, `Description`, `Project Folder`).
3. **Discrepancy Check:** Explicitly report any non-empty entries under `discrepancies` (`missing_from_index`, `stale_in_index`, `status_mismatches`).

### 2. Create a New Project
1. **Prerequisite Gathering:** Run `list` first to see existing `project_types`, then ensure ALL of the following are confirmed with the user (do NOT call `create` until collected):
   1. Project Name
   2. Project Description
   3. Project Start Date (defaults to today `YYYY-MM-DD` if omitted)
   4. Project Status (defaults to `active`)
   5. Project Type (resolved via `## Project Types`)
   6. Optional Target Date (`YYYY-MM-DD`)
2. **Execute Deterministic Creation:**
   ```bash
   uv run <path-to-skill>/scripts/projects_manager.py create \
     --name "<Project Name>" \
     --description "<Project Description>" \
     --type "<confirmed-kebab-type>" \
     --start-date "YYYY-MM-DD" \
     --log "<Exact user prompt in original language>"
   ```
   - Add `--target-date "YYYY-MM-DD"` if provided, `--short-description "<1 sentence>"` if needed for `projects.md`, `--slug "<YYYYMM-slug>"` only if overriding the auto-generated slug, and `--allow-new-type` **only if** the user confirmed creating a brand-new project type.
   - The script validates dates and slug collisions, creates `${BRAIN_PROJECTS_PATH}/<slug>/README.md` with standard frontmatter and sections (`Ideas`, `Scope & Objectives`, `Tasks & Next Steps`, `Resources & References`, `Meetings`, `Logs`), registers the row in `projects.md`, and appends any new type to `## Project Types`.

### 3. Archive a Project
1. If the exact slug is unknown, run `list` to identify it (ask the user if ambiguous).
2. Run:
   ```bash
   uv run <path-to-skill>/scripts/projects_manager.py archive \
     --slug "<YYYYMM-project_slug>" \
     --log "<Exact user prompt in original language>"
   ```
   - The script moves the folder into `archive/`, sets `project_status: archived` in `README.md`, appends the immutable `## Logs` entry, and updates the row in `projects.md` while preserving the description and `## Project Types`.

### 4. Update an Existing Project
1. **Project Selection:** Run `list --include-archived` to identify the target project slug and `readme_path`; ask for clarification if ambiguous.
2. **Narrative/List Edits:** Update the appropriate section(s) in `README.md` in English: `## Ideas`, `## Scope & Objectives`, `## Tasks & Next Steps` (append or check off), `## Resources & References`, or `## Meetings`.
3. **Saving Project Files (if any):** When attaching or saving files to the project, copy them deterministically into `resources/` with a `YYYYMMDD-` prefix:
   ```bash
   uv run <path-to-skill>/scripts/projects_manager.py save-resource \
     --slug "<YYYYMM-project_slug>" \
     --source "<path-to-source-file>" \
     --link-label "<Display Label>" \
     --log "<Exact user prompt in original language>"
   ```
   *(Add `--name "<slug-name>"` or `--date "YYYY-MM-DD"` if needed; omit `--log` if calling `log` separately below.)*
4. **Append Immutable Log:** Unless already logged by `save-resource --log`, run:
   ```bash
   uv run <path-to-skill>/scripts/projects_manager.py log \
     --slug "<YYYYMM-project_slug>" \
     --entry "<Exact user prompt in original language>"
   ```
5. Reply concisely summarizing the changes made.

### 5. Ingest a Meeting Transcription
Use this workflow when the user provides a meeting transcription (pasted inline, uploaded file, or file path). Each transcription maps to a **single target project**. Follow these steps in order:

1. **Validate Input, Resolve Project & Read Context:**
   - **Input Check:** If a file path is missing, empty, or binary/non-text (e.g., raw audio), stop and report a clear error. If the transcript is truncated or multi-part, wait until all parts arrive.
   - **Project Lookup:** Run `list --include-archived` to inspect active projects, archived projects, existing `project_types`, and existing `meetings` filenames:
     - *Ambiguous:* list candidate projects in Step 3.
     - *Archived match:* ask in Step 3 whether to attach as archived or reactivate it.
     - *No match:* propose creating a new project via Capability 2 in Step 3 (proposing Name, Description, Start Date, and `Project Type` via `## Project Types` upfront).
   - **Existing Context:** Read the target/candidate project's `README.md` (and relevant files in `meetings/` if present) to match known full names, spot duplicate/completed/changed tasks or superseded decisions, and detect an existing same-day meeting note (ask to merge vs. create separate in Step 3).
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
   - **Do NOT run any mutating CLI command or edit any project file yet.** Present your extraction as a concrete proposal using the template below (omit conversational filler), proposing best-guess defaults wherever possible:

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
   - **Project Pre-Step (if approved):**
     - New project: run `create` per Capability 2 (passing `--allow-new-type` if a new type was confirmed).
     - Reactivate archived project: run `uv run <path-to-skill>/scripts/projects_manager.py reactivate --slug "<YYYYMM-project_slug>" --log "<Exact user prompt>"`.
   - **Save or Merge Meeting Note via CLI:** Prepare the English Markdown body containing these sections:
     ```markdown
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
     Then invoke `save-meeting` (which deterministically generates YAML frontmatter, creates `meetings/` on demand, enforces `YYYYMMDD-` naming/collisions, archives `--transcript-file` if provided, inserts/updates `## Meetings` above `## Logs` in `README.md`, and appends `## Logs`):
     ```bash
     uv run <path-to-skill>/scripts/projects_manager.py save-meeting \
       --slug "<YYYYMM-project_slug>" \
       --title "<Meeting Title>" \
       --date "YYYY-MM-DD" \
       --attendee "<Attendee 1>" --attendee "<Attendee 2>" \
       --summary "<1-sentence meeting outcome>" \
       --body-file "<temp-body.md>" \
       --log "<Exact user framing prompt in original language>"
     ```
     *(Use `--body "..."` instead of `--body-file` for short bodies; add `--transcript-file "<path>"` to archive an uploaded/requested raw transcript; add `--merge-file "meetings/YYYYMMDD-<slug>.md"` when updating an existing note.)*
   - **Update Narrative/Task Sections in `README.md`:**
     - **`## Tasks & Next Steps`:** Check off/update reconciled existing tasks (no duplicates) and append new tracked items (using the `meeting_note` path returned by `save-meeting`):
       - User / shared: `- [ ] **[Owner]** — [Action item] *(Due: [YYYY-MM-DD or Timeframe]; from [Meeting Title](meetings/YYYYMMDD-<meeting-slug>.md))*`
       - Delegated (if tracked in `README.md`): `- [ ] **[Waiting on Owner]** — [Action item] *(Due: [YYYY-MM-DD or Timeframe]; from [Meeting Title](meetings/YYYYMMDD-<meeting-slug>.md))*`
     - **`## Ideas` / `## Scope & Objectives` / `## Resources & References`:** Propagate confirmed ideas, scope/fact updates (marking superseded points), or resources.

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