---
name: rainbowllmwiki-update
version: 3.0.0
description: Install or safely upgrade Rainbow LLM Wiki into the dedicated wiki directory with pinned git refs and Python 3.10+ validation
author: Rainbowbreeze
metadata:
  hermes:
    category: rainbowskills
    tags: [wiki, llm-wiki, update, upgrade, install]
required_environment_variables:
  - name: RAINBOW_WIKI_PATH
    prompt: Where are the wiki files stored?
    help: Full path to the dedicated wiki directory (e.g. /path/to/brain/wiki)
    required_for: full functionality
---

# Framework Install & Upgrade Protocol

Follow these steps to install or upgrade Rainbow LLM Wiki safely:

1. **Confirm Target & Ref**:
   - Ensure `RAINBOW_WIKI_PATH` is explicitly set to the dedicated wiki folder (installation fails immediately if unset).
   - Optionally pin `WIKI_UPSTREAM_REF` to a verified Git release tag or commit SHA (defaults to `main`).
2. **Inspect & Execute Upstream Guide**:
   Read and follow the pre-flight checks, operator confirmation gate, safe staging, and verification steps in:
   ```text
   https://raw.githubusercontent.com/rainbowbreeze/rainbow-harness/${WIKI_UPSTREAM_REF:-main}/rainbow-llm-wiki/INSTALL_FOR_AGENTS.md
   ```
   > **Safety Rule:** Always run Phase 1 (Pre-Flight) first and wait for explicit operator confirmation before executing Phase 2 (download, file sync, and automatic versioned migrations via `migrate.py`). User entity pages, custom domains, and `${RAINBOW_WIKI_PATH}/.custom/` are always preserved; workspace `AGENTS.md`, `skills/RESOLVER.md`, `skills/rainbowllmwiki-*`, and `.scripts/*.py` are overwritten with the new release (and legacy v2.x `.scripts/*.mjs` files are cleaned up automatically).
3. **Preview or Re-run Versioned Migrations (Optional)**:
   - Inspect pending or applied schema migrations at any time:
     ```bash
     python3 ${RAINBOW_WIKI_PATH}/.scripts/migrate.py --list
     python3 ${RAINBOW_WIKI_PATH}/.scripts/migrate.py --dry-run
     ```
   - During upgrades, `INSTALL_FOR_AGENTS.md` automatically executes all pending SemVer-gated migrations between `PREVIOUS_VERSION` and `UPSTREAM_VERSION` before running `lint.py` in Phase 3.
