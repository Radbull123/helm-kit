"""install and uninstall as the owner runs them, on a kit of real releases.

What they write, refuse, print and undo is pinned by hand, so no change to the kit can alter any of it in someone else's
project unseen. Every expected line is written out by hand.
"""

from __future__ import annotations

import io
import json
import os
import shutil
import sys
import tarfile
from pathlib import Path

import pytest

from helm_kit.report import Report
from helm_kit.runner import ToolRunner, git, git_output
from kit.tests.helm_kit_runs import (
    CHAT_LINE,
    CommandOutcome,
    FIRST_RELEASE,
    INSTALL_OPTIONS,
    InterruptedAt,
    NEXT_RELEASE,
    NO_SCOPE,
    OWNER_NEEDED,
    RELEASE_PYPROJECT,
    REPOSITORY_ROOT,
    RULES_FILE,
    TerminalStream,
    WORKSPACE_TABLE,
    commit_and_tag,
    commit_of,
    git_lines,
    install,
    make_repo,
    project_files,
    release_files,
    run_helm_kit,
    stand_in_uv,
    tag_release,
)

MEMORY_FOLDER = "helm-memory"
PLAIN = (
    '{\n  "schema_version": 1,\n  "owner": "human:anna",\n  "product_deciders": [],\n  "memory_dir": "helm-memory",\n'
    '  "profiles": [\n'
    '    "~/.claude-test"\n  ],\n  "wiring": "settings.local.json",\n'
    '  "auto_compact": {\n    "compaction_point_tokens": 620000\n  }\n}\n'
)
CODEX = PLAIN.replace('"wiring": "settings.local.json",', '"wiring": "settings.json",\n  "codex": true,')
NON_ASCII = PLAIN.replace("~/.claude-test", "~/profil\\u00f6")
# Today's .harness/install.json for one install with `--profile ~/profilö --scope local` into a project that had no
# .claude/ folder; {commit} and {home} are filled in by the test.
INSTALL_RECORD = r"""{
  "schema_version": 1,
  "installed_commit": "{commit}",
  "installed_tag": "v2026.01.01.1",
  "previous_commit": "",
  "previous_tag": "",
  "settings_file": ".claude/settings.local.json",
  "settings_entries": {
    "hooks": {
      "SessionStart": [
        {
          "hooks": [
            {
              "type": "command",
              "command": "echo helm-start"
            }
          ]
        }
      ]
    }
  },
  "plugin_entries": {
    "extraKnownMarketplaces": {
      "helm": {
        "source": {
          "source": "directory",
          "path": "harness"
        }
      }
    },
    "enabledPlugins": {
      "helm@helm": true,
      "superpowers@anthropic-plugin-directory": true
    }
  },
  "settings_values": {},
  "ask_rules": [
    "Bash(sh -*)",
    "Bash(eval *)"
  ],
  "deny_rules": [
    "Bash(*launch*codes*)"
  ],
  "rules_text": "# Rules\n\nThe test release's one rule.\n",
  "created_settings_keys": [
    "hooks",
    "hooks/SessionStart",
    "permissions",
    "permissions/ask",
    "permissions/deny"
  ],
  "created_plugin_keys": [
    "extraKnownMarketplaces",
    "enabledPlugins"
  ],
  "profile_folders": [
    "{home}/profil\u00f6"
  ],
  "exclude_lines": [
    "/harness/",
    "/.harness/",
    "/helm-memory/",
    "/.claude/state/missing-hooks/",
    "/.claude/rules/helm-kit.md",
    "/.claude/settings.local.json"
  ],
  "created_folders": [
    ".claude",
    ".claude/rules"
  ],
  "created_settings_file": true,
  "codex_paths": []
}
"""
OWNER_SETTINGS = {
    # The first ask and deny rules equal ones the test release wires: they were the owner's first and stay theirs.
    "permissions": {
        "allow": ["Bash(ls)"],
        "ask": ["Bash(eval *)", "Bash(git push *)"],
        "deny": ["Bash(*launch*codes*)", "Bash(curl *)"],
    },
    "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo mine"}]}]},
    # The kit enables superpowers too; the owner's own entry under that name is theirs and must survive.
    "enabledPlugins": {"other@market": True, "superpowers@anthropic-plugin-directory": False},
}
OWNER_NOTES = {"notes.md": "mine\n"}
MODULE_FILES = ["domain/INDEX.md", "dossier.md", "progress.md", "qa.md", "roadmap.json"]
SEED_STANDARD_PATH = "kit/memory-seed/STANDARD.md"
SECRET_SCAN_MARKER = "# helm-kit: memory secret scan"
TEMPLATE_REFUSAL = (
    'release v2026.01.01.2: kit/wiring.template.json must be one object with "hooks": event → list of objects, and '
    'optionally "auto_compact": an object holding "hooks": event → list of objects, and "ask_rules" and '
    '"deny_rules": lists of text'
)
# One case: the folder that must stay as it was, the options after `install`, and the whole text expected.
RefusedCase = tuple[Path, list[str], str]


def outside_the_memory(files: dict[str, bytes]) -> dict[str, bytes]:
    return {path: held for path, held in files.items() if path.split("/")[0] != MEMORY_FOLDER}


def profile_marketplaces(environ: dict[str, str]) -> dict[str, object]:
    """The marketplace cache install writes into the profile of INSTALL_OPTIONS, outside the project."""
    return json.loads((Path(environ["HOME"]) / ".claude-test" / "plugins" / "known_marketplaces.json").read_text())


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        (INSTALL_OPTIONS, PLAIN),
        (("--profile", "~/.claude-test", "--owner", "human:anna", "--scope", "project", "--codex"), CODEX),
        (("--profile", "~/profilö", "--owner", "human:anna", "--scope", "local"), NON_ASCII),
    ],
    ids=["plain", "codex in the shared file", "a profile not in ASCII"],
)
def test_install__when_it_succeeds__then_project_json_is_todays_bytes(
    host_project, released_kit, install_environ, options, expected
):
    outcome = install(host_project, install_environ, released_kit, *options)
    assert outcome.exit_code == 0, outcome.text
    assert (host_project / ".harness" / "project.json").read_text(encoding="ascii") == expected


def test_install__when_it_succeeds__then_install_json_is_todays_bytes(host_project, released_kit, install_environ):
    commit = commit_of(released_kit, install_environ, FIRST_RELEASE)
    options = ("--profile", "~/profilö", "--owner", "human:anna", "--scope", "local")
    outcome = install(host_project, install_environ, released_kit, *options)
    assert outcome.exit_code == 0, outcome.text
    expected = INSTALL_RECORD.replace("{commit}", commit).replace("{home}", install_environ["HOME"])
    assert (host_project / ".harness" / "install.json").read_text(encoding="ascii") == expected


def write_local_settings(project: Path, document: dict) -> None:
    settings = project / ".claude" / "settings.local.json"
    settings.parent.mkdir()
    settings.write_text(json.dumps(document, indent=2) + "\n")


def owner_settings_before(project: Path) -> None:
    write_local_settings(project, OWNER_SETTINGS)


def owner_empty_deny_list_before(project: Path) -> None:
    write_local_settings(project, {"permissions": {"deny": []}})


def owner_empty_permissions_before(project: Path) -> None:
    write_local_settings(project, {"permissions": {}})


def nothing_before(project: Path) -> None:
    pass


@pytest.mark.parametrize(
    ("prepare", "codex_options", "recorded_codex_paths"),
    [
        (owner_settings_before, (), []),
        (owner_empty_deny_list_before, (), []),
        (owner_empty_permissions_before, (), []),
        (nothing_before, (), []),
        (nothing_before, ("--codex",), ["AGENTS.md"]),
    ],
    ids=[
        "the owner's settings before",
        "the owner's empty deny list before",
        "the owner's empty permissions before",
        "nothing before",
        "--codex",
    ],
)
def test_uninstall__when_run_after_install__then_only_the_memory_is_left(
    host_project, released_kit, install_environ, prepare, codex_options, recorded_codex_paths
):
    prepare(host_project)
    before = project_files(host_project)
    installed = install(host_project, install_environ, released_kit, *INSTALL_OPTIONS, *codex_options)
    assert installed.exit_code == 0, installed.text
    assert json.loads((host_project / ".harness" / "install.json").read_text())["codex_paths"] == recorded_codex_paths
    uninstalled = run_helm_kit(["uninstall", "--project", str(host_project)], install_environ, released_kit)
    assert uninstalled.exit_code == 0, uninstalled.text
    assert outside_the_memory(project_files(host_project)) == before
    assert (host_project / MEMORY_FOLDER / "STANDARD.md").is_file()
    assert "helm" not in profile_marketplaces(install_environ)


@pytest.mark.skipif(os.geteuid() == 0, reason="root removes a folder whatever its mode, so nothing is unremovable")
def test_uninstall__when_a_folder_of_harness_cannot_be_removed__then_it_stops_saying_what_and_how_to_go_on(
    installed_host_project, released_kit, install_environ
):
    locked = installed_host_project / "harness" / "bin"
    locked.chmod(0o555)
    try:
        outcome = run_helm_kit(["uninstall", "--project", str(installed_host_project)], install_environ, released_kit)
    finally:
        locked.chmod(0o755)
    assert (outcome.exit_code, outcome.text.splitlines()) == (
        1,
        [
            f"uninstall stopped: [Errno 13] Permission denied: '{locked}'",
            "fix that file, then run helm-kit uninstall again",
        ],
    )
    assert (installed_host_project / ".harness" / "install.json").is_file()


# Red when, in a scratch copy, `_unchanged_installed` stops refusing an edited file, or an untracked one (its own case):
# uninstall then deletes the file with `harness/`. Upgrade and rollback ask the same method.
@pytest.mark.parametrize(
    ("changed_file", "named"),
    [("pyproject.toml", "has edited files: pyproject.toml"), ("notes.md", "has untracked files: notes.md")],
    ids=["edited", "untracked"],
)
def test_uninstall__when_a_file_in_harness_is_the_owners_work__then_refused_and_the_file_stays(
    installed_host_project, released_kit, install_environ, changed_file, named
):
    (installed_host_project / "harness" / changed_file).write_text("# the owner's work, not committed\n")
    before = project_files(installed_host_project)
    outcome = run_helm_kit(["uninstall", "--project", str(installed_host_project)], install_environ, released_kit)
    assert outcome.exit_code == 2, outcome.text
    assert named in outcome.text
    assert project_files(installed_host_project) == before


def stopped_at_the_profile(argv: list[str], project: Path, environ: dict[str, str], kit: Path) -> CommandOutcome:
    marketplaces_file = Path(environ["HOME"]) / ".claude-test" / "plugins" / "known_marketplaces.json"
    marketplaces_file.chmod(0o444)
    try:
        return run_helm_kit(argv, environ, kit)
    finally:
        marketplaces_file.chmod(0o644)


def stopped_by_ctrl_c(argv: list[str], project: Path, environ: dict[str, str], kit: Path) -> CommandOutcome:
    """The third `rev-parse --show-toplevel` of an uninstall is its first git call after the settings write."""
    runner = InterruptedAt(environ, ("rev-parse", "--show-toplevel"), occurrence=3)
    return run_helm_kit(argv, environ, kit, runner=runner)


SKIPPED_AS_ROOT = pytest.mark.skipif(
    os.geteuid() == 0, reason="root writes whatever the mode, so nothing is read-only"
)


# Red when the record on disk still lists entries that the stopped run already took out of the settings file.
@pytest.mark.parametrize(
    ("stopped_run", "named_in_the_outcome"),
    [
        pytest.param(stopped_at_the_profile, "known_marketplaces.json", marks=SKIPPED_AS_ROOT),
        pytest.param(stopped_by_ctrl_c, "was cancelled part-way"),
    ],
    ids=["a later step fails", "Ctrl-C after the settings write"],
)
def test_uninstall__when_run_again_after_stopping_part_way__then_the_owners_copies_of_the_kits_entries_stay(
    installed_host_project, released_kit, install_environ, stopped_run, named_in_the_outcome
):
    settings_file = installed_host_project / ".claude" / "settings.local.json"
    settings = json.loads(settings_file.read_text())
    # The owner asks about one of the kit's rules, and runs one of its hook groups, on their own account too.
    owners_rule, owners_group = "Bash(eval *)", settings["hooks"]["SessionStart"][0]
    settings["permissions"]["ask"].append(owners_rule)
    settings["hooks"]["SessionStart"].append(owners_group)
    settings_file.write_text(json.dumps(settings, indent=2) + "\n")
    owners_only = {"hooks": {"SessionStart": [owners_group]}, "permissions": {"ask": [owners_rule]}}

    def settings_left() -> object:
        # A file the kit created is removed once it is empty, so no file means the owner's entries went too.
        return json.loads(settings_file.read_text()) if settings_file.is_file() else {}

    uninstall_command = ["uninstall", "--project", str(installed_host_project)]
    first_run = stopped_run(uninstall_command, installed_host_project, install_environ, released_kit)
    assert first_run.exit_code == 1 and named_in_the_outcome in first_run.text, first_run.text
    assert settings_left() == owners_only  # the kit's entries are out, so the run did get past its settings write
    second_run = run_helm_kit(uninstall_command, install_environ, released_kit)
    assert second_run.exit_code == 0, second_run.text
    assert settings_left() == owners_only


def no_memory(project: Path, environ: dict[str, str]) -> None:
    pass


def a_memory_of_its_own(project: Path, environ: dict[str, str]) -> None:
    make_repo(project / MEMORY_FOLDER, environ, OWNER_NOTES)


def owner_settings_on_one_line(project: Path, environ: dict[str, str]) -> None:
    """Compact, because the undo re-saves a settings file with an indent: only restoring its bytes gives these back."""
    settings = project / ".claude" / "settings.local.json"
    settings.parent.mkdir()
    settings.write_text(json.dumps(OWNER_SETTINGS) + "\n")


@pytest.mark.parametrize(
    "prepare",
    [no_memory, a_memory_of_its_own, owner_settings_on_one_line],
    ids=["no memory before", "a memory before", "owner settings on one line"],
)
def test_install__when_a_step_fails__then_the_project_is_as_it_was(
    host_project, released_kit, install_environ, prepare
):
    tag_release(released_kit, install_environ, release_files(doctor_problems=1), NEXT_RELEASE)
    prepare(host_project, install_environ)
    before = project_files(host_project)
    outcome = install(host_project, install_environ, released_kit, *INSTALL_OPTIONS)
    assert outcome.exit_code == 1, outcome.text
    assert "harness doctor reports 1 problem(s)" in outcome.text
    assert "is as it was before the install" in outcome.text
    assert project_files(host_project) == before
    assert "helm" not in profile_marketplaces(install_environ)


@SKIPPED_AS_ROOT
def test_install__when_the_project_folder_cannot_be_written__then_it_says_the_folder_is_as_it_was(
    host_project, released_kit, install_environ
):
    before = project_files(host_project)
    host_project.chmod(0o555)
    try:
        outcome = install(host_project, install_environ, released_kit, *INSTALL_OPTIONS)
    finally:
        host_project.chmod(0o755)
    assert outcome.exit_code == 1, outcome.text
    assert outcome.text.splitlines()[-1] == f"{host_project} is as it was before the install", outcome.text
    assert project_files(host_project) == before


class SettingsFileBecomesAFolder(ToolRunner):
    """At the doctor step the settings file is replaced by a folder and the stand-in harness reports a problem, so the
    install fails at that step and its undo cannot rewrite the settings file. A folder, not a file mode, so the case
    holds when the suite runs as root."""

    def __init__(self, environ: dict[str, str], project: Path) -> None:
        super().__init__(environ)
        self.project = project

    def run(self, command, *arguments, **options):
        if [str(word) for word in command[1:2]] == ["doctor"]:
            settings = self.project / ".claude" / "settings.local.json"
            settings.unlink()
            settings.mkdir()
        return super().run(command, *arguments, **options)


def test_install__when_its_undo_cannot_put_a_part_back__then_it_names_that_part_and_never_says_as_it_was(
    host_project, released_kit, install_environ
):
    tag_release(released_kit, install_environ, release_files(doctor_problems=1), NEXT_RELEASE)
    shown = io.StringIO()
    outcome = run_helm_kit(
        ["install", "--project", str(host_project), *INSTALL_OPTIONS],
        install_environ,
        released_kit,
        runner=SettingsFileBecomesAFolder(install_environ, host_project),
        report=Report(shown),
    )
    assert (outcome.exit_code, outcome.text.splitlines()) == (
        1,
        [
            "install failed: step 'doctor' failed: harness doctor reports 1 problem(s)",
            "the undo could not put everything back:",
            f"could not remove the wiring: [Errno 21] Is a directory: '{host_project}/.claude/settings.local.json'",
        ],
    )
    assert shown.getvalue().splitlines()[-1] == "↩ undo          1 part(s) could not be put back; they are listed below"


def test_install__when_a_link_stands_at_the_settings_file_s_temporary_name__then_nothing_is_written_through_it(
    host_project, released_kit, install_environ, tmp_path
):
    """A repository the owner installs into can commit a link there; install must neither rewrite the file outside the
    project nor leave the settings file as a link to it."""
    outside = tmp_path / "outside" / "file"
    outside.parent.mkdir()
    outside.write_text("the owner's file outside the project\n")
    (host_project / ".claude").mkdir()
    (host_project / ".claude" / "settings.local.json.helm-kit-new").symlink_to(outside)
    outcome = install(host_project, install_environ, released_kit, *INSTALL_OPTIONS)
    assert outcome.exit_code == 0, outcome.text
    assert outside.read_text() == "the owner's file outside the project\n"
    settings = host_project / ".claude" / "settings.local.json"
    assert not settings.is_symlink()
    assert json.loads(settings.read_text())["enabledPlugins"]["helm@helm"] is True


def a_file_and_two_bad_values(tmp_path: Path, project: Path, environ: dict[str, str], kit: Path) -> RefusedCase:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    a_file = elsewhere / "a-file"
    a_file.write_text("x")
    options = [
        "--project", str(a_file), "--profile", "~/p", "--owner", "anna", "--memory-dir", "a/b", "--scope", "local"
    ]
    expected = (
        "refused:\n"
        f"- {a_file} is not a folder\n"
        "- the owner must be a person id like human:<name>, not 'anna'\n"
        "- the memory folder must be one folder name inside the project, not 'a/b'"
    )
    return elsewhere, options, expected


def the_word_none(tmp_path: Path, project: Path, environ: dict[str, str], kit: Path) -> RefusedCase:
    options = ["--project", str(project), "--profile", "~/p", "--owner", "None", "--scope", "local"]
    return project, options, "refused:\n- the owner must be a person id like human:<name>, not 'none'"


def the_memory_named_harness(tmp_path: Path, project: Path, environ: dict[str, str], kit: Path) -> RefusedCase:
    options = ["--project", str(project), *INSTALL_OPTIONS, "--memory-dir", "harness"]
    return project, options, "refused:\n- the memory folder cannot be harness/, which holds the harness copy"


def an_installed_project(tmp_path: Path, project: Path, environ: dict[str, str], kit: Path) -> RefusedCase:
    installed = install(project, environ, kit, *INSTALL_OPTIONS)
    assert installed.exit_code == 0, installed.text
    expected = (
        f"refused:\n- {project} already has harness/ and .harness/, which install writes itself; "
        "an installed project is changed with upgrade or uninstall, and anything else by that name must be moved "
        "away first"
    )
    return project, ["--project", str(project), *INSTALL_OPTIONS], expected


def a_project_with_only_a_harness_folder(
    tmp_path: Path, project: Path, environ: dict[str, str], kit: Path
) -> RefusedCase:
    (project / "harness").mkdir()
    expected = (
        f"refused:\n- {project} already has harness/, which install writes itself; "
        "an installed project is changed with upgrade or uninstall, and anything else by that name must be moved "
        "away first"
    )
    return project, ["--project", str(project), *INSTALL_OPTIONS], expected


def a_project_with_only_a_dot_harness_folder(
    tmp_path: Path, project: Path, environ: dict[str, str], kit: Path
) -> RefusedCase:
    (project / ".harness").mkdir()
    expected = (
        f"refused:\n- {project} already has .harness/, which install writes itself; "
        "an installed project is changed with upgrade or uninstall, and anything else by that name must be moved "
        "away first"
    )
    return project, ["--project", str(project), *INSTALL_OPTIONS], expected


def the_project_s_own_agents_file(tmp_path: Path, project: Path, environ: dict[str, str], kit: Path) -> RefusedCase:
    (project / "AGENTS.md").write_text("the owner's agents\n")
    options = ["--project", str(project), *INSTALL_OPTIONS, "--codex"]
    return project, options, f"refused:\n- {project}/AGENTS.md is the project's own file; --codex never overwrites it"


def a_memory_inside_the_host_repository(
    tmp_path: Path, project: Path, environ: dict[str, str], kit: Path
) -> RefusedCase:
    memory = project / MEMORY_FOLDER
    memory.mkdir()
    (memory / "notes.md").write_text("mine\n")
    expected = (
        f"refused:\n- {memory} exists but is not the top level of its own git repo; choose another --memory-dir, "
        "or make it a repo of its own first"
    )
    return project, ["--project", str(project), *INSTALL_OPTIONS], expected


@pytest.mark.parametrize(
    "case",
    [
        a_file_and_two_bad_values,
        the_word_none,
        the_memory_named_harness,
        an_installed_project,
        a_project_with_only_a_harness_folder,
        a_project_with_only_a_dot_harness_folder,
        the_project_s_own_agents_file,
        a_memory_inside_the_host_repository,
    ],
    ids=[
        "a file and two bad values",
        "the word None stays text",
        "the memory cannot be harness",
        "the project has both of install's folders",
        "the project has only harness/",
        "the project has only .harness/",
        "--codex over the project's own AGENTS.md",
        "a memory that is not its own repository",
    ],
)
def test_install__when_inputs_are_invalid__then_all_are_refused_before_writing(
    tmp_path, host_project, released_kit, install_environ, case
):
    watched, options, expected = case(tmp_path, host_project, install_environ, released_kit)
    before = project_files(watched)
    outcome = run_helm_kit(["install", *options], install_environ, released_kit)
    assert outcome.exit_code == 2
    assert outcome.text == expected
    assert project_files(watched) == before


@pytest.mark.parametrize(
    ("extra", "options", "expected"),
    [
        ({"CLAUDE_CONFIG_DIR": "{home}/.claude-work"}, (), "~/.claude-work"),
        ({"CLAUDE_CONFIG_DIR": ""}, (), "~/.claude"),
        ({}, ("--profile", ""), "~/.claude"),
        ({"CLAUDE_CONFIG_DIR": "rel"}, ("--profile", "~/p"), "~/p"),
    ],
    ids=[
        "CLAUDE_CONFIG_DIR names a profile",
        "CLAUDE_CONFIG_DIR is set and empty",
        "an empty --profile is given",
        "a --profile is given, so a relative CLAUDE_CONFIG_DIR is not read",
    ],
)
def test_install__when_inputs_with_a_default_are_missing_and_nothing_can_ask__then_their_defaults_are_used(
    tmp_path, host_project, released_kit, install_environ, monkeypatch, extra, options, expected
):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    home = install_environ["HOME"]
    environ = {**install_environ, **{name: value.replace("{home}", home) for name, value in extra.items()}}
    outcome = install(host_project, environ, released_kit, "--owner", "human:anna", "--scope", "local", *options)
    monkeypatch.undo()
    assert outcome.exit_code == 0, outcome.text
    stored = json.loads((host_project / ".harness" / "project.json").read_text())
    assert (stored["memory_dir"], stored["profiles"]) == ("helm-memory", [expected])
    assert stored["auto_compact"] == {"compaction_point_tokens": 620_000}
    cache = Path(home) / expected.removeprefix("~/") / "plugins" / "known_marketplaces.json"
    assert "helm" in json.loads(cache.read_text())
    assert list(elsewhere.iterdir()) == []


def no_profile_folder(value: str) -> str:
    return (
        f"CLAUDE_CONFIG_DIR is {value!r}, which is neither an absolute path nor one starting with ~/, so it names no "
        "profile folder; set it to the folder's full path, or pass --profile <dir>"
    )


@pytest.mark.parametrize(
    ("value", "options", "terminal_answer", "lines_before", "lines_after"),
    [
        ("rel", (), None, [OWNER_NEEDED], [NO_SCOPE]),
        ("~", ("--owner", "human:anna", "--scope", "local"), "1\n", [], []),
        ("~nosuchuser/x", ("--owner", "human:anna", "--scope", "local"), None, [], []),
    ],
    ids=["with the other inputs no one can ask for", "on a terminal, before the first question", "another user's home"],
)
def test_install__when_claude_config_dir_names_no_profile_folder__then_refused_before_anything_is_asked_or_written(
    tmp_path,
    host_project,
    released_kit,
    install_environ,
    monkeypatch,
    value,
    options,
    terminal_answer,
    lines_before,
    lines_after,
):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    stdin = io.StringIO("") if terminal_answer is None else TerminalStream(terminal_answer)
    monkeypatch.setattr(sys, "stdin", stdin)
    asked = TerminalStream()
    monkeypatch.setattr(sys, "stdout", asked)
    before = project_files(host_project)
    outcome = install(host_project, {**install_environ, "CLAUDE_CONFIG_DIR": value}, released_kit, *options)
    monkeypatch.undo()
    lines = [*lines_before, no_profile_folder(value), *lines_after]
    assert outcome == (2, "refused:\n- " + "\n- ".join(lines))
    assert asked.getvalue() == ""
    assert project_files(host_project) == before
    assert list(elsewhere.iterdir()) == []


def test_install__when_variables_are_named_like_profile_and_memory_dir__then_they_set_nothing(
    tmp_path, host_project, released_kit, install_environ, monkeypatch
):
    monkeypatch.setenv("PROFILE", "/elsewhere")
    monkeypatch.setenv("MEMORY_DIR", "other")
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    environ = {**install_environ, "PROFILE": "/elsewhere", "MEMORY_DIR": "other"}
    outcome = install(host_project, environ, released_kit, "--owner", "human:anna", "--scope", "local")
    monkeypatch.undo()
    assert outcome.exit_code == 0, outcome.text
    stored = json.loads((host_project / ".harness" / "project.json").read_text())
    assert (stored["memory_dir"], stored["profiles"]) == ("helm-memory", ["~/.claude"])


MEMORY_QUESTION_SENTENCE = "Helm needs a memory: a folder in this project that keeps decisions and questions."


@pytest.mark.parametrize(
    ("answers", "owner_questions", "expected", "settings_file", "other_file"),
    [
        (
            "   \n\nanna\n\n2\n\n",
            2,
            ("helm-memory", "human:anna", ["~/.claude-work"], 620_000),
            "settings.json",
            "settings.local.json",
        ),
        (
            "notes\nhuman:bob\n~/.claude-b\n1\n640,000\n",
            1,
            ("notes", "human:bob", ["~/.claude-b"], 640_000),
            "settings.local.json",
            "settings.json",
        ),
    ],
    ids=["empty answers take defaults, an empty owner is asked again", "answers given, a point typed with a comma"],
)
def test_install__when_inputs_are_missing_on_a_terminal__then_each_is_asked_showing_its_default(
    host_project, released_kit, install_environ, monkeypatch, answers, owner_questions, expected, settings_file, other_file
):
    home = install_environ["HOME"]
    environ = {**install_environ, "CLAUDE_CONFIG_DIR": f"{home}/.claude-work"}
    monkeypatch.setattr(sys, "stdin", TerminalStream(answers))
    asked = TerminalStream()
    monkeypatch.setattr(sys, "stdout", asked)
    outcome = install(host_project, environ, released_kit)
    monkeypatch.undo()
    assert outcome.exit_code == 0, outcome.text
    printed = asked.getvalue()
    position = 0
    for fragment in (
        MEMORY_QUESTION_SENTENCE,
        "Memory folder name [helm-memory]: ",
        "Who owns this project? (a short name, e.g. anna): ",
        f"Claude profile folder [{home}/.claude-work]: ",
        "Where should helm-kit register the Helm plugin?",
        ".claude/settings.local.json",
        ".claude/settings.json",
        "Compaction point in tokens [620,000]: ",
    ):
        position = printed.find(fragment, position)
        assert position != -1, f"{fragment!r} was not asked, in order, in {printed!r}"
        position += len(fragment)
    assert printed.count("Who owns this project? (a short name, e.g. anna): ") == owner_questions
    stored = json.loads((host_project / ".harness" / "project.json").read_text())
    assert (
        stored["memory_dir"], stored["owner"], stored["profiles"], stored["auto_compact"]["compaction_point_tokens"]
    ) == expected
    registered = json.loads((host_project / ".claude" / settings_file).read_text())
    assert registered["enabledPlugins"]["helm@helm"] is True
    assert not (host_project / ".claude" / other_file).exists()


PROFILE_RETRY = "a profile folder typed here must be absolute or start with ~/, not "
OWNER_RETRY = "an owner typed here is a short name, or the full id as human:<name>, not "
POINT_RETRY = "a compaction point typed here is a whole number of tokens, not "
# Text, then full-width and Arabic-Indic digits.
NOT_WHOLE_NUMBERS = ("abc", "６４００００", "٦٤٠٠٠٠")


@pytest.mark.parametrize(
    ("answers", "options", "key", "stored_value", "retries", "question", "times_asked"),
    [
        (
            "Human:anna\nbot:x\nanna\n",
            ("--scope", "local", "--memory-dir", "helm-memory", "--profile", "~/.claude-test",
             "--compaction-point-tokens", "620000"),
            "owner",
            "human:anna",
            [OWNER_RETRY + "'Human:anna'", OWNER_RETRY + "'bot:x'"],
            "Who owns this project? (a short name, e.g. anna): ",
            3,
        ),
        (
            "~\nrel\n~/.claude-b\n",
            ("--owner", "human:anna", "--scope", "local", "--memory-dir", "helm-memory",
             "--compaction-point-tokens", "620000"),
            "profiles",
            ["~/.claude-b"],
            [PROFILE_RETRY + "'~'", PROFILE_RETRY + "'rel'"],
            "Claude profile folder [",
            3,
        ),
        (
            "\n".join([*NOT_WHOLE_NUMBERS, "640000"]) + "\n",
            (*INSTALL_OPTIONS, "--memory-dir", "helm-memory"),
            "auto_compact",
            {"compaction_point_tokens": 640_000},
            [POINT_RETRY + repr(answer) for answer in NOT_WHOLE_NUMBERS],
            "Compaction point in tokens [620,000]: ",
            4,
        ),
    ],
    ids=["an owner that is no short name", "a profile folder neither absolute nor under home",
         "a compaction point that is no whole number"],
)
def test_install__when_a_typed_answer_cannot_be_used__then_it_is_asked_again(
    tmp_path,
    host_project,
    released_kit,
    install_environ,
    monkeypatch,
    answers,
    options,
    key,
    stored_value,
    retries,
    question,
    times_asked,
):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    monkeypatch.setattr(sys, "stdin", TerminalStream(answers))
    asked = TerminalStream()
    monkeypatch.setattr(sys, "stdout", asked)
    outcome = install(host_project, install_environ, released_kit, *options)
    monkeypatch.undo()
    assert outcome.exit_code == 0, outcome.text
    stored = json.loads((host_project / ".harness" / "project.json").read_text())
    assert stored[key] == stored_value
    printed = asked.getvalue()
    assert [retry for retry in retries if retry not in printed] == []
    assert printed.count(question) == times_asked
    assert list(elsewhere.iterdir()) == []


def test_install__when_every_input_is_given_on_a_terminal__then_nothing_is_asked(
    host_project, released_kit, install_environ, monkeypatch
):
    # The answer a prompt would read is the other scope: the flag must win, and no question may be printed.
    monkeypatch.setattr(sys, "stdin", TerminalStream("2\n"))
    asked = TerminalStream()
    monkeypatch.setattr(sys, "stdout", asked)
    outcome = install(
        host_project, install_environ, released_kit, *INSTALL_OPTIONS, "--memory-dir", "helm-memory",
        "--compaction-point-tokens", "640000",
    )
    monkeypatch.undo()
    assert outcome.exit_code == 0, outcome.text
    assert (host_project / ".claude" / "settings.local.json").is_file()
    assert not (host_project / ".claude" / "settings.json").exists()
    assert asked.getvalue() == ""
    stored = json.loads((host_project / ".harness" / "project.json").read_text())
    assert stored["auto_compact"] == {"compaction_point_tokens": 640_000}


@pytest.mark.parametrize("point", [600_000, 660_000], ids=["at the handoff soft limit", "at the ceiling"])
def test_install__when_the_compaction_point_is_outside_the_range__then_refused_before_writing(
    host_project, released_kit, install_environ, point
):
    before = project_files(host_project)
    outcome = install(host_project, install_environ, released_kit, *INSTALL_OPTIONS, "--compaction-point-tokens", str(point))
    assert outcome.exit_code == 2, outcome.text
    for fragment in ("--compaction-point-tokens", "compaction_point_tokens", "600000", "660000"):
        assert fragment in outcome.text
    assert project_files(host_project) == before


def test_install__when_the_compaction_point_flag_is_not_a_whole_number__then_refused_before_writing(
    host_project, released_kit, install_environ
):
    before = project_files(host_project)
    outcome = install(host_project, install_environ, released_kit, *INSTALL_OPTIONS, "--compaction-point-tokens", "abc")
    assert outcome.exit_code == 2, outcome.text
    assert "helm-kit install was given a value it cannot use" in outcome.text
    assert project_files(host_project) == before


def test_install__when_a_typed_compaction_point_is_not_a_whole_number__then_it_is_asked_again(
    host_project, released_kit, install_environ, monkeypatch
):
    monkeypatch.setattr(sys, "stdin", TerminalStream("abc\n６４００００\n٦٤٠٠٠٠\n640000\n"))
    asked = TerminalStream()
    monkeypatch.setattr(sys, "stdout", asked)
    outcome = install(host_project, install_environ, released_kit, *INSTALL_OPTIONS, "--memory-dir", "helm-memory")
    monkeypatch.undo()
    assert outcome.exit_code == 0, outcome.text
    stored = json.loads((host_project / ".harness" / "project.json").read_text())
    assert stored["auto_compact"] == {"compaction_point_tokens": 640_000}
    printed = asked.getvalue()
    retry = "a compaction point typed here is a whole number of tokens, not "
    for answer in ("abc", "６４００００", "٦٤٠٠٠٠"):  # text, then full-width and Arabic-Indic digits
        assert retry + repr(answer) in printed
    assert printed.count("Compaction point in tokens [620,000]: ") == 4


@pytest.mark.parametrize(
    ("edited", "removed", "expected_line"),
    [
        (
            {".claude-plugin/plugin.json": '{"name": "other"}\n'},
            (),
            "release v2026.01.01.2: .claude-plugin/plugin.json names the plugin 'other', not 'helm'",
        ),
        (
            {".claude-plugin/plugin.json": "{not json\n"},
            (),
            "release v2026.01.01.2: .claude-plugin/plugin.json is not valid JSON "
            "(Expecting property name enclosed in double quotes: line 1 column 2 (char 1))",
        ),
        (
            {".claude-plugin/plugin.json": "{}\n"},
            (),
            "release v2026.01.01.2: .claude-plugin/plugin.json names the plugin None, not 'helm'",
        ),
        (
            {".claude-plugin/plugin.json": "[]\n"},
            (),
            "release v2026.01.01.2: .claude-plugin/plugin.json names the plugin None, not 'helm'",
        ),
        ({"kit/wiring.template.json": '{"hooks": {}, "extra": 1}\n'}, (), TEMPLATE_REFUSAL),
        ({"kit/wiring.template.json": '{"hooks": {"Stop": ["not a hook group"]}}\n'}, (), TEMPLATE_REFUSAL),
        ({"kit/wiring.template.json": '{"hooks": {}, "ask_rules": "Bash(sh)"}\n'}, (), TEMPLATE_REFUSAL),
        (
            {"kit/wiring.template.json": "{not json\n"},
            (),
            "release v2026.01.01.2: kit/wiring.template.json is not valid JSON "
            "(Expecting property name enclosed in double quotes: line 1 column 2 (char 1))",
        ),
        ({}, ("pyproject.toml", "uv.lock"), "release v2026.01.01.2 has no pyproject.toml"),
        (
            {"pyproject.toml": RELEASE_PYPROJECT.replace('[tool.uv]\ndefault-groups = ["pane"]\n', "")},
            (),
            "release v2026.01.01.2: pyproject.toml names no list of groups in [tool.uv] default-groups (it holds "
            "nothing), so helm-kit cannot tell which packages a project gets; the release must list them there by name",
        ),
        (
            {"pyproject.toml": RELEASE_PYPROJECT.replace(WORKSPACE_TABLE, "")},
            (),
            "release v2026.01.01.2: pyproject.toml declares no [tool.uv.workspace] table, so a uv workspace in a "
            "folder above a project could take harness/ as its member and install the harness into that workspace; "
            "the release must declare the table, even an empty one",
        ),
        ({}, ("uv.lock",), "release v2026.01.01.2 has no uv.lock"),
        (
            {"uv.toml": "offline = true\n"},
            (),
            "release v2026.01.01.2 carries a uv.toml, which uv reads in place of [tool.uv] in pyproject.toml, so "
            "helm-kit cannot tell which uv versions and groups the release accepts; the release must keep its uv "
            "settings in pyproject.toml",
        ),
        ({"uv.lock/kept": "x\n"}, ("uv.lock",), "release v2026.01.01.2 has no uv.lock"),
    ],
    ids=[
        "the manifest names another plugin",
        "the manifest is not JSON",
        "the manifest names no plugin",
        "the manifest is not an object",
        "the template holds another key",
        "a hook group of the template is not an object",
        "the ask rules are not a list",
        "the template is not JSON",
        "no pyproject.toml",
        "no group list",
        "no workspace table",
        "no uv.lock",
        "a uv.toml beside pyproject.toml",
        "uv.lock is a folder",
    ],
)
def test_install__when_the_release_is_malformed__then_refused_before_writing(
    host_project, released_kit, install_environ, edited, removed, expected_line
):
    files = {path: text for path, text in {**release_files(), **edited}.items() if path not in removed}
    for path in removed:
        (released_kit / path).unlink()
    tag_release(released_kit, install_environ, files, NEXT_RELEASE, lock="uv.lock" not in removed)
    before = project_files(host_project)
    outcome = install(host_project, install_environ, released_kit, *INSTALL_OPTIONS)
    assert outcome.exit_code == 2
    assert outcome.text == f"refused:\n- {expected_line}"
    assert project_files(host_project) == before


def test_install__when_modules_are_seeded__then_each_gets_its_files(host_project, released_kit, install_environ):
    modules = ("--module", "billing=BIL", "--module", "search=SEA")
    options = ["install", "--project", str(host_project), *INSTALL_OPTIONS, *modules]
    shown = io.StringIO()
    outcome = run_helm_kit(options, install_environ, released_kit, report=Report(shown))
    assert outcome.exit_code == 0, outcome.text
    assert "✓ memory        helm-memory/ created with modules billing, search" in shown.getvalue().splitlines()
    memory = host_project / MEMORY_FOLDER
    for name, prefix in (("billing", "BIL"), ("search", "SEA")):
        module = memory / "modules" / name
        seeded = sorted(path.relative_to(module).as_posix() for path in module.rglob("*") if path.is_file())
        assert seeded == MODULE_FILES
        roadmap = json.loads((module / "roadmap.json").read_text())
        assert (roadmap["module"], roadmap["feature_prefix"]) == (name, prefix)
        assert 'schema_version: "3.10"' in (module / "dossier.md").read_text().splitlines()
        assert roadmap["schema_version"] == "3.10"
    assert git_lines(memory, install_environ, "log", "-1", "--format=%s") == ["Add modules billing, search"]


@pytest.mark.parametrize(
    ("memory_files", "module_options", "expected_line"),
    [
        (
            None,
            ("--module", "bad"),
            "--module bad must be <name>=<PREFIX>, the name in lower case (letters, digits, hyphens) and the prefix "
            "in upper case, like billing=BIL",
        ),
        (None, ("--module", "billing=BIL", "--module", "billing=BIX"), "--module names billing twice"),
        (
            OWNER_NOTES,
            ("--module", "billing=BIL"),
            "--module seeds a new memory only; {memory} already exists and is left as it is",
        ),
    ],
    ids=["not name=PREFIX", "a name twice", "an existing memory"],
)
def test_install__when_a_module_seed_cannot_be_used__then_refused_before_writing(
    host_project, released_kit, install_environ, memory_files, module_options, expected_line
):
    memory = host_project / MEMORY_FOLDER
    if memory_files is not None:
        make_repo(memory, install_environ, memory_files)
    before = project_files(host_project)
    outcome = install(host_project, install_environ, released_kit, *INSTALL_OPTIONS, *module_options)
    assert outcome.exit_code == 2
    assert outcome.text == "refused:\n- " + expected_line.replace("{memory}", str(memory))
    assert project_files(host_project) == before


@pytest.mark.parametrize(
    ("standard", "must_carry"),
    [
        ('# STANDARD 1\n\nschema_version: "9.9"\n', ("schema_version", "--to")),
        ('---\nschema_version: "1"\n---\n# STANDARD 1\n', ("schema_version", "--to")),
        ('---\nstatus: x\n---\nschema_version: "9.9"\n', ("schema_version", "--to")),
        ('---\nschema_version: "1.7.3"\n---\n# STANDARD 1\n', ("schema_version", "--to")),
        ('---\nschema_version: "1.8"\n# STANDARD 1\n', ("schema_version", "--to")),
        (None, ("has no",)),
    ],
    ids=[
        "no front matter",
        "a value off MAJOR.MINOR",
        "no schema_version before the closing fence",
        "a value with text after MAJOR.MINOR",
        "front matter that never closes",
        "no STANDARD.md in the release",
    ],
)
def test_install__when_the_seed_standard_gives_no_version__then_modules_are_refused_before_writing(
    host_project, released_kit, install_environ, standard, must_carry
):
    files = release_files()
    if standard is None:
        del files[SEED_STANDARD_PATH]
        (released_kit / SEED_STANDARD_PATH).unlink()
    else:
        files[SEED_STANDARD_PATH] = standard
    tag_release(released_kit, install_environ, files, NEXT_RELEASE)
    before = project_files(host_project)
    outcome = install(host_project, install_environ, released_kit, *INSTALL_OPTIONS, "--module", "billing=BIL")
    header, *reason_lines = outcome.text.splitlines()
    assert (outcome.exit_code, header, len(reason_lines)) == (2, "refused:", 1)
    assert [phrase for phrase in (SEED_STANDARD_PATH, *must_carry) if phrase not in reason_lines[0]] == []
    assert project_files(host_project) == before


@pytest.mark.parametrize(
    ("scope", "settings_path", "profile", "start_command"),
    [
        ("local", ".claude/settings.local.json", "~/.claude-test", "CLAUDE_CONFIG_DIR=~/.claude-test claude"),
        ("project", ".claude/settings.json", "~/.claude", "claude"),
    ],
    ids=["local scope, a profile of its own", "project scope, the default profile"],
)
def test_install__when_it_succeeds__then_its_result_names_what_it_did(
    host_project, released_kit, install_environ, scope, settings_path, profile, start_command
):
    first_commit = commit_of(released_kit, install_environ, FIRST_RELEASE)
    options = ("--profile", profile, "--owner", "human:anna", "--scope", scope)
    outcome = install(host_project, install_environ, released_kit, *options)
    assert outcome.exit_code == 0, outcome.text
    lines = outcome.text.splitlines()
    expected_lines = [
        f"installed v2026.01.01.1 ({first_commit}) into {host_project}",
        f"superpowers@anthropic-plugin-directory is enabled in {settings_path}, but a settings entry never fetches a "
        "plugin; run it once in the project: claude plugin install superpowers@anthropic-plugin-directory "
        f"--scope {scope}",
        f"start Helm under the profile: cd {host_project} && {start_command}",
    ]
    assert [line for line in expected_lines if line not in lines] == []
    assert lines[-1] == CHAT_LINE
    # What these lines said moved onto the steps' own lines: the memory and the plugin each report it.
    assert [line for line in lines if line.startswith("memory: ")] == []


def test_install__when_project_is_not_given__then_the_current_folder_is_installed(
    host_project, released_kit, install_environ, monkeypatch
):
    monkeypatch.chdir(host_project)
    outcome = run_helm_kit(["install", *INSTALL_OPTIONS], install_environ, released_kit)
    assert outcome.exit_code == 0, outcome.text
    assert (host_project / ".harness" / "install.json").is_file()
    assert (host_project / "harness" / ".venv" / "pyvenv.cfg").is_file()


def test_install__when_the_host_is_a_uv_workspace_that_matches_harness__then_uv_installs_into_harness(
    host_project, released_kit, install_environ
):
    """Real uv decides, with nothing scripted: the host's members would take `harness/` as a member and build the
    harness into the host's own `.venv`, were the release not its own workspace root (the fixture's release declares
    one, as this repository's `pyproject.toml` does)."""
    (host_project / "pyproject.toml").write_text(
        '[project]\nname = "host"\nversion = "0.0.0"\nrequires-python = ">=3.12"\ndependencies = []\n\n'
        '[tool.uv.workspace]\nmembers = ["harness"]\n'
    )
    outcome = install(host_project, install_environ, released_kit, *INSTALL_OPTIONS)
    assert outcome.exit_code == 0, outcome.text
    assert (host_project / "harness" / ".venv" / "pyvenv.cfg").is_file()
    assert not (host_project / ".venv").exists()


def install_this_repository(tmp_path: Path, project: Path, environ: dict[str, str]) -> tuple[CommandOutcome, Path]:
    """This repository's HEAD, taken by `git archive` from the commit so no uncommitted edit reaches it, committed and
    tagged as a release of a kit of its own, and installed into `project` with the stand-in uv first on `PATH`;
    returns the outcome and that kit."""
    runner = ToolRunner(environ)
    archive = tmp_path / "release.tar"
    git_output(runner, REPOSITORY_ROOT, "archive", "--format=tar", "-o", str(archive), "HEAD")
    release = tmp_path / "this-repository"
    with tarfile.open(archive) as files:
        files.extractall(release, filter="tar")
    commit_and_tag(release, environ, FIRST_RELEASE, "this repository's HEAD")
    options = ["install", "--project", str(project), *INSTALL_OPTIONS]
    uv_folder = stand_in_uv(tmp_path / "uv-bin", shutil.which("uv", path=environ["PATH"]))
    with_stand_in = {**environ, "PATH": os.pathsep.join([str(uv_folder), environ["PATH"]])}
    return run_helm_kit(options, with_stand_in, release, runner=ToolRunner(with_stand_in)), release


def test_install__when_the_release_is_this_repository__then_its_own_doctor_passes_and_its_hooks_are_wired(
    tmp_path, host_project, install_environ
):
    """The one install of a real release. Real: this repository's HEAD as the release, taken by `git archive` from
    the commit, so no uncommitted edit reaches it; git, the clone and the memory; the release's own `bin/harness
    doctor`, which install runs last; its wiring template and its memory seed's secret scan. Scripted: `uv sync`
    alone is answered by the stand-in uv on `PATH`, which exits 0, because a real sync needs the network. Not proved,
    because the stand-in never does it: what real uv does in a sync (its writes into `.venv`, building, its failures
    offline)."""
    outcome, release = install_this_repository(tmp_path, host_project, install_environ)
    assert outcome.exit_code == 0, outcome.text
    template = json.loads((release / "kit" / "wiring.template.json").read_text())
    settings = json.loads((host_project / ".claude" / "settings.local.json").read_text())
    # The release ships the auto-compact unit and the project's switch defaults on, so its gate group joins the hooks.
    expected = {event: [*groups] for event, groups in template["hooks"].items() if groups}
    for event, groups in template["auto_compact"]["hooks"].items():
        expected.setdefault(event, []).extend(groups)
    assert settings["hooks"] == expected
    assert (host_project / RULES_FILE).read_text() == (release / "core" / "rules" / "helm-kit.md").read_text()
    assert SECRET_SCAN_MARKER in (host_project / MEMORY_FOLDER / ".git" / "hooks" / "pre-commit").read_text()


# Red when, in a scratch copy, the memory is made without `refuse_pushes`, or its hook exits 0.
def test_installed_memory__when_it_is_pushed__then_git_refuses_and_nothing_arrives(
    installed_host_project, install_environ, tmp_path
):
    runner = ToolRunner(install_environ)
    elsewhere = tmp_path / "elsewhere.git"
    git_output(runner, tmp_path, "init", "--quiet", "--bare", str(elsewhere))
    pushed = git(runner, installed_host_project / MEMORY_FOLDER, "push", str(elsewhere), "HEAD:refs/heads/main")
    assert not pushed.ok
    assert "pushing is disabled" in pushed.stderr
    assert git_lines(elsewhere, install_environ, "for-each-ref") == []


def test_install__when_the_memory_exists__then_it_is_kept_as_it_was(host_project, released_kit, install_environ):
    """Its memory holds `notes.md` only; it passes because the fixture's harness is a stand-in."""
    memory = make_repo(host_project / MEMORY_FOLDER, install_environ, OWNER_NOTES)
    files_before = project_files(memory)
    # project_files leaves a project's own .git/ out, and the memory's hooks and config live there.
    git_folder_before = project_files(memory / ".git")
    head_before = git_lines(memory, install_environ, "rev-parse", "HEAD")
    shown = io.StringIO()
    options = ["install", "--project", str(host_project), *INSTALL_OPTIONS]
    outcome = run_helm_kit(options, install_environ, released_kit, report=Report(shown))
    assert outcome.exit_code == 0, outcome.text
    assert "✓ memory        helm-memory/ kept as it was" in shown.getvalue().splitlines()
    assert project_files(memory) == files_before
    assert project_files(memory / ".git") == git_folder_before
    assert git_lines(memory, install_environ, "rev-parse", "HEAD") == head_before
    kept_hooks = (
        f"the memory {memory} existed, so helm-kit left its git hooks as they are; add the secret scan with: cp -i "
    )
    assert any(line.startswith(kept_hooks) for line in outcome.text.splitlines())
