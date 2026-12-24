"""What a record went through before its thread file held it, worked out from git and from the other records each time it is read.

Nothing is copied and nothing is written: a change of state is the commit that made it, and an answer is the note or the decision that
holds its words. What cannot be read of it is one `error` line in the harness's own name, and the rest stands."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import NamedTuple

from harness_core.conversations.models import OWNER_AUTHOR, SESSION_AUTHOR, STATUS_KIND, PickedOption, ShownAuthor, ShownEntry
from harness_core.conversations.rules import MODULE_RECORD_FOLDERS, MODULE_RECORD_ID
from harness_core.conversations.standing import StandingReader, written_at
from harness_core.memory.commit_message import STATUS_MOVE
from harness_core.memory.git import WITH_FILES, blobs_of, pane_commits, run_git
from harness_core.memory.models import PaneCommit, RecordFile
from harness_core.memory.repository import (
    DECISION_ID_PATTERN,
    ESCALATION_ID_PATTERN,
    QUESTION_ID_PATTERN,
    ROADMAP_FILE_NAME,
    Memory,
    parse_record_text,
    read_record,
    universal_newlines,
)
from harness_core.project import OWNER, OWNER_AUTHOR_PREFIX, OWNER_NAME, person_name
from harness_core.records.models import PANE_RECORDER, SETTLED_ACTION_STATUSES
from harness_core.records.repository import answered_note
from harness_core.records.rules import DEFAULT_AUTHOR_PREFIX, HELM_MODULE, INFERRED_PREFIX, PARTIAL_LINE_PATTERN, labelled_option, lettered_options, unmarked_option
from harness_core.text import as_list, refuse

HARNESS_AUTHOR = ShownAuthor(kind=SESSION_AUTHOR, label="harness", agent=False)
BY_HAND = "a commit by hand"
FIRST_FEATURE_STATUS = "pending"
SHORT_SHA_LENGTH = 9
QUOTED_VALUE = re.compile(r'"(?:[^"\\]|\\.)*(?:"|$)')  # as `yaml_value` quotes one, left open where the subject was cut inside it
FEATURE_COMMIT = re.compile(r"[^:]+: (\S+) (feature|status|checklist) — (.*)")
FEATURE_MOVE = re.compile(r"(?:^|\bstatus )([\w-]+) → ([\w-]+)(?=,|$)")  # a subject that was cut inside a state says nothing
BOUND_ANSWER = re.compile(r"→ (?:answers|approves) ([EQ]-[\w-]+)[^()]*\(rec:[0-9a-f]+\)(?:: )?(.*)", re.DOTALL)
# "A, but shorter", or "E-0004 A" as a chat has it; "A, B and C are wrong" chooses none
CHOSEN_LETTER = re.compile(r"(?:(?P<of>[A-Z]+-[\w-]+|[0-9]{4})(?::\s*|\s+))?(?P<letter>[A-Z])(?=[.:]|[,;]\s(?![A-Z]\b)|\s*$)")
GIVEN_VERDICT = re.compile(r"(\S+) (ok|no|clarify)\b")
VERDICTS = {"ok": "confirm", "no": "reject", "clarify": "clarify"}
NOT_SHOWN = "{what} cannot be shown in full: {problem}"
OUTCOME_OF = re.compile(rb"^outcome_of: (\S+)", re.MULTILINE)
UNSAID_MOVE = "{record_id} went from {before} to {after}, and no commit says so"


class Version(NamedTuple):
    """The record as one commit left it, None when that cannot be read, and the state it was in before."""

    commit: PaneCommit
    record: RecordFile | None
    before: str | None


def utc_time(committed_at: str) -> str:
    """A commit's own time in the form a thread line has."""
    return datetime.fromisoformat(committed_at).astimezone(UTC).isoformat().replace("+00:00", "Z")


def move_text(before: str | None, after: str) -> str:
    return STATUS_MOVE.format(from_status=before, to_status=after) if before else after


def writer_of(commit: PaneCommit) -> ShownAuthor:
    """The owner only for a real write of the control plane; a commit that only names its channel is a session's. A commit that names
    its writer came from the command line, so an agent's unless it names a person."""
    if commit.is_pane_write:
        return ShownAuthor(kind=OWNER_AUTHOR, label=OWNER_NAME, agent=False)
    return ShownAuthor(kind=SESSION_AUTHOR, label=commit.written_by or BY_HAND, agent=is_agent(commit.written_by))


def is_agent(name: object) -> bool:
    """A name with no `human:` before it is an agent's; no name at all is a hand's."""
    return bool(name) and not str(name).startswith(OWNER_AUTHOR_PREFIX)


def speaker(name: object, recorder: object) -> ShownAuthor:
    """Whose words a record holds, and who wrote a person's down when they did not do it in the control plane."""
    if str(name).strip().casefold().startswith((DEFAULT_AUTHOR_PREFIX, INFERRED_PREFIX)):  # Helm's words, whoever recorded them
        name = HELM_MODULE
    is_person = str(name).startswith(OWNER_AUTHOR_PREFIX)
    label = person_name(str(name)) if is_person else str(name or BY_HAND)
    label = f"{label} · written by {recorder or BY_HAND}" if is_person and recorder != PANE_RECORDER else label
    return ShownAuthor(kind=OWNER_AUTHOR if name == OWNER else SESSION_AUTHOR, label=label, agent=is_agent(name))


def question_of(record: RecordFile) -> str:
    """The question an escalation puts to the owner, or the question itself."""
    return str(record.fields.get("question") or record.record_id)


class PastReader:
    """Reads the past of one record. Inside one commit the words come first and then the state they caused."""

    def __init__(self, memory: Memory, repo_root: Path, record_id: str, module: str, thread: Path, lines: Sequence[ShownEntry]) -> None:
        self.memory, self.repo_root, self.record_id, self.module = memory, repo_root, record_id, module
        self.thread, self.lines = self.in_repo(thread), lines
        self.reader = StandingReader(memory)
        self.past: list[ShownEntry] = []

    def in_repo(self, path: Path) -> str:
        return (self.memory.root.resolve().relative_to(self.repo_root) / self.memory.relative(path)).as_posix()

    def entries(self) -> list[ShownEntry]:
        patterns = ((QUESTION_ID_PATTERN, self.of_question), (ESCALATION_ID_PATTERN, self.of_escalation), (DECISION_ID_PATTERN, self.of_decision), (MODULE_RECORD_ID, self.of_module_record))
        next((read_past for id_pattern, read_past in patterns if id_pattern.fullmatch(self.record_id)), self.of_feature)()
        return self.past

    def add(self, entry_id: str, at: str, author: ShownAuthor, text: str, source: str, **more: object) -> None:
        self.past.append(ShownEntry(id=entry_id, at=at, author=author, entry_kind=entry_id.partition(":")[0], text=text, source=source, **more))

    def add_from(self, commit: PaneCommit, name: str, author: ShownAuthor, text: str, source: str = "", at: str = "", **more: object) -> None:
        self.add(f"{name}:{commit.sha}", at or utc_time(commit.committed_at), author, text, source or f"commit {commit.sha}", **more)

    def add_problems(self, commit: PaneCommit, name: str, what: str, problems: list[str]) -> None:
        if problems:
            self.add_from(commit, f"error:{name}", HARNESS_AUTHOR, NOT_SHOWN.format(what=what.format(commit=commit.sha[:SHORT_SHA_LENGTH]), problem="; ".join(problems)))

    def add_move(self, commit: PaneCommit, before: str | None, after: str) -> None:
        """A commit that wrote the same move into the thread has it there."""
        move = move_text(before, after)
        if self.thread not in commit.files or move not in (line.text for line in self.lines if line.entry_kind == STATUS_KIND):
            self.add_from(commit, STATUS_KIND, writer_of(commit), move, before=before, after=after)

    def versions(self, *paths: Path) -> Iterator[Version]:
        """Each version git holds of the record, oldest first, wherever it stood. Its change of state is added after the caller has added the words."""
        held = {self.in_repo(path): path for path in reversed(paths)}
        commits = [commit for commit in pane_commits(self.repo_root, *WITH_FILES, "--", *held, self.thread, every_channel=True) if held.keys() & commit.files.keys()]
        names = [next(name for name in held if name in commit.files) for commit in commits]
        before = None
        for commit, name, blob in zip(commits, names, blobs_of(self.repo_root, [commit.files[name] for commit, name in zip(commits, names, strict=True)]), strict=True):
            problems: list[str] = []
            record = version_in(held[name], blob, problems)
            self.add_problems(commit, "version", f"{self.memory.relative(held[name])} as commit {{commit}} left it", problems)
            yield Version(commit, record, before)
            if record and (after := str(record.fields["status"])) != before:
                self.add_move(commit, before, after)
                before = after

    def of_question(self) -> None:
        noted, was_answered = Counter(), False
        for commit, question, before in self.versions(*(folder / f"{self.record_id}.md" for folder in self.memory.question_dirs)):
            if question is None:
                continue
            notes = Counter(PARTIAL_LINE_PATTERN.findall(question.section("Partial answer")))
            if gained := list((notes - noted).elements()):
                people = {name for name, _ in gained}
                said = [words if len(people) == 1 else f"{speaker(name, PANE_RECORDER).label}: {words}" for name, words in gained]
                self.add_from(commit, "note", speaker(min(people - {OWNER}, default=OWNER), question.fields.get("recorded_by")), "\n".join(said))
            noted = notes
            if question.fields["status"] == "answered" != before:
                problems: list[str] = []
                note = self.reader.read(partial(answered_note, self.memory, self.record_id), problems, f"{self.record_id}.answered.md")
                if note is None and not problems:
                    problems.append(f"{self.record_id}.answered.md is not in the memory")
                decision_id = str(note.fields.get("decision")) if note else None
                if note and was_answered:  # a second answer writes no note: its words are the decision's that stood by then
                    decision_id = self.reader.read(partial(self.decision_in_force, decision_id, utc_time(commit.committed_at)), problems, decision_id)
                self.add_answer(commit, question, decision_id, note, problems)
                was_answered = True

    def successor_of(self, decision: RecordFile) -> RecordFile | None:
        replaced_by = as_list(decision.fields.get("superseded_by"))[-1:]
        return self.memory.require_decision(replaced_by[0]) if replaced_by else None

    def decision_in_force(self, decision_id: str, at: str) -> str:
        """The decision that had replaced this one by then, or this one."""
        decision, passed = self.memory.require_decision(decision_id), set()
        while (successor := self.successor_of(decision)) and written_at(successor) <= at and successor.record_id not in passed:
            decision = successor
            passed.add(decision.record_id)
        return decision.record_id

    def add_answer(self, commit: PaneCommit, asked: RecordFile | None, decision_id: str | None, note: RecordFile | None, problems: list[str]) -> None:
        """The words stand in the answer note when it rests on this decision, else in the decision's own statement."""
        decision = self.reader.read(partial(self.memory.require_decision, decision_id), problems, decision_id) if decision_id is not None else None
        statement = decision.section("Decision") if decision else ""
        from_note = note is not None and note.fields.get("decision") == decision_id
        if holder := note if from_note else decision:
            words = holder.body.strip() if from_note else statement
            author = speaker(holder.fields.get("answered_by" if from_note else "decided_by"), holder.fields.get("recorded_by"))
            picked = self.picked(asked, decision_id, statement, words, problems) if asked else None
            self.add_from(commit, "answer", author, words, self.memory.relative(holder.path), picked=picked, decision=decision_id)
        self.add_problems(commit, "answer", "the answer of commit {commit}", problems)

    def offering(self, record_id: str, asked: RecordFile, problems: list[str]) -> RecordFile | None:
        """The record an answer names, when it is the asked question or its escalation; a decision may have been given for another one."""
        named = asked if record_id == asked.record_id else self.reader.read(lambda: self.memory.escalation(record_id) or self.memory.question(record_id), problems, record_id)
        return named if named and question_of(named) == question_of(asked) else None

    def picked(self, asked: RecordFile, decision_id: str, statement: str, words: str, problems: list[str]) -> PickedOption | None:
        """The option whose letter opens the text after the rec tag, else the answer, when the record the answer was bound to offers it. In doubt
        none: the words say it themselves."""
        bound, escalated = BOUND_ANSWER.search(statement), self.memory.outbox_dir(self.module) / f"{asked.record_id}.escalated.md"
        offered = self.offering(bound.group(1), asked, problems) if bound else None
        after_tag = bound.group(2) if offered else ""
        if offered is None and escalated.exists() and (note := self.reader.read(partial(read_record, escalated), problems, escalated.name)):
            escalation = self.offering(str(note.fields.get("escalation")), asked, problems)
            # This answer replied to the escalation only when its decision closed it: a later or an earlier one asked something else.
            offered = escalation if escalation and escalation.fields.get("decision") == decision_id else None
        bound_record, question_id = offered or asked, question_of(asked)
        options = {} if problems else lettered_options(bound_record)
        own = [f"-{record_id}" for record_id in (question_id, bound_record.record_id)]
        for chosen in filter(None, (CHOSEN_LETTER.match(unmarked_option(text)) for text in (after_tag, words))):
            # An escalation may word a letter differently from its question, so the question's own id does not say which words were chosen.
            if chosen["of"] == question_id != bound_record.record_id:
                return None
            if chosen["letter"] in options and (chosen["of"] is None or any(record_id.endswith(f"-{chosen['of']}") for record_id in own)):
                return PickedOption(letter=chosen["letter"], text=labelled_option(options[chosen["letter"]]).words)
        return None

    def of_escalation(self) -> None:
        for commit, escalation, before in self.versions(self.memory.escalations_dir / f"{self.record_id}.md"):
            if escalation and escalation.fields["status"] == "closed" != before:
                question_id, problems = str(escalation.fields.get("question")), []
                note = self.reader.read(partial(answered_note, self.memory, question_id), problems, f"{question_id}.answered.md")
                self.add_answer(commit, escalation, str(escalation.fields.get("decision")), note, problems)

    def of_decision(self) -> None:
        path = self.memory.decisions_dir / f"{self.record_id}.md"
        for commit, _, _ in self.versions(path):
            if (given := GIVEN_VERDICT.match(commit.verdict)) and given.group(1) == self.record_id:
                word, writer, problems = given.group(2), writer_of(commit), []
                author = writer if writer.kind == OWNER_AUTHOR else ShownAuthor(kind=OWNER_AUTHOR, label=f"{OWNER_NAME} · written by {writer.label}", agent=False)
                successor = self.reader.read(lambda: self.successor_of(read_record(path)), problems, "the decision that replaced it") if word != "ok" else None
                text, source = (successor.section("Decision"), self.memory.relative(successor.path)) if successor else (word, "")
                confirmed_at = next((line.at for line in self.lines if line.after == "active"), "")  # an ok's line is written before its commit
                self.add_from(commit, "verdict", author, text, source, confirmed_at, verdict=VERDICTS[word], decision=successor.record_id if successor else None)
                self.add_problems(commit, "verdict", "the verdict of commit {commit}", problems)

    def of_feature(self) -> None:
        for commit in pane_commits(self.repo_root, *WITH_FILES, "--fixed-strings", f"--grep=: {self.record_id} ", every_channel=True):
            named = FEATURE_COMMIT.match(commit.subject)
            if named is None or named.group(1) != self.record_id:
                continue
            _, step, summary = named.groups()
            if step == "checklist":
                self.add_answer(commit, None, Path(*commit.records).stem, None, [])
            elif summary.startswith("add: "):
                self.add_move(commit, None, FIRST_FEATURE_STATUS)
            elif move := FEATURE_MOVE.search(commit.status_move or QUOTED_VALUE.sub("", summary)):
                self.add_move(commit, *move.groups())
        self.add_unsaid_moves()

    def add_unsaid_moves(self) -> None:
        """Each move must begin where the last one ended, and the last end where the roadmap stands: a gap is told, never passed over.
        A feature that no command added has no known first state, so its chain begins at its first move."""
        known, moves, self.past = None, sorted([*self.past, *self.lines], key=lambda entry: entry.at), []
        for entry in moves:
            if known and entry.after and entry.before != known:
                text = UNSAID_MOVE.format(record_id=self.record_id, before=known, after=entry.before)
                self.add(f"error:move:{entry.id.rpartition(':')[2]}", entry.at, HARNESS_AUTHOR, text, entry.source)
            known = entry.after or known
            self.past += [] if entry in self.lines else [entry]
        now = str(self.memory.roadmap(self.module).feature(self.record_id).get("status"))
        if known and now != known:
            newest = utc_time(run_git(self.repo_root, "log", "-1", "--format=%cI", "HEAD").strip())  # it speaks of now
            text = UNSAID_MOVE.format(record_id=self.record_id, before=known, after=now)
            self.add(f"error:now:{self.record_id}", newest, HARNESS_AUTHOR, text, f"modules/{self.module}/{ROADMAP_FILE_NAME}")

    def of_module_record(self) -> None:
        """An action's own state, then each outcome in turn, to the last. Evidence has no state."""
        if self.record_id.startswith("EV-"):
            return
        folder, problems, before = self.memory.module_dir(self.module) / MODULE_RECORD_FOLDERS["A"], [], None
        action = own = self.reader.read(partial(read_record, folder / f"{self.record_id}.md"), problems, self.record_id)
        if own is None:
            raise refuse(problems[0])
        # Every other file may be the outcome of an action that has not ended, so all are read, once. A file names one action, so only a circle leads back to this one.
        others = [] if own.fields.get("status") in SETTLED_ACTION_STATUSES else [path for path in self.reader.listed(folder, "A-*.md") if path != own.path]
        named = {path: OUTCOME_OF.search(self.reader.read(path.read_bytes, problems, path.name) or b"") for path in reversed(others)}
        endings = {found.group(1).decode(errors="replace"): path for path, found in named.items() if found}
        while action:
            after, author = str(action.fields.get("status")), speaker(action.fields.get("recorded_by"), PANE_RECORDER)
            self.add(f"{STATUS_KIND}:{action.path.stem}", written_at(action), author, move_text(before, after), self.memory.relative(action.path), before=before, after=after)
            before, ending = after, endings.get(action.path.stem)
            action = self.reader.read(partial(read_record, ending), problems, ending.name) if ending else None
        if problems:
            self.add(f"error:outcome:{self.record_id}", written_at(own), HARNESS_AUTHOR, NOT_SHOWN.format(what="how it ended", problem="; ".join(problems)), self.memory.relative(folder))


def version_in(path: Path, blob: bytes | None, problems: list[str]) -> RecordFile | None:
    try:
        if blob is None:
            raise ValueError("git does not have it any more")
        record = parse_record_text(path, universal_newlines(blob.decode()))
        if not isinstance(record.record_id, str):
            raise ValueError("its id is not text")
        if not record.fields.get("status"):
            raise ValueError("it has no status")
        return record
    except ValueError as failure:
        problems.append(str(failure))
        return None
