"""`harness doctor` over a memory other sessions work in: a record that moves or goes away while it runs changes nothing it counts.

Each move is made by the real command at a moment of the real doctor; `doctor_moment.py` says how the moment is found.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from helm_kit.runner import ToolRunner
from kit.tests.conversation_runs import (
    ACTION_ID,
    DECISION_TEXT,
    EVIDENCE_ID,
    KILLED_LINE,
    LOCK_FILE,
    NEWEST_FILE,
    QUESTION_ID,
    QUESTION_TEXT,
    conversation_text,
    memory_of,
)
from kit.tests.roadmap_runs import MODULE, feature, harness_project, roadmap, roadmap_text, run_harness

DOCTOR_MOMENT = Path(__file__).with_name("doctor_moment.py")
INBOX_FILE = f"inbox/helm/{QUESTION_ID}.md"
PROCESSING_FOLDER = "inbox/helm/processing"
PROCESSING_FILE = f"{PROCESSING_FOLDER}/{QUESTION_ID}.md"
EVIDENCE_FILE = f"modules/{MODULE}/evidence/{EVIDENCE_ID}.md"
# A tag no CLI writes is one problem of the question's own, so a question read twice counts twice.
QUESTION = QUESTION_TEXT.replace("status: open\n", "status: open\ntags: [Count]\n")
# Its line names a file HEAD does not hold: a warning, and a problem once the line is judged by a path HEAD does not know.
QUESTION_WITH_HISTORY = f"{QUESTION}\n## Conversations\n{KILLED_LINE}"
MEMORY = {
    ".gitignore": ".lock\n",
    f"modules/{MODULE}/roadmap.json": roadmap_text(roadmap([feature("BIL-001")])),
    f"modules/{MODULE}/actions/{ACTION_ID}.md": f"---\nid: {ACTION_ID}\nkind: correction\ntarget: {QUESTION_ID}\n---\n",
    NEWEST_FILE: conversation_text(QUESTION_ID),
    f"{PROCESSING_FOLDER}/.gitkeep": "",
}
EVIDENCE = f"""---
id: {EVIDENCE_ID}
recorded_at: 2026-12-10T09:00:00Z
recorded_by: claude-code
provenance: observed
criterion: AC-BIL-1
feature: BIL-001
checker: claude-code
artifact_rev: 0a1b2c3
result: pass
ref: pytest
checked_at: 2026-12-10T09:00:00Z
---
"""
IN_THE_INBOX = {INBOX_FILE: QUESTION_WITH_HISTORY}
CLAIMED = {PROCESSING_FILE: QUESTION_WITH_HISTORY}
CLAIMED_NOT_COMMITTED = {PROCESSING_FILE: QUESTION, ".gitignore": f".lock\n{PROCESSING_FOLDER}/\n"}
EVIDENCE_NOT_COMMITTED = {**IN_THE_INBOX, EVIDENCE_FILE: EVIDENCE, ".gitignore": f".lock\n{EVIDENCE_FILE}\n"}
# An answer by precedent makes doctor look its question up again.
ANSWERED_BY_PRECEDENT = {
    **IN_THE_INBOX,
    "decisions/D-T-0001.md": DECISION_TEXT,
    f"outbox/{MODULE}/{QUESTION_ID}.answered.md": f'---\nquestion: {QUESTION_ID}\ndecision: D-T-0001\nanswered_by: "inferred: owner-precedent (D-T-0001)"\n---\n',
}
CLAIM = ["claim", QUESTION_ID]
RELEASE = ["claim", QUESTION_ID, "--release"]
CLAIMED_ARE_LISTED = ["os.scandir", PROCESSING_FOLDER]  # the inbox has been listed just before
CONVERSATIONS_ARE_LISTED = ["os.listdir", "helm-memory/conversations"]  # long after the questions were read


def findings(printed: str) -> list[str]:
    """The problems and warnings doctor printed, without the folder a claim moves a question to."""
    return sorted(line.replace(PROCESSING_FOLDER, "inbox/helm") for line in printed.splitlines() if line.startswith(("PROBLEM ", "WARNING ")))


@pytest.mark.parametrize(("files", "moments", "harness_arguments", "left"), [
    pytest.param(IN_THE_INBOX, [CLAIMED_ARE_LISTED], CLAIM, INBOX_FILE, id="claimed between the listings of two folders"),
    pytest.param(CLAIMED, [CLAIMED_ARE_LISTED], RELEASE, PROCESSING_FILE, id="released between the listings of two folders"),
    pytest.param(ANSWERED_BY_PRECEDENT, [["open", INBOX_FILE], ["open", INBOX_FILE]], CLAIM, INBOX_FILE, id="claimed while its answer is checked"),
    pytest.param(CLAIMED_NOT_COMMITTED, [["subprocess.Popen", "--format=%ct"]], RELEASE, PROCESSING_FILE, id="released before its claim is dated"),
    pytest.param(IN_THE_INBOX, [CONVERSATIONS_ARE_LISTED], CLAIM, INBOX_FILE, id="claimed before its history is checked"),
    pytest.param(CLAIMED, [CONVERSATIONS_ARE_LISTED, CLAIMED_ARE_LISTED], RELEASE, PROCESSING_FILE, id="released while the record names are listed"),
    pytest.param(EVIDENCE_NOT_COMMITTED, [["open", EVIDENCE_FILE]], None, EVIDENCE_FILE, id="gone between its listing and its read"),
])
def test_doctor__when_a_record_moves_or_goes_away_while_it_runs__then_it_ends_with_the_same_findings(
    tmp_path, git_environ, files, moments, harness_arguments, left
):
    project = harness_project(tmp_path, git_environ, {**MEMORY, **files})
    harness_file, left_file = str(project / "harness/bin/harness.py"), memory_of(project) / left
    command = [sys.executable, harness_file, *harness_arguments] if harness_arguments else ["rm", str(left_file)]
    before = run_harness(project, git_environ, ["doctor"])

    during = ToolRunner(git_environ).run(
        [sys.executable, str(DOCTOR_MOMENT), harness_file, str(memory_of(project) / LOCK_FILE), json.dumps(moments), *command], cwd=project
    )

    assert not left_file.exists(), during
    assert findings(during.stdout) == findings(before.stdout), during.stderr
    assert during.stdout.splitlines()[-1] == before.stdout.splitlines()[-1]
