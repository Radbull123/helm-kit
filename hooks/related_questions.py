"""Related-questions hook: after a harness learn, decide or evidence call, list the open questions the new record may answer.

Runs on PostToolUse for Bash. It reads the record ids the CLI printed, runs `harness related-questions` for each with
the same harness and memory the command used, and hands any candidates to the session as additional context, so that
agent judges them and reports to its lead. Any error ends with exit 0, no stdout and a stderr note: it never blocks.
Runs on Python 3.9+.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field

from memory_shell import ENV_ASSIGNMENT, environment_assignments, shell_segments
from project_settings import load_project_settings

WATCHED_COMMANDS = ("learn", "decide", "evidence")
HARNESS_PROGRAM_NAMES = ("harness", "harness.py")
PYTHON_PROGRAM = re.compile(r"python(3(\.[0-9]+)?)?")
CHANGE_DIRECTORY = "cd"
HARNESS_MIN_PYTHON = (3, 11)
INSTALLED_HARNESS_PARTS = ("harness", "bin", "harness.py")
CLAIM_ID = re.compile(r"K-[0-9]+")
PRINTED_ID_BY_COMMAND = {
    "learn": CLAIM_ID,
    "decide": re.compile(r"D-(?:T|P|CTO|CEO)-[0-9]+"),
    "evidence": re.compile(r"EV-[a-z0-9][a-z0-9-]*-[0-9]+"),
}
CANDIDATE_LINE_PREFIX = "- Q-"
CALL_TIMEOUT_SECONDS = 8.0
TOTAL_BUDGET_SECONDS = 12.0
MAX_RECORDS_CHECKED = 5


@dataclass
class HarnessCall:
    """One `harness learn|decide|evidence` invocation inside a Bash command."""

    script: str
    subcommand: str
    module: str | None
    cwd: str
    memory_env: dict[str, str] = field(default_factory=dict)


@dataclass
class RecordCheck:
    record_id: str
    call: HarnessCall
    module_known: bool


def harness_script(program_word: str, cwd: str) -> str:
    """The harness.py the command ran; a bare `harness` comes from PATH, which the hook takes to be the installed one."""
    if "/" not in program_word and program_word == "harness":
        return str(load_project_settings().root.joinpath(*INSTALLED_HARNESS_PARTS))
    path = os.path.normpath(os.path.join(cwd, os.path.expanduser(program_word)))
    sibling = os.path.join(os.path.dirname(path), "harness.py")
    return sibling if os.path.basename(path) == "harness" and os.path.isfile(sibling) else path


def memory_assignments(words: list[str]) -> dict[str, str]:
    pairs = (word.partition("=") for word in environment_assignments(words))
    memory_env_names = load_project_settings().memory_env_names
    return {name: value for name, _, value in pairs if name in memory_env_names}


def program_words(words: list[str]) -> list[str]:
    """The words from the program on: leading assignments, then a python launcher and its options, dropped."""
    position = 0
    while position < len(words) and ENV_ASSIGNMENT.match(words[position]):
        position += 1
    program = words[position:]
    if program and PYTHON_PROGRAM.fullmatch(os.path.basename(program[0])):
        program = program[1:]
        while program and program[0].startswith("-"):
            program = program[1:]
    return program


def harness_calls(command: str, cwd: str) -> list[HarnessCall]:
    """Each harness learn|decide|evidence in the command, with the folder and memory it ran against."""
    exported: dict[str, str] = {}
    calls = []
    for segment in shell_segments(command):
        program = program_words(segment.words)
        if program and program[0] == "export":
            exported.update(memory_assignments(segment.words))
        elif program and program[0] == CHANGE_DIRECTORY:
            cwd = os.path.normpath(os.path.join(cwd, os.path.expanduser(program[1] if len(program) > 1 else "~")))
        elif len(program) > 1 and os.path.basename(program[0]) in HARNESS_PROGRAM_NAMES and program[1] in WATCHED_COMMANDS:
            module_word = program[2] if len(program) > 2 else None
            module = module_word if module_word and not module_word.startswith("-") else None
            memory_env = {**exported, **memory_assignments(segment.words)}
            calls.append(HarnessCall(harness_script(program[0], cwd), program[1], module, cwd, memory_env))
    return calls


def printed_text(tool_response: object) -> str:
    if isinstance(tool_response, dict):
        return str(tool_response.get("stdout") or "")
    return tool_response if isinstance(tool_response, str) else ""


def record_checks(calls: list[HarnessCall], printed: str) -> list[RecordCheck]:
    """Pairs printed ids with calls only when each kind adds up: a refused call prints no id, so order alone would misplace one."""
    lines = [line.strip() for line in printed.splitlines()]
    checks = []
    for subcommand, id_pattern in PRINTED_ID_BY_COMMAND.items():
        kind_calls = [call for call in calls if call.subcommand == subcommand]
        record_ids = [line for line in lines if id_pattern.fullmatch(line)]
        if not kind_calls or not record_ids:
            continue
        if len(record_ids) == len(kind_calls):
            checks += [RecordCheck(record_id, call, module_known=True) for record_id, call in zip(record_ids, kind_calls)]
        elif subcommand == "learn":
            checks += [RecordCheck(record_id, kind_calls[-1], module_known=False) for record_id in record_ids]
        else:
            print(f"related_questions: {len(record_ids)} printed id(s) for {len(kind_calls)} {subcommand} call(s); not checked", file=sys.stderr)
    return checks[:MAX_RECORDS_CHECKED]


def related_output(check: RecordCheck, timeout: float) -> str | None:
    arguments = [sys.executable, check.call.script, "related-questions", check.record_id]
    if CLAIM_ID.fullmatch(check.record_id) and check.call.module and check.module_known:
        arguments += ["--module", check.call.module]
    environment = {**os.environ, **check.call.memory_env}
    try:
        completed = subprocess.run(arguments, capture_output=True, text=True, env=environment, cwd=check.call.cwd, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        print(f"related_questions: {check.record_id}: {type(error).__name__}: {error}", file=sys.stderr)
        return None
    if completed.returncode != 0:
        print(f"related_questions: {check.record_id}: {completed.stderr.strip()[:300]}", file=sys.stderr)
        return None
    has_candidates = any(line.startswith(CANDIDATE_LINE_PREFIX) for line in completed.stdout.splitlines())
    return completed.stdout.strip() if has_candidates else None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict) or payload.get("tool_name") != "Bash":
            return 0
        tool_input = payload.get("tool_input")
        command = str(tool_input.get("command") or "") if isinstance(tool_input, dict) else ""
        if "harness" not in command or not any(name in command for name in WATCHED_COMMANDS):
            return 0
        cwd = str(payload.get("cwd") or os.getcwd())
        checks = record_checks(harness_calls(command, cwd), printed_text(payload.get("tool_response")))
        if checks and sys.version_info < HARNESS_MIN_PYTHON:
            found = ".".join(str(part) for part in sys.version_info[:3])
            print(json.dumps({"systemMessage": f"WARNING: related-questions check skipped: python3 is {found}, the harness needs 3.11 or later."}))
            return 0
        deadline = time.monotonic() + TOTAL_BUDGET_SECONDS
        outputs = []
        for check in checks:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                print(f"related_questions: time budget spent before {check.record_id}", file=sys.stderr)
                break
            output = related_output(check, min(CALL_TIMEOUT_SECONDS, remaining))
            if output:
                outputs.append(output)
        if outputs:
            context = "\n\n".join(outputs)
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": context}}))
    except Exception as error:  # noqa: BLE001 - a notice hook must never block the session
        print(f"related_questions: {type(error).__name__}: {error}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
