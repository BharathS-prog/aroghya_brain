"""Knowledge-base retrieval with a strict similarity threshold.

The query is embedded with the e5 ``query: `` prefix, then the
``match_knowledge`` SQL function returns the nearest chunks (top-k = 5 by
default). Only chunks with cosine similarity >= 0.75 are used. When nothing
passes, the result says "no reliable reference found" instead of guessing.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Protocol

from ..agents.state import Citation
from .embeddings import pack_embedding

NO_RELIABLE_REFERENCE = "no reliable reference found"


class Embedder(Protocol):
    async def embed_query(self, text: str) -> list[float]: ...


@dataclass(frozen=True)
class RagResult:
    query: str
    citations: tuple[Citation, ...] = ()
    message: str | None = None

    @property
    def found(self) -> bool:
        return bool(self.citations)


def _snippet(text: str, limit: int) -> str:
    cleaned = " ".join((text or "").split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: max(1, limit - 3)].rstrip() + "..."


class RAGService:
    """Retrieve cited knowledge chunks through the user-token gateway."""

    def __init__(
        self,
        gateway: Any,
        embeddings: Embedder,
        *,
        top_k: int = 5,
        similarity_threshold: float = 0.75,
        snippet_chars: int = 300,
    ) -> None:
        self._gateway = gateway
        self._embeddings = embeddings
        self._top_k = max(1, int(top_k))
        self._threshold = float(similarity_threshold)
        self._snippet_chars = max(40, int(snippet_chars))

    @property
    def top_k(self) -> int:
        return self._top_k

    @property
    def similarity_threshold(self) -> float:
        return self._threshold

    async def search(self, query: str) -> RagResult:
        cleaned = " ".join((query or "").split())
        if not cleaned:
            return RagResult(query="", message=NO_RELIABLE_REFERENCE)

        vector = await self._embeddings.embed_query(cleaned)
        rows = await self._gateway.rpc(
            "match_knowledge",
            {
                "p_query_embedding": pack_embedding(vector),
                "p_match_count": self._top_k,
            },
        )
        if isinstance(rows, dict):
            rows = [rows]
        if not isinstance(rows, list):
            rows = []

        scored: list[tuple[float, Citation]] = []
        seen: set[str] = set()
        for row in rows:
            if not isinstance(row, dict):
                continue
            try:
                similarity = float(row.get("similarity", 0.0))
            except (TypeError, ValueError):
                continue
            if not math.isfinite(similarity) or similarity < self._threshold:
                continue
            chunk_id = str(row.get("chunk_id") or "").strip()
            if not chunk_id or chunk_id in seen:
                continue
            seen.add(chunk_id)
            citation = Citation(
                chunk_id=chunk_id[:160],
                source=str(row.get("source") or "")[:300],
                title=str(row.get("title") or "")[:300],
                snippet=_snippet(
                    str(row.get("content") or row.get("snippet") or ""),
                    self._snippet_chars,
                ),
            )
            scored.append((similarity, citation))

        scored.sort(key=lambda item: item[0], reverse=True)
        citations = tuple(citation for _, citation in scored[: self._top_k])
        if not citations:
            return RagResult(query=cleaned, message=NO_RELIABLE_REFERENCE)
        return RagResult(query=cleaned, citations=citations)

    async def retrieve(self, query: str) -> list[Citation]:
        """Convenience wrapper that returns only citations (empty when none pass)."""
        result = await self.search(query)
        return list(result.citations)
