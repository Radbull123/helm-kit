"""The hooks read a record's frontmatter with their own copy of the CLI's parser; this runs both copies on the same
bytes, so the copies cannot drift apart unseen."""

from __future__ import annotations

from pathlib import Path
from types import ModuleType

import pytest
from pydantic import BaseModel, ConfigDict

from kit.tests.harness_runs import copied_project
from kit.tests.helm_kit_runs import REPOSITORY_ROOT
from kit.tests.hook_runs import module_from_file

HOOKS_READER = REPOSITORY_ROOT / "hooks" / "record_text.py"
CLI_IN_PROJECT = "harness/bin/harness.py"
# Inputs both readers take; each row is a class of text the frontmatter rule treats in its own way.
CORPUS = {
    "quoted-value-with-colon": b'---\nid: Q-billing-0001\nwhy: "a: b"\n---\nbody\n',
    "reserved-words": b'---\na: true\nb: false\nc: null\nd: ~\ne: "true"\n---\n',
    "numbers-and-text": b'---\na: "0012"\nb: 12\nc: -3\nd: 1.5\n---\n',
    "nested-flow": b"---\nitems: [{id: A, n: 1}, {id: B, n: [x, y]}]\n---\n",
    "block-list": b'---\ntags:\n  - one\n  - "two, three"\nnext: x\n---\n',
    "comments": b'---\n# a comment\na: value # trailing\nb: "q # not"\n---\n',
    "indented-lines": b"---\na: 1\n  b: 2\n\tc: 3\n---\n",
    "repeated-key": b"---\na: 1\na: 2\n---\n",
    "crlf": b"---\r\na: 1\r\nb: two\r\n---\r\nbody\r\n",
    "lone-cr": b"---\ra: 1\r---\rbody\r",
    "no-closing-fence": b"---\na: 1\nbody\n",
    "fence-fallback": b"---\na: 1---\nbody\n",
    "empty-header": b"---\n---\nbody\n",
    "no-frontmatter": b"# just a body\n",
    "not-utf-8": b"---\na: \xff\n---\n",
    "single-quoted": b"---\na: 'it''s'\n---\n",
    "unterminated-string": b'---\na: "unterminated\n---\n',
    "empty-flow": b"---\na: []\nb: {}\n---\n",
    "comma-in-quoted-item": b'---\na: ["x, y", z]\n---\n',
    "escaped-quote-in-item": b'---\na: ["x\\", y", z]\n---\n',
    "key-without-value": b"---\nlist:\n---\nbody\n",
}


class Reading(BaseModel):
    """What one reader made of a text: its fields and body, or neither when it refused the text."""

    model_config = ConfigDict(frozen=True)

    fields: dict | None = None
    body: str | None = None


REFUSED = Reading()

# The rows both readers refuse; every other row is read, so agreement is never two refusals of everything.
REFUSED_BY_BOTH = {"no-closing-fence", "no-frontmatter", "not-utf-8", "unterminated-string"}


@pytest.fixture(scope="module")
def hooks_reader() -> ModuleType:
    return module_from_file(HOOKS_READER, "record_text_for_parity")


@pytest.fixture(scope="module")
def cli(base_project_source: Path, tmp_path_factory: pytest.TempPathFactory) -> ModuleType:
    """The CLI as a project holds it: it reads the project file from where its copy stands. The copy is this module's own,
    so the bytecode loading it writes lands there and not in the project every other test copies."""
    project = copied_project(base_project_source, tmp_path_factory.mktemp("cli-for-parity"))
    return module_from_file(project / CLI_IN_PROJECT, "harness_cli_for_parity")


def hooks_reading(hooks_reader: ModuleType, raw: bytes) -> Reading:
    try:
        record = hooks_reader.parse_record_text(hooks_reader.cli_text(raw))
    except hooks_reader.RecordTextError:
        return REFUSED
    return Reading(fields=record.fields, body=record.body)


def cli_reading(cli: ModuleType, record_file: Path) -> Reading:
    try:
        record = cli.read_record(record_file)
    except (ValueError, IndexError):
        return REFUSED
    return Reading(fields=record.fields, body=record.body)


@pytest.mark.parametrize("case_id", sorted(CORPUS))
def test_frontmatter__when_the_hooks_and_the_cli_read_the_same_text__then_they_read_the_same_fields_and_body(case_id, hooks_reader, cli, tmp_path):
    record_file = tmp_path / "Q-billing-0001.md"
    record_file.write_bytes(CORPUS[case_id])
    reading = cli_reading(cli, record_file)
    # repr, not ==: 1 == 1.0 == True in Python, so equality would pass a change of type.
    assert repr(hooks_reading(hooks_reader, CORPUS[case_id])) == repr(reading)
    assert (reading == REFUSED) == (case_id in REFUSED_BY_BOTH)
