"""The one list of files the index is read from, their stat stamps for the change check, and a memo that parses a file only when its stamp changed."""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from harness_control_plane.memory.digests import digest_files
from harness_control_plane.models import FrozenModel

SourceKind = Literal["roadmap", "question", "decision", "escalation", "evidence", "action", "answered", "corrected", "digest"]

QUESTION_PLACES = {"inbox/helm": "open", "inbox/helm/processing": "claimed by Helm", "inbox/helm/archive": "closed"}
GIT_HEAD_LOG = os.path.join(".git", "logs", "HEAD")


class Stamp(FrozenModel):
    mtime_ns: int
    size: int


class Source(FrozenModel):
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
        "roadmap": [Source(location=location, kind="roadmap", module_hint=os.path.basename(folder)) for folder, location in zip(module_folders, roadmaps, strict=True) if os.path.isfile(location)],
        "question": [Source(location=location, kind="question", place=place) for folder, place in QUESTION_PLACES.items() for location in locations_in(os.path.join(root, folder), "Q-", ".md")],
        "decision": [Source(location=location, kind="decision") for location in locations_in(os.path.join(root, "decisions"), "D-", ".md")],
        "escalation": [Source(location=location, kind="escalation") for location in locations_in(os.path.join(root, "escalations"), "E-", ".md")],
        "evidence": [Source(location=location, kind="evidence", module_hint=os.path.basename(folder)) for folder in module_folders for location in locations_in(os.path.join(folder, "evidence"), "EV-", ".md")],
        "action": [Source(location=location, kind="action", module_hint=os.path.basename(folder)) for folder in module_folders for location in locations_in(os.path.join(folder, "actions"), "A-", ".md")],
        "answered": [Source(location=location, kind="answered") for folder in outbox_folders for location in locations_in(folder, "", ".answered.md")],
        "corrected": [Source(location=location, kind="corrected") for folder in outbox_folders for location in locations_in(folder, "", ".corrected.md")],
        "digest": [Source(location=str(path), kind="digest") for _, path in digest_files(memory)],
    }


def stamp_of(location: str) -> Stamp | None:
    try:
        status = os.stat(location)
    except OSError:
        return None
    return Stamp(mtime_ns=status.st_mtime_ns, size=status.st_size)


def fingerprint_of(memory: Path, sources: dict[SourceKind, list[Source]]) -> Fingerprint:
    """The stamp of every source file plus the git HEAD log, which grows on every commit; no subprocess."""
    locations = [source.location for group in sources.values() for source in group]
    return {location: stamp for location in [*locations, os.path.join(memory, GIT_HEAD_LOG)] if (stamp := stamp_of(location)) is not None}


class MemoEntry(BaseModel):
    """A parsed file and the stamp it was parsed at; `parsed` is whatever the file's reader returned."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    stamp: Stamp
    parsed: Any


class FileMemo:
    """Parsed files by path; a file is parsed again only when its stamp is not the one it was parsed at."""

    def __init__(self) -> None:
        self.entries: dict[str, MemoEntry] = {}
        self.reads = 0

    def read[Parsed](self, location: str, parse: Callable[[], Parsed]) -> Parsed:
        stamp = stamp_of(location)
        entry = self.entries.get(location)
        if stamp is not None and entry is not None and entry.stamp == stamp:
            return entry.parsed
        parsed = parse()
        self.reads += 1
        if stamp is not None:
            self.entries[location] = MemoEntry(stamp=stamp, parsed=parsed)
        return parsed

    def keep_only(self, live_locations: set[str]) -> None:
        for gone in self.entries.keys() - live_locations:
            del self.entries[gone]

    def clear(self) -> None:
        self.entries.clear()
