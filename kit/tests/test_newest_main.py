"""The release workflow's check that a run's commit is still main's newest, run with real git against a real remote.

The Release step sources `.github/scripts/newest_main.sh` under `bash -e` and, when the script does not end the step,
goes on to `./helm-kit release`. A script that always skipped would stop every release and leave the run green, so the
check is pinned here instead of being read off the workflow.
"""

from collections.abc import Callable
from pathlib import Path

import pytest

from helm_kit.runner import ToolRunner
from kit.tests.helm_kit_runs import REPOSITORY_ROOT, git_lines

NEWEST_MAIN_SCRIPT = REPOSITORY_ROOT / ".github" / "scripts" / "newest_main.sh"
# Stands for the rest of the Release step: printed only when sourcing the script did not end the step.
RELEASE_MAY_GO_ON = "RELEASE-STEP-GOES-ON"
SOURCE_AS_THE_RELEASE_STEP_DOES = f'. "$1"; echo {RELEASE_MAY_GO_ON}'
ERROR_EXIT = 1
NOTICE = "::notice::"
ERROR = "::error::"

OLDER = "older"
NEWER = "newer"


class Remote:
    """A bare remote whose main is on NEWER, with decoy refs on OLDER that `git ls-remote origin refs/heads/main` also
    matches, the first of them sorting before the real branch."""

    def __init__(self, folder: Path, environ: dict[str, str]) -> None:
        self.environ = environ
        self.bare = folder / "remote.git"
        self.clone = folder / "clone"
        seed = folder / "seed"
        git_lines(folder, environ, "init", "--quiet", "--bare", str(self.bare))
        git_lines(folder, environ, "init", "--quiet", str(seed))
        git_lines(seed, environ, "commit", "--quiet", "--allow-empty", "-m", OLDER)
        self.commits = {OLDER: git_lines(seed, environ, "rev-parse", "HEAD")[0]}
        git_lines(seed, environ, "commit", "--quiet", "--allow-empty", "-m", NEWER)
        self.commits[NEWER] = git_lines(seed, environ, "rev-parse", "HEAD")[0]
        git_lines(
            seed,
            environ,
            "push",
            "--quiet",
            str(self.bare),
            f"{self.commits[NEWER]}:refs/heads/main",
            f"{self.commits[OLDER]}:refs/heads/a/refs/heads/main",
            f"{self.commits[OLDER]}:refs/heads/refs/heads/main",
            f"{self.commits[OLDER]}:refs/tags/refs/heads/main",
        )
        git_lines(folder, environ, "clone", "--quiet", str(self.bare), str(self.clone))

    def lose_main(self) -> None:
        git_lines(self.bare, self.environ, "update-ref", "-d", "refs/heads/main")

    def become_unreachable(self) -> None:
        git_lines(self.clone, self.environ, "remote", "set-url", "origin", str(self.bare.parent / "missing.git"))


def keep_remote(remote: Remote) -> None:
    pass


@pytest.mark.parametrize(
    "run_commit, prepare, expected_exit, may_go_on, log_fragments",
    [
        pytest.param(NEWER, keep_remote, 0, True, [], id="equal"),
        pytest.param(OLDER, keep_remote, 0, False, [NOTICE, "tags nothing", "{newest}"], id="superseded"),
        pytest.param(NEWER, Remote.lose_main, ERROR_EXIT, False, [ERROR, "refs/heads/main"], id="no exact main"),
        pytest.param(NEWER, Remote.become_unreachable, None, False, ["missing.git"], id="unreachable remote"),
    ],
)
def test_newest_main__when_a_run_checks_its_commit__then_the_release_goes_on_only_when_it_is_main_s_newest(
    tmp_path,
    git_environ,
    run_commit: str,
    prepare: Callable[[Remote], None],
    expected_exit: int | None,
    may_go_on: bool,
    log_fragments: list[str],
):
    remote = Remote(tmp_path, git_environ)
    prepare(remote)

    outcome = ToolRunner(git_environ).run(
        ["bash", "-e", "-c", SOURCE_AS_THE_RELEASE_STEP_DOES, "step", str(NEWEST_MAIN_SCRIPT)],
        cwd=remote.clone,
        extra_environ={"GITHUB_SHA": remote.commits[run_commit]},
    )

    log = outcome.stdout + outcome.stderr
    if expected_exit is None:
        assert outcome.exit_code != 0
    else:
        assert outcome.exit_code == expected_exit
    assert (RELEASE_MAY_GO_ON in outcome.stdout) is may_go_on
    for fragment in log_fragments:
        assert fragment.format(newest=remote.commits[NEWER]) in log
    # A line the row does not name is absent: an unreachable remote is not told as "not newest" or as "no main".
    for annotation in (NOTICE, ERROR):
        assert (annotation in log) is (annotation in log_fragments)
