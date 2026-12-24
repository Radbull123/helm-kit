"""Reads what tells how a thing was done before: progress blocks and evidence in the memory, and the handoffs under the project's tmp/."""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

from harness_core.markdown import split_lines
from harness_core.memory.repository import Memory
from harness_core.process.models import Passage
from harness_core.text import sentences

ISO_DAY = re.compile(r"\d{4}-\d{2}-\d{2}|$")  # it always matches; without a day, as ""


def sentence_passages(path: Path, root: Path, module: str = "") -> Iterator[Passage]:
    """Each sentence, or part of one between semicolons, with its line, dated by the file's name, else by the `## ` heading
    above it. A byte that is not UTF-8 is replaced, so it does not hide the rest of the file."""
    file_day = day = ISO_DAY.search(path.name).group()
    for number, line in enumerate(split_lines(path.read_text(encoding="utf-8", errors="replace")), start=1):
        if line.startswith("## "):
            day = file_day or ISO_DAY.search(line).group()
        for sentence in (clause for piece in sentences(line) for clause in piece.split("; ")):
            yield Passage(module=module, place=f"{path.relative_to(root)}:{number}", written=day, text=sentence.removeprefix("- "))


def evidence_passages(memory: Memory, module: str) -> Iterator[Passage]:
    for evidence in memory.module_records(module, "evidence"):
        said = [str(evidence.fields.get(name) or "") for name in ("result", "bottom_line", "criterion", "why", "ref", "feature")]
        yield Passage(module=module, place=memory.relative(evidence.path), written=str(evidence.fields.get("recorded_at") or ""), text=" · ".join(dict.fromkeys(filter(None, said))))


def process_passages(memory: Memory, project_root: Path, module: str | None) -> dict[str, list[Passage]]:
    """The passages under the heading of their kind, newest first. A handoff names no module, so one module has none. No link
    under tmp/ is followed: it may lead out of the project."""
    modules = [module] if module else memory.modules()
    progress_files = [(name, path) for name in modules if (path := memory.module_dir(name) / "progress.md").is_file()]
    handoffs = [] if module else [path for path in sorted((project_root / "tmp").rglob("HANDOFF-*.md")) if path.is_file() and not path.is_symlink()]
    found = {
        "Progress blocks": [passage for name, path in progress_files for passage in sentence_passages(path, memory.root, name)],
        "Evidence records": [passage for name in modules for passage in evidence_passages(memory, name)],
        "Handoffs": [passage for path in handoffs for passage in sentence_passages(path, project_root)],
    }
    return {heading: sorted(reversed(passages), key=lambda passage: passage.written, reverse=True) for heading, passages in found.items()}
