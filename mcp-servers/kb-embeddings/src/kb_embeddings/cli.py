"""Command-line interface for kb-embeddings ingestion, maintenance, and MCP serving."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from kb_embeddings import DEFAULT_EMBEDDING_MODEL
from kb_embeddings.embedder import FastEmbedder, format_contextual_passage
from kb_embeddings.ingest import ingest_path
from kb_embeddings.mcp_server import run_stdio_server
from kb_embeddings.storage import KnowledgeBaseStorage


class CliArgs(argparse.Namespace):
    """Typed argparse namespace for CLI subcommands."""

    command: str
    db: str
    input: str | None
    source: str | None
    base_dir: str | None
    model: str | None
    no_embeddings: bool
    set_active: bool
    batch_size: int
    keep_model: str | None
    vacuum: bool
    server_name: str
    read_only: bool
    idle_unload_seconds: float


def _cmd_ingest(args: CliArgs) -> int:
    """Ingest a .txt file or directory of .txt transcripts into the SQLite database."""
    if not args.input or not args.source:
        print("Error: --input and --source are required for ingest.", file=sys.stderr)
        return 2

    input_path = Path(args.input).expanduser()
    if not input_path.exists():
        print(f"Error: input path does not exist: {input_path}", file=sys.stderr)
        return 1

    base_dir = Path(args.base_dir).expanduser() if args.base_dir else None

    with KnowledgeBaseStorage(Path(args.db)) as storage:
        summary = ingest_path(
            storage=storage,
            input_path=input_path,
            source=args.source,
            base_dir=base_dir,
            model_name=args.model,
            compute_embeddings=not args.no_embeddings,
        )

    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if summary["errors"] == 0 else 1


def _cmd_reindex_embeddings(args: CliArgs) -> int:
    """Compute and store embeddings for all existing chunks using --model."""
    model_name = args.model or DEFAULT_EMBEDDING_MODEL
    batch_size = max(1, args.batch_size)

    with KnowledgeBaseStorage(Path(args.db)) as storage:
        chunks = storage.get_all_chunks_for_embedding()
        if not chunks:
            print("No chunks found in database. Run `ingest` first.", file=sys.stderr)
            return 0

        embedder = FastEmbedder(model_name=model_name, batch_size=batch_size)
        total_saved = 0

        for start in range(0, len(chunks), batch_size):
            batch = chunks[start : start + batch_size]
            passages = [
                format_contextual_passage(
                    source=item.source,
                    episode_date=item.episode_date,
                    title=item.title,
                    chunk_text=item.text,
                )
                for item in batch
            ]
            vectors = embedder.embed_passages(passages)
            saved = storage.save_embeddings(
                model_name=model_name,
                chunk_ids=[item.chunk_id for item in batch],
                embeddings=vectors,
            )
            total_saved += saved
            print(
                f"[kb-embeddings] Indexed {total_saved}/{len(chunks)} chunks for '{model_name}'",
                file=sys.stderr,
            )

        if args.set_active or storage.get_active_embedding_model() is None:
            storage.set_active_embedding_model(model_name)

        print(
            json.dumps(
                {
                    "model_name": model_name,
                    "chunks_indexed": total_saved,
                    "active_embedding_model": storage.get_active_embedding_model(),
                },
                indent=2,
            )
        )
    return 0


def _cmd_prune_embeddings(args: CliArgs) -> int:
    """Delete embeddings for all models except --keep-model."""
    if not args.keep_model:
        print("Error: --keep-model is required.", file=sys.stderr)
        return 2

    with KnowledgeBaseStorage(Path(args.db)) as storage:
        deleted = storage.prune_embeddings(
            keep_model=args.keep_model,
            vacuum=args.vacuum,
        )
        print(
            json.dumps(
                {
                    "kept_model": args.keep_model,
                    "deleted_vectors": deleted,
                    "vacuumed": args.vacuum,
                },
                indent=2,
            )
        )
    return 0


def _cmd_stats(args: CliArgs) -> int:
    """Print database statistics as formatted JSON."""
    with KnowledgeBaseStorage(Path(args.db)) as storage:
        stats = storage.get_stats()
    print(json.dumps(stats, indent=2, ensure_ascii=False))
    return 0


def _cmd_serve(args: CliArgs) -> int:
    """Start the stdio MCP server."""
    run_stdio_server(
        db_path=Path(args.db),
        override_model=args.model,
        server_name=args.server_name,
        read_only=args.read_only,
        idle_unload_seconds=args.idle_unload_seconds,
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="kb-embeddings",
        description="Local hybrid RAG (SQLite FTS5 + NumPy embeddings) CLI and MCP server.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # ingest
    p_ingest = sub.add_parser("ingest", help="Ingest .txt transcripts into SQLite.")
    p_ingest.add_argument("--db", required=True, help="Path to SQLite database file.")
    p_ingest.add_argument("--input", required=True, help="Directory containing .txt transcripts.")
    p_ingest.add_argument("--source", required=True, help="Canonical source slug (e.g. the-bull).")
    p_ingest.add_argument(
        "--base-dir",
        default=None,
        help="Optional root directory used to store portable relative file_path values.",
    )
    p_ingest.add_argument(
        "--model",
        default=None,
        help=f"Embedding model name (defaults to DB active model or {DEFAULT_EMBEDDING_MODEL}).",
    )
    p_ingest.add_argument(
        "--no-embeddings",
        action="store_true",
        help="Ingest text and FTS5 index only, without computing vector embeddings.",
    )

    # reindex-embeddings
    p_reindex = sub.add_parser(
        "reindex-embeddings",
        help="Recompute embeddings for all existing chunks with a chosen model.",
    )
    p_reindex.add_argument("--db", required=True, help="Path to SQLite database file.")
    p_reindex.add_argument(
        "--model",
        default=DEFAULT_EMBEDDING_MODEL,
        help=f"Embedding model name (default: {DEFAULT_EMBEDDING_MODEL}).",
    )
    p_reindex.add_argument(
        "--set-active",
        action="store_true",
        help="Set this model as active_embedding_model in the meta table.",
    )
    p_reindex.add_argument(
        "--batch-size",
        type=int,
        default=64,
        help="Number of chunks embedded per batch (default: 64).",
    )

    # prune-embeddings
    p_prune = sub.add_parser(
        "prune-embeddings",
        help="Remove vectors belonging to unused embedding models.",
    )
    p_prune.add_argument("--db", required=True, help="Path to SQLite database file.")
    p_prune.add_argument("--keep-model", required=True, help="Model name to retain.")
    p_prune.add_argument(
        "--vacuum",
        action="store_true",
        help="Run SQLite VACUUM after pruning to reclaim disk space.",
    )

    # stats
    p_stats = sub.add_parser("stats", help="Display knowledge base statistics and vector coverage.")
    p_stats.add_argument("--db", required=True, help="Path to SQLite database file.")

    # serve
    p_serve = sub.add_parser("serve", help="Run the stdio MCP server for this database.")
    p_serve.add_argument("--db", required=True, help="Path to SQLite database file.")
    p_serve.add_argument(
        "--model",
        default=None,
        help="Optional embedding model override (defaults to meta.active_embedding_model).",
    )
    p_serve.add_argument(
        "--server-name",
        default="kb-embeddings",
        help="MCP server identifier (default: kb-embeddings).",
    )
    p_serve.add_argument(
        "--read-only",
        action="store_true",
        help="Disable write MCP tools such as ingest_documents.",
    )
    p_serve.add_argument(
        "--idle-unload-seconds",
        type=float,
        default=180.0,
        help="Unload ONNX model from RAM after N seconds of inactivity (default: 180; 0 disables).",
    )

    return parser


def main(argv: Sequence[str] | None = None) -> None:
    """CLI entry point."""
    parser = build_parser()
    args = parser.parse_args(argv, namespace=CliArgs())

    try:
        if args.command == "ingest":
            code = _cmd_ingest(args)
        elif args.command == "reindex-embeddings":
            code = _cmd_reindex_embeddings(args)
        elif args.command == "prune-embeddings":
            code = _cmd_prune_embeddings(args)
        elif args.command == "stats":
            code = _cmd_stats(args)
        elif args.command == "serve":
            code = _cmd_serve(args)
        else:
            parser.error(f"Unknown command: {args.command}")
            code = 2
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        code = 130
    except Exception as exc:
        print(f"Fatal error: {exc}", file=sys.stderr)
        code = 1

    sys.exit(code)


if __name__ == "__main__":
    main()
