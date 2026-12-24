"""`harness learn` writes a claim into a topic file and lists it in the domain INDEX, the page a reader finds a claim by."""

from __future__ import annotations

from kit.tests.conversation_runs import head_sha, memory_of, memory_tree
from kit.tests.helm_kit_runs import git_lines
from kit.tests.roadmap_runs import MODULE, harness_project, memory_files, run_harness

DOMAIN = f"modules/{MODULE}/domain"
SECOND_CLAIM = '- <a id="K-002"></a>**K-002** A year starts in January. (source: a chat; 2026-12-01)\n'
FILES = memory_files({
    ".gitignore": ".lock\n",
    f"{DOMAIN}/INDEX.md": "# billing\n\nWhat is known (K-001 to K-002).\n\n## Files\n\n| File | Holds | Open it when | Updated |\n|---|---|---|---|\n"
                          "| [count.md](count.md) | The count (K-001, K-002) | a total is wrong | 2026-12-01 |\n",
    f"{DOMAIN}/count.md": f'# Count\n\n- <a id="K-001"></a>**K-001** Numbers restart. (source: a chat; 2026-12-01)\n{SECOND_CLAIM}\nSources: a chat.\n',
    f"{DOMAIN}/tax.md": "# Tax\n",
})


# Red when the claim's line, its topic's row or the INDEX's range is left out of the commit.
def test_learn__when_the_topic_has_a_row__then_one_commit_holds_the_claim_and_its_place_in_the_index(tmp_path, git_environ):
    project = harness_project(tmp_path, git_environ, FILES)
    before = head_sha(project, git_environ)

    learned = run_harness(project, git_environ, ["learn", MODULE, "--topic", "count.md", "--claim", "A refund keeps\nits number.", "--source", "a test"])

    assert (learned.exit_code, learned.stdout, learned.stderr) == (0, "K-003\n", ""), learned
    [commit] = git_lines(memory_of(project), git_environ, "rev-list", f"{before}..HEAD")
    topic, index = ("\n".join(git_lines(memory_of(project), git_environ, "show", f"{commit}:{DOMAIN}/{name}")) for name in ("count.md", "INDEX.md"))
    assert f'{SECOND_CLAIM}- <a id="K-003"></a>**K-003** A refund keeps its number. (source: a test; ' in topic, topic
    assert "What is known (K-001 to K-003)." in index and "| The count (K-001–K-003) |" in index, index


def test_learn__when_the_topic_has_no_row_in_the_index__then_it_is_refused_by_name_and_nothing_is_written(tmp_path, git_environ):
    project = harness_project(tmp_path, git_environ, FILES)
    before = head_sha(project, git_environ), memory_tree(project)

    refused = run_harness(project, git_environ, ["learn", MODULE, "--topic", "tax.md", "--claim", "Tax is added last.", "--source", "a test"])

    assert refused.exit_code == 1 and f"{DOMAIN}/INDEX.md has no row for tax.md" in refused.stderr, refused
    assert (head_sha(project, git_environ), memory_tree(project)) == before
