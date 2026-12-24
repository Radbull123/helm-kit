"""A question reworded through the real CLI: every screen that names it reads the new title."""

from __future__ import annotations

from control_plane.tests.control_plane_runs import MEMORY_FOLDER, api_client, control_plane_project, memory_locations
from control_plane.tests.owner_memory import OWNER_QUESTION, OWNER_QUESTION_ASKED, OWNER_QUESTION_TITLE, QUESTION_TEXT, owner_question
from kit.tests.roadmap_runs import feature, roadmap, roadmap_text, run_harness

NEW_TITLE = "Sending invoices by email or by post"
FEATURE = "BIL-9101"  # in progress, so Waiting for you lists the question
REWORD_MEMORY_FILES = {
    "STANDARD.md": "# STANDARD\n",
    "modules/billing/dossier.md": "# billing\n",
    "modules/billing/roadmap.json": roadmap_text(roadmap([feature(FEATURE, status="in_progress")])),
    f"inbox/helm/{OWNER_QUESTION}.md": owner_question(OWNER_QUESTION, OWNER_QUESTION_TITLE, OWNER_QUESTION_ASKED, QUESTION_TEXT, {
        "from": "billing", "to": "architecture", "scope": "module", "category": "process", "kind": "decision", "priority": "P2",
        "blocking": "false", "feature": FEATURE, "recorded_by": "billing-lead", "provenance": "observed"}),
}


def test_reword__when_the_cli_gives_a_question_a_new_title__then_its_page_its_waiting_row_and_its_list_row_read_it(tmp_path, git_environ):
    project = control_plane_project(tmp_path, git_environ, memory_files=REWORD_MEMORY_FILES)
    client = api_client(memory_locations(project, project / MEMORY_FOLDER))

    def titles() -> list[str]:
        waiting = [entry["record"] for entry in client.get("/api/waiting").json()["items"]]
        rows = [*waiting, *client.get("/api/questions").json()["items"]]
        return [client.get(f"/api/questions/{OWNER_QUESTION}").json()["title"], *(row["title"] for row in rows if row["id"] == OWNER_QUESTION)]

    before = titles()
    reworded = run_harness(project, git_environ, ["ask", "billing", OWNER_QUESTION, f"--question={OWNER_QUESTION_ASKED} Or by post?", "--reword",
                                                  f"--title={NEW_TITLE}", "--why=the post was left out"])

    assert (before, reworded.exit_code, titles()) == ([OWNER_QUESTION_TITLE] * 3, 0, [NEW_TITLE] * 3), reworded
