"""The decision paths no live case can reach: a brief cannot force them, so they are checked directly."""

import pytest

from kit.classifier.resolve import apply_floor, cap_fable, route
from kit.classifier.schema import Effort, Model, Precedent, Research, Triage, Verdict, Zone

JUDGEMENT = Triage(judgement_needed=True, effort=Effort.MEDIUM)


def research(precedent: Precedent) -> Research:
    return Research(precedent=precedent, findings=[], searches=["grep upgrade"])


def test_route__when_no_judgement_is_needed__then_haiku_without_research():
    assert route(Triage(judgement_needed=False, effort=Effort.LOW), None, Zone.NONE).model is Model.HAIKU


@pytest.mark.parametrize(
    ("precedent", "model"),
    [
        (Precedent.SHAPE, Model.SONNET),
        (Precedent.ANSWER, Model.OPUS),
        (Precedent.NOTHING, Model.FABLE),
        (Precedent.UNCLEAR, Model.OPUS),
    ],
)
def test_route__when_judgement_is_needed__then_the_precedent_found_picks_the_model(precedent, model):
    assert route(JUDGEMENT, research(precedent), Zone.NONE).model is model


def test_fable_cannot_be_xhigh():  # no brief can force this input
    assert cap_fable(Verdict(model=Model.FABLE, effort=Effort.XHIGH)) == Verdict(model=Model.FABLE, effort=Effort.HIGH)


def test_the_cap_leaves_every_other_model_alone():
    assert cap_fable(Verdict(model=Model.OPUS, effort=Effort.XHIGH)) == Verdict(model=Model.OPUS, effort=Effort.XHIGH)


@pytest.mark.parametrize("zone", [Zone.GUARDS, Zone.HOOKS, Zone.INSTALLS, Zone.AUTH])
def test_a_soft_zone_raises_to_sonnet_high(zone):  # Z1 covers the hard floor only
    assert apply_floor(Verdict(model=Model.HAIKU, effort=Effort.LOW), zone) == Verdict(model=Model.SONNET, effort=Effort.HIGH)


def test_the_floor_never_lowers_a_verdict():
    assert apply_floor(Verdict(model=Model.OPUS, effort=Effort.XHIGH), Zone.GUARDS) == Verdict(model=Model.OPUS, effort=Effort.XHIGH)


def test_fable_stands_in_a_hard_zone():
    # LOW in, so the effort axis is seen to rise while the model axis is seen to stand: the two are not symmetric
    assert apply_floor(Verdict(model=Model.FABLE, effort=Effort.LOW), Zone.SECURITY) == Verdict(model=Model.FABLE, effort=Effort.HIGH)
