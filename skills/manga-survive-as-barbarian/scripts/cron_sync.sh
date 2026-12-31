#!/usr/bin/env bash
set -euo pipefail

# Resolve script directory and Hermes home dynamically without hardcoded host paths
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HERMES_HOME_DIR="${HERMES_HOME:-${HOME}/.hermes}"
LOG_FILE="${HERMES_HOME_DIR}/cache/scratch/manga_survive_cron.log"
mkdir -p "$(dirname "${LOG_FILE}")"

# Prefer Hermes's venv Python resolved from `hermes` on PATH; fall back to python3
PYTHON_BIN="python3"
if command -v hermes >/dev/null 2>&1; then
    HERMES_CMD="$(command -v hermes)"
    HERMES_REAL="$(readlink -f "${HERMES_CMD}" 2>/dev/null || printf '%s' "${HERMES_CMD}")"
    HERMES_BIN_DIR="$(dirname "${HERMES_REAL}")"
    for CANDIDATE_PYTHON in \
        "${HERMES_BIN_DIR}/python" \
        "${HERMES_BIN_DIR}/../.venv/bin/python" \
        "${HERMES_BIN_DIR}/../venv/bin/python"; do
        if [[ -x "${CANDIDATE_PYTHON}" ]]; then
            PYTHON_BIN="${CANDIDATE_PYTHON}"
            break
        fi
    done
fi

exec "${PYTHON_BIN}" "${SCRIPT_DIR}/sync_chapters.py" --notify --delay 60 2>>"${LOG_FILE}"
