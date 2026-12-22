"""What a team lead's own session may record with `harness decide`, pinned through the CLI.

The role guard lets every main session run `decide` (test_guard_hook.py); the limits are the CLI's, which tells a lead
from Helm by the session id Claude Code gives each command.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from kit.tests.helm_kit_runs import project_files
from kit.tests.roadmap_runs import (
    MEMORY_FOLDER,
    MODULE,
    OTHER_MODULE,
    OWNER,
    harness_project,
    memory_commit_count,
    memory_files,
    run_harness,
)

LEAD_SESSION = "3b7c1e52-9a4d-4f60-8e21-6d0c5a9f7b13"
HELM_SESSION = "11111111-2222-4333-8444-555555555555"
LEAD = "Billing (lead)"
AS_LEAD = {"CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": LEAD_SESSION}
AS_HELM = {"CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": HELM_SESSION}
WITHOUT_AN_ID = {"CLAUDECODE": "1"}
OWN_STATE_FOLDER = "helm-state"


def standing_decision(decision_id: str, author: str, status: str) -> str:
    return (
        f"---\nid: {decision_id}\nstatus: {status}\nmodules: [{MODULE}]\ncategory: process\ndecided_by: {author}\n"
        f"superseded_by: []\ntags: []\n---\n# {decision_id} · One queue\n\n## Decision\nOne queue.\n"
    )


STANDING = {
    "decisions/D-CTO-0001.md": standing_decision("D-CTO-0001", "helm", "pending-review"),
    "decisions/D-CTO-0002.md": standing_decision("D-CTO-0002", f'"{LEAD}"', "active"),
}


@pytest.fixture
def lead_project(tmp_path: Path, git_environ: dict[str, str]) -> Path:
    project = harness_project(tmp_path, git_environ, memory_files(STANDING))
    (project / ".harness" / "state").mkdir()
    (project / ".harness" / "state" / "helm-session-id").write_text(HELM_SESSION + "\n")
    return project


def decide(author: str, *extra: str, modules: str = MODULE, category: str = "process") -> list[str]:
    return [
        "decide", modules, "--decided-by", author, "--category", category, "--statement", "We keep one queue.",
        "--why", "one reader is enough", "--bottom-line", "We keep one queue.", *extra,
    ]


def run_refused(project: Path, environ: dict[str, str], arguments: list[str], refusal: str) -> None:
    """The command is refused for the reason given, and the memory keeps its decisions and its commits."""
    decisions = project / MEMORY_FOLDER / "decisions"
    before = project_files(decisions), memory_commit_count(project, environ)

    refused = run_harness(project, environ, arguments)

    assert refused.exit_code == 1 and refusal in refused.stderr, refused
    assert (project_files(decisions), memory_commit_count(project, environ)) == before


# Red when the clause of `lead_decision` that a case names is deleted; the last case when `lead_session` takes a
# command with no session id for one outside Claude.
@pytest.mark.parametrize(("arguments", "session", "refusal"), [
    (decide(LEAD, modules=f"{MODULE},{OTHER_MODULE}"), AS_LEAD, "decisions of one module only"),
    (decide(LEAD, "--scope", "global"), AS_LEAD, "decisions of one module only"),
    (decide(OWNER), AS_LEAD, "Anna runs it in their own terminal; if this is Helm's session"),
    (decide("human:bea"), AS_LEAD, "under its own name"),
    (decide("helm"), AS_LEAD, "its id is not the one in .harness/state/helm-session-id"),
    (decide(" (lead)"), AS_LEAD, "under its own name"),
    (decide("Helm-kit (lead)"), AS_LEAD, "under its own name"),
    (decide("default:recommended (lead)"), AS_LEAD, "under its own name"),
    (decide(LEAD, "--question", "Q-billing-0001"), AS_LEAD, "takes no --question"),
    (decide(LEAD, category="money"), AS_LEAD, "a decision on money is Anna's"),
    (decide(LEAD, category="security"), AS_LEAD, "a decision on security is Anna's"),
    (decide(LEAD, "--tags", "zone:security"), AS_LEAD, "a decision on security is Anna's"),
    (decide(LEAD, "--supersedes", "D-CTO-0001"), AS_LEAD, "replaces only its own"),
    (decide(LEAD, "--revokes", "D-CTO-0002"), AS_LEAD, "replaces only its own"),
    (decide(OWNER), WITHOUT_AN_ID, "only Helm records Anna's decision"),
], ids=[
    "two modules", "global scope", "as the owner", "as a product decider", "as helm", "an empty name", "a name like Helm's",
    "as a default", "a question", "money", "security", "a zone tag", "over Helm's decision", "over its own the owner confirmed",
    "no session id",
])
def test_decide__when_a_lead_asks_for_what_is_not_its_own__then_refused_and_nothing_is_written(
    lead_project, git_environ, arguments, session, refusal
):
    run_refused(lead_project, {**git_environ, **session}, arguments, refusal)


# Red when the state folder is hardcoded, Helm's own id is not recognised, or a missing id file makes a session Helm's.
# The project names its own state folder here, so the id the fixture left in the default one counts for nothing.
def test_decide__when_helms_id_file_is_missing__then_the_owners_decision_is_refused_from_helms_session(lead_project, git_environ):
    settings_file = lead_project / ".harness" / "project.json"
    settings_file.write_text(json.dumps({**json.loads(settings_file.read_text()), "state_dir": OWN_STATE_FOLDER}))
    id_file = lead_project / OWN_STATE_FOLDER / "helm-session-id"
    id_file.parent.mkdir()
    id_file.write_text(HELM_SESSION + "\n")
    as_helm = {**git_environ, **AS_HELM}

    with_the_file = run_harness(lead_project, as_helm, decide(OWNER))
    id_file.unlink()

    assert with_the_file.exit_code == 0, with_the_file
    run_refused(lead_project, as_helm, decide(OWNER), f"its id is not the one in {OWN_STATE_FOLDER}/helm-session-id")


# Red when the lead's record loses its status, its name or the session in its source.
def test_decide__when_a_lead_records_its_own_decision__then_it_waits_for_the_owner_in_the_digest(lead_project, git_environ):
    as_lead = {**git_environ, **AS_LEAD}

    decided = run_harness(lead_project, as_lead, decide(LEAD, "--source", "plan"))
    decision_id = decided.stdout.strip()
    replaced = run_harness(lead_project, as_lead, decide(LEAD, "--supersedes", decision_id))
    digested = run_harness(lead_project, {**git_environ, **AS_HELM}, ["digest", "build", "--why", "the day's records"])

    assert (decided.exit_code, replaced.exit_code, digested.exit_code) == (0, 0, 0), (decided, replaced, digested)
    record = (lead_project / MEMORY_FOLDER / "decisions" / f"{decision_id}.md").read_text()
    assert re.search(rf'^decided_by: "{re.escape(LEAD)}"$', record, re.MULTILINE), record
    assert f"source: \"plan; session {LEAD_SESSION}\"" in record, record
    digest = next((lead_project / MEMORY_FOLDER / "digest").glob("*.md")).read_text()
    assert replaced.stdout.strip() in digest, digest
    replacement = (lead_project / MEMORY_FOLDER / "decisions" / f"{replaced.stdout.strip()}.md").read_text()
    assert "status: pending-review" in replacement, replacement
