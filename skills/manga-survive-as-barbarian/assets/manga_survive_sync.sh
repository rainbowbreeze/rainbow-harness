#!/usr/bin/env bash
set -euo pipefail

# Resolve the installed skill directory under HERMES_HOME dynamically
HERMES_HOME_DIR="${HERMES_HOME:-${HOME}/.hermes}"
exec bash "${HERMES_HOME_DIR}/skills/rainbowskills/manga-survive-as-barbarian/scripts/cron_sync.sh"
