"""An owner answer given by one option letter, through the real `harness owner` the pane signs for: the decision written
carries the chosen option's full text after the letter, a letter no option has is refused before anything is written,
a stopped letter answer finishes when sent again, and the decision binds the acceptance its option names."""

from __future__ import annotations

from pathlib import Path

import pytest

from control_plane.tests.control_plane_runs import MEMORY_FOLDER, TEST_OWNER_KEY, control_plane_project, memory_locations
from control_plane.tests.loop_runs import in_own_loop
from control_plane.tests.owner_memory import record_text
from control_plane.tests.owner_runs import (
    PREVIEWS,
    WRITES,
    MovableClock,
    log_in,
    owner_app,
    owner_client,
    owner_key_set,  # noqa: F401 - a fixture registers by being imported
    post_form,
    run_as_shown,
)
from harness_control_plane.owner.forms import AnswerAction
from harness_control_plane.owner.keys import KEY_NAME, OwnerKey
from harness_control_plane.owner.runner import CliRunner
from kit.tests.helm_kit_runs import git_lines
from kit.tests.roadmap_runs import feature, feature_of, roadmap, roadmap_text, run_harness

FEATURE_ID = "BIL-9001"
ACCEPTANCE_ITEM = "AC-BIL-9001-1: An invoice reaches the customer by email."
LETTERED = "Q-billing-9201"  # options "- A. …" to "- C. …"
COLONED = "Q-billing-9202"  # options "- A: …" and "- B: …", then a paragraph that is no option
UNLETTERED = "Q-billing-9203"  # options with no letter
ESCALATED = "Q-billing-9204"  # offers A to C itself, but is bound to ESCALATION, which offers A and B
ESCALATION = "E-9201"
TEMPLATED = "Q-billing-9206"  # options "- **A. …** Pro: …" as the seed's question template writes them
EMPTIED = "Q-billing-9208"  # an empty "- A." right before "- B. …"
CROSSED = "Q-billing-9209"  # option A's comment runs onto an unindented line, and option C sits inside a comment
TRAILED = "Q-billing-9205"  # options "- A. …" and "- B. …", then a plain line with no blank line before it
# Each bound text's rec-tag-v1, worked out once by hand: "rec:" and the first 8 hex digits of the text's sha256.
LETTERED_TAG = "rec:4e9a21ef"  # "Send them by email."
COLONED_TAG = "rec:e2b4d6bf"  # "Send them on the first of the month."
UNLETTERED_TAG = "rec:6c039a3d"  # "Send them on paper."
ESCALATION_TAG = "rec:ee5df0f2"  # "Delete it after ninety days."
EMAIL_OPTION = f"B. Send them by email; {FEATURE_ID} ships it with AC-BIL-9001-1."
# The statements written out by hand: what a release before this one wrote for "B", and what this one writes.
LETTER_B_BARE = f"B → answers {LETTERED} ({LETTERED_TAG})"
LETTER_B_EXPANDED = f"{LETTER_B_BARE}: {EMAIL_OPTION}"
NEW_DECISION = Path("decisions") / "D-T-0001.md"  # the memory holds no D-T, so the CLI numbers the new one 0001
# A memory hook that refuses any commit touching outbox/, so an answer run stops after its decision and before its answer.
OUTBOX_REFUSING_HOOK = "#!/bin/sh\ngit diff --cached --name-only | grep -q '^outbox/' && exit 1\nexit 0\n"
EXECUTABLE_MODE = 0o755


def question(record_id: str, title: str, options: str, would_do: str) -> str:
    return record_text(
        {"id": record_id, "status": "open", "from": "billing", "to": "architecture", "module": "billing", "scope": "module",
         "category": "architecture", "tags": "[owner]", "kind": "decision", "priority": "P2", "blocking": "[]", "feature": "null",
         "recorded_at": "2026-11-06T09:00:00Z", "recorded_by": "billing-lead", "provenance": "observed"},
        f"{record_id} · {title}", {"Question": title, "Options the team sees": options, "What the team would do": would_do})


LETTER_MEMORY_FILES: dict[str, str] = {
    "STANDARD.md": "# STANDARD\n",
    ".gitignore": ".lock\n",  # as a seeded memory ignores the CLI's lock file
    "modules/billing/dossier.md": "# billing\n",
    "modules/billing/roadmap.json": roadmap_text(roadmap([feature(FEATURE_ID)])),
    f"inbox/helm/{LETTERED}.md": question(
        LETTERED, "How do invoices reach the customer?",
        f"- A. Post them on paper.\n- {EMAIL_OPTION}\n- C. Leave them in the customer portal.", "Send them by email."),
    f"inbox/helm/{COLONED}.md": question(
        COLONED, "How often do reminders go out?", "- A: Monthly.\n- B: Weekly,\n  every Monday.\n\nEither suits the team.",
        "Send them on the first of the month."),
    f"inbox/helm/{TRAILED}.md": question(
        TRAILED, "How do invoices reach the customer?", "- A. Post them on paper.\n- B. Send them by email.\nThe team leans B; see K-1.",
        "Send them by email."),
    f"inbox/helm/{TEMPLATED}.md": question(
        TEMPLATED, "How do invoices reach the customer?",
        "- **A. Post them on paper.** Pro: every customer can read it.\n- **B. Send them by email.** Pro: it arrives the same day.",
        "Send them by email."),
    f"inbox/helm/{EMPTIED}.md": question(
        EMPTIED, "How do invoices reach the customer?", "- A.\n- B. Send them by email.", "Send them by email."),
    f"inbox/helm/{CROSSED}.md": question(
        CROSSED, "How do invoices reach the customer?",
        "- A. Post them on paper. <!-- the lead's note\non two lines -->\n- B. Send them by email.\n<!--\n- C. Fax them.\n-->",
        "Send them by email."),
    f"inbox/helm/{UNLETTERED}.md": question(UNLETTERED, "How are receipts sent?", "- Paper\n- Email", "Send them on paper."),
    f"inbox/helm/processing/{ESCALATED}.md": question(
        ESCALATED, "How long do we keep card data?", "- A. Ask the customer.\n- B. Keep everything.\n- C. Keep nothing.", "Keep everything."),
    f"escalations/{ESCALATION}.md": record_text(
        {"id": ESCALATION, "question": ESCALATED, "desk": "owner", "modules": "[billing]", "blocking": "[billing]",
         "reason": "forbidden-zone:irreversible-data", "status": "open", "decision": "null",
         "recorded_at": "2026-11-06T10:00:00Z", "recorded_by": "helm", "provenance": "observed"},
        f"{ESCALATION} · How long do we keep card data?",
        {"Question": "How long do we keep card data?", "Options": "- A. Keep it for a year.\n- B. Delete it after ninety days.",
         "Recommendation": "Delete it after ninety days.", "Owner's answer": "Open."}),
}


@pytest.fixture
def letter_project(tmp_path: Path, git_environ: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> Path:
    project = control_plane_project(tmp_path, git_environ, memory_files=LETTER_MEMORY_FILES)
    (project / ".env").write_text(f"{KEY_NAME}={TEST_OWNER_KEY}\n")  # harness owner reads the key from the project's .env alone
    monkeypatch.setenv("HOME", git_environ["HOME"])  # the CLI's git commits with the test's identity, never the developer's
    return project


def cli_runner(project: Path) -> CliRunner:
    owner_key = OwnerKey.from_text(TEST_OWNER_KEY)
    assert owner_key is not None
    return CliRunner(owner_key, project / MEMORY_FOLDER, harness_py=project / "harness" / "bin" / "harness.py")


def letter_answer(question_id: str, rec_tag: str, words: str) -> AnswerAction:
    return AnswerAction(kind="answer", question_id=question_id, mode="answer", rec_tag=rec_tag, words=words)


def decision_title(project: Path) -> str:
    text = (project / MEMORY_FOLDER / NEW_DECISION).read_text()
    return next(line for line in text.splitlines() if line.startswith("# ")).partition(" · ")[2]


def decision_section(project: Path) -> str:
    return (project / MEMORY_FOLDER / NEW_DECISION).read_text().partition("## Decision\n")[2].partition("\n")[0]


@pytest.mark.parametrize(("question_id", "rec_tag", "words", "expected"), [
    (COLONED, COLONED_TAG, " b ", f"b → answers {COLONED} ({COLONED_TAG}): B: Weekly, every Monday."),
    (ESCALATED, ESCALATION_TAG, "B", f"B → answers {ESCALATION} / {ESCALATED} ({ESCALATION_TAG}): B. Delete it after ninety days."),
    (TRAILED, LETTERED_TAG, "B", f"B → answers {TRAILED} ({LETTERED_TAG}): B. Send them by email."),
    (TEMPLATED, LETTERED_TAG, "B", f"B → answers {TEMPLATED} ({LETTERED_TAG}): B. Send them by email. Pro: it arrives the same day."),
    (EMPTIED, LETTERED_TAG, "B", f"B → answers {EMPTIED} ({LETTERED_TAG}): B. Send them by email."),
    (CROSSED, LETTERED_TAG, "A", f"A → answers {CROSSED} ({LETTERED_TAG}): A. Post them on paper."),
], ids=["a coloned option on two lines, by a lower-case letter with spaces around it",
        "an escalated question, by the escalation's option", "a last option with a plain line right after it",
        "an option in bold as the question template writes it, without its bold markers",
        "an option right after an empty one",
        "an option whose comment runs onto the next line, without the comment"])
def test_owner_answer__when_the_words_are_one_option_letter__then_the_decision_title_and_section_carry_that_option_after_the_letter(
    letter_project, question_id, rec_tag, words, expected
):
    result = run_as_shown(cli_runner(letter_project), letter_answer(question_id, rec_tag, words))

    assert result.status == "written", result.reason
    assert (decision_title(letter_project), decision_section(letter_project)) == (expected, expected)


@pytest.mark.parametrize(("question_id", "rec_tag", "words", "carried"), [
    (LETTERED, LETTERED_TAG, "D", ["D", LETTERED, "offers A, B, C:"]),
    (UNLETTERED, UNLETTERED_TAG, "A", ["A", UNLETTERED, "no lettered option"]),
    (ESCALATED, ESCALATION_TAG, "D", ["D", f"{ESCALATION} / {ESCALATED}", "offers A, B:"]),
    (LETTERED, LETTERED_TAG, "\u0412", ["\u0412", LETTERED, "offers A, B, C:"]),
    (CROSSED, LETTERED_TAG, "C", ["C", CROSSED, "offers A, B:"]),
], ids=["a letter past the options", "options with no letter", "an escalated question", "a Cyrillic letter that looks like B",
        "an option inside a comment"])
def test_owner_answer__when_the_letter_names_no_option__then_it_is_refused_naming_the_offered_letters_and_nothing_is_written(
    letter_project, git_environ, question_id, rec_tag, words, carried
):
    memory = letter_project / MEMORY_FOLDER
    head_before = git_lines(memory, git_environ, "rev-parse", "HEAD")

    result = run_as_shown(cli_runner(letter_project), letter_answer(question_id, rec_tag, words))

    assert result.status == "refused"
    assert [part for part in carried if part not in result.reason] == [], result.reason
    assert git_lines(memory, git_environ, "rev-parse", "HEAD") == head_before
    assert git_lines(memory, git_environ, "status", "--porcelain") == []


def test_owner_answer__when_the_text_changed_after_the_page_showed_it__then_it_is_refused_naming_the_current_tag_and_nothing_is_written(
    letter_project, git_environ
):
    memory = letter_project / MEMORY_FOLDER
    head_before = git_lines(memory, git_environ, "rev-parse", "HEAD")

    result = run_as_shown(cli_runner(letter_project), letter_answer(LETTERED, "rec:00000000", "B"))

    carried = [f"{LETTERED} changed after the page showed it", LETTERED_TAG]
    assert result.status == "refused"
    assert [part for part in carried if part not in result.reason] == [], result.reason
    assert git_lines(memory, git_environ, "rev-parse", "HEAD") == head_before
    assert git_lines(memory, git_environ, "status", "--porcelain") == []


@pytest.mark.parametrize("words", ["B.", "1"], ids=["a letter with a dot", "a digit"])
def test_owner_answer__when_the_words_are_not_a_lone_letter__then_the_decision_holds_them_as_today(letter_project, words):
    result = run_as_shown(cli_runner(letter_project), letter_answer(LETTERED, LETTERED_TAG, words))

    assert result.status == "written", result.reason
    assert decision_section(letter_project) == f"{words} → answers {LETTERED} ({LETTERED_TAG})"


def test_feature_acceptance__when_bound_to_a_decision_answered_by_letter_through_the_owner_route__then_the_option_s_items_are_bound(
    letter_project, git_environ, owner_key_set
):
    clock = MovableClock()
    locations = memory_locations(letter_project, letter_project / MEMORY_FOLDER)
    client = owner_client(owner_app(locations, runner=cli_runner(letter_project), clock=clock))
    login = log_in(client, clock.now)
    fields = {"kind": "answer", "question_id": LETTERED, "mode": "answer", "rec_tag": LETTERED_TAG, "words": "B", "csrf": login.csrf}
    previewed = post_form(client, PREVIEWS, fields, login.headers())
    assert previewed.status_code == 200, previewed.text
    assert previewed.json()["result"]["preview"]["statement"] == LETTER_B_EXPANDED
    written = post_form(client, WRITES, {**fields, "confirm": previewed.json()["confirm"]}, login.headers())
    assert written.status_code == 200, written.text
    decision_id = next(record["id"] for record in written.json()["records"] if record["step"] == "decide")

    bound = run_harness(letter_project, git_environ, ["feature", "billing", FEATURE_ID, "--acceptance", ACCEPTANCE_ITEM,
                                                      f"--decision={decision_id}", "--why=the owner chose option B"])

    assert bound.ok, bound.stderr
    assert feature_of(letter_project, FEATURE_ID)["acceptance"] == [ACCEPTANCE_ITEM]


# Red when the Control Plane does not send the digest of the preview, or the CLI does not compare it.
def test_owner_route__when_the_option_changes_between_the_preview_and_the_send__then_refused_and_nothing_is_written(
    letter_project, git_environ, owner_key_set
):
    clock = MovableClock()
    memory = letter_project / MEMORY_FOLDER
    client = owner_client(owner_app(memory_locations(letter_project, memory), runner=cli_runner(letter_project), clock=clock))
    login = log_in(client, clock.now)
    fields = {"kind": "answer", "question_id": LETTERED, "mode": "answer", "rec_tag": LETTERED_TAG, "words": "B", "csrf": login.csrf}
    previewed = post_form(client, PREVIEWS, fields, login.headers())
    question_file = memory / "inbox" / "helm" / f"{LETTERED}.md"
    question_file.write_text(question_file.read_text().replace(EMAIL_OPTION, "B. Send them by fax."))
    git_lines(memory, git_environ, "commit", "--quiet", "--all", "-m", "the team changes an option")
    head_before = git_lines(memory, git_environ, "rev-parse", "HEAD")

    refused = post_form(client, WRITES, {**fields, "confirm": previewed.json()["confirm"]}, login.headers())

    assert (refused.status_code, refused.json()["refusal"]) == (409, "stale"), refused.text
    assert git_lines(memory, git_environ, "rev-parse", "HEAD") == head_before


def as_an_older_release_wrote_it(project: Path, git_environ: dict[str, str]) -> None:
    """The stopped D-T's title and Decision set to the letter alone, committed without the outbox the hook refuses."""
    decision = project / MEMORY_FOLDER / NEW_DECISION
    decision.write_text(decision.read_text().replace(LETTER_B_EXPANDED, LETTER_B_BARE))
    git_lines(project / MEMORY_FOLDER, git_environ, "commit", "--quiet", "-m", "as an older release wrote it", "--", "decisions")


def stop_a_letter_answer_after_its_decision(project: Path, git_environ: dict[str, str], older_release: bool) -> str:
    """Sends "B" while a memory hook refuses outbox/ commits, so the run stops after its D-T; the hook is gone afterwards."""
    hook = project / MEMORY_FOLDER / ".git" / "hooks" / "pre-commit"
    hook.write_text(OUTBOX_REFUSING_HOOK)
    hook.chmod(EXECUTABLE_MODE)
    stopped = run_as_shown(cli_runner(project), letter_answer(LETTERED, LETTERED_TAG, "B"))
    if older_release:
        as_an_older_release_wrote_it(project, git_environ)
    hook.unlink()
    return stopped.status


def decision_files(project: Path) -> list[str]:
    return sorted(path.name for path in (project / MEMORY_FOLDER / "decisions").glob("D-T-*.md"))


@pytest.mark.parametrize(("older_release", "held_statement"), [(False, LETTER_B_EXPANDED), (True, LETTER_B_BARE)],
                         ids=["written by this release", "written by an older release"])
def test_owner_answer__when_a_letter_answer_stopped_after_its_decision__then_the_same_call_previews_and_finishes_the_statement_its_decision_holds(
    letter_project, git_environ, older_release, held_statement
):
    stopped = stop_a_letter_answer_after_its_decision(letter_project, git_environ, older_release)

    previewed = in_own_loop(cli_runner(letter_project).run(letter_answer(LETTERED, LETTERED_TAG, "B"), dry_run=True))
    finished = run_as_shown(cli_runner(letter_project), letter_answer(LETTERED, LETTERED_TAG, "B"))

    assert (stopped, finished.status) == ("stopped", "written"), finished.reason
    assert previewed.preview is not None and previewed.preview.statement == held_statement
    assert decision_files(letter_project) == [NEW_DECISION.name]
    assert (decision_title(letter_project), decision_section(letter_project)) == (held_statement, held_statement)
    assert NEW_DECISION.stem in (letter_project / MEMORY_FOLDER / "outbox" / "billing" / f"{LETTERED}.answered.md").read_text()


def test_owner_answer__when_a_stopped_letter_answer_is_sent_again_with_another_letter__then_it_is_refused_with_its_decision_unchanged(
    letter_project, git_environ
):
    stopped = stop_a_letter_answer_after_its_decision(letter_project, git_environ, older_release=False)

    other = run_as_shown(cli_runner(letter_project), letter_answer(LETTERED, LETTERED_TAG, "C"))

    assert (stopped, other.status) == ("stopped", "refused"), other.reason
    assert "other words" in other.reason
    assert decision_files(letter_project) == [NEW_DECISION.name]
    assert decision_section(letter_project) == LETTER_B_EXPANDED
