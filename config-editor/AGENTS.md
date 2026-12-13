# Config Editor

This folder is a configuration management and patching toolkit for synchronizing shared and agent-specific settings across multiple **Hermes Agent** Docker instances and their sub-profiles (e.g., `hermes-edulogia`, `hermes-gasbuddy`, `hermes-newsreporter`, `hermes-samantha`, `hermes-school`, `hermes-yellowfamily`).

It is designed to be checked out independently via Git sparse checkout (see `README.md`) alongside the `../hermes-*` instance directories.

## Structure

- **`config_editor.py`** — Python CLI and library that searches a directory (optionally recursively with `-r`) for files matching a target `filename` and idempotently inserts or replaces a marker-delimited block identified by `edit_id`.
- **`manifest.toml`** — Declarative manifest defining reusable patch groups (`[groups]`), Docker maintenance settings (`[docker]`), and each Hermes instance and sub-profile (`[instances.*]`).
- **`apply_manifest.py`** — Stdlib-only Python runner (Python 3.11+ `tomllib`) that parses `manifest.toml`, applies patches via `config_editor.py`, validates patch definitions, and executes optional `docker exec` maintenance commands.
- **`reapply_all_config.sh`** — Thin Bash wrapper around `apply_manifest.py` that can be run from any working directory and forwards all CLI flags.
- **`README.md`** — Git sparse-checkout instructions for pulling only this folder.
- **`patch-*.txt`** — Declarative patch files grouped by target file:
  - `patch-env-*.txt` → `.env` (self-hosted tools like SearXNG/Firecrawl/Camofox, Google Vertex credentials, and `BRAIN_*_PATH` variables)
  - `patch-config-*.txt` → `config.yaml` (Google Vertex model defaults and aliases)
  - `patch-agents-*.txt` → `AGENTS.md` (shared BRAIN/language rules and agent-specific operational instructions)
  - `patch-soul-*.txt` → `SOUL.md` (shared behavioral safeguards and agent personas)

## Patch File Format

Each `patch-*.txt` file uses this structure:

````text
edit_id = <unique-block-id>
filename = <target-filename>

```
<content to inject>
```
````

`config_editor.py` wraps the injected block in comment markers based on the target file extension:
- `# BEGIN <edit_id>` / `# END <edit_id>` for `.yml`, `.yaml`, `.env`, `.conf`, `.sh`, `.py` (and default)
- `// BEGIN <edit_id>` / `// END <edit_id>` for `.json`, `.js`, `.ts`
- `<!-- BEGIN <edit_id> -->` / `<!-- END <edit_id> -->` for `.md`, `.html`, `.xml`

## Usage

```bash
# Apply a single patch (add -r to recurse into profiles/subdirectories)
python3 config_editor.py <patch-file.txt> <target-dir> [-r]

# Reapply all config patches defined in manifest.toml (default action)
./reapply_all_config.sh

# Run Docker maintenance commands across containers/profiles
./reapply_all_config.sh --update-skills
./reapply_all_config.sh --set-web-backends
./reapply_all_config.sh --all

# Target specific instance(s) or profile(s), preview, or validate
./reapply_all_config.sh --only samantha --dry-run
./reapply_all_config.sh --only school/prof-socrates --update-skills
./reapply_all_config.sh --validate
```

## Guidelines for Agents

- Follow the `patch-<type>-<name>.txt` naming convention when adding new patches and use a unique `edit_id`.
- Keep `manifest.toml` synchronized when adding, renaming, or removing patches, instances, or profiles, and verify with `./reapply_all_config.sh --validate`.
- Mark local-only secret patches (such as `patch-env-discord.txt`) with `optional = true` in `manifest.toml` so checkouts without secrets skip cleanly.
- Avoid putting raw ` ``` ` lines inside patch payloads unless `config_editor.py` is updated to handle nested code fences.
- Never commit secrets or tokens directly into tracked patch files.
- Keep this `AGENTS.md` updated whenever the folder's scripts, conventions, or structure change.
