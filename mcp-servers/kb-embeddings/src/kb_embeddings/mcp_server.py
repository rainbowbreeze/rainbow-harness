"""Stdio MCP server exposing the 4 knowledge base tools."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Literal

from kb_embeddings.embedder import BaseEmbedder, FastEmbedder
from kb_embeddings.ingest import IngestSummary, ingest_path
from kb_embeddings.search import HybridSearchEngine, SearchResponse
from kb_embeddings.storage import (
    DocumentContextResult,
    EpisodeSummary,
    KnowledgeBaseStorage,
    SourceStats,
)


def create_mcp_server(
    *,
    db_path: Path,
    override_model: str | None = None,
    server_name: str = "kb-embeddings",
    read_only: bool = False,
    idle_unload_seconds: float = 180.0,
) -> Any:
    """Create and configure a FastMCP server bound to a single SQLite DB."""
    # Support both mcp SDK v2.x (MCPServer) and v1.x (FastMCP).
    try:
        from mcp.server.mcpserver import MCPServer  # type: ignore[import-not-found]
    except ImportError as exc_v2:
        try:
            from mcp.server.fastmcp import FastMCP as MCPServer  # type: ignore[import-not-found]
        except ImportError as exc_v1:
            raise RuntimeError(
                "Failed to import MCP server class from `mcp` "
                f"(v2: {exc_v2}; v1: {exc_v1}). "
                "Ensure kb-embeddings is launched from its dedicated .venv installed via `install.sh`."
            ) from exc_v1

    storage = KnowledgeBaseStorage(db_path)

    # Share a single embedder cache between search and ingestion so models
    # stay warm in RAM without loading duplicate ONNX sessions.
    embedder_cache: dict[str, BaseEmbedder] = {}

    def _make_embedder(model_name: str) -> BaseEmbedder:
        if model_name not in embedder_cache:
            embedder_cache[model_name] = FastEmbedder(
                model_name=model_name,
                idle_timeout_seconds=idle_unload_seconds if idle_unload_seconds > 0 else None,
            )
        return embedder_cache[model_name]

    engine = HybridSearchEngine(
        storage,
        embedder_factory=_make_embedder,
        override_model=override_model,
    )

    mcp = MCPServer(server_name)

    @mcp.tool()
    def search_documents(
        query: str,
        source: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        sort_by: Literal["relevance", "date_desc", "date_asc"] = "relevance",
        limit: int = 8,
    ) -> SearchResponse:
        """Search indexed documents using hybrid FTS5 + semantic vector search.

        Args:
            query: Natural language or keyword search query.
            source: Optional canonical source slug (e.g. podcast slug) to filter by.
            date_from: Optional inclusive start date in YYYY-MM-DD format.
            date_to: Optional inclusive end date in YYYY-MM-DD format.
            sort_by: Ranking mode: 'relevance' (default), 'date_desc', or 'date_asc'.
            limit: Maximum number of chunks to return (default 8, max 20).
        """
        with storage.lock:
            return engine.search(
                query=query,
                source=source,
                date_from=date_from,
                date_to=date_to,
                sort_by=sort_by,
                limit=limit,
            )

    @mcp.tool()
    def get_document_context(
        episode_id: int,
        chunk_index: int,
        window: int = 1,
    ) -> DocumentContextResult:
        """Return contiguous chunks [chunk_index - window ... chunk_index + window].

        Use this to expand context around a matched citation without loading
        the entire episode transcript.
        """
        with storage.lock:
            return storage.get_document_context(
                episode_id=episode_id,
                chunk_index=chunk_index,
                window=window,
            )

    @mcp.tool()
    def list_sources() -> dict[str, list[SourceStats]]:
        """List all indexed sources with episode counts and first/last dates."""
        with storage.lock:
            return {"sources": storage.list_sources()}

    @mcp.tool()
    def list_episodes(
        source: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, list[EpisodeSummary]]:
        """List indexed episodes chronologically (newest first) with optional filters."""
        clamped_limit = max(1, min(limit, 100))
        clamped_offset = max(0, offset)
        with storage.lock:
            return {
                "episodes": storage.list_episodes(
                    source=source,
                    date_from=date_from,
                    date_to=date_to,
                    limit=clamped_limit,
                    offset=clamped_offset,
                )
            }

    if not read_only:

        @mcp.tool()
        def ingest_documents(
            input_path: str,
            source: str,
            base_dir: str | None = None,
            model: str | None = None,
        ) -> IngestSummary:
            """Idempotently ingest a single .txt file or a directory of .txt transcripts.

            Updates SQLite episodes, chunks, FTS5 index, and embeddings in one
            transaction using SHA-256 idempotency (unchanged files are skipped).

            Args:
                input_path: Absolute path to a single .txt file or directory of .txt files.
                source: Canonical source slug (e.g. 'the-bull').
                base_dir: Optional root directory for portable relative file_path storage
                    (defaults to the directory containing the SQLite database).
                model: Optional embedding model override (defaults to DB active model).
            """
            with storage.lock:
                return ingest_path(
                    storage=storage,
                    input_path=Path(input_path),
                    source=source,
                    base_dir=Path(base_dir) if base_dir else None,
                    model_name=model or override_model,
                    compute_embeddings=True,
                    embedder_factory=_make_embedder,
                )

    return mcp


def run_stdio_server(
    *,
    db_path: Path,
    override_model: str | None = None,
    server_name: str = "kb-embeddings",
    read_only: bool = False,
    idle_unload_seconds: float = 180.0,
) -> None:
    """Start the MCP server on stdio (all diagnostics go to stderr)."""
    mode_label = "read-only" if read_only else "read-write"
    idle_label = (
        f"idle-unload={int(idle_unload_seconds)}s"
        if idle_unload_seconds > 0
        else "idle-unload=off"
    )
    print(
        f"[kb-embeddings] Starting MCP server '{server_name}' ({mode_label}, {idle_label}) on db='{db_path}'",
        file=sys.stderr,
    )
    server = create_mcp_server(
        db_path=db_path,
        override_model=override_model,
        server_name=server_name,
        read_only=read_only,
        idle_unload_seconds=idle_unload_seconds,
    )
    # Default transport is stdio in both mcp v1.x and v2.x.
    server.run()
