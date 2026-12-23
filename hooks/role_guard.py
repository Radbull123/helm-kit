"""Least privilege for the PreToolUse memory_guard: who may run which record command and write where.

Rules (STANDARD §11; the Bash reading is best effort, as in memory_guard):
- Nobody runs `harness owner …` or `harness web unlock` (nor `harness-web unlock`): only the owner runs them, in
  their own terminal or through the control plane. `harness rectag` and `harness pane-log` pass.
- Only Helm's main thread runs `harness recategorise | escalate | answer | verdict | claim | digest`. Helm
  is the session whose full id is in the project's <state>/helm-session-id, with no agent_id (helm_common). Others
  are told to use `harness ask`. Applies to new-layout memory only (archive/.migrated), where the roles exist.
- `harness decide` runs in any main session, never in a sub-agent; what a lead may record is the CLI's to refuse.
- Nobody sets HARNESS_ROLE, CLAUDE_CODE_SESSION_ID or CLAUDECODE in a Bash command.
- Helm's role file (this project's, that of every project its settings list in guarded_projects, and that of the
  workspace these hooks belong to) is for the file tools: the wired ask rule puts their write to the owner, and this
  guard refuses the shell writes it can read. A target behind a variable, or a program that opens the file itself,
  passes both.
- Nobody writes the chat's queue, <state>/control-pane/chat/queue/, of this project or of a project it guards: the pane and its
  chat worker hand turns and replies over there, and a forged reply would reach the memory as the session's answer.
- Nobody writes inside a project's installed Helm, <project>/harness/ (the same projects): it is a release,
  changed in the helm-kit repository and brought here with helm-kit upgrade.
- A team session (HARNESS_ROLE=team:<m>, set where the session starts) and its sub-agents write only inside
  modules/<m>/, nowhere else in memory; Helm's sub-agents write only inside modules/helm/. Helm's main thread and a
  session with no role are not bound here (the CLI-owned paths stay guarded for everyone by memory_guard).
- In Helm's role (its main thread and sub-agents) or a team role, `harness ask <m> <Q-id>` may not revise another
  team's question, whatever the option order. One exception for Helm's main thread: only `--add-tag owner` with
  `--approved-by D-T-…` (and --why/--source).
- Known Bash escapes are read too: `sed` scripts with a `w` command write their file, `find -delete` and
  `find -exec rm` delete under their start folders (and in any `.harness/` folder they name), and `rg --pre` is refused.
This is a guardrail against agent mistakes, not a security boundary. Runs on Python 3.9+.

A command handed to another shell — `sh -c "…"`, `eval`, `env -S`, a heredoc or a quoted string piped into a shell —
or run in a substitution — `$(…)`, backticks, `<(…)`, `>(…)` — is unwrapped by memory_shell.nested_shell_commands,
to a bounded depth, before any rule reads it, except the rg --pre rule, which reads the top level only. This hook
stops a mistake, not an adversary: a generated or encoded command is still opaque to it.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from helm_common import is_helm_main_thread
from memory_paths import is_new_layout, relative_to_memory
from memory_shell import (
    END_OF_OPTIONS,
    nested_shell_commands,
    program_words,
    shell_segments,
)
from project_settings import (
    CONTROL_FOLDER,
    ProjectSettingsError,
    ProjectSettings,
    guarded_project_settings,
    load_project_settings,
    own_workspace_settings,
    shown_with_tilde,
)

CHAT_QUEUE_PARTS = ("control-pane", "chat", "queue")
HELM_ONLY_COMMANDS = {"recategorise", "escalate", "answer", "verdict", "claim", "digest"}
# A lead's main session records decisions too; the CLI holds what it may record (lead_decision).
MAIN_THREAD_COMMANDS = {"decide"}
HARNESS_PROGRAMS = {"harness", "harness.py"}
WEB_LAUNCHER_PROGRAMS = {"harness-web"}
OWNER_ONLY_CALLS = (("owner",), ("web", "unlock"))
WEB_LAUNCHER_OWNER_CALL = ("unlock",)
OWNER_ONLY_MESSAGE = "harness {call}: Only the project's owner runs this, in their own terminal or through the control plane."
ROLE_VARIABLE = "HARNESS_ROLE"
SESSION_VARIABLES = rf"({ROLE_VARIABLE}|CLAUDE_CODE_SESSION_ID|CLAUDECODE)"
ROLE_SETTING = re.compile(rf"(?:^|[^A-Za-z0-9_]){SESSION_VARIABLES}=|\b(?:export|declare|typeset|unset)\b[^;&|\n]*\b{SESSION_VARIABLES}\b")
TEAM_ROLE = re.compile(r"team:([a-z0-9][a-z0-9-]*)")
HELM_MODULE = "helm"
MODULES_FOLDER = "modules"
INSTALLED_FOLDER = "harness"
QUESTION_ID = re.compile(r"Q-([a-z0-9]+(?:-[a-z0-9]+)*)-[0-9]{4}")
OWNER_TAG = "owner"
APPROVAL_ID = re.compile(r"D-T-[0-9]{4,}")
OWNER_BACKFILL_OPTIONS = {"--add-tag", "--approved-by", "--why", "--source"}
SED_PROGRAMS = {"sed", "gsed"}
FIND_PROGRAMS = {"find", "gfind"}
FIND_DELETE_ACTION = "-delete"
FIND_EXEC_ACTIONS = {"-exec", "-execdir", "-ok", "-okdir"}
FIND_REMOVERS = {"rm", "unlink", "rmdir"}
FIND_START_OPTIONS = {"-H", "-L", "-P", "-E", "-X", "-d", "-s", "-x"}
FIND_START_OPTIONS_WITH_VALUE = {"-f"}
SED_WRITE_COMMAND = re.compile(r"(?:^|[;{}\n]|[0-9$/,!]\s*)\s*w\s+(\S+)")
SED_SCRIPT_OPTIONS = {"-e", "--expression"}
RG_PRE = re.compile(r"^--pre(=|$)")
EXTRA_OPERAND_WRITERS = {"chmod", "chown", "chgrp", "chflags", "touch", "mkdir", "rmdir", "unlink"}
SYMBOLIC_MODE = r"[ugoa]*(?:[-+=][rwxXstugo]*)+"
SETTING_SHAPES = {
    "chmod": re.compile(rf"[0-7]{{1,4}}|{SYMBOLIC_MODE}(?:,{SYMBOLIC_MODE})*|[+=]a#?"),
    "chown": re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*(?::[A-Za-z0-9_.-]*)?|:[A-Za-z0-9_.-]+"),
    "chgrp": re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*"),
    "chflags": re.compile(
        r"[0-7]+|(?:(?:no)?(?:arch|archived|dump|opaque|sappnd|sappend|schg|schange|simmutable|uappnd|uappend|uchg"
        r"|uchange|uimmutable|hidden|restricted|sunlnk|uunlnk|offline|sparse|compressed|tracked|dataless),?)+"
    ),
}
CHMOD_PROGRAM = "chmod"
CHMOD_DASH_MODE = re.compile(rf"-[rwxXstugo]+(?:[-+=][rwxXstugo]*)*(?:,{SYMBOLIC_MODE})*")
CHMOD_NO_MODE_OPTIONS = set("ECNiI")
VALUE_OPTION_LETTERS = {"touch": set("tdrA"), "mkdir": set("m")}
ASK_FLAGS = ("--reword", "--reopen")
ASK_FLAG_PREFIX_LENGTH = len("--rew")


def guarded_scopes(home: Path, environ: dict[str, str]) -> list[ProjectSettings]:
    """This project, the projects it lists in guarded_projects and the hooks' own workspace, each once.

    Settings that cannot be read add nothing here; memory_guard refuses every write on them.
    """
    scopes: list[ProjectSettings] = []
    try:
        settings = load_project_settings(environ, home)
        scopes += [settings, *guarded_project_settings(settings, home)]
    except ProjectSettingsError:
        pass
    try:
        scopes.append(own_workspace_settings(home))
    except ProjectSettingsError:
        pass
    unique_scopes: dict[Path, ProjectSettings] = {}
    for scope in scopes:
        unique_scopes.setdefault(scope.root, scope)
    return list(unique_scopes.values())


def role_files(scopes: list[ProjectSettings]) -> list[Path]:
    """The project's own role file and those of the projects it guards."""
    return [scope.helm_session_file for scope in scopes]


def chat_queues(scopes: list[ProjectSettings]) -> list[Path]:
    """Each guarded project's chat queue, <state>/control-pane/chat/queue/:
    where the pane and its chat worker hand a turn and its reply over."""
    return [scope.state_dir.joinpath(*CHAT_QUEUE_PARTS) for scope in scopes]


def installed_releases(scopes: list[ProjectSettings]) -> list[Path]:
    """Each guarded project's installed Helm, <project>/harness/: the release clone that project's hooks run from."""
    return [scope.root / INSTALLED_FOLDER for scope in scopes]


def in_control_folder(target: Path) -> bool:
    """Any project's .harness/ folder, wherever it is: settings, approvals state and Helm's role file live there."""
    resolved = Path(os.path.realpath(target))
    return any(part.casefold() == CONTROL_FOLDER for part in (*target.parts, *resolved.parts))


def harness_calls(command: str) -> list[list[str]]:
    """The argument words (sub-command first) of every harness CLI call the command makes.

    A call handed to another shell counts: a rule that read only the top-level segments would let
    `sh -c "harness decide …"` past while denying the same words typed directly.
    """
    calls = []
    for nested in nested_shell_commands(command):
        for segment in shell_segments(nested):
            words = program_words(segment.words)
            if words and os.path.basename(words[0]) in HARNESS_PROGRAMS:
                arguments = [word for word in words[1:]]
                while arguments and arguments[0].startswith("-"):
                    arguments.pop(0)
                calls.append(arguments)
    return calls


def owner_only_call(command: str) -> str | None:
    """`owner` or `web unlock` after a harness program, or `unlock` after the harness-web launcher."""
    for arguments in harness_calls(command):
        for call in OWNER_ONLY_CALLS:
            if tuple(arguments[: len(call)]) == call:
                return " ".join(call)
    for nested in nested_shell_commands(command):
        for segment in shell_segments(nested):
            words = program_words(segment.words)
            if words and os.path.basename(words[0]) in WEB_LAUNCHER_PROGRAMS:
                arguments = [word for word in words[1:] if not word.startswith("-")]
                if tuple(arguments[: len(WEB_LAUNCHER_OWNER_CALL)]) == WEB_LAUNCHER_OWNER_CALL:
                    return "web unlock"
    return None


def option_values(arguments: list[str]) -> list[tuple[str, str | None]]:
    pairs: list[tuple[str, str | None]] = []
    index = 0
    while index < len(arguments):
        word = arguments[index]
        if word.startswith("--") and "=" in word:
            name, _, value = word.partition("=")
            pairs.append((name, value))
        elif word.startswith("-"):
            has_value = index + 1 < len(arguments) and not arguments[index + 1].startswith("-")
            pairs.append((word, arguments[index + 1] if has_value else None))
            index += has_value
        index += 1
    return pairs


def own_module(payload: dict, environ: dict[str, str]) -> str | None:
    """The module a session may write in: its team's, or helm for Helm's sub-agents; None when not bound."""
    team = TEAM_ROLE.fullmatch(environ.get(ROLE_VARIABLE) or "")
    if team:
        return team.group(1)
    if payload.get("agent_id") and is_helm_main_thread({**payload, "agent_id": None}):
        return HELM_MODULE
    return None


def is_ask_flag(word: str) -> bool:
    """--reword and --reopen take no value; argparse also accepts an unambiguous prefix such as --rew."""
    return len(word) >= ASK_FLAG_PREFIX_LENGTH and any(flag.startswith(word) for flag in ASK_FLAGS)


def ask_positionals(arguments: list[str]) -> list[str]:
    """The positional words of `ask`, read as argparse reads them: every option but --reword/--reopen takes a value."""
    positionals: list[str] = []
    index = 0
    while index < len(arguments):
        word = arguments[index]
        if word == END_OF_OPTIONS:
            positionals.extend(arguments[index + 1 :])
            break
        if not word.startswith("-"):
            positionals.append(word)
        elif "=" not in word and not is_ask_flag(word):
            index += 1
        index += 1
    return positionals


def rewording_refusal(arguments: list[str], payload: dict, environ: dict[str, str]) -> str | None:
    if not arguments or arguments[0] != "ask":
        return None
    helm_main_thread = is_helm_main_thread(payload)
    actor = HELM_MODULE if helm_main_thread else own_module(payload, environ)
    if actor is None:
        return None
    questions = [QUESTION_ID.fullmatch(word) for word in ask_positionals(arguments[1:])]
    other_teams = [question.group(0) for question in questions if question and question.group(1) != actor]
    if not other_teams:
        return None
    options = option_values(arguments[1:])
    names = {name for name, _ in options}
    owner_backfill = (
        helm_main_thread
        and names <= OWNER_BACKFILL_OPTIONS
        and ("--add-tag", OWNER_TAG) in options
        and any(name == "--approved-by" and value and APPROVAL_ID.fullmatch(value) for name, value in options)
    )
    if owner_backfill:
        return None
    return (
        f"{other_teams[0]} is another team's question; nobody revises it but its own team (STANDARD §11, §3). "
        "Ask its lead through an outbox note, or escalate with your own recommendation. The one exception is "
        "`--add-tag owner --approved-by <backfill D-T>` from Helm's main thread."
    )


def bash_refusals(command: str, payload: dict, environ: dict[str, str], new_layout: bool) -> str | None:
    setting = ROLE_SETTING.search(command)
    if setting:
        return f"a Bash command may not set {setting.group(1) or setting.group(2)}; who a session is, is fixed where it starts."
    for segment in shell_segments(command):
        words = program_words(segment.words)
        if words and os.path.basename(words[0]) in {"rg", "ripgrep"} and any(RG_PRE.match(word) for word in words[1:]):
            return "rg --pre runs a program on every file it reads; it is refused (a known write escape)."
    owner_call = owner_only_call(command)
    if owner_call:
        return OWNER_ONLY_MESSAGE.format(call=owner_call)
    if not new_layout:
        return None
    for arguments in harness_calls(command):
        if arguments and arguments[0] in HELM_ONLY_COMMANDS and not is_helm_main_thread(payload):
            return (
                f"only Helm's main thread runs harness {arguments[0]} (STANDARD §11). Put the question to Helm "
                "with harness ask <module> --question … instead."
            )
        if arguments and arguments[0] in MAIN_THREAD_COMMANDS and payload.get("agent_id"):
            return (
                f"only a lead's or Helm's main session runs harness {arguments[0]} (STANDARD §11). Report the decision "
                "to your lead, with what it rests on; the lead records it."
            )
        reworded = rewording_refusal(arguments, payload, environ)
        if reworded:
            return reworded
    return None


def sed_write_targets(words: list[str]) -> list[str]:
    """Files a sed script writes with its `w` command; the script is the first operand or each -e value."""
    scripts: list[str] = []
    index = 1
    while index < len(words):
        word = words[index]
        if word in SED_SCRIPT_OPTIONS and index + 1 < len(words):
            scripts.append(words[index + 1])
            index += 2
            continue
        if word.startswith("-"):
            index += 1
            continue
        if not scripts:
            scripts.append(word)
        break
    return [match.group(1) for script in scripts for match in SED_WRITE_COMMAND.finditer(script)]


def find_delete_targets(words: list[str]) -> list[str]:
    """The start folders of a find that deletes, plus a `.harness/` inside each when its expression names one."""
    index = 1
    while index < len(words) and words[index] in FIND_START_OPTIONS | FIND_START_OPTIONS_WITH_VALUE:
        index += 2 if words[index] in FIND_START_OPTIONS_WITH_VALUE else 1
    starts: list[str] = []
    while index < len(words) and not words[index].startswith(("-", "(", "!")):
        starts.append(words[index])
        index += 1
    expression = words[index:]
    executed = [expression[position + 1] for position, word in enumerate(expression[:-1]) if word in FIND_EXEC_ACTIONS]
    deletes = FIND_DELETE_ACTION in expression or any(os.path.basename(program) in FIND_REMOVERS for program in executed)
    if not deletes:
        return []
    starts = starts or ["."]
    names_control_folder = any(CONTROL_FOLDER in word.casefold() for word in expression)
    return starts + ([os.path.join(start, CONTROL_FOLDER) for start in starts] if names_control_folder else [])


def segment_extra_targets(segment_words: list[str]) -> list[str]:
    """Raw write targets of one segment that memory_guard does not read: sed `w`, find deletes, mode, owner and touch."""
    words = program_words(segment_words)
    if not words:
        return []
    program = os.path.basename(words[0])
    if program in SED_PROGRAMS:
        return sed_write_targets(words)
    if program in FIND_PROGRAMS:
        return find_delete_targets(words)
    if program in EXTRA_OPERAND_WRITERS:
        return writer_files(program, words)
    return []


def option_letters_take_value(program: str, word: str) -> bool:
    """A short-option cluster (`-mt`, `-pm`) whose last letter takes the next word as its value."""
    letters = VALUE_OPTION_LETTERS.get(program, set())
    for position, letter in enumerate(word[1:], start=1):
        if letter in letters:
            return position == len(word) - 1
    return False


def writer_files(program: str, words: list[str]) -> list[str]:
    """The files a mode, owner, flags or stamp writer changes. The mode, owner or flags operand is dropped only
    when it has that shape; chmod's -E/-C/-N/-i/-I and a mode written as an option leave every operand a file."""
    files: list[str] = []
    setting_given = False
    index = 1
    while index < len(words):
        word = words[index]
        if word == END_OF_OPTIONS:
            files.extend(words[index + 1 :])
            break
        if not word.startswith("-") or word == "-":
            files.append(word)
        elif program == CHMOD_PROGRAM and (CHMOD_DASH_MODE.fullmatch(word) or CHMOD_NO_MODE_OPTIONS & set(word[1:])):
            setting_given = True
        elif option_letters_take_value(program, word):
            index += 1
        index += 1
    setting_shape = SETTING_SHAPES.get(program)
    if setting_shape and not setting_given and files and setting_shape.fullmatch(files[0]):
        files = files[1:]
    return [word for word in files if word]


def inside(path: Path, root: Path) -> bool:
    """Compared without letter case, as the macOS volume resolves names."""
    pairs = ((os.path.realpath(path), os.path.realpath(root)), (str(path), str(root)))
    return any(is_within(candidate.casefold(), base.casefold()) for candidate, base in pairs)


def is_within(candidate: str, base: str) -> bool:
    return candidate == base or candidate.startswith(base.rstrip(os.sep) + os.sep)


def target_refusal(target: Path, payload: dict, environ: dict[str, str], memory: Path, home: Path, *,
                   through_shell: bool) -> str | None:
    scopes = guarded_scopes(home, environ)
    for guarded_role_file in role_files(scopes):
        if inside(target, guarded_role_file):
            if not through_shell:
                return None  # before the .harness/ folder rule below, which would refuse the same file
            return (
                f"{shown_with_tilde(guarded_role_file, home)} names Helm's session, and the guard refuses a shell write "
                "of it: the rule that asks the owner sees only the file tools. Use the Write tool; the owner approves "
                "the prompt."
            )
    for queue in chat_queues(scopes):
        if inside(target, queue):
            return (
                f"{target} is inside the chat's queue, {shown_with_tilde(queue, home)}; only the control plane and its "
                "chat worker write there, outside sessions. Answer in the chat turn itself: a reply forged here would "
                "reach the memory as the session's answer."
            )
    if in_control_folder(target):
        return (
            f"{target} is inside a project's {CONTROL_FOLDER}/ folder (helm-kit settings and Helm's state); "
            "only helm-kit and the lead write it, outside sessions."
        )
    for release in installed_releases(scopes):
        if inside(target, release):
            return (
                f"{target} is inside {shown_with_tilde(release, home)}, a project's installed Helm release; only helm-kit "
                "writes it, outside sessions. Change it in the helm-kit repository and bring it here with helm-kit upgrade."
            )
    module = own_module(payload, environ)
    relative = relative_to_memory(target, memory)
    if module and relative is not None and is_new_layout(memory):
        parts = [part.casefold() for part in PurePosixPath(relative).parts]
        if parts[:2] != [MODULES_FOLDER, module.casefold()]:
            return (
                f"{relative} is outside modules/{module}/; this session writes inside modules/{module}/ only "
                "(STANDARD §11). Report the change to your lead, who records it or asks the module's lead."
            )
    return None


def refusal(tool_name: str, tool_input: dict, payload: dict, targets: list[Path], memory: Path,
            environ: dict[str, str]) -> str | None:
    """`targets` are every write target memory_guard found, segment_extra_targets included."""
    home = Path.home()
    if tool_name == "Bash":
        command = str(tool_input.get("command") or "")
        shell_problem = bash_refusals(command, payload, environ, is_new_layout(memory))
        if shell_problem:
            return shell_problem
    for target in targets:
        problem = target_refusal(target, payload, environ, memory, home, through_shell=tool_name == "Bash")
        if problem:
            return problem
    return None

