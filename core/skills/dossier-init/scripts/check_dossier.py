#!/usr/bin/env python3
"""Checks a module's dossier and domain folder for what the frontmatter hook does not check (STANDARD 6.8, 6.9).

Checks: each knowledge anchor once and the set equal to the claims file; claim lines verbatim; K-links resolve;
each topic ends with a Sources line; INDEX lists every file; code claims pin a SHA; cited record ids exist.

Which files count as code is the project's: the `code_extensions` value in the Values section of the profile beside
this skill's SKILL.md, else a broad list of common source extensions, because STANDARD 6.9 holds a code claim to a SHA
in every project, whatever its stack.

Usage: check_dossier.py --root <memory root> --module <m> [--claims-from <migrated-knowledge.md | knowledge.jsonl>]
       [--repo <git repo>] [--code-extensions <ext,ext,...>]
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

HARNESS_FOLDER_LEVELS_UP = 4  # harness/core/skills/dossier-init/scripts/check_dossier.py
sys.path.insert(0, str(Path(__file__).resolve().parents[HARNESS_FOLDER_LEVELS_UP] / "bin"))
from project_profiles import project_locations  # noqa: E402

DOMAIN_FOLDER = "domain"
DOMAIN_INDEX_NAME = "INDEX.md"
DOSSIER_FILE_NAME = "dossier.md"
ROADMAP_FILE_NAME = "roadmap.json"
SOURCES_PREFIX = "Sources:"
FRONTMATTER_FENCE = "---"
GIT_TIMEOUT_SECONDS = 30

CLAIM_ANCHOR = re.compile(r'<a id="(K-[0-9]+)"></a>')
ANCHOR_LINK = re.compile(r"\]\(([^)#\s]*)#(K-[0-9]+)\)")
PROFILE_PATH = Path(__file__).resolve().parents[1] / "profile.md"
PROFILE_VALUES_HEADING = "## Values"
CODE_EXTENSIONS_KEY = "code_extensions"
DEFAULT_CODE_EXTENSIONS = (
    "py", "ts", "tsx", "js", "jsx", "mjs", "go", "rs", "java", "kt", "scala", "rb", "php", "cs", "swift",
    "c", "cc", "cpp", "h", "hpp", "sql", "sh",
)
PINNED_SHA = re.compile(r"(?<![0-9A-Za-z])(?=[0-9a-f]*[a-f])(?=[0-9a-f]*[0-9])[0-9a-f]{7,40}(?![0-9A-Za-z])")
MEMORY_FOLDER_NAME = project_locations(Path.home()).memory_dir.name
DECISION_ID = re.compile(r"\bD-(?:T|P|CTO|CEO)-[0-9]{4}\b")
QUESTION_ID = re.compile(r"\bQ-[a-z][a-z0-9-]*-[0-9]{4}\b")


def memory_sha_pattern(memory_folder_name: str) -> re.Pattern[str]:
    """A SHA written right after the memory folder's name names the memory repo, not code."""
    return re.compile(rf"{re.escape(memory_folder_name)}[ `]{{1,3}}([0-9a-f]{{7,40}})(?![0-9A-Za-z])")


MEMORY_SHA = memory_sha_pattern(MEMORY_FOLDER_NAME)


def parse_extensions(text: str) -> tuple[str, ...]:
    """`ts, .tsx sql` → ("ts", "tsx", "sql"); an empty text turns the pin check off."""
    return tuple(word.lstrip(".") for word in re.split(r"[\s,`]+", text) if word.strip(".`"))


def profile_code_extensions(profile_path: Path) -> tuple[str, ...] | None:
    """The profile's `code_extensions` value, or None when the profile or the value is absent."""
    if not profile_path.is_file():
        return None
    in_values = False
    for line in profile_path.read_text().splitlines():
        if line.startswith("## "):
            in_values = line.strip() == PROFILE_VALUES_HEADING
            continue
        match = re.match(rf"^\s*-?\s*`?{CODE_EXTENSIONS_KEY}`?\s*:(.*)$", line) if in_values else None
        if match:
            return parse_extensions(match.group(1))
    return None


def code_path_pattern(extensions: tuple[str, ...]) -> re.Pattern[str] | None:
    """A file path ending in one of the extensions; None when there are none, so nothing counts as code."""
    if not extensions:
        return None
    return re.compile(rf"[\w./-]*\w\.(?:{'|'.join(re.escape(extension) for extension in extensions)})\b")


@dataclass
class CheckResult:
    """One named check and the problems it found; no problems means it passed."""

    name: str
    problems: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ExpectedClaims:
    """Claim ids a module must hold, and the exact line of each when the source gives one."""

    source: Path
    ids: list[str]
    lines: dict[str, str]


def domain_files(module_dir: Path) -> list[Path]:
    domain = module_dir / DOMAIN_FOLDER
    return sorted(path for path in domain.rglob("*.md") if path.is_file() and not path.name.startswith("."))


def topic_files(module_dir: Path) -> list[Path]:
    return [path for path in domain_files(module_dir) if path.name != DOMAIN_INDEX_NAME]


def prose_files(module_dir: Path) -> list[Path]:
    dossier = module_dir / DOSSIER_FILE_NAME
    return ([dossier] if dossier.is_file() else []) + domain_files(module_dir)


def body_lines(path: Path) -> list[str]:
    """The file's lines without its YAML frontmatter."""
    lines = path.read_text().splitlines()
    if lines and lines[0].strip() == FRONTMATTER_FENCE:
        closing = next((index for index in range(1, len(lines)) if lines[index].strip() == FRONTMATTER_FENCE), None)
        if closing is not None:
            return lines[closing + 1 :]
    return lines


def claim_lines(text: str) -> dict[str, str]:
    return {match.group(1): line for line in text.splitlines() for match in [CLAIM_ANCHOR.search(line)] if match}


def load_expected_claims(claims_path: Path) -> ExpectedClaims:
    if claims_path.suffix == ".jsonl":
        ids = []
        for line in claims_path.read_text().splitlines():
            if line.strip():
                claim_id = json.loads(line).get("id")
                if claim_id and claim_id not in ids:
                    ids.append(claim_id)
        return ExpectedClaims(claims_path, ids, {})
    lines = claim_lines(claims_path.read_text())
    return ExpectedClaims(claims_path, list(lines), lines)


def anchors_in_module(module_dir: Path) -> dict[str, list[Path]]:
    anchors: dict[str, list[Path]] = {}
    for path in topic_files(module_dir):
        for claim_id in CLAIM_ANCHOR.findall(path.read_text()):
            anchors.setdefault(claim_id, []).append(path)
    return anchors


def check_anchors(module_dir: Path, expected: ExpectedClaims | None) -> CheckResult:
    result = CheckResult("anchors")
    anchors = anchors_in_module(module_dir)
    for claim_id, paths in sorted(anchors.items()):
        if len(paths) > 1:
            result.problems.append(f"{claim_id} appears {len(paths)} times: {', '.join(path.name for path in paths)}")
    if expected is not None:
        result.problems.extend(f"{claim_id} is missing from the domain folder" for claim_id in expected.ids if claim_id not in anchors)
        result.problems.extend(
            f"{claim_id} is not in {expected.source.name}" for claim_id in sorted(anchors) if claim_id not in expected.ids
        )
    return result


def check_claim_text(module_dir: Path, expected: ExpectedClaims | None) -> CheckResult:
    result = CheckResult("claim text")
    if expected is None or not expected.lines:
        return result
    for path in topic_files(module_dir):
        for claim_id, line in claim_lines(path.read_text()).items():
            if claim_id in expected.lines and line != expected.lines[claim_id]:
                result.problems.append(f"{claim_id} in {path.name} differs from {expected.source.name}")
    return result


def check_anchor_links(module_dir: Path) -> CheckResult:
    result = CheckResult("anchor links")
    for path in prose_files(module_dir):
        for target_name, claim_id in ANCHOR_LINK.findall(path.read_text()):
            target = (path.parent / target_name) if target_name else path
            if not target.is_file() or claim_id not in CLAIM_ANCHOR.findall(target.read_text()):
                result.problems.append(f"{path.name} links {target_name or path.name}#{claim_id}, which does not resolve")
    return result


def check_sources_line(module_dir: Path) -> CheckResult:
    result = CheckResult("sources line")
    for path in topic_files(module_dir):
        non_empty = [line for line in path.read_text().splitlines() if line.strip()]
        if not non_empty or not non_empty[-1].startswith(SOURCES_PREFIX):
            result.problems.append(f"{path.name} does not end with a '{SOURCES_PREFIX}' line")
    return result


def check_index_lists_files(module_dir: Path) -> CheckResult:
    result = CheckResult("index lists files")
    index = module_dir / DOMAIN_FOLDER / DOMAIN_INDEX_NAME
    if not index.is_file():
        result.problems.append(f"{DOMAIN_INDEX_NAME} is missing")
        return result
    index_text = index.read_text()
    domain = module_dir / DOMAIN_FOLDER
    for path in topic_files(module_dir):
        relative = path.relative_to(domain).as_posix()
        if f"]({relative})" not in index_text:
            result.problems.append(f"{relative} is not linked from {DOMAIN_INDEX_NAME}")
    return result


def sha_is_known(repo: Path, sha: str) -> bool:
    completed = subprocess.run(
        ["git", "-C", str(repo), "cat-file", "-e", f"{sha}^{{commit}}"],
        capture_output=True,
        timeout=GIT_TIMEOUT_SECONDS,
        check=False,
    )
    return completed.returncode == 0


def check_code_claims(module_dir: Path, repo: Path | None, code_path: re.Pattern[str] | None) -> CheckResult:
    """A line naming a source file must pin a repo SHA; with a repo, a SHA in our own prose must exist there.

    A SHA right after the memory folder's name names the memory repo, so it neither pins code nor is looked up in the repo.
    """
    result = CheckResult("code claims pin a sha")
    if code_path is None:
        return result
    for path in prose_files(module_dir):
        for line in body_lines(path):
            code_paths = code_path.findall(line)
            if not code_paths:
                continue
            memory_shas = set(MEMORY_SHA.findall(line))
            pinned = [sha for sha in PINNED_SHA.findall(line) if sha not in memory_shas]
            if not pinned:
                result.problems.append(f"{path.name}: names {code_paths[0]} with no SHA: {line.strip()[:120]}")
            elif repo is not None and not CLAIM_ANCHOR.search(line):
                result.problems.extend(
                    f"{path.name}: SHA {sha} is not a commit in {repo}" for sha in pinned if not sha_is_known(repo, sha)
                )
    return result


@dataclass(frozen=True)
class FeatureIndex:
    """The module's feature ids and the pattern that finds a feature id in prose."""

    ids: set[str]
    pattern: re.Pattern[str] | None


def feature_index(module_dir: Path) -> FeatureIndex:
    roadmap_path = module_dir / ROADMAP_FILE_NAME
    if not roadmap_path.is_file():
        return FeatureIndex(set(), None)
    roadmap = json.loads(roadmap_path.read_text())
    prefix = roadmap.get("feature_prefix")
    pattern = re.compile(rf"\b{re.escape(prefix)}-[0-9]{{3}}\b") if prefix else None
    return FeatureIndex({str(feature.get("id")) for feature in roadmap.get("features") or []}, pattern)


def record_exists(root: Path, record_id: str) -> bool:
    if record_id.startswith("D-"):
        return (root / "decisions" / f"{record_id}.md").is_file()
    return any((root / "inbox").rglob(f"{record_id}.md"))


def check_record_ids(root: Path, module_dir: Path) -> CheckResult:
    result = CheckResult("record ids")
    features = feature_index(module_dir)
    for path in prose_files(module_dir):
        text = path.read_text()
        for record_id in sorted(set(DECISION_ID.findall(text)) | set(QUESTION_ID.findall(text))):
            if not record_exists(root, record_id):
                result.problems.append(f"{path.name} cites {record_id}, which does not exist")
        if features.pattern is not None:
            for feature_id in sorted(set(features.pattern.findall(text)) - features.ids):
                result.problems.append(f"{path.name} cites {feature_id}, which is not in {ROADMAP_FILE_NAME}")
    return result


def check_module(
    root: Path, module: str, claims_from: Path | None, repo: Path | None, code_extensions: tuple[str, ...]
) -> list[CheckResult]:
    module_dir = root / "modules" / module
    expected = load_expected_claims(claims_from) if claims_from is not None else None
    return [
        check_anchors(module_dir, expected),
        check_claim_text(module_dir, expected),
        check_anchor_links(module_dir),
        check_sources_line(module_dir),
        check_index_lists_files(module_dir),
        check_code_claims(module_dir, repo, code_path_pattern(code_extensions)),
        check_record_ids(root, module_dir),
    ]


def anchor_count(root: Path, module: str) -> int:
    return sum(len(paths) for paths in anchors_in_module(root / "modules" / module).values())


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="check_dossier", description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", required=True, type=Path, help="the memory root (the project's memory folder or a copy)")
    parser.add_argument("--module", required=True)
    parser.add_argument("--claims-from", type=Path, help="migrated-knowledge.md (ids and exact lines) or a knowledge.jsonl (ids)")
    parser.add_argument("--repo", type=Path, help="git repo in which each SHA our prose pins must exist")
    parser.add_argument(
        "--code-extensions",
        type=parse_extensions,
        help="file extensions that make a line a code claim, comma-separated; empty turns the pin check off "
        "(default: the profile's code_extensions, else common source extensions)",
    )
    return parser


def main(argv: list[str]) -> int:
    args = build_parser().parse_args(argv)
    module_dir = args.root / "modules" / args.module
    if not module_dir.is_dir():
        print(f"check_dossier: no module folder {module_dir}", file=sys.stderr)
        return 1
    code_extensions = args.code_extensions
    if code_extensions is None:
        code_extensions = profile_code_extensions(PROFILE_PATH)
    if code_extensions is None:
        code_extensions = DEFAULT_CODE_EXTENSIONS
    results = check_module(args.root, args.module, args.claims_from, args.repo, code_extensions)
    for check in results:
        print(f"{'PASS' if not check.problems else 'FAIL'} {check.name}")
        for problem in check.problems:
            print(f"    {problem}")
    print(f"anchors: {anchor_count(args.root, args.module)} in modules/{args.module}/domain")
    return 0 if all(not check.problems for check in results) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
