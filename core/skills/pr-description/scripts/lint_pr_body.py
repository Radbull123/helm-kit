#!/usr/bin/env python3
"""Lint a PR body for references a reviewer cannot follow.

Reads the body from stdin (or a file path arg) and reports every match with its
line number and a replacement strategy. Exits 0 when the body is clean, 1 on any
match, 2 when the profile cannot be read.

Why two sets of patterns: workstation paths, `file://` links and internal
test-case labels are dead for any reviewer in any project, so they are built in.
Which directories are local-only, and which text a project forbids in a PR body
(a generation footer, for one), are the project's own choices, so they are read
from the **Local-only paths** section of the skill's profile.

Profile format, inside `## Local-only paths`, one bullet per rule:
    - `scratch/<TICKET>/` - a local-only directory: the text before the first `<`
      must end in `/`, and everything under it is flagged
    - forbidden text: `<python regex>` - a line or phrase the body must not carry

Usage:
    cat /tmp/pr-body.md | python3 lint_pr_body.py
    python3 lint_pr_body.py /tmp/pr-body.md
    python3 lint_pr_body.py --profile path/to/profile.md /tmp/pr-body.md

Without `--profile` it reads `profile.md` beside the skill's SKILL.md, if that
file exists. It can also run from a PreToolUse hook on `gh pr create/edit`.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

PROFILE_SECTION = "Local-only paths"
FORBIDDEN_TEXT_PREFIX = "forbidden text:"
DEFAULT_PROFILE_PATH = Path(__file__).resolve().parents[1] / "profile.md"

BULLET = re.compile(r"^\s*[-*]\s+(.*)$")
CODE_SPAN = re.compile(r"`([^`]+)`")
FORBIDDEN_RULE = re.compile(r"^forbidden text:\s*`([^`]+)`\s*(?:[-–—]\s*(.*))?$")
DIRECTORY_NAME = re.compile(r"^[A-Za-z0-9_.][A-Za-z0-9_./-]*/$")
SECTION_HEADING = re.compile(r"^##\s+(.*?)\s*$")


class ProfileError(Exception):
    """The profile names a rule the script cannot apply."""


@dataclass(frozen=True)
class AntiPattern:
    name: str
    pattern: re.Pattern[str]
    reason: str
    replacement: str


BUILT_IN_PATTERNS: list[AntiPattern] = [
    AntiPattern(
        name="raw /Users/ path in markdown link",
        pattern=re.compile(r"\]\(/Users/"),
        reason="GitHub renders this as a clickable link that 404s for everyone but the author.",
        replacement="drop the link or convert to a repo-relative GitHub blob URL; inline if local-only.",
    ),
    AntiPattern(
        name="~/ path in markdown link",
        pattern=re.compile(r"\]\(~/"),
        reason="shell expansion, not a URL — GitHub does not expand ~.",
        replacement="drop the link or inline the relevant content.",
    ),
    AntiPattern(
        name="file:// URL in markdown link",
        pattern=re.compile(r"\]\(file://"),
        reason="local-only protocol; browsers block it.",
        replacement="strip or replace with a real GitHub blob URL.",
    ),
    AntiPattern(
        name="internal test-case label without inline definition",
        pattern=re.compile(r"\b(?:run|execute|reproduce|see)\s+[A-Z][0-9]+(?:\s*[/,]\s*[A-Z][0-9]+)*\b"),
        reason="a label like A1 or B2 resolves only in a local test-case file the reviewer does not have.",
        replacement="inline the actual reproduction step (the command to run, the input to give, the output to look for).",
    ),
    AntiPattern(
        name="raw /Users/ path in prose",
        pattern=re.compile(r"(?<![A-Za-z0-9_])/Users/[A-Za-z0-9_]+/"),
        reason="absolute workstation path that has no meaning outside the author's machine.",
        replacement="rewrite as a repo-relative path or strip if local-only.",
    ),
    AntiPattern(
        name="raw home-anchored path in prose",
        pattern=re.compile(r"(?<![A-Za-z0-9_])~/[A-Za-z0-9_.-]+/"),
        reason="workstation-local; reviewers don't have the same layout.",
        replacement="strip or rewrite to be repo-relative.",
    ),
]


def section_lines(profile_text: str, title: str) -> list[str]:
    lines: list[str] = []
    inside = False
    for line in profile_text.splitlines():
        heading = SECTION_HEADING.match(line)
        if heading:
            inside = heading.group(1).lower() == title.lower()
            continue
        if inside:
            lines.append(line)
    return lines


def patterns_from_profile(profile_text: str) -> list[AntiPattern]:
    """Build the project's patterns from the profile's Local-only paths bullets."""
    directories: list[str] = []
    patterns: list[AntiPattern] = []
    for line in section_lines(profile_text, PROFILE_SECTION):
        bullet = BULLET.match(line)
        if not bullet:
            continue
        body = bullet.group(1).strip()
        if body.lower().startswith(FORBIDDEN_TEXT_PREFIX):
            rule = FORBIDDEN_RULE.match(body)
            if not rule:
                raise ProfileError(f"cannot read this rule in {PROFILE_SECTION}: {body!r}")
            try:
                compiled = re.compile(rule.group(1), flags=re.MULTILINE)
            except re.error as error:
                raise ProfileError(f"bad regex {rule.group(1)!r} in {PROFILE_SECTION}: {error}") from error
            patterns.append(
                AntiPattern(
                    name="text the project forbids in a PR body",
                    pattern=compiled,
                    reason=rule.group(2) or "the project's profile forbids this text in a PR body.",
                    replacement="strip it, or rewrite the sentence without it.",
                )
            )
            continue
        span = CODE_SPAN.search(body)
        if not span:
            continue
        directory = span.group(1).split("<", 1)[0]
        if DIRECTORY_NAME.match(directory):
            directories.append(directory)
    if directories:
        alternatives = "|".join(re.escape(directory) for directory in directories)
        patterns.append(
            AntiPattern(
                name="local-only directory reference",
                pattern=re.compile(rf"(?<![A-Za-z0-9_/.])(?:{alternatives})[A-Za-z0-9_/-]+"),
                reason="the profile lists this directory as local-only: reviewers cannot follow it.",
                replacement="inline the content the reviewer needs (root cause, steps, etc.) directly in the PR body.",
            )
        )
        patterns.append(
            AntiPattern(
                name="broken GitHub URL to local-only path",
                pattern=re.compile(rf"github\.com/[^/\s)]+/[^/\s)]+/blob/[^/\s)]+/(?:{alternatives})"),
                reason="these GitHub URLs 404 — the directory is not in the repo.",
                replacement="inline the content; do not link to a workstation-only doc.",
            )
        )
    return patterns


def load_patterns(profile_path: Path | None) -> tuple[list[AntiPattern], bool]:
    """The patterns to check, and whether a profile supplied any of them."""
    path = profile_path or DEFAULT_PROFILE_PATH
    if not path.is_file():
        if profile_path is not None:
            raise ProfileError(f"no profile at {path}")
        return list(BUILT_IN_PATTERNS), False
    profile_patterns = patterns_from_profile(path.read_text(encoding="utf-8"))
    return [*BUILT_IN_PATTERNS, *profile_patterns], True


@dataclass(frozen=True)
class Finding:
    line_number: int
    line_text: str
    matched_substring: str
    pattern: AntiPattern


def find_violations(body: str, patterns: list[AntiPattern]) -> list[Finding]:
    findings: list[Finding] = []
    for line_index, line in enumerate(body.splitlines(), start=1):
        for anti_pattern in patterns:
            for match in anti_pattern.pattern.finditer(line):
                findings.append(
                    Finding(
                        line_number=line_index,
                        line_text=line,
                        matched_substring=match.group(0),
                        pattern=anti_pattern,
                    )
                )
    return findings


def format_report(findings: list[Finding], profile_loaded: bool) -> str:
    if not findings:
        if profile_loaded:
            return "OK — no anti-pattern matches.\n"
        return (
            "OK — no anti-pattern matches. No profile was read, so only the built-in "
            "patterns ran; the project's local-only directories were not checked.\n"
        )

    lines = [f"FAIL — {len(findings)} anti-pattern match(es) in PR body:\n"]
    for finding in findings:
        lines.append(f"  L{finding.line_number}: {finding.pattern.name}")
        lines.append(f"    matched: {finding.matched_substring!r}")
        lines.append(f"    line:    {finding.line_text.strip()!r}")
        lines.append(f"    why:     {finding.pattern.reason}")
        lines.append(f"    fix:     {finding.pattern.replacement}")
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Lint a PR body for references a reviewer cannot follow.")
    parser.add_argument("body", nargs="?", default="-", help="path to the body; '-' or omitted reads stdin")
    parser.add_argument("--profile", type=Path, help="profile.md to read Local-only paths from")
    arguments = parser.parse_args(argv[1:])

    try:
        patterns, profile_loaded = load_patterns(arguments.profile)
    except ProfileError as error:
        sys.stderr.write(f"cannot lint: {error}\n")
        return 2

    if arguments.body not in {"-", "--"}:
        with open(arguments.body, encoding="utf-8") as body_file:
            body = body_file.read()
    else:
        body = sys.stdin.read()

    findings = find_violations(body, patterns)
    sys.stdout.write(format_report(findings, profile_loaded))
    return 0 if not findings else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
