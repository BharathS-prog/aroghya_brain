"""Small text helpers shared by OCR, parsing, chunking and summaries."""

from __future__ import annotations

import re


def clean_text(raw: str) -> str:
    """Normalise line endings and spacing while keeping the line structure."""
    text = raw.replace("\r\n", "\n").replace("\r", "\n").replace("\x0c", "\n")
    text = text.replace("\t", "    ")
    lines = [line.rstrip() for line in text.split("\n")]

    out: list[str] = []
    blank_run = 0
    for line in lines:
        if line.strip() == "":
            blank_run += 1
            if blank_run > 2:
                continue
        else:
            blank_run = 0
        out.append(line)
    return "\n".join(out).strip()


def collapse_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def chunk_text(text: str, max_chars: int = 900, overlap: int = 120) -> list[str]:
    """Split text into overlapping chunks on paragraph or sentence edges."""
    cleaned = clean_text(text)
    if not cleaned:
        return []
    max_chars = max(200, max_chars)
    overlap = max(0, min(overlap, max_chars // 2))
    if len(cleaned) <= max_chars:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    length = len(cleaned)
    while start < length:
        end = min(start + max_chars, length)
        if end < length:
            window = cleaned[start:end]
            cut = max(
                window.rfind("\n\n"),
                window.rfind("\n"),
                window.rfind(". "),
                window.rfind("; "),
            )
            if cut > max_chars // 2:
                end = start + cut + 1
        piece = cleaned[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= length:
            break
        start = max(end - overlap, start + 1)
    return chunks
