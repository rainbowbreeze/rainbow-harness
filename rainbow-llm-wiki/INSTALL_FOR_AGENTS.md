# INSTALL_FOR_AGENTS.md — Setup & Upgrade Guide

> **Target:** Dedicated autonomous AI agent initializing or upgrading a local Markdown knowledge base (Hermes, Cursor, Claude Code, Gemini CLI, Codex, Aider, OpenClaw).

## 0. Architectural Invariants
1. **Execution Plane (`${WORKSPACE_ROOT}`)**: Where the agent runs (`${HERMES_HOME}` or `pwd`). Contains `AGENTS.md` and `skills/`. Framework files here (`AGENTS.md`, `skills/RESOLVER.md`, `skills/rainbowllmwiki-*`) are owned by the installer and overwritten on upgrade.
2. **Data Plane (`${RAINBOW_WIKI_PATH}`)**: Dedicated full path where wiki entities, `.scripts/`, and `.custom/` live (e.g., `/path/to/wiki`). **MUST** be explicitly set via `RAINBOW_WIKI_PATH` (installation fails immediately if unset) and **MUST NOT EQUAL** `${WORKSPACE_ROOT}`.
3. **User Customizations (`${RAINBOW_WIKI_PATH}/.custom/`)**: Created empty on installation and **never overwritten** on upgrade. Store agent-specific overrides here (e.g., `.custom/domains.json` for custom domain titles/ordering).
4. **JS Runtime (`bun` preferred; `node >= 18` fallback)**: All `.scripts/*.mjs` utilities are zero-dependency standard ESM. `bun` is preferred; when falling back to `node`, Node.js `>= 18` is strictly verified at pre-flight.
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

# 2. Verify JS runtime (bun preferred; node >= 18 verified fallback)
if command -v bun >/dev/null 2>&1; then
  JS_RUNTIME="bun"
elif command -v node >/dev/null 2>&1; then
  if ! node -e 'process.exit(Number(process.versions.node.split(".")[0]) >= 18 ? 0 : 1)'; then
    echo "Error: Node.js >= 18 is required (found $(node -v)). Please install Bun (https://bun.sh) or upgrade Node.js."
    exit 1
  fi
  JS_RUNTIME="node"
else
  echo "Error: Neither 'bun' nor 'node' (>= 18) runtime is installed in PATH."
  echo "Please install Bun (https://bun.sh) or Node.js (>= 18) and try again."
  exit 1
fi

WORKSPACE_ROOT="${HERMES_HOME:-$(pwd)}"

# 3. Normalize paths so trailing slashes or relative segments cannot bypass the guard
WORKSPACE_ROOT="$("$JS_RUNTIME" -e 'const path=require("path"); console.log(path.resolve(process.argv[1]))' "${WORKSPACE_ROOT}")"
RAINBOW_WIKI_PATH="$("$JS_RUNTIME" -e 'const path=require("path"); console.log(path.resolve(process.argv[1]))' "${RAINBOW_WIKI_PATH}")"

if [ "${RAINBOW_WIKI_PATH}" = "${WORKSPACE_ROOT}" ]; then
  echo "Error: RAINBOW_WIKI_PATH (${RAINBOW_WIKI_PATH}) cannot equal WORKSPACE_ROOT (${WORKSPACE_ROOT})."
  exit 1
fi

echo "Pre-flight paths OK: JS_RUNTIME=${JS_RUNTIME} | WORKSPACE_ROOT=${WORKSPACE_ROOT} | RAINBOW_WIKI_PATH=${RAINBOW_WIKI_PATH}"
```

### 1.2 Version Check (Self-Contained, Reuses `version.mjs`)
Before downloading tarballs or modifying files, probe the installed version and compare it against upstream GitHub:

```bash
set -euo pipefail

if [ -z "${RAINBOW_WIKI_PATH:-}" ]; then
  echo "Error: RAINBOW_WIKI_PATH environment variable is not set."
  exit 1
fi

if command -v bun >/dev/null 2>&1; then
  JS_RUNTIME="bun"
elif command -v node >/dev/null 2>&1 && node -e 'process.exit(Number(process.versions.node.split(".")[0]) >= 18 ? 0 : 1)'; then
  JS_RUNTIME="node"
else
  echo "Error: Neither 'bun' nor 'node' (>= 18) runtime is available."
  exit 1
fi

WORKSPACE_ROOT="${HERMES_HOME:-$(pwd)}"
WIKI_UPSTREAM_REF="${WIKI_UPSTREAM_REF:-main}"
WORKSPACE_ROOT="$("$JS_RUNTIME" -e 'const path=require("path"); console.log(path.resolve(process.argv[1]))' "${WORKSPACE_ROOT}")"
RAINBOW_WIKI_PATH="$("$JS_RUNTIME" -e 'const path=require("path"); console.log(path.resolve(process.argv[1]))' "${RAINBOW_WIKI_PATH}")"

if [ "${RAINBOW_WIKI_PATH}" = "${WORKSPACE_ROOT}" ]; then
  echo "Error: RAINBOW_WIKI_PATH (${RAINBOW_WIKI_PATH}) cannot equal WORKSPACE_ROOT (${WORKSPACE_ROOT})."
  exit 1
fi

INSTALLED_VERSION="0.0.0"
if [ -f "${RAINBOW_WIKI_PATH}/.version" ]; then
  INSTALLED_VERSION="$("$JS_RUNTIME" -e '
    const fs = require("fs");
    try { console.log(JSON.parse(fs.readFileSync(process.argv[1], "utf-8")).version || "0.0.0"); }
    catch { console.log("0.0.0"); }
  ' "${RAINBOW_WIKI_PATH}/.version")"
fi

# Fetch upstream release version from GitHub without downloading full repository
UPSTREAM_JSON="$(curl -fsSL "https://raw.githubusercontent.com/rainbowbreeze/rainbow-harness/${WIKI_UPSTREAM_REF}/rainbow-llm-wiki/version.json" 2>/dev/null || true)"
UPSTREAM_VERSION="$("$JS_RUNTIME" -e '
  try { console.log(JSON.parse(process.argv[1]).version || ""); }
  catch { console.log(""); }
' "${UPSTREAM_JSON}")"

if [ -z "${UPSTREAM_VERSION}" ]; then
  echo "Error: Could not fetch valid version.json from upstream ref '${WIKI_UPSTREAM_REF}'."
  exit 1
fi

if [ "${INSTALLED_VERSION}" = "0.0.0" ]; then
  VERSION_CMP="1"
else
  # Reuse installed version.mjs when compatible; fall back safely on older/incompatible versions
  VERSION_CMP="$("$JS_RUNTIME" -e '
    const fs = require("fs");
    const { pathToFileURL } = require("url");
    const fallbackCmp = (v1, v2) => {
      const parse = (v) => {
        const clean = String(v || "0").trim().replace(/^v/, "").split("+")[0];
        const dash = clean.indexOf("-");
        const core = dash >= 0 ? clean.slice(0, dash) : clean;
        const pre = dash >= 0 ? clean.slice(dash + 1) : "";
        const [major = 0, minor = 0, patch = 0] = core.split(".").map(n => parseInt(n, 10) || 0);
        return { major, minor, patch, pre };
      };
      const a = parse(v1), b = parse(v2);
      if (a.major !== b.major) return a.major > b.major ? 1 : -1;
      if (a.minor !== b.minor) return a.minor > b.minor ? 1 : -1;
      if (a.patch !== b.patch) return a.patch > b.patch ? 1 : -1;
      if (a.pre === "" && b.pre !== "") return 1;
      if (a.pre !== "" && b.pre === "") return -1;
      return a.pre === b.pre ? 0 : (a.pre > b.pre ? 1 : -1);
    };
    const [up, inst, scriptPath] = process.argv.slice(1);
    (async () => {
      if (scriptPath && fs.existsSync(scriptPath)) {
        try {
          const mod = await import(pathToFileURL(scriptPath).href);
          if (typeof mod?.compareSemver === "function") {
            console.log(mod.compareSemver(up, inst));
            return;
          }
        } catch {}
      }
      console.log(fallbackCmp(up, inst));
    })();
  ' "${UPSTREAM_VERSION}" "${INSTALLED_VERSION}" "${RAINBOW_WIKI_PATH}/.scripts/version.mjs")"
fi

echo "--- PRE-FLIGHT RESULTS ---"
echo "INSTALLED_VERSION=${INSTALLED_VERSION} | UPSTREAM_VERSION=${UPSTREAM_VERSION} | VERSION_CMP=${VERSION_CMP} | REF=${WIKI_UPSTREAM_REF}"
echo "JS_RUNTIME=${JS_RUNTIME} | WORKSPACE_ROOT=${WORKSPACE_ROOT} | RAINBOW_WIKI_PATH=${RAINBOW_WIKI_PATH}"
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
- Runtime: ${JS_RUNTIME}"*
(Wait for explicit approval before proceeding to Phase 2).

---

## 2. Upstream Staging, Safe Sync & Bootstrapping (Self-Contained)
> **Agent Execution Rule:** This block is self-contained (safe to run in a fresh shell after confirmation), cleans up its temporary staging directory automatically on exit, preserves all user entity pages, custom domains, and `${RAINBOW_WIKI_PATH}/.custom/`, and updates `AGENTS.md`, `skills/RESOLVER.md`, `skills/rainbowllmwiki-*`, and `.scripts/*.mjs`.

```bash
set -euo pipefail

if [ -z "${RAINBOW_WIKI_PATH:-}" ]; then
  echo "Error: RAINBOW_WIKI_PATH environment variable is not set."
  exit 1
fi

if command -v bun >/dev/null 2>&1; then
  JS_RUNTIME="bun"
elif command -v node >/dev/null 2>&1 && node -e 'process.exit(Number(process.versions.node.split(".")[0]) >= 18 ? 0 : 1)'; then
  JS_RUNTIME="node"
else
  echo "Error: Neither 'bun' nor 'node' (>= 18) runtime is available."
  exit 1
fi

WORKSPACE_ROOT="${HERMES_HOME:-$(pwd)}"
WIKI_UPSTREAM_REF="${WIKI_UPSTREAM_REF:-main}"
WORKSPACE_ROOT="$("$JS_RUNTIME" -e 'const path=require("path"); console.log(path.resolve(process.argv[1]))' "${WORKSPACE_ROOT}")"
RAINBOW_WIKI_PATH="$("$JS_RUNTIME" -e 'const path=require("path"); console.log(path.resolve(process.argv[1]))' "${RAINBOW_WIKI_PATH}")"

if [ "${RAINBOW_WIKI_PATH}" = "${WORKSPACE_ROOT}" ]; then
  echo "Error: RAINBOW_WIKI_PATH (${RAINBOW_WIKI_PATH}) cannot equal WORKSPACE_ROOT (${WORKSPACE_ROOT})."
  exit 1
fi

IS_FRESH_INSTALL="false"
PREVIOUS_VERSION="0.0.0"
if [ ! -f "${RAINBOW_WIKI_PATH}/.version" ]; then
  IS_FRESH_INSTALL="true"
else
  PREVIOUS_VERSION="$("$JS_RUNTIME" -e '
    const fs = require("fs");
    try { console.log(JSON.parse(fs.readFileSync(process.argv[1], "utf-8")).version || "0.0.0"); }
    catch { console.log("0.0.0"); }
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

UPSTREAM_VERSION="$("$JS_RUNTIME" -e '
  const fs = require("fs");
  const v = JSON.parse(fs.readFileSync(process.argv[1], "utf-8")).version;
  if (!v) process.exit(1);
  console.log(v);
' "${PKG_DIR}/version.json")"

# 2. Scaffold Core Internal Directories (.custom is left empty for user overrides and never overwritten)
mkdir -p "${RAINBOW_WIKI_PATH}"/{.scripts,.custom,people/.raw,companies/.raw}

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

# 5. Copy Zero-Dependency ESM Automation Utilities into Data Plane (.scripts/*.mjs only)
cp "${PKG_DIR}/BRAIN/.scripts"/*.mjs "${RAINBOW_WIKI_PATH}/.scripts/"

# 6. Update Core Data Plane Taxonomy and Schema
cp "${PKG_DIR}/BRAIN/RESOLVER.md" "${PKG_DIR}/BRAIN/schema.md" "${RAINBOW_WIKI_PATH}/"

# 7. Write Data Plane Version Metadata File (${RAINBOW_WIKI_PATH}/.version)
# Separate pinned install `ref` from `update_channel` ("main") and preserve migration history on upgrade
"$JS_RUNTIME" -e '
  const fs = require("fs");
  const { pathToFileURL } = require("url");
  const [versionFile, upstreamVersion, ref, isFresh, migrateScript] = process.argv.slice(1);
  let prev = {};
  if (fs.existsSync(versionFile)) {
    try { prev = JSON.parse(fs.readFileSync(versionFile, "utf-8")); } catch {}
  }
  (async () => {
    let appliedMigrations = Array.isArray(prev.applied_migrations) ? prev.applied_migrations : [];
    let schemaVersion = prev.schema_version || prev.version || "0.0.0";
    if (isFresh === "true") {
      schemaVersion = upstreamVersion;
      try {
        const mod = await import(pathToFileURL(migrateScript).href);
        if (Array.isArray(mod?.MIGRATIONS)) {
          appliedMigrations = mod.MIGRATIONS.map(m => m.id);
        }
      } catch {}
    }
    const payload = {
      version: upstreamVersion,
      installed_at: new Date().toISOString(),
      upstream: "rainbowbreeze/rainbow-harness",
      ref,
      update_channel: prev.update_channel || "main",
      schema_version: schemaVersion,
      applied_migrations: appliedMigrations
    };
    fs.writeFileSync(versionFile, JSON.stringify(payload, null, 2) + "\n", "utf-8");
  })();
' "${RAINBOW_WIKI_PATH}/.version" "${UPSTREAM_VERSION}" "${WIKI_UPSTREAM_REF}" "${IS_FRESH_INSTALL}" "${RAINBOW_WIKI_PATH}/.scripts/migrate.mjs"

# 8. Bootstrapping (Fresh Install) vs Upgrade Log Entry + Versioned Data Migrations
if [ ! -f "${RAINBOW_WIKI_PATH}/log.md" ]; then
  printf "# Knowledge Base Event Log\n\n" > "${RAINBOW_WIKI_PATH}/log.md"
fi

if [ "${IS_FRESH_INSTALL}" = "true" ]; then
  touch "${RAINBOW_WIKI_PATH}"/{people,companies}/.raw/.gitkeep
  [ ! -f "${RAINBOW_WIKI_PATH}/aliases.json" ] && printf "{}\n" > "${RAINBOW_WIKI_PATH}/aliases.json"
  printf -- "- **%s** | \`SYSTEM_INIT\` | \`.\` — Initialized v%s (ref: %s) at %s.\n" \
    "$(date -u +"%Y-%m-%d")" "${UPSTREAM_VERSION}" "${WIKI_UPSTREAM_REF}" "${RAINBOW_WIKI_PATH}" >> "${RAINBOW_WIKI_PATH}/log.md"
else
  printf -- "- **%s** | \`SYSTEM_UPGRADE\` | \`.\` — Upgraded v%s -> v%s (ref: %s) at %s.\n" \
    "$(date -u +"%Y-%m-%d")" "${PREVIOUS_VERSION}" "${UPSTREAM_VERSION}" "${WIKI_UPSTREAM_REF}" "${RAINBOW_WIKI_PATH}" >> "${RAINBOW_WIKI_PATH}/log.md"
  # Run all pending versioned migrations between PREVIOUS_VERSION and UPSTREAM_VERSION
  RAINBOW_WIKI_PATH="${RAINBOW_WIKI_PATH}" "$JS_RUNTIME" "${RAINBOW_WIKI_PATH}/.scripts/migrate.mjs" \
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

if command -v bun >/dev/null 2>&1; then
  JS_RUNTIME="bun"
elif command -v node >/dev/null 2>&1 && node -e 'process.exit(Number(process.versions.node.split(".")[0]) >= 18 ? 0 : 1)'; then
  JS_RUNTIME="node"
else
  echo "Error: Neither 'bun' nor 'node' (>= 18) runtime is available."
  exit 1
fi

WORKSPACE_ROOT="${HERMES_HOME:-$(pwd)}"

cd "${WORKSPACE_ROOT}"
RAINBOW_WIKI_PATH="${RAINBOW_WIKI_PATH}" "$JS_RUNTIME" "${RAINBOW_WIKI_PATH}/.scripts/version.mjs"
RAINBOW_WIKI_PATH="${RAINBOW_WIKI_PATH}" "$JS_RUNTIME" "${RAINBOW_WIKI_PATH}/.scripts/lint.mjs"
RAINBOW_WIKI_PATH="${RAINBOW_WIKI_PATH}" "$JS_RUNTIME" "${RAINBOW_WIKI_PATH}/.scripts/index.mjs"
RAINBOW_WIKI_PATH="${RAINBOW_WIKI_PATH}" "$JS_RUNTIME" "${RAINBOW_WIKI_PATH}/.scripts/graph.mjs"
RAINBOW_WIKI_PATH="${RAINBOW_WIKI_PATH}" "$JS_RUNTIME" "${RAINBOW_WIKI_PATH}/.scripts/stats.mjs"
```
Verify `lint.mjs` reports 0 errors and all indexes (`index.md`, `aliases.json`, `graph.json`, `graph.md`) are populated inside `${RAINBOW_WIKI_PATH}`.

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
| Search, backlinks, open threads | Run `rainbowllmwiki-query` (via `query.mjs` CLI) |
| User fact correction | Run `rainbowllmwiki-correct` (update Compiled Truth, propagate, prepend Timeline) |
| Duplicate entities | Run `rainbowllmwiki-dedup-merge` (never delete; move duplicate to `archive/`) |
| Framework upgrade | Run `rainbowllmwiki-update` (supports pinned `WIKI_UPSTREAM_REF`) |
