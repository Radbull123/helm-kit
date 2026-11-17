#!/usr/bin/env python3
"""Expands each {{CLAIMS K-001 K-002 …}} line of the topic templates into the verbatim claim lines of migrated-knowledge.md.

Reports claims placed nowhere, placed twice, or unknown; exits 1 if any.

Usage: expand_claims.py <migrated-knowledge.md> <template dir> <out domain dir>
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True
from check_dossier import claim_lines  # noqa: E402

CLAIMS_MARKER = re.compile(r"\{\{CLAIMS ([K0-9 -]+)\}\}")


@dataclass
class ExpandReport:
    """Which claim ids went where, and which did not fit."""

    placed: list[str] = field(default_factory=list)
    unplaced: list[str] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)
    duplicated: list[str] = field(default_factory=list)

    @property
    def clean(self) -> bool:
        return not (self.unplaced or self.unknown or self.duplicated)


def expand(claims_path: Path, template_dir: Path, out_dir: Path) -> ExpandReport:
    lines_by_id = claim_lines(claims_path.read_text())
    report = ExpandReport()
    for template in sorted(template_dir.glob("*.md")):
        output_lines = []
        for line in template.read_text().splitlines():
            marker = CLAIMS_MARKER.fullmatch(line.strip())
            if marker is None:
                output_lines.append(line)
                continue
            for claim_id in marker.group(1).split():
                if claim_id not in lines_by_id:
                    report.unknown.append(claim_id)
                    continue
                if claim_id in report.placed:
                    report.duplicated.append(claim_id)
                report.placed.append(claim_id)
                output_lines.append(lines_by_id[claim_id])
        (out_dir / template.name).write_text("\n".join(output_lines) + "\n")
    report.unplaced = [claim_id for claim_id in lines_by_id if claim_id not in report.placed]
    return report


def main(argv: list[str]) -> int:
    claims_path, template_dir, out_dir = (Path(argument) for argument in argv)
    report = expand(claims_path, template_dir, out_dir)
    print(f"placed {len(set(report.placed))} of {len(set(report.placed)) + len(report.unplaced)} claims")
    for label, claim_ids in (("unplaced", report.unplaced), ("unknown", report.unknown), ("placed twice", report.duplicated)):
        if claim_ids:
            print(f"{label}: {', '.join(claim_ids)}")
    return 0 if report.clean else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
