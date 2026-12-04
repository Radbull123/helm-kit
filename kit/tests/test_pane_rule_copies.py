"""The Control Plane holds its own copies of two CLI rules: the rec tag of a record's own section, and the owner key
and proof. Each pair runs on the same inputs here, so a drift between the copies turns a test red; where they read an
input differently today, both readings are pinned as they are."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from pydantic import BaseModel, ConfigDict

from harness_control_plane.memory.rectag import own_tag_of
from harness_control_plane.owner.keys import CLI_PROOF_LABEL, KEY_NAME, OwnerKeySettings
from harness_control_plane.owner.runner import owner_proof, owner_tokens
from helm_kit.runner import ToolRunner
from kit.tests.harness_runs import (
    MEMORY_FOLDER,
    ThrowawayKey,
    answer_action,
    harness_command,
    owner_launch,
    write_env_file,
)

OWN_SECTION = {"question": "What the team would do", "escalation": "Recommendation", "decision": "Decision"}
RECORD_FOLDER = {"question": "inbox/helm", "escalation": "escalations", "decision": "decisions"}
RECORD_ID = {"question": "Q-billing-0050", "escalation": "E-0050", "decision": "D-T-0050"}
KEY_KEPT_BY_THE_PANE = "the pane has a key"
EXACT_KEY_LENGTH = 32  # the shortest key both copies accept
KEY_MISSING = "owner key missing or shorter than 32 bytes (HELM_CONTROL_PLANE_ENCRYPTION_KEY); owner writes are off"
ACCEPTED = "preview"
OTHER_DEFINITION = "an-earlier-definition-long-enough-to-be-a-key"


class TaggedRecord(BaseModel):
    """One record text, built from its section's text and what surrounds it."""

    model_config = ConfigDict(frozen=True)

    section: bytes
    closed_front_matter: bool = True
    heading_suffix: bytes = b""
    crlf: bool = False

    def text(self, kind: str) -> bytes:
        record_id = RECORD_ID[kind].encode()
        front = b"---\nid: " + record_id + b"\nstatus: open\n" + (b"---\n" if self.closed_front_matter else b"")
        heading = b"## " + OWN_SECTION[kind].encode() + self.heading_suffix + b"\n"
        text = front + b"# " + record_id + " · Title\n\n".encode() + heading + self.section + b"\n## Next\nmore\n"
        return text.replace(b"\n", b"\r\n") if self.crlf else text


TAG_CORPUS = {
    "crlf": TaggedRecord(section=b"Keep the tax id out.", crlf=True),
    "html-comment": TaggedRecord(section=b"Keep <!-- hidden --> it out."),
    "html-comment-over-lines": TaggedRecord(section=b"Keep <!-- a\nb --> it out."),
    "nfc": TaggedRecord(section="Caf\u00e9 first.".encode()),
    "nfd": TaggedRecord(section="Cafe\u0301 first.".encode()),
    "heading-with-trailing-text": TaggedRecord(section=b"Keep it.", heading_suffix=b" (draft)"),
    "empty-section": TaggedRecord(section=b""),
    "fence-in-body": TaggedRecord(section=b"Keep it.\n---\nstill here"),
}


class TagDifference(BaseModel):
    """An input the copies read differently: the pane's tag, and the last line the CLI prints as it stops."""

    model_config = ConfigDict(frozen=True)

    record: TaggedRecord
    pane_answer: str
    cli_last_line: str


MISSING_SECTION = b"---\nid: {id}\nstatus: open\n---\n# {id} \xc2\xb7 Title\n\n## Other\nx\n## Next\nmore\n"
# The inputs the copies read differently today: the pane tags each, the CLI stops with the error it prints last.
TAG_DIFFERENCES = {
    "unclosed-front-matter": TagDifference(
        record=TaggedRecord(section=b"Keep it.", closed_front_matter=False),
        pane_answer="rec:c2a9fb02",
        cli_last_line="ValueError: {id}.md has no closing frontmatter line",
    ),
    "not-utf-8": TagDifference(
        record=TaggedRecord(section=b"Keep \xff it."),
        pane_answer="rec:36426655",
        cli_last_line="UnicodeDecodeError: 'utf-8' codec can't decode byte 0xff in position {position}: invalid start byte",
    ),
}
NOT_UTF_8_POSITION = {"question": 98, "escalation": 74, "decision": 72}


def write_record(project: Path, kind: str, text: bytes) -> Path:
    record_file = project / MEMORY_FOLDER / RECORD_FOLDER[kind] / f"{RECORD_ID[kind]}.md"
    record_file.write_bytes(text)
    return record_file


def pane_tag(kind: str, record_file: Path) -> str:
    """As the pane's record reader tags a file it lists."""
    return own_tag_of(kind, record_file.read_text(encoding="utf-8", errors="replace"))


def cli_rectag(project: Path, environ: dict[str, str], kind: str) -> str:
    finished = ToolRunner(environ).run(harness_command(project, ("rectag", RECORD_ID[kind])), cwd=project)
    return finished.stdout.strip() if finished.exit_code == 0 else f"exit {finished.exit_code}: {finished.stderr.splitlines()[-1]}"


def tag_rows() -> list[tuple[str, str]]:
    return [(kind, case_id) for kind in OWN_SECTION for case_id in [*TAG_CORPUS, "missing-section"]]


@pytest.mark.parametrize(("kind", "case_id"), tag_rows())
def test_rec_tag__when_the_pane_and_the_cli_tag_the_same_record__then_the_tags_are_equal(kind, case_id, base_project, run_environ):
    text = MISSING_SECTION.replace(b"{id}", RECORD_ID[kind].encode()) if case_id == "missing-section" else TAG_CORPUS[case_id].text(kind)
    record_file = write_record(base_project, kind, text)
    assert pane_tag(kind, record_file) == cli_rectag(base_project, run_environ, kind)


@pytest.mark.parametrize(("kind", "case_id"), [(kind, case_id) for kind in OWN_SECTION for case_id in TAG_DIFFERENCES])
def test_rec_tag__when_the_record_is_one_they_tag_differently__then_each_gives_its_pinned_answer(kind, case_id, base_project, run_environ):
    difference = TAG_DIFFERENCES[case_id]
    record_file = write_record(base_project, kind, difference.record.text(kind))
    cli_answer = "exit 1: " + difference.cli_last_line.format(id=RECORD_ID[kind], position=NOT_UTF_8_POSITION[kind])
    assert (pane_tag(kind, record_file), cli_rectag(base_project, run_environ, kind)) == (difference.pane_answer, cli_answer)


class KeySource(BaseModel):
    """Where both copies find the key: a `.env` text built around it, or the OS environment."""

    model_config = ConfigDict(frozen=True)

    env_text: str = "{name}={key}\n"
    in_os_environment: bool = False
    key_length: int | None = None
    os_value: str | None = None
    words: str = ""


KEY_SOURCES = {
    "plain": KeySource(),
    "export": KeySource(env_text="export {name}={key}\n"),
    "double-quotes": KeySource(env_text='{name}="{key}"\n'),
    "single-quotes": KeySource(env_text="{name}='{key}'\n"),
    "inline-comment": KeySource(env_text="{name}={key} # the pane's key\n"),
    "spaces-round-equals": KeySource(env_text="{name} = {key}\n"),
    "hash-inside-quotes": KeySource(env_text='{name}="{key} #x"\n'),
    "export-quoted-with-comment": KeySource(env_text="export {name}='{key}' # note\n"),
    "two-definitions": KeySource(env_text="{name}=" + OTHER_DEFINITION + "\n{name}={key}\n"),
    "os-variable": KeySource(env_text="", in_os_environment=True),
    "empty-os-variable-wins": KeySource(in_os_environment=True, os_value=""),
    "exactly-32-bytes": KeySource(key_length=EXACT_KEY_LENGTH),
    "non-ascii-words-over-lines": KeySource(words="Café first,\nthen the rest."),
}
# The sources in which the pane finds no key; in every other row both copies must read one, so agreement is never two
# copies that both stopped reading the key.
NO_KEY_ROWS = {"empty-os-variable-wins"}


@pytest.mark.parametrize("case_id", sorted(KEY_SOURCES))
def test_owner_proof__when_the_pane_and_the_cli_read_the_same_key__then_the_cli_accepts_the_panes_proof(case_id, base_project, run_environ, monkeypatch):
    source = KEY_SOURCES[case_id]
    key = ThrowawayKey.made(source.key_length) if source.key_length else ThrowawayKey.made()
    secret = key.text.get_secret_value()
    write_env_file(base_project, source.env_text.format(name=KEY_NAME, key=secret))
    monkeypatch.delenv(KEY_NAME, raising=False)
    os_value = secret if source.os_value is None else source.os_value
    if source.in_os_environment:
        monkeypatch.setenv(KEY_NAME, os_value)
    pane_key = OwnerKeySettings.from_workspace(base_project).owner_key()
    monkeypatch.delenv(KEY_NAME, raising=False)
    assert (pane_key is None) == (case_id in NO_KEY_ROWS)
    action = answer_action(base_project, "answer" if source.words else "approve", source.words)
    # With no key the pane would start nothing; a proof made with the test's key lets the CLI reach its own key check.
    signing_key = pane_key or key.owner_key()
    proof = owner_proof(signing_key.derive(CLI_PROOF_LABEL), owner_tokens(action), time.time())
    launch = owner_launch(base_project, run_environ, action, key, dry_run=True, proof=proof)
    environ = {**launch.environ, KEY_NAME: os_value} if source.in_os_environment else launch.environ
    finished = ToolRunner(environ).run(launch.argv, cwd=base_project)
    result = json.loads(finished.stdout.splitlines()[-1])
    expected = (KEY_KEPT_BY_THE_PANE, ACCEPTED, "") if pane_key else ("no key", "refused", KEY_MISSING)
    assert (KEY_KEPT_BY_THE_PANE if pane_key else "no key", result["status"], result["reason"]) == expected
