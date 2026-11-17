"""The decision itself, with no model in it: the ladder, the zone floor and the Fable cap.

The more that lives here, the less a small model can get wrong, and the more can be tested without a network call.
"""

from __future__ import annotations

from .schema import Effort, Model, Precedent, Research, Triage, Verdict, Zone

# The routing ladder below "no judgement → haiku": research across the codebase is Opus, research because the
# codebase holds neither the functionality nor the approach is Fable, and what cannot be told goes to the one that
# finds things out.
MODEL_FOR_PRECEDENT = {
    Precedent.SHAPE: Model.SONNET,
    Precedent.ANSWER: Model.OPUS,
    Precedent.NOTHING: Model.FABLE,
    Precedent.UNCLEAR: Model.OPUS,
}
MODEL_ORDER = (Model.HAIKU, Model.SONNET, Model.OPUS)  # written out because `fable` is deliberately not on it
EFFORT_ORDER = tuple(Effort)  # the rungs are ordered where they are declared; re-listing them here could only drift
HARD_FLOOR = Verdict(model=Model.OPUS, effort=Effort.HIGH)
SOFT_FLOOR = Verdict(model=Model.SONNET, effort=Effort.HIGH)
FLOORS = {
    Zone.NONE: None,
    Zone.SECURITY: HARD_FLOOR,
    Zone.IRREVERSIBLE_DATA: HARD_FLOOR,
    Zone.GUARDS: SOFT_FLOOR,
    Zone.HOOKS: SOFT_FLOOR,
    Zone.INSTALLS: SOFT_FLOOR,
    Zone.AUTH: SOFT_FLOOR,
}


def route(triage: Triage, research: Research | None, zone: Zone) -> Verdict:
    """Ladder, then floor, then cap: nothing the model answered can sit below the floor, and the cap moves last."""
    if not triage.judgement_needed or research is None:
        model = Model.HAIKU
    else:
        model = MODEL_FOR_PRECEDENT[research.precedent]
    return cap_fable(apply_floor(Verdict(model=model, effort=triage.effort), zone))


def apply_floor(verdict: Verdict, zone: Zone) -> Verdict:
    """Raise each axis to the zone's floor and never lower either; `fable` has no order against `opus`, so it stands."""
    floor = FLOORS[zone]  # indexed, not `.get`: a zone added without a floor must fail loudly, not route risky work down
    if floor is None:
        return verdict
    model = verdict.model
    if model is not Model.FABLE and MODEL_ORDER.index(model) < MODEL_ORDER.index(floor.model):
        model = floor.model
    effort = max(verdict.effort, floor.effort, key=EFFORT_ORDER.index)
    return Verdict(model=model, effort=effort)


def cap_fable(verdict: Verdict) -> Verdict:
    """The only downward move in the design: a policy, not a constraint, until a measured gain justifies `xhigh`."""
    if verdict.model is Model.FABLE and verdict.effort is Effort.XHIGH:
        return Verdict(model=Model.FABLE, effort=Effort.HIGH)
    return verdict
