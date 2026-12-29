"""SQLite storage layer with FTS5 and per-model embedding vectors."""

from __future__ import annotations

import datetime as dt
import hashlib
import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Sequence, TypedDict

import numpy as np
from numpy.typing import NDArray

from kb_embeddings import SCHEMA_VERSION
from kb_embeddings.chunker import TextChunk

Float32Array = NDArray[np.float32]


class SourceStats(TypedDict):
    """Summary statistics for a single source (podcast) in the database."""

    source: str
    episode_count: int
    first_episode_date: str
    last_episode_date: str


class EpisodeSummary(TypedDict):
    """Compact episode metadata returned by list_episodes."""

    id: int
    source: str
    episode_date: str
    title: str


class ContextChunk(TypedDict):
    """A single chunk returned by get_document_context."""

    chunk_index: int
    char_start: int | None
    char_end: int | None
    text: str


class DocumentContextResult(TypedDict):
    """Window of contiguous chunks around a target chunk."""

    episode_id: int
    source: str
    episode_date: str
    title: str
    center_chunk_index: int
    chunks: list[ContextChunk]


class ModelCoverage(TypedDict):
    """Embedding coverage stats for a single model_name."""

    model_name: str
    dimensions: int
    vector_count: int
    coverage_pct: float


class DatabaseStats(TypedDict):
    """Overall statistics for the SQLite knowledge base."""

    db_path: str
    schema_version: str
    active_embedding_model: str | None
    source_count: int
    episode_count: int
    chunk_count: int
    sources: list[SourceStats]
    embedding_models: list[ModelCoverage]


@dataclass(frozen=True)
class ChunkForEmbedding:
    """Minimal chunk + episode metadata needed to compute embeddings."""

    chunk_id: int
    source: str
    episode_date: str
    title: str
    text: str


def compute_sha256(raw_bytes: bytes) -> str:
    """Return the hex SHA-256 digest for idempotent file ingestion."""
    return hashlib.sha256(raw_bytes).hexdigest()


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


class KnowledgeBaseStorage:
    """Manages SQLite schema, transactional ingestion, FTS5, and embeddings."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path.expanduser()
        if self._db_path.exists() and self._db_path.is_dir():
            raise ValueError(
                f"--db must point to a SQLite file (e.g. '{self._db_path / 'knowledge.db'}'), "
                f"not an existing directory: '{self._db_path}'."
            )
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        # MCP SDK executes synchronous tools in anyio worker threads, so allow
        # cross-thread use and serialize access via self._lock.
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            str(self._db_path),
            timeout=30.0,
            check_same_thread=False,
        )
        self._conn.row_factory = sqlite3.Row
        # Tracks in-process mutations so caches invalidate even on the same connection
        # (PRAGMA data_version only increments on writes from other connections).
        self._write_version = 0
        self._configure_connection()
        self._ensure_schema()

    @property
    def db_path(self) -> Path:
        return self._db_path

    @property
    def connection(self) -> sqlite3.Connection:
        return self._conn

    @property
    def lock(self) -> threading.RLock:
        """Reentrant lock serializing cross-thread SQLite and cache access."""
        return self._lock

    def close(self) -> None:
        """Close the underlying SQLite connection cleanly."""
        self._conn.close()

    def __enter__(self) -> KnowledgeBaseStorage:
        return self

    def __exit__(self, exc_type: object, exc_val: object, exc_tb: object) -> None:
        self.close()

    def _configure_connection(self) -> None:
        """Enable foreign keys and WAL mode for safe concurrent reads."""
        self._conn.execute("PRAGMA foreign_keys = ON;")
        self._conn.execute("PRAGMA journal_mode = WAL;")
        self._conn.execute("PRAGMA synchronous = NORMAL;")

    def _ensure_schema(self) -> None:
        """Create required tables, FTS5 index, and indexes if missing."""
        with self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS episodes (
                    id INTEGER PRIMARY KEY,
                    source TEXT NOT NULL,
                    episode_date TEXT NOT NULL,
                    title TEXT NOT NULL,
                    file_path TEXT NOT NULL UNIQUE,
                    file_hash TEXT NOT NULL,
                    ingested_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_episodes_source_date
                    ON episodes (source, episode_date);

                CREATE INDEX IF NOT EXISTS idx_episodes_date
                    ON episodes (episode_date);

                CREATE TABLE IF NOT EXISTS chunks (
                    id INTEGER PRIMARY KEY,
                    episode_id INTEGER NOT NULL REFERENCES episodes(id) ON DELETE CASCADE,
                    chunk_index INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    char_start INTEGER,
                    char_end INTEGER,
                    UNIQUE (episode_id, chunk_index)
                );

                CREATE INDEX IF NOT EXISTS idx_chunks_episode
                    ON chunks (episode_id, chunk_index);

                CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
                    text,
                    title,
                    source,
                    tokenize = 'unicode61 remove_diacritics 2'
                );

                CREATE TABLE IF NOT EXISTS chunk_embeddings (
                    chunk_id INTEGER NOT NULL REFERENCES chunks(id) ON DELETE CASCADE,
                    model_name TEXT NOT NULL,
                    dimensions INTEGER NOT NULL,
                    vector BLOB NOT NULL,
                    PRIMARY KEY (chunk_id, model_name)
                );

                CREATE INDEX IF NOT EXISTS idx_chunk_embeddings_model
                    ON chunk_embeddings (model_name, chunk_id);
                """
            )
            # Record schema_version on first initialization.
            self._conn.execute(
                "INSERT OR IGNORE INTO meta (key, value) VALUES ('schema_version', ?)",
                (SCHEMA_VERSION,),
            )

    def get_meta(self, key: str) -> str | None:
        """Retrieve a metadata value by key, or None if absent."""
        row = self._conn.execute(
            "SELECT value FROM meta WHERE key = ?",
            (key,),
        ).fetchone()
        return str(row["value"]) if row is not None else None

    def set_meta(self, key: str, value: str) -> None:
        """Insert or update a key/value entry in the meta table."""
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO meta (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (key, value),
            )

    def get_active_embedding_model(self) -> str | None:
        """Return the active embedding model name configured in meta."""
        return self.get_meta("active_embedding_model")

    def set_active_embedding_model(self, model_name: str) -> None:
        """Set the active embedding model name in meta."""
        self.set_meta("active_embedding_model", model_name)

    def get_data_version(self) -> tuple[int, int]:
        """Return (SQLite data_version, in-process write_version) for cache invalidation."""
        row = self._conn.execute("PRAGMA data_version;").fetchone()
        external_version = int(row[0]) if row is not None else 0
        return (external_version, self._write_version)

    def upsert_episode(
        self,
        *,
        source: str,
        episode_date: str,
        title: str,
        file_path: str,
        file_hash: str,
        chunks: Sequence[TextChunk],
        model_name: str | None = None,
        embeddings: Float32Array | None = None,
    ) -> Literal["skipped", "inserted", "updated"]:
        """Idempotently insert or replace an episode, its chunks, FTS5 rows, and vectors.

        If `file_path` already exists with the exact same `file_hash`, returns
        'skipped' without modifying the database.
        """
        if embeddings is not None and len(embeddings) != len(chunks):
            raise ValueError(
                f"Embeddings row count ({len(embeddings)}) does not match "
                f"chunk count ({len(chunks)})."
            )
        if embeddings is not None and not model_name:
            raise ValueError("model_name is required when saving embeddings.")

        existing = self._conn.execute(
            "SELECT id, file_hash FROM episodes WHERE file_path = ?",
            (file_path,),
        ).fetchone()

        if existing is not None and str(existing["file_hash"]) == file_hash:
            return "skipped"

        action: Literal["inserted", "updated"] = (
            "updated" if existing is not None else "inserted"
        )
        now = utc_now_iso()

        with self._conn:
            if existing is not None:
                old_episode_id = int(existing["id"])
                # Remove old FTS5 rows before cascading chunk deletion.
                old_chunk_rows = self._conn.execute(
                    "SELECT id FROM chunks WHERE episode_id = ?",
                    (old_episode_id,),
                ).fetchall()
                if old_chunk_rows:
                    self._conn.executemany(
                        "DELETE FROM chunks_fts WHERE rowid = ?",
                        [(int(r["id"]),) for r in old_chunk_rows],
                    )
                self._conn.execute(
                    "DELETE FROM episodes WHERE id = ?",
                    (old_episode_id,),
                )

            cursor = self._conn.execute(
                """
                INSERT INTO episodes (source, episode_date, title, file_path, file_hash, ingested_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (source, episode_date, title, file_path, file_hash, now),
            )
            if cursor.lastrowid is None:
                raise RuntimeError("Failed to obtain inserted episode id.")
            episode_id = int(cursor.lastrowid)

            inserted_chunk_ids: list[int] = []
            for chunk in chunks:
                c_cur = self._conn.execute(
                    """
                    INSERT INTO chunks (episode_id, chunk_index, text, char_start, char_end)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        episode_id,
                        chunk.chunk_index,
                        chunk.text,
                        chunk.char_start,
                        chunk.char_end,
                    ),
                )
                if c_cur.lastrowid is None:
                    raise RuntimeError("Failed to obtain inserted chunk id.")
                chunk_id = int(c_cur.lastrowid)
                inserted_chunk_ids.append(chunk_id)

                # Keep chunks_fts rowid synchronized with chunks.id.
                self._conn.execute(
                    "INSERT INTO chunks_fts (rowid, text, title, source) VALUES (?, ?, ?, ?)",
                    (chunk_id, chunk.text, title, source),
                )

            if embeddings is not None and model_name is not None and inserted_chunk_ids:
                dims = int(embeddings.shape[1])
                rows_to_insert = [
                    (
                        chunk_id,
                        model_name,
                        dims,
                        np.asarray(embeddings[idx], dtype=np.float32).tobytes(),
                    )
                    for idx, chunk_id in enumerate(inserted_chunk_ids)
                ]
                self._conn.executemany(
                    """
                    INSERT INTO chunk_embeddings (chunk_id, model_name, dimensions, vector)
                    VALUES (?, ?, ?, ?)
                    """,
                    rows_to_insert,
                )

        self._write_version += 1
        return action

    def get_all_chunks_for_embedding(self) -> list[ChunkForEmbedding]:
        """Fetch all chunks joined with episode metadata in deterministic order."""
        rows = self._conn.execute(
            """
            SELECT c.id AS chunk_id, e.source, e.episode_date, e.title, c.text
            FROM chunks c
            JOIN episodes e ON e.id = c.episode_id
            ORDER BY c.id ASC
            """
        ).fetchall()
        return [
            ChunkForEmbedding(
                chunk_id=int(r["chunk_id"]),
                source=str(r["source"]),
                episode_date=str(r["episode_date"]),
                title=str(r["title"]),
                text=str(r["text"]),
            )
            for r in rows
        ]

    def save_embeddings(
        self,
        *,
        model_name: str,
        chunk_ids: Sequence[int],
        embeddings: Float32Array,
    ) -> int:
        """Upsert float32 vectors for the given model_name in a single transaction."""
        if len(chunk_ids) != len(embeddings):
            raise ValueError("chunk_ids and embeddings length mismatch.")
        if not chunk_ids:
            return 0

        dims = int(embeddings.shape[1])
        rows = [
            (
                int(cid),
                model_name,
                dims,
                np.asarray(embeddings[idx], dtype=np.float32).tobytes(),
            )
            for idx, cid in enumerate(chunk_ids)
        ]
        with self._conn:
            self._conn.executemany(
                """
                INSERT INTO chunk_embeddings (chunk_id, model_name, dimensions, vector)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(chunk_id, model_name) DO UPDATE SET
                    dimensions = excluded.dimensions,
                    vector = excluded.vector
                """,
                rows,
            )
        self._write_version += 1
        return len(rows)

    def prune_embeddings(self, *, keep_model: str, vacuum: bool = False) -> int:
        """Delete vectors for all models other than keep_model."""
        with self._conn:
            cur = self._conn.execute(
                "DELETE FROM chunk_embeddings WHERE model_name != ?",
                (keep_model,),
            )
            deleted = cur.rowcount if cur.rowcount is not None else 0
        if vacuum:
            self._conn.execute("VACUUM;")
        self._write_version += 1
        return deleted

    def list_sources(self) -> list[SourceStats]:
        """Return all sources with episode counts and date ranges."""
        rows = self._conn.execute(
            """
            SELECT
                source,
                COUNT(*) AS episode_count,
                MIN(episode_date) AS first_episode_date,
                MAX(episode_date) AS last_episode_date
            FROM episodes
            GROUP BY source
            ORDER BY source ASC
            """
        ).fetchall()
        return [
            SourceStats(
                source=str(r["source"]),
                episode_count=int(r["episode_count"]),
                first_episode_date=str(r["first_episode_date"]),
                last_episode_date=str(r["last_episode_date"]),
            )
            for r in rows
        ]

    def list_episodes(
        self,
        *,
        source: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> list[EpisodeSummary]:
        """List episodes chronologically (newest first) with optional filters."""
        clauses: list[str] = []
        params: list[object] = []

        if source:
            clauses.append("source = ?")
            params.append(source)
        if date_from:
            clauses.append("episode_date >= ?")
            params.append(date_from)
        if date_to:
            clauses.append("episode_date <= ?")
            params.append(date_to)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT id, source, episode_date, title
            FROM episodes
            {where_sql}
            ORDER BY episode_date DESC, id DESC
            LIMIT ? OFFSET ?
        """
        params.extend([limit, offset])
        rows = self._conn.execute(sql, params).fetchall()
        return [
            EpisodeSummary(
                id=int(r["id"]),
                source=str(r["source"]),
                episode_date=str(r["episode_date"]),
                title=str(r["title"]),
            )
            for r in rows
        ]

    def get_document_context(
        self,
        *,
        episode_id: int,
        chunk_index: int,
        window: int = 1,
    ) -> DocumentContextResult:
        """Return contiguous chunks [chunk_index - window ... chunk_index + window]."""
        clamped_window = max(0, min(window, 3))
        ep = self._conn.execute(
            "SELECT id, source, episode_date, title FROM episodes WHERE id = ?",
            (episode_id,),
        ).fetchone()
        if ep is None:
            raise ValueError(f"Episode with id={episode_id} not found.")

        low = max(0, chunk_index - clamped_window)
        high = chunk_index + clamped_window
        rows = self._conn.execute(
            """
            SELECT chunk_index, char_start, char_end, text
            FROM chunks
            WHERE episode_id = ? AND chunk_index BETWEEN ? AND ?
            ORDER BY chunk_index ASC
            """,
            (episode_id, low, high),
        ).fetchall()

        if not rows:
            raise ValueError(
                f"No chunks found for episode_id={episode_id} around chunk_index={chunk_index}."
            )

        return DocumentContextResult(
            episode_id=int(ep["id"]),
            source=str(ep["source"]),
            episode_date=str(ep["episode_date"]),
            title=str(ep["title"]),
            center_chunk_index=chunk_index,
            chunks=[
                ContextChunk(
                    chunk_index=int(r["chunk_index"]),
                    char_start=int(r["char_start"]) if r["char_start"] is not None else None,
                    char_end=int(r["char_end"]) if r["char_end"] is not None else None,
                    text=str(r["text"]),
                )
                for r in rows
            ],
        )

    def get_stats(self) -> DatabaseStats:
        """Return counts of sources, episodes, chunks, and per-model embedding coverage."""
        sources = self.list_sources()
        ep_row = self._conn.execute("SELECT COUNT(*) AS cnt FROM episodes").fetchone()
        ch_row = self._conn.execute("SELECT COUNT(*) AS cnt FROM chunks").fetchone()
        episode_count = int(ep_row["cnt"]) if ep_row is not None else 0
        chunk_count = int(ch_row["cnt"]) if ch_row is not None else 0

        model_rows = self._conn.execute(
            """
            SELECT model_name, MAX(dimensions) AS dimensions, COUNT(*) AS vector_count
            FROM chunk_embeddings
            GROUP BY model_name
            ORDER BY model_name ASC
            """
        ).fetchall()

        models: list[ModelCoverage] = []
        for r in model_rows:
            vec_cnt = int(r["vector_count"])
            pct = round((vec_cnt / chunk_count) * 100.0, 2) if chunk_count > 0 else 0.0
            models.append(
                ModelCoverage(
                    model_name=str(r["model_name"]),
                    dimensions=int(r["dimensions"]),
                    vector_count=vec_cnt,
                    coverage_pct=pct,
                )
            )

        return DatabaseStats(
            db_path=str(self._db_path),
            schema_version=self.get_meta("schema_version") or SCHEMA_VERSION,
            active_embedding_model=self.get_active_embedding_model(),
            source_count=len(sources),
            episode_count=episode_count,
            chunk_count=chunk_count,
            sources=sources,
            embedding_models=models,
        )
