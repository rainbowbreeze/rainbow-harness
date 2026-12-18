---
edit_id: patch-agents-brain_mainfolder
filename: AGENTS.md
---

## BRAIN Knowledge Repository

All notes, documentation, and domain files live under `$BRAIN_ROOT_PATH`. If `$BRAIN_ROOT_PATH` is unset or unreachable, stop and inform the user instead of writing to the local workspace.

### Lazy Loading & Routing
- Do not place content files at the root of `$BRAIN_ROOT_PATH` (only `README.md` belongs there).
- If a dedicated skill or domain env var (such as `$BRAIN_*_PATH` or `$PROFESSOR_DATA_ROOT`) already routes the task, follow that skill or domain `AGENTS.md` directly — domain-specific rules take precedence over the defaults below.
- Otherwise, read `$BRAIN_ROOT_PATH/README.md` once per session before reading or writing knowledge, and read the target domain's `AGENTS.md` before reading or writing inside that subfolder. Reference full paths instead of changing the working directory.

### Structure & Discovery
- **One folder per domain:** Each knowledge domain lives in its own subfolder under `$BRAIN_ROOT_PATH` with a static `AGENTS.md` at the domain root defining its purpose, schema, and rules (no nested `AGENTS.md` files; no empty domain folders).
- **Naming:** Use `kebab-case` for files and folders, except `README.md`, `AGENTS.md`, and conventions specified by a domain's `AGENTS.md` or skill (e.g., `INDEX.md`).
- **Discover from disk, do not hand-index:** Do not maintain a manual `## Contents` file list in `AGENTS.md`. Discover files via directory listing or search, add brief YAML frontmatter (`title`, `summary`, `tags`, `updated`) to general Markdown notes, and maintain an index file only when a domain's `AGENTS.md` or skill explicitly requires it.

### Domain Lifecycle
Prefer existing domains in `$BRAIN_ROOT_PATH/README.md`. Confirm with the user before creating, renaming, or deleting a top-level domain folder:
- **Add:** Create `$BRAIN_ROOT_PATH/<domain>/` with a static `AGENTS.md` (rules only) and at least one content file, then add an alphabetical row to `$BRAIN_ROOT_PATH/README.md`:
  `| [<domain>](<domain>/) | Brief description of purpose, scope, and owning skill (if any) |`
- **Rename or delete:** Update (preserving alphabetical order) or remove the domain's row in `$BRAIN_ROOT_PATH/README.md`.
