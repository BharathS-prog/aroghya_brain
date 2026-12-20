"""Local e5 embeddings tests: model loading, e5 prefixes, dimension checks."""

from __future__ import annotations

import pytest

from app.services.embeddings import (
    EMBEDDING_DIMENSIONS,
    MODEL_NAME,
    EmbeddingsUnavailableError,
    LocalEmbeddings,
    pack_embedding,
)
from tests.conftest import make_settings, unit_vector

pytestmark = pytest.mark.anyio


class FakeModel:
    def __init__(self, dimension: int = EMBEDDING_DIMENSIONS) -> None:
        self.calls: list[list[str]] = []
        self.dimension = dimension

    def encode(
        self,
        texts,
        normalize_embeddings: bool = True,
        convert_to_numpy: bool = True,
        show_progress_bar: bool = False,
    ):
        self.calls.append(list(texts))
        return [unit_vector(0, self.dimension) for _ in texts]


async def test_local_embeddings_loads_e5_model_and_adds_prefixes():
    model = FakeModel()
    loaded: dict[str, str] = {}

    def loader(name: str, device: str):
        loaded["name"] = name
        loaded["device"] = device
        return model

    embeddings = LocalEmbeddings(make_settings(), model_loader=loader)
    passages = await embeddings.embed_passages(["Metformin note", "  Second note  "])
    query = await embeddings.embed_query("  metformin contrast  ")

    assert loaded == {"name": MODEL_NAME, "device": "cpu"}
    assert model.calls[0] == ["passage: Metformin note", "passage: Second note"]
    assert model.calls[1] == ["query: metformin contrast"]
    assert len(passages) == 2
    assert len(passages[0]) == EMBEDDING_DIMENSIONS
    assert len(query) == EMBEDDING_DIMENSIONS
    # The model is loaded once and reused.
    await embeddings.embed_query("another query")
    assert len(model.calls) == 3


async def test_local_embeddings_empty_passages_do_not_load_model():
    calls: list[str] = []

    def loader(name: str, device: str):
        calls.append(name)
        return FakeModel()

    embeddings = LocalEmbeddings(make_settings(), model_loader=loader)
    assert await embeddings.embed_passages([]) == []
    assert calls == []


async def test_local_embeddings_rejects_wrong_dimensions():
    embeddings = LocalEmbeddings(
        make_settings(),
        model_loader=lambda name, device: FakeModel(dimension=3),
    )
    with pytest.raises(EmbeddingsUnavailableError, match="dimensions"):
        await embeddings.embed_query("metformin")


def test_pack_embedding_formats_pgvector_literal_and_rejects_bad_values():
    assert pack_embedding([0.5, -0.25, 0]) == "[0.50000000,-0.25000000,0.00000000]"
    with pytest.raises(ValueError):
        pack_embedding([])
    with pytest.raises(ValueError):
        pack_embedding([float("nan")])
    with pytest.raises(ValueError):
        pack_embedding(["not-a-number"])  # type: ignore[list-item]
