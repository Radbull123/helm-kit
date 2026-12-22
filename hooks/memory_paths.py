"""Where the project memory lives, which of its paths the harness CLI owns (STANDARD sections 2-3), and hook-payload helpers.

Paths are compared case-insensitively, as the macOS file system resolves them. The new layout switches on
only when the migration's last write, archive/.migrated, exists; a decisions/ folder alone (an aborted
cutover) keeps the old rules.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from project_settings import load_project_settings

MIGRATED_MARKER = PurePosixPath("archive", ".migrated")

TASK_LEDGER_COMMANDS = {
    "decisions.jsonl": "harness decide {name} --statement … --decided-by … --source …",
    "questions.jsonl": "harness ask {name} Q-xx … (or harness answer {name} Q-xx …)",
    "steps.jsonl": "harness step {name} T0.x --status …",
    "actions.jsonl": "harness act {name} --kind … --target … --status …",
    "evidence.jsonl": "harness evidence {name} --criterion … --checker … --artifact-rev … --result …",
}
TASK_FILE_COMMANDS = {
    "task.json": "harness task set {name} … (or harness task new {name} …)",
    "handoff.md": "harness handoff {name}",
}
KNOWLEDGE_LEDGER_COMMAND = "harness learn {name} --claim … --source …"
ANY_TASK_LEDGER_COMMAND = "the harness CLI command for that ledger"

TOP_FOLDER_COMMANDS = {
    "decisions": "harness decide …",
    "inbox": "harness ask …",
    "outbox": "harness answer … (the CLI writes every outbox file)",
    "escalations": "harness escalate …",
    "warnings": "harness warn … (Phase 3)",
    "digest": "harness digest build … / harness verdict <D-id> …",
    "conversations": "harness thread add <id> --text=… for a comment, or harness owner converse … (the control plane writes every conversation; harness converse-clear <id> clears a killed write)",
}
MODULE_FOLDER_COMMANDS = {
    "evidence": "harness evidence …",
    "actions": "harness act …",
}
MODULE_FILE_COMMANDS = {
    "qa.md": "harness qa {name} …",
}
ARCHIVE_FOLDER = "archive"
ARCHIVE_GUIDANCE = (
    "nothing: archive/ is the read-only migration mirror; write a new record through the harness CLI instead"
)
ROADMAP_FILE_NAME = "roadmap.json"
PROGRESS_FILE_NAME = "progress.md"
MODULES_FOLDER = "modules"


@dataclass(frozen=True)
class CliOwnedPath:
    """A memory path an agent must not write directly, and the command that writes it instead."""

    relative_path: PurePosixPath
    command: str


@dataclass(frozen=True)
class ModuleFile:
    """A path under modules/<module>/, split into the module name and the path inside the module."""

    module: str
    inner_path: PurePosixPath

    @property
    def inner_key(self) -> str:
        return str(self.inner_path).casefold()


def memory_root() -> Path:
    return Path(os.path.realpath(load_project_settings().memory_dir()))


def is_new_layout(root: Path) -> bool:
    return (root / MIGRATED_MARKER).is_file()


def resolve_path(raw_path: str, base_dir: str) -> Path:
    """Absolute, symlink-resolved path; harness/tasks is a symlink into the memory."""
    expanded = os.path.expanduser(raw_path.replace("${HOME}", "~").replace("$HOME", "~"))
    return Path(os.path.realpath(os.path.join(base_dir, expanded)))


def relative_to_memory(path: Path, root: Path) -> PurePosixPath | None:
    """The path inside the memory repo, compared case-insensitively as macOS does, or None."""
    root_key = str(root).casefold()
    path_text = str(path)
    if path_text.casefold() == root_key:
        return PurePosixPath(".")
    root_prefix = root_key + "/"
    if not path_text.casefold().startswith(root_prefix):
        return None
    return PurePosixPath(path_text[len(root_prefix) :])


def old_layout_owner(relative_path: PurePosixPath) -> CliOwnedPath | None:
    parts = [part.casefold() for part in relative_path.parts]
    if len(parts) >= 3 and parts[0] == "tasks":
        task_name = relative_path.parts[1]
        file_name = parts[-1]
        if len(parts) == 3 and file_name in TASK_LEDGER_COMMANDS:
            return CliOwnedPath(relative_path, TASK_LEDGER_COMMANDS[file_name].format(name=task_name))
        if len(parts) == 3 and file_name in TASK_FILE_COMMANDS:
            return CliOwnedPath(relative_path, TASK_FILE_COMMANDS[file_name].format(name=task_name))
        if file_name.endswith(".jsonl"):
            return CliOwnedPath(relative_path, ANY_TASK_LEDGER_COMMAND)
    if len(parts) == 3 and parts[0] == "domains" and parts[2] == "knowledge.jsonl":
        return CliOwnedPath(relative_path, KNOWLEDGE_LEDGER_COMMAND.format(name=relative_path.parts[1]))
    return None


def new_layout_owner(relative_path: PurePosixPath) -> CliOwnedPath | None:
    parts = [part.casefold() for part in relative_path.parts]
    if not parts:
        return None
    if parts[0] in TOP_FOLDER_COMMANDS:
        return CliOwnedPath(relative_path, TOP_FOLDER_COMMANDS[parts[0]])
    if parts[0] == ARCHIVE_FOLDER:
        return CliOwnedPath(relative_path, ARCHIVE_GUIDANCE)
    if parts[0] == MODULES_FOLDER and len(parts) >= 3:
        module_name = relative_path.parts[1]
        if parts[2] in MODULE_FOLDER_COMMANDS:
            return CliOwnedPath(relative_path, MODULE_FOLDER_COMMANDS[parts[2]])
        if len(parts) == 3 and parts[2] in MODULE_FILE_COMMANDS:
            return CliOwnedPath(relative_path, MODULE_FILE_COMMANDS[parts[2]].format(name=module_name))
    return None


def cli_owner(relative_path: PurePosixPath, root: Path) -> CliOwnedPath | None:
    """The CLI-owned rule for a memory path in the layout the repo has today."""
    old_owner = old_layout_owner(relative_path)
    if old_owner or not is_new_layout(root):
        return old_owner
    return new_layout_owner(relative_path)


def module_file(relative_path: PurePosixPath) -> ModuleFile | None:
    parts = relative_path.parts
    if len(parts) < 3 or parts[0].casefold() != MODULES_FOLDER:
        return None
    return ModuleFile(parts[1], PurePosixPath(*parts[2:]))


def roadmap_module(relative_path: PurePosixPath) -> str | None:
    located = module_file(relative_path)
    return located.module if located and located.inner_key == ROADMAP_FILE_NAME else None


def read_hook_payload() -> dict | None:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def edited_file_path(tool_input: dict) -> str:
    return str(tool_input.get("file_path") or tool_input.get("notebook_path") or "")
