"""Meeting-intake helper: dedupe search over the memory, routing-table checks (meeting authority rules), and rendering."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

TYPES = frozenset({"knowledge", "decision", "decision-needed", "question", "change", "action", "new-scope", "noise"})
ROUTES = frozenset({"learn", "decide", "ask", "lead", "feature", "none"})
# The project's settings module ships beside the skills: <harness>/core/skills/meeting-intake/scripts/ -> <harness>/hooks/.
SETTINGS_MODULE_DIR = Path(__file__).resolve().parents[4] / "hooks"
PERSON_PREFIX = "human:"
PRODUCT_GROUPS = frozenset({"product-priority", "product-scope"})
PRODUCT_CATEGORIES = frozenset({"product", "priority"})
ZONE_TAG_PREFIX = "zone:"
DECISION_TYPES = frozenset({"decision", "change"})
PRODUCT_DECISION_ID = re.compile(r"^D-P-\d{4}$")
HELD_PREFIX = "held ("
ROW_KEY_PREFIX = "intake-row:"
ROW_KEY_HASH_LENGTH = 12
PRODUCT_FLAG = "--meeting"
PRODUCT_PREFIX_MARK = "D-P"
CLI_HELP_TIMEOUT_SECONDS = 30

DUPLICATE_CANDIDATE_SCORE = 0.5
DEFAULT_TOP = 10
SNIPPET_LENGTH = 140
MIN_TOKEN_LENGTH = 3
SECONDS_PER_MINUTE = 60
SECONDS_PER_HOUR = 3600

STOPWORDS = frozenset(
    """the and for with that this from into onto what when where which who whom whose why how are was were been being
    has have had not but our ours your yours their them they its it's there here then than also only just very can
    will would should could may might must shall does did doing done about over under more most less least some any
    all each every other such same own too out off one two now later right yes okay yeah like said says say
    owner""".split()
)

TIME_PATTERN = re.compile(r"^\d{2}:\d{2}:\d{2}$")
RANGE_SPLIT = re.compile(r"\s*[–—-]\s*")
TOKEN_PATTERN = re.compile(r"[a-z0-9][a-z0-9.\-]*[a-z0-9]|[a-z0-9]")
FRONTMATTER_PATTERN = re.compile(r"^---\n(.*?)\n---\n(.*)$", re.DOTALL)
CLAIM_PATTERN = re.compile(r'^- (~~)?<a id="(K-\d+)"></a>\*\*K-\d+\*\* (.*)$')
REPLACED_BY_PATTERN = re.compile(r"Replaced by \[(K-\d+)\]")
CLAIM_SOURCE_PATTERN = re.compile(r"\(source: ([^;]*)")
SECTION_PATTERN = re.compile(r"^## (.+?)\n(.*?)(?=^## |\Z)", re.DOTALL | re.MULTILINE)
TITLE_PATTERN = re.compile(r"^# \S+ · (.+)$", re.MULTILINE)


@dataclass(frozen=True)
class DecidingPeople:
    """Who may decide in a meeting row: the project's owner, and the product deciders it names (none: the owner only)."""

    owner: str
    product_deciders: frozenset[str]

    @property
    def owner_speaker(self) -> str:
        """The owner's name as a speaker label carries it, from their person id."""
        return self.owner.removeprefix(PERSON_PREFIX).replace("_", " ").replace("-", " ").lower()


def project_deciding_people() -> DecidingPeople:
    """Read from the project's own .harness/project.json by the hooks' own reader, so the rule is the CLI's."""
    sys.path.insert(0, str(SETTINGS_MODULE_DIR))
    from project_settings import ProjectSettingsError, load_project_settings

    try:
        settings = load_project_settings()
    except ProjectSettingsError as error:
        raise SystemExit(f"the project's settings cannot be read, so who decides is unknown: {error}") from error
    return DecidingPeople(settings.owner, frozenset(settings.product_deciders))


@dataclass(frozen=True)
class ParsedMarkdown:
    fields: dict[str, str]
    body: str


@dataclass(frozen=True)
class HeldRow:
    finding_id: str
    decided_by: str
    source: str
    row_key: str
    status: str
    record_id: str | None


@dataclass(frozen=True)
class MemoryRecord:
    record_id: str
    kind: str
    status: str
    text: str
    source: str
    legacy_ids: tuple[str, ...]
    path: str
    why: str = ""


@dataclass(frozen=True)
class SearchHit:
    record: MemoryRecord
    score: float


# ---------- reading the memory ----------


def parse_frontmatter(text: str) -> ParsedMarkdown:
    match = FRONTMATTER_PATTERN.match(text)
    if not match:
        return ParsedMarkdown(fields={}, body=text)
    fields: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" in line and not line.startswith(" "):
            key, _, value = line.partition(":")
            fields[key.strip()] = value.strip().strip('"')
    return ParsedMarkdown(fields=fields, body=match.group(2))


def parse_id_list(raw_value: str) -> tuple[str, ...]:
    inner = raw_value.strip().strip("[]")
    return tuple(item.strip().strip("'\"") for item in inner.split(",") if item.strip())


def sections(body: str) -> dict[str, str]:
    return {heading.strip(): content.strip() for heading, content in SECTION_PATTERN.findall(body)}


def read_markdown_record(path: Path, kind: str, text_sections: tuple[str, ...]) -> MemoryRecord:
    parsed = parse_frontmatter(path.read_text(encoding="utf-8"))
    fields, body = parsed.fields, parsed.body
    body_sections = sections(body)
    title_match = TITLE_PATTERN.search(body)
    parts = [title_match.group(1) if title_match else ""] + [body_sections.get(name, "") for name in text_sections]
    return MemoryRecord(
        record_id=fields.get("id", path.stem),
        kind=kind,
        status=fields.get("status", ""),
        text=" ".join(part for part in parts if part and part != "none"),
        source=fields.get("source", ""),
        legacy_ids=parse_id_list(fields.get("legacy_ids", "[]")),
        path=str(path),
        why=fields.get("why", ""),
    )


def read_claims(topic_path: Path, module: str) -> list[MemoryRecord]:
    claims = []
    for line in topic_path.read_text(encoding="utf-8").splitlines():
        match = CLAIM_PATTERN.match(line)
        if not match:
            continue
        struck, claim_id, rest = match.groups()
        replaced = REPLACED_BY_PATTERN.search(rest)
        source = CLAIM_SOURCE_PATTERN.search(rest)
        claims.append(
            MemoryRecord(
                record_id=f"{module}/{claim_id}",
                kind="knowledge",
                status=f"replaced by {replaced.group(1)}" if struck and replaced else ("replaced" if struck else "active"),
                text=rest,
                source=source.group(1) if source else "",
                legacy_ids=(),
                path=str(topic_path),
            )
        )
    return claims


def read_features(roadmap_path: Path) -> list[MemoryRecord]:
    roadmap = json.loads(roadmap_path.read_text(encoding="utf-8"))
    return [
        MemoryRecord(
            record_id=feature["id"],
            kind="feature",
            status=feature.get("status", ""),
            text=feature.get("title", ""),
            source="",
            legacy_ids=tuple(feature.get("legacy_ids", [])),
            path=str(roadmap_path),
        )
        for feature in roadmap.get("features", [])
    ]


def latest_revisions(ledger_path: Path) -> dict[str, dict[str, object]]:
    latest: dict[str, dict[str, object]] = {}
    for line in ledger_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            entry = json.loads(line)
            if "id" in entry:
                latest[str(entry["id"])] = entry
    return latest


def read_held_legacy(archive_root: Path, migrated_ids: set[str]) -> list[MemoryRecord]:
    """Ledger records the migration held back (no new record names them in legacy_ids)."""
    held = []
    for ledger_name, kind, text_key in (("decisions.jsonl", "held-decision", "statement"), ("questions.jsonl", "held-question", "question")):
        for ledger_path in sorted(archive_root.glob(f"tasks/*/{ledger_name}")):
            task = ledger_path.parent.name
            for old_id, entry in latest_revisions(ledger_path).items():
                legacy_id = f"{task}/{old_id}"
                if legacy_id in migrated_ids:
                    continue
                held.append(
                    MemoryRecord(
                        record_id=legacy_id,
                        kind=kind,
                        status=str(entry.get("status", "held")),
                        text=str(entry.get(text_key, "")),
                        source=str(entry.get("source", "")),
                        legacy_ids=(legacy_id,),
                        path=str(ledger_path),
                    )
                )
    return held


def build_index(memory_root: Path) -> list[MemoryRecord]:
    records: list[MemoryRecord] = []
    for path in sorted((memory_root / "decisions").glob("D-*.md")):
        records.append(read_markdown_record(path, "decision", ("Decision",)))
    for path in sorted((memory_root / "inbox" / "helm").rglob("Q-*.md")):
        records.append(read_markdown_record(path, "question", ("Question",)))
    for topic_path in sorted((memory_root / "modules").glob("*/domain/*.md")):
        records.extend(read_claims(topic_path, topic_path.parent.parent.name))
    for roadmap_path in sorted((memory_root / "modules").glob("*/roadmap.json")):
        records.extend(read_features(roadmap_path))
    migrated_ids = {legacy_id for record in records for legacy_id in record.legacy_ids}
    records.extend(read_held_legacy(memory_root / "archive", migrated_ids))
    return records


# ---------- dedupe ----------


def normalise_token(token: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if token.endswith(suffix) and len(token) - len(suffix) >= MIN_TOKEN_LENGTH:
            return token[: -len(suffix)]
    return token


def tokens(text: str) -> set[str]:
    words = TOKEN_PATTERN.findall(text.lower())
    return {normalise_token(word) for word in words if (len(word) >= MIN_TOKEN_LENGTH or word.isdigit()) and word not in STOPWORDS}


def search(index: list[MemoryRecord], query: str, top: int = DEFAULT_TOP) -> list[SearchHit]:
    """Rank records by the share of the query's words they contain."""
    query_tokens = tokens(query)
    if not query_tokens:
        return []
    hits = []
    for record in index:
        overlap = query_tokens & tokens(record.text)
        if overlap:
            hits.append(SearchHit(record=record, score=len(overlap) / len(query_tokens)))
    hits.sort(key=lambda hit: (-hit.score, hit.record.record_id))
    return hits[:top]


def canonical_legacy_id(raw_id: str) -> str:
    return re.sub(r"\s+", "/", raw_id.strip())


def lookup(index: list[MemoryRecord], raw_id: str) -> list[MemoryRecord]:
    wanted = canonical_legacy_id(raw_id)
    exact = [record for record in index if record.record_id == wanted or wanted in record.legacy_ids]
    if exact:
        return exact
    if re.fullmatch(r"K-\d+", wanted):
        return [record for record in index if record.record_id.endswith(f"/{wanted}")]
    return []


def neighbours(index: list[MemoryRecord], meeting_date: str) -> list[MemoryRecord]:
    return [record for record in index if meeting_date in record.source]


# ---------- routing table ----------


def parse_seconds(clock: str) -> int:
    hours, minutes, seconds = (int(part) for part in clock.split(":"))
    return hours * SECONDS_PER_HOUR + minutes * SECONDS_PER_MINUTE + seconds


def parse_range(raw_range: str) -> tuple[int, int] | None:
    ends = [end.strip().strip("[]") for end in RANGE_SPLIT.split(raw_range.strip()) if end.strip()]
    if not ends or len(ends) > 2 or not all(TIME_PATTERN.match(end) for end in ends):
        return None
    start = parse_seconds(ends[0])
    return start, parse_seconds(ends[-1])


def speaks(finding: dict[str, object], speaker_key: str) -> bool:
    return speaker_key in str(finding.get("speaker") or "").lower()


def check_decision(finding: dict[str, object], people: DecidingPeople) -> list[str]:
    problems = []
    decided_by = str(finding.get("decided_by") or "")
    tags = [str(tag) for tag in finding.get("tags") or []]
    group = str(finding.get("group") or "")
    subtype = str(finding.get("subtype") or "")
    if not decided_by:
        problems.append("a decision needs decided_by")
    elif decided_by == people.owner:
        if not speaks(finding, people.owner_speaker):
            problems.append(f"{people.owner} decides only in the owner's own words; the owner does not speak in this finding")
        if subtype == "assent":
            problems.append(f"the owner's assent is the proposer's decision, never {people.owner}")
    elif decided_by in people.product_deciders:
        if str(finding.get("category") or "") not in PRODUCT_CATEGORIES:
            problems.append(f"{decided_by} decides only with category product or priority")
        if group not in PRODUCT_GROUPS:
            problems.append(f"{decided_by} decides only product priority or scope (group {group or 'missing'}); ask the owner")
        if subtype == "conflict":
            problems.append("a conflict between product deciders is a question for the owner")
        record = str(finding.get("record") or "")
        if record and not (PRODUCT_DECISION_ID.match(record) or record.startswith(HELD_PREFIX)):
            problems.append(f"{decided_by}'s decision is a D-P record or held, never {record} (owner or lead)")
    else:
        problems.append(
            f"{decided_by} has no decision authority (the project's product_deciders: "
            f"{', '.join(sorted(people.product_deciders)) or 'none'}); ask the owner, or record it only when the owner relays it; the list is product_deciders in .harness/project.json"
        )
    if any(tag.startswith(ZONE_TAG_PREFIX) for tag in tags):
        problems.append("a forbidden-zone item is a question for the owner, never a decision")
    return problems


def validate_finding(finding: dict[str, object], index: list[MemoryRecord] | None, people: DecidingPeople) -> list[str]:
    problems = []
    times = finding.get("times") or []
    if not times or any(parse_range(str(raw_range)) is None for raw_range in times):
        problems.append("needs at least one hh:mm:ss timestamp or range")
    if not str(finding.get("speaker") or "").strip():
        problems.append("needs a speaker")
    finding_type = str(finding.get("type") or "")
    route = str(finding.get("route") or "")
    if finding_type not in TYPES:
        problems.append(f"unknown type {finding_type!r}")
    if route and route not in ROUTES:
        problems.append(f"unknown route {route!r}")
    dup_of = finding.get("dup_of")
    if dup_of:
        if finding.get("record"):
            problems.append(f"duplicate of {dup_of} but recorded as {finding['record']}")
        if index is not None and not lookup(index, str(dup_of)):
            problems.append(f"dup_of {dup_of} is not a record in memory")
    if finding_type != "noise" and not str(finding.get("quote") or "").strip():
        problems.append("needs the speaker's words (quote)")
    if finding_type == "noise":
        if not str(finding.get("reason") or "").strip():
            problems.append("noise needs a reason")
        if route != "none":
            problems.append("noise is never recorded (route none)")
    if finding_type in DECISION_TYPES and (route == "decide" or finding.get("decided_by")):
        problems.extend(check_decision(finding, people))
    if finding_type == "change" and not dup_of and not finding.get("supersedes"):
        problems.append("a change names the decision it supersedes")
    if finding_type == "knowledge" and route == "learn" and not dup_of and not (finding.get("module") and finding.get("topic")):
        problems.append("a learn write needs module and topic")
    return problems


def validate_routing(routing: dict[str, object], index: list[MemoryRecord] | None, people: DecidingPeople) -> list[str]:
    problems = []
    held_keys: dict[str, str] = {}
    for finding in routing.get("findings") or []:
        finding_id = str(finding.get("id") or "?")
        problems.extend(f"{finding_id}: {problem}" for problem in validate_finding(finding, index, people))
        if str(finding.get("record") or "").startswith(HELD_PREFIX):
            key = row_key(routing, finding)
            if key in held_keys:
                problems.append(f"{finding_id}: same row key as {held_keys[key]}; merge the rows or give each its own words")
            held_keys.setdefault(key, finding_id)
    return problems


def table_cell(value: object) -> str:
    if value is None or value == "" or value == []:
        return "—"
    text = ", ".join(str(item) for item in value) if isinstance(value, list) else str(value)
    return text.replace("|", "\\|").replace("\n", " ")


def render_routing(routing: dict[str, object]) -> str:
    header = "| Id | Time | Speaker | Quote | Finding | Type | Authority | Route | Dup of | Record | Reason |"
    lines = [
        f"# Meeting intake routing · {routing.get('meeting_date', '')}",
        "",
        f"- **Dump:** `{routing.get('dump', '')}`",
        f"- **Memory SHA:** `{routing.get('memory_sha', '')}` · **CLI:** {routing.get('cli', '')}",
        "",
        header,
        "|" + "---|" * (header.count("|") - 1),
    ]
    for finding in routing.get("findings") or []:
        authority = " ".join(str(part) for part in (finding.get("decided_by"), finding.get("group"), finding.get("subtype")) if part)
        cells = [
            finding.get("id"),
            finding.get("times"),
            finding.get("speaker"),
            finding.get("quote"),
            finding.get("finding"),
            finding.get("type"),
            authority,
            finding.get("route"),
            finding.get("dup_of"),
            finding.get("record"),
            finding.get("reason"),
        ]
        lines.append("| " + " | ".join(table_cell(cell) for cell in cells) + " |")
    return "\n".join(lines) + "\n"


# ---------- held D-P rows ----------


def finding_source(routing: dict[str, object], finding: dict[str, object]) -> str:
    first_range = parse_range(str((finding.get("times") or [""])[0]))
    start = first_range[0] if first_range else 0
    clock = f"{start // SECONDS_PER_HOUR:02d}:{start % SECONDS_PER_HOUR // SECONDS_PER_MINUTE:02d}:{start % SECONDS_PER_MINUTE:02d}"
    return f"{routing.get('dump', '')}#{clock}"


def row_key(routing: dict[str, object], finding: dict[str, object]) -> str:
    """Stable id of a routing row: the dump plus a hash of speaker, first start and quote."""
    start = finding_source(routing, finding).rpartition("#")[2]
    fingerprint = "|".join((str(finding.get("speaker") or ""), start, str(finding.get("quote") or "")))
    digest = hashlib.sha256(fingerprint.encode("utf-8")).hexdigest()[:ROW_KEY_HASH_LENGTH]
    return f"{ROW_KEY_PREFIX}{routing.get('dump', '')}#{digest}"


def held_rows(routing: dict[str, object], index: list[MemoryRecord]) -> list[HeldRow]:
    """Held product-decider decisions; a row is recorded once a D-P decision has its source and carries its row key in `why`."""
    rows = []
    for finding in routing.get("findings") or []:
        if not str(finding.get("record") or "").startswith(HELD_PREFIX):
            continue
        source = finding_source(routing, finding)
        key = row_key(routing, finding)
        existing = [
            record.record_id
            for record in index
            if record.kind == "decision"
            and PRODUCT_DECISION_ID.match(record.record_id)
            and record.source == source
            and key in record.why
        ]
        rows.append(
            HeldRow(
                finding_id=str(finding.get("id")),
                decided_by=str(finding.get("decided_by") or ""),
                source=source,
                row_key=key,
                status="recorded" if existing else "pending",
                record_id=existing[0] if existing else None,
            )
        )
    return rows


def product_interface_live(decide_help: str) -> bool:
    """The D-P path is live only when `decide --help` offers --meeting and names the D-P prefix."""
    return PRODUCT_FLAG in decide_help and PRODUCT_PREFIX_MARK in decide_help


# ---------- command line ----------


def load_json(path: str) -> dict[str, object]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def snippet(text: str) -> str:
    return text if len(text) <= SNIPPET_LENGTH else text[: SNIPPET_LENGTH - 1] + "…"


def print_records(records: list[MemoryRecord]) -> None:
    for record in records:
        print(f"{record.record_id}\t{record.kind}\t{record.status}\t{snippet(record.text)}\t{record.source}")


def command_search(arguments: argparse.Namespace) -> int:
    for hit in search(build_index(Path(arguments.memory)), arguments.text, arguments.top):
        flag = "DUP?" if hit.score >= DUPLICATE_CANDIDATE_SCORE else "    "
        print(f"{hit.record.record_id}\t{hit.score:.2f}\t{flag}\t{hit.record.kind}\t{hit.record.status}\t{snippet(hit.record.text)}")
    return 0


def command_lookup(arguments: argparse.Namespace) -> int:
    records = lookup(build_index(Path(arguments.memory)), arguments.record_id)
    print_records(records)
    return 0 if records else 1


def command_neighbours(arguments: argparse.Namespace) -> int:
    print_records(neighbours(build_index(Path(arguments.memory)), arguments.date))
    return 0


def command_validate(arguments: argparse.Namespace) -> int:
    index = build_index(Path(arguments.memory)) if arguments.memory else None
    problems = validate_routing(load_json(arguments.routing), index, project_deciding_people())
    for problem in problems:
        print(problem)
    print(f"{len(problems)} problem(s)")
    return 1 if problems else 0


def command_render(arguments: argparse.Namespace) -> int:
    table = render_routing(load_json(arguments.routing))
    if arguments.out:
        Path(arguments.out).write_text(table, encoding="utf-8")
    else:
        sys.stdout.write(table)
    return 0


def command_held(arguments: argparse.Namespace) -> int:
    for row in held_rows(load_json(arguments.routing), build_index(Path(arguments.memory))):
        print(f"{row.finding_id}\t{row.status}\t{row.record_id or '—'}\t{row.decided_by}\t{row.source}\t{row.row_key}")
    return 0


def command_dp_status(arguments: argparse.Namespace) -> int:
    completed = subprocess.run(
        [arguments.harness, "decide", "--help"], capture_output=True, text=True, check=False, timeout=CLI_HELP_TIMEOUT_SECONDS
    )
    if product_interface_live(completed.stdout):
        print("live\tdecide --help offers --meeting and the D-P prefix")
    else:
        print("held\tdecide --help does not offer the D-P path; hold the product deciders' decisions")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="meeting_intake", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    search_parser = commands.add_parser("search", help="rank existing records by word overlap with a finding")
    search_parser.add_argument("--memory", required=True)
    search_parser.add_argument("--top", type=int, default=DEFAULT_TOP)
    search_parser.add_argument("text")
    search_parser.set_defaults(handler=command_search)
    lookup_parser = commands.add_parser("lookup", help="resolve a new or legacy id")
    lookup_parser.add_argument("--memory", required=True)
    lookup_parser.add_argument("record_id")
    lookup_parser.set_defaults(handler=command_lookup)
    neighbour_parser = commands.add_parser("neighbours", help="list records whose source cites the meeting date")
    neighbour_parser.add_argument("--memory", required=True)
    neighbour_parser.add_argument("--date", required=True)
    neighbour_parser.set_defaults(handler=command_neighbours)
    validate_parser = commands.add_parser("validate", help="check a routing table against the intake rules")
    validate_parser.add_argument("--memory")
    validate_parser.add_argument("routing")
    validate_parser.set_defaults(handler=command_validate)
    render_parser = commands.add_parser("render", help="render a routing table as Markdown")
    render_parser.add_argument("--out")
    render_parser.add_argument("routing")
    render_parser.set_defaults(handler=command_render)
    held_parser = commands.add_parser("held", help="list held D-P rows and whether a D-P already cites each")
    held_parser.add_argument("--memory", required=True)
    held_parser.add_argument("routing")
    held_parser.set_defaults(handler=command_held)
    status_parser = commands.add_parser("dp-status", help="say whether the CLI offers the D-P path (live) or not (held)")
    status_parser.add_argument("--harness", required=True)
    status_parser.set_defaults(handler=command_dp_status)
    return parser


def main(argv: list[str] | None = None) -> int:
    arguments = build_parser().parse_args(argv)
    return arguments.handler(arguments)


if __name__ == "__main__":
    sys.exit(main())
