"""Reads what a digest day is made of: the digest files and, from git, the memory as it was at a window's two ends."""

from __future__ import annotations

from harness_core.harness import Digest, Memory, digest_file_day, digest_files, parse_digest


def all_digests(memory: Memory) -> list[Digest]:
    """Every digest file named by its day, oldest first. A byte that is not UTF-8 is replaced, not refused, so one broken
    file closes only its own day."""
    return [
        parse_digest(day, path.read_text(encoding="utf-8", errors="replace"))
        for path in digest_files(memory) if (day := digest_file_day(path))
    ]
