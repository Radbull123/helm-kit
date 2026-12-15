"""A task or a question names its brief by a pointer, and the reply carries the brief, or why it cannot be shown: entered over
HTTP through the real app on a real memory folder with real files and links; every expected value is written by hand."""

from __future__ import annotations

import json
import os
import shutil
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from control_plane.tests.control_plane_runs import (LOOPBACK, MEMORY_FOLDER, PUBLIC_PORT, api_client, checked_by_hand, memory_locations,
                                                   opened, run_the_reload_check)
from control_plane.tests.record_memory import record_text
from harness_control_plane.main import LaunchSlot
from harness_control_plane.memory.briefs import read_sections, sections_of
from harness_control_plane.models import FrozenModel
from kit.tests.helm_kit_runs import make_repo

MODULE = "billing"
ROADMAP_MODULE = "Billing desk"  # the roadmap's own module value; a task's own module is its folder
OTHER_MODULE = "shipping"
TASK_ID, NEIGHBOUR_ID = "BIL-901", "BIL-902"
QUESTION_ID = "Q-billing-9001"
DECISION_ID = "D-T-9001"
TASK_PATH, NEIGHBOUR_PATH = f"/api/tasks/{TASK_ID}", f"/api/tasks/{NEIGHBOUR_ID}"
QUESTION_PATH = f"/api/questions/{QUESTION_ID}"
DOMAIN = f"modules/{MODULE}/domain"
BRIEFS_FILE = f"{DOMAIN}/briefs.md"
ROADMAP_FILE = f"modules/{MODULE}/roadmap.json"
QUESTION_FILE = f"inbox/helm/{QUESTION_ID}.md"
ABSENT = object()  # a feature or a question with no brief key at all
BRIEFS_TEXT = (f'# Billing briefs\n\n## <a id="{TASK_ID}"></a>Brief · {TASK_ID} · Yearly numbers\n\nNumber invoices per calendar year.\n\n'
               f'## <a id="{NEIGHBOUR_ID}"></a>Brief · {NEIGHBOUR_ID} · Senders\n\nName the sender on every invoice.\n\n'
               f'## <a id="{QUESTION_ID}"></a>Brief · {QUESTION_ID} · Who signs\n\nThe billing desk signs each invoice.\n')
TASK_BRIEF = "Brief · BIL-901 · Yearly numbers\n\nNumber invoices per calendar year."
QUESTION_BRIEF = "Brief · Q-billing-9001 · Who signs\n\nThe billing desk signs each invoice."
NEIGHBOUR_SHOWN = {"state": "shown", "file": BRIEFS_FILE, "anchor": NEIGHBOUR_ID,
                   "text": "Brief · BIL-902 · Senders\n\nName the sender on every invoice."}
MARKER = "planted-outside-the-domain-folder"
PLANTED = f'## <a id="{TASK_ID}"></a>Brief · {TASK_ID} · Planted\n\n{MARKER}\n'


def pointer(record_id: str, file: str = BRIEFS_FILE) -> str:
    return f"{file}#{record_id}"


def roadmap_text(task_brief: object = ABSENT) -> str:
    """BIL-901 carries `task_brief` when given; BIL-902 always points at its own brief."""
    task = {"id": TASK_ID, "title": "Number invoices per year", "status": "pending"}
    neighbour = {"id": NEIGHBOUR_ID, "title": "Name the sender", "status": "pending", "brief": pointer(NEIGHBOUR_ID)}
    features = [task if task_brief is ABSENT else {**task, "brief": task_brief}, neighbour]
    return json.dumps({"module": ROADMAP_MODULE, "features": features}) + "\n"


def question_text(brief_line: str | None = None, module_line: str = MODULE) -> str:
    """The question's file, its brief and module front-matter lines written as given, quotes and all."""
    front = {"id": QUESTION_ID, "status": "open", "module": module_line, "recorded_at": "2026-03-01T09:00:00Z",
             "recorded_by": "claude-code", "source": "chat 2026-03-01"}
    if brief_line is not None:
        front["brief"] = brief_line
    return record_text(front, f"# {QUESTION_ID} · Who signs the invoice?\n\n## Context\nThe tax office asks.\n\n## Question\nWhich desk?\n")


def memory_files(task_brief: object = ABSENT, question_brief: str | None = None, question_module: str = MODULE,
                 extra: Mapping[str, str] | None = None) -> dict[str, str]:
    decision = record_text({"id": DECISION_ID, "status": "active", "brief": f'"{pointer(DECISION_ID)}"',
                            "recorded_at": "2026-03-02T10:00:00Z", "recorded_by": "claude-code", "source": "chat 2026-03-02"},
                           f"# {DECISION_ID} · Invoices are numbered per year\n\n## Decision\nNumber them per year.\n")
    return {"STANDARD.md": "# STANDARD\n", ROADMAP_FILE: roadmap_text(task_brief), QUESTION_FILE: question_text(question_brief, question_module),
            f"decisions/{DECISION_ID}.md": decision, BRIEFS_FILE: BRIEFS_TEXT, **(extra or {})}


def made_memory(tmp_path: Path, environ: dict[str, str], files: Mapping[str, str]) -> Path:
    return make_repo(tmp_path / "project" / MEMORY_FOLDER, environ, files)


def client_of(memory: Path) -> TestClient:
    return api_client(memory_locations(memory.parent, memory))


def unresolved(file: str, anchor: str, reason: str, module: str = MODULE) -> dict[str, str]:
    return {"state": "unresolved", "file": file, "anchor": anchor, "module": module, "reason": reason}

FENCE = "```"

SECTION_CASES = [
    pytest.param(f'# Briefs\n\n## <a id="BIL-901"></a>Brief · BIL-901 · Yearly numbers\n\nNumber invoices per year.\n\n### Scope\n'
                 f'Every invoice.\n\n{FENCE}\n## not a heading\n{FENCE}\n\n## <a id="BIL-902"></a>Brief · BIL-902 · Senders\n\nName the sender.\n',
                 {"BIL-901": f"Brief · BIL-901 · Yearly numbers\n\nNumber invoices per year.\n\n### Scope\nEvery invoice.\n\n{FENCE}\n"
                             f"## not a heading\n{FENCE}",
                  "BIL-902": "Brief · BIL-902 · Senders\n\nName the sender."},
                 id="a ## brief passes a ### and a fenced ## line and ends at the next ##"),
    pytest.param('## <a id="BIL-901"></a>Brief · BIL-901 · Yearly numbers ##\n\nNumber invoices per year.\n\n# Senders\n\nNot part of it.\n',
                 {"BIL-901": "Brief · BIL-901 · Yearly numbers\n\nNumber invoices per year."},
                 id="a ## brief, its closing #s dropped, ends at a following #"),
    pytest.param('# Briefs\n\n## <a id="BIL-901"></a>Brief · BIL-901 · Yearly numbers\n\nNumber invoices per year.\n\n### Scope\nEvery invoice.\n',
                 {"BIL-901": "Brief · BIL-901 · Yearly numbers\n\nNumber invoices per year.\n\n### Scope\nEvery invoice."},
                 id="the last brief ends at the end of the file"),
    pytest.param(f'{FENCE}\n## <a id="BIL-901"></a>Brief · BIL-901 · An example\n{FENCE}\n', {},
                 id="an anchor on a heading line inside a fenced block opens no section"),
    pytest.param(f'## <a id="BIL-901"></a>Brief · BIL-901 · Yearly numbers\n\n#31 merged the counter.\n\n{FENCE}sh\n~~~\n# a comment\n'
                 f'{FENCE}\nThe end.\n\n## Next\n',
                 {"BIL-901": f"Brief · BIL-901 · Yearly numbers\n\n#31 merged the counter.\n\n{FENCE}sh\n~~~\n# a comment\n{FENCE}\nThe end."},
                 id="a #word line outside a fence and a ~~~ line inside a backtick block end nothing"),
    pytest.param(f'## <a id="BIL-901"></a>Brief · BIL-901 · Yearly numbers\n\n{FENCE} not `a fence\n'
                 f'## <a id="BIL-902"></a>Brief · BIL-902 · Senders\n\nName the sender.\n',
                 {"BIL-901": f"Brief · BIL-901 · Yearly numbers\n\n{FENCE} not `a fence", "BIL-902": "Brief · BIL-902 · Senders\n\nName the sender."},
                 id="a backtick run whose info string holds a backtick opens no block"),
    pytest.param(f'## <a id="BIL-901"></a>Brief · BIL-901 · Yearly numbers\n\n````\n{FENCE}\n## shorter run\n```` sh\n## run with text\n````\n'
                 f'The end.\n\n## Next\n',
                 {"BIL-901": f"Brief · BIL-901 · Yearly numbers\n\n````\n{FENCE}\n## shorter run\n```` sh\n## run with text\n````\nThe end."},
                 id="a shorter run or a run with text after it closes no block"),
    pytest.param('## <a id="BIL-901"></a>Brief · BIL-901 · Yearly numbers\n\n    ## indented four spaces\n\nThe end.\n',
                 {"BIL-901": "Brief · BIL-901 · Yearly numbers\n\n    ## indented four spaces\n\nThe end."},
                 id="a ## indented four spaces is no heading"),
    pytest.param('## <a id="BIL-901"></a>Brief · BIL-901 · Yearly numbers\n\nPage one.\x0c## <a id="BIL-902"></a>Not a heading\n',
                 {"BIL-901": 'Brief · BIL-901 · Yearly numbers\n\nPage one.\x0c## <a id="BIL-902"></a>Not a heading'},
                 id="a form feed inside a line starts no line, so no heading"),
    pytest.param('## <a id="BIL-901"></a>Brief · BIL-901 · Yearly numbers\r\n\r\nNumber invoices per year.\r\n\r\n'
                 '## <a id="BIL-902"></a>Brief · BIL-902 · Senders\r\n\r\nName the sender.\r\n',
                 {"BIL-901": "Brief · BIL-901 · Yearly numbers\n\nNumber invoices per year.", "BIL-902": "Brief · BIL-902 · Senders\n\nName the sender."},
                 id="CRLF line endings end lines as LF does"),
    pytest.param('## <a id="BIL-901"></a>Brief · BIL-901 · Yearly numbers\r\rNumber invoices per year.\r\r'
                 '## <a id="BIL-902"></a>Brief · BIL-902 · Senders\r\rName the sender.\r',
                 {"BIL-901": "Brief · BIL-901 · Yearly numbers\n\nNumber invoices per year.", "BIL-902": "Brief · BIL-902 · Senders\n\nName the sender."},
                 id="a lone CR ends a line as LF does"),
]

ANCHOR_CASES = [
    pytest.param('## <a id="BIL-901"></a><a id="BIL-902"></a>Brief · shared\n\nOne text for both.\n',
                 {"BIL-901": "Brief · shared\n\nOne text for both.", "BIL-902": "Brief · shared\n\nOne text for both."},
                 id="two ids on one heading each take that heading"),
    pytest.param('## <a id="BIL-901"></a>Brief · first\n\nOne.\n\n## <a id="BIL-901"></a>Brief · second\n\nTwo.\n',
                 {"BIL-901": "Brief · first\n\nOne."}, id="an id given twice takes the first heading"),
]


@pytest.mark.parametrize(("text", "expected"), SECTION_CASES)
def test_sections_of__when_a_heading_line_outside_a_fence_holds_an_anchor__then_its_brief_runs_to_the_next_heading_as_high_or_the_end(
    text, expected
):
    assert sections_of(text) == expected


@pytest.mark.parametrize(("text", "expected"), ANCHOR_CASES)
def test_sections_of__when_heading_lines_hold_ids__then_each_id_takes_the_first_heading_that_holds_it(text, expected):
    assert sections_of(text) == expected


def test_record_reply__when_a_task_or_a_question_points_at_its_brief__then_only_its_reply_carries_it(
    tmp_path: Path, git_environ: dict[str, str]
):
    memory = made_memory(tmp_path, git_environ, memory_files(task_brief=pointer(TASK_ID), question_brief=f'"{pointer(QUESTION_ID)}"'))
    client = client_of(memory)

    briefs = {path: client.get(path).json()["brief"]
              for path in (TASK_PATH, QUESTION_PATH, f"/api/decisions/{DECISION_ID}")}

    assert briefs == {
        TASK_PATH: {"state": "shown", "file": BRIEFS_FILE, "anchor": TASK_ID, "text": TASK_BRIEF},
        QUESTION_PATH: {"state": "shown", "file": BRIEFS_FILE, "anchor": QUESTION_ID, "text": QUESTION_BRIEF},
        f"/api/decisions/{DECISION_ID}": None,
    }


def test_record_reply__when_the_pointed_file_name_holds_a_number_the_scrubber_hides__then_the_brief_is_shown(
    tmp_path: Path, git_environ: dict[str, str]
):
    numbered_file = f"{DOMAIN}/notes-20261215.md"  # eight digits, a run every reply scrubs
    memory = made_memory(tmp_path, git_environ, memory_files(task_brief=pointer(TASK_ID, numbered_file), extra={numbered_file: BRIEFS_TEXT}))

    brief = client_of(memory).get(TASK_PATH).json()["brief"]

    assert brief == {"state": "shown", "file": f"{DOMAIN}/notes-[number].md", "anchor": TASK_ID, "text": TASK_BRIEF}


class Planted(FrozenModel):
    """What a confinement case points BIL-901 at, and the brief the reply must carry for it."""

    pointer: str
    expected: dict[str, str]


def another_modules_file(memory: Path, outside: Path) -> Planted:
    (memory / "modules" / OTHER_MODULE / "domain").mkdir(parents=True)
    (memory / "modules" / OTHER_MODULE / "domain" / "briefs.md").write_text(PLANTED)
    file = f"modules/{OTHER_MODULE}/domain/briefs.md"
    return Planted(pointer=pointer(TASK_ID, file), expected=unresolved(file, TASK_ID, "elsewhere"))


def a_parent_step(memory: Path, outside: Path) -> Planted:
    (memory / "modules" / "x.md").write_text(PLANTED)
    value = pointer(TASK_ID, f"{DOMAIN}/../../x.md")
    return Planted(pointer=value, expected=unresolved(value, "", "elsewhere"))


def an_absolute_path(memory: Path, outside: Path) -> Planted:
    (outside / "x.md").write_text(PLANTED)
    value = pointer(TASK_ID, str(outside / "x.md"))
    return Planted(pointer=value, expected=unresolved(value, "", "elsewhere"))


def a_linked_file(memory: Path, outside: Path) -> Planted:
    (outside / "briefs.md").write_text(PLANTED)
    (memory / BRIEFS_FILE).unlink()
    (memory / BRIEFS_FILE).symlink_to(outside / "briefs.md")
    return Planted(pointer=pointer(TASK_ID), expected=unresolved(BRIEFS_FILE, TASK_ID, "no-file"))


def a_domain_folder_linked_outside(memory: Path, outside: Path) -> Planted:
    (outside / "domain").mkdir()
    (outside / "domain" / "briefs.md").write_text(PLANTED)
    shutil.rmtree(memory / DOMAIN)
    (memory / DOMAIN).symlink_to(outside / "domain", target_is_directory=True)
    return Planted(pointer=pointer(TASK_ID), expected=unresolved(BRIEFS_FILE, TASK_ID, "no-file"))


def a_domain_folder_linked_to_another_module(memory: Path, outside: Path) -> Planted:
    other_domain = memory / "modules" / OTHER_MODULE / "domain"
    other_domain.mkdir(parents=True)
    (other_domain / "briefs.md").write_text(PLANTED)
    shutil.rmtree(memory / DOMAIN)
    (memory / DOMAIN).symlink_to(other_domain, target_is_directory=True)
    return Planted(pointer=pointer(TASK_ID), expected=unresolved(BRIEFS_FILE, TASK_ID, "no-file"))


def a_module_folder_linked_outside(memory: Path, outside: Path) -> Planted:
    shutil.move(memory / "modules" / MODULE, outside / MODULE)
    (outside / MODULE / "domain" / "briefs.md").write_text(PLANTED)
    (memory / "modules" / MODULE).symlink_to(outside / MODULE, target_is_directory=True)
    return Planted(pointer=pointer(TASK_ID), expected=unresolved(BRIEFS_FILE, TASK_ID, "no-file"))


@pytest.mark.parametrize("plant", [another_modules_file, a_parent_step, an_absolute_path, a_linked_file, a_domain_folder_linked_outside,
                                   a_domain_folder_linked_to_another_module, a_module_folder_linked_outside])
def test_record_reply__when_the_pointer_leaves_its_own_modules_domain_folder__then_no_reply_carries_the_file_it_names(
    tmp_path: Path, git_environ: dict[str, str], plant: Callable[[Path, Path], Planted]
):
    memory = made_memory(tmp_path, git_environ, memory_files())
    outside = tmp_path / "outside"
    outside.mkdir()
    planted = plant(memory, outside)
    (memory / ROADMAP_FILE).write_text(roadmap_text(planted.pointer))  # through a linked module folder too
    client = client_of(memory)

    listed, reply = client.get("/api/tasks"), client.get(TASK_PATH)

    assert [MARKER in listed.text, MARKER in reply.text, reply.json()["brief"]] == [False, False, planted.expected]


FOLDER = None  # in `extra`, a folder in place of a file


@pytest.mark.parametrize(("path", "briefs", "extra", "expected"), [
    pytest.param(TASK_PATH, {"task_brief": pointer(NEIGHBOUR_ID)}, {}, unresolved(BRIEFS_FILE, NEIGHBOUR_ID, "elsewhere"),
                 id="another record's id"),
    pytest.param(TASK_PATH, {"task_brief": 7}, {}, unresolved("7", "", "elsewhere"), id="a JSON number"),
    pytest.param(TASK_PATH, {"task_brief": ""}, {}, unresolved("", "", "elsewhere"), id="a task's empty value"),
    pytest.param(TASK_PATH, {"task_brief": None}, {}, unresolved("null", "", "elsewhere"), id="a task's null"),
    pytest.param(QUESTION_PATH, {"question_brief": "null"}, {}, unresolved("null", "", "elsewhere"), id="a question's null"),
    pytest.param(QUESTION_PATH, {"question_brief": f'"{pointer(QUESTION_ID)}"', "question_module": "[billing, shipping]"}, {},
                 unresolved(BRIEFS_FILE, QUESTION_ID, "elsewhere", module=""), id="a question whose module field is a list"),
    pytest.param(TASK_PATH, {"task_brief": pointer(TASK_ID, f"{DOMAIN}/absent.md")}, {},
                 unresolved(f"{DOMAIN}/absent.md", TASK_ID, "no-file"), id="a file that does not exist"),
    pytest.param(TASK_PATH, {"task_brief": pointer(TASK_ID, f"{DOMAIN}/INDEX.md")}, {f"{DOMAIN}/INDEX.md": PLANTED},
                 unresolved(f"{DOMAIN}/INDEX.md", TASK_ID, "no-file"), id="INDEX.md holding the anchor"),
    pytest.param(TASK_PATH, {"task_brief": pointer(TASK_ID, f"{DOMAIN}/folder.md")}, {f"{DOMAIN}/folder.md": FOLDER},
                 unresolved(f"{DOMAIN}/folder.md", TASK_ID, "no-file"), id="a folder named like a domain file"),
    pytest.param(TASK_PATH, {"task_brief": pointer(TASK_ID, f"{DOMAIN}/plain.md")},
                 {f"{DOMAIN}/plain.md": f'The brief of {TASK_ID} <a id="{TASK_ID}"></a> is on a plain line.\n'},
                 unresolved(f"{DOMAIN}/plain.md", TASK_ID, "no-anchor"), id="the anchor on a plain line"),
    pytest.param(TASK_PATH, {"task_brief": pointer(TASK_ID, f"{DOMAIN}/empty.md")},
                 {f"{DOMAIN}/empty.md": f'## <a id="{TASK_ID}"></a>\n## Next\n\nText.\n'},
                 unresolved(f"{DOMAIN}/empty.md", TASK_ID, "empty"), id="a heading holding only the anchor"),
])
def test_record_reply__when_its_brief_key_cannot_be_resolved__then_its_brief_is_unresolved_naming_why(
    tmp_path: Path, git_environ: dict[str, str], path: str, briefs: dict[str, Any], extra: dict[str, str | None], expected: dict[str, str]
):
    files = {name: text for name, text in extra.items() if text is not FOLDER}
    memory = made_memory(tmp_path, git_environ, memory_files(**briefs, extra=files))
    for name in extra.keys() - files.keys():
        (memory / name).mkdir()
    client = client_of(memory)

    reply = client.get(path)

    assert [reply.status_code, reply.json()["brief"]] == [200, expected]


def test_record_reply__when_another_tasks_pointer_names_a_folder__then_a_neighbours_brief_still_shows(
    tmp_path: Path, git_environ: dict[str, str]
):
    folder = f"{DOMAIN}/folder.md"
    memory = made_memory(tmp_path, git_environ, memory_files(task_brief=pointer(TASK_ID, folder)))
    (memory / folder).mkdir()

    neighbour = client_of(memory).get(NEIGHBOUR_PATH)

    assert neighbour.json()["brief"] == NEIGHBOUR_SHOWN


def test_record_reply__when_its_domain_file_is_edited__then_the_next_reload_check_serves_the_new_brief(
    tmp_path: Path, git_environ: dict[str, str]
):
    memory = made_memory(tmp_path, git_environ, memory_files(task_brief=pointer(TASK_ID)))
    slot = LaunchSlot()
    client = opened(TestClient(checked_by_hand(memory_locations(memory.parent, memory), slot), base_url=f"http://{LOOPBACK}:{PUBLIC_PORT}"))
    before = client.get(TASK_PATH).json()["brief"]["text"]

    (memory / BRIEFS_FILE).write_text(BRIEFS_TEXT.replace("per calendar year.", "per calendar year, from one."))
    run_the_reload_check(client, slot)

    assert [before, client.get(TASK_PATH).json()["brief"]["text"]] == [
        TASK_BRIEF, "Brief · BIL-901 · Yearly numbers\n\nNumber invoices per calendar year, from one."]


UNREADABLE = 0o000
READABLE = 0o644
ONE_SECOND_NS = 1_000_000_000


def test_record_reply__when_its_domain_file_could_not_be_opened__then_the_next_reload_check_opens_it_again(
    tmp_path: Path, git_environ: dict[str, str]
):
    memory = made_memory(tmp_path, git_environ, memory_files(task_brief=pointer(TASK_ID)))
    (memory / BRIEFS_FILE).chmod(UNREADABLE)
    slot = LaunchSlot()
    client = opened(TestClient(checked_by_hand(memory_locations(memory.parent, memory), slot), base_url=f"http://{LOOPBACK}:{PUBLIC_PORT}"))
    before = client.get(TASK_PATH).json()["brief"]

    (memory / BRIEFS_FILE).chmod(READABLE)  # its stamp stays the one the failed open saw
    # A later roadmap stamp makes the check read memory again; without it nothing changed and nothing is read.
    later = (memory / ROADMAP_FILE).stat().st_mtime_ns + ONE_SECOND_NS
    os.utime(memory / ROADMAP_FILE, ns=(later, later))
    run_the_reload_check(client, slot)

    assert [before, client.get(TASK_PATH).json()["brief"]] == [
        unresolved(BRIEFS_FILE, TASK_ID, "no-file"), {"state": "shown", "file": BRIEFS_FILE, "anchor": TASK_ID, "text": TASK_BRIEF}]


def test_read_sections__when_the_name_is_a_link__then_the_open_refuses_it(tmp_path: Path):
    # A link put at the checked name after the real-path check must not be followed to the file it names.
    (tmp_path / "planted.md").write_text(PLANTED)
    (tmp_path / "briefs.md").symlink_to(tmp_path / "planted.md")

    with pytest.raises(OSError):
        read_sections(str(tmp_path / "briefs.md"))
