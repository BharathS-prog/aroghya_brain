"""Knowledge base ingestion tests: notes, chunking, idempotency, REST shape."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest

from scripts import ingest_kb as kb
from tests.conftest import FakeEmbeddings, unit_vector

pytestmark = pytest.mark.anyio

KB_DIR = Path(__file__).resolve().parents[1] / "data" / "kb"


class FakeKnowledgeStore:
    def __init__(self) -> None:
        self.rows: dict[str, dict[str, Any]] = {}
        self.upsert_calls: list[int] = []
        self.delete_calls: list[list[str]] = []

    async def upsert_chunks(self, rows: list[dict[str, Any]]) -> int:
        self.upsert_calls.append(len(rows))
        for row in rows:
            self.rows[row["chunk_id"]] = dict(row)
        return len(rows)

    async def delete_missing(self, keep_ids) -> int:
        keep = set(keep_ids)
        self.delete_calls.append(list(keep_ids))
        removed = [chunk_id for chunk_id in self.rows if chunk_id not in keep]
        for chunk_id in removed:
            self.rows.pop(chunk_id, None)
        return len(removed)


def _write_note(directory: Path, filename: str, title: str, source: str, body: str) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / filename).write_text(
        f"---\ntitle: {title}\ncategory: drug_interaction\nsource: {source}\n---\n{body}\n",
        encoding="utf-8",
    )


def test_front_matter_and_missing_fields():
    fields, body = kb.parse_front_matter(
        "---\ntitle: Metformin and contrast\ncategory: drug_interaction\n"
        "source: Arogya note\n---\nBody text here.\n"
    )
    assert fields["title"] == "Metformin and contrast"
    assert fields["category"] == "drug_interaction"
    assert body == "Body text here."

    with pytest.raises(ValueError):
        kb.parse_front_matter("No front matter")
    with pytest.raises(ValueError):
        kb.parse_front_matter("---\ntitle: Missing close\nBody")


def test_chunking_about_500_tokens_with_50_overlap():
    words = [f"word{i}" for i in range(1200)]
    chunks = kb.chunk_text_tokens(" ".join(words), chunk_tokens=500, overlap_tokens=50)

    assert [count for _, count in chunks] == [500, 500, 300]
    first_words = chunks[0][0].split()
    second_words = chunks[1][0].split()
    assert first_words[-50:] == second_words[:50]
    assert first_words[-50:] == chunks[1][0].split()[:50]
    third_words = chunks[2][0].split()
    assert second_words[-50:] == third_words[:50]
    assert chunks[-1][0].split()[-1] == "word1199"

    with pytest.raises(ValueError):
        kb.chunk_text_tokens("text", chunk_tokens=50, overlap_tokens=50)
    with pytest.raises(ValueError):
        kb.chunk_text_tokens("text", chunk_tokens=0, overlap_tokens=0)


def test_kb_notes_cover_required_topics_and_have_front_matter():
    notes = kb.load_notes(KB_DIR)

    assert len(notes) >= 9
    assert {
        "drug_interaction",
        "elder_caution",
        "lab_reference",
        "nutrition",
        "generic_medicine",
    } <= {note.category for note in notes}
    for note in notes:
        assert note.title and note.source and note.body
    combined = " ".join(f"{note.title} {note.body}" for note in notes).lower()
    for keyword in (
        "metformin",
        "contrast",
        "alcohol",
        "amlodipine",
        "grapefruit",
        "levothyroxine",
        "calcium",
        "iron",
        "nsaid",
        "ckd",
        "hba1c",
        "tsh",
        "millet",
        "jan aushadhi",
    ):
        assert keyword in combined, keyword

    chunks = kb.build_chunks(notes)
    ids = [chunk.chunk_id for chunk in chunks]
    assert len(ids) == len(set(ids))
    assert all(chunk.chunk_id.endswith("-001") for chunk in chunks)  # notes are short
    assert kb.build_chunks(notes) == chunks


async def test_ingestion_is_idempotent():
    store = FakeKnowledgeStore()
    embeddings = FakeEmbeddings()

    first = await kb.ingest_kb(KB_DIR, embeddings, store)
    rows_after_first = {key: dict(value) for key, value in store.rows.items()}
    second = await kb.ingest_kb(KB_DIR, embeddings, store)

    assert first.chunks == second.chunks > 0
    assert first.notes == second.notes == len(kb.load_notes(KB_DIR))
    assert first.upserted == second.upserted == first.chunks
    assert second.pruned == 0
    assert set(store.rows) == set(rows_after_first)
    assert len(store.rows) == len(rows_after_first)
    assert store.upsert_calls == [first.chunks, first.chunks]
    for row in store.rows.values():
        assert row["embedding"].startswith("[")
        assert row["content"]
        assert row["source"]


async def test_ingestion_prunes_chunks_removed_from_kb(tmp_path):
    directory = tmp_path / "kb"
    _write_note(directory, "first.md", "First note", "Source one", "First note body.")
    _write_note(directory, "second.md", "Second note", "Source two", "Second note body.")
    store = FakeKnowledgeStore()
    embeddings = FakeEmbeddings()

    first = await kb.ingest_kb(directory, embeddings, store)
    assert first.chunks == 2
    assert set(store.rows) == {"first-001", "second-001"}

    (directory / "second.md").unlink()
    second = await kb.ingest_kb(directory, embeddings, store)

    assert second.chunks == 1
    assert second.pruned == 1
    assert set(store.rows) == {"first-001"}


async def test_knowledge_store_upsert_and_delete_request_shape():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "POST":
            return httpx.Response(201, json=[{"chunk_id": "c1"}, {"chunk_id": "c2"}])
        return httpx.Response(200, json=[{"chunk_id": "old"}])

    store = kb.KnowledgeStore(
        "https://test.supabase.co",
        "service-role-test-key",
        transport=httpx.MockTransport(handler),
    )
    async with store:
        upserted = await store.upsert_chunks([{"chunk_id": "c1"}, {"chunk_id": "c2"}])
        pruned = await store.delete_missing(["c1", "c2"])

    assert upserted == 2
    assert pruned == 1
    post, delete = requests
    assert post.method == "POST"
    assert post.url.path == "/rest/v1/knowledge_chunks"
    assert post.url.params["on_conflict"] == "chunk_id"
    assert post.headers["prefer"] == "resolution=merge-duplicates,return=representation"
    assert post.headers["apikey"] == "service-role-test-key"
    assert delete.method == "DELETE"
    assert delete.url.path == "/rest/v1/knowledge_chunks"
    assert delete.url.params["chunk_id"] == "not.in.(c1,c2)"


async def test_run_requires_real_supabase_service_configuration(tmp_path):
    from tests.conftest import make_settings

    settings = make_settings(supabase_service_role_key="")
    directory = tmp_path / "kb"
    _write_note(directory, "first.md", "First", "Source", "Body.")
    with pytest.raises(kb.KnowledgeStoreError):
        await kb.run(directory, settings=settings, embeddings=FakeEmbeddings())


def test_pack_embedding_used_for_rows():
    vector = unit_vector(0)
    assert kb.pack_embedding(vector).startswith("[1.00000000,0.00000000")
