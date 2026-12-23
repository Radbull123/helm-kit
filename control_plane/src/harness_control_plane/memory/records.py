"""Turns memory files into Records: roadmap tasks, questions, decisions, escalations, evidence, actions, and answers."""

from __future__ import annotations

import json
import re
from functools import partial
from pathlib import Path
from typing import Any

from harness_control_plane.memory.briefs import BRIEF_KEY, BriefReader, question_module
from harness_control_plane.memory.created import FirstCommits
from harness_control_plane.memory.rectag import own_tag_of
from harness_control_plane.memory.redact import scrub, scrub_value
from harness_control_plane.memory.sources import FileMemo, Source, SourceKind, list_sources
from harness_control_plane.models import FrozenModel
from harness_control_plane.services.memory_port import OWN_SECTION_OF_KIND, AnswerNote, BriefPointer, Kind, Record, Section

FRONT_MATTER_FENCE = "---"
TASK_KEYS = ("iteration", "priority", "depends_on", "decision_refs", "passes_review", "acceptance", "legacy_ids", "labels", "severity",
             "bottom_line")
RECORD_SOURCE_KINDS = ("question", "decision", "escalation", "evidence", "action")
FRONT_LINE = re.compile(r"^([a-z_]+):\s*(.*)$")
STATEMENT_SECTION = OWN_SECTION_OF_KIND["decision"]


class ParsedFile(FrozenModel):
    front: dict[str, Any]
    body: str


class ParsedBody(FrozenModel):
    heading: str
    sections: list[Section]


def scrubbed_or_none(value: object) -> str | None:
    return None if value is None else scrub(str(value))


def quoted_text(value: str) -> str:
    """The text of a value in double quotes as a whole. The CLI writes a quoted value with json.dumps, so its escapes are read
    back the same way; a value that does not decode to text is shown as written between its quotes."""
    try:
        decoded = json.loads(value)
        decoded.encode("utf-8")  # a lone surrogate decodes, and no reply can render it
    except ValueError:  # bad JSON and text UTF-8 cannot encode both raise one
        return value[1:-1]
    return decoded


def parse_value(raw: str) -> Any:
    value = raw.strip()
    if value.startswith("[") and value.endswith("]"):
        return [part.strip().strip("\"'") for part in value[1:-1].split(",") if part.strip()]
    if len(value) >= 2 and value[0] == value[-1] == '"':
        return quoted_text(value)
    if len(value) >= 2 and value[0] == value[-1] == "'":
        return value[1:-1]
    return None if value in ("null", "") else value


def parse_file(text: str) -> ParsedFile:
    if not text.startswith(FRONT_MATTER_FENCE):
        return ParsedFile(front={}, body=text)
    end = text.find("\n" + FRONT_MATTER_FENCE, len(FRONT_MATTER_FENCE))
    if end < 0:
        return ParsedFile(front={}, body=text)
    front: dict[str, Any] = {}
    for line in text[len(FRONT_MATTER_FENCE) : end].splitlines():
        match = FRONT_LINE.match(line)
        if match:
            front[match.group(1)] = parse_value(match.group(2))
    return ParsedFile(front=front, body=text[end + len(FRONT_MATTER_FENCE) + 1 :])


def parse_body(body: str) -> ParsedBody:
    """Text before the first `## ` heading is a section with no name; a heading with no text under it is no section."""
    heading = ""
    sections: list[Section] = []
    section_name: str | None = None
    section_lines: list[str] = []
    for line in body.splitlines():
        if line.startswith("# ") and not heading:
            heading = line[2:].strip()
        elif line.startswith("## "):
            if "".join(section_lines).strip():
                sections.append(Section(name=section_name, text="\n".join(section_lines).strip()))
            section_name, section_lines = line[3:].strip(), []
        else:
            section_lines.append(line)
    if "".join(section_lines).strip():
        sections.append(Section(name=section_name, text="\n".join(section_lines).strip()))
    kept = [Section(name=None if section.name is None else scrub(section.name), text=scrub(section.text)) for section in sections]
    return ParsedBody(heading=heading, sections=kept)


def own_title_of(heading: str) -> str | None:
    """The title the heading writes: the part after `·`, else the whole heading; None when there is no heading."""
    title = heading.split("·", 1)[1].strip() if "·" in heading else heading
    return scrub(title) if title else None


def one_line(text: str) -> str:
    """Each run of whitespace made one space, as `harness decide` writes a statement into a heading."""
    return " ".join(text.split())


def statement_of(sections: list[Section]) -> str | None:
    """A decision's statement: the text of its Decision section, or None when the file has none."""
    return next((section.text for section in sections if section.name == STATEMENT_SECTION), None)


def decision_title_of(own_title: str | None, statement: str | None) -> str | None:
    """The title a decision writes: None when its heading only repeats its statement, as one made without `--title` does."""
    if own_title is not None and statement is not None and one_line(own_title) == one_line(statement):
        return None
    return own_title


def title_of(heading: str, record_id: str) -> str:
    """Main's built title, kept for the server's own search; no reply carries it."""
    return own_title_of(heading) or scrub(record_id)


def module_of(front: dict[str, Any], module_hint: str) -> str:
    modules = front.get("modules")
    first_listed = modules[0] if isinstance(modules, list) and modules else ""
    return str(front.get("module") or first_listed or module_hint)


def read_record(path: Path, kind: Kind, module_hint: str = "", place: str | None = None) -> Record:
    raw_text = path.read_text(encoding="utf-8", errors="replace")
    parsed = parse_file(raw_text)
    # Every field below is read from this scrubbed copy so none can reach a page raw; only the brief pointer, which no reply
    # serialises, reads parsed.front.
    front = {scrub(key): scrub_value(value) for key, value in parsed.front.items()}
    record_id = str(front.get("id") or scrub(path.stem))
    brief_pointer = None
    if kind == "question" and BRIEF_KEY in parsed.front:
        brief_pointer = BriefPointer(value=parsed.front[BRIEF_KEY], record_id=str(parsed.front.get("id") or path.stem),
                                     module=question_module(parsed.front))
    body = parse_body(parsed.body)
    if place is not None:
        front["place"] = place
    if kind == "evidence":
        title = str(front.get("criterion") or record_id)
    elif kind == "action":
        title = f"{front.get('kind', '')}: {front.get('target', '')}"
    else:
        title = title_of(body.heading, record_id)
    status = str(front.get("status") or "")
    recorded_at = str(front.get("recorded_at") or "")
    own_title = own_title_of(body.heading)
    statement: str | None = None
    if kind == "decision":
        statement = statement_of(body.sections)
        own_title = decision_title_of(own_title, statement)
    return Record(
        id=record_id,
        kind=kind,
        module=module_of(front, scrub(module_hint)),
        title=title,
        own_title=own_title,
        statement=statement,
        status=status,
        recorded_at=recorded_at,
        front=front,
        sections=body.sections,
        created_at=recorded_at,
        created_source="recorded_at" if recorded_at else "none",
        own_tag=own_tag_of(kind, raw_text),
        brief_pointer=brief_pointer,
    )


def read_roadmap(roadmap_path: Path) -> dict[str, Any] | None:
    """A roadmap that is half-written, not JSON or not UTF-8 is skipped, so one bad file never hides the rest."""
    try:
        roadmap = json.loads(roadmap_path.read_text(encoding="utf-8"))
    except ValueError:
        return None
    return roadmap if isinstance(roadmap, dict) else None


def tasks_of_roadmap(roadmap_path: Path) -> list[Record]:
    roadmap = read_roadmap(roadmap_path)
    if roadmap is None:
        return []
    tasks: list[Record] = []
    module = scrub(str(roadmap.get("module") or roadmap_path.parent.name))
    goals = {iteration.get("id"): iteration.get("goal", "") for iteration in roadmap.get("iterations") or [] if isinstance(iteration, dict)}
    for feature in roadmap.get("features") or []:
        if not isinstance(feature, dict) or not feature.get("id"):
            continue
        front: dict[str, Any] = {key: scrub_value(feature.get(key)) for key in TASK_KEYS}
        brief_pointer = None
        if BRIEF_KEY in feature:  # only a key present carries a brief, even null or ""
            front[BRIEF_KEY] = scrub_value(feature[BRIEF_KEY])
            # A task's own module is the folder its roadmap sits in.
            brief_pointer = BriefPointer(value=feature[BRIEF_KEY], record_id=str(feature["id"]), module=roadmap_path.parent.name)
        goal = goals.get(feature.get("iteration"))
        front["iteration_goal"] = scrub(str(goal)) if goal else None
        title = scrub(str(feature.get("title") or ""))
        tasks.append(Record(id=scrub(str(feature["id"])), kind="task", module=module, title=title, own_title=title or None,
                            status=scrub(str(feature.get("status") or "")), recorded_at="", front=front, brief_pointer=brief_pointer))
    return tasks


def read_source_record(source: Source) -> Record:
    if source.kind not in RECORD_SOURCE_KINDS:
        raise ValueError(f"a {source.kind} source is not a record file")
    return read_record(source.path, source.kind, source.module_hint, source.place)


def dated_by_git(record: Record, first_commits: dict[str, str]) -> Record:
    """Created when git first saw it; a record git has not dated stays as it was read."""
    if record.id not in first_commits:
        return record
    return record.model_copy(update={"created_at": first_commits[record.id], "created_source": "git"})


def with_created_dates(tasks: list[Record], evidence: list[Record], first_commits: dict[str, str]) -> list[Record]:
    """A task is created when git first saw it in a roadmap, else when its first evidence was recorded, else unknown."""
    first_evidence: dict[str, str] = {}
    for item in sorted(evidence, key=lambda entry: entry.recorded_at):
        feature = item.front.get("feature")
        if isinstance(feature, str) and item.recorded_at:
            first_evidence.setdefault(feature, item.recorded_at)
    dated = []
    for task in tasks:
        if task.id not in first_commits and task.id in first_evidence:
            dated.append(task.model_copy(update={"created_at": first_evidence[task.id], "created_source": "evidence"}))
        else:
            dated.append(dated_by_git(task, first_commits))
    return dated


def read_all(memory: Path, first_commits: FirstCommits | None = None, memo: FileMemo | None = None, sources: dict[SourceKind, list[Source]] | None = None) -> list[Record]:
    """Every record, in a fixed order. With a memo, a file whose stamp did not change is not parsed again."""
    memo = FileMemo() if memo is None else memo
    sources = list_sources(memory) if sources is None else sources

    def records_of(sources_of_kind: list[Source]) -> list[Record]:
        return [memo.read(source.location, partial(read_source_record, source)) for source in sources_of_kind]

    briefs = BriefReader(memory, memo, sources["domain"])
    tasks = [briefs.with_brief(task) for source in sources["roadmap"] for task in memo.read(source.location, partial(tasks_of_roadmap, source.path))]
    evidence = records_of(sources["evidence"])
    moments = (first_commits or FirstCommits()).of(memory)
    found = with_created_dates(tasks, evidence, moments)
    found += [dated_by_git(briefs.with_brief(question), moments) for question in records_of(sources["question"])]
    for kind in ("decision", "escalation"):
        found += records_of(sources[kind])
    found += evidence
    found += records_of(sources["action"])
    return found


def read_note(path: Path) -> ParsedFile:
    return parse_file(path.read_text(encoding="utf-8", errors="replace"))


def read_replacements(memory: Path, memo: FileMemo | None = None, sources: dict[SourceKind, list[Source]] | None = None) -> dict[str, str]:
    """Each correction note in the outbox: the decision it replaces, mapped to the decision now in force."""
    memo = FileMemo() if memo is None else memo
    sources = list_sources(memory) if sources is None else sources
    replacements: dict[str, str] = {}
    for source in sources["corrected"]:
        front = memo.read(source.location, partial(read_note, source.path)).front
        replaced = scrubbed_or_none(front.get("replaces"))
        in_force = scrubbed_or_none(front.get("decision"))
        if replaced and in_force:
            replacements[replaced] = in_force
    return replacements


def decision_in_force(decision: str | None, replacements: dict[str, str]) -> str | None:
    seen: set[str] = set()
    while decision in replacements and decision not in seen:
        seen.add(decision)
        decision = replacements[decision]
    return decision


def read_answers(memory: Path, memo: FileMemo | None = None, sources: dict[SourceKind, list[Source]] | None = None) -> dict[str, AnswerNote]:
    memo = FileMemo() if memo is None else memo
    sources = list_sources(memory) if sources is None else sources
    replacements = read_replacements(memory, memo, sources)
    answers: dict[str, AnswerNote] = {}
    for source in sources["answered"]:
        parsed = memo.read(source.location, partial(read_note, source.path))
        question_id = scrub(str(parsed.front.get("question") or source.path.name.split(".")[0]))
        answered_with = scrubbed_or_none(parsed.front.get("decision"))
        in_force = decision_in_force(answered_with, replacements)
        answers[question_id] = AnswerNote(
            decision=in_force,
            replaced=answered_with if in_force != answered_with else None,
            answered_by=scrubbed_or_none(parsed.front.get("answered_by")),
            answered_at=scrubbed_or_none(parsed.front.get("answered_at")),
            text=scrub(parsed.body.strip()),
        )
    return answers
