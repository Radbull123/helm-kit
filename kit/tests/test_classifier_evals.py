"""Live check of the classifier: each case names the answers that are right, and every run must give one.

The right answers come from the owner's rule and from real dispatches (`from` in the case says which). A failing case is
a finding: they are not moved to make a run green, and no case is ever one of the examples the model is shown.
"""

import asyncio
import io
import json
import subprocess
import tarfile
from pathlib import Path

import pytest

from kit.classifier.call import CUT_SHORT, classify
from kit.classifier.schema import Task

REPOSITORY_ROOT = Path(__file__).parents[2]
CASES = json.loads((Path(__file__).parent / "evals" / "cases.json").read_text(encoding="utf-8"))
RUNS_PER_CASE = 2


@pytest.fixture
def searched_project(case, tmp_path) -> Path:
    """The repository as it stood before the case's work was done, without the cases and the classifier: no search finds the answer."""
    command = ["git", "archive", case.get("at", "HEAD"), "--", ".", ":!kit/tests/evals", ":!kit/classifier"]
    archive = subprocess.run(command, cwd=REPOSITORY_ROOT, check=True, capture_output=True).stdout
    tarfile.open(fileobj=io.BytesIO(archive)).extractall(tmp_path, filter="data")
    return tmp_path


@pytest.mark.live
@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_classifier__when_a_case_is_run_repeatedly__then_every_answer_is_a_right_one(case, searched_project):
    task = Task(task=case["task"], risk_zone=case["risk_zone"], acceptance=case["acceptance"])

    answers = [asyncio.run(classify(task, searched_project)) for _ in range(RUNS_PER_CASE)]

    assert CUT_SHORT not in answers, "a search ran out of turns, so an answer here is not the model's"
    for answer in answers:
        assert all(getattr(answer, axis) in right for axis, right in case["right"].items()), (case["right"], answer)
