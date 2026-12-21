"""Calibrate the RAG similarity threshold with real sample queries.

Run from ``apps/api``::

    python scripts/calibrate_rag_threshold.py

It embeds the Markdown knowledge base and a fixed set of real sample queries
with the local e5 model (the same model the API uses), computes the top-1
cosine similarity for each query and prints a JSON report with a suggested
threshold. No Supabase connection is needed.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import Settings, get_settings  # noqa: E402
from app.services.embeddings import LocalEmbeddings  # noqa: E402
from scripts.ingest_kb import DEFAULT_KB_DIR, KBChunk, build_chunks, load_notes  # noqa: E402

# Real sample queries: 20 queries that the knowledge base should answer and
# 8 queries that it should not answer (unrelated or not covered by the notes).
SAMPLE_QUERIES: tuple[tuple[str, str], ...] = (
    ("Is it safe to take metformin before a CT scan with contrast dye?", "relevant"),
    ("Can I drink alcohol while taking metformin?", "relevant"),
    ("Is grapefruit juice okay with amlodipine?", "relevant"),
    ("Can I take levothyroxine with calcium tablets?", "relevant"),
    ("Does iron reduce levothyroxine absorption?", "relevant"),
    ("Is ibuprofen safe for my grandmother with kidney disease?", "relevant"),
    ("Do NSAIDs raise blood pressure?", "relevant"),
    ("Which painkillers are safer in older adults with CKD?", "relevant"),
    ("What does a high HbA1c mean?", "relevant"),
    ("What is a normal TSH range for older adults?", "relevant"),
    ("Are millets good for blood sugar?", "relevant"),
    ("How can I eat healthy on a budget in India?", "relevant"),
    ("Where can I buy cheap generic medicines in India?", "relevant"),
    ("What is Jan Aushadhi?", "relevant"),
    ("My father takes ibuprofen and amlodipine. Is that a problem?", "relevant"),
    ("Does calcium interact with thyroid medicine?", "relevant"),
    ("Should older adults take lower medicine doses?", "relevant"),
    ("What does TSH 8.6 mean?", "relevant"),
    ("How long should I wait between levothyroxine and calcium?", "relevant"),
    ("Is paracetamol better for kidney disease pain?", "relevant"),
    ("Who won the cricket match yesterday?", "irrelevant"),
    ("What is the capital of France?", "irrelevant"),
    ("How do I fix a flat tyre on my bike?", "irrelevant"),
    ("How do I write a Python function to reverse a string?", "irrelevant"),
    ("What is the weather in Chennai tomorrow?", "irrelevant"),
    ("How do I file my income tax return?", "irrelevant"),
    ("What is the treatment for asthma?", "out_of_scope"),
    ("Can I take vitamin C tablets for a common cold?", "out_of_scope"),
)


@dataclass(frozen=True)
class QueryScore:
    query: str
    kind: str
    top_similarity: float
    top_chunk_id: str
    top_title: str


def build_sample_queries() -> list[tuple[str, str]]:
    """Return the calibration query list as (query, kind) pairs."""
    return list(SAMPLE_QUERIES)


def cosine_similarity(first: Sequence[float], second: Sequence[float]) -> float:
    if not first or len(first) != len(second):
        return 0.0
    dot = sum(a * b for a, b in zip(first, second, strict=True))
    first_norm = math.sqrt(sum(a * a for a in first))
    second_norm = math.sqrt(sum(b * b for b in second))
    if first_norm == 0.0 or second_norm == 0.0:
        return 0.0
    return dot / (first_norm * second_norm)


def score_queries(
    chunks: Sequence[KBChunk],
    chunk_vectors: Sequence[Sequence[float]],
    queries: Sequence[tuple[str, str]],
    query_vectors: Sequence[Sequence[float]],
) -> list[QueryScore]:
    scores: list[QueryScore] = []
    for (query, kind), vector in zip(queries, query_vectors, strict=True):
        best_index = 0
        best_score = -1.0
        for index, chunk_vector in enumerate(chunk_vectors):
            similarity = cosine_similarity(vector, chunk_vector)
            if similarity > best_score:
                best_score = similarity
                best_index = index
        chunk = chunks[best_index] if chunks else None
        scores.append(
            QueryScore(
                query=query,
                kind=kind,
                top_similarity=round(best_score, 4),
                top_chunk_id=chunk.chunk_id if chunk is not None else "",
                top_title=chunk.title if chunk is not None else "",
            )
        )
    return scores


def evaluate_thresholds(scores: Sequence[QueryScore]) -> list[dict[str, Any]]:
    """Sweep candidate thresholds from 0.50 to 0.95 in 0.01 steps."""
    if not scores:
        return []
    results: list[dict[str, Any]] = []
    for step in range(50, 96):
        threshold = round(step / 100, 2)
        relevant_scores = [item.top_similarity for item in scores if item.kind == "relevant"]
        other_scores = [item.top_similarity for item in scores if item.kind != "relevant"]
        tp = sum(1 for value in relevant_scores if value >= threshold)
        fn = sum(1 for value in relevant_scores if value < threshold)
        fp = sum(1 for value in other_scores if value >= threshold)
        tn = sum(1 for value in other_scores if value < threshold)
        precision = tp / (tp + fp) if (tp + fp) else 0.0
        recall = tp / (tp + fn) if (tp + fn) else 0.0
        accuracy = (tp + tn) / len(scores)
        results.append(
            {
                "threshold": threshold,
                "tp": tp,
                "fp": fp,
                "fn": fn,
                "tn": tn,
                "precision": round(precision, 4),
                "recall": round(recall, 4),
                "accuracy": round(accuracy, 4),
            }
        )
    return results


def suggest_threshold(scores: Sequence[QueryScore]) -> float:
    """Pick the threshold with the best accuracy, then precision, then recall."""
    sweep = evaluate_thresholds(scores)
    if not sweep:
        return 0.80
    best = max(
        sweep,
        key=lambda item: (
            item["accuracy"],
            item["precision"],
            item["recall"],
            -item["threshold"],
        ),
    )
    return float(best["threshold"])


async def run_calibration(
    settings: Settings | None = None,
    *,
    embeddings: Any = None,
    kb_dir: Path | None = None,
    queries: Sequence[tuple[str, str]] | None = None,
) -> dict[str, Any]:
    resolved = settings or get_settings()
    embedder = embeddings or LocalEmbeddings(resolved)
    notes = load_notes(kb_dir or DEFAULT_KB_DIR)
    chunks = build_chunks(
        notes,
        chunk_tokens=resolved.kb_chunk_tokens,
        overlap_tokens=resolved.kb_chunk_overlap_tokens,
    )
    selected_queries = list(queries or SAMPLE_QUERIES)
    chunk_vectors = await embedder.embed_passages([chunk.content for chunk in chunks])
    query_vectors = [await embedder.embed_query(query) for query, _ in selected_queries]
    scores = score_queries(chunks, chunk_vectors, selected_queries, query_vectors)
    relevant = [item.top_similarity for item in scores if item.kind == "relevant"]
    other = [item.top_similarity for item in scores if item.kind != "relevant"]
    sweep = evaluate_thresholds(scores)
    suggested = suggest_threshold(scores)
    best = next((item for item in sweep if item["threshold"] == suggested), None)
    return {
        "model": resolved.kb_embedding_model,
        "notes": len(notes),
        "chunks": len(chunks),
        "query_count": len(scores),
        "relevant_count": len(relevant),
        "other_count": len(other),
        "current_threshold": resolved.rag_similarity_threshold,
        "relevant_min_top1": round(min(relevant), 4) if relevant else None,
        "relevant_max_top1": round(max(relevant), 4) if relevant else None,
        "other_min_top1": round(min(other), 4) if other else None,
        "other_max_top1": round(max(other), 4) if other else None,
        "suggested_threshold": suggested,
        "suggested_metrics": best,
        "threshold_sweep": sweep,
        "queries": [
            {
                "query": item.query,
                "kind": item.kind,
                "top_similarity": item.top_similarity,
                "top_chunk_id": item.top_chunk_id,
                "top_title": item.top_title,
            }
            for item in scores
        ],
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Calibrate the RAG similarity threshold with real sample queries."
    )
    parser.add_argument("--kb-dir", type=Path, default=DEFAULT_KB_DIR)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        report = asyncio.run(run_calibration(kb_dir=args.kb_dir))
    except Exception as exc:  # noqa: BLE001 - CLI reports a clear error and exits 1
        print(f"RAG threshold calibration failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
