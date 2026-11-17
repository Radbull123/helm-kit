"""A local-only git repo refuses every push through its own pre-push hook."""

from __future__ import annotations

from pathlib import Path

from helm_kit.runner import Runner, git_output

PUSH_HOOK_NAME = "pre-push"
PUSH_HOOK_MODE = 0o755
PUSH_REFUSAL_HOOK = """#!/bin/sh
# Written by helm-kit: this repository is local-only.
echo "{label}: pushing is disabled (local-only repository)." >&2
echo "Remove this hook only when the owner of the repository decides to share it." >&2
exit 1
"""


def refuse_pushes(runner: Runner, repo: Path, label: str) -> None:
    """Every push from this repo is refused; a pre-push hook that is already there is left alone.

    The hook goes into the repo's own git folder, never into a shared core.hooksPath folder.
    """
    hooks_folder = Path(git_output(runner, repo, "rev-parse", "--absolute-git-dir")) / "hooks"
    push_hook = hooks_folder / PUSH_HOOK_NAME
    if push_hook.exists():
        return
    hooks_folder.mkdir(parents=True, exist_ok=True)
    push_hook.write_text(PUSH_REFUSAL_HOOK.format(label=label))
    push_hook.chmod(PUSH_HOOK_MODE)
