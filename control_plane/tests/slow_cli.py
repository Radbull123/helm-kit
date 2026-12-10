"""A stand-in harness.py that runs until its test lets it end: it writes its pid beside itself, waits for a release file there,
writes a done marker, then answers as `harness owner --json` does. With a grandchild file beside it, it first starts a sleep that
holds its output pipes open, and writes that pid in a file named for itself, so several stand-ins can hold grandchildren at once."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent
POLL_SECONDS = 0.01
GRANDCHILD_SECONDS = "60"
DRY_RUN = "--dry-run"


def written_once(name: str, text: str) -> None:
    """Written under this process's own temporary name first, so the test never reads half a pid and two stand-ins never collide."""
    partial = HERE / f"{name}.{os.getpid()}.partial"
    partial.write_text(text)
    partial.replace(HERE / name)


def main() -> int:
    if (HERE / "grandchild").exists():
        grandchild = subprocess.Popen(["sleep", GRANDCHILD_SECONDS])  # inherits stdout and stderr, so it holds both pipes
        written_once(f"grandchild.{os.getpid()}.pid", str(grandchild.pid))
    written_once("pid", str(os.getpid()))
    while not (HERE / "release").exists():
        time.sleep(POLL_SECONDS)
    written_once("done", "done")
    answer = {"status": "preview", "preview": {"answer": "ok"}} if DRY_RUN in sys.argv else {"status": "written", "commits": ["c0ffee1"]}
    print(json.dumps(answer))
    return 0


if __name__ == "__main__":
    sys.exit(main())
