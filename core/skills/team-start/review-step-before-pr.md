# Review step before every PR (global)

Part of the `team-start` skill. Every lead runs it; nobody has to ask.

Every lead runs this step **on its own, without being asked**, before it creates a PR, and again before it marks a draft ready if the code changed since the last pass. A PR that skipped it is not ready.

## The step

1. **Get the brief.** Run `harness brief <module> --topic <words for this change>` and keep its full output.
2. **Dispatch a fresh reviewer sub-agent.** It has never seen this code: not the developer, not you. Read-only. A re-check of the fix delta may resume that same reviewer: it still wrote none of the code, and it already holds the brief.
3. **Its brief** contains:
   - the `harness brief` output, pasted whole (decisions in force, knowledge, open questions);
   - the worktree path, the base (`origin/main` SHA) and the head SHA;
   - the order: load the project's code-style skill (`<code-style skill>`, the one its CLAUDE.md names) and run `refactor-with-guru` **through the Skill tool**, over `git diff <base>...<head>`;
   - the scope: also check the diff against the decisions in the brief, and against the size signal: a change that is not a new feature, and that its task calls small, whose functional diff passes 300–500 lines (documentation and generated files excluded) is a finding;
   - the contract: label each finding `defect` (proven), `uncertainty` or `preference`; give its evidence (file:line, a failing check or a source), its severity and the smallest fix. No invented faults, no quota of findings, no blocking on taste;
   - the return shape below.
4. **Judge each finding** against the code and memory: accept, refute with evidence, or move to known issues if rare. A finding with no evidence is an `uncertainty` at most.
5. **The developer fixes** the accepted findings, test-first. The lead never edits code, merges included.
6. **Record** `harness evidence <module> --criterion "review before PR" --checker <reviewer> --artifact-rev <head SHA> --result pass|fail --ref <findings file> --bottom-line "<the verdict first, 1-3 sentences>"`.
7. Only then: create the PR (or mark it ready).

## Return shape the reviewer must use

```
Skills run: <code-style skill> yes/no · refactor-with-guru yes/no
Base: <sha>  Head: <sha>
Findings: <id> · <defect|uncertainty|preference> · <file:line | failing check | source> · <rule, smell or requirement broken> · <severity blocker|major|minor|nit> · <smallest fix>
Decision conflicts: <D-id> · <file:line> · <what conflicts>
Verdict: READY | FIX FIRST
```

A report without the "Skills run" line, or with a "no" on it, is incomplete: send it back. "I applied the lens myself" does not count.

A `preference` is `minor` or `nit`, never `blocker` or `major`. An `uncertainty` names the check that would settle it. "No findings" is a valid result.
