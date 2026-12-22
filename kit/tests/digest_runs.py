"""A memory with dated commits for the daily digest, and the commands that read and build it.

Commits carry set dates, so a past day's window holds what a test puts in it and no test depends on the clock.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from harness_core.digest_day import digest_waits
from harness_core.harness import Memory
from helm_kit.runner import CommandResult, ToolRunner
from kit.tests.helm_kit_runs import git_lines, write_files
from kit.tests.roadmap_runs import MEMORY_FOLDER, MODULE, harness_project


def at(environ: Mapping[str, str], moment: str) -> dict[str, str]:
    """git's environment with both commit dates set to `moment`."""
    return {**environ, "GIT_AUTHOR_DATE": moment, "GIT_COMMITTER_DATE": moment}


def dated_project(tmp_path: Path, environ: Mapping[str, str], moment: str, files: Mapping[str, str]) -> Path:
    return harness_project(tmp_path, at(environ, moment), files)


def commit_at(project: Path, environ: Mapping[str, str], moment: str, files: Mapping[str, str]) -> None:
    """`files` written into the memory and committed at `moment`."""
    memory = project / MEMORY_FOLDER
    write_files(memory, files)
    git_lines(memory, at(environ, moment), "add", "--all")
    git_lines(memory, at(environ, moment), "commit", "--quiet", "-m", "later")


def memory_state(project: Path, environ: Mapping[str, str]) -> list[str]:
    """What a read must leave as it was: the head commit and every uncommitted path."""
    memory = project / MEMORY_FOLDER
    return [*git_lines(memory, environ, "rev-parse", "HEAD"), *git_lines(memory, environ, "status", "--porcelain")]


def show(project: Path, environ: Mapping[str, str], day: str, *flags: str) -> CommandResult:
    """`digest show` needs pydantic, so unlike the other commands it is started without `-S`."""
    command = [sys.executable, str(project / "harness/bin/harness.py"), "digest", "show", "--date", day, *flags]
    return ToolRunner(dict(environ)).run(command, cwd=project)


def view_of(project: Path, environ: Mapping[str, str], day: str) -> dict:
    finished = show(project, environ, day, "--json")
    assert finished.ok, finished.stderr
    return json.loads(finished.stdout)


def waits_by_day(project: Path) -> dict[str, int]:
    return {entry.day.isoformat(): entry.waits for entry in digest_waits(Memory(project / MEMORY_FOLDER))}


def decision_text(
    decision_id: str, recorded_at: str, *, heading: str = "A title of its own", statement: str = "The statement.",
    status: str = "pending-review", bottom_line: str | None = None,
) -> str:
    """A decision file. A heading equal to its statement is what `decide` writes when it is given no title."""
    bottom = f"bottom_line: {bottom_line}\n" if bottom_line else ""
    return (
        f"---\nid: {decision_id}\nrecorded_at: {recorded_at}\n{bottom}modules: [{MODULE}]\nstatus: {status}\n---\n"
        f"# {decision_id} · {heading}\n\n## Decision\n{statement}\n"
    )


def action_text(
    action_id: str, recorded_at: str, *, target: str, why: str, kind: str = "github-merge", status: str = "succeeded",
    receipt: str = "1a2b3c4d5e",
) -> str:
    return (
        f"---\nid: {action_id}\nrecorded_at: {recorded_at}\nwhy: {why}\nkind: {kind}\ntarget: {target}\nstatus: {status}\n"
        f"receipt: {receipt}\n---\n"
    )


def evidence_text(evidence_id: str, recorded_at: str, criterion: str, result: str = "pass", artifact_rev: str = "abc1234") -> str:
    return (
        f"---\nid: {evidence_id}\nrecorded_at: {recorded_at}\ncriterion: {criterion}\nresult: {result}\n"
        f"artifact_rev: {artifact_rev}\n---\n"
    )


def table(header: str, rows: Sequence[Sequence[str]]) -> str:
    columns = header.split("|")
    body = "".join(f"| {' | '.join(row)} |\n" for row in rows) or f"| none |{'  |' * (len(columns) - 1)}\n"
    return f"| {' | '.join(columns)} |\n|{'---|' * len(columns)}\n{body}"


def decision_row(
    decision_id: str, *, question: str = "none", answer: str = "An answer.", precedent: str = "none", verdict: str = "",
) -> tuple[str, ...]:
    return (decision_id, MODULE, question, answer, precedent, verdict)


def digest_text(
    day: str, *, decisions: Sequence[Sequence[str]] = (), escalations: Sequence[Sequence[str]] = (),
    owner_records: Sequence[Sequence[str]] = (), summary: str | None = None,
) -> str:
    """A digest file, its tables written here so a test does not use the code under test to make its own input."""
    return (
        f"# Digest · {day}\n\n"
        + (f"## Summary\n{summary}\n\n" if summary else "")
        + "## Decisions pending review\n" + table("Decision|Module|Question|Helm answer|Precedent|Verdict", decisions)
        + "\n## Open escalations\n" + table("Escalation|Module|Question|Reason|Waiting teams", escalations)
        + "\n## Owner records\n" + table("Owner record|Kind|Channel|Words|Commit", owner_records)
    )
