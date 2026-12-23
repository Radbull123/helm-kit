from collections.abc import Callable
from pathlib import Path

import pytest

from helm_kit.harness_clone import HarnessClone, LocalChanges
from helm_kit.kit_repo import KitRepo
from helm_kit.outcome import StepFailed
from helm_kit.runner import ToolRunner, git_output

from kit.tests.helm_kit_runs import REPOSITORY_ROOT, make_repo

JUNK_FILES = (".DS_Store", "hooks/.DS_Store", "hooks/__pycache__/memory_guard.cpython-312.pyc", ".venv/bin/python")
OWNER_EDIT = "the owner's work, not committed\n"


def test_local_changes__when_harness_holds_build_junk__then_only_other_untracked_files_count(tmp_path, git_environ):
    project = tmp_path / "project"
    harness = make_repo(project / "harness", git_environ, {".gitignore": (REPOSITORY_ROOT / ".gitignore").read_text()})
    for junk_file in JUNK_FILES:
        (harness / junk_file).parent.mkdir(parents=True, exist_ok=True)
        (harness / junk_file).write_text("")
    (harness / "notes.txt").write_text("the owner's\n")
    changes = HarnessClone(project, ToolRunner(git_environ)).local_changes()
    assert changes == LocalChanges(edited=(), untracked=("notes.txt",))


# `local_changes` is asked by every installed-project command, so test_upgrade.py holds it through each of them.
CLONE_CALLS: dict[str, Callable[[HarnessClone, KitRepo, str], object]] = {
    "rev-parse": lambda clone, kit, commit: clone.current_commit(),
    "fetch": lambda clone, kit, commit: clone.fetch_tags(kit),
    "checkout": lambda clone, kit, commit: clone.checkout(commit),
}


@pytest.mark.parametrize("call", CLONE_CALLS.values(), ids=CLONE_CALLS.keys())
def test_git__when_harness_is_not_a_repository_of_its_own__then_no_git_command_runs_in_the_one_around_it(
    tmp_path, git_environ, call
):
    """`harness/` is a plain folder of a host repository, as it is after its `.git` was deleted: git run there would
    read and move the host, so each call of the clone refuses and the host keeps its branch, its tags and its edit."""
    runner = ToolRunner(git_environ)
    kit = make_repo(tmp_path / "kit", git_environ, {"README.md": "kit\n"})
    git_output(runner, kit, "tag", "v2026.01.01.1")
    project = make_repo(tmp_path / "project", git_environ, {"README.md": "the owner's project\n", "harness/x": "x\n"})
    first = git_output(runner, project, "rev-parse", "HEAD")
    git_output(runner, project, "commit", "--quiet", "--allow-empty", "-m", "second")
    (project / "README.md").write_text(OWNER_EDIT)

    def host() -> tuple[str, ...]:
        return tuple(
            git_output(runner, project, *arguments)
            for arguments in (("rev-parse", "HEAD"), ("symbolic-ref", "HEAD"), ("tag", "--list"))
        )

    before = host()
    with pytest.raises(StepFailed) as refused:
        call(HarnessClone(project, runner), KitRepo(kit, runner), first)
    assert str(refused.value) == (
        f"{project}/harness is not a git repository of its own (git there answers for {project}), "
        "so helm-kit runs no git command in it"
    )
    assert host() == before
    assert (project / "README.md").read_text() == OWNER_EDIT
