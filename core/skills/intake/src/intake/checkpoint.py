"""The checkpoint must carry six named, non-empty sections before the script compacts."""

import re

REQUIRED_SECTIONS = (
    "Critical path",
    "Critical findings",
    "Pivots",
    "Critical conversations",
    "Open threads",
    "Coverage",
)
HEADING_PATTERN = re.compile(r"^#{1,6}\s+(?P<title>.+?)\s*$", re.MULTILINE)


def normalise_title(title: str) -> str:
    return title.strip().strip("*").strip().rstrip(":").strip().lower()


def section_bodies(markdown: str) -> dict[str, str]:
    required_by_key = {section.lower(): section for section in REQUIRED_SECTIONS}
    starts = [
        (match, required_by_key[normalise_title(match.group("title"))])
        for match in HEADING_PATTERN.finditer(markdown)
        if normalise_title(match.group("title")) in required_by_key
    ]
    bodies: dict[str, str] = {}
    for position, (match, section) in enumerate(starts):
        body_end = starts[position + 1][0].start() if position + 1 < len(starts) else len(markdown)
        bodies[section] = markdown[match.end() : body_end].strip()
    return bodies


def missing_sections(markdown: str) -> list[str]:
    """Sections that are absent or empty, in the required order."""
    bodies = section_bodies(markdown)
    return [section for section in REQUIRED_SECTIONS if not bodies.get(section)]
