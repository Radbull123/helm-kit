"""Turn merged-PR data into a weighted pace table: per PR, per topic, per size class, per week.

usage: python3 -I pace.py <config.json> <pr-list.json> <pr-details.json> <out-dir>
Writes <out-dir>/pace-rows.json and <out-dir>/pace-table.md.
The config holds the topic rules and the file patterns (see examples/).
"""
import json, re, sys, statistics as st
from datetime import datetime
from collections import defaultdict

config_path, list_path, details_path, out_dir = sys.argv[1:5]
config = json.load(open(config_path))
TOPIC_RULES = [(t["name"], re.compile(t["pattern"], re.I)) for t in config["topics"]]
GENERATED = re.compile(config["generated_pattern"])
MIGRATION = re.compile(config["migration_pattern"])
TEST = re.compile(config["test_pattern"])
SIZE = config["size_classes"]  # thresholds on code lines / files, checked from largest

def ts(text): return datetime.fromisoformat(text.replace("Z", "+00:00"))

def topic_of(title, branch):
    text = f"{title} {branch}"
    for name, pattern in TOPIC_RULES:
        if pattern.search(text): return name
    return "other"

def size_class(code_lines, files, migrations):
    label = "S"
    for rule in SIZE:
        if code_lines >= rule["min_code_lines"] or files >= rule["min_files"]:
            label = rule["label"]; break
    return label + ("+mig" if migrations else "")

prs = {p["number"]: p for p in json.load(open(list_path))}
details = {d["number"]: d for d in json.load(open(details_path))}
rows = []
for number, pr in prs.items():
    detail = details.get(number, {"files": [], "first_commit_at": None, "commit_count": 0})
    files = detail["files"]
    generated = [f for f in files if GENERATED.search(f["path"])]
    migrations = [f for f in files if MIGRATION.search(f["path"])]
    tests = [f for f in files if TEST.search(f["path"])]
    code = [f for f in files if f not in generated and f not in tests]
    created, merged = ts(pr["createdAt"]), ts(pr["mergedAt"])
    first = ts(detail["first_commit_at"]) if detail.get("first_commit_at") else created
    start = min(first, created)
    file_count = len(files) or pr["changedFiles"]
    code_lines = sum(f["add"] + f["del"] for f in code)
    rows.append({
        "number": number, "title": pr["title"], "branch": pr["headRefName"],
        "merged": pr["mergedAt"][:10], "week": merged.strftime("%G-W%V"),
        "topic": topic_of(pr["title"], pr["headRefName"]),
        "files": file_count, "code_lines": code_lines,
        "test_lines": sum(f["add"] + f["del"] for f in tests),
        "migrations": len(migrations), "commits": detail.get("commit_count", 0),
        "first_commit_at": detail.get("first_commit_at"),
        "open_to_merge_h": round((merged - created).total_seconds() / 3600, 1),
        "first_commit_to_merge_h": round((merged - start).total_seconds() / 3600, 1),
        "class": size_class(code_lines, file_count, len(migrations)),
    })
rows.sort(key=lambda r: r["merged"])
json.dump(rows, open(f"{out_dir}/pace-rows.json", "w"), indent=1)

def median(values): return round(st.median(values), 1) if values else None
by_topic, by_class, by_week = defaultdict(list), defaultdict(list), defaultdict(list)
for row in rows:
    by_topic[row["topic"]].append(row); by_class[row["class"]].append(row); by_week[row["week"]].append(row)

repo = config.get("repo", "")
lines = [f"# Pace table — {config.get('who', 'merged PRs')}", "",
         f"{len(rows)} merged PRs, {rows[0]['merged']} → {rows[-1]['merged']}." if rows else "No PRs.", "",
         "Definitions:",
         "- **code lines** = additions + deletions in non-test, non-generated files.",
         "- **first commit → merge** = calendar hours from the earliest commit (or PR open, if earlier) to merge. It includes nights, weekends and parallel work: an upper bound on effort, not effort.",
         "- **class** = " + "; ".join(f"{r['label']} ≥ {r['min_code_lines']} code lines or ≥ {r['min_files']} files" for r in SIZE) + "; S below. `+mig` = has a migration.",
         "- **topic** = first matching rule in the config.", "",
         "## By topic", "",
         "| Topic | PRs | First → last merge | Code lines | Test lines | PRs with migration | Median first-commit→merge (h) |", "|---|---|---|---|---|---|---|"]
for topic, group in sorted(by_topic.items(), key=lambda kv: kv[1][0]["merged"]):
    lines.append(f"| {topic} | {len(group)} | {group[0]['merged']} → {group[-1]['merged']} | {sum(r['code_lines'] for r in group)} | {sum(r['test_lines'] for r in group)} | {sum(1 for r in group if r['migrations'])} | {median([r['first_commit_to_merge_h'] for r in group])} |")
lines += ["", "## By size class", "", "| Class | PRs | Median code lines | Median files | Median first-commit→merge (h) | p75 first-commit→merge (h) |", "|---|---|---|---|---|---|"]
for label in ["S"] + [r["label"] for r in reversed(SIZE)]:
    for suffix in ("", "+mig"):
        group = by_class.get(label + suffix)
        if not group: continue
        hours = sorted(r["first_commit_to_merge_h"] for r in group)
        p75 = hours[int(0.75 * (len(hours) - 1))]
        lines.append(f"| {label}{suffix} | {len(group)} | {median([r['code_lines'] for r in group])} | {median([r['files'] for r in group])} | {median(hours)} | {p75} |")
lines += ["", "## By ISO week (merged)", "", "| Week | PRs | Code lines | Topics |", "|---|---|---|---|"]
for week, group in sorted(by_week.items()):
    counts = defaultdict(int)
    for row in group: counts[row["topic"]] += 1
    lines.append(f"| {week} | {len(group)} | {sum(r['code_lines'] for r in group)} | " + ", ".join(f"{k} ({v})" for k, v in sorted(counts.items(), key=lambda kv: -kv[1])) + " |")
lines += ["", "## Every PR", "", "| Merged | PR | Topic | Class | Files | Code | Test | Mig | Commits | First-commit→merge (h) | Title |", "|---|---|---|---|---|---|---|---|---|---|---|"]
for row in rows:
    link = f"[#{row['number']}](https://github.com/{repo}/pull/{row['number']})" if repo else f"#{row['number']}"
    lines.append(f"| {row['merged']} | {link} | {row['topic']} | {row['class']} | {row['files']} | {row['code_lines']} | {row['test_lines']} | {row['migrations']} | {row['commits']} | {row['first_commit_to_merge_h']} | {row['title'][:90].replace('|', '/')} |")
open(f"{out_dir}/pace-table.md", "w").write("\n".join(lines) + "\n")
print("pace-table.md:", len(rows), "PRs")
