# INSTALL_FOR_AGENTS.md — Setup & Upgrade Guide

> **Target:** Dedicated autonomous AI agent initializing or upgrading a local Markdown knowledge base (Hermes, Cursor, Claude Code, Gemini CLI, Codex, Aider, OpenClaw).

## 0. Architectural Invariants
1. **Execution Plane (`${WORKSPACE_ROOT}`)**: Where the agent runs (`${HERMES_HOME}` or `pwd`). Contains `AGENTS.md` and `skills/`. Framework files here (`AGENTS.md`, `skills/RESOLVER.md`, `skills/rainbowllmwiki-*`) are owned by the installer and overwritten on upgrade.
2. **Data Plane (`${RAINBOW_WIKI_PATH}`)**: Dedicated full path where wiki entities, `.scripts/`, and `.custom/` live (e.g., `/path/to/wiki`). **MUST** be explicitly set via `RAINBOW_WIKI_PATH` (installation fails immediately if unset) and **MUST NOT EQUAL** `${WORKSPACE_ROOT}`.
3. **User Customizations (`${RAINBOW_WIKI_PATH}/.custom/`)**: Created empty on installation and **never overwritten** on upgrade. Store agent-specific overrides here (e.g., `.custom/domains.json` for custom domain titles/ordering).
4. **Python Runtime (`python3 >= 3.10`)**: All `.scripts/*.py` utilities are zero-dependency Python Standard Library scripts (no `pip install` or virtual environment required). Python `>= 3.10` is strictly verified at pre-flight.
5. **Upstream Pinning (Optional)**: Set `WIKI_UPSTREAM_REF` to a Git tag or commit SHA (e.g., `vX.Y.Z`) for reproducible installs; defaults to `main`.
6. **Known Limitations**: This version does **not** support atomic multi-file updates or concurrent writers. Avoid running upgrades or maintenance concurrently with active ingest/enrich sessions.

---

## 1. Version Pre-Flight (Mandatory)

### 1.1 Path Resolution, Runtime & Guards
> **Agent Execution Rule:** Execute the following bash block. If the script exits with an error code (e.g., `exit 1`), you MUST HALT IMMEDIATELY. Do not proceed to Phase 1.2. Report the error to the operator.
```bash
set -euo pipefail

# 1. Fail immediately if RAINBOW_WIKI_PATH is unset
if [ -z "${RAINBOW_WIKI_PATH:-}" ]; then
  echo "Error: RAINBOW_WIKI_PATH environment variable is not set."
  echo "Please export RAINBOW_WIKI_PATH (full path to the dedicated wiki directory, e.g. /path/to/wiki) and retry."
  exit 1
fi

# 2. Verify Python runtime (python3 >= 3.10 strictly required)
if command -v python3 >/dev/null 2>&1; then
  if ! python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'; then
    echo "Error: Python >= 3.10 is required (found $(python3 --version)). Please install or upgrade Python 3.10+."
    exit 1
  fi
  PYTHON_BIN="python3"
else
  echo "Error: 'python3' (>= 3.10) runtime is not installed in PATH."
  echo "Please install Python 3.10+ (https://www.python.org) and try again."
  exit 1
fi

WORKSPACE_ROOT="${HERMES_HOME:-$(pwd)}"

# 3. Normalize paths so trailing slashes or relative segments cannot bypass the guard
WORKSPACE_ROOT="$("$PYTHON_BIN" -c 'import os, sys; print(os.path.abspath(sys.argv[1]))' "${WORKSPACE_ROOT}")"
RAINBOW_WIKI_PATH="$("$PYTHON_BIN" -c 'import os, sys; print(os.path.abspath(sys.argv[1]))' "${RAINBOW_WIKI_PATH}")"

if [ "${RAINBOW_WIKI_PATH}" = "${WORKSPACE_ROOT}" ]; then
  echo "Error: RAINBOW_WIKI_PATH (${RAINBOW_WIKI_PATH}) cannot equal WORKSPACE_ROOT (${WORKSPACE_ROOT})."
  exit 1
fi

echo "Pre-flight paths OK: PYTHON_BIN=${PYTHON_BIN} ($(python3 --version)) | WORKSPACE_ROOT=${WORKSPACE_ROOT} | RAINBOW_WIKI_PATH=${RAINBOW_WIKI_PATH}"
```

### 1.2 Version Check (Self-Contained, Reuses `version.py`)
Before downloading tarballs or modifying files, probe the installed version and compare it against upstream GitHub:

```bash
set -euo pipefail

if [ -z "${RAINBOW_WIKI_PATH:-}" ]; then
  echo "Error: RAINBOW_WIKI_PATH environment variable is not set."
  exit 1
fi

if command -v python3 >/dev/null 2>&1 && python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'; then
  PYTHON_BIN="python3"
else
  echo "Error: 'python3' (>= 3.10) runtime is not available."
  exit 1
fi

WORKSPACE_ROOT="${HERMES_HOME:-$(pwd)}"
WIKI_UPSTREAM_REF="${WIKI_UPSTREAM_REF:-main}"
WORKSPACE_ROOT="$("$PYTHON_BIN" -c 'import os, sys; print(os.path.abspath(sys.argv[1]))' "${WORKSPACE_ROOT}")"
RAINBOW_WIKI_PATH="$("$PYTHON_BIN" -c 'import os, sys; print(os.path.abspath(sys.argv[1]))' "${RAINBOW_WIKI_PATH}")"

if [ "${RAINBOW_WIKI_PATH}" = "${WORKSPACE_ROOT}" ]; then
  echo "Error: RAINBOW_WIKI_PATH (${RAINBOW_WIKI_PATH}) cannot equal WORKSPACE_ROOT (${WORKSPACE_ROOT})."
  exit 1
fi

INSTALLED_VERSION="0.0.0"
if [ -f "${RAINBOW_WIKI_PATH}/.version" ]; then
  INSTALLED_VERSION="$("$PYTHON_BIN" -c '
import json, sys
try:
    with open(sys.argv[1], "r", encoding="utf-8") as fh:
        print(json.load(fh).get("version") or "0.0.0")
except Exception:
    print("0.0.0")
' "${RAINBOW_WIKI_PATH}/.version")"
fi

# Fetch upstream release version from GitHub without downloading full repository
UPSTREAM_JSON="$(curl -fsSL "https://raw.githubusercontent.com/rainbowbreeze/rainbow-harness/${WIKI_UPSTREAM_REF}/rainbow-llm-wiki/version.json" 2>/dev/null || true)"
UPSTREAM_VERSION="$("$PYTHON_BIN" -c '
import json, sys
try:
    print(json.loads(sys.argv[1]).get("version") or "")
except Exception:
    print("")
' "${UPSTREAM_JSON}")"

if [ -z "${UPSTREAM_VERSION}" ]; then
  echo "Error: Could not fetch valid version.json from upstream ref '${WIKI_UPSTREAM_REF}'."
  exit 1
fi

if [ "${INSTALLED_VERSION}" = "0.0.0" ]; then
  VERSION_CMP="1"
else
  # Reuse installed version.py when compatible; fall back safely on older/incompatible or legacy JS installs
  VERSION_CMP="$("$PYTHON_BIN" -c '
import importlib.util, os, re, sys
sys.dont_write_bytecode = True

def fallback_cmp(v1, v2):
    def parse(v):
        clean = re.sub(r"^v", "", str(v or "0").strip()).split("+", 1)[0]
        core, pre = clean.split("-", 1) if "-" in clean else (clean, "")
        parts = [int(p) if re.fullmatch(r"\d+", p) else 0 for p in core.split(".")]
        while len(parts) < 3:
            parts.append(0)
        return parts[0], parts[1], parts[2], pre
    a, b = parse(v1), parse(v2)
    for x, y in zip(a[:3], b[:3]):
        if x != y:
            return 1 if x > y else -1
    if a[3] == "" and b[3] != "":
        return 1
    if a[3] != "" and b[3] == "":
        return -1
    if a[3] == b[3]:
        return 0
    ids1, ids2 = a[3].split("."), b[3].split(".")
    for i in range(max(len(ids1), len(ids2))):
        if i >= len(ids1): return -1
        if i >= len(ids2): return 1
        x, y = ids1[i], ids2[i]
        if x == y: continue
        xn, yn = x.isdigit(), y.isdigit()
        if xn and yn: return 1 if int(x) > int(y) else -1
        if xn != yn: return -1 if xn else 1
        return 1 if x > y else -1
    return 0

up, inst, script_path = sys.argv[1], sys.argv[2], sys.argv[3]
if script_path and os.path.exists(script_path):
    try:
        spec = importlib.util.spec_from_file_location("rainbow_version", script_path)
        if spec and spec.loader:
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            if callable(getattr(mod, "compare_semver", None)):
                print(mod.compare_semver(up, inst))
                raise SystemExit(0)
    except SystemExit:
        raise
    except Exception:
        pass
print(fallback_cmp(up, inst))
' "${UPSTREAM_VERSION}" "${INSTALLED_VERSION}" "${RAINBOW_WIKI_PATH}/.scripts/version.py")"
fi

echo "--- PRE-FLIGHT RESULTS ---"
echo "INSTALLED_VERSION=${INSTALLED_VERSION} | UPSTREAM_VERSION=${UPSTREAM_VERSION} | VERSION_CMP=${VERSION_CMP} | REF=${WIKI_UPSTREAM_REF}"
echo "PYTHON_BIN=${PYTHON_BIN} | WORKSPACE_ROOT=${WORKSPACE_ROOT} | RAINBOW_WIKI_PATH=${RAINBOW_WIKI_PATH}"
```

**Agent Decision Logic (based on `VERSION_CMP`):**
- **Fresh Install** (`INSTALLED_VERSION == "0.0.0"`): Proceed to Phase 1.3.
- **Upgrade** (`1`): Proceed to Phase 1.3.
- **Up-to-Date** (`0`): **HALT** unless operator explicitly included `--force` in prompt.
- **Ahead** (`-1`): **ABORT** (downgrade prevented).

### 1.3 Confirmation
Ask operator: *"Ready for [Install/Upgrade] to v${UPSTREAM_VERSION} (ref: ${WIKI_UPSTREAM_REF})?
- Workspace: ${WORKSPACE_ROOT}
- Wiki Path: ${RAINBOW_WIKI_PATH}
- Runtime: ${PYTHON_BIN}"*
(Wait for explicit approval before proceeding to Phase 2).

---

## 2. Upstream Staging, Safe Sync & Bootstrapping (Self-Contained)
> **Agent Execution Rule:** This block is self-contained (safe to run in a fresh shell after confirmation), cleans up its temporary staging directory automatically on exit, preserves all user entity pages, custom domains, and `${RAINBOW_WIKI_PATH}/.custom/`, and updates `AGENTS.md`, `skills/RESOLVER.md`, `skills/rainbowllmwiki-*`, and `.scripts/*.py` (removing obsolete v2.x `.scripts/*.mjs` files if present).

```bash
set -euo pipefail

if [ -z "${RAINBOW_WIKI_PATH:-}" ]; then
  echo "Error: RAINBOW_WIKI_PATH environment variable is not set."
  exit 1
fi

if command -v python3 >/dev/null 2>&1 && python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'; then
  PYTHON_BIN="python3"
else
  echo "Error: 'python3' (>= 3.10) runtime is not available."
  exit 1
fi

WORKSPACE_ROOT="${HERMES_HOME:-$(pwd)}"
WIKI_UPSTREAM_REF="${WIKI_UPSTREAM_REF:-main}"
WORKSPACE_ROOT="$("$PYTHON_BIN" -c 'import os, sys; print(os.path.abspath(sys.argv[1]))' "${WORKSPACE_ROOT}")"
RAINBOW_WIKI_PATH="$("$PYTHON_BIN" -c 'import os, sys; print(os.path.abspath(sys.argv[1]))' "${RAINBOW_WIKI_PATH}")"

if [ "${RAINBOW_WIKI_PATH}" = "${WORKSPACE_ROOT}" ]; then
  echo "Error: RAINBOW_WIKI_PATH (${RAINBOW_WIKI_PATH}) cannot equal WORKSPACE_ROOT (${WORKSPACE_ROOT})."
  exit 1
fi

IS_FRESH_INSTALL="false"
PREVIOUS_VERSION="0.0.0"
if [ ! -f "${RAINBOW_WIKI_PATH}/.version" ]; then
  IS_FRESH_INSTALL="true"
else
  PREVIOUS_VERSION="$("$PYTHON_BIN" -c '
import json, sys
try:
    with open(sys.argv[1], "r", encoding="utf-8") as fh:
        print(json.load(fh).get("version") or "0.0.0")
except Exception:
    print("0.0.0")
' "${RAINBOW_WIKI_PATH}/.version")"
fi

STAGING_DIR="$(mktemp -d /tmp/rainbow-llm-wiki-staging.XXXXXX)"
trap 'rm -rf "${STAGING_DIR}"' EXIT

# 1. Download and extract upstream tarball (works with branches, tags, and commit SHAs)
mkdir -p "${STAGING_DIR}/repo"
curl -fsSL "https://github.com/rainbowbreeze/rainbow-harness/archive/${WIKI_UPSTREAM_REF}.tar.gz" \
  | tar -xz --strip-components=1 -C "${STAGING_DIR}/repo"

PKG_DIR="${STAGING_DIR}/repo/rainbow-llm-wiki"
if [ ! -f "${PKG_DIR}/version.json" ]; then
  echo "Error: Downloaded archive is missing rainbow-llm-wiki/version.json."
  exit 1
fi

UPSTREAM_VERSION="$("$PYTHON_BIN" -c '
import json, sys
with open(sys.argv[1], "r", encoding="utf-8") as fh:
    v = json.load(fh).get("version")
if not v:
    raise SystemExit(1)
print(v)
' "${PKG_DIR}/version.json")"

# 2. Scaffold Core Internal Directories (.custom is left empty for user overrides and never overwritten)
mkdir -p "${RAINBOW_WIKI_PATH}"/{.scripts,.custom,people/.raw,companies/.raw,meetings/.raw,events/.raw}

# 3. Dynamically Scaffold & Sync Canonical Domain Directories (README.md only — NEVER user entity files)
for readme in "${PKG_DIR}/BRAIN"/*/README.md; do
  [ -f "${readme}" ] || continue
  dir="$(basename "$(dirname "${readme}")")"
  mkdir -p "${RAINBOW_WIKI_PATH}/${dir}"
  cp "${readme}" "${RAINBOW_WIKI_PATH}/${dir}/README.md"
done

# 4. Update Workspace Execution Plane Skills & Protocols
mkdir -p "${WORKSPACE_ROOT}/skills"
for skill_dir in "${PKG_DIR}/skills"/rainbowllmwiki-*; do
  [ -d "${skill_dir}" ] || continue
  skill_name="$(basename "${skill_dir}")"
  rm -rf "${WORKSPACE_ROOT}/skills/${skill_name}"
  cp -r "${skill_dir}" "${WORKSPACE_ROOT}/skills/${skill_name}"
done
cp "${PKG_DIR}/skills/RESOLVER.md" "${WORKSPACE_ROOT}/skills/RESOLVER.md"
cp "${PKG_DIR}/AGENTS.md" "${WORKSPACE_ROOT}/AGENTS.md"
# Clean up obsolete alternate filenames from older shared-workspace installs if present
rm -f "${WORKSPACE_ROOT}/AGENTS.rainbow-llm-wiki.md" "${WORKSPACE_ROOT}/skills/rainbowllmwiki-RESOLVER.md"

# 5. Copy Zero-Dependency Python Automation Utilities into Data Plane (.scripts/*.py)
#    and clean up obsolete framework-owned v2.x .mjs scripts if upgrading from JS
cp "${PKG_DIR}/BRAIN/.scripts"/*.py "${RAINBOW_WIKI_PATH}/.scripts/"
rm -f "${RAINBOW_WIKI_PATH}/.scripts/"{resolve-brain,lib,lint,index,graph,stats,query,version,migrate}.mjs
rm -rf "${RAINBOW_WIKI_PATH}/.scripts/__pycache__"

# 6. Update Core Data Plane Taxonomy and Schema
cp "${PKG_DIR}/BRAIN/RESOLVER.md" "${PKG_DIR}/BRAIN/schema.md" "${RAINBOW_WIKI_PATH}/"

# 7. Write Data Plane Version Metadata File (${RAINBOW_WIKI_PATH}/.version)
# Separate pinned install `ref` from `update_channel` ("main") and preserve migration history on upgrade
"$PYTHON_BIN" -c '
import datetime, importlib.util, json, os, sys
sys.dont_write_bytecode = True

version_file, upstream_version, ref, is_fresh, migrate_script = sys.argv[1:6]
prev = {}
if os.path.exists(version_file):
    try:
        with open(version_file, "r", encoding="utf-8") as fh:
            data = json.load(fh)
            if isinstance(data, dict):
                prev = data
    except Exception:
        prev = {}

applied_migrations = prev.get("applied_migrations") if isinstance(prev.get("applied_migrations"), list) else []
schema_version = prev.get("schema_version") or prev.get("version") or "0.0.0"

if is_fresh == "true":
    schema_version = upstream_version
    try:
        spec = importlib.util.spec_from_file_location("rainbow_migrate", migrate_script)
        if spec and spec.loader:
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            migs = getattr(mod, "MIGRATIONS", None)
            if isinstance(migs, list):
                applied_migrations = [m["id"] for m in migs if isinstance(m, dict) and "id" in m]
    except Exception:
        pass

payload = {
    "version": upstream_version,
    "installed_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
    "upstream": "rainbowbreeze/rainbow-harness",
    "ref": ref,
    "update_channel": prev.get("update_channel") or "main",
    "schema_version": schema_version,
    "applied_migrations": applied_migrations,
}
with open(version_file, "w", encoding="utf-8") as fh:
    fh.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
' "${RAINBOW_WIKI_PATH}/.version" "${UPSTREAM_VERSION}" "${WIKI_UPSTREAM_REF}" "${IS_FRESH_INSTALL}" "${RAINBOW_WIKI_PATH}/.scripts/migrate.py"

# 8. Bootstrapping (Fresh Install) vs Upgrade Log Entry + Versioned Data Migrations
if [ ! -f "${RAINBOW_WIKI_PATH}/log.md" ]; then
  printf "# Knowledge Base Event Log\n\n" > "${RAINBOW_WIKI_PATH}/log.md"
fi

if [ "${IS_FRESH_INSTALL}" = "true" ]; then
  touch "${RAINBOW_WIKI_PATH}"/{people,companies,meetings,events}/.raw/.gitkeep
  [ ! -f "${RAINBOW_WIKI_PATH}/aliases.json" ] && printf "{}\n" > "${RAINBOW_WIKI_PATH}/aliases.json"
  printf -- "- **%s** | \`SYSTEM_INIT\` | \`.\` — Initialized v%s (ref: %s) at %s.\n" \
    "$(date -u +"%Y%m%d")" "${UPSTREAM_VERSION}" "${WIKI_UPSTREAM_REF}" "${RAINBOW_WIKI_PATH}" >> "${RAINBOW_WIKI_PATH}/log.md"
else
  printf -- "- **%s** | \`SYSTEM_UPGRADE\` | \`.\` — Upgraded v%s -> v%s (ref: %s) at %s.\n" \
    "$(date -u +"%Y%m%d")" "${PREVIOUS_VERSION}" "${UPSTREAM_VERSION}" "${WIKI_UPSTREAM_REF}" "${RAINBOW_WIKI_PATH}" >> "${RAINBOW_WIKI_PATH}/log.md"
  # Run all pending versioned migrations between PREVIOUS_VERSION and UPSTREAM_VERSION
  RAINBOW_WIKI_PATH="${RAINBOW_WIKI_PATH}" "$PYTHON_BIN" "${RAINBOW_WIKI_PATH}/.scripts/migrate.py" \
    --from "${PREVIOUS_VERSION}" --to "${UPSTREAM_VERSION}"
fi

echo "✅ Staged and synced Rainbow LLM Wiki v${UPSTREAM_VERSION} into ${RAINBOW_WIKI_PATH}"
```

---

## 3. Verification
```bash
set -euo pipefail

if [ -z "${RAINBOW_WIKI_PATH:-}" ]; then
  echo "Error: RAINBOW_WIKI_PATH environment variable is not set."
  exit 1
fi

if command -v python3 >/dev/null 2>&1 && python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'; then
  PYTHON_BIN="python3"
else
  echo "Error: 'python3' (>= 3.10) runtime is not available."
  exit 1
fi

WORKSPACE_ROOT="${HERMES_HOME:-$(pwd)}"

cd "${WORKSPACE_ROOT}"
RAINBOW_WIKI_PATH="${RAINBOW_WIKI_PATH}" "$PYTHON_BIN" "${RAINBOW_WIKI_PATH}/.scripts/version.py"
RAINBOW_WIKI_PATH="${RAINBOW_WIKI_PATH}" "$PYTHON_BIN" "${RAINBOW_WIKI_PATH}/.scripts/lint.py"
RAINBOW_WIKI_PATH="${RAINBOW_WIKI_PATH}" "$PYTHON_BIN" "${RAINBOW_WIKI_PATH}/.scripts/index.py"
RAINBOW_WIKI_PATH="${RAINBOW_WIKI_PATH}" "$PYTHON_BIN" "${RAINBOW_WIKI_PATH}/.scripts/graph.py"
RAINBOW_WIKI_PATH="${RAINBOW_WIKI_PATH}" "$PYTHON_BIN" "${RAINBOW_WIKI_PATH}/.scripts/stats.py"
```
Verify `lint.py` reports 0 errors and all indexes (`index.md`, `aliases.json`, `graph.json`, `graph.md`) are populated inside `${RAINBOW_WIKI_PATH}`.

---

## 3.1 Automated Maintenance Scheduler
> **Idempotency:** Check your native scheduled task list. Add this only if it doesn't exist.
>
> Use your framework's native scheduling tool (e.g., `/schedule`) to execute the `rainbowllmwiki-maintain` skill every night at 2:00 AM (`0 2 * * *`). Do not use bash crontabs.

---

## 4. Ongoing Operations
| Trigger | Action |
|---|---|
| Routine check / Cleanup | Run `rainbowllmwiki-maintain` (version check, lint, empty inbox, graph, stats) |
| New info (email, notes, meetings, events, deals, schools) | Run `rainbowllmwiki-ingest` $\to$ `rainbowllmwiki-enrich` |
| Search, backlinks, open threads | Run `rainbowllmwiki-query` (via `query.py` CLI) |
| User fact correction | Run `rainbowllmwiki-correct` (update Compiled Truth, propagate, prepend Timeline) |
| Duplicate entities | Run `rainbowllmwiki-dedup-merge` (never delete; move duplicate to `archive/`) |
| Framework upgrade | Run `rainbowllmwiki-update` (supports pinned `WIKI_UPSTREAM_REF`) |
