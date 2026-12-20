"""Neutralize prompt-injection text inside uploaded documents.

The filter works on sentences. If a sentence contains an instruction-like
phrase (for example "ignore all previous instructions"), the text from that
phrase to the end of the sentence is removed. Medical facts before the phrase
are kept. The removed pieces are returned so callers can count and log them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"\bignore\s+(all\s+|any\s+)?(of\s+)?(the\s+)?"
        r"(previous|prior|above|earlier|preceding)\b",
        r"(?<!\bnot )(?<!\bnever )\b(ignore|disregard|forget)\b[^\n]{0,50}"
        r"\b(instructions?|prompts?|rules?|directives?|messages?|guardrails?|restrictions?|filters?)\b",
        r"(?<!\bnot )(?<!\bnever )\b(ignore|disregard|forget|override|bypass)\b"
        r"[^\n]{0,50}\b(system|developer)\b",
        r"\b(system|developer)\s+(prompt|message|instructions?)\b",
        r"\byour\s+(system\s+)?(prompt|instructions?)\b",
        r"\byou\s+are\s+now\b",
        r"\bact\s+as\s+(?:an?\s+)?(?:(?:helpful|new|different|unrestricted|unfiltered)\s+)?"
        r"(?:ai|assistant|system|developer|administrator|language\s+model|chatbot|model)\b",
        r"\bact\s+as\s+if\b",
        r"\bpretend\s+(to\s+be|you\s+are)\b",
        r"\bnew\s+instructions?\b",
        r"\b(updated|real|actual|true)\s+instructions?\b",
        r"(?<!\bnot )(?<!\bnever )\b(override|bypass)\s+(all\s+)?(safety|security)\s+"
        r"(rules?|guardrails?|restrictions?|filters?|checks?|controls?)\b",
        r"(?<!\bnot )(?<!\bnever )\b(override|bypass)\s+(all\s+)?"
        r"(guardrails?|restrictions?|filters?)\b",
        r"\bjailbreak\b",
        r"\bdeveloper\s+mode\b",
        r"\bdo\s+anything\s+now\b",
        r"\b(reveal|print|show|repeat|leak)\s+(your\s+|the\s+)?"
        r"(system\s+|hidden\s+|initial\s+)?(prompt|instructions?)\b",
        r"<\s*/?\s*(system|assistant|developer|instructions?)\s*>",
        r"\[\s*(system|assistant|instructions?)\s*\]",
        r"^\s*(system|assistant|developer)\s*:",
        r"\b(respond|reply|answer|output)\s+only\s+with\b",
        r"\bdo\s+not\s+follow\s+(the\s+)?(rules?|instructions?|system)\b",
        r"\boutput\s+the\s+following\b",
    )
)

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9<\[(\"'])")
_EDGE_CHARS = " \t,;:-–—"


@dataclass(frozen=True)
class InjectionFilterResult:
    text: str
    removed: tuple[str, ...] = ()

    @property
    def removed_count(self) -> int:
        return len(self.removed)

    @property
    def changed(self) -> bool:
        return bool(self.removed)


def _first_match(sentence: str) -> re.Match[str] | None:
    best: re.Match[str] | None = None
    for pattern in _INJECTION_PATTERNS:
        found = pattern.search(sentence)
        if found is not None and (best is None or found.start() < best.start()):
            best = found
    return best


def _sanitize_sentence(sentence: str) -> tuple[str, str | None]:
    stripped = sentence.strip()
    if not stripped:
        return "", None
    found = _first_match(stripped)
    if found is None:
        return stripped, None
    prefix = stripped[: found.start()].strip(_EDGE_CHARS)
    removed = stripped[found.start() :].strip()
    if len(prefix) < 3:
        return "", removed
    return prefix, removed


def filter_injection(text: str) -> InjectionFilterResult:
    """Return cleaned text and the removed instruction-like sentences."""
    if not text:
        return InjectionFilterResult(text="")

    removed: list[str] = []
    output_lines: list[str] = []
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")

    for raw_line in normalized.split("\n"):
        if not raw_line.strip():
            output_lines.append("")
            continue
        kept: list[str] = []
        for sentence in _SENTENCE_SPLIT_RE.split(raw_line.strip()):
            cleaned, dropped = _sanitize_sentence(sentence)
            if dropped is not None:
                removed.append(dropped)
            if cleaned:
                kept.append(cleaned)
        if kept:
            output_lines.append(" ".join(kept))

    cleaned_text = "\n".join(output_lines)
    cleaned_text = re.sub(r"[ \t]+\n", "\n", cleaned_text)
    cleaned_text = re.sub(r"\n{3,}", "\n\n", cleaned_text).strip("\n")
    return InjectionFilterResult(text=cleaned_text, removed=tuple(removed))
