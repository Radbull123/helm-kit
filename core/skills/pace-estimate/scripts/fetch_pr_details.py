"""Add per-PR file paths and commit dates to a saved `gh pr list` JSON.

usage: python3 -I fetch_pr_details.py <repo owner/name> <pr-list.json> <out-details.json>
"""
import json, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

PARALLEL_REQUESTS = 6
repo, src, out = sys.argv[1], sys.argv[2], sys.argv[3]
prs = json.load(open(src))

def gh(path):
    result = subprocess.run(["gh", "api", "--paginate", path], capture_output=True, text=True)
    if result.returncode:
        return None
    return json.loads(result.stdout.replace("]\n[", ",").replace("][", ","))

def detail(pr):
    number = pr["number"]
    files = gh(f"repos/{repo}/pulls/{number}/files?per_page=100") or []
    commits = gh(f"repos/{repo}/pulls/{number}/commits?per_page=100") or []
    dates = sorted(c["commit"]["author"]["date"] for c in commits)
    return {"number": number,
            "files": [{"path": f["filename"], "add": f["additions"], "del": f["deletions"], "status": f["status"]} for f in files],
            "commit_count": len(commits),
            "first_commit_at": dates[0] if dates else None,
            "last_commit_at": dates[-1] if dates else None}

with ThreadPoolExecutor(PARALLEL_REQUESTS) as pool:
    details = list(pool.map(detail, prs))
json.dump(details, open(out, "w"))
print(f"{len(details)} PRs, {sum(1 for d in details if not d['files'])} without files")
