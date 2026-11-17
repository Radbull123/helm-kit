"""helm-kit release: put the next release tag on the commit this clone stands at.

A release is the tag. It copies no file and writes no commit, and a project installs by cloning the tag, so the
commit the tag names is the whole of what the project receives.

A release is cut only from a commit that contains the newest release, and only under a name that sorts after it.
Install takes the newest release by name and upgrade refuses to go back, so a newer name on older code, or an older
name on newer code, would send every new install backwards and stop every upgrade.

The checks run in this order, all before anything is written: a shallow clone, an unclean tree, a commit already
released (exit 0, nothing tagged), a commit that does not contain the newest release, a name that would not sort after
the newest release, and git with no identity to write the tag with.

Nothing here checks the release: the command runs no tests, and it says so on every run rather than looking checked.
"""

from __future__ import annotations

import shlex
from collections.abc import Callable, Sequence
from datetime import date

from helm_kit.kit_repo import KitRepo, release_order
from helm_kit.outcome import Result, StepFailed, completed, failed, refused_because

# The suite exists, but this command does not run it, and the one thing that must not happen is a release that looks
# validated by the command that made it. This line is what a reader sees instead.
NOTHING_VALIDATES_THIS_RELEASE = "the release command runs no tests, so nothing in this command checked the release"

# The rule lives in the command rather than in a workflow, so it guards a release by hand and a re-run of an old CI run
# alike, and needs no remote to ask.
NOT_AFTER_THE_NEWEST_RELEASE = (
    "commit {commit} does not contain the newest release {newest}, so a tag on it would give older code a newer "
    "name; check out a commit that contains {newest}, or merge {newest} into this branch, then release again"
)

# A shallow clone hides older tags and the history between them: numbering restarts at .1 and the rule above is
# skipped, so the command refuses one before looking at anything else. The path in the fix line is quoted so that it
# still runs when pasted from a folder whose name holds a space.
SHALLOW_CLONE = (
    "the kit repo {root} is a shallow clone, so release cannot see every release or the history between them; fetch "
    "all of it with: git -C {quoted_root} fetch --unshallow --tags, then release again"
)
# The name comes from this machine's date, so a release cut on a clock ahead of it would otherwise outrank newer code.
NAME_SORTS_BEFORE_THE_NEWEST_RELEASE = (
    "the next tag {name} would sort before the newest release {newest}, so install would keep taking older code; "
    "check this machine's clock, or release again on or after the day {newest} names"
)


def next_tag_name(today: date, tag_names: Sequence[str]) -> str:
    """`vYYYY.MM.DD.N`, where N is one above the highest number among today's tags, compared as numbers."""
    day_prefix = f"v{today:%Y.%m.%d}."
    numbers_today = [
        int(name.removeprefix(day_prefix))
        for name in tag_names
        if name.startswith(day_prefix) and name.removeprefix(day_prefix).isdigit()
    ]
    return f"{day_prefix}{max(numbers_today, default=0) + 1}"


class ReleaseTagger:
    def __init__(self, kit: KitRepo, today: Callable[[], date] = date.today) -> None:
        self.kit = kit
        self.today = today

    def release(self) -> Result:
        if self.kit.is_shallow():
            quoted_root = shlex.quote(str(self.kit.root))
            return refused_because(SHALLOW_CLONE.format(root=self.kit.root, quoted_root=quoted_root))
        changes = self.kit.uncommitted_changes()
        if changes:
            return refused_because(
                f"the kit tree {self.kit.root} has uncommitted changes; commit or discard them first:\n{changes}"
            )
        commit = self.kit.head_commit()
        tags = self.kit.release_tags_at(commit)
        if tags:
            return completed(f"commit {commit} is already released as {tags[0]}; nothing was tagged")
        newest = self.kit.newest_tag()
        # HEAD carries no release tag here, so the newest release cannot be this very commit, and is_older's False for
        # equal commits cannot hide a refusal.
        if newest is not None and not self.kit.is_older(newest.commit, than=commit):
            return refused_because(NOT_AFTER_THE_NEWEST_RELEASE.format(commit=commit, newest=newest.name))
        name = next_tag_name(self.today(), self.kit.tag_names())
        if newest is not None and release_order(name) <= release_order(newest.name):
            return refused_because(NAME_SORTS_BEFORE_THE_NEWEST_RELEASE.format(name=name, newest=newest.name))
        problem = self.kit.identity_problem()
        if problem is not None:
            return refused_because(
                f"git has no identity to write the release tag with in {self.kit.root} ({problem}); set one with: "
                'git config --global user.name "<name>" and git config --global user.email "<email>"'
            )
        try:
            self.kit.add_release_tag(name, commit)
        except StepFailed as error:
            return failed(
                f"the tag {name} could not be written on commit {commit}: {error}",
                "nothing was released; fix that, then run helm-kit release again",
            )
        return completed(f"released {name}", f"commit {commit}", NOTHING_VALIDATES_THIS_RELEASE)
