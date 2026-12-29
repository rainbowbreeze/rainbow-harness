"""Integration tests for SQLite storage, SHA-256 idempotency, hybrid RRF search, and model switching."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Sequence

import numpy as np
from numpy.typing import NDArray

from kb_embeddings.chunker import chunk_text
from kb_embeddings.embedder import (
    BaseEmbedder,
    FastEmbedder,
    format_contextual_passage,
    l2_normalize,
)
from kb_embeddings.ingest import ingest_path
from kb_embeddings.storage import KnowledgeBaseStorage, compute_sha256
from kb_embeddings.search import HybridSearchEngine

Float32Array = NDArray[np.float32]


class DeterministicTopicEmbedder(BaseEmbedder):
    """Offline deterministic embedder projecting finance topics into a 6D unit space.

    Allows testing semantic paraphrase retrieval (zero lexical overlap with FTS5)
    and multi-model switching without downloading ONNX weights.
    """

    def __init__(self, model_name: str, dims: int = 6) -> None:
        self._model_name = model_name
        self._dims = dims

    @property
    def model_name(self) -> str:
        return self._model_name

    def _encode_one(self, text: str) -> Float32Array:
        lower = text.lower()
        vec = np.full((self._dims,), 0.05, dtype=np.float32)
        # Dimension 0: oil / inflation / rates / macro
        if any(w in lower for w in ("petrolio", "inflazione", "tassi", "greggio", "caro energia")):
            vec[0] += 1.0
        # Dimension 1: bonds / BTP / treasury / fixed income
        if any(w in lower for w in ("btp", "bond", "obbligazion", "treasury", "titoli di stato")):
            vec[1] += 1.0
        # Dimension 2: gold / safe haven
        if any(w in lower for w in ("oro", "metallo giallo", "bene rifugio", "debasement")):
            vec[2] += 1.0
        # Dimension 3: emergency fund / liquidity / cash buffer
        if any(w in lower for w in ("emergenza", "liquidità", "conto deposito", "imprevisti", "cuscinetto")):
            vec[3] += 1.0
        # Dimension 4: pension / previdenza
        if any(w in lower for w in ("pensione", "previdenza", "fondo pensione", "tfr")):
            vec[4] += 1.0
        # Dimension 5: ETF / equity / S&P 500
        if any(w in lower for w in ("etf", "azion", "s&p", "msci", "portafoglio")):
            vec[5] += 1.0
        return l2_normalize(vec)

    def embed_passages(self, passages: Sequence[str]) -> Float32Array:
        return np.vstack([self._encode_one(p) for p in passages])

    def embed_query(self, query: str) -> Float32Array:
        return self._encode_one(query)


def _seed_sample_db(db_path: Path) -> tuple[KnowledgeBaseStorage, DeterministicTopicEmbedder]:
    """Populate a temporary DB with multi-source, multi-year finance episodes."""
    storage = KnowledgeBaseStorage(db_path)
    embedder = DeterministicTopicEmbedder("minishlab/potion-multilingual-128M")
    storage.set_active_embedding_model(embedder.model_name)

    episodes = [
        (
            "the-bull",
            "2022-03-10",
            "Fondo emergenza: quanti mesi tenere liquidi",
            "raw/the-bull/ep1.txt",
            (
                "Per il fondo emergenza consiglio un cuscinetto di liquidità su conto deposito "
                "svincolabile pari a 6 mesi di spese essenziali. "
                "Serve a gestire imprevisti senza dover vendere ETF azionari in perdita."
            ),
        ),
        (
            "the-bull",
            "2026-11-26",
            "374. È il petrolio che muove i tuoi ETF",
            "raw/the-bull/ep374.txt",
            (
                "Nel 2026 il petrolio ha guidato l'inflazione e i tassi dei treasury americani sopra il 5%. "
                "L'S&P 500 ha sofferto l'aumento dei tassi di sconto, mentre l'oro è sceso quando la Fed "
                "ha adottato una linea restrittiva. Anche i bond tradizionali hanno deluso come copertura."
            ),
        ),
        (
            "educati-e-finanziati",
            "2024-06-15",
            "BTP Valore e obbligazioni singole vs ETF obbligazionari",
            "raw/educati/ep42.txt",
            (
                "Con i BTP-Valore e le obbligazioni singole hai una scadenza certa del capitale. "
                "Gli ETF obbligazionari invece mantengono duration costante e sono adatti a chi non ha "
                "una spesa precisa programmata. Considera anche la tassazione al 12,5% sui titoli di stato."
            ),
        ),
        (
            "educati-e-finanziati",
            "2025-09-20",
            "Fondo pensione e destinazione del TFR",
            "raw/educati/ep99.txt",
            (
                "Versare il TFR nel fondo pensione negoziale permette di ottenere il contributo datoriale "
                "e la deducibilità fiscale fino a 5.164,57 euro l'anno per la previdenza complementare."
            ),
        ),
    ]

    for source, ep_date, title, rel_path, body in episodes:
        chunks = chunk_text(body, target_chars=180, max_chars=260, overlap_chars=30)
        passages = [
            format_contextual_passage(
                source=source,
                episode_date=ep_date,
                title=title,
                chunk_text=c.text,
            )
            for c in chunks
        ]
        vecs = embedder.embed_passages(passages)
        outcome = storage.upsert_episode(
            source=source,
            episode_date=ep_date,
            title=title,
            file_path=rel_path,
            file_hash=compute_sha256(body.encode("utf-8")),
            chunks=chunks,
            model_name=embedder.model_name,
            embeddings=vecs,
        )
        assert outcome == "inserted"

    return storage, embedder


def test_idempotency_and_single_file_update(tmp_path: Path) -> None:
    """Re-ingesting unchanged files skips all; updating 1 file replaces only that episode."""
    db_path = tmp_path / "finanza.db"
    storage, embedder = _seed_sample_db(db_path)

    try:
        # Unchanged file -> skipped
        unchanged_body = (
            "Versare il TFR nel fondo pensione negoziale permette di ottenere il contributo datoriale "
            "e la deducibilità fiscale fino a 5.164,57 euro l'anno per la previdenza complementare."
        )
        chunks = chunk_text(unchanged_body)
        outcome_skip = storage.upsert_episode(
            source="educati-e-finanziati",
            episode_date="2025-09-20",
            title="Fondo pensione e destinazione del TFR",
            file_path="raw/educati/ep99.txt",
            file_hash=compute_sha256(unchanged_body.encode("utf-8")),
            chunks=chunks,
            model_name=embedder.model_name,
            embeddings=embedder.embed_passages([c.text for c in chunks]),
        )
        assert outcome_skip == "skipped"

        # Modified file -> updated cleanly without orphan chunks/FTS rows
        updated_body = "Nuova versione aggiornata sull'allocazione TFR e previdenza complementare."
        new_chunks = chunk_text(updated_body)
        outcome_upd = storage.upsert_episode(
            source="educati-e-finanziati",
            episode_date="2025-09-20",
            title="Fondo pensione e destinazione del TFR (aggiornato)",
            file_path="raw/educati/ep99.txt",
            file_hash=compute_sha256(updated_body.encode("utf-8")),
            chunks=new_chunks,
            model_name=embedder.model_name,
            embeddings=embedder.embed_passages([c.text for c in new_chunks]),
        )
        assert outcome_upd == "updated"

        stats = storage.get_stats()
        assert stats["episode_count"] == 4
        # Old FTS5 term ("datoriale") must no longer match after update.
        engine = HybridSearchEngine(
            storage,
            embedder_factory=lambda name: DeterministicTopicEmbedder(name),
        )
        fts_hits = engine._fts_search(  # noqa: SLF001 - direct verification of FTS cleanup
            raw_query="datoriale",
            source=None,
            date_from=None,
            date_to=None,
            top_k=10,
        )
        assert fts_hits == []
    finally:
        storage.close()


def test_strict_sql_filters_and_chronological_sort(tmp_path: Path) -> None:
    """Source and date_from/date_to filters must never return out-of-range matches."""
    db_path = tmp_path / "finanza.db"
    storage, _ = _seed_sample_db(db_path)

    try:
        engine = HybridSearchEngine(
            storage,
            embedder_factory=lambda name: DeterministicTopicEmbedder(name),
        )

        # Filter by source only
        res_source = engine.search(query="ETF", source="the-bull", limit=10)
        assert res_source["total_matches"] > 0
        assert all(m["source"] == "the-bull" for m in res_source["matches"])

        # Filter by date range [2024-01-01, 2025-12-31]
        res_dates = engine.search(
            query="obbligazioni pensione",
            date_from="2024-01-01",
            date_to="2025-12-31",
            sort_by="date_asc",
            limit=10,
        )
        assert res_dates["total_matches"] > 0
        dates = [m["episode_date"] for m in res_dates["matches"]]
        assert all("2024-01-01" <= d <= "2025-12-31" for d in dates)
        assert dates == sorted(dates)

        # Verify date_desc ordering
        res_desc = engine.search(
            query="ETF petrolio emergenza",
            source="the-bull",
            sort_by="date_desc",
            limit=10,
        )
        desc_dates = [m["episode_date"] for m in res_desc["matches"]]
        assert desc_dates == sorted(desc_dates, reverse=True)
    finally:
        storage.close()


def test_hybrid_rrf_exact_acronyms_special_chars_and_semantic_paraphrase(tmp_path: Path) -> None:
    """Verify FTS5 handles punctuation ('S&P 500', 'BTP-Valore') and vectors match paraphrases."""
    db_path = tmp_path / "finanza.db"
    storage, _ = _seed_sample_db(db_path)

    try:
        engine = HybridSearchEngine(
            storage,
            embedder_factory=lambda name: DeterministicTopicEmbedder(name),
        )

        # Query with FTS5-hostile characters (&, -, %) must not crash and must find BTP-Valore.
        res_special = engine.search(query="BTP-Valore 12,5% S&P 500", limit=5)
        assert res_special["mode"] == "hybrid"
        assert res_special["total_matches"] > 0
        assert any("BTP-Valore" in m["text"] for m in res_special["matches"])

        # Semantic paraphrase with ZERO lexical overlap ("metallo giallo" -> oro episode).
        res_semantic = engine.search(query="metallo giallo", limit=3)
        assert res_semantic["mode"] == "hybrid"
        assert res_semantic["total_matches"] > 0
        assert "oro" in res_semantic["matches"][0]["text"].lower()
    finally:
        storage.close()


def test_context_sources_episodes_and_model_switch_fallback(tmp_path: Path) -> None:
    """Verify list_sources, list_episodes, get_document_context, model switch, prune, and FTS5 fallback."""
    db_path = tmp_path / "finanza.db"
    storage, _ = _seed_sample_db(db_path)

    try:
        sources = storage.list_sources()
        assert [s["source"] for s in sources] == ["educati-e-finanziati", "the-bull"]
        assert sources[1]["episode_count"] == 2
        assert sources[1]["first_episode_date"] == "2022-03-10"
        assert sources[1]["last_episode_date"] == "2026-11-26"

        episodes = storage.list_episodes(source="the-bull")
        assert len(episodes) == 2
        assert episodes[0]["episode_date"] == "2026-11-26"

        ctx = storage.get_document_context(
            episode_id=episodes[0]["id"],
            chunk_index=0,
            window=1,
        )
        assert ctx["source"] == "the-bull"
        assert len(ctx["chunks"]) >= 1
        assert ctx["chunks"][0]["chunk_index"] == 0

        # Switch active model to a new model whose vectors do NOT exist yet -> FTS5 fallback + warning.
        storage.set_active_embedding_model("custom/second-model")
        engine = HybridSearchEngine(
            storage,
            embedder_factory=lambda name: DeterministicTopicEmbedder(name, dims=8),
        )
        fallback_res = engine.search(query="petrolio", limit=5)
        assert fallback_res["mode"] == "fts_only"
        assert fallback_res["total_matches"] > 0
        assert len(fallback_res["warnings"]) == 1
        assert "Falling back to lexical FTS5" in fallback_res["warnings"][0]

        # Now populate vectors for the second model (blue/green) and verify hybrid mode resumes.
        second_embedder = DeterministicTopicEmbedder("custom/second-model", dims=8)
        all_chunks = storage.get_all_chunks_for_embedding()
        vecs2 = second_embedder.embed_passages([c.text for c in all_chunks])
        storage.save_embeddings(
            model_name="custom/second-model",
            chunk_ids=[c.chunk_id for c in all_chunks],
            embeddings=vecs2,
        )

        # Force cache refresh check and verify hybrid mode works with the new model.
        hybrid_res = engine.search(query="petrolio", limit=5)
        assert hybrid_res["mode"] == "hybrid"
        assert hybrid_res["warnings"] == []

        # Prune old model vectors and confirm only custom/second-model remains.
        deleted = storage.prune_embeddings(keep_model="custom/second-model", vacuum=True)
        assert deleted > 0
        stats = storage.get_stats()
        assert [m["model_name"] for m in stats["embedding_models"]] == ["custom/second-model"]
        assert stats["embedding_models"][0]["coverage_pct"] == 100.0
    finally:
        storage.close()


def test_cross_thread_access_for_mcp_worker_threads(tmp_path: Path) -> None:
    """Verify storage and search work safely from worker threads (like anyio.to_thread)."""
    db_path = tmp_path / "finanza.db"
    storage, _ = _seed_sample_db(db_path)

    try:
        engine = HybridSearchEngine(
            storage,
            embedder_factory=lambda name: DeterministicTopicEmbedder(name),
        )

        def _worker(query: str) -> int:
            with storage.lock:
                res = engine.search(query=query, limit=5)
                sources = storage.list_sources()
                assert len(sources) == 2
                return res["total_matches"]

        with ThreadPoolExecutor(max_workers=4) as pool:
            counts = list(
                pool.map(_worker, ["petrolio", "BTP", "fondo emergenza", "pensione"])
            )
        assert all(c > 0 for c in counts)
    finally:
        storage.close()


def test_ingest_path_single_file_and_idempotency(tmp_path: Path) -> None:
    """Verify shared ingest_path helper (used by MCP ingest_documents) handles single .txt files."""
    raw_dir = tmp_path / "raw" / "the-bull"
    raw_dir.mkdir(parents=True)
    ep_file = raw_dir / "ep374.txt"
    ep_file.write_text(
        "** [20261126] 374. Petrolio e ETF **\n\n"
        "Il petrolio muove l'inflazione e i tassi dei titoli di stato americani.",
        encoding="utf-8",
    )

    db_path = tmp_path / "finanza.db"
    storage = KnowledgeBaseStorage(db_path)
    try:
        summary_1 = ingest_path(
            storage=storage,
            input_path=ep_file,
            source="the-bull",
            base_dir=tmp_path,
            model_name="minishlab/potion-multilingual-128M",
            embedder_factory=lambda name: DeterministicTopicEmbedder(name),
        )
        assert summary_1["total_files"] == 1
        assert summary_1["inserted"] == 1
        assert summary_1["errors"] == 0

        # Re-ingesting the same unchanged file must skip it cleanly.
        summary_2 = ingest_path(
            storage=storage,
            input_path=ep_file,
            source="the-bull",
            base_dir=tmp_path,
            embedder_factory=lambda name: DeterministicTopicEmbedder(name),
        )
        assert summary_2["skipped"] == 1
        assert summary_2["inserted"] == 0

        # Newly ingested content is immediately searchable via hybrid search.
        engine = HybridSearchEngine(
            storage,
            embedder_factory=lambda name: DeterministicTopicEmbedder(name),
        )
        res = engine.search(query="petrolio inflazione", source="the-bull", limit=3)
        assert res["mode"] == "hybrid"
        assert res["total_matches"] == 1
    finally:
        storage.close()


def test_fastembedder_idle_auto_unload_and_reload() -> None:
    """Verify FastEmbedder unloads its model from RAM after idle timeout and reloads cleanly."""

    class _DummyOnnxModel:
        def embed(self, texts: Sequence[str], batch_size: int = 1) -> list[Float32Array]:
            del batch_size
            return [np.ones((4,), dtype=np.float32) for _ in texts]

    load_count = 0

    class _TestableFastEmbedder(FastEmbedder):
        def _get_model_locked(self) -> object:
            nonlocal load_count
            if self._model is None:
                load_count += 1
                self._model = _DummyOnnxModel()
            return self._model

    embedder = _TestableFastEmbedder(
        model_name="minishlab/potion-multilingual-128M",
        idle_timeout_seconds=0.05,
    )
    assert not embedder.is_loaded

    vec1 = embedder.embed_query("petrolio")
    assert vec1.shape == (4,)
    assert embedder.is_loaded
    assert load_count == 1

    # Wait briefly beyond the 50ms idle timeout so the daemon timer unloads the model.
    deadline = time.monotonic() + 1.0
    while embedder.is_loaded and time.monotonic() < deadline:
        time.sleep(0.02)
    assert not embedder.is_loaded

    # Next query transparently reloads the model.
    vec2 = embedder.embed_query("inflazione")
    assert vec2.shape == (4,)
    assert embedder.is_loaded
    assert load_count == 2
    embedder.unload()
