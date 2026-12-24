"""Which decision may change what on an existing feature (STANDARD §6.10), pinned through `harness feature`."""

from __future__ import annotations

from pathlib import Path

import pytest

from kit.tests.conversation_runs import clicked
from kit.tests.roadmap_runs import (
    ITERATION,
    MODULE,
    OTHER_MODULE,
    OWNER,
    checklist_project,
    decided,
    feature,
    feature_of,
    harness_project,
    item_id,
    memory_files,
    proposed,
    ran,
    roadmap,
    roadmap_text,
    run_harness,
    run_writing_nothing,
)

# Every id a decision below names, in the slash shorthand.
NAMED = "BIL-001 and BIL-002 and BIL-003 and BIL-004 take AC-BIL-1/2/4/8/9"
SHARED_ITEM = "AC-BIL-4: A shared line."
PAID_ITEM = "AC-BIL-2: An invoice is paid."


def decision(
    decision_id: str, author: str, title: str = NAMED, status: str = "active", category: str = "process",
    precedents: str = "", superseded_by: str = "",
) -> str:
    return (
        f"---\nid: {decision_id}\nstatus: {status}\nmodules: [{MODULE}]\ncategory: {category}\ndecided_by: {author}\n"
        f"precedents: [{precedents}]\nsuperseded_by: [{superseded_by}]\ntags: []\n---\n"
        f"# {decision_id} · {title}\n\n## Decision\n{title}.\n"
    )


def helms(decision_id: str, precedent: str = "D-T-0003", title: str = NAMED, category: str = "process") -> str:
    return decision(decision_id, "helm", title, "pending-review", category, precedent)


DECISIONS = {
    "D-T-0002": decision("D-T-0002", OWNER, "The first go", status="superseded", superseded_by="D-T-0003"),
    "D-T-0003": decision("D-T-0003", OWNER, "Invoices go ahead"),
    "D-T-0004": decision("D-T-0004", OWNER, "A go on money", category="money"),
    "D-T-0005": decision("D-T-0005", OWNER, "Another matter"),
    "D-T-0006": decision("D-T-0006", OWNER, "Signing keys stay, AC-BIL-8", category="security"),
    "D-P-0001": decision("D-P-0001", "human:bea", category="product"),
    "D-CTO-0001": helms("D-CTO-0001"),
    "D-CTO-0002": decision("D-CTO-0002", '"Billing (lead)"', status="pending-review", precedents="D-T-0003"),
    "D-CTO-0003": helms("D-CTO-0003", "D-T-0005"),
    "D-CTO-0004": helms("D-CTO-0004", category="security"),
    "D-CTO-0005": helms("D-CTO-0005", "D-T-0004"),
    "D-CTO-0006": helms("D-CTO-0006", title="BIL-001 grows"),
}


def agreed_roadmap() -> str:
    """BIL-001 is agreed beside a security decision and shares an item with its iteration; BIL-002 cites no decision of
    the owner's; BIL-003 cites only one on money; BIL-004 was agreed by a decision since superseded, and also names one
    that has no file."""
    data = roadmap([
        feature("BIL-001", acceptance=["AC-BIL-1: An invoice is sent.", SHARED_ITEM], decision_refs=["D-T-0003", "D-T-0006"]),
        feature("BIL-002"),
        feature("BIL-003", decision_refs=["D-T-0004"]),
        feature("BIL-004", acceptance=["AC-BIL-9: Old rows are deleted."], decision_refs=["D-T-9999", "D-T-0002"]),
    ])
    data["iterations"][0].update(acceptance=[SHARED_ITEM], artifact_rev="abc1234")
    data["iterations"].append({"id": "I2", "goal": "Remind.", "done_when": "A reminder is sent."})
    return roadmap_text(data)


@pytest.fixture
def agreed_project(tmp_path: Path, git_environ: dict[str, str]) -> Path:
    files = {f"modules/{MODULE}/roadmap.json": agreed_roadmap()}
    files.update({f"decisions/{decision_id}.md": text for decision_id, text in DECISIONS.items()})
    return harness_project(tmp_path, git_environ, memory_files(files))


def change(feature_id: str, decision_id: str, *flags: str) -> list[str]:
    return ["feature", MODULE, feature_id, *flags, "--decision", decision_id, "--why", "the plan moved"]


# Red when a lead's or Helm's side of §6.10 closes again, or `owners_decisions` stops following a superseded decision.
@pytest.mark.parametrize(("feature_id", "decision_id", "flags", "field", "value"), [
    ("BIL-001", "D-CTO-0001", ["--acceptance", PAID_ITEM], "acceptance", ["AC-BIL-1: An invoice is sent.", SHARED_ITEM, PAID_ITEM]),
    ("BIL-001", "D-CTO-0001", ["--acceptance", "AC-BIL-1: An invoice is mailed."], "acceptance", ["AC-BIL-1: An invoice is mailed.", SHARED_ITEM]),
    ("BIL-001", "D-CTO-0001", ["--remove-acceptance", "AC-BIL-1"], "acceptance", [SHARED_ITEM]),
    ("BIL-004", "D-CTO-0001", ["--acceptance", PAID_ITEM], "acceptance", ["AC-BIL-9: Old rows are deleted.", PAID_ITEM]),
], ids=["an item added beside a security decision", "an item reworded", "an item removed", "agreed through a superseded decision"])
def test_checklist__when_helms_decision_cites_the_owners_agreement__then_it_changes(
    agreed_project, git_environ, feature_id, decision_id, flags, field, value
):
    changed = run_harness(agreed_project, git_environ, change(feature_id, decision_id, *flags))

    assert changed.exit_code == 0, changed
    assert feature_of(agreed_project, feature_id)[field] == value


# Red when the check that a case names is deleted.
@pytest.mark.parametrize(("feature_id", "decision_id", "flags", "refusal"), [
    ("BIL-001", "D-CTO-0002", ["--acceptance", PAID_ITEM], "changes only the links"),
    ("BIL-001", "D-CTO-0003", ["--acceptance", PAID_ITEM], "cites no decision by which Anna agreed BIL-001"),
    ("BIL-002", "D-CTO-0001", ["--acceptance", PAID_ITEM], "has no active decision of Anna's in its decision_refs"),
    ("BIL-003", "D-CTO-0005", ["--acceptance", PAID_ITEM], "cites no decision by which Anna agreed BIL-003"),
    ("BIL-001", "D-CTO-0004", ["--acceptance", PAID_ITEM], "checklist touches security"),
    ("BIL-001", "D-CTO-0001", ["--acceptance", "AC-BIL-2: The vendor gets access."], "touches 'access'"),
    ("BIL-004", "D-CTO-0001", ["--remove-acceptance", "AC-BIL-9"], "touches 'deleted'"),
    ("BIL-001", "D-CTO-0001", ["--acceptance", "AC-BIL-8: A key is kept."], "names AC-BIL-8"),
    ("BIL-001", "D-CTO-0001", ["--acceptance", "AC-BIL-4: A new line."], f"iteration {ITERATION} holds AC-BIL-4 too"),
    ("BIL-001", "D-CTO-0006", ["--remove-acceptance", "AC-BIL-1"], "D-CTO-0006 does not name AC-BIL-1"),
    ("BIL-001", "D-CTO-0001", ["--acceptance", "AC-BIL-77: Never seen by Helm."], "D-CTO-0001 does not name AC-BIL-77"),
    ("BIL-001", "D-CTO-0001", ["--status", "retired"], "D-CTO-0001 is not Anna's decision"),
], ids=[
    "a lead's decision", "cites another decision", "no decision of the owner's", "only a go on money", "Helm's own on security",
    "a zone word in a new item", "a zone word in a removed item", "an item a security decision names",
    "an item the iteration shares", "a removed id not named", "an added id not named", "a retirement",
])
def test_checklist__when_the_change_is_the_owners__then_refused_and_nothing_is_written(
    agreed_project, git_environ, feature_id, decision_id, flags, refusal
):
    refused = run_writing_nothing(agreed_project, git_environ, change(feature_id, decision_id, *flags))

    assert refused.exit_code == 1 and refusal in refused.stderr, refused


# Red when `leads_decision_problem` lets a lead's decision past links, or bars the links too.
@pytest.mark.parametrize(("flags", "written"), [
    (["--depends-on", "BIL-002"], True),
    (["--title", "Another title"], False),
    (["--iteration", "I2"], False),
], ids=["links", "title", "iteration"])
def test_feature__when_changed_under_a_leads_own_decision__then_only_its_links_move(agreed_project, git_environ, flags, written):
    changed = run_harness(agreed_project, git_environ, change("BIL-001", "D-CTO-0002", *flags))

    assert (changed.exit_code == 0) is written, changed
    assert (feature_of(agreed_project, "BIL-001")["depends_on"] == ["BIL-002"]) is written
    assert written or "a lead's decision changes only the links of BIL-001" in changed.stderr, changed


# Red when a D-P's decision is held to Helm's rules, or may reword what only the owner rewords.
@pytest.mark.parametrize(("feature_id", "item", "written"), [
    ("BIL-002", PAID_ITEM, True),
    ("BIL-001", "AC-BIL-1: An invoice is mailed.", False),
], ids=["an item added", "an item reworded"])
def test_checklist__when_a_product_deciders_decision_changes_it__then_it_adds_and_never_rewords(agreed_project, git_environ, feature_id, item, written):
    changed = run_harness(agreed_project, git_environ, change(feature_id, "D-P-0001", "--acceptance", item))

    assert (changed.exit_code == 0) is written, changed
    assert (item in feature_of(agreed_project, feature_id)["acceptance"]) is written
    assert written or "D-P-0001 is not Anna's decision" in changed.stderr, changed


# Red when the last loop of `checklist_problem` reads only `decision_refs` again or forgets the module, or a click drops its question's category or zone.
@pytest.mark.parametrize("settled_by", ["a click", "an answer"])
@pytest.mark.parametrize(("category", "tags", "written"), [
    ("security", [], False),
    ("money", [], False),
    ("data", ["--tags", "zone:irreversible-data"], False),
    ("product", [], True),
], ids=["security", "money", "irreversible data", "product, beside another module's security decision"])
def test_checklist__when_helm_removes_an_item_the_owner_approved__then_a_zone_keeps_it(tmp_path, git_environ, settled_by, category, tags, written):
    project = checklist_project(tmp_path, git_environ, decision_refs=["D-T-0001"])
    question_id, items = proposed(project, git_environ, "A paid invoice is locked", category=category, flags=tags)
    decided(project, git_environ, f"OPS-001 takes {item_id(items[0])}", category="security", module=OTHER_MODULE)
    if settled_by == "a click":
        owners = clicked(project, git_environ, "approve", items[0])
    else:
        owners = decided(project, git_environ, f"BIL-001 takes {item_id(items[0])}", category=category, flags=[*tags, "--question", question_id])
        ran(project, git_environ, "claim", question_id)
        ran(project, git_environ, "answer", question_id, "--answer", "Yes.", "--answered-by", OWNER, "--decision", owners, "--approve-items=all")
    helms_own = decided(project, git_environ, f"BIL-001 drops {item_id(items[0])}", "helm")

    removed = run_harness(project, git_environ, change("BIL-001", helms_own, "--remove-acceptance", item_id(items[0])))

    assert (removed.exit_code == 0) is written, removed
    assert (feature_of(project, "BIL-001")["acceptance"] == []) is written
    assert written or f"{owners}, Anna's decision on {tags[-1].removeprefix('zone:') if tags else category}, names {item_id(items[0])}" in removed.stderr, removed


# Red when that loop keeps an item for a decision that no longer stands.
def test_checklist__when_the_owner_revoked_the_zone_decision_that_names_an_item__then_helm_may_remove_it(tmp_path, git_environ):
    project = checklist_project(tmp_path, git_environ, acceptance=["AC-BIL-1: Numbers restart each year"], decision_refs=["D-T-0001"])
    zoned = decided(project, git_environ, "BIL-001 keeps AC-BIL-1", category="security")
    decided(project, git_environ, "That no longer holds", flags=["--revokes", zoned])
    helms_own = decided(project, git_environ, "BIL-001 drops AC-BIL-1", "helm")

    ran(project, git_environ, *change("BIL-001", helms_own, "--remove-acceptance", "AC-BIL-1"))

    assert feature_of(project, "BIL-001")["acceptance"] == []


# Red when that loop reads only the removed ids.
def test_checklist__when_helm_adds_back_an_item_the_owner_rejected_on_a_security_question__then_refused_and_nothing_is_written(tmp_path, git_environ):
    project = checklist_project(tmp_path, git_environ, decision_refs=["D-T-0001"])
    _, items = proposed(project, git_environ, "A paid invoice is locked", category="security")
    rejection = clicked(project, git_environ, "reject", items[0])
    helms_own = decided(project, git_environ, f"BIL-001 takes {item_id(items[0])}", "helm")

    refused = run_writing_nothing(project, git_environ, change("BIL-001", helms_own, "--acceptance", items[0]))

    assert refused.exit_code == 1 and f"{rejection}, Anna's decision on security, names {item_id(items[0])}" in refused.stderr, refused
