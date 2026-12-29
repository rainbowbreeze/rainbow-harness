"""Reusable ingestion pipeline shared by the CLI and the MCP server.

Handles single .txt files or directories of .txt files, computes SHA-256 for
idempotency, parses episode metadata, chunks spoken text, computes contextual
embeddings, and performs transactional upserts into SQLite.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Callable, TypedDict

from kb_embeddings import DEFAULT_EMBEDDING_MODEL
from kb_embeddings.chunker import chunk_text
from kb_embeddings.embedder import BaseEmbedder, FastEmbedder, format_contextual_passage
from kb_embeddings.parser import EpisodeParseError, ParserRegistry
from kb_embeddings.storage import KnowledgeBaseStorage, compute_sha256


class IngestErrorDetail(TypedDict):
    """Error detail for a single file that failed during ingestion."""

    file_path: str
    error: str


class IngestSummary(TypedDict):
    """Structured summary returned by both CLI `ingest` and MCP `ingest_documents`."""

    source: str
    model_name: str | None
    total_files: int
    inserted: int
    updated: int
    skipped: int
    errors: int
    error_details: list[IngestErrorDetail]


def compute_stored_path(file_path: Path, base_dir: Path | None) -> str:
    """Store a portable relative path when file_path resides inside base_dir."""
    resolved_file = file_path.resolve()
    if base_dir is not None:
        resolved_base = base_dir.resolve()
        try:
            return resolved_file.relative_to(resolved_base).as_posix()
        except ValueError:
            pass
    return resolved_file.as_posix()


def collect_txt_files(input_path: Path) -> list[Path]:
    """Return a sorted list of .txt files from either a single file or a directory."""
    if not input_path.exists():
        raise FileNotFoundError(f"Input path does not exist: '{input_path}'")

    if input_path.is_file():
        if input_path.suffix.lower() != ".txt":
            raise ValueError(
                f"Only .txt transcript files are supported for ingestion; got '{input_path.name}'."
            )
        return [input_path]

    if input_path.is_dir():
        return sorted(input_path.rglob("*.txt"))

    raise ValueError(f"Unsupported input path type: '{input_path}'")


def ingest_path(
    *,
    storage: KnowledgeBaseStorage,
    input_path: Path,
    source: str,
    base_dir: Path | None = None,
    model_name: str | None = None,
    compute_embeddings: bool = True,
    embedder_factory: Callable[[str], BaseEmbedder] | None = None,
) -> IngestSummary:
    """Idempotently ingest a single .txt file or a directory of .txt transcripts.

    Args:
        storage: Open KnowledgeBaseStorage instance.
        input_path: Path to a single .txt file or a directory containing .txt files.
        source: Canonical podcast/source slug (e.g. 'the-bull').
        base_dir: Optional root directory used to compute portable relative paths.
            Defaults to `storage.db_path.parent` when omitted.
        model_name: Optional embedding model override. Defaults to the DB's
            `active_embedding_model` or `DEFAULT_EMBEDDING_MODEL`.
        compute_embeddings: When False, ingests text + FTS5 only.
        embedder_factory: Optional factory returning a BaseEmbedder for model_name
            (allows reusing a warm embedder in MCP or injecting fakes in tests).
    """
    cleaned_source = source.strip()
    if not cleaned_source:
        raise ValueError("source must be a non-empty slug (e.g. 'the-bull').")

    expanded_input = input_path.expanduser()
    txt_files = collect_txt_files(expanded_input)

    resolved_base = (
        base_dir.expanduser() if base_dir is not None else storage.db_path.parent
    )

    active_model = (
        model_name or storage.get_active_embedding_model() or DEFAULT_EMBEDDING_MODEL
    )

    embedder: BaseEmbedder | None = None
    if compute_embeddings:
        if embedder_factory is not None:
            embedder = embedder_factory(active_model)
        else:
            embedder = FastEmbedder(model_name=active_model)
        if storage.get_active_embedding_model() is None or model_name is not None:
            storage.set_active_embedding_model(active_model)

    registry = ParserRegistry()
    inserted = 0
    updated = 0
    skipped = 0
    error_details: list[IngestErrorDetail] = []

    for file_path in txt_files:
        stored_path = compute_stored_path(file_path, resolved_base)
        try:
            raw_bytes = file_path.read_bytes()
            file_hash = compute_sha256(raw_bytes)
            raw_text = raw_bytes.decode("utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            msg = f"Failed reading file: {exc}"
            print(f"Error reading '{file_path}': {exc}", file=sys.stderr)
            error_details.append(IngestErrorDetail(file_path=str(file_path), error=msg))
            continue

        # Fast-path idempotency check before parsing or computing embeddings.
        existing = storage.connection.execute(
            "SELECT file_hash FROM episodes WHERE file_path = ?",
            (stored_path,),
        ).fetchone()
        if existing is not None and str(existing["file_hash"]) == file_hash:
            skipped += 1
            continue

        try:
            episode = registry.parse_text(file_path, raw_text, source=cleaned_source)
        except EpisodeParseError as exc:
            msg = f"Parse error: {exc}"
            print(f"Parse error in '{file_path}': {exc}", file=sys.stderr)
            error_details.append(IngestErrorDetail(file_path=str(file_path), error=msg))
            continue

        chunks = chunk_text(episode.text)
        if not chunks:
            msg = "Transcript produced 0 chunks."
            print(f"Warning: '{file_path}' produced 0 chunks; skipping.", file=sys.stderr)
            error_details.append(IngestErrorDetail(file_path=str(file_path), error=msg))
            continue

        embeddings = None
        if embedder is not None:
            passages = [
                format_contextual_passage(
                    source=episode.source,
                    episode_date=episode.episode_date,
                    title=episode.title,
                    chunk_text=c.text,
                )
                for c in chunks
            ]
            embeddings = embedder.embed_passages(passages)

        outcome = storage.upsert_episode(
            source=episode.source,
            episode_date=episode.episode_date,
            title=episode.title,
            file_path=stored_path,
            file_hash=file_hash,
            chunks=chunks,
            model_name=active_model if embeddings is not None else None,
            embeddings=embeddings,
        )
        if outcome == "inserted":
            inserted += 1
        elif outcome == "updated":
            updated += 1
        else:
            skipped += 1

    return IngestSummary(
        source=cleaned_source,
        model_name=active_model if compute_embeddings else None,
        total_files=len(txt_files),
        inserted=inserted,
        updated=updated,
        skipped=skipped,
        errors=len(error_details),
        error_details=error_details,
    )
