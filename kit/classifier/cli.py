"""The command a lead types: one task as JSON on stdin, one verdict as JSON on stdout.

Exit codes follow the contract `kit/helm_kit/outcome.py` already sets for this repository (0 done, 1 failed,
2 refused before any work), so a caller reads this command the way it reads `helm-kit`. stdout carries the
verdict and nothing else, because a caller routes work on it; every diagnostic goes to stderr.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO

from claude_agent_sdk import query

from hooks.project_settings import ProjectSettingsError

from . import classify
from .call import RESEARCH_MAX_TURNS, AnswerRefused, Ask
from .schema import INPUT_FIELDS, InputRefused, read_task

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_REFUSED = 2
ROOT_FLAG = "--root"
BAD_ARGUMENTS = "this command takes only `--root <project folder>`; give the task as one JSON object on stdin."
NOT_A_FOLDER = "--root {root} is not a folder; give the project's root, which is searched before routing work that needs judgement."
SEARCHED = "searched {root}: {precedent}; found: {findings}; searches: {searches}"
CUT_SHORT = (
    "searched {root}: cut short at its cap of {cap} turns before it answered, so this verdict comes from the triage and "
    "the risk zone's floor alone; pick the model by hand if the work needs what the search would have found."
)
NOT_JSON = "the task input is not JSON ({error}); give one JSON object with " + INPUT_FIELDS + "."
NOT_AN_OBJECT = f"the task input is not a JSON object; give one object with {INPUT_FIELDS}."


def main(argv: Sequence[str], stdin: TextIO, stdout: TextIO, stderr: TextIO, ask: Ask = query) -> int:
    """Read one task, print one verdict, and say on stderr why when there is none."""
    try:
        root = project_root(argv)
        try:
            raw = json.load(stdin)
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise InputRefused(NOT_JSON.format(error=error)) from error
        if not isinstance(raw, dict):
            raise InputRefused(NOT_AN_OBJECT)
        classification = classify(read_task(raw), root, ask)
    except (InputRefused, ProjectSettingsError) as refusal:
        print(refusal, file=stderr)
        return EXIT_REFUSED
    except AnswerRefused as failure:
        print(failure, file=stderr)
        return EXIT_FAILED
    found = classification.research
    if classification.cut_short:
        print(CUT_SHORT.format(root=root, cap=RESEARCH_MAX_TURNS), file=stderr)
    elif found is not None:
        findings, searches = "; ".join(found.findings) or "none", "; ".join(found.searches)
        print(SEARCHED.format(root=root, precedent=found.precedent, findings=findings, searches=searches), file=stderr)
    stdout.write(classification.verdict.model_dump_json() + "\n")
    return EXIT_OK


def project_root(argv: Sequence[str]) -> Path:
    """The folder research searches: `--root` when given, else where the command was started."""
    if not argv:
        return Path.cwd()
    if len(argv) != 2 or argv[0] != ROOT_FLAG:
        raise InputRefused(BAD_ARGUMENTS)
    root = Path(argv[1]).expanduser().resolve()
    if not root.is_dir():
        raise InputRefused(NOT_A_FOLDER.format(root=root))
    return root
