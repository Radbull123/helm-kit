"""Group pace rows into features (ticket families) and report elapsed and work days per feature.

usage: python3 -I features.py <config.json> <out-dir>   (reads <out-dir>/pace-rows.json)
Writes <out-dir>/feature-pace.md and feature-pace.json.
"""
import json, re, sys
from datetime import date, timedelta

config_path, out_dir = sys.argv[1], sys.argv[2]
config = json.load(open(config_path))
rows = json.load(open(f"{out_dir}/pace-rows.json"))

def day(text): return date.fromisoformat(text[:10])
def work_days(start, end):
    count, cursor = 0, start
    while cursor <= end:
        count += cursor.weekday() < 5
        cursor += timedelta(days=1)
    return count

out = ["# Feature pace — groups of PRs that delivered one feature", "",
       "Elapsed = earliest first commit in the group → last merge. Work days = Mon–Fri in that span. Features often run in parallel, so spans overlap: a span is calendar time to deliver, not effort.", "",
       "| Feature | PRs | Code lines | Test lines | Migr. PRs | Start | End | Elapsed days | Work days | PRs |", "|---|---|---|---|---|---|---|---|---|---|"]
used, result = set(), []
for feature in config["features"]:
    pattern = re.compile(feature["pattern"], re.I)
    group = [r for r in rows if r["number"] not in used and pattern.search(f"{r['title']} {r['branch']}")]
    if not group: continue
    used |= {r["number"] for r in group}
    start = min(day(r["first_commit_at"] or r["merged"]) for r in group)
    end = max(day(r["merged"]) for r in group)
    record = {"feature": feature["name"], "prs": len(group), "code": sum(r["code_lines"] for r in group),
              "test": sum(r["test_lines"] for r in group), "migration_prs": sum(1 for r in group if r["migrations"]),
              "start": str(start), "end": str(end), "elapsed_days": (end - start).days + 1,
              "work_days": work_days(start, end), "numbers": [r["number"] for r in group]}
    result.append(record)
    out.append(f"| {record['feature']} | {record['prs']} | {record['code']} | {record['test']} | {record['migration_prs']} | {start} | {end} | {record['elapsed_days']} | {record['work_days']} | " + ", ".join(f"#{n}" for n in record["numbers"]) + " |")
left = [r for r in rows if r["number"] not in used]
out += ["", f"Not grouped ({len(left)}): " + ", ".join(f"#{r['number']} {r['title'][:50]}" for r in left)]
open(f"{out_dir}/feature-pace.md", "w").write("\n".join(out) + "\n")
json.dump(result, open(f"{out_dir}/feature-pace.json", "w"), indent=1)
print("feature-pace.md:", len(result), "features,", len(left), "PRs not grouped")
