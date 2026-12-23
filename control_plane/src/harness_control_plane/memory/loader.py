"""Builds the MemoryIndex the way the cache needs it: a cheap change check, and a load that re-reads only the files whose stamp changed."""

from __future__ import annotations

from pathlib import Path

from harness_control_plane.memory import records
from harness_control_plane.memory.created import FirstCommits
from harness_control_plane.memory.digests import digest_rows, open_digest_days
from harness_control_plane.memory.graph import build
from harness_control_plane.memory.sources import FileMemo, Fingerprint, fingerprint_of, list_sources
from harness_control_plane.services.memory_port import MemoryIndex
from harness_control_plane.settings import IdVocabulary


LISTING_ATTEMPTS = 3


class IndexLoader:
    def __init__(self, memory: Path, vocabulary: IdVocabulary, first_commits: FirstCommits) -> None:
        self.memory = memory
        self.vocabulary = vocabulary
        self.first_commits = first_commits
        self.memo = FileMemo()

    def fingerprint(self) -> Fingerprint:
        return fingerprint_of(self.memory, list_sources(self.memory))

    def load(self, full: bool = False) -> MemoryIndex:
        """`full` forgets every parsed file first. A file listed and gone before its read (moved or deleted) is not an error: the files are listed again."""
        if full:
            self.memo.clear()
        for _ in range(LISTING_ATTEMPTS - 1):
            try:
                return self.read_index()
            except FileNotFoundError:
                continue
        return self.read_index()

    def read_index(self) -> MemoryIndex:
        sources = list_sources(self.memory)
        all_records = records.read_all(self.memory, self.first_commits, self.memo, sources)
        answers = records.read_answers(self.memory, self.memo, sources)
        digest_days = open_digest_days(self.memory, lambda path: self.memo.read(str(path), lambda: digest_rows(path)))
        self.memo.keep_only({source.location for group in sources.values() for source in group})
        return build(all_records, answers, self.vocabulary, digest_days)
