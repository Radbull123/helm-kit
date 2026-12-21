"""The project's memory repo: created once from the release's seed, STANDARD files updated on upgrade.

The commit messages never name the installed release: the memory keeps no record of what was installed.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from pathlib import Path

from helm_kit.commit_scan import SEED_CONFIG_FILE
from helm_kit.folders import copy_entry, files_under, mirror_files
from helm_kit.module_skeleton import ModuleSeed, module_files
from helm_kit.outcome import StepFailed
from helm_kit.push_refusal import refuse_pushes
from helm_kit.runner import Runner, git, git_output, own_repository_problem

SEED_FOLDER = "kit/memory-seed"
STANDARD_FILE = "STANDARD.md"
STANDARD_ROOTS = (STANDARD_FILE, "standard")
MEMORY_BRANCH = "main"
IGNORE_FILE = ".gitignore"
IGNORED_IN_MEMORY = ".lock\n.DS_Store\n__pycache__/\n"
# The harness guards read this empty file as "this memory has the STANDARD layout" and refuse direct writes.
LAYOUT_MARKER = "archive/.migrated"
GIT_IDENTITY_KEYS = ("user.name", "user.email")

SEED_SUBJECT = "Seed the STANDARD files"
SEED_REASON = (
    "A new project memory starts with the STANDARD files, the layout marker, .gitignore and the secret scan rules."
)
UPDATE_SUBJECT = "Update the STANDARD files"
UPDATE_REASON = "The STANDARD files changed in the harness copy this project runs."
MODULE_REASON = "A new module starts with an empty dossier, roadmap, progress file, question log and domain index."
MODULES_NEED_A_VERSION = (
    f"this release's {SEED_FOLDER}/{STANDARD_FILE} gives no schema_version MAJOR.MINOR in its front matter, "
    "so no module can be started from it; choose another release with --to"
)


class MemorySeed:
    def __init__(self, memory_root: Path, harness_dir: Path, runner: Runner) -> None:
        self.memory_root = memory_root
        self.seed_folder = harness_dir / SEED_FOLDER
        self.runner = runner

    def exists(self) -> bool:
        return self.memory_root.exists()

    def is_its_own_repo(self) -> bool:
        """True when the folder is the top level of a git repo, not a folder inside the host repo."""
        return self.memory_root.is_dir() and own_repository_problem(self.runner, self.memory_root) is None

    def create(self, modules: Sequence[ModuleSeed], owner: str, today: date, schema_version: str | None) -> None:
        """Commit 1 holds the STANDARD files; commit 2, only with modules, holds their skeletons."""
        if not (self.seed_folder / STANDARD_FILE).is_file():
            raise StepFailed(f"this release has no {SEED_FOLDER}/{STANDARD_FILE} to start a memory from")
        self.memory_root.mkdir()
        git_output(self.runner, self.memory_root, "init", "--quiet", "-b", MEMORY_BRANCH)
        self._require_identity()
        refuse_pushes(self.runner, self.memory_root, self.memory_root.name)
        standard_paths = [path for path in files_under(self.seed_folder) if is_standard_path(path)]
        for standard_path in standard_paths:
            copy_entry(self.seed_folder / standard_path, self.memory_root / standard_path)
        seed_paths = [IGNORE_FILE, LAYOUT_MARKER, *standard_paths]
        if (self.seed_folder / SEED_CONFIG_FILE).is_file():
            copy_entry(self.seed_folder / SEED_CONFIG_FILE, self.memory_root / SEED_CONFIG_FILE)
            seed_paths.append(SEED_CONFIG_FILE)
        self._write(IGNORE_FILE, IGNORED_IN_MEMORY)
        self._write(LAYOUT_MARKER, "")
        self._commit(SEED_SUBJECT, SEED_REASON, seed_paths)
        if modules:
            if schema_version is None:
                raise StepFailed(MODULES_NEED_A_VERSION)
            self._add_modules(modules, owner, today, schema_version)

    def update_standard(self) -> bool:
        """Copies the release's STANDARD files in; one commit of those files, and only when they differ from HEAD."""
        updated_roots = [root for root in STANDARD_ROOTS if (self.seed_folder / root).exists()]
        if not updated_roots or not self.exists():
            return False
        planned = {path: self.seed_folder / path for path in files_under(self.seed_folder) if is_standard_path(path)}
        mirror_files(planned, self.memory_root, updated_roots)
        # Staged, not just changed: an undo after a cancelled update finds the index holding the change it reverted.
        git_output(self.runner, self.memory_root, "add", "--all", "--", *updated_roots)
        if git(self.runner, self.memory_root, "diff", "--cached", "--quiet", "--", *updated_roots).ok:
            return False
        self._commit(UPDATE_SUBJECT, UPDATE_REASON, updated_roots)
        return True

    def _require_identity(self) -> None:
        """Asked inside the new repo, so git applies every rule of the owner's config; the kit never sets one."""
        missing_keys = [
            key
            for key in GIT_IDENTITY_KEYS
            if not git(self.runner, self.memory_root, "config", "--get", key).stdout.strip()
        ]
        if missing_keys:
            raise StepFailed(
                f"git has no {' and no '.join(missing_keys)} for the new memory repo {self.memory_root}. Set them with "
                'git config --global user.name "<name>" and git config --global user.email "<email>", or let an '
                'includeIf "gitdir:…" rule of your git config cover this folder; helm-kit never sets an identity'
            )

    def _add_modules(self, modules: Sequence[ModuleSeed], owner: str, today: date, schema_version: str) -> None:
        written_paths = []
        for module in modules:
            for memory_path, content in module_files(module, owner, today, schema_version).items():
                self._write(memory_path, content)
                written_paths.append(memory_path)
        names = ", ".join(module.name for module in modules)
        self._commit(f"Add module{'s' if len(modules) > 1 else ''} {names}", MODULE_REASON, written_paths)

    def _write(self, memory_path: str, content: str) -> None:
        target = self.memory_root / memory_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    def _commit(self, subject: str, reason: str, paths: Sequence[str]) -> None:
        """Commits only the named paths, so work in progress in the memory is never swept into the commit.

        The kit commits only files of its release, so its commits skip the hooks: an upgrade never waits on gitleaks.
        """
        git_output(self.runner, self.memory_root, "add", "--all", "--", *paths)
        committed = git(
            self.runner, self.memory_root, "commit", "--quiet", "--no-verify", "-m", subject, "-m", reason, "--", *paths
        )
        if not committed.ok:
            raise StepFailed(f"the memory commit failed in {self.memory_root}: {committed.detail}")


def is_standard_path(seed_path: str) -> bool:
    return any(seed_path == root or seed_path.startswith(f"{root}/") for root in STANDARD_ROOTS)
