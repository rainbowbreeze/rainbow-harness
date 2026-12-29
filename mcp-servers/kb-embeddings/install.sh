#!/usr/bin/env bash
# Install or upgrade the kb-embeddings MCP server from this local clone
# into ${HERMES_HOME}/mcp-servers/kb-embeddings using `uv`.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HERMES_HOME_DIR="${HERMES_HOME:-${HOME}/.hermes}"
TARGET_DIR="${HERMES_HOME_DIR}/mcp-servers/kb-embeddings"
VENV_DIR="${TARGET_DIR}/.venv"
CACHE_DIR="${HERMES_HOME_DIR}/cache/fastembed"

if ! command -v uv >/dev/null 2>&1; then
  echo "Error: 'uv' was not found on PATH. Install uv first (https://docs.astral.sh/uv/)." >&2
  exit 1
fi

echo "[kb-embeddings] Source directory : ${SCRIPT_DIR}"
echo "[kb-embeddings] Target directory : ${TARGET_DIR}"
echo "[kb-embeddings] Hermes cache dir : ${CACHE_DIR}"

mkdir -p "${TARGET_DIR}" "${CACHE_DIR}"

if [ ! -d "${VENV_DIR}" ]; then
  echo "[kb-embeddings] Creating virtual environment in ${VENV_DIR}..."
  uv venv "${VENV_DIR}"
fi

echo "[kb-embeddings] Installing/upgrading kb-embeddings from local clone..."
uv pip install --python "${VENV_DIR}/bin/python" --upgrade "${SCRIPT_DIR}"

BIN_PATH="${VENV_DIR}/bin/kb-embeddings"
if [ ! -x "${BIN_PATH}" ]; then
  echo "Error: expected executable not found at ${BIN_PATH}" >&2
  exit 1
fi

echo ""
echo "[kb-embeddings] Installation complete!"
echo "Executable: ${BIN_PATH}"
echo ""
echo "Add the following block to ${HERMES_HOME_DIR}/config.yaml (adjust --db path as needed):"
echo ""
cat <<EOF
mcp_servers:
  kb-personalfinance:
    command: ${BIN_PATH}
    args:
      - serve
      - --db
      - \${BRAIN_PERSONALFINANCEKB_PATH}/finanza.db
      - --server-name
      - kb-personalfinance
    env:
      FASTEMBED_CACHE_PATH: ${CACHE_DIR}
EOF
