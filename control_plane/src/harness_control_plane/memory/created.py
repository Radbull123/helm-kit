"""Finds when a task or a question was created: the first commit that holds it (read once per memory HEAD, then only the new commits)."""

from __future__ import annotations

import os
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from harness_control_plane.settings import DEFAULT_GIT_TIMEOUT_SECONDS

COMMIT_MARKER = "commit-at "
ROADMAP_PATHSPEC = "modules/*/roadmap.json"
ADDED_FEATURE_ID = re.compile(r'"id":\s*"([A-Z]+-\d+)"')
QUESTION_PATHSPEC = "inbox/helm"
# A question that is claimed or closed is added again under the same name in another of these folders.
ADDED_QUESTION_FILE = re.compile(rf"{QUESTION_PATHSPEC}/(?:processing/|archive/)?(Q-[^/]+)\.md")
UTC_TIMESTAMP_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
GIT_ENVIRONMENT_NAMES = ("PATH", "HOME", "LANG")


def git_environment() -> dict[str, str]:
    return {name: os.environ[name] for name in GIT_ENVIRONMENT_NAMES if name in os.environ}


def run_git(memory: Path, timeout_seconds: float, *arguments: str) -> str | None:
    """Runs git with a small environment: only what reading the memory needs."""
    try:
        done = subprocess.run(["git", "-C", str(memory), *arguments], capture_output=True, text=True, timeout=timeout_seconds, check=True,
                              env=git_environment())
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout


def first_added_moments(log_stream: str) -> dict[str, str]:
    """Reads `git log --reverse` output, a roadmap's patches or the names of added files: the first commit that adds an id wins."""
    moments: dict[str, str] = {}
    commit_moment = ""
    for line in log_stream.splitlines():
        if line.startswith(COMMIT_MARKER):
            commit_moment = datetime.fromtimestamp(int(line[len(COMMIT_MARKER):]), UTC).strftime(UTC_TIMESTAMP_FORMAT)
        elif line.startswith("+") and not line.startswith("+++"):
            for feature_id in ADDED_FEATURE_ID.findall(line):
                moments.setdefault(feature_id, commit_moment)
        elif added_question := ADDED_QUESTION_FILE.fullmatch(line):
            moments.setdefault(added_question.group(1), commit_moment)
    return moments


class FirstCommits:
    """Feature or question id to the UTC moment of the first commit that added it; per memory HEAD, only the new commits are read."""

    def __init__(self, timeout_seconds: float = DEFAULT_GIT_TIMEOUT_SECONDS) -> None:
        self.timeout_seconds = timeout_seconds
        self.head = ""
        self.moments: dict[str, str] = {}

    def added_log(self, memory: Path, *revisions: str) -> str | None:
        """The roadmaps' patches, then the question files each commit added; None when git cannot give both."""
        log_arguments = ("log", "--reverse", "--no-color", f"--format={COMMIT_MARKER}%at")
        roadmaps = run_git(memory, self.timeout_seconds, *log_arguments, "-U0", "-p", *revisions, "--", ROADMAP_PATHSPEC)
        questions = run_git(memory, self.timeout_seconds, *log_arguments, "--diff-filter=A", "--no-renames", "--name-only", *revisions, "--", QUESTION_PATHSPEC)
        return None if roadmaps is None or questions is None else roadmaps + questions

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
            new_stream = self.added_log(memory, f"{self.head}..{head}")
            if new_stream is None:
                return {}
            self.head, self.moments = head, {**first_added_moments(new_stream), **self.moments}
            return self.moments
        full_stream = self.added_log(memory)
        if full_stream is None:
            return {}
        self.head, self.moments = head, first_added_moments(full_stream)
        return self.moments
