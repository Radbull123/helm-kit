"""The one list of files the index is read from, their stat stamps for the change check, and a memo that parses a file only when its stamp changed."""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, NamedTuple

from harness_control_plane.memory.digests import digest_files

SourceKind = Literal["roadmap", "question", "decision", "escalation", "evidence", "action", "answered", "corrected", "digest", "domain"]

QUESTION_PLACES = {"inbox/helm": "inbox", "inbox/helm/processing": "processing", "inbox/helm/archive": "archive"}
GIT_HEAD_LOG = os.path.join(".git", "logs", "HEAD")
# A domain folder's table of contents, which the CLI does not count as a topic.
DOMAIN_INDEX = "INDEX.md"


class Stamp(NamedTuple):
    mtime_ns: int
    size: int


@dataclass(frozen=True, slots=True)
class Source:
    """One file. `location` is the plain string path: hashing and stat-ing thousands of Path objects on every tick costs more than the rest of the check."""

    location: str
    kind: SourceKind
    module_hint: str = ""
    place: str | None = None

    @property
    def path(self) -> Path:
        return Path(self.location)


Fingerprint = dict[str, Stamp]


def names_in(folder: str) -> list[str]:
    try:
        return sorted(os.listdir(folder))
    except OSError:
        return []


def locations_in(folder: str, prefix: str, suffix: str) -> list[str]:
    """Sorted files of one folder by name pattern; a plain listing is much cheaper than a glob over thousands of files on every tick."""
    return [os.path.join(folder, name) for name in names_in(folder) if name.startswith(prefix) and name.endswith(suffix)]


def list_sources(memory: Path) -> dict[SourceKind, list[Source]]:
    """Every file the index reads, grouped by kind, each group in the order its records are read."""
    root = str(memory)
    module_folders = [os.path.join(root, "modules", name) for name in names_in(os.path.join(root, "modules"))]
    outbox_folders = [os.path.join(root, "outbox", name) for name in names_in(os.path.join(root, "outbox"))]
    roadmaps = [os.path.join(folder, "roadmap.json") for folder in module_folders]
    return {
        "roadmap": [Source(location, "roadmap", os.path.basename(folder)) for folder, location in zip(module_folders, roadmaps, strict=True) if os.path.isfile(location)],
        "question": [Source(location, "question", place=place) for folder, place in QUESTION_PLACES.items() for location in locations_in(os.path.join(root, folder), "Q-", ".md")],
        "decision": [Source(location, "decision") for location in locations_in(os.path.join(root, "decisions"), "D-", ".md")],
        "escalation": [Source(location, "escalation") for location in locations_in(os.path.join(root, "escalations"), "E-", ".md")],
        "evidence": [Source(location, "evidence", os.path.basename(folder)) for folder in module_folders for location in locations_in(os.path.join(folder, "evidence"), "EV-", ".md")],
        "action": [Source(location, "action", os.path.basename(folder)) for folder in module_folders for location in locations_in(os.path.join(folder, "actions"), "A-", ".md")],
        "answered": [Source(location, "answered") for folder in outbox_folders for location in locations_in(folder, "", ".answered.md")],
        "corrected": [Source(location, "corrected") for folder in outbox_folders for location in locations_in(folder, "", ".corrected.md")],
        "digest": [Source(str(path), "digest") for _, path in digest_files(memory)],
        "domain": [Source(location, "domain", os.path.basename(folder)) for folder in module_folders
                   for location in locations_in(os.path.join(folder, "domain"), "", ".md") if os.path.basename(location) != DOMAIN_INDEX],
    }


def stamp_of(location: str) -> Stamp | None:
    try:
        status = os.stat(location)
    except OSError:
        return None
    return Stamp(status.st_mtime_ns, status.st_size)


def fingerprint_of(memory: Path, sources: dict[SourceKind, list[Source]]) -> Fingerprint:
    """The stamp of every source file plus the git HEAD log, which grows on every commit; no subprocess."""
    locations = [source.location for group in sources.values() for source in group]
    return {location: stamp for location in [*locations, os.path.join(memory, GIT_HEAD_LOG)] if (stamp := stamp_of(location)) is not None}


class FileMemo:
    """Parsed files by path; a file is parsed again only when its stamp is not the one it was parsed at."""

    def __init__(self) -> None:
        self.entries: dict[str, tuple[Stamp, Any]] = {}
        self.reads = 0

    def read[Parsed](self, location: str, parse: Callable[[], Parsed]) -> Parsed:
        stamp = stamp_of(location)
        entry = self.entries.get(location)
        if stamp is not None and entry is not None and entry[0] == stamp:
            return entry[1]
        parsed = parse()
        self.reads += 1
        if stamp is not None:
            self.entries[location] = (stamp, parsed)
        return parsed

    def keep_only(self, live_locations: set[str]) -> None:
        for gone in self.entries.keys() - live_locations:
            del self.entries[gone]

    def clear(self) -> None:
        self.entries.clear()
