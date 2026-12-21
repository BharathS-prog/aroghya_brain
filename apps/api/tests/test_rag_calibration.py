"""RAG threshold calibration tests: sample size, scoring and suggestion."""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts import calibrate_rag_threshold as cal
from scripts.ingest_kb import build_chunks, load_notes
from tests.conftest import FakeEmbeddings

pytestmark = pytest.mark.anyio

KB_DIR = Path(__file__).resolve().parents[1] / "data" / "kb"


def test_sample_query_set_has_at_least_20_real_queries():
    queries = cal.build_sample_queries()
    assert len(queries) >= 20
    assert len({query for query, _ in queries}) == len(queries)
    kinds = {kind for _, kind in queries}
    assert "relevant" in kinds
    assert "irrelevant" in kinds
    relevant = [query for query, kind in queries if kind == "relevant"]
    assert len(relevant) >= 20
    assert all(query.strip().endswith("?") for query, _ in queries)


def test_suggest_threshold_separates_relevant_from_other_queries():
    scores = [
        cal.QueryScore("q1", "relevant", 0.86, "a", "A"),
        cal.QueryScore("q2", "relevant", 0.82, "b", "B"),
        cal.QueryScore("q3", "irrelevant", 0.70, "c", "C"),
        cal.QueryScore("q4", "out_of_scope", 0.74, "d", "D"),
    ]
    suggestions = cal.suggest_threshold(scores)
    assert suggestions == 0.75
    assert 0.74 < suggestions < 0.82

    sweep = cal.evaluate_thresholds(scores)
    assert len(sweep) == 46
    assert sweep[0]["threshold"] == 0.5
    assert sweep[-1]["threshold"] == 0.95


def test_score_queries_picks_best_chunk():
    notes = load_notes(KB_DIR)
    chunks = build_chunks(notes)
    chunk_vectors = [[0.0] * 384 for _ in chunks]
    chunk_vectors[1][0] = 1.0
    queries = [("test query", "relevant")]
    query_vectors = [[1.0] + [0.0] * 383]

    scores = cal.score_queries(chunks, chunk_vectors, queries, query_vectors)

    assert len(scores) == 1
    assert scores[0].top_similarity == 1.0
    assert scores[0].top_chunk_id == chunks[1].chunk_id
    assert scores[0].kind == "relevant"


async def test_run_calibration_report_shape_with_fake_embeddings():
    report = await cal.run_calibration(
        embeddings=FakeEmbeddings(),
        kb_dir=KB_DIR,
    )

    assert report["notes"] >= 9
    assert report["chunks"] >= 10
    assert report["query_count"] == len(cal.SAMPLE_QUERIES) >= 20
    assert report["relevant_count"] >= 20
    assert report["other_count"] >= 6
    assert report["current_threshold"] == 0.84
    assert 0.05 <= report["suggested_threshold"] <= 0.95
    assert len(report["queries"]) == report["query_count"]
    assert all("top_similarity" in item for item in report["queries"])
    assert report["suggested_metrics"] is not None
    assert len(report["threshold_sweep"]) == 46
