"""Local sentence-transformers embeddings (Phase 2).

Model: all-MiniLM-L6-v2 (384 dimensions, ~90 MB, runs on CPU, free).
The model is loaded lazily on first use and cached in memory. If the library
or model is not available, the caller gets EmbeddingsUnavailableError and can
degrade without failing the whole request.
"""

from __future__ import annotations

import asyncio
import logging
import math
import threading
from collections.abc import Sequence

from .config import Settings

logger = logging.getLogger(__name__)


class EmbeddingsUnavailableError(RuntimeError):
    """The embedding library or model is not available on this host."""


def pack_embedding(vector: Sequence[float]) -> str:
    """Format a vector as a pgvector literal, for example [0.1,0.2,...]."""
    parts: list[str] = []
    for item in vector:
        value = float(item)
        if not math.isfinite(value):
            raise ValueError("Embedding contains a non-finite value")
        parts.append(f"{value:.6f}")
    return "[" + ",".join(parts) + "]"


class LocalEmbeddings:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._model = None
        self._lock = threading.Lock()

    @property
    def model_name(self) -> str:
        return self._settings.embedding_model

    def _get_model(self):
        if self._model is not None:
            return self._model
        with self._lock:
            if self._model is not None:
                return self._model
            try:
                from sentence_transformers import SentenceTransformer
            except Exception as exc:  # noqa: BLE001 - import can fail for many reasons
                raise EmbeddingsUnavailableError(
                    f"sentence-transformers is not installed: {exc}"
                ) from exc
            try:
                self._model = SentenceTransformer(
                    self._settings.embedding_model,
                    device=self._settings.embedding_device,
                )
            except Exception as exc:  # noqa: BLE001 - download/load can fail
                raise EmbeddingsUnavailableError(
                    f"Could not load embedding model '{self._settings.embedding_model}': {exc}"
                ) from exc
            logger.info("Loaded embedding model %s", self._settings.embedding_model)
        return self._model

    def _encode_sync(self, texts: list[str]) -> list[list[float]]:
        model = self._get_model()
        vectors = model.encode(
            texts,
            normalize_embeddings=True,
            batch_size=16,
            show_progress_bar=False,
        )
        expected = self._settings.embedding_dimensions
        result: list[list[float]] = []
        for vector in vectors:
            values = [float(item) for item in vector]
            if len(values) != expected:
                raise EmbeddingsUnavailableError(
                    f"Embedding model returned {len(values)} dimensions, "
                    f"expected {expected}"
                )
            result.append(values)
        return result

    async def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        cleaned = [str(text).strip() for text in texts if str(text).strip()]
        if not cleaned:
            return []
        return await asyncio.to_thread(self._encode_sync, cleaned)

    async def embed_query(self, text: str) -> list[float]:
        vectors = await self.embed_texts([text])
        if not vectors:
            raise EmbeddingsUnavailableError("Cannot embed an empty query")
        return vectors[0]


def embeddings_library_available() -> bool:
    """Cheap check used by /health; does not load the model."""
    import importlib.util

    return importlib.util.find_spec("sentence_transformers") is not None
