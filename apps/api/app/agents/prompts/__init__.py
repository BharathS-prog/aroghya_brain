"""Prompt template loader and renderer."""

from __future__ import annotations

from pathlib import Path
from string import Template

PROMPT_DIR = Path(__file__).resolve().parent


def load_prompt(name: str) -> str:
    path = PROMPT_DIR / f"{name}.txt"
    return path.read_text(encoding="utf-8")


def render_prompt(name: str, **values: str) -> str:
    template = Template(load_prompt(name))
    return template.safe_substitute({key: str(value) for key, value in values.items()})
