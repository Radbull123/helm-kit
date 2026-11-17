"""Makes `uv run python -m kit.classifier` the command; no console script, as the wheel does not carry this package."""

import sys

from .cli import main

sys.exit(main(sys.argv[1:], sys.stdin, sys.stdout, sys.stderr))
