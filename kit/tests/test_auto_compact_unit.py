"""The auto-compact unit as the owner runs it: what install, upgrade, rollback and uninstall write into the settings
file and the install record, what they refuse, and what the project file's switch does.

A release that ships the unit adds its gate group to the template; the unit's two settings values come with it, only
while the project file's switch is on. Every number is written out by hand from the design (compaction point + 33,000).
"""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import pytest

from helm_kit.project_layout import PROJECT_FILE_PATH
from helm_kit.report import Report
from helm_kit.wiring import GATE_HOOK_REFERENCE
from helm_kit.runner import CommandResult, ToolRunner
from kit.tests.hook_runs import release_wiring_template
from kit.tests.helm_kit_runs import (
    CommandOutcome,
    AUTO_COMPACT_UNIT,
    GATE_COMMAND,
    GATE_GROUP,
    INSTALL_OPTIONS,
    NEXT_RELEASE,
    THIRD_RELEASE,
    install,
    project_files,
    release_files,
    run_helm_kit,
    tag_release,
)

DEFAULT_WINDOW = 653_000  # the default compaction point, 620,000, and Claude Code's 33,000 below the window
HIGHEST_POINT = 659_999  # the highest point a project accepts: one under the ceiling
WINDOW_FOR_HIGHEST_POINT = 692_999
LOWEST_POINT = 600_001  # the lowest point a project accepts: one over the handoff soft limit
WINDOW_FOR_LOWEST_POINT = 633_001
WINDOW_FOR_640K_POINT = 673_000  # a point of 640,000 edited at the installed release
EDITED_WINDOW = 700_000  # a window the owner typed over the 653,000 the kit wrote
SETTINGS_FILE = Path(".claude") / "settings.local.json"
OWNER_SETTINGS = {
    "permissions": {"allow": ["Bash(ls)"]},
    "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo mine"}]}]},
}


class UnitState(NamedTuple):
    """What a project holds of the unit: the two values and the gate group in the settings file, and the record's values."""

    window: object
    precompute: object
    gate_wired: bool
    recorded_values: dict


NO_UNIT = UnitState(None, None, False, {})


def unit_state(project: Path) -> UnitState:
    settings = json.loads((project / SETTINGS_FILE).read_text()) if (project / SETTINGS_FILE).is_file() else {}
    record_file = project / ".harness" / "install.json"
    record = json.loads(record_file.read_text()) if record_file.is_file() else {}
    return UnitState(
        settings.get("autoCompactWindow"),
        settings.get("precomputeCompactionEnabled"),
        GATE_GROUP in settings.get("hooks", {}).get("PreCompact", []),
        record.get("settings_values", {}),
    )


def written_unit(window: int) -> UnitState:
    return UnitState(window, False, True, {"autoCompactWindow": window, "precomputeCompactionEnabled": False})


def hooks_line_of(shown: io.StringIO) -> str:
    return next(line for line in shown.getvalue().splitlines() if "hook group(s)" in line)


def a_release_with_the_unit(kit: Path, environ: dict[str, str]) -> None:
    tag_release(kit, environ, release_files(auto_compact=AUTO_COMPACT_UNIT, standard="# STANDARD 2\n"), NEXT_RELEASE)


def edit_project_file(project: Path, **changes: object) -> None:
    project_file = project / ".harness" / "project.json"
    document = json.loads(project_file.read_text())
    document.update(changes)
    project_file.write_text(json.dumps(document, indent=2) + "\n")


def installed_with_the_default_point(project: Path, kit: Path, environ: dict[str, str]) -> UnitState:
    a_release_with_the_unit(kit, environ)
    assert install(project, environ, kit, *INSTALL_OPTIONS).exit_code == 0
    stored = json.loads((project / ".harness" / "project.json").read_text())
    assert stored["auto_compact"] == {"compaction_point_tokens": 620_000}
    return unit_state(project)


def upgraded_with_the_highest_point(project: Path, kit: Path, environ: dict[str, str]) -> UnitState:
    assert install(project, environ, kit, *INSTALL_OPTIONS).exit_code == 0  # the first release ships no unit
    edit_project_file(project, auto_compact={"compaction_point_tokens": HIGHEST_POINT})
    a_release_with_the_unit(kit, environ)
    moved = run_helm_kit(["upgrade", "--project", str(project)], environ, kit)
    assert moved.exit_code == 0, moved.text
    return unit_state(project)


def rolled_back_to_a_release_without_the_unit(project: Path, kit: Path, environ: dict[str, str]) -> UnitState:
    assert upgraded_with_the_highest_point(project, kit, environ) == written_unit(WINDOW_FOR_HIGHEST_POINT)
    shown = io.StringIO()
    rolled_back = run_helm_kit(["rollback", "--project", str(project)], environ, kit, report=Report(shown))
    assert rolled_back.exit_code == 0, rolled_back.text
    # The run that takes the unit away says so on its hooks line; a line that stayed silent would leave the owner
    # believing the gate is still there.
    assert "auto-compact is off" in hooks_line_of(shown)
    return unit_state(project)


def uninstalled_beside_the_owners_own_settings(project: Path, kit: Path, environ: dict[str, str]) -> UnitState:
    (project / SETTINGS_FILE).parent.mkdir()
    (project / SETTINGS_FILE).write_text(json.dumps(OWNER_SETTINGS, indent=2) + "\n")
    owner_bytes = (project / SETTINGS_FILE).read_bytes()
    assert installed_with_the_default_point(project, kit, environ) == written_unit(DEFAULT_WINDOW)
    removed = run_helm_kit(["uninstall", "--project", str(project)], environ, kit)
    assert removed.exit_code == 0, removed.text
    assert (project / SETTINGS_FILE).read_bytes() == owner_bytes
    return unit_state(project)


UNIT_CASES: list[tuple[Callable[[Path, Path, dict[str, str]], UnitState], UnitState]] = [
    (installed_with_the_default_point, written_unit(DEFAULT_WINDOW)),
    (upgraded_with_the_highest_point, written_unit(WINDOW_FOR_HIGHEST_POINT)),
    (rolled_back_to_a_release_without_the_unit, NO_UNIT),
    (uninstalled_beside_the_owners_own_settings, NO_UNIT),
]


# Red when, in a scratch copy, `desired` never adds the unit's values, or `remove_all` forgets them.
@pytest.mark.parametrize(
    ("scenario", "expected"), UNIT_CASES, ids=[scenario.__name__.replace("_", " ") for scenario, _ in UNIT_CASES]
)
def test_unit__when_the_installed_release_ships_the_gate__then_the_kit_writes_and_removes_all_three_together(
    host_project, released_kit, install_environ, scenario, expected
):
    assert scenario(host_project, released_kit, install_environ) == expected


# Red when, in a scratch copy, the record's settings_values may hold any key: uninstall then takes the owner's permissions
# out of the settings file, because the value there equals the one the record lists.
def test_uninstall__when_the_record_lists_a_settings_key_the_kit_never_writes__then_refused_and_the_key_stays(
    installed_host_project, released_kit, install_environ
):
    project = installed_host_project
    (project / SETTINGS_FILE).write_text(json.dumps(OWNER_SETTINGS, indent=2) + "\n")
    record_file = project / ".harness" / "install.json"
    record = json.loads(record_file.read_text())
    record["settings_values"] = {"permissions": OWNER_SETTINGS["permissions"]}
    record_file.write_text(json.dumps(record, indent=2) + "\n")
    before = project_files(project)
    outcome = run_helm_kit(["uninstall", "--project", str(project)], install_environ, released_kit)
    assert outcome.exit_code == 2, outcome.text
    for fragment in (str(record_file), "'permissions'", "settings_values", "autoCompactWindow", "precomputeCompactionEnabled"):
        assert fragment in outcome.text, outcome.text
    assert project_files(project) == before


# Red when, in a scratch copy, `_standing_values` is left out of `conflicts`: both cases then install over the key.
@pytest.mark.parametrize("owner_key", ["autoCompactWindow", "precomputeCompactionEnabled"])
def test_install__when_the_owner_already_has_a_key_of_the_unit__then_refused_before_writing(
    host_project, released_kit, install_environ, owner_key
):
    a_release_with_the_unit(released_kit, install_environ)
    (host_project / SETTINGS_FILE).parent.mkdir()
    (host_project / SETTINGS_FILE).write_text(json.dumps({owner_key: 1}) + "\n")
    before = project_files(host_project)
    outcome = install(host_project, install_environ, released_kit, *INSTALL_OPTIONS)
    assert outcome.exit_code == 2, outcome.text
    assert owner_key in outcome.text and "remove it" in outcome.text
    assert PROJECT_FILE_PATH not in outcome.text, "install cannot use the off switch: .harness/ must not exist yet"
    assert project_files(host_project) == before


# Red when, in a scratch copy, an install over a gate group the kit never recorded sends the owner to files that do not
# exist yet (the record, `helm-kit upgrade`) instead of saying the kit did not write it.
def test_install__when_a_gate_group_the_kit_did_not_write_stands_in_the_settings_file__then_refused_before_writing_saying_to_remove_it(
    host_project, released_kit, install_environ
):
    a_release_with_the_unit(released_kit, install_environ)
    (host_project / SETTINGS_FILE).parent.mkdir()
    leftover = {"hooks": {"PreCompact": [{**GATE_GROUP, "hooks": [{**GATE_GROUP["hooks"][0], "timeout": 60}]}]}}
    (host_project / SETTINGS_FILE).write_text(json.dumps(leftover) + "\n")
    before = project_files(host_project)
    outcome = install(host_project, install_environ, released_kit, *INSTALL_OPTIONS)
    assert outcome.exit_code == 2, outcome.text
    assert "harness/hooks/compaction_gate.py" in outcome.text and "the kit did not write" in outcome.text
    assert "install.json" not in outcome.text and PROJECT_FILE_PATH not in outcome.text
    assert project_files(host_project) == before
    assert not (host_project / ".harness").exists()


# Red when, in a scratch copy, the refusal of an edited gate group stops naming the gate file or where the written group is.
def test_upgrade__when_the_owner_edited_the_gate_group__then_the_refusal_names_the_gate_file_and_where_the_kit_s_group_is(
    host_project, released_kit, install_environ
):
    applied = whose_gate_timeout_the_owner_edited(host_project, released_kit, install_environ)
    assert applied.outcome.exit_code == 2, applied.outcome.text
    for fragment in ("harness/hooks/compaction_gate.py", ".harness/install.json", "harness/kit/wiring.template.json"):
        assert fragment in applied.outcome.text, applied.outcome.text


# Red when, in a scratch copy, the kit's reference to the gate drifts from the command the release's template carries:
# the one-gate refusal would then never match, and a second gate would be written beside an edited one.
def test_gate_reference__when_read_against_the_releases_own_template__then_it_is_in_the_gate_command():
    gate_commands = [
        hook["command"] for group in release_wiring_template().auto_compact.hooks["PreCompact"] for hook in group["hooks"]
    ]
    assert len(gate_commands) == 1 and GATE_HOOK_REFERENCE in gate_commands[0]


# Red when, in a scratch copy, `conflicts` does not look at a recorded key whose value the owner changed: the upgrade then
# goes through, the record forgets the window, and the gate stays wired beside a window the kit no longer owns; or, for the
# installed release, when `is_applied` ignores the settings file: upgrade then says "already at" and `conflicts` never runs.
@pytest.mark.parametrize("a_newer_release", [True, False], ids=["to a newer release", "at the installed release"])
def test_upgrade__when_the_owner_changed_a_value_the_kit_wrote__then_refused_before_writing(
    host_project, released_kit, install_environ, a_newer_release
):
    assert installed_with_the_default_point(host_project, released_kit, install_environ) == written_unit(DEFAULT_WINDOW)
    settings_document = json.loads((host_project / SETTINGS_FILE).read_text())
    settings_document["autoCompactWindow"] = EDITED_WINDOW
    (host_project / SETTINGS_FILE).write_text(json.dumps(settings_document, indent=2) + "\n")
    if a_newer_release:
        unit_files = release_files(auto_compact=AUTO_COMPACT_UNIT, standard="# STANDARD 3\n")
        tag_release(released_kit, install_environ, unit_files, THIRD_RELEASE)
    before = project_files(host_project)
    outcome = run_helm_kit(["upgrade", "--project", str(host_project)], install_environ, released_kit)
    assert outcome.exit_code == 2, outcome.text
    for fragment in ("autoCompactWindow", str(EDITED_WINDOW), str(DEFAULT_WINDOW), "auto_compact"):
        assert fragment in outcome.text, outcome.text
    assert project_files(host_project) == before


def test_install__when_a_compaction_point_is_given__then_the_project_is_wired_with_that_point(
    host_project, released_kit, install_environ
):
    a_release_with_the_unit(released_kit, install_environ)
    options = (*INSTALL_OPTIONS, "--compaction-point-tokens", str(LOWEST_POINT))
    outcome = install(host_project, install_environ, released_kit, *options)
    assert outcome.exit_code == 0, outcome.text
    stored = json.loads((host_project / ".harness" / "project.json").read_text())
    assert stored["auto_compact"] == {"compaction_point_tokens": LOWEST_POINT}
    assert unit_state(host_project) == written_unit(WINDOW_FOR_LOWEST_POINT)


# Red when, in a scratch copy, the line holds the default 620,000 / 653,000 whatever the project's point is.
def test_install__when_it_first_writes_the_unit__then_the_hooks_line_states_the_numbers_and_the_off_switch(
    host_project, released_kit, install_environ
):
    a_release_with_the_unit(released_kit, install_environ)
    shown = io.StringIO()
    options = ["install", "--project", str(host_project), *INSTALL_OPTIONS, "--compaction-point-tokens", str(LOWEST_POINT)]
    outcome = run_helm_kit(options, install_environ, released_kit, report=Report(shown))
    assert outcome.exit_code == 0, outcome.text
    hooks_line = hooks_line_of(shown)
    # The mark is the caution's: the run that first writes the unit is not reported as an ordinary tick.
    assert hooks_line.startswith("!"), hooks_line
    for fragment in ("600,001", "633,001", "auto_compact", "enabled"):
        assert fragment in hooks_line, hooks_line


# Red when, in a scratch copy, `AutoCompactSettings` is not a field of `ProjectSettingsFile`: all three cases then
# upgrade; red too when its window check or the `least` it names is removed or off by one.
@pytest.mark.parametrize(("block", "fragment"), [
    ({"soft_limit_tokens": 620_000}, "620000 / 620000 / 660000"),
    ({"enable": True}, "holds enable"),
    ({"soft_limit_tokens": 50_000, "compaction_point_tokens": 66_999}, "at least 67000"),
], ids=["a point at the soft limit", "an unknown key", "a point whose window is below 100,000"])
def test_upgrade__when_the_auto_compact_block_is_malformed__then_refused_naming_the_field_before_writing(
    installed_host_project, released_kit, install_environ, block, fragment
):
    edit_project_file(installed_host_project, auto_compact=block)
    before = project_files(installed_host_project)
    outcome = run_helm_kit(["upgrade", "--project", str(installed_host_project)], install_environ, released_kit)
    assert outcome.exit_code == 2, outcome.text
    assert "auto_compact" in outcome.text
    assert fragment in outcome.text
    assert project_files(installed_host_project) == before


# Red when, in a scratch copy, `conflicts` is not asked before the first write of an upgrade at the installed release.
def test_upgrade__when_the_switch_is_turned_on_beside_a_key_of_the_owners__then_refused_before_writing(
    host_project, released_kit, install_environ
):
    installed_with_the_default_point(host_project, released_kit, install_environ)
    edit_project_file(host_project, auto_compact={"enabled": False})
    assert run_helm_kit(["upgrade", "--project", str(host_project)], install_environ, released_kit).exit_code == 0
    settings = json.loads((host_project / SETTINGS_FILE).read_text())
    (host_project / SETTINGS_FILE).write_text(json.dumps({**settings, "autoCompactWindow": 1}, indent=2) + "\n")
    edit_project_file(host_project, auto_compact={"enabled": True})
    before = project_files(host_project)
    outcome = run_helm_kit(["upgrade", "--project", str(host_project)], install_environ, released_kit)
    assert outcome.exit_code == 2, outcome.text
    assert "autoCompactWindow" in outcome.text and "auto_compact" in outcome.text
    assert project_files(host_project) == before


class ExcludeFileIsAFolder(ToolRunner):
    """git names the project's own folder where the exclude file should be, so the last write of the hooks step cannot
    open it, after the settings file and the install record were written."""

    def run(self, command, *arguments, **options):
        if "info/exclude" in [str(word) for word in command]:
            return CommandResult(0, ".\n", "")
        return super().run(command, *arguments, **options)


class Applied(NamedTuple):
    outcome: CommandOutcome
    state: UnitState
    files_kept: bool  # the settings file's and the install record's bytes are those before the run


def apply_the_project_file(project: Path, kit: Path, environ: dict[str, str], runner: ToolRunner | None = None) -> Applied:
    files = (project / SETTINGS_FILE, project / ".harness" / "install.json")
    before = [file.read_bytes() for file in files]
    outcome = run_helm_kit(["upgrade", "--project", str(project)], environ, kit, runner=runner)
    return Applied(outcome, unit_state(project), [file.read_bytes() for file in files] == before)


def switched_off(project, kit, environ) -> Applied:
    installed_with_the_default_point(project, kit, environ)
    edit_project_file(project, auto_compact={"enabled": False})
    return apply_the_project_file(project, kit, environ)


def switched_on_again(project, kit, environ) -> Applied:
    switched_off(project, kit, environ)
    edit_project_file(project, auto_compact={"enabled": True})
    return apply_the_project_file(project, kit, environ)


def switched_to_another_point(project, kit, environ) -> Applied:
    installed_with_the_default_point(project, kit, environ)
    edit_project_file(project, auto_compact={"compaction_point_tokens": 640_000})
    return apply_the_project_file(project, kit, environ)


def switched_to_the_highest_point(project, kit, environ) -> Applied:
    installed_with_the_default_point(project, kit, environ)
    edit_project_file(project, auto_compact={"compaction_point_tokens": HIGHEST_POINT})
    return apply_the_project_file(project, kit, environ)


def with_nothing_to_apply(project, kit, environ) -> Applied:
    installed_with_the_default_point(project, kit, environ)
    return apply_the_project_file(project, kit, environ)


def standing_on_a_release_without_the_unit(project, kit, environ) -> Applied:
    assert install(project, environ, kit, *INSTALL_OPTIONS).exit_code == 0
    return apply_the_project_file(project, kit, environ)


def standing_on_a_release_without_the_unit_with_an_older_record(project, kit, environ) -> Applied:
    """Every project installed before this release holds a record with no `settings_values` key."""
    assert install(project, environ, kit, *INSTALL_OPTIONS).exit_code == 0
    record_file = project / ".harness" / "install.json"
    record = json.loads(record_file.read_text())
    del record["settings_values"]
    record_file.write_text(json.dumps(record, indent=2) + "\n")
    return apply_the_project_file(project, kit, environ)


def whose_gate_group_the_owner_removed_by_hand(project, kit, environ) -> Applied:
    installed_with_the_default_point(project, kit, environ)
    settings_file = project / SETTINGS_FILE
    settings = json.loads(settings_file.read_text())
    settings["hooks"]["PreCompact"].remove(GATE_GROUP)
    settings_file.write_text(json.dumps(settings, indent=2) + "\n")
    return apply_the_project_file(project, kit, environ)


def edit_the_gate_group(project: Path, **changes: object) -> None:
    """The owner's edit of the one gate group the kit wrote: a timeout, or another command."""
    settings_file = project / SETTINGS_FILE
    settings = json.loads(settings_file.read_text())
    groups = settings["hooks"]["PreCompact"]
    groups[groups.index(GATE_GROUP)]["hooks"][0].update(changes)
    settings_file.write_text(json.dumps(settings, indent=2) + "\n")


def whose_gate_timeout_the_owner_edited(project, kit, environ) -> Applied:
    installed_with_the_default_point(project, kit, environ)
    edit_the_gate_group(project, timeout=60)
    return apply_the_project_file(project, kit, environ)


def whose_gate_command_the_owner_edited(project, kit, environ) -> Applied:
    installed_with_the_default_point(project, kit, environ)
    edit_the_gate_group(project, command=GATE_COMMAND + " --mine")
    return apply_the_project_file(project, kit, environ)


def whose_gate_command_the_owner_commented_out(project, kit, environ) -> Applied:
    installed_with_the_default_point(project, kit, environ)
    edit_the_gate_group(project, command="# " + GATE_COMMAND)
    return apply_the_project_file(project, kit, environ)


def whose_gate_group_the_owner_edited_and_the_next_release_ships_another(project, kit, environ) -> Applied:
    installed_with_the_default_point(project, kit, environ)
    edit_the_gate_group(project, timeout=60)
    other_gate = {**GATE_GROUP, "hooks": [{**GATE_GROUP["hooks"][0], "timeout": 45}]}
    other_unit = release_files(auto_compact={"hooks": {"PreCompact": [other_gate]}}, standard="# STANDARD 3\n")
    tag_release(kit, environ, other_unit, THIRD_RELEASE)
    return apply_the_project_file(project, kit, environ)


def whose_step_fails_after_the_settings_write(project, kit, environ) -> Applied:
    installed_with_the_default_point(project, kit, environ)
    edit_project_file(project, auto_compact={"enabled": False})
    return apply_the_project_file(project, kit, environ, runner=ExcludeFileIsAFolder(environ))


def edited_gate_unit() -> UnitState:
    """The unit as an owner's edit of the gate group leaves it: both values stand, the kit's own group is not there."""
    return written_unit(DEFAULT_WINDOW)._replace(gate_wired=False)


APPLY_CASES: list[tuple[Callable[[Path, Path, dict[str, str]], Applied], int, str, UnitState, bool]] = [
    (switched_off, 0, "auto-compact off", NO_UNIT, False),
    (switched_on_again, 0, "auto-compact on", written_unit(DEFAULT_WINDOW), False),
    (switched_to_another_point, 0, "auto-compact on", written_unit(WINDOW_FOR_640K_POINT), False),
    (switched_to_the_highest_point, 0, "auto-compact on", written_unit(WINDOW_FOR_HIGHEST_POINT), False),
    (with_nothing_to_apply, 0, "is already at", written_unit(DEFAULT_WINDOW), True),
    (standing_on_a_release_without_the_unit, 0, "is already at", NO_UNIT, True),
    (standing_on_a_release_without_the_unit_with_an_older_record, 0, "is already at", NO_UNIT, True),
    (whose_gate_group_the_owner_removed_by_hand, 0, ".harness/project.json applied", written_unit(DEFAULT_WINDOW), False),
    (whose_gate_timeout_the_owner_edited, 2, "is not the group the kit wrote", edited_gate_unit(), True),
    (whose_gate_command_the_owner_commented_out, 0, ".harness/project.json applied", written_unit(DEFAULT_WINDOW), False),
    (whose_gate_command_the_owner_edited, 2, "is not the group the kit wrote", edited_gate_unit(), True),
    (whose_gate_group_the_owner_edited_and_the_next_release_ships_another, 2, "is not the group the kit wrote", edited_gate_unit(), True),
    (whose_step_fails_after_the_settings_write, 1, "as they were", written_unit(DEFAULT_WINDOW), True),
]


# Red when, in a scratch copy, `upgrade` at the installed release answers "already at" before it reads the project file,
# or `is_applied` stops asking whether the settings file still holds the unit's gate group, or `conflicts` matches the
# gate in the raw command (a group commented out is then refused as a second gate, where doctor calls it no gate).
@pytest.mark.parametrize(
    ("scenario", "exit_code", "said", "state", "files_kept"),
    APPLY_CASES,
    ids=[case[0].__name__.replace("_", " ") for case in APPLY_CASES],
)
def test_upgrade__when_the_release_is_the_installed_one__then_the_project_file_s_switch_is_applied_as_one_unit(
    host_project, released_kit, install_environ, scenario, exit_code, said, state, files_kept
):
    applied = scenario(host_project, released_kit, install_environ)
    assert applied.outcome.exit_code == exit_code, applied.outcome.text
    assert said in applied.outcome.text
    if said == "is already at":  # a run that applied nothing does not say the project file was applied
        assert ".harness/project.json applied" not in applied.outcome.text
    assert (applied.state, applied.files_kept) == (state, files_kept)


# Red when, in a scratch copy, the undo of an apply leaves a settings file the apply created: the run says "as they were"
# over a file that was not there.
def test_upgrade__when_a_step_fails_after_the_apply_created_the_settings_file__then_the_file_is_gone_again(
    host_project, released_kit, install_environ
):
    installed_with_the_default_point(host_project, released_kit, install_environ)
    (host_project / SETTINGS_FILE).unlink()
    edit_project_file(host_project, auto_compact={"enabled": False})
    record_before = (host_project / ".harness" / "install.json").read_bytes()
    outcome = run_helm_kit(
        ["upgrade", "--project", str(host_project)],
        install_environ,
        released_kit,
        runner=ExcludeFileIsAFolder(install_environ),
    )
    assert outcome.exit_code == 1, outcome.text
    assert "as they were" in outcome.text
    assert not (host_project / SETTINGS_FILE).exists()
    assert (host_project / ".harness" / "install.json").read_bytes() == record_before
