"""The rec tag an owner write binds to: the server must compute the CLI's tag, or the CLI refuses every write the page offers."""

from __future__ import annotations

import json
from functools import partial

import pytest

from control_plane.tests.control_plane_runs import REPOSITORY_ROOT
from harness_control_plane.memory.rectag import own_tag_of, rec_tag_of, section_of

VECTORS = json.loads((REPOSITORY_ROOT / "contract" / "rec-tag-vectors.json").read_text(encoding="utf-8"))
# The contract names each record by its id; the id's family is the record's kind.
KIND_OF_ID_FAMILY = {"Q": "question", "E": "escalation", "D": "decision"}


def contract_cases() -> list[pytest.ParameterSet]:
    sections = [pytest.param(partial(rec_tag_of, case["section"]), case["tag"], id=f"section: {case['name']}") for case in VECTORS["sections"]]
    records = [pytest.param(partial(own_tag_of, KIND_OF_ID_FAMILY[case["id"].split("-")[0]], case["text"]), case["tag"], id=f"record: {case['name']}")
               for case in VECTORS["records"]]
    return sections + records


@pytest.mark.parametrize(("server_tag", "contract_tag"), contract_cases())
def test_rec_tag__when_computed_for_a_contract_vector__then_it_is_the_tag_the_contract_gives(server_tag, contract_tag):
    assert server_tag() == contract_tag


@pytest.mark.parametrize(("record_text", "section"), [
    pytest.param("## Recommendation\nKeep it.\n### Why\nCheaper.\n## Options\nA or B.\n", "Keep it.\n### Why\nCheaper.\n", id="runs to the next ## heading"),
    pytest.param("---\nid: E-0009\n## Recommendation\nnot this\n---\n# E-0009 · T\n\n## Recommendation\nThis one.\n", "This one.\n", id="front matter ignored"),
    pytest.param("## Recommendation, revised\nShip it.\n", "Ship it.\n", id="a longer heading"),
    pytest.param("## Options\nA or B.\n", "", id="missing"),
])
def test_own_section__when_cut_from_a_record__then_it_is_the_text_under_its_heading_up_to_the_next_level_two_heading(record_text, section):
    assert section_of(record_text, "Recommendation") == section
