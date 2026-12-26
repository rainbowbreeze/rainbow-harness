---
name: manage-projects
description: >-
  Use this skill when the user asks to list active projects, create a new project, archive an existing project, append ideas, tasks, or updates to a project, or ingest a meeting transcription of a project to extract discussion summaries, attendees, key facts, decisions, and action items.
version: 1.4.0
author: Rainbowbreeze
license: MIT
metadata:
  hermes:
    tags: [project-management, rainbowskills]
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
- **Execution:** Dynamically resolve the absolute path to `scripts/projects_manager.py` (relative to this skill directory) and run it directly with `python3 <path-to-skill>/scripts/projects_manager.py <command> ...`. All subcommands automatically bootstrap `${BRAIN_PROJECTS_PATH}/`, `archive/`, and `projects.md` (with `## Project Types`), and print errors to `stderr` on failure.
  - Explicit bootstrap check: `python3 <path-to-skill>/scripts/projects_manager.py init`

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
1. Run `python3 <path-to-skill>/scripts/projects_manager.py list` (pass `--include-archived` if the user also asks for archived projects).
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
   python3 <path-to-skill>/scripts/projects_manager.py create \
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
   python3 <path-to-skill>/scripts/projects_manager.py archive \
     --slug "<YYYYMM-project_slug>" \
     --log "<Exact user prompt in original language>"
   ```
   - The script moves the folder into `archive/`, sets `project_status: archived` in `README.md`, appends the immutable `## Logs` entry, and updates the row in `projects.md` while preserving the description and `## Project Types`.

### 4. Update an Existing Project
1. **Project Selection:** Run `list --include-archived` to identify the target project slug and `readme_path`; ask for clarification if ambiguous.
2. **Narrative/List Edits:** Update the appropriate section(s) in `README.md` in English: `## Ideas`, `## Scope & Objectives`, `## Tasks & Next Steps` (append or check off), `## Resources & References`, or `## Meetings`.
3. **Saving Project Files (if any):** When attaching or saving files to the project, copy them deterministically into `resources/` with a `YYYYMMDD-` prefix:
   ```bash
   python3 <path-to-skill>/scripts/projects_manager.py save-resource \
     --slug "<YYYYMM-project_slug>" \
     --source "<path-to-source-file>" \
     --link-label "<Display Label>" \
     --log "<Exact user prompt in original language>"
   ```
   *(Add `--name "<slug-name>"` or `--date "YYYY-MM-DD"` if needed; omit `--log` if calling `log` separately below.)*
4. **Append Immutable Log:** Unless already logged by `save-resource --log`, run:
   ```bash
   python3 <path-to-skill>/scripts/projects_manager.py log \
     --slug "<YYYYMM-project_slug>" \
     --entry "<Exact user prompt in original language>"
   ```
5. Reply concisely summarizing the changes made.

### 5. Ingest a Meeting Transcription (Lazy-Loaded Reference)
Use this workflow **only** when the user provides a meeting transcription (pasted inline, uploaded file, or file path). Dynamically resolve `<path-to-skill>` relative to the installed skill directory, read `<path-to-skill>/references/meeting-ingestion.md` on demand, and follow its 5-step human-in-the-loop workflow (including `save-meeting` CLI persistence and strict Markdown templates). Do **not** load this reference file for routine list, create, archive, or update requests.