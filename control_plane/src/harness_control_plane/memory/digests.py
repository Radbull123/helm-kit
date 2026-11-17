"""Reads digest/<day>.md the way the CLI does: which pending decisions still have an empty Verdict cell, and in which digest."""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date
from pathlib import Path

DIGEST_FOLDER = "digest"
DECISIONS_SECTION = "Decisions pending review"
DECISION_COLUMN_COUNT = 6
VERDICT_COLUMN = 5
TABLE_HEAD_LINES = 2
EMPTY_TABLE_CELL = "none"
ISO_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
UNESCAPED_PIPE = re.compile(r"(?<!\\)\|")


def day_of(path: Path) -> str | None:
    """A digest file is named by a real calendar day, YYYY-MM-DD.md; any other file is not a digest."""
    if path.suffix != ".md" or not ISO_DAY.fullmatch(path.stem):
        return None
    try:
        date.fromisoformat(path.stem)
    except ValueError:
        return None
    return path.stem


def section_text(text: str, heading: str) -> str:
    match = re.search(rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", text, re.DOTALL | re.MULTILINE)
    return match.group(1).strip() if match else ""


def decision_rows(text: str) -> list[list[str]]:
    table_lines = [line for line in section_text(text, DECISIONS_SECTION).splitlines() if line.startswith("|")]
    rows = [[cell.strip() for cell in UNESCAPED_PIPE.split(line.strip())[1:-1]] for line in table_lines[TABLE_HEAD_LINES:]]
    return [row for row in rows if len(row) == DECISION_COLUMN_COUNT and row[0] != EMPTY_TABLE_CELL]


def digest_files(memory: Path) -> list[tuple[str, Path]]:
    """Each digest file with its day, oldest day first."""
    folder = memory / DIGEST_FOLDER
    return sorted((day, path) for path in (folder.glob("*.md") if folder.is_dir() else []) if (day := day_of(path)))


def open_digest_days(memory: Path, read_rows: Callable[[Path], list[list[str]]] | None = None) -> dict[str, str]:
    """Decision id → the day of the newest digest that lists it with an empty Verdict cell (the CLI's `newest_open_row`). `read_rows` lets a caller memoise the parse."""
    rows_of = read_rows or digest_rows
    open_days: dict[str, str] = {}
    for day, path in reversed(digest_files(memory)):
        for row in rows_of(path):
            if not row[VERDICT_COLUMN]:
                open_days.setdefault(row[0], day)
    return open_days


def digest_rows(path: Path) -> list[list[str]]:
    return decision_rows(path.read_text(encoding="utf-8", errors="replace"))
