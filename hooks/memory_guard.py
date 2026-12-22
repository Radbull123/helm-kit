#!/usr/bin/env python3
"""PreToolUse guard: refuse direct writes to CLI-owned memory paths and roadmap fields (STANDARD section 3).

Write, Edit, MultiEdit and NotebookEdit are checked exactly. Bash is best effort: output redirects,
tee, sponge, sed/perl -i, cp, mv, install, rsync, ln, rm, truncate and dd of=; heredoc bodies are
skipped as data. The harness CLI writes its records from its own Python process, so no hook sees
those writes. A Bash call that runs the CLI names none of those write forms, so it passes; a shell
redirect on it is still checked.
Known gaps: interpreter writes such as python3 -c "open(...).write(...)", shell variables other than
$HOME, git checkout/restore, and cp -t.
role_guard.py adds Helm-only record commands, module boundaries per role, the refusal to write the
installed release (harness/), the no-rewording rule, and the sed `w` and `rg --pre` escapes. If
role_guard (or a file it imports) cannot load, this guard still runs its own checks, refuses the
Helm-only commands to everyone, and says ROLE GUARD MISSING on every call.

A command handed to another shell — `sh -c "…"`, `eval`, `env -S`, a heredoc or a quoted string piped into a shell —
or run in a substitution — `$(…)`, backticks, `<(…)`, `>(…)` — is unwrapped by memory_shell.nested_shell_commands,
to a bounded depth, before any rule reads it, except the rg --pre rule, which reads the top level only. This hook
stops a mistake, not an adversary: a generated or encoded command is still opaque to it.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from memory_paths import (
    CliOwnedPath,
    cli_owner,
    edited_file_path,
    is_new_layout,
    memory_root,
    read_hook_payload,
    relative_to_memory,
    resolve_path,
    roadmap_module,
)
from memory_shell import ENV_ASSIGNMENT, nested_shell_commands, shell_segments
from project_settings import (
    ProjectSettingsError,
    guarded_project_settings,
    load_project_settings,
    own_workspace_settings,
)

try:  # a partial install must not switch this whole guard off; the fallback below keeps it fail-closed
    from role_guard import refusal as role_refusal
    from role_guard import segment_extra_targets
except Exception as role_guard_error:  # noqa: BLE001 - any load failure, not only ImportError
    ROLE_GUARD_FAILURE: str | None = f"{type(role_guard_error).__name__}: {role_guard_error}"
    role_refusal = None
    segment_extra_targets = None
else:
    ROLE_GUARD_FAILURE = None

PROTECTED_FEATURE_FIELDS = ("status", "priority", "passes_review", "artifact_rev", "labels", "severity", "brief", "bottom_line", "proposed_acceptance")
FIELD_COMMANDS = {
    "status": "harness feature {module} {feature} --status …",
    "priority": "harness feature {module} {feature} --priority …",
    "passes_review": "harness feature {module} {feature} --passes-review … (from the reviewer's result)",
    "artifact_rev": "harness evidence … (the CLI sets artifact_rev when evidence is written)",
    "labels": "harness feature {module} {feature} --label … / --remove-label …",
    "severity": "harness feature {module} {feature} --severity …",
    "brief": "harness feature {module} {feature} --brief …",
    "bottom_line": "harness feature {module} {feature} --bottom-line …",
    "proposed_acceptance": "harness ask {module} --feature {feature} --propose=… to propose an item, or harness answer --approve-items=… to settle it",
}
NEW_FEATURE_STATUS = "pending"
NEW_FEATURE_COMMAND = (
    "harness feature {module} {feature} --status … / --passes-review … / --label … / --severity … / --brief … / --bottom-line … "
    "(artifact_rev: harness evidence …; proposed_acceptance: harness ask … --propose=…)"
)
GIT_SHOW_TIMEOUT_SECONDS = 5

COMMAND_PREFIXES = {"sudo", "env", "command", "nohup", "time", "exec", "builtin", "xargs"}
DIRECTORY_CHANGERS = {"cd", "pushd"}
OPERAND_WRITERS = {"tee", "sponge", "rm", "truncate"}
SED_IN_PLACE_FLAG = re.compile(r"^(-[nErsuz]*[iI]|--in-place)")
PERL_IN_PLACE_FLAG = re.compile(r"^-[0-9nplaswtTWXcuUv]*i")
IN_PLACE_FLAGS = {"sed": SED_IN_PLACE_FLAG, "gsed": SED_IN_PLACE_FLAG, "perl": PERL_IN_PLACE_FLAG}
COPY_PROGRAMS = {"cp", "install", "rsync", "ln"}
MOVE_PROGRAMS = {"mv"}
SUFFIX_OPTIONS = {"-S", "--suffix"}
OPTIONS_WITH_VALUE = {
    "rsync": {
        "--exclude",
        "--include",
        "--filter",
        "-f",
        "--exclude-from",
        "--include-from",
        "--files-from",
        "-e",
        "--rsh",
        "--rsync-path",
        "--log-file",
        "--backup-dir",
        "--suffix",
        "--chmod",
        "--chown",
        "--partial-dir",
        "-T",
        "--temp-dir",
        "--compare-dest",
        "--copy-dest",
        "--link-dest",
        "-M",
        "--remote-option",
        "--out-format",
        "--bwlimit",
        "--timeout",
        "--port",
        "--password-file",
        "--usermap",
        "--groupmap",
    },
    "cp": SUFFIX_OPTIONS,
    "mv": SUFFIX_OPTIONS,
    "ln": SUFFIX_OPTIONS,
    "install": SUFFIX_OPTIONS | {"-m", "--mode", "-o", "--owner", "-g", "--group", "-B", "-f"},
}
TARGET_DIRECTORY_OPTIONS = {"-t", "--target-directory"}
TARGET_DIRECTORY_PREFIX = "--target-directory="
END_OF_OPTIONS = "--"
VARIABLE_SIGIL = "$"
HOME_REFERENCE = re.compile(r"\$\{HOME\}|\$HOME(?![A-Za-z0-9_])")
ANCHORED_AT_HOME = re.compile(r"^(\$\{HOME\}|\$HOME)(/|$)")
WORKING_DIR_REFERENCE = re.compile(r"\$\{PWD\}|\$PWD(?![A-Za-z0-9_])")
DD_OUTPUT_PREFIX = "of="
WRITING_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
HARNESS_PROGRAMS = {"harness", "harness.py"}
FALLBACK_HELM_ONLY_COMMANDS = {"decide", "recategorise", "escalate", "answer", "verdict", "claim", "digest", "owner"}
NUL_BYTE = b"\0"
UNRESOLVABLE_TEXT_REFUSAL = (
    "the command or path holds a NUL byte or an unpaired surrogate, which no file path can hold, so it is refused "
    "before any path is read; remove that character and try again."
)
SegmentTargets = Callable[[list[str]], list[str]]


def program_words(words: list[str]) -> list[str]:
    """Drop leading VAR=value assignments and wrappers such as sudo or env."""
    remaining = list(words)
    while remaining and (ENV_ASSIGNMENT.match(remaining[0]) or remaining[0] in COMMAND_PREFIXES):
        remaining.pop(0)
    return remaining


def operands(words: list[str]) -> list[str]:
    return [word for word in words[1:] if word and not word.startswith("-")]


def has_in_place_flag(program: str, words: list[str]) -> bool:
    in_place_flag = IN_PLACE_FLAGS.get(program)
    return in_place_flag is not None and any(in_place_flag.match(word) for word in words[1:])


@dataclass(frozen=True)
class CopyArguments:
    """Where a copy, move or link lands, and what it takes from; option values are neither."""

    destination: str | None
    sources: list[str]


def copy_arguments(program: str, words: list[str]) -> CopyArguments:
    options_with_value = OPTIONS_WITH_VALUE.get(program, set())
    plain_arguments: list[str] = []
    target_directory: str | None = None
    options_ended = False
    word_index = 1
    while word_index < len(words):
        word = words[word_index]
        if options_ended or not word.startswith("-"):
            plain_arguments.append(word)
        elif word == END_OF_OPTIONS:
            options_ended = True
        elif word in TARGET_DIRECTORY_OPTIONS:
            target_directory = words[word_index + 1] if word_index + 1 < len(words) else None
            word_index += 1
        elif word.startswith(TARGET_DIRECTORY_PREFIX):
            target_directory = word[len(TARGET_DIRECTORY_PREFIX) :]
        elif word in options_with_value:
            word_index += 1
        word_index += 1
    if target_directory is not None:
        return CopyArguments(target_directory, plain_arguments)
    if not plain_arguments:
        return CopyArguments(None, [])
    return CopyArguments(plain_arguments[-1], plain_arguments[:-1])


def destination_targets(arguments: CopyArguments, include_sources: bool) -> list[str]:
    """The destination, and each source's name inside it when it is a directory; a move also changes its sources."""
    if arguments.destination is None:
        return []
    landing_paths = [
        os.path.join(arguments.destination, os.path.basename(source.rstrip("/"))) for source in arguments.sources
    ]
    targets = [arguments.destination, *landing_paths]
    return targets + arguments.sources if include_sources else targets


def segment_write_targets(words: list[str]) -> list[str]:
    """Files the command itself writes, as far as a best-effort reading can tell."""
    if not words:
        return []
    program = os.path.basename(words[0])
    paths = operands(words)
    dd_targets = [word[len(DD_OUTPUT_PREFIX) :] for word in words if word.startswith(DD_OUTPUT_PREFIX)]
    if program in OPERAND_WRITERS:
        return paths
    if program in IN_PLACE_FLAGS:
        return paths if has_in_place_flag(program, words) else []
    if program in COPY_PROGRAMS or program in MOVE_PROGRAMS:
        return destination_targets(copy_arguments(program, words), include_sources=program in MOVE_PROGRAMS)
    return dd_targets


def has_unexpanded_variable(raw_path: str) -> bool:
    return VARIABLE_SIGIL in HOME_REFERENCE.sub("", raw_path)


def is_anchored(raw_path: str) -> bool:
    """Absolute, or under ~ / $HOME, so it resolves without knowing the working directory."""
    return raw_path.startswith(("/", "~")) or bool(ANCHORED_AT_HOME.match(raw_path))


def known_path(raw_path: str, working_dir: str | None) -> str | None:
    """The path with $PWD filled in; None when it hangs off an unknown variable or an unknown cd.

    An anchored path resolves literally even with a variable inside it (tasks/$T/decisions.jsonl is still a ledger).
    """
    expanded = WORKING_DIR_REFERENCE.sub(lambda _reference: working_dir, raw_path) if working_dir else raw_path
    if not is_anchored(expanded) and (has_unexpanded_variable(expanded) or working_dir is None):
        return None
    return str(resolve_path(expanded, working_dir or "/"))


def bash_write_targets(command: str, start_dir: str, extra_targets: SegmentTargets | None = None) -> list[Path]:
    """Write targets the command names; a relative path off an unknown $VAR or an unknown cd is skipped.

    `extra_targets` reads more write forms per segment (role_guard's), resolved through the same cd tracking.

    A command handed to another shell is read too, each one from `start_dir`: without that, redirecting
    into memory from inside `sh -c "…"` named no target at all and passed every rule.
    """
    targets: list[Path] = []
    for nested in nested_shell_commands(command):
        working_dir: str | None = start_dir
        for segment in shell_segments(nested):
            words = program_words(segment.words)
            if words and words[0] in DIRECTORY_CHANGERS:
                working_dir = known_path(words[1] if len(words) > 1 else "~", working_dir)
                continue
            extra = extra_targets(segment.words) if extra_targets else []
            for raw_target in segment.redirect_targets + segment_write_targets(words) + extra:
                target = known_path(raw_target, working_dir)
                if target is not None:
                    targets.append(Path(target))
    return targets


def apply_edits(current_text: str, tool_input: dict) -> str | None:
    """The file text after an Edit or MultiEdit, or None when an old_string is missing (the edit fails anyway)."""
    edits = tool_input.get("edits") or [tool_input]
    proposed_text = current_text
    for edit in edits:
        old_string = edit.get("old_string", "")
        if old_string not in proposed_text:
            return None
        replace_count = -1 if edit.get("replace_all") else 1
        proposed_text = proposed_text.replace(old_string, edit.get("new_string", ""), replace_count)
    return proposed_text


def parse_json(text: str | None) -> dict | None:
    if text is None:
        return None
    try:
        document = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return None
    return document if isinstance(document, dict) else None


def committed_text(root: Path, relative_path: PurePosixPath) -> str | None:
    try:
        shown = subprocess.run(
            ["git", "-C", str(root), "show", f"HEAD:{relative_path}"],
            capture_output=True,
            text=True,
            timeout=GIT_SHOW_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return shown.stdout if shown.returncode == 0 else None


def feature_entries(roadmap: dict) -> list[dict]:
    features = roadmap.get("features")
    return [feature for feature in features if isinstance(feature, dict)] if isinstance(features, list) else []


def features_by_id(roadmap: dict) -> dict[str, dict]:
    return {feature["id"]: feature for feature in feature_entries(roadmap) if isinstance(feature.get("id"), str)}


def duplicate_feature_ids(roadmap: dict) -> list[str]:
    feature_ids = [feature["id"] for feature in feature_entries(roadmap) if isinstance(feature.get("id"), str)]
    return sorted({feature_id for feature_id in feature_ids if feature_ids.count(feature_id) > 1})


def non_string_feature_ids(roadmap: dict) -> list[str]:
    return [repr(feature.get("id")) for feature in feature_entries(roadmap) if not isinstance(feature.get("id"), str)]


def protected_field_problems(module: str, baseline: dict, proposed: dict) -> list[str]:
    proposed_features = features_by_id(proposed)
    problems: list[str] = []
    for feature_id, baseline_feature in features_by_id(baseline).items():
        proposed_feature = proposed_features.get(feature_id)
        if proposed_feature is None:
            problems.append(f"the edit removes {feature_id}; removing a feature needs a decision that names it")
            continue
        for field_name in PROTECTED_FEATURE_FIELDS:
            if baseline_feature.get(field_name) != proposed_feature.get(field_name):
                command = FIELD_COMMANDS[field_name].format(module=module, feature=feature_id)
                problems.append(
                    f"{feature_id} {field_name}: {baseline_feature.get(field_name)!r} → "
                    f"{proposed_feature.get(field_name)!r}; use {command}"
                )
    return problems


def new_feature_problems(module: str, baseline: dict, proposed: dict) -> list[str]:
    """A feature added directly starts pending, unreviewed, without artifact_rev, labels, severity, brief, bottom_line or proposed_acceptance; the CLI moves it on."""
    baseline_ids = set(features_by_id(baseline))
    problems = []
    for feature_id, feature in features_by_id(proposed).items():
        if feature_id in baseline_ids:
            continue
        wrong_fields = [
            f"{field_name} {feature.get(field_name)!r}"
            for field_name, is_allowed in (
                ("status", feature.get("status") == NEW_FEATURE_STATUS),
                ("passes_review", feature.get("passes_review", False) is False),
                ("artifact_rev", feature.get("artifact_rev") is None),
                ("labels", not feature.get("labels")),
                ("severity", feature.get("severity") is None),
                ("brief", feature.get("brief") is None),
                ("bottom_line", feature.get("bottom_line") is None),
                ("proposed_acceptance", not feature.get("proposed_acceptance")),
            )
            if not is_allowed
        ]
        if wrong_fields:
            command = NEW_FEATURE_COMMAND.format(module=module, feature=feature_id)
            problems.append(
                f"new feature {feature_id} has {', '.join(wrong_fields)}; add it as status pending, "
                f"passes_review false, no artifact_rev and no labels, severity, brief, bottom line or proposed_acceptance, then use {command}"
            )
    return problems


def roadmap_change_problems(module: str, baseline: dict | None, proposed: dict) -> list[str]:
    odd_ids = non_string_feature_ids(proposed)
    if odd_ids:
        return [f"feature id must be a string like PROJ-001, not {', '.join(odd_ids)} (STANDARD §4)"]
    duplicate_ids = duplicate_feature_ids(proposed)
    if duplicate_ids:
        return [f"duplicate feature id {', '.join(duplicate_ids)}; every feature id appears once (STANDARD §4)"]
    if baseline is None:
        return []
    added_feature_problems = new_feature_problems(module, baseline, proposed)
    if added_feature_problems:
        return added_feature_problems
    field_problems = protected_field_problems(module, baseline, proposed)
    if not field_problems:
        return []
    return ["fields of an existing feature change only through the CLI (STANDARD §6.10). " + " · ".join(field_problems)]


def roadmap_refusal(tool_name: str, tool_input: dict, target: Path, root: Path, module: str) -> str | None:
    relative_path = relative_to_memory(target, root)
    if tool_name == "Bash":
        return (
            f"{relative_path}: a shell write to roadmap.json cannot be checked field by field. "
            "Add features, iterations "
            f"and summary with Edit or Write; change status, priority, passes_review, labels, severity, brief or bottom line with harness feature {module} …"
        )
    current_text = target.read_text() if target.is_file() else None
    if tool_name == "Write":
        proposed_text = str(tool_input.get("content") or "")
    else:
        proposed_text = apply_edits(current_text or "", tool_input)
    if proposed_text is None:
        return None
    proposed = parse_json(proposed_text)
    if proposed is None:
        return f"{relative_path}: the result would not be valid JSON; keep roadmap.json parseable (STANDARD §6.10)"
    baseline = parse_json(current_text) or parse_json(committed_text(root, relative_path))
    problems = roadmap_change_problems(module, baseline, proposed)
    return f"{relative_path}: " + " · ".join(problems) if problems else None


def cli_owned_refusal(owner: CliOwnedPath, through_shell: bool) -> str:
    write_kind = "shell write" if through_shell else "direct write"
    return (
        f"{owner.relative_path}: a {write_kind} is refused; the harness CLI owns this path (STANDARD §3). "
        f"Use {owner.command}. A correction is a new record that names the one it replaces."
    )


def refusal_for_target(tool_name: str, tool_input: dict, target: Path, root: Path) -> str | None:
    relative_path = relative_to_memory(target, root)
    if relative_path is None:
        return None
    owner = cli_owner(relative_path, root)
    if owner is not None:
        return cli_owned_refusal(owner, through_shell=tool_name == "Bash")
    module = roadmap_module(relative_path)
    if module is not None and is_new_layout(root):
        return roadmap_refusal(tool_name, tool_input, target, root, module)
    return None


def write_targets(tool_name: str, tool_input: dict, session_dir: str) -> list[Path]:
    if tool_name == "Bash":
        return bash_write_targets(str(tool_input.get("command") or ""), session_dir, segment_extra_targets)
    if tool_name not in WRITING_TOOLS:
        return []
    raw_path = edited_file_path(tool_input)
    return [resolve_path(raw_path, session_dir)] if raw_path else []


def role_guard_missing_message() -> str:
    return (
        f"ROLE GUARD MISSING ({ROLE_GUARD_FAILURE}): role_guard.py or a file it imports did not load, so the role "
        "rules are off; the CLI-owned paths stay guarded and the Helm-only harness commands are refused. Tell the owner."
    )


def fallback_helm_only_refusal(tool_name: str, tool_input: dict, root: Path) -> str | None:
    """Without role_guard nobody is known to be Helm, so every Helm-only harness command is refused (fail closed)."""
    if tool_name != "Bash" or not is_new_layout(root):
        return None
    for nested in nested_shell_commands(str(tool_input.get("command") or "")):
        for segment in shell_segments(nested):
            for index, word in enumerate(segment.words):
                if os.path.basename(word) not in HARNESS_PROGRAMS:
                    continue
                sub_command = next((later for later in segment.words[index + 1 :] if not later.startswith("-")), None)
                if sub_command in FALLBACK_HELM_ONLY_COMMANDS:
                    return f"{role_guard_missing_message()} harness {sub_command} is refused until it loads again."
    return None


def respond(reason: str | None) -> None:
    """A deny decision, the ROLE GUARD MISSING warning, both, or nothing."""
    response: dict = {}
    if ROLE_GUARD_FAILURE is not None:
        response["systemMessage"] = role_guard_missing_message()
    if reason:
        response["hookSpecificOutput"] = {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": f"memory_guard: {reason}",
        }
    if response:
        print(json.dumps(response))


def text_to_resolve(tool_name: str, tool_input: dict) -> str:
    """The command or file path a tool call hands to path resolution."""
    if tool_name == "Bash":
        return str(tool_input.get("command") or "")
    return edited_file_path(tool_input) if tool_name in WRITING_TOOLS else ""


def no_path_can_hold(text: str) -> bool:
    """Text no path can hold, a NUL byte or a surrogate the file system's encoding refuses: resolving a path made of
    it raises, and main's last-resort handler would then let the whole call through."""
    try:
        return NUL_BYTE in os.fsencode(text)
    except UnicodeEncodeError:
        return True


def guard_reason(tool_name: str, tool_input: dict, payload: dict, session_dir: str, root: Path,
                 other_memories: tuple[Path, ...] = ()) -> str | None:
    if no_path_can_hold(text_to_resolve(tool_name, tool_input)):
        return UNRESOLVABLE_TEXT_REFUSAL
    targets = write_targets(tool_name, tool_input, session_dir)
    for target in targets:
        for guarded_root in (root, *other_memories):
            reason = refusal_for_target(tool_name, tool_input, target, guarded_root)
            if reason:
                return reason
    if role_refusal is None:
        return fallback_helm_only_refusal(tool_name, tool_input, root)
    return role_refusal(tool_name, tool_input, payload, targets, root, dict(os.environ))


def main() -> None:
    payload = read_hook_payload()
    if payload is None:
        return
    tool_name = str(payload.get("tool_name") or "")
    tool_input = payload.get("tool_input") or {}
    if not isinstance(tool_input, dict):
        return
    session_dir = str(payload.get("cwd") or os.getcwd())
    try:
        root = memory_root()
        settings = load_project_settings()
        own_workspace = own_workspace_settings(Path.home())
        guarded = guarded_project_settings(settings, Path.home())
    except ProjectSettingsError as error:
        respond(
            "this project's helm-kit settings are broken, so every Bash command and file write is refused "
            f"until they are fixed: {error}"
        )
        return
    # The session's own memory is `root`, which a clone variable may point elsewhere on purpose; the hooks' own
    # workspace is guarded as another memory only when the session is in another project.
    if os.path.realpath(own_workspace.root) != os.path.realpath(settings.root):
        guarded = [*guarded, own_workspace]
    guarded_memories = (Path(os.path.realpath(other.committed_memory_dir)) for other in guarded)
    other_memories = tuple(dict.fromkeys(memory for memory in guarded_memories if memory != root))
    respond(guard_reason(tool_name, tool_input, payload, session_dir, root, other_memories))


if __name__ == "__main__":
    try:
        main()
    except Exception as unexpected:
        print(f"memory_guard: internal error, write not checked: {unexpected!r}", file=sys.stderr)
