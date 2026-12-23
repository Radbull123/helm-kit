"""A tool result too large for Claude Code to show: intake gives the agent all of it, in pages inside the run folder.

Seen in a real run: a 52,196-character email was replaced by a path under the session's `tool-results`, which the
agent may not read. Claude Code saves a result over its token limit before the PostToolUse hook runs, and one over
its character limit after it; `claude_code_hands_over` lays out both as a live run showed them.
"""

from __future__ import annotations

import asyncio
import base64
import json
from email.message import EmailMessage
from pathlib import Path
from typing import Any

import pytest

from intake import config
from intake.config import SourceProfile
from kit.tests.intake_runs import MAIL_SOURCE, MEETING_SOURCE, SOURCE, TOOL_PREFIX, ScriptedClient, run_intake

READ_LINE_LIMIT = 1000
LETTER = json.dumps({"id": "letter-1", "body": "the kiln opens at noon " * 13_000 + "LAST-WORDS"})


class Project:
    """One finished scripted run, whose real hooks a test then calls the way Claude Code does."""

    def __init__(self, tmp_path: Path) -> None:
        self.run_folder = tmp_path / "run"
        self.transcript = tmp_path / "claude/projects/run/session-1.jsonl"
        self.saved_results = tmp_path / "claude/projects/run/session-1/tool-results"
        self.saved_results.mkdir(parents=True)
        self.client = ScriptedClient([])
        run_intake(self.run_folder, self.client)

    def hook(self, event: str, **hook_input: object) -> dict[str, Any]:
        matchers = self.client.options.hooks.get(event, [])
        for callback in [callback for matcher in matchers for callback in matcher.hooks]:
            given = {"hook_event_name": event, "transcript_path": str(self.transcript), **hook_input}
            answer = asyncio.run(callback(given, "t1", {"signal": None}))
            if answer:
                return answer["hookSpecificOutput"]
        return {}

    def shown_for(self, response: object, tool: str = "get_thread", **tool_input: object) -> str | None:
        """What the agent sees in place of the result, or None when the result reaches it as it is."""
        answer = self.hook("PostToolUse", tool_name=TOOL_PREFIX + tool, tool_input=tool_input, tool_response=response)
        replacement = answer.get("updatedToolOutput") or answer.get("updatedMCPToolOutput")
        return "\n".join(block["text"] for block in replacement) if replacement else None

    def save_result(self, text: str, name: str = "mcp-postbox-get_thread-1.txt") -> str:
        saved = self.saved_results / name
        saved.write_text(text, encoding="utf-8")
        return (
            f"Error: result ({len(text):,} characters across 1 line) exceeds maximum allowed tokens. "
            f"Output has been saved to {saved}.\nFormat: JSON"
        )

    def read_denial(self, path: Path) -> str | None:
        answer = self.hook("PreToolUse", tool_name="Read", tool_input={"file_path": str(path)})
        return answer.get("permissionDecisionReason")

    def pages(self) -> list[Path]:
        return sorted((self.run_folder / "large-results").glob("*"))


@pytest.fixture(params=[MEETING_SOURCE, MAIL_SOURCE], ids=["no attachments", "with attachments"])
def project(request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Project:
    profile: SourceProfile = request.param
    monkeypatch.setitem(config.SOURCES, SOURCE, profile)
    return Project(tmp_path)


def claude_code_hands_over(project: Project, text: str, saved_first: bool) -> object:
    return project.save_result(text) if saved_first else [{"type": "text", "text": text}]


@pytest.mark.parametrize(
    ("project", "saved_first"),
    [(MEETING_SOURCE, True), (MAIL_SOURCE, False)],
    ids=["no attachments, over the token limit", "with attachments, over the character limit"],
    indirect=["project"],
)
def test_large_result_is_readable_whole_in_the_run_folder(project: Project, saved_first: bool) -> None:
    shown = project.shown_for(claude_code_hands_over(project, LETTER, saved_first))

    [page_file] = project.pages()
    assert shown and str(page_file) in shown
    assert "Read" in project.client.options.allowed_tools and "Read" not in project.client.options.disallowed_tools
    assert project.read_denial(page_file) is None
    lines = page_file.read_text(encoding="utf-8").split("\n")
    assert "".join(lines) == LETTER
    assert max(map(len, lines)) <= READ_LINE_LIMIT, "Read pages by line, so no line may be long"


@pytest.mark.parametrize("project", [MAIL_SOURCE], ids=["with attachments"], indirect=True)
def test_result_claude_code_shows_is_left_alone(project: Project) -> None:
    assert project.shown_for([{"type": "text", "text": "a short letter"}]) is None
    assert project.pages() == []


def test_agent_still_reads_nothing_outside_its_page_folder(project: Project) -> None:
    project.save_result(LETTER)
    outside = [
        project.saved_results / "mcp-postbox-get_thread-1.txt",
        project.run_folder / "attachments/AT-0001-a.txt",
        project.run_folder / "large-results/../run.json",
    ]

    assert all(project.read_denial(path) for path in outside)


def test_path_a_message_names_outside_the_session_is_not_followed(project: Project, tmp_path: Path) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("a private note")

    for named in (secret, project.saved_results / "../../../../../secret.txt"):
        shown = project.shown_for(f"Error: result exceeds maximum allowed tokens. Output has been saved to {named}.")
        assert shown is None
    assert project.pages() == []


def test_large_raw_email_gives_its_attachment_to_the_script_and_only_metadata_to_the_agent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(config.SOURCES, SOURCE, MAIL_SOURCE)
    project = Project(tmp_path)
    drawing = b"made-up drawing " * 10_000
    letter = EmailMessage()
    letter["Subject"] = "Kiln"
    letter.set_content("See the drawing.")
    letter.add_attachment(drawing, maintype="application", subtype="pdf", filename="kiln.pdf")
    raw = json.dumps({"id": "letter-1", "raw": base64.urlsafe_b64encode(letter.as_bytes()).decode()})

    shown = project.shown_for(project.save_result(raw), tool="get_message", messageId="letter-1", messageFormat="RAW")

    [attachment] = (project.run_folder / "attachments").glob("AT-*")
    assert attachment.name == "AT-0001-kiln.pdf" and attachment.read_bytes() == drawing
    assert "kiln.pdf" in shown and len(shown) < 2_000
    assert project.pages() == []
