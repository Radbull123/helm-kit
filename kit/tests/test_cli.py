"""The command line as the owner meets it: what is refused before anything runs, in which order, and what help says.

Every expected sentence is written out by hand, so that moving the parser onto another library cannot change one
unseen. The terminal is the process's own, not the kit's, so the tests that need a terminal, or need there to be none,
set `sys.stdin` and `sys.stdout` through `monkeypatch`.
"""

from __future__ import annotations

import io
import re
import sys
from pathlib import Path

import pytest

from helm_kit.cli import main
from helm_kit.runner import ToolRunner
from kit.tests.helm_kit_runs import INSTALL_OPTIONS, TerminalStream, git_lines, project_files, run_helm_kit

SESSION = "helm-kit does not run inside a Claude Code session; its owner runs it in their own terminal"
OWNER = "helm-kit install needs --owner human:<name>: the person who owns the project's decisions"
NO_SCOPE = (
    "helm-kit install needs --scope local|project: which settings file registers the Helm plugin. --scope local "
    "writes .claude/settings.local.json, this machine only; git does not track the file. --scope project writes "
    ".claude/settings.json, committed with the project, so everyone who clones it gets Helm. install asks when it "
    "has a terminal, and this run has none, so it stopped before writing anything"
)
NO_PROJECT = "helm-kit {command} needs --project <path>; the project is never taken from the current folder"
NOT_A_CLONE = (
    "helm-kit runs from {kit_root}, which is not the top of a helm-kit clone, so it has no releases to read; run "
    "./helm-kit inside a clone, or install the command from one with: uv tool install --editable <clone>"
)
NO_RECORD = "{root} has no install record (.harness/install.json); helm-kit install creates one"
ONE_ANSWER = "1\n"
UNKNOWN_HOME = (
    "~helm-kit-no-such-user/shop starts with ~ and a user name this machine does not know, so it names no folder; "
    "write the path in full, or start it with ~/ for your own home folder"
)
OPTION_NAME = re.compile(r"(?<![\w-])--[a-z][a-z-]*")
INSTALL_OPTION_NAMES = (
    "--help --project --profile --memory-dir --owner --module --codex --scope --compaction-point-tokens --to --expect"
)
RELEASE_CHOICE_SENTENCES = {
    "--to": "release tag; the newest when not given (default: not given)",
    "--expect": "refuse unless the release's commit is this hash (default: not given)",
}
PROJECT_SENTENCE = "project root; never guessed (required)"


def a_stdin(terminal_answer: str | None) -> io.StringIO:
    """Standard input as the test needs it: a terminal that answers `terminal_answer`, or no terminal at all."""
    return io.StringIO("") if terminal_answer is None else TerminalStream(terminal_answer)


def set_streams(monkeypatch, terminal_answer: str | None, output: type[io.StringIO] = TerminalStream) -> io.StringIO:
    """stdin as `a_stdin` makes it and stdout as `output`; returns stdout, where a question would be printed."""
    monkeypatch.setattr(sys, "stdin", a_stdin(terminal_answer))
    written = output()
    monkeypatch.setattr(sys, "stdout", written)
    return written


def an_empty_folder(parent: Path, name: str) -> Path:
    folder = parent / name
    folder.mkdir()
    return folder


@pytest.mark.parametrize(
    ("command", "options", "in_a_clone", "terminal_answer"),
    [
        (["install"], INSTALL_OPTIONS, True, None),
        (["install"], (), True, None),
        (["install"], ("--profile", "~/p", "--owner", "human:anna"), True, ONE_ANSWER),
        (["status"], (), False, None),
    ],
    ids=["every option", "no option", "no scope, on a terminal", "outside a clone"],
)
def test_command__when_run_inside_a_claude_code_session__then_refused_and_nothing_written(
    tmp_path, git_environ, committed_repo, monkeypatch, command, options, in_a_clone, terminal_answer
):
    project = an_empty_folder(tmp_path, "project")
    kit_root = committed_repo if in_a_clone else an_empty_folder(tmp_path, "not-a-clone")
    asked = set_streams(monkeypatch, terminal_answer)
    outcome = run_helm_kit(
        [*command, "--project", str(project), *options], {**git_environ, "CLAUDECODE": "1"}, kit_root
    )
    monkeypatch.undo()
    assert outcome == (2, "refused:\n- " + SESSION)
    assert asked.getvalue() == ""
    assert project_files(project) == {}


@pytest.mark.parametrize(
    ("options", "terminal_answer", "output", "expected"),
    [
        ([], None, io.StringIO, f"refused:\n- {OWNER}\n- {NO_SCOPE}"),
        (["--scope", "local"], None, io.StringIO, f"refused:\n- {OWNER}"),
        (["--owner", "human:anna"], None, io.StringIO, f"refused:\n- {NO_SCOPE}"),
        (["--owner", "", "--scope", "local"], None, io.StringIO, f"refused:\n- {OWNER}"),
        ([], ONE_ANSWER, io.StringIO, f"refused:\n- {OWNER}\n- {NO_SCOPE}"),
        ([], None, TerminalStream, f"refused:\n- {OWNER}\n- {NO_SCOPE}"),
    ],
    ids=[
        "nothing given",
        "scope given",
        "owner given",
        "an empty owner",
        "a terminal to read from, and output that is piped",
        "input that is piped, and a terminal to write to",
    ],
)
def test_install__when_inputs_without_a_default_are_missing_and_nothing_can_ask__then_all_are_refused_at_once(
    tmp_path, git_environ, committed_repo, monkeypatch, options, terminal_answer, output, expected
):
    project = an_empty_folder(tmp_path, "project")
    asked = set_streams(monkeypatch, terminal_answer, output)
    outcome = run_helm_kit(["install", "--project", str(project), *options], git_environ, committed_repo)
    monkeypatch.undo()
    assert outcome == (2, expected)
    assert asked.getvalue() == ""
    assert project_files(project) == {}


@pytest.mark.parametrize("closed", ["stdin", "stdout"])
@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (["status"], "refused:\n- " + NO_PROJECT.format(command="status")),
        (["install", "--project", "{project}", "--profile", "~/p", "--owner", "human:anna"], "refused:\n- " + NO_SCOPE),
    ],
    ids=["a project command missing its project", "install missing its scope"],
)
def test_command__when_a_standard_stream_is_closed__then_refused_as_without_a_terminal(
    tmp_path, git_environ, committed_repo, monkeypatch, argv, expected, closed
):
    project = an_empty_folder(tmp_path, "project")
    for stream in ("stdin", "stdout"):
        # The other end is a terminal, so only the closed one can be why nothing is asked.
        monkeypatch.setattr(sys, stream, None if stream == closed else TerminalStream(""))
    outcome = run_helm_kit([word.replace("{project}", str(project)) for word in argv], git_environ, committed_repo)
    monkeypatch.undo()
    assert outcome == (2, expected)
    assert project_files(project) == {}


@pytest.mark.parametrize(
    ("command", "options"),
    [
        ("upgrade", []),
        ("rollback", []),
        ("uninstall", []),
        ("status", []),
        ("status", ["--project", ""]),
    ],
    ids=["upgrade", "rollback", "uninstall", "status", "status with an empty project"],
)
def test_project_command__when_project_is_missing__then_refused_naming_the_command(
    git_environ, committed_repo, command, options
):
    outcome = run_helm_kit([command, *options], git_environ, committed_repo)
    assert outcome == (2, "refused:\n- " + NO_PROJECT.format(command=command))


@pytest.mark.parametrize(
    ("variable", "value", "options", "expected"),
    [
        ("INSTALL", '{"scope": "project"}', ["--owner", "human:anna"], "refused:\n- " + NO_SCOPE),
        ("install", '{"scope": "project"}', ["--owner", "human:anna"], "refused:\n- " + NO_SCOPE),
        ("SCOPE", "project", ["--owner", "human:anna"], "refused:\n- " + NO_SCOPE),
        ("OWNER", "human:anna", ["--scope", "local"], "refused:\n- " + OWNER),
    ],
    ids=["INSTALL as JSON", "install as JSON", "SCOPE", "OWNER"],
)
def test_install__when_an_environment_variable_is_named_like_an_option__then_it_sets_nothing(
    tmp_path, git_environ, committed_repo, monkeypatch, variable, value, options, expected
):
    project = an_empty_folder(tmp_path, "project")
    monkeypatch.setenv(variable, value)
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    outcome = run_helm_kit(
        ["install", "--project", str(project), "--profile", "~/p", *options], git_environ, committed_repo
    )
    assert outcome == (2, expected)
    assert project_files(project) == {}


@pytest.mark.parametrize(
    ("argv", "stderr_holds"),
    [
        (["install", "--bogus", "1"], "unrecognized arguments: --bogus 1"),
        (["install", "--project"], "argument --project: expected one argument"),
        ([], "the following arguments are required: command"),
        (["nosuch"], "invalid choice: 'nosuch'"),
        (["install", "--profile", "[abc"], "Missing end delimiter"),
        (["install", "--proj", "x"], "unrecognized arguments: --proj x"),
    ],
    ids=[
        "an unknown option",
        "an option without its value",
        "no command",
        "an unknown command",
        "a list that cannot be read",
        "an abbreviated option",
    ],
)
def test_command_line__when_it_cannot_be_read__then_stops_on_stderr_before_running(
    git_environ, committed_repo, capsys, argv, stderr_holds
):
    lines: list[str] = []
    with pytest.raises(SystemExit) as stopped:
        main(argv, environ=git_environ, runner=ToolRunner(git_environ), kit_root=committed_repo, out=lines.append)
    printed = capsys.readouterr()
    assert stopped.value.code == 2
    assert lines == []
    assert printed.out == ""
    assert stderr_holds in printed.err


def test_install__when_scope_is_not_a_scope__then_refused_naming_scope_and_its_values(
    tmp_path, git_environ, committed_repo
):
    project = an_empty_folder(tmp_path, "project")
    options = ["--profile", "~/p", "--owner", "human:anna", "--scope", "x"]
    outcome = run_helm_kit(["install", "--project", str(project), *options], git_environ, committed_repo)
    assert outcome == (2, "refused:\n- --scope must be one of local, project, not 'x'")
    assert project_files(project) == {}


@pytest.mark.parametrize(
    ("options", "value", "terminal_answer", "expected"),
    [
        ([], "rel", None, "refused:\n- {OWNER}\n- {ENV}\n- {NO_SCOPE}"),
        (["--owner", "human:anna", "--scope", "local"], "~", ONE_ANSWER, "refused:\n- {ENV}"),
    ],
    ids=["with the other inputs no one can ask for", "on a terminal, before the first question"],
)
def test_install__when_claude_config_dir_names_no_profile_folder__then_it_is_refused_with_the_other_missing_inputs(
    tmp_path, git_environ, committed_repo, monkeypatch, options, value, terminal_answer, expected
):
    project = an_empty_folder(tmp_path, "project")
    elsewhere = an_empty_folder(tmp_path, "elsewhere")
    monkeypatch.chdir(elsewhere)
    asked = set_streams(monkeypatch, terminal_answer)
    environ = {**git_environ, "CLAUDE_CONFIG_DIR": value}
    outcome = run_helm_kit(["install", "--project", str(project), *options], environ, committed_repo)
    monkeypatch.undo()
    env_sentence = (
        f"CLAUDE_CONFIG_DIR is {value!r}, which is neither an absolute path nor one starting with ~/, so it names no "
        "profile folder; set it to the folder's full path, or pass --profile <dir>"
    )
    text = expected.replace("{OWNER}", OWNER).replace("{ENV}", env_sentence).replace("{NO_SCOPE}", NO_SCOPE)
    assert outcome == (2, text)
    assert asked.getvalue() == ""
    assert project_files(project) == {} and list(elsewhere.iterdir()) == []


@pytest.mark.parametrize(
    "argv",
    [
        ["install", "--project", "~helm-kit-no-such-user/shop", "--owner", "human:anna", "--scope", "local"],
        ["status", "--project", "~helm-kit-no-such-user/shop"],
    ],
    ids=["install", "a project command"],
)
def test_command__when_the_project_names_an_unknown_user_s_home__then_refused_naming_it(
    git_environ, committed_repo, monkeypatch, argv
):
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    outcome = run_helm_kit(argv, git_environ, committed_repo)
    assert outcome == (2, "refused:\n- " + UNKNOWN_HOME)


@pytest.mark.parametrize(
    ("command", "option_names", "sentences", "option_sentences"),
    [
        (
            [],
            "--help",
            (
                "Release the harness and install it into projects.",
                "release tag the current commit as the next release",
                "install clone the newest release into a project and wire it",
                "upgrade move a project to the newest release",
                "rollback return a project to the release before its last upgrade",
                "uninstall remove the kit from a project; the memory stays",
                "status show a project's release, edited files and profile",
            ),
            {},
        ),
        (
            ["install"],
            INSTALL_OPTION_NAMES,
            (),
            {
                "--project": "project root; the current folder when not given (default: not given)",
                "--profile": (
                    "Claude profile folder of this project; asked on a terminal, else $CLAUDE_CONFIG_DIR, else ~/.claude "
                    "(default: not given)"
                ),
                "--memory-dir": "memory folder name inside the project; asked on a terminal (default: helm-memory)",
                "--owner": "the person who owns the project's decisions, as human:<name>; asked on a terminal (required)",
                "--module": "seed an empty module, like billing=BIL",
                "--codex": "also write the Codex adapter (AGENTS.md, .agents/)",
                "--scope": "which settings file registers the Helm plugin; asked on a terminal, otherwise (required)",
                "--compaction-point-tokens": (
                    "tokens at which a session compacts itself, above the 600,000 where the handoff is asked for and "
                    "below the 660,000 ceiling; asked on a terminal (default: 620000)"
                ),
                **RELEASE_CHOICE_SENTENCES,
            },
        ),
        (
            ["upgrade"],
            "--help --to --expect --project",
            (),
            {**RELEASE_CHOICE_SENTENCES, "--project": PROJECT_SENTENCE},
        ),
        (["rollback"], "--help --project", (), {"--project": PROJECT_SENTENCE}),
        (["uninstall"], "--help --project", (), {"--project": PROJECT_SENTENCE}),
        (["status"], "--help --project", (), {"--project": PROJECT_SENTENCE}),
        (["release"], "--help", (), {}),
    ],
    ids=["root", "install", "upgrade", "rollback", "uninstall", "status", "release"],
)
def test_help__when_asked_inside_a_session__then_it_lists_todays_options_and_sentences(
    git_environ, committed_repo, monkeypatch, capsys, command, option_names, sentences, option_sentences
):
    monkeypatch.setenv("COLUMNS", "500")
    with pytest.raises(SystemExit) as stopped:
        main(
            [*command, "--help"],
            environ={**git_environ, "CLAUDECODE": "1"},
            runner=ToolRunner(git_environ),
            kit_root=committed_repo,
            out=lambda line: None,
        )
    printed = capsys.readouterr().out
    assert stopped.value.code == 0
    assert set(OPTION_NAME.findall(printed)) == set(option_names.split())
    normalised = " ".join(printed.split())
    assert [sentence for sentence in sentences if sentence not in normalised] == []
    # An option's sentence follows the option and at most its metavar, so two options cannot trade sentences.
    beside = {
        option: re.compile(rf"{re.escape(option)}(?: \S+)? {re.escape(sentence)}")
        for option, sentence in option_sentences.items()
    }
    assert [option for option, pattern in beside.items() if not pattern.search(normalised)] == []


@pytest.mark.parametrize(
    "arguments",
    [
        ["release"],
        ["install", "--project", "{project}", *INSTALL_OPTIONS],
        ["upgrade", "--project", "{project}"],
        ["rollback", "--project", "{project}"],
        ["status", "--project", "{project}"],
    ],
    ids=["release", "install", "upgrade", "rollback", "status"],
)
def test_command__when_not_run_from_a_clone__then_refused_naming_the_editable_install(
    tmp_path, git_environ, arguments
):
    kit_root = an_empty_folder(tmp_path, "not-a-clone")
    project = an_empty_folder(tmp_path, "project")
    argv = [word.replace("{project}", str(project)) for word in arguments]
    outcome = run_helm_kit(argv, git_environ, kit_root)
    assert outcome == (2, "refused:\n- " + NOT_A_CLONE.format(kit_root=kit_root))
    assert project_files(project) == {}


def test_release__when_the_home_folder_cannot_be_resolved__then_it_still_tags(tmp_path, git_environ, committed_repo):
    """Release reads no home folder, so a HOME that loops through links must not stop it."""
    first, second = tmp_path / "first", tmp_path / "second"
    first.symlink_to(second)
    second.symlink_to(first)
    environ = {**git_environ, "HOME": str(first)}
    outcome = run_helm_kit(["release"], environ, committed_repo)
    assert outcome.exit_code == 0, outcome.text
    assert outcome.text.startswith("released v")
    assert len(git_lines(committed_repo, environ, "tag")) == 1


def test_command__when_run_from_a_clone__then_it_goes_on_to_the_project(tmp_path, git_environ, committed_repo):
    outcome = run_helm_kit(["status", "--project", str(tmp_path / "project")], git_environ, committed_repo)
    root = (tmp_path / "project").resolve()
    assert outcome == (2, "refused:\n- " + NO_RECORD.format(root=root))


def test_uninstall__when_not_run_from_a_clone__then_it_goes_on_to_the_project(tmp_path, git_environ):
    kit_root = an_empty_folder(tmp_path, "not-a-clone")
    outcome = run_helm_kit(["uninstall", "--project", str(tmp_path / "project")], git_environ, kit_root)
    root = (tmp_path / "project").resolve()
    assert outcome == (2, "refused:\n- " + NO_RECORD.format(root=root))
