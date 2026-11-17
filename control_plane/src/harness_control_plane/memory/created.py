"""Finds when each record was created: a UTC date from a timestamp, and a feature's first roadmap commit (read once per memory HEAD, then only the new commits)."""

from __future__ import annotations

import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from harness_control_plane.settings import DEFAULT_GIT_TIMEOUT_SECONDS

COMMIT_MARKER = "commit-at "
ROADMAP_PATHSPEC = "modules/*/roadmap.json"
ADDED_FEATURE_ID = re.compile(r'"id":\s*"([A-Z]+-\d+)"')
DATE_ONLY = re.compile(r"^(\d{4}-\d{2}-\d{2})")
UTC_TIMESTAMP_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def created_date(timestamp: str) -> str:
    """The UTC calendar day of an ISO timestamp, or empty when it is blank or unreadable."""
    try:
        moment = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError:
        return ""
    if moment.tzinfo is None:
        match = DATE_ONLY.match(timestamp)
        return match.group(1) if match else ""
    return moment.astimezone(UTC).date().isoformat()


def run_git(memory: Path, timeout_seconds: float, *arguments: str) -> str | None:
    try:
        done = subprocess.run(["git", "-C", str(memory), *arguments], capture_output=True, text=True, timeout=timeout_seconds, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout


def first_added_moments(log_stream: str) -> dict[str, str]:
    """Reads `git log --reverse -p` output: the first commit that adds a feature id wins."""
    moments: dict[str, str] = {}
    commit_moment = ""
    for line in log_stream.splitlines():
        if line.startswith(COMMIT_MARKER):
            commit_moment = datetime.fromtimestamp(int(line[len(COMMIT_MARKER):]), UTC).strftime(UTC_TIMESTAMP_FORMAT)
        elif line.startswith("+") and not line.startswith("+++"):
            for feature_id in ADDED_FEATURE_ID.findall(line):
                moments.setdefault(feature_id, commit_moment)
    return moments


class FeatureDates:
    """Feature id to the UTC moment of the first commit that added it to a roadmap; per memory HEAD, only the new commits are read."""

    def __init__(self, timeout_seconds: float = DEFAULT_GIT_TIMEOUT_SECONDS) -> None:
        self.timeout_seconds = timeout_seconds
        self.head = ""
        self.moments: dict[str, str] = {}

    def roadmap_log(self, memory: Path, *revisions: str) -> str | None:
        return run_git(memory, self.timeout_seconds, "log", "--reverse", "-U0", "--no-color", f"--format={COMMIT_MARKER}%at", "-p", *revisions, "--", ROADMAP_PATHSPEC)

    def continues_from_known_head(self, memory: Path, head: str) -> bool:
        """True when the HEAD already read is an ancestor of the new one; a rewritten history is not."""
        return bool(self.head) and run_git(memory, self.timeout_seconds, "merge-base", "--is-ancestor", self.head, head) is not None

    def of(self, memory: Path) -> dict[str, str]:
        raw_head = run_git(memory, self.timeout_seconds, "rev-parse", "HEAD")
        if raw_head is None:
            return {}
        head = raw_head.strip()
        if head == self.head:
            return self.moments
        if self.continues_from_known_head(memory, head):
            new_stream = self.roadmap_log(memory, f"{self.head}..{head}")
            if new_stream is None:
                return {}
            self.head, self.moments = head, {**first_added_moments(new_stream), **self.moments}
            return self.moments
        full_stream = self.roadmap_log(memory)
        if full_stream is None:
            return {}
        self.head, self.moments = head, first_added_moments(full_stream)
        return self.moments
