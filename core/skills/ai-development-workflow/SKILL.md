---
name: ai-development-workflow
description: Use when a team lead has a Helm feature refined through helm:team-start — acceptance set, no owner-level question open — and wants it taken all the way to a PR ready for review — "/loop /helm:ai-development-workflow PROJ-042", "run the AI development workflow on this feature", "take this feature to a PR", "orchestrate this end to end". Not for a free-text ask or a bare ticket (make it a feature first, through helm:team-start), for reviewing an existing PR (/helm:review-pr-full), for one stage alone (superpowers:brainstorming, superpowers:writing-plans), or for work outside the areas the project brief covers.
argument-hint: "<feature id>"
---

# ai-development-workflow

The lead's own session is the **orchestrator**. Four stages — design, plan, implement, PR — are each done by a subagent and gated by a separate reviewer subagent that loops until it approves. Nobody is pinged: a question Helm's records do not settle goes through `helm:ask-desk`: the lead decides it, or asks Helm one of the exceptions and the run waits (§5). Gate verdicts become evidence on the feature, and the feature's status is set through `harness` (`helm:harness-log`).

It does not know your project — your profile (§9) supplies its values, its tracker and forge tools, how a new worktree is prepared, and the project brief every worker reads. Which tests a change needs is not decided here either: that is `helm:test-policy`'s, with its own profile.

Read `references/config.md` for constants and model choice, `references/protocols.md` for every template and rule, `references/stage-briefs.md` for the prompt bodies, `references/project-brief.md` for the digest every worker gets. Read the profile (§9) for this project's values. Follow them verbatim; do not paraphrase a brief from memory. `harness` below is `<project>/harness/bin/harness`, run as `helm:harness-log` says.

## §0 Contract

> ***No profile overrides this section.*** It is what makes a run safe to leave unattended; a project that relaxes it has a run nobody gates.

- The orchestrator never edits code, never writes a spec or plan, never answers a subagent below high certainty, never stops between stages, never marks the PR ready before §6, never merges it outside §6's `<overridable section="Merge">` block.
- Subagents never reach the human, and neither does the orchestrator except through `helm:ask-desk`. Every subagent is named `<stage>-<ID>` at spawn (`design-<ID>`, `plan-<ID>`, `impl-t3-<ID>`, `pr-reviewer-<ID>`, …), so two runs in one session never share a name and `SendMessage(to: <name>)` resumes it with its context.
- One implementer at a time in each run; a run's tasks are serial. Two runs in one lead loop each keep their own worktree, run.md and workers.
- Every stage's reviewer is a separate `helm:reviewer` subagent, never the worker, never the orchestrator.
- No silent caps: when a bound is hit, say so in run.md and the terminal.
- Roles are fixed in the agents `helm:designer`, `helm:planner`, `helm:developer` and `helm:reviewer`. Dispatch with `subagent_type` set to that name, and with the model and effort the classifier gives for that dispatch (`references/config.md` § Model and effort).
- Records — decisions, questions, evidence, feature status — go through `harness`. run.md is the run's state, never a record.

## §1 Intake and preflight

> *Profile section **Tools** replaces the tool names this skill leaves open: the issue tracker's get-issue and list-comments tools, for a ticket the feature's brief names; the forge's create-pull-request and reply-to-review-comment tools. Without a forge tool, `gh` is the default.*

All of it before the first dispatch. Any failure → name it in the terminal and stop; the run has not started.

0. Read the profile. Every `<UPPER_SNAKE>` value in this skill and its references comes from its **Values** section; a value it does not supply stops the run here — name it in the terminal.
1. Parse `$ARGUMENTS`. A feature id (`<PREFIX>-nnn`) → `<ID>`; `<m>` is the module whose `roadmap.json` holds it. Anything else stops the run: a free-text ask or a ticket becomes a feature first, through the lead's own Helm workflow (`helm:team-start`). An existing run.md for `<ID>` → §7 (every tick resumes).
2. Read the feature: its title and status from `harness status <m>`, its acceptance items from `modules/<m>/roadmap.json` (the feature's own `acceptance`, else its iteration's), its brief from `harness brief <m> --topic <ID>` and the module dossier, as `helm:team-start` reads them. It must be ready by team-start's rule, with acceptance set and no open question blocking it; otherwise stop and say what is missing. If the brief names a tracker ticket, load the issue tracker's get-issue and list-comments tools named in the profile's **Tools** (`ToolSearch("select:<tool>,<tool>")`) and fetch it and its comments. A `pending` feature → `harness feature <m> <ID> --status in_progress`.
3. `git -C <REPO_ROOT> fetch origin` and pin `BASE_SHA=$(git -C <REPO_ROOT> rev-parse origin/<default branch>)`. Every subagent reads code at this ref until the worktree exists.
4. When the project signs commits or pushes over SSH, `ssh-add -l` lists at least one identity. Otherwise the SSH signing agent is locked and commits will be blocked.
5. Create `<RUN_DIR>/{orchestrator,design,plan,pr}/`. Write run.md with all four stages `PENDING` (template in `references/protocols.md`). Checkpoint first, dispatch second.
6. Build the run brief: `references/project-brief.md` filled from the profile's **Project brief**, plus the doc `#anchors` relevant to this feature, chosen by reading the project's documentation headings at `BASE_SHA`. Anchors only for the project's largest docs.

## §2 Stage loop

The same loop runs for design, plan, implement, and PR.

```
classify the dispatch (config.md § Model and effort) → run.md
worker = Agent(subagent_type <role>, name "<stage>-<ID>", model, effort, brief from stage-briefs.md)
  NEEDS_CONTEXT → §4 → SendMessage("<stage>-<ID>", answers) → parse again
  BLOCKED | DONE_WITH_CONCERNS → re-dispatch one rung up (config.md); at the top rung, BLOCKED → §4 and DONE_WITH_CONCERNS → on, as DONE
  DONE → run.md worker DONE → reviewer = Agent(subagent_type helm:reviewer, name "<stage>-reviewer-<ID>", classified the same way)
reviewer verdict (protocols.md schema) → gate evidence (protocols.md § Gate evidence), every round:
  Request Changes., or any P0/P1 → run.md rounds+1 → SendMessage("<stage>-<ID>", the findings) → SendMessage("<stage>-reviewer-<ID>", "re-review round N+1")
  Approve. with open P2–P4 → SendMessage("<stage>-<ID>", "your call; report what you took") → one delta review if the artifact changed
  Approve. and Ready-check passes → run.md stage DONE with a one-line result → next stage, no pause
rounds > ROUND_CAP (9) → a question through helm:ask-desk (§5) with both sides' last positions as its options
```

Do not stop when the design is ready or when the plan is ready. The only stops are `waiting` (§5) and completion; neither stops the lead's loop (§7).

## §3 Stages

| Stage | Worker (agent) | Required skill, forced | Artifact | Reviewer |
|---|---|---|---|---|
| Design | `design-<ID>` (`helm:designer`) | `superpowers:brainstorming`, orchestrator as its user | `design/spec.md` | `design-reviewer-<ID>` |
| Plan | `plan-<ID>` (`helm:planner`) | `superpowers:writing-plans` | `plan/plan.md` | `plan-reviewer-<ID>` |
| Implement | orchestrator runs `superpowers:subagent-driven-development`; `impl-t<N>-<ID>` (`helm:developer`) per task with `superpowers:test-driven-development` | both | commits in `<WORKTREE>` | `spec-t<N>-<ID>` then `quality-t<N>-<ID>` per task; `branch-reviewer-<ID>` at the end; then `refactor-pass-<ID>` (`helm:developer`) if the diff adds logic |
| PR | orchestrator opens the draft; `pr-fixer-r<N>-<ID>` (`helm:developer`) | `helm:review-pr-full` inline (reviewer), `helm:pr-review-replies` (fixer) | draft PR, body in `pr/body.md` | `pr-reviewer-<ID>` |

A required skill is forced three ways: it is preloaded in the agent's `skills:`; the brief's first line says "Run `<skill>` end to end; do not summarize or skip its steps"; the reviewer's first check is compliance, and missing artifacts are a `P1`. `superpowers:using-git-worktrees` and `superpowers:finishing-a-development-branch` are deliberately not invoked; the orchestrator pre-creates the worktree and opens the PR itself (stage-briefs.md).

**Tests, at every stage.** Which tests a change needs — the layer, how many, what never to write, whether an assertion can fail, how a test is named — is decided with `helm:test-policy`: the designer names them, the planner plans them, the developer writes them, every reviewer judges them by it. `superpowers:test-driven-development` sets only the order they are written in: failing test, quoted failure, minimum code, quoted pass, commit.

For Implement, invoke `superpowers:subagent-driven-development` with the Skill tool and follow it, substituting: implementer → `helm:developer`, spec reviewer and code-quality reviewer → `helm:reviewer`, task text pasted from the plan (never make a subagent read the plan file), commits without pushes.

**Model, per dispatch.** Every dispatch — each task's developer and each reviewer included — gets its model and effort from the classifier (`references/config.md` § Model and effort), recorded in run.md before the `Agent` call. After the last task and the branch review, run the refactor pass when the diff adds logic, then `<CHECK_CMD>` and open the draft PR.

For PR, hold every fix until the round's verdict, then one batched push; where the profile's **Project brief** gives a review-bot round budget (heading **Review bot**), each push spends one round of it. The PR stays a draft until §6 marks it ready.

<overridable section="Review comment">
<default>
Off. The lead posts nothing on the PR about a review round.
</default>
<override>
The profile's **Review comment** section turns it on: after each PR review round the lead posts that round as one new PR comment, as `references/stage-briefs.md` § PR — review comment says.
</override>
<floor>
No profile lowers these: the reviewer posts nothing; a posted comment is never edited; a comment carries no names, local paths or secrets.
</floor>
</overridable>

## §4 Certainty

> ***No profile overrides this section.*** An answer without a source is a guess sent on as fact, and the human never learns it was asked.

An answer is high certainty only when you can cite it: the feature's brief and acceptance, and the ticket it names with its comments; a doc anchor in the run brief; the project's agent instructions (`AGENTS.md`, `CLAUDE.md`); a Helm record found as `helm:ask-desk` §1 searches — a principle, an `active` decision, a `qa.md` answer — or a claim in the module's dossier and domain files; an answer read from the module's outbox. A worker assumption marked `confidence: high` that contradicts none of these is accepted and logged. Everything else goes through `helm:ask-desk`: the lead decides and records it as `helm:ask-desk` §2b says, or asks Helm one of the exceptions (§5). Write every answer's citation in run.md's answers list before relaying it. If you cannot cite, you do not have it. A decision the lead takes inside the run is recorded the way `helm:harness-log` allows a lead; one it gives the lead no row for is a question.

## §5 Ask and wait

Every command that writes a new record (`ask`, `decide`, `recategorise`, `escalate`, `act`, `evidence`, `feature … --add`, and `verdict … no:` or `clarify:`) takes `--bottom-line "<1 to 3 sentences, at most 300 characters>"`, and the CLI refuses the write without it. Write it in the helm:bottom-line style: the verdict first, in plain words a non-native reader follows, readable without opening any other record. An open question (not one that holds a lead answer) or feature gets one later, with no decision: `ask <m> <Q-id> --question "<its text>" --bottom-line "…"` or `feature <m> <id> --bottom-line "…"`. The owner's answers and verdicts from the control plane get theirs from the CLI.

Follow `references/protocols.md` § Ask + wait exactly: settle the question from Helm's records as `helm:ask-desk` §1 says → if nothing fits, decide it (ask-desk §2b) and go on, or raise one of the exceptions with `harness ask … --bottom-line "…"` (§2c), one question per call, the worker's assumption as the recommendation → run.md `waiting` with the Q-ids → commit the worktree and end this run's part of the tick (§7). The loop checks the module's outbox on its next tick; the loop is the only poll and the only timer of your own loop; a scheduled job is for one check at a set time.

## §6 Completion

When the PR reviewer approves and every acceptance item has `pass` evidence at the PR's head (protocols.md § Gate evidence): `harness feature <m> <ID> --passes-review true`, `harness complete <m> <ID>`, and `harness feature <m> <ID> --status done` once it passes, as `helm:harness-log` requires. Then mark the PR ready for review (`gh pr ready <number> --repo <REPO_SLUG>`, or the forge tool's `draft: false` update), wrapped in `harness act … --bottom-line "…"` like every push: a draft means the lead is still working on it, ready means it is the human's to review. Then print in the terminal, plus `PushNotification`: PR link, worktree path, run.md path, open `P2`–`P4` lines, and "ready for review", then what the Merge block below says. Leave the worktree and the branch in place. run.md all rows `DONE`. Then go on with the lead's loop (§7).

<overridable section="Merge">
<default>
The lead does not merge. The terminal line ends "merging is yours": the PR is the human's to review and merge.
</default>
<override>
The profile's **Merge** section replaces the default. It states when the lead merges its own PR, for example the least mean quality the lanes script must print, and how (squash, rebase or a merge commit). It may only add conditions to the floor.
</override>
<floor>
No profile lowers these. The lead merges only when every one holds, and checks each again just before it merges:
- the PR's head is the commit the final PR review approved (`Approve.`, no `P0` or `P1` line), and every acceptance item has `pass` evidence at that commit;
- the lanes script's result on the final review's scores at the PR's head is `approve`. Just before merging, the lead runs `<LANES_SCRIPT>` (`references/stage-briefs.md` § PR — reviewer) itself on the reviewer's `Lanes:` table from that commit's review, passing `--design` by the same match of the PR's file list against the **Review lanes** UI paths as the reviewer's Step 1, and reads the script's own output: a copied `Score:` line is not trusted. A Merge section's mean is compared against that output;
- `harness complete <m> <ID>` passes and the feature is `done`;
- the forge reports the PR mergeable and every required check passed;
- the merge is wrapped in `harness act … --bottom-line "…"` with kind `github-merge` and the PR's URL as its target. The outcome's `--why` holds the feature's id, and its receipt is the merge commit's short sha alone (the first 10 characters).

One condition fails: do not merge, print which one, and leave the PR ready for the human.
</floor>
</overridable>

## §7 The loop

When no lead loop runs in this session, start one: `/loop /helm:ai-development-workflow <ID>`. When one already runs (a workflow loop for another feature, or a team-start loop), work this run inside it, as an item of `helm:team-start` The lead's loop, and start no second `/loop`. Every tick is a resume, so a tick that dies or a session that restarts loses nothing:

1. Read run.md. No run.md yet → §1, then the first stage.
2. `waiting` set → read `outbox/<m>/` for its Q-ids as `protocols.md` § Ask + wait says. None answered → the feature waits, and only it. Hand the rest of the tick to `helm:team-start` The lead's loop, which takes the next unblocked item in scope and ends the tick. Answered → clear `waiting`, add the answers to run.md's answers list, go on.
3. Otherwise continue from the first row not `DONE` (§2). Sub-agents that run in the background wake the session when they finish, so the next tick is their notification; end the tick with `ScheduleWakeup` at the delay `helm:team-start` The lead's loop gives (1800 s while sub-agents run).
4. When §6 is done or §1 refuses the feature, this run ends, but the loop goes on with the lead's other work. The loop stops only by the empty-tick rule of `helm:team-start` The lead's loop, or when the owner says stop. A stopped loop leaves run.md as it is; with no loop running in the session, `/loop /helm:ai-development-workflow <ID>` picks the run up again.

Re-created subagents get run.md's answers list pasted in full. Re-pin `BASE_SHA` only if no worktree exists yet.

## §8 Red flags

Making a subagent read the plan file · answering a question without a citable source · ending a turn with an uncommitted worktree (or one that breaks what the project's gate hook requires) · `gh pr ready` or the forge tool's `draft: false` update before §6's completion · merging the PR outside §6's Merge block, or below its floor · `EnterWorktree` · `finishing-a-development-branch` · a subagent posting a review · `Approve.` accepted above a `P1` · looping past round 9 without raising it through `helm:ask-desk` · a question that reaches a person by any way but `helm:ask-desk` · a dispatch with no classifier line in run.md · a gate verdict with no evidence record · setting the feature `done` before `harness complete` passes · running tests locally wider than the profile's **Project brief** allows under **Tests** (by default, `<TEST_CMD> <path>` or `<CHECK_CMD>`) · editing anything under `<REPO_ROOT>`.

## §9 Profile

The development cycle has one profile: this skill's. The agents `helm:designer`, `helm:planner`, `helm:developer` and `helm:reviewer` receive its values in the orchestrator's briefs; the commands `helm:review-pr-full`, `helm:review-pr-tests` and `helm:review-pr-ticket` read their values from it directly.

> *Profile section **Values** supplies every value below. There is no default: a value the project does not supply stops the run at §1 step 0.*

| Value | What the project supplies |
|---|---|
| `<REPO_ROOT>` | path of the primary repository checkout; read at `BASE_SHA` only, never edited |
| `<REPO_SLUG>` | the repository as `owner/name`, for `gh` and forge API calls |
| `<WORKSPACE_ROOT>` | the folder above the repository that holds run scratch and worktrees; the review commands start there |
| `<RUN_DIR>` | the per-run scratch directory, a path containing `<ID>`; holds `orchestrator/`, `design/`, `plan/`, `pr/` |
| `<WORKTREE>` | the per-feature worktree path, containing `<FEATURE>`; the only place code changes |
| `<BRANCH_PATTERN>` | the branch name git is given, built from `<feature-lower>` and `<short-slug>` |
| `<TICKET_PREFIXES>` | regex alternation of this project's ticket key prefixes, as the review commands match them |
| `<CHECK_CMD>` | the project's check command, run before a push |
| `<TEST_CMD>` | the command that runs one test file: `<TEST_CMD> <path>` |
| `<SENSITIVE_AREAS>` | what this project treats as sensitive: the `P0` areas, and the paths that set a dispatch's `risk_zone` for the classifier |
| `<PR_BODY_LINTER>` | the command that lints a PR body read on stdin (`helm:pr-description` ships `scripts/lint_pr_body.py`) |

The other sections the profile may carry, each marked where it applies:

| Section | What it does | Its marker |
|---|---|---|
| **Tools** | names the issue tracker's tools (to read a ticket a feature's brief names) and the forge's | §1 |
| **Worktree setup** | replaces the default preparation of a new worktree | `references/stage-briefs.md` § Implement — worktree |
| **Project brief** | replaces each heading's guidance and default lines, adds to its standing lines; its headings are listed below | `references/project-brief.md` |
| **Standing checks** | adds to the checks `helm:review-pr-full` runs on every pull request | that command, Appendix B |
| **Stack conventions** | adds where each stack keeps its shared code to `helm:review-pr-ticket`'s caller and reuse search; it cannot narrow either search | that command, item 5 and Step 4b |
| **Merge** | replaces the default of §6's Merge block: when the lead merges its own PR, and how; it adds conditions to the block's floor and never lowers it | §6, `<overridable section="Merge">` |
| **Review comment** | turns on the default-off step that posts each PR review round as a comment on the PR | §3, `<overridable section="Review comment">` |

**Where a project's own rules go.** Each is written under a heading of the **Project brief** section, because the orchestrator pastes that brief into every worker and reviewer prompt, and the review commands read it from the profile. Naming the heading is how a skill or command points at one:

| Rule | Project brief heading | Without it |
|---|---|---|
| Local test scope: what may run locally, which tiers CI owns; what runs before a commit and a push; a gate hook, if any | **Tests** | `<CHECK_CMD>` before a push, `<TEST_CMD> <path>`, nothing wider; the worktree committed and clean |
| Commit subject format (also the PR title and a refactor commit); the migration rule, if any | **Branch, worktree, commits** | the project's own convention, else `<FEATURE>` and a short imperative summary; no migration rule |
| Footer or attribution line in a PR body; body shape; labels | **Draft PR** | no footer rule; the project's pull-request template |
| Review bot: when it runs, round budget, what it expects of a push | **Review bot** | no budget beyond `ROUND_CAP`; one batched push per round |
| Hygiene beyond no secrets (for example no customer data in logs); the risks the PR reviewer's production-code pass checks first | **Principles that become findings** | no secrets, never approve a PR yourself; `<SENSITIVE_AREAS>` |
| How the review commands word and post what they produce | **Review output** | each command's own default |
| The UI paths whose change makes the PR reviewer score the design lane; the documents each lane reads | **Review lanes** | the lanes, scales and fold of `helm:review-pr-full` Appendix C; no UI path, so no design lane |

§0 Contract, §4 Certainty, and the Advance rule and Certainty rule in `references/protocols.md` have no section and cannot be overridden. The project's test layers, test commands and test naming have no section here either: they belong to `helm:test-policy`'s profile.

<profile override_path="profile.md">
This skill states the defaults. That file, if it exists, inherits them and may replace any of
them except where a section says no profile overrides it. Read it before you act. Where it speaks
about something this skill also covers, it wins. Where it is silent, this skill still governs — a
profile states differences, not a whole workflow, and an absent section is not an instruction to
drop the default. Its **Values** section is the exception: every value is required. If it names a
path that is missing, say so and use the default rather than guessing.
</profile>
