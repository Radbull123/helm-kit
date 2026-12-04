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

from harness_control_plane.owner.keys import KEY_NAME
from helm_kit.project_tools import INSTALLED_PACKAGES_FILE
from helm_kit.report import Report
from helm_kit.runner import ToolRunner, git_output
from kit.tests.helm_kit_runs import (
    CommandOutcome,
    FIRST_RELEASE,
    FRONT_END_PACKAGES,
    INSTALL_OPTIONS,
    NEXT_RELEASE,
    NPM_CI_CONNECTION_REFUSED,
    NPM_CI_NO_DNS,
    NPM_CI_NOT_CACHED,
    NPM_CI_OUT_OF_SYNC,
    NpmCiFails,
    NpmCiLeavesRecord,
    PANE_QUESTION_FILE,
    POSTINSTALL_MARKER,
    RELEASE_PYPROJECT,
    REPOSITORY_ROOT,
    TerminalStream,
    WORKSPACE_TABLE,
    commit_and_tag,
    commit_of,
    git_lines,
    install,
    linking_npm,
    recording_npm,
    make_repo,
    project_files,
    release_files,
    run_helm_kit,
    stand_in_uv,
    tag_front_end_release,
    tag_release,
)

MEMORY_FOLDER = "helm-memory"
FIX_LINE_MARK = "- "
DOWNLOAD_FIX_LINE = "- run the command again once npm can download the packages the release's lock names"
OFFLINE_FIX_LINE = (
    "- turn off npm's offline setting (npm_config_offline in the shell, offline=true in an .npmrc), or run the command "
    "again once npm can download the packages the release's lock names"
)
# npm's own settings, which a shell may export to reach a registry through a proxy; neither changes this offline install.
NPM_SETTINGS = {"HTTPS_PROXY": "http://proxy.invalid:3128", "npm_config_update_notifier": "false"}
OWNER_KEY = "the-owner-key"
# Names that fold to npm_config_ only outside ASCII (dotless ı, dotted İ); npm reads none of them as a setting.
NPM_SETTING_LOOKALIKES = {"npm_conf\u0131g_x": "1", "npm_conf\u0130g_x": "1", "NPM_CONF\u0130G_X": "1"}
WEB = Path("harness") / "control_plane" / "web"
PLAIN = (
    '{\n  "schema_version": 1,\n  "owner": "human:anna",\n  "product_deciders": [],\n  "memory_dir": "helm-memory",\n'
    '  "profiles": [\n'
    '    "~/.claude-test"\n  ],\n  "wiring": "settings.local.json",\n'
    '  "auto_compact": {\n    "compaction_point_tokens": 620000\n  }\n}\n'
)
CODEX = PLAIN.replace('"wiring": "settings.local.json",', '"wiring": "settings.json",\n  "codex": true,')
NON_ASCII = PLAIN.replace("~/.claude-test", "~/profil\\u00f6")
TWO_PROFILES = PLAIN.replace('"~/.claude-test"', '"~/a",\n    "~/b"')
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
  "created_settings_keys": [
    "hooks",
    "hooks/SessionStart"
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
    "/.claude/settings.local.json"
  ],
  "created_folders": [
    ".claude"
  ],
  "created_settings_file": true,
  "codex_paths": []
}
"""
OWNER_SETTINGS = {
    "permissions": {"allow": ["Bash(ls)"]},
    "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo mine"}]}]},
    # The kit enables superpowers too; the owner's own entry under that name is theirs and must survive.
    "enabledPlugins": {"other@market": True, "superpowers@anthropic-plugin-directory": False},
}
OWNER_NOTES = {"notes.md": "mine\n"}
MODULE_FILES = ["domain/INDEX.md", "dossier.md", "progress.md", "qa.md", "roadmap.json"]
SECRET_SCAN_MARKER = "# helm-kit: memory secret scan"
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
        (("--profile", "~/a", "--profile", "~/b", "--owner", "human:anna", "--scope", "local"), TWO_PROFILES),
        (("--profile", "", "--profile", "~/.claude-test", "--owner", "human:anna", "--scope", "local"), PLAIN),
    ],
    ids=["plain", "codex in the shared file", "a profile not in ASCII", "two profiles", "an empty profile beside one"],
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


def owner_settings_before(project: Path) -> None:
    settings = project / ".claude" / "settings.local.json"
    settings.parent.mkdir()
    settings.write_text(json.dumps(OWNER_SETTINGS, indent=2) + "\n")


def nothing_before(project: Path) -> None:
    pass


@pytest.mark.parametrize(
    ("prepare", "codex_options", "recorded_codex_paths"),
    [(owner_settings_before, (), []), (nothing_before, (), []), (nothing_before, ("--codex",), ["AGENTS.md"])],
    ids=["the owner's settings before", "nothing before", "--codex"],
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


@pytest.mark.front_end
def test_uninstall__when_the_release_has_a_front_end__then_harness_goes_with_its_packages(
    host_project, released_kit, install_environ
):
    tag_front_end_release(released_kit, install_environ, NEXT_RELEASE, standard="# STANDARD 2\n")
    installed = install(host_project, install_environ, released_kit, *INSTALL_OPTIONS)
    assert installed.exit_code == 0, installed.text
    assert (host_project / WEB / "node_modules").is_dir()

    uninstalled = run_helm_kit(["uninstall", "--project", str(host_project)], install_environ, released_kit)

    assert uninstalled.exit_code == 0, uninstalled.text
    assert not (host_project / "harness").exists()


@pytest.mark.skipif(os.geteuid() == 0, reason="root removes a folder whatever its mode, so nothing is unremovable")
def test_uninstall__when_a_folder_of_harness_cannot_be_removed__then_it_stops_saying_what_and_how_to_go_on(
    installed_host_project, released_kit, install_environ
):
    # One entry only, so the folder that stops the removal is the same on every file system: control_plane/ also holds the
    # compose file, which the system may try before the folder.
    locked = installed_host_project / "harness" / "control_plane" / "src"
    locked.chmod(0o555)
    try:
        outcome = run_helm_kit(["uninstall", "--project", str(installed_host_project)], install_environ, released_kit)
    finally:
        locked.chmod(0o755)
    assert (outcome.exit_code, outcome.text.splitlines()) == (
        1,
        [
            f"uninstall stopped: [Errno 13] Permission denied: '{locked}/harness_control_plane'",
            "fix that file, then run helm-kit uninstall again",
        ],
    )
    assert (installed_host_project / ".harness" / "install.json").is_file()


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


@pytest.mark.front_end
def test_install__when_the_release_has_a_front_end__then_its_locked_packages_are_installed(
    host_project, released_kit, install_environ
):
    tag_front_end_release(released_kit, install_environ, NEXT_RELEASE, standard="# STANDARD 2\n")
    shown = io.StringIO()
    outcome = run_helm_kit(
        ["install", "--project", str(host_project), *INSTALL_OPTIONS],
        install_environ,
        released_kit,
        report=Report(shown),
    )
    assert outcome.exit_code == 0, outcome.text
    assert (host_project / WEB / "node_modules" / "local-thing" / "package.json").is_file()
    assert not (host_project / WEB / "node_modules" / "local-dev-tool").exists()
    assert not (host_project / WEB / "node_modules" / "local-thing" / POSTINSTALL_MARKER).exists()
    assert not (host_project / WEB / "vendor" / "local-thing" / POSTINSTALL_MARKER).exists()
    assert "✓ front end     1 package(s) from control_plane/web/package-lock.json" in shown.getvalue().splitlines()


@pytest.mark.front_end
@pytest.mark.parametrize(
    ("name", "value", "in_shell"),
    [
        ("include", "dev", True),
        ("include", "dev", False),
        ("dev", "true", True),
        ("production", "false", False),
        ("also", "dev", True),
    ],
    ids=[
        "include=dev in the shell",
        "include=dev in the owner's npmrc",
        "the deprecated dev=true in the shell",
        "the deprecated production=false in the owner's npmrc",
        "the deprecated also=dev in the shell",
    ],
)
def test_install__when_the_owner_s_npm_settings_include_dev_packages__then_only_runtime_packages_are_installed(
    host_project, released_kit, install_environ, name, value, in_shell
):
    tag_front_end_release(released_kit, install_environ, NEXT_RELEASE, standard="# STANDARD 2\n")
    if in_shell:
        install_environ = {**install_environ, f"npm_config_{name}": value}
    else:
        (Path(install_environ["HOME"]) / ".npmrc").write_text(f"{name}={value}\n")
    outcome = install(host_project, install_environ, released_kit, *INSTALL_OPTIONS)
    assert outcome.exit_code == 0, outcome.text
    record = json.loads((host_project / WEB / INSTALLED_PACKAGES_FILE).read_text())
    installed = [path for path in record["packages"] if path.startswith("node_modules/")]
    assert installed == ["node_modules/local-thing"], record["packages"]


@pytest.mark.front_end
def test_install__when_npm_ci_fails__then_the_install_is_undone_quoting_npm(host_project, released_kit, install_environ):
    tag_front_end_release(released_kit, install_environ, NEXT_RELEASE, standard="# STANDARD 2\n")
    before = project_files(host_project)
    outcome = run_helm_kit(
        ["install", "--project", str(host_project), *INSTALL_OPTIONS],
        install_environ,
        released_kit,
        runner=NpmCiFails(install_environ),
    )
    assert outcome.exit_code == 1, outcome.text
    assert "the Control Plane's front end could not be installed: npm ci failed in" in outcome.text
    assert "npm error code ENOTFOUND" in outcome.text
    assert project_files(host_project) == before


@pytest.mark.front_end
@pytest.mark.parametrize(
    ("npm_answer", "fix_lines"),
    [
        pytest.param(NPM_CI_NO_DNS, [DOWNLOAD_FIX_LINE], id="the registry's name does not resolve"),
        pytest.param(NPM_CI_CONNECTION_REFUSED, [DOWNLOAD_FIX_LINE], id="the registry refuses the connection"),
        pytest.param(NPM_CI_NOT_CACHED, [OFFLINE_FIX_LINE], id="the shell keeps npm offline and its cache lacks a package"),
        pytest.param(NPM_CI_OUT_OF_SYNC, [], id="the lock disagrees with package.json"),
    ],
)
def test_install__when_npm_ci_fails__then_the_fix_fits_the_failure(
    host_project, released_kit, install_environ, npm_answer, fix_lines
):
    tag_front_end_release(released_kit, install_environ, NEXT_RELEASE, standard="# STANDARD 2\n")
    outcome = run_helm_kit(
        ["install", "--project", str(host_project), *INSTALL_OPTIONS],
        install_environ,
        released_kit,
        runner=NpmCiFails(install_environ, npm_answer),
    )
    assert outcome.exit_code == 1, outcome.text
    assert [line for line in outcome.text.splitlines() if line.startswith(FIX_LINE_MARK)] == fix_lines


@pytest.mark.front_end
@pytest.mark.parametrize(
    "record_bytes", [pytest.param(b"{not json", id="not JSON"), pytest.param(b"\xff\xfe{}", id="not UTF-8")]
)
def test_install__when_npm_leaves_a_record_that_is_not_json__then_the_failure_names_that_record(
    host_project, released_kit, install_environ, record_bytes
):
    tag_front_end_release(released_kit, install_environ, NEXT_RELEASE, standard="# STANDARD 2\n")
    before = project_files(host_project)
    outcome = run_helm_kit(
        ["install", "--project", str(host_project), *INSTALL_OPTIONS],
        install_environ,
        released_kit,
        runner=NpmCiLeavesRecord(install_environ, record_bytes),
    )
    assert outcome.exit_code == 1, outcome.text
    assert f"{host_project / WEB / INSTALLED_PACKAGES_FILE} is not the record" in outcome.text
    assert project_files(host_project) == before


@pytest.mark.front_end
def test_install__when_the_shell_exports_npm_settings_and_the_owner_key__then_npm_sees_only_its_settings(
    tmp_path, host_project, released_kit, install_environ
):
    """npm is a Node program the kit starts for the owner: the proxy and npm settings of the owner's shell reach it,
    and the key that unlocks the Control Plane's owner writes never does, nor a name that only looks like a setting."""
    tag_front_end_release(released_kit, install_environ, NEXT_RELEASE, standard="# STANDARD 2\n")
    record = tmp_path / "npm-environment"
    recording = recording_npm(tmp_path / "npm-bin", shutil.which("npm", path=install_environ["PATH"]), record)
    environ = {
        **install_environ,
        **NPM_SETTINGS,
        **NPM_SETTING_LOOKALIKES,
        KEY_NAME: OWNER_KEY,
        "PATH": os.pathsep.join([str(recording), install_environ["PATH"]]),
    }
    outcome = install(host_project, environ, released_kit, *INSTALL_OPTIONS)
    assert outcome.exit_code == 0, outcome.text
    seen = dict(line.split("=", 1) for line in record.read_text().splitlines() if "=" in line)
    assert {name: seen.get(name) for name in NPM_SETTINGS} == NPM_SETTINGS
    assert KEY_NAME not in seen
    assert [name for name in NPM_SETTING_LOOKALIKES if name in seen] == []


def a_harness_that_says_it_cannot_serve(project: Path, kit: Path, environ: dict[str, str]) -> str:
    tag_release(kit, environ, release_files(pane_serves=False), NEXT_RELEASE)
    return "the control plane cannot serve this project: the stand-in was told it cannot"


def a_harness_that_gives_no_answer(project: Path, kit: Path, environ: dict[str, str]) -> str:
    (project / "pane-says-nothing").write_text("")
    return (
        "the control plane cannot serve this project: harness web check gave no answer: "
        "error: the stand-in was told to say nothing"
    )


@pytest.mark.parametrize(
    "prepare",
    [a_harness_that_says_it_cannot_serve, a_harness_that_gives_no_answer],
    ids=["the harness says it cannot", "the harness gives no answer"],
)
def test_install__when_the_control_plane_cannot_serve__then_it_is_undone(
    host_project, released_kit, install_environ, prepare
):
    """The fixture's harness is a stand-in that says what the case tells it to; another test asks the real one."""
    reason = prepare(host_project, released_kit, install_environ)
    before = project_files(host_project)
    outcome = install(host_project, install_environ, released_kit, *INSTALL_OPTIONS)
    assert outcome.exit_code == 1, outcome.text
    assert "install failed: step " in outcome.text
    assert reason in outcome.text
    assert "is as it was before the install" in outcome.text
    assert project_files(host_project) == before


class SettingsFileBecomesAFolder(ToolRunner):
    """At the pane question the settings file is replaced by a folder and the stand-in harness is told the pane cannot
    serve, so the install fails at that step and its undo cannot rewrite the settings file. A folder, not a file mode,
    so the case holds when the suite runs as root."""

    def __init__(self, environ: dict[str, str], project: Path) -> None:
        super().__init__(environ)
        self.project = project

    def run(self, command, *arguments, **options):
        if [str(word) for word in command[1:3]] == ["web", "check"]:
            settings = self.project / ".claude" / "settings.local.json"
            settings.unlink()
            settings.mkdir()
            (self.project / "pane-cannot-serve").write_text("")
        return super().run(command, *arguments, **options)


def test_install__when_its_undo_cannot_put_a_part_back__then_it_names_that_part_and_never_says_as_it_was(
    host_project, released_kit, install_environ
):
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
            "install failed: step 'control plane' failed: the control plane cannot serve this project: the stand-in was "
            "told it cannot",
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
        ({}, (), "~/.claude"),
        ({"CLAUDE_CONFIG_DIR": ""}, (), "~/.claude"),
        ({}, ("--profile", ""), "~/.claude"),
    ],
    ids=[
        "CLAUDE_CONFIG_DIR names a profile",
        "CLAUDE_CONFIG_DIR is unset",
        "CLAUDE_CONFIG_DIR is set and empty",
        "an empty --profile is given",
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


@pytest.mark.parametrize("value", ["rel", "./dot", "~", "~nosuchuser/x"])
def test_install__when_claude_config_dir_names_no_profile_folder__then_refused_before_writing(
    tmp_path, host_project, released_kit, install_environ, monkeypatch, value
):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    before = project_files(host_project)
    outcome = install(
        host_project, {**install_environ, "CLAUDE_CONFIG_DIR": value}, released_kit, "--owner", "human:anna",
        "--scope", "local",
    )
    monkeypatch.undo()
    assert outcome == (2, "refused:\n- " + no_profile_folder(value))
    assert project_files(host_project) == before
    assert list(elsewhere.iterdir()) == []


def test_install__when_a_profile_is_given_and_claude_config_dir_is_relative__then_the_variable_is_not_read(
    tmp_path, host_project, released_kit, install_environ, monkeypatch
):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    outcome = install(
        host_project, {**install_environ, "CLAUDE_CONFIG_DIR": "rel"}, released_kit, "--owner", "human:anna",
        "--scope", "local", "--profile", "~/p",
    )
    monkeypatch.undo()
    assert outcome.exit_code == 0, outcome.text
    stored = json.loads((host_project / ".harness" / "project.json").read_text())
    assert stored["profiles"] == ["~/p"]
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


def test_install__when_a_typed_owner_is_not_a_short_name__then_it_is_asked_again(
    host_project, released_kit, install_environ, monkeypatch
):
    monkeypatch.setattr(sys, "stdin", TerminalStream("Human:anna\nbot:x\nanna\n"))
    asked = TerminalStream()
    monkeypatch.setattr(sys, "stdout", asked)
    outcome = install(
        host_project, install_environ, released_kit, "--scope", "local", "--memory-dir", "helm-memory",
        "--profile", "~/.claude-test", "--compaction-point-tokens", "620000",
    )
    monkeypatch.undo()
    assert outcome.exit_code == 0, outcome.text
    stored = json.loads((host_project / ".harness" / "project.json").read_text())
    assert stored["owner"] == "human:anna"
    printed = asked.getvalue()
    retry = "an owner typed here is a short name, or the full id as human:<name>, not "
    assert retry + "'Human:anna'" in printed and retry + "'bot:x'" in printed
    assert printed.count("Who owns this project? (a short name, e.g. anna): ") == 3


def test_install__when_a_typed_profile_folder_is_neither_absolute_nor_under_home__then_it_is_asked_again(
    tmp_path, host_project, released_kit, install_environ, monkeypatch
):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    monkeypatch.setattr(sys, "stdin", TerminalStream("~\nrel\n~/.claude-b\n"))
    asked = TerminalStream()
    monkeypatch.setattr(sys, "stdout", asked)
    outcome = install(
        host_project, install_environ, released_kit, "--owner", "human:anna", "--scope", "local",
        "--memory-dir", "helm-memory", "--compaction-point-tokens", "620000",
    )
    monkeypatch.undo()
    assert outcome.exit_code == 0, outcome.text
    stored = json.loads((host_project / ".harness" / "project.json").read_text())
    assert stored["profiles"] == ["~/.claude-b"]
    printed = asked.getvalue()
    assert "a profile folder typed here must be absolute or start with ~/, not '~'" in printed
    assert "a profile folder typed here must be absolute or start with ~/, not 'rel'" in printed
    assert printed.count("Claude profile folder [") == 3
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
        (
            {"kit/wiring.template.json": '{"hooks": {}, "extra": 1}\n'},
            (),
            'release v2026.01.01.2: kit/wiring.template.json must be one object with "hooks": event → list of objects, and '
            'optionally "auto_compact": an object holding "hooks": event → list of objects',
        ),
        (
            {"kit/wiring.template.json": '{"hooks": {"Stop": ["not a hook group"]}}\n'},
            (),
            'release v2026.01.01.2: kit/wiring.template.json must be one object with "hooks": event → list of objects, and '
            'optionally "auto_compact": an object holding "hooks": event → list of objects',
        ),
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
            {},
            (PANE_QUESTION_FILE,),
            "release v2026.01.01.2 has no control_plane/src/harness_control_plane/serve_check.py",
        ),
        (
            {"uv.toml": "offline = true\n"},
            (),
            "release v2026.01.01.2 carries a uv.toml, which uv reads in place of [tool.uv] in pyproject.toml, so "
            "helm-kit cannot tell which uv versions and groups the release accepts; the release must keep its uv "
            "settings in pyproject.toml",
        ),
        ({"uv.lock/kept": "x\n"}, ("uv.lock",), "release v2026.01.01.2 has no uv.lock"),
        (
            {f"{PANE_QUESTION_FILE}/kept": "x\n"},
            (PANE_QUESTION_FILE,),
            "release v2026.01.01.2 has no control_plane/src/harness_control_plane/serve_check.py",
        ),
    ],
    ids=[
        "the manifest names another plugin",
        "the manifest is not JSON",
        "the manifest names no plugin",
        "the manifest is not an object",
        "the template holds another key",
        "a hook group of the template is not an object",
        "the template is not JSON",
        "no pyproject.toml",
        "no group list",
        "no workspace table",
        "no uv.lock",
        "no pane question",
        "a uv.toml beside pyproject.toml",
        "uv.lock is a folder",
        "the pane question is a folder",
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
    ("scope", "settings_path"), [("local", ".claude/settings.local.json"), ("project", ".claude/settings.json")]
)
def test_install__when_it_succeeds__then_its_result_names_what_it_did(
    host_project, released_kit, install_environ, scope, settings_path
):
    first_commit = commit_of(released_kit, install_environ, FIRST_RELEASE)
    options = ("--profile", "~/.claude-test", "--owner", "human:anna", "--scope", scope)
    outcome = install(host_project, install_environ, released_kit, *options)
    assert outcome.exit_code == 0, outcome.text
    lines = outcome.text.splitlines()
    expected_lines = [
        f"installed v2026.01.01.1 ({first_commit}) into {host_project}",
        f"superpowers@anthropic-plugin-directory is enabled in {settings_path}, but a settings entry never fetches a "
        "plugin; run it once in the project: claude plugin install superpowers@anthropic-plugin-directory "
        f"--scope {scope}",
        f"start Helm under the profile: cd {host_project} && CLAUDE_CONFIG_DIR=~/.claude-test claude",
    ]
    assert [line for line in expected_lines if line not in lines] == []
    # What these lines said moved onto the steps' own lines: the memory, the plugin and the pane each report it.
    assert [line for line in lines if line.startswith(("start the control plane:", "memory: "))] == []


def test_install__when_project_is_not_given__then_the_current_folder_is_installed(
    host_project, released_kit, install_environ, monkeypatch
):
    monkeypatch.chdir(host_project)
    outcome = run_helm_kit(["install", *INSTALL_OPTIONS], install_environ, released_kit)
    assert outcome.exit_code == 0, outcome.text
    assert (host_project / ".harness" / "install.json").is_file()
    assert (host_project / "harness" / ".venv" / "pyvenv.cfg").is_file()


@pytest.mark.parametrize(
    "members",
    [
        pytest.param('["*"]', id="a glob that matches every folder"),
        pytest.param('["harness"]', id="harness named as a member"),
    ],
)
def test_install__when_the_host_is_a_uv_workspace_that_matches_harness__then_uv_installs_into_harness(
    members, host_project, released_kit, install_environ
):
    """Real uv decides, with nothing scripted: the host's members would take `harness/` as a member and build the
    harness into the host's own `.venv`, were the release not its own workspace root (the fixture's release declares
    one, as this repository's `pyproject.toml` does; another test holds the repository's own file to
    the same table). There are two layouts because in the first the memory folder trips uv before anything is built, and in the
    second the stray environment is what the table prevents."""
    (host_project / "pyproject.toml").write_text(
        '[project]\nname = "host"\nversion = "0.0.0"\nrequires-python = ">=3.12"\ndependencies = []\n\n'
        f"[tool.uv.workspace]\nmembers = {members}\n"
    )
    outcome = install(host_project, install_environ, released_kit, *INSTALL_OPTIONS)
    assert outcome.exit_code == 0, outcome.text
    assert (host_project / "harness" / ".venv" / "pyvenv.cfg").is_file()
    assert not (host_project / ".venv").exists()


def install_this_repository(
    tmp_path: Path, project: Path, environ: dict[str, str], record: Path | None = None
) -> tuple[CommandOutcome, Path]:
    """This repository's HEAD, taken by `git archive` from the commit so no uncommitted edit reaches it, committed and
    tagged as a release of a kit of its own, and installed into `project` with the stand-in uv and the linking npm first
    on `PATH`; returns the outcome and that kit."""
    runner = ToolRunner(environ)
    archive = tmp_path / "release.tar"
    git_output(runner, REPOSITORY_ROOT, "archive", "--format=tar", "-o", str(archive), "HEAD")
    release = tmp_path / "this-repository"
    with tarfile.open(archive) as files:
        files.extractall(release, filter="tar")
    commit_and_tag(release, environ, FIRST_RELEASE, "this repository's HEAD")
    options = ["install", "--project", str(project), *INSTALL_OPTIONS]
    uv_folder = stand_in_uv(tmp_path / "uv-bin", shutil.which("uv", path=environ["PATH"]), record)
    npm_folder = linking_npm(tmp_path / "npm-bin", shutil.which("npm", path=environ["PATH"]), FRONT_END_PACKAGES)
    with_stand_in = {**environ, "PATH": os.pathsep.join([str(uv_folder), str(npm_folder), environ["PATH"]])}
    return run_helm_kit(options, with_stand_in, release, runner=ToolRunner(with_stand_in)), release


@pytest.mark.front_end
@pytest.mark.docker
def test_install__when_the_release_is_this_repository__then_its_own_doctor_passes_and_its_hooks_are_wired(
    tmp_path, host_project, install_environ
):
    """The one install of a real release. Real: this repository's HEAD as the release, taken by `git archive` from
    the commit, so no uncommitted edit reaches it; git, the clone and the memory; the release's own `bin/harness
    doctor` and `bin/harness web check`, which install runs last, the second with its memory check; its wiring template
    and its memory seed's secret scan. Scripted: `uv sync` and `uv run` alone are answered by the stand-in uv on `PATH`:
    the first exits 0, because a real sync needs the network; the second runs the release's own pane question from the
    release's copy on the suite's interpreter. Install's exit 0 also means the real pane answered `can serve` for a
    memory with no modules. Not proved, because the stand-in never does it: what real uv does before a run (its sync,
    its writes into `.venv`, building, removing or recreating the environment, its failures offline), so which
    environment the question runs in is not exercised here. `npm ci` is answered by linking this checkout's own
    packages, because a real one downloads."""
    outcome, release = install_this_repository(tmp_path, host_project, install_environ)
    assert outcome.exit_code == 0, outcome.text
    template = json.loads((release / "kit" / "wiring.template.json").read_text())
    settings = json.loads((host_project / ".claude" / "settings.local.json").read_text())
    # The release ships the auto-compact unit and the project's switch defaults on, so its gate group joins the hooks.
    expected = {event: [*groups] for event, groups in template["hooks"].items() if groups}
    for event, groups in template["auto_compact"]["hooks"].items():
        expected.setdefault(event, []).extend(groups)
    assert settings["hooks"] == expected
    assert SECRET_SCAN_MARKER in (host_project / MEMORY_FOLDER / ".git" / "hooks" / "pre-commit").read_text()


@pytest.mark.front_end
@pytest.mark.docker
def test_install__when_the_shell_sets_uv_variables__then_the_pane_question_runs_with_them_and_never_syncs(
    tmp_path, host_project, install_environ
):
    """The sync builds the environment where the shell's uv variables say, so the question that judges it must be run
    with the same ones and must not build another: through the stand-in uv, which records the variables it received.
    `npm ci` is answered by linking this checkout's own packages, because a real one downloads."""
    record = tmp_path / "uv-runs"
    environ = {
        **install_environ,
        "UV_PROJECT_ENVIRONMENT": str(tmp_path / "environment-elsewhere"),
        "XDG_CACHE_HOME": str(tmp_path / "cache-elsewhere"),
    }
    outcome, _ = install_this_repository(tmp_path, host_project, environ, record)
    assert outcome.exit_code == 0, outcome.text
    runs = [dict(word.split("=", 1) for word in line.split()) for line in record.read_text().splitlines()]
    assert len(runs) == 1
    assert runs[0]["UV_PROJECT_ENVIRONMENT"] == str(tmp_path / "environment-elsewhere")
    assert runs[0]["XDG_CACHE_HOME"] == str(tmp_path / "cache-elsewhere")
    assert runs[0]["UV_NO_SYNC"] == "1"


def test_install__when_the_memory_exists__then_it_is_kept_as_it_was(host_project, released_kit, install_environ):
    """Its memory holds `notes.md` only, which the real control plane refuses; it passes because the fixture's
    harness is a stand-in."""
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
