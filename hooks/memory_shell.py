"""Best-effort reading of a Bash tool command: simple-command segments, redirects and leading assignments.

Heredoc bodies are dropped as data. A << inside quotes ('…', "…", $'…') or after a # comment is text, not a
heredoc. A comment is a # that starts a word outside quotes; it is cut out up to its newline before the
lexer runs, so it never hides the next line, and a # inside a word (${x#y}, $#, a URL #fragment, a#b)
stays part of that word.

A command handed to another shell is followed NESTED_COMMAND_DEPTH levels deep, so a guard judges what that
shell will run: the string after sh -c or bash -c (any of SHELL_PROGRAMS), eval's words, env -S's string, a
heredoc or here-string a shell reads, a quoted string piped or process-substituted into a shell, and the body
of a substitution the shell runs first: $(…) or `…` outside quotes or inside "…", <(…) or >(…) outside quotes.
This is not a shell parser, and these forms are known gaps it does not follow: an unquoted pipe or process
substitution into a shell (echo harness decide … | sh), ANSI-C quoting (sh -c $'…'), source or . of a process
substitution or /dev/stdin, and variables other than $HOME. Three more are open: a harness call after a shell
keyword (do, then, else, {, !); a memory write by a program after one (for … do rm …; a redirect there is
read), which the memory's own commit check is meant to close; and a substitution in the body of a heredoc whose
delimiter is unquoted, which is kept as data. A substitution's own quoting is not followed either: inside "$(…)" a
")" that is quoted or ends a case pattern ends the body early, and an apostrophe in double quotes there can hide
the substitutions after it. Nor is a substitution escaped inside sh -c "…\\"\\$(…)\\"…" read.
"""

from __future__ import annotations

import os
import re
import shlex
from dataclasses import dataclass, field

SEGMENT_SEPARATORS = {";", "&&", "||", "|", "|&", "&", "(", ")"}
OUTPUT_REDIRECTS = {">", ">>", ">|", "&>", "&>>"}
DUPLICATING_REDIRECT = ">&"
ENV_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
ASSIGNING_COMMANDS = {"export", "env"}
ENV_OPTIONS_WITH_VALUE = {"-u", "--unset", "-C", "--chdir", "-P", "-S", "--split-string"}
FALLBACK_TOKEN = re.compile(r"&>>|&>|>>|>\||>&|>|<<|&&|\|\||\|&|[;&|()]|[^\s;&|()<>]+")
FILE_DESCRIPTOR = re.compile(r"^[0-9]+$")
HEREDOC_OPERATOR = "<<"
HEREDOC_START = re.compile(r"(?<!<)<<(?!<)(-?)\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\2")
SINGLE_QUOTE = "'"
DOUBLE_QUOTE = '"'
ANSI_C_QUOTE = "$'"
DOLLAR = "$"
BACKSLASH = "\\"
COMMENT_START = "#"
WORD_BREAKS = set(" \t\n;&|()<>")
NEWLINE = "\n"
SEGMENT_JOIN = " ; "


@dataclass(frozen=True)
class HeredocDelimiter:
    """The word that ends a heredoc body; <<- also strips leading tabs from the closing line."""

    word: str
    strips_tabs: bool


# A dataclass, not pydantic: the guard starts on every tool call, and the hooks stay off pydantic's import for now.
@dataclass
class TextScan:
    """Which characters of a command sit outside quotes and comments, which inside "…", and where comments run."""

    unquoted: set[int] = field(default_factory=set)
    double_quoted: set[int] = field(default_factory=set)
    comments: list[range] = field(default_factory=list)


@dataclass
class ShellSegment:
    """One simple command of a Bash line: its words and the files its redirects write."""

    words: list[str] = field(default_factory=list)
    redirect_targets: list[str] = field(default_factory=list)


def starts_comment(line: str, index: int) -> bool:
    return line[index] == COMMENT_START and (index == 0 or line[index - 1] in WORD_BREAKS)


@dataclass
class QuoteScanner:
    """Quote state that carries from one scanned chunk to the next, so a quote opened on one line spans the next."""

    open_quote: str | None = None
    escaped: bool = False

    def scan(self, text: str) -> TextScan:
        """A comment runs from a word-starting # outside quotes to the next newline."""
        scan = TextScan()
        index = 0
        while index < len(text):
            character = text[index]
            if self.escaped:
                self.escaped = False
            elif self.open_quote == SINGLE_QUOTE:
                self.open_quote = None if character == SINGLE_QUOTE else self.open_quote
            elif character == BACKSLASH:
                self.escaped = True
            elif self.open_quote == DOUBLE_QUOTE and character != DOUBLE_QUOTE:
                scan.double_quoted.add(index)
            elif self.open_quote in (DOUBLE_QUOTE, ANSI_C_QUOTE):
                closing_quote = DOUBLE_QUOTE if self.open_quote == DOUBLE_QUOTE else SINGLE_QUOTE
                self.open_quote = None if character == closing_quote else self.open_quote
            elif character == SINGLE_QUOTE and index > 0 and text[index - 1] == DOLLAR and index - 1 in scan.unquoted:
                self.open_quote = ANSI_C_QUOTE
            elif character in (SINGLE_QUOTE, DOUBLE_QUOTE):
                self.open_quote = character
            elif starts_comment(text, index):
                comment_end = text.find(NEWLINE, index)
                comment_end = len(text) if comment_end == -1 else comment_end
                scan.comments.append(range(index, comment_end))
                index = comment_end
                continue
            else:
                scan.unquoted.add(index)
            index += 1
        return scan


def scan_text(text: str) -> TextScan:
    return QuoteScanner().scan(text)


def strip_comments(text: str) -> str:
    kept_parts = []
    kept_from = 0
    for comment in scan_text(text).comments:
        kept_parts.append(text[kept_from : comment.start])
        kept_from = comment.stop
    kept_parts.append(text[kept_from:])
    return "".join(kept_parts)


def heredoc_delimiters(line: str, unquoted: set[int]) -> list[HeredocDelimiter]:
    """Heredoc markers at unquoted, uncommented positions of one command line."""
    delimiters = []
    for index in sorted(unquoted):
        if not (line.startswith(HEREDOC_OPERATOR, index) and index + 1 in unquoted):
            continue
        heredoc_match = HEREDOC_START.match(line, index)
        if heredoc_match:
            delimiters.append(HeredocDelimiter(heredoc_match.group(3), heredoc_match.group(1) == "-"))
    return delimiters


def strip_heredoc_bodies(command: str) -> str:
    """Heredoc bodies are data for the command, not commands, so they never name write targets."""
    kept_lines: list[str] = []
    pending_delimiters: list[HeredocDelimiter] = []
    scanner = QuoteScanner()
    for line in command.split(NEWLINE):
        if pending_delimiters:
            delimiter = pending_delimiters[0]
            closing_candidate = line.lstrip("\t") if delimiter.strips_tabs else line
            if closing_candidate == delimiter.word:
                pending_delimiters.pop(0)
            continue
        kept_lines.append(line)
        pending_delimiters = heredoc_delimiters(line, scanner.scan(line + NEWLINE).unquoted)
    return NEWLINE.join(kept_lines)


def tokenize_shell(command: str) -> list[str]:
    flattened = SEGMENT_JOIN.join(strip_comments(strip_heredoc_bodies(command)).split(NEWLINE))
    try:
        lexer = shlex.shlex(flattened, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        lexer.commenters = ""
        return list(lexer)
    except ValueError:
        return [token.strip("'\"") for token in FALLBACK_TOKEN.findall(flattened)]


def split_segments(tokens: list[str]) -> list[ShellSegment]:
    segments = [ShellSegment()]
    token_index = 0
    while token_index < len(tokens):
        token = tokens[token_index]
        next_token = tokens[token_index + 1] if token_index + 1 < len(tokens) else None
        if token in SEGMENT_SEPARATORS:
            segments.append(ShellSegment())
        elif token in OUTPUT_REDIRECTS:
            if next_token is not None:
                segments[-1].redirect_targets.append(next_token)
            token_index += 1
        elif FILE_DESCRIPTOR.match(token) and next_token in OUTPUT_REDIRECTS | {DUPLICATING_REDIRECT}:
            pass
        elif token == DUPLICATING_REDIRECT:
            token_index += 1
        else:
            segments[-1].words.append(token)
        token_index += 1
    return [segment for segment in segments if segment.words or segment.redirect_targets]


def shell_segments(command: str) -> list[ShellSegment]:
    return split_segments(tokenize_shell(command))


def environment_assignments(words: list[str]) -> list[str]:
    """NAME=value words that set the environment: the leading ones, and the arguments of export or env."""
    word_index = 0
    assignments = []
    while word_index < len(words) and ENV_ASSIGNMENT.match(words[word_index]):
        assignments.append(words[word_index])
        word_index += 1
    if word_index >= len(words) or words[word_index] not in ASSIGNING_COMMANDS:
        return assignments
    word_index += 1
    while word_index < len(words):
        word = words[word_index]
        if ENV_ASSIGNMENT.match(word):
            assignments.append(word)
        elif word in ENV_OPTIONS_WITH_VALUE:
            word_index += 1
        elif not word.startswith("-"):
            break
        word_index += 1
    return assignments


# --- commands handed to another shell ------------------------------------------------------------
# A guard that reads only the top-level segments of a Bash command sees nothing in `sh -c "…"`, in
# `eval`, in `env -S`, or in what a shell reads on stdin. These helpers unwrap those forms so every
# rule can judge the command that will actually run. They stop a mistake, not an adversary: the
# depth is bounded and an encoded or generated command is still opaque to them.

PYTHON_PROGRAM = re.compile(r"python(3(\.[0-9]+)?)?")
WRAPPERS = {"sudo", "env", "command", "nohup", "time", "exec", "builtin", "xargs"}
END_OF_OPTIONS = "--"
PIPES = {"|", "|&"}
SHELL_OPTIONS_WITH_VALUE = {"-o", "+o", "-O", "+O", "--rcfile", "--init-file"}
SHELL_STDIN_OPTION = re.compile(r"-[A-Za-z]*s[A-Za-z]*")
INPUT_REDIRECTS = {"<", "<<", "<<<"}
HERE_STRING = "<<<"
PROCESS_INPUT = "<("
STDIN_SCRIPTS = {"-", "/dev/stdin", "/dev/fd/0", PROCESS_INPUT}
LAUNCHERS = {"timeout", "gtimeout", "nice", "caffeinate"}
LAUNCHERS_WITH_OPERAND = {"timeout", "gtimeout"}
LAUNCHER_OPTIONS_WITH_VALUE = {"-n", "-s", "-k", "--signal", "--kill-after", "-t", "-w"}
SHELL_PROGRAMS = {"sh", "bash", "zsh", "dash", "ksh", "fish"}
SHELL_COMMAND_OPTION = re.compile(r"-[A-Za-z]*c[A-Za-z]*")
EVAL_PROGRAM = "eval"
SPLIT_STRING_OPTIONS = {"-S", "--split-string"}
SPLIT_STRING_PREFIX = "--split-string="
NESTED_COMMAND_DEPTH = 3
COMMAND_SUBSTITUTION = "$("
PROCESS_OUTPUT = ">("
BACKTICK = "`"
SUBSTITUTION_MARKS = (COMMAND_SUBSTITUTION, PROCESS_INPUT, PROCESS_OUTPUT, BACKTICK)
SUBSTITUTION_MARK = re.compile("|".join(map(re.escape, SUBSTITUTION_MARKS)))
# Bash expands these inside "…" too; it keeps <(…) and >(…) there as text.
QUOTED_SUBSTITUTIONS = {COMMAND_SUBSTITUTION, BACKTICK}
PARENTHESIS_DEPTH_CHANGE = {"(": 1, ")": -1}
# A backtick body as bash delimits it: up to the first backtick that no backslash precedes.
BACKTICK_BODY = re.compile(r"[^`\\]*(?:\\.[^`\\]*)*", re.DOTALL)
# The backslashes bash drops from such a body before a shell reads it. Outside "…" it keeps \", which is dropped
# here too: that hides nothing, because the body is read as written as well.
BACKTICK_ESCAPE = re.compile(r'\\([`$\\"])')


def program_words(words: list[str]) -> list[str]:
    remaining = list(words)
    while remaining and (ENV_ASSIGNMENT.match(remaining[0]) or os.path.basename(remaining[0]) in WRAPPERS):
        remaining.pop(0)
    if remaining and PYTHON_PROGRAM.fullmatch(os.path.basename(remaining[0])):
        remaining.pop(0)
        while remaining and remaining[0].startswith("-"):
            remaining.pop(0)
    return remaining


def launched_words(segment_words: list[str]) -> list[str]:
    """The words from the program on, past wrappers and launchers such as `timeout 60` or `nice -n 5`."""
    words = program_words(segment_words)
    while words and os.path.basename(words[0]) in LAUNCHERS:
        launcher = os.path.basename(words.pop(0))
        while words and words[0].startswith("-"):
            option = words.pop(0)
            if option in LAUNCHER_OPTIONS_WITH_VALUE and words:
                words.pop(0)
        if launcher in LAUNCHERS_WITH_OPERAND and words:
            words.pop(0)
        words = program_words(words)
    return words


def shell_reads_stdin(segment_words: list[str]) -> bool:
    """A shell runs its stdin as commands when it has no script operand after its options, or has -s;
    a script of /dev/stdin, `-` or a process substitution counts as stdin too."""
    words = launched_words(segment_words)
    if not words or os.path.basename(words[0]) not in SHELL_PROGRAMS:
        return False
    index = 1
    while index < len(words):
        word = words[index]
        if SHELL_STDIN_OPTION.fullmatch(word) or word in STDIN_SCRIPTS:
            return True
        if word in INPUT_REDIRECTS:
            index += 2
            continue
        if word == END_OF_OPTIONS or SHELL_COMMAND_OPTION.fullmatch(word) or not word.startswith(("-", "+")):
            return word == END_OF_OPTIONS and index + 1 == len(words)
        index += 2 if word in SHELL_OPTIONS_WITH_VALUE else 1
    return True


@dataclass(frozen=True)
class StdinFeed:
    """Words that feed another command's input (a `|` or a `<(…)`), and the words of that command."""

    feeder_words: list[str]
    reader_words: list[str]


@dataclass(frozen=True)
class HeredocBody:
    """A command line that opens heredocs, and the text of their bodies."""

    opener: str
    body: str


def stdin_feeds(command: str) -> list[StdinFeed]:
    """Each `a | b` and `b <(a)` of the command; redirects stay as words."""
    feeds: list[StdinFeed] = []
    current: list[str] = []
    previous: list[str] | None = None
    outer_commands: list[list[str]] = []
    for token in tokenize_shell(command) + [";"]:
        if token == PROCESS_INPUT:
            outer_commands.append(current + [token])
            current = []
            continue
        if token == ")" and outer_commands:
            outer = outer_commands.pop()
            feeds.append(StdinFeed(current, outer))
            current = outer
            continue
        if token not in SEGMENT_SEPARATORS:
            current.append(token)
            continue
        if previous is not None:
            feeds.append(StdinFeed(previous, current))
        previous = current if token in PIPES else None
        current = []
    return feeds


def heredoc_bodies(command: str) -> list[HeredocBody]:
    bodies: list[HeredocBody] = []
    scanner = QuoteScanner()
    lines = command.split(NEWLINE)
    index = 0
    while index < len(lines):
        opener = lines[index]
        delimiters = heredoc_delimiters(opener, scanner.scan(opener + NEWLINE).unquoted)
        index += 1
        body_lines: list[str] = []
        for delimiter in delimiters:
            while index < len(lines):
                line = lines[index]
                index += 1
                if (line.lstrip("\t") if delimiter.strips_tabs else line) == delimiter.word:
                    break
                body_lines.append(line)
        if delimiters:
            bodies.append(HeredocBody(opener, NEWLINE.join(body_lines)))
    return bodies


def stdin_commands(command: str) -> list[str]:
    """What a shell reading stdin runs: its heredoc body, here-string, and the quoted strings that feed it."""
    fed: list[str] = []
    for heredoc in heredoc_bodies(command):
        if any(shell_reads_stdin(segment.words) for segment in shell_segments(heredoc.opener)):
            fed.append(heredoc.body)
    for feed in stdin_feeds(command):
        if shell_reads_stdin(feed.reader_words):
            fed.extend(word for word in feed.feeder_words if " " in word)
    for segment in shell_segments(command):
        if shell_reads_stdin(segment.words):
            fed.extend(later for earlier, later in zip(segment.words, segment.words[1:]) if earlier == HERE_STRING)
    return fed


def nested_commands(words: list[str]) -> list[str]:
    """Command strings a segment hands to a shell: `sh -c …`, eval's words, `env -S …`."""
    nested: list[str] = []
    for index, word in enumerate(words):
        following = words[index + 1 :]
        program = os.path.basename(word)
        if program in SHELL_PROGRAMS:
            option_index = next(
                (offset for offset, later in enumerate(following) if SHELL_COMMAND_OPTION.fullmatch(later)), None
            )
            script_index = option_index + 1 if option_index is not None else len(following)
            if script_index < len(following) and following[script_index] == END_OF_OPTIONS:
                script_index += 1
            if script_index < len(following):
                nested.append(following[script_index])
        elif program == EVAL_PROGRAM:
            nested.append(" ".join(following))
        elif word in SPLIT_STRING_OPTIONS and following:
            nested.append(following[0])
        elif word.startswith(SPLIT_STRING_PREFIX):
            nested.append(word[len(SPLIT_STRING_PREFIX) :])
    return nested


def expands_at(mark: str, index: int, scan: TextScan) -> bool:
    return index in scan.unquoted or (mark in QUOTED_SUBSTITUTIONS and index in scan.double_quoted)


def substitution_end(text: str, mark: str, body_start: int) -> int:
    """Where the body `mark` opens ends: the next backtick, or the ) that balances it; the end of the text if none."""
    if mark == BACKTICK:
        closing = text.find(BACKTICK, body_start)
        return len(text) if closing == -1 else closing
    depth = 1
    for index in range(body_start, len(text)):
        depth += PARENTHESIS_DEPTH_CHANGE.get(text[index], 0)
        if depth == 0:
            return index
    return len(text)


def outermost_bodies(text: str, scan: TextScan, *, bash_backticks: bool) -> list[str]:
    """One walk past the outermost substitutions. A backtick body ends at the next backtick; with `bash_backticks`
    at the next unescaped one, and it loses the escapes bash drops, so a substitution nested in it shows."""
    bodies: list[str] = []
    read_up_to = 0
    for found in SUBSTITUTION_MARK.finditer(text):
        if found.start() < read_up_to or not expands_at(found.group(), found.start(), scan):
            continue
        if bash_backticks and found.group() == BACKTICK:
            body_end = BACKTICK_BODY.match(text, found.end()).end()
            body = BACKTICK_ESCAPE.sub(r"\1", text[found.end() : body_end])
        else:
            body_end = substitution_end(text, found.group(), found.end())
            body = text[found.end() : body_end]
        bodies.append(body)
        read_up_to = body_end + 1
    return bodies


def substituted_commands(command: str) -> list[str]:
    """The body of each outermost substitution the shell runs before the line itself, a backtick one as written and as
    bash reads it. In '…', $'…', a comment or a heredoc body the marks are text; a nested one is read in turn."""
    if not SUBSTITUTION_MARK.search(command):
        return []
    text = strip_heredoc_bodies(command)
    scan = scan_text(text)
    # Read both ways, so reading backticks as bash does never drops a refusal the plain reading gives.
    as_written = outermost_bodies(text, scan, bash_backticks=False)
    as_bash_reads = outermost_bodies(text, scan, bash_backticks=True)
    return list(dict.fromkeys(as_written + as_bash_reads))


def nested_shell_commands(command: str, depth: int = 0) -> list[str]:
    """`command` itself, then each command it hands to a shell or runs in a substitution, NESTED_COMMAND_DEPTH deep.

    More commands mean more refusals only while nothing they reach raises: memory_guard lets a call through when it
    crashes, which is why it refuses a NUL byte or an unpaired surrogate before any path is resolved.
    """
    found = [command]
    if depth >= NESTED_COMMAND_DEPTH:
        return found
    candidates = stdin_commands(command) + substituted_commands(command)
    for segment in shell_segments(command):
        candidates.extend(nested_commands(segment.words))
    for candidate in candidates:
        if candidate != command:
            found.extend(nested_shell_commands(candidate, depth + 1))
    return found
