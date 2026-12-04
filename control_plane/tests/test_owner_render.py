"""The owner reply's render, on its own: no route builds a value at a pass-through field that lacks its shape, so only here can
one be given; the matching values are proven again through the routes."""

from __future__ import annotations

import json

import pytest

from harness_control_plane.api.responses import OwnerJSONResponse

ISSUED = "1764800000"  # a 10-digit issue time, which the scrub's last rule turns into [number]
DIGIT_CONFIRM = f"{ISSUED}.{'1' * 64}.{'2' * 64}"  # every part all digits, which the shape allows
HEX_CONFIRM = f"{ISSUED}.{'a' * 64}.{'b' * 64}"
LONG_ISSUED = "1" * 13  # one digit past the 12 an issue time may have
DIGIT_CSRF = "3" * 64
DIGIT_TAG = "rec:98403886"


@pytest.mark.parametrize(("field", "value", "sent"), [
    pytest.param("confirm", DIGIT_CONFIRM, DIGIT_CONFIRM, id="a confirm of its shape"),
    pytest.param("csrf", DIGIT_CSRF, DIGIT_CSRF, id="a csrf of its shape"),
    pytest.param("rec_tag", DIGIT_TAG, DIGIT_TAG, id="a rec-tag of its shape"),
    pytest.param("confirm", f"{HEX_CONFIRM} owner@example.invalid", f"[number].{'a' * 64}.{'b' * 64} [email]",
                 id="a confirm with an e-mail after it"),
    pytest.param("rec_tag", "rec:984038861", "rec:[number]", id="a rec-tag of nine digits"),
    pytest.param("csrf", f"{DIGIT_CSRF} ", "[number] ", id="a csrf with a space after it"),
    pytest.param("confirm", f"{LONG_ISSUED}.{'1' * 64}.{'2' * 64}", "[number].[number].[number]",
                 id="a confirm with a 13-digit issue time"),
    pytest.param("csrf", "3" * 65, "[number]", id="a csrf of 65 characters"),
    pytest.param("rec_tag", f"{DIGIT_TAG}\n", "rec:[number]\n", id="a rec-tag with a newline after it, which re.match with $ passes"),
])
def test_owner_render__when_a_pass_through_field_holds_a_value__then_only_a_full_match_of_its_shape_escapes_the_scrub(field, value, sent):
    rendered = OwnerJSONResponse({field: value}, protocol_fields=frozenset({field})).body

    assert json.loads(rendered)[field] == sent


@pytest.mark.parametrize(("content", "declared", "sent"), [
    pytest.param({"csrf": DIGIT_CSRF}, {"confirm"}, {"csrf": "[number]"}, id="a csrf at a top-level field the route did not declare"),
    pytest.param({"nested": {"csrf": DIGIT_CSRF}}, {"csrf"}, {"nested": {"csrf": "[number]"}},
                 id="a csrf one level down, under a name the route declared at the top"),
])
def test_owner_render__when_a_shaped_value_sits_outside_the_declared_top_level_fields__then_it_is_scrubbed(content, declared, sent):
    rendered = OwnerJSONResponse(content, protocol_fields=frozenset(declared)).body

    assert json.loads(rendered) == sent
