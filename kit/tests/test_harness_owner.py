"""`harness owner answer` and `harness owner verdict`, started exactly as the Control Plane starts them: the pane's own
argument list, environment and proof, with a key made for the test. Pinned: the commits and their trailers, the one
JSON line, the exit code, and that the proof is checked and both secrets removed before any git process starts."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from pydantic import BaseModel, ConfigDict

from harness_control_plane.owner.forms import AnswerAction, VerdictAction
from harness_control_plane.owner.keys import CLI_PROOF_LABEL, KEY_NAME
from harness_control_plane.owner.runner import owner_proof, owner_tokens
from kit.tests.harness_runs import OUTCOMES, RunWindow, assert_pinned, assert_unchanged, install_pre_commit_hook
from kit.tests.owner_runs import (
    ThrowawayKey,
    answer_action,
    git_spy_log,
    keyed_launch,
    own_tag,
    run_owner,
    with_git_spy,
)

PINS = OUTCOMES / "owner"
ESCALATED_QUESTION = "inbox/helm/processing/Q-billing-0004.md"
PENDING_DECISION = "decisions/D-CTO-0001.md"
STALE_TAG = "rec:00000000"
SHORT_KEY_LENGTH = 31  # one byte under the 32 the CLI needs; the other side of the edge is the parity test's
# The CLI refuses a proof older than 30 s or more than 5 s ahead, and reads the real clock. The cases sit well away from
# those edges so a loaded machine does not move them across, yet a window widened to 100 s and 50 s accepts both refused
# proofs, and one narrowed below ACCEPTED_AGE_SECONDS refuses the accepted one.
EXPIRED_SECONDS = 60
AHEAD_SECONDS = 20
ACCEPTED_AGE_SECONDS = 10
MALFORMED_PROOF = "v1.not-a-proof"
OUTBOX_REJECTING_HOOK = (
    "#!/bin/sh\nif git diff --cached --name-only | grep -q '^outbox/'; then echo 'RuleID: outbox-rule' >&2; exit 1; fi\nexit 0\n"
)
PROOF_MISSING = "owner proof missing: HARNESS_OWNER_PROOF is not set; only the control plane, holding the key, runs harness owner"


def verdict(project: Path, choice: str = "ok", words: str = "", rec_tag: str | None = None) -> VerdictAction:
    return VerdictAction(kind="verdict", decision_id="D-CTO-0001", verdict=choice, rec_tag=rec_tag or own_tag(project, "decision", PENDING_DECISION), words=words)


ACTIONS: dict[str, Callable[[Path], AnswerAction | VerdictAction]] = {
    "answer-approve": lambda project: answer_action(project),
    "answer-words": lambda project: answer_action(project, "answer", "Start the count in the fiscal year."),
    "answer-partial": lambda project: answer_action(project, "partial", "The calendar year, unless the accountant objects."),
    "answer-escalated": lambda project: answer_action(project, question=ESCALATED_QUESTION),
    "verdict-ok": lambda project: verdict(project),
    "verdict-no": lambda project: verdict(project, "no", "Refunds share the invoice sequence."),
    "verdict-clarify": lambda project: verdict(project, "clarify", "Only full refunds get a number of their own."),
}


class ProofCase(BaseModel):
    """A proof the CLI must refuse before it reads a word of the command line, and the reason it gives."""

    model_config = ConfigDict(frozen=True)

    case_id: str
    reason: str
    proof: Callable[[ThrowawayKey, list[str]], str]
    key_length: int | None = None
    extra_words: tuple[str, ...] = ()


def made_at(offset_seconds: int) -> Callable[[ThrowawayKey, list[str]], str]:
    return lambda key, tokens: owner_proof(key.owner_key().derive(CLI_PROOF_LABEL), tokens, time.time() + offset_seconds)


def for_other_words(key: ThrowawayKey, tokens: list[str]) -> str:
    return owner_proof(key.owner_key().derive(CLI_PROOF_LABEL), [*tokens[:1], "Q-billing-0002", *tokens[2:]], time.time())


PROOF_CASES = (
    ProofCase(case_id="missing", reason=PROOF_MISSING, proof=lambda key, tokens: ""),
    ProofCase(
        case_id="short-key",
        reason="owner key missing or shorter than 32 bytes (HELM_CONTROL_PLANE_ENCRYPTION_KEY); owner writes are off",
        proof=made_at(0),
        key_length=SHORT_KEY_LENGTH,
    ),
    ProofCase(case_id="malformed", reason="owner proof malformed", proof=lambda key, tokens: MALFORMED_PROOF),
    ProofCase(case_id="expired", reason="owner proof expired or from the future", proof=made_at(-EXPIRED_SECONDS)),
    ProofCase(case_id="ahead", reason="owner proof expired or from the future", proof=made_at(AHEAD_SECONDS)),
    ProofCase(case_id="other-words", reason="owner proof does not match this call", proof=for_other_words),
    # An argument the parser rejects would exit 2 if the command line were read before the proof.
    ProofCase(case_id="missing-with-unknown-argument", reason=PROOF_MISSING, proof=lambda key, tokens: "", extra_words=("--bogus",)),
)


def refused_line(reason: str) -> dict:
    return {
        "status": "refused", "records": [], "commits": [], "released": [], "answered": [], "echo": "", "reason": reason,
        "rec_tag": "", "current_rec_tag": "", "preview": None,
    }


@pytest.mark.parametrize("case_id", sorted(ACTIONS))
def test_owner_call__when_the_proof_is_valid__then_it_writes_the_pinned_commits_and_prints_the_pinned_json_line(case_id, base_project, run_environ):
    window = RunWindow.opened()
    launch = keyed_launch(base_project, run_environ, ACTIONS[case_id](base_project))
    assert_pinned(run_owner(base_project, run_environ, launch, window), PINS / case_id)


def test_owner_call__when_the_proof_is_a_few_seconds_old__then_it_writes_what_a_fresh_proof_writes(base_project, run_environ):
    key = ThrowawayKey.made()
    action = answer_action(base_project)
    proof = made_at(-ACCEPTED_AGE_SECONDS)(key, owner_tokens(action))
    window = RunWindow.opened()
    outcome = run_owner(base_project, run_environ, keyed_launch(base_project, run_environ, action, key, proof=proof), window)
    assert_pinned(outcome, PINS / "answer-approve")


@pytest.mark.parametrize("case_id", ["answer-stale", "verdict-stale"])
def test_owner_call__when_the_rec_tag_is_stale__then_it_is_refused_naming_the_current_tag_and_changes_nothing(case_id, base_project, run_environ):
    action = answer_action(base_project, rec_tag=STALE_TAG) if case_id == "answer-stale" else verdict(base_project, rec_tag=STALE_TAG)
    window = RunWindow.opened()
    outcome = run_owner(base_project, run_environ, keyed_launch(base_project, run_environ, action), window, watch_project=True)
    assert_unchanged(outcome)
    assert_pinned(outcome, PINS / case_id)


@pytest.mark.parametrize("case_id", ["answer-dry-run", "verdict-dry-run"])
def test_owner_call__when_it_is_a_dry_run__then_it_prints_the_preview_and_changes_no_memory_byte_or_commit(case_id, base_project, run_environ):
    action = ACTIONS["answer-words"](base_project) if case_id == "answer-dry-run" else ACTIONS["verdict-no"](base_project)
    window = RunWindow.opened()
    outcome = run_owner(base_project, run_environ, keyed_launch(base_project, run_environ, action, dry_run=True), window, watch_project=True)
    assert_unchanged(outcome)
    assert_pinned(outcome, PINS / case_id)


@pytest.mark.parametrize("case", PROOF_CASES, ids=lambda case: case.case_id)
def test_owner_call__when_the_proof_is_not_valid__then_it_is_refused_with_its_reason_before_the_arguments_are_read(case, base_project, run_environ, tmp_path):
    key = ThrowawayKey.made(case.key_length) if case.key_length else ThrowawayKey.made()
    action = answer_action(base_project)
    proof = case.proof(key, owner_tokens(action))
    launch = with_git_spy(keyed_launch(base_project, run_environ, action, key, proof=proof, extra_words=case.extra_words), tmp_path)
    outcome = run_owner(base_project, run_environ, launch, RunWindow.opened(), watch_project=True)
    assert outcome.exit_code == 1, outcome
    assert (json.loads(outcome.stdout), outcome.stderr) == (refused_line(case.reason), "")
    assert_unchanged(outcome)
    assert git_spy_log(tmp_path) == []


def test_owner_call__when_it_runs_git__then_no_git_process_sees_the_key_or_the_proof(base_project, run_environ, tmp_path):
    key = ThrowawayKey.made()
    launch = keyed_launch(base_project, run_environ, answer_action(base_project), key)
    launch = with_git_spy(launch.model_copy(update={"environ": {**launch.environ, KEY_NAME: key.text.get_secret_value()}}), tmp_path)
    outcome = run_owner(base_project, run_environ, launch, RunWindow.opened())
    seen = git_spy_log(tmp_path)
    assert (outcome.exit_code, bool(seen), set(seen)) == (0, True, {"not seen"})


def test_owner_answer__when_a_later_step_commit_is_rejected__then_it_stops_with_exit_3_keeping_the_earlier_commits_and_restoring_that_steps_files(base_project, run_environ):
    install_pre_commit_hook(base_project, OUTBOX_REJECTING_HOOK)
    window = RunWindow.opened()
    assert_pinned(run_owner(base_project, run_environ, keyed_launch(base_project, run_environ, answer_action(base_project)), window), PINS / "later-step-rejected")


def test_owner_answer__when_run_again_after_a_stop__then_it_finishes_with_the_decision_already_written(base_project, run_environ):
    window = RunWindow.opened()
    action = answer_action(base_project)
    hook = install_pre_commit_hook(base_project, OUTBOX_REJECTING_HOOK)
    stopped = run_owner(base_project, run_environ, keyed_launch(base_project, run_environ, action), window)
    assert stopped.exit_code == 3
    hook.unlink()
    assert_pinned(run_owner(base_project, run_environ, keyed_launch(base_project, run_environ, action), window), PINS / "run-again")


@pytest.mark.parametrize("case_id", ["text-written", "text-preview", "text-refused"])
def test_owner_call__when_json_is_not_asked__then_it_prints_text_for_a_person(case_id, base_project, run_environ):
    action = answer_action(base_project, rec_tag=STALE_TAG) if case_id == "text-refused" else answer_action(base_project)
    window = RunWindow.opened()
    launch = keyed_launch(base_project, run_environ, action, dry_run=case_id == "text-preview", as_json=False)
    assert_pinned(run_owner(base_project, run_environ, launch, window), PINS / case_id)
