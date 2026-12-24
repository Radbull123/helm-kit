# Releasing and developing helm-kit

For maintainers: how a release is cut, what it prints when it refuses or fails, and how to develop helm-kit itself. Exit codes, and what a cancelled command leaves, are in [Before you start](install.md#before-you-start).

## Release

`./helm-kit release` in a clean clone of this repository puts the next annotated tag `vYYYY.MM.DD.N` on the commit the clone stands at. A project installs by cloning that tag, so the commit is all it receives. A release copies no file, writes no commit and runs no test.

```sh
cd ~/helm-kit
./helm-kit release
```

When it is done it prints:

```text
released v2026.11.11.2
commit <40-character commit hash>
the release command runs no tests, so nothing in this command checked the release
```

The last line is there on purpose: the command runs no tests, so nothing in it validates the release, and it does not look as if something did.

On a commit that already carries a release tag it does nothing and exits 0:

```text
commit <40-character commit hash> is already released as v2026.11.11.2; nothing was tagged
```

Releases are cut by merging to `main`. `.github/workflows/release.yml` runs two jobs. `checks` runs the steps in `.github/workflows/checks.yml`: it syncs the default dependency groups and `dev`, builds the Control Plane's two images and runs `uv run pytest -m "not live and not docker"`, and a newer push to `main` cancels it. `release` runs only after `checks` passed, one at a time, and is never cancelled once it starts. It first compares its commit with `main`'s newest. When they differ it publishes nothing and ends green with a notice that the newer commit's run decides its release. Otherwise it runs `./helm-kit release` and, when that made a tag, pushes the tag and creates the GitHub Release. Live tests never run there. A commit that is already released ends the run green with nothing published. A re-run of an older commit's run ends green with the same notice and publishes nothing, when that run was made with this workflow file. A run cancelled by a newer push shows as cancelled, and its commit ships in the newer one's release. If an older commit's run arrives after the newest one's, which GitHub's ordering allows, the newest can end with nothing released; re-run its run.

Started by hand, `./helm-kit release` still works, and it is how releases are cut in a copy of this repository that has no remote. Where the workflow runs, as it does here, do not cut them by hand: CI numbers the next tag from the tags it can see, which are only the pushed ones, so an unpushed local tag can take a name that CI then gives to another commit, and whichever of the two is pushed second is refused. When a run pushed its tag but did not create the Release, a re-run ends green without one; create it with `gh release create <tag> --verify-tag --generate-notes`.

When you add a remote to such a copy, push every release tag cut by hand before `main`: `git push origin refs/tags/<tag>` for each, then `git push -u origin main`. CI creates no GitHub Release for a hand-cut tag, so create one for each with `gh release create <tag> --verify-tag --generate-notes`; when the newest of them is on `main`'s tip, that first run finds the commit already released and publishes nothing. If `main` went first and CI has already given a hand-cut tag's name to its own release, pushing your tag is refused with `already exists` and `git fetch --tags` with `would clobber existing tag`. Your hand tag was never published, so drop it and take CI's with `git tag -d <tag> && git fetch --tags`.

### When release refuses (exit 2)

Nothing is written.

| It prints | What to do |
|---|---|
| `the kit repo <path> is a shallow clone, so release cannot see every release or the history between them; fetch all of it with: git -C <path> fetch --unshallow --tags, then release again` | A shallow clone sees neither the older releases nor the history between them, so it would number from `.1` and skip the rule two rows down. Run the line it gives, then release again. In CI, the checkout's `fetch-depth: 0` is what keeps the clone whole. |
| `the kit tree <path> has uncommitted changes; commit or discard them first:` followed by git's status lines | Commit or discard those changes, then release again. Untracked files count. |
| `commit <hash> does not contain the newest release <tag>, so a tag on it would give older code a newer name; check out a commit that contains <tag>, or merge <tag> into this branch, then release again` | A release is cut only from a commit that contains the newest release, because install takes the newest name and upgrade never goes back. Release from `main`'s tip, or merge the release in first. |
| `the next tag <next> would sort before the newest release <tag>, so install would keep taking older code; check this machine's clock, or release again on or after the day <tag> names` | The newest release is dated after today: usually one cut on a clock ahead of this one, such as a hand release just after midnight east of UTC, before UTC's own midnight, followed by a CI run on UTC's date. Install takes the newest name, so newer code under a lower name would never be installed. Release again on or after that day, or correct the clock that is wrong. |
| `git has no identity to write the release tag with in <path> (…); set one with: git config --global user.name "<name>" and git config --global user.email "<email>"` | Set the identity it names, then release again. An annotated tag is written under it. |

### When release fails (exit 1)

| It prints | What to do |
|---|---|
| `the tag <tag> could not be written on commit <hash>: …` and `nothing was released; fix that, then run helm-kit release again` | Read the reason and fix it, usually a tag-signing key that cannot be used (a locked SSH agent, a missing GPG key). No tag was left behind; release again. |

## Developing helm-kit itself

The same [three commands](install.md#install-into-a-project), with your clone as the project: `helm-kit install --project ~/helm-kit --scope local`. The committed `.claude/settings.json` and `.mcp.json` carry what everyone who develops helm-kit shares (the context7 plugin, the GitHub MCP server); Helm arrives through install, in `.claude/settings.local.json`, which this repository's `.gitignore` leaves out of git.
