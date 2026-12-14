"""Render a team's roadmap page, one self-contained HTML file, from roadmap data: a script writes the page, not a model."""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from collections.abc import Iterable
from pathlib import Path

MERMAID_SCRIPT_URL = "https://cdn.jsdelivr.net/npm/mermaid@11.16.0/dist/mermaid.min.js"
# A retired feature is valid roadmap data that the page leaves off its lists and counts.
RETIRED_STATUS = "retired"
FEATURE_STATUSES = ("pending", "in_progress", "blocked", "done", RETIRED_STATUS)
FEATURE_STATUS_LABELS = {"pending": "Pending", "in_progress": "In progress", "blocked": "Blocked", "done": "Done", RETIRED_STATUS: "Retired"}
QUESTION_STATUSES = ("answered", "partial", "open")
QUESTION_STATUS_LABELS = {"answered": "Answered", "partial": "Partly", "open": "Open"}
QUESTION_STATUS_MEANINGS = {"answered": "agreed, or settled by what the code does", "partial": "only part is settled", "open": "not answered"}
PRIORITIES = ("P0", "P1", "P2", "P3")
DECISION_STATUSES = ("pending-review", "active", "superseded", "revoked")
EVIDENCE_RESULTS = ("pass", "fail", "inconclusive")
REQUIRED_TOP_LEVEL = ("module", "iterations", "features")
OPTIONAL_RECORD_LISTS = ("questions", "decisions", "evidence")
NO_VALUE = "—"
MERMAID_LABEL_MAX_CHARS = 48
LABEL_ELLIPSIS = "…"
MERMAID_REPLACEMENTS = str.maketrans({";": ",", '"': "'", "[": "(", "]": ")", "{": "(", "}": ")", "<": "‹", ">": "›", "`": "", "\n": " ", "\r": " ", "\t": " "})
MERMAID_NODE_UNSAFE = re.compile(r"[^A-Za-z0-9]")
WHITESPACE_RUN = re.compile(r"\s+")
CODE_SPAN = re.compile(r"`([^`]+)`")
BOLD_SPAN = re.compile(r"\*\*(.+?)\*\*")
DECISION_VIEWS = ("all", "folded")
DECISION_PREFIX_ORDER = ("D-T", "D-P", "D-CTO", "D-CEO")
ALWAYS_COUNTED_PREFIXES = ("D-T", "D-P", "D-CTO")
DESK_BY_PREFIX = {"D-T": "owner", "D-P": "product", "D-CTO": "architecture", "D-CEO": "product"}
PREFIX_MEANINGS = {"D-T": "owner", "D-P": "product", "D-CTO": "architecture adviser", "D-CEO": "product adviser"}
DECISION_STATUS_LABELS = {"pending-review": "pending review", "active": "active", "superseded": "superseded", "revoked": "revoked"}
FOLDED_STATUSES = ("superseded", "revoked")
FOLDED_CATEGORIES = ("process",)
ALWAYS_IN_VIEW_STATUS = "pending-review"
FOLD_REASONS = (*FOLDED_STATUSES, *FOLDED_CATEGORIES)
UNCATEGORISED_NOTE = "No decision has a category yet, so process decisions stay in view; they fold once their category is set."
ANSWER_NOT_IN_QA = "answered; text not yet in qa.md"
HUMAN_PREFIX = "human:"
DECISION_NUMBER = re.compile(r"^(.*)-(\d+)$")

FRONTMATTER_FENCE = "---\n"
FRONTMATTER_END = "\n---\n"
QUESTION_FOLDERS = ("inbox/helm", "inbox/helm/processing", "inbox/helm/archive")
DECISIONS_FOLDER = "decisions"
EVIDENCE_FOLDER = "evidence"
ROADMAP_FILE = "roadmap.json"
QA_FILE = "qa.md"
QUESTION_FILE = re.compile(r"^Q-.+\.md$")
DECISION_FILE = re.compile(r"^D-[A-Z]+-\d+\.md$")
EVIDENCE_FILE = re.compile(r"^EV-.+\.md$")
QA_BLOCK_HEADING = re.compile(r"^## (\S+) · ", re.MULTILINE)
QA_ANSWER_LINE = re.compile(r"^- \*\*Answer:\*\* (.*)$", re.MULTILINE)
TITLE_LINE = re.compile(r"^# \S+ · (.*)$", re.MULTILINE)
PARTIAL_ANSWER_LINE = re.compile(r"^- [^·]+ · [^·]+ · (.*)$")
EMPTY_SECTION = "none"
QUESTION_FIELDS = ("id", "priority", "status", "blocking", "feature", "kind")
DECISION_FIELDS = ("id", "status", "category", "desk", "decided_by", "question", "supersedes", "superseded_by")
EVIDENCE_FIELDS = ("id", "criterion", "feature", "checker", "artifact_rev", "result", "ref")

DATA_HELP = """\
Source
  A module folder, modules/<m>/ inside the memory folder (STANDARD v1.0). The page reads
    modules/<m>/roadmap.json             iterations, features, summary
    inbox/helm/{,processing/,archive/}   Q-*.md whose frontmatter module is <m>
    modules/<m>/qa.md                    the Answer line of each answered question
    decisions/D-*.md                     decisions whose modules list names <m>
    modules/<m>/evidence/EV-*.md         evidence records

  Or a data file (prototype): one JSON object, the STANDARD §6.10 roadmap.json object
    schema_version, module, feature_prefix, summary,
    iterations[] {id, goal, done_when, acceptance?, artifact_rev?, legacy_ids?},
    features[]   {id, iteration, title, status, priority, depends_on, parallel_with,
                  acceptance, decision_refs, passes_review, artifact_rev?, legacy_ids?}
  plus three prototype-only arrays holding record frontmatter:
    questions[]  §6.2 fields (id, priority, status, blocking, feature, kind, ...)
                 plus the body text the page shows: question, answer (or partial answer)
    decisions[]  §6.1 fields (id, status, decided_by, category, question, supersedes, ...)
                 plus decision: the one-line decision text from decisions/INDEX.md
    evidence[]   §6.12 fields (id, criterion, feature, checker, artifact_rev, result, ref)

Decisions block (--decisions)
  all     every decision in one table (default)
  folded  active and pending-review decisions in view; superseded, revoked and process
          decisions inside a collapsed "Show N more" section. A pending-review decision
          always stays in view.

Invalid data (a missing id, an unknown iteration, depends_on or parallel_with naming an
unknown feature, a value outside its allowed set) exits 1 and lists every problem."""

DARK_TOKENS = """
    color-scheme: dark;
    --bg: #0F1419; --surface: #161D24; --ink: #E3E9EE; --muted: #93A1AE; --rule: #28333D;
    --accent: #7CB2DD; --accent-soft: #1A2B39; --code-bg: #1C262F; --node: #1A2B39;
    --good: #78C79A; --good-soft: #172C20; --warn: #E2B15C; --warn-soft: #33270F;
    --bad: #EE9284; --bad-soft: #3A1F1B; --quiet: #A6B2BD; --quiet-soft: #222B33;"""

PAGE_STYLE = """
:root {
    color-scheme: light;
    --bg: #F3F5F7; --surface: #FFFFFF; --ink: #17212B; --muted: #56636F; --rule: #D9E0E6;
    --accent: #1E5E8C; --accent-soft: #E2ECF5; --code-bg: #ECF0F3; --node: #E2ECF5;
    --good: #2C6B47; --good-soft: #E0F0E6; --warn: #8A5A00; --warn-soft: #F8EDD6;
    --bad: #A33A2C; --bad-soft: #F7E3DF; --quiet: #56636F; --quiet-soft: #E7EBEE;
    --sans: system-ui, -apple-system, "Segoe UI", sans-serif;
    --mono: ui-monospace, Menlo, Consolas, monospace;
}
@media (prefers-color-scheme: dark) {
    :root:not([data-theme="light"]) {%(dark)s
    }
}
:root[data-theme="dark"] {%(dark)s
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--ink); font: 15px/1.6 var(--sans); padding: 24px 16px 64px; overflow-wrap: anywhere; }
.page { max-width: 1040px; margin: 0 auto; display: flex; flex-direction: column; gap: 14px; min-width: 0; }
.eyebrow { font-family: var(--mono); font-size: 12px; letter-spacing: .08em; text-transform: uppercase; color: var(--accent); }
h1 { font-size: clamp(26px, 6vw, 36px); line-height: 1.15; margin: 0; }
h2 { font-size: 23px; line-height: 1.25; margin: 26px 0 0; padding-top: 12px; border-top: 2px solid var(--ink); }
h3 { font-size: 17px; margin: 18px 0 0; display: flex; gap: 10px; align-items: baseline; flex-wrap: wrap; }
section { display: flex; flex-direction: column; gap: 12px; min-width: 0; }
p, ul { margin: 0; max-width: 78ch; }
ul { padding-left: 20px; }
nav.toc { display: flex; flex-wrap: wrap; gap: 6px; }
nav.toc a { font-family: var(--mono); font-size: 12.5px; padding: 3px 10px; border: 1px solid var(--rule); border-radius: 999px; color: var(--ink); text-decoration: none; background: var(--surface); }
nav.toc a:hover, nav.toc a:focus-visible { border-color: var(--accent); color: var(--accent); outline: none; }
.stats { display: flex; flex-wrap: wrap; gap: 8px; }
.stat { background: var(--surface); border: 1px solid var(--rule); border-radius: 6px; padding: 6px 12px; font-size: 13.5px; }
.stat b { font-size: 18px; margin-right: 4px; }
p.done { background: var(--surface); border: 1px solid var(--rule); border-left: 4px solid var(--accent); border-radius: 6px; padding: 10px 14px; max-width: none; }
.scroll { overflow-x: auto; -webkit-overflow-scrolling: touch; border: 1px solid var(--rule); border-radius: 6px; background: var(--surface); max-width: 100%%; }
table { border-collapse: collapse; width: 100%%; font-size: 13.8px; }
table.tasks, table.questions, table.decisions, table.evidence { min-width: 720px; }
th, td { text-align: left; vertical-align: top; padding: 8px 11px; border-bottom: 1px solid var(--rule); overflow-wrap: normal; }
tr:last-child td { border-bottom: 0; }
th { font-size: 11.5px; letter-spacing: .06em; text-transform: uppercase; color: var(--muted); font-weight: 600; background: var(--bg); white-space: nowrap; }
td.id { font-family: var(--mono); font-size: 12.5px; white-space: nowrap; color: var(--accent); }
td.refs { font-family: var(--mono); font-size: 12.5px; }
td.by { white-space: nowrap; }
.ref { white-space: nowrap; }
code { font-family: var(--mono); font-size: .86em; background: var(--code-bg); padding: 1px 5px; border-radius: 4px; overflow-wrap: anywhere; }
.diagram { background: var(--surface); border: 1px solid var(--rule); border-radius: 6px; padding: 14px; overflow-x: auto; }
.diagram pre.mermaid-src { margin: 0; font-family: var(--mono); font-size: 12px; white-space: pre; }
.mermaid-out svg { display: block; height: auto; }
@media (min-width: 700px) { .mermaid-out svg { max-width: 100%%; } }
.caption { font-size: 13px; color: var(--muted); }
.badge { display: inline-block; font-family: var(--mono); font-size: 11.5px; font-weight: 500; padding: 1px 8px; border-radius: 4px; white-space: nowrap; }
.badge.done, .badge.answered, .badge.pass, .badge.active { background: var(--good-soft); color: var(--good); }
.badge.in_progress, .badge.partial, .badge.inconclusive, .badge.pending-review { background: var(--warn-soft); color: var(--warn); }
.badge.blocked, .badge.fail, .badge.revoked { background: var(--bad-soft); color: var(--bad); }
.badge.pending, .badge.open, .badge.superseded { background: var(--quiet-soft); color: var(--quiet); }
.badge.p0 { background: var(--bad-soft); color: var(--bad); }
.badge.p1 { background: var(--warn-soft); color: var(--warn); }
.badge.p2 { background: var(--good-soft); color: var(--good); }
.badge.p3 { background: var(--quiet-soft); color: var(--quiet); }
.legend .badge { margin: 0 4px 0 10px; }
details.more-decisions { display: flex; flex-direction: column; gap: 10px; }
details.more-decisions > summary { cursor: pointer; font-family: var(--mono); font-size: 13px; color: var(--accent); padding: 6px 12px; border: 1px solid var(--rule); border-radius: 6px; background: var(--surface); width: fit-content; max-width: 100%%; }
details.more-decisions[open] > summary { margin-bottom: 10px; }
.muted { color: var(--muted); }
""" % {"dark": DARK_TOKENS}

DRAW_SCRIPT = """
(function () {
  if (typeof mermaid === "undefined") return;
  var sources = Array.prototype.slice.call(document.querySelectorAll("pre.mermaid-src"));
  var scheme = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;
  var generation = 0;
  function token(name) { return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }
  function draw() {
    var current = ++generation;
    mermaid.initialize({
      startOnLoad: false, securityLevel: "strict", theme: "base", flowchart: { useMaxWidth: false },
      themeVariables: { background: token("--surface"), primaryColor: token("--node"), primaryTextColor: token("--ink"),
        primaryBorderColor: token("--accent"), lineColor: token("--muted"), fontSize: "14px", fontFamily: getComputedStyle(document.body).fontFamily }
    });
    sources.forEach(function (source, index) {
      var target = source.previousElementSibling;
      mermaid.render("roadmap-graph-" + index + "-" + current, source.textContent).then(function (result) {
        if (current !== generation) return;
        target.innerHTML = result.svg;
        target.hidden = false;
        source.hidden = true;
      }, function () {
        if (current !== generation) return;
        target.hidden = true;
        source.hidden = false;
      });
    });
  }
  draw();
  if (scheme && scheme.addEventListener) scheme.addEventListener("change", draw);
  new MutationObserver(draw).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
})();
"""

STYLED_STATUSES = ("done", "blocked")
FLOWCHART_CLASS_DEFS = ("  classDef done stroke-width:3px", "  classDef blocked stroke-dasharray:6 3", "  classDef outside stroke-dasharray:2 3")
FLOWCHART_LEGEND = "Arrow: needs it first. Dotted line: can run in parallel. Thick border: done. Dashed border: blocked. Dotted border: in another iteration."


def as_list(value: object) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def escape(text: object) -> str:
    return html.escape(str(text), quote=True)


def inline_markup(text: object) -> str:
    escaped = escape(text)
    return BOLD_SPAN.sub(r"<b>\1</b>", CODE_SPAN.sub(r"<code>\1</code>", escaped))


def refs_markup(ids: Iterable[str]) -> str:
    return ", ".join(f'<span class="ref">{escape(identifier)}</span>' for identifier in ids) or NO_VALUE


def badge(css_class: str, label: str) -> str:
    return f'<span class="badge {escape(css_class)}">{escape(label)}</span>'


def table(css_class: str, headers: Iterable[str], rows: Iterable[str]) -> str:
    header_cells = "".join(f"<th>{escape(header)}</th>" for header in headers)
    return f'<div class="scroll"><table class="{css_class}"><tr>{header_cells}</tr>' + "".join(rows) + "</table></div>"


def mermaid_text(text: str) -> str:
    plain = WHITESPACE_RUN.sub(" ", text.replace("**", "").translate(MERMAID_REPLACEMENTS)).strip()
    if len(plain) <= MERMAID_LABEL_MAX_CHARS:
        return plain
    return plain[: MERMAID_LABEL_MAX_CHARS - len(LABEL_ELLIPSIS)].rstrip() + LABEL_ELLIPSIS


def mermaid_node(feature_id: str) -> str:
    return "F_" + MERMAID_NODE_UNSAFE.sub("_", feature_id)


def load_roadmap(data_path: Path) -> dict:
    try:
        roadmap = json.loads(data_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise SystemExit(f"{data_path}: no such file") from None
    except IsADirectoryError:
        raise SystemExit(f"{data_path}: is a folder; pass the module folder that holds {ROADMAP_FILE}") from None
    except json.JSONDecodeError as error:
        raise SystemExit(f"{data_path}: not valid JSON ({error})") from None
    if not isinstance(roadmap, dict):
        raise SystemExit(f"{data_path}: the top level must be a JSON object")
    return roadmap


def split_flow_items(inner: str) -> list[str]:
    items: list[str] = []
    current = ""
    quote: str | None = None
    for character in inner:
        if character in "\"'" and quote in (None, character):
            quote = None if quote else character
        if character == "," and quote is None:
            items.append(current.strip())
            current = ""
            continue
        current += character
    items.append(current.strip())
    return items


def frontmatter_value(raw_value: str) -> object:
    text = raw_value.strip()
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        return [frontmatter_value(item) for item in split_flow_items(inner)] if inner else []
    if text.startswith('"'):
        try:
            return json.loads(text)
        except ValueError:
            return text.strip('"')
    if text.startswith("'") and text.endswith("'"):
        return text[1:-1].replace("''", "'")
    if text in ("", "null", "~"):
        return None
    if text in ("true", "false"):
        return text == "true"
    return text


def read_record(record_path: Path) -> tuple[dict, str]:
    """Frontmatter fields and Markdown body of one record file."""
    text = record_path.read_text(encoding="utf-8")
    if not text.startswith(FRONTMATTER_FENCE):
        raise SystemExit(f"{record_path}: no frontmatter")
    header, separator, body = text[len(FRONTMATTER_FENCE) :].partition(FRONTMATTER_END)
    if not separator:
        raise SystemExit(f"{record_path}: no closing frontmatter line")
    fields: dict = {}
    block_list_key: str | None = None
    for line in header.splitlines():
        stripped = line.strip()
        if block_list_key and stripped.startswith("- "):
            fields[block_list_key].append(frontmatter_value(stripped[2:]))
            continue
        if line.startswith((" ", "\t")) or ":" not in line:
            continue
        key, _, raw_value = line.partition(":")
        block_list_key = key.strip() if not raw_value.strip() else None
        fields[key.strip()] = [] if block_list_key else frontmatter_value(raw_value)
    return fields, body


def body_section(body: str, heading: str) -> str | None:
    lines: list[str] = []
    inside = False
    for line in body.splitlines():
        if line.startswith("## "):
            if inside:
                break
            inside = line[3:].strip() == heading
            continue
        if inside:
            lines.append(line)
    text = "\n".join(lines).strip()
    return None if not text or text == EMPTY_SECTION else text


def one_line(text: str) -> str:
    return WHITESPACE_RUN.sub(" ", text).strip()


def record_files(folder: Path, file_name: re.Pattern[str]) -> list[Path]:
    if not folder.is_dir():
        return []
    return sorted(path for path in folder.iterdir() if path.is_file() and file_name.match(path.name))


def qa_answers(qa_path: Path) -> dict[str, str]:
    if not qa_path.is_file():
        return {}
    text = qa_path.read_text(encoding="utf-8")
    headings = list(QA_BLOCK_HEADING.finditer(text))
    answers: dict[str, str] = {}
    for position, heading in enumerate(headings):
        block_end = headings[position + 1].start() if position + 1 < len(headings) else len(text)
        answer = QA_ANSWER_LINE.search(text, heading.end(), block_end)
        if answer:
            answers[heading.group(1)] = answer.group(1).strip()
    return answers


def partial_answer(body: str) -> str | None:
    section = body_section(body, "Partial answer")
    if section is None:
        return None
    parts = [match.group(1).strip() if (match := PARTIAL_ANSWER_LINE.match(line.strip())) else line.strip().removeprefix("- ") for line in section.splitlines() if line.strip()]
    return " ".join(parts)


def question_record(fields: dict, body: str, answers: dict[str, str]) -> dict:
    question = {key: fields.get(key) for key in QUESTION_FIELDS}
    title = TITLE_LINE.search(body)
    question["question"] = one_line(body_section(body, "Question") or (title.group(1) if title else ""))
    if question["status"] == "answered":
        question["answer"] = answers.get(question["id"])
    elif question["status"] == "partial":
        question["answer"] = partial_answer(body)
    else:
        question["answer"] = None
    return question


def module_questions(memory_root: Path, module: str, answers: dict[str, str]) -> list[dict]:
    questions = []
    for folder in QUESTION_FOLDERS:
        for path in record_files(memory_root / folder, QUESTION_FILE):
            fields, body = read_record(path)
            if fields.get("module") == module:
                questions.append(question_record(fields, body, answers))
    return questions


def module_decisions(memory_root: Path, module: str) -> list[dict]:
    decisions = []
    for path in record_files(memory_root / DECISIONS_FOLDER, DECISION_FILE):
        fields, body = read_record(path)
        if module in as_list(fields.get("modules")):
            decision = {key: fields.get(key) for key in DECISION_FIELDS}
            decision["decision"] = one_line(body_section(body, "Decision") or "")
            decisions.append(decision)
    return decisions


def module_evidence(module_dir: Path) -> list[dict]:
    return [{key: fields.get(key) for key in EVIDENCE_FIELDS} for fields, _ in (read_record(path) for path in record_files(module_dir / EVIDENCE_FOLDER, EVIDENCE_FILE))]


def load_module(module_dir: Path) -> dict:
    """The roadmap of one module folder, with its questions, decisions and evidence read from the STANDARD v1.0 files."""
    roadmap = load_roadmap(module_dir / ROADMAP_FILE)
    memory_root = module_dir.resolve().parent.parent
    module = str(roadmap.get("module", module_dir.name))
    roadmap["questions"] = module_questions(memory_root, module, qa_answers(module_dir / QA_FILE))
    roadmap["decisions"] = module_decisions(memory_root, module)
    roadmap["evidence"] = module_evidence(module_dir)
    return roadmap


def load_source(source_path: Path) -> dict:
    return load_module(source_path) if source_path.is_dir() else load_roadmap(source_path)


def record_ids(kind: str, records: list, problems: list[str]) -> dict[str, dict]:
    known: dict[str, dict] = {}
    for position, record in enumerate(records, start=1):
        if not isinstance(record, dict):
            problems.append(f"{kind} #{position} is not an object")
        elif not isinstance(record.get("id"), str) or not record["id"].strip():
            problems.append(f"{kind} #{position} has no id")
        elif record["id"] in known:
            problems.append(f"{kind} {record['id']}: duplicate id")
        else:
            known[record["id"]] = record
    return known


def check_choice(label: str, field_name: str, value: object, allowed: tuple[str, ...], problems: list[str]) -> None:
    if value not in allowed:
        problems.append(f"{label}: {field_name} {value} is not one of {', '.join(allowed)}")


def feature_problems(feature_id: str, feature: dict, iteration_ids: set[str], feature_ids: set[str]) -> list[str]:
    label = f"feature {feature_id}"
    problems: list[str] = []
    if "iteration" not in feature:
        problems.append(f"{label}: has no iteration")
    elif feature["iteration"] not in iteration_ids:
        problems.append(f"{label}: unknown iteration {feature['iteration']}")
    if not isinstance(feature.get("title"), str) or not feature["title"].strip():
        problems.append(f"{label}: has no title")
    check_choice(label, "status", feature.get("status"), FEATURE_STATUSES, problems)
    if not isinstance(feature.get("priority"), int) or isinstance(feature.get("priority"), bool):
        problems.append(f"{label}: priority must be an integer")
    for link_field in ("depends_on", "parallel_with"):
        links = feature.get(link_field, [])
        if not isinstance(links, list):
            problems.append(f"{label}: {link_field} must be a list")
            continue
        for linked_id in links:
            if linked_id == feature_id:
                problems.append(f"{label}: {link_field} names the feature itself")
            elif linked_id not in feature_ids:
                problems.append(f"{label}: {link_field} names unknown feature {linked_id}")
    return problems


def roadmap_problems(roadmap: dict) -> list[str]:
    problems = [f"missing top-level field {key}" for key in REQUIRED_TOP_LEVEL if key not in roadmap]
    for key in ("iterations", "features", *OPTIONAL_RECORD_LISTS):
        if key in roadmap and not isinstance(roadmap[key], list):
            problems.append(f"{key} must be a list")
    if problems:
        return problems
    iterations = record_ids("iteration", roadmap["iterations"], problems)
    for iteration_id, iteration in iterations.items():
        if not isinstance(iteration.get("goal"), str) or not iteration["goal"].strip():
            problems.append(f"iteration {iteration_id}: has no goal")
    features = record_ids("feature", roadmap["features"], problems)
    for feature_id, feature in features.items():
        problems.extend(feature_problems(feature_id, feature, set(iterations), set(features)))
    linkable_ids = set(iterations) | set(features)
    for question_id, question in record_ids("question", roadmap.get("questions", []), problems).items():
        label = f"question {question_id}"
        check_choice(label, "priority", question.get("priority"), PRIORITIES, problems)
        check_choice(label, "status", question.get("status"), QUESTION_STATUSES, problems)
        problems.extend(f"{label}: feature names unknown feature or iteration {linked_id}" for linked_id in as_list(question.get("feature")) if linked_id not in linkable_ids)
    for decision_id, decision in record_ids("decision", roadmap.get("decisions", []), problems).items():
        check_choice(f"decision {decision_id}", "status", decision.get("status"), DECISION_STATUSES, problems)
    for evidence_id, evidence in record_ids("evidence", roadmap.get("evidence", []), problems).items():
        check_choice(f"evidence {evidence_id}", "result", evidence.get("result"), EVIDENCE_RESULTS, problems)
        problems.extend(f"evidence {evidence_id}: feature names unknown feature {linked_id}" for linked_id in as_list(evidence.get("feature")) if linked_id not in features)
    return problems


def refuse_invalid(roadmap: dict) -> None:
    problems = roadmap_problems(roadmap)
    if problems:
        raise SystemExit(f"invalid roadmap data ({len(problems)} problem(s)):\n" + "\n".join(f"- {problem}" for problem in problems))


def ordered_features(features: Iterable[dict]) -> list[dict]:
    return sorted(features, key=lambda feature: (feature["priority"], feature["id"]))


def iteration_features(roadmap: dict, iteration_id: str) -> list[dict]:
    return ordered_features(feature for feature in roadmap["features"] if feature["iteration"] == iteration_id and feature["status"] != RETIRED_STATUS)


def iteration_status(features: list[dict]) -> str:
    statuses = {feature["status"] for feature in features}
    if statuses and statuses == {"done"}:
        return "done"
    if "blocked" in statuses:
        return "blocked"
    if statuses & {"in_progress", "done"}:
        return "in_progress"
    return "pending"


def blocking_questions_by_feature(roadmap: dict) -> dict[str, list[str]]:
    needed_by: dict[str, list[str]] = {}
    for question in sorted(roadmap.get("questions", []), key=lambda question: question["id"]):
        if question.get("blocking"):
            for linked_id in as_list(question.get("feature")):
                needed_by.setdefault(linked_id, []).append(question["id"])
    return needed_by


def tier_deadline(tier_position: int, iteration_ids: list[str]) -> str:
    if tier_position >= len(iteration_ids):
        return "later"
    if tier_position == len(PRIORITIES) - 1:
        return f"{iteration_ids[tier_position]} and later"
    return f"answer before {iteration_ids[tier_position]}"


def node_line(feature_id: str, label: str) -> str:
    return f'  {mermaid_node(feature_id)}["{mermaid_text(label)}"]'


def outside_node_lines(features: list[dict], features_by_id: dict[str, dict]) -> list[str]:
    in_iteration = {feature["id"] for feature in features}
    linked_ids = (linked_id for feature in features for linked_id in (*feature.get("depends_on", []), *feature.get("parallel_with", [])))
    lines = []
    for outside_id in dict.fromkeys(linked_id for linked_id in linked_ids if linked_id not in in_iteration):
        outside = features_by_id[outside_id]
        lines.append(node_line(outside_id, f"{outside_id} ({outside['iteration']}) {outside['title']}"))
        lines.append(f"  class {mermaid_node(outside_id)} outside")
    return lines


def parallel_lines(features: list[dict]) -> list[str]:
    pairs = dict.fromkeys(tuple(sorted((feature["id"], partner_id))) for feature in features for partner_id in feature.get("parallel_with", []))
    return [f"  {mermaid_node(first)} -.- {mermaid_node(second)}" for first, second in pairs]


def finish_lines(iteration_id: str, features: list[dict]) -> list[str]:
    needed_inside = {needed_id for feature in features for needed_id in feature.get("depends_on", [])}
    finish_node = "END_" + MERMAID_NODE_UNSAFE.sub("_", iteration_id)
    lines = [f'  {finish_node}(["{mermaid_text(iteration_id + " done")}"])']
    return lines + [f"  {mermaid_node(feature['id'])} --> {finish_node}" for feature in features if feature["id"] not in needed_inside]


def flowchart_source(iteration_id: str, features: list[dict], features_by_id: dict[str, dict]) -> str:
    lines = ["flowchart LR", *(node_line(feature["id"], f"{feature['id']} {feature['title']}") for feature in features)]
    lines.extend(outside_node_lines(features, features_by_id))
    lines.extend(f"  {mermaid_node(needed_id)} --> {mermaid_node(feature['id'])}" for feature in features for needed_id in feature.get("depends_on", []))
    lines.extend(parallel_lines(features))
    lines.extend(finish_lines(iteration_id, features))
    lines.extend(f"  class {mermaid_node(feature['id'])} {feature['status']}" for feature in features if feature["status"] in STYLED_STATUSES)
    lines.extend(FLOWCHART_CLASS_DEFS)
    return "\n".join(lines) + "\n"


def task_row(feature: dict, needed_questions: dict[str, list[str]]) -> str:
    needs = [*feature.get("depends_on", []), *needed_questions.get(feature["id"], [])]
    cells = [
        f'<td class="id">{escape(feature["id"])}</td>',
        f"<td>{inline_markup(feature['title'])}</td>",
        f'<td class="refs">{refs_markup(feature.get("parallel_with", []))}</td>',
        f'<td class="refs">{refs_markup(needs)}</td>',
        f"<td>{badge(feature['status'], FEATURE_STATUS_LABELS[feature['status']])}</td>",
    ]
    return f'<tr data-feature="{escape(feature["id"])}">' + "".join(cells) + "</tr>"


def iteration_section(iteration: dict, roadmap: dict, needed_questions: dict[str, list[str]]) -> str:
    features = iteration_features(roadmap, iteration["id"])
    features_by_id = {feature["id"]: feature for feature in roadmap["features"]}
    done_when = inline_markup(iteration["done_when"]) if iteration.get("done_when") else '<span class="muted">not written yet</span>'
    parts = [
        f'<section id="iteration-{escape(iteration["id"])}" class="iteration">',
        f"<h3>{escape(iteration['id'])} — {inline_markup(iteration['goal'])} {badge(iteration_status(features), FEATURE_STATUS_LABELS[iteration_status(features)])}</h3>",
        f'<p class="done"><b>Done when:</b> {done_when}</p>',
    ]
    if iteration.get("acceptance"):
        parts.append("<ul>" + "".join(f"<li>{inline_markup(criterion)}</li>" for criterion in iteration["acceptance"]) + "</ul>")
    if features:
        parts.append(f'<div class="diagram"><div class="mermaid-out" hidden></div><pre class="mermaid-src">{escape(flowchart_source(iteration["id"], features, features_by_id))}</pre></div>')
        parts.append(f'<p class="caption">{escape(FLOWCHART_LEGEND)}</p>')
        parts.append(table("tasks", ("Task", "What", "Parallel with", "Needs", "Status"), (task_row(feature, needed_questions) for feature in features)))
    else:
        parts.append('<p class="muted">No features in this iteration yet.</p>')
    parts.append("</section>")
    return "\n".join(parts)


def iterations_overview(roadmap: dict) -> str:
    rows = []
    for iteration in roadmap["iterations"]:
        features = iteration_features(roadmap, iteration["id"])
        done_count = sum(feature["status"] == "done" for feature in features)
        status = iteration_status(features)
        rows.append(
            f'<tr><td class="id"><a href="#iteration-{escape(iteration["id"])}">{escape(iteration["id"])}</a></td><td>{inline_markup(iteration["goal"])}</td>'
            f"<td>{done_count} of {len(features)}</td><td>{badge(status, FEATURE_STATUS_LABELS[status])}</td></tr>"
        )
    return table("iterations", ("Iteration", "Goal", "Features done", "Status"), rows)


def where_we_are_section(roadmap: dict) -> str:
    features = [feature for feature in roadmap["features"] if feature["status"] != RETIRED_STATUS]
    questions = roadmap.get("questions", [])
    stats = [
        (sum(feature["status"] == "done" for feature in features), f"of {len(features)} features done"),
        (sum(feature["status"] == "in_progress" for feature in features), "in progress"),
        (sum(feature["status"] == "blocked" for feature in features), "blocked"),
        (sum(question["status"] != "answered" for question in questions), "questions not fully answered"),
    ]
    stat_tiles = "".join(f'<div class="stat"><b>{count}</b>{escape(label)}</div>' for count, label in stats)
    summary = inline_markup(roadmap.get("summary") or "")
    return f'<section id="where-we-are">\n<h2>Where we are</h2>\n<p>{summary}</p>\n<div class="stats">{stat_tiles}</div>\n</section>'


def iterations_section(roadmap: dict) -> str:
    needed_questions = blocking_questions_by_feature(roadmap)
    body = [iteration_section(iteration, roadmap, needed_questions) for iteration in roadmap["iterations"]]
    return '<section id="iterations">\n<h2>Iterations</h2>\n' + iterations_overview(roadmap) + "\n" + "\n".join(body) + "\n</section>"


def question_row(question: dict) -> str:
    if question.get("answer"):
        answer = inline_markup(question["answer"])
    else:
        answer = f'<span class="muted">{ANSWER_NOT_IN_QA}</span>' if question["status"] == "answered" else NO_VALUE
    cells = [
        f'<td class="id">{escape(question["id"])}</td>',
        f"<td>{inline_markup(question.get('question', ''))}</td>",
        f"<td>{badge(question['status'], QUESTION_STATUS_LABELS[question['status']])}</td>",
        f'<td class="refs">{refs_markup(as_list(question.get("feature")))}</td>',
        f"<td>{answer}</td>",
    ]
    return f'<tr data-question="{escape(question["id"])}">' + "".join(cells) + "</tr>"


def questions_section(roadmap: dict) -> str:
    questions = sorted(roadmap.get("questions", []), key=lambda question: question["id"])
    iteration_ids = [iteration["id"] for iteration in roadmap["iterations"]]
    legend_parts = [f'{badge(status, QUESTION_STATUS_LABELS[status])}<span data-count="{status}">{sum(question["status"] == status for question in questions)}</span>' for status in QUESTION_STATUSES]
    meanings = " · ".join(f"<b>{QUESTION_STATUS_LABELS[status]}</b> = {escape(QUESTION_STATUS_MEANINGS[status])}" for status in QUESTION_STATUSES)
    parts = ['<section id="questions">', "<h2>Questions by deadline</h2>", f'<p class="legend">{meanings}.<br>{"".join(legend_parts)}</p>']
    for tier_position, tier in enumerate(PRIORITIES):
        tier_questions = [question for question in questions if question["priority"] == tier]
        parts.append(f'<section id="questions-{tier}" class="tier">')
        parts.append(f"<h3>{badge(tier.lower(), tier)} {escape(tier_deadline(tier_position, iteration_ids))}</h3>")
        if tier_questions:
            parts.append(table("questions", ("#", "Question", "Status", "For", "Answer"), (question_row(question) for question in tier_questions)))
        else:
            parts.append('<p class="muted">No questions in this tier.</p>')
        parts.append("</section>")
    parts.append("</section>")
    return "\n".join(parts)


def decision_prefix(decision_id: str) -> str:
    match = DECISION_NUMBER.match(decision_id)
    return match.group(1) if match else decision_id


def decision_order(decision: dict) -> tuple[int, str, int, str]:
    prefix = decision_prefix(decision["id"])
    match = DECISION_NUMBER.match(decision["id"])
    prefix_position = DECISION_PREFIX_ORDER.index(prefix) if prefix in DECISION_PREFIX_ORDER else len(DECISION_PREFIX_ORDER)
    return (prefix_position, prefix, int(match.group(2)) if match else 0, decision["id"])


def decision_author(decision: dict) -> str:
    decided_by = str(decision.get("decided_by") or NO_VALUE)
    person = decided_by.removeprefix(HUMAN_PREFIX).capitalize() if decided_by.startswith(HUMAN_PREFIX) else decided_by
    desk = decision.get("desk") or DESK_BY_PREFIX.get(decision_prefix(decision["id"]), NO_VALUE)
    return f'{escape(person)} <span class="muted">· {escape(desk)}</span>'


def fold_reason(decision: dict) -> str | None:
    if decision["status"] == ALWAYS_IN_VIEW_STATUS:
        return None
    if decision["status"] in FOLDED_STATUSES:
        return decision["status"]
    return decision["category"] if decision.get("category") in FOLDED_CATEGORIES else None


def is_folded(decision: dict) -> bool:
    return fold_reason(decision) is not None


def decision_row(decision: dict) -> str:
    status = decision["status"]
    links = [*(f"supersedes {decision_id}" for decision_id in as_list(decision.get("supersedes"))), *(f"superseded by {decision_id}" for decision_id in as_list(decision.get("superseded_by")))]
    cells = [
        f'<td class="id">{escape(decision["id"])}</td>',
        f"<td>{inline_markup(decision.get('decision', ''))}</td>",
        f"<td>{badge(status, DECISION_STATUS_LABELS[status])}</td>",
        f"<td>{escape(decision.get('category') or NO_VALUE)}</td>",
        f'<td class="by">{decision_author(decision)}</td>',
        f'<td class="refs">{refs_markup(as_list(decision.get("question")))}</td>',
        f'<td class="refs">{escape("; ".join(links) or NO_VALUE)}</td>',
    ]
    return f'<tr data-decision="{escape(decision["id"])}">' + "".join(cells) + "</tr>"


def decisions_table(decisions: list[dict]) -> str:
    return table("decisions", ("Id", "Decision", "Status", "Category", "By", "Question", "Links"), (decision_row(decision) for decision in decisions))


def decisions_summary(decisions: list[dict]) -> str:
    prefixes = [*ALWAYS_COUNTED_PREFIXES, *sorted({decision_prefix(decision["id"]) for decision in decisions} - set(ALWAYS_COUNTED_PREFIXES), key=lambda prefix: decision_order({"id": prefix + "-0"}))]
    by_author = " · ".join(
        f'<b><span data-decisions="{escape(prefix)}">{sum(decision_prefix(decision["id"]) == prefix for decision in decisions)}</span></b> {escape(prefix)} {escape(PREFIX_MEANINGS.get(prefix, ""))}'.rstrip() for prefix in prefixes
    )
    by_status = ", ".join(f"{count} {DECISION_STATUS_LABELS[status]}" for status in DECISION_STATUSES if (count := sum(decision["status"] == status for decision in decisions)))
    return f"{len(decisions)} decisions: {by_author}.<br>{by_status or 'none yet'}."


def decisions_section(roadmap: dict, decisions_view: str = "all") -> str:
    decisions = sorted(roadmap.get("decisions", []), key=decision_order)
    parts = ['<section id="decisions">', "<h2>Decisions</h2>", f"<p>{decisions_summary(decisions)}</p>"]
    if not decisions:
        parts.append('<p class="muted">No decisions yet.</p>')
    elif decisions_view == "all":
        parts.append(decisions_table(decisions))
    else:
        in_view = [decision for decision in decisions if not is_folded(decision)]
        folded = [decision for decision in decisions if is_folded(decision)]
        reasons = " and ".join(reason for reason in FOLD_REASONS if any(fold_reason(decision) == reason for decision in folded))
        parts.append(f'<p class="caption"><span data-shown>{len(in_view)}</span> in view: active and pending-review decisions. <span data-folded>{len(folded)}</span> folded below{": " + escape(reasons) if reasons else ""}.</p>')
        if not any(decision.get("category") for decision in decisions):
            parts.append(f'<p class="caption">{UNCATEGORISED_NOTE} Today only {escape(reasons or "superseded")} decisions fold.</p>')
        parts.append(decisions_table(in_view) if in_view else '<p class="muted">No decisions in view.</p>')
        if folded:
            parts.append(f'<details class="more-decisions"><summary>Show {len(folded)} more: {escape(reasons)}</summary>\n{decisions_table(folded)}\n</details>')
    parts.append("</section>")
    return "\n".join(parts)


def evidence_row(evidence: dict) -> str:
    cells = [
        f'<td class="id">{escape(evidence["id"])}</td>',
        f"<td>{inline_markup(evidence.get('criterion', ''))}</td>",
        f'<td class="refs">{refs_markup(as_list(evidence.get("feature")))}</td>',
        f"<td>{badge(evidence['result'], evidence['result'])}</td>",
        f"<td>{inline_markup(evidence.get('checker', ''))}</td>",
        f'<td class="refs">{escape(evidence.get("artifact_rev") or NO_VALUE)}</td>',
        f"<td>{inline_markup(evidence.get('ref') or NO_VALUE)}</td>",
    ]
    return "<tr>" + "".join(cells) + "</tr>"


def evidence_section(roadmap: dict) -> str:
    records = sorted(roadmap.get("evidence", []), key=lambda evidence: evidence["id"])
    counts = ", ".join(f"{sum(evidence['result'] == result for evidence in records)} {result}" for result in EVIDENCE_RESULTS)
    body = table("evidence", ("Id", "Criterion", "Feature", "Result", "Checker", "Rev", "Ref"), (evidence_row(evidence) for evidence in records)) if records else '<p class="muted">No evidence yet.</p>'
    return f'<section id="evidence">\n<h2>Evidence</h2>\n<p>{len(records)} records: {counts}.</p>\n{body}\n</section>'


def page_title(roadmap: dict) -> str:
    return f"{str(roadmap['module']).replace('-', ' ').capitalize()} roadmap"


def table_of_contents(roadmap: dict) -> str:
    anchors = [("where-we-are", "Where we are"), ("iterations", "Iterations")]
    anchors.extend((f"iteration-{iteration['id']}", iteration["id"]) for iteration in roadmap["iterations"])
    anchors.extend([("questions", "Questions"), ("decisions", "Decisions"), ("evidence", "Evidence")])
    return '<nav class="toc" aria-label="Sections">' + "".join(f'<a href="#{escape(anchor)}">{escape(label)}</a>' for anchor, label in anchors) + "</nav>"


def render_page(roadmap: dict, decisions_view: str = "all") -> str:
    if decisions_view not in DECISION_VIEWS:
        raise ValueError(f"decisions view {decisions_view} is not one of {', '.join(DECISION_VIEWS)}")
    title = page_title(roadmap)
    blocks = "\n".join((where_we_are_section(roadmap), iterations_section(roadmap), questions_section(roadmap), decisions_section(roadmap, decisions_view), evidence_section(roadmap)))
    return (
        "<!doctype html>\n"
        '<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{escape(title)}</title>\n<style>{PAGE_STYLE}</style>\n</head>\n<body>\n"
        f'<div class="page">\n<div class="eyebrow">{escape(roadmap["module"])} · team roadmap · rendered from data</div>\n'
        f"<h1>{escape(title)}</h1>\n{table_of_contents(roadmap)}\n{blocks}\n</div>\n"
        f'<script src="{MERMAID_SCRIPT_URL}"></script>\n<script>{DRAW_SCRIPT}</script>\n</body>\n</html>\n'
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="render_roadmap", description="Render a team roadmap page (one self-contained HTML file) from roadmap data.", epilog=DATA_HELP, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", help="module folder (modules/<m> in the memory folder) or roadmap data file (JSON); see below")
    parser.add_argument("--output", "-o", help="write the page here; default: standard output")
    parser.add_argument("--decisions", choices=DECISION_VIEWS, default="all", help="decisions block: all (default) or folded")
    return parser


def main(argv: list[str]) -> int:
    args = build_parser().parse_args(argv)
    roadmap = load_source(Path(args.source))
    refuse_invalid(roadmap)
    page = render_page(roadmap, args.decisions)
    if args.output:
        Path(args.output).write_bytes(page.encode("utf-8"))
    else:
        sys.stdout.write(page)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
