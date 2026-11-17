"""The kit repo answers questions about releases (the newest tag, a tag's commit, older or newer, a tag's tree) and
puts a release tag on a commit."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from helm_kit.kit_tree import KitTree, read_release
from helm_kit.outcome import StepFailed
from helm_kit.runner import Runner, git, git_output

RELEASE_TAG_PATTERN = "v*"
# Runs of digits in a release name compare as numbers, so .10 follows .9 and dates compare field by field.
NUMBER_RUN = re.compile(r"(\d+)")
RELEASE_TAG_MESSAGE = "helm-kit release {name}"
# The kit repository is the clone this code runs from, because `./helm-kit` and an editable install both import
# `helm_kit` from it: this file is <clone>/kit/helm_kit/kit_repo.py.
GIT_FOLDER_NAME = ".git"
FOLDERS_BELOW_KIT_ROOT = 2
CHECKOUT_ROOT = Path(__file__).resolve().parents[FOLDERS_BELOW_KIT_ROOT]


def release_order(name: str) -> tuple[str | int, ...]:
    """The one order of release names. Install's newest release and release's check that a new name comes after it
    both read it, because git can order only tags that already exist and the check runs before the tag is written."""
    return tuple(int(part) if index % 2 else part for index, part in enumerate(NUMBER_RUN.split(name)))


def is_a_checkout(root: Path) -> bool:
    """True when `root` is itself the top of a git repository, not merely a folder somewhere inside one.

    The folder inside one matters: git reads a repository from any folder below it, so a derived root that lies
    under an unrelated repository answers `tag --list` with that repository's tags, or with none at all.
    """
    return (root / GIT_FOLDER_NAME).exists()


@dataclass(frozen=True)
class Tag:
    name: str
    commit: str


class KitRepo:
    def __init__(self, root: Path, runner: Runner) -> None:
        self.root = root
        self.runner = runner

    def tag_names(self) -> list[str]:
        """Release tags, newest first, in `release_order`."""
        return self._newest_first("tag", "--list", RELEASE_TAG_PATTERN)

    def head_commit(self) -> str:
        return git_output(self.runner, self.root, "rev-parse", "HEAD")

    def uncommitted_changes(self) -> str:
        """git's status lines for anything not committed, untracked files included; empty when the tree is clean."""
        return git_output(self.runner, self.root, "status", "--porcelain")

    def release_tags_at(self, commit: str) -> list[str]:
        """Release tags that name exactly this commit, newest first."""
        return self._newest_first("tag", "--points-at", commit, "--list", RELEASE_TAG_PATTERN)

    def _newest_first(self, *tag_listing: str) -> list[str]:
        return sorted(git_output(self.runner, self.root, *tag_listing).split(), key=release_order, reverse=True)

    def is_shallow(self) -> bool:
        """A shallow clone sees neither every release nor the history between them, so it cannot number or place one."""
        return git_output(self.runner, self.root, "rev-parse", "--is-shallow-repository") == "true"

    def identity_problem(self) -> str | None:
        """Why git cannot name a tagger, or None. An annotated tag is written under that identity, so a missing one
        is found here, before anything is written, rather than as a failed tag."""
        identity = git(self.runner, self.root, "var", "GIT_COMMITTER_IDENT")
        return None if identity.ok else identity.detail

    def add_release_tag(self, name: str, commit: str) -> None:
        git_output(
            self.runner, self.root, "tag", "-a", name, "-m", RELEASE_TAG_MESSAGE.format(name=name), commit
        )

    def newest_tag(self) -> Tag | None:
        names = self.tag_names()
        return self.tag_named(names[0]) if names else None

    def tag_named(self, name: str) -> Tag | None:
        """The release with exactly this tag name; an expression such as `v1~1` names no release."""
        tag_ref = f"refs/tags/{name}"
        if not git(self.runner, self.root, "show-ref", "--verify", "--quiet", tag_ref).ok:
            return None
        resolved = git(self.runner, self.root, "rev-parse", "--verify", "--quiet", f"{tag_ref}^{{commit}}")
        return Tag(name=name, commit=resolved.stdout.strip()) if resolved.ok else None

    def is_older(self, commit: str, than: str) -> bool:
        """True when `commit` lies behind `than` in the kit's history."""
        if commit == than:
            return False
        return git(self.runner, self.root, "merge-base", "--is-ancestor", commit, than).ok

    def tree_of(self, tag: Tag) -> KitTree:
        """The tag's tree read from the object store, so nothing is written before the checks pass."""
        return read_release(
            lambda path: self._file_of(tag, path),
            lambda path: self._require_file(tag, path),
            lambda path: self._has_file(tag, path),
            f"release {tag.name}",
        )

    def _file_of(self, tag: Tag, path: str) -> str:
        """A blob read, because `git show` succeeds on a folder: a folder where a file belongs is no file."""
        shown = git(self.runner, self.root, "cat-file", "blob", f"{tag.commit}:{path}")
        if not shown.ok:
            raise StepFailed(f"release {tag.name} has no {path}")
        return shown.stdout

    def _has_file(self, tag: Tag, path: str) -> bool:
        """Asked of the object's type, so a file that is not text is still found and a folder is no file."""
        kind = git(self.runner, self.root, "cat-file", "-t", f"{tag.commit}:{path}")
        return kind.stdout.strip() == "blob"

    def _require_file(self, tag: Tag, path: str) -> None:
        """The same rule as `_file_of`, without decoding the file."""
        if not self._has_file(tag, path):
            raise StepFailed(f"release {tag.name} has no {path}")
