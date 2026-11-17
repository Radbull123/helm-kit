from datetime import date
from pathlib import Path

import pytest

from helm_kit.release import next_tag_name
from kit.tests.helm_kit_runs import git_lines, run_helm_kit

NO_IDENTITY_CONFIG = "[user]\n\tuseConfigOnly = true\n"
FAILING_SIGNER_CONFIG = "[tag]\n\tgpgSign = true\n[gpg]\n\tprogram = false\n"


def on_a_branch(repo: Path, environ: dict[str, str]) -> None:
    pass


def detached_head(repo: Path, environ: dict[str, str]) -> None:
    """Behind the branch tip, so tagging the branch instead of HEAD goes red."""
    git_lines(repo, environ, "commit", "--quiet", "--allow-empty", "-m", "second")
    git_lines(repo, environ, "checkout", "--quiet", "--detach", "HEAD~1")


def ignored_and_excluded_files(repo: Path, environ: dict[str, str]) -> None:
    (repo / ".gitignore").write_text(".venv/\n")
    git_lines(repo, environ, "add", ".gitignore")
    git_lines(repo, environ, "commit", "--quiet", "-m", "ignore the environment")
    (repo / ".venv" / "bin").mkdir(parents=True)
    (repo / ".venv" / "bin" / "python").write_text("")
    exclude = repo / ".git" / "info" / "exclude"
    exclude.parent.mkdir(exist_ok=True)
    exclude.write_text((exclude.read_text() if exclude.exists() else "") + "harness/\n")
    (repo / "harness").mkdir()
    (repo / "harness" / "README.md").write_text("an installed release\n")


@pytest.mark.parametrize("prepare", [on_a_branch, detached_head, ignored_and_excluded_files])
def test_release__when_tree_is_clean_and_head_untagged__then_tags_head_with_todays_next_name(
    prepare, git_environ, committed_repo
):
    prepare(committed_repo, git_environ)
    head_before = git_lines(committed_repo, git_environ, "rev-parse", "HEAD")
    day_before = date.today()
    outcome = run_helm_kit(["release"], git_environ, committed_repo)
    day_after = date.today()
    tags = git_lines(committed_repo, git_environ, "tag", "--list", "v*")
    assert outcome.exit_code == 0
    # The command reads its own clock; a run that crosses midnight may name either day.
    assert tags in ([f"v{day_before:%Y.%m.%d}.1"], [f"v{day_after:%Y.%m.%d}.1"])
    assert tags[0] in outcome.text
    assert git_lines(committed_repo, git_environ, "rev-parse", f"{tags[0]}^{{commit}}") == head_before
    assert git_lines(committed_repo, git_environ, "rev-parse", "HEAD") == head_before
    assert git_lines(committed_repo, git_environ, "cat-file", "-t", tags[0]) == ["tag"]
    assert git_lines(committed_repo, git_environ, "status", "--porcelain") == []


def test_release__when_tree_has_an_untracked_file__then_refused_and_no_tag_written(git_environ, committed_repo):
    (committed_repo / "notes.txt").write_text("not committed\n")
    outcome = run_helm_kit(["release"], git_environ, committed_repo)
    assert outcome.exit_code == 2
    assert "notes.txt" in outcome.text
    assert git_lines(committed_repo, git_environ, "tag", "--list", "v*") == []


def test_release__when_head_already_carries_a_release_tag__then_does_nothing_and_names_it(git_environ, committed_repo):
    first = run_helm_kit(["release"], git_environ, committed_repo)
    tags_after_first = git_lines(committed_repo, git_environ, "tag", "--list", "v*")
    second = run_helm_kit(["release"], git_environ, committed_repo)
    assert first.exit_code == 0 and second.exit_code == 0
    assert tags_after_first[0] in second.text
    assert git_lines(committed_repo, git_environ, "tag", "--list", "v*") == tags_after_first


EARLIER_RELEASE = "v2026.01.01.1"


def tag_earlier_release(repo: Path, environ: dict[str, str]) -> None:
    git_lines(repo, environ, "tag", "-a", EARLIER_RELEASE, "-m", "an earlier release", "HEAD")


def head_older_than_the_newest_release(repo: Path, environ: dict[str, str]) -> None:
    git_lines(repo, environ, "commit", "--quiet", "--allow-empty", "-m", "released later")
    tag_earlier_release(repo, environ)
    git_lines(repo, environ, "checkout", "--quiet", "--detach", "HEAD~1")


def head_on_a_line_without_the_newest_release(repo: Path, environ: dict[str, str]) -> None:
    git_lines(repo, environ, "commit", "--quiet", "--allow-empty", "-m", "released")
    tag_earlier_release(repo, environ)
    git_lines(repo, environ, "checkout", "--quiet", "-b", "side", "HEAD~1")
    git_lines(repo, environ, "commit", "--quiet", "--allow-empty", "-m", "never saw the release")


def head_containing_the_newest_release(repo: Path, environ: dict[str, str]) -> None:
    tag_earlier_release(repo, environ)
    git_lines(repo, environ, "commit", "--quiet", "--allow-empty", "-m", "after the release")


def no_release_yet(repo: Path, environ: dict[str, str]) -> None:
    pass


@pytest.mark.parametrize(
    ("prepare", "exit_code", "tags_written", "names_the_newest_release"),
    [
        (head_older_than_the_newest_release, 2, 0, True),
        (head_on_a_line_without_the_newest_release, 2, 0, True),
        (head_containing_the_newest_release, 0, 1, False),
        (no_release_yet, 0, 1, False),
    ],
    ids=["head older", "head on another line", "head contains it", "no release yet"],
)
def test_release__when_head_is_untagged__then_tags_it_only_if_it_contains_the_newest_release(
    prepare, exit_code, tags_written, names_the_newest_release, git_environ, committed_repo
):
    prepare(committed_repo, git_environ)
    tags_before = git_lines(committed_repo, git_environ, "tag", "--list", "v*")
    outcome = run_helm_kit(["release"], git_environ, committed_repo)
    tags_after = git_lines(committed_repo, git_environ, "tag", "--list", "v*")
    assert outcome.exit_code == exit_code
    assert len(tags_after) == len(tags_before) + tags_written
    assert set(tags_before) <= set(tags_after)
    assert len(git_lines(committed_repo, git_environ, "tag", "--points-at", "HEAD", "--list", "v*")) == tags_written
    assert (EARLIER_RELEASE in outcome.text) is names_the_newest_release
    assert ("merge v2026.01.01.1 into this branch" in outcome.text) is names_the_newest_release


def test_release__when_the_clone_is_shallow__then_refused_naming_the_fetch_and_no_tag_written(
    tmp_path, git_environ, committed_repo
):
    head_containing_the_newest_release(committed_repo, git_environ)
    shallow = tmp_path / "shallow"
    # A plain path would make git ignore --depth; only a file:// URL gives a shallow clone of a local repository.
    git_lines(committed_repo, git_environ, "clone", "--quiet", "--depth", "1", f"file://{committed_repo}", str(shallow))
    tags_before = git_lines(shallow, git_environ, "tag", "--list", "v*")
    outcome = run_helm_kit(["release"], git_environ, shallow)
    assert outcome.exit_code == 2
    assert "is a shallow clone" in outcome.text
    assert "fetch --unshallow --tags, then release again" in outcome.text
    assert git_lines(shallow, git_environ, "tag", "--list", "v*") == tags_before
    assert git_lines(shallow, git_environ, "tag", "--points-at", "HEAD", "--list", "v*") == []


FUTURE_RELEASE = "v2999.12.31.1"


def test_release__when_the_newest_release_is_dated_after_today__then_refused_and_no_tag_written(
    git_environ, committed_repo
):
    git_lines(committed_repo, git_environ, "tag", "-a", FUTURE_RELEASE, "-m", "a release from a clock ahead", "HEAD")
    git_lines(committed_repo, git_environ, "commit", "--quiet", "--allow-empty", "-m", "after the release")
    outcome = run_helm_kit(["release"], git_environ, committed_repo)
    assert outcome.exit_code == 2
    assert "would sort before the newest release v2999.12.31.1" in outcome.text
    assert "check this machine's clock" in outcome.text
    assert git_lines(committed_repo, git_environ, "tag", "--list", "v*") == [FUTURE_RELEASE]


@pytest.mark.parametrize(
    ("branch_from", "tags_at_head", "fragment"),
    [
        ("HEAD", ["{today}.11"], "released {today}.11"),
        ("{today}.9", [], "does not contain the newest release {today}.10"),
    ],
    ids=["after the tenth", "beside the tenth"],
)
def test_release__when_todays_ninth_and_tenth_releases_exist__then_the_tenth_is_the_newest(
    branch_from, tags_at_head, fragment, git_environ, committed_repo
):
    # A run that straddles midnight may name the next day, as any test here that reads the clock may.
    today = f"v{date.today():%Y.%m.%d}"
    git_lines(committed_repo, git_environ, "tag", "-a", f"{today}.9", "-m", "the ninth release today", "HEAD")
    git_lines(committed_repo, git_environ, "commit", "--quiet", "--allow-empty", "-m", "the tenth")
    git_lines(committed_repo, git_environ, "tag", "-a", f"{today}.10", "-m", "the tenth release today", "HEAD")
    git_lines(committed_repo, git_environ, "checkout", "--quiet", "-b", "next", branch_from.format(today=today))
    git_lines(committed_repo, git_environ, "commit", "--quiet", "--allow-empty", "-m", "after a release")
    outcome = run_helm_kit(["release"], git_environ, committed_repo)
    head_tags = git_lines(committed_repo, git_environ, "tag", "--points-at", "HEAD", "--list", "v*")
    assert head_tags == [tag.format(today=today) for tag in tags_at_head]
    assert fragment.format(today=today) in outcome.text


def test_release__when_git_has_no_identity__then_refused_and_no_tag_written(tmp_path, git_environ, committed_repo):
    no_identity = tmp_path / "home" / "no-identity.gitconfig"
    no_identity.write_text(NO_IDENTITY_CONFIG)
    environ_without_identity = {**git_environ, "GIT_CONFIG_GLOBAL": str(no_identity)}
    outcome = run_helm_kit(["release"], environ_without_identity, committed_repo)
    assert outcome.exit_code == 2
    assert "user.email" in outcome.text
    assert git_lines(committed_repo, git_environ, "tag", "--list", "v*") == []


def test_release__when_signing_the_tag_fails__then_fails_and_no_tag_exists(tmp_path, git_environ, committed_repo):
    failing_signer = tmp_path / "home" / "failing-signer.gitconfig"
    failing_signer.write_text(Path(git_environ["GIT_CONFIG_GLOBAL"]).read_text() + FAILING_SIGNER_CONFIG)
    environ_with_failing_signer = {**git_environ, "GIT_CONFIG_GLOBAL": str(failing_signer)}
    outcome = run_helm_kit(["release"], environ_with_failing_signer, committed_repo)
    assert outcome.exit_code == 1
    assert "nothing was released" in outcome.text
    assert git_lines(committed_repo, git_environ, "tag", "--list", "v*") == []


@pytest.mark.parametrize(
    ("tag_names", "expected"),
    [([], "v2026.11.16.1"), (["v2026.11.16.9", "v2026.11.16.10"], "v2026.11.16.11"), (["v2026.11.15.4"], "v2026.11.16.1")],
    ids=["none today", "ten after nine", "only yesterday"],
)
def test_next_tag_name__when_tags_exist__then_numbers_one_above_todays_highest(tag_names, expected):
    assert next_tag_name(date(2026, 11, 16), tag_names) == expected
