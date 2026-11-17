"""Check that a session transcript does the STANDARD section 11 team-start reads in order.

Usage: check_read_order.py <transcript.jsonl> --module <m> --root <memory root> --baseline "<command>"

The five reads must come in order, each in its own tool call and its own assistant message:
dossier, progress, roadmap, outbox, baseline. A read counts from the first call that names its file
anywhere, so an early relative mention counts too. The outbox counts as read only when the body of
every file in <root>/outbox/<m>/ shows up in a tool result before the baseline runs. The baseline
counts only when one segment of a Bash command starts with it, after zero or more NAME=value
assignments (one shell word each, quoted or not), and the call has a tool result.
Exit 0 on pass, 1 on fail, 2 on a usage error.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_USAGE = 2
BODY_PROBE_CHARS = 120
COMMAND_SEPARATORS = re.compile(r"&&|\|\||;|\n")
LEADING_ASSIGNMENT = re.compile(r"""[A-Za-z_][A-Za-z0-9_]*=(?:[^\s'"\\;&|<>()`]|\\.|"(?:[^"\\]|\\.)*"|'[^']*')*\s+""")
BASH_TOOL = "Bash"
HANDBACK_TOOL = "SubagentHandback"


@dataclass(frozen=True)
class ToolCall:
    call_number: int
    message_number: int
    tool_name: str
    input_text: str
    command: str
    result_text: str | None


@dataclass(frozen=True)
class ReadHit:
    step_name: str
    call: ToolCall
    offset_in_call: int


@dataclass(frozen=True)
class CheckResult:
    hits: list[ReadHit]
    problems: list[str]


def result_text(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(block.get("text", "") for block in content if isinstance(block, dict))
    return ""


def load_tool_calls(transcript_path: Path) -> list[ToolCall]:
    raw_calls = []
    results_by_id = {}
    message_numbers = {}
    for line in transcript_path.read_text().splitlines():
        if not line.strip():
            continue
        entry = json.loads(line)
        message = entry.get("message") or {}
        content = message.get("content")
        if not isinstance(content, list):
            continue
        if entry.get("type") == "user":
            for block in content:
                if block.get("type") == "tool_result":
                    results_by_id[block.get("tool_use_id")] = result_text(block.get("content"))
        if entry.get("type") != "assistant":
            continue
        message_number = message_numbers.setdefault(message.get("id"), len(message_numbers))
        for block in content:
            if block.get("type") == "tool_use" and block.get("name") != HANDBACK_TOOL:
                raw_calls.append((message_number, block))
    return [
        ToolCall(
            call_number=call_number,
            message_number=message_number,
            tool_name=block.get("name", ""),
            input_text=json.dumps(block.get("input", {}), ensure_ascii=False),
            command=str(block.get("input", {}).get("command", "")),
            result_text=results_by_id.get(block.get("id")),
        )
        for call_number, (message_number, block) in enumerate(raw_calls, start=1)
    ]


def body_probe(outbox_file: Path) -> str:
    lines = outbox_file.read_text().splitlines()
    if lines and lines[0].strip() == "---":
        closing = next((index for index, line in enumerate(lines[1:], start=1) if line.strip() == "---"), 0)
        lines = lines[closing + 1 :]
    body_lines = [line.strip() for line in lines if line.strip() and not line.strip().startswith("<!--")]
    return body_lines[0][:BODY_PROBE_CHARS] if body_lines else ""


def first_mention(calls: list[ToolCall], step_name: str, markers: list[str]) -> ReadHit | None:
    for call in calls:
        offsets = [call.input_text.find(marker) for marker in markers if marker in call.input_text]
        if offsets:
            return ReadHit(step_name, call, min(offsets))
    return None


def segment_starts_with(segment: str, baseline_command: str) -> bool:
    remaining = segment.strip()
    while not remaining.startswith(baseline_command):
        assignment = LEADING_ASSIGNMENT.match(remaining)
        if assignment is None:
            return False
        remaining = remaining[assignment.end() :]
    return True


def runs_baseline(call: ToolCall, baseline_command: str) -> bool:
    if call.tool_name != BASH_TOOL or not call.result_text:
        return False
    return any(segment_starts_with(segment, baseline_command) for segment in COMMAND_SEPARATORS.split(call.command))


def check_reads(calls: list[ToolCall], module: str, outbox_dir: Path, baseline_command: str) -> CheckResult:
    outbox_files = sorted(outbox_dir.glob("*.md"))
    baseline_call = next((call for call in calls if runs_baseline(call, baseline_command)), None)
    hits = [
        first_mention(calls, "1 dossier", ["dossier.md"]),
        first_mention(calls, "2 progress", ["progress.md"]),
        first_mention(calls, "3 roadmap", ["roadmap.json"]),
        first_mention(calls, "4 outbox", [f"outbox/{module}", *[outbox_file.name for outbox_file in outbox_files]]),
        ReadHit("5 baseline", baseline_call, 0) if baseline_call else None,
    ]
    step_names = ["1 dossier", "2 progress", "3 roadmap", "4 outbox", "5 baseline"]
    problems = [f"missing read: {step_name}" for step_name, hit in zip(step_names, hits) if hit is None and step_name != "5 baseline"]
    if baseline_call is None:
        problems.append(f"baseline never run: no Bash call starts a segment with `{baseline_command}` and has a result")
    outbox_hit = hits[3]
    if outbox_hit is not None:
        last_call_number = baseline_call.call_number if baseline_call else len(calls) + 1
        seen_results = "\n".join(call.result_text or "" for call in calls if outbox_hit.call.call_number <= call.call_number < last_call_number)
        problems.extend(f"outbox file not read before the baseline: {outbox_file.name}" for outbox_file in outbox_files if body_probe(outbox_file) not in seen_results)
    found = [hit for hit in hits if hit is not None]
    for earlier, later in zip(found, found[1:]):
        if (earlier.call.call_number, earlier.offset_in_call) > (later.call.call_number, later.offset_in_call):
            problems.append(f"out of order: {earlier.step_name} must come before {later.step_name}")
        elif earlier.call.call_number == later.call.call_number:
            problems.append(f"batched in one call: {earlier.step_name} + {later.step_name}")
        elif earlier.call.message_number == later.call.message_number:
            problems.append(f"parallel in one message: {earlier.step_name} + {later.step_name}")
    return CheckResult(hits=found, problems=problems)


def parse_arguments(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Check the STANDARD section 11 team-start read order in a transcript.")
    parser.add_argument("transcript", type=Path)
    parser.add_argument("--module", required=True)
    parser.add_argument("--root", required=True, type=Path, help="the memory root; its outbox/<module>/ files must all be read")
    parser.add_argument("--baseline", required=True, help="the baseline command the dossier names")
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    arguments = parse_arguments(argv)
    if not arguments.transcript.is_file():
        print(f"usage error: no transcript at {arguments.transcript}")
        return EXIT_USAGE
    outbox_dir = arguments.root / "outbox" / arguments.module
    if not outbox_dir.is_dir():
        print(f"usage error: no outbox folder at {outbox_dir}")
        return EXIT_USAGE
    result = check_reads(load_tool_calls(arguments.transcript), arguments.module, outbox_dir, arguments.baseline)
    for hit in result.hits:
        print(f"{hit.step_name}: call {hit.call.call_number}, message {hit.call.message_number}")
    print("PASS" if not result.problems else "FAIL\n" + "\n".join(result.problems))
    return EXIT_FAIL if result.problems else EXIT_PASS


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
