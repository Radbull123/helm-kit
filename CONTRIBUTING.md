# Contributing

## Tell us what is wrong

Criticism is welcome, also when you only read the README and stopped there. [Open an issue](https://github.com/Radbull123/helm-kit/issues/new/choose) and tell us:

- what you wanted to do, and what happened instead;
- for a bug: the command, everything it printed, and your system;
- for an idea you disagree with: what you would do, and why.

Issues are public. Remove names, keys, private paths and text from your project's records before you paste output.

If you found a security problem, do not open an issue. [Report it privately](https://github.com/Radbull123/helm-kit/security/advisories/new); only the maintainers see the report.

## Set up

You need git, jq, gitleaks and uv, as in the [quick start](README.md#quick-start). The front end's tests also need Node.js 22, from 22.22.2 on.

```sh
git clone https://github.com/Radbull123/helm-kit
cd helm-kit
uv sync --group dev
```

If you will open a pull request, fork the repository first and clone your fork.

## Run the free tests

**Always pass `-m`.** Plain `uv run pytest` also runs the tests marked `live`. They make more than thirty paid calls to a real model.

Tests that need no Node.js, browser or Docker:

```sh
uv run pytest -m "not live and not docker and not front_end"
```

All the tests that run on GitHub:

```sh
(cd control_plane/web && npm ci --ignore-scripts)
uv run playwright install chromium
uv run pytest -m "not live and not docker"
```

If you change how the Control Plane starts, also run `uv run pytest -m docker`. It needs Docker running.

## Open a pull request

1. For anything larger than a small fix, open an issue first, so we can agree on the idea before you write code.
2. Keep one change in one pull request. Small is better.
3. Add a test when behaviour changes. When a message changes, change it in the documentation too.
4. Run the free tests and write in the pull request what you ran and on which system. GitHub runs them when a maintainer is about to merge your pull request, and again after the merge, which also makes a new release.

[CLAUDE.md](CLAUDE.md) describes the code and its conventions. It is written for coding agents, and it is useful for people too.

Your contribution is published under the [Apache License 2.0](LICENSE).
