"""The project's harness folder: a detached git clone of one release tag, with its own .git.

Every git command but the clone goes through `own_git`, because a copy that lost its `.git` would hand the command to
the host repository around it.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from helm_kit.kit_repo import KitRepo, Tag
from helm_kit.outcome import StepFailed
from helm_kit.project_layout import HARNESS_FOLDER
from helm_kit.runner import Runner, own_git, own_git_output

# An address no transport serves, so a push from a project's copy can never reach the kit.
PUSH_REFUSAL_URL = "push-disabled://a-project-copy-of-helm-kit-is-never-pushed"
QUIET_DETACH = ("-c", "advice.detachedHead=false")
PORCELAIN_PATH_COLUMN = 3
PORCELAIN_UNTRACKED = "??"


@dataclass(frozen=True)
class LocalChanges:
    """Tracked files that were edited or deleted, and files git does not know."""

    edited: tuple[str, ...]
    untracked: tuple[str, ...]


class HarnessClone:
    def __init__(self, project: Path, runner: Runner) -> None:
        self.path = project / HARNESS_FOLDER
        self.runner = runner

    def clone(self, kit: KitRepo, tag: Tag) -> None:
        cloned = self.runner.run(
            ["git", *QUIET_DETACH, "clone", "--quiet", "--branch", tag.name, str(kit.root), str(self.path)]
        )
        if not cloned.ok:
            raise StepFailed(f"git clone of {tag.name} from {kit.root} failed: {cloned.detail}")
        own_git_output(self.runner, self.path, "config", "remote.origin.pushurl", PUSH_REFUSAL_URL)
        if self.current_commit() != tag.commit:
            raise StepFailed(f"the clone is at {self.current_commit()}, not at {tag.name} ({tag.commit})")

    def local_changes(self) -> LocalChanges:
        """What differs from the release; read without the index refresh, so the check writes nothing.

        Files the release's own .gitignore ignores are build junk of the project's tools, and git leaves them out of
        its status, so they are never reported as a file someone left behind.
        """
        status = own_git(self.runner, self.path, "--no-optional-locks", "status", "--porcelain")
        if not status.ok:
            raise StepFailed(f"git status failed in {self.path}: {status.detail}")
        lines = status.stdout.splitlines()
        return LocalChanges(
            edited=tuple(line[PORCELAIN_PATH_COLUMN:] for line in lines if not line.startswith(PORCELAIN_UNTRACKED)),
            untracked=tuple(line[PORCELAIN_PATH_COLUMN:] for line in lines if line.startswith(PORCELAIN_UNTRACKED)),
        )

    def current_commit(self) -> str:
        return own_git_output(self.runner, self.path, "rev-parse", "HEAD")

    def fetch_tags(self, kit: KitRepo) -> None:
        own_git_output(self.runner, self.path, "fetch", "--quiet", "--tags", str(kit.root))

    def checkout(self, commit: str) -> None:
        """Files that left the release leave the tree, because the tree becomes the commit's tree."""
        own_git_output(self.runner, self.path, *QUIET_DETACH, "checkout", "--quiet", "--detach", commit)
