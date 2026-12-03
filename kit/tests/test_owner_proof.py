"""`harness owner` checks a proof made for exactly the words it is run with: the real command on a real project, with proofs made as the control plane makes them."""

from __future__ import annotations

import json
import time
from pathlib import Path

from harness_control_plane.owner.keys import CLI_PROOF_LABEL, KEY_NAME, OwnerKey
from harness_control_plane.owner.runner import owner_proof
from kit.tests.escalation_runs import MEMORY_FOLDER, laid_out_project, run_project_script
from kit.tests.helm_kit_runs import git_lines

HARNESS = "harness.py"
PROOF_NAME = "HARNESS_OWNER_PROOF"
OWNER_KEY_TEXT = "invented-owner-key-" + "k" * 32
TOKENS = ["answer", "Q-billing-0099", "--mode=approve", "--rec-tag=rec:0a1b2c3d"]
WRITE_WORDS = [*TOKENS, "--json"]
PREVIEW_WORDS = [*TOKENS, "--json", "--dry-run"]


def proof_for(words: list[str]) -> str:
    cli_key = OwnerKey.from_text(OWNER_KEY_TEXT).derive(CLI_PROOF_LABEL)
    return owner_proof(cli_key, words, time.time())


def run_owner(project: Path, environ: dict[str, str], words: list[str], proof: str) -> dict[str, object]:
    ran = run_project_script(project, {**environ, KEY_NAME: OWNER_KEY_TEXT, PROOF_NAME: proof}, HARNESS, ["owner", *words])
    return json.loads(ran.stdout.strip().splitlines()[-1])


def test_owner_proof__when_it_was_made_for_a_preview__then_a_write_with_it_is_refused(tmp_path, git_environ):
    project = laid_out_project(tmp_path, git_environ)
    memory = project / MEMORY_FOLDER
    head_before = git_lines(memory, git_environ, "rev-parse", "HEAD")

    answer = run_owner(project, git_environ, WRITE_WORDS, proof_for(PREVIEW_WORDS))

    assert answer["status"] == "refused"
    assert "does not match" in str(answer["reason"])
    assert git_lines(memory, git_environ, "rev-parse", "HEAD") == head_before


def test_owner_proof__when_it_was_made_for_a_preview__then_that_preview_passes_the_proof_check(tmp_path, git_environ):
    project = laid_out_project(tmp_path, git_environ)

    answer = run_owner(project, git_environ, PREVIEW_WORDS, proof_for(PREVIEW_WORDS))

    # The proof is checked before any record is read, so a refusal about the question means the proof was accepted.
    assert answer["status"] == "refused"
    assert "unknown question Q-billing-0099" in str(answer["reason"])
