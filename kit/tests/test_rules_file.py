"""The one file the kit copies into a project's `.claude/rules/`: whose it is, and when it is written and removed."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from pydantic import BaseModel

from helm_kit.report import Report
from kit.tests.helm_kit_runs import (
    CHANGED_RULES_TEXT,
    FIRST_RELEASE,
    INSTALL_OPTIONS,
    NEXT_RELEASE,
    RULES_FILE,
    RULES_TEXT,
    THIRD_RELEASE,
    SyncRefused,
    git_lines,
    install,
    project_files,
    release_files,
    run_helm_kit,
    tag_release,
    write_files,
)
from kit.tests.hook_runs import environment_exits_one

OWN_TEXT = "the project's own\n"


def a_tracked_claude_folder_with_its_own_rule(project: Path, environ: dict[str, str]) -> None:
    write_files(project, {".claude/rules/mine.md": OWN_TEXT})
    git_lines(project, environ, "add", ".claude")
    git_lines(project, environ, "commit", "--quiet", "-m", "own rules")


def no_claude_folder(project: Path, environ: dict[str, str]) -> None:
    pass


# Red when a move leaves the file, its text, its record or its exclude line behind, or the host repo sees it, or a
# release with other words is refused, or a move's steps name a rules file it did not write.
@pytest.mark.parametrize(
    "arrange",
    [a_tracked_claude_folder_with_its_own_rule, no_claude_folder],
    ids=["a tracked .claude with a rule of its own", "no .claude"],
)
def test_rules_file__when_the_project_moves_between_releases__then_it_holds_what_the_installed_one_ships(
    tmp_path, host_project, install_environ, arrange
):
    kit = tmp_path / "rules-kit"
    tag_release(kit, install_environ, release_files(rules=None), FIRST_RELEASE)
    tag_release(kit, install_environ, release_files(), NEXT_RELEASE)
    tag_release(kit, install_environ, release_files(rules=CHANGED_RULES_TEXT), THIRD_RELEASE)
    arrange(host_project, install_environ)
    installed = install(host_project, install_environ, kit, *INSTALL_OPTIONS, "--to", FIRST_RELEASE)
    assert installed.exit_code == 0, installed.text
    moves = (
        (("upgrade", "--to", NEXT_RELEASE), RULES_TEXT),
        (("rollback",), None),
        (("upgrade", "--to", NEXT_RELEASE), RULES_TEXT),
        (("upgrade",), CHANGED_RULES_TEXT),
    )
    for (command, *options), shipped in moves:
        shown = io.StringIO()
        argv = [command, "--project", str(host_project), *options]
        moved = run_helm_kit(argv, install_environ, kit, report=Report(shown))
        assert moved.exit_code == 0, moved.text
        assert (RULES_FILE.as_posix() in shown.getvalue()) is (shipped is not None), shown.getvalue()
        rules_file = host_project / RULES_FILE
        assert (rules_file.read_text() if rules_file.is_file() else None) == shipped, command
        record = json.loads((host_project / ".harness" / "install.json").read_text())
        assert record["rules_text"] == shipped
        assert (f"/{RULES_FILE.as_posix()}" in record["exclude_lines"]) is (shipped is not None)
        assert git_lines(host_project, install_environ, "status", "--porcelain") == []
    own_rule = host_project / ".claude" / "rules" / "mine.md"
    assert not own_rule.exists() or own_rule.read_text() == OWN_TEXT


class Refusable(BaseModel):
    """A command the kit must refuse, the path its refusal names and the fix it gives."""

    argv: list[str]
    named: Path
    fix: str


def an_install_over(named: Path, project: Path, fix: str) -> Refusable:
    return Refusable(argv=["install", "--project", str(project), *INSTALL_OPTIONS], named=named, fix=fix)


def an_upgrade_over_the_file(project: Path) -> Refusable:
    return Refusable(argv=["upgrade", "--project", str(project)], named=project / RULES_FILE, fix="delete this one")


def its_own_file_at_install(tmp_path: Path, project: Path, kit: Path, environ: dict[str, str]) -> Refusable:
    write_files(project, {RULES_FILE.as_posix(): OWN_TEXT})
    return an_install_over(project / RULES_FILE, project, "delete this one")


def an_edited_file_at_upgrade(tmp_path: Path, project: Path, kit: Path, environ: dict[str, str]) -> Refusable:
    assert install(project, environ, kit, *INSTALL_OPTIONS).exit_code == 0
    (project / RULES_FILE).write_text(OWN_TEXT)
    tag_release(kit, environ, release_files(rules=CHANGED_RULES_TEXT), NEXT_RELEASE)
    return an_upgrade_over_the_file(project)


def a_link_to_the_same_text_at_upgrade(
    tmp_path: Path, project: Path, kit: Path, environ: dict[str, str]
) -> Refusable:
    assert install(project, environ, kit, *INSTALL_OPTIONS).exit_code == 0
    shared = tmp_path / "shared.md"
    (project / RULES_FILE).rename(shared)
    (project / RULES_FILE).symlink_to(shared)
    return an_upgrade_over_the_file(project)


def a_linked_rules_folder_at_install(
    tmp_path: Path, project: Path, kit: Path, environ: dict[str, str]
) -> Refusable:
    shared = tmp_path / "shared-rules"
    shared.mkdir()
    (project / ".claude").mkdir()
    (project / ".claude" / "rules").symlink_to(shared)
    return an_install_over(project / ".claude" / "rules", project, "make it a folder")


# Red when the kit writes over or deletes a file it did not write, or writes through a link.
@pytest.mark.parametrize(
    "arrange",
    [
        its_own_file_at_install,
        an_edited_file_at_upgrade,
        a_link_to_the_same_text_at_upgrade,
        a_linked_rules_folder_at_install,
    ],
)
def test_rules_file__when_it_is_not_as_the_kit_wrote_it__then_the_command_is_refused_and_it_is_kept(
    tmp_path, host_project, released_kit, install_environ, arrange
):
    refusable = arrange(tmp_path, host_project, released_kit, install_environ)
    before = project_files(host_project)
    outcome = run_helm_kit(refusable.argv, install_environ, released_kit)
    assert outcome.exit_code == 2, outcome.text
    _, refusal = outcome.text.splitlines()
    assert str(refusable.named) in refusal and refusable.fix in refusal
    assert project_files(host_project) == before


class Survivor(BaseModel):
    """A file uninstall must leave, its text, and everything that then stands under `.claude/`."""

    file: Path
    text: str
    claude_paths: list[str]


def an_edit(tmp_path: Path, project: Path) -> Survivor:
    (project / RULES_FILE).write_text(OWN_TEXT)
    return Survivor(file=project / RULES_FILE, text=OWN_TEXT, claude_paths=["rules", "rules/helm-kit.md"])


def its_folder_turned_into_a_link(tmp_path: Path, project: Path) -> Survivor:
    shared = tmp_path / "shared-rules"
    (project / RULES_FILE).parent.rename(shared)
    (project / RULES_FILE).parent.symlink_to(shared)
    return Survivor(file=shared / RULES_FILE.name, text=RULES_TEXT, claude_paths=["rules"])


# Red when uninstall deletes a file somebody changed, or deletes through a link.
@pytest.mark.parametrize("arrange", [an_edit, its_folder_turned_into_a_link])
def test_rules_file__when_it_is_no_longer_the_kits__then_uninstall_leaves_it_and_nothing_else_of_the_kits(
    tmp_path, installed_host_project, released_kit, install_environ, arrange
):
    project = installed_host_project
    survivor = arrange(tmp_path, project)
    outcome = run_helm_kit(["uninstall", "--project", str(project)], install_environ, released_kit)
    assert outcome.exit_code == 0, outcome.text
    assert list(project_files(project / ".claude")) == survivor.claude_paths
    assert survivor.file.read_text() == survivor.text


# Red when upgrade at the installed release takes the wiring for applied without the file, or its last line leaves the
# file it wrote unnamed.
def test_rules_file__when_it_is_missing__then_upgrade_at_the_installed_release_writes_it_again(
    installed_host_project, released_kit, install_environ
):
    project = installed_host_project
    (project / RULES_FILE).unlink()
    outcome = run_helm_kit(["upgrade", "--project", str(project)], install_environ, released_kit)
    assert outcome.exit_code == 0, outcome.text
    assert (project / RULES_FILE).read_text() == RULES_TEXT
    assert RULES_FILE.as_posix() in outcome.text.splitlines()[-1], outcome.text


def as_an_older_helm_kit_left_it(project: Path) -> None:
    """No rules file, and a record that does not know of one."""
    (project / RULES_FILE).unlink()
    (project / RULES_FILE).parent.rmdir()
    record_file = project / ".harness" / "install.json"
    record = json.loads(record_file.read_text())
    del record["rules_text"]
    record["created_folders"].remove(".claude/rules")
    record["exclude_lines"].remove(f"/{RULES_FILE.as_posix()}")
    record_file.write_text(json.dumps(record, indent=2) + "\n")


def a_second_upgrade(project: Path, kit: Path, environ: dict[str, str]) -> None:
    repeated = run_helm_kit(["upgrade", "--project", str(project)], environ, kit)
    assert repeated.exit_code == 0, repeated.text


def nothing_in_between(project: Path, kit: Path, environ: dict[str, str]) -> None:
    pass


# Red when only the record says whose the file is: the failed run put the record back and the file stays.
@pytest.mark.parametrize("then", [a_second_upgrade, nothing_in_between])
def test_rules_file__when_an_upgrade_failed_after_writing_it__then_it_is_still_the_kits(
    installed_host_project, released_kit, install_environ, then
):
    project = installed_host_project
    as_an_older_helm_kit_left_it(project)
    environment_exits_one(project)
    failed = run_helm_kit(
        ["upgrade", "--project", str(project)], install_environ, released_kit, runner=SyncRefused(install_environ)
    )
    assert failed.exit_code == 1, failed.text
    assert (project / RULES_FILE).read_text() == RULES_TEXT
    then(project, released_kit, install_environ)
    uninstalled = run_helm_kit(["uninstall", "--project", str(project)], install_environ, released_kit)
    assert uninstalled.exit_code == 0, uninstalled.text
    assert not (project / RULES_FILE).exists()
