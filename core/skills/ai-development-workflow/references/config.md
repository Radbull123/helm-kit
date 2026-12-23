# ai-development-workflow — configuration

Constants the orchestrator reads. Change them here, not in SKILL.md. The project's own values (`<REPO_ROOT>`, `<RUN_DIR>`, `<WORKTREE>`, `<BRANCH_PATTERN>`, `<PR_BODY_LINTER>` and the rest) are not here: they come from the profile's **Values** section (SKILL.md §9).

## Roles

| Role | `subagent_type` |
|---|---|
| designer | `helm:designer` |
| planner | `helm:planner` |
| developer, pr-fixer, refactor-pass | `helm:developer` |
| task spec/quality reviewer, stage reviewer, PR reviewer | `helm:reviewer` |

The orchestrator itself runs on the session model.

## Model and effort

Every dispatch, before its `Agent` call, runs the classifier with one JSON object on stdin:

```sh
uv run --directory <helm root> python -m kit.classifier --root <project root>
# stdin: {"task": <the brief>, "risk_zone": <zone>, "acceptance": <the dispatch's acceptance>}
```

- `<helm root>` is three levels above this skill's base directory (`core/skills/ai-development-workflow/`).
- Its model calls run on the project's first Claude profile, `profiles[0]` in the nearest `.harness/project.json` at or above `<project root>`, whatever profile this session has. With no project file they run on this session's profile. `Not logged in` on its stderr means that profile, not this session's. The person logs it in with `env -u CLAUDE_CONFIG_DIR claude auth login` when it is `~/.claude`, and with `CLAUDE_CONFIG_DIR=<folder> claude auth login` when it is any other folder.
- `task` is the brief exactly as it will be pasted. `acceptance` is what makes this dispatch's work accepted: the feature's acceptance items for design, plan and the PR; the task's rules for an implement task; the gate a reviewer judges.
- `risk_zone` is the zone the work touches: `security`, `irreversible-data`, `auth`, `guards`, `hooks`, `installs`, else `none`. A `<SENSITIVE_AREAS>` path is one of these; one that fits no named zone is `security`.
- Pass the verdict's `model` and `effort` on the `Agent` call. Log both, and the classifier's stderr line (what it searched and found, that its search was cut short at the turn cap, or `none`), in run.md before dispatching.
- **One rung up.** A subagent that returns `BLOCKED` or `DONE_WITH_CONCERNS` is re-dispatched one rung up, never retried on the same one: the next model on `haiku → sonnet → opus`; from `opus` or `fable`, the next effort on `low → medium → high → xhigh`. At `xhigh` there is no rung left (SKILL.md §2).
- **Fallback.** Exit 2 means the input was refused: fix what its stderr names and run it again. If it fails (exit 1) or cannot run at all, dispatch on the agent's front-matter model and effort, and write `classifier: fallback — <why>` in run.md.

## Constants

| Name | Value | Used for |
|---|---|---|
| `ROUND_CAP` | 9 | reviewer rounds per stage before raising a question |
| `RUN_FILE` | `<RUN_DIR>/orchestrator/run.md` | checkpoint |
| `REVIEW_PR_FULL` | `helm:review-pr-full` | the PR reviewer runs its Steps 0–4 inline |

There is no constant for an AI-review round budget: a project that has one writes it in the profile's **Project brief**, heading **Review bot**, and with none stated the only cap is `ROUND_CAP`.

`<ID>` and `<FEATURE>` are the feature id (`PROJ-042`); `<m>` is its module. A tracker ticket the feature's brief names is read for context; it appears only where the project brief's Draft PR heading wants it in the PR.
