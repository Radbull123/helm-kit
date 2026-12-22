"""The day view is the shape the Control Plane builds against, held by the contract's own example."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from harness_core.digest_day import DayView

EXAMPLE_FILE = Path(__file__).parent / "fixtures" / "digest_day_view.json"
PULL_URL = "https://github.com/a/b/pull/1"


def contract_example() -> dict:
    return json.loads(EXAMPLE_FILE.read_text())


def test_day_view__when_the_contract_example_is_read__then_it_dumps_back_unchanged():
    assert DayView.model_validate(contract_example()).model_dump(mode="json") == contract_example()


@pytest.mark.parametrize(
    "refused_url",
    [f"javascript:alert(1)//{PULL_URL}", f"{PULL_URL}/files", f"{PULL_URL}\n"],
    ids=["script-scheme", "text-after-the-number", "trailing-newline"],
)
def test_day_view__when_a_merge_url_is_not_exactly_a_pull_request__then_it_is_refused(refused_url):
    view = contract_example()
    view["moves"]["done"][0]["merges"][0]["url"] = refused_url
    with pytest.raises(ValidationError) as refusal:
        DayView.model_validate(view)
    assert [error["loc"] for error in refusal.value.errors()] == [("moves", "done", 0, "merges", 0, "url")]
