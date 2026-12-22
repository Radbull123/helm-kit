---
name: pace-estimate
description: Estimate how long work will take from real delivery history instead of guessing. Mine a person's or team's merged GitHub PRs into a pace table (size classes S/M/L/XL, migrations, first-commit→merge hours), group them into features for work-day analogs, add external wait times (vendors, partners, other teams) from chat and email, then give low/likely/high estimates per topic and a Mermaid Gantt. Use whenever someone asks "how long will X take", "estimate this roadmap", "what's our pace", "how many days to a first version", "build a Gantt", or needs a realistic timeline for stakeholders — for any person, team, repo or agent.
---

# Pace estimate (history-based)

**Who can use it:** any agent (Claude, Codex, a sub-agent of Helm) and any person or team.

**Inputs:**
- the topics to estimate, each with a first-version scope;
- the GitHub author(s) and repo;
- a history window (default: the last 3 months);
- a pinned `origin/main` SHA for code facts.

**Outputs:** a folder `<project>/tmp/<slug>/` (`<project>` is the project root, the folder that holds `harness/` and `.harness/`) with `WORKLIST.md`, `github/`, `chat/`, `email/`, `code/`, `estimates/` and `INDEX.md`. The durable facts go into the module's domain topics (`harness learn`).

## Steps

1. **Open the work.** The module's lead adds a feature for the run: `harness feature <m> next --add --iteration <current> --title "…" --why "…" --bottom-line "<the verdict first, 1-3 sentences>"`, with one `--acceptance "AC-…: …"` for each acceptance item. Each item repeats one of that iteration word for word: add a missing one first with `harness iteration <m> <it> --add-acceptance "AC-…: …" --why "…"` (add `--artifact-rev <sha>` when the iteration has none yet). A new iteration is written directly into `modules/<m>/roadmap.json` and committed before these commands (STANDARD §3, §6.10). A sub-agent asks its lead to add the feature. Write `WORKLIST.md` with every item `PENDING` before you dispatch sub-agents.

2. **Pull the PR history.** Do not add `commits` or `files` to `gh pr list`; that breaks the GraphQL node limit.
   ```bash
   gh pr list --repo <owner/name> --author <login|@me> --state merged \
     --search "merged:>=<YYYY-MM-DD>" --limit 400 \
     --json number,title,createdAt,mergedAt,additions,deletions,changedFiles,headRefName > github/prs.json
   python3 -I scripts/fetch_pr_details.py <owner/name> github/prs.json github/pr-details.json   # run in background; a minute or two
   ```
   For team history, also save `git log --format='%ad%x09%an%x09%s' --date=short <sha> -- <module paths>`. It shows who built what, and when.

3. **Weight the PRs.**
   - Copy `examples/example-shop.json`, then edit `who`, `repo`, `topics` and `features`. The rules are regexes on title + branch; the first match wins.
   - Run:
     ```bash
     python3 -I scripts/pace.py <config.json> github/prs.json github/pr-details.json github/
     python3 -I scripts/features.py <config.json> github/
     ```
   - Check the "Not grouped" line. Add feature rules until the PRs that matter are grouped.
   - Code lines leave out tests and generated files (migration snapshots, lockfiles). A migration adds `+mig` to the class.

4. **Measure the waits on other people,** in parallel sub-agents, read-only:
   - **Chat (for example Slack):** timelines with dates and permalinks (first contact → credentials → test rounds → prod).
   - **Email:** reply latency per question→answer exchange, for each external party (median and p75, business hours), and the number of round trips per phase. Never copy credentials into outputs.
   - **Code at the pinned SHA:** what already exists for each topic. A topic that "is missing" in a meeting is often half built.

5. **Estimate each topic.**
   - Write it as `remaining build = list of PRs by class`. Then pick the closest feature analog, in work days.
   - Give **low / likely / high**:
     - likely = the analog;
     - high = likely × the person's own measured overrun (their estimate against their delivered history; a configurable figure, not a constant).
   - Keep **external waits on a separate line.** Never fold them into build days.
   - Add a design pass (1–3 days) before any topic that is not designed yet.

6. **Plan.**
   - Choose the number of parallel streams from history: the sum of feature work days ÷ the calendar work days in the same period. Use fewer streams than history shows, to stay conservative.
   - Draw a Mermaid `gantt`:
     - `excludes weekends`;
     - one section per topic;
     - wait bars tagged `crit`.
   - Show only the scope the owner asked for (for example the first version), not later phases.

7. **Record.**
   - Write `INDEX.md` (topic → evidence files).
   - Record `harness evidence <m> --criterion <AC-id> … --bottom-line "<the verdict first, 1-3 sentences>"` per criterion. Estimates are `inconclusive` until a person reviews them.
   - Record `harness learn <m> --topic <file.md>` for each durable pace fact, with source and SHA. Estimates themselves are not claims: they stay in `estimates/` until a person reviews them.

## Rules

- **Calendar spans are not effort.** They include nights, weekends and parallel work. Always say so next to the number.
- **Per-person pace.** Never reuse one person's pace for another person or model without saying so. Rebuild it from their own PRs. For an agent, use the PRs it authored or drove.
- **History beats the meeting.** When someone says "X is missing", check the code before you estimate X.
- **Prove the scripts.** After you change a config, re-run it on a saved earlier run (`<project>/tmp/<slug>/github/`) and diff the tables. This proves the scripts still work.

## Baseline shape

Measure these from the person's or team's own PRs; do not borrow figures from another project. The list below only shows what a baseline holds.

- **Per PR, from first commit to merge (median):** one row per size class (S, M, L, XL or with a migration).
- **Features:** work days per feature, from the feature table.
- **Parallel work:** how many features ran at once.
- **Overrun:** the ratio of actual to estimated time on the person's own past estimates.
- **External onboarding:** weeks or months, dominated by the other side.

The details belong in the module's domain topics (`<memory>/modules/<m>/domain/`) and in `<project>/tmp/<slug>/`.
