"""upgrade, rollback, status, the release options and the undo as the owner runs them, on a kit of real releases.

What they write, refuse, print and undo is pinned by hand, so no change to the kit can alter any of it in someone else's
project unseen. Every expected line is written out by hand.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shlex
import shutil
from pathlib import Path

import pytest

from helm_kit.project_layout import PROJECT_FILE_PATH
from helm_kit.project_tools import FRONT_END_FOLDER, FRONT_END_LOCK
from helm_kit.report import Report
from helm_kit.runner import CommandResult, ToolRunner
from kit.tests.helm_kit_runs import (
    AUTO_COMPACT_UNIT,
    FIRST_RELEASE,
    INSTALL_OPTIONS,
    LOCKED_FOLDER_MODE,
    NEXT_RELEASE,
    PANE_QUESTION_FILE,
    RELEASE_PYPROJECT,
    THIRD_RELEASE,
    UNLOCKED_FOLDER_MODE,
    UNREMOVABLE_FOLDER,
    WORKSPACE_TABLE,
    DEFAULT_FRONT_END_PACKAGE,
    DEV_FRONT_END_PACKAGE,
    CommandOutcome,
    ExcludeFileIsAFolder,
    InterruptedAt,
    NodeAnswers,
    NpmCiFails,
    NPM_CI_NO_DNS,
    ScriptedNpmCi,
    NpmCiFailsAfterWriting,
    SyncRefused,
    commit_of,
    front_end_manifest,
    git_lines,
    install,
    make_repo,
    project_files,
    release_files,
    run_helm_kit,
    stand_on_release,
    tag_front_end_release,
    tag_release,
)
from kit.tests.hook_runs import EXITS_ONE, environment_python, give_environment

OWNER_EDIT = '{"permissions": {"allow": ["Bash(ls)"]}}\n'  # what the owner saves into the settings file mid-run
NEWER_PACKAGE = "newer-thing"  # the front end package of the later release in the front-end moves below
FORTY_ZEROS = "0" * 40
# Where a release with a front end has npm install its packages, inside the project.
PROJECT_NODE_MODULES = Path("harness") / "control_plane" / "web" / "node_modules"
# A file no npm writes, left in node_modules: `npm ci` removes the whole folder first, so any npm ci run takes it away.
LEFT_IN_NODE_MODULES = "left-by-the-test"
UNUSED_LOCK_TEXT = "{}\n"  # a lock no test's npm reads: the node refusal comes before npm
# A release that wires another hook than FIRST_RELEASE does, so an undo that left the wiring alone would show.
OTHER_HOOKS = {"SessionStart": [{"hooks": [{"type": "command", "command": "echo helm-start-two"}]}]}
# The two commits an upgrade leaves in the memory when it is undone after its STANDARD update, newest first.
UNDONE_STANDARD_COMMITS = ["Update the STANDARD files", "Update the STANDARD files"]
SECOND_STANDARD = release_files(standard="# STANDARD 2\n")
THIRD_STANDARD = release_files(standard="# STANDARD 3\n")


def upgrade(project: Path, environ: dict[str, str], kit: Path, *options: str) -> CommandOutcome:
    return run_helm_kit(["upgrade", "--project", str(project), *options], environ, kit)


def harness_head(project: Path, environ: dict[str, str]) -> str:
    return git_lines(project / "harness", environ, "rev-parse", "HEAD")[0]


def install_record(project: Path) -> dict[str, object]:
    return json.loads((project / ".harness" / "install.json").read_text())


def recorded_releases(project: Path) -> tuple[object, ...]:
    """The record's installed and previous releases as (tag, commit, tag, commit)."""
    record = install_record(project)
    return (record["installed_tag"], record["installed_commit"], record["previous_tag"], record["previous_commit"])


def memory_history(project: Path, environ: dict[str, str]) -> list[str]:
    """The memory repository's commit subjects, newest first."""
    return git_lines(project / "helm-memory", environ, "log", "--format=%s")


def without_environment(project: Path) -> None:
    """The harness's Python environment gone, so only a sync that really ran can bring it back."""
    shutil.rmtree(project / "harness" / ".venv")


def test_rollback__when_the_project_was_upgraded__then_it_returns_to_the_release_before(
    installed_host_project, released_kit, install_environ
):
    project = installed_host_project
    first = commit_of(released_kit, install_environ, FIRST_RELEASE)
    second = tag_release(released_kit, install_environ, SECOND_STANDARD, NEXT_RELEASE)
    without_environment(project)
    upgraded = upgrade(project, install_environ, released_kit)
    assert upgraded.exit_code == 0, upgraded.text
    assert harness_head(project, install_environ) == second
    assert recorded_releases(project) == (NEXT_RELEASE, second, FIRST_RELEASE, first)
    assert (project / "harness" / ".venv" / "pyvenv.cfg").is_file()
    without_environment(project)
    rolled_back = run_helm_kit(["rollback", "--project", str(project)], install_environ, released_kit)
    assert rolled_back.exit_code == 0, rolled_back.text
    assert harness_head(project, install_environ) == first
    assert recorded_releases(project) == (FIRST_RELEASE, first, NEXT_RELEASE, second)
    assert (project / "harness" / ".venv" / "pyvenv.cfg").is_file()


@pytest.mark.parametrize(
    ("command", "options", "lands_on", "stays"),
    [
        ("upgrade", (), NEXT_RELEASE, False),
        ("rollback", (), FIRST_RELEASE, False),
        ("upgrade", ("--to", FIRST_RELEASE), FIRST_RELEASE, True),
    ],
    ids=["upgrade", "rollback", "upgrade at the installed release"],
)
def test_command__when_the_release_it_lands_on_has_no_front_end__then_it_needs_no_node_or_npm(
    installed_host_project, released_kit, install_environ, command, options, lands_on, stays
):
    project = installed_host_project
    first = commit_of(released_kit, install_environ, FIRST_RELEASE)
    second = tag_release(released_kit, install_environ, SECOND_STANDARD, NEXT_RELEASE)
    if command == "rollback":
        assert upgrade(project, install_environ, released_kit).exit_code == 0
    before = project_files(project)
    no_node = NodeAnswers(install_environ, node_version=None, npm_present=False)

    landed = run_helm_kit(
        [command, "--project", str(project), *options], install_environ, released_kit, runner=no_node
    )

    assert landed.exit_code == 0, landed.text
    if stays:  # nothing moves here, so the head cannot tell a skipped repair from one that ran
        assert landed.text == f"{project} is already at {FIRST_RELEASE} ({first})"
        assert project_files(project) == before
    else:
        assert harness_head(project, install_environ) == {FIRST_RELEASE: first, NEXT_RELEASE: second}[lands_on]


def stand_before_an_upgrade_to_a_front_end(host_project, released_kit, install_environ, front_end_release):
    assert install(host_project, install_environ, released_kit, *INSTALL_OPTIONS).exit_code == 0
    tag_release(released_kit, install_environ, front_end_release, NEXT_RELEASE)


def stand_before_a_rollback_to_a_front_end(host_project, released_kit, install_environ, front_end_release):
    tag_release(released_kit, install_environ, front_end_release, NEXT_RELEASE)
    assert install(host_project, install_environ, released_kit, *INSTALL_OPTIONS).exit_code == 0
    tag_release(released_kit, install_environ, release_files(standard="# STANDARD 3\n"), THIRD_RELEASE)
    assert upgrade(host_project, install_environ, released_kit).exit_code == 0


def stand_on_a_front_end_release_without_its_packages(host_project, released_kit, install_environ, front_end_release):
    """As an older helm-kit left it: the release is checked out and recorded, and `npm ci` never ran."""
    assert install(host_project, install_environ, released_kit, *INSTALL_OPTIONS).exit_code == 0
    lock = {f"{FRONT_END_FOLDER}/{FRONT_END_LOCK}": UNUSED_LOCK_TEXT}
    stand_on_release(host_project, released_kit, install_environ, {**front_end_release, **lock}, NEXT_RELEASE)


@pytest.mark.parametrize(
    ("command", "stand_before_the_command"),
    [
        ("upgrade", stand_before_an_upgrade_to_a_front_end),
        ("rollback", stand_before_a_rollback_to_a_front_end),
        ("upgrade", stand_on_a_front_end_release_without_its_packages),
    ],
    ids=["upgrade", "rollback", "upgrade at the installed release"],
)
def test_command__when_node_is_outside_the_range_of_a_front_end_it_would_install__then_refused_before_writing(
    host_project, released_kit, install_environ, command, stand_before_the_command
):
    front_end_release = {**release_files(standard="# STANDARD 2\n"), **front_end_manifest()}
    stand_before_the_command(host_project, released_kit, install_environ, front_end_release)
    before = project_files(host_project)
    outdated_node = NodeAnswers(install_environ, node_version="20.18.9")

    refused = run_helm_kit(
        [command, "--project", str(host_project)], install_environ, released_kit, runner=outdated_node
    )

    assert refused.exit_code == 2, refused.text
    assert f"node on PATH is 20.18.9; release {NEXT_RELEASE} needs node" in refused.text
    assert "install Node.js ^20.19.0 || >=22.12.0" in refused.text
    assert project_files(host_project) == before


@pytest.mark.front_end
def test_rollback__when_the_release_before_has_another_front_end__then_its_packages_replace_the_newer_ones(
    host_project, released_kit, install_environ
):
    tag_front_end_release(released_kit, install_environ, NEXT_RELEASE, standard="# STANDARD 2\n")
    assert install(host_project, install_environ, released_kit, *INSTALL_OPTIONS).exit_code == 0
    tag_front_end_release(released_kit, install_environ, THIRD_RELEASE, package=NEWER_PACKAGE, standard="# STANDARD 3\n")
    assert upgrade(host_project, install_environ, released_kit).exit_code == 0
    assert (host_project / PROJECT_NODE_MODULES / NEWER_PACKAGE).is_dir()

    rolled_back = run_helm_kit(["rollback", "--project", str(host_project)], install_environ, released_kit)

    assert rolled_back.exit_code == 0, rolled_back.text
    assert (host_project / PROJECT_NODE_MODULES / DEFAULT_FRONT_END_PACKAGE / "package.json").is_file()
    assert not (host_project / PROJECT_NODE_MODULES / NEWER_PACKAGE).exists()


@pytest.mark.front_end
def test_upgrade__when_it_is_undone__then_the_packages_are_those_of_the_release_it_went_back_to(
    host_project, released_kit, install_environ
):
    tag_front_end_release(released_kit, install_environ, NEXT_RELEASE, standard="# STANDARD 2\n")
    assert install(host_project, install_environ, released_kit, *INSTALL_OPTIONS).exit_code == 0
    tag_front_end_release(
        released_kit, install_environ, THIRD_RELEASE, package=NEWER_PACKAGE, doctor_problems=1, standard="# STANDARD 3\n"
    )

    undone = upgrade(host_project, install_environ, released_kit)

    assert undone.exit_code == 1, undone.text
    assert (host_project / PROJECT_NODE_MODULES / DEFAULT_FRONT_END_PACKAGE / "package.json").is_file()
    assert not (host_project / PROJECT_NODE_MODULES / NEWER_PACKAGE).exists()


def test_upgrade__when_doctor_finds_more_problems__then_it_is_undone(
    installed_host_project, released_kit, install_environ
):
    project = installed_host_project
    first = commit_of(released_kit, install_environ, FIRST_RELEASE)
    failing = release_files(doctor_problems=1, standard="# STANDARD 2\n", hooks=OTHER_HOOKS)
    tag_release(released_kit, install_environ, failing, NEXT_RELEASE)
    record_before = (project / ".harness" / "install.json").read_bytes()
    settings_before = (project / ".claude" / "settings.local.json").read_bytes()
    history_before = memory_history(project, install_environ)
    shown = io.StringIO()
    outcome = run_helm_kit(
        ["upgrade", "--project", str(project)], install_environ, released_kit, report=Report(shown)
    )
    assert outcome.exit_code == 1, outcome.text
    assert outcome.text.splitlines()[:2] == [
        "upgrade undone: step 'doctor' failed: harness doctor reports 1 problem(s), 0 before",
        f"{project}/harness is back at {FIRST_RELEASE} ({first})",
    ]
    assert shown.getvalue().splitlines()[-1] == "↩ undo          harness/ is back at v2026.01.01.1"
    assert harness_head(project, install_environ) == first
    assert (project / ".harness" / "install.json").read_bytes() == record_before
    assert (project / ".claude" / "settings.local.json").read_bytes() == settings_before
    assert (project / "helm-memory" / "STANDARD.md").read_text() == "# STANDARD 1\n"
    # The undo restores the file by a commit of its own, so the history keeps the way forward and the way back.
    assert memory_history(project, install_environ) == [*UNDONE_STANDARD_COMMITS, *history_before]


class UndoCheckoutRefused(ToolRunner):
    """git refuses the second checkout, the undo's, as it does when it cannot write the index."""

    checkouts = 0

    def run(self, command, *arguments, **options):
        if "checkout" in [str(word) for word in command]:
            self.checkouts += 1
            if self.checkouts == 2:
                return CommandResult(128, "", "fatal: unable to write new index file\n")
        return super().run(command, *arguments, **options)


def test_upgrade__when_its_undo_cannot_check_out_the_release_before__then_it_says_so_and_never_says_back_at(
    installed_host_project, released_kit, install_environ
):
    project = installed_host_project
    first = commit_of(released_kit, install_environ, FIRST_RELEASE)
    second = tag_release(released_kit, install_environ, release_files(doctor_problems=1), NEXT_RELEASE)
    runner = UndoCheckoutRefused(install_environ)
    outcome = run_helm_kit(["upgrade", "--project", str(project)], install_environ, released_kit, runner=runner)
    assert (outcome.exit_code, outcome.text.splitlines()) == (
        1,
        [
            "upgrade undone: step 'doctor' failed: harness doctor reports 1 problem(s), 0 before",
            "the undo could not put everything back:",
            "while undoing: step 'release' failed: git -c advice.detachedHead=false checkout --quiet --detach "
            f"{first} failed in {project}/harness: fatal: unable to write new index file",
        ],
    )
    assert harness_head(project, install_environ) == second


def moves_from_a_pane_that_serves(
    verb: str, served_before: bool, project: Path, kit: Path, environ: dict[str, str]
) -> tuple[str, str]:
    """Sets the case up and returns the commit the harness stays on if the move is undone and the one it moves to.

    Two switches of the fixture's harness make it: a release that says it cannot serve, and a marker file in the
    project that makes every release say so. An upgrade goes to a release that cannot serve (or, with the marker, to one
    that could). A rollback has to stand on a release that serves with the marker gone and go back to one that cannot,
    so the project is walked there with the marker in place.
    """
    first = commit_of(kit, environ, FIRST_RELEASE)
    if verb == "upgrade":
        if not served_before:
            (project / "pane-cannot-serve").write_text("")
        second = tag_release(
            kit, environ, release_files(standard="# STANDARD 2\n", pane_serves=not served_before), NEXT_RELEASE
        )
        return first, second
    (project / "pane-cannot-serve").write_text("")
    second = tag_release(kit, environ, release_files(standard="# STANDARD 2\n", pane_serves=False), NEXT_RELEASE)
    third = tag_release(kit, environ, release_files(standard="# STANDARD 3\n"), THIRD_RELEASE)
    for tag in (NEXT_RELEASE, THIRD_RELEASE):
        moved = upgrade(project, environ, kit, "--to", tag)
        assert moved.exit_code == 0, moved.text
    (project / "pane-cannot-serve").unlink()
    return third, second


@pytest.mark.parametrize(
    ("verb", "served_before"),
    [("upgrade", True), ("upgrade", False), ("rollback", True)],
    ids=["an upgrade, it served before", "an upgrade, it did not serve before", "a rollback, it served before"],
)
def test_upgrade__when_the_control_plane_does_not_serve_after__then_it_is_undone_only_if_it_served_before(
    installed_host_project, released_kit, install_environ, verb, served_before
):
    """The fixture's harness is a stand-in: a release whose harness says it cannot serve, or a project file that makes
    it say so before the move. A pane that could not serve before is not made worse by one that cannot after, the same
    rule as doctor's problem count, for a rollback as for an upgrade."""
    project = installed_host_project
    stays, moves = moves_from_a_pane_that_serves(verb, served_before, project, released_kit, install_environ)
    record_before = (project / ".harness" / "install.json").read_bytes()
    shown = io.StringIO()
    outcome = run_helm_kit([verb, "--project", str(project)], install_environ, released_kit, report=Report(shown))
    if served_before:
        assert outcome.exit_code == 1, outcome.text
        first_line = outcome.text.splitlines()[0]
        assert first_line.startswith(f"{verb} undone: step 'control plane' failed: ")
        assert (
            f"the control plane served before the {verb} and cannot serve now: the stand-in was told it cannot"
            in first_line
        )
        assert harness_head(project, install_environ) == stays
        assert (project / ".harness" / "install.json").read_bytes() == record_before
    else:
        assert outcome.exit_code == 0, outcome.text
        assert (
            "! control plane cannot serve, as before the upgrade: the stand-in was told it cannot"
            in shown.getvalue().splitlines()
        )
        assert harness_head(project, install_environ) == moves
        assert install_record(project)["installed_tag"] == NEXT_RELEASE


def test_upgrade__when_it_is_undone__then_the_wiring_of_the_release_it_returns_to_is_restored_whatever_it_lacks(
    installed_host_project, released_kit, install_environ
):
    """The project stands on a release cut before this stage, which has no workspace table and no pane question.

    There is no way to install such a release now, so the project is made to stand on one: FIRST_RELEASE is installed,
    then NEXT_RELEASE, tagged without those two things and wiring the same hooks, is checked out in `harness/` and
    written into the install record, as an older helm-kit would have left it. THIRD_RELEASE wires other hooks and
    fails at doctor."""
    project = installed_host_project
    without_table = RELEASE_PYPROJECT.replace(WORKSPACE_TABLE, "")
    (released_kit / PANE_QUESTION_FILE).unlink()
    old_files = {**release_files(), "pyproject.toml": without_table}
    del old_files[PANE_QUESTION_FILE]
    old = stand_on_release(project, released_kit, install_environ, old_files, NEXT_RELEASE)
    failing = release_files(doctor_problems=1, standard="# STANDARD 3\n", hooks=OTHER_HOOKS)
    tag_release(released_kit, install_environ, failing, THIRD_RELEASE)
    settings_before = (project / ".claude" / "settings.local.json").read_bytes()
    shown = io.StringIO()
    outcome = run_helm_kit(
        ["upgrade", "--project", str(project)], install_environ, released_kit, report=Report(shown)
    )
    assert outcome.exit_code == 1, outcome.text
    assert outcome.text.splitlines()[:2] == [
        "upgrade undone: step 'doctor' failed: harness doctor reports 1 problem(s), 0 before",
        f"{project}/harness is back at {NEXT_RELEASE} ({old})",
    ]
    # Not the release the project was installed from, so a tag taken from anywhere but the one it stood on shows.
    assert shown.getvalue().splitlines()[-1] == "↩ undo          harness/ is back at v2026.01.01.2"
    assert "while undoing" not in outcome.text
    assert harness_head(project, install_environ) == old
    assert (project / ".claude" / "settings.local.json").read_bytes() == settings_before


def test_upgrade__when_uv_refuses_while_undoing__then_one_line_names_the_rebuild(
    tmp_path, released_kit, install_environ
):
    """The folder has a space in its name, so the advice must quote it to be run as written."""
    project = make_repo(tmp_path / "my project", install_environ, {"README.md": "the owner's project\n"})
    assert install(project, install_environ, released_kit, *INSTALL_OPTIONS).exit_code == 0
    first = commit_of(released_kit, install_environ, FIRST_RELEASE)
    tag_release(released_kit, install_environ, SECOND_STANDARD, NEXT_RELEASE)
    shown = io.StringIO()
    outcome = run_helm_kit(
        ["upgrade", "--project", str(project)],
        install_environ,
        released_kit,
        runner=SyncRefused(install_environ),
        report=Report(shown),
    )
    assert outcome.exit_code == 1, outcome.text
    assert shown.getvalue().splitlines()[-1] == "↩ undo          1 part(s) could not be put back; they are listed below"
    assert harness_head(project, install_environ) == first
    rebuild_lines = [
        line for line in outcome.text.splitlines() if line.startswith("uv could not rebuild the Python environment of ")
    ]
    assert len(rebuild_lines) == 1
    harness = project / "harness"
    for fact in (str(harness), FIRST_RELEASE, "install a uv in that range"):
        assert fact in rebuild_lines[0]
    advice = rebuild_lines[0].split("rebuild it once the cause above is fixed: ")[1]
    assert shlex.split(advice) == ["cd", str(harness), "&&", "uv", "sync", "--locked"]
    assert "))" not in rebuild_lines[0]


@pytest.mark.front_end
def test_upgrade__when_its_undo_cannot_rebuild_the_old_front_end__then_a_note_gives_the_npm_ci_to_run(
    tmp_path, released_kit, install_environ
):
    """The project stands on a front-end release; the next release has none and a worse doctor, so the upgrade is
    undone, and the undo's npm ci for the old release fails. The folder has a space in its name, so the advice must
    quote it to be run as written."""
    host_project = make_repo(tmp_path / "my project", install_environ, {"README.md": "the owner's project\n"})
    tag_front_end_release(released_kit, install_environ, NEXT_RELEASE, standard="# STANDARD 2\n")
    assert install(host_project, install_environ, released_kit, *INSTALL_OPTIONS).exit_code == 0
    shutil.rmtree(released_kit / "control_plane" / "web")
    tag_release(released_kit, install_environ, release_files(doctor_problems=1, standard="# STANDARD 3\n"), THIRD_RELEASE)
    harness = host_project / "harness"

    outcome = run_helm_kit(
        ["upgrade", "--project", str(host_project)], install_environ, released_kit, runner=NpmCiFails(install_environ)
    )

    assert outcome.exit_code == 1, outcome.text
    assert (
        f"npm could not reinstall the Control Plane's front end of {harness} for {NEXT_RELEASE} while undoing"
        in outcome.text
    )
    assert (
        f"cd '{harness}/control_plane/web' && npm ci --omit=dev --include=prod --no-dev --no-also --production --ignore-scripts --prefer-offline --no-audit --no-fund"
        in outcome.text
    )
    assert harness_head(host_project, install_environ) == commit_of(released_kit, install_environ, NEXT_RELEASE)


@pytest.mark.front_end
def test_upgrade__when_the_next_release_has_a_lock__then_harness_holds_its_locked_packages(
    host_project, released_kit, install_environ
):
    assert install(host_project, install_environ, released_kit, *INSTALL_OPTIONS).exit_code == 0
    tag_front_end_release(released_kit, install_environ, NEXT_RELEASE, standard="# STANDARD 2\n")

    moved = upgrade(host_project, install_environ, released_kit)

    assert moved.exit_code == 0, moved.text
    assert (host_project / PROJECT_NODE_MODULES / "local-thing" / "package.json").is_file()


def stand_before_an_upgrade_that_drops_the_front_end(host_project, released_kit, install_environ) -> None:
    """A project on a release with a front end, and a later release without one, so its upgrade drops the front end."""
    tag_front_end_release(released_kit, install_environ, NEXT_RELEASE, standard="# STANDARD 2\n")
    assert install(host_project, install_environ, released_kit, *INSTALL_OPTIONS).exit_code == 0
    shutil.rmtree(released_kit / "control_plane" / "web")
    tag_release(released_kit, install_environ, release_files(standard="# STANDARD 3\n"), THIRD_RELEASE)


def stand_before_an_upgrade_that_is_undone(host_project, released_kit, install_environ) -> None:
    """FIRST_RELEASE has no front end; the next release has one and a worse doctor, so its upgrade is undone."""
    assert install(host_project, install_environ, released_kit, *INSTALL_OPTIONS).exit_code == 0
    tag_front_end_release(released_kit, install_environ, NEXT_RELEASE, doctor_problems=1)


@pytest.mark.front_end
@pytest.mark.parametrize(
    ("stand_before_the_upgrade", "exit_code"),
    [(stand_before_an_upgrade_that_drops_the_front_end, 0), (stand_before_an_upgrade_that_is_undone, 1)],
    ids=["an upgrade to it", "an undone upgrade back to it"],
)
def test_move__when_it_lands_on_a_release_without_a_front_end__then_no_node_modules_is_left(
    host_project, released_kit, install_environ, stand_before_the_upgrade, exit_code
):
    stand_before_the_upgrade(host_project, released_kit, install_environ)

    moved = upgrade(host_project, install_environ, released_kit)

    assert moved.exit_code == exit_code, moved.text
    assert not (host_project / PROJECT_NODE_MODULES).exists()
    status = run_helm_kit(["status", "--project", str(host_project)], install_environ, released_kit)
    assert "untracked files: none" in status.text.splitlines()


@pytest.mark.front_end
@pytest.mark.skipif(os.geteuid() == 0, reason="root removes a folder whatever its mode, so nothing is unremovable")
def test_rollback__when_the_front_end_removal_fails__then_the_move_is_undone_to_the_release_it_stood_on(
    installed_host_project, released_kit, install_environ
):
    project = installed_host_project
    front_end_commit = tag_front_end_release(released_kit, install_environ, NEXT_RELEASE, hooks=OTHER_HOOKS)
    assert upgrade(project, install_environ, released_kit).exit_code == 0
    record_before = (project / ".harness" / "install.json").read_bytes()
    settings_before = (project / ".claude" / "settings.local.json").read_bytes()
    unremovable = project / PROJECT_NODE_MODULES / UNREMOVABLE_FOLDER
    unremovable.mkdir()
    (unremovable / "held").write_text("")
    unremovable.chmod(LOCKED_FOLDER_MODE)
    try:
        outcome = run_helm_kit(["rollback", "--project", str(project)], install_environ, released_kit)
    finally:
        with contextlib.suppress(FileNotFoundError):
            unremovable.chmod(UNLOCKED_FOLDER_MODE)

    assert outcome.exit_code == 1, outcome.text
    first_line = outcome.text.splitlines()[0]
    assert first_line.startswith("rollback undone: step 'front end' failed: this release has no front end, but")
    advice = first_line.split("remove it with: ")[1]
    assert shlex.split(advice) == ["rm", "-rf", str(project / PROJECT_NODE_MODULES)]
    assert harness_head(project, install_environ) == front_end_commit
    assert (project / ".harness" / "install.json").read_bytes() == record_before
    assert (project / ".claude" / "settings.local.json").read_bytes() == settings_before


@pytest.mark.front_end
def test_upgrade__when_only_the_project_file_changed_at_a_release_with_a_front_end__then_its_packages_are_left_as_they_are(
    host_project, released_kit, install_environ
):
    tag_front_end_release(
        released_kit, install_environ, NEXT_RELEASE, auto_compact=AUTO_COMPACT_UNIT, standard="# STANDARD 2\n"
    )
    assert install(host_project, install_environ, released_kit, *INSTALL_OPTIONS).exit_code == 0
    (host_project / PROJECT_NODE_MODULES / LEFT_IN_NODE_MODULES).write_text("")
    packages_before = project_files(host_project / PROJECT_NODE_MODULES)
    project_file = host_project / PROJECT_FILE_PATH
    project_file.write_text(json.dumps({**json.loads(project_file.read_text()), "auto_compact": {"enabled": False}}))

    applied = upgrade(host_project, install_environ, released_kit)

    assert applied.exit_code == 0, applied.text
    assert ".harness/project.json applied: auto-compact off" in applied.text
    assert project_files(host_project / PROJECT_NODE_MODULES) == packages_before


@pytest.mark.front_end
def test_upgrade__when_the_installed_front_end_release_has_no_packages__then_it_installs_them(
    host_project, released_kit, install_environ
):
    tag_front_end_release(released_kit, install_environ, NEXT_RELEASE)
    assert install(host_project, install_environ, released_kit, *INSTALL_OPTIONS).exit_code == 0
    shutil.rmtree(host_project / PROJECT_NODE_MODULES)
    shown = io.StringIO()

    repaired = run_helm_kit(
        ["upgrade", "--project", str(host_project)], install_environ, released_kit, report=Report(shown)
    )

    assert repaired.exit_code == 0, repaired.text
    assert repaired.text.startswith(f"{host_project} is already at {NEXT_RELEASE} (")
    assert str(host_project / PROJECT_NODE_MODULES) in repaired.text
    assert (host_project / PROJECT_NODE_MODULES / DEFAULT_FRONT_END_PACKAGE / "package.json").is_file()
    assert not (host_project / PROJECT_NODE_MODULES / DEV_FRONT_END_PACKAGE).exists()
    front_end_line = next(line for line in shown.getvalue().splitlines() if line.startswith("✓ front end"))
    assert front_end_line.endswith("1 package(s) from control_plane/web/package-lock.json")
    packages_after_repair = project_files(host_project / PROJECT_NODE_MODULES)
    again_shown = io.StringIO()
    again = run_helm_kit(
        ["upgrade", "--project", str(host_project)], install_environ, released_kit, report=Report(again_shown)
    )
    assert again.text == f"{host_project} is already at {NEXT_RELEASE} ({commit_of(released_kit, install_environ, NEXT_RELEASE)})"
    assert "front end" not in again_shown.getvalue()
    assert project_files(host_project / PROJECT_NODE_MODULES) == packages_after_repair


@pytest.mark.front_end
def test_upgrade__when_the_wiring_and_the_front_end_both_need_applying__then_one_run_does_both_wiring_first(
    host_project, released_kit, install_environ
):
    tag_front_end_release(
        released_kit, install_environ, NEXT_RELEASE, auto_compact=AUTO_COMPACT_UNIT, standard="# STANDARD 2\n"
    )
    assert install(host_project, install_environ, released_kit, *INSTALL_OPTIONS).exit_code == 0
    shutil.rmtree(host_project / PROJECT_NODE_MODULES)
    project_file = host_project / PROJECT_FILE_PATH
    project_file.write_text(json.dumps({**json.loads(project_file.read_text()), "auto_compact": {"enabled": False}}))
    shown = io.StringIO()

    applied = run_helm_kit(
        ["upgrade", "--project", str(host_project)], install_environ, released_kit, report=Report(shown)
    )

    assert applied.exit_code == 0, applied.text
    report_lines = shown.getvalue().splitlines()
    hooks_position, front_end_position = (
        next(position for position, line in enumerate(report_lines) if line.startswith(f"✓ {label}"))
        for label in ("hooks", "front end")
    )
    assert hooks_position < front_end_position
    wiring_fact, front_end_fact = ".harness/project.json applied: auto-compact off", str(host_project / PROJECT_NODE_MODULES)
    assert applied.text.index(wiring_fact) < applied.text.index(front_end_fact)
    assert (host_project / PROJECT_NODE_MODULES / DEFAULT_FRONT_END_PACKAGE / "package.json").is_file()


def stand_before_a_repair(host_project, released_kit, install_environ) -> None:
    """The project stands on a front-end release with no node_modules."""
    front_end_release = {**release_files(standard="# STANDARD 2\n"), **front_end_manifest()}
    stand_on_a_front_end_release_without_its_packages(host_project, released_kit, install_environ, front_end_release)


def test_upgrade__when_the_repair_of_the_front_end_fails__then_the_project_is_as_it_was(
    host_project, released_kit, install_environ
):
    stand_before_a_repair(host_project, released_kit, install_environ)
    before = project_files(host_project)

    outcome = run_helm_kit(
        ["upgrade", "--project", str(host_project)], install_environ, released_kit,
        runner=NpmCiFailsAfterWriting(install_environ),
    )

    assert outcome.exit_code == 1, outcome.text
    first_line = outcome.text.splitlines()[0]
    assert first_line.startswith(
        "upgrade failed: step 'front end' failed: the Control Plane's front end could not be installed: npm ci failed in"
    )
    assert "npm error code ENOTFOUND" in first_line
    assert str(host_project / PROJECT_NODE_MODULES) in outcome.text.splitlines()[-1]
    assert project_files(host_project) == before


@pytest.mark.skipif(os.geteuid() == 0, reason="root removes a folder whatever its mode, so nothing is unremovable")
def test_upgrade__when_the_undo_of_the_repair_cannot_remove_what_npm_left__then_the_output_names_the_folder_and_the_rm(
    tmp_path, released_kit, install_environ
):
    host_project = make_repo(tmp_path / "my project", install_environ, {"README.md": "the owner's project\n"})
    stand_before_a_repair(host_project, released_kit, install_environ)
    node_modules = host_project / PROJECT_NODE_MODULES
    try:
        outcome = run_helm_kit(
            ["upgrade", "--project", str(host_project)], install_environ, released_kit,
            runner=NpmCiFailsAfterWriting(install_environ, unremovable=True),
        )
    finally:
        with contextlib.suppress(FileNotFoundError):
            (node_modules / UNREMOVABLE_FOLDER).chmod(UNLOCKED_FOLDER_MODE)

    assert outcome.exit_code == 1, outcome.text
    lines = outcome.text.splitlines()
    assert lines[0].startswith("upgrade failed: step 'front end' failed:")
    assert "the undo could not put everything back:" in lines
    note = next(line for line in lines if "remove it with: rm -rf " in line)
    assert note.startswith(f"{node_modules} could not be removed")
    advice = note.split("remove it with: ")[1]
    assert shlex.split(advice) == ["rm", "-rf", str(node_modules)]


class NpmCiFailsAfterAnEditOf(ScriptedNpmCi):
    """The owner edits a file while `npm ci` runs, and `npm ci` then fails as it does with no network."""

    def __init__(self, environ: dict[str, str], edited_file: Path) -> None:
        super().__init__(environ)
        self.edited_file = edited_file

    def answer_npm_ci(self, web: Path) -> CommandResult:
        self.edited_file.write_text(OWNER_EDIT)
        return NPM_CI_NO_DNS


def test_upgrade__when_the_repair_of_the_front_end_fails__then_a_settings_edit_made_meanwhile_is_kept(
    host_project, released_kit, install_environ
):
    stand_before_a_repair(host_project, released_kit, install_environ)
    settings_file = host_project / ".claude" / "settings.local.json"

    outcome = run_helm_kit(
        ["upgrade", "--project", str(host_project)], install_environ, released_kit,
        runner=NpmCiFailsAfterAnEditOf(install_environ, settings_file),
    )

    assert outcome.exit_code == 1, outcome.text
    assert settings_file.read_text() == OWNER_EDIT
    assert "the settings file and the install record are as they were" not in outcome.text


@pytest.mark.front_end
def test_upgrade__when_the_wiring_step_fails_and_node_modules_was_already_there__then_it_is_not_removed(
    host_project, released_kit, install_environ
):
    tag_front_end_release(
        released_kit, install_environ, NEXT_RELEASE, auto_compact=AUTO_COMPACT_UNIT, standard="# STANDARD 2\n"
    )
    assert install(host_project, install_environ, released_kit, *INSTALL_OPTIONS).exit_code == 0
    (host_project / PROJECT_NODE_MODULES / LEFT_IN_NODE_MODULES).write_text("")
    packages_before = project_files(host_project / PROJECT_NODE_MODULES)
    project_file = host_project / PROJECT_FILE_PATH
    project_file.write_text(json.dumps({**json.loads(project_file.read_text()), "auto_compact": {"enabled": False}}))

    outcome = run_helm_kit(
        ["upgrade", "--project", str(host_project)], install_environ, released_kit,
        runner=ExcludeFileIsAFolder(install_environ),
    )

    assert outcome.exit_code == 1, outcome.text
    assert project_files(host_project / PROJECT_NODE_MODULES) == packages_before


def release_to_install_by_name(
    project: Path, kit: Path, environ: dict[str, str], second: str
) -> tuple[list[CommandOutcome], str]:
    outcome = install(project, environ, kit, *INSTALL_OPTIONS, "--to", FIRST_RELEASE)
    return [outcome], commit_of(kit, environ, FIRST_RELEASE)


def release_to_install_by_name_and_commit(
    project: Path, kit: Path, environ: dict[str, str], second: str
) -> tuple[list[CommandOutcome], str]:
    outcome = install(project, environ, kit, *INSTALL_OPTIONS, "--to", NEXT_RELEASE, "--expect", second)
    return [outcome], second


def release_to_upgrade_by_name_and_commit(
    project: Path, kit: Path, environ: dict[str, str], second: str
) -> tuple[list[CommandOutcome], str]:
    installed = install(project, environ, kit, *INSTALL_OPTIONS, "--to", FIRST_RELEASE)
    upgraded = upgrade(project, environ, kit, "--to", NEXT_RELEASE, "--expect", second)
    return [installed, upgraded], second


@pytest.mark.parametrize(
    "case",
    [release_to_install_by_name, release_to_install_by_name_and_commit, release_to_upgrade_by_name_and_commit],
    ids=["install --to", "install --to --expect", "upgrade --to --expect"],
)
def test_release_choice__when_to_and_expect_name_a_release__then_that_release_is_installed(
    host_project, released_kit, install_environ, case
):
    second = tag_release(released_kit, install_environ, SECOND_STANDARD, NEXT_RELEASE)
    tag_release(released_kit, install_environ, THIRD_STANDARD, THIRD_RELEASE)
    outcomes, named_commit = case(host_project, released_kit, install_environ, second)
    assert [outcome.exit_code for outcome in outcomes] == [0] * len(outcomes), [outcome.text for outcome in outcomes]
    assert harness_head(host_project, install_environ) == named_commit


def refused_unknown_tag(project: Path, kit: Path, environ: dict[str, str]) -> tuple[list[str], str]:
    tag_release(kit, environ, SECOND_STANDARD, NEXT_RELEASE)
    return ["install", *INSTALL_OPTIONS, "--to", "v2026.01.01.9"], f"the kit {kit} has no release tag v2026.01.01.9"


def refused_wrong_expect_on_install(project: Path, kit: Path, environ: dict[str, str]) -> tuple[list[str], str]:
    second = tag_release(kit, environ, SECOND_STANDARD, NEXT_RELEASE)
    line = f"--expect {FORTY_ZEROS} is not the commit of {NEXT_RELEASE}, which is {second}"
    return ["install", *INSTALL_OPTIONS, "--expect", FORTY_ZEROS], line


def refused_wrong_expect_on_upgrade(project: Path, kit: Path, environ: dict[str, str]) -> tuple[list[str], str]:
    installed = install(project, environ, kit, *INSTALL_OPTIONS)
    assert installed.exit_code == 0, installed.text
    second = tag_release(kit, environ, SECOND_STANDARD, NEXT_RELEASE)
    line = f"--expect {FORTY_ZEROS} is not the commit of {NEXT_RELEASE}, which is {second}"
    return ["upgrade", "--expect", FORTY_ZEROS], line


def refused_older_release_on_upgrade(project: Path, kit: Path, environ: dict[str, str]) -> tuple[list[str], str]:
    tag_release(kit, environ, SECOND_STANDARD, NEXT_RELEASE)
    installed = install(project, environ, kit, *INSTALL_OPTIONS)
    assert installed.exit_code == 0, installed.text
    line = f"{FIRST_RELEASE} is older than the installed {NEXT_RELEASE}; helm-kit rollback is the way back"
    return ["upgrade", "--to", FIRST_RELEASE], line


@pytest.mark.parametrize(
    "case",
    [
        refused_unknown_tag,
        refused_wrong_expect_on_install,
        refused_wrong_expect_on_upgrade,
        refused_older_release_on_upgrade,
    ],
    ids=["unknown tag", "wrong expect, install", "wrong expect, upgrade", "older for upgrade"],
)
def test_release_choice__when_to_or_expect_cannot_be_met__then_refused_before_writing(
    host_project, released_kit, install_environ, case
):
    options, line = case(host_project, released_kit, install_environ)
    before = project_files(host_project)
    outcome = run_helm_kit([options[0], "--project", str(host_project), *options[1:]], install_environ, released_kit)
    assert (outcome.exit_code, outcome.text) == (2, "refused:\n- " + line)
    assert project_files(host_project) == before


def test_status__when_a_project_is_installed__then_it_names_its_release_profile_memory_and_settings(
    host_project, released_kit, install_environ
):
    """Installs for itself, with a memory folder that is not the default, so a status that dropped the project file's
    memory_dir would name helm-memory and show."""
    project = host_project
    installed = install(project, install_environ, released_kit, *INSTALL_OPTIONS, "--memory-dir", "project-memory")
    assert installed.exit_code == 0, installed.text
    first = commit_of(released_kit, install_environ, FIRST_RELEASE)
    second = tag_release(released_kit, install_environ, SECOND_STANDARD, NEXT_RELEASE)
    outcome = run_helm_kit(["status", "--project", str(project)], install_environ, released_kit)
    assert outcome.exit_code == 0, outcome.text
    expected_lines = [
        f"project: {project}",
        f"installed: {FIRST_RELEASE} ({first})",
        "previous: none",
        f"newest release: {NEXT_RELEASE} ({second})",
        "profile: ~/.claude-test",
        f"memory: {project}/project-memory",
        "edited files: none",
        "untracked files: none",
        f"plugin registered in: {project}/.claude/settings.local.json",
        "the project loads Helm",
    ]
    lines = outcome.text.splitlines()
    assert [line for line in expected_lines if line not in lines] == []
    # After an upgrade the release it came from is the previous one, and the installed one is the new release.
    upgraded = upgrade(project, install_environ, released_kit)
    assert upgraded.exit_code == 0, upgraded.text
    after = run_helm_kit(["status", "--project", str(project)], install_environ, released_kit).text.splitlines()
    assert f"installed: {NEXT_RELEASE} ({second})" in after
    assert f"previous: {FIRST_RELEASE} ({first})" in after


def test_upgrade__when_the_project_is_already_at_the_newest_release__then_nothing_changes_and_it_says_so(
    installed_host_project, released_kit, install_environ
):
    project = installed_host_project
    first = commit_of(released_kit, install_environ, FIRST_RELEASE)
    before = project_files(project)
    outcome = upgrade(project, install_environ, released_kit)
    assert (outcome.exit_code, outcome.text) == (0, f"{project} is already at {FIRST_RELEASE} ({first})")
    assert project_files(project) == before


def test_rollback__when_there_is_no_release_before__then_refused_before_writing(
    installed_host_project, released_kit, install_environ
):
    project = installed_host_project
    before = project_files(project)
    outcome = run_helm_kit(["rollback", "--project", str(project)], install_environ, released_kit)
    assert (outcome.exit_code, outcome.text) == (
        2,
        f"refused:\n- {project} has no earlier release recorded; rollback follows an upgrade",
    )
    assert project_files(project) == before


def test_upgrade__when_interrupted_during_a_step__then_what_it_wrote_is_undone_and_it_says_so(
    installed_host_project, released_kit, install_environ
):
    project = installed_host_project
    first = commit_of(released_kit, install_environ, FIRST_RELEASE)
    tag_release(
        released_kit, install_environ, release_files(standard="# STANDARD 2\n", hooks=OTHER_HOOKS), NEXT_RELEASE
    )
    record_before = (project / ".harness" / "install.json").read_bytes()
    settings_before = (project / ".claude" / "settings.local.json").read_bytes()
    history_before = memory_history(project, install_environ)
    runner = InterruptedAt(install_environ, ("uv", "sync"))
    try:
        outcome = run_helm_kit(["upgrade", "--project", str(project)], install_environ, released_kit, runner)
    except KeyboardInterrupt:
        pytest.fail("the interrupt reached the caller of main instead of becoming the cancelled result")
    assert runner.interrupted
    assert (outcome.exit_code, outcome.text) == (
        1,
        "the upgrade was cancelled; harness/, the settings file and the memory's files are back as they were, but "
        "the memory's history may keep the commits the upgrade and its undo made",
    )
    assert harness_head(project, install_environ) == first
    assert (project / ".harness" / "install.json").read_bytes() == record_before
    assert (project / ".claude" / "settings.local.json").read_bytes() == settings_before
    assert (project / "helm-memory" / "STANDARD.md").read_text() == "# STANDARD 1\n"
    # What the interrupt does not undo: the memory's history keeps the way forward and the way back.
    assert memory_history(project, install_environ) == [*UNDONE_STANDARD_COMMITS, *history_before]


@pytest.mark.parametrize("command", ["status", "upgrade", "rollback", "uninstall"])
def test_installed_project_command__when_harness_is_not_a_repository_of_its_own__then_refused_and_the_host_untouched(
    installed_host_project, released_kit, install_environ, command
):
    """`harness/` lost its `.git`, so git run there would act on the host: read its edit as the copy's, check a
    release out over its tree. Upgraded once first, so rollback has a release to go back to; a newer one is tagged."""
    project = installed_host_project
    tag_release(released_kit, install_environ, SECOND_STANDARD, NEXT_RELEASE)
    assert upgrade(project, install_environ, released_kit).exit_code == 0
    tag_release(released_kit, install_environ, THIRD_STANDARD, THIRD_RELEASE)
    shutil.rmtree(project / "harness" / ".git")
    (project / "README.md").write_text("the owner's work, not committed\n")

    def host() -> list[list[str]]:
        return [git_lines(project, install_environ, *arguments) for arguments in (["rev-parse", "HEAD"], ["status"])]

    host_before, before = host(), project_files(project)
    outcome = run_helm_kit([command, "--project", str(project)], install_environ, released_kit)
    assert (outcome.exit_code, outcome.text) == (
        2,
        f"refused:\n- {project}/harness is not a git repository of its own (git there answers for {project}), so "
        "helm-kit runs no git command in it; move what is left of it out of the project, then put the installed "
        f"release back with: git clone --branch v2026.01.01.2 {released_kit} {project}/harness",
    )
    assert project_files(project) == before
    assert host() == host_before


def starts(project: Path, environ: dict[str, str]) -> bool:
    return ToolRunner(environ).run([str(environment_python(project)), "-I", "-c", ""]).ok


def environment_cannot_start(project: Path) -> None:
    """The one state plain `uv sync` cannot repair: an interpreter that is there and exits 1."""
    give_environment(project, EXITS_ONE)


UNUSABLE_ENVIRONMENTS = pytest.mark.parametrize(
    ("spoil", "newer_release"),
    [(without_environment, False), (environment_cannot_start, True)],
    ids=["removed, at the installed release", "cannot start, to a newer release"],
)


@UNUSABLE_ENVIRONMENTS
def test_upgrade__when_harness_venv_cannot_start__then_it_is_rebuilt(
    installed_host_project, released_kit, install_environ, spoil, newer_release
):
    project = installed_host_project
    spoil(project)
    if newer_release:
        tag_release(released_kit, install_environ, SECOND_STANDARD, NEXT_RELEASE)
    shown = io.StringIO()
    outcome = run_helm_kit(
        ["upgrade", "--project", str(project)], install_environ, released_kit, report=Report(shown)
    )
    assert outcome.exit_code == 0, outcome.text
    assert starts(project, install_environ)
    assert any(line.startswith("✓ packages") for line in shown.getvalue().splitlines())


@UNUSABLE_ENVIRONMENTS
def test_upgrade__when_harness_venv_cannot_start_and_uv_cannot_rebuild_it__then_it_says_so_and_writes_nothing_else(
    installed_host_project, released_kit, install_environ, spoil, newer_release
):
    project = installed_host_project
    spoil(project)
    if newer_release:
        tag_release(released_kit, install_environ, SECOND_STANDARD, NEXT_RELEASE)
    record_before = (project / ".harness" / "install.json").read_bytes()
    settings_before = (project / ".claude" / "settings.local.json").read_bytes()
    head_before = harness_head(project, install_environ)
    outcome = run_helm_kit(
        ["upgrade", "--project", str(project)], install_environ, released_kit, runner=SyncRefused(install_environ)
    )
    assert outcome.exit_code == 1, outcome.text
    assert "harness/.venv is still unusable" in outcome.text
    assert (project / ".harness" / "install.json").read_bytes() == record_before
    assert (project / ".claude" / "settings.local.json").read_bytes() == settings_before
    assert harness_head(project, install_environ) == head_before


class EnvironmentBrokenAfterSync(ToolRunner):
    """Every tool runs for real, but the interpreter uv just built stops starting, so the harness command that runs on
    it gives no answer: a rebuild that succeeded and still leaves no baseline."""

    def __init__(self, environ: dict[str, str], project: Path) -> None:
        super().__init__(environ)
        self.project = project

    def run(self, command, *arguments, **options) -> CommandResult:
        result = super().run(command, *arguments, **options)
        if tuple(command[:2]) == ("uv", "sync") and result.ok:
            give_environment(self.project, EXITS_ONE)
        return result


def test_upgrade__when_harness_venv_is_rebuilt_but_doctor_still_gives_no_baseline__then_it_fails_with_the_rebuild_kept(
    installed_host_project, released_kit, install_environ
):
    project = installed_host_project
    without_environment(project)
    tag_release(released_kit, install_environ, SECOND_STANDARD, NEXT_RELEASE)
    record_before = (project / ".harness" / "install.json").read_bytes()
    outcome = run_helm_kit(
        ["upgrade", "--project", str(project)],
        install_environ,
        released_kit,
        runner=EnvironmentBrokenAfterSync(install_environ, project),
    )
    assert outcome.exit_code == 1, outcome.text
    assert "harness/.venv was rebuilt at the installed release; nothing else was written" in outcome.text
    assert (project / ".harness" / "install.json").read_bytes() == record_before
