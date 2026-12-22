"""Clinical review status for knowledge-base notes and rule data.

Every clinical item (KB note, interaction rule, elder/allergy caution, lab
range and follow-up rule) carries ``reviewed_by`` and ``reviewed_at``. Items
without both values are unreviewed and the API returns a visible notice.
"""

from __future__ import annotations

from pathlib import Path

from .care_action import get_follow_up_rules
from .lab_expert import get_range_table
from .medicine_safety import get_interaction_data

KB_DIR = Path(__file__).resolve().parents[2] / "data" / "kb"

UNREVIEWED_NOTICE = (
    "Some clinical guidance items shown here have not been reviewed by a clinician yet. "
    "Treat them as general information and talk to your doctor."
)


def is_reviewed(reviewed_by: object, reviewed_at: object) -> bool:
    return bool(str(reviewed_by or "").strip() and str(reviewed_at or "").strip())


def _kb_notes() -> list[tuple[str, str, str]]:
    """Return (title, reviewed_by, reviewed_at) for each Markdown KB note."""
    notes: list[tuple[str, str, str]] = []
    if not KB_DIR.is_dir():
        return notes
    for path in sorted(KB_DIR.glob("*.md")):
        text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
        if not text.startswith("---\n"):
            continue
        end = text.find("\n---\n", 4)
        if end == -1:
            continue
        fields: dict[str, str] = {}
        for line in text[4:end].splitlines():
            if ":" in line and not line.lstrip().startswith("#"):
                key, value = line.split(":", 1)
                fields[key.strip().lower()] = value.strip().strip('"').strip("'")
        notes.append(
            (
                fields.get("title") or path.stem,
                fields.get("reviewed_by", ""),
                fields.get("reviewed_at", ""),
            )
        )
    return notes


def unreviewed_kb_notes() -> list[str]:
    return [title for title, by, at in _kb_notes() if not is_reviewed(by, at)]


def unreviewed_interaction_rules() -> list[str]:
    data = get_interaction_data()
    items: list[tuple[str, str, str]] = []
    for rule in data.rules:
        items.append((rule.id, rule.reviewed_by, rule.reviewed_at))
    for caution in data.elder_cautions:
        items.append((caution.id, caution.reviewed_by, caution.reviewed_at))
    for group in data.allergy_groups:
        items.append((group.id, group.reviewed_by, group.reviewed_at))
    return [item_id for item_id, by, at in items if not is_reviewed(by, at)]


def unreviewed_lab_ranges() -> list[str]:
    table = get_range_table()
    return [
        test.name for test in table.tests() if not is_reviewed(test.reviewed_by, test.reviewed_at)
    ]


def unreviewed_follow_ups() -> list[str]:
    return [
        rule.id
        for rule in get_follow_up_rules()
        if not is_reviewed(rule.reviewed_by, rule.reviewed_at)
    ]


def review_status(items: list[str]) -> tuple[list[str], str | None]:
    """Return unique unreviewed item names and the notice (None when all reviewed)."""
    unique: list[str] = []
    for item in items:
        if item and item not in unique:
            unique.append(item)
    return unique, (UNREVIEWED_NOTICE if unique else None)
