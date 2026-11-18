# Project profile — test-policy

Differences only. Everything the skill says and this file does not mention still governs.

**Sections this file may carry**, and nothing else: `Layers`, `Budget`, `Commands`, `Tests`,
`Standing checks`, `Exemplar`. A heading outside that list is read by nobody. The skill's §4 — can
this assertion actually fail — has no section here and cannot be overridden.

## Layers

| Layer | What it exercises | Marker |
|---|---|---|
| `live` | a real model call. Costs money and needs network. | `@pytest.mark.live` |
| integration | a real temporary git repository driven through `ToolRunner` with an environment the test builds, or a scripted `Runner`; a real file system | none |
| unit | pure decision code only — no file system, no subprocess, no clock, no model | none |
| unit (front end) | pure TypeScript, or one component mounted on jsdom; Vitest, through `npm test` in `control_plane/web` | none |
| e2e | a real browser, headless, through the real launcher; Playwright via pytest-playwright, one per slice | `@pytest.mark.e2e` (with `front_end`) |

**The subprocess boundary is `kit/helm_kit/runner.py` and nothing else.** Every external tool starts
there. A test runs real git through `ToolRunner` with an environment it builds, or gives it a scripted `Runner`; it never patches `subprocess`. Patching `subprocess` in
this repository is the skill's §3.1 — replacing the boundary the test exists to exercise.

The file system is a boundary this project **owns**, so it is used for real. Install, upgrade and uninstall write
and delete in a project; a test that replaces the file system is testing a different program.

## Budget

The skill's floor holds. Two ceilings on top of it:

**A live eval case is paid for on every run, forever.** One is added only when practice has shown a
gap the existing set does not catch — never because a new case seems reasonable. The owner's rule:
start with the fewest that prove the thing, and grow the set from practice, not from imagination.

**What a live case costs is set by the model it runs, not by how many cases there are.** Before
writing one, name the model — or the agent or workflow — the run will drive.

- **Haiku or Sonnet:** the rule above is the whole answer.
- **Opus or Fable, at any effort: stop and ask the owner before writing it.** This is a hard stop, not
  a note in the plan. A suite nobody can afford to run is not a gate, and a case at that tier is paid
  for on every run by everyone, forever.
- **The default proposal at that stop is out of scope, not in the set.** Say what the case would have
  proved, what one run of it costs, and what would make it unnecessary; then record it as a known gap
  where this project records decisions — through `harness/bin/harness`, never as a comment in a test
  file. The owner decides. An unrecorded decision to skip it is the same as never having asked.

The classifier's own cases run `CLASSIFIER_MODEL`, which is Haiku today. If that constant moves up,
every live case here falls under the second rule and the set is re-decided rather than inherited.

Free tests carry no ceiling beyond the skill's: one test per rule, however many cases it carries.

## Commands

- Everything free, no model call: `uv run pytest -m "not live"`
- Everything free, with no Node and no browser: `uv run pytest -m "not live and not front_end and not e2e"`
- Once, and again after every change to the front end's lock: `cd control_plane/web && npm ci --ignore-scripts`
- The e2e test's browser, once, and again when `uv.lock` moves playwright: `uv run playwright install chromium`
- Everything, including thirty paid model calls, about two and a half minutes: `uv run pytest`
- One file: `uv run pytest <path>`
- The front end's unit tests: `cd control_plane/web && npm test`

A bare `uv run pytest` costs money. Say so before suggesting it.

`front_end` and `e2e` tests fail, never skip, when their prerequisites are missing; no test or CI step passes `--headed`.

## Tests

**Naming is the skill's, adopted in full.** Functions written before it was adopted are renamed as they are touched.

**There is no release gate here today, so the skill's §3.9 carve-out licenses nothing yet.** `release`
prints `the release command runs no tests, so nothing in this command checked the release`; the suite exists, but
the release command does not run it, so it is not a gate.

So: a test on the text of a document is forbidden here under §3.9, with no exception, **until a
release genuinely refuses because of one**. When the gate is rebuilt, the first such test earns the
carve-out and this paragraph says which.

## Standing checks

- `kit/helm_kit/` imports the standard library, pydantic and pydantic-settings, and nothing else. A test that needs any other third-party package to exercise it has found a dependency that should not be there.
- The outcome contract is `kit/helm_kit/outcome.py`: exit 0 done, 1 failed after writing, 2 refused
  before the first write. Asserting the exit code alone is the skill's §3.4 — assert what was written,
  undone, or left behind.

## Exemplar

`kit/tests/test_resolve.py` — pure decision paths no live case can reach, one behaviour per test, the
whole value compared rather than one field.
