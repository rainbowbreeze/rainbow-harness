#!/usr/bin/env bash
set -euo pipefail

# Reapply configurations and run Docker maintenance tasks defined in manifest.toml.
#
# Usage:
#   ./reapply_config.sh                          # Apply all config patches (default)
#   ./reapply_config.sh --update-skills          # Update Hermes skills via docker exec
#   ./reapply_config.sh --set-web-backends       # Set SearXNG & Firecrawl via docker exec
#   ./reapply_config.sh --all                    # Apply patches + update skills + set web backends
#   ./reapply_config.sh --only samantha          # Filter to a single instance or instance/profile
#   ./reapply_config.sh --dry-run                # Preview changes and docker commands
#   ./reapply_config.sh --validate               # Validate manifest.toml and patch files
#   ./reapply_config.sh --lint                   # Lint Markdown (.md) patch files
#   ./reapply_config.sh --help                   # Show all options

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ -n "${PYTHON:-}" ]; then
    PYTHON_BIN="$PYTHON"
elif command -v python3 >/dev/null 2>&1; then
    PYTHON_BIN="python3"
elif command -v python >/dev/null 2>&1; then
    PYTHON_BIN="python"
else
    echo "Error: python3 (or python) not found in PATH." >&2
    exit 1
fi

exec "$PYTHON_BIN" -B "$SCRIPT_DIR/config_editor.py" "$@"
