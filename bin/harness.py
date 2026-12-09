"""This clone's harness command, entered by path: the clone that is started is the code that runs.

`harness/.venv` may also hold another clone's editable `harness_core`, so this clone's own `src/` goes first on
`sys.path`; the names `bin/harness_progress.py` reads are re-exported from here.
"""

import sys
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent.parent / "src"
sys.path.insert(0, str(PACKAGE_ROOT))

from harness_core.harness import PROJECT, Memory, feature_report, main, refuse  # noqa: E402

__all__ = ["PROJECT", "Memory", "feature_report", "main", "refuse"]

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
