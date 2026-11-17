"""A memory the kit creates scans every commit with gitleaks, through a pre-commit hook the kit marks as its own."""

from __future__ import annotations

import os
import shlex
import tempfile
from pathlib import Path

from helm_kit.runner import Runner, git, git_output

SCAN_HOOK_NAME = "pre-commit"
SEED_HOOK_PATH = "git-hooks/pre-commit"
SEED_CONFIG_FILE = ".gitleaks.toml"
# A hook is the kit's own only while its line 2 starts with this marker.
KIT_HOOK_MARKER = "# helm-kit: memory secret scan"
MARKER_LINE_INDEX = 1
SCAN_HOOK_MODE = 0o755


class CommitScan:
    def __init__(self, memory_root: Path, seed_folder: Path, runner: Runner) -> None:
        self.memory_root = memory_root
        self.seed_hook = seed_folder / SEED_HOOK_PATH
        self.runner = runner

    def add(self) -> list[str]:
        """Writes the kit's hook into a memory the kit just created; a hook or link already there stays."""
        hook = self._hook_file()
        if os.path.lexists(hook) and not is_kit_hook(hook):
            return [f"kept the memory's own pre-commit hook {hook}; the kit's secret scan does not run"]
        if not self.seed_hook.is_file():
            return [f"this release ships no memory secret scan; commits to {self.memory_root} are not scanned"]
        self._write(hook)
        return [self._scan_note(hook)]

    def refresh(self) -> None:
        """Upgrade and rollback rewrite the hook only while it is the kit's own."""
        hook = self._hook_file()
        if is_kit_hook(hook) and self.seed_hook.is_file() and hook.read_bytes() != self.seed_hook.read_bytes():
            self._write(hook)

    def existing_memory_notes(self) -> list[str]:
        """A memory that was there before the install keeps its hooks; the notes say how to add the scan."""
        hook = self._hook_file()
        if is_kit_hook(hook):
            return [self._scan_note(hook)]
        command = f"cp -i {shlex.quote(str(self.seed_hook))} {shlex.quote(str(hook))}"
        notes = [
            f"the memory {self.memory_root} existed, so helm-kit left its git hooks as they are; "
            f"add the secret scan with: {command}"
        ]
        redirect = self._hooks_path_redirect(hook)
        return notes + ([self._not_scanned_warning(hook, redirect)] if redirect else [])

    def _scan_note(self, hook: Path) -> str:
        redirect = self._hooks_path_redirect(hook)
        if redirect:
            return self._not_scanned_warning(hook, redirect)
        return f"secret scan: every commit to {self.memory_root} runs gitleaks ({hook})"

    def _not_scanned_warning(self, hook: Path, hooks_path: str) -> str:
        repair = f"git -C {shlex.quote(str(self.memory_root))} config core.hooksPath {shlex.quote(str(hook.parent))}"
        return (
            f"warning: core.hooksPath is {hooks_path}, so git does not run {hook}; commits to {self.memory_root} "
            f"are NOT scanned for secrets. Point the memory back at its own hooks with: {repair}"
        )

    def _hooks_path_redirect(self, hook: Path) -> str | None:
        """The core.hooksPath setting when it sends git to another folder than the kit hook's."""
        hooks_path = git(self.runner, self.memory_root, "config", "--get", "core.hooksPath").stdout.strip()
        if not hooks_path:
            return None
        hooks_folder = git_output(self.runner, self.memory_root, "rev-parse", "--git-path", "hooks")
        if (self.memory_root / hooks_folder).resolve() == hook.parent.resolve():
            return None
        return hooks_path

    def _hook_file(self) -> Path:
        """In the repo's shared git folder, which every linked worktree reads; never in a core.hooksPath folder."""
        common_folder = git_output(self.runner, self.memory_root, "rev-parse", "--git-common-dir")
        return (self.memory_root / common_folder).resolve() / "hooks" / SCAN_HOOK_NAME

    def _write(self, hook: Path) -> None:
        """A whole hook or none: written beside it, made executable, then moved over it in one step."""
        hook.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary_name = tempfile.mkstemp(dir=hook.parent, prefix=f".{SCAN_HOOK_NAME}.")
        try:
            with os.fdopen(descriptor, "wb") as temporary_file:
                temporary_file.write(self.seed_hook.read_bytes())
            os.chmod(temporary_name, SCAN_HOOK_MODE)
            os.replace(temporary_name, hook)
        except BaseException:
            Path(temporary_name).unlink(missing_ok=True)
            raise


def is_kit_hook(hook: Path) -> bool:
    """A link is never the kit's: the kit does not write through one."""
    if hook.is_symlink() or not hook.is_file():
        return False
    hook_lines = hook.read_text(errors="replace").splitlines()
    return len(hook_lines) > MARKER_LINE_INDEX and hook_lines[MARKER_LINE_INDEX].startswith(KIT_HOOK_MARKER)
