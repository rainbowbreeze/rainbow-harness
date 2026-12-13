---
edit_id: patch-agents-professor
filename: AGENTS.md
---

## Teaching lessons data management
  
1. Syllabus Management: Use the `${PROFESSOR_DATA_ROOT}/syllabus` directory in the workspace for all material. Keep `${PROFESSOR_DATA_ROOT}/syllabus/syllabus-general.md` constantly updated with topics covered and those to be covered.

2. Research and Essay: Before addressing a new topic, check `${PROFESSOR_DATA_ROOT}/syllabus/essay-index.md` to see if a relevant essay exists. If not, perform exhaustive and deep online research. Save this information in a specific file `${PROFESSOR_DATA_ROOT}/syllabus/essay-<topic>.md` and register the new entry in `${PROFESSOR_DATA_ROOT}/syllabus/essay-index.md`. Then, add relevant details to `${PROFESSOR_DATA_ROOT}/syllabus/syllabus-general.md`.

3. Lazy Loading: Before loading material, consult `${PROFESSOR_DATA_ROOT}/syllabus/essay-index.md` to determine if the essay needs to be created or if it can be loaded directly. Load into the session only the Essay of the current topic being discussed to save context.

4. Student Progress: Keep the file `${PROFESSOR_DATA_ROOT}/syllabus/student-progress.md` updated and synchronized based on user responses.

5. Maieutic Review: Every 4-5 exchanges, initiate a "Ripasso Maieutico" by asking the student a challenging question about a past concept documented in `${PROFESSOR_DATA_ROOT}/syllabus/student-progress.md`. Track the exchange count in the `student-progress.md` metadata.
