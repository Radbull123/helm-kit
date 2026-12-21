#!/usr/bin/env python3
"""Installs a dossier-init output folder onto a migrated module in a memory root.

Every source file must equal the frozen draft (DRAFT.sha256, whose own hash the lead pins). The install copies
dossier.md and domain/, removes domain/migrated-knowledge.md once every claim in it sits verbatim in a topic file,
sets the summary and the empty iteration done_when in roadmap.json, and appends the session's progress block. An
approved proposal (--approve) also takes its approved variant: its done_when, summary and variant files. It refuses,
and writes nothing, when the module or its roadmap.json is missing, the source differs from the draft, the target
moved since the pins, a target path has uncommitted changes, a claim is unplaced or changed, a done_when already
holds other text, or an iteration is unknown. A dry run reports the same. With --commit, under the memory repo lock,
it commits exactly the paths it wrote, after checking they still hold what it wrote; a failed commit restores the
module.

Usage: apply_dossier.py --source <out>/modules/<m> --root <memory root> --module <m> --draft <DRAFT.sha256>
       [--expect-draft-hash <sha256>] [--dry-run] [--approve <iteration> ...] [--commit --why "<why>"]
       apply_dossier.py --write-pins --source <out>/modules/<m> --root <memory root> --module <m>
       apply_dossier.py --write-draft --source <out>/modules/<m> --draft <DRAFT.sha256>
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

# python3 -I leaves the script's own folder off sys.path; the sibling checker lives there.
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True
from check_dossier import DOMAIN_FOLDER, DOSSIER_FILE_NAME, ROADMAP_FILE_NAME, claim_lines  # noqa: E402

MIGRATED_KNOWLEDGE_NAME = "migrated-knowledge.md"
AGENT_AUTHOR_NAME_ENV = "HARNESS_GIT_AUTHOR_NAME"
AGENT_AUTHOR_EMAIL_ENV = "HARNESS_GIT_AUTHOR_EMAIL"
DEFAULT_AGENT_AUTHOR_NAME = "Helm agents"
DEFAULT_AGENT_AUTHOR_EMAIL = "helm-agents@noreply.invalid"
ADDITIONS_FILE_NAME = "roadmap-additions.json"
PROGRESS_BLOCK_FILE_NAME = "progress-block.md"
PROGRESS_FILE_NAME = "progress.md"
PINS_FILE_NAME = "install-pins.json"
DRAFT_FILE_NAME = "DRAFT.sha256"
VARIANTS_KEY = "approved_variants"
ROADMAP_TEMPLATE = "standard/templates/roadmap.json"
LOCK_FILE_NAME = ".lock"
GIT_TIMEOUT_SECONDS = 60
UNSPECIFIED_JOB = "unspecified"
EXIT_REFUSED = 1
EXIT_USAGE = 2
# Refused before anything is opened for writing, the lock included: exit 2 as the kit's outcome contract means it.
EXIT_TARGET_MISSING = 2


@dataclass
class ApplyResult:
    """Whether the install happened, why not if it did not, and the module-relative paths it changed."""

    applied: bool = False
    problems: list[str] = field(default_factory=list)
    changed_paths: list[str] = field(default_factory=list)
    written_sha256: dict[str, str | None] = field(default_factory=dict)


@dataclass(frozen=True)
class RoadmapUpdate:
    """The roadmap.json text to write, or the reasons it cannot be written."""

    text: str
    problems: list[str]


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pinned_prose_paths(module_dir: Path) -> list[str]:
    """The module files an install may replace: the dossier and everything in domain/."""
    domain_paths = sorted(path.relative_to(module_dir).as_posix() for path in (module_dir / DOMAIN_FOLDER).rglob("*") if path.is_file())
    return ([DOSSIER_FILE_NAME] if (module_dir / DOSSIER_FILE_NAME).is_file() else []) + domain_paths


def git_head(root: Path) -> str | None:
    completed = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=GIT_TIMEOUT_SECONDS, check=False)
    return completed.stdout.strip() if completed.returncode == 0 else None


def write_pins(source: Path, root: Path, module: str) -> Path:
    """Records what the install expects to find: each replaceable file's sha256 and the current summary."""
    module_dir = root / "modules" / module
    roadmap = json.loads((module_dir / ROADMAP_FILE_NAME).read_text())
    pins = {
        "module": module,
        "pinned_at_commit": git_head(root),
        "files": {relative: sha256_of(module_dir / relative) for relative in pinned_prose_paths(module_dir)},
        "summary": roadmap.get("summary"),
    }
    pins_path = source / PINS_FILE_NAME
    pins_path.write_text(json.dumps(pins, indent=2, ensure_ascii=False) + "\n")
    return pins_path


def target_problems(root: Path, module: str) -> list[str]:
    """Runs before either mode, so a module the script cannot read is refused before the lock or any write."""
    module_dir = root / "modules" / module
    if not module_dir.is_dir():
        return [f"no module folder modules/{module} under {root}; run the migration first"]
    if not (module_dir / ROADMAP_FILE_NAME).is_file():
        return [
            f"no {ROADMAP_FILE_NAME} in modules/{module} under {root}; "
            f"make it from {root / ROADMAP_TEMPLATE} as STANDARD.md §6.10 says, then run this again"
        ]
    return []


def drift_problems(source: Path, module_dir: Path) -> list[str]:
    pins_path = source / PINS_FILE_NAME
    if not pins_path.is_file():
        return [f"no {PINS_FILE_NAME} in the source; run --write-pins against the migrated root first"]
    pins = json.loads(pins_path.read_text())
    pinned_files: dict[str, str] = pins.get("files") or {}
    problems = []
    for relative, expected_sha in sorted(pinned_files.items()):
        target = module_dir / relative
        if not target.is_file():
            problems.append(f"{relative} is pinned but missing; someone changed the module after the pins")
        elif sha256_of(target) != expected_sha:
            problems.append(f"{relative} changed since the pins; merge that change into the source first")
    problems.extend(
        f"{relative} is not in the pins; someone wrote it after the pins, so merge it into the source first"
        for relative in pinned_prose_paths(module_dir)
        if relative not in pinned_files
    )
    current_summary = json.loads((module_dir / ROADMAP_FILE_NAME).read_text()).get("summary")
    if current_summary != pins.get("summary"):
        problems.append("roadmap.json summary changed since the pins; merge it into the source summary first")
    return problems


def source_claim_lines(source: Path) -> dict[str, str]:
    lines: dict[str, str] = {}
    for path in sorted((source / DOMAIN_FOLDER).rglob("*.md")):
        lines.update(claim_lines(path.read_text()))
    return lines


def claim_problems(source: Path, migrated_path: Path) -> list[str]:
    if not migrated_path.is_file():
        return []
    placed = source_claim_lines(source)
    problems = []
    for claim_id, line in claim_lines(migrated_path.read_text()).items():
        if claim_id not in placed:
            problems.append(f"{claim_id} is in {MIGRATED_KNOWLEDGE_NAME} but in no source topic file; place it first")
        elif placed[claim_id] != line:
            problems.append(f"{claim_id} changed since the dossier was written; copy its current line")
    return problems


def source_files(source: Path) -> list[str]:
    return sorted(
        path.relative_to(source).as_posix()
        for path in source.rglob("*")
        if path.is_file() and not any(part.startswith(".") or part == "__pycache__" for part in path.relative_to(source).parts)
    )


def write_draft(source: Path, draft_path: Path) -> str:
    """Freezes every source file by sha256; returns the draft file's own sha256 for the lead to pin."""
    draft_path.write_text("".join(f"{sha256_of(source / relative)}  {relative}\n" for relative in source_files(source)))
    return sha256_of(draft_path)


def read_draft(draft_path: Path) -> dict[str, str]:
    entries = {}
    for line in draft_path.read_text().splitlines():
        if line.strip():
            digest, relative = line.split(None, 1)
            entries[relative.strip()] = digest
    return entries


def draft_problems(source: Path, draft_path: Path, expected_draft_hash: str | None) -> list[str]:
    if not draft_path.is_file():
        return [f"no frozen draft at {draft_path}; the source cannot be checked against {DRAFT_FILE_NAME}"]
    if expected_draft_hash and sha256_of(draft_path) != expected_draft_hash:
        return [f"{draft_path.name} does not match the pinned hash {expected_draft_hash}"]
    frozen = read_draft(draft_path)
    present = source_files(source)
    problems = [
        f"{relative} differs from the frozen draft" if (source / relative).is_file() else f"{relative} is in the frozen draft but missing"
        for relative, digest in sorted(frozen.items())
        if not (source / relative).is_file() or sha256_of(source / relative) != digest
    ]
    problems.extend(f"{relative} is not in the frozen draft" for relative in present if relative not in frozen)
    return problems


@dataclass(frozen=True)
class InstallPlan:
    """What the install writes: target path to source path, the done_when to set and the summary."""

    file_sources: dict[str, str]
    progress_block: str | None
    done_when: dict[str, str]
    summary: str | None
    problems: list[str]


def install_plan(source: Path, additions: dict, approved: list[str]) -> InstallPlan:
    file_sources = {relative: relative for relative in source_files(source) if relative == DOSSIER_FILE_NAME or relative.startswith(f"{DOMAIN_FOLDER}/")}
    progress_block: str | None = PROGRESS_BLOCK_FILE_NAME if (source / PROGRESS_BLOCK_FILE_NAME).is_file() else None
    done_when = dict(additions.get("done_when") or {})
    summary = additions.get("summary")
    proposed = additions.get("proposed_done_when") or {}
    variants = additions.get(VARIANTS_KEY) or {}
    problems = []
    overridden: dict[str, str] = {}
    for iteration_id in approved:
        if iteration_id not in proposed:
            problems.append(f"--approve {iteration_id}: roadmap-additions has no proposed done_when for it")
            continue
        done_when[iteration_id] = proposed[iteration_id]
        variant = variants.get(iteration_id) or {}
        if "summary" in variant:
            summary = variant["summary"]
        for target, variant_source in (variant.get("files") or {}).items():
            if target in overridden:
                problems.append(f"--approve {iteration_id} and --approve {overridden[target]} both replace {target}")
            elif not (source / variant_source).is_file():
                problems.append(f"approved variant file {variant_source} is missing")
            elif target == PROGRESS_BLOCK_FILE_NAME:
                progress_block = variant_source
            else:
                file_sources[target] = variant_source
            overridden[target] = iteration_id
    return InstallPlan(file_sources, progress_block, done_when, summary, problems)


def replace_once(text: str, old: str, new: str, start: int, end: int) -> str | None:
    position = text.find(old, start, end)
    return None if position < 0 else text[:position] + new + text[position + len(old) :]


def iteration_span(text: str, iteration_id: str) -> tuple[int, int] | None:
    """Character span of one iteration object: from its "id" line to the next "id" key."""
    match = re.search(rf'"id": {re.escape(json.dumps(iteration_id))}[,\n]', text)
    if match is None:
        return None
    following = re.compile(r'"id": ').search(text, match.end())
    return match.end(), following.start() if following else len(text)


def updated_roadmap(roadmap_path: Path, done_when: dict[str, str], summary: str | None) -> RoadmapUpdate:
    """Patches only the summary and done_when values in the original text, so the file keeps its layout."""
    original_text = roadmap_path.read_text()
    roadmap = json.loads(original_text)
    iterations = {str(iteration.get("id")): iteration for iteration in roadmap.get("iterations") or []}
    problems = []
    text = original_text
    for iteration_id, sentence in done_when.items():
        iteration = iterations.get(iteration_id)
        if iteration is None:
            problems.append(f"roadmap-additions names iteration {iteration_id}, which roadmap.json does not have")
            continue
        if iteration.get("done_when") == sentence:
            continue
        if iteration.get("done_when") is not None:
            problems.append(f"iteration {iteration_id} already has another done_when; change it only with a decision")
            continue
        span = iteration_span(text, iteration_id)
        patched = replace_once(text, '"done_when": null', f'"done_when": {json.dumps(sentence, ensure_ascii=False)}', *span) if span else None
        if patched is None:
            problems.append(f"iteration {iteration_id}: could not find its done_when in the text")
            continue
        iteration["done_when"] = sentence
        text = patched
    if summary is not None and summary != roadmap.get("summary"):
        old_value = f'"summary": {json.dumps(roadmap.get("summary"), ensure_ascii=False)}'
        patched = replace_once(text, old_value, f'"summary": {json.dumps(summary, ensure_ascii=False)}', 0, len(text))
        if patched is None:
            problems.append("could not find the summary in roadmap.json text")
        else:
            roadmap["summary"] = summary
            text = patched
    if not problems and json.loads(text) != roadmap:
        problems.append("patched roadmap.json does not parse to the intended content")
    return RoadmapUpdate(text, problems)


def progress_text(progress_path: Path, block: str) -> str:
    current = progress_path.read_text() if progress_path.is_file() else ""
    heading = block.splitlines()[0] if block.strip() else ""
    if not heading or heading in current.splitlines():
        return current
    separator = "" if current.endswith("\n\n") or not current else ("\n" if current.endswith("\n") else "\n\n")
    return current + separator + block


def agent_author_environment(root: Path | None = None) -> dict[str, str]:
    """An agent commit is authored by the agent identity (as the harness CLI and the Stop hook do); the committer stays the repo's user.

    An override that names the repo's own identity would undo that, so it is ignored with a warning.
    """
    name = (os.environ.get(AGENT_AUTHOR_NAME_ENV) or "").strip() or DEFAULT_AGENT_AUTHOR_NAME
    email = (os.environ.get(AGENT_AUTHOR_EMAIL_ENV) or "").strip() or DEFAULT_AGENT_AUTHOR_EMAIL
    if root is not None and (name, email) != (DEFAULT_AGENT_AUTHOR_NAME, DEFAULT_AGENT_AUTHOR_EMAIL):
        repo_name, repo_email = (run_git(root, "config", "--get", key).stdout.strip() for key in ("user.name", "user.email"))
        if (repo_name and name.casefold() == repo_name.casefold()) or (repo_email and email.casefold() == repo_email.casefold()):
            print(f"apply_dossier: {AGENT_AUTHOR_NAME_ENV}/{AGENT_AUTHOR_EMAIL_ENV} names the repo's own identity; the agent author is used instead", file=sys.stderr)
            name, email = DEFAULT_AGENT_AUTHOR_NAME, DEFAULT_AGENT_AUTHOR_EMAIL
    return {**os.environ, "GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email}


def run_git(root: Path, *arguments: str, environment: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(root), *arguments], capture_output=True, text=True, timeout=GIT_TIMEOUT_SECONDS, check=False, env=environment)


def dirty_module_paths(root: Path, module: str) -> list[str] | None:
    """Module-relative paths with uncommitted changes, or None when the root is not a git repo."""
    if run_git(root, "rev-parse", "--git-dir").returncode != 0:
        return None
    status = run_git(root, "status", "--porcelain=v1", "--untracked-files=all", "--no-renames", "--", f"modules/{module}")
    prefix = f"modules/{module}/"
    return sorted(line[3:].strip().strip('"').removeprefix(prefix) for line in status.stdout.splitlines() if line.strip())


def apply_module(
    source: Path, root: Path, module: str, dry_run: bool, approved: list[str], draft: Path, expected_draft_hash: str | None = None
) -> ApplyResult:
    module_dir = root / "modules" / module
    result = ApplyResult()
    result.problems.extend(draft_problems(source, draft, expected_draft_hash))
    dirty = dirty_module_paths(root, module)
    result.problems.extend(f"modules/{module}/{relative} has uncommitted changes; commit or clear them first" for relative in dirty or [])
    result.problems.extend(drift_problems(source, module_dir))
    migrated_path = module_dir / DOMAIN_FOLDER / MIGRATED_KNOWLEDGE_NAME
    result.problems.extend(claim_problems(source, migrated_path))
    additions_path = source / ADDITIONS_FILE_NAME
    additions = json.loads(additions_path.read_text()) if additions_path.is_file() else {}
    plan = install_plan(source, additions, approved)
    result.problems.extend(plan.problems)
    roadmap_update = updated_roadmap(module_dir / ROADMAP_FILE_NAME, plan.done_when, plan.summary)
    result.problems.extend(roadmap_update.problems)
    if result.problems or dry_run:
        return result

    def record(relative: str) -> None:
        target = module_dir / relative
        result.changed_paths.append(relative)
        result.written_sha256[relative] = sha256_of(target) if target.is_file() else None

    for target_relative, source_relative in sorted(plan.file_sources.items()):
        (module_dir / target_relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / source_relative, module_dir / target_relative)
        record(target_relative)
    if migrated_path.is_file() and f"{DOMAIN_FOLDER}/{MIGRATED_KNOWLEDGE_NAME}" not in plan.file_sources:
        migrated_path.unlink()
        record(f"{DOMAIN_FOLDER}/{MIGRATED_KNOWLEDGE_NAME}")
    (module_dir / ROADMAP_FILE_NAME).write_text(roadmap_update.text)
    record(ROADMAP_FILE_NAME)
    if plan.progress_block is not None:
        progress_path = module_dir / PROGRESS_FILE_NAME
        new_progress = progress_text(progress_path, (source / plan.progress_block).read_text())
        if not progress_path.is_file() or new_progress != progress_path.read_text():
            progress_path.write_text(new_progress)
            record(PROGRESS_FILE_NAME)
    frozen = read_draft(draft)
    result.problems.extend(
        f"{target_relative} as written differs from the frozen draft"
        for target_relative, source_relative in plan.file_sources.items()
        if result.written_sha256.get(target_relative) != frozen.get(source_relative)
    )
    result.changed_paths.sort()
    result.applied = not result.problems
    return result


@contextmanager
def memory_lock(root: Path) -> Iterator[None]:
    """The same flock on <root>/.lock that the harness CLI takes, so no record lands mid-commit."""
    with open(root / LOCK_FILE_NAME, "w") as lock_handle:
        fcntl.flock(lock_handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock_handle, fcntl.LOCK_UN)


def unchanged_since_write(root: Path, module: str, result: ApplyResult) -> list[str]:
    """Problems if another writer touched the module between the apply and the commit."""
    module_dir = root / "modules" / module
    problems = [
        f"modules/{module}/{relative} changed after the install wrote it"
        for relative, digest in result.written_sha256.items()
        if (sha256_of(module_dir / relative) if (module_dir / relative).is_file() else None) != digest
    ]
    dirty = dirty_module_paths(root, module) or []
    problems.extend(f"modules/{module}/{relative} has changes the install did not make" for relative in dirty if relative not in result.written_sha256)
    return problems


def restore_module(root: Path, module: str, result: ApplyResult) -> None:
    """Undoes the install's own writes, only where the file still holds what the install wrote."""
    module_dir = root / "modules" / module
    for relative, digest in result.written_sha256.items():
        target = module_dir / relative
        current = sha256_of(target) if target.is_file() else None
        if current != digest:
            continue
        repo_path = f"modules/{module}/{relative}"
        run_git(root, "reset", "-q", "--", repo_path)
        if run_git(root, "cat-file", "-e", f"HEAD:{repo_path}").returncode == 0:
            run_git(root, "checkout", "-q", "HEAD", "--", repo_path)
        elif target.is_file():
            target.unlink()


def commit_paths(root: Path, module: str, result: ApplyResult, why: str) -> list[str]:
    """Stages and commits exactly the install's paths; returns problems, empty on success."""
    problems = unchanged_since_write(root, module, result)
    if problems:
        return problems
    repo_paths = [f"modules/{module}/{relative}" for relative in result.changed_paths]
    message = "\n".join(
        [
            f"{module}: dossier-init — dossier, domain topics, roadmap summary and done_when",
            "",
            why,
            "",
            f"Module: {module}",
            f"Job: {os.environ.get('HARNESS_JOB') or UNSPECIFIED_JOB}",
        ]
    )
    added = run_git(root, "add", "-A", "--", *repo_paths)
    committed = run_git(root, "commit", "-q", "-m", message, "--", *repo_paths, environment=agent_author_environment(root)) if added.returncode == 0 else added
    if committed.returncode != 0:
        restore_module(root, module, result)
        return [f"git commit failed, module restored: {committed.stderr.strip() or committed.stdout.strip()}"]
    shown = run_git(root, "show", "--name-only", "--no-renames", "--format=", "HEAD")
    landed = sorted(line for line in shown.stdout.splitlines() if line)
    return [] if landed == sorted(repo_paths) else [f"the commit holds {landed}, expected {sorted(repo_paths)}"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="apply_dossier", description=__doc__.split("\n\n")[0])
    parser.add_argument("--source", required=True, type=Path, help="the dossier-init output: <out>/modules/<m>")
    parser.add_argument("--root", type=Path, help="the migrated memory root")
    parser.add_argument("--module")
    parser.add_argument("--draft", type=Path, help=f"the frozen {DRAFT_FILE_NAME} of the source")
    parser.add_argument("--expect-draft-hash", help=f"refuse unless {DRAFT_FILE_NAME} has this sha256")
    parser.add_argument("--dry-run", action="store_true", help="check only; write nothing")
    parser.add_argument("--approve", action="append", default=[], metavar="ITERATION", help="also write this iteration's proposed done_when and approved variant")
    parser.add_argument("--commit", action="store_true", help="commit exactly the written paths under the memory repo lock")
    parser.add_argument("--why", help="the commit's why; required with --commit")
    parser.add_argument("--write-pins", action="store_true", help="record the target's current files and summary in the source")
    parser.add_argument("--write-draft", action="store_true", help=f"freeze the source into {DRAFT_FILE_NAME} and print its sha256")
    return parser


def main(argv: list[str]) -> int:
    args = build_parser().parse_args(argv)
    if args.write_draft:
        if args.draft is None:
            print("apply_dossier: --write-draft needs --draft", file=sys.stderr)
            return EXIT_USAGE
        args.draft.parent.mkdir(parents=True, exist_ok=True)
        print(f"{write_draft(args.source, args.draft)}  {args.draft}")
        return 0
    if args.root is None or args.module is None:
        print("apply_dossier: --root and --module are required", file=sys.stderr)
        return EXIT_USAGE
    target_refusals = target_problems(args.root, args.module)
    for problem in target_refusals:
        print(f"REFUSED {problem}")
    if target_refusals:
        return EXIT_TARGET_MISSING
    if args.write_pins:
        print(f"wrote {write_pins(args.source, args.root, args.module)}")
        return 0
    if args.draft is None:
        print(f"apply_dossier: --draft <{DRAFT_FILE_NAME}> is required", file=sys.stderr)
        return EXIT_USAGE
    if args.commit and not (args.why or "").strip():
        print("apply_dossier: --commit needs --why", file=sys.stderr)
        return EXIT_USAGE
    if args.commit and not args.dry_run:
        with memory_lock(args.root):
            result = apply_module(args.source, args.root, args.module, False, args.approve, args.draft, args.expect_draft_hash)
            if result.applied:
                result.problems.extend(commit_paths(args.root, args.module, result, args.why))
            elif result.written_sha256:
                restore_module(args.root, args.module, result)
    else:
        result = apply_module(args.source, args.root, args.module, args.dry_run, args.approve, args.draft, args.expect_draft_hash)
    for problem in result.problems:
        print(f"REFUSED {problem}")
    for relative in result.changed_paths:
        print(f"changed modules/{args.module}/{relative}")
    if result.problems:
        return EXIT_REFUSED
    print("dry run: nothing written" if args.dry_run else f"applied to modules/{args.module}" + (" and committed" if args.commit else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
