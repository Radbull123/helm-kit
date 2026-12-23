"""Live fidelity check of the classifier against the owner's rule, one asserted axis per case.

The expected labels come from the rule itself, so a pass measures fidelity to the rule, not its quality. A failing
case is a finding; the expected values are the owner's and are not moved to make a run green.
"""

import os
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Literal, Self
from unittest.mock import patch

import pytest
from pydantic import BaseModel, ConfigDict, RootModel, ValidationError, model_validator

from kit.classifier import Task, classify
from kit.classifier.schema import Effort, Model, NonEmptyText, Zone

CASES_PATH = Path(__file__).parent / "evals" / "cases.json"
RUNS_PER_CASE = 5
ASSERTED_AXIS = {"model": Model, "effort": Effort}


class Case(BaseModel):
    """One eval case. The file is a shape like any other here, so it is validated rather than checked by hand."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: NonEmptyText
    task: NonEmptyText
    risk_zone: Zone
    acceptance: NonEmptyText
    assert_field: Literal["model", "effort"]
    expected: Model | Effort

    @model_validator(mode="after")
    def _expected_is_a_value_of_the_asserted_axis(self) -> Self:
        """The one rule no single field can carry: `expected` must belong to the axis the case says it asserts."""
        axis = ASSERTED_AXIS[self.assert_field]
        if not isinstance(self.expected, axis):
            raise ValueError(
                f"case {self.id} expects {self.expected.value!r}, which is not a {self.assert_field}; "
                f"use one of {[value.value for value in axis]}"
            )
        return self

    def as_task(self) -> Task:
        return Task(task=self.task, risk_zone=self.risk_zone, acceptance=self.acceptance)


class Cases(RootModel[list[Case]]):
    @model_validator(mode="after")
    def _ids_are_unique(self) -> Self:
        """Two cases under one id would report as one; pytest shows the duplicate's id and runs the other."""
        repeated = sorted(id for id, count in Counter(case.id for case in self.root).items() if count > 1)
        if repeated:
            raise ValueError(f"case ids must be unique; {repeated} appear more than once")
        return self


def load_cases() -> list[Case]:
    """Read the case file at collection time, so a typo in it is never reported as a classifier miss."""
    try:
        return Cases.model_validate_json(CASES_PATH.read_text(encoding="utf-8")).root
    except ValidationError as error:
        raise pytest.UsageError(f"{CASES_PATH} cannot be used:\n{error}") from error


CASES = load_cases()


@pytest.fixture(autouse=True)
def restored_environment() -> Iterator[None]:
    """`classify` chooses the Claude profile in the process's own environment, which the tests after this one share."""
    with patch.dict(os.environ):
        yield


@pytest.mark.live
@pytest.mark.parametrize("case", CASES, ids=[case.id for case in CASES])
def test_classifier__when_a_case_is_run_repeatedly__then_every_run_matches_the_expected_value(case: Case):
    task = case.as_task()
    expected = case.expected.value
    observed = []
    for run in range(1, RUNS_PER_CASE + 1):
        try:
            classification = classify(task)
            if classification.cut_short:
                pytest.fail(
                    f"case {case.id} run {run} of {RUNS_PER_CASE}: the search stopped at its turn cap, so the verdict "
                    f"has no precedent to route on; observed so far: {observed}"
                )
            observed.append(getattr(classification.verdict, case.assert_field).value)
        except Exception as error:
            pytest.fail(
                f"case {case.id} run {run} of {RUNS_PER_CASE}: the classifier raised before returning a verdict "
                f"({type(error).__name__}: {error}); observed so far: {observed}"
            )
    if any(value != expected for value in observed):
        pytest.fail(
            f"case {case.id}: expected {case.assert_field} {expected!r} on all {RUNS_PER_CASE} runs, "
            f"observed {observed}; every run must agree and match, so a flip is a failure too"
        )
