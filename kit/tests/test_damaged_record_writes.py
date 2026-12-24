"""A record a person wrote by hand may lack a field or hold it in another form. A command that needs less than that field still writes."""

from __future__ import annotations

import pytest

from kit.tests.conversation_runs import DECISION_TEXT, QUESTION_TEXT, head_sha, memory_of
from kit.tests.helm_kit_runs import git_lines
from kit.tests.roadmap_runs import MODULE, OTHER_MODULE, OWNER, harness_project, memory_files, ran

QUESTION, DECISION = f"Q-{MODULE}-0001", "D-CTO-0001"
WAITING, CLAIMED = f"inbox/helm/{QUESTION}.md", f"inbox/helm/processing/{QUESTION}.md"
WITHOUT_FROM = QUESTION_TEXT.replace("from: billing\n", "")
NUMBER_AS_SOURCE = QUESTION_TEXT.replace("status: open\n", "source: 12\nstatus: open\n")
MODULES_AS_A_WORD = (  # the module's name holds no letter twice: today a correction goes to one outbox per letter, and refuses the second of a kind
    DECISION_TEXT.replace("D-T-0001", DECISION).replace("modules: [billing]", f"modules: {OTHER_MODULE}").replace(f"decided_by: {OWNER}", "decided_by: billing-lead")
    .replace("status: active", "status: pending-review")
)
PARTIAL = ["answer", QUESTION, "--answer", "Wait for the ledger.", "--answered-by", OWNER, "--partial"]
VERDICT = ["verdict", DECISION, "--source", "a test"]


# Red when the place a case names hands the commit a value the file holds as it is, which the commit's model refuses with a traceback.
@pytest.mark.parametrize(("path", "record", "call"), [
    pytest.param(WAITING, WITHOUT_FROM, ["claim", QUESTION], id="claim, a question with no from"),
    pytest.param(CLAIMED, WITHOUT_FROM, ["claim", QUESTION, "--release"], id="claim --release, a question with no from"),
    pytest.param(CLAIMED, WITHOUT_FROM, PARTIAL, id="answer, a question with no from"),
    pytest.param(CLAIMED, NUMBER_AS_SOURCE, PARTIAL, id="answer, a number as the question's source"),
    pytest.param(f"decisions/{DECISION}.md", MODULES_AS_A_WORD, [*VERDICT, "ok"], id="verdict ok, a word as the decision's modules"),
    pytest.param(f"decisions/{DECISION}.md", MODULES_AS_A_WORD, [*VERDICT, "clarify: Count from April.", "--bottom-line", "April."], id="verdict clarify, a word as the decision's modules"),
])
def test_write__when_a_field_of_the_record_is_damaged__then_it_lands_whole_in_one_commit(tmp_path, git_environ, path, record, call):
    files = memory_files({".gitignore": ".lock\n", path: record})
    if path != WAITING:
        files.pop(WAITING, None)  # memory_files holds a question of this id there
    project = harness_project(tmp_path, git_environ, files)
    ran(project, git_environ, "digest", "build")
    before = head_sha(project, git_environ)

    printed = ran(project, git_environ, *call)

    assert printed.startswith(call[1]), printed
    assert len(git_lines(memory_of(project), git_environ, "rev-list", f"{before}..HEAD")) == 1
    assert git_lines(memory_of(project), git_environ, "status", "--porcelain") == []
