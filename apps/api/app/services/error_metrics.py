"""Small in-memory error counter for the admin metrics page.

Only a normalized endpoint pattern and status code are kept. No request body,
query string, token or health content is stored.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

_UUID_RE = re.compile(
    r"/[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)
_EMERGENCY_RE = re.compile(r"(/public/emergency/)[^/]+")
_SHORT_RE = re.compile(r"(/public/s/)[^/]+")


def normalize_endpoint(path: str) -> str:
    clean = (path or "").split("?", 1)[0]
    clean = _EMERGENCY_RE.sub(r"\1[redacted]", clean)
    clean = _SHORT_RE.sub(r"\1[redacted]", clean)
    clean = _UUID_RE.sub("/{id}", clean)
    return clean[:200]


class ErrorMetrics:
    def __init__(self) -> None:
        self._counts: Counter[tuple[str, int]] = Counter()

    def record(self, path: str, status_code: int) -> None:
        if status_code < 400:
            return
        self._counts[(normalize_endpoint(path), int(status_code))] += 1

    def snapshot(self) -> list[dict[str, Any]]:
        return [
            {"endpoint": endpoint, "status_code": status, "count": count}
            for (endpoint, status), count in sorted(
                self._counts.items(), key=lambda item: (-item[1], item[0])
            )
        ]

    def total(self) -> int:
        return sum(self._counts.values())
