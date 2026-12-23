#!/usr/bin/env python3
"""Check a relayed owner quote before Helm records it (helm-ritual relay step). `harness decide` calls
`typed_line_of_session` for a lead. Read-only. Installed at <project>/harness/bin/check_relay_quote.py with
live_guard.py beside it; Helm runs only that path, never a copy a lead names.

Usage: check_relay_quote.py <transcript.jsonl> <line> "<the owner's whole typed text>" [--question <Q-id|E-id>]

ACCEPTED only when the words are the whole text the owner typed on line <line> (1-based, counted by newlines only):
  - the transcript is a top-level session file `<profile>/projects/<folder>/<uuid>.jsonl` of one of the account's
    configured profiles (the project's profile folders; home from the account database, not $HOME), given by its
    plain path (no link, no `..`);
  - the line is a complete `user` entry of that session (sessionId equals the file stem), not isMeta, not a compaction
    summary, not a sidechain, origin exactly {"kind": "human"}, promptSource sdk, typed or queued, turnOrigin human or
    absent; its content is text and image blocks only (any tool_result or other block refuses);
  - typed text: each text block minus its pasted_content regions (a paste closes only on its own unique
    `</pasted_content id="…">`; an unclosed paste runs to the end; an id opened twice or a stray closer refuses the
    line). A block that holds any untrusted tag counts as no typed text at all, so text inside a wrapper can never close
    it early. Untrusted: a tag name with "-" or "_" that is not a record id (<Q-…>, <D-…>, <E-…>), a tag with
    attributes, or <channel>. That covers every platform wrapper seen (<system-reminder>, <cross-session-message>,
    <bash-stdout>, …) and unknown ones;
  - the words equal the whole typed text after NFC and whitespace folding (no case or look-alike folding), and the typed
    text is not a reply the model offered earlier: a button message or label, a question option, or a sendPrompt(…)
    string in any tool input (a click, not typing);
  - an earlier line holds a person's prompt of that session (a slash command counts): a chat's first prompt may be
    another session's `claude "<prompt>"`, which is stored as typed.
Binding: without --question, a line that names a question id, an escalation id or a rec tag, or holds approval-only
words, is REFUSED (bind it, or ask the owner). --question <Q-id|E-id> needs the line to name that id and no other question
or escalation id, with exactly one rec tag and words beyond them; the verdict then gives the statement form
`<the owner's words> → answers <id> (rec:<tag>): <section placeholder>`, the placeholder naming the question's What the
team would do section for a Q-id and the escalation's Recommendation section for an E-id.
Residual risk: any session with Bash can append a forged origin-human line to its own transcript; no file check stops
that, so the echo of every record to the owner, by Helm or by the lead, and the digest's row are the owner's veto.
A peer session could otherwise launder a decision into the owner's name.
Exit 0 ACCEPTED, 1 REFUSED, 2 usage error, 3 INVALID (the live memory repo changed or git was denied). Record only on
exit 0; on exit 3, run it again.
"""

from __future__ import annotations

import argparse
import json
import os
import pwd
import re
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from live_guard import EXIT_INVALID, LiveGuard  # noqa: E402
from project_profiles import ProfilesUnavailable, profile_dirs  # noqa: E402

EXIT_ACCEPTED, EXIT_REFUSED, EXIT_USAGE = 0, 1, 2
PROJECTS_FOLDER = "projects"
SESSION_FILE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.jsonl")
HUMAN = "human"
TYPED_PROMPT_SOURCES = frozenset({"sdk", "typed", "queued"})
TEXT_BLOCK, IMAGE_BLOCK, TOOL_RESULT_BLOCK = "text", "image", "tool_result"
HUMAN_ORIGIN = {"kind": HUMAN}
TAG = re.compile(r"</?([A-Za-z][A-Za-z0-9]*(?:[-_][A-Za-z0-9]+)*)([^>]*)>")
RECORD_ID_TAG = re.compile(r"[QDE]-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*")
UNTRUSTED_PLAIN_TAGS = frozenset({"channel"})
PASTE = "pasted_content"
PASTE_OPENER = re.compile(r"<pasted_content\b([^>]*)>")
PASTE_ANY = re.compile(r"</?pasted_content\b")
PASTE_ID = re.compile(r'(?<![\w-])id="([^"]+)"')
QUESTION_ID = re.compile(r"Q-[a-z][a-z0-9]*(?:-[a-z][a-z0-9]*)*-\d{4}")
ESCALATION_ID = re.compile(r"E-[0-9]{4,}")
NAMED_QUESTION = re.compile(r"(?<![\w/.-])(Q-)?([a-z][a-z0-9]*(?:-[a-z][a-z0-9]*)*-\d{4})(?![\w/-]|\.\w)")
NAMED_ESCALATION = re.compile(rf"(?<![\w/.-]){ESCALATION_ID.pattern}(?![\w/-]|\.\w)")
REC_TAG = re.compile(r"(?<![\w-])rec:(?:[0-9a-f]{8}|none)(?![\w-])")
APPROVAL_WORDS = frozenset({"agree", "aggree", "agreed", "ok", "okay", "yes", "yep", "yeah", "sure", "approve", "approved", "go", "ahead", "fine", "lgtm"})
APPROVAL_SIGNS = re.compile("\\+1|\U0001f44d|\U0001f44c|\u2705")
ID_TAG = re.compile(r"</?[QE]-[^>]*>")
BAND_PREFIX = re.compile(r"^\s*answer\s+(?=(?:Q-)?[a-z][a-z0-9-]*-\d{4})", re.IGNORECASE)
OPTION_PICK = re.compile(r"[a-z]|[1-9]")
WORD = re.compile(r"[^\W_]+")
SEND_PROMPT = re.compile(r"""sendPrompt\(\s*(?:'((?:\\.|[^'\\])*)'|"((?:\\.|[^"\\])*)"|`((?:\\.|[^`\\])*)`)\s*\)""")
JS_ESCAPE = re.compile(r"\\(.)", re.DOTALL)
JS_ESCAPES = {"n": "\n", "t": "\t", "r": "\r"}
QUESTION_SECTION_PLACEHOLDER = "<the What the team would do section quoted from the question file>"
ESCALATION_SECTION_PLACEHOLDER = "<the Recommendation section quoted from the escalation file>"
# Ids and tags blanked, in this order, before the line's own words are counted.
ID_AND_TAG_PATTERNS = (ID_TAG, NAMED_QUESTION, NAMED_ESCALATION, REC_TAG)
# In the owner's messages plain approvals have up to five words and rulings that stand alone start at six (D-CTO-0049).
FEWEST_WORDS_OF_A_LEADS_RULING = 6
TOKEN_WITH_A_DIGIT = re.compile(r"\S*\d\S*")  # a record, feature or acceptance id, or a number
LETTER_WORD = re.compile(r"[^\W\d_]+(?:['’ʼ][^\W\d_]+)*")


@dataclass(frozen=True)
class Verdict:
    accepted: bool
    reason: str
    typed_text: str | None = None
    named_ids: tuple[str, ...] = ()
    rec_tags: tuple[str, ...] = ()
    approval_only: bool = False
    statement: str | None = None


@dataclass(frozen=True)
class TypedText:
    text: str
    wrappers: tuple[str, ...]
    raw: str


class Refusal(Exception):
    """The line cannot hold text the owner typed; the message is the reason."""


def normalised(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


def account_home() -> Path:
    return Path(pwd.getpwuid(os.getuid()).pw_dir)


def default_projects_roots() -> list[Path]:
    return [profile / PROJECTS_FOLDER for profile in profile_dirs(account_home())]


def is_untrusted_tag(name: str, attributes: str) -> bool:
    """A platform-style tag: a name with "-" or "_" that is not a record id, a tag with attributes, or <channel>."""
    hyphenated = ("-" in name or "_" in name) and not RECORD_ID_TAG.fullmatch(name)
    return hyphenated or bool(attributes.strip().rstrip("/").strip()) or name.lower() in UNTRUSTED_PLAIN_TAGS


def session_file_problem(transcript: Path, projects_roots: list[Path]) -> str | None:
    """None for a plain top-level session file under a profile's projects folder, else the reason it is not one."""
    resolved = transcript.resolve()
    roots = [root.resolve() for root in projects_roots if root.exists()]
    if not (resolved.parent.parent in roots and SESSION_FILE.fullmatch(resolved.name) and resolved.is_file()):
        return f"{transcript} is not a top-level session transcript <profile>/projects/<folder>/<uuid>.jsonl ({', '.join(str(root) for root in projects_roots)})"
    if transcript.is_symlink() or ".." in transcript.parts:
        return f"give the plain path {resolved}, not {transcript}"
    return None


def transcript_line(transcript: Path, line_number: int) -> tuple[str, list[str]]:
    """The line's text and the decoded lines before it. Lines end at b"\\n" only, as grep, sed and Read count them."""
    data = transcript.read_bytes()
    lines = data.split(b"\n")
    complete = len(lines) - 1
    if not 1 <= line_number <= len(lines) - (0 if lines[-1] else 1):
        raise Refusal(f"the transcript has no line {line_number} ({complete} lines)")
    if line_number > complete:
        raise Refusal(f"line {line_number} has no newline yet: it is still being written")
    try:
        return lines[line_number - 1].decode("utf-8"), [line.decode("utf-8", errors="replace") for line in lines[: line_number - 1]]
    except UnicodeDecodeError:
        raise Refusal(f"line {line_number} is not UTF-8") from None


def outside_pastes(text: str) -> str:
    """The text outside every pasted_content region. A paste closes only on its own id closer, which must be unique."""
    outside, position = [], 0
    while (opener := PASTE_OPENER.search(text, position)) is not None:
        outside.append(text[position:opener.start()])
        identifier = PASTE_ID.search(opener.group(1))
        if identifier is None:
            return "".join(outside)
        closer = f'</{PASTE} id="{identifier.group(1)}">'
        if text.count(closer) > 1 or len(re.findall(rf'<{PASTE}\b[^>]*\bid="{re.escape(identifier.group(1))}"', text)) > 1:
            raise Refusal(f"the pasted_content id {identifier.group(1)} opens or closes more than once: the paste is ambiguous")
        closing = re.compile(re.escape(closer)).search(text, opener.end())
        if closing is None:
            return "".join(outside)
        position = closing.end()
    outside.append(text[position:])
    remaining = "".join(outside)
    if PASTE_ANY.search(remaining):
        raise Refusal("a pasted_content tag stands outside any paste: the paste is ambiguous")
    return remaining


def typed_text_of(content: object) -> TypedText:
    if isinstance(content, str):
        blocks = [content]
    elif isinstance(content, list):
        blocks = []
        for block in content:
            if not isinstance(block, dict):
                raise Refusal("a content block that is not an object")
            if block.get("type") == TEXT_BLOCK:
                blocks.append(str(block.get("text", "")))
            elif block.get("type") != IMAGE_BLOCK:
                raise Refusal(f"a {block.get('type')} block")
    else:
        raise Refusal("no text content")
    typed, wrappers = [], []
    for block in blocks:
        had_paste = PASTE_ANY.search(block) is not None
        remaining = outside_pastes(block)
        if had_paste:
            wrappers.append(PASTE)
        platform = [match.group(1) for match in TAG.finditer(remaining) if is_untrusted_tag(match.group(1), match.group(2))]
        if platform:
            wrappers.extend(platform)
            continue
        typed.append(remaining)
    return TypedText("\n".join(typed), tuple(dict.fromkeys(wrappers)), "\n".join(blocks))


def offered_texts(value: object) -> list[object]:
    """Reply texts anywhere in a tool input: actions[].message/label, questions[].options[].label/description, and every
    string literal passed to sendPrompt(…) in any string value (a widget button)."""
    if isinstance(value, str):
        return [JS_ESCAPE.sub(lambda escape: JS_ESCAPES.get(escape.group(1), escape.group(1)), "".join(match.groups(""))) for match in SEND_PROMPT.finditer(value)]
    if isinstance(value, list):
        return [text for item in value for text in offered_texts(item)]
    if not isinstance(value, dict):
        return []
    texts = [action.get(key) for action in value.get("actions") or [] if isinstance(action, dict) for key in ("message", "label")]
    texts += [option.get(key) for question in value.get("questions") or [] if isinstance(question, dict) for option in question.get("options") or [] if isinstance(option, dict) for key in ("label", "description")]
    return texts + [text for item in value.values() for text in offered_texts(item)]


def offered_replies(earlier_lines: list[str]) -> dict[str, int]:
    """Replies offered in any earlier tool input, by normalised text, with the line offering it."""
    offered = {}
    for number, line in enumerate(earlier_lines, start=1):
        if '"input"' not in line:
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(entry, dict):
            continue
        content = (entry.get("message") or {}).get("content") if isinstance(entry.get("message"), dict) else None
        for block in content if isinstance(content, list) else []:
            for text in offered_texts(block.get("input") if isinstance(block, dict) else None):
                if isinstance(text, str) and normalised(text):
                    offered.setdefault(normalised(text), number)
    return offered


@dataclass(frozen=True)
class BindingFacts:
    named: tuple[str, ...]
    rec_tags: tuple[str, ...]
    approval_only: bool
    has_words: bool


def binding_facts(typed: str) -> BindingFacts:
    """Question and escalation ids, in the order the line names them, and its rec tags; whether its own words (band
    prefix, ids, tags removed) only approve."""
    id_matches = sorted([*NAMED_QUESTION.finditer(typed), *NAMED_ESCALATION.finditer(typed)], key=lambda match: match.start())
    named = tuple(dict.fromkeys(match.group(0) if match.re is NAMED_ESCALATION else f"Q-{match.group(2)}" for match in id_matches))
    rec_tags = tuple(dict.fromkeys(REC_TAG.findall(typed)))
    remainder = BAND_PREFIX.sub("", typed)
    for id_or_tag in ID_AND_TAG_PATTERNS:
        remainder = id_or_tag.sub(" ", remainder)
    remainder = APPROVAL_SIGNS.sub(" yes ", remainder)
    words = WORD.findall(remainder.lower())
    approval_only = bool(words) and (all(word in APPROVAL_WORDS for word in words) or (len(words) == 1 and OPTION_PICK.fullmatch(words[0]) is not None))
    return BindingFacts(named, rec_tags, approval_only, bool(words))


def entry_problem(entry: object, line_number: int, transcript: Path) -> str | None:
    if not isinstance(entry, dict):
        return f"line {line_number} is not a JSON object"
    if entry.get("type") != "user":
        return f"line {line_number} is not a user entry (type {entry.get('type')})"
    if entry.get("isMeta"):
        return f"line {line_number} is an isMeta entry"
    if entry.get("isCompactSummary"):
        return f"line {line_number} is a compaction summary"
    if entry.get("isVisibleInTranscriptOnly"):
        return f"line {line_number} is a compaction summary (isVisibleInTranscriptOnly)"
    if entry.get("isSidechain"):
        return f"line {line_number} is a sidechain (sub-agent) entry"
    if entry.get("sessionId") != transcript.stem:
        return f"line {line_number} was copied from session {entry.get('sessionId')}: cite the line in {transcript.parent / str(entry.get('sessionId'))}.jsonl"
    if not isinstance(entry.get("message"), dict):
        return f"line {line_number} has no message object"
    content = entry["message"].get("content")
    if isinstance(content, list) and any(isinstance(block, dict) and block.get("type") == TOOL_RESULT_BLOCK for block in content):
        return f"line {line_number} is a tool result"
    origin = entry.get("origin")
    if origin is None:
        return f"line {line_number} has no origin: written by a model or a script, not typed by the owner"
    if not isinstance(origin, dict):
        return f"line {line_number} is not typed by the owner (origin is not an object: {origin!r})"
    if origin.get("kind") != HUMAN:
        return f"line {line_number} is not typed by the owner (origin {origin.get('kind')})"
    if origin != HUMAN_ORIGIN:
        return f'line {line_number} is not typed by the owner (origin is not exactly {{"kind": "human"}}: {json.dumps(origin)})'
    if entry.get("promptSource") not in TYPED_PROMPT_SOURCES:
        return f"line {line_number} is not typed by the owner (promptSource {entry.get('promptSource')})"
    if "turnOrigin" in entry and entry.get("turnOrigin") != HUMAN:
        return f"line {line_number} is not typed by the owner (turnOrigin {entry.get('turnOrigin')})"
    return None


def has_human_prompt(lines: list[str], session_id: str) -> bool:
    """Whether one of the lines is a person's prompt of the session: a typed message or a slash command."""
    for line in lines:
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(entry, dict) and (entry.get("type"), entry.get("origin"), entry.get("sessionId")) == ("user", HUMAN_ORIGIN, session_id) and not entry.get("isMeta"):
            return True
    return False


def check_quote(transcript: Path, line_number: int, words: str, projects_roots: list[Path], question: str | None = None) -> Verdict:
    if not normalised(words):
        return Verdict(False, "no words to check")
    if question is not None and not (QUESTION_ID.fullmatch(question) or ESCALATION_ID.fullmatch(question)):
        return Verdict(False, f"{question} is not a question or escalation id (Q-<module>-<nnnn> or E-<nnnn>)")
    problem = session_file_problem(transcript, projects_roots)
    if problem:
        return Verdict(False, problem)
    try:
        line, earlier_lines = transcript_line(transcript, line_number)
    except Refusal as refusal:
        return Verdict(False, str(refusal))
    try:
        entry = json.loads(line)
    except json.JSONDecodeError:
        return Verdict(False, f"line {line_number} is not a JSON entry")
    problem = entry_problem(entry, line_number, transcript)
    if problem:
        return Verdict(False, problem)
    try:
        typed = typed_text_of(entry["message"].get("content"))
    except Refusal as refusal:
        return Verdict(False, f"line {line_number}: {refusal}")
    relayed, typed_text = normalised(words), normalised(typed.text)
    offered_at = offered_replies(earlier_lines).get(typed_text)
    if typed_text and offered_at is not None:
        return Verdict(False, f"the text on line {line_number} equals a reply the model offered at line {offered_at} (a click, not typed): ask the owner", typed_text)
    if relayed != typed_text:
        if relayed not in typed_text and relayed in normalised(typed.raw) and typed.wrappers:
            return Verdict(False, f"the words are only inside <{'>, <'.join(typed.wrappers)}> on line {line_number}, not typed by the owner", typed_text)
        part = "they are only a part of it" if relayed in typed_text else "the words are not found in the text the owner typed"
        return Verdict(False, f"the words are not the whole text the owner typed on line {line_number} ({part}); the whole typed text is {json.dumps(typed_text, ensure_ascii=False)}", typed_text)
    if not has_human_prompt(earlier_lines, transcript.stem):
        return Verdict(False, f'line {line_number} is the first prompt of its chat, which another session can have written (claude "<prompt>" is stored as typed): ask the owner to say it again', typed_text)
    facts = binding_facts(typed_text)
    found = (typed_text, facts.named, facts.rec_tags, facts.approval_only)
    if question is None:
        if facts.named or facts.rec_tags:
            target = facts.named[0] if facts.named else "<id>"
            return Verdict(False, f"line {line_number} names {', '.join(facts.named + facts.rec_tags)}: bind it: re-run with --question {target}", *found)
        if facts.approval_only:
            return Verdict(False, f"line {line_number} is approval-only with no question: ask the owner", *found)
        return Verdict(True, f"line {line_number} is the whole text the owner typed", *found)
    if question not in facts.named:
        return Verdict(False, f"line {line_number} does not name {question}: bind only to an id the line names", *found)
    if len(facts.named) > 1:
        return Verdict(False, f"line {line_number} names several ids ({', '.join(facts.named)}): ask the owner which words answer {question}", *found)
    if not facts.rec_tags:
        return Verdict(False, f"line {line_number} carries no rec tag: Helm cannot know which recommendation the owner saw; ask the owner", *found)
    if len(facts.rec_tags) > 1:
        return Verdict(False, f"line {line_number} carries several rec tags ({', '.join(facts.rec_tags)}): ask the owner", *found)
    if not facts.has_words:
        return Verdict(False, f"line {line_number} holds no words beyond its id and rec tag: ask the owner", *found)
    placeholder = ESCALATION_SECTION_PLACEHOLDER if ESCALATION_ID.fullmatch(question) else QUESTION_SECTION_PLACEHOLDER
    statement = f"{typed_text} → answers {question} ({facts.rec_tags[0]}): {placeholder}"
    return Verdict(True, f"line {line_number} is the whole text the owner typed and binds to {question}", *found, statement)


def is_typed_as(line: bytes, line_number: int, transcript: Path, words: str) -> bool:
    """Whether the line is a message typed in this session whose whole typed text equals the words."""
    try:
        entry = json.loads(line)
        if entry_problem(entry, line_number, transcript):
            return False
        return normalised(typed_text_of(entry["message"].get("content")).text) == normalised(words)
    except (ValueError, Refusal):
        return False


def typed_line_of_session(words: str, session_id: str) -> str:
    """`<transcript>:<line>` of the newest line where the owner typed exactly `words` in this session, once `check_quote`
    accepts it and it has enough words of its own; raises Refusal with the reason otherwise."""
    projects_roots = default_projects_roots()
    transcript = next((path for root in projects_roots for path in root.glob(f"*/{session_id}.jsonl")), None)
    if transcript is None:
        raise Refusal(f"no transcript of session {session_id} under {', '.join(str(root) for root in projects_roots)}")
    lines = transcript.read_bytes().split(b"\n")[:-1]
    newest_first = range(len(lines), 0, -1)
    line_number = next((number for number in newest_first if is_typed_as(lines[number - 1], number, transcript, words)), None)
    if line_number is None:
        raise Refusal("no line of this chat holds those words as the whole text the owner typed")
    verdict = check_quote(transcript, line_number, words, projects_roots)
    if not verdict.accepted:
        named = verdict.named_ids + verdict.rec_tags
        raise Refusal(f"line {line_number} names {', '.join(named)}" if named else verdict.reason)
    own_words = LETTER_WORD.findall(TOKEN_WITH_A_DIGIT.sub(" ", REC_TAG.sub(" ", words)))
    if len(own_words) < FEWEST_WORDS_OF_A_LEADS_RULING:
        raise Refusal(f"line {line_number} has fewer than {FEWEST_WORDS_OF_A_LEADS_RULING} words of its own: ask the owner to say it in full")
    return f"{transcript}:{line_number}"


def parse_arguments(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Check a relayed owner quote against the transcript line it names.")
    parser.add_argument("transcript", type=Path)
    parser.add_argument("line", type=int)
    parser.add_argument("words")
    parser.add_argument("--question", help="the question id, or the escalation id the owner was shown, that the words answer; the line must name it")
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    try:
        arguments = parse_arguments(argv)
    except SystemExit:
        return EXIT_USAGE
    transcript = arguments.transcript.expanduser()
    if not transcript.is_file():
        print(f"usage error: no transcript at {transcript}")
        return EXIT_USAGE
    with LiveGuard() as guard:
        verdict = check_quote(transcript, arguments.line, arguments.words, default_projects_roots(), arguments.question)
        print(f"{'ACCEPTED' if verdict.accepted else 'REFUSED'}: {transcript}:{arguments.line} · {verdict.reason}")
        print(f"names: {', '.join(verdict.named_ids) or 'none'} · rec tags: {', '.join(verdict.rec_tags) or 'none'} · approval-only: {'yes' if verdict.approval_only else 'no'}")
        print(f"statement: {verdict.statement or 'none'}")
    if guard.invalid:
        print(f"RUN: INVALID ({guard.invalid})")
        return EXIT_INVALID
    return EXIT_ACCEPTED if verdict.accepted else EXIT_REFUSED




if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except ProfilesUnavailable as error:
        print(f"{Path(__file__).name}: this project's Claude profiles cannot be read: {error}", file=sys.stderr)
        sys.exit(EXIT_USAGE)
