"""Intake rows that fail the row check: sent back to the agent once, and shown to a person when they still fail.

Seen in real runs: 77 rows were dropped, most of them for an empty quote, while each run reported success.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from intake import config
from kit.tests.intake_runs import MEETING_SOURCE, SOURCE, ScriptedClient, item_row, reply, run_intake

SUMMARY = "# What happened"
# Longer than the 500 characters the run log used to keep, so a cut line cannot pass for the whole row.
LONG_SUMMARY = "The kiln opens at noon. " * 40


@pytest.fixture(autouse=True)
def declared_source(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(config.SOURCES, SOURCE, MEETING_SOURCE)


def taken_quotes(run_folder: Path) -> list[str]:
    return [json.loads(line)["quote"] for line in (run_folder / "items.jsonl").read_text().splitlines()]


def test_rejected_row_is_sent_back_once_and_its_correction_is_taken(tmp_path: Path) -> None:
    good, quoteless = item_row(), item_row(source_ref="letter-2", quote="")
    corrected = item_row(source_ref="letter-2", quote="bring the blue glaze", row=1)
    client = ScriptedClient([reply(good, quoteless), reply(corrected, cursor=None), SUMMARY])

    exit_code = run_intake(tmp_path / "run", client)

    assert exit_code == 0
    assert taken_quotes(tmp_path / "run") == ["the kiln opens at noon", "bring the blue glaze"]
    _chunk_prompt, retry_prompt, _summary_prompt = client.prompts
    assert "quote is empty" in retry_prompt and json.dumps(quoteless) in retry_prompt
    assert (tmp_path / "run/summary.md").read_text().strip() == SUMMARY


@pytest.mark.parametrize(
    "second_answer",
    [
        pytest.param(reply(item_row(source_ref="letter-2", quote="", row=1), cursor=None), id="wrong again"),
        pytest.param("Nobody's exact words exist.", id="left out"),
        pytest.param(reply(item_row(source_ref="letter-3"), cursor=None), id="another row instead"),
    ],
)
def test_row_still_wrong_after_its_retry_is_shown_whole_in_the_summary(tmp_path: Path, second_answer: str) -> None:
    quoteless = item_row(source_ref="letter-2", quote="", summary=LONG_SUMMARY)
    client = ScriptedClient([reply(quoteless), second_answer, SUMMARY])

    exit_code = run_intake(tmp_path / "run", client)

    summary = (tmp_path / "run/summary.md").read_text()
    run_log = json.loads((tmp_path / "run/run.json").read_text())
    assert len(client.prompts) == 3, "one retry and no more"
    assert "## Rows not taken" in summary
    assert "quote is empty" in summary and json.dumps(quoteless) in summary
    assert any("1 of 1 rejected rows" in warning for warning in run_log["warnings"])
    assert exit_code == 0, "a row only a person can settle must not hold the source's cursor"


ROW_LINE = json.dumps(item_row())


@pytest.mark.parametrize(
    ("first_answer", "sent_back"),
    [
        pytest.param(f"```jsonl\n{ROW_LINE}\nCURSOR: DONE", ROW_LINE, id="block never closed"),
        pytest.param(f"```json\n{ROW_LINE}\n```\nCURSOR: DONE", ROW_LINE, id="json block"),
        pytest.param(f"{ROW_LINE}\nCURSOR: DONE", ROW_LINE, id="no block"),
        pytest.param(f"```jsonl\n{ROW_LINE[:60]}", ROW_LINE[:60], id="reply cut off inside a row"),
    ],
)
def test_row_outside_a_closed_jsonl_block_is_sent_back_like_a_rejected_one(
    tmp_path: Path, first_answer: str, sent_back: str
) -> None:
    client = ScriptedClient([first_answer, reply(item_row(row=1), cursor=None)])

    exit_code = run_intake(tmp_path / "run", client)

    assert exit_code == 0
    assert f"\n{sent_back}\n" in client.prompts[1]
    assert taken_quotes(tmp_path / "run") == ["the kiln opens at noon"]
    assert json.loads((tmp_path / "run/run.json").read_text())["warnings"] == []
