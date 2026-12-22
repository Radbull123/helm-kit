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

from helm_kit.runner import ToolRunner
from kit.tests.conversation_runs import DECISION_TEXT, ESCALATION_ID, ESCALATION_TEXT, QUESTION_TEXT, TITLE, owner_call_environ, owner_command, record_tag, reply_of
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
LEAD = "billing-lead"
DECIDERS = ["human:bea", "human:cy"]
# Refused calls, each given a bottom line, whose refusal prints commands that write a record; `printed` names them in order.
LEAD_SUPERSEDES_THE_OWNER = ["decide", MODULE, "--decided-by", LEAD, "--category", "domain", "--supersedes", "D-T-0001", "--statement", OTHER]
P2_QUESTION = ["ask", MODULE, "--question", "Which day?", "--priority", "P2", "--category", "domain", "--bottom-line", OTHER]
DEFAULT_BEFORE_THE_SWEEP = [
    "decide", MODULE, "--decided-by", "default:recommended (P2/P3 rule; not shown first)", "--provenance", "observed", "--category", "domain",
    "--question", f"Q-{MODULE}-0003", "--statement", OTHER,
]
FIRST_PRODUCT_CALL = ["decide", MODULE, "--decided-by", DECIDERS[0], "--category", "priority", "--statement", OTHER, "--bottom-line", OTHER]
SECOND_DECIDER_SUPERSEDES = ["decide", MODULE, "--decided-by", DECIDERS[1], "--category", "priority", "--supersedes", "D-P-0001", "--statement", OTHER]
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


@pytest.mark.parametrize(
    ("setup", "refused_call", "printed"),
    [
        pytest.param([], LEAD_SUPERSEDES_THE_OWNER, ["escalate", "ask"], id="an agent against the owner's decision"),
        pytest.param([P2_QUESTION], DEFAULT_BEFORE_THE_SWEEP, ["evidence"], id="a P2 default before the sweep"),
        pytest.param([FIRST_PRODUCT_CALL], SECOND_DECIDER_SUPERSEDES, ["ask"], id="one product decider against another"),
    ],
)
def test_refusal__when_it_prints_a_command_that_writes_a_record__then_the_command_names_the_bottom_line(
    door_project, git_environ, setup, refused_call, printed
):
    settings = door_project / ".harness" / "project.json"
    settings.write_text(json.dumps({**json.loads(settings.read_text()), "product_deciders": DECIDERS}))
    prepared(door_project, git_environ, Door(refused_call, setup, stored=lambda project: None))

    refused = run_harness(door_project, git_environ, [*refused_call, "--bottom-line", OTHER])

    commands = refused.stderr.split("harness ")[1:]
    assert [command.split()[0] for command in commands] == printed, refused.stderr
    assert all("--bottom-line …" in command for command in commands), refused.stderr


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


OWNER_NAME = "Anna"  # how the CLI names OWNER (human:anna) in text, written by hand
OWNER_QUESTION = f"Q-{MODULE}-0001"
WOULD_DO = "Count from the first invoice's year, because every later report agrees with it."  # QUESTION_TEXT's recommendation
BOLD_WOULD_DO = "- **B. Count from the account's opening year.** It matches the ledger."
OPTIONS = "## Options the team sees\n- A. Count from the first invoice's year.\n- B. Count from the account's opening year.\n\n"
UNSPACED_OPTIONS = "## Options the team sees\n- A.Count from 2019.\n- **B.**Count from 2020.\n\n"


def owner_memory(would_do: str, options: str = OPTIONS) -> dict[str, str]:
    """The door memory, its Q-billing-0001 an open question offering options A and B and recommending `would_do`."""
    question = QUESTION_WITH_TAGS.replace("## What the team would do", options + "## What the team would do").replace(WOULD_DO, would_do)
    return memory_files({**DOOR_FILES, f"inbox/helm/{OWNER_QUESTION}.md": question})


ESCALATION_OPTIONS = "## Options\n- A: Count from the first invoice that was sent\n- B: Count from the year the ledger opened\n\n"
ESCALATION_FILE = f"escalations/{ESCALATION_ID}.md"


def escalated_memory(advises: str) -> dict[str, str]:
    """The owner memory with its question claimed and escalated: the open escalation offers its own options and recommends `advises`."""
    files = owner_memory(WOULD_DO)
    files[f"inbox/helm/processing/{OWNER_QUESTION}.md"] = files.pop(f"inbox/helm/{OWNER_QUESTION}.md")
    escalation = ESCALATION_TEXT.replace("## Recommendation", ESCALATION_OPTIONS + "## Recommendation").replace(WOULD_DO, advises)
    return {**files, ESCALATION_FILE: escalation}


def run_owner(project: Path, environ: Mapping[str, str], tokens: list[str]) -> dict:
    """`harness owner` as the control plane starts it, through conversation_runs' own command line and signed environment."""
    replied = reply_of(ToolRunner(dict(environ)).run(owner_command(project, tokens, dry_run=False), cwd=project, extra_environ=owner_call_environ(tokens)))
    assert (replied.result.exit_code, replied.answer.get("status")) == (0, "written"), replied.result
    return replied.answer


@pytest.mark.parametrize(
    ("choice", "files", "expected"),
    [
        pytest.param(["answer", OWNER_QUESTION, "--mode=approve"], owner_memory(WOULD_DO), f"{OWNER_NAME} approved: {WOULD_DO}", id="approve"),
        pytest.param(
            ["answer", OWNER_QUESTION, "--mode=approve"], owner_memory(BOLD_WOULD_DO),
            f"{OWNER_NAME} approved option B: Count from the account's opening year. Count from the account's opening year. It matches the ledger.",
            id="approve a bold-labelled option",
        ),
        pytest.param(
            ["answer", OWNER_QUESTION, "--mode=approve"], owner_memory("A."), f"{OWNER_NAME} approved option A: Count from the first invoice's year.",
            id="approve a recommendation that is only a letter",
        ),
        pytest.param(
            ["answer", OWNER_QUESTION, "--mode=approve"], owner_memory("A, as the later reports do."),
            f"{OWNER_NAME} approved option A: Count from the first invoice's year. as the later reports do.",
            id="approve a letter followed by a comma",
        ),
        pytest.param(
            ["answer", OWNER_QUESTION, "--mode=approve"], escalated_memory("A: it is the smallest change."),
            f"{OWNER_NAME} approved option A: Count from the first invoice that was sent. it is the smallest change.",
            id="approve an escalation's option that the recommendation only gives a reason for",
        ),
        pytest.param(
            ["answer", OWNER_QUESTION, "--mode=approve"], owner_memory("U.S. invoices set the first year."),
            f"{OWNER_NAME} approved: U.S. invoices set the first year.", id="approve prose that opens like a label",
        ),
        pytest.param(
            ["answer", OWNER_QUESTION, "--mode=answer", "--words=A"], owner_memory(WOULD_DO), f"{OWNER_NAME} chose option A: Count from the first invoice's year.",
            id="one option letter",
        ),
        pytest.param(
            ["answer", OWNER_QUESTION, "--mode=answer", "--words=A"], owner_memory(WOULD_DO, UNSPACED_OPTIONS), f"{OWNER_NAME} chose option A: Count from 2019.",
            id="one option letter written with no space after its label",
        ),
        pytest.param(
            ["answer", OWNER_QUESTION, "--mode=answer", "--words=B"], owner_memory(WOULD_DO, UNSPACED_OPTIONS), f"{OWNER_NAME} chose option B: Count from 2020.",
            id="one bold option letter with no space after its label",
        ),
        pytest.param(
            ["answer", OWNER_QUESTION, "--mode=approve"], owner_memory("C: it is the smallest change."),
            f"{OWNER_NAME} approved: C: it is the smallest change.", id="approve a letter the question does not offer",
        ),
        pytest.param(
            ["answer", OWNER_QUESTION, "--mode=approve"], owner_memory("A,B: do both."), f"{OWNER_NAME} approved: A,B: do both.",
            id="approve two letters joined by a comma",
        ),
        pytest.param(
            ["answer", OWNER_QUESTION, "--mode=answer", "--words=Start at 2019, the year the ledger opened."], owner_memory(WOULD_DO),
            f"{OWNER_NAME} answered: Start at 2019, the year the ledger opened.", id="own words",
        ),
        pytest.param(
            ["verdict", PENDING_DECISION, "--verdict=no", "--words=Keep the count at the ledger's first year."], owner_memory(WOULD_DO),
            f"{OWNER_NAME} said no: Keep the count at the ledger's first year.", id="verdict no",
        ),
        pytest.param(
            ["verdict", PENDING_DECISION, "--verdict=clarify", "--words=Count only invoices that were sent."], owner_memory(WOULD_DO),
            f"{OWNER_NAME} narrowed it: Count only invoices that were sent.", id="verdict clarify",
        ),
    ],
)
def test_owner_decision__when_written_from_the_control_plane__then_its_bottom_line_is_made_from_the_owners_choice(
    tmp_path, git_environ, choice, files, expected
):
    project = harness_project(tmp_path, git_environ, files)
    if choice[0] == "verdict":
        built = run_harness(project, git_environ, ["digest", "build"])
        assert built.exit_code == 0, built
    bound_id = ESCALATION_ID if ESCALATION_FILE in files else choice[1]  # an escalated question is signed with its escalation's tag
    tagged = [*choice[:3], f"--rec-tag={record_tag(project, git_environ, bound_id)}", *choice[3:]]

    written = run_owner(project, git_environ, tagged)

    decision_id = next(record["id"] for record in written["records"] if record["step"] in ("decide", "verdict"))
    assert front_matter_value(project / MEMORY_FOLDER / "decisions" / f"{decision_id}.md", "bottom_line") == expected
