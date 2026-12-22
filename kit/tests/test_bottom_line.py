"""A bottom line on every record the harness CLI writes: required on each command that makes a new record, refused when
it does not fit, and stored folded.

Each rule is entered by the CLI in a project laid out as install leaves one, over a real git memory.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import NamedTuple

import pytest

from kit.tests.conversation_runs import DECISION_TEXT, QUESTION_TEXT, TITLE
from kit.tests.helm_kit_runs import git_lines
from kit.tests.roadmap_runs import ITERATION, MEMORY_FOLDER, MODULE, OWNER, feature_of, harness_project, memory_files, run_harness

GIVEN = 'Invoices go out monthly: "net 30" applies.\n  #2 of 3 \\ checked.'
FOLDED = 'Invoices go out monthly: "net 30" applies. #2 of 3 \\ checked.'  # GIVEN on one line, written by hand
OTHER = "The count starts at the first invoice."
PENDING_DECISION = "D-CTO-0001"
CLAIMED_QUESTION = f"Q-{MODULE}-0002"
QUESTION_WITH_TAGS = QUESTION_TEXT.replace("status: open\n", "tags: []\nstatus: open\n")
# Added to the shared memory: an agent's pending-review decision (recategorised, or given a verdict), and a claimed open
# question (escalated, or revised). The lock file is ignored, as in a memory the kit made.
DOOR_FILES = {
    f"decisions/{PENDING_DECISION}.md": DECISION_TEXT.replace("D-T-0001", PENDING_DECISION).replace("desk: owner", "desk: architecture")
    .replace(f"decided_by: {OWNER}", "decided_by: billing-lead").replace("status: active", "status: pending-review"),
    f"inbox/helm/processing/{CLAIMED_QUESTION}.md": QUESTION_WITH_TAGS.replace(f"Q-{MODULE}-0001", CLAIMED_QUESTION),
    ".gitignore": ".lock\n",
}


class Door(NamedTuple):
    """A command that writes a record: its call without --bottom-line, the calls it needs first, and how to read the bottom line it left."""

    call: list[str]
    setup: list[list[str]]
    stored: Callable[[Path], object]


class MemoryState(NamedTuple):
    """What a refused write must leave as it was: the memory's last commit and its working tree."""

    head: str
    status: list[str]


def front_matter_value(path: Path, key: str) -> object:
    """A front-matter value as the CLI writes it: plain text, or a JSON-quoted string when it is not plainly safe; None when absent."""
    front_matter = path.read_text().split("---\n", 2)[1]
    line = next((line for line in front_matter.splitlines() if line.startswith(f"{key}: ")), None)
    if line is None:
        return None
    value = line.removeprefix(f"{key}: ")
    return json.loads(value) if value.startswith('"') else value


def record_value(relative: str) -> Callable[[Path], object]:
    return lambda project: front_matter_value(project / MEMORY_FOLDER / relative, "bottom_line")


# Each record path is the id the CLI assigns in DOOR_FILES' memory, worked out by hand.
CREATING_DOORS = {
    "ask": Door(
        ["ask", MODULE, "--question", "Which currency do invoices use?", "--priority", "P2", "--category", "domain"], [],
        record_value(f"inbox/helm/Q-{MODULE}-0003.md"),
    ),
    "decide": Door(
        ["decide", MODULE, "--decided-by", OWNER, "--category", "product", "--statement", "Invoices are sent monthly.", "--source", "Helm chat", "--why", "the owner decided it"],
        [], record_value("decisions/D-T-0002.md"),
    ),
    "recategorise": Door(
        ["recategorise", PENDING_DECISION, "--category", "architecture", "--why", "it shapes the export"], [], record_value("decisions/D-CTO-0002.md"),
    ),
    "escalate": Door(
        ["escalate", MODULE, "--question", CLAIMED_QUESTION, "--reason", "adviser-conflict", "--title", "The count's first year",
         "--recommendation", "Count from the first invoice's year."],
        [], record_value("escalations/E-0001.md"),
    ),
    "act": Door(
        ["act", MODULE, "--kind", "message", "--target", "the billing channel", "--status", "requested"], [],
        record_value(f"modules/{MODULE}/actions/A-{MODULE}-0001.md"),
    ),
    "evidence": Door(
        ["evidence", MODULE, "--criterion", "AC-BIL-1", "--checker", "pytest 8", "--artifact-rev", "1a2b3c4", "--result", "pass"], [],
        record_value(f"modules/{MODULE}/evidence/EV-{MODULE}-0001.md"),
    ),
    "feature --add": Door(
        ["feature", MODULE, "next", "--add", "--iteration", ITERATION, "--title", "Export credit notes", "--why", "the next slice"], [],
        lambda project: feature_of(project, "BIL-003").get("bottom_line"),
    ),
    "verdict no": Door(
        ["verdict", PENDING_DECISION, "no: Invoices are sent weekly.", "--source", "Helm chat 2026-12-22"], [["digest", "build"]],
        record_value("decisions/D-T-0002.md"),
    ),
}
QUESTION_REVISION = ["ask", MODULE, CLAIMED_QUESTION, "--question", TITLE]
FEATURE_UPDATE = ["feature", MODULE, "BIL-001"]
# Writes to an existing record, with no decision: the question in DOOR_FILES keeps its text and gets a bottom line.
UPDATE_DOORS = {
    "ask <Q-id>": Door(QUESTION_REVISION, [], record_value(f"inbox/helm/processing/{CLAIMED_QUESTION}.md")),
    "feature <id>": Door(FEATURE_UPDATE, [], lambda project: feature_of(project, "BIL-001").get("bottom_line")),
}


@pytest.fixture
def door_project(tmp_path: Path, git_environ: dict[str, str]) -> Path:
    return harness_project(tmp_path, git_environ, memory_files(DOOR_FILES))


def prepared(project: Path, environ: Mapping[str, str], door: Door) -> None:
    for call in door.setup:
        ran = run_harness(project, environ, call)
        assert ran.exit_code == 0, ran


def memory_state(project: Path, environ: Mapping[str, str]) -> MemoryState:
    memory = project / MEMORY_FOLDER
    return MemoryState(git_lines(memory, environ, "rev-parse", "HEAD")[0], git_lines(memory, environ, "status", "--porcelain", "--untracked-files=all"))


@pytest.mark.parametrize("door", CREATING_DOORS.values(), ids=CREATING_DOORS.keys())
def test_new_record__when_written_without_a_bottom_line__then_it_is_refused_naming_the_flag_and_nothing_is_written(
    door_project, git_environ, door
):
    prepared(door_project, git_environ, door)
    before = memory_state(door_project, git_environ)

    refused = run_harness(door_project, git_environ, door.call)

    assert refused.exit_code == 1, refused
    assert "--bottom-line is missing" in refused.stderr, refused.stderr
    assert memory_state(door_project, git_environ) == before


@pytest.mark.parametrize(
    ("call", "named"),
    [
        pytest.param([*CREATING_DOORS["ask"].call, "--bottom-line", ""], ["--bottom-line is empty", "at most 300 characters"], id="empty on a new question"),
        pytest.param(
            [*CREATING_DOORS["feature --add"].call, "--bottom-line", "x" * 301], ["--bottom-line is 301 characters", "at most 300 characters"],
            id="301 characters on a new feature",
        ),
        pytest.param(
            [*QUESTION_REVISION, "--bottom-line", "One. Two. Three. Four."], ["--bottom-line has 4 sentences", "1 to 3 sentences"],
            id="four sentences on a question's revision",
        ),
        pytest.param([*FEATURE_UPDATE, "--bottom-line", "..."], ["--bottom-line has no words", "1 to 3 sentences"], id="no words on an existing feature"),
    ],
)
def test_bottom_line__when_it_does_not_fit__then_the_write_is_refused_naming_what_is_wrong_and_nothing_is_written(
    door_project, git_environ, call, named
):
    before = memory_state(door_project, git_environ)

    refused = run_harness(door_project, git_environ, call)

    assert refused.exit_code == 1, refused
    assert all(part in refused.stderr for part in named), refused.stderr
    assert memory_state(door_project, git_environ) == before


def test_verdict_ok__when_given_a_bottom_line__then_it_is_refused_because_it_writes_no_decision_and_nothing_is_written(door_project, git_environ):
    before = memory_state(door_project, git_environ)

    refused = run_harness(door_project, git_environ, ["verdict", PENDING_DECISION, "ok", "--source", "Helm chat 2026-12-22", "--bottom-line", OTHER])

    assert refused.exit_code == 1, refused
    assert "`ok` writes no new decision" in refused.stderr and "--bottom-line" in refused.stderr, refused.stderr
    assert memory_state(door_project, git_environ) == before


@pytest.mark.parametrize("door", [*CREATING_DOORS.values(), *UPDATE_DOORS.values()], ids=[*CREATING_DOORS, *UPDATE_DOORS])
def test_bottom_line__when_a_write_is_given_one__then_its_record_holds_it_folded_to_one_line(door_project, git_environ, door):
    prepared(door_project, git_environ, door)

    written = run_harness(door_project, git_environ, [*door.call, "--bottom-line", GIVEN])

    assert written.exit_code == 0, written
    assert door.stored(door_project) == FOLDED


def test_open_question__when_claimed_and_then_answered_in_part__then_it_keeps_its_bottom_line(door_project, git_environ):
    calls = [
        [*CREATING_DOORS["ask"].call, "--bottom-line", GIVEN],
        ["claim", f"Q-{MODULE}-0003", "--why", "Helm takes it"],
        ["answer", f"Q-{MODULE}-0003", "--answer", "Monthly, for now.", "--answered-by", OWNER, "--partial", "--why", "part of it is settled"],
    ]
    for call in calls:
        ran = run_harness(door_project, git_environ, call)
        assert ran.exit_code == 0, ran

    assert front_matter_value(door_project / MEMORY_FOLDER / f"inbox/helm/Q-{MODULE}-0003.md", "bottom_line") == FOLDED
