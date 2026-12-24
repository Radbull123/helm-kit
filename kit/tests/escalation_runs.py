"""Lays out a project the way install leaves one, with a memory repo whose module can take questions, for the two
commands that bind an owner's answer to the id he was shown: the relay check and `harness decide`; and writes the
transcript lines both read.

This repository's `bin/` and `hooks/` are copied in as the project's `harness/`, since each script reads the project
file from where its own copy stands.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Mapping
from pathlib import Path

from helm_kit.runner import CommandResult, ToolRunner
from kit.tests.helm_kit_runs import copy_harness, make_repo

OWNER = "human:anna"
MODULE = "billing"
MEMORY_FOLDER = "helm-memory"
PROFILE_FOLDER = "profile"
HARNESS_COMMAND = "harness.py"
EMPTY_ROADMAP = {"module": MODULE, "iterations": [], "features": []}
SESSION_FOLDER = "-tmp-project"
OWNER_ORIGIN = {"kind": "human"}
SLASH_COMMAND = "<command-name>/helm:team-start</command-name>"


def typed_entry(session_id: str, typed: str, origin: Mapping[str, str] = OWNER_ORIGIN) -> dict:
    """A message typed in the session, as Claude Code stores it."""
    message = {"role": "user", "content": [{"type": "text", "text": typed}]}
    return {"type": "user", "sessionId": session_id, "origin": dict(origin), "promptSource": "typed", "message": message}


def slash_command_entry(session_id: str) -> dict:
    """A slash command the owner typed: a human origin and no prompt source."""
    message = {"role": "user", "content": SLASH_COMMAND}
    return {"type": "user", "sessionId": session_id, "origin": dict(OWNER_ORIGIN), "message": message}


def write_transcript(profile: Path, session_id: str, entries: list[dict]) -> Path:
    """The session's transcript under the profile, one entry per line."""
    transcript = profile / "projects" / SESSION_FOLDER / f"{session_id}.jsonl"
    transcript.parent.mkdir(parents=True, exist_ok=True)
    transcript.write_text("".join(json.dumps(entry) + "\n" for entry in entries))
    return transcript


def laid_out_project(tmp_path: Path, environ: Mapping[str, str]) -> Path:
    """The project at `<tmp>/project`, its one Claude profile at `<tmp>/profile`, named by absolute path."""
    root = tmp_path.resolve()
    project = root / "project"
    copy_harness(project)
    settings = {"schema_version": 1, "owner": OWNER, "profiles": [str(root / PROFILE_FOLDER)]}
    (project / ".harness").mkdir()
    (project / ".harness" / "project.json").write_text(json.dumps(settings))
    module_files = {f"modules/{MODULE}/dossier.md": f"# {MODULE}\n", f"modules/{MODULE}/roadmap.json": json.dumps(EMPTY_ROADMAP)}
    make_repo(project / MEMORY_FOLDER, environ, module_files)
    return project


def run_project_script(project: Path, environ: Mapping[str, str], script: str, arguments: list[str]) -> CommandResult:
    """A script of the project's harness copy, run as Helm runs it: from the project, by its installed path. The harness command
    has its packages, as on `harness/.venv`; any other script runs on the bare interpreter, so a third-party import fails here
    as it fails in a project."""
    bare = [] if script == HARNESS_COMMAND else ["-S"]
    return ToolRunner(dict(environ)).run([sys.executable, *bare, str(project / "harness" / "bin" / script), *arguments], cwd=project)
