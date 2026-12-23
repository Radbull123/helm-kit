"""What a team lead's own session may record with `harness decide`, and which commands no lead's session runs, pinned through the CLI.

The role guard lets every main session run `decide` (test_guard_hook.py); the limits are the CLI's, which tells a lead
from Helm by the session id Claude Code gives each command.
"""

from __future__ import annotations

import json
import re
import shlex
import sys
from pathlib import Path

import pytest

from helm_kit.runner import ToolRunner
from kit.tests.escalation_runs import PROFILE_FOLDER, slash_command_entry, typed_entry, write_transcript
from kit.tests.helm_kit_runs import project_files
from kit.tests.roadmap_runs import (
    MEMORY_FOLDER,
    MODULE,
    OTHER_MODULE,
    OWNER,
    harness_project,
    memory_commit_count,
    memory_files,
    ran,
    run_harness,
)

LEAD_SESSION = "3b7c1e52-9a4d-4f60-8e21-6d0c5a9f7b13"
OTHER_SESSION = "9f0e2d41-7c6b-4a58-9d13-2b8e4c6a1f05"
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
    settings_file = project / ".harness" / "project.json"
    profiles = [str(tmp_path.resolve() / PROFILE_FOLDER)]
    settings_file.write_text(json.dumps({**json.loads(settings_file.read_text()), "profiles": profiles}))
    (project / ".harness" / "state").mkdir()
    (project / ".harness" / "state" / "helm-session-id").write_text(HELM_SESSION + "\n")
    return project


def decide(author: str, *extra: str, modules: str = MODULE, category: str = "process") -> list[str]:
    return [
        "decide", modules, "--decided-by", author, "--category", category, "--statement", "We keep one queue.",
        "--why", "one reader is enough", "--bottom-line", "We keep one queue.", *extra,
    ]


def owner_decide(words: str, *extra: str, author: str = OWNER) -> list[str]:
    return ["decide", MODULE, "--decided-by", author, "--category", "process", "--statement", words, *extra]


def run_refused(project: Path, environ: dict[str, str], arguments: list[str], refusal: str) -> None:
    """The command is refused for the reason given, and the memory keeps its decisions and its commits."""
    decisions = project / MEMORY_FOLDER / "decisions"
    before = project_files(decisions), memory_commit_count(project, environ)

    refused = run_harness(project, environ, arguments)

    assert refused.exit_code == 1 and refusal in refused.stderr, refused
    assert (project_files(decisions), memory_commit_count(project, environ)) == before


# Red when the clause of `lead_decision` that a case names is deleted; the human:owner case when `--decided-by` keeps
# that text or its words go unchecked; the last case when `lead_session` takes a command with no session id for one
# outside Claude.
@pytest.mark.parametrize(("arguments", "session", "refusal"), [
    (decide(LEAD, modules=f"{MODULE},{OTHER_MODULE}"), AS_LEAD, "decisions of one module only"),
    (decide(LEAD, "--scope", "global"), AS_LEAD, "decisions of one module only"),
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
    (owner_decide("We keep one queue.", author="human:owner"), AS_LEAD, "Anna's decision is not recorded: no transcript of session"),
    (owner_decide("We keep one queue."), WITHOUT_AN_ID, "Anna's decision is not recorded: no transcript of session unknown"),
], ids=[
    "two modules", "global scope", "as a product decider", "as helm", "an empty name", "a name like Helm's",
    "as a default", "a question", "money", "security", "a zone tag", "over Helm's decision", "over its own the owner confirmed",
    "as human:owner, never typed", "no session id",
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


# Six words of its own, the fewest a lead records, and an id beside them.
TYPED = "Одна черга.\nПрибрати `drain`. Пам'ять лишається. D-T-0269."
ON_ONE_LINE = "Одна черга. Прибрати `drain`. Пам'ять лишається. D-T-0269."
CUT_BOTTOM_LINE = "Anna said: Одна черга. Прибрати `drain`. Пам'ять лишається. …"


# Red when the owner's line breaks are kept, the source loses `relayed`, an older line with the same words is named, the
# bottom line is not cut to its limit, the record has no `why`, or six words are too few.
def test_decide__when_the_owner_typed_the_words_in_the_leads_chat__then_they_stand_as_the_owners_decision(
    lead_project, git_environ, tmp_path
):
    profile = tmp_path.resolve() / PROFILE_FOLDER
    entries = [slash_command_entry(LEAD_SESSION), typed_entry(LEAD_SESSION, TYPED), typed_entry(LEAD_SESSION, TYPED)]
    transcript = write_transcript(profile, LEAD_SESSION, entries)

    decided = run_harness(lead_project, {**git_environ, **AS_LEAD}, owner_decide(TYPED))
    digested = run_harness(lead_project, {**git_environ, **AS_HELM}, ["digest", "build", "--why", "the day's records"])

    assert (decided.exit_code, digested.exit_code) == (0, 0), (decided, digested)
    decision_id = decided.stdout.strip()
    record = (lead_project / MEMORY_FOLDER / "decisions" / f"{decision_id}.md").read_text()
    assert decision_id.startswith("D-T-") and "status: active" in record, record
    assert f"# {decision_id} · {ON_ONE_LINE}\n" in record and f"## Decision\n{ON_ONE_LINE}\n" in record, record
    assert f'bottom_line: "{CUT_BOTTOM_LINE}"' in record, record
    assert f'source: "lead chat, relayed; {transcript}:3"' in record, record
    digest = next((lead_project / MEMORY_FOLDER / "digest").glob("*.md")).read_text()
    assert any(decision_id in row and "relayed" in row for row in digest.splitlines()), digest
    doctor = run_harness(lead_project, git_environ, ["doctor"])
    assert "problem(s)" in doctor.stdout and "No reason given" not in doctor.stdout, doctor


RULING = "We keep one queue for now."
START = slash_command_entry(LEAD_SESSION)
EARLIER = typed_entry(LEAD_SESSION, "Start on the queue.")
NAMING_A_QUESTION = "Q-billing-0001 take the first option, not the second."
# Five words of its own: a path is one word and the id is none.
SHORT_REPLY = "Так, наразі виглядає добре docs/plans/queue-split.md (REL-104)."
NOT_ON_A_LINE = "no line of this chat holds those words as the whole text the owner typed"


# Red when the clause of `check_quote` or `typed_line_of_session` that a case names is deleted or loosened.
@pytest.mark.parametrize(("own_lines", "other_lines", "words", "refusal"), [
    ([typed_entry(LEAD_SESSION, RULING)], [], RULING, "line 1 is the first prompt of its chat"),
    ([START, typed_entry(LEAD_SESSION, f"{RULING} Ship it on Friday.")], [], RULING, NOT_ON_A_LINE),
    ([START, typed_entry(LEAD_SESSION, SHORT_REPLY)], [], SHORT_REPLY, "line 2 has fewer than 6 words of its own. What this command cannot record goes to Helm"),
    ([START, typed_entry(LEAD_SESSION, "ok, go ahead")], [], "ok, go ahead", "line 2 has fewer than 6 words of its own"),
    ([START, typed_entry(LEAD_SESSION, RULING, {"kind": "peer"})], [], RULING, NOT_ON_A_LINE),
    ([START], [slash_command_entry(OTHER_SESSION), typed_entry(OTHER_SESSION, RULING)], RULING, NOT_ON_A_LINE),
    (
        [START, EARLIER, EARLIER, EARLIER, typed_entry(LEAD_SESSION, NAMING_A_QUESTION)], [], NAMING_A_QUESTION,
        "line 5 names Q-billing-0001. What this command cannot record goes to Helm",
    ),
], ids=["the first prompt", "a part of a line", "a short reply", "a short approval", "a peer's message", "another session's chat", "a named question"])
def test_decide__when_the_words_are_no_ruling_the_owner_typed_in_that_chat__then_refused_and_nothing_is_written(
    lead_project, git_environ, tmp_path, own_lines, other_lines, words, refusal
):
    profile = tmp_path.resolve() / PROFILE_FOLDER
    write_transcript(profile, LEAD_SESSION, own_lines)
    write_transcript(profile, OTHER_SESSION, other_lines)

    run_refused(lead_project, {**git_environ, **AS_LEAD}, owner_decide(words), refusal)


# Every other option of `decide`, with values the checks that come before this refusal accept.
EVERY_OTHER_OPTION = {
    "--why": "one reader is enough",
    "--source": "lead chat",
    "--provenance": "observed",
    "--meeting": "dump/transcript.md#00:47:18",
    "--bottom-line": "We keep one queue.",
    "--title": "One queue",
    "--question": "Q-billing-0001",
    "--context": "two queues today",
    "--rationale": "one reader",
    "--differences": "none",
    "--consequence": "one worker",
    "--scope": "module",
    "--tags": "queue",
    "--precedents": "D-T-0001",
    "--criteria": "precedent_active=true",
    "--supersedes": "D-CTO-0001",
    "--revokes": "D-CTO-0002",
    "--revisit-when": "a second reader",
}


# Red when the comparison with the allowed options is deleted, or a name joins that set.
def test_decide__when_a_lead_adds_to_the_owners_words__then_refused_naming_each_option(lead_project, git_environ):
    arguments = owner_decide(RULING, *(part for option in EVERY_OTHER_OPTION.items() for part in option))
    decisions = lead_project / MEMORY_FOLDER / "decisions"
    before = project_files(decisions), memory_commit_count(lead_project, git_environ)

    refused = run_harness(lead_project, {**git_environ, **AS_LEAD}, arguments)

    named = re.search(r"drop (.+?): a lead gives only Anna's whole typed text", refused.stderr)
    assert refused.exit_code == 1 and named, refused
    assert set(named.group(1).split(", ")) == set(EVERY_OTHER_OPTION), refused
    assert (project_files(decisions), memory_commit_count(lead_project, git_environ)) == before


QUESTION_ID = "Q-billing-0001"
ANSWER = ["answer", QUESTION_ID, "--decision", "D-T-0001", "--answer", "The first invoice's year.", "--answered-by", OWNER, "--why", "it is settled"]


# Red when `session_refusal` loses its Helm-only clause (all four), reads only the first word (the double dash), or
# refuses Helm's session too (all four). The role guard's own table holds every name of the list (test_guard_hook.py).
@pytest.mark.parametrize("shell_form", [
    "{harness} {answer}",
    "{harness} -- {answer}",
    "for question in one; do {harness} {answer}; done",
    "cat <<NOTE\n$({harness} {answer})\nNOTE",
], ids=["typed plainly", "after a double dash", "after a shell keyword", "in an unquoted heredoc"])
def test_helm_only_command__when_a_claude_session_runs_it__then_only_helms_own_writes(lead_project, git_environ, shell_form):
    memory = lead_project / MEMORY_FOLDER
    ran(lead_project, git_environ, "claim", QUESTION_ID)
    harness = shlex.join([sys.executable, "-S", str(lead_project / "harness/bin/harness.py")])
    typed = ["sh", "-c", shell_form.format(harness=harness, answer=shlex.join(ANSWER))]
    before = project_files(memory), memory_commit_count(lead_project, git_environ)

    from_a_lead = ToolRunner({**git_environ, **AS_LEAD}).run(typed, cwd=lead_project)
    after = project_files(memory), memory_commit_count(lead_project, git_environ)
    from_helm = ToolRunner({**git_environ, **AS_HELM}).run(typed, cwd=lead_project)

    assert "Put the question to Helm with harness ask" in from_a_lead.stderr, from_a_lead
    assert after == before
    assert (memory / "outbox" / MODULE / f"{QUESTION_ID}.answered.md").is_file(), from_helm


# Red when the check runs after the parser, which reads the memory's STANDARD.md for its help.
def test_helm_only_command__when_a_lead_types_it_without_its_arguments__then_the_session_is_refused_first(lead_project, git_environ):
    run_refused(lead_project, {**git_environ, **AS_LEAD}, ["answer"], "its id is not the one in .harness/state/helm-session-id")


# Red when `session_refusal` judges the session although the broken file leaves nobody known as Helm.
def test_helm_only_command__when_the_project_file_is_broken__then_the_refusal_names_that_and_not_the_session(lead_project, git_environ):
    (lead_project / ".harness" / "project.json").write_text("{not json")

    run_refused(lead_project, {**git_environ, **AS_HELM}, ["answer"], "this project's helm-kit settings cannot be read")


# Red when `session_refusal` loses its owner-only clause or lets Helm's session past it, or refuses a terminal too.
def test_owner_command__when_run_inside_a_claude_session__then_refused_before_its_proof_is_checked(lead_project, git_environ):
    in_a_terminal = run_harness(lead_project, git_environ, ["owner"])

    run_refused(lead_project, {**git_environ, **AS_HELM}, ["owner"], "harness owner: Only the project's owner runs this")
    assert "owner proof missing" in in_a_terminal.stderr, in_a_terminal
