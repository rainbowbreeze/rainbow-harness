"""Embedding abstraction and local ONNX FastEmbed implementation.

Separates passage embedding from query embedding so asymmetric models such as
the `intfloat/multilingual-e5-*` family receive the required 'passage: ' and
'query: ' prefixes automatically.
"""

from __future__ import annotations

import os
import sys
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Sequence

import numpy as np
from numpy.typing import NDArray

Float32Array = NDArray[np.float32]


def format_contextual_passage(
    *,
    source: str,
    episode_date: str,
    title: str,
    chunk_text: str,
) -> str:
    """Prepend a structured contextual header used only during embedding.

    Spoken transcripts frequently contain implicit references ('questo ETF',
    'come dicevo prima'). Anchoring the vector with source, ISO date, and title
    improves retrieval accuracy without duplicating metadata in stored chunks.
    """
    return f"Fonte: {source} | Data: {episode_date} | Episodio: {title}\n{chunk_text}"


def l2_normalize(vectors: Float32Array) -> Float32Array:
    """Return L2-normalized float32 vectors (safe against zero-norm rows)."""
    arr = np.asarray(vectors, dtype=np.float32)
    if arr.ndim == 1:
        norm = float(np.linalg.norm(arr))
        if norm > 0.0:
            return (arr / norm).astype(np.float32, copy=False)
        return arr.astype(np.float32, copy=False)

    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    safe_norms = np.where(norms > 0.0, norms, 1.0)
    return (arr / safe_norms).astype(np.float32, copy=False)


def resolve_hermes_cache_dir() -> Path:
    """Resolve the model cache directory inside Hermes Agent's cache folder.

    Priority:
    1. Explicit `FASTEMBED_CACHE_PATH` environment variable.
    2. `${HERMES_HOME}/cache/fastembed` when `HERMES_HOME` is set.
    3. `~/.hermes/cache/fastembed` as the standard Hermes default.
    """
    explicit = os.environ.get("FASTEMBED_CACHE_PATH")
    if explicit:
        return Path(explicit).expanduser()

    hermes_home = os.environ.get("HERMES_HOME")
    if hermes_home:
        return Path(hermes_home).expanduser() / "cache" / "fastembed"

    return Path.home() / ".hermes" / "cache" / "fastembed"


class BaseEmbedder(ABC):
    """Abstract embedder interface supporting future Ollama/API backends."""

    @property
    @abstractmethod
    def model_name(self) -> str:
        """Canonical identifier of the embedding model."""

    @abstractmethod
    def embed_passages(self, passages: Sequence[str]) -> Float32Array:
        """Return an (N, D) L2-normalized float32 matrix for document passages."""

    @abstractmethod
    def embed_query(self, query: str) -> Float32Array:
        """Return a (D,) L2-normalized float32 vector for a search query."""


class FastEmbedder(BaseEmbedder):
    """Local ONNX embedder backed by fastembed, reusing Hermes's cache folder."""

    def __init__(
        self,
        model_name: str,
        *,
        cache_dir: Path | None = None,
        batch_size: int = 32,
    ) -> None:
        self._model_name = model_name
        self._cache_dir = cache_dir if cache_dir is not None else resolve_hermes_cache_dir()
        self._batch_size = batch_size
        self._model: object | None = None
        # E5 models require asymmetric 'passage: ' / 'query: ' prefixes.
        self._uses_e5_prefixes = "e5" in model_name.lower()

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def cache_dir(self) -> Path:
        return self._cache_dir

    def _get_model(self) -> object:
        """Lazily initialize the ONNX TextEmbedding model on first use."""
        if self._model is not None:
            return self._model

        try:
            from fastembed import TextEmbedding  # type: ignore[import-untyped]
        except ImportError as exc:
            raise RuntimeError(
                f"Failed to import `fastembed.TextEmbedding` ({exc}). "
                "Install kb-embeddings dependencies with `uv`."
            ) from exc

        try:
            self._cache_dir.mkdir(parents=True, exist_ok=True)
            print(
                f"[kb-embeddings] Loading ONNX model '{self._model_name}' "
                f"(cache: {self._cache_dir})...",
                file=sys.stderr,
            )
            self._model = TextEmbedding(
                model_name=self._model_name,
                cache_dir=str(self._cache_dir),
            )
        except Exception as exc:
            raise RuntimeError(
                f"Failed to load embedding model '{self._model_name}': {exc}"
            ) from exc

        return self._model

    def embed_passages(self, passages: Sequence[str]) -> Float32Array:
        """Embed a sequence of passages and return L2-normalized float32 rows."""
        if not passages:
            return np.empty((0, 0), dtype=np.float32)

        prefixed = [
            f"passage: {text}" if self._uses_e5_prefixes else text for text in passages
        ]
        model = self._get_model()
        # TextEmbedding.embed yields 1D numpy arrays per input string.
        raw_vectors = list(model.embed(prefixed, batch_size=self._batch_size))  # type: ignore[attr-defined]
        matrix = np.vstack([np.asarray(vec, dtype=np.float32) for vec in raw_vectors])
        return l2_normalize(matrix)

    def embed_query(self, query: str) -> Float32Array:
        """Embed a single query string and return an L2-normalized float32 vector."""
        prefixed = f"query: {query}" if self._uses_e5_prefixes else query
        model = self._get_model()
        raw_vectors = list(model.embed([prefixed], batch_size=1))  # type: ignore[attr-defined]
        if not raw_vectors:
            raise RuntimeError("Embedding model returned no vector for query.")
        vec = np.asarray(raw_vectors[0], dtype=np.float32)
        return l2_normalize(vec)
