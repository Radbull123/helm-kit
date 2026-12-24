"""What each record's own state says of its turn, before any line of a thread is read."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from functools import cached_property, partial
from pathlib import Path
from typing import get_args

from harness_core.conversations.models import Standing, Turn
from harness_core.conversations.rules import MODULE_RECORD_FOLDERS, MODULE_RECORD_ID, NO_RECORD, UNREADABLE_RECORD
from harness_core.memory.models import RecordFile
from harness_core.memory.repository import (
    DECISION_ID_PATTERN,
    ESCALATION_ID_PATTERN,
    FEATURE_STATUSES,
    OPEN_FEATURE_STATUSES,
    PROPOSED_FIELD,
    QUESTION_ID_PATTERN,
    ROADMAP_FILE_NAME,
    Memory,
)
from harness_core.records.models import (
    AUTHORIZATION_KIND,
    LEAD_ANSWER_FIELD,
    OPEN_ESCALATION_STATUS,
    OPEN_QUESTION_STATUSES,
    OWNER_ONLY_TAG,
    TASTE_TAG,
    DecisionStatus,
    EscalationStatus,
)
from harness_core.records.repository import answered_note
from harness_core.records.rules import HELM_MODULE, normalised_tags, question_team
from harness_core.text import as_list, refuse

OWNER_TAGS = {"owner", OWNER_ONLY_TAG, TASTE_TAG}


def written_at(record: RecordFile | None) -> str:
    return str(record.fields.get("recorded_at") or "") if record is not None else ""


def stands(whose: str, record_id: str, state: object, problems: Sequence[str] = (), **moment: object) -> Standing:
    """`moment` is what Standing says of the thread; unless it names others, only the record's own lines count."""
    turn = Turn(whose=whose, record=record_id, state=None if state is None else str(state), problem="; ".join(problems) or None)
    return Standing(**{"turn": turn, "threads": (record_id,), **moment})


def are_objects(held: object) -> bool:
    return isinstance(held, list) and all(isinstance(item, dict) for item in held)


class StandingReader:
    """Reads what each record's own state says of its turn. The escalations and the roadmaps are read once for a whole list."""

    def __init__(self, memory: Memory) -> None:
        self.memory = memory
        self.unread_escalations: list[str] = []
        self.unread_roadmaps: dict[str, str] = {}  # by the file's path inside the memory, since nobody can tell its features' ids

    def read[Found](self, find: Callable[[], Found], problems: list[str], name: str) -> Found | None:
        """What `find` gives; when it cannot be read, None and one more problem that names it, by its path inside the memory."""
        try:
            return find()
        except SystemExit as refusal:
            problem = str(refusal).removeprefix("refused: ")
        except (OSError, ValueError) as failure:
            problem = UNREADABLE_RECORD.format(record_id=name, failure=failure)
        problems.append(problem.replace(f"{self.memory.root}/", ""))
        return None

    def listed(self, folder: Path, pattern: str) -> list[Path]:
        """What a folder holds, none when there is no such folder. One that cannot be listed refuses the whole answer: a record that
        waits in it could not even be named."""
        try:
            return sorted(path for path in folder.iterdir() if path.match(pattern))
        except (FileNotFoundError, NotADirectoryError):
            return []
        except OSError as failure:
            # The control plane shows this to the owner as it is, so it names no path outside the memory.
            raise refuse(f"the folder {self.memory.relative(folder)} cannot be read ({failure.strerror}), so nobody can say what waits in it; make it readable by the user the harness runs as") from None

    def in_modules(self, folder: str, pattern: str) -> list[Path]:
        return [path for module_dir in self.listed(self.memory.root / "modules", "*") for path in self.listed(module_dir / folder, pattern)]

    @cached_property
    def open_escalations(self) -> dict[str, RecordFile]:
        """The escalations that are not closed, each by its question."""
        paths = self.listed(self.memory.escalations_dir, "E-*.md")
        read = [self.read(partial(self.memory.record, path), self.unread_escalations, path.name) for path in paths]
        return {str(escalation.fields.get("question")): escalation for escalation in read if escalation is not None and escalation.fields.get("status") != "closed"}

    @cached_property
    def features(self) -> dict[str, dict]:
        found: dict[str, dict] = {}
        for path in self.in_modules("", ROADMAP_FILE_NAME):
            problems: list[str] = []
            held = self.read(partial(self.features_of, path.parent.name), problems, self.memory.relative(path)) or []
            found |= {str(feature.get("id")): feature for feature in held}
            self.unread_roadmaps |= {self.memory.relative(path): problem for problem in problems}
        return found

    def features_of(self, module: str) -> list[dict]:
        """Valid JSON may still hold anything, so what the turn reads of it is checked here, once."""
        features = self.memory.roadmap(module).features
        if not (are_objects(features) and all(are_objects(feature.get(PROPOSED_FIELD) or []) for feature in features)):
            raise ValueError(f"its features, or the {PROPOSED_FIELD} of one, are not a list of objects")
        return features

    def module_record(self, record_id: str) -> RecordFile | None:
        prefix, module = MODULE_RECORD_ID.fullmatch(record_id).groups()
        path = self.memory.module_dir(module) / MODULE_RECORD_FOLDERS[prefix] / f"{record_id}.md"
        return self.memory.record(path) if path.is_file() else None

    def every_id(self, held: Iterable[str]) -> list[str]:
        """What stands for each record of the memory: the id its file name gives, a feature's id, and the path of a roadmap that cannot
        be read. Evidence and actions count only when they are among `held`, the ids that have a thread: nothing else can give them a turn."""
        folders = [*((folder, "Q-*.md") for folder in self.memory.question_dirs), (self.memory.escalations_dir, "E-*.md"), (self.memory.decisions_dir, "D-*.md")]
        without_file = [*self.features, *self.unread_roadmaps, *(record_id for record_id in held if MODULE_RECORD_ID.fullmatch(record_id))]
        paths = [path for folder, pattern in folders for path in self.listed(folder, pattern)]
        return without_file + [path.stem for path in paths]

    def of(self, record_id: str) -> Standing:
        """A record that memory does not hold, or that cannot be read, is nobody's, and git is not asked for its thread."""
        problems: list[str] = []
        unknown = NO_RECORD.format(record_id=record_id)
        for id_pattern, find, standing_of in (
            (QUESTION_ID_PATTERN, self.memory.question, self.of_question),
            (ESCALATION_ID_PATTERN, self.memory.escalation, self.of_escalation),
            (DECISION_ID_PATTERN, self.memory.decision, self.of_decision),
            (MODULE_RECORD_ID, self.module_record, lambda module_record_id, _: stands("nobody", module_record_id, None)),
        ):
            if id_pattern.fullmatch(record_id):
                record = self.read(partial(find, record_id), problems, record_id)
                if record is not None and record.record_id == record_id:
                    return standing_of(record_id, record)
                return stands("nobody", record_id, None, problems or [f"the file of {record_id} says that its id is {record.record_id}; make the two agree" if record else unknown], threads=())
        if record_id in self.features:
            return self.of_feature(record_id, self.features[record_id])
        unread = self.unread_roadmaps.get(record_id)
        return stands("nobody", record_id, None, [unread] if unread else [unknown, *self.unread_roadmaps.values()], threads=())

    def of_question(self, question_id: str, question: RecordFile) -> Standing:
        """An open question is the owner's while an escalation, or an answer that needs their ok, puts it to them, and when it was theirs from the start."""
        fields, status = question.fields, question.fields.get("status")
        if status == "answered":
            return stands("nobody", question_id, status, since=written_at(question))
        if status not in OPEN_QUESTION_STATUSES:
            return unknown_state(question_id, status)
        escalation, problems = self.open_escalations.get(question_id), [*self.unread_escalations]
        held_by = fields.get(LEAD_ANSWER_FIELD)
        decision = self.read(partial(self.memory.require_decision, str(held_by)), problems, f"decisions/{held_by}.md") if held_by and not escalation else None
        if put_by := escalation or decision:
            return stands("owner", put_by.path.stem, put_by.fields.get("status"), problems, threads=(question_id, put_by.path.stem), since=written_at(put_by), open_question=True)
        is_owners = held_by or fields.get("kind") == AUTHORIZATION_KIND or question_team(question_id) == HELM_MODULE or OWNER_TAGS & normalised_tags(fields)
        note = self.read(partial(answered_note, self.memory, question_id), problems, f"{question_id}.answered.md")
        reopened_after = str(note.fields.get("answered_at") or "") if note else ""  # a question reopened before a reopening had its line
        return stands("owner" if is_owners else "agent", question_id, status, problems, since=reopened_after, since_last_move=True, open_question=True)

    def of_escalation(self, escalation_id: str, escalation: RecordFile) -> Standing:
        status, question_id, problems = escalation.fields.get("status"), str(escalation.fields.get("question")), []
        if status == OPEN_ESCALATION_STATUS:
            return stands("owner", escalation_id, status, threads=(escalation_id, question_id) if question_team(question_id) else (escalation_id,), since=written_at(escalation))
        if status not in get_args(EscalationStatus):
            return unknown_state(escalation_id, status)
        closed_by = escalation.fields.get("decision")
        decision = self.read(partial(self.memory.require_decision, str(closed_by)), problems, f"decisions/{closed_by}.md")
        return stands("nobody", escalation_id, status, problems, since=written_at(decision))

    def of_decision(self, decision_id: str, decision: RecordFile) -> Standing:
        status, question_id, problems = decision.fields.get("status"), str(decision.fields.get("question")), []
        if status == "pending-review":
            question = self.read(partial(self.memory.question, question_id), problems, question_id) if question_team(question_id) else None
            holds = question is not None and question.fields.get(LEAD_ANSWER_FIELD) == decision_id
            return stands("owner", decision_id, status, problems, threads=(decision_id, question_id) if holds else (decision_id,), since=written_at(decision))
        if status not in get_args(DecisionStatus):
            return unknown_state(decision_id, status)
        replaced_by = as_list(decision.fields.get("superseded_by"))[-1:]
        successor = self.read(partial(self.memory.require_decision, replaced_by[0]), problems, f"decisions/{replaced_by[0]}.md") if replaced_by else None
        return stands("nobody", decision_id, status, problems, since=written_at(successor), since_last_move=not replaced_by)

    def of_feature(self, feature_id: str, feature: dict) -> Standing:
        status, problems = feature.get("status"), []
        proposed_by = sorted({str(waiting.get("question")) for waiting in feature.get(PROPOSED_FIELD) or []})
        if proposed_by:
            read = [self.read(partial(self.memory.require_question, question_id), problems, question_id) for question_id in proposed_by]
            newest = max(filter(None, read), key=written_at, default=None)
            record_id, state = (newest.path.stem, newest.fields.get("status")) if newest else (feature_id, status)
            return stands("owner", record_id, state, problems, threads=(feature_id,), since=written_at(newest))
        if status not in FEATURE_STATUSES:
            return unknown_state(feature_id, status)
        is_open = status in OPEN_FEATURE_STATUSES
        return stands("agent" if is_open else "nobody", feature_id, status, since_last_move=not is_open)


def unknown_state(record_id: str, status: object) -> Standing:
    return stands("nobody", record_id, status, [f"{record_id} is {status}, a state this harness does not know"], threads=())
