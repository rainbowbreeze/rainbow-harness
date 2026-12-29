"""Domain-agnostic local hybrid RAG + MCP server package."""

from __future__ import annotations

from typing import Final

__version__: Final[str] = "0.1.0"

# Default multilingual embedding model recommended for Italian/English corpora.
DEFAULT_EMBEDDING_MODEL: Final[str] = "minishlab/potion-multilingual-128M"

# Current SQLite schema version stored in the `meta` table.
SCHEMA_VERSION: Final[str] = "1"
