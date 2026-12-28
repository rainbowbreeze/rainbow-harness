"""Hybrid search engine combining SQLite FTS5 (BM25) and NumPy cosine similarity.

Key guarantees:
1. Metadata filters (source, date_from, date_to) are enforced strictly in SQL
   before ranking, so out-of-range records can never leak into results.
2. FTS5 queries are sanitized against special punctuation (e.g. 'S&P 500',
   'BTP-Valore', '3.5%') and fall back from AND to OR for long natural queries.
3. Vectors for the active model are cached in RAM and automatically reloaded
   whenever SQLite PRAGMA data_version changes.
4. If embeddings for the active model are absent (or embedder fails), search
   degrades gracefully to pure FTS5 and returns a clear `warning` field.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Literal, TypedDict

import numpy as np
from numpy.typing import NDArray

from kb_embeddings.embedder import BaseEmbedder
from kb_embeddings.storage import KnowledgeBaseStorage

Float32Array = NDArray[np.float32]
SortBy = Literal["relevance", "date_desc", "date_asc"]

# Standard Reciprocal Rank Fusion constant.
RRF_K = 60

# Extract alphanumeric tokens (including accented Italian letters) for safe FTS5 queries.
_FTS_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)


class SearchMatch(TypedDict):
    """Single search hit returned by search_documents."""

    episode_id: int
    source: str
    episode_date: str
    title: str
    chunk_index: int
    score: float
    text: str


class SearchResponse(TypedDict):
    """Structured search response returned to MCP clients."""

    query: str
    mode: Literal["hybrid", "fts_only"]
    sort_by: SortBy
    total_matches: int
    matches: list[SearchMatch]
    warnings: list[str]


@dataclass
class _VectorCache:
    """In-memory cache of L2-normalized vectors for one embedding model."""

    model_name: str
    data_version: tuple[int, int]
    chunk_ids: NDArray[np.int64]
    matrix: Float32Array
    id_to_row: dict[int, int]


def build_fts_queries(raw_query: str) -> tuple[str | None, str | None]:
    """Sanitize a free-text query into safe FTS5 AND and OR match expressions."""
    tokens = [tok.lower() for tok in _FTS_TOKEN_RE.findall(raw_query) if tok]
    # Deduplicate while preserving token order.
    unique_tokens = list(dict.fromkeys(tokens))
    if not unique_tokens:
        return None, None

    quoted = [f'"{tok}"' for tok in unique_tokens]
    and_expr = " AND ".join(quoted)
    or_expr = " OR ".join(quoted) if len(quoted) > 1 else None
    return and_expr, or_expr


class HybridSearchEngine:
    """Executes filtered hybrid (FTS5 + vector) search over KnowledgeBaseStorage."""

    def __init__(
        self,
        storage: KnowledgeBaseStorage,
        *,
        embedder_factory: Callable[[str], BaseEmbedder] | None = None,
        override_model: str | None = None,
    ) -> None:
        self._storage = storage
        self._embedder_factory = embedder_factory
        self._override_model = override_model
        self._embedders: dict[str, BaseEmbedder] = {}
        self._vector_cache: _VectorCache | None = None

    def _resolve_model_name(self) -> str | None:
        """Return explicit override model if provided, else DB active model."""
        if self._override_model:
            return self._override_model
        return self._storage.get_active_embedding_model()

    def _get_embedder(self, model_name: str) -> BaseEmbedder | None:
        """Instantiate and cache the embedder for model_name."""
        if model_name in self._embedders:
            return self._embedders[model_name]
        if self._embedder_factory is None:
            return None
        embedder = self._embedder_factory(model_name)
        self._embedders[model_name] = embedder
        return embedder

    def _load_vector_cache(self, model_name: str) -> _VectorCache:
        """Load or refresh the in-memory vector matrix for model_name."""
        current_version = self._storage.get_data_version()
        if (
            self._vector_cache is not None
            and self._vector_cache.model_name == model_name
            and self._vector_cache.data_version == current_version
        ):
            return self._vector_cache

        rows = self._storage.connection.execute(
            """
            SELECT chunk_id, dimensions, vector
            FROM chunk_embeddings
            WHERE model_name = ?
            ORDER BY chunk_id ASC
            """,
            (model_name,),
        ).fetchall()

        if not rows:
            empty = _VectorCache(
                model_name=model_name,
                data_version=current_version,
                chunk_ids=np.empty((0,), dtype=np.int64),
                matrix=np.empty((0, 0), dtype=np.float32),
                id_to_row={},
            )
            self._vector_cache = empty
            return empty

        dims = int(rows[0]["dimensions"])
        count = len(rows)
        chunk_ids = np.empty((count,), dtype=np.int64)
        matrix = np.empty((count, dims), dtype=np.float32)
        id_to_row: dict[int, int] = {}

        for idx, row in enumerate(rows):
            cid = int(row["chunk_id"])
            vec = np.frombuffer(row["vector"], dtype=np.float32)
            if vec.shape[0] != dims:
                continue
            chunk_ids[idx] = cid
            matrix[idx] = vec
            id_to_row[cid] = idx

        cache = _VectorCache(
            model_name=model_name,
            data_version=current_version,
            chunk_ids=chunk_ids,
            matrix=matrix,
            id_to_row=id_to_row,
        )
        self._vector_cache = cache
        return cache

    def _filtered_chunk_ids(
        self,
        *,
        source: str | None,
        date_from: str | None,
        date_to: str | None,
    ) -> list[int]:
        """Return all chunk IDs strictly satisfying SQL metadata filters."""
        clauses: list[str] = []
        params: list[object] = []

        if source:
            clauses.append("e.source = ?")
            params.append(source)
        if date_from:
            clauses.append("e.episode_date >= ?")
            params.append(date_from)
        if date_to:
            clauses.append("e.episode_date <= ?")
            params.append(date_to)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT c.id
            FROM chunks c
            JOIN episodes e ON e.id = c.episode_id
            {where_sql}
        """
        rows = self._storage.connection.execute(sql, params).fetchall()
        return [int(r["id"]) for r in rows]

    def _fts_search(
        self,
        *,
        raw_query: str,
        source: str | None,
        date_from: str | None,
        date_to: str | None,
        top_k: int,
    ) -> list[int]:
        """Run filtered SQLite FTS5 BM25 search, falling back from AND to OR."""
        and_expr, or_expr = build_fts_queries(raw_query)
        if and_expr is None:
            return []

        def _run_expr(expr: str) -> list[int]:
            clauses = ["chunks_fts MATCH ?"]
            params: list[object] = [expr]
            if source:
                clauses.append("e.source = ?")
                params.append(source)
            if date_from:
                clauses.append("e.episode_date >= ?")
                params.append(date_from)
            if date_to:
                clauses.append("e.episode_date <= ?")
                params.append(date_to)

            sql = f"""
                SELECT chunks_fts.rowid AS chunk_id
                FROM chunks_fts
                JOIN chunks c ON c.id = chunks_fts.rowid
                JOIN episodes e ON e.id = c.episode_id
                WHERE {' AND '.join(clauses)}
                ORDER BY bm25(chunks_fts) ASC
                LIMIT ?
            """
            params.append(top_k)
            rows = self._storage.connection.execute(sql, params).fetchall()
            return [int(r["chunk_id"]) for r in rows]

        results = _run_expr(and_expr)
        # If strict AND returned few hits for a multi-word query, supplement with OR.
        if len(results) < min(top_k, 5) and or_expr is not None:
            or_results = _run_expr(or_expr)
            seen = set(results)
            for cid in or_results:
                if cid not in seen:
                    results.append(cid)
                    seen.add(cid)
                    if len(results) >= top_k:
                        break
        return results

    def _vector_search(
        self,
        *,
        query: str,
        model_name: str,
        allowed_chunk_ids: list[int],
        top_k: int,
    ) -> tuple[list[int], dict[int, float], str | None]:
        """Run cosine similarity search over allowed_chunk_ids using L2-norm vectors."""
        cache = self._load_vector_cache(model_name)
        if cache.matrix.shape[0] == 0:
            return (
                [],
                {},
                f"No embeddings found for model '{model_name}'. "
                "Falling back to lexical FTS5 search. Run `reindex-embeddings` to populate vectors.",
            )

        embedder = self._get_embedder(model_name)
        if embedder is None:
            return (
                [],
                {},
                f"Embedder unavailable for model '{model_name}'. Falling back to lexical FTS5 search.",
            )

        try:
            query_vec = embedder.embed_query(query)
        except Exception as exc:
            return (
                [],
                {},
                f"Failed to compute query embedding with '{model_name}': {exc}. "
                "Falling back to lexical FTS5 search.",
            )

        if query_vec.shape[0] != cache.matrix.shape[1]:
            return (
                [],
                {},
                f"Embedding dimension mismatch for '{model_name}' "
                f"(query={query_vec.shape[0]}, stored={cache.matrix.shape[1]}). "
                "Falling back to lexical FTS5 search.",
            )

        # Restrict dot product strictly to SQL-filtered chunk rows.
        row_indices = [
            cache.id_to_row[cid] for cid in allowed_chunk_ids if cid in cache.id_to_row
        ]
        if not row_indices:
            return [], {}, None

        idx_arr = np.asarray(row_indices, dtype=np.int64)
        sub_matrix = cache.matrix[idx_arr]
        similarities = sub_matrix @ query_vec

        k = min(top_k, similarities.shape[0])
        if k == 0:
            return [], {}, None

        if k < similarities.shape[0]:
            top_local = np.argpartition(-similarities, k - 1)[:k]
            top_local = top_local[np.argsort(-similarities[top_local])]
        else:
            top_local = np.argsort(-similarities)

        ranked_ids: list[int] = []
        sim_map: dict[int, float] = {}
        for local_pos in top_local:
            global_row = int(idx_arr[int(local_pos)])
            cid = int(cache.chunk_ids[global_row])
            ranked_ids.append(cid)
            sim_map[cid] = float(similarities[int(local_pos)])

        return ranked_ids, sim_map, None

    def _hydrate_matches(
        self,
        chunk_ids: list[int],
        score_map: dict[int, float],
    ) -> list[SearchMatch]:
        """Load episode metadata and chunk text for the winning chunk IDs."""
        if not chunk_ids:
            return []

        placeholders = ",".join("?" for _ in chunk_ids)
        rows = self._storage.connection.execute(
            f"""
            SELECT
                c.id AS chunk_id,
                c.episode_id,
                e.source,
                e.episode_date,
                e.title,
                c.chunk_index,
                c.text
            FROM chunks c
            JOIN episodes e ON e.id = c.episode_id
            WHERE c.id IN ({placeholders})
            """,
            chunk_ids,
        ).fetchall()

        by_id: dict[int, SearchMatch] = {}
        for r in rows:
            cid = int(r["chunk_id"])
            by_id[cid] = SearchMatch(
                episode_id=int(r["episode_id"]),
                source=str(r["source"]),
                episode_date=str(r["episode_date"]),
                title=str(r["title"]),
                chunk_index=int(r["chunk_index"]),
                score=round(score_map.get(cid, 0.0), 6),
                text=str(r["text"]),
            )

        return [by_id[cid] for cid in chunk_ids if cid in by_id]

    def search(
        self,
        *,
        query: str,
        source: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        sort_by: SortBy = "relevance",
        limit: int = 8,
    ) -> SearchResponse:
        """Execute hybrid or fallback FTS5 search with strict SQL filtering."""
        cleaned_query = query.strip()
        if not cleaned_query:
            raise ValueError("Search query must be non-empty.")

        clamped_limit = max(1, min(limit, 20))
        candidate_pool = max(clamped_limit * 5, 40)
        warnings: list[str] = []

        # Step 1: Enforce SQL filters upfront.
        allowed_chunk_ids = self._filtered_chunk_ids(
            source=source,
            date_from=date_from,
            date_to=date_to,
        )
        if not allowed_chunk_ids:
            return SearchResponse(
                query=cleaned_query,
                mode="fts_only",
                sort_by=sort_by,
                total_matches=0,
                matches=[],
                warnings=[],
            )

        # Step 2: Run lexical FTS5 search on the filtered subset.
        fts_ranked = self._fts_search(
            raw_query=cleaned_query,
            source=source,
            date_from=date_from,
            date_to=date_to,
            top_k=candidate_pool,
        )

        # Step 3: Run vector search if an active model is configured and populated.
        model_name = self._resolve_model_name()
        vec_ranked: list[int] = []
        vec_sims: dict[int, float] = {}
        mode: Literal["hybrid", "fts_only"] = "fts_only"

        if not model_name:
            warnings.append(
                "No active_embedding_model configured in database metadata. "
                "Using lexical FTS5 search only."
            )
        else:
            vec_ranked, vec_sims, vec_warning = self._vector_search(
                query=cleaned_query,
                model_name=model_name,
                allowed_chunk_ids=allowed_chunk_ids,
                top_k=candidate_pool,
            )
            if vec_warning:
                warnings.append(vec_warning)
            if vec_ranked:
                mode = "hybrid"

        # Step 4: Reciprocal Rank Fusion (RRF) across FTS and vector rankings.
        rrf_scores: dict[int, float] = {}
        fts_set = set(fts_ranked)
        for rank, cid in enumerate(fts_ranked, start=1):
            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 1.0 / (RRF_K + rank)
        for rank, cid in enumerate(vec_ranked, start=1):
            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 1.0 / (RRF_K + rank)

        ranked_candidates = sorted(
            rrf_scores.keys(),
            key=lambda cid: (-rrf_scores[cid], cid),
        )

        if sort_by == "relevance":
            selected_ids = ranked_candidates[:clamped_limit]
            matches = self._hydrate_matches(selected_ids, rrf_scores)
        else:
            # For chronological modes, take the top relevant pool first so
            # irrelevant recent/old chunks never crowd out pertinent passages.
            pool_size = max(clamped_limit * 4, 30)
            top_pool = ranked_candidates[:pool_size]

            # Prefer candidates that either matched FTS or have reasonable cosine similarity.
            if mode == "hybrid":
                filtered_pool = [
                    cid
                    for cid in top_pool
                    if cid in fts_set or vec_sims.get(cid, 0.0) >= 0.30
                ]
                if filtered_pool:
                    top_pool = filtered_pool

            hydrated = self._hydrate_matches(top_pool, rrf_scores)
            reverse = sort_by == "date_desc"
            hydrated.sort(
                key=lambda m: (m["episode_date"], m["episode_id"], m["chunk_index"]),
                reverse=reverse,
            )
            matches = hydrated[:clamped_limit]

        return SearchResponse(
            query=cleaned_query,
            mode=mode,
            sort_by=sort_by,
            total_matches=len(matches),
            matches=matches,
            warnings=warnings,
        )
