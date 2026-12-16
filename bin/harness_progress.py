"""Read-only progress of a feature, computed from the memory's records and the PR states on GitHub: a bar line per feature, a step table, or JSON."""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from functools import cached_property
from pathlib import Path, PurePosixPath
from types import ModuleType

CLI_PATH = Path(__file__).resolve().with_name("harness.py")
CLI_MODULE_NAME = "harness_cli_for_progress"
WORKSPACE_ROOT = Path(__file__).resolve().parent.parent.parent
COMMAND_NAME = "progress"
PROJECT_FILE_PARTS = (".harness", "project.json")
# The project's design folder, `{feature}` standing for the feature id; with no setting the design step is left out.
SETTINGS_KEY = "progress"
DESIGN_DIR_KEY = "design_dir"
FEATURE_PLACEHOLDER = "{feature}"

BAR_CELLS = 24
FILLED_CELL = "█"
EMPTY_CELL = "░"
DONE_MARK = "✅"
RUNNING_MARK = "🔄"
NEXT_MARK = "⏳"
UNKNOWN_MARK = "?"
TABLE_HEADER = "| # | Step | State | Read from |\n|---|---|---|---|"
TABLE_CELL_MAX_CHARS = 120

IN_FLIGHT_STATUSES = ("in_progress", "blocked")
BUILD_STARTED_STATUSES = ("in_progress", "done")
BLOCKED_STATUS = "blocked"
OPEN_QUESTION_STATUSES = ("open", "partial")
# The criterion of the fresh review a feature needs before its PR; the team-start skill writes it word for word.
REVIEW_CRITERION = "review before PR"
PASS_RESULT = "pass"
SUCCEEDED_STATUS = "succeeded"
PULL_KIND_FIRST_WORD = "github"
PULL_KIND_WORD = "pr"
PULL_LINK_FIELDS = ("target", "receipt", "why")
PULL_URL_PATTERN = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/([0-9]+)")

GH_TIMEOUT_SECONDS = 30
TIMEOUT_EXIT_CODE = 124
NOT_RUNNABLE_EXIT_CODE = 127
PULL_REQUEST_FIELDS = "state,isDraft"
OPEN_LIFECYCLE = "OPEN"
MERGED_LIFECYCLE = "MERGED"
LIVE_LIFECYCLES = (OPEN_LIFECYCLE, MERGED_LIFECYCLE)
NO_LIVE_PULL_DETAIL = "no open or merged PR in the action records"
# A step whose other data cannot be read, or a GitHub answer of the wrong shape, shows ?; an unreadable record file refuses, naming the file.
UNREADABLE_DATA_ERRORS = (OSError, ValueError, AttributeError, KeyError, TypeError)


class StepState(Enum):
    DONE = "done"
    NOT_DONE = "not_done"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class StepResult:
    """One step's outcome, the record or state it was read from, and what to do next when it is open."""

    state: StepState
    detail: str
    next_action: str = ""


def done(detail: str) -> StepResult:
    return StepResult(StepState.DONE, detail)


def not_done(detail: str, next_action: str) -> StepResult:
    return StepResult(StepState.NOT_DONE, detail, next_action)


def unknown(detail: str) -> StepResult:
    return StepResult(StepState.UNKNOWN, detail)


@dataclass(frozen=True)
class ReadFailure:
    """Data that could not be read; the step that needed it is unknown, never done."""

    reason: str


@dataclass(frozen=True)
class CommandOutput:
    exit_code: int
    stdout: str
    stderr: str


CommandRunner = Callable[[list[str], float], CommandOutput]


def run_command(argv: list[str], timeout_seconds: float) -> CommandOutput:
    """Arguments go as a list, never through a shell, so text from a record cannot become a command."""
    try:
        completed = subprocess.run(argv, capture_output=True, text=True, timeout=timeout_seconds, check=False, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return CommandOutput(TIMEOUT_EXIT_CODE, "", f"timed out after {timeout_seconds:g} s")
    except OSError as failure:
        return CommandOutput(NOT_RUNNABLE_EXIT_CODE, "", str(failure))
    return CommandOutput(completed.returncode, completed.stdout, completed.stderr)


def first_line(text: str) -> str:
    return text.strip().split("\n", 1)[0].strip()


def as_list(value: object) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def names_feature(text: str, feature_id: str) -> bool:
    """The id stands as a whole id: PROJ-123 is not named by PROJ-1234, XPROJ-123 or ref-PROJ-123."""
    return re.search(rf"(?<![A-Za-z0-9-]){re.escape(feature_id)}(?![0-9])", text) is not None


@dataclass(frozen=True)
class PullRequestRef:
    repo: str
    number: int

    @property
    def label(self) -> str:
        return f"#{self.number}"


@dataclass(frozen=True)
class PullRequestState:
    ref: PullRequestRef
    lifecycle: str
    is_draft: bool

    @property
    def is_merged(self) -> bool:
        return self.lifecycle == MERGED_LIFECYCLE


def pull_labels(pulls: list[PullRequestState]) -> str:
    return ", ".join(pull.ref.label for pull in pulls)


class GitHub:
    """Answers GitHub questions with read-only commands; the only code that starts a process."""

    def __init__(self, run: CommandRunner) -> None:
        self.run = run

    def read(self, argv: list[str], timeout_seconds: float = GH_TIMEOUT_SECONDS) -> str | ReadFailure:
        output = self.run(argv, timeout_seconds)
        if output.exit_code != 0:
            return ReadFailure(first_line(output.stderr) or f"{Path(argv[0]).name} exited {output.exit_code}")
        return output.stdout

    def read_json(self, argv: list[str]) -> object | ReadFailure:
        printed = self.read(argv)
        if isinstance(printed, ReadFailure):
            return printed
        try:
            return json.loads(printed)
        except json.JSONDecodeError:
            return ReadFailure("gh returned no JSON")

    def pull_request(self, ref: PullRequestRef) -> PullRequestState | ReadFailure:
        answer = self.read_json(["gh", "pr", "view", str(ref.number), "--repo", ref.repo, "--json", PULL_REQUEST_FIELDS])
        if isinstance(answer, ReadFailure):
            return answer
        if not isinstance(answer, dict) or "state" not in answer:
            return ReadFailure(f"gh returned no state for {ref.label}")
        return PullRequestState(ref, answer["state"], bool(answer.get("isDraft")))


class MemoryRecords:
    """Answers record questions about a module's features through the CLI's own readers."""

    def __init__(self, cli: ModuleType, module: str) -> None:
        self.cli = cli
        self.memory = cli.Memory.current()
        self.module = self.memory.require_module(module)
        self.roadmap = self.memory.roadmap(self.module)

    def feature(self, feature_id: str) -> dict:
        feature = self.roadmap.feature(feature_id)
        if feature is None:
            raise self.cli.refuse(f"unknown feature {feature_id} in modules/{self.module}/roadmap.json")
        return feature

    def in_flight_features(self) -> list[dict]:
        return [feature for feature in self.roadmap.features if feature.get("status") in IN_FLIGHT_STATUSES]

    @cached_property
    def evidence(self) -> list:
        return self.memory.module_records(self.module, "evidence")

    @cached_property
    def actions(self) -> list:
        return self.memory.module_records(self.module, "actions")

    @cached_property
    def waiting_questions(self) -> list:
        return [*self.memory.records_in(self.memory.inbox_dir, "Q-"), *self.memory.records_in(self.memory.processing_dir, "Q-")]

    def evidence_for(self, feature_id: str) -> list:
        return [record for record in self.evidence if feature_id in as_list(record.fields.get("feature"))]

    def blocking_question_ids(self, feature: dict) -> list[str]:
        blocked_items = {feature["id"], feature.get("iteration")}
        return [
            question.record_id
            for question in self.waiting_questions
            if question.fields.get("blocking") is True
            and question.fields.get("status") in OPEN_QUESTION_STATUSES
            and blocked_items & set(as_list(question.fields.get("feature")))
        ]

    def pull_request_refs(self, feature_id: str) -> list[PullRequestRef]:
        """An action record has no feature field, so the link is the feature id beside a pull URL in a succeeded PR action."""
        refs: list[PullRequestRef] = []
        for action in self.actions:
            kind_words = str(action.fields.get("kind")).split("-")
            is_pull_action = kind_words[0] == PULL_KIND_FIRST_WORD and PULL_KIND_WORD in kind_words
            linked_text = " ".join(str(action.fields.get(name) or "") for name in PULL_LINK_FIELDS)
            if action.fields.get("status") != SUCCEEDED_STATUS or not is_pull_action or not names_feature(linked_text, feature_id):
                continue
            for repo, number in PULL_URL_PATTERN.findall(linked_text):
                ref = PullRequestRef(repo, int(number))
                if ref not in refs:
                    refs.append(ref)
        return refs

    def completion_problems(self, feature: dict) -> list[str]:
        return self.cli.feature_report(feature, self.evidence).problems()


class FeatureFacts:
    """The facts of one feature, each read at most once however many steps ask."""

    def __init__(self, feature: dict, records: MemoryRecords, github: GitHub, workspace_root: Path, design_dir: str | None) -> None:
        self.feature = feature
        self.records = records
        self.github = github
        self.workspace_root = workspace_root
        self.design_dir = design_dir

    @property
    def feature_id(self) -> str:
        return self.feature["id"]

    @property
    def design_folder(self) -> str:
        """The project's design folder with this feature's id in place of {feature}; asked only when the setting exists."""
        return str(self.design_dir).replace(FEATURE_PLACEHOLDER, self.feature_id)

    @cached_property
    def design_doc(self) -> Path | None:
        folder = self.workspace_root / self.design_folder
        return next(iter(sorted(folder.glob("*.md"))), None) if folder.is_dir() else None

    @cached_property
    def evidence(self) -> list:
        return self.records.evidence_for(self.feature_id)

    @cached_property
    def live_pull_requests(self) -> list[PullRequestState] | ReadFailure:
        """Open and merged PRs; one closed without a merge was replaced and is left out."""
        live: list[PullRequestState] = []
        for ref in self.records.pull_request_refs(self.feature_id):
            pull = self.github.pull_request(ref)
            if isinstance(pull, ReadFailure):
                return pull
            if pull.lifecycle in LIVE_LIFECYCLES:
                live.append(pull)
        return live


Probe = Callable[[FeatureFacts], StepResult]
PullProbe = Callable[[FeatureFacts, list[PullRequestState]], StepResult]


def probe_design(facts: FeatureFacts) -> StepResult:
    if facts.design_doc is None:
        return not_done(f"no design doc under {facts.design_folder.rstrip('/')}/", "write the design doc")
    return done(str(facts.design_doc.relative_to(facts.workspace_root)))


def probe_questions(facts: FeatureFacts) -> StepResult:
    blocking_ids = facts.records.blocking_question_ids(facts.feature)
    if blocking_ids:
        return not_done(f"blocked by {', '.join(blocking_ids)}", "wait for the answer")
    return done("no open blocking question")


def probe_build(facts: FeatureFacts) -> StepResult:
    status = facts.feature.get("status")
    if status in BUILD_STARTED_STATUSES:
        return done(f"status {status}")
    if status == BLOCKED_STATUS and facts.evidence:
        return done(f"status {status}, {len(facts.evidence)} evidence record(s)")
    return not_done(f"status {status}", "start the feature")


def probe_review(facts: FeatureFacts) -> StepResult:
    reviews = [record for record in facts.evidence if REVIEW_CRITERION in str(record.fields.get("criterion"))]
    if not reviews:
        return not_done(f"no \"{REVIEW_CRITERION}\" evidence", "run the fresh review")
    latest = reviews[-1]
    result = latest.fields.get("result")
    if result != PASS_RESULT:
        return not_done(f"{latest.record_id} {result}", "fix the review findings, then review again")
    return done(f"{latest.record_id} {result}")


def with_live_pulls(probe: PullProbe) -> Probe:
    """Every PR step gives the same answer when no live PR can be read, so each probe sees only real PRs."""

    def guarded(facts: FeatureFacts) -> StepResult:
        pulls = facts.live_pull_requests
        if isinstance(pulls, ReadFailure):
            return unknown(pulls.reason)
        if not pulls:
            return not_done(NO_LIVE_PULL_DETAIL, "open the draft PR")
        return probe(facts, pulls)

    return guarded


def probe_pull_draft(facts: FeatureFacts, pulls: list[PullRequestState]) -> StepResult:
    return done(pull_labels(pulls))


def probe_pull_ready(facts: FeatureFacts, pulls: list[PullRequestState]) -> StepResult:
    drafts = [pull for pull in pulls if pull.is_draft and not pull.is_merged]
    if drafts:
        return not_done(f"{pull_labels(drafts)} draft", "mark the PR ready")
    return done(f"{pull_labels(pulls)} ready")


def probe_merged(facts: FeatureFacts, pulls: list[PullRequestState]) -> StepResult:
    unmerged = [pull for pull in pulls if not pull.is_merged]
    if unmerged:
        return not_done(f"{pull_labels(unmerged)} open", "merge the PR")
    return done(f"{pull_labels(pulls)} merged")


def probe_complete(facts: FeatureFacts) -> StepResult:
    problems = facts.records.completion_problems(facts.feature)
    if problems:
        others = f" (+{len(problems) - 1} more)" if len(problems) > 1 else ""
        return not_done(f"{problems[0]}{others}", f"see harness complete {facts.records.module} {facts.feature_id}")
    return done("harness complete passes")


@dataclass(frozen=True)
class Step:
    name: str
    probe: Probe


DESIGN_STEP = Step("design", probe_design)
STEP_TEMPLATE = (
    Step("questions", probe_questions),
    Step("build", probe_build),
    Step("review", probe_review),
    Step("PR draft", with_live_pulls(probe_pull_draft)),
    Step("PR ready", with_live_pulls(probe_pull_ready)),
    Step("merged", with_live_pulls(probe_merged)),
    Step("complete", probe_complete),
)


def steps_for(design_dir: str | None) -> tuple[Step, ...]:
    """The design step counts only where the project names its design folder; nothing guesses one."""
    return STEP_TEMPLATE if design_dir is None else (DESIGN_STEP, *STEP_TEMPLATE)


class ProgressSettingsError(Exception):
    """The progress section of the project file cannot be used; the command refuses, never guesses."""


def design_dir_setting(workspace_root: Path) -> str | None:
    """Read after the CLI has accepted the project file, so the file is one JSON object, or absent."""
    project_file = workspace_root.joinpath(*PROJECT_FILE_PARTS)
    if not project_file.is_file():
        return None
    section = json.loads(project_file.read_text(encoding="utf-8")).get(SETTINGS_KEY, {})
    design_dir = section.get(DESIGN_DIR_KEY) if isinstance(section, dict) else section
    if design_dir is None:
        return None
    is_inside = (
        isinstance(section, dict)
        and isinstance(design_dir, str)
        and design_dir.strip()
        and not design_dir.startswith(("/", "~"))
        and ".." not in PurePosixPath(design_dir).parts
        and "\\" not in design_dir
    )
    if not is_inside:
        raise ProgressSettingsError(
            f"{project_file}: {SETTINGS_KEY} must be an object whose {DESIGN_DIR_KEY} is a folder inside the project, "
            f"for example docs/{FEATURE_PLACEHOLDER}/design, not {section!r}"
        )
    return design_dir


@dataclass(frozen=True)
class StepOutcome:
    number: int
    name: str
    result: StepResult
    mark: str


@dataclass(frozen=True)
class FeatureProgress:
    feature_id: str
    title: str
    status: str
    outcomes: list[StepOutcome]

    @property
    def done_count(self) -> int:
        return sum(1 for outcome in self.outcomes if outcome.result.state is StepState.DONE)

    @property
    def current(self) -> StepOutcome | None:
        """The first step that is not done; the bar line reports it."""
        return next((outcome for outcome in self.outcomes if outcome.result.state is not StepState.DONE), None)


def run_probe(step: Step, facts: FeatureFacts) -> StepResult:
    try:
        return step.probe(facts)
    except UNREADABLE_DATA_ERRORS as failure:
        return unknown(f"cannot read: {first_line(str(failure))}")


def step_marks(results: list[StepResult]) -> list[str]:
    """Done and unknown keep their own mark; the first open step is running and the later ones are next."""
    marks: list[str] = []
    is_running_marked = False
    for result in results:
        if result.state is StepState.DONE:
            marks.append(DONE_MARK)
        elif result.state is StepState.UNKNOWN:
            marks.append(UNKNOWN_MARK)
        else:
            marks.append(NEXT_MARK if is_running_marked else RUNNING_MARK)
            is_running_marked = True
    return marks


def feature_progress(feature: dict, records: MemoryRecords, github: GitHub, workspace_root: Path, design_dir: str | None) -> FeatureProgress:
    facts = FeatureFacts(feature, records, github, workspace_root, design_dir)
    steps = steps_for(design_dir)
    results = [run_probe(step, facts) for step in steps]
    outcomes = [
        StepOutcome(number, step.name, result, mark)
        for number, (step, result, mark) in enumerate(zip(steps, results, step_marks(results), strict=True), start=1)
    ]
    return FeatureProgress(feature["id"], str(feature.get("title")), str(feature.get("status")), outcomes)


def progress_bar(done_count: int, total: int) -> str:
    filled = round(BAR_CELLS * done_count / total)
    return f"[{FILLED_CELL * filled}{EMPTY_CELL * (BAR_CELLS - filled)}]"


def table_cell(text: str) -> str:
    flat = " ".join(text.replace("|", "/").split())
    return flat if len(flat) <= TABLE_CELL_MAX_CHARS else f"{flat[: TABLE_CELL_MAX_CHARS - 1]}…"


def render_line(progress: FeatureProgress) -> str:
    head = f"{progress.feature_id} {progress_bar(progress.done_count, len(progress.outcomes))} {progress.done_count}/{len(progress.outcomes)}"
    current = progress.current
    if current is None:
        return f"{head} · done"
    detail = f"{UNKNOWN_MARK} {current.result.detail}" if current.result.state is StepState.UNKNOWN else current.result.detail
    next_action = f" → {current.result.next_action}" if current.result.next_action else ""
    return f"{head} · {current.name}: {table_cell(detail)}{next_action}"


def render_table(progress: FeatureProgress) -> str:
    rows = [f"| {outcome.number} | {outcome.name} | {outcome.mark} | {table_cell(outcome.result.detail)} |" for outcome in progress.outcomes]
    return "\n".join([TABLE_HEADER, *rows])


def render_json(module: str, progresses: list[FeatureProgress]) -> str:
    features = [
        {
            "id": progress.feature_id,
            "title": progress.title,
            "status": progress.status,
            "done": progress.done_count,
            "total": len(progress.outcomes),
            "bar": progress_bar(progress.done_count, len(progress.outcomes)),
            "line": render_line(progress),
            "steps": [
                {
                    "number": outcome.number,
                    "name": outcome.name,
                    "state": outcome.result.state.value,
                    "mark": outcome.mark,
                    "detail": outcome.result.detail,
                    "next_action": outcome.result.next_action,
                }
                for outcome in progress.outcomes
            ],
        }
        for progress in progresses
    ]
    return json.dumps({"module": module, "features": features}, ensure_ascii=False, indent=1)


def render_text(module: str, progresses: list[FeatureProgress], with_table: bool) -> str:
    if not progresses:
        return f"no feature of {module} is {' or '.join(IN_FLIGHT_STATUSES)}"
    if with_table:
        return "\n\n".join(f"{render_line(progress)}\n\n{render_table(progress)}" for progress in progresses)
    return "\n".join(render_line(progress) for progress in progresses)


def load_cli() -> ModuleType:
    """Importing the CLI must leave no bytecode cache behind: this command writes no file."""
    sys.dont_write_bytecode = True
    module_spec = importlib.util.spec_from_file_location(CLI_MODULE_NAME, CLI_PATH)
    cli = importlib.util.module_from_spec(module_spec)
    sys.modules[CLI_MODULE_NAME] = cli  # @dataclass looks its module up here on Python < 3.13
    module_spec.loader.exec_module(cli)
    return cli


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=f"harness {COMMAND_NAME}",
        description=(
            "Print a feature's progress, computed from records and the PR states on GitHub; writes nothing. A record file that cannot be read stops the command, naming the file; a step whose other data cannot be read prints ? and is not counted. "
            f"The design step is there only when {SETTINGS_KEY}.{DESIGN_DIR_KEY} in {'/'.join(PROJECT_FILE_PARTS)} names the project's design folder."
        ),
    )
    parser.add_argument("module")
    parser.add_argument("feature", nargs="?", help=f"a feature id for the step table; without it, one line per feature that is {' or '.join(IN_FLIGHT_STATUSES)}")
    parser.add_argument("--json", action="store_true", help="print one JSON document with the same facts")
    return parser


def main(argv: list[str], *, run: CommandRunner = run_command, workspace_root: Path = WORKSPACE_ROOT) -> int:
    args = build_parser().parse_args(argv)
    cli = load_cli()
    if cli.PROJECT.problem:
        raise cli.refuse(cli.PROJECT.problem)
    try:
        design_dir = design_dir_setting(workspace_root)
    except ProgressSettingsError as error:
        raise cli.refuse(str(error)) from error
    records = MemoryRecords(cli, args.module)
    github = GitHub(run)
    features = [records.feature(args.feature)] if args.feature else records.in_flight_features()
    progresses = [feature_progress(feature, records, github, workspace_root, design_dir) for feature in features]
    print(render_json(records.module, progresses) if args.json else render_text(records.module, progresses, with_table=bool(args.feature)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
