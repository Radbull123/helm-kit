"""PreToolUse guard: the second wall behind the allow and deny lists. It runs for every tool call.

An intake agent reads nothing but its own run folder. A local source gets Read, Glob and Grep inside it; an mcp
source gets Read inside `large-results/` and `media/` alone. Every other tool is a source's read tool.
"""

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from claude_agent_sdk import HookCallback, HookContext, HookInput, HookJSONOutput

ALWAYS_DENIED_TOOLS = frozenset({"Bash", "Write", "Edit", "MultiEdit", "NotebookEdit"})
PATH_ARGUMENT_KEYS = frozenset({"file_path", "path", "notebook_path", "output_path", "directory", "cwd"})
FILE_TOOLS = frozenset({"Read", "Glob", "Grep"})
# The argument of each file tool that names a place: Read's file, and for Glob and Grep the root they search from.
FILE_TOOL_ROOT_KEYS = {"Read": "file_path", "Glob": "path", "Grep": "path"}
# A glob can reach out of the folder by itself: Glob's `pattern`, Grep's `glob`.
FILE_TOOL_GLOB_KEYS = {"Glob": "pattern", "Grep": "glob"}
# Starts at the root or the home folder, or does so after a brace or comma: `/etc/*`, `~/x`, `{a,/etc}/*`.
GLOB_ESCAPING_START = re.compile(r"(^|[{,])\s*[/~]")
PARENT_SEGMENT = ".."


def path_is_inside(candidate: str, out_dir: Path, root: Path | None = None) -> bool:
    """Relative paths count from the run folder, which is the agent's cwd; `root` narrows where they may land."""
    candidate_path = Path(candidate).expanduser()
    if not candidate_path.is_absolute():
        candidate_path = out_dir / candidate_path
    return candidate_path.resolve().is_relative_to((root or out_dir).resolve())


def glob_stays_inside(pattern: str) -> bool:
    return PARENT_SEGMENT not in pattern and not GLOB_ESCAPING_START.search(pattern)


def file_tool_denial(
    tool_name: str, tool_input: Mapping[str, Any], out_dir: Path, file_roots: tuple[Path, ...]
) -> str | None:
    """Read, Glob and Grep: the place they name, and the pattern they match, must stay inside one of `file_roots`.

    An absent root argument means the agent's cwd, the run folder; that is allowed only when a root holds it.
    """
    root_key = FILE_TOOL_ROOT_KEYS[tool_name]
    named = tool_input.get(root_key)
    if tool_name == "Read" and not (isinstance(named, str) and named):
        return "Read needs a file_path"
    if named is not None and not isinstance(named, str):
        return f"{root_key} must be a text path"
    if not any(path_is_inside(named or str(out_dir), out_dir, file_root) for file_root in file_roots):
        places = " or ".join("the run folder" if file_root == out_dir else file_root.name for file_root in file_roots)
        return f"{tool_name} may only reach inside {places}"
    glob_key = FILE_TOOL_GLOB_KEYS.get(tool_name)
    pattern = tool_input.get(glob_key) if glob_key else None
    if pattern is not None and not (isinstance(pattern, str) and glob_stays_inside(pattern)):
        return f"{glob_key}={pattern!r} reaches outside the run folder"
    return None


def tool_call_denial(
    tool_name: str,
    tool_input: Mapping[str, Any],
    allowed_tools: frozenset[str],
    out_dir: Path,
    file_roots: tuple[Path, ...] | None = None,
) -> str | None:
    """Return why the call is denied, or None when the guard has no objection."""
    if tool_name in ALWAYS_DENIED_TOOLS:
        return f"{tool_name} is never allowed in an intake run"
    if tool_name not in allowed_tools:
        return f"{tool_name} is not on this source's read-only allowlist"
    for key, value in tool_input.items():
        if key in PATH_ARGUMENT_KEYS and isinstance(value, str) and not path_is_inside(value, out_dir):
            return f"{key}={value!r} is outside the run folder"
    if tool_name in FILE_TOOLS:
        return file_tool_denial(tool_name, tool_input, out_dir, file_roots or (out_dir,))
    return None


def deny(reason: str) -> HookJSONOutput:
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }


def build_tool_guard(
    allowed_tools: frozenset[str], out_dir: Path, file_roots: tuple[Path, ...] | None = None
) -> HookCallback:
    async def guard(hook_input: HookInput, tool_use_id: str | None, context: HookContext) -> HookJSONOutput:
        reason = tool_call_denial(
            str(hook_input.get("tool_name", "")), hook_input.get("tool_input") or {}, allowed_tools, out_dir, file_roots
        )
        return deny(reason) if reason else {}

    return guard
