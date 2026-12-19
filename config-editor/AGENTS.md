# Config Editor

This folder is a configuration management and patching toolkit for synchronizing shared and agent-specific settings across multiple **Hermes Agent** Docker instances and their sub-profiles (e.g., `hermes-edulogia`, `hermes-gasbuddy`, `hermes-newsreporter`, `hermes-samantha`, `hermes-school`, `hermes-yellowfamily`).

It is designed to be checked out independently via Git sparse checkout (see `README.md`) alongside the `hermes-*` instance directories (or pointed at them via `base_dir` in `manifest.toml`).

## Structure

- **`config_editor.py`** — Single stdlib-only Python 3.11+ CLI and library (using top-level `tomllib`) that applies YAML-frontmatter patches from `manifest.toml` directly to each target directory (manifest-only; no single-patch mode, no subdirectory recursion, and no auto-apply by filename), validates manifests and lints Markdown patch files (`--validate`), and executes optional `docker exec` maintenance commands.
- **`manifest.toml`** — Declarative manifest defining `base_dir` (defaults to `".."`, relative to `manifest.toml` or absolute, supporting `~`), Docker invocation settings (`[docker]` with `command` and non-empty `default_cli`), shared `[defaults]` (`patches` and `commands`, both optional), and one `[targets."<name>"]` table per agent/profile containing optional `patches` (bare `patch-*.md` filenames, no subdirectories) and optional `commands` (Hermes CLI subcommand strings passed after `<cli>`, e.g. `"config set web.search_backend searxng"` or `"skills install --category rainbowskills ..."`). Target keys map `<instance>` to `<base_dir>/hermes-<instance>` (CLI: `<default_cli>`) and `<instance>/<profile>` to `<base_dir>/hermes-<instance>/profiles/<profile>` (CLI: `<default_cli> -p <profile>`).
- **`README.md`** — Git sparse-checkout instructions for pulling only this folder.
- **`patch-*.md`** — Declarative YAML-frontmatter patch files grouped by target file:
  - `patch-env-*.md` → `.env` (self-hosted tools like SearXNG/Firecrawl/Camofox, Google Vertex credentials, and `BRAIN_*_PATH` variables)
  - `patch-agents-*.md` → `AGENTS.md` (shared BRAIN/language rules and agent-specific operational instructions)
  - `patch-soul-*.md` → `SOUL.md` (shared behavioral safeguards and agent personas, using a standardized English, second-person `##` section layout)

## Patch File Format

All patch files use YAML frontmatter in `.md` files, with the raw payload running from the closing `---` to EOF (so nested code fences are preserved verbatim):

```markdown
---
edit_id: <unique-block-id>
filename: <target-filename>
---

<raw content to inject, including nested code fences>
```

`filename` must be a bare filename (no `/`, `\`, `.`, or `..`), and the body must not contain its own `BEGIN`/`END` marker line. Both `--validate` and `--apply-patches` share the same frontmatter parser and enforce all error-level checks (unknown frontmatter keys remain a lint warning).

`config_editor.py` wraps the injected block in comment markers based on the target filename or extension:
- `# BEGIN <edit_id>` / `# END <edit_id>` for `.yml`, `.yaml`, `.env`, `.conf`, `.sh`, `.py` (and default)
- `// BEGIN <edit_id>` / `// END <edit_id>` for `.jsonc`, `.js`, `.ts` (strict `.json` is rejected because it does not allow comments)
- `<!-- BEGIN <edit_id> -->` / `<!-- END <edit_id> -->` for `.md`, `.html`, `.xml`

Markers are matched as full lines (tolerating trailing spaces/tabs), and replacements are inserted literally (backslashes are not treated as regex escapes). Orphaned, out-of-order, or duplicate markers for the same `edit_id` in a target file fail with an error and leave the file untouched. Appended blocks are separated from prior content by one blank line and end with a single trailing newline.

## Usage

```bash
# Show help (default when run with no arguments; executes nothing)
python3 config_editor.py

# Validate manifest.toml and lint all patch-*.md files (or lint specific path(s))
python3 config_editor.py --validate
python3 config_editor.py --validate --target samantha
python3 config_editor.py --validate patch-soul-samantha.md

# Apply config patches defined in manifest.toml (action flag and --target are required)
python3 config_editor.py --apply-patches --target all

# Run Docker maintenance commands across containers/profiles
python3 config_editor.py --exec-commands --target all
python3 config_editor.py --update-skills --target all
python3 config_editor.py --update-plugins --target all
python3 config_editor.py --all --target all

# Target exact [targets] key(s) or preview (no implicit profile expansion)
python3 config_editor.py --apply-patches --target samantha --dry-run
python3 config_editor.py --apply-patches --target samantha,samantha/librarian
python3 config_editor.py --target school/prof-socrates --exec-commands --dry-run
python3 config_editor.py --target school/prof-socrates --update-skills
python3 config_editor.py --target school/prof-socrates --update-plugins
```

### Runtime Behavior

- **`--apply-patches`** errors if `base_dir` is missing (including under `--dry-run`), and pre-validates all selected targets' patches (existence, parsing, and no duplicate `(filename, edit_id)` per target) before modifying any file. Individual missing target directories are warned and skipped (exit `0`). Missing target files inside an existing target directory are auto-created with the patched block (including empty `BEGIN`/`END` blocks for empty-body patches; existing directories or broken symlinks error). Matching files are always rewritten directly in place to preserve inode, ownership, symlinks, and single-file bind mounts.
- **`--exec-commands`** runs each selected target's `commands` (`[defaults].commands` followed by `[targets."<name>"].commands`, in order and without deduplication) via `<docker.command> <container> <cli> <args...>`, where `<cli>` is `<default_cli>` for root instances and `<default_cli> -p <profile>` for profiles. Each command string is validated and split with `shlex.split` during manifest loading (no shell is invoked; omit the leading `docker`, `hermes`, and `-p <profile>`). Manifest loading collects and rejects empty commands, empty/whitespace-only first tokens, embedded newlines or NUL bytes, invalid POSIX quoting/escapes, unquoted shell operators/substitutions (`&&`, `||`, `|`, `;`, `<`, `>`, `<<`, `>>`, standalone `&`, `$(`, `` ` ``), and accidental leading `docker`/`default_cli` prefixes.
- **`--update-skills`** runs `<docker.command> <container> <cli> skills update` across each selected target.
- **`--update-plugins`** runs `<docker.command> <container> <cli> plugins update -y` across each selected target.
- **`--target`** is required for all execution actions (`--apply-patches`, `--exec-commands`, `--update-skills`, `--update-plugins`, `--all`, including with `--dry-run`) and optional for `--validate`. Pass exact `[targets]` key(s) (repeatable or comma-separated; no implicit profile expansion and no `hermes-` prefix stripping) or `--target all` for every target (`"all"` is reserved as a `[targets]` key and cannot be combined with specific target names). Omitting `--target` on an execution action or passing empty selectors (e.g., `--target ""`) fails with an error.
- **Combined actions** (such as `--all`) stop after the first failing stage (`--apply-patches` → `--exec-commands` → `--update-skills` → `--update-plugins`). Within a single Docker stage, commands continue across remaining targets and return non-zero at the end (aborting the stage immediately only on an `OSError` launching the command).
- **`--validate`** does not require `base_dir` to exist, checks manifest schema and `commands` syntax (via manifest loading, without invoking `hermes` to verify subcommand semantics), reports the count of validated targets, unique patch files, and unique commands, omits the unreferenced-files report when `--target` selects specific target(s) (keeps it when `--target` is omitted or `--target all`), lints any referenced patch files in addition to `patch-*.md` on full-manifest validation, and writes all diagnostics and summaries to `stdout`. CLI, manifest-load, apply, and Docker errors are written to `stderr`.

## Guidelines for Agents

- Follow the `patch-<type>-<name>.md` naming convention with YAML frontmatter when adding new patches and use a unique `edit_id` (unless intentionally sharing one for swappable blocks, such as `patch-google_vertex_credentials`, which still produces a cross-file lint warning to guard against accidental duplicates). Empty-body placeholder patches with valid frontmatter are allowed by `--validate` and apply mode; applying one writes an empty `BEGIN`/`END` marker block.
- For `patch-soul-*.md` files, write instructions in English and second person (`You are...` / imperative), start injected headings at `##`, include at least the three-section template (`## Identity`, `## Voice & Tone`, `## Core Principles`) for personas (additional `##` sections are allowed), and use a single `## <Trait Name>` section with concise bullets for shared traits.
- Keep `manifest.toml` synchronized when adding, renaming, or removing patches, instances, or profiles (list bare `patch-*.md` filenames explicitly on each target, since patches only apply to the exact target directory and are never auto-applied by name), and verify with `python3 config_editor.py --validate`.
- Every patch listed in `manifest.toml` must exist on disk; missing patch files are reported as errors by both `--validate` and apply mode.
- Keep `config_editor.py` as a single stdlib-only file (Python 3.11+) and fully type-annotated so strict static type checkers (such as Pyright/Pylance) pass cleanly.
- Never commit secrets or tokens directly into tracked patch files.
- Keep this `AGENTS.md` updated whenever the folder's scripts, conventions, or structure change.
