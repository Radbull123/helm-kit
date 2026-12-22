"""The day view is the shape the Control Plane builds against, held by the contract's own example."""

import json
from pathlib import Path

from harness_core.digest_day import DayView

EXAMPLE_FILE = Path(__file__).parent / "fixtures" / "digest_day_view.json"


def contract_example() -> dict:
    return json.loads(EXAMPLE_FILE.read_text())


def test_day_view__when_the_contract_example_is_read__then_it_dumps_back_unchanged():
    assert DayView.model_validate(contract_example()).model_dump(mode="json") == contract_example()
