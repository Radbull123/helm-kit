"""Source declarations, guardrail limits and the credential guard.

No vendor is built in. Every source is a `<source>` element in the skill's `profile.md`: an `mcp` source names a
connector and its read-only tools, a `local` source names a folder on this machine. The formats a source's
attachments arrive in (an RFC 822 email, a Slack file) are readers in `attachments.py`, which a source names.
"""

import re
import xml.etree.ElementTree as ElementTree
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from intake.media import (
    DEFAULT_MAX_FRAMES,
    DEFAULT_MIN_GAP_SECONDS,
    DEFAULT_SCENE_THRESHOLD,
    DEFAULT_TRANSCRIBE_MODEL,
    LANGUAGE_CODE,
    SKILL_DIR,
    MediaSettings,
)

MAX_TURNS_PER_MESSAGE = 10
DEFAULT_COMPACT_AT = 800_000
WINDOW_FRACTION_LIMIT = 0.8
DEFAULT_MODEL = "claude-sonnet-5-5"
DEFAULT_EFFORT = "low"
TOOL_SEARCH = "ToolSearch"
DEFAULT_MAX_CONTINUATIONS = 20
NAME_CHARACTER_OUTSIDE_TOOL_NAMES = re.compile(r"[^A-Za-z0-9_-]")
REPEATED_UNDERSCORES = re.compile(r"_+")

# A run on any of these credentials lets an installed mod's approval override deny rules and blocking hooks.
FORBIDDEN_CREDENTIAL_VARIABLES = (
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "CLAUDE_CODE_OAUTH_TOKEN",
    "CLAUDE_CODE_USE_BEDROCK",
    "CLAUDE_CODE_USE_VERTEX",
    "CLAUDE_CODE_USE_FOUNDRY",
    "ANTHROPIC_PROFILE",
)

BUILTIN_DENIED_TOOLS = (
    "Bash",
    "Write",
    "Edit",
    "MultiEdit",
    "NotebookEdit",
    "Read",
    "Glob",
    "Grep",
    "WebFetch",
    "WebSearch",
    "Task",
    "Agent",
    "SendMessage",
    "CronCreate",
    "CronDelete",
    "CronList",
    "RemoteTrigger",
    "PushNotification",
    "ScheduleWakeup",
    "Workflow",
    "Skill",
    "TodoWrite",
    "TaskStop",
    "DesignSync",
    "EnterWorktree",
    "ExitWorktree",
    "ListAgents",
    "PublishPlugin",
    "ReportFindings",
    "ShareOnboardingGuide",
    "ListMcpResourcesTool",
    "ReadMcpResourceTool",
    "ReadMcpResourceDirTool",
)


KIND_MCP = "mcp"
KIND_LOCAL = "local"
# The formats `attachments.ATTACHMENT_READERS` can unpack; that module checks the two lists agree at import.
ATTACHMENT_READER_NAMES = ("raw_mime", "slack_file")
FILE_TOOLS = ("Read", "Glob", "Grep")
READ_TOOL = "Read"


@dataclass(frozen=True)
class SourceProfile:
    kind: str
    fetch_hint: str
    # mcp: the connector as the session lists it, its tool prefix, the read-only tools the agent may call.
    server_name: str | None = None
    tool_prefix: str = ""
    read_tools: tuple[str, ...] = ()
    server_tools: tuple[str, ...] = ()
    max_continuations: int = DEFAULT_MAX_CONTINUATIONS
    # source_ref ends in a transcript offset (#hh:mm:ss) that times the finding.
    cites_offsets: bool = False
    # A --since run drops rows dated before its window; off where an item lands after the time it carries.
    filters_by_when: bool = True
    # The read tool whose result carries file bytes, and the reader (intake.attachments) that unpacks it.
    attachment_tool: str | None = None
    attachment_reader: str | None = None
    # A scope (e.g. Slack channels): how a search names one, where source_ref holds it, and the values allowed.
    scope_filter_format: str | None = None
    scope_ref_pattern: re.Pattern[str] | None = None
    scope: tuple[str, ...] = ()
    # local: the folder, and the globs (matched against the path inside it) that pick its files.
    local_path: Path | None = None
    include: tuple[str, ...] = ()
    media: MediaSettings = field(default_factory=MediaSettings)

    @property
    def is_local(self) -> bool:
        return self.kind == KIND_LOCAL

    def scope_of(self, source_ref: str) -> str | None:
        found = self.scope_ref_pattern.search(source_ref) if self.scope_ref_pattern else None
        return found.group("scope") if found else None


BUILTIN_SOURCES: dict[str, SourceProfile] = {}
# The project's profile sits beside SKILL.md.
PROFILE_PATH = SKILL_DIR / "profile.md"
# An element with a hint, or a self-closing one (a local source needs no hint).
SOURCE_ELEMENT = re.compile(r"<source\b[^>]*?/>|<source\b.*?</source>", re.S)
SUPPORTED_SOURCE_KINDS = (KIND_MCP, KIND_LOCAL)
COMMON_ATTRIBUTES = ("name", "kind", "frame-scene", "frame-gap", "frame-max", "transcribe-model", "language")
KIND_ATTRIBUTES = {
    KIND_MCP: (
        "server", "prefix", "read", "deny-tools", "cites-offsets", "filters-by-when", "attachment-tool", "attachment-reader",
        "scope-filter", "scope-ref", "scope",
    ),
    KIND_LOCAL: ("path", "include"),
}
REQUIRED_KIND_ATTRIBUTES = {KIND_MCP: ("server", "prefix", "read"), KIND_LOCAL: ("path",)}
TRUE_WORDS = ("true", "yes", "1")
PLACEHOLDER = re.compile(r"<[^<>]+>")
# A search filter and a regex legitimately carry angle brackets (`in:<#id>`, `(?P<scope>...)`).
ANGLE_BRACKET_ATTRIBUTES = ("scope-filter", "scope-ref")
LOCAL_DEFAULT_HINT = "Read every file the message lists, and report what the files say."
LIST_SEPARATOR = ","


class SourceProfileError(ValueError):
    """A `<source>` element in the profile cannot be used; the message says which and how to fix it."""


def comma_list(text: str) -> tuple[str, ...]:
    return tuple(entry.strip() for entry in text.split(LIST_SEPARATOR) if entry.strip())


def number_attribute(
    element: ElementTree.Element, name: str, default: float, convert: type[int] | type[float], minimum: float,
    maximum: float,
) -> float:
    text = element.get(name)
    if text is None:
        return default
    try:
        value = convert(text)
    except ValueError as error:
        raise SourceProfileError(f"source {element.get('name')} has {name}={text!r}, which is not a number") from error
    if not minimum <= value <= maximum:
        raise SourceProfileError(f"source {element.get('name')} has {name}={text}; it must be {minimum} to {maximum}")
    return value


def media_settings_of(element: ElementTree.Element) -> MediaSettings:
    language = element.get("language")
    if language is not None and not LANGUAGE_CODE.match(language):
        raise SourceProfileError(
            f"source {element.get('name')} has language={language!r}; give a two or three letter code such as en, "
            "or leave it out to detect the language"
        )
    return MediaSettings(
        scene_threshold=number_attribute(element, "frame-scene", DEFAULT_SCENE_THRESHOLD, float, 0.01, 1.0),
        min_gap_seconds=number_attribute(element, "frame-gap", DEFAULT_MIN_GAP_SECONDS, float, 0.0, 3600.0),
        max_frames=int(number_attribute(element, "frame-max", DEFAULT_MAX_FRAMES, int, 1, 500)),
        transcribe_model=element.get("transcribe-model") or DEFAULT_TRANSCRIBE_MODEL,
        language=language,
    )


def check_attributes(element: ElementTree.Element, label: str, kind: str) -> None:
    unknown = sorted(set(element.attrib) - set(COMMON_ATTRIBUTES) - set(KIND_ATTRIBUTES[kind]))
    if unknown:
        raise SourceProfileError(
            f"source {label} has {', '.join(unknown)}, which a {kind} source does not use; "
            f"it takes {', '.join(COMMON_ATTRIBUTES + KIND_ATTRIBUTES[kind])}"
        )
    missing = [name for name in ("name", "kind", *REQUIRED_KIND_ATTRIBUTES[kind]) if not element.get(name)]
    if missing:
        raise SourceProfileError(f"source {label} in the profile has no {', '.join(missing)}; give every one of them")
    placeholders = [
        name for name, value in element.attrib.items() if name not in ANGLE_BRACKET_ATTRIBUTES and PLACEHOLDER.search(value)
    ]
    if PLACEHOLDER.search(element.text or ""):
        placeholders.append("its fetch hint")
    if placeholders:
        raise SourceProfileError(
            f"source {label} still has a placeholder in {', '.join(placeholders)}; replace the text in angle "
            "brackets with the real value"
        )


def scope_fields(element: ElementTree.Element, label: str) -> dict[str, object]:
    """`scope-filter` tells the agent how to narrow a search, `scope-ref` how the script finds the scope in a source_ref."""
    scope = comma_list(element.get("scope", ""))
    scope_filter, scope_ref = element.get("scope-filter"), element.get("scope-ref")
    if scope_filter and "{scope}" not in scope_filter:
        raise SourceProfileError(f"source {label} has a scope-filter without {{scope}} in it; say where the value goes")
    pattern = None
    if scope_ref:
        try:
            pattern = re.compile(scope_ref)
        except re.error as error:
            raise SourceProfileError(f"source {label} has a scope-ref that is not a regular expression ({error})") from error
        if "scope" not in pattern.groupindex:
            raise SourceProfileError(f"source {label} has a scope-ref without a (?P<scope>...) group")
    if scope and pattern is None:
        raise SourceProfileError(
            f"source {label} has a scope but no scope-ref; without it the script cannot tell which rows are in scope"
        )
    return {"scope": scope, "scope_filter_format": scope_filter, "scope_ref_pattern": pattern}


def attachment_fields(element: ElementTree.Element, label: str, read_tools: tuple[str, ...]) -> dict[str, object]:
    tool, reader = element.get("attachment-tool"), element.get("attachment-reader")
    if bool(tool) != bool(reader):
        raise SourceProfileError(f"source {label} needs attachment-tool and attachment-reader together, or neither")
    if reader and reader not in ATTACHMENT_READER_NAMES:
        raise SourceProfileError(
            f"source {label} has attachment-reader={reader!r}; the readers are {', '.join(ATTACHMENT_READER_NAMES)}"
        )
    if tool and tool not in read_tools:
        raise SourceProfileError(f"source {label} has an attachment-tool that is not in its read list; add it to read")
    return {"attachment_tool": tool, "attachment_reader": reader}


def flag(element: ElementTree.Element, name: str, default: str) -> bool:
    return element.get(name, default).lower() in TRUE_WORDS


def source_from_element(element: ElementTree.Element) -> tuple[str, SourceProfile]:
    """One `<source>` element: its attributes say where to read; its text is the hint on how to read one day."""
    label = element.get("name") or "<unnamed>"
    kind = element.get("kind")
    if kind not in SUPPORTED_SOURCE_KINDS:
        raise SourceProfileError(
            f"source {label} has kind {kind!r}; only {', '.join(SUPPORTED_SOURCE_KINDS)} sources are supported"
        )
    check_attributes(element, label, kind)
    hint = " ".join((element.text or "").split())
    media = media_settings_of(element)
    if kind == KIND_LOCAL:
        return label, SourceProfile(
            kind=kind,
            fetch_hint=hint or LOCAL_DEFAULT_HINT,
            cites_offsets=True,  # a recording's findings carry #hh:mm:ss; a document's carry no offset
            filters_by_when=False,  # the files are picked by modification time already; a row carries its content's time
            local_path=Path(element.get("path", "")).expanduser(),
            include=comma_list(element.get("include", "")),
            media=media,
        )
    if not hint:
        raise SourceProfileError(f"source {label} has no fetch hint; say inside the element how to read one day")
    read_tools = comma_list(element.get("read", ""))
    return label, SourceProfile(
        kind=kind,
        fetch_hint=hint,
        server_name=element.get("server", ""),
        tool_prefix=element.get("prefix", ""),
        read_tools=read_tools,
        # The guard allows only read_tools; deny-tools names the connector's other tools, denied by name as well.
        server_tools=read_tools + comma_list(element.get("deny-tools", "")),
        cites_offsets=flag(element, "cites-offsets", "false"),
        filters_by_when=flag(element, "filters-by-when", "true"),
        media=media,
        **attachment_fields(element, label, read_tools),
        **scope_fields(element, label),
    )


def load_sources(profile_path: Path) -> dict[str, SourceProfile]:
    """Every `<source>` the profile declares; none at all when the profile is missing."""
    sources = dict(BUILTIN_SOURCES)
    if not profile_path.is_file():
        return sources
    for block in SOURCE_ELEMENT.findall(profile_path.read_text(encoding="utf-8")):
        try:
            element = ElementTree.fromstring(block)
        except ElementTree.ParseError as error:
            raise SourceProfileError(
                f"a <source> element in {profile_path} is not well-formed XML ({error}); write < as &lt;, > as &gt; "
                "and & as &amp; inside an attribute value or the hint"
            ) from error
        name, profile = source_from_element(element)
        sources[name] = profile
    return sources


# Read once at import; a broken profile leaves no sources and is reported by the CLI before any run.
try:
    SOURCES: dict[str, SourceProfile] = load_sources(PROFILE_PATH)
    PROFILE_ERROR: str | None = None
except SourceProfileError as error:
    SOURCES = dict(BUILTIN_SOURCES)
    PROFILE_ERROR = str(error)


def allowed_tool_names(source: str) -> list[str]:
    """A local source reads files, and nothing else. An mcp source calls its read tools; when it can fetch
    attachments it also gets Read, which the guard confines to the folder the recordings are processed into."""
    profile = SOURCES[source]
    if profile.is_local:
        return list(FILE_TOOLS)
    names = [TOOL_SEARCH] + [profile.tool_prefix + tool for tool in profile.read_tools]
    return names + [READ_TOOL] if profile.attachment_tool else names


def denied_tool_names(source: str) -> list[str]:
    allowed = set(allowed_tool_names(source))
    server_tool_names = [
        profile.tool_prefix + tool for profile in SOURCES.values() for tool in profile.server_tools
    ]
    builtin_denied = [name for name in BUILTIN_DENIED_TOOLS if name not in allowed]
    return builtin_denied + [name for name in server_tool_names if name not in allowed]


def forbidden_credentials_present(environ: Mapping[str, str]) -> list[str]:
    return [variable for variable in FORBIDDEN_CREDENTIAL_VARIABLES if environ.get(variable)]


def mcp_server_globs(server_name: str) -> list[str]:
    """Deny globs for a server; the CLI matches both the plain and the collapsed sanitized name."""
    sanitized = NAME_CHARACTER_OUTSIDE_TOOL_NAMES.sub("_", server_name)
    collapsed = REPEATED_UNDERSCORES.sub("_", sanitized).strip("_")
    names = dict.fromkeys(name for name in (sanitized, collapsed) if name)
    return [f"mcp__{name}__*" for name in names]
