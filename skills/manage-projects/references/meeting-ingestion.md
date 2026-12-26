# Meeting Transcription Ingestion Workflow (`manage-projects`)

Use this workflow when the user provides a meeting transcription (pasted inline, uploaded file, or file path). Each transcription maps to a **single target project**. Always resolve `<path-to-skill>` dynamically relative to the installed skill directory when running `python3 <path-to-skill>/scripts/projects_manager.py`.

Follow these steps in order:

## 1. Validate Input, Resolve Project & Read Context
- **Input Check:** If a file path is missing, empty, or binary/non-text (e.g., raw audio), stop and report a clear error. If the transcript is truncated or multi-part, wait until all parts arrive.
- **Project Lookup:** Run `python3 <path-to-skill>/scripts/projects_manager.py list --include-archived` to inspect active projects, archived projects, existing `project_types`, and existing `meetings` filenames:
  - *Ambiguous:* list candidate projects in Step 3.
  - *Archived match:* ask in Step 3 whether to attach as archived or reactivate it.
  - *No match:* propose creating a new project via Capability 2 in Step 3 (proposing Name, Description, Start Date, and `Project Type` via `## Project Types` upfront).
- **Existing Context:** Read the target/candidate project's `README.md` (and relevant files in `meetings/` if present) to match known full names, spot duplicate/completed/changed tasks or superseded decisions, and detect an existing same-day meeting note (ask to merge vs. create separate in Step 3).
- **Metadata:** Extract `meeting_date` (`YYYY-MM-DD`) and title from the prompt, transcript, or filename; if unclear, propose a date (e.g., today) for confirmation.

## 2. Analyze & Extract Key Information
Filter out casual banter and extract the following in English (preserving proper names and acronyms):
- **Attendees & User Identity:** Separate *confirmed attendees*, which speaker is the user (**Me** — from first-person statements or speaker labels), *unresolved speakers* (`Speaker 1`, partial names matched against existing project files when possible), and *people merely mentioned*.
- **What Was Discussed:** Concise bulleted summary of topics and open points.
- **Key Decisions, Project Facts & Reconciliation:** Concrete decisions (distinguished from tentative brainstorming), milestones, scope/idea/resource updates, scheduled next meetings, and updates to existing `README.md` tasks or decisions.
- **Action Items (Who, What, When):** For each commitment, extract:
  - **Owner:** `Me`, a named owner, joint owners (`Me & Alice`), or `Ambiguous/TBD` (e.g., *"we should..."* — propose a guess and ask *"Is this for you, for [Name], or shared?"*).
  - **When:** Resolve relative dates against `meeting_date` and flag missing/vague deadlines or already-elapsed dates on older transcripts (done, overdue, or rescheduled?).
  - **Tracking:** For others' tasks, propose whether to add them to `README.md` as `Waiting on [Owner]` or keep them only in the meeting note.
- **Unclear Points & Sensitivity:** Flag garbled STT phrases, unclear acronyms, contradictions, or potentially sensitive/off-the-record remarks to confirm or omit.

## 3. Propose & Clarify Before Writing (Human-in-the-Loop Gate)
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

## 4. Persist Confirmed Notes & Update Project Files
Apply all user clarifications and write in English (except `## Logs`):
- **Project Pre-Step (if approved):**
  - New project: run `create` per Capability 2 (passing `--allow-new-type` if a new type was confirmed).
  - Reactivate archived project: run `python3 <path-to-skill>/scripts/projects_manager.py reactivate --slug "<YYYYMM-project_slug>" --log "<Exact user prompt>"`.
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
  python3 <path-to-skill>/scripts/projects_manager.py save-meeting \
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

## 5. Final Confirmation Summary
Reply concisely using this template (omit conversational filler):
```markdown
### Meeting Ingested

- **Project:** `[YYYYMM-project_slug]`
- **Meeting Note:** `meetings/YYYYMMDD-<meeting-slug>.md`
- **Attendees Recorded:** [Count] ([Names])
- **Action Items Recorded:** [Total in note] ([Count added/updated in `README.md`])
- **Other `README.md` Sections Updated:** [Sections updated]
```
