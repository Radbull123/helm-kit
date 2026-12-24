"""upgrade, rollback, status, the release options and the undo as the owner runs them, on a kit of real releases.

What they write, refuse, print and undo is pinned by hand, so no change to the kit can alter any of it in someone else's
project unseen. Every expected line is written out by hand.
"""

from __future__ import annotations

import io
import json
import os
import shlex
import shutil
from pathlib import Path

import pytest

from helm_kit.report import Report
from helm_kit.runner import CommandResult, ToolRunner
from kit.tests.helm_kit_runs import (
    CHANGED_RULES_TEXT,
    CHAT_LINE,
    EXECUTABLE_MODE,
    FIRST_RELEASE,
    INSTALL_OPTIONS,
    NEXT_RELEASE,
    RELEASE_PYPROJECT,
    RULES_FILE,
    RULES_TEXT,
    SEED_STANDARD,
    THIRD_RELEASE,
    WORKSPACE_TABLE,
    CommandOutcome,
    InterruptedAt,
    SyncRefused,
    commit_of,
    git_lines,
    install,
    make_repo,
    project_files,
    release_files,
    run_helm_kit,
    stand_on_release,
    tag_release,
)
from kit.tests.hook_runs import EXITS_ONE, environment_exits_one, environment_python, give_environment

FORTY_ZEROS = "0" * 40
WEB = Path("harness") / "control_plane" / "web"
# A release that wires another hook than FIRST_RELEASE does, so an undo that left the wiring alone would show.
OTHER_HOOKS = {"SessionStart": [{"hooks": [{"type": "command", "command": "echo helm-start-two"}]}]}
# The two commits an upgrade leaves in the memory when it is undone after its STANDARD update, newest first.
UNDONE_STANDARD_COMMITS = ["Update the STANDARD files", "Update the STANDARD files"]
# No front matter, so no version: installing it without --module shows that only --module needs the seed's version.
SECOND_STANDARD = release_files(standard="# STANDARD 2\n")
THIRD_STANDARD = release_files(standard="# STANDARD 3\n")
OWNER_ASK_RULE = "Bash(git push *)"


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
    assert upgraded.text.splitlines()[-1] == CHAT_LINE
    assert harness_head(project, install_environ) == second
    assert recorded_releases(project) == (NEXT_RELEASE, second, FIRST_RELEASE, first)
    assert (project / "harness" / ".venv" / "pyvenv.cfg").is_file()
    without_environment(project)
    rolled_back = run_helm_kit(["rollback", "--project", str(project)], install_environ, released_kit)
    assert rolled_back.exit_code == 0, rolled_back.text
    assert CHAT_LINE not in rolled_back.text.splitlines()
    assert harness_head(project, install_environ) == first
    assert recorded_releases(project) == (FIRST_RELEASE, first, NEXT_RELEASE, second)
    assert (project / "harness" / ".venv" / "pyvenv.cfg").is_file()


# A release whose front end a host launch would have set up: its manifest and its lock, which nothing reads any more.
FRONT_END_FILES = {
    "control_plane/web/package.json": '{"name": "release-web", "private": true, "engines": {"node": ">=22.12.0"}}\n',
    "control_plane/web/package-lock.json": "{}\n",
}
# Notes that it was started, then fails: neither the kit nor anything it starts may run node or npm.
NOTING_TOOL = '#!/bin/sh\necho "$0 $*" >> {record}\nexit 1\n'


def node_and_npm_that_note_each_run(folder: Path, record: Path, environ: dict[str, str]) -> dict[str, str]:
    """`environ` with a node and an npm first on PATH that append each run to `record`."""
    folder.mkdir()
    for tool in ("node", "npm"):
        (folder / tool).write_text(NOTING_TOOL.format(record=shlex.quote(str(record))))
        (folder / tool).chmod(EXECUTABLE_MODE)
    return {**environ, "PATH": os.pathsep.join([str(folder), environ["PATH"]])}


def front_end_release(standard: str) -> dict[str, str]:
    return {**release_files(standard=standard), **FRONT_END_FILES}


def installs_a_front_end_release(project: Path, kit: Path, environ: dict[str, str]) -> list[CommandOutcome]:
    tag_release(kit, environ, front_end_release("# STANDARD 2\n"), NEXT_RELEASE)
    return [install(project, environ, kit, *INSTALL_OPTIONS)]


def upgrades_to_a_front_end_release(project: Path, kit: Path, environ: dict[str, str]) -> list[CommandOutcome]:
    installed = install(project, environ, kit, *INSTALL_OPTIONS)
    tag_release(kit, environ, front_end_release("# STANDARD 2\n"), NEXT_RELEASE)
    return [installed, run_helm_kit(["upgrade", "--project", str(project)], environ, kit)]


def rolls_back_to_a_front_end_release(project: Path, kit: Path, environ: dict[str, str]) -> list[CommandOutcome]:
    outcomes = installs_a_front_end_release(project, kit, environ)
    tag_release(kit, environ, release_files(standard="# STANDARD 3\n"), THIRD_RELEASE)
    outcomes.append(run_helm_kit(["upgrade", "--project", str(project)], environ, kit))
    outcomes.append(run_helm_kit(["rollback", "--project", str(project)], environ, kit))
    return outcomes


def upgrades_at_the_installed_front_end_release(project: Path, kit: Path, environ: dict[str, str]) -> list[CommandOutcome]:
    """Nothing newer to move to: the path on which helm-kit, before the Control Plane moved into compose, installed a
    missing front end by itself."""
    outcomes = installs_a_front_end_release(project, kit, environ)
    outcomes.append(run_helm_kit(["upgrade", "--project", str(project)], environ, kit))
    return outcomes


@pytest.mark.parametrize(
    "moves",
    [installs_a_front_end_release, upgrades_to_a_front_end_release, rolls_back_to_a_front_end_release,
     upgrades_at_the_installed_front_end_release],
    ids=["install", "upgrade", "rollback", "upgrade at the installed release"],
)
def test_command__when_it_lands_on_a_release_with_a_front_end__then_nothing_of_node_runs_on_the_host(
    tmp_path, host_project, released_kit, install_environ, moves
):
    record = tmp_path / "node-and-npm-runs"
    environ = node_and_npm_that_note_each_run(tmp_path / "noting-tools", record, install_environ)

    outcomes = moves(host_project, released_kit, environ)

    assert [outcome.exit_code for outcome in outcomes] == [0] * len(outcomes), [outcome.text for outcome in outcomes]
    assert (host_project / WEB / "package.json").is_file()  # it did land on the release with a front end
    assert not record.exists()


def test_upgrade__when_doctor_finds_more_problems__then_it_is_undone(
    installed_host_project, released_kit, install_environ
):
    project = installed_host_project
    first = commit_of(released_kit, install_environ, FIRST_RELEASE)
    failing = release_files(
        doctor_problems=1, standard="# STANDARD 2\n", hooks=OTHER_HOOKS, rules=CHANGED_RULES_TEXT
    )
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
    assert (project / "helm-memory" / "STANDARD.md").read_text() == SEED_STANDARD
    assert (project / RULES_FILE).read_text() == RULES_TEXT
    # The undo restores the file by a commit of its own, so the history keeps the way forward and the way back.
    assert memory_history(project, install_environ) == [*UNDONE_STANDARD_COMMITS, *history_before]


# Red when the undo leaves a rule of the failed release, loses one of the old release's, or drops the owner's.
def test_upgrade__when_it_is_undone__then_each_rule_list_holds_the_old_releases_and_the_owners_own(
    installed_host_project, released_kit, install_environ
):
    project = installed_host_project
    settings_file = project / ".claude" / "settings.local.json"
    settings = json.loads(settings_file.read_text())
    permissions = settings.setdefault("permissions", {})
    permissions.setdefault("ask", []).append(OWNER_ASK_RULE)
    permissions.setdefault("deny", []).append("Bash(curl *)")
    settings_file.write_text(json.dumps(settings, indent=2) + "\n")
    failing = release_files(
        doctor_problems=1, standard="# STANDARD 2\n", ask_rules=("Bash(zsh -*)",), deny_rules=("Bash(*scp*)",)
    )
    tag_release(released_kit, install_environ, failing, NEXT_RELEASE)
    outcome = upgrade(project, install_environ, released_kit)
    assert outcome.exit_code == 1, outcome.text
    asked = json.loads(settings_file.read_text())["permissions"]["ask"]
    # The whole list, order aside: a leftover of the failed release must show.
    assert sorted(asked) == sorted([OWNER_ASK_RULE, "Bash(sh -*)", "Bash(eval *)"])
    assert install_record(project)["ask_rules"] == ["Bash(sh -*)", "Bash(eval *)"]
    denied = json.loads(settings_file.read_text())["permissions"]["deny"]
    assert sorted(denied) == sorted(["Bash(curl *)", "Bash(*launch*codes*)"])
    assert install_record(project)["deny_rules"] == ["Bash(*launch*codes*)"]


class FirstSettingsSaveFails(ToolRunner):
    """From the upgrade's checkout a folder stands where the settings file's temporary copy goes, so the save of the
    hooks step fails; the undo's checkout takes the folder away, so the undo's own save goes through."""

    checkouts = 0

    def __init__(self, environ: dict[str, str], project: Path) -> None:
        super().__init__(environ)
        self.in_the_way = project / ".claude" / "settings.local.json.helm-kit-new"

    def run(self, command, *arguments, **options):
        if "checkout" in [str(word) for word in command]:
            self.checkouts += 1
            if self.checkouts == 1:
                self.in_the_way.mkdir()
            else:
                self.in_the_way.rmdir()
        return super().run(command, *arguments, **options)


# Red when the record names the new release's entries before the settings file holds them.
def test_upgrade__when_its_first_settings_save_fails__then_a_later_uninstall_leaves_none_of_the_kits_entries(
    installed_host_project, released_kit, install_environ
):
    project = installed_host_project
    next_release = release_files(standard="# STANDARD 2\n", hooks=OTHER_HOOKS, ask_rules=("Bash(zsh -*)",))
    tag_release(released_kit, install_environ, next_release, NEXT_RELEASE)
    runner = FirstSettingsSaveFails(install_environ, project)
    outcome = run_helm_kit(["upgrade", "--project", str(project)], install_environ, released_kit, runner=runner)
    assert outcome.exit_code == 1, outcome.text
    assert "step 'hooks' failed" in outcome.text and runner.in_the_way.name in outcome.text, outcome.text
    uninstalled = run_helm_kit(["uninstall", "--project", str(project)], install_environ, released_kit)
    assert uninstalled.exit_code == 0, uninstalled.text
    settings_file = project / ".claude" / "settings.local.json"
    # The kit created the file and the owner added nothing, so any entry of the kit's left behind keeps it there.
    assert not settings_file.exists(), settings_file.read_text()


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


def test_upgrade__when_it_is_undone__then_the_wiring_of_the_release_it_returns_to_is_restored_whatever_it_lacks(
    installed_host_project, released_kit, install_environ
):
    """The project stands on a release cut before this stage, which has no workspace table.

    There is no way to install such a release now, so the project is made to stand on one: FIRST_RELEASE is installed,
    then NEXT_RELEASE, tagged without the table and wiring the same hooks, is checked out in `harness/` and written
    into the install record, as an older helm-kit would have left it. THIRD_RELEASE wires other hooks and fails at
    doctor."""
    project = installed_host_project
    without_table = RELEASE_PYPROJECT.replace(WORKSPACE_TABLE, "")
    old_files = {**release_files(), "pyproject.toml": without_table}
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
    [release_to_install_by_name_and_commit, release_to_upgrade_by_name_and_commit],
    ids=["install --to --expect", "upgrade --to --expect"],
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


# Red when a release that ships no rules file is taken for not applied, and so is wired again at every upgrade.
@pytest.mark.parametrize("rules", [RULES_TEXT, None], ids=["a release with rules", "a release with none"])
def test_upgrade__when_the_project_is_already_at_the_newest_release__then_nothing_changes_and_it_says_so(
    tmp_path, host_project, install_environ, rules
):
    project, kit = host_project, tmp_path / "one-release-kit"
    first = tag_release(kit, install_environ, release_files(rules=rules), FIRST_RELEASE)
    installed = install(project, install_environ, kit, *INSTALL_OPTIONS)
    assert installed.exit_code == 0, installed.text
    before = project_files(project)
    outcome = upgrade(project, install_environ, kit)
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
    assert (project / "helm-memory" / "STANDARD.md").read_text() == SEED_STANDARD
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


UNUSABLE_ENVIRONMENTS = pytest.mark.parametrize(
    ("spoil", "newer_release"),
    [(without_environment, False), (environment_exits_one, True)],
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
