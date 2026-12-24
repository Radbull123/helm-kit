"""Which model and which effort a piece of work gets: one task as JSON on stdin, one answer as JSON on stdout.

Exit codes are `kit/helm_kit/outcome.py`'s: 0 done, 1 failed, 2 refused before any work. stdout carries the model and
the effort alone, because a caller routes work on it; why, and every fault, goes to stderr.
"""

import argparse
import asyncio
import sys
from collections.abc import Sequence
from pathlib import Path

from claude_agent_sdk import query
from pydantic import ValidationError

from hooks.project_settings import ProjectSettingsError, find_project_file, settings_from_file

from .call import Ask, classify
from .schema import Task


def main(argv: Sequence[str], ask: Ask = query) -> int:
    parser = argparse.ArgumentParser(prog="python -m kit.classifier", description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="the project's root, which the model may search")
    root = parser.parse_args(argv).root.resolve()
    if not root.is_dir():
        parser.error(f"--root {root} is not a folder")
    try:
        task = Task.model_validate_json(sys.stdin.buffer.read())
        use_first_profile_of(root)
    except (ValidationError, ProjectSettingsError) as refusal:
        print(refusal, file=sys.stderr)
        return 2
    try:
        answer = asyncio.run(classify(task, root, ask))
    except Exception as failure:  # whatever went wrong, there is no answer, and the caller has its fallback for that
        print(f"{type(failure).__name__}: {failure}", file=sys.stderr)
        return 1
    print("why:", " ".join(answer.why.split()), file=sys.stderr)  # one line, since a lead logs it
    print(answer.model_dump_json(include={"model", "effort"}))
    return 0


def use_first_profile_of(root: Path) -> None:
    """The call is paid by the project's first Claude profile; without a project file the caller's own stays."""
    project_file = find_project_file(str(root), Path.home())
    if project_file:
        settings_from_file(project_file, Path.home()).use_first_profile(Path.home())


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
