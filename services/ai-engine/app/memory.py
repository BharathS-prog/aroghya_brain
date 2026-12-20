"""Memory write and vector search service (Phase 2).

Memory rows are stored in public.memory_embeddings with 384-dim vectors from
the local sentence-transformers model. Search uses the match_memory RPC with
cosine distance and the HNSW index from migration 001.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from .config import Settings
from .embeddings import EmbeddingsUnavailableError, LocalEmbeddings, pack_embedding
from .store import SupabaseStore

logger = logging.getLogger(__name__)

SOURCE_TYPES = ("document", "lab_result", "vital", "medication", "chat", "agent_run", "note")


@dataclass
class MemoryWriteResult:
    written: int
    ids: list[str] = field(default_factory=list)
    skipped_reason: str | None = None


@dataclass
class MemoryHit:
    id: str
    member_id: str | None
    source_type: str
    source_id: str | None
    content: str
    metadata: dict[str, Any]
    similarity: float


class MemoryService:
    def __init__(self, settings: Settings, store: SupabaseStore, embeddings: LocalEmbeddings) -> None:
        self._settings = settings
        self._store = store
        self._embeddings = embeddings

    async def remember(
        self,
        *,
        family_id: str,
        member_id: str | None,
        source_type: str,
        source_id: str | None,
        content: str | list[str],
        metadata: dict[str, Any] | None = None,
    ) -> MemoryWriteResult:
        """Embed one or more text chunks and store them as memory rows.

        Embedding failures degrade to a skipped_reason instead of an error.
        Database failures raise StoreError so the caller can report them.
        """
        texts = [content] if isinstance(content, str) else list(content)
        cleaned = [text.strip() for text in texts if isinstance(text, str) and text.strip()]
        if not cleaned:
            return MemoryWriteResult(written=0, skipped_reason="empty_content")

        try:
            vectors = await self._embeddings.embed_texts(cleaned)
        except EmbeddingsUnavailableError as exc:
            logger.warning("Memory write skipped, embeddings unavailable: %s", exc)
            return MemoryWriteResult(written=0, skipped_reason="embeddings_unavailable")

        base_metadata = dict(metadata or {})
        rows: list[dict[str, Any]] = []
        for index, (text, vector) in enumerate(zip(cleaned, vectors)):
            chunk_metadata = dict(base_metadata)
            chunk_metadata["chunk_index"] = index
            rows.append(
                {
                    "family_id": family_id,
                    "member_id": member_id,
                    "source_type": source_type,
                    "source_id": source_id,
                    "content": text,
                    "embedding": pack_embedding(vector),
                    "metadata": chunk_metadata,
                }
            )

        inserted = await self._store.insert_rows("memory_embeddings", rows)
        ids = [str(row["id"]) for row in inserted if isinstance(row, dict) and row.get("id")]
        return MemoryWriteResult(written=len(rows), ids=ids)

    async def search(
        self,
        *,
        family_id: str,
        query: str,
        member_id: str | None = None,
        match_count: int = 5,
    ) -> list[MemoryHit]:
        """Find the memory chunks nearest to the query.

        Raises EmbeddingsUnavailableError when the model is missing and
        StoreError when Supabase fails.
        """
        vector = await self._embeddings.embed_query(query)
        rows = await self._store.match_memory(
            family_id=family_id,
            query_embedding=vector,
            member_id=member_id,
            match_count=match_count,
        )
        hits: list[MemoryHit] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            try:
                similarity = float(row.get("similarity") or 0.0)
            except (TypeError, ValueError):
                similarity = 0.0
            hits.append(
                MemoryHit(
                    id=str(row.get("id", "")),
                    member_id=str(row["member_id"]) if row.get("member_id") else None,
                    source_type=str(row.get("source_type", "")),
                    source_id=str(row["source_id"]) if row.get("source_id") else None,
                    content=str(row.get("content", "")),
                    metadata=row.get("metadata") if isinstance(row.get("metadata"), dict) else {},
                    similarity=similarity,
                )
            )
        return hits
