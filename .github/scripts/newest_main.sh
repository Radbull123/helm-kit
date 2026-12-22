# Sourced by the Release step of release.yml, not run: its `exit 0` for a commit that is no longer main's newest must end
# the step, so the release command after it never starts. The step runs under bash -e without pipefail.

# ls-remote matches every ref whose name ENDS in refs/heads/main (a branch a/refs/heads/main sorts first),
# so only the line naming exactly refs/heads/main counts. No pipe around ls-remote itself: an unreadable
# remote fails here and does not look like "not newest".
refs="$(git ls-remote origin refs/heads/main)"
newest="$(printf '%s\n' "$refs" | awk '$2 == "refs/heads/main" { print $1 }')"
# No such line fails red; a green skip would hide a remote that has lost main.
if [ -z "$newest" ]; then
  echo "::error::origin has no branch refs/heads/main, so this run cannot tell whether its commit is main's newest; nothing was tagged"
  exit 1
fi
if [ "$newest" != "$GITHUB_SHA" ]; then
  echo "::notice::commit $GITHUB_SHA is no longer main's newest commit ($newest is), so this run tags nothing; the run for $newest decides its release"
  exit 0
fi
