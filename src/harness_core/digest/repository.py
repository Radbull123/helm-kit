"""Reads what a digest day is made of: the digest files and, from git, the memory as it was at a window's two ends."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

from harness_core.digest.models import Past, RoadmapFeature, Window
from harness_core.harness import ROADMAP_FILE_NAME, Digest, digest_file_day, digest_files, digest_path, parse_digest
from harness_core.memory.git import memory_repo_root, run_git
from harness_core.memory.repository import Memory
from harness_core.text import refuse


def digest_of(memory: Memory, day: date) -> Digest:
    """The day's own file, read strictly: the owner gives verdicts on what it shows."""
    path = digest_path(memory, day)
    if not path.exists():
        raise refuse(f"there is no digest of {day} ({memory.relative(path)}); build it with harness digest build --date {day}")
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise ValueError(f"{memory.relative(path)} is not UTF-8 text") from None
    return parse_digest(day, text)


def all_digests(memory: Memory) -> list[Digest]:
    """Every digest file named by its day, oldest first. A byte that is not UTF-8 is replaced, not refused, so one broken
    file closes only its own day."""
    return [
        parse_digest(day, path.read_text(encoding="utf-8", errors="replace"))
        for path in digest_files(memory) if (day := digest_file_day(path))
    ]


def progress_texts(memory: Memory) -> list[str]:
    """Each module's progress.md, in the order of the modules' names."""
    paths = [memory.module_dir(module) / "progress.md" for module in memory.modules()]
    return [path.read_text(encoding="utf-8", errors="replace") for path in paths if path.exists()]


def commit_before(repo_root: Path, first_day: date) -> str:
    """The last commit made before `first_day` began in UTC, or an empty string. git's --before counts its own second."""
    last_second = f"{(first_day - timedelta(days=1)).isoformat()}T23:59:59Z"
    return run_git(repo_root, "rev-list", "-1", f"--before={last_second}", "HEAD").strip()


def blobs_of(repo_root: Path, names: list[str]) -> list[bytes | None]:
    """The content of each named object in one git call, None where the commit held none. git counts sizes in bytes, so the
    reply is cut as bytes."""
    if not names:
        return []
    reply = run_git(repo_root, "cat-file", "--batch", stdin_text="".join(f"{name}\n" for name in names)).encode("utf-8")
    blobs: list[bytes | None] = []
    position = 0
    for _ in names:
        header_end = reply.index(b"\n", position)
        header, position = reply[position:header_end], header_end + 1
        if header.endswith(b" missing"):
            blobs.append(None)
            continue
        size = int(header.split()[-1])
        blobs.append(reply[position:position + size])
        position += size + 1
    return blobs


def features_at(memory: Memory, repo_root: Path, commits: list[str]) -> list[dict[str, RoadmapFeature]]:
    """Every module's features as each commit held them; an empty commit, one before the history, holds none."""
    modules = memory.modules()
    paths = [(memory.module_dir(module) / ROADMAP_FILE_NAME).resolve().relative_to(repo_root).as_posix() for module in modules]
    blobs = iter(blobs_of(repo_root, [f"{commit}:{path}" for commit in commits if commit for path in paths]))
    found: list[dict[str, RoadmapFeature]] = []
    for commit in commits:
        features: dict[str, RoadmapFeature] = {}
        for module in modules if commit else []:
            if blob := next(blobs):
                for entry in json.loads(blob).get("features", []):
                    features[str(entry.get("id"))] = RoadmapFeature(module=module, entry=entry)
        found.append(features)
    return found


def restatused_decisions(memory: Memory, repo_root: Path, start: str, end: str) -> frozenset[str]:
    """The decisions whose status line differs between the two commits: a verdict and a replacement each change it."""
    if not start or not end:
        return frozenset()
    folder = memory.decisions_dir.resolve().relative_to(repo_root).as_posix()
    changed = run_git(repo_root, "diff-tree", "-r", "--name-only", "--diff-filter=M", "-G^status: ", start, end, "--", folder)
    return frozenset(Path(name).stem for name in changed.splitlines())


def past_of(memory: Memory, window: Window) -> Past:
    """The memory at the window's two ends, in the same few git calls whatever the window or the number of modules."""
    repo_root = memory_repo_root(memory.root)
    start = commit_before(repo_root, window.since)
    end = commit_before(repo_root, window.day + timedelta(days=1))
    before, after = features_at(memory, repo_root, [start, end])
    return Past(before=before, after=after, restatused=restatused_decisions(memory, repo_root, start, end))
