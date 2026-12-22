"""Chunk, embed and upsert the Markdown knowledge base into Supabase.

Run from ``apps/api``::

    python scripts/ingest_kb.py

The script needs ``SUPABASE_URL`` and ``SUPABASE_SERVICE_ROLE_KEY`` (the service
role key is server-side only). Re-running is safe: chunk IDs are deterministic
and rows are upserted on ``chunk_id``. Chunks removed from a note are pruned.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import httpx

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import Settings, get_settings  # noqa: E402
from app.services.embeddings import LocalEmbeddings, pack_embedding  # noqa: E402

DEFAULT_KB_DIR = PROJECT_ROOT / "data" / "kb"
REQUIRED_FIELDS = ("title", "category", "source")
_TABLE_PATH = "/rest/v1/knowledge_chunks"


class KnowledgeStoreProtocol(Protocol):
    async def upsert_chunks(self, rows: list[dict[str, Any]]) -> int: ...

    async def delete_missing(self, keep_ids: Sequence[str]) -> int: ...


@dataclass(frozen=True)
class KBNote:
    path: Path
    title: str
    category: str
    source: str
    body: str
    reviewed_by: str = ""
    reviewed_at: str = ""


@dataclass(frozen=True)
class KBChunk:
    chunk_id: str
    title: str
    category: str
    source: str
    content: str
    token_count: int
    chunk_index: int
    file: str
    reviewed_by: str = ""
    reviewed_at: str = ""


@dataclass(frozen=True)
class IngestReport:
    notes: int
    chunks: int
    upserted: int
    pruned: int
    sources: int


class KnowledgeStoreError(RuntimeError):
    """Raised when the knowledge_chunks REST call fails."""


def parse_front_matter(text: str) -> tuple[dict[str, str], str]:
    """Parse a simple ``---`` key: value header and return (fields, body)."""
    normalized = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    if not normalized.startswith("---\n"):
        raise ValueError("Note needs front-matter that starts with '---' on the first line.")
    end = normalized.find("\n---\n", 4)
    if end == -1:
        raise ValueError("Note front-matter is missing its closing '---' line.")
    header = normalized[4:end]
    body = normalized[end + 5 :].strip()
    fields: dict[str, str] = {}
    for line in header.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if ":" not in line:
            raise ValueError(f"Bad front-matter line: {line!r}")
        key, value = line.split(":", 1)
        fields[key.strip().lower()] = value.strip().strip('"').strip("'")
    return fields, body


def chunk_text_tokens(
    text: str,
    chunk_tokens: int = 500,
    overlap_tokens: int = 50,
) -> list[tuple[str, int]]:
    """Split text into overlapping chunks of about ``chunk_tokens`` words.

    Tokens are approximated by whitespace-separated words. Short notes fit in
    one chunk. Each chunk overlaps the next by about ``overlap_tokens``.
    """
    if chunk_tokens <= 0:
        raise ValueError("chunk_tokens must be positive.")
    if overlap_tokens < 0 or overlap_tokens >= chunk_tokens:
        raise ValueError("overlap_tokens must be >= 0 and smaller than chunk_tokens.")
    words = text.split()
    if not words:
        return []
    step = chunk_tokens - overlap_tokens
    chunks: list[tuple[str, int]] = []
    start = 0
    while start < len(words):
        end = min(len(words), start + chunk_tokens)
        chunks.append((" ".join(words[start:end]), end - start))
        if end == len(words):
            break
        start += step
    return chunks


def load_notes(kb_dir: Path | None = None) -> list[KBNote]:
    directory = Path(kb_dir or DEFAULT_KB_DIR)
    if not directory.is_dir():
        raise ValueError(f"Knowledge base folder not found: {directory}")
    notes: list[KBNote] = []
    for path in sorted(directory.glob("*.md")):
        fields, body = parse_front_matter(path.read_text(encoding="utf-8"))
        missing = [name for name in REQUIRED_FIELDS if not fields.get(name)]
        if missing:
            raise ValueError(f"{path.name}: front-matter missing {', '.join(missing)}.")
        if not body:
            raise ValueError(f"{path.name}: note body is empty.")
        notes.append(
            KBNote(
                path=path,
                title=fields["title"],
                category=fields["category"],
                source=fields["source"],
                body=body,
                reviewed_by=fields.get("reviewed_by", ""),
                reviewed_at=fields.get("reviewed_at", ""),
            )
        )
    if not notes:
        raise ValueError(f"Knowledge base folder has no .md notes: {directory}")
    return notes


def build_chunks(
    notes: list[KBNote],
    *,
    chunk_tokens: int = 500,
    overlap_tokens: int = 50,
) -> list[KBChunk]:
    chunks: list[KBChunk] = []
    for note in notes:
        slug = re.sub(r"[^a-z0-9]+", "_", note.path.stem.lower()).strip("_") or "note"
        pieces = chunk_text_tokens(note.body, chunk_tokens, overlap_tokens)
        for position, (content, count) in enumerate(pieces, start=1):
            chunks.append(
                KBChunk(
                    chunk_id=f"{slug}-{position:03d}",
                    title=note.title,
                    category=note.category,
                    source=note.source,
                    content=content,
                    token_count=count,
                    chunk_index=position - 1,
                    file=note.path.name,
                    reviewed_by=note.reviewed_by,
                    reviewed_at=note.reviewed_at,
                )
            )
    return chunks


async def ingest_chunks(
    chunks: Sequence[KBChunk],
    embeddings: Any,
    store: KnowledgeStoreProtocol,
) -> IngestReport:
    """Embed and upsert chunks, then prune chunks removed from a source note."""
    if not chunks:
        return IngestReport(notes=0, chunks=0, upserted=0, pruned=0, sources=0)
    vectors = await embeddings.embed_passages([chunk.content for chunk in chunks])
    if len(vectors) != len(chunks):
        raise ValueError("Embedding count does not match chunk count.")
    rows: list[dict[str, Any]] = []
    for chunk, vector in zip(chunks, vectors, strict=True):
        rows.append(
            {
                "chunk_id": chunk.chunk_id,
                "title": chunk.title,
                "category": chunk.category,
                "source": chunk.source,
                "content": chunk.content,
                "token_count": chunk.token_count,
                "chunk_index": chunk.chunk_index,
                "embedding": pack_embedding(vector),
                "reviewed_by": chunk.reviewed_by or None,
                "reviewed_at": chunk.reviewed_at or None,
                "metadata": {
                    "file": chunk.file,
                    "chunk_index": chunk.chunk_index,
                    "reviewed_by": chunk.reviewed_by,
                    "reviewed_at": chunk.reviewed_at,
                },
            }
        )
    upserted = await store.upsert_chunks(rows)
    keep_ids = [chunk.chunk_id for chunk in chunks]
    pruned = await store.delete_missing(keep_ids)
    return IngestReport(
        notes=len({chunk.file for chunk in chunks}),
        chunks=len(chunks),
        upserted=upserted,
        pruned=pruned,
        sources=len({chunk.source for chunk in chunks}),
    )


async def ingest_kb(
    kb_dir: Path | None = None,
    embeddings: Any = None,
    store: KnowledgeStoreProtocol | None = None,
    *,
    chunk_tokens: int = 500,
    overlap_tokens: int = 50,
) -> IngestReport:
    if embeddings is None or store is None:
        raise ValueError("embeddings and store are required.")
    notes = load_notes(kb_dir)
    chunks = build_chunks(notes, chunk_tokens=chunk_tokens, overlap_tokens=overlap_tokens)
    return await ingest_chunks(chunks, embeddings, store)


def _pg_value(value: str) -> str:
    text = str(value)
    if any(char in text for char in ',()" \\'):
        escaped = text.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return text


class KnowledgeStore:
    """Minimal service-role PostgREST client for the ingestion script."""

    def __init__(
        self,
        supabase_url: str,
        service_role_key: str,
        *,
        timeout: float = 20.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        url = (supabase_url or "").strip()
        key = (service_role_key or "").strip()
        if not url or not key:
            raise ValueError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required.")
        self._client = httpx.AsyncClient(
            base_url=url.rstrip("/"),
            timeout=timeout,
            transport=transport,
            headers={
                "apikey": key,
                "Authorization": f"Bearer {key}",
                "Accept": "application/json",
            },
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> KnowledgeStore:
        return self

    async def __aexit__(self, *exc_info: Any) -> None:
        await self.close()

    async def _request(self, method: str, **kwargs: Any) -> httpx.Response:
        try:
            response = await self._client.request(method, _TABLE_PATH, **kwargs)
        except httpx.HTTPError as exc:
            raise KnowledgeStoreError(f"Supabase request failed: {exc}") from exc
        if response.status_code >= 400:
            raise KnowledgeStoreError(
                f"Supabase {method} {_TABLE_PATH} returned "
                f"{response.status_code}: {response.text[:300]}"
            )
        return response

    async def upsert_chunks(self, rows: list[dict[str, Any]]) -> int:
        if not rows:
            return 0
        response = await self._request(
            "POST",
            params={"on_conflict": "chunk_id"},
            json=rows,
            headers={
                "Content-Type": "application/json",
                "Prefer": "resolution=merge-duplicates,return=representation",
            },
        )
        try:
            data = response.json() if response.content else []
        except ValueError:
            data = []
        return len(data) if isinstance(data, list) else len(rows)

    async def delete_missing(self, keep_ids: Sequence[str]) -> int:
        if not keep_ids:
            return 0
        joined = ",".join(_pg_value(chunk_id) for chunk_id in keep_ids)
        response = await self._request(
            "DELETE",
            params={"chunk_id": f"not.in.({joined})"},
            headers={"Prefer": "return=representation"},
        )
        try:
            data = response.json() if response.content else []
        except ValueError:
            data = []
        return len(data) if isinstance(data, list) else 0


async def run(
    kb_dir: Path | None = None,
    *,
    settings: Settings | None = None,
    embeddings: Any = None,
    store: KnowledgeStoreProtocol | None = None,
    chunk_tokens: int | None = None,
    overlap_tokens: int | None = None,
) -> IngestReport:
    resolved = settings or get_settings()
    tokens = chunk_tokens if chunk_tokens is not None else resolved.kb_chunk_tokens
    overlap = overlap_tokens if overlap_tokens is not None else resolved.kb_chunk_overlap_tokens
    owns_store = store is None
    if embeddings is None:
        embeddings = LocalEmbeddings(resolved)
    if store is None:
        if not resolved.supabase_service_configured:
            raise KnowledgeStoreError(
                "SUPABASE_URL, SUPABASE_ANON_KEY and SUPABASE_SERVICE_ROLE_KEY "
                "must be set to real values in .env or the environment."
            )
        store = KnowledgeStore(
            resolved.supabase_url,
            resolved.supabase_service_role_key,
            timeout=resolved.supabase_timeout_seconds,
        )
    try:
        return await ingest_kb(
            kb_dir or DEFAULT_KB_DIR,
            embeddings,
            store,
            chunk_tokens=tokens,
            overlap_tokens=overlap,
        )
    finally:
        if owns_store and hasattr(store, "close"):
            await store.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Ingest data/kb notes into knowledge_chunks.")
    parser.add_argument("--kb-dir", type=Path, default=DEFAULT_KB_DIR)
    parser.add_argument("--chunk-tokens", type=int, default=None)
    parser.add_argument("--overlap-tokens", type=int, default=None)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        report = asyncio.run(
            run(
                args.kb_dir,
                chunk_tokens=args.chunk_tokens,
                overlap_tokens=args.overlap_tokens,
            )
        )
    except Exception as exc:  # noqa: BLE001 - CLI reports a clear error and exits 1
        print(f"Knowledge base ingestion failed: {exc}", file=sys.stderr)
        return 1
    print(
        json.dumps(
            {
                "status": "ok",
                "notes": report.notes,
                "chunks": report.chunks,
                "upserted": report.upserted,
                "pruned": report.pruned,
                "sources": report.sources,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
