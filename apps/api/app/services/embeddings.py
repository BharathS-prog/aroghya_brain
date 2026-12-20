"""Local e5 embeddings for the knowledge base.

The model ``intfloat/multilingual-e5-small`` runs locally and returns 384-dim
normalized vectors. E5 needs different prefixes: ``passage: `` for stored text
and ``query: `` for searches. sentence-transformers is imported lazily so the
API can start (and tests can run) without PyTorch installed.
"""

from __future__ import annotations

import asyncio
import math
from collections.abc import Callable, Sequence
from typing import Any

from ..config import Settings

MODEL_NAME = "intfloat/multilingual-e5-small"
EMBEDDING_DIMENSIONS = 384
PASSAGE_PREFIX = "passage: "
QUERY_PREFIX = "query: "

ModelLoader = Callable[[str, str], Any]


class EmbeddingsUnavailableError(RuntimeError):
    """Raised when the local embedding model cannot be loaded or used."""


def pack_embedding(vector: Sequence[float]) -> str:
    """Return a pgvector literal such as ``[0.1,0.2]``."""
    values: list[float] = []
    for item in vector:
        try:
            number = float(item)
        except (TypeError, ValueError) as exc:
            raise ValueError("Embedding contains a non-numeric value.") from exc
        if not math.isfinite(number):
            raise ValueError("Embedding contains a non-finite value.")
        values.append(number)
    if not values:
        raise ValueError("Embedding is empty.")
    return "[" + ",".join(f"{value:.8f}" for value in values) + "]"


def _load_model(model_name: str, device: str) -> Any:
    try:
        from sentence_transformers import SentenceTransformer
    except Exception as exc:  # noqa: BLE001 - import can fail for many reasons
        raise EmbeddingsUnavailableError(
            "sentence-transformers is not installed. Install it to enable local embeddings."
        ) from exc
    try:
        return SentenceTransformer(model_name, device=device)
    except Exception as exc:  # noqa: BLE001 - model download or torch errors vary
        raise EmbeddingsUnavailableError(
            f"The embedding model {model_name} could not be loaded: {exc}"
        ) from exc


class LocalEmbeddings:
    """Lazy local sentence-transformers embedder with e5 prefixes."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        model_name: str | None = None,
        device: str | None = None,
        dimensions: int | None = None,
        model_loader: ModelLoader | None = None,
    ) -> None:
        self.model_name = model_name or (
            settings.kb_embedding_model if settings is not None else MODEL_NAME
        )
        self.device = device or (settings.embedding_device if settings is not None else "cpu")
        self.dimensions = int(
            dimensions
            if dimensions is not None
            else (settings.embedding_dimensions if settings is not None else EMBEDDING_DIMENSIONS)
        )
        self._loader = model_loader or _load_model
        self._model: Any = None

    def _get_model(self) -> Any:
        if self._model is None:
            self._model = self._loader(self.model_name, self.device)
        return self._model

    def _embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = self._get_model()
        try:
            raw = model.encode(
                texts,
                normalize_embeddings=True,
                convert_to_numpy=True,
                show_progress_bar=False,
            )
            vectors = raw.tolist() if hasattr(raw, "tolist") else list(raw)
        except Exception as exc:  # noqa: BLE001 - model runtime errors vary
            raise EmbeddingsUnavailableError(f"The embedding model failed: {exc}") from exc

        result: list[list[float]] = []
        for vector in vectors:
            values = [float(item) for item in vector]
            if len(values) != self.dimensions:
                raise EmbeddingsUnavailableError(
                    f"Embedding model returned {len(values)} dimensions; "
                    f"expected {self.dimensions}."
                )
            if any(not math.isfinite(value) for value in values):
                raise EmbeddingsUnavailableError("Embedding model returned a non-finite value.")
            result.append(values)
        if len(result) != len(texts):
            raise EmbeddingsUnavailableError(
                "Embedding model returned the wrong number of vectors."
            )
        return result

    async def embed_passages(self, texts: Sequence[str]) -> list[list[float]]:
        prefixed = [PASSAGE_PREFIX + (text or "").strip() for text in texts]
        return await asyncio.to_thread(self._embed, prefixed)

    async def embed_query(self, text: str) -> list[float]:
        prefixed = QUERY_PREFIX + (text or "").strip()
        vectors = await asyncio.to_thread(self._embed, [prefixed])
        return vectors[0]
