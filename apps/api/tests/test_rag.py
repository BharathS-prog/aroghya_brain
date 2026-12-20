"""RAG retrieval tests: top-k, similarity threshold, citations, no-guess message."""

from __future__ import annotations

import math

import pytest

from app.services.rag import NO_RELIABLE_REFERENCE, RAGService
from tests.conftest import FakeEmbeddings, unit_vector

pytestmark = pytest.mark.anyio


def _chunk(
    gateway,
    chunk_id: str,
    *,
    embedding: list[float],
    source: str = "Arogya Brain note",
    title: str = "Knowledge note",
    content: str = "Reference text for a medicine safety note.",
) -> None:
    gateway.add(
        "knowledge_chunks",
        chunk_id=chunk_id,
        title=title,
        category="drug_interaction",
        source=source,
        content=content,
        embedding=embedding,
    )


async def test_rag_returns_cited_top_k_results_above_threshold(fake_gateway):
    _chunk(
        fake_gateway,
        "nsaid-ckd-elder-001",
        embedding=unit_vector(0),
        title="NSAIDs in CKD",
        content="NSAIDs can reduce kidney blood flow in older adults with CKD.",
    )
    _chunk(
        fake_gateway,
        "nsaid-bp-001",
        embedding=[0.8, 0.6] + [0.0] * 382,
        title="NSAIDs and blood pressure",
    )
    _chunk(
        fake_gateway,
        "boundary-001",
        embedding=[0.75, math.sqrt(1 - 0.75**2)] + [0.0] * 382,
        title="Boundary note",
    )
    _chunk(
        fake_gateway,
        "low-001",
        embedding=[0.5, math.sqrt(0.75)] + [0.0] * 382,
        title="Low similarity note",
    )
    embeddings = FakeEmbeddings()
    rag = RAGService(fake_gateway, embeddings, top_k=5, similarity_threshold=0.75)

    result = await rag.search("NSAIDs chronic kidney disease older adults")

    assert result.found is True
    assert result.message is None
    assert [item.chunk_id for item in result.citations] == [
        "nsaid-ckd-elder-001",
        "nsaid-bp-001",
        "boundary-001",
    ]
    first = result.citations[0]
    assert first.chunk_id == "nsaid-ckd-elder-001"
    assert first.source == "Arogya Brain note"
    assert first.title == "NSAIDs in CKD"
    assert "kidney blood flow" in first.snippet
    assert "Low similarity note" not in {item.title for item in result.citations}

    function, params = fake_gateway.rpc_calls[-1]
    assert function == "match_knowledge"
    assert params["p_match_count"] == 5
    assert params["p_query_embedding"].startswith("[")
    assert embeddings.query_calls == ["NSAIDs chronic kidney disease older adults"]


async def test_rag_caps_results_at_top_k_and_requests_top_k_from_sql(fake_gateway):
    for index in range(4):
        _chunk(fake_gateway, f"chunk-{index}", embedding=unit_vector(0))
    rag = RAGService(fake_gateway, FakeEmbeddings(), top_k=2, similarity_threshold=0.75)

    result = await rag.search("query")

    assert len(result.citations) == 2
    assert fake_gateway.rpc_calls[-1][1]["p_match_count"] == 2


async def test_rag_returns_no_reliable_reference_for_low_similarity(fake_gateway):
    _chunk(fake_gateway, "other-topic-001", embedding=unit_vector(1))
    rag = RAGService(fake_gateway, FakeEmbeddings(), top_k=5, similarity_threshold=0.75)

    result = await rag.search("completely unrelated question")

    assert result.found is False
    assert result.citations == ()
    assert result.message == NO_RELIABLE_REFERENCE
    assert await rag.retrieve("completely unrelated question") == []


async def test_rag_blank_query_and_snippet_truncation(fake_gateway):
    embeddings = FakeEmbeddings()
    rag = RAGService(fake_gateway, embeddings, top_k=5, similarity_threshold=0.75)
    blank = await rag.search("   ")
    assert blank.message == NO_RELIABLE_REFERENCE
    assert embeddings.query_calls == []
    assert fake_gateway.rpc_calls == []

    long_text = "word " * 200
    _chunk(fake_gateway, "long-001", embedding=unit_vector(0), content=long_text)
    result = await rag.search("long note")
    assert len(result.citations[0].snippet) <= 300
    assert result.citations[0].snippet.endswith("...")
