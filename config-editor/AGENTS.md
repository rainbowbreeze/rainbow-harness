# Config Editor

This folder is a configuration management and patching toolkit for synchronizing shared and agent-specific settings across multiple **Hermes Agent** Docker instances and their sub-profiles (e.g., `hermes-edulogia`, `hermes-gasbuddy`, `hermes-newsreporter`, `hermes-samantha`, `hermes-school`, `hermes-yellowfamily`).

It is designed to be checked out independently via Git sparse checkout (see `README.md`) alongside the `hermes-*` instance directories (or pointed at them via `base_dir` in `manifest.toml`).

## Structure

- **`config_editor.py`** — Python CLI and library that searches a directory (optionally recursively with `-r`) for files matching a target `filename`, idempotently inserts or replaces a marker-delimited block identified by `edit_id`, and validates Markdown patch files via `--lint`.
- **`manifest.toml`** — Flat declarative manifest defining the `base_dir` containing the `hermes-*` folders (defaults to `".."`, relative to `manifest.toml` or absolute, supporting `~`), Docker maintenance settings (`[docker]`), shared patches applied to every target (`[defaults].all`), and explicit per-target patch lists (`[targets]`) using full `patch-*.md` filenames. Target keys map `<instance>` to `<base_dir>/hermes-<instance>` and `<instance>/<profile>` to `<base_dir>/hermes-<instance>/profiles/<profile>`.
- **`apply_manifest.py`** — Stdlib-only Python runner (Python 3.11+ `tomllib`) that parses `manifest.toml`, applies each listed patch non-recursively via `config_editor.py` (with no filename-based auto-apply), validates patch definitions, and executes optional `docker exec` maintenance commands.
- **`reapply_config.sh`** — Thin Bash wrapper around `apply_manifest.py` that can be run from any working directory and forwards all CLI flags.
- **`README.md`** — Git sparse-checkout instructions for pulling only this folder.
- **`patch-*.md`** — Declarative YAML-frontmatter patch files grouped by target file:
  - `patch-env-*.md` → `.env` (self-hosted tools like SearXNG/Firecrawl/Camofox, Google Vertex credentials, and `BRAIN_*_PATH` variables)
  - `patch-config-*.md` → `config.yaml` (Google Vertex model defaults and aliases)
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

`config_editor.py` wraps the injected block in comment markers based on the target file extension:
- `# BEGIN <edit_id>` / `# END <edit_id>` for `.yml`, `.yaml`, `.env`, `.conf`, `.sh`, `.py` (and default)
- `// BEGIN <edit_id>` / `// END <edit_id>` for `.json`, `.js`, `.ts`
- `<!-- BEGIN <edit_id> -->` / `<!-- END <edit_id> -->` for `.md`, `.html`, `.xml`

## Usage

```bash
# Apply a single patch (add -r to recurse into profiles/subdirectories)
python3 config_editor.py <patch-file> <target-dir> [-r]

# Lint Markdown (.md) patch files without applying changes
python3 config_editor.py --lint                          # All patch-*.md in this folder
python3 config_editor.py --lint patch-soul-samantha.md   # Specific file(s) or directory (-r to recurse)

# Reapply all config patches defined in manifest.toml (default action)
./reapply_config.sh

# Run Docker maintenance commands across containers/profiles
./reapply_config.sh --update-skills
./reapply_config.sh --set-web-backends
./reapply_config.sh --all

# Target specific instance(s) or profile(s), preview, or validate
./reapply_config.sh --only samantha --dry-run
./reapply_config.sh --only school/prof-socrates --update-skills
./reapply_config.sh --validate
```

## Guidelines for Agents

- Follow the `patch-<type>-<name>.md` naming convention with YAML frontmatter when adding new patches and use a unique `edit_id` (unless intentionally sharing one for swappable blocks, such as `patch-google_vertex_credentials`). Empty-body placeholder patches with valid frontmatter are allowed by `--lint`, `--validate`, and apply mode; applying one writes an empty `BEGIN`/`END` marker block.
- For `patch-soul-*.md` files, write instructions in English and second person (`You are...` / imperative), start injected headings at `##`, include at least the four-section template (`## Identity`, `## Voice & Tone`, `## Core Principles`, `## Boundaries`) for personas (additional `##` sections are allowed), and use a single `## <Trait Name>` section with concise bullets for shared traits.
- Keep `manifest.toml` synchronized when adding, renaming, or removing patches, instances, or profiles (list full `patch-*.md` filenames explicitly on each target, since manifest patching is non-recursive and never auto-applies patches by name), and verify with `./reapply_config.sh --validate` and `python3 config_editor.py --lint`.
- Every patch listed in `manifest.toml` must exist on disk; missing patch files are reported as errors by both `--validate` and apply mode.
- Keep `config_editor.py` and `apply_manifest.py` fully type-annotated so strict static type checkers (such as Pyright/Pylance) pass cleanly.
- Never commit secrets or tokens directly into tracked patch files.
- Keep this `AGENTS.md` updated whenever the folder's scripts, conventions, or structure change.
