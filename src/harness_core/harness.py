"""Command-line entry point for the shared agent harness: STANDARD v1.0 records in the project memory, module views and health checks."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import hmac
import importlib.util
import json
import math
import os
import re
import signal
import subprocess
import sys
import time
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager, nullcontext, suppress
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from enum import Enum
from functools import cached_property
from pathlib import Path
from typing import NamedTuple, TypedDict

from harness_core.short_text import BOTTOM_LINE_RULE, fitted_short_text, folded, short_text_problem, with_sentence_end

HARNESS_ROOT = Path(__file__).resolve().parents[2]
WORKSPACE_ROOT = HARNESS_ROOT.parent
MEMORY_ROOT_ENV = "HARNESS_MEMORY_ROOT"
GENERIC_MEMORY_FOLDER_NAME = "helm-memory"
GENERIC_OWNER = "human:owner"
CONTROL_FOLDER = ".harness"
PROJECT_FILE_PARTS = (CONTROL_FOLDER, "project.json")
SETTINGS_MODULE_FILE = "project_settings.py"
SETTINGS_MODULE_DIRS = (HARNESS_ROOT / "hooks", WORKSPACE_ROOT / ".claude" / "hooks")
SETTINGS_MODULE_NAME = "helm_project_settings"
SHARED_WIRING_FILE = "settings.json"


@dataclass(frozen=True)
class ProjectIdentity:
    """Who owns this project, who else decides product priority and scope, and where its memory folder is; a problem
    makes every command refuse."""

    owner: str
    memory_folder: str
    product_deciders: tuple[str, ...] = ()
    problem: str | None = None
    in_project: bool = False
    codex: bool = False
    memory_env_fallback: str | None = None
    shared_wiring: bool = False
    auto_compact: object = None  # the project's AutoCompact numbers; None outside a project
    state_dir: Path | None = None


def load_hook_module(file_name: str, module_name: str) -> object | None:
    """A module of this copy's hooks folder, loaded by path with that folder on sys.path while it loads, because it
    imports its siblings; None when neither hooks folder holds the file."""
    hooks_dir = next((folder for folder in SETTINGS_MODULE_DIRS if (folder / file_name).is_file()), None)
    if hooks_dir is None:
        return None
    sys.path.insert(0, str(hooks_dir))
    try:
        module_spec = importlib.util.spec_from_file_location(module_name, hooks_dir / file_name)
        module = importlib.util.module_from_spec(module_spec)
        sys.modules[module_name] = module  # @dataclass looks its module up here on Python < 3.13
        module_spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(hooks_dir))
    return module


def project_identity() -> ProjectIdentity:
    """Read from this copy's own project (WORKSPACE_ROOT), never from an env var, so the owner cannot be steered."""
    generic = ProjectIdentity(owner=GENERIC_OWNER, memory_folder=GENERIC_MEMORY_FOLDER_NAME)
    project_file = WORKSPACE_ROOT.joinpath(*PROJECT_FILE_PARTS)
    has_project_file = os.path.lexists(project_file)
    if not has_project_file and not os.path.lexists(WORKSPACE_ROOT / CONTROL_FOLDER):
        return generic
    try:
        settings_module = load_hook_module(SETTINGS_MODULE_FILE, SETTINGS_MODULE_NAME)
        if settings_module is None:
            searched = " or ".join(str(folder) for folder in SETTINGS_MODULE_DIRS)
            return replace(generic, problem=f"{project_file if has_project_file else project_file.parent} exists, but {SETTINGS_MODULE_FILE} is in neither {searched}, so the owner cannot be read")
        if not has_project_file:
            settings_module.check_control_folder(WORKSPACE_ROOT)
            return generic
        settings = settings_module.load_project_settings({"CLAUDE_PROJECT_DIR": str(WORKSPACE_ROOT)}, Path.home())
    except Exception as error:  # noqa: BLE001 - any failure to read the owner refuses every command, never guesses
        return replace(generic, problem=f"this project's helm-kit settings cannot be read: {type(error).__name__}: {error}")
    return ProjectIdentity(owner=settings.owner, memory_folder=settings.memory_folder, product_deciders=settings.product_deciders, in_project=True,
                           codex=settings.codex, memory_env_fallback=settings.memory_env_fallback,
                           shared_wiring=settings.wiring == SHARED_WIRING_FILE, auto_compact=settings.auto_compact,
                           state_dir=settings.state_dir)


PROJECT = project_identity()
MEMORY_FOLDER_NAME = PROJECT.memory_folder
# The hooks read the same variables in the same order, so one variable points both at a dry-run clone.
MEMORY_DIR_ENV = MEMORY_ROOT_ENV
MEMORY_ENV_NAMES = (MEMORY_ROOT_ENV, PROJECT.memory_env_fallback) if PROJECT.memory_env_fallback else (MEMORY_ROOT_ENV,)
# The STANDARD version whose migration retired the old forms; the version a memory follows now is Memory.standard_label's.
MIGRATION_STANDARD_VERSION = "1.0"
STANDARD_FILE_NAME = "STANDARD.md"
STANDARD_VERSION_TEXT = re.compile(r"[0-9]+\.[0-9]+")
UNKNOWN_STANDARD_LABEL = f"STANDARD version unknown: no schema_version MAJOR.MINOR could be read from {MEMORY_FOLDER_NAME}/{STANDARD_FILE_NAME}"
LOCK_FILE_NAME = ".lock"
# The migration commit adds this empty file; doctor compares roadmap items with that commit.
MIGRATION_MARKER = "archive/.migrated"
GENERATED_MARKER = "<!-- generated by harness"

PROVENANCES = ("user-confirmed", "observed", "hypothesis")
# Taken off the plan by the owner's decision: on no board, counted toward no iteration.
RETIRED_STATUS = "retired"
FEATURE_STATUSES = ("pending", "in_progress", "blocked", "done", RETIRED_STATUS)
OPEN_FEATURE_STATUSES = ("pending", "in_progress", "blocked")
QUESTION_KINDS = ("info", "decision", "authorization")
QUESTION_STATUSES = ("open", "partial", "answered")
OPEN_QUESTION_STATUSES = ("open", "partial")
QUESTION_DESTINATIONS = ("architecture", "product")
PRIORITIES = ("P0", "P1", "P2", "P3")
ACTION_STATUSES = ("requested", "succeeded", "failed", "uncertain")
SETTLED_ACTION_STATUSES = ("succeeded", "failed")
CORRECTION_ACTION_KIND = "correction"
EVIDENCE_RESULTS = ("pass", "fail", "inconclusive")
SCOPES = ("module", "cross-module", "global")
CATEGORIES = ("domain", "architecture", "api-contract", "data", "security", "money", "process", "product", "priority", "risk-accepted")
RISK_ACCEPTED_CATEGORY = "risk-accepted"
DESKS = ("owner", "architecture", "product")
DECISION_STATUSES = ("pending-review", "active", "superseded", "revoked")
LIVE_DECISION_STATUSES = ("pending-review", "active")
ESCALATION_STATUSES = ("open", "closed")
OPEN_ESCALATION_STATUS = "open"
CORRECTION_CHANGES = ("superseded", "revoked")
CRITERIA_FLAGS = ("precedent_same_scope", "no_material_difference", "outside_forbidden_zones", "precedent_active")
FORBIDDEN_ZONES = ("security", "irreversible-data")
FORBIDDEN_ZONE_REASON_PREFIX = "forbidden-zone:"
CRITERION_REASON_PREFIX = "criterion:"
ESCALATION_REASON_PATTERN = re.compile(rf"{FORBIDDEN_ZONE_REASON_PREFIX}({'|'.join(FORBIDDEN_ZONES)})|{CRITERION_REASON_PREFIX}({'|'.join(CRITERIA_FLAGS)})|adviser-conflict")
OWNER_AUTHOR_PREFIX = "human:"
# The one person who decides as owner, and the product deciders the project names (both project settings).
OWNER = PROJECT.owner
PRODUCT_DECIDERS = PROJECT.product_deciders
PRODUCT_CATEGORIES = ("product", "priority")


def person_name(author: str) -> str:
    """A person's name as a message writes it: their author id without the human: prefix, in title case."""
    return author.removeprefix(OWNER_AUTHOR_PREFIX).replace("_", " ").replace("-", " ").title()


# Messages name the people this project configured, so a refusal stays true wherever the harness is installed.
OWNER_NAME = person_name(OWNER)
DECIDING_PEOPLE = (OWNER, *PRODUCT_DECIDERS)
PRODUCT_DECIDERS_PHRASE = " or ".join(PRODUCT_DECIDERS) or "nobody (product_deciders in .harness/project.json is empty)"
WHO_DECIDES = (
    f"only {OWNER} decides as owner, and {' and '.join(PRODUCT_DECIDERS)} {'decides' if len(PRODUCT_DECIDERS) == 1 else 'decide'} product priority and scope"
    if PRODUCT_DECIDERS else f"only {OWNER} decides, product priority and scope included, because product_deciders in .harness/project.json is empty; the owner lists a person there to let them decide product priority and scope"
)
DECIDED_BY_HELP = f"{OWNER} makes a D-T; " + (
    f"{PRODUCT_DECIDERS_PHRASE} a D-P (category {' or '.join(PRODUCT_CATEGORIES)} only); "
    if PRODUCT_DECIDERS else "no D-P is possible until product_deciders in .harness/project.json names someone; "
) + "a session a D-CTO"
DEFAULT_PROVENANCE = "observed"
SESSION_ID_ENV = "CLAUDE_CODE_SESSION_ID"
CLAUDE_SESSION_MARK = "CLAUDECODE"
LEAD_SUFFIX = " (lead)"
RESERVED_NAME_STARTS = ("helm", "default")
OWNER_DESK = "owner"
PRODUCT_DESK = "product"
OWNER_PREFIX = "D-T"
PRODUCT_PREFIX = "D-P"
# People's decisions first, then the agent desks (STANDARD §6.1 INDEX order).
DECISION_PREFIX_ORDER = ("D-T", "D-P", "D-CTO", "D-CEO")
RECORD_NUMBER_WIDTH = 4
CLAIM_NUMBER_WIDTH = 3
DECISION_ID_PATTERN = re.compile(r"(D-(?:T|P|CTO|CEO))-([0-9]+)")
MEETING_PATTERN = re.compile(r"[^\s#]+#[0-9]{2}:[0-5][0-9]:[0-5][0-9]")
MEETING_FORMAT = "<dump path>#<hh:mm:ss>"
# A person named without human: would be recorded as a session; the CLI refuses it.
PERSON_NAMES = tuple(person.removeprefix(OWNER_AUTHOR_PREFIX) for person in DECIDING_PEOPLE)
BARE_PERSON_NAME = re.compile(rf"\s*({'|'.join(map(re.escape, PERSON_NAMES))})\b", re.IGNORECASE)
ZONE_TAG_PREFIX = "zone:"
INFERRED_PREFIX = "inferred:"
DEFAULT_AUTHOR_PREFIX = "default:"
INFERRED_ANSWER_PATTERN = re.compile(r"inferred: owner-precedent \(([^()]*)\)")
INFERRED_ANSWER_FORM = "inferred: owner-precedent (D-T-nnnn[, D-T-mmmm])"
OWNER_ONLY_TAG = "owner-only"
TASTE_TAG = "taste"
AUTHORIZATION_KIND = "authorization"
HELM_MODULE = "helm"
PRECEDENT_OK_TAG = "precedent-ok"
AUTHORISES_RECATEGORISE_TAG = "authorises:recategorise"
TARGET_TAG_PREFIX = "target:"
FORBIDDEN_ZONE_WORDS = re.compile(
    r"\b(security|secrets?|credentials?|passwords?|authenticat(?:e|ed|es|ing|ion|or|ors)|authori[sz]ations?|access|fraud(?:ulent)?"
    r"|delet(?:e|ed|es|ing|ion|ions)|irreversible|(?:data|database) migrations?|migrat(?:e|es|ed|ing|ion|ions) (?:of )?(?:the )?(?:production|prod) data|production data)\b",
    re.IGNORECASE,
)
NEGATED_APPROVAL = re.compile(
    r"\b(?:never|not|no|don't|do not|must not|mustn't|cannot|can't)\b(?:\W+\w+){0,6}?\W+recategori"
    r"|recategori\w*(?:\W+\w+){0,6}?\W+(?:is|are|be|was|stays?)\W+(?:forbidden|refused|rejected|prohibited|disallowed|not allowed)",
    re.IGNORECASE,
)
MARKERS_LIFTED_FIELD = "markers_lifted_by"
PRECEDENT_OK_WHY_FIELD = "precedent_ok_why"
HELM_PHASE_PATTERN = re.compile(r"phase-[0-4]")
LEAD_ANSWER_FIELD = "lead_answer"
P2P3_DEFAULT_AUTHOR = "default:recommended (P2/P3 rule; not shown first)"
P2P3_PRIORITIES = ("P2", "P3")
SWEEP_CRITERION = "sweep: P2/P3 questions for iterations not yet started"
HELD_UNTIL_FIELD = "held_until"
HELD_UNTIL_OK = "owner-ok"
HELD_STATUS = "held"
HELD_DEFAULT_MARKER = "[held until ok]"
HELM_PHASE_HOLD_REASON = f"blocks a Helm phase, which settles only through {OWNER_NAME} (STANDARD §10)"
HELD_NOTE_LINE = f"Held until {OWNER_NAME}'s ok in the digest: do not act on it yet."
FIXTURE_TAG = "fixture"
# Fixture records own these numbers for every id kind: the CLI never assigns one, and doctor flags any it finds.
FIXTURE_NUMBERS = range(9000, 10000)
FIXTURE_RANGE_TEXT = "9000…9999"
SESSION_PREFIX_PATTERN = re.compile(r"\bsession\s+((?=[0-9a-f]*[0-9])[0-9a-f]{6,12})(?![0-9a-f-])", re.IGNORECASE)
PROGRESS_HEADING_PATTERN = re.compile(r"^## ([0-9]{4}-[0-9]{2}-[0-9]{2}) · .*$", re.MULTILINE)
STALE_IN_PROGRESS_DAYS = 7
OWNER_ONLY_SUBJECTS = (
    ("STANDARD", re.compile(r"\bSTANDARD\b|(?i:\bstandard\s*(?:§|v[0-9]))")),
    ("settings.json", re.compile(r"\bsettings(?:\.local)?\.json\b", re.IGNORECASE)),
    ("CLAUDE.md", re.compile(r"\bCLAUDE\.md\b", re.IGNORECASE)),
    ("cutover", re.compile(r"\bcut[- ]?over\b", re.IGNORECASE)),
    ("mod install", re.compile(r"\bmods?\s+install\w*|\binstall\w*\s+(?:(?:the|a|an|this|that)\s+)?(?:[\w-]+\s+){0,3}mods?\b", re.IGNORECASE)),
    ("plugin install", re.compile(r"\bplugins?\s+install\w*|\binstall\w*\s+(?:(?:the|a|an|this|that)\s+)?(?:[\w-]+\s+){0,3}plugins?\b", re.IGNORECASE)),
)
# On a Helm phase these subjects wait for the owner in any form ("mods", "installed", "standard.md", "settings file", "CLAUDE.md"),
# unless tagged precedent-ok. Hook event names match in their own case, so a plain "stop" or "notification" does not.
HELM_PHASE_OWNER_WORDS = re.compile(
    r"\b(?:mod(?:s|ded|ding)?|plug-?ins?|hook(?:s|ed|ing)?|standards?|settings?|install(?:s|ed|ing|ations?)?|enabl(?:e|es|ed|ing)|mcp|extensions?|connectors?|permissions?"
    r"|allow-?lists?|agents\.md|claude\.md|claude\s+settings|claude\s+plug-?ins?"
    r"|(?-i:PreToolUse|PostToolUse|Stop|SessionStart|UserPromptSubmit|PreCompact|SubagentStop|Notification))\b",
    re.IGNORECASE,
)
CLAIM_AGE_LIMIT = timedelta(hours=24)
OWNER_WORD_SUBJECTS = "an install, mod, plugin, extension, connector, MCP, hook, permission, standard, settings, AGENTS.md or CLAUDE subject"
# These commands write prose or roadmap fields, not a §5 record, so `meeting` has no place to live.
NO_ENVELOPE_COMMANDS = ("learn", "qa", "feature", "iteration")
QUESTION_ID_PATTERN = re.compile(r"Q-([a-z0-9][a-z0-9-]*)-([0-9]+)")
CLAIM_ANCHOR_PATTERN = re.compile(r'<a id="(K-[0-9]+)"></a>')
# A brief keeps its feature's or question's id as an anchor in its heading; K- ids are claims, not briefs.
BRIEF_ANCHOR_PATTERN = re.compile(r'<a id="((?!K-)[A-Za-z][A-Za-z0-9-]*-[0-9]+)"></a>')
BRIEF_HEADING_PATTERN = re.compile(r" {0,3}(#{1,6})(?:[ \t]|$)")
# A fence opens fenced code; a closer is the same character, at least as long, with only spaces or tabs after it.
# An anchor or a heading inside fenced code counts for nothing.
FENCE_PATTERN = re.compile(r" {0,3}(`{3,}|~{3,})")
# A backtick run with a backtick in its info string is inline code, not a fence (CommonMark); tildes have no such limit.
BACKTICK = "`"
# CommonMark ends a line at \n, \r or \r\n only; str.splitlines also breaks at form feeds and other separators.
LINE_BREAK_PATTERN = re.compile(r"\r\n|\r|\n")
BRIEF_POINTER_PATTERN = re.compile(r"modules/([^/#]+)/domain/([^/#]+\.md)#([^#]+)")
BRIEF_FIELD = "brief"
BRIEF_HELP = "a brief in modules/<m>/domain/: <file>.md, <file>.md#<this record's id> or the full path; none clears it; needs no decision"
BOTTOM_LINE_FIELD = "bottom_line"
BRIEF_BOTTOM_LINE_PREFIX = "  Bottom line: "
BOTTOM_LINE_HELP = f"the record's bottom line: {BOTTOM_LINE_RULE.form}; required on a new record; an update needs no decision"
# Doctor's warnings for open records without one; each names how its records get it.
NO_BOTTOM_LINE_ASKED = 'open questions with no bottom line: {ids}; give each one with harness ask {module} <Q-id> --question "<its text>" --bottom-line "…"'
NO_BOTTOM_LINE_HELD = "held questions with no bottom line: {ids}; a held question takes no revision until {owner}'s verdict, so this clears when the verdict settles it"
NO_BOTTOM_LINE_FEATURES = 'features neither done nor retired with no bottom line: {ids}; give each one with harness feature {module} <id> --bottom-line "…"'
NO_BOTTOM_LINE_ESCALATIONS = "open escalations with no bottom line: {ids}; an escalation gets one when it is written, so this clears when {owner}'s decision closes it"
# A K-id or a range of them in a domain INDEX row: "K-nnn", "K-nnn–K-mmm", "K-nnn…K-mmm".
CLAIM_RANGE_SEPARATOR = r"(?:–|…|—|\.\.\.|-)"
CLAIM_SPAN = rf"K-[0-9]+(?:{CLAIM_RANGE_SEPARATOR}K-[0-9]+)?"
CLAIM_SPAN_PATTERN = re.compile(rf"(?<![A-Za-z])K-([0-9]+)(?:({CLAIM_RANGE_SEPARATOR})K-([0-9]+))?")
# The claim list opens a parenthesis and ends at its close or at a "; note".
CLAIM_LIST_PATTERN = re.compile(rf"\(({CLAIM_SPAN}(?:, {CLAIM_SPAN})*)(?=[);])")
CLAIM_RANGE_LINE_PATTERN = re.compile(r"\((K-[0-9]+) to K-([0-9]+)\)")
UNESCAPED_PIPE_PATTERN = re.compile(r"(?<!\\)\|")
FIRST_SECTION_PATTERN = re.compile(r"^## ", re.MULTILINE)
DEFAULT_CLAIM_RANGE_SEPARATOR = "–"
SHORTEST_LISTED_CLAIM_RANGE = 3
DOMAIN_INDEX_HOLDS_CELL = 2
TRAILING_NUMBER_PATTERN = re.compile(r"([0-9]+)$")
ACCEPTANCE_ID_PATTERN = re.compile(r"([^\s:]+):")
ACCEPTANCE_ITEM_PATTERN = re.compile(r"(AC-[^\s:]+): \S.*")
ACCEPTANCE_ITEM_FORM = '"AC-<id>: <text>"'
PROPOSED_FIELD = "proposed_acceptance"
# One line of 1 to 2,000 characters whose first is not white space; the control plane checks the same rule.
ITEM_TEXT_PATTERN = re.compile(r"(?=\S)[^\x00-\x1f\x7f\x85\u2028\u2029]{1,2000}")
CLICKED_ITEM_ID = re.compile(r"AC-[A-Za-z0-9._-]+")
ITEM_TAG_PATTERN = re.compile(r"t[0-9a-f]{8}")
NEXT_FEATURE = "next"
NEW_FEATURE_STATUS = "pending"
FEATURE_NUMBER_WIDTH = 3
FEATURE_FIELDS = ("id", "iteration", "title", "status", "priority", "depends_on", "parallel_with", "acceptance", "decision_refs", "passes_review", "artifact_rev", "legacy_ids")
# One lower-case word or kebab-case words; digits are allowed (oauth2, 2fa).
LABEL_PATTERN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
NOT_IN_A_LABEL = re.compile(r"[^a-z0-9]+")
LABEL_FORM_FIX = "use lower-case letters, digits and hyphens"
SEVERITIES = ("critical", "major", "minor", "trivial")
NO_SEVERITY = "none"
NO_BRIEF = NO_SEVERITY
NO_LABELS_IN_USE = "no labels or tags in use."
# What two words may differ by and still be one word. The colon is one: a tag such as zone:security is the word zone-security.
LABEL_SEPARATORS = re.compile(r"[\s_.:-]+")
ITERATION_FIELDS = ("id", "goal", "done_when", "acceptance", "artifact_rev", "legacy_ids")
QA_BLOCK_PATTERN = re.compile(r"^## (\S+) · ", re.MULTILINE)
QA_DECISION_PATTERN = re.compile(r"^- \*\*Decision:\*\* (.+)$", re.MULTILINE)
PRE_STANDARD_DECISION = "none (pre-standard)"
PLAIN_YAML_TEXT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/@+-]*")
YAML_RESERVED_WORDS = ("null", "true", "false", "yes", "no", "on", "off", "~")
INTEGER_TEXT = re.compile(r"-?[0-9]+")
# YAML 1.1 and 1.2 readers turn these into numbers, so such text is always quoted.
NUMBER_LIKE_TEXT = re.compile(r"[-+]?(\.[0-9]+|[0-9][0-9_]*(\.[0-9_]*)?)([eE][-+]?[0-9]+)?|0x[0-9A-Fa-f]+|0o[0-7]+|[0-9]+(:[0-9]+)+")
INLINE_LIST_MAX_WIDTH = 100
NONE_GIVEN = "none"
SOURCE_NOT_GIVEN = "not given"
OPEN_ANSWER_TEXT = "_Open._"
ESCALATED_NOTE = "Escalated; take another task."
CLAIM_REASON = "Claimed for processing (STANDARD §11)."
CLAIM_RELEASE_REASON = "Claim released; the question waits in the inbox again (STANDARD §11)."
QUESTION_DEFAULTS = {"to": "architecture", "kind": "decision", "scope": "module"}
# A same-text revision may change these; the body sections change only with --reword.
QUESTION_METADATA_FLAGS = ("priority", "category", "to", "kind", "scope")
REWORDED_FROM_FIELD = "reworded_from"
REOPENED_FROM_FIELD = "reopened_from"
# Fields that belong to one write: a revised question never inherits them from the revision before.
PER_WRITE_FIELDS = ("recorded_at", "recorded_by", "provenance", "why", "meeting", REWORDED_FROM_FIELD, REOPENED_FROM_FIELD, "markers_lifted_by")
ENVELOPE_FIELDS = ("id", "recorded_at", "recorded_by", "provenance", "why", "source", "meeting", "supersedes", "legacy_ids")

MEMORY_BRANCH = "main"
SUBJECT_MAX_LENGTH = 72
SUBJECT_ELLIPSIS = "…"
NO_REASON = "No reason given."
UNSPECIFIED_JOB = "unspecified"
MAX_LISTED_UNCOMMITTED = 5
GIT_TIMEOUT_SECONDS = 30.0
GIT_TIMEOUT_ENV = "HARNESS_GIT_TIMEOUT_SECONDS"
TERMINATE_GRACE_SECONDS = 5.0
GIT_IDENTITY_KEYS = ("user.name", "user.email")
AGENT_AUTHOR_NAME_ENV = "HARNESS_GIT_AUTHOR_NAME"
AGENT_AUTHOR_EMAIL_ENV = "HARNESS_GIT_AUTHOR_EMAIL"
DEFAULT_AGENT_AUTHOR_NAME = "Helm agents"
DEFAULT_AGENT_AUTHOR_EMAIL = "helm-agents@noreply.invalid"
# git log --format=%x1e%b puts this separator before each commit body.
LOG_RECORD_SEPARATOR = "\x1e"
# Each entry of git status --porcelain -z is "XY <path>".
PORCELAIN_STATUS_WIDTH = 3
UNTRACKED_STATUS = "??"
ROADMAP_FILE_NAME = "roadmap.json"
DOMAIN_INDEX_ROW_FORM = "| [{topic}]({topic}) | what it holds | open it when | date |"
SHORT_SHA_LENGTH = 9
# Hooks such as gitleaks colour their output; warnings should be plain text.
TERMINAL_COLOUR_CODE = re.compile(r"\x1b\[[0-9;]*m")
HOOK_RULE_ID = re.compile(r"RuleID:\s+(\S+)")
COMMIT_REFUSED_EXIT_CODE = 3
DECISIONS_INDEX_HEADER = """# Decisions index

Written by the CLI. One row per decision, sorted by prefix (D-T, D-CTO, D-CEO), then by number. Never edit by hand.

| Id | Date | Modules | Category | Status | Decision in one line |
|---|---|---|---|---|---|
"""
# The views show a decision's title cut to this many characters, the last an ellipsis; its file and search keep the whole text.
TITLE_CUT = 350
# A migrated roadmap item stays pre-standard only while these fields and its state match the migration commit in every later revision.
PRE_STANDARD_IDENTITY_FIELDS = {"feature": ("title", "iteration", "acceptance", "legacy_ids"), "iteration": ("goal", "acceptance", "legacy_ids")}
# The .env blocker fails closed; doctor checks that it is there and that settings.json runs it.
CLAUDE_DIR_ENV = "HARNESS_CLAUDE_DIR"
ENV_BLOCKER_HOOK = "block_env_access.py"
# The hook files are in the harness copy itself, so the settings entry names them from the project root.
ENV_BLOCKER_HOOK_REFERENCE = f"{HARNESS_ROOT.name}/hooks/{ENV_BLOCKER_HOOK}"
ENV_BLOCKER_TOOLS = ("Read", "Write", "Edit")
ALL_TOOLS_MATCHER = "*"
SHELL_COMMENT = re.compile(r"(?:^|(?<=\s))#")
LOCAL_SETTINGS_FILE = "settings.local.json"
DISABLE_ALL_HOOKS = "disableAllHooks"
DIGEST_DIR_NAME = "digest"
DIGEST_WINDOW_DAYS = 7
# Auto-compact: the gate hook, the state module doctor reads the forced-compaction log through, and the settings key.
AUTO_COMPACT_GATE_HOOK = "compaction_gate.py"
AUTO_COMPACT_GATE_HOOK_REFERENCE = f"{HARNESS_ROOT.name}/hooks/{AUTO_COMPACT_GATE_HOOK}"
AUTO_COMPACT_STATE_FILE = "compaction_state.py"
AUTO_COMPACT_STATE_MODULE_NAME = "helm_compaction_state"
AUTO_COMPACT_WINDOW_KEY = "autoCompactWindow"
AUTO_COMPACT_WINDOW_ENV = "CLAUDE_CODE_AUTO_COMPACT_WINDOW"
AUTO_COMPACT_STATE_FOLDER = "compaction"
FORCED_COMPACTION_DAYS = 7
INSTALL_RECORD_PARTS = (CONTROL_FOLDER, "install.json")
ISO_DATE_LENGTH = len("YYYY-MM-DD")
ISO_DAY_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
DIGEST_TABLE_HEAD_LINES = 2
DECISIONS_SECTION = "Decisions pending review"
ESCALATIONS_SECTION = "Open escalations"
WARNINGS_SECTION = "Open warnings"
CONFIRMED_SECTION = "Confirmed unchanged"
SUMMARY_SECTION = "Summary"
DECISION_COLUMNS = ("Decision", "Module", "Question", "Helm answer", "Precedent", "Verdict")
ESCALATION_COLUMNS = ("Escalation", "Module", "Question", "Reason", "Waiting teams")
WARNING_COLUMNS = ("Warning", "Module", "Feature", "Level")
EMPTY_TABLE_CELL = "none"
GATED_DECISION_PREFIX = "D-CTO-"
PERCENT_SCALE = 100
OK_VERDICT = "ok"
NO_VERDICTS = "no verdicts"
VERDICT_FORMS = "ok, no: <correct answer> or clarify: <the narrower rule>"
VERDICT_CELL_PATTERN = re.compile(r"ok|(?:no|clarify): \S.*")
LEAD_SETTLED_MARKER = "[lead-settled Helm phase]"
DIGEST_REASON = "Daily digest of decisions pending review and open escalations (STANDARD §6.7)."
VERDICT_REASON = f"{OWNER_NAME}'s digest verdict (STANDARD §6.7)."
REC_TAG_PREFIX = "rec:"
REC_TAG_NONE = "rec:none"
REC_TAG_HEX_LENGTH = 8
REC_TAG_PATTERN = re.compile(rf"rec:[0-9a-f]{{{REC_TAG_HEX_LENGTH}}}")
HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
ASCII_WHITESPACE_RUN = re.compile(r"[ \t\n\r\f\v]+")
FRONTMATTER_FENCE = "---\n"
QUESTION_TAG_SECTION = "What the team would do"
ESCALATION_TAG_SECTION = "Recommendation"
DECISION_TAG_SECTION = "Decision"
OPTION_SECTIONS = {"Q": "Options the team sees", "E": "Options"}
BOLD_MARKER = "**"
OPTION_BULLET = re.compile(r"^- (?:\*\*)?([A-Z])[.:][ \t]*.+?(?=^\S|^[ \t]*$|\Z)", re.MULTILINE | re.DOTALL)  # only an indented line continues an option
OPTION_LABEL = re.compile(r"([A-Z])(?:[.:]|,(?=\s|$))[ \t]*")  # an option's letter opening a text: "A: ..." or "A.Count", never "A,B"
APPROVED_LEAD = "{owner} approved: "
APPROVED_OPTION_LEAD = "{owner} approved option {letter}: "
CHOSEN_OPTION_LEAD = "{owner} chose option {letter}: "
# The lead of a bottom line made from the owner's own words, by his choice; none ends in a full stop, so his words stay in the first sentence.
OWN_WORDS_LEADS = {"answer": "{owner} answered: ", "no": "{owner} said no: ", "clarify": "{owner} narrowed it: "}
ESCALATION_ID_PATTERN = re.compile(r"E-[0-9]{4,}")
TAGGED_RECORD_ID_PATTERNS = (QUESTION_ID_PATTERN, ESCALATION_ID_PATTERN, DECISION_ID_PATTERN)  # the records a rec tag governs, in the order `find_tagged_record` looks them up
OWNER_KEY_NAME = "HELM_CONTROL_PLANE_ENCRYPTION_KEY"
OWNER_PROOF_ENV = "HARNESS_OWNER_PROOF"
OWNER_VARIABLES = (OWNER_KEY_NAME, OWNER_PROOF_ENV)
OWNER_KEY_MIN_BYTES = 32
CLI_PROOF_LABEL = b"helm-control-plane/cli-proof/v1"
OWNER_PROOF_PATTERN = re.compile(r"v1\.([0-9]{1,12})\.([0-9a-f]{64})")
PROOF_MAX_AGE_SECONDS = 30
PROOF_MAX_AHEAD_SECONDS = 5
UNSIGNED_OWNER_FLAGS = ("--json", "--dry-run")
ENV_FILE_NAME = ".env"
ENV_EXPORT_PREFIX = re.compile(r"export\s+")
ENV_QUOTES = ("\"", "'")
ENV_INLINE_COMMENT = " #"
PANE_RECORDER = "control-pane"
PANE_SOURCE_PREFIX = f"{OWNER_NAME} via control pane"
PANE_WHY = f"{OWNER_NAME}'s own answer given in the control plane"
PANE_CHANNEL = "control-pane"
PANE_CURSOR_FILE_NAME = "helm-pane-cursor"  # in the state folder; helm-ritual step 4a reads it
CHANNEL_TRAILER_KEY = "Channel"
REC_TAG_TRAILER_KEY = "Rec-Tag"
OWNER_COMMAND = "owner"
OWNER_ANSWER_MODES = ("approve", "answer", "partial")
OWNER_VERDICTS = (OK_VERDICT, "no", "clarify")
WORDLESS_CHOICES = ("approve", OK_VERDICT)
MAX_OWNER_WORDS = 2000
OWNER_EXIT_CODES = {"written": 0, "preview": 0, "refused": 1, "stopped": COMMIT_REFUSED_EXIT_CODE}
TRAILER_FIELD_SEPARATOR = "\x1f"
REFUSED_PREFIX = "refused: "
RECORD_TRAILER_KEY = "Record"
CONVERSE_ACTION = "converse"
STATUS_ACTION = "status"
STATUS_RECORD_LABEL = "{feature_id} status"
STATUS_MOVE = "{from_status} → {to_status}"
STATUS_TRAILER_KEY = "Status"
STATUS_REASON = "{owner}'s status change in the control plane (STANDARD section 6.10)."
STATUS_ECHO = "Recorded via control plane: {feature_id} {move}"
DONE_MOVE_END = " → done"  # how the Status trailer of a commit that set a feature done ends
OWNER_DONE_NOTE = "done by the owner's status write in the control plane, in place of review and evidence"
STALE_STATUS = "{feature_id} is {current}, not {shown}: it changed after the page showed it; reload and choose again"
BUSY_WRITE = "{paths} changed while the {label} was being written; try again"
UNCHANGED_STATUS = "{feature_id} is already {current}; nothing to change"
UNREADABLE_ROADMAP = "{path} cannot be read: {problem}; make it readable and writable by the user the harness runs as, then send it again"
NOT_TEXT_ROADMAP = "{path} is not valid UTF-8 text ({problem}); fix it by hand first"
GIT_FAILED_WRITE = "git failed before the {label} was written: {failure}; nothing was written; send it again once git answers"
# The refusal kinds a page acts on without reading the reason: the status moved, or another writer was in the file.
STALE_REFUSAL = "stale"
BUSY_REFUSAL = "busy"
OTHER_REFUSAL = "other"
CONVERSATIONS_FOLDER = "conversations"
CONVERSATIONS_SECTION = "Conversations"
CONVERSATION_STEP = "converse"
COMMENT_KIND = "comment"
CHECKLIST_ACTION = "checklist"
CLICK_SOURCE_END = "; checklist click"  # ends the source of a click's decision and of no other pane write, whose source ends in its rec tag
CLICK_TITLE = re.compile(r"\S+: (AC-\S+) (approved|rejected)(?: \((Q-\S+)\))?")  # as `checklist_write` words it
# What a guarded step tells the caller when git was cut off after its commit may have landed: what to do, which differs by step.
# A step with no entry of its own is told what a conversation turn is.
TURN_HEAD_MOVED_ADVICE = "the turn may be written; send the turn again, and it is reported written with no new commit if it was"
HEAD_MOVED_ADVICE = {
    CONVERSATION_STEP: TURN_HEAD_MOVED_ADVICE,
    STATUS_ACTION: "the status may be written; reload the page to see the status now",
    CHECKLIST_ACTION: "the change may be written; reload the page to see the checklist now",
    COMMENT_KIND: "the comment may be written; read the record's history before you send it again",
}
THREAD_COMMAND = "thread"
THREAD_ADD = "add"
THREAD_SHOW = "show"
COMMENT_RECORD_LABEL = "{record_id} comment"
COMMENT_REASON = "A comment in the record's history; it decides nothing (STANDARD section 6.16)."
OWNER_COMMENT_ECHO = "Recorded via control plane: comment on {record_id}"
OWNER_COMMENT_ALREADY_WRITTEN = "Recorded via control plane: this comment on {record_id} was already written; nothing new was committed"
COMMENT_ADDED = "{record_id}: comment added to its history"
ROLE_ENV = "HARNESS_ROLE"
TEAM_ROLE_PREFIX = "team:"
SHORT_SESSION_ID_LENGTH = 8
CONVERSATION_KIND = "conversation"
CONVERSATION_STAMP_FORMAT = "%Y%m%dT%H%M%SZ"
CONVERSATION_WHY = "{owner}'s conversation about {record_id} in the control plane, written turn by turn."
CONVERSATION_REASON = "{owner}'s conversation turn, written through the control plane (STANDARD section 6.15)."
CONVERSATION_RECORD_LABEL = "{record_id} conversation turn"
CONVERSATION_PREVIEW = "conversation turn on {record_id}"
CONVERSATION_ECHO = "Recorded via control plane: conversation turn on {record_id} ({rec_tag}) in {path}"
CONVERSATION_LINE = "- {day} · {path} · {title}"
CONVERSATION_LINE_PATTERN = re.compile(rf"^- \S+ · ({CONVERSATIONS_FOLDER}/\S+\.md) · ")  # one line, in the shape CONVERSATION_LINE writes it
UNFINISHED_WRITE = "conversations/{record_id} holds an unfinished write; run harness doctor and the command it names, then send the turn again"
CLEAR_COMMAND = "converse-clear"
NOTHING_TO_CLEAR = "nothing to clear for {record_id}"
OTHER_WRITERS_CHANGE = "{record_id} has uncommitted changes from another harness write; wait for it to commit, then {again}"
CLEARED_FILE = "cleared {path}"
CLEARED_LINE = "cleared the uncommitted line in {path}: {line}"
CLEARED_SUMMARY = "cleared {count} leftover(s) under conversations/{record_id}/; nothing was committed"
CONVERSATION_ROW_WORDS = "{turns} turn(s): {title}"
CONVERSATION_ALREADY_WRITTEN = "Recorded via control plane: this turn on {record_id} was already written; nothing new was committed"
TURN_MARKER = "<!-- turn {turn_id} -->"
TURN_ID_PATTERN = re.compile(r"[0-9a-f]{32}")
BODY_DIGEST_PATTERN = re.compile(r"[0-9a-f]{64}")
MAX_TURN_BYTES = 65536
MAX_CONVERSATION_BYTES = 262144
MAX_CONVERSATION_TITLE = 120
INDEX_LOCK_POLL_SECONDS = 0.1
COMMIT_DEADLINE_MARGIN_SECONDS = 5
COMMIT_OUT_OF_TIME = "the write ran out of time before its commit; nothing was written; send the turn again"
INDEX_LOCKED = "the memory's git index is locked by another write; {again} in a minute"
# Twelve digits reach past the year 30000, and keep int() far from Python's 4300-digit refusal to read a number.
DEADLINE_PATTERN = re.compile(r"[0-9]{1,12}")
PANE_STEP_KINDS = {"claim": "claim", "answer": "partial", "verdict": "verdict", "decision": "decision", CONVERSATION_KIND: CONVERSATION_KIND, STATUS_ACTION: STATUS_ACTION, COMMENT_KIND: COMMENT_KIND, CHECKLIST_ACTION: CHECKLIST_ACTION}
PANE_COMMIT_LABEL = re.compile(rf"[^:]+: (\S+) ({'|'.join(PANE_STEP_KINDS)})\b")
PARTIAL_LINE_PATTERN = re.compile(r"^- [0-9]{4}-[0-9]{2}-[0-9]{2} · (\S+) · (.*)$", re.MULTILINE)
CLAIM_WORDS = "claimed"
UNKNOWN_PANE_KIND = "pane commit"
PANE_LOG_FIELDS = ("sha", "committed_at", "subject", "channel", "rec_tag", "records", "status_move")
OWNER_RECORDS_SECTION = "Owner records"
OWNER_RECORD_COLUMNS = ("Owner record", "Kind", "Channel", "Words", "Commit")
OWNER_WORDS_CELL_LENGTH = 120
HELM_CHAT_SOURCE_PREFIX = "Helm chat"
RELAYED_SOURCE_WORD = "relayed"
HELM_CHAT_CHANNEL = "helm-chat"
RELAYED_CHANNEL = "relayed"
FLAGGED_OTHER_CHANNEL = "other (flagged)"
FLAGGED_PANE_CHANNEL = "control-pane (flagged: no Channel trailer)"
DIGEST_INTRO = (
    "Verdicts: `ok` · `no: <correct answer>` · `clarify: <the narrower rule>`. The text of a `no` or `clarify` becomes the new D-T; "
    "a question for Helm is not a verdict. Only the CLI writes the Verdict cell (STANDARD 6.7)."
)
QA_HEADER = "# {module} · answered questions\n\nAppend-only. The module team appends one block through the CLI when it reads an `answered` or `corrected` outbox file.\n"


def utc_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def default_author() -> str:
    if OWNER_CHANNEL.get() is not None:
        return PANE_RECORDER
    return os.environ.get("HARNESS_AGENT", "claude-code")


def is_helm_session(session_id: str) -> bool:
    """Whether this is the session whose full id the project's role file holds, the rule the hooks know Helm by."""
    id_file = helm_session_file() if session_id else None
    if id_file is None:
        return False
    try:
        return id_file.read_text().strip() == session_id
    except (OSError, ValueError):
        return False


def writing_author() -> Author:
    """Who a history entry says wrote it: the owner only inside the owner channel, whose proof was checked; any other call is a
    session, named by its role and the start of its session id."""
    if OWNER_CHANNEL.get() is not None:
        return Author(kind=OWNER_AUTHOR, label=OWNER_NAME)
    session_id, role = os.environ.get(SESSION_ID_ENV, ""), os.environ.get(ROLE_ENV, "")
    if is_helm_session(session_id):
        session_name = HELM_MODULE
    elif role.startswith(TEAM_ROLE_PREFIX):
        session_name = role.removeprefix(TEAM_ROLE_PREFIX)
    else:
        session_name = default_author()
    return Author(kind=SESSION_AUTHOR, label=one_line(f"{session_name} · {session_id[:SHORT_SESSION_ID_LENGTH]}" if session_id else session_name))


def comma_list(raw: str | None) -> list[str]:
    return [item.strip() for item in raw.split(",") if item.strip()] if raw else []


def one_line(text: str) -> str:
    return " ".join(text.split())


def table_row(*cells: object) -> str:
    return "| " + " | ".join(str(cell) for cell in cells) + " |"


def table_cell(text: str) -> str:
    """Keep a markdown table row on one line and its columns intact."""
    return one_line(text).replace("|", "\\|")


def refuse(message: str) -> SystemExit:
    return SystemExit(f"refused: {message}")


# ---------------------------------------------------------------- YAML frontmatter


def yaml_value(value: object) -> str:
    """One-line YAML for the values records hold; anything not plainly safe is written as a JSON (YAML double-quoted) string."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, list):
        return "[" + ", ".join(yaml_value(item) for item in value) + "]"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{key}: {yaml_value(item)}" for key, item in value.items()) + "}"
    text = str(value)
    plain = PLAIN_YAML_TEXT.fullmatch(text) and not NUMBER_LIKE_TEXT.fullmatch(text)
    if plain and text.lower() not in YAML_RESERVED_WORDS and not text.endswith(":"):
        return text
    return json.dumps(text, ensure_ascii=False)


def split_flow_items(inner: str) -> list[str]:
    items: list[str] = []
    depth, in_quotes, current = 0, False, ""
    for index, character in enumerate(inner):
        if character == '"' and (index == 0 or inner[index - 1] != "\\"):
            in_quotes = not in_quotes
        if not in_quotes and character in "[{":
            depth += 1
        elif not in_quotes and character in "]}":
            depth -= 1
        if character == "," and depth == 0 and not in_quotes:
            items.append(current.strip())
            current = ""
            continue
        current += character
    items.append(current.strip())
    return items


def parse_yaml_value(raw_value: str) -> object:
    text = raw_value.strip()
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        return [parse_yaml_value(item) for item in split_flow_items(inner)] if inner else []
    if text.startswith("{") and text.endswith("}"):
        inner = text[1:-1].strip()
        return {key.strip(): parse_yaml_value(item) for key, _, item in (entry.partition(":") for entry in split_flow_items(inner))} if inner else {}
    if text.startswith('"'):
        return json.loads(text)
    if text.startswith("'") and text.endswith("'"):
        return text[1:-1].replace("''", "'")
    if text in ("", "null", "~"):
        return None
    if text in ("true", "false"):
        return text == "true"
    if INTEGER_TEXT.fullmatch(text):
        return int(text)
    return re.split(r"\s+#", text, maxsplit=1)[0]


def parse_frontmatter(header: str) -> dict:
    fields: dict = {}
    block_list_key: str | None = None
    for line in header.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if block_list_key and stripped.startswith("- "):
            fields[block_list_key].append(parse_yaml_value(stripped[2:]))
            continue
        key, _, value = line.partition(":")
        if line.startswith((" ", "\t")):
            continue
        block_list_key = key.strip() if not value.strip() else None
        fields[key.strip()] = [] if block_list_key else parse_yaml_value(value)
    return fields


@dataclass
class RecordFile:
    """A record file: frontmatter fields in file order, and the Markdown body after them."""

    path: Path
    fields: dict
    body: str

    @property
    def record_id(self) -> str:
        return self.fields.get("id") or self.path.name.removesuffix(".md")

    def section(self, heading: str) -> str:
        return section_text(self.body, heading)

    def render(self) -> str:
        return render_record(self.fields, self.body)


def render_record(fields: dict, body: str) -> str:
    """Every record the CLI writes passes here, so its tags are always stored in one form."""
    stored = {**fields, "tags": normalised_tag_list(fields["tags"])} if fields.get("tags") is not None else fields
    header = "".join(f"{key}: {yaml_value(value)}\n" for key, value in stored.items())
    return f"---\n{header}---\n{body}"


def parse_record_text(path: Path, text: str) -> RecordFile:
    if not text.startswith("---\n"):
        raise ValueError(f"{path.name} has no frontmatter")
    header, separator, body = text[len("---\n"):].partition("\n---\n")
    if not separator:
        header, separator, body = text[len("---\n"):].partition("---\n")
    if not separator:
        raise ValueError(f"{path.name} has no closing frontmatter line")
    return RecordFile(path, parse_frontmatter(header), body)


def read_record(path: Path) -> RecordFile:
    return parse_record_text(path, path.read_text())


def section_text(body: str, heading: str) -> str:
    match = re.search(rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", body, re.DOTALL | re.MULTILINE)
    return match.group(1).strip() if match else ""


def replace_section(body: str, heading: str, new_text: str) -> str:
    pattern = re.compile(rf"(^## {re.escape(heading)}\n)(.*?)(?=^## |\Z)", re.DOTALL | re.MULTILINE)
    if pattern.search(body):
        return pattern.sub(lambda match: f"{match.group(1)}{new_text}\n\n" if match.end() < len(body) else f"{match.group(1)}{new_text}\n", body, count=1)
    return f"{body.rstrip()}\n\n## {heading}\n{new_text}\n"


def body_title(body: str) -> str:
    for line in body.splitlines():
        if line.startswith("# "):
            return line.partition(" · ")[2] or line[2:]
    return ""


def bullet_list(items: list[str]) -> str:
    return "\n".join(f"- {item}" for item in items) if items else NONE_GIVEN


def record_number(record_id: str) -> int:
    match = TRAILING_NUMBER_PATTERN.search(record_id)
    return int(match.group(1)) if match else 0


# ---------------------------------------------------------------- roadmap.json


def format_json(value: object, indent: int = 0, line_prefix_width: int = 0) -> str:
    """Two-space JSON like the roadmap template: a short list of scalars stays on its line."""
    pad = "  " * indent
    if isinstance(value, dict):
        if not value:
            return "{}"
        entries = []
        for key, item in value.items():
            key_text = f'{pad}  {json.dumps(key, ensure_ascii=False)}: '
            entries.append(key_text + format_json(item, indent + 1, len(key_text)))
        return "{\n" + ",\n".join(entries) + f"\n{pad}}}"
    if isinstance(value, list):
        if not value:
            return "[]"
        if all(not isinstance(item, (dict, list)) for item in value):
            inline = "[" + ", ".join(json.dumps(item, ensure_ascii=False) for item in value) + "]"
            if line_prefix_width + len(inline) <= INLINE_LIST_MAX_WIDTH:
                return inline
        item_pad = f"{pad}  "
        return "[\n" + ",\n".join(item_pad + format_json(item, indent + 1, len(item_pad)) for item in value) + f"\n{pad}]"
    return json.dumps(value, ensure_ascii=False)


def acceptance_ids(acceptance: list[str] | None) -> list[str]:
    return [match.group(1) for item in acceptance or [] if (match := ACCEPTANCE_ID_PATTERN.match(item))]


class ProposedItem(TypedDict):
    """A checklist item that waits for the owner's answer, and the question that asks."""

    item: str
    question: str


def proposed_items(feature: dict, question_id: str | None = None) -> list[str]:
    """The items that wait on a feature: all of them, or those one question proposes."""
    entries: list[ProposedItem] = feature.get(PROPOSED_FIELD) or []
    return [entry["item"] for entry in entries if question_id in (None, entry["question"])]


def item_tag(item: str) -> str:
    """The tag of one raw checklist item, id included: "t" and 8 lower-case hex digits. Every character counts, and a lone
    surrogate, which a JSON escape can hold, is hashed and not an error."""
    return "t" + hashlib.sha256(item.encode("utf-8", "surrogatepass")).hexdigest()[:REC_TAG_HEX_LENGTH]


@dataclass
class Roadmap:
    path: Path
    data: dict

    @cached_property
    def commits_touching(self) -> list[PaneCommit]:
        """`git log` of this file, oldest first and from every channel, read once per roadmap; empty when git cannot say."""
        try:
            return pane_commits(self.path.parent, "--", self.path.name, every_channel=True)
        except (GitFailure, GitNotFound):
            return []

    @property
    def module(self) -> str:
        return self.path.parent.name

    @property
    def iterations(self) -> list[dict]:
        return self.data.get("iterations", [])

    @property
    def features(self) -> list[dict]:
        return self.data.get("features", [])

    def iteration(self, iteration_id: str) -> dict | None:
        return next((iteration for iteration in self.iterations if iteration.get("id") == iteration_id), None)

    def feature(self, feature_id: str) -> dict | None:
        return next((feature for feature in self.features if feature.get("id") == feature_id), None)

    def item_ids(self) -> set[str]:
        return {item.get("id") for item in [*self.iterations, *self.features]}

    def item(self, kind: str, item_id: str) -> dict | None:
        """A feature or an iteration by id; kind is "feature" or "iteration"."""
        return self.feature(item_id) if kind == "feature" else self.iteration(item_id)

    def checklist_ids(self) -> set[str]:
        """Every checklist id the module holds, a waiting item's too: an id is unique in the module (STANDARD §4)."""
        return {item_id for holder in [*self.iterations, *self.features] for item_id in acceptance_ids([*as_list(holder.get("acceptance")), *proposed_items(holder)])}

    def text(self) -> str:
        return format_json(self.data) + "\n"


def next_record_number(numbers: Iterator[int] | list[int]) -> int:
    """One past the highest number in use outside the fixture range; a number that would land in the range jumps past it."""
    following = max((number for number in numbers if number not in FIXTURE_NUMBERS), default=0) + 1
    return FIXTURE_NUMBERS.stop if following in FIXTURE_NUMBERS else following


# ---------------------------------------------------------------- files and locks

_held_locks: set[Path] = set()


@contextmanager
def ledger_lock(folder: Path) -> Iterator[None]:
    """Serialise writers on one folder; re-entrant inside one process so a record write may commit under the same lock."""
    folder.mkdir(parents=True, exist_ok=True)
    lock_path = folder.resolve() / LOCK_FILE_NAME
    if lock_path in _held_locks:
        yield
        return
    with open(lock_path, "w") as lock_handle:
        fcntl.flock(lock_handle, fcntl.LOCK_EX)
        _held_locks.add(lock_path)
        try:
            yield
        finally:
            _held_locks.discard(lock_path)
            fcntl.flock(lock_handle, fcntl.LOCK_UN)


def read_exact_text(path: Path) -> str:
    """The file's text with its line ends as they are; `read_text` would turn every CR and CRLF into LF, and a rewrite would then change bytes it was only meant to keep."""
    with path.open(newline="") as handle:
        return handle.read()


def universal_newlines(text: str) -> str:
    """`text` as `read_text` returns it: every CRLF and lone CR is an LF."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def replace_file_text(path: Path, text: str) -> None:
    """Replace a file in one step, so a reader never sees half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_name(f".{path.name}.tmp")
    try:
        temporary_path.write_text(text)
        os.replace(temporary_path, path)
    except BaseException:
        temporary_path.unlink(missing_ok=True)
        raise


@dataclass
class FileChange:
    """One file a record write creates, replaces or removes (text None)."""

    path: Path
    text: str | None
    new_record: bool = False


def apply_changes(changes: list[FileChange]) -> None:
    """All or nothing: every new path is checked first; on a failure, created files go and replaced files come back."""
    taken = [change.path for change in changes if change.new_record and change.path.exists()]
    if taken:
        raise refuse(f"{taken[0]} already exists; nothing was written")
    created: list[Path] = []
    replaced: dict[Path, str] = {}
    try:
        for change in changes:
            if change.path.exists() and change.path not in replaced:
                replaced[change.path] = read_exact_text(change.path)
            elif not change.path.exists():
                created.append(change.path)
            if change.text is None:
                change.path.unlink(missing_ok=True)
            elif change.new_record:
                change.path.parent.mkdir(parents=True, exist_ok=True)
                with open(change.path, "x") as record_handle:
                    record_handle.write(change.text)
            else:
                replace_file_text(change.path, change.text)
    except BaseException as failure:
        for path in reversed(created):
            path.unlink(missing_ok=True)
        for path, text in replaced.items():
            if disk_text(path) != text:  # a file whose own write failed still holds its text, and its folder may take no write
                replace_file_text(path, text)
        if isinstance(failure, Exception):
            raise refuse(f"{failure}; the write was rolled back and nothing was changed") from None
        raise


# ---------------------------------------------------------------- git (kept from v0)


class GitFailure(Exception):
    """A git step failed; the message is the reason shown to the person, and output is everything git and its hooks printed."""

    def __init__(self, message: str, output: str = "") -> None:
        super().__init__(message)
        self.output = output


class CommitRefused(GitFailure):
    """git refused the commit itself (a pre-commit hook, a missing identity); the record is on disk and untracked."""

    def __init__(self, message: str, *, hook_rejected: bool, hook_rule_ids: list[str], output: str = "") -> None:
        super().__init__(message, output)
        self.hook_rejected = hook_rejected
        self.hook_rule_ids = hook_rule_ids


class GitTimeout(GitFailure):
    pass


class CommitOutOfTime(GitTimeout):
    """A commit that could end after the caller's deadline is never started: the caller would answer, and the commit land after it."""


class GitNotFound(Exception):
    """git itself could not be run."""


def git_timeout_seconds() -> float:
    try:
        return float(os.environ.get(GIT_TIMEOUT_ENV) or GIT_TIMEOUT_SECONDS)
    except ValueError:
        return GIT_TIMEOUT_SECONDS


COMMIT_DEADLINE: ContextVar[int | None] = ContextVar("commit_deadline", default=None)


@contextmanager
def commit_deadline(deadline: int) -> Iterator[None]:
    """While set, `commit_files` starts no `git commit` that git's own timeout and a margin would carry past this unix second."""
    token = COMMIT_DEADLINE.set(deadline)
    try:
        yield
    finally:
        COMMIT_DEADLINE.reset(token)


def refuse_commit_past_deadline() -> None:
    """Refuses a commit that git's own timeout and the margin could carry past the signed deadline, so a turn the pane has given up on is never written."""
    deadline = COMMIT_DEADLINE.get()
    if deadline is not None and time.time() + git_timeout_seconds() + COMMIT_DEADLINE_MARGIN_SECONDS > deadline:
        raise CommitOutOfTime(COMMIT_OUT_OF_TIME)


def stop_process_group(process: subprocess.Popen[str]) -> None:
    """SIGTERM lets git remove its index.lock; hooks it started go down with the group."""
    with suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGTERM)
    try:
        process.communicate(timeout=TERMINATE_GRACE_SECONDS)
    except subprocess.TimeoutExpired:
        with suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        process.communicate()


def agent_author_environment(repo_root: Path | None = None) -> dict[str, str]:
    """A CLI write is authored by the agent identity; the committer stays the repo's own user.name and user.email.

    An override that names the repo's own identity would undo that, so it is ignored with a warning.
    """
    name = (os.environ.get(AGENT_AUTHOR_NAME_ENV) or "").strip() or DEFAULT_AGENT_AUTHOR_NAME
    email = (os.environ.get(AGENT_AUTHOR_EMAIL_ENV) or "").strip() or DEFAULT_AGENT_AUTHOR_EMAIL
    if repo_root is not None and (name, email) != (DEFAULT_AGENT_AUTHOR_NAME, DEFAULT_AGENT_AUTHOR_EMAIL):
        repo_name, repo_email = (git_config_value(repo_root, key) or "" for key in GIT_IDENTITY_KEYS)
        if (repo_name and name.casefold() == repo_name.casefold()) or (repo_email and email.casefold() == repo_email.casefold()):
            print(f"harness: warning: {AGENT_AUTHOR_NAME_ENV}/{AGENT_AUTHOR_EMAIL_ENV} names the repo's own identity; the agent author is used instead", file=sys.stderr)
            name, email = DEFAULT_AGENT_AUTHOR_NAME, DEFAULT_AGENT_AUTHOR_EMAIL
    return {**os.environ, "GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email}


def run_git(repo_dir: Path, *arguments: str, stdin_text: str | None = None, environment: dict[str, str] | None = None) -> str:
    """git gets the given environment, or this process's own, without the two owner variables, which it does not use."""
    timeout_seconds = git_timeout_seconds()
    source = os.environ if environment is None else environment
    git_environment = {name: value for name, value in source.items() if name not in OWNER_VARIABLES}
    try:
        process = subprocess.Popen(["git", "-C", str(repo_dir), *arguments], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True, env=git_environment)
    except FileNotFoundError:
        raise GitNotFound("git is not installed or not on PATH") from None
    try:
        stdout, stderr = process.communicate(stdin_text, timeout=timeout_seconds)
    except subprocess.TimeoutExpired:
        stop_process_group(process)
        raise GitTimeout(f"git {arguments[0]} timed out after {timeout_seconds:g}s") from None
    if process.returncode != 0:
        output_lines = TERMINAL_COLOUR_CODE.sub("", stderr.strip() or stdout.strip()).splitlines()
        raise GitFailure(output_lines[-1] if output_lines else f"git {arguments[0]} exited with {process.returncode}", "\n".join(output_lines))
    return stdout


def memory_repo_root(folder: Path) -> Path:
    """The git repo that holds this folder (the project memory in the real layout)."""
    resolved_folder = folder.resolve()
    try:
        repo_root = Path(run_git(resolved_folder, "rev-parse", "--show-toplevel").strip()).resolve()
    except GitTimeout:
        raise
    except GitFailure:
        raise GitFailure(f"{resolved_folder} is not in a git repository") from None
    if HARNESS_ROOT.is_relative_to(repo_root):
        raise GitFailure(f"{repo_root} contains the harness itself, so it is not a separate memory repo")
    return repo_root


def current_branch(repo_root: Path) -> str | None:
    try:
        return run_git(repo_root, "symbolic-ref", "--quiet", "--short", "HEAD").strip()
    except GitTimeout:
        raise
    except GitFailure:
        return None


def pre_commit_hook_rejects(repo_root: Path) -> bool:
    """Re-run the pre-commit hook (honouring core.hooksPath) to tell a hook rejection from other git failures."""
    try:
        run_git(repo_root, "hook", "run", "--ignore-missing", "pre-commit")
    except GitTimeout:
        return False
    except GitFailure:
        return True
    return False


def unstage(repo_root: Path, relative_paths: list[str]) -> None:
    """Best effort, so a later manual commit cannot sweep up a record that failed to commit here."""
    with suppress(GitFailure):
        run_git(repo_root, "reset", "--quiet", "--", *relative_paths)


def stageable_paths(repo_root: Path, relative_paths: list[str]) -> list[str]:
    """Paths that exist, plus removed paths git still tracks (a question moved to the archive)."""
    removed = [path for path in relative_paths if not (repo_root / path).exists()]
    tracked_removed = set(run_git(repo_root, "ls-files", "--", *removed).split("\n")) if removed else set()
    return [path for path in relative_paths if path not in removed or path in tracked_removed]


def existing_paths_text(written_paths: list[Path]) -> str:
    return ", ".join(str(path.resolve()) for path in written_paths if path.exists())


def commit_files(written_paths: list[Path], message: str) -> None:
    anchor = next((path for path in written_paths if path.exists()), written_paths[0])
    repo_root = memory_repo_root(anchor.parent)
    branch = current_branch(repo_root)
    if branch != MEMORY_BRANCH:
        raise GitFailure(f"{repo_root.name} is on {branch or 'a detached HEAD'}, not {MEMORY_BRANCH}")
    relative_paths = [str(path.resolve().relative_to(repo_root)) for path in written_paths]
    with ledger_lock(repo_root):
        relative_paths = stageable_paths(repo_root, relative_paths)
        if not relative_paths:
            return
        run_git(repo_root, "add", "--", *relative_paths)
        if not run_git(repo_root, "diff", "--cached", "--name-only", "--", *relative_paths).strip():
            return
        try:
            author_environment = agent_author_environment(repo_root)  # its git config calls take time, so they run before the deadline check
            refuse_commit_past_deadline()
            run_git(repo_root, "commit", "--quiet", "--file=-", "--", *relative_paths, stdin_text=message, environment=author_environment)
        except GitFailure as failure:
            if isinstance(failure, GitTimeout):
                unstage(repo_root, relative_paths)
                raise
            hook_rejected = pre_commit_hook_rejects(repo_root)
            unstage(repo_root, relative_paths)
            rule_ids = list(dict.fromkeys(HOOK_RULE_ID.findall(failure.output))) if hook_rejected else []
            if hook_rejected:
                reason = f"{failure}; the commit hook rejected it; the record may contain a secret: {existing_paths_text(written_paths)}"
            else:
                reason = str(failure)
            raise CommitRefused(reason, hook_rejected=hook_rejected, hook_rule_ids=rule_ids, output=failure.output) from None


def commit_refused_message(record_label: str, written_paths: list[Path], failure: CommitRefused) -> str:
    refused_by = "the pre-commit hook refused the commit" if failure.hook_rejected else "git refused the commit"
    rule_note = f" (hook rule id: {', '.join(failure.hook_rule_ids)})" if failure.hook_rule_ids else ""
    record_files = existing_paths_text(written_paths)
    next_step = "remove the flagged text from the file and commit it" if failure.hook_rejected else "fix the cause and commit the file"
    return (
        f"harness: error: record {record_label} is written at {record_files} but NOT committed: {refused_by}{rule_note}: {failure}. "
        f"Do not rerun this command (that makes a second record); {next_step}, or ask the lead."
    )


def commit_record(written_paths: list[Path], record_label: str, build_message: Callable[[], str]) -> str | None:
    """Commit what a write command wrote; nothing that goes wrong here may lose the record.

    A refused commit returns its message, so the command can exit non-zero; any other failure only warns.
    """
    try:
        commit_files(written_paths, build_message())
    except CommitRefused as failure:
        return commit_refused_message(record_label, written_paths, failure)
    except Exception as failure:
        print(f"harness: warning: record {record_label} written but not committed: {failure}", file=sys.stderr)
    return None


def compose_commit_message(owner: str, record_label: str, summary: str, reason: str, trailers: list[str | None]) -> str:
    subject = f"{owner}: {record_label} — {one_line(summary)}"
    if len(subject) > SUBJECT_MAX_LENGTH:
        subject = subject[: SUBJECT_MAX_LENGTH - len(SUBJECT_ELLIPSIS)].rstrip() + SUBJECT_ELLIPSIS
    trailer_block = "\n".join(one_line(trailer) for trailer in trailers if trailer)
    return f"{subject}\n\n{reason.strip()}\n\n{trailer_block}\n"


def job_trailer() -> str:
    return f"Job: {os.environ.get('HARNESS_JOB') or UNSPECIFIED_JOB}"


# ---------------------------------------------------------------- the memory repo


@dataclass
class LegacyHome:
    """Where an old task's records live since the v1.0 migration."""

    module: str
    iteration: str | None


class Memory:
    """The project memory in the STANDARD v1.0 layout."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.commit_refusals: list[str] = []

    @classmethod
    def current(cls) -> Memory:
        override = next((os.environ[name] for name in MEMORY_ENV_NAMES if os.environ.get(name)), None)
        return cls(Path(override or WORKSPACE_ROOT / MEMORY_FOLDER_NAME))

    @property
    def decisions_dir(self) -> Path:
        return self.root / "decisions"

    @property
    def inbox_dir(self) -> Path:
        return self.root / "inbox" / "helm"

    @property
    def processing_dir(self) -> Path:
        return self.inbox_dir / "processing"

    @property
    def question_dirs(self) -> list[Path]:
        return [self.inbox_dir, self.processing_dir, self.inbox_dir / "archive"]

    @property
    def archive_dir(self) -> Path:
        return self.inbox_dir / "archive"

    @property
    def escalations_dir(self) -> Path:
        return self.root / "escalations"

    @property
    def digest_dir(self) -> Path:
        return self.root / DIGEST_DIR_NAME

    def outbox_dir(self, team: str) -> Path:
        return self.root / "outbox" / team

    def module_dir(self, module: str) -> Path:
        return self.root / "modules" / module

    def relative(self, path: Path) -> str:
        return str(path.relative_to(self.root))

    def standard_label(self) -> str:
        """The version this memory's own STANDARD.md names; a view says it is unknown rather than fail or guess."""
        try:
            version = read_record(self.root / STANDARD_FILE_NAME).fields.get("schema_version")
        except (OSError, ValueError):
            return UNKNOWN_STANDARD_LABEL
        is_version = isinstance(version, str) and STANDARD_VERSION_TEXT.fullmatch(version)
        return f"STANDARD v{version}" if is_version else UNKNOWN_STANDARD_LABEL

    def lock(self) -> AbstractContextManager[None]:
        return ledger_lock(self.root)

    def modules(self) -> list[str]:
        modules_root = self.root / "modules"
        if not modules_root.is_dir():
            return []
        return sorted(path.name for path in modules_root.iterdir() if (path / "roadmap.json").exists() or (path / "dossier.md").exists())

    def roadmap(self, module: str) -> Roadmap:
        path = self.module_dir(module) / "roadmap.json"
        if not path.exists():
            raise refuse(f"module {module} has no roadmap.json")
        try:
            data = json.loads(path.read_text())
        except ValueError as failure:
            raise refuse(f"{self.relative(path)} is not valid JSON ({failure}); fix it by hand first") from None
        if not isinstance(data, dict):
            raise refuse(f"{self.relative(path)} is not a JSON object; fix it by hand first")
        return Roadmap(path, data)

    def records_in(self, folder: Path, prefix: str = "") -> list[RecordFile]:
        if not folder.is_dir():
            return []
        paths = [path for path in folder.glob(f"{prefix}*.md") if path.name != "INDEX.md"]
        return [self.record(path) for path in sorted(paths, key=lambda path: (path.name.rsplit("-", 1)[0], record_number(path.stem)))]

    def record(self, path: Path) -> RecordFile:
        """One unreadable record file names itself in a refusal, instead of ending every listing command in a traceback."""
        try:
            return read_record(path)
        except (ValueError, OSError) as failure:
            raise refuse(f"{self.relative(path)} cannot be read ({failure}); fix it by hand first") from None

    def next_id(self, prefix: str, folders: list[Path], width: int = RECORD_NUMBER_WIDTH) -> str:
        pattern = re.compile(rf"{re.escape(prefix)}-([0-9]+)\.md")
        numbers = [int(match.group(1)) for folder in folders if folder.is_dir() for path in folder.iterdir() if (match := pattern.fullmatch(path.name))]
        return f"{prefix}-{next_record_number(numbers):0{width}d}"

    def decision(self, decision_id: str) -> RecordFile | None:
        path = self.decisions_dir / f"{decision_id}.md"
        return read_record(path) if DECISION_ID_PATTERN.fullmatch(decision_id) and path.exists() else None

    def require_decision(self, decision_id: str) -> RecordFile:
        decision = self.decision(decision_id)
        if decision is None:
            raise refuse(f"unknown decision {decision_id}")
        return decision

    def decisions(self) -> list[RecordFile]:
        return sorted(self.records_in(self.decisions_dir, "D-"), key=lambda record: decision_sort_key(record.record_id))

    def question(self, question_id: str) -> RecordFile | None:
        for folder in self.question_dirs:
            path = folder / f"{question_id}.md"
            if path.exists():
                return self.record(path)
        return None

    def escalation(self, escalation_id: str) -> RecordFile | None:
        path = self.escalations_dir / f"{escalation_id}.md"
        return read_record(path) if ESCALATION_ID_PATTERN.fullmatch(escalation_id) and path.exists() else None

    def require_question(self, question_id: str) -> RecordFile:
        question = self.question(question_id)
        if question is None:
            raise refuse(f"unknown question {question_id}")
        return question

    def questions(self) -> list[RecordFile]:
        return [record for folder in self.question_dirs for record in self.records_in(folder, "Q-")]

    def module_records(self, module: str, kind: str) -> list[RecordFile]:
        return self.records_in(self.module_dir(module) / kind)

    def domain_files(self, module: str) -> list[Path]:
        domain = self.module_dir(module) / "domain"
        return sorted(path for path in domain.glob("*.md") if path.name != "INDEX.md") if domain.is_dir() else []

    def legacy_home(self, old_name: str) -> LegacyHome | None:
        for module in self.modules():
            with suppress(SystemExit):
                roadmap = self.roadmap(module)
                for iteration in roadmap.iterations:
                    if old_name in (iteration.get("legacy_ids") or []):
                        return LegacyHome(module, iteration.get("id"))
                for item in [*roadmap.iterations, *roadmap.features]:
                    if any(str(legacy).startswith(f"{old_name}/") for legacy in item.get("legacy_ids") or []):
                        return LegacyHome(module, item.get("iteration") or item.get("id"))
        return None

    def legacy_feature(self, module: str, legacy_id: str) -> str | None:
        with suppress(SystemExit):
            for feature in self.roadmap(module).features:
                if legacy_id in (feature.get("legacy_ids") or []):
                    return feature.get("id")
        return None

    def require_module(self, name: str) -> str:
        """A known module, or a refusal that lists the modules there are."""
        if name in self.modules():
            return name
        known = ", ".join(self.modules()) or "none"
        raise refuse(f"unknown module '{name}' (no modules/{name}/ in {self.root}); modules: {known}")


def decision_sort_key(decision_id: str) -> tuple[int, int]:
    match = DECISION_ID_PATTERN.fullmatch(decision_id)
    if not match:
        return (len(DECISION_PREFIX_ORDER), 0)
    return (DECISION_PREFIX_ORDER.index(match.group(1)), int(match.group(2)))


# ---------------------------------------------------------------- record schemas


@dataclass(frozen=True)
class RecordSchema:
    """The §6 fields a record kind carries after the §5 envelope, and the values each closed field allows."""

    fields: tuple[str, ...]
    allowed: dict[str, tuple[str, ...]] = field(default_factory=dict)
    has_id: bool = True


RECORD_SCHEMAS = {
    "decision": RecordSchema(
        ("question", "modules", "scope", "category", "desk", "decided_by", "status", "precedents", "supersedes", "superseded_by", "criteria", "tags", "revisit_when"),
        {"scope": SCOPES, "category": CATEGORIES, "desk": DESKS, "status": DECISION_STATUSES},
    ),
    "question": RecordSchema(
        ("from", "to", "module", "scope", "category", "tags", "kind", "priority", "blocking", "feature", "status"),
        {"to": QUESTION_DESTINATIONS, "scope": SCOPES, "category": CATEGORIES, "kind": QUESTION_KINDS, "priority": PRIORITIES, "status": QUESTION_STATUSES},
    ),
    "escalation": RecordSchema(("question", "desk", "modules", "blocking", "reason", "status", "decision"), {"desk": DESKS, "status": ESCALATION_STATUSES}),
    "evidence": RecordSchema(("criterion", "feature", "checker", "artifact_rev", "result", "ref", "checked_at"), {"result": EVIDENCE_RESULTS}),
    "action": RecordSchema(("kind", "target", "status", "receipt", "outcome_of"), {"status": ACTION_STATUSES}),
    "answered": RecordSchema(("question", "decision", "status", "answered_by", "answered_at"), has_id=False),
    "corrected": RecordSchema(("question", "decision", "replaces", "change", "answered_by", "answered_at"), {"change": CORRECTION_CHANGES}, has_id=False),
    "escalated": RecordSchema(("question", "escalation", "status", "answered_by", "answered_at"), has_id=False),
    HELD_STATUS: RecordSchema(("question", "decision", "status", "answered_by", "answered_at"), {"status": (HELD_STATUS,)}, has_id=False),
}
REQUIRED_VALUES = {
    "decision": ("modules", "desk", "decided_by", "status"),
    "question": ("from", "module", "kind", "priority", "status"),
    "escalation": ("question", "reason", "status"),
    "evidence": ("criterion", "checker", "artifact_rev", "result"),
    "action": ("kind", "target", "status"),
    "answered": ("question", "decision", "answered_by"),
    "corrected": ("decision", "replaces", "change"),
    "escalated": ("question", "escalation"),
    HELD_STATUS: ("question", "decision", "answered_by"),
}


def envelope(
    record_id: str | None, provenance: str, why: str | None = None, source: str | None = None, meeting: str | None = None, bottom_line: str | None = None,
) -> dict:
    """The §5 envelope a new record starts with; why, source, meeting and bottom_line only when given."""
    fields: dict = {"id": record_id} if record_id else {}
    fields.update({"recorded_at": utc_now(), "recorded_by": default_author(), "provenance": provenance})
    if why and why.strip():
        fields["why"] = why.strip()
    if source:
        fields["source"] = source
    if meeting:
        fields["meeting"] = meeting
    fields["legacy_ids"] = []
    if bottom_line:
        fields[BOTTOM_LINE_FIELD] = bottom_line
    return fields


def revised_fields(previous: dict, provenance: str, why: str | None, source: str | None = None, meeting: str | None = None) -> dict:
    """A new revision of a question: a fresh envelope for this write, then every other field of the previous one."""
    fields = envelope(previous.get("id"), provenance, why, source or previous.get("source"), meeting)
    del fields["legacy_ids"]
    if previous.get("supersedes"):
        fields["supersedes"] = previous["supersedes"]
    fields["legacy_ids"] = previous.get("legacy_ids") or []
    fields.update({key: value for key, value in previous.items() if key not in ENVELOPE_FIELDS and key not in PER_WRITE_FIELDS})
    return fields


def answer_provenance(answered_by: str) -> str:
    """Only a person's answer or decision is user-confirmed; a lead agent's or a loop-policy default is observed."""
    return "user-confirmed" if answered_by.startswith(OWNER_AUTHOR_PREFIX) else DEFAULT_PROVENANCE


@dataclass(frozen=True)
class DecisionAuthority:
    """Who may decide what: the desk, the id prefix and the starting status of their decisions (STANDARD §4, §6.1)."""

    desk: str
    prefix: str
    status: str


OWNER_AUTHORITY = DecisionAuthority(OWNER_DESK, OWNER_PREFIX, "active")
PRODUCT_AUTHORITY = DecisionAuthority(PRODUCT_DESK, PRODUCT_PREFIX, "active")
AGENT_AUTHORITY = DecisionAuthority("architecture", "D-CTO", "pending-review")


def refuse_bare_person_name(author: str, flag: str) -> None:
    if not author.startswith(OWNER_AUTHOR_PREFIX) and BARE_PERSON_NAME.match(author):
        raise refuse(
            f"{flag} {author!r} names a person without human:; write {flag} {' or '.join(DECIDING_PEOPLE)}. "
            "A person's decision or answer is never recorded under a session's name"
        )


def decision_authority(decided_by: str, category: str | None, module: str) -> DecisionAuthority:
    """The owner decides anything; the product deciders the project names decide product priority and scope; any other person is refused; a session decides as an agent."""
    refuse_bare_person_name(decided_by, "--decided-by")
    if decided_by == OWNER:
        return OWNER_AUTHORITY
    if decided_by in PRODUCT_DECIDERS:
        if category not in PRODUCT_CATEGORIES:
            raise refuse(
                f"{decided_by} decides product priority and scope only (--category {' or '.join(PRODUCT_CATEGORIES)}); "
                f"technical, security and time items go to {OWNER_NAME} as a question: {ask_hint(module, category)}"
            )
        return PRODUCT_AUTHORITY
    if decided_by.startswith(OWNER_AUTHOR_PREFIX):
        raise refuse(
            f"{decided_by} does not decide: {WHO_DECIDES}; what anyone else says can reach memory only when {OWNER_NAME} relays it"
        )
    return AGENT_AUTHORITY


def helm_session_file() -> Path | None:
    """The file that holds Helm's session id, in this project's state folder; None outside a project."""
    if not PROJECT.state_dir:
        return None
    return PROJECT.state_dir / load_hook_module(SETTINGS_MODULE_FILE, SETTINGS_MODULE_NAME).HELM_SESSION_FILE_NAME


def lead_session() -> str | None:
    """The id of the Claude session that runs this command when it is not Helm's; None for Helm and outside a Claude session."""
    session_id = os.environ.get(SESSION_ID_ENV, "")
    if not (session_id or os.environ.get(CLAUDE_SESSION_MARK)):
        return None
    helm_session_id = ""
    id_file = helm_session_file()
    if id_file:
        with suppress(OSError, UnicodeDecodeError):
            helm_session_id = id_file.read_text(encoding="utf-8").strip()
    return None if session_id and session_id == helm_session_id else session_id or "unknown"


def lead_decision(args: argparse.Namespace, modules: list[str], old_decisions: list[tuple[RecordFile, str]], session_id: str) -> argparse.Namespace:
    """STANDARD §3: a lead records its own decision, inside its own task; its source names the session, since the name is the lead's own word."""
    if len(modules) > 1 or args.scope not in (None, "module"):
        raise refuse("a lead records decisions of one module only (scope module); send Helm a choice that touches another lead")
    id_file = helm_session_file()
    shown_id_file = id_file.relative_to(WORKSPACE_ROOT) if id_file else "<state>/helm-session-id"
    stale_id_hint = f"if this is Helm's session, its id is not the one in {shown_id_file}"
    if args.decided_by == OWNER:
        raise refuse(f"only Helm records {OWNER_NAME}'s decision; send Helm this session's transcript path and the line {OWNER_NAME} typed, or {OWNER_NAME} runs it in their own terminal; {stale_id_hint}")
    name = args.decided_by.removesuffix(LEAD_SUFFIX).strip()
    if name in ("", args.decided_by.strip()) or name.casefold().startswith(RESERVED_NAME_STARTS):
        raise refuse(f"a lead records under its own name, not {args.decided_by!r}: write --decided-by \"<session> (lead)\"; {stale_id_hint}")
    if args.question:
        raise refuse(f"only Helm answers a question, so a lead's decide takes no --question; send Helm the answer to {args.question}")
    zone = owners_zone({"category": args.category, "tags": comma_list(args.tags)})
    if zone:
        raise refuse(f"a decision on {zone} is {OWNER_NAME}'s, not a lead's (STANDARD §9, §11); ask Helm: {ask_hint(modules[0], args.category)}")
    for old, _ in old_decisions:
        if (old.fields.get("decided_by"), old.fields.get("status")) != (args.decided_by, "pending-review"):
            raise refuse(f"{old.record_id} is {old.fields.get('decided_by')}'s decision, {old.fields.get('status')}; a lead replaces only its own that still waits in the digest. Ask Helm: {ask_hint(modules[0], args.category)}")
    return argparse.Namespace(**{**vars(args), "source": "; ".join(filter(None, (args.source, f"session {session_id}")))})


def ask_hint(module: str, category: str) -> str:
    """A `harness ask` command that runs as printed once the question text and the --bottom-line replace the ellipses."""
    return f"harness ask {module} --question … --category {category} --priority P1 --bottom-line …"


def escalate_hint(module: str, question_id: str | None, reason: str = "…") -> str:
    """A `harness escalate` command that runs as printed once the title, recommendation and --bottom-line replace the ellipses."""
    return f"harness escalate {module} --question {question_id or '<Q-…>'} --reason {reason} --title … --recommendation … --bottom-line …"


def with_article(word: str) -> str:
    return f"{'an' if word[:1].lower() in 'aeiou' else 'a'} {word}"


def zone_of(fields: dict) -> str | None:
    """The forbidden zone a question or decision touches (STANDARD §9), or None."""
    if fields.get("category") == "security":
        return "security"
    tags = [str(tag).strip().casefold() for tag in as_list(fields.get("tags"))]
    return next((tag[len(ZONE_TAG_PREFIX):] for tag in tags if tag.startswith(ZONE_TAG_PREFIX)), None)


def owners_zone(fields: dict) -> str | None:
    """What keeps a decision or a checklist with the owner: a forbidden zone, or money."""
    return zone_of(fields) or ("money" if fields.get("category") == "money" else None)


def is_escalated(memory: Memory, question: RecordFile) -> bool:
    team = question.fields.get("from")
    if team and (memory.outbox_dir(team) / f"{question.record_id}.escalated.md").exists():
        return True
    return any(escalation.fields.get("question") == question.record_id and escalation.fields.get("status") == "open" for escalation in memory.records_in(memory.escalations_dir, "E-"))


def normalised_tag(tag: object) -> str:
    """A tag that names a record (maybe-answered:K-nnn, target:D-T-nnnn) keeps the id's case; only its prefix is folded."""
    trimmed = str(tag).strip()
    for prefix in RECORD_ID_TAG_PREFIXES:
        if trimmed.casefold().startswith(prefix):
            return prefix + trimmed[len(prefix):]
    return trimmed.casefold()


def normalised_tag_list(tags: object) -> list[str]:
    """The one form tags are stored in: trimmed, case-folded except a record id after a RECORD_ID_TAG_PREFIXES prefix, a list (a scalar becomes one item), duplicates dropped, first-seen order kept."""
    normalised = (normalised_tag(tag) for tag in as_list(tags))
    return list(dict.fromkeys(tag for tag in normalised if tag))


def normalised_tags(fields: dict) -> set[str]:
    """The form filters match against: the stored form, fully case-folded."""
    return {tag.casefold() for tag in normalised_tag_list(fields.get("tags"))}


def is_inferred_answer(answered_by: object) -> bool:
    """Anything that contains 'inferred' or 'owner-precedent', in any case or place, is the label and must then read exactly as the canonical form."""
    folded = str(answered_by or "").casefold()
    return INFERRED_PREFIX.rstrip(":") in folded or "owner-precedent" in folded


def inferred_precedent_ids(answered_by: str) -> list[str] | None:
    """The decision ids an `inferred: owner-precedent (…)` label cites, or None when the label is not exactly that form."""
    match = INFERRED_ANSWER_PATTERN.fullmatch(answered_by)
    cited = [item.strip() for item in match.group(1).split(",")] if match else []
    return cited if cited and all(cited) else None


def criteria_all_true(fields: dict) -> bool:
    criteria = fields.get("criteria")
    return isinstance(criteria, dict) and all(criteria.get(flag) is True for flag in CRITERIA_FLAGS)


def question_subject_text(question: RecordFile) -> str:
    return " ".join([body_title(question.body), *(question.section(heading) for heading in ("Question", "Context", "Options the team sees"))])


def owner_only_subject(question: RecordFile) -> str | None:
    """What makes the question possibly owner-only: STANDARD, settings.json, CLAUDE.md, a cutover, or a forbidden-zone word in its title, text, context or options."""
    text = question_subject_text(question)
    subject = next((name for name, pattern in OWNER_ONLY_SUBJECTS if pattern.search(text)), None)
    zone_word = FORBIDDEN_ZONE_WORDS.search(text)
    return subject or (f"the forbidden-zone word {zone_word.group(0).lower()!r}" if zone_word else None)


def owner_only_bar(memory: Memory, question: RecordFile, for_default: bool = False) -> str | None:
    """The learning rule, part 3, failing closed: why only the owner may settle this question, or None; the bare owner-only tag and category money bar a default only."""
    zone = zone_of(question.fields)
    if zone:
        return f"is in the {zone} zone"
    tags = normalised_tags(question.fields)
    if for_default and OWNER_ONLY_TAG in tags:
        return f"is tagged {OWNER_ONLY_TAG} (a STANDARD, settings.json or CLAUDE.md change, or a live cutover)"
    if for_default and question.fields.get("category") == "money":
        return "is a money question (category: money)"
    if question.fields.get("kind") == AUTHORIZATION_KIND:
        return f"asks for an authorization (kind: {AUTHORIZATION_KIND})"
    if TASTE_TAG in tags:
        return f"is tagged {TASTE_TAG} (a matter of taste)"
    if is_escalated(memory, question):
        return f"is escalated to {OWNER_NAME}"
    subject = owner_only_subject(question)
    if subject and OWNER_ONLY_TAG in tags:
        return f"names {subject} and is tagged {OWNER_ONLY_TAG}"
    if subject and PRECEDENT_OK_TAG not in tags:
        return f"names {subject} without the {PRECEDENT_OK_TAG} tag"
    return None


def protective_markers(fields: dict) -> set[str]:
    """The question-level limits that only the owner lifts: owner-only, taste and zone tags, the security category, the authorization kind."""
    markers = {f"tag {tag}" for tag in normalised_tags(fields) if tag in (OWNER_ONLY_TAG, TASTE_TAG) or tag.startswith(ZONE_TAG_PREFIX)}
    if fields.get("category") == "security":
        markers.add("category:security")
    if fields.get("kind") == AUTHORIZATION_KIND:
        markers.add(f"kind:{AUTHORIZATION_KIND}")
    return markers


def marker_lift_problem(memory: Memory, question_id: str, approval_id: str, require_active: bool) -> str | None:
    """A marker comes off only with the owner's decision on this question: its `question` names it, or it carries the tag target:<Q-id>."""
    approval = memory.decision(approval_id) if DECISION_ID_PATTERN.fullmatch(approval_id) else None
    if approval is None:
        return f"{approval_id} is unknown"
    if not approval.record_id.startswith(f"{OWNER_PREFIX}-") or approval.fields.get("decided_by") != OWNER:
        return f"{approval_id} is not {OWNER_NAME}'s decision"
    if approval.fields.get("question") != question_id and f"{TARGET_TAG_PREFIX}{question_id}".casefold() not in normalised_tags(approval.fields):
        return f"{approval_id} does not name {question_id} (its question field, or the tag {TARGET_TAG_PREFIX}{question_id})"
    if require_active and approval.fields.get("status") != "active":
        return f"{approval_id} is {approval.fields.get('status')}, not active"
    return None


def refuse_without_owner_approval(memory: Memory, question_id: str, approval_id: str | None, why_needed: str, what_it_allows: str) -> None:
    """The revision goes ahead only with --approved-by naming the owner's active decision on this question, the marker-removal rule."""
    if not approval_id:
        raise refuse(f"{why_needed}; pass --approved-by <D-T>: {OWNER_NAME}'s active decision on {question_id}")
    problem = marker_lift_problem(memory, question_id, approval_id, require_active=True)
    if problem:
        raise refuse(f"--approved-by {problem}; only {OWNER_NAME}'s active decision on {question_id} {what_it_allows}")


def refuse_held_revision(memory: Memory, question: RecordFile, approval_id: str | None) -> None:
    """A held lead answer waits for the owner, so any revision of its question (links, tags, text, title) needs their active decision on it."""
    held_by = question.fields.get(LEAD_ANSWER_FIELD)
    if not held_by or question.fields.get("status") not in OPEN_QUESTION_STATUSES:
        return
    refuse_without_owner_approval(
        memory, question.record_id, approval_id,
        f"{question.record_id} holds the lead answer {held_by} and waits for {OWNER_NAME}; a revision could un-hold it",
        "lets a held question change",
    )


def owner_subject_in_text(memory: Memory, question: RecordFile) -> str | None:
    """The owner-only subject the question's own words name, or its Helm-phase owner word while it blocks a Helm phase; tags play no part."""
    found = HELM_PHASE_OWNER_WORDS.search(question_subject_text(question)) if blocks_helm_phase(memory, question) else None
    return owner_only_subject(question) or (repr(found.group(0).lower()) if found else None)


def refuse_owner_subject_drop(memory: Memory, question: RecordFile, revised: RecordFile, approval_id: str | None) -> None:
    """A revision whose text, title or links drop the owner subject would let a lead answer settle it, so it needs the owner, as a marker removal does."""
    dropped = owner_subject_in_text(memory, question)
    if not dropped or owner_subject_in_text(memory, revised):
        return
    refuse_without_owner_approval(
        memory, question.record_id, approval_id, f"{question.record_id}: this revision drops {dropped}, which only {OWNER_NAME} settles", f"lets a revision drop {dropped}",
    )


def refuse_marker_removal(memory: Memory, question: RecordFile, new_fields: dict, approval_id: str | None) -> None:
    removed = sorted(protective_markers(question.fields) - protective_markers(new_fields))
    if not removed:
        return
    if not approval_id:
        raise refuse(
            f"{question.record_id}: this revision removes {', '.join(removed)}; only {OWNER_NAME} lifts a limit, so pass --approved-by <D-T>: "
            f"{OWNER_NAME}'s active decision on {question.record_id}"
        )
    problem = marker_lift_problem(memory, question.record_id, approval_id, require_active=True)
    if problem:
        raise refuse(f"--approved-by {problem}; only {OWNER_NAME}'s active decision on {question.record_id} lifts {', '.join(removed)}")
    new_fields[MARKERS_LIFTED_FIELD] = approval_id


def precedent_covers(precedent: RecordFile, question: RecordFile | None) -> bool:
    """precedent_same_scope, computed as STANDARD §8 defines it: the D-T is global, or shares the question's module or its category."""
    if question is None or precedent.fields.get("scope") == "global":
        return True
    same_module = (question.fields.get("module") or question.fields.get("from")) in as_list(precedent.fields.get("modules"))
    same_category = bool(question.fields.get("category")) and precedent.fields.get("category") == question.fields.get("category")
    return same_module or same_category


def inferred_answer_problems(memory: Memory, answered_by: str, decision: RecordFile, require_active: bool, stale_hint: str | None = None, question: RecordFile | None = None) -> list[str]:
    """The learning rule, part 2: the label cites only active D-Ts that are precedents of an agent decision whose four §8 criteria are true."""
    cited = inferred_precedent_ids(answered_by)
    if cited is None:
        return [f"answered_by {answered_by!r} must read {INFERRED_ANSWER_FORM}"]
    problems = []
    precedents = as_list(decision.fields.get("precedents"))
    for cited_id in cited:
        cited_decision = memory.decision(cited_id) if DECISION_ID_PATTERN.fullmatch(cited_id) else None
        if not cited_id.startswith(f"{OWNER_PREFIX}-"):
            problems.append(f"cites {cited_id}, which is not a {OWNER_PREFIX}")
        elif cited_decision is None:
            problems.append(f"cites unknown decision {cited_id}")
        elif require_active and cited_decision.fields.get("status") != "active":
            problems.append(f"cites {cited_id}, which is {cited_decision.fields.get('status')}, not active" + (f"; {stale_hint}" if stale_hint else ""))
        elif cited_id not in precedents:
            problems.append(f"cites {cited_id}, which is not a precedent of {decision.record_id}")
        elif not precedent_covers(cited_decision, question):
            question_module = question.fields.get("module") or question.fields.get("from")
            problems.append(
                f"cites {cited_id}, whose modules ({', '.join(as_list(cited_decision.fields.get('modules')))}) and category ({cited_decision.fields.get('category')}) "
                f"share neither the module {question_module} nor the category {question.fields.get('category')} (precedent_same_scope)"
            )
    for precedent_id in precedents:
        precedent = memory.decision(precedent_id) if DECISION_ID_PATTERN.fullmatch(precedent_id) else None
        if not precedent_id.startswith(f"{OWNER_PREFIX}-") or precedent is None or (require_active and precedent.fields.get("status") != "active"):
            problems.append(f"rests on precedent {precedent_id}, which is not an active {OWNER_PREFIX} (precedent_active)")
    decision_zone = zone_of(decision.fields)
    if decision_zone:
        problems.append(f"rests on {decision.record_id}, which is in the {decision_zone} zone (outside_forbidden_zones)")
    if decision.record_id.startswith((f"{OWNER_PREFIX}-", f"{PRODUCT_PREFIX}-")):
        problems.append(f"rests on {decision.record_id}, a person's decision: the owner's own answer is --answered-by {OWNER}")
    if not criteria_all_true(decision.fields):
        problems.append(f"rests on {decision.record_id}, whose four §8 criteria are not all true")
    return problems


def refuse_invalid_inferred_answer(memory: Memory, question: RecordFile, args: argparse.Namespace) -> None:
    """An answer from the owner's precedent: all of part 2, none of the part 3 limits."""
    if args.partial or not args.decision:
        raise refuse(f"an inferred answer settles {question.record_id}, so it is never partial: pass --decision D-CTO-…")
    bar = owner_only_bar(memory, question)
    if bar:
        # On an owner-only question the tag lifts nothing, so it is not offered there.
        cited_only_hint = "" if OWNER_ONLY_TAG in normalised_tags(question.fields) else f"; if it only cites such a subject, the lead may tag it {PRECEDENT_OK_TAG} with a --why"
        raise refuse(
            f"{question.record_id} {bar}; an answer from {OWNER_NAME}'s precedent never settles it. "
            f"It stays open for {OWNER_NAME}: escalate it ({escalate_hint(question.fields.get('from'), question.record_id)}){cited_only_hint}"
        )
    if not (args.differences and args.differences.strip()):
        raise refuse(f"{question.record_id}: an inferred answer needs --differences \"<what differs from the precedent>\" (\"none\" allowed): no_material_difference is declared, so the answer records it")
    problems = inferred_answer_problems(memory, args.answered_by, memory.require_decision(args.decision), require_active=True, question=question)
    if problems:
        raise refuse(f"{question.record_id}: an inferred answer {'; '.join(problems)}")


def is_default_author(author: str) -> bool:
    """The loop-policy default author, in any case: `default:recommended (…)` and `Default:…` are both defaults."""
    return author.strip().casefold().startswith(DEFAULT_AUTHOR_PREFIX)


def refuse_owner_only_lead_answer(memory: Memory, question: RecordFile, refused_write: str = "Helm's own or a default answer", for_default: bool = False) -> None:
    """Helm's own answer meets the same part 3 limits as an inferred one, a default the bare owner-only tag and money too; a default decision meets them at decide."""
    bar = owner_only_bar(memory, question, for_default)
    if bar:
        raise refuse(
            f"{question.record_id} {bar}; only {OWNER_NAME} settles it, so {refused_write} is refused. "
            f"Escalate it ({escalate_hint(question.fields.get('from'), question.record_id)}) or ask {OWNER_NAME}"
        )


def is_p2p3_default_author(author: str) -> bool:
    return author.strip().casefold() == P2P3_DEFAULT_AUTHOR.casefold()


def refuse_misused_default(memory: Memory, question: RecordFile | None, author: str) -> None:
    """No default settles proposed checklist items; the P2/P3 rule covers one P2/P3 question, and records it before the escalation step."""
    if question and is_default_author(author) and waiting_items(memory, question):
        raise refuse(f"{question.record_id} proposes checklist items, and no default settles those; {OWNER_NAME} or Helm answers it")
    if not is_p2p3_default_author(author):
        return
    if question is None:
        raise refuse("a P2/P3 default answers one question: pass --question <Q-id>")
    priority = question.fields.get("priority")
    if priority not in P2P3_PRIORITIES:
        raise refuse(f"{question.record_id} is {priority}; the P2/P3 default rule covers only P2/P3 questions, so P0/P1 keep today's rules")
    if is_escalated(memory, question):
        raise refuse(f"{question.record_id} is escalated to {OWNER_NAME}; a P2/P3 default is recorded before the escalation step, so {OWNER_NAME} answers it now")


def refuse_without_sweep(memory: Memory, question: RecordFile) -> None:
    """Helm's rule for a P2/P3 default: the team's questions for iterations not yet started were swept first."""
    team = str(question.fields.get("from"))
    swept = any(
        record.fields.get("criterion") == SWEEP_CRITERION and record.fields.get("result") == "pass"
        for record in memory.module_records(team, "evidence")
    )
    if not swept:
        raise refuse(
            f"module {team} has no pass evidence for the sweep, so a P2/P3 default is refused; record it first: "
            f'harness evidence {team} --criterion "{SWEEP_CRITERION}" --checker … --artifact-rev … --result pass --ref … --bottom-line …'
        )


def held_default_reason(memory: Memory, question: RecordFile | None, author: str) -> str | None:
    """Why a P2/P3 default waits for the owner's digest ok: a fence or a Helm phase, which settles only through the owner (STANDARD §10); None when it does not wait."""
    if question is None or not is_p2p3_default_author(author) or question.fields.get("priority") not in P2P3_PRIORITIES or is_escalated(memory, question):
        return None
    if blocks_helm_phase(memory, question):
        return owner_only_bar(memory, question, for_default=True) or HELM_PHASE_HOLD_REASON
    return owner_only_bar(memory, question, for_default=True)


def refuse_p2p3_correction(author: str, old_decisions: list[tuple[RecordFile, str]]) -> None:
    """A P2/P3 default waits for the owner's ok, so it never supersedes or revokes a decision: that would reach the teams as <D>.corrected.md at once."""
    if is_p2p3_default_author(author) and old_decisions:
        relation = "--supersedes" if old_decisions[0][1] == "superseded" else "--revokes"
        raise refuse(f"a P2/P3 default never takes {relation}: its <D>.corrected.md would reach the teams before {OWNER_NAME}'s digest ok; drop {relation}, or ask {OWNER_NAME}")


def held_defaults(memory: Memory, decision_id: str | None = None) -> list[RecordFile]:
    """Open questions holding a held default, all of them or those held on one decision."""
    return [
        question for question in memory.questions()
        if question.fields.get(HELD_UNTIL_FIELD) == HELD_UNTIL_OK and question.fields.get("status") in OPEN_QUESTION_STATUSES
        and decision_id in (None, question.fields.get(LEAD_ANSWER_FIELD))
    ]


def blocks_helm_phase(memory: Memory, question: RecordFile) -> bool:
    """STANDARD §10: the question blocks a helm iteration phase-0…phase-4, or a feature in one."""
    if question.fields.get("from") != HELM_MODULE or not question.fields.get("blocking"):
        return False
    roadmap = memory.roadmap(HELM_MODULE)
    for item_id in as_list(question.fields.get("feature")):
        feature = roadmap.feature(item_id)
        iteration_id = feature.get("iteration") if feature else item_id
        if HELM_PHASE_PATTERN.fullmatch(str(iteration_id)):
            return True
    return False


def inferred_notes(memory: Memory, teams: list[str] | None = None) -> list[RecordFile]:
    """Every `answered` outbox note whose answer comes from the owner's precedent, for the given teams or all of them."""
    outbox_root = memory.root / "outbox"
    team_names = teams if teams is not None else sorted(path.name for path in outbox_root.iterdir() if path.is_dir()) if outbox_root.is_dir() else []
    notes = []
    for team in team_names:
        for path in sorted(memory.outbox_dir(team).glob("*.answered.md")) if memory.outbox_dir(team).is_dir() else []:
            with suppress(ValueError, json.JSONDecodeError):
                note = read_record(path)
                if is_inferred_answer(note.fields.get("answered_by")):
                    notes.append(note)
    return notes


def without_partial_answer(body: str) -> str:
    return re.sub(r"\n## Partial answer\n.*?(?=^## |\Z)", "\n", body, flags=re.DOTALL | re.MULTILINE).rstrip("\n") + "\n"


def reopened_from_text(answer_note: RecordFile | None) -> str:
    old_answer = one_line(answer_note.body) if answer_note else NONE_GIVEN
    old_decision = answer_note.fields.get("decision") if answer_note else None
    return f"{old_answer} ({old_decision})" if old_decision else old_answer


def vetoed_answer_reopenings(memory: Memory, old_decisions: list[tuple[RecordFile, str]], why: str | None, meeting: str | None) -> tuple[list[FileChange], list[str]]:
    """The learning rule, part 4: the owner replacing the decision behind an inferred answer is their veto, so the answered question opens again."""
    changes, reopened = [], []
    replaced_ids = {old.record_id for old, _ in old_decisions}
    for note in inferred_notes(memory):
        question = memory.question(str(note.fields.get("question")))
        if note.fields.get("decision") not in replaced_ids or question is None or question.fields.get("status") != "answered":
            continue
        fields = revised_fields(question.fields, DEFAULT_PROVENANCE, why, None, meeting)
        fields.update({"status": "open", REOPENED_FROM_FIELD: reopened_from_text(note)})
        target_path = memory.inbox_dir / f"{question.record_id}.md"
        changes.extend([FileChange(target_path, render_record(fields, without_partial_answer(question.body)), new_record=True), FileChange(question.path, None)])
        reopened.append(question.record_id)
    return changes, reopened


def refuse_outside_product_scope(memory: Memory, question: RecordFile, person: str, module: str) -> None:
    """A product decider settles only a product or priority question outside the forbidden zones that is not escalated to the owner."""
    category, zone = question.fields.get("category"), zone_of(question.fields)
    if category not in PRODUCT_CATEGORIES or zone:
        what = f"in the {zone} zone" if zone else with_article(f"{category or 'uncategorised'} question")
        raise refuse(
            f"{question.record_id} is {what}; {person} settles only product priority and scope questions; "
            f"technical, security and time items go to {OWNER_NAME} as a question: {question.record_id} stays open for {OWNER_NAME}"
        )
    if is_escalated(memory, question):
        raise refuse(f"{question.record_id} is escalated to {OWNER_NAME}; only the owner's decision closes it; {person}'s view goes into the escalation, not a D-P")


def refuse_product_override(authority: DecisionAuthority, old_decisions: list[tuple[RecordFile, str]], decided_by: str, statement: str, module: str, category: str) -> None:
    """A product decision replaces only its own person's D-P or a product or priority agent decision; any other conflict goes to the owner."""
    if authority is not PRODUCT_AUTHORITY:
        return
    for old, _ in old_decisions:
        old_by, old_category = old.fields.get("decided_by"), old.fields.get("category")
        if old.record_id.startswith(f"{OWNER_PREFIX}-"):
            raise refuse(
                f"{old.record_id} is {OWNER_NAME}'s decision; a product decision never supersedes or revokes it; "
                f"ask {OWNER_NAME} the conflict as a question: {ask_hint(module, old_category or category)}"
            )
        if old.record_id.startswith(f"{PRODUCT_PREFIX}-") and old_by != decided_by:
            raise refuse(
                f"{old.record_id} is {old_by}'s decision ({one_line(old.section('Decision'))}); {decided_by} never supersedes or revokes it: "
                f"a conflict between product deciders goes to {OWNER_NAME}. Ask them: harness ask {module} "
                f"--question \"{old.record_id} ({old_by}) or {decided_by}: {one_line(statement)}?\" --category {old_category or 'priority'} --priority P1 --bottom-line …"
            )
        if not old.record_id.startswith(f"{PRODUCT_PREFIX}-") and old_category not in PRODUCT_CATEGORIES:
            raise refuse(
                f"{old.record_id} is {with_article(f'{old_category or "uncategorised"} decision')}; a product decision replaces only a product or priority one; "
                f"technical, security and time items go to {OWNER_NAME} as a question: {ask_hint(module, old_category or category)}"
            )


def refuse_agent_override(authority: DecisionAuthority, old_decisions: list[tuple[RecordFile, str]], module: str, category: str) -> None:
    """Only the owner supersedes or revokes a D-T, and an agent never replaces a person's D-P: a pending agent decision must not undo a person's at once."""
    if authority is not AGENT_AUTHORITY:
        return
    for old, _ in old_decisions:
        if old.record_id.startswith(f"{OWNER_PREFIX}-"):
            raise refuse(
                f"{old.record_id} is {OWNER_NAME}'s decision; only {OWNER_NAME} supersedes or revokes it. To change it, escalate "
                f"({escalate_hint(module, None)}) or ask {OWNER_NAME} ({ask_hint(module, old.fields.get('category') or category)})"
            )
        if old.record_id.startswith(f"{PRODUCT_PREFIX}-"):
            old_by = old.fields.get("decided_by")
            raise refuse(
                f"{old.record_id} is {old_by}'s decision; an agent never supersedes or revokes it. "
                f"To change it, ask {old_by} or {OWNER_NAME} ({ask_hint(module, old.fields.get('category') or category)})"
            )


def refuse_zone_tag(authority: DecisionAuthority, tags: list[str]) -> None:
    """A forbidden-zone item is never a product decision (STANDARD §9)."""
    zone = zone_of({"tags": tags}) if authority is PRODUCT_AUTHORITY else None
    if zone:
        raise refuse(f"a {PRODUCT_PREFIX} decision never carries {ZONE_TAG_PREFIX}{zone}; technical, security and time items go to {OWNER_NAME} as a question")


def refuse_unsafe_agent_decision(memory: Memory, authority: DecisionAuthority, args: argparse.Namespace, module: str, category: str, held_default: bool = False) -> None:
    """STANDARD §8 and §9 at decide: an agent decision that rests on precedents, criteria or a question meets the rules its answer will; a held default may rest on its question alone."""
    if authority is not AGENT_AUTHORITY:
        return
    precedent_ids = comma_list(args.precedents)
    zone = zone_of({"category": category, "tags": comma_list(args.tags)})
    if zone and (precedent_ids or args.criteria or (args.question and not held_default)):
        raise refuse(f"an agent decision in the {zone} zone never rests on a precedent, criteria or a question; only {OWNER_NAME} settles it (STANDARD §9). Escalate it: {escalate_hint(module, args.question, f'{FORBIDDEN_ZONE_REASON_PREFIX}{zone}')}")
    if not (precedent_ids or args.criteria):
        return
    criteria = parse_criteria(args.criteria)
    if criteria is None:
        raise refuse(f"an agent decision with --precedents needs --criteria with all four §8 flags {', '.join(CRITERIA_FLAGS)} (STANDARD §8)")
    false_flags = [flag for flag in CRITERIA_FLAGS if not criteria[flag]]
    if false_flags:
        raise refuse(f"{', '.join(f'{flag}=false' for flag in false_flags)}: a false §8 flag is escalated, never decided by an agent (STANDARD §8). Escalate it: {escalate_hint(module, args.question, f'{CRITERION_REASON_PREFIX}{false_flags[0]}')}")
    for precedent_id in precedent_ids:
        status = memory.require_decision(precedent_id).fields.get("status")
        if status != "active":
            raise refuse(f"precedent {precedent_id} is {status}, not active (precedent_active, STANDARD §8). Cite an active decision or escalate: {escalate_hint(module, args.question, f'{CRITERION_REASON_PREFIX}precedent_active')}")


def meeting_problem(meeting: object) -> str | None:
    if meeting is None or (isinstance(meeting, str) and MEETING_PATTERN.fullmatch(meeting)):
        return None
    return f"meeting {meeting!r} is not {MEETING_FORMAT}"


def require_meeting(meeting: str | None) -> None:
    problem = meeting_problem(meeting)
    if problem:
        raise refuse(f"--{problem}, for example <meeting dump>/transcript.md#00:47:18")


class BottomLineNeed(Enum):
    """Whether a write must, may or must not carry --bottom-line: a new record must, an update may, a write that keeps none must not."""

    REQUIRED = "required"
    OPTIONAL = "optional"
    NOT_TAKEN = "not taken"


def bottom_line_need(args: argparse.Namespace) -> BottomLineNeed:
    if args.command == "ask":
        return BottomLineNeed.OPTIONAL if args.question_id else BottomLineNeed.REQUIRED
    if args.command == "feature":
        return BottomLineNeed.REQUIRED if args.add else BottomLineNeed.OPTIONAL
    if args.command == "verdict" and parse_verdict(args.decision, args.words).word == OK_VERDICT:
        return BottomLineNeed.NOT_TAKEN
    if args.command == "digest":
        return BottomLineNeed.OPTIONAL
    return BottomLineNeed.REQUIRED


def refuse_or_fold_bottom_line(args: argparse.Namespace) -> None:
    """Checked once, before the memory is locked or read, so no record is written without a bottom line that fits; the folded text is what every builder stores."""
    if not hasattr(args, BOTTOM_LINE_FIELD):
        return
    need = bottom_line_need(args)
    if need is BottomLineNeed.NOT_TAKEN:
        if args.bottom_line is not None:
            raise refuse(f"{ok_takes_no(['--bottom-line'])}; drop it")
        return
    problem = short_text_problem(args.bottom_line, BOTTOM_LINE_RULE, required=need is BottomLineNeed.REQUIRED)
    if problem:
        raise refuse(problem)
    if args.bottom_line is not None:
        args.bottom_line = folded(args.bottom_line)


def author_provenance(author: str, requested: str | None) -> str:
    """The author sets the ceiling: --provenance may lower it to observed or hypothesis, never raise an agent to user-confirmed."""
    if author == OWNER_AUTHOR_PREFIX:
        raise refuse(f"{OWNER_AUTHOR_PREFIX} needs a name, for example {OWNER}")
    derived = answer_provenance(author)
    if requested == "user-confirmed" and derived != "user-confirmed":
        raise refuse(f"provenance user-confirmed needs a human:* author, not {author!r}; an agent's or a default's record is observed")
    return requested or derived


def envelope_problems(fields: dict, needs_id: bool) -> list[str]:
    required = ("id", "recorded_at", "recorded_by", "provenance") if needs_id else ("recorded_at", "recorded_by", "provenance")
    problems = [f"missing {name}" for name in required if not fields.get(name)]
    if fields.get("provenance") and fields["provenance"] not in PROVENANCES:
        problems.append(f"provenance {fields['provenance']!r} not in {PROVENANCES}")
    if "meeting" in fields and meeting_problem(fields["meeting"]):
        problems.append(meeting_problem(fields["meeting"]))
    return problems


def record_problems(kind: str, fields: dict) -> list[str]:
    schema = RECORD_SCHEMAS[kind]
    problems = envelope_problems(fields, schema.has_id)
    problems.extend(f"missing {name}" for name in schema.fields if name not in fields)
    problems.extend(f"missing {name}" for name in REQUIRED_VALUES[kind] if name in fields and fields[name] in (None, "", []))
    for field_name, allowed in schema.allowed.items():
        if fields.get(field_name) and fields[field_name] not in allowed:
            problems.append(f"{field_name} {fields[field_name]!r} not in {allowed}")
    return problems


def refuse_invalid(kind: str, fields: dict, label: str) -> None:
    problems = record_problems(kind, fields)
    if problems:
        raise refuse(f"{label}: {'; '.join(problems)}")


# ---------------------------------------------------------------- record writes


@dataclass
class CommitDetails:
    """What the commit message says about one record write."""

    owner: str
    record_label: str
    summary: str
    record_path: str
    modules: list[str]
    author: str
    attribution: str
    reason: str
    scope: str | None = None
    source: str | None = None
    reworded_from: str | None = None
    meeting: str | None = None
    extra_trailers: list[str] = field(default_factory=list)

    def message(self) -> str:
        trailers = [
            f"Record: {self.record_path}",
            f"Module: {', '.join(self.modules)}",
            f"Scope: {self.scope}" if self.scope else None,
            f"By: {self.author} ({self.attribution})" if self.attribution else f"By: {self.author}",
            f"Source: {self.source}" if self.source else None,
            f"Meeting: {self.meeting}" if self.meeting else None,
            *self.extra_trailers,
            *owner_channel_trailers(),
            f"Reworded-from: {one_line(self.reworded_from)}" if self.reworded_from else None,
            job_trailer(),
        ]
        return compose_commit_message(self.owner, self.record_label, self.summary, self.reason, trailers)


@dataclass
class RecordWrite:
    """Every file one record write touches, committed together."""

    record_id: str
    changes: list[FileChange]
    commit: CommitDetails
    printed: str


def reason_text(why: str | None, *fallbacks: str | None) -> str:
    return next((text.strip() for text in (why, *fallbacks) if text and text.strip()), NO_REASON)


def attribution_text(provenance: str, decided_by: str | None = None, answered_by: str | None = None) -> str:
    attribution = f"provenance {provenance}"
    if decided_by:
        attribution += f", decided by {decided_by}"
    elif answered_by:
        attribution += f", answered by {answered_by}"
    return attribution


def roadmap_changes_by_hand(memory: Memory, roadmap_path: Path) -> list[str]:
    """The iterations, features and top-level fields an uncommitted edit changed against HEAD; the whole file when HEAD has none to compare."""
    try:
        repo_root = memory_repo_root(memory.root)
        committed = json.loads(run_git(repo_root, "show", f"HEAD:{roadmap_path.resolve().relative_to(repo_root)}"))
        current = json.loads(roadmap_path.read_text())
    except (GitFailure, GitNotFound, ValueError):
        return ["the whole file"]
    if not isinstance(committed, dict) or not isinstance(current, dict):
        return ["the whole file"]

    def items_by_id(roadmap: dict) -> dict[str, object]:
        listed = {str(item.get("id")): item for kind in ("iterations", "features") for item in roadmap.get(kind) or [] if isinstance(item, dict)}
        return {**{key: value for key, value in roadmap.items() if key not in ("iterations", "features")}, **listed}

    before, after = items_by_id(committed), items_by_id(current)
    return [name for name in dict.fromkeys([*before, *after]) if before.get(name) != after.get(name)] or ["its layout"]


def refuse_hand_edited_roadmap(memory: Memory, changes: list[FileChange]) -> None:
    """A commit stages the whole roadmap.json, so an uncommitted edit in it would land in this record's commit; the write is refused before anything is written."""
    for change in changes:
        if change.path.name != ROADMAP_FILE_NAME or change.path not in uncommitted_states(memory, [change.path]):
            continue
        relative = memory.relative(change.path)
        raise refuse(
            f"{relative} holds an uncommitted hand edit ({', '.join(roadmap_changes_by_hand(memory, change.path))}); a CLI write commits the whole file, so the edit would land "
            f"in this record's commit. Commit it with its own why (git -C {memory.root} commit -m … -- {relative}) or undo it, then run the command again; a feature's new "
            "status is committed with its line: git add conversations/<feature id>/thread.jsonl and commit both files together"
        )


def write_record(memory: Memory, build: Callable[[], RecordWrite], roadmap_module: str | None = None) -> RecordWrite:
    """Assign ids, check, write and commit under the repo lock, so two writers can never take one id.

    A roadmap write also holds its module's roadmap lock. Between CLI writers that lock is belt and braces, since the repo lock already spans build to commit;
    the guard against a hand edit landing in the commit is refuse_hand_edited_roadmap.
    """
    with ledger_lock(memory.module_dir(roadmap_module)) if roadmap_module else nullcontext(), memory.lock():
        record_write = build()
        refuse_hand_edited_roadmap(memory, record_write.changes)
        apply_changes(record_write.changes)
        refusal = commit_record([change.path for change in record_write.changes], record_write.record_id, record_write.commit.message)
        if refusal:
            memory.commit_refusals.append(refusal)
    return record_write


# ---------------------------------------------------------------- decisions


def require_category(category: str | None, record_kind: str) -> str:
    """Only migrated records may lack a category (STANDARD §15); a new one names it."""
    if not category:
        raise refuse(f"a new {record_kind} needs --category, one of {', '.join(CATEGORIES)}")
    return category


def parse_criteria(raw_criteria: str | None) -> dict | None:
    if not raw_criteria:
        return None
    flags: dict[str, bool] = {}
    for entry in comma_list(raw_criteria):
        name, _, value = entry.partition("=")
        if name.strip() not in CRITERIA_FLAGS or value.strip() not in ("true", "false"):
            raise refuse(f"criteria entry {entry!r} is not <flag>=true|false with a flag from {CRITERIA_FLAGS}")
        flags[name.strip()] = value.strip() == "true"
    if set(flags) != set(CRITERIA_FLAGS):
        raise refuse(f"criteria needs all four flags {CRITERIA_FLAGS}")
    return {name: flags[name] for name in CRITERIA_FLAGS}


def short_title(decision: RecordFile) -> str:
    """The decision's heading title on one line, cut so a view of many decisions stays short."""
    title = one_line(body_title(decision.body))
    return title if len(title) <= TITLE_CUT else title[: TITLE_CUT - len(SUBJECT_ELLIPSIS)].rstrip() + SUBJECT_ELLIPSIS


def decision_line(decision: RecordFile) -> str:
    """An index row's last cell: the short title, then the successor a reader follows, which the cut never reaches."""
    cell = short_title(decision)
    status = decision.fields.get("status")
    successors = ", ".join(decision.fields.get("superseded_by") or [])
    if status == "superseded" and successors:
        cell += f" Superseded by {successors}."
    elif status == "revoked" and successors:
        cell += f" Revoked by {successors}."
    return cell


def render_decisions_index(decisions: list[RecordFile]) -> str:
    """decisions/INDEX.md from the decision files; every command that writes the index, and doctor, use this rendering."""
    rows = []
    for decision in sorted(decisions, key=lambda record: decision_sort_key(record.record_id)):
        fields = decision.fields
        cells = [
            decision.record_id,
            str(fields.get("recorded_at") or "")[:10],
            ", ".join(fields.get("modules") or []),
            fields.get("category") or "",
            fields.get("status") or "",
            decision_line(decision),
        ]
        rows.append(table_row(*(table_cell(cell) for cell in cells)) + "\n")
    return DECISIONS_INDEX_HEADER + "".join(rows)


def decision_body(decision_id: str, title: str, args: argparse.Namespace, question_text: str) -> str:
    context = f"{args.context or NONE_GIVEN}\nSource: {args.source or SOURCE_NOT_GIVEN}"
    differences = args.differences or ("None: no precedent was used." if not args.precedents else NONE_GIVEN)
    sections = [
        f"# {decision_id} · {title}\n",
        f"## Context\n{context}\n",
        f"## Question\n{question_text or NONE_GIVEN}\n",
        f"## Decision\n{args.statement}\n",
        f"## Why\n{args.rationale or NONE_GIVEN}\n",
        f"## Differences from precedents\n{differences}\n",
        f"## Consequences\n{bullet_list(args.consequence)}\n",
    ]
    return "\n".join(sections)


def corrected_note(memory: Memory, old: RecordFile, new_fields: dict, change: str, args: argparse.Namespace) -> list[FileChange]:
    """`<old-D>.corrected.md` for every module the old decision names (STANDARD §6.3)."""
    note_fields = envelope(None, new_fields["provenance"], args.why, args.source, args.meeting)
    note_fields.update({
        "question": new_fields["question"] or old.fields.get("question"),
        "decision": new_fields["id"],
        "replaces": old.record_id,
        "change": change,
        "answered_by": args.decided_by,
        "answered_at": new_fields["recorded_at"],
    })
    refuse_invalid("corrected", note_fields, f"{old.record_id}.corrected.md")
    consequences = "".join(f"\n- {consequence}" for consequence in args.consequence)
    body = f"{old.record_id} is {change} by {new_fields['id']}: {one_line(args.statement)}{consequences}\n"
    changes = []
    for module in old.fields.get("modules") or []:
        path = memory.outbox_dir(module) / f"{old.record_id}.corrected.md"
        if path.exists():
            raise refuse(f"{memory.relative(path)} already exists")
        changes.append(FileChange(path, render_record(note_fields, body), new_record=True))
    return changes


def closed_escalations(memory: Memory, question_id: str, decision_id: str, statement: str) -> list[FileChange]:
    """An owner decision on an escalated question closes its open escalation (STANDARD §7)."""
    changes = []
    for escalation in memory.records_in(memory.escalations_dir, "E-"):
        if escalation.fields.get("question") == question_id and escalation.fields.get("status") == "open":
            escalation.fields.update({"status": "closed", "decision": decision_id})
            escalation.body = replace_section(escalation.body, "Owner's answer", f"{decision_id}: {one_line(statement)}")
            changes.append(FileChange(escalation.path, escalation.render()))
    return changes


def answered_question_id(memory: Memory, question_or_escalation: str) -> str:
    """The question a decision answers: the escalation id the owner was shown stands for the question it is open on."""
    if not ESCALATION_ID_PATTERN.fullmatch(question_or_escalation):
        return question_or_escalation
    escalation = memory.escalation(question_or_escalation)
    if escalation is None:
        raise refuse(f"{question_or_escalation} names no escalation (no escalations/{question_or_escalation}.md); pass the id the owner was shown, or the question's Q-id")
    question_id = escalation.fields.get("question")
    if not question_id:
        raise refuse(f"{question_or_escalation} names no question; decide with the question's Q-id")
    if escalation.fields.get("status") != "open":
        closing_decision = escalation.fields.get("decision")
        if closing_decision:
            raise refuse(f"{question_or_escalation} is closed by {closing_decision}; nothing is written: to change that answer, decide with --question {question_id} --supersedes {closing_decision}")
        raise refuse(f"{question_or_escalation} is closed; nothing is written: to decide on its question, pass --question {question_id}")
    return question_id


def checked_corrections(memory: Memory, args: argparse.Namespace) -> list[tuple[RecordFile, str]]:
    """The decisions this one supersedes or revokes: each named once, each still live."""
    corrections = [(old_id, "superseded") for old_id in comma_list(args.supersedes)] + [(old_id, "revoked") for old_id in comma_list(args.revokes)]
    named = [old_id for old_id, _ in corrections]
    for old_id in named:
        if named.count(old_id) > 1:
            raise refuse(f"{old_id} is named twice in --supersedes and --revokes; a decision is superseded or revoked once")
    old_decisions = []
    for old_id, change in corrections:
        old = memory.require_decision(old_id)
        if old.fields.get("status") not in LIVE_DECISION_STATUSES:
            raise refuse(f"{old_id} is already {old.fields.get('status')}")
        old_decisions.append((old, change))
    return old_decisions


def build_decision(memory: Memory, modules: list[str], args: argparse.Namespace) -> RecordWrite:
    if args.question:
        args = argparse.Namespace(**{**vars(args), "question": answered_question_id(memory, args.question)})
    question = memory.require_question(args.question) if args.question else None
    old_decisions = checked_corrections(memory, args)
    for precedent_id in comma_list(args.precedents):
        memory.require_decision(precedent_id)
    provenance = author_provenance(args.decided_by, args.provenance)
    category = require_category(args.category, "decision")
    session_id = lead_session()
    if session_id:
        args = lead_decision(args, modules, old_decisions, session_id)
    authority = decision_authority(args.decided_by, category, modules[0])
    refuse_product_override(authority, old_decisions, args.decided_by, args.statement, modules[0], category)
    refuse_agent_override(authority, old_decisions, modules[0], category)
    refuse_zone_tag(authority, comma_list(args.tags))
    refuse_misused_default(memory, question, args.decided_by)
    refuse_p2p3_correction(args.decided_by, old_decisions)
    held_reason = held_default_reason(memory, question, args.decided_by)
    refuse_unsafe_agent_decision(memory, authority, args, modules[0], category, held_default=held_reason is not None)
    if question and is_p2p3_default_author(args.decided_by):
        refuse_without_sweep(memory, question)
    if question and is_default_author(args.decided_by) and held_reason is None:
        refuse_owner_only_lead_answer(memory, question, "a default decision", for_default=True)
    if question and authority is PRODUCT_AUTHORITY:
        refuse_outside_product_scope(memory, question, args.decided_by, modules[0])
    scope = args.scope or ("cross-module" if len(modules) > 1 else "module")
    decision_id = memory.next_id(authority.prefix, [memory.decisions_dir])
    fields = envelope(decision_id, provenance, args.why, args.source, args.meeting, bottom_line=args.bottom_line)
    fields.update({
        "question": args.question,
        "modules": modules,
        "scope": scope,
        "category": category,
        "desk": authority.desk,
        "decided_by": args.decided_by,
        "status": authority.status,
        "precedents": comma_list(args.precedents),
        "supersedes": [old.record_id for old, _ in old_decisions],
        "superseded_by": [],
        "criteria": parse_criteria(args.criteria),
        "tags": comma_list(args.tags),
        "revisit_when": args.revisit_when,
    })
    refuse_invalid("decision", fields, f"decisions/{decision_id}.md")
    if args.category == RISK_ACCEPTED_CATEGORY and not args.revisit_when:
        raise refuse("a risk-accepted decision needs revisit_when (--revisit-when, STANDARD §6.1)")
    title = args.title or one_line(args.statement)
    new_decision = RecordFile(memory.decisions_dir / f"{decision_id}.md", fields, decision_body(decision_id, title, args, question.section("Question") if question else ""))
    changes = [FileChange(new_decision.path, new_decision.render(), new_record=True)]
    updated = {decision.record_id: decision for decision in memory.decisions()}
    updated[decision_id] = new_decision
    for old, change in old_decisions:
        old.fields["status"] = change
        old.fields["superseded_by"] = [*(old.fields.get("superseded_by") or []), decision_id]
        updated[old.record_id] = old
        changes.append(FileChange(old.path, old.render()))
        changes.extend(corrected_note(memory, old, fields, change, args))
    changes.append(FileChange(memory.decisions_dir / "INDEX.md", render_decisions_index(list(updated.values()))))
    if question and authority is OWNER_AUTHORITY:
        changes.extend(closed_escalations(memory, question.record_id, decision_id, args.statement))
    reopened: list[str] = []
    if authority is OWNER_AUTHORITY:
        reopen_changes, reopened = vetoed_answer_reopenings(memory, old_decisions, args.why, args.meeting)
        changes.extend(reopen_changes)
    commit = CommitDetails(
        owner=modules[0], record_label=f"{decision_id} decision", summary=args.statement, record_path=f"decisions/{decision_id}.md", modules=modules,
        author=fields["recorded_by"], attribution=attribution_text(provenance, decided_by=args.decided_by), reason=reason_text(args.why, args.rationale),
        scope=scope if scope != "module" else None, source=args.source, meeting=args.meeting,
        extra_trailers=[f"Reopened: {', '.join(reopened)}"] if reopened else [],
    )
    return RecordWrite(decision_id, changes, commit, decision_id)


def refuse_recategorising_a_vetoable_answer(memory: Memory, old: RecordFile) -> None:
    """Superseding the decision behind, or a D-T cited by, an inferred answer that awaits a veto would drop it from the veto list."""
    for note in inferred_notes(memory):
        decision = memory.decision(str(note.fields.get("decision")))
        if not decision or decision.fields.get("status") != "pending-review":
            continue
        cited = inferred_precedent_ids(str(note.fields.get("answered_by"))) or []
        if old.record_id == decision.record_id or old.record_id in cited:
            raise refuse(f"{old.record_id} is behind the inferred answer to {note.fields.get('question')}, which awaits {OWNER_NAME}'s veto; recategorise it after {OWNER_NAME} confirms or vetoes it")


def comparable_text(text: str) -> str:
    """Decision text with case, punctuation and spacing folded away, so a near-copy still counts as a copy."""
    return " ".join(re.sub(r"[\W_]+", " ", text).casefold().split())


def is_persons_decision(decision_id: str) -> bool:
    return decision_id.startswith((f"{OWNER_PREFIX}-", f"{PRODUCT_PREFIX}-"))


def recategorisation_approval_problem(memory: Memory, old_id: str, old_by: object, approval_id: str, require_active: bool) -> str | None:
    """A D-T is recategorised only with the owner's approval, a D-P with the owner's or its own person's; the approval's text must say recategorise."""
    approval = memory.decision(approval_id) if DECISION_ID_PATTERN.fullmatch(approval_id) else None
    if approval is None:
        return f"{approval_id} is unknown"
    approver = approval.fields.get("decided_by")
    by_owner = approval.record_id.startswith(f"{OWNER_PREFIX}-") and approver == OWNER
    by_own_person = old_id.startswith(f"{PRODUCT_PREFIX}-") and approval.record_id.startswith(f"{PRODUCT_PREFIX}-") and approver == old_by
    if not (by_owner or by_own_person):
        return f"{approval_id} is not {OWNER_NAME}'s decision" + (f" or {old_by}'s own" if old_id.startswith(f"{PRODUCT_PREFIX}-") else "")
    tags = normalised_tags(approval.fields)
    if AUTHORISES_RECATEGORISE_TAG not in tags:
        return f"{approval_id} does not authorise a recategorisation: it lacks the tag {AUTHORISES_RECATEGORISE_TAG}"
    if f"{TARGET_TAG_PREFIX}{old_id}".casefold() not in tags:
        return f"{approval_id} does not name {old_id}: it lacks the tag {TARGET_TAG_PREFIX}{old_id}"
    negation = NEGATED_APPROVAL.search(approval.section("Decision"))
    if negation:
        return f"{approval_id} reads as a refusal ({negation.group(0)!r})"
    if require_active and approval.fields.get("status") != "active":
        return f"{approval_id} is {approval.fields.get('status')}, not active"
    return None


def recategorisation_approvals_problem(memory: Memory, old_id: str, old_by: object, approval_ids: list[str], require_active: bool) -> str | None:
    """A D-P needs both the owner's D-T and its person's own D-P; any other decision takes one approval, the owner's D-T (STANDARD §3)."""
    for approval_id in approval_ids:
        problem = recategorisation_approval_problem(memory, old_id, old_by, approval_id, require_active)
        if problem:
            return problem
    is_product = old_id.startswith(f"{PRODUCT_PREFIX}-")
    if is_product:
        needed = {f"{OWNER_PREFIX}-": f"{OWNER_NAME}'s active D-T", f"{PRODUCT_PREFIX}-": f"{old_by}'s own D-P"}
        missing = [label for prefix, label in needed.items() if not any(approval_id.startswith(prefix) for approval_id in approval_ids)]
        if missing:
            return f"names no {missing[0]}: a D-P needs both {OWNER_NAME}'s D-T and {old_by}'s own D-P"
    expected_count = 2 if is_product else 1
    expected_form = f"two approvals: {OWNER_NAME}'s D-T and its person's own D-P" if is_product else f"one approval: {OWNER_NAME}'s D-T"
    if len(set(approval_ids)) != expected_count:
        return f"names {len(set(approval_ids))} decisions; {old_id} takes {expected_form}"
    return None


def ordered_approvals(approval_ids: list[str]) -> list[str]:
    """The owner's D-T first, then the person's own D-P."""
    return sorted(dict.fromkeys(approval_ids), key=lambda approval_id: not approval_id.startswith(f"{OWNER_PREFIX}-"))


def refuse_unapproved_recategorisation(memory: Memory, old: RecordFile, approval_ids: list[str], new_category: str) -> None:
    """A D-T or D-P is a person's record, and a move into or out of security changes the zone: either needs an explicit approval; any other D-CTO change needs none."""
    old_by = old.fields.get("decided_by")
    approval_form = f"{OWNER_NAME}'s active D-T tagged {AUTHORISES_RECATEGORISE_TAG} and {TARGET_TAG_PREFIX}{old.record_id}"
    is_product = old.record_id.startswith(f"{PRODUCT_PREFIX}-")
    if not approval_ids:
        if is_persons_decision(old.record_id):
            product_tail = f" and {old_by}'s own D-P so tagged, both in one comma-separated --approved-by" if is_product else ""
            raise refuse(f"{old.record_id} is {old_by}'s decision, so recategorising it needs --approved-by <D-T>: {approval_form}{product_tail}; ask {OWNER_NAME}")
        if "security" in (old.fields.get("category"), new_category):
            raise refuse(f"moving {old.record_id} into or out of the security zone needs --approved-by <D-T>: {approval_form}")
        return
    problem = recategorisation_approvals_problem(memory, old.record_id, old_by, approval_ids, require_active=True)
    if problem:
        raise refuse(f"--approved-by {problem}; an approval is {approval_form} (for a D-P, also its person's own D-P so tagged); its text alone never approves")


def build_recategorisation(memory: Memory, args: argparse.Namespace) -> RecordWrite:
    """A decision is never edited, so a new category is a new decision by the same author with the same text that supersedes the old one."""
    if not (args.why and args.why.strip()):
        raise refuse("recategorise needs --why: the reason for the new category, stored as the new decision's why")
    old = memory.require_decision(args.decision)
    old_fields = old.fields
    old_category = old_fields.get("category")
    if old_fields.get("status") not in LIVE_DECISION_STATUSES:
        raise refuse(f"{old.record_id} is already {old_fields.get('status')}; recategorise the decision that replaced it ({', '.join(old_fields.get('superseded_by') or [])})")
    if old_category == args.category:
        raise refuse(f"{old.record_id} already has category {args.category}")
    if args.category == RISK_ACCEPTED_CATEGORY and not old_fields.get("revisit_when"):
        raise refuse(f"a risk-accepted decision needs revisit_when, and {old.record_id} has none; {OWNER_NAME} decides that with harness decide --category {RISK_ACCEPTED_CATEGORY} --revisit-when …")
    modules = as_list(old_fields.get("modules"))
    authority = decision_authority(str(old_fields.get("decided_by")), args.category, modules[0] if modules else HELM_MODULE)
    refuse_recategorising_a_vetoable_answer(memory, old)
    approval_ids = ordered_approvals(comma_list(args.approved_by))
    refuse_unapproved_recategorisation(memory, old, approval_ids, args.category)
    approval = memory.decision(approval_ids[0]) if approval_ids else None
    provenance = (approval.fields.get("provenance") if approval else old_fields.get("provenance")) or DEFAULT_PROVENANCE
    decision_id = memory.next_id(authority.prefix, [memory.decisions_dir])
    fields = envelope(decision_id, provenance, args.why, old_fields.get("source"), old_fields.get("meeting"), bottom_line=args.bottom_line)
    fields.update({key: old_fields.get(key) for key in RECORD_SCHEMAS["decision"].fields})
    fields.update({"category": args.category, "status": authority.status, "supersedes": [old.record_id], "superseded_by": []})
    if approval_ids:
        fields["approved_by"] = approval_ids if len(approval_ids) > 1 else approval_ids[0]
    refuse_invalid("decision", fields, f"decisions/{decision_id}.md")
    body = re.sub(rf"^# {re.escape(old.record_id)} · ", f"# {decision_id} · ", old.body, count=1, flags=re.MULTILINE)
    old_why = section_text(body, "Why")
    approval_note = f" with the approval of {' and '.join(approval_ids)}" if approval_ids else ""
    recategorised_line = f"Recategorised from {old.record_id} ({old_category or 'none'} → {args.category}){approval_note}."
    body = replace_section(body, "Why", recategorised_line if old_why in ("", NONE_GIVEN) else f"{old_why}\n\n{recategorised_line}")
    new_decision = RecordFile(memory.decisions_dir / f"{decision_id}.md", fields, body)
    change_note = f"category only: {old_category or 'none'} → {args.category}; the decision itself is unchanged"
    note_args = argparse.Namespace(why=args.why, source=old_fields.get("source"), meeting=old_fields.get("meeting"), decided_by=old_fields.get("decided_by"), statement=old.section("Decision"), consequence=[change_note])
    updated = {decision.record_id: decision for decision in memory.decisions()}
    old_fields["status"] = "superseded"
    old_fields["superseded_by"] = [*(old_fields.get("superseded_by") or []), decision_id]
    updated.update({old.record_id: old, decision_id: new_decision})
    changes = [
        FileChange(new_decision.path, new_decision.render(), new_record=True),
        FileChange(old.path, old.render()),
        *corrected_note(memory, old, fields, "superseded", note_args),
        FileChange(memory.decisions_dir / "INDEX.md", render_decisions_index(list(updated.values()))),
    ]
    recategorised = f"{old.record_id} {old_category or 'none'} → {args.category}"
    commit = CommitDetails(
        owner=modules[0] if modules else HELM_MODULE, record_label=f"{decision_id} decision", summary=f"recategorise {recategorised}", record_path=f"decisions/{decision_id}.md",
        modules=modules, author=fields["recorded_by"], attribution=attribution_text(fields["provenance"], decided_by=str(old_fields.get("decided_by"))), reason=args.why.strip(),
        extra_trailers=[f"Recategorised: {recategorised}", *([f"Approved-by: {', '.join(approval_ids)}"] if approval_ids else [])],
    )
    return RecordWrite(decision_id, changes, commit, decision_id)


# ---------------------------------------------------------------- questions and answers


def feature_value(item_ids: list[str]) -> str | list[str] | None:
    if not item_ids:
        return None
    return item_ids[0] if len(item_ids) == 1 else item_ids


def as_list(value: object) -> list[str]:
    if value in (None, ""):
        return []
    return [str(item) for item in value] if isinstance(value, list) else [str(value)]


def question_body(question_id: str, title: str, question_text: str, args: argparse.Namespace) -> str:
    sections = [
        f"# {question_id} · {title}\n",
        f"## Context\n{args.context or NONE_GIVEN}\n",
        f"## Question\n{question_text}\n",
        f"## Options the team sees\n{bullet_list(args.option)}\n",
        f"## What the team would do\n{args.would_do or NONE_GIVEN}\n",
        f"## Already checked\n{bullet_list(args.checked)}\n",
    ]
    return "\n".join(sections)


@dataclass
class FeatureLinks:
    """The roadmap items a question names, and whether it blocks them."""

    blocking: bool
    feature: str | list[str] | None


def feature_links(memory: Memory, module: str, blocks: str | None, related: str | None) -> FeatureLinks:
    blocked_items, related_items = comma_list(blocks), comma_list(related)
    item_ids = [*blocked_items, *[item for item in related_items if item not in blocked_items]]
    known_items = memory.roadmap(module).item_ids()
    for item_id in item_ids:
        if item_id not in known_items:
            raise refuse(f"unknown feature or iteration {item_id} in modules/{module}/roadmap.json")
    return FeatureLinks(bool(blocked_items), feature_value(item_ids))


def question_scope(question_fields: dict) -> str | None:
    blocked = as_list(question_fields.get("feature"))
    return f"blocks {', '.join(blocked)}" if question_fields.get("blocking") and blocked else None


def refuse_precedent_ok_without_why(tags: list[str], why: str | None) -> None:
    """The lead's precedent-ok tag lifts the fail-closed word match, so it is recorded with its reason."""
    if PRECEDENT_OK_TAG in {tag.strip().casefold() for tag in tags} and not (why and why.strip()):
        raise refuse(f"{PRECEDENT_OK_TAG} needs --why: the lead's reason that the question only cites, and does not ask for, an owner-only change")


def build_question(memory: Memory, module: str, args: argparse.Namespace) -> RecordWrite:
    if not args.priority:
        raise refuse(f"a new question needs --priority, one of {', '.join(PRIORITIES)}")
    refuse_precedent_ok_without_why(comma_list(args.tags), args.why)
    refuse_unknown_maybe_answered(memory, module, [], comma_list(args.tags))
    links = feature_links(memory, module, args.blocks, args.feature)
    question_id = memory.next_id(f"Q-{module}", memory.question_dirs)
    provenance = author_provenance(default_author(), args.provenance)
    fields = envelope(question_id, provenance, args.why, args.source, args.meeting, bottom_line=args.bottom_line)
    fields.update({
        "from": module,
        "to": args.to or QUESTION_DEFAULTS["to"],
        "module": module,
        "scope": args.scope or QUESTION_DEFAULTS["scope"],
        "category": require_category(args.category, "question"),
        "tags": comma_list(args.tags),
        "kind": args.kind or QUESTION_DEFAULTS["kind"],
        "priority": args.priority,
        "blocking": links.blocking,
        "feature": links.feature,
        "status": "open",
    })
    if PRECEDENT_OK_TAG in normalised_tags(fields):
        fields[PRECEDENT_OK_WHY_FIELD] = args.why.strip()
    if args.brief is not None:
        set_optional(fields, BRIEF_FIELD, stored_brief(memory, module, question_id, args.brief))
    refuse_invalid("question", fields, f"inbox/helm/{question_id}.md")
    body = question_body(question_id, args.title or one_line(args.question), args.question, args)
    changes = [FileChange(memory.inbox_dir / f"{question_id}.md", render_record(fields, body), new_record=True)]
    items: list[str] = []
    if args.propose:
        roadmap, _, items = propose_items(memory, module, question_id, args)
        changes.append(FileChange(roadmap.path, roadmap.text()))
    commit = CommitDetails(
        owner=module, record_label=f"{question_id} question", summary=args.question, record_path=f"inbox/helm/{question_id}.md", modules=[module],
        author=fields["recorded_by"], attribution=attribution_text(provenance), reason=reason_text(args.why), scope=question_scope(fields), source=args.source,
        meeting=args.meeting,
    )
    return RecordWrite(question_id, changes, commit, "\n".join([question_id, *items]))


def propose_items(memory: Memory, module: str, question_id: str, args: argparse.Namespace) -> WaitingItems:
    """The items a new question proposes, put on the one feature --feature names, to wait there for the answer."""
    roadmap = memory.roadmap(module)
    feature = roadmap.feature(args.feature or "")
    if feature is None:
        raise refuse("--propose needs --feature with one feature id: the feature whose checklist the items would join")
    if args.category == RISK_ACCEPTED_CATEGORY or args.kind == AUTHORIZATION_KIND:
        raise refuse(f"a {RISK_ACCEPTED_CATEGORY} or {AUTHORIZATION_KIND} question takes no --propose: a click on an item cannot settle it; ask it without --propose")
    items = new_items(memory, roadmap, feature, args.propose)
    feature[PROPOSED_FIELD] = [*(feature.get(PROPOSED_FIELD) or []), *(ProposedItem(item=item, question=question_id) for item in items)]
    return WaitingItems(roadmap, feature, items)


def question_team(question_id: object) -> str | None:
    match = QUESTION_ID_PATTERN.fullmatch(str(question_id))
    return match.group(1) if match else None


def answered_note(memory: Memory, question_id: str) -> RecordFile | None:
    team = question_team(question_id)
    path = memory.outbox_dir(team) / f"{question_id}.answered.md" if team else None
    return read_record(path) if path and path.exists() else None


def refuse_unasked_revision(question_id: str, old_text: str, title_changes: bool, answer_note: RecordFile | None, answered: bool, other_changes: bool, args: argparse.Namespace) -> None:
    """A revision happens only when the caller says which: --reword for new text or title, --reopen for an answered question."""
    text_changes = one_line(old_text) != one_line(args.question)
    if answered and not args.reopen:
        decision_id = answer_note.fields.get("decision") if answer_note else "no decision"
        raise refuse(f"{question_id} is answered ({decision_id}); pass --reopen to reopen it and clear its answer")
    if text_changes and not args.reword:
        raise refuse(f"{question_id} already asks {one_line(old_text)!r}; the CLI assigns question ids, so drop {question_id} to ask a new question, or pass --reword to change its text")
    if title_changes and not args.reword:
        raise refuse(f"pass --reword to change {question_id}'s title")
    if not text_changes and not title_changes and not args.reopen and not other_changes:
        raise refuse(f"nothing to change in {question_id}; the CLI assigns question ids, so drop {question_id} to ask a new question")


def revised_body(question_id: str, body: str, args: argparse.Namespace) -> str:
    """What the team would do may change on any revision; the other body sections only with --reword."""
    given = {"--context": args.context, "--option": args.option, "--checked": args.checked}
    for flag, value in given.items():
        if value and not args.reword:
            raise refuse(f"{flag} changes the question's body; pass --reword to change {question_id}'s body")
    if args.would_do:
        body = replace_section(body, "What the team would do", args.would_do)
    if args.context:
        body = replace_section(body, "Context", args.context)
    if args.option:
        body = replace_section(body, "Options the team sees", bullet_list(args.option))
    if args.checked:
        body = replace_section(body, "Already checked", bullet_list(args.checked))
    return body


def build_question_revision(memory: Memory, module: str, question_id: str, args: argparse.Namespace) -> RecordWrite:
    """A caller-named question id: only a deliberate --reword of its text, or a --reopen of an answered one."""
    if args.propose:
        raise refuse("--propose goes with a new question; ask a new one for these items")
    question = memory.question(question_id)
    if question is None or question.fields.get("from") != module:
        if not (args.reword or args.reopen):
            raise refuse(f"the CLI assigns question ids (STANDARD §4: never pick a number by hand); drop {question_id} to ask a new question, or pass --reword to change an existing question's text")
        raise refuse(f"unknown question {question_id} in team {module}")
    refuse_held_revision(memory, question, args.approved_by)
    old_text = question.section("Question")
    old_title = body_title(question.body)
    text_changes = one_line(old_text) != one_line(args.question)
    title_changes = args.title is not None and one_line(args.title) != one_line(old_title)
    answered = question.fields.get("status") == "answered"
    answer_note = answered_note(memory, question_id) if answered else None
    provenance = author_provenance(default_author(), args.provenance)
    fields = revised_fields(question.fields, provenance, args.why, args.source, args.meeting)
    body = question.body
    content_before = (revised_fields(question.fields, provenance, args.why, None, args.meeting), body)
    fields.update({flag: getattr(args, flag) for flag in QUESTION_METADATA_FLAGS if getattr(args, flag)})
    if args.brief is not None:
        set_optional(fields, BRIEF_FIELD, stored_brief(memory, module, question_id, args.brief))
    if args.bottom_line is not None:
        fields[BOTTOM_LINE_FIELD] = args.bottom_line
    if args.tags is not None:
        if PRECEDENT_OK_TAG not in normalised_tags(question.fields):
            refuse_precedent_ok_without_why(comma_list(args.tags), args.why)
            if PRECEDENT_OK_TAG in {tag.strip().casefold() for tag in comma_list(args.tags)}:
                fields[PRECEDENT_OK_WHY_FIELD] = args.why.strip()
        refuse_unknown_maybe_answered(memory, module, question.fields.get("tags"), comma_list(args.tags))
        fields["tags"] = comma_list(args.tags)
    if args.blocks is not None or args.feature is not None:
        links = feature_links(memory, module, args.blocks, args.feature)
        fields.update({"blocking": links.blocking, "feature": links.feature})
    body = revised_body(question_id, body, args)
    refuse_unasked_revision(question_id, old_text, title_changes, answer_note, answered, (dict(fields), body) != content_before, args)
    refuse_marker_removal(memory, question, fields, args.approved_by)
    refuse_invalid("question", fields, f"inbox/helm/{question_id}.md")
    if text_changes:
        body = replace_section(body, "Question", args.question)
        fields[REWORDED_FROM_FIELD] = old_text
    elif title_changes:
        fields[REWORDED_FROM_FIELD] = old_title
    if title_changes:
        body = re.sub(rf"^# {re.escape(question_id)} · .*$", f"# {question_id} · {args.title}", body, count=1, flags=re.MULTILINE)
    refuse_owner_subject_drop(memory, question, RecordFile(question.path, fields, body), args.approved_by)
    changes = []
    target_path = question.path
    if answered:
        fields["status"] = "open"
        fields[REOPENED_FROM_FIELD] = reopened_from_text(answer_note)
        body = without_partial_answer(body)
        target_path = memory.inbox_dir / f"{question_id}.md"
        changes.append(FileChange(question.path, None))
    changes.insert(0, FileChange(target_path, render_record(fields, body), new_record=target_path != question.path))
    action = "reopened" if answered else "reworded" if text_changes else "revised"
    commit = CommitDetails(
        owner=module, record_label=f"{question_id} question", summary=f"{action}: {args.question}", record_path=memory.relative(target_path), modules=[module],
        author=default_author(), attribution=attribution_text(provenance), reason=reason_text(args.why), scope=question_scope(fields),
        reworded_from=fields.get(REWORDED_FROM_FIELD), meeting=args.meeting,
    )
    return RecordWrite(question_id, changes, commit, question_id)


def require_answering_decision(decision: RecordFile, team: str) -> RecordFile:
    """An answer rests on a live decision that names the asking team's module."""
    decision_id = decision.record_id
    if decision.fields.get("status") not in LIVE_DECISION_STATUSES:
        raise refuse(f"{decision_id} is {decision.fields.get('status')}; answer with a pending-review or active decision")
    if team not in (decision.fields.get("modules") or []):
        raise refuse(f"{decision_id} does not name module {team}; answer with a decision for the asking team")
    return decision


def refuse_unauthorised_answer(memory: Memory, question: RecordFile, answered_by: str, team: str) -> None:
    """A person's answer follows the decide rule: the owner on anything, a product decider on a product or priority question, nobody else."""
    refuse_bare_person_name(answered_by, "--answered-by")
    if not answered_by.startswith(OWNER_AUTHOR_PREFIX) or answered_by == OWNER:
        return
    if answered_by not in PRODUCT_DECIDERS:
        decision_authority(answered_by, question.fields.get("category"), team)
    refuse_outside_product_scope(memory, question, answered_by, team)


def require_claimed(memory: Memory, question: RecordFile) -> None:
    """Helm claims a question before it answers it (STANDARD §11), so an answer reads it from processing/."""
    if question.path.parent != memory.processing_dir:
        raise refuse(f"{question.record_id} is not claimed; claim it first: harness claim {question.record_id} (STANDARD §11)")


def with_partial_answer_line(body: str, line: str) -> str:
    """The question body with one more line under Partial answer."""
    existing = section_text(body, "Partial answer")
    return replace_section(body, "Partial answer", f"{existing}\n{line}".strip())


def partial_answer_changes(memory: Memory, question: RecordFile, fields: dict, body: str) -> list[FileChange]:
    """A partial question goes back to inbox/helm/; an escalated one or one holding a lead answer stays in processing/ until the owner (STANDARD §7)."""
    text = render_record(fields, body)
    if is_escalated(memory, question) or fields.get(LEAD_ANSWER_FIELD):
        return [FileChange(question.path, text)]
    return [FileChange(memory.inbox_dir / question.path.name, text, new_record=True), FileChange(question.path, None)]


def helm_phase_owner_word(question: RecordFile) -> str | None:
    """The first mod, plugin, hook, standard, settings or CLAUDE word in the question, unless the lead tagged it precedent-ok."""
    if PRECEDENT_OK_TAG in normalised_tags(question.fields):
        return None
    found = HELM_PHASE_OWNER_WORDS.search(question_subject_text(question))
    return found.group(0).lower() if found else None


def refuse_inferred_owner_word(memory: Memory, question: RecordFile) -> None:
    """An owner word holds a lead answer on a Helm phase, so the same answer relabelled as the owner's precedent is refused."""
    owner_word = helm_phase_owner_word(question) if blocks_helm_phase(memory, question) else None
    if owner_word:
        raise refuse(
            f"{question.record_id} blocks a Helm phase and names {owner_word!r}: {OWNER_WORD_SUBJECTS}; only {OWNER_NAME} settles it, "
            f"so an answer from that precedent is refused. Tag it {PRECEDENT_OK_TAG} with a --why if it only cites the subject, or ask {OWNER_NAME}"
        )


def refuse_decision_for_another_question(decision: RecordFile, question: RecordFile) -> None:
    """§8 flags and Differences are judged for one question, so a Helm-phase answer rests on the decision made for it."""
    decided_for = decision.fields.get("question")
    if decided_for != question.record_id:
        raise refuse(
            f"{decision.record_id} was decided for {decided_for or 'no question'}; {question.record_id} blocks a Helm phase, so its answer rests on a decision made for it: "
            f"harness decide {question.fields.get('from')} --question {question.record_id} … (STANDARD §8)"
        )


def helm_phase_hold_reasons(memory: Memory, answered_by: str, decision: RecordFile, question: RecordFile) -> list[str]:
    """Helm's answer settles a question that blocks a Helm phase when STANDARD §8 holds and the question names no owner word; a default never does. Empty means it settles."""
    if is_default_author(answered_by):
        return [f"a default never settles a question that blocks a Helm phase; {OWNER_NAME} answers it (STANDARD §10)"]
    owner_word = helm_phase_owner_word(question)
    word_reasons = [f"the question names {owner_word!r}: {OWNER_WORD_SUBJECTS}; {OWNER_NAME} settles it on a Helm phase unless it is tagged {PRECEDENT_OK_TAG}"] if owner_word else []
    reasons = []
    if not criteria_all_true(decision.fields):
        reasons.append(f"{decision.record_id}'s four §8 criteria are not all true")
    precedent_ids = as_list(decision.fields.get("precedents"))
    if not precedent_ids:
        reasons.append(f"{decision.record_id} names no precedent (precedent_same_scope)")
    for precedent_id in precedent_ids:
        precedent = memory.decision(precedent_id)
        if precedent is None or precedent.fields.get("status") != "active":
            reasons.append(f"precedent {precedent_id} is not active (precedent_active)")
        elif not precedent_covers(precedent, question):
            reasons.append(f"precedent {precedent_id} shares neither the module nor the category (precedent_same_scope)")
    decision_zone = zone_of(decision.fields)
    if decision_zone:
        reasons.append(f"{decision.record_id} is in the {decision_zone} zone (outside_forbidden_zones)")
    section_8_reasons = [*reasons, "a lead answer settles a Helm-phase question only when STANDARD §8 holds"] if reasons else []
    return [*section_8_reasons, *word_reasons]


def require_held_default_decision(memory: Memory, decision: RecordFile, question: RecordFile) -> None:
    """A held answer is the P2/P3 default decided for this very question, so the owner's digest verdict on it is their verdict on this answer."""
    if decision.fields.get("question") != question.record_id or not is_p2p3_default_author(str(decision.fields.get("decided_by") or "")):
        raise refuse(
            f"{decision.record_id} is not the P2/P3 default decided for {question.record_id}; a held answer rests on "
            f'harness decide {question.fields.get("from")} --question {question.record_id} --decided-by "{P2P3_DEFAULT_AUTHOR}" …'
        )


def held_answer_write(memory: Memory, question: RecordFile, decision: RecordFile, held_reason: str, fields: dict, commit: CommitDetails, args: argparse.Namespace) -> RecordWrite:
    """The question waits in processing/ holding the default, and the team gets <Q>.held.md instead of an answer to act on."""
    team = str(question.fields.get("from"))
    held_path = memory.outbox_dir(team) / f"{question.record_id}.{HELD_STATUS}.md"
    taken = [path for path in (held_path, memory.outbox_dir(team) / f"{question.record_id}.answered.md") if path.exists()]
    if taken:
        raise refuse(f"{memory.relative(taken[0])} already exists; a held default is written once, and {OWNER_NAME} answers {question.record_id} now")
    now = fields["recorded_at"]
    fields.update({"status": "partial", LEAD_ANSWER_FIELD: decision.record_id, HELD_UNTIL_FIELD: HELD_UNTIL_OK})
    held_line = f"- {now[:10]} · {args.answered_by} · {one_line(args.answer)} ({decision.record_id}; held until {OWNER_NAME}'s ok: the question {held_reason})"
    body = with_partial_answer_line(question.body, held_line)
    note_fields = envelope(None, fields["provenance"], args.why, args.source, args.meeting)
    note_fields.update({"question": question.record_id, "decision": decision.record_id, "status": HELD_STATUS, "answered_by": args.answered_by, "answered_at": now})
    refuse_invalid(HELD_STATUS, note_fields, held_path.name)
    changes = [FileChange(held_path, render_record(note_fields, f"{args.answer}\n\n{HELD_NOTE_LINE}\n"), new_record=True), *partial_answer_changes(memory, question, fields, body)]
    commit.record_path = memory.relative(held_path)
    return RecordWrite(question.record_id, changes, commit, f"{question.record_id}: held until {OWNER_NAME}'s ok")


def build_answer(memory: Memory, args: argparse.Namespace, claimed: RecordFile | None = None, decided: RecordFile | None = None) -> RecordWrite:
    """`claimed` and `decided` are the question and the decision of a click's one write, not on disk yet: both meet every check a read one meets, and that write settles the item itself."""
    question = claimed or memory.require_question(args.question)
    team = question.fields.get("from")
    if question.fields.get("status") == "answered":
        raise refuse(f"{args.question} is already answered")
    provenance = author_provenance(args.answered_by, args.provenance)
    refuse_unauthorised_answer(memory, question, args.answered_by, team)
    refuse_misused_default(memory, question, args.answered_by)
    held_reason = held_default_reason(memory, question, args.answered_by)
    inferred = is_inferred_answer(args.answered_by)
    lead_answer = not inferred and not args.answered_by.startswith(OWNER_AUTHOR_PREFIX)
    if inferred:
        refuse_invalid_inferred_answer(memory, question, args)
        refuse_inferred_owner_word(memory, question)
    elif lead_answer and not args.partial and held_reason is None:
        if is_default_author(args.answered_by):
            refuse_owner_only_lead_answer(memory, question, "a default answer", for_default=True)
        else:
            refuse_owner_only_lead_answer(memory, question)
    held_by = question.fields.get(LEAD_ANSWER_FIELD)
    if held_by and not args.partial and args.answered_by != OWNER:
        raise refuse(f"{args.question} holds the lead answer {held_by} and waits for {OWNER_NAME}; only {OWNER_NAME} settles it, so {args.answered_by}'s answer is refused (a --partial note is fine)")
    now = utc_now()
    source = args.source or question.fields.get("source")
    commit = CommitDetails(
        owner=team, record_label=f"{args.question} answer", summary=question.section("Question"), record_path="", modules=[team],
        author=default_author(), attribution=attribution_text(provenance, answered_by=args.answered_by), reason=reason_text(args.why, args.answer),
        scope=question_scope(question.fields), source=source, meeting=args.meeting,
    )
    fields = revised_fields(question.fields, provenance, args.why, None, args.meeting)
    if args.partial:
        if args.approve_items is not None:
            raise refuse("a --partial note settles nothing, so it takes no --approve-items")
        require_claimed(memory, question)
        fields["status"] = "partial"
        partial_line = f"- {now[:10]} · {args.answered_by} · {one_line(args.answer)}"
        body = with_partial_answer_line(question.body, partial_line)
        changes = partial_answer_changes(memory, question, fields, body)
        commit.record_path = memory.relative(changes[0].path)
        return RecordWrite(args.question, changes, commit, f"{args.question}: partial")
    if not args.decision:
        raise refuse("an answer needs --decision D-… (STANDARD §6.3), or --partial")
    decision = require_answering_decision(decided or memory.require_decision(args.decision), team)
    require_claimed(memory, question)
    if held_reason:
        require_held_default_decision(memory, decision, question)
        if decision.fields.get("status") == "pending-review":
            return held_answer_write(memory, question, decision, held_reason, fields, commit, args)
    helm_phase_lead_answer = lead_answer and not held_reason and blocks_helm_phase(memory, question)
    if helm_phase_lead_answer:
        refuse_decision_for_another_question(decision, question)
    hold_reasons = helm_phase_hold_reasons(memory, args.answered_by, decision, question) if helm_phase_lead_answer else []
    if hold_reasons:
        fields.update({"status": "partial", LEAD_ANSWER_FIELD: decision.record_id})
        held_because = "; ".join(hold_reasons)
        lead_line = f"- {now[:10]} · {args.answered_by} · {one_line(args.answer)} ({decision.record_id}; open for {OWNER_NAME}: {held_because})"
        body = with_partial_answer_line(question.body, lead_line)
        changes = partial_answer_changes(memory, question, fields, body)
        commit.record_path = memory.relative(changes[0].path)
        return RecordWrite(args.question, changes, commit, f"{args.question}: recorded, open for {OWNER_NAME} ({held_because})")
    earlier_note = answered_note(memory, args.question)
    archived_path = memory.archive_dir / f"{args.question}.md"
    fields["status"] = "answered"
    for hold_field in (LEAD_ANSWER_FIELD, HELD_UNTIL_FIELD):
        fields.pop(hold_field, None)
    item_changes = [] if decided else answered_items(memory, question, decision, args.approve_items)
    archive_changes = [FileChange(archived_path, render_record(fields, question.body), new_record=True), FileChange(question.path, None), *item_changes]
    if earlier_note:
        earlier_decision = earlier_note.fields.get("decision")
        if earlier_decision not in (decision.fields.get("supersedes") or []):
            raise refuse(
                f"{args.question} was answered before by {earlier_decision}; answer it with a decision that supersedes {earlier_decision} "
                f"(its correction reaches the team as {earlier_decision}.corrected.md)"
            )
        commit.record_path = memory.relative(archived_path)
        return RecordWrite(args.question, archive_changes, commit, f"{args.question}: answered (the change reached the team as outbox/{team}/{earlier_decision}.corrected.md)")
    note_fields = envelope(None, provenance, args.why, args.source, args.meeting)
    note_fields.update({"question": args.question, "decision": args.decision, "status": "answered", "answered_by": args.answered_by, "answered_at": now})
    if inferred:
        note_fields["differences"] = args.differences.strip()
    refuse_invalid("answered", note_fields, f"{args.question}.answered.md")
    note_path = memory.outbox_dir(team) / f"{args.question}.answered.md"
    commit.record_path = memory.relative(note_path)
    return RecordWrite(args.question, [FileChange(note_path, render_record(note_fields, f"{args.answer}\n"), new_record=True), *archive_changes], commit, f"{args.question}: answered")


def build_question_claim(memory: Memory, question_id: str, args: argparse.Namespace) -> RecordWrite:
    """The question moves unchanged from inbox/helm/ to inbox/helm/processing/ under the memory lock, so a second claim finds it taken (STANDARD §7, §11)."""
    if not QUESTION_ID_PATTERN.fullmatch(question_id):
        raise refuse(f"{question_id!r} is not a question id; claim takes Q-<team>-nnnn")
    question = memory.require_question(question_id)
    if question.fields.get("status") == "answered" or question.path.parent == memory.archive_dir:
        raise refuse(f"{question_id} is already answered")
    if question.path.parent == memory.processing_dir:
        raise refuse(f"{question_id} is already claimed ({memory.relative(question.path)}); one session processes a question")
    if question.fields.get(LEAD_ANSWER_FIELD):
        raise refuse(f"{question_id} holds the lead answer {question.fields[LEAD_ANSWER_FIELD]} and waits for {OWNER_NAME}; the inbox loop does not claim it again")
    claimed_path = memory.processing_dir / question.path.name
    team = question.fields.get("from")
    commit = CommitDetails(
        owner=team, record_label=f"{question_id} claim", summary=question.section("Question"), record_path=memory.relative(claimed_path), modules=[team],
        author=default_author(), attribution="", reason=reason_text(args.why, CLAIM_REASON),
    )
    changes = [FileChange(claimed_path, question.path.read_text(), new_record=True), FileChange(question.path, None)]
    return RecordWrite(question_id, changes, commit, f"{question_id}: claimed ({memory.relative(claimed_path)})")


def build_claim_release(memory: Memory, question_id: str, args: argparse.Namespace) -> RecordWrite:
    """A claim left by a session that ended goes back to inbox/helm/ unchanged; an escalated question or a held answer keeps waiting for the owner in processing/."""
    question = memory.require_question(question_id)
    if question.path.parent != memory.processing_dir:
        raise refuse(f"{question_id} is not claimed; only a question in {memory.relative(memory.processing_dir)}/ can be released")
    if is_escalated(memory, question):
        raise refuse(f"{question_id} is escalated to {OWNER_NAME}; it stays in processing/ until that decision closes it (STANDARD §7)")
    if question.fields.get(LEAD_ANSWER_FIELD):
        raise refuse(f"{question_id} holds the lead answer {question.fields[LEAD_ANSWER_FIELD]} and waits for {OWNER_NAME} in processing/; a release would let the inbox loop claim it again")
    released_path = memory.inbox_dir / question.path.name
    team = question.fields.get("from")
    commit = CommitDetails(
        owner=team, record_label=f"{question_id} claim released", summary=question.section("Question"), record_path=memory.relative(released_path), modules=[team],
        author=default_author(), attribution="", reason=reason_text(args.why, CLAIM_RELEASE_REASON),
    )
    changes = [FileChange(released_path, question.path.read_text(), new_record=True), FileChange(question.path, None)]
    return RecordWrite(question_id, changes, commit, f"{question_id}: released ({memory.relative(released_path)})")


def build_qa_block(memory: Memory, module: str, record_id: str, args: argparse.Namespace) -> RecordWrite:
    answered_path = memory.outbox_dir(module) / f"{record_id}.answered.md"
    corrected_path = memory.outbox_dir(module) / f"{record_id}.corrected.md"
    note_path = answered_path if answered_path.exists() else corrected_path
    if not note_path.exists():
        raise refuse(f"no answered or corrected outbox file for {record_id} in outbox/{module}/")
    qa_path = memory.module_dir(module) / "qa.md"
    qa_text = qa_path.read_text() if qa_path.exists() else QA_HEADER.format(module=module)
    if record_id in QA_BLOCK_PATTERN.findall(qa_text):
        raise refuse(f"modules/{module}/qa.md already has a block for {record_id}")
    note = read_record(note_path)
    question_id = note.fields.get("question")
    question = memory.question(question_id) if question_id else None
    question_text = one_line(question.section("Question")) if question else ""
    lines = [f"## {record_id} · {str(note.fields.get('answered_at') or utc_now())[:10]}"]
    if note_path == answered_path:
        lines.append(f"- **Question:** {question_text or NONE_GIVEN}")
    else:
        lines.append(f"- **Question:** {f'{question_id}: {question_text}' if question_id else NONE_GIVEN}")
    lines.extend([f"- **Answer:** {one_line(note.body)}", f"- **Decision:** {note.fields.get('decision')}"])
    if note_path == corrected_path:
        lines.append(f"- **Replaces:** {note.fields.get('replaces')} ({note.fields.get('change')})")
    lines.append(f"- **Answered by:** {note.fields.get('answered_by')}")
    new_text = f"{qa_text.rstrip()}\n\n" + "\n".join(lines) + "\n"
    commit = CommitDetails(
        owner=module, record_label=f"{record_id} qa", summary=f"read {note_path.name}", record_path=f"modules/{module}/qa.md", modules=[module],
        author=default_author(), attribution="", reason=reason_text(args.why),
    )
    return RecordWrite(record_id, [FileChange(qa_path, new_text)], commit, record_id)


def refuse_second_escalation(memory: Memory, question: RecordFile) -> None:
    """One question, one open escalation: an existing note or an open escalation file refuses another."""
    team = question.fields.get("from")
    note_path = memory.outbox_dir(team) / f"{question.record_id}.escalated.md"
    if note_path.exists():
        raise refuse(f"{question.record_id} is already escalated ({read_record(note_path).fields.get('escalation')}); the owner's decision closes it")
    for escalation in memory.records_in(memory.escalations_dir, "E-"):
        if escalation.fields.get("question") == question.record_id and escalation.fields.get("status") == "open":
            raise refuse(f"{question.record_id} is already escalated ({escalation.record_id}); the owner's decision closes it")


def build_escalation(memory: Memory, modules: list[str], args: argparse.Namespace) -> RecordWrite:
    """The question stays where it is, with status open until the owner decides: Helm claims it first, so it waits in processing/ (STANDARD §7)."""
    question = memory.require_question(args.question)
    if question.fields.get("status") not in OPEN_QUESTION_STATUSES:
        raise refuse(f"{args.question} is {question.fields.get('status')}, not open")
    if not ESCALATION_REASON_PATTERN.fullmatch(args.reason):
        raise refuse(f"reason {args.reason!r} is not forbidden-zone:<{'|'.join(FORBIDDEN_ZONES)}>, criterion:<flag> or adviser-conflict (STANDARD §6.5)")
    if not args.recommendation.strip():
        raise refuse(f"{args.question}: an escalation needs a Recommendation for {OWNER_NAME}; pass --recommendation \"<what you recommend>\" (STANDARD §6.5)")
    refuse_second_escalation(memory, question)
    if question.fields.get(HELD_UNTIL_FIELD):
        raise refuse(
            f"{args.question} holds the default {question.fields.get(LEAD_ANSWER_FIELD)} until {OWNER_NAME}'s ok; {OWNER_NAME} rules on it in the digest "
            "(ok, no: or clarify:), so it is not escalated"
        )
    require_claimed(memory, question)
    escalation_id = memory.next_id("E", [memory.escalations_dir])
    provenance = author_provenance(default_author(), args.provenance)
    fields = envelope(escalation_id, provenance, args.why, args.source, args.meeting, bottom_line=args.bottom_line)
    fields.update({"question": args.question, "desk": args.desk, "modules": modules, "blocking": comma_list(args.blocking) or modules, "reason": args.reason, "status": "open", "decision": None})
    refuse_invalid("escalation", fields, f"escalations/{escalation_id}.md")
    sections = [
        f"# {escalation_id} · {args.title}\n",
        f"## Question\n{question.section('Question')}\n",
        f"## Context\n{args.context or NONE_GIVEN}\n",
        f"## Options\n{bullet_list(args.option)}\n",
        f"## Recommendation\n{args.recommendation}\n",
        f"## Owner's answer\n{OPEN_ANSWER_TEXT}\n",
    ]
    team = question.fields.get("from")
    escalation_text = render_record(fields, "\n".join(sections))
    note_fields = envelope(None, provenance, args.why, args.source, args.meeting)
    note_fields.update({"question": args.question, "escalation": escalation_id, "status": "escalated", "answered_by": fields["recorded_by"], "answered_at": fields["recorded_at"]})
    refuse_invalid("escalated", note_fields, f"{args.question}.escalated.md")
    changes = [
        FileChange(memory.escalations_dir / f"{escalation_id}.md", escalation_text, new_record=True),
        FileChange(memory.outbox_dir(team) / f"{args.question}.escalated.md", render_record(note_fields, f"{ESCALATED_NOTE}\n"), new_record=True),
    ]
    if question.fields.get("status") != "open":
        reopened_fields = {**revised_fields(question.fields, provenance, args.why, None, args.meeting), "status": "open"}
        changes.append(FileChange(question.path, render_record(reopened_fields, question.body)))
    commit = CommitDetails(
        owner=modules[0], record_label=f"{escalation_id} escalation", summary=args.title, record_path=f"escalations/{escalation_id}.md", modules=modules,
        author=fields["recorded_by"], attribution=attribution_text(provenance), reason=reason_text(args.why, args.recommendation), scope=args.reason, source=args.source,
        meeting=args.meeting,
    )
    return RecordWrite(escalation_id, changes, commit, escalation_id)


# ---------------------------------------------------------------- actions and evidence


def outcomes_of(actions: list[RecordFile]) -> dict[str, list[RecordFile]]:
    """Every outcome per action id, in record order; more than one is a broken link."""
    outcome_lists: dict[str, list[RecordFile]] = {}
    for action in actions:
        if action.fields.get("outcome_of"):
            outcome_lists.setdefault(action.fields["outcome_of"], []).append(action)
    return outcome_lists


def build_action(memory: Memory, module: str, args: argparse.Namespace) -> RecordWrite:
    actions_dir = memory.module_dir(module) / "actions"
    action_id = memory.next_id(f"A-{module}", [actions_dir])
    provenance = args.provenance or DEFAULT_PROVENANCE
    fields = envelope(action_id, provenance, args.why, args.source, args.meeting, bottom_line=args.bottom_line)
    if args.id:
        previous_path = actions_dir / f"{args.id}.md"
        if not previous_path.exists():
            raise refuse(f"unknown action {args.id} in modules/{module}/actions/")
        previous = read_record(previous_path).fields
        if previous.get("status") in SETTLED_ACTION_STATUSES:
            raise refuse(f"{args.id} is already {previous['status']}; record a correction instead")
        earlier_outcomes = outcomes_of(memory.module_records(module, "actions")).get(args.id)
        if earlier_outcomes:
            outcome = earlier_outcomes[-1]
            raise refuse(f"{args.id} already has outcome {outcome.record_id} ({outcome.fields['status']}); act on {outcome.record_id} instead")
        fields.update({"kind": previous.get("kind"), "target": previous.get("target"), "status": args.status, "receipt": args.receipt or previous.get("receipt"), "outcome_of": args.id})
    else:
        if not args.kind or not args.target:
            raise refuse("a new action needs --kind and --target (an outcome names --id instead)")
        fields.update({"kind": args.kind, "target": args.target, "status": args.status, "receipt": args.receipt, "outcome_of": None})
    refuse_invalid("action", fields, f"modules/{module}/actions/{action_id}.md")
    commit = CommitDetails(
        owner=module, record_label=f"{action_id} action", summary=f"{fields['kind']} → {fields['target']}: {fields['status']}", record_path=f"modules/{module}/actions/{action_id}.md",
        modules=[module], author=fields["recorded_by"], attribution=attribution_text(provenance), reason=reason_text(args.why, args.receipt), source=args.source,
        meeting=args.meeting,
    )
    return RecordWrite(action_id, [FileChange(actions_dir / f"{action_id}.md", render_record(fields, ""), new_record=True)], commit, action_id)


def build_evidence(memory: Memory, module: str, args: argparse.Namespace) -> RecordWrite:
    roadmap = memory.roadmap(module)
    feature_ids = comma_list(args.feature)
    for feature_id in feature_ids:
        if roadmap.feature(feature_id) is None:
            raise refuse(f"unknown feature {feature_id} in modules/{module}/roadmap.json")
    evidence_dir = memory.module_dir(module) / "evidence"
    evidence_id = memory.next_id(f"EV-{module}", [evidence_dir])
    provenance = args.provenance or DEFAULT_PROVENANCE
    fields = envelope(evidence_id, provenance, args.why, args.source, args.meeting, bottom_line=args.bottom_line)
    fields.update({
        "criterion": args.criterion,
        "feature": feature_value(feature_ids),
        "checker": args.checker,
        "artifact_rev": args.artifact_rev,
        "result": args.result,
        "ref": args.ref,
        "checked_at": fields["recorded_at"],
    })
    refuse_invalid("evidence", fields, f"modules/{module}/evidence/{evidence_id}.md")
    changes = [FileChange(evidence_dir / f"{evidence_id}.md", render_record(fields, ""), new_record=True)]
    before = roadmap.text()
    for item in [*roadmap.iterations, *roadmap.features]:
        if args.criterion in acceptance_ids(item.get("acceptance")):
            item["artifact_rev"] = args.artifact_rev
    if roadmap.text() != before:
        changes.append(FileChange(roadmap.path, roadmap.text()))
    commit = CommitDetails(
        owner=module, record_label=f"{evidence_id} evidence", summary=f"{args.criterion}: {args.result}", record_path=f"modules/{module}/evidence/{evidence_id}.md",
        modules=[module], author=fields["recorded_by"], attribution=attribution_text(provenance), reason=reason_text(args.why), source=args.source,
        meeting=args.meeting,
    )
    return RecordWrite(evidence_id, changes, commit, evidence_id)


# ---------------------------------------------------------------- the done rule (STANDARD §6.10)


@dataclass
class CompletionReport:
    passed: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    failing: list[str] = field(default_factory=list)
    features_not_done: list[str] = field(default_factory=list)
    review_missing: bool = False
    # An iteration with no features and no acceptance has nothing to be done yet.
    not_started: bool = False

    @property
    def complete(self) -> bool:
        return not (self.missing or self.failing or self.features_not_done or self.review_missing or self.not_started)

    def problems(self) -> list[str]:
        return [
            *(["not started: no features and no acceptance"] if self.not_started else []),
            *(["passes_review is false"] if self.review_missing else []),
            *[f"missing evidence: {criterion}" for criterion in self.missing],
            *[f"failing: {criterion}" for criterion in self.failing],
            *[f"feature not done: {feature_id}" for feature_id in self.features_not_done],
        ]


def deciding_evidence(criterion: str, artifact_rev: str | None, evidence: list[RecordFile]) -> RecordFile | None:
    """The record that decides a criterion: the latest evidence for it at the item's artifact_rev; None when it has none there."""
    matching = [record for record in evidence if record.fields.get("criterion") == criterion and record.fields.get("artifact_rev") == artifact_rev]
    return matching[-1] if matching else None


def criteria_report(criteria: list[str], artifact_rev: str | None, evidence: list[RecordFile]) -> CompletionReport:
    """A criterion counts only with `pass` evidence at the item's artifact_rev; the latest record decides."""
    report = CompletionReport()
    for criterion in criteria:
        deciding = deciding_evidence(criterion, artifact_rev, evidence)
        if deciding is None:
            report.missing.append(criterion)
        elif deciding.fields.get("result") == "pass":
            report.passed.append(criterion)
        else:
            report.failing.append(f"{criterion} ({deciding.fields.get('result')})")
    return report


def feature_report(feature: dict, evidence: list[RecordFile]) -> CompletionReport:
    report = criteria_report(acceptance_ids(feature.get("acceptance")), feature.get("artifact_rev"), evidence)
    report.review_missing = feature.get("passes_review") is not True
    return report


def on_board(feature: dict) -> bool:
    """A retired feature was taken off the plan by the owner, so no view lists it and no iteration waits for it."""
    return feature.get("status") != RETIRED_STATUS


def owner_set_done(roadmap: Roadmap, feature_id: str) -> bool:
    """Whether the newest commit that moved this feature's status, the lead's or the owner's, is the owner's write that set it
    done; it reads the `Status` trailer every CLI status change writes, not the subject, which the CLI cuts at 72 characters.
    One git call per roadmap, made only for a done feature that lacks review or evidence."""
    record = f"modules/{roadmap.module}/roadmap.json#{feature_id}"
    for commit in reversed(roadmap.commits_touching):
        if commit.status_move and record in commit.records:
            return commit.is_pane_write and commit.status_move.endswith(DONE_MOVE_END)
    return False


def feature_done(roadmap: Roadmap, feature: dict, evidence: list[RecordFile]) -> bool:
    """Done either way STANDARD §6.10 allows: with review and evidence, or set done by the owner's status write."""
    return feature.get("status") == "done" and (feature_report(feature, evidence).complete or owner_set_done(roadmap, str(feature.get("id"))))


def iteration_report(roadmap: Roadmap, iteration: dict, evidence: list[RecordFile]) -> CompletionReport:
    report = criteria_report(acceptance_ids(iteration.get("acceptance")), iteration.get("artifact_rev"), evidence)
    features = [feature for feature in roadmap.features if feature.get("iteration") == iteration.get("id")]
    for feature in filter(on_board, features):
        if not feature_done(roadmap, feature, evidence):
            report.features_not_done.append(feature["id"])
    report.not_started = not features and not iteration.get("acceptance")
    return report


def iteration_done_cell(report: CompletionReport) -> str:
    if report.not_started:
        return "not started"
    return "yes" if report.complete else "no"


def label_problem(text: str, flag: str) -> str | None:
    """Why `text` is not a label, naming the form to use; None when it is one."""
    if LABEL_PATTERN.fullmatch(text):
        return None
    unaccented = unicodedata.normalize("NFKD", text.casefold()).encode("ascii", "ignore").decode()
    suggestion = NOT_IN_A_LABEL.sub("-", unaccented).strip("-")
    fix = f"use {suggestion}" if suggestion else LABEL_FORM_FIX
    return f"label {text!r} ({flag}) is not one lower-case word or kebab-case words; {fix}"


def refuse_bad_label_request(args: argparse.Namespace) -> None:
    """Every refusal of --label and --remove-label that needs no memory, so it comes before any lock."""
    for flag, labels in (("--label", args.label), ("--remove-label", args.remove_label)):
        for label in labels:
            problem = label_problem(label, flag)
            if problem:
                raise refuse(problem)
        refuse_repeated_ids(flag, labels)
    label_in_both = next((label for label in args.label if label in args.remove_label), None)
    if label_in_both is not None:
        raise refuse(f"{label_in_both} is given in both --label and --remove-label; keep it in one of them")


def set_optional(feature: dict, name: str, value: list[str] | str | None) -> None:
    """Put an optional field on the feature, or take its key off when there is no value: an absent key means none."""
    if value:
        feature[name] = value
    else:
        feature.pop(name, None)


def brief_pointer(module: str, record_id: str, given: str) -> str:
    """The stored form of what --brief names: a file of the record's own domain folder, anchored at the record's id unless given."""
    path, _, anchor = given.removeprefix(f"modules/{module}/domain/").partition("#")
    return f"modules/{module}/domain/{path}#{anchor or record_id}"


def brief_problem(memory: Memory, module: str, record_id: str, pointer: object) -> str | None:
    """Why a pointer cannot be followed, decided before anything is opened: the CLI and doctor share this one rule."""
    match = BRIEF_POINTER_PATTERN.fullmatch(pointer) if isinstance(pointer, str) else None
    if match is None or match.group(1) != module or match.group(3) != record_id:
        return f"brief {json.dumps(pointer)} is not modules/{module}/domain/<file>.md#{record_id}"
    real_path = memory.root.resolve() / "modules" / module / "domain" / match.group(2)
    if match.group(2) not in {path.name for path in memory.domain_files(module)} or (memory.module_dir(module) / "domain" / match.group(2)).resolve() != real_path:
        return f"brief {pointer} names {match.group(2)}, which is no topic file of modules/{module}/domain/"
    return None


def unfenced_lines(text: str) -> list[str]:
    """The lines of a markdown file outside fenced code, the only ones where an anchor or a heading counts."""
    lines: list[str] = []
    fence: str | None = None
    for line in LINE_BREAK_PATTERN.split(text):
        marker = FENCE_PATTERN.match(line)
        if fence is None and marker and not (marker.group(1).startswith(BACKTICK) and BACKTICK in line[marker.end():]):
            fence = marker.group(1)
        elif fence is not None and marker and marker.group(1)[0] == fence[0] and len(marker.group(1)) >= len(fence) and not line[marker.end():].strip(" \t"):
            fence = None
        elif fence is None:
            lines.append(line)
    return lines


def stored_brief(memory: Memory, module: str, record_id: str, given: str) -> str | None:
    """The pointer --brief writes, or None for none; a pointer that cannot be followed is refused before anything is written."""
    if given == NO_BRIEF:
        return None
    pointer = brief_pointer(module, record_id, given)
    problem = brief_problem(memory, module, record_id, pointer)
    if problem:
        raise refuse(f"--brief {given} for {record_id}: {problem}; give <file>.md or <file>.md#{record_id} of a file in modules/{module}/domain/, or none to clear it")
    return pointer


def labels_after(current: list[str], added: list[str], removed: list[str]) -> list[str]:
    """`current` followed by each added label it lacks, in call order, without the removed ones."""
    kept = [*current, *(label for label in added if label not in current)]
    return [label for label in kept if label not in removed]


def labels_of_each_feature(memory: Memory, module: str | None) -> list[list[str]]:
    """The labels each feature carries in one module or in every module. A module with no roadmap.json has no feature to count;
    a roadmap that is not valid JSON or not a JSON object is refused when its module is named, and skipped with a warning in a read of the whole memory."""
    labels_per_feature: list[list[str]] = []
    for name in [module] if module else memory.modules():
        roadmap_path = memory.module_dir(name) / "roadmap.json"
        if not roadmap_path.exists():
            continue
        try:
            roadmap = memory.roadmap(name)
        except SystemExit:
            if module:
                raise
            print(f"harness: warning: {memory.relative(roadmap_path)} is not valid JSON or not a JSON object, so its labels are not counted; fix it by hand first", file=sys.stderr)
            continue
        labels_per_feature.extend(as_list(feature.get("labels")) for feature in roadmap.features if isinstance(feature, dict))
    return labels_per_feature


def labels_in_use(memory: Memory, module: str | None = None) -> dict[str, int]:
    """Every feature label and every question and decision tag in use, with the number of records carrying it; one module's, or the whole memory's."""
    words_by_record = labels_of_each_feature(memory, module)
    words_by_record.extend(normalised_tag_list(question.fields.get("tags")) for question in memory.questions() if module is None or question_module(question) == module)
    words_by_record.extend(normalised_tag_list(decision.fields.get("tags")) for decision in memory.decisions() if module is None or module in as_list(decision.fields.get("modules")))
    return dict(Counter(word for words in words_by_record for word in set(words)))


def most_used_first(counts: dict[str, int]) -> list[str]:
    """The words of `counts` the most used first, then by name."""
    return sorted(counts, key=lambda word: (-counts[word], word))


def render_labels(memory: Memory, module: str | None) -> str:
    """One line per word in use, `<count>  <word>`, the most used first, then by name."""
    in_use = labels_in_use(memory, memory.require_module(module) if module else None)
    if not in_use:
        return NO_LABELS_IN_USE
    count_width = len(str(max(in_use.values())))
    return "\n".join(f"{in_use[word]:>{count_width}}  {one_line(word)}" for word in most_used_first(in_use))


def close_words(first: str, second: str) -> bool:
    """True when two different words are the same once case and separators are ignored, or one substitution, insertion or deletion apart (a typo, not a synonym)."""
    if first == second:
        return False
    plain_first, plain_second = (LABEL_SEPARATORS.sub("", word.casefold()) for word in (first, second))
    if plain_first == plain_second:
        return True
    shorter, longer = sorted((plain_first, plain_second), key=len)
    if len(longer) - len(shorter) > 1:
        return False
    mismatch = len(shorter)
    for index, (shorter_character, longer_character) in enumerate(zip(shorter, longer)):
        if shorter_character != longer_character:
            mismatch = index
            break
    rest_of_shorter = shorter[mismatch:] if len(longer) > len(shorter) else shorter[mismatch + 1:]
    return rest_of_shorter == longer[mismatch + 1:]


def near_duplicate_warnings(in_use: dict[str, int], labels: list[str]) -> dict[str, list[str]]:
    """For each label not itself in use, the words in use it is close to as `word (N records)`: the most used first, then by name."""
    warnings: dict[str, list[str]] = {}
    ranked_words = most_used_first(in_use)
    for label in labels:
        if label in in_use:
            continue
        close = [word for word in ranked_words if close_words(label, word)]
        if close:
            warnings[label] = [f"{one_line(word)} ({in_use[word]} {'record' if in_use[word] == 1 else 'records'})" for word in close]
    return warnings


def labels_in_use_after_removal(in_use: dict[str, int], carried: list[str], removed: list[str]) -> dict[str, int]:
    """`in_use` once this feature, carrying `carried`, no longer carries the `removed` words; a word nobody then carries is not in use."""
    leaving = set(carried) & set(removed)
    remaining = {word: count - (word in leaving) for word, count in in_use.items()}
    return {word: count for word, count in remaining.items() if count > 0}


def label_warnings(memory: Memory, module: str, args: argparse.Namespace) -> dict[str, list[str]]:
    """Near-duplicate warnings for the labels this call adds, matched against the words still in use once its own removals are written."""
    if not args.label:
        return {}
    in_use = labels_in_use(memory)
    feature = memory.roadmap(module).feature(args.feature_id) if args.remove_label else None
    if feature is not None:
        in_use = labels_in_use_after_removal(in_use, as_list(feature.get("labels")), args.remove_label)
    return near_duplicate_warnings(in_use, args.label)


def warn_near_duplicates(warnings: dict[str, list[str]], module: str, feature_id: str) -> None:
    """One stderr line per label that was written beside a word in use, with the command that takes it off."""
    for label, words_in_use in warnings.items():
        print(
            f"harness: warning: label {label} is close to {', '.join(words_in_use)}; it was written as given. "
            f"If it is a slip, take it off with harness feature {module} {feature_id} --remove-label {label}",
            file=sys.stderr,
        )


@dataclass
class FeatureChange:
    status: str | None
    priority: int | None
    passes_review: bool | None
    add_labels: list[str] = field(default_factory=list)
    remove_labels: list[str] = field(default_factory=list)
    severity: str | None = None
    brief: str | None = None
    bottom_line: str | None = None

    def names_a_change(self) -> bool:
        return any(value is not None for value in (self.status, self.priority, self.passes_review, self.severity, self.brief, self.bottom_line)) or bool(self.add_labels or self.remove_labels)


def stored_severity(word: str | None) -> str | None:
    """The value a severity word is stored as: `none` is no value, and no value leaves no key."""
    return None if word == NO_SEVERITY else word


def change_optional_field(feature: dict, changes: list[str], name: str, current: list[str] | str | None, new: list[str] | str | None) -> None:
    """Set an optional field and record the change line when `new` differs from `current`."""
    if new != current:
        changes.append(f"{name} {yaml_value(current)} → {yaml_value(new)}")
        set_optional(feature, name, new)


def status_trailers(from_status: str, to_status: str | None) -> list[str]:
    """The `Status` trailer of a commit that moves a feature's status, none when it does not: every CLI path writes it, so a
    status move is read from the trailer and not from a subject the CLI may cut."""
    if to_status is None or to_status == from_status:
        return []
    return [f"{STATUS_TRAILER_KEY}: {STATUS_MOVE.format(from_status=from_status, to_status=to_status)}"]


def status_history(memory: Memory, feature_id: str, from_status: str, to_status: str | None) -> list[PlannedLine]:
    """The line a status move adds to the feature's history, none when it does not move; it goes into the commit that moves the
    status, so a move whose line cannot be written is refused with it."""
    if to_status is None or to_status == from_status:
        return []
    move = STATUS_MOVE.format(from_status=from_status, to_status=to_status)
    return [with_entry(memory, feature_id, new_entry(STATUS_KIND, move, writing_author()))]


def refuse_unless_done(memory: Memory, module: str, feature: dict) -> None:
    report = feature_report(feature, memory.module_records(module, "evidence"))
    if not report.complete:
        raise refuse(f"{feature['id']} is not done under STANDARD §6.10: {'; '.join(report.problems())}")


def build_feature_change(memory: Memory, module: str, feature_id: str, requested: FeatureChange, why: str | None) -> RecordWrite:
    roadmap = memory.roadmap(module)
    feature = roadmap.feature(feature_id)
    if feature is None:
        raise refuse(f"unknown feature {feature_id} in modules/{module}/roadmap.json")
    if requested.priority is not None and requested.priority < 1:
        raise refuse("priority must be a whole number from 1 (1 runs first)")
    if requested.status not in (None, feature.get("status")) and RETIRED_STATUS in (requested.status, feature.get("status")):
        raise refuse(f"a feature enters or leaves {RETIRED_STATUS} only under the owner's decision: add --decision <D-T> --why … and {owner_rule([feature_id])}")
    changes: list[str] = []
    status_before = str(feature.get("status"))
    for field_name in ("status", "priority", "passes_review"):
        new_value = getattr(requested, field_name)
        if new_value is not None and new_value != feature.get(field_name):
            changes.append(f"{field_name} {yaml_value(feature.get(field_name))} → {yaml_value(new_value)}")
            feature[field_name] = new_value
    if requested.add_labels or requested.remove_labels:
        current_labels = as_list(feature.get("labels"))
        change_optional_field(feature, changes, "labels", current_labels, labels_after(current_labels, requested.add_labels, requested.remove_labels))
    if requested.severity is not None:
        change_optional_field(feature, changes, "severity", feature.get("severity"), stored_severity(requested.severity))
    if requested.brief is not None:
        change_optional_field(feature, changes, BRIEF_FIELD, feature.get(BRIEF_FIELD), stored_brief(memory, module, feature_id, requested.brief))
    if requested.bottom_line is not None:
        change_optional_field(feature, changes, BOTTOM_LINE_FIELD, feature.get(BOTTOM_LINE_FIELD), requested.bottom_line)
    if not changes:
        raise refuse(f"nothing to change in {feature_id}")
    if requested.status == "done":
        refuse_unless_done(memory, module, feature)
    summary = ", ".join(changes)
    commit = CommitDetails(
        owner=module, record_label=f"{feature_id} feature", summary=summary, record_path=f"modules/{module}/roadmap.json#{feature_id}", modules=[module],
        author=default_author(), attribution="", reason=reason_text(why), extra_trailers=status_trailers(status_before, requested.status),
    )
    changes_with_history = [FileChange(roadmap.path, roadmap.text()), *(line.change for line in status_history(memory, feature_id, status_before, requested.status))]
    return RecordWrite(feature_id, changes_with_history, commit, f"{feature_id}: {summary}")


@dataclass
class NewFeature:
    """What `feature <m> <id> --add` asks for; status, passes_review and artifact_rev start as a new feature always does (STANDARD §6.10)."""

    iteration: str | None
    title: str | None
    priority: int | None
    depends_on: list[str]
    parallel_with: list[str]
    acceptance: list[str]
    decision_refs: list[str]
    legacy_ids: list[str]
    labels: list[str] = field(default_factory=list)
    severity: str | None = None
    brief: str | None = None
    bottom_line: str | None = None


def acceptance_item_id(item: str) -> str:
    match = ACCEPTANCE_ITEM_PATTERN.fullmatch(item)
    if not match:
        raise refuse(f"acceptance item {item!r} is not {ACCEPTANCE_ITEM_FORM} (STANDARD §4, §6.10)")
    return match.group(1)


def require_reason(why: str | None, command: str) -> str:
    if not (why and why.strip()):
        raise refuse(f"{command} needs --why: the reason for this roadmap change, used as the memory commit message body")
    return why.strip()


def next_feature_id(roadmap: Roadmap, prefix: str) -> str:
    pattern = re.compile(rf"{re.escape(prefix)}-([0-9]+)")
    numbers = [int(match.group(1)) for feature in roadmap.features if (match := pattern.fullmatch(str(feature.get("id"))))]
    return f"{prefix}-{max(numbers, default=0) + 1:0{FEATURE_NUMBER_WIDTH}d}"


def dependency_cycles(features: list[dict]) -> list[list[str]]:
    """Each depends_on cycle, as the ids along it from its earliest feature in roadmap order, that id repeated at the end; each feature is visited once, so a cycle is found once."""
    order = [str(feature.get("id")) for feature in features]
    graph = {str(feature.get("id")): [str(linked_id) for linked_id in as_list(feature.get("depends_on"))] for feature in features}
    cycles: list[list[str]] = []
    finished: set[str] = set()

    def visit(path: list[str]) -> None:
        for linked_id in graph.get(path[-1], []):
            if linked_id in path:
                loop = path[path.index(linked_id):]
                start = min(range(len(loop)), key=lambda index: order.index(loop[index]))
                cycles.append([*loop[start:], *loop[:start], loop[start]])
            elif linked_id in graph and linked_id not in finished:
                visit([*path, linked_id])
        finished.add(path[-1])

    for feature_id in order:
        if feature_id not in finished:
            visit([feature_id])
    return cycles


def cycle_through(features: list[dict], feature_id: str, depends_on: list[str]) -> list[str] | None:
    """The depends_on path that leads back to feature_id from its new depends_on (feature_id first and last), or None. Other cycles in the roadmap do not matter."""
    graph = {str(feature.get("id")): [str(linked_id) for linked_id in as_list(feature.get("depends_on"))] for feature in features}
    stack = [[feature_id, start] for start in reversed(depends_on)]
    seen: set[str] = set()
    while stack:
        path = stack.pop()
        if path[-1] == feature_id:
            return path
        if path[-1] in seen:
            continue
        seen.add(path[-1])
        stack.extend([*path, linked_id] for linked_id in reversed(graph.get(path[-1], [])))
    return None


def refuse_repeated_ids(flag: str, ids: list[str]) -> None:
    repeated = next((item_id for index, item_id in enumerate(ids) if item_id in ids[:index]), None)
    if repeated is not None:
        raise refuse(f"{repeated} is given twice in {flag}; give it once")


def links_problem(roadmap: Roadmap, feature_id: str, depends_on: list[str], parallel_with: list[str]) -> str | None:
    """Shared by every write that sets a feature's links: each id exists in the module, a feature runs parallel with no one twice or with itself, and depends_on closes no cycle."""
    for linked_id in depends_on:
        if linked_id != feature_id and roadmap.feature(linked_id) is None:
            return f"{feature_id} depends on unknown feature {linked_id} in modules/{roadmap.module}/roadmap.json"
    for linked_id in parallel_with:
        if linked_id == feature_id:
            return f"{feature_id} runs parallel with itself"
        if roadmap.feature(linked_id) is None:
            return f"{feature_id} runs parallel with unknown feature {linked_id} in modules/{roadmap.module}/roadmap.json"
    cycle = cycle_through(roadmap.features, feature_id, depends_on)
    return f"{feature_id} would close a dependency cycle: {' → '.join(cycle)}" if cycle else None


def build_feature_addition(memory: Memory, module: str, requested_id: str, new: NewFeature, why: str | None) -> RecordWrite:
    """A new feature through the CLI: pending, unreviewed and without artifact_rev, under the lock, so `next` never takes an id twice."""
    reason = require_reason(why, "feature --add")
    for flag, value in (("--iteration", new.iteration), ("--title", new.title)):
        if not (value and value.strip()):
            raise refuse(f"feature --add needs {flag}")
    roadmap = memory.roadmap(module)
    prefix = str(roadmap.data.get("feature_prefix") or "")
    if not prefix:
        raise refuse(f"modules/{module}/roadmap.json has no feature_prefix; add it by hand first (STANDARD §6.10)")
    feature_id = next_feature_id(roadmap, prefix) if requested_id == NEXT_FEATURE else requested_id
    if not re.fullmatch(rf"{re.escape(prefix)}-[0-9]{{{FEATURE_NUMBER_WIDTH}}}", feature_id):
        raise refuse(f"{feature_id} is not a {module} feature id: use {prefix}-nnn, or {NEXT_FEATURE} to take the next one; a plan name goes in --legacy-ids (STANDARD §4)")
    if roadmap.feature(feature_id) is not None:
        raise refuse(f"{feature_id} already exists in modules/{module}/roadmap.json")
    iteration = roadmap.iteration(str(new.iteration))
    if iteration is None:
        iterations = ", ".join(str(item.get("id")) for item in roadmap.iterations)
        raise refuse(f"unknown iteration {new.iteration} in modules/{module}/roadmap.json; iterations: {iterations}")
    problem = links_problem(roadmap, feature_id, new.depends_on, new.parallel_with)
    if problem:
        raise refuse(problem)
    for decision_id in new.decision_refs:
        memory.require_decision(decision_id)
    for item in new.acceptance:
        item_id = acceptance_item_id(item)
        if item not in (iteration.get("acceptance") or []):
            raise refuse(
                f"{item_id} is not verbatim in iteration {new.iteration}'s acceptance; a feature repeats its iteration's items word for word: "
                f"add it there first with harness iteration {module} {new.iteration} --add-acceptance … (STANDARD §6.10)"
            )
    priority = new.priority if new.priority is not None else max((int(feature.get("priority") or 0) for feature in roadmap.features), default=0) + 1
    if priority < 1:
        raise refuse("priority must be a whole number from 1 (1 runs first)")
    title = new.title.strip()
    feature = dict(zip(FEATURE_FIELDS, (
        feature_id, new.iteration, title, NEW_FEATURE_STATUS, priority, new.depends_on, new.parallel_with, new.acceptance, new.decision_refs, False, None, new.legacy_ids,
    ), strict=True))
    set_optional(feature, "labels", new.labels)
    set_optional(feature, "severity", stored_severity(new.severity))
    set_optional(feature, BRIEF_FIELD, stored_brief(memory, module, feature_id, new.brief) if new.brief is not None else None)
    set_optional(feature, BOTTOM_LINE_FIELD, new.bottom_line)
    roadmap.data.setdefault("features", []).append(feature)
    commit = CommitDetails(
        owner=module, record_label=f"{feature_id} feature", summary=f"add: {title}", record_path=f"modules/{module}/roadmap.json#{feature_id}", modules=[module],
        author=default_author(), attribution="", reason=reason, extra_trailers=[f"Legacy-ids: {', '.join(new.legacy_ids)}"] if new.legacy_ids else [],
    )
    return RecordWrite(feature_id, [FileChange(roadmap.path, roadmap.text())], commit, feature_id)


@dataclass
class DecidedChange:
    """What a decision changes on an existing feature (None or empty: unchanged); with nothing else named, the decision only joins decision_refs."""

    depends_on: list[str] | None
    parallel_with: list[str] | None
    title: str | None
    decision_id: str | None
    iteration: str | None = None
    acceptance: list[str] = field(default_factory=list)
    status: str | None = None
    removed_acceptance: list[str] = field(default_factory=list)

    def names_a_change(self) -> bool:
        return any(value is not None for value in (self.depends_on, self.parallel_with, self.title, self.iteration, self.status)) or bool(self.acceptance or self.removed_acceptance)


def names_roadmap_id(decision: RecordFile, roadmap_id: str) -> bool:
    """A feature or acceptance id is a whole id in the decision's title or Decision section: no letter, digit or hyphen before it, no letter, digit or hyphen after it, exact case.

    The slash shorthand "PROJ-002/004" or "AC-<x>-1/2" also names the later numbers (same prefix, the numbers after the first full id).
    """
    text = f"{body_title(decision.body)}\n{decision.section('Decision')}"
    prefix, _, _ = roadmap_id.rpartition("-")
    shorthand = re.compile(rf"(?<![A-Za-z0-9-]){re.escape(prefix)}-([0-9]+)((?:/[0-9]+)*)(?![0-9A-Za-z-])")
    named_ids = {f"{prefix}-{number}" for match in shorthand.finditer(text) for number in [match.group(1), *match.group(2).split("/")[1:]]}
    return roadmap_id in named_ids


def is_click(decision: RecordFile) -> bool:
    """Whether the owner's click on one checklist item wrote this decision: no typed text reaches the source of a pane write, so nothing else ends this way."""
    return decision.fields.get("recorded_by") == PANE_RECORDER and str(decision.fields.get("source") or "").endswith(CLICK_SOURCE_END)


def owner_decision_problem(decision: RecordFile, module: str, named_ids: list[str]) -> str | None:
    """Only an active D-T by the owner for this module that names every id changes what counts toward done (STANDARD §6.10); None when this one does."""
    if not decision.record_id.startswith(f"{OWNER_PREFIX}-") or decision.fields.get("decided_by") != OWNER:
        return f"{decision.record_id} is not {OWNER_NAME}'s decision"
    if decision.fields.get("status") != "active":
        return f"{decision.record_id} is {decision.fields.get('status')}"
    if is_click(decision):
        return f"{decision.record_id} is {OWNER_NAME}'s click on one checklist item and settles that item only"
    return scope_problem(decision, module, named_ids)


def scope_problem(decision: RecordFile, module: str, named_ids: list[str]) -> str | None:
    if module not in as_list(decision.fields.get("modules")):
        return f"{decision.record_id} is not a decision of module {module}"
    unnamed = [roadmap_id for roadmap_id in named_ids if not names_roadmap_id(decision, roadmap_id)]
    return f"{decision.record_id} does not name {', '.join(unnamed)}" if unnamed else None


def owners_decisions(memory: Memory, module: str, feature: dict) -> list[RecordFile]:
    """The owner's active decisions of this module that the feature's decision_refs lead to: a superseded one stands for the owner's decision that replaced it."""
    found: dict[str, RecordFile] = {}
    waiting = list(as_list(feature.get("decision_refs")))
    while waiting:
        decision = memory.decision(waiting.pop())
        if decision is None or decision.fields.get("decided_by") != OWNER:
            continue
        if not owner_decision_problem(decision, module, []):
            found[decision.record_id] = decision
        elif decision.fields.get("status") == "superseded":
            waiting.extend(as_list(decision.fields.get("superseded_by")))
    return list(found.values())


def checklist_problem(memory: Memory, roadmap: Roadmap, feature: dict, decision: RecordFile, removed_ids: list[str], items: list[str]) -> str | None:
    """A checklist changes under the owner's decision, or Helm's that names each id and cites the owner's agreement, clear of security, money and irreversible data (STANDARD §6.10)."""
    held = {item_id: item for item in as_list(feature.get("acceptance")) for item_id in acceptance_ids([item])}
    reworded_ids = [item_id for item_id in acceptance_ids(items) if item_id in held]
    changed_ids = [*removed_ids, *reworded_ids]
    if is_persons_decision(decision.record_id):
        return owner_decision_problem(decision, roadmap.module, [feature["id"], *changed_ids]) if changed_ids or is_click(decision) else None
    agreeing = [record for record in owners_decisions(memory, roadmap.module, feature) if not owners_zone(record.fields)]
    if not {record.record_id for record in agreeing} & set(as_list(decision.fields.get("precedents"))):
        named = ", ".join(record.record_id for record in agreeing) or f"none: {feature['id']} has no active decision of {OWNER_NAME}'s in its decision_refs"
        return f"{decision.record_id} cites no decision by which {OWNER_NAME} agreed {feature['id']} in its precedents ({named})"
    shared_ids = [item_id for item_id in acceptance_ids((roadmap.iteration(str(feature.get("iteration"))) or {}).get("acceptance")) if item_id in reworded_ids]
    if shared_ids:
        return f"iteration {feature.get('iteration')} holds {', '.join(shared_ids)} too, so a new wording changes what its other features share"
    zone = owners_zone(decision.fields)
    word = FORBIDDEN_ZONE_WORDS.search(" ".join([*items, *(held[item_id] for item_id in changed_ids if item_id in held)]))
    if zone or word:
        return f"{feature['id']}'s checklist touches {zone or repr(word.group(0).lower())}, which stays {OWNER_NAME}'s"
    owners_zoned = [record for record in memory.decisions() if record.fields.get("decided_by") == OWNER and record.fields.get("status") == "active" and owners_zone(record.fields)]
    for record in owners_zoned:  # not only those in decision_refs: a click or an answer that settles an item joins no list
        kept_ids = [item_id for item_id in [*removed_ids, *acceptance_ids(items)] if not scope_problem(record, roadmap.module, [item_id])]
        if kept_ids:
            return f"{record.record_id}, {OWNER_NAME}'s decision on {owners_zone(record.fields)}, names {', '.join(kept_ids)}"
    return scope_problem(decision, roadmap.module, [feature["id"], *removed_ids, *acceptance_ids(items)])


def leads_decision_problem(decision: RecordFile) -> str | None:
    """A lead's decision changes only a feature's links; what the owner agreed changes with Helm's decision or a person's."""
    if is_persons_decision(decision.record_id) or decision.fields.get("decided_by") == HELM_MODULE:
        return None
    return f"{decision.record_id} is {decision.fields.get('decided_by')}'s decision, not Helm's or {OWNER_NAME}'s"


def checklist_rule(named_ids: list[str]) -> str:
    return f"{owner_rule(named_ids)}, or, on a feature {OWNER_NAME} has agreed, a live decision by Helm that holds the same ids and cites {OWNER_NAME}'s decision in --precedents"


def owner_rule(named_ids: list[str]) -> str:
    return f"name an active {OWNER_PREFIX} decided by {OWNER} whose title or Decision section holds {', '.join(named_ids)} (STANDARD §6.10)"


def staying_repeaters(roadmap: Roadmap, iteration_id: str, acceptance_id: str, leaving: dict | None = None) -> list[str]:
    """The features of an iteration, other than the one leaving it, whose acceptance holds this id under any wording."""
    return [
        str(feature.get("id")) for feature in roadmap.features
        if feature is not leaving and feature.get("iteration") == iteration_id and acceptance_id in acceptance_ids(feature.get("acceptance"))
    ]


@dataclass
class IterationMove:
    """A feature's move: the items it repeats of its old iteration go with it, and leave that list once no feature staying there repeats their id."""

    iteration_id: str
    released_ids: list[str] = field(default_factory=list)


def moved_iteration(roadmap: Roadmap, feature: dict, iteration_id: str, decision: RecordFile) -> IterationMove:
    """The feature moves to another existing iteration; one that repeats items of its old iteration moves only under the owner's decision naming them."""
    if roadmap.iteration(iteration_id) is None:
        iterations = ", ".join(str(item.get("id")) for item in roadmap.iterations)
        raise refuse(f"unknown iteration {iteration_id} in modules/{roadmap.module}/roadmap.json; iterations: {iterations}")
    old_iteration_id = feature.get("iteration")
    old_iteration = roadmap.iteration(str(old_iteration_id))
    repeated = [item for item in as_list(feature.get("acceptance")) if old_iteration and item in as_list(old_iteration.get("acceptance"))]
    if not repeated or iteration_id == old_iteration_id:
        return IterationMove(iteration_id)
    carried_ids = acceptance_ids(repeated)
    named_ids = [feature["id"], *carried_ids]
    problem = owner_decision_problem(decision, roadmap.module, named_ids)
    if problem:
        raise refuse(
            f"{feature['id']} repeats {', '.join(carried_ids)} of iteration {old_iteration_id}; those items count toward {old_iteration_id}, "
            f"so the CLI does not move the feature without them. {problem}: to move it with them, {owner_rule(named_ids)}"
        )
    return IterationMove(iteration_id, [item_id for item_id in carried_ids if not staying_repeaters(roadmap, str(old_iteration_id), item_id, leaving=feature)])


def release_items(iteration: dict, released_ids: list[str]) -> str:
    """Takes a moved feature's released ids out of its old iteration's list; returns the change as the commit names it."""
    iteration["acceptance"] = [item for item in as_list(iteration.get("acceptance")) if not set(acceptance_ids([item])) & set(released_ids)]
    return f"{iteration['id']} acceptance {', '.join(f'-{item_id}' for item_id in released_ids)}"


def refuse_closed_checklist(feature: dict) -> None:
    if feature.get("status") not in OPEN_FEATURE_STATUSES:
        raise refuse(f"{feature['id']} is {feature.get('status')}, so its checklist takes no change")


def new_items(memory: Memory, roadmap: Roadmap, feature: dict, texts: list[str]) -> list[str]:
    """Each text as an item with an id the CLI gives: one past the highest number the module's roadmap, evidence and decisions name, so no new item inherits another's evidence."""
    refuse_closed_checklist(feature)
    prefix = str(roadmap.data.get("feature_prefix") or "")
    if not prefix:
        raise refuse(f"modules/{roadmap.module}/roadmap.json has no feature_prefix; add it by hand first (STANDARD §6.10)")
    named = re.compile(rf"(?<![A-Za-z0-9-])AC-{re.escape(prefix)}-([0-9]+(?:/[0-9]+)*)")  # "AC-<x>-5/6" names both, as names_roadmap_id reads it
    criteria = [str(record.fields.get("criterion")) for record in memory.module_records(roadmap.module, "evidence")]
    history = "\n".join([roadmap.text(), *criteria, *(decision.body for decision in memory.decisions())])
    numbers = [int(number) for run in named.findall(history) for number in run.split("/")]
    items: list[str] = []
    for text in texts:
        if not ITEM_TEXT_PATTERN.fullmatch(text):
            raise refuse(f"an item's text is one line of 1 to 2000 characters, with no tab or control character and no space in front; this one has {len(text)}")
        holder = next((held for held in [*as_list(feature.get("acceptance")), *proposed_items(feature), *items] if held.partition(": ")[2] == text), None)
        if holder:
            raise refuse(f"{feature['id']} already holds this text as {holder.partition(':')[0]}")
        numbers.append(next_record_number(numbers))
        items.append(f"AC-{prefix}-{numbers[-1]}: {text}")
    return items


def settle_items(feature: dict, settled: list[str], approved: list[str]) -> None:
    """Items leave the waiting list; the approved ones join the feature's own acceptance, word for word."""
    set_optional(feature, PROPOSED_FIELD, [entry for entry in feature.get(PROPOSED_FIELD) or [] if entry["item"] not in settled])
    feature["acceptance"] = [*as_list(feature.get("acceptance")), *approved]


class WaitingItems(NamedTuple):
    """The items one question proposes, on the feature that holds them."""

    roadmap: Roadmap
    feature: dict
    items: list[str]


def waiting_items(memory: Memory, question: RecordFile) -> WaitingItems | None:
    module = str(question.fields.get("from"))
    if not (memory.module_dir(module) / ROADMAP_FILE_NAME).exists():
        return None
    roadmap = memory.roadmap(module)
    return next((WaitingItems(roadmap, feature, items) for feature in roadmap.features if (items := proposed_items(feature, question.record_id))), None)


def answered_items(memory: Memory, question: RecordFile, decision: RecordFile, choice: str | None) -> list[FileChange]:
    """What an answer does to the items its question proposes: those --approve-items names join the checklist, the rest leave the list."""
    waiting = waiting_items(memory, question)
    if waiting is None:
        if choice is not None:
            raise refuse(f"{question.record_id} proposes no checklist items; drop --approve-items")
        return []
    roadmap, feature, items = waiting
    offered, chosen = acceptance_ids(items), comma_list(choice)
    if not chosen:
        raise refuse(f"{question.record_id} proposes {', '.join(offered)} for {feature['id']}'s checklist; say which the answer approves: --approve-items=<ids>, all or none (the rest leave the list)")
    approved_ids = {"all": offered, "none": []}.get(",".join(chosen), chosen)
    unknown = [item_id for item_id in approved_ids if item_id not in offered]
    if unknown:
        raise refuse(f"--approve-items names {', '.join(unknown)}, which {question.record_id} does not propose; it proposes {', '.join(offered)}")
    approved = [item for item in items if set(acceptance_ids([item])) & set(approved_ids)]
    problem = leads_decision_problem(decision)  # asked for `none` too: an item that waits for the owner is not a lead's to drop
    if problem:
        raise refuse(f"{problem}: a lead's own decision neither approves nor drops proposed items; to withdraw a proposal, ask Helm")
    if approved:
        refuse_closed_checklist(feature)
        named_ids = [feature["id"], *approved_ids]
        problem = scope_problem(decision, roadmap.module, named_ids) or checklist_problem(memory, roadmap, feature, decision, [], approved)
        if problem:
            raise refuse(f"{problem}: to approve {', '.join(approved_ids)}, {checklist_rule(named_ids)}")
    settle_items(feature, items, approved)
    return [FileChange(roadmap.path, roadmap.text())]


def feature_only_acceptance(memory: Memory, roadmap: Roadmap, feature: dict, items: list[str]) -> list[str]:
    """Items of this feature alone, not in its iteration's list; an id is unique in the module and has no evidence at the feature's artifact_rev yet."""
    used = roadmap.checklist_ids()
    item_ids = [acceptance_item_id(item) for item in items]
    refuse_repeated_ids("--acceptance", item_ids)
    evidenced = {str(record.fields.get("criterion")) for record in memory.module_records(roadmap.module, "evidence") if record.fields.get("artifact_rev") == feature.get("artifact_rev")}
    for item_id in item_ids:
        if item_id in used:
            raise refuse(f"{item_id} is already used in modules/{roadmap.module}/roadmap.json; an acceptance id is unique in the module (STANDARD §4)")
        if item_id in evidenced:
            raise refuse(f"{item_id} already has evidence at {feature['id']}'s artifact_rev {feature.get('artifact_rev')}; adding it would count that evidence: pick a new id")
    return [*as_list(feature.get("acceptance")), *items]


@dataclass
class AcceptanceEdit:
    """A feature's own acceptance after a decided change, and the change as the commit names it."""

    acceptance: list[str]
    summary_parts: list[str]


def with_replacements(items: list[str], replacements: dict[str, str]) -> list[str]:
    return [next((replacements[item_id] for item_id in acceptance_ids([item]) if item_id in replacements), item) for item in items]


def refuse_unsafe_replacements(memory: Memory, roadmap: Roadmap, feature: dict, replacements: dict[str, str]) -> None:
    """A held item's text changes under the same id only with no evidence at any rev and no other holder but the feature's iteration; who may change it is checklist_problem's."""
    evidenced = {str(record.fields.get("criterion")) for record in memory.module_records(roadmap.module, "evidence")}
    own_iteration = roadmap.iteration(str(feature.get("iteration")))
    held_items = as_list(feature.get("acceptance"))
    for item_id, new_text in replacements.items():
        if item_id in evidenced:
            raise refuse(f"{item_id} already has evidence in modules/{roadmap.module}/evidence/; a replaced text must not inherit it: pick a new id (STANDARD §6.10)")
        if new_text in held_items:
            raise refuse(f"{item_id} already reads that text in {feature['id']}: nothing to replace (STANDARD §6.10)")
        other_holders = [str(item.get("id")) for item in [*roadmap.iterations, *roadmap.features] if item is not feature and item is not own_iteration and item_id in acceptance_ids(item.get("acceptance"))]
        if other_holders:
            raise refuse(f"{', '.join(other_holders)} also repeat {item_id}; one decision replaces the text of one feature's item and its iteration's copy (STANDARD §6.10)")


def replace_held_items(memory: Memory, roadmap: Roadmap, feature: dict, replacements: dict[str, str]) -> AcceptanceEdit:
    """Replaces the held items' text in the feature and, where it holds them, in the feature's iteration."""
    refuse_unsafe_replacements(memory, roadmap, feature, replacements)
    replaced_ids = list(replacements)
    own_iteration = roadmap.iteration(str(feature.get("iteration")))
    summary_parts = [f"acceptance {', '.join(f'~{item_id}' for item_id in replaced_ids)}"]
    iteration_replaced_ids = [item_id for item_id in replaced_ids if own_iteration and item_id in acceptance_ids(own_iteration.get("acceptance"))]
    if iteration_replaced_ids:
        own_iteration["acceptance"] = with_replacements(as_list(own_iteration.get("acceptance")), replacements)
        summary_parts.append(f"{own_iteration['id']} acceptance {', '.join(f'~{item_id}' for item_id in iteration_replaced_ids)}")
    return AcceptanceEdit(with_replacements(as_list(feature.get("acceptance")), replacements), summary_parts)


def decided_acceptance(memory: Memory, roadmap: Roadmap, feature: dict, items: list[str]) -> AcceptanceEdit:
    """--acceptance on an existing feature: an id it holds has its text replaced; any other id is added as an item of this feature alone."""
    refuse_repeated_ids("--acceptance", [acceptance_item_id(item) for item in items])
    held_ids = acceptance_ids(feature.get("acceptance"))
    replacements = {acceptance_item_id(item): item for item in items if acceptance_item_id(item) in held_ids}
    added = [item for item in items if acceptance_item_id(item) not in held_ids]
    edit = replace_held_items(memory, roadmap, feature, replacements) if replacements else AcceptanceEdit(as_list(feature.get("acceptance")), [])
    if added:
        feature_with_edit = {**feature, "acceptance": edit.acceptance}
        edit = AcceptanceEdit(feature_only_acceptance(memory, roadmap, feature_with_edit, added), [f"acceptance {', '.join(f'+{item_id}' for item_id in acceptance_ids(added))}", *edit.summary_parts])
    return edit


def build_decided_change(memory: Memory, module: str, feature_id: str, requested: DecidedChange, why: str | None) -> RecordWrite:
    """An existing feature changes only with a live decision that names it: any for its links, Helm's or a person's for its title and iteration, one that passes checklist_problem for its checklist, the owner's for its status (STANDARD §6.10)."""
    reason = require_reason(why, "a decided change to a feature")
    owner_named_ids = [feature_id, *requested.removed_acceptance]
    if requested.removed_acceptance and not requested.decision_id:
        raise refuse(f"removing {', '.join(requested.removed_acceptance)} from {feature_id}'s acceptance needs a decision: add --decision <D-id> and {checklist_rule(owner_named_ids)}")
    if not requested.decision_id:
        raise refuse("an existing feature's depends_on, parallel_with, title, iteration or own acceptance changes only with a decision that names the change: pass --decision <D-id> (STANDARD §6.10)")
    if requested.title is not None and not requested.title.strip():
        raise refuse("an empty title: a feature keeps a title")
    decision = memory.require_decision(requested.decision_id)
    if decision.fields.get("status") not in LIVE_DECISION_STATUSES:
        raise refuse(f"{decision.record_id} is {decision.fields.get('status')}; name a live decision (STANDARD §6.10)")
    roadmap = memory.roadmap(module)
    feature = roadmap.feature(feature_id)
    if feature is None:
        raise refuse(f"unknown feature {feature_id} in modules/{module}/roadmap.json")
    if not names_roadmap_id(decision, feature_id):
        raise refuse(
            f"{decision.record_id} does not name {feature_id}: a change to {feature_id} needs a live decision whose title or Decision section contains the id {feature_id} "
            "as a whole id, in upper case (STANDARD §6.10)"
        )
    if requested.status is not None:
        problem = owner_decision_problem(decision, module, owner_named_ids)
        if problem:
            raise refuse(f"{problem}: to change {feature_id}'s status under --decision, {owner_rule(owner_named_ids)}")
    if requested.title is not None or requested.iteration is not None or requested.acceptance or requested.removed_acceptance:
        problem = leads_decision_problem(decision)
        if problem:
            raise refuse(f"{problem}: a lead's decision changes only the links of {feature_id}; ask Helm for its title, iteration or checklist (STANDARD §6.10)")
    if requested.acceptance or requested.removed_acceptance:
        problem = checklist_problem(memory, roadmap, feature, decision, requested.removed_acceptance, requested.acceptance)
        if problem:
            raise refuse(f"{problem}: to change {feature_id}'s checklist, {checklist_rule([*owner_named_ids, *acceptance_ids(requested.acceptance)])}")
    move = moved_iteration(roadmap, feature, requested.iteration, decision) if requested.iteration is not None else None
    new_values = {
        "depends_on": requested.depends_on,
        "parallel_with": requested.parallel_with,
        "title": requested.title.strip() if requested.title is not None else None,
        "iteration": move.iteration_id if move else None,
        "status": requested.status,
    }
    scalar_fields = ("title", "iteration", "status")
    changed = {name: value for name, value in new_values.items() if value is not None and value != (feature.get(name) if name in scalar_fields else as_list(feature.get(name)))}
    summary_parts = [f"{name} {yaml_value(feature.get(name) if name in scalar_fields else as_list(feature.get(name)))} → {yaml_value(value)}" for name, value in changed.items()]
    if requested.acceptance:
        acceptance_edit = decided_acceptance(memory, roadmap, feature, requested.acceptance)
        changed["acceptance"] = acceptance_edit.acceptance
        summary_parts.extend(acceptance_edit.summary_parts)
    if requested.removed_acceptance:
        held = changed.get("acceptance", as_list(feature.get("acceptance")))
        unheld = [item_id for item_id in requested.removed_acceptance if item_id not in acceptance_ids(held)]
        if unheld:
            raise refuse(f"{feature_id} does not hold {', '.join(unheld)}; an item of its iteration leaves with harness iteration {module} <iteration> --remove-acceptance (STANDARD §6.10)")
        changed["acceptance"] = [item for item in held if not set(acceptance_ids([item])) & set(requested.removed_acceptance)]
        summary_parts.append(f"acceptance {', '.join(f'-{item_id}' for item_id in requested.removed_acceptance)}")
    if requested.names_a_change() and not changed:
        raise refuse(f"nothing to change in {feature_id}")
    ref_is_new = decision.record_id not in as_list(feature.get("decision_refs"))
    if not changed and not ref_is_new:
        raise refuse(f"{decision.record_id} is already in {feature_id}'s decision_refs")
    problem = links_problem(roadmap, feature_id, changed.get("depends_on", as_list(feature.get("depends_on"))), changed.get("parallel_with", []))
    if problem:
        raise refuse(problem)
    if changed.get("status") == "done":
        refuse_unless_done(memory, module, {**feature, **changed})
    released_trailers: list[str] = []
    if move and move.released_ids:
        released_text = release_items(roadmap.iteration(str(feature.get("iteration"))), move.released_ids)
        summary_parts.append(released_text)
        released_trailers.append(f"Acceptance-removed: {released_text}")
    if ref_is_new:
        summary_parts.append(f"decision_refs +{decision.record_id}")
        changed["decision_refs"] = [*as_list(feature.get("decision_refs")), decision.record_id]
    summary = ", ".join(summary_parts)
    status_before = str(feature.get("status"))
    status_trailer = status_trailers(status_before, changed.get("status"))
    feature.update(changed)
    commit = CommitDetails(
        owner=module, record_label=f"{feature_id} feature", summary=summary, record_path=f"modules/{module}/roadmap.json#{feature_id}", modules=[module],
        author=default_author(), attribution="", reason=reason, extra_trailers=[f"Decision: {decision.record_id}", *status_trailer, *released_trailers],
    )
    changes = [FileChange(roadmap.path, roadmap.text()), *(line.change for line in status_history(memory, feature_id, status_before, changed.get("status")))]
    return RecordWrite(feature_id, changes, commit, f"{feature_id}: {summary}")


@dataclass
class AcceptanceChange:
    added: list[str]
    removed: list[str]
    artifact_rev: str | None
    decision_id: str | None = None


def build_acceptance_change(memory: Memory, module: str, iteration_id: str, requested: AcceptanceChange, why: str | None) -> RecordWrite:
    """An iteration's acceptance list changes only for ids nothing counts yet: no evidence, no feature repeating it (STANDARD §6.10)."""
    reason = require_reason(why, "iteration")
    if not (requested.added or requested.removed):
        raise refuse("nothing to change: name --add-acceptance or --remove-acceptance")
    roadmap = memory.roadmap(module)
    iteration = roadmap.iteration(iteration_id)
    if iteration is None:
        raise refuse(f"unknown iteration {iteration_id} in modules/{module}/roadmap.json")
    refuse_repeated_ids("--remove-acceptance", requested.removed)
    if requested.decision_id and not requested.removed:
        raise refuse("--decision goes with --remove-acceptance: it names the items it removes; add acceptance without --decision (STANDARD §6.10)")
    decision = memory.require_decision(requested.decision_id) if requested.decision_id else None
    if decision:
        problem = owner_decision_problem(decision, module, requested.removed)
        if problem:
            raise refuse(f"{problem}: to remove acceptance items with --decision, {owner_rule(requested.removed)}")
    evidence = memory.module_records(module, "evidence")
    evidenced = {str(record.fields.get("criterion")) for record in evidence}
    held = acceptance_ids(iteration.get("acceptance"))
    for removed_id in requested.removed:
        if removed_id not in held:
            raise refuse(f"iteration {iteration_id} does not hold {removed_id}")
        if removed_id in evidenced and not decision:
            raise refuse(f"{removed_id} already has evidence in modules/{module}/evidence/; removing it would change what counts toward done (STANDARD §6.10)")
        repeating = [str(feature.get("id")) for feature in roadmap.features if removed_id in acceptance_ids(feature.get("acceptance"))]
        if repeating and not decision:
            raise refuse(f"{', '.join(repeating)} repeat {removed_id}; a feature's acceptance changes only with a decision that names the change (STANDARD §6.10)")
        staying_feature_ids = staying_repeaters(roadmap, iteration_id, removed_id)
        if staying_feature_ids:
            raise refuse(
                f"{', '.join(staying_feature_ids)} of iteration {iteration_id} repeat {removed_id}; under {decision.record_id} it leaves with the move of the last of them: "
                f"harness feature {module} {staying_feature_ids[0]} --iteration <iteration> --decision {decision.record_id} --why … (STANDARD §6.10)"
            )
    if requested.artifact_rev and iteration.get("artifact_rev"):
        raise refuse(f"iteration {iteration_id} already has artifact_rev {iteration['artifact_rev']}; evidence moves it (STANDARD §6.10)")
    artifact_rev = iteration.get("artifact_rev") or requested.artifact_rev
    counting = {str(record.fields.get("criterion")) for record in evidence if artifact_rev and record.fields.get("artifact_rev") == artifact_rev}
    used = roadmap.checklist_ids()
    added_ids: list[str] = []
    for item in requested.added:
        item_id = acceptance_item_id(item)
        if item_id in added_ids:
            raise refuse(f"{item_id} is given twice")
        if item_id in used:
            raise refuse(f"{item_id} is already used in modules/{module}/roadmap.json; an acceptance id is unique in the module (STANDARD §4)")
        if item_id in counting:
            raise refuse(f"{item_id} already has evidence at artifact_rev {artifact_rev} in modules/{module}/evidence/; adding it would count that evidence toward iteration {iteration_id}: pick a new id (evidence at another rev never counts)")
        added_ids.append(item_id)
    removed = set(requested.removed)
    acceptance = [item for item in iteration.get("acceptance") or [] if not set(acceptance_ids([item])) & removed] + requested.added
    if acceptance and not artifact_rev:
        raise refuse(f"iteration {iteration_id} has no artifact_rev, which STANDARD §6.10 requires once it has acceptance: pass --artifact-rev <sha of the repo it changes>")
    updated = {**iteration, "acceptance": acceptance, **({"artifact_rev": artifact_rev} if artifact_rev else {})}
    iteration.clear()
    iteration.update({key: updated[key] for key in ITERATION_FIELDS if key in updated} | {key: value for key, value in updated.items() if key not in ITERATION_FIELDS})
    summary = "; ".join([*(f"+{item_id}" for item_id in added_ids), *(f"-{removed_id}" for removed_id in requested.removed)])
    commit = CommitDetails(
        owner=module, record_label=f"{iteration_id} iteration", summary=f"acceptance {summary}", record_path=f"modules/{module}/roadmap.json#{iteration_id}", modules=[module],
        author=default_author(), attribution="", reason=reason, extra_trailers=[f"Decision: {decision.record_id}"] if decision else [],
    )
    return RecordWrite(iteration_id, [FileChange(roadmap.path, roadmap.text())], commit, iteration_id)


# ---------------------------------------------------------------- knowledge (STANDARD §6.9)


def claim_anchors(memory: Memory, module: str) -> dict[str, list[Path]]:
    anchors: dict[str, list[Path]] = {}
    for path in memory.domain_files(module):
        for claim_id in CLAIM_ANCHOR_PATTERN.findall(path.read_text()):
            anchors.setdefault(claim_id, []).append(path)
    return anchors


def listed_claim_numbers(text: str) -> set[int]:
    numbers: set[int] = set()
    for match in CLAIM_SPAN_PATTERN.finditer(text):
        first = int(match.group(1))
        numbers.update(range(first, int(match.group(3) or first) + 1))
    return numbers


def row_claim_numbers(holds: str) -> set[int]:
    """The claims a row's Holds cell lists in its claim lists; ids named in notes do not count."""
    return {number for claim_list in CLAIM_LIST_PATTERN.finditer(holds) for number in listed_claim_numbers(claim_list.group(1))}


def index_scope_end(index_text: str) -> int:
    """Where the scope paragraph, which holds the claim range line, ends: at the first section heading."""
    first_section = FIRST_SECTION_PATTERN.search(index_text)
    return first_section.start() if first_section else len(index_text)


def render_claim_list(numbers: set[int], separator: str) -> str:
    """Runs of three or more consecutive claims become a range, as the domain INDEX files write them."""
    runs: list[list[int]] = []
    for number in sorted(numbers):
        if runs and number == runs[-1][-1] + 1:
            runs[-1].append(number)
        else:
            runs.append([number])
    spans = []
    for run in runs:
        if len(run) >= SHORTEST_LISTED_CLAIM_RANGE:
            spans.append(f"K-{run[0]:0{CLAIM_NUMBER_WIDTH}d}{separator}K-{run[-1]:0{CLAIM_NUMBER_WIDTH}d}")
        else:
            spans.extend(f"K-{number:0{CLAIM_NUMBER_WIDTH}d}" for number in run)
    return ", ".join(spans)


@dataclass
class IndexRow:
    """A topic file's row in a domain INDEX table, split on its pipes."""

    line_number: int
    cells: list[str]


def find_index_row(lines: list[str], topic: str) -> IndexRow | None:
    for line_number, line in enumerate(lines):
        cells = UNESCAPED_PIPE_PATTERN.split(line)
        if line.startswith("|") and len(cells) > DOMAIN_INDEX_HOLDS_CELL + 1 and f"]({topic})" in cells[1]:
            return IndexRow(line_number, cells)
    return None


def index_with_claim(index_text: str, topic: str, claim_id: str) -> str | None:
    """The domain INDEX with claim_id in the topic's row and in the claim range line; None when the topic has no row."""
    lines = index_text.splitlines()
    row = find_index_row(lines, topic)
    if row is None:
        return None
    holds = row.cells[DOMAIN_INDEX_HOLDS_CELL]
    claim_lists = list(CLAIM_LIST_PATTERN.finditer(holds))
    if claim_lists:
        claim_list = claim_lists[-1]
        separator = next((match.group(2) for match in CLAIM_SPAN_PATTERN.finditer(claim_list.group(1)) if match.group(2)), DEFAULT_CLAIM_RANGE_SEPARATOR)
        rendered = render_claim_list(listed_claim_numbers(claim_list.group(1)) | {record_number(claim_id)}, separator)
        holds = f"{holds[: claim_list.start(1)]}{rendered}{holds[claim_list.end(1) :]}"
    else:
        holds = f"{holds.rstrip()} ({claim_id}) "
    row.cells[DOMAIN_INDEX_HOLDS_CELL] = holds
    lines[row.line_number] = "|".join(row.cells)

    def extend_range(match: re.Match[str]) -> str:
        last = max(int(match.group(2)), record_number(claim_id))
        return f"({match.group(1)} to K-{last:0{CLAIM_NUMBER_WIDTH}d})"

    updated_text = "\n".join(lines) + "\n"
    scope_end = index_scope_end(updated_text)
    return CLAIM_RANGE_LINE_PATTERN.sub(extend_range, updated_text[:scope_end]) + updated_text[scope_end:]


def insert_before_sources(lines: list[str], new_line: str) -> list[str]:
    """A topic file ends with its Sources line; a new claim goes above it."""
    sources_index = next((index for index in range(len(lines) - 1, -1, -1) if lines[index].startswith("Sources:")), None)
    if sources_index is None:
        return [*lines, new_line]
    if sources_index > 0 and not lines[sources_index - 1].strip():
        return [*lines[: sources_index - 1], new_line, *lines[sources_index - 1 :]]
    return [*lines[:sources_index], new_line, "", *lines[sources_index:]]


def uncommitted_states(memory: Memory, paths: list[Path]) -> dict[Path, str]:
    """The two-letter git status of each path that holds uncommitted changes, tracked or untracked; empty when git cannot tell."""
    try:
        repo_root = memory_repo_root(memory.root)
        by_relative = {str(path.resolve().relative_to(repo_root)): path for path in paths}
        entries = run_git(repo_root, "status", "--porcelain", "-z", "--untracked-files=all", "--", *by_relative).split("\0")
    except (GitFailure, GitNotFound, ValueError):
        return {}
    return {by_relative[entry[PORCELAIN_STATUS_WIDTH:]]: entry[:PORCELAIN_STATUS_WIDTH - 1] for entry in entries if entry[PORCELAIN_STATUS_WIDTH:] in by_relative}


def adds_only_the_topic_row(memory: Memory, index_path: Path, topic: str) -> bool:
    """The INDEX diff against HEAD adds one line, the topic's row, and removes nothing."""
    try:
        repo_root = memory_repo_root(memory.root)
        diff = run_git(repo_root, "diff", "HEAD", "--unified=0", "--", str(index_path.resolve().relative_to(repo_root)))
    except (GitFailure, GitNotFound, ValueError):
        return False
    changed = [line for line in diff.splitlines() if line[:1] in "+-" and not line.startswith(("+++", "---"))]
    return len(changed) == 1 and changed[0].startswith("+") and find_index_row([changed[0][1:]], topic) is not None


def new_topic_steps(memory: Memory, topic_path: Path, index_path: Path, states: dict[Path, str]) -> set[Path]:
    """The steps the missing-topic refusal prescribes are this claim's own: an untracked new topic file, and an INDEX diff that only adds its row."""
    accepted = {topic_path} if states.get(topic_path) == UNTRACKED_STATUS else set()
    if index_path in states and states[index_path] != UNTRACKED_STATUS and adds_only_the_topic_row(memory, index_path, topic_path.name):
        accepted.add(index_path)
    return accepted


def refuse_uncommitted_prose(memory: Memory, paths: list[Path], states: dict[Path, str], record_label: str, accepted: set[Path]) -> None:
    """A commit stages whole files, so a file that already holds uncommitted prose (perhaps another session's) is refused, never swept into this record."""
    for path in paths:
        if path in states and path not in accepted:
            raise refuse(
                f"{memory.relative(path)} has uncommitted changes, perhaps another session's prose; {record_label} would commit them as its own. "
                "Let the session that wrote them commit them (its Stop hook), or commit them with their own why, then run learn again"
            )


def build_claim(memory: Memory, module: str, args: argparse.Namespace) -> RecordWrite:
    if not args.topic:
        raise refuse(f"claims live in topic files since STANDARD v{MIGRATION_STANDARD_VERSION}. Use: harness learn {module} --topic <file> --claim … --source …")
    domain = memory.module_dir(module) / "domain"
    if Path(args.topic).name != args.topic or args.topic == "INDEX.md":
        raise refuse(f"--topic must name a topic file inside modules/{module}/domain/, not {args.topic!r}")
    topic_path = domain / args.topic
    if not topic_path.is_file():
        raise refuse(
            f"no topic file modules/{module}/domain/{args.topic}; create it directly, add its row to domain/INDEX.md "
            f"({DOMAIN_INDEX_ROW_FORM.format(topic=args.topic)}), then run learn again: the new file and its row are committed with the claim (STANDARD §6.9)"
        )
    anchors = claim_anchors(memory, module)
    claim_id = f"K-{next_record_number([record_number(anchor) for anchor in anchors]):0{CLAIM_NUMBER_WIDTH}d}"
    index_path = domain / "INDEX.md"
    index_text = index_with_claim(index_path.read_text(), args.topic, claim_id) if index_path.is_file() else None
    if index_text is None:
        raise refuse(f"modules/{module}/domain/INDEX.md has no row for {args.topic}; add it ({DOMAIN_INDEX_ROW_FORM.format(topic=args.topic)}), then run learn again (STANDARD §6.9)")
    texts = {path: path.read_text() for path in memory.domain_files(module)}
    if args.supersedes:
        if args.supersedes not in anchors:
            raise refuse(f"unknown claim {args.supersedes} in modules/{module}/domain/")
        old_path = anchors[args.supersedes][0]
        anchor_text = f'<a id="{args.supersedes}"></a>'
        old_lines = texts[old_path].splitlines()
        old_index = next(index for index, line in enumerate(old_lines) if anchor_text in line)
        if "~~" in old_lines[old_index]:
            raise refuse(f"{args.supersedes} is already replaced")
        bullet, claim_text = ("- ", old_lines[old_index][2:]) if old_lines[old_index].startswith("- ") else ("", old_lines[old_index])
        link = f"#{claim_id}" if old_path == topic_path else f"{args.topic}#{claim_id}"
        old_lines[old_index] = f"{bullet}~~{claim_text}~~ Replaced by [{claim_id}]({link})."
        texts[old_path] = "\n".join(old_lines) + "\n"
    observed = f"; observed at `{args.observed_rev}`" if args.observed_rev else ""
    claim_line = f'- <a id="{claim_id}"></a>**{claim_id}** {one_line(args.claim)} (source: {args.source}{observed}; {utc_now()[:10]})'
    texts[topic_path] = "\n".join(insert_before_sources(texts[topic_path].splitlines(), claim_line)) + "\n"
    changed_paths = [topic_path] + ([anchors[args.supersedes][0]] if args.supersedes and anchors[args.supersedes][0] != topic_path else [])
    checked_paths = [*changed_paths, index_path]
    states = uncommitted_states(memory, checked_paths)
    refuse_uncommitted_prose(memory, checked_paths, states, claim_id, new_topic_steps(memory, topic_path, index_path, states))
    commit = CommitDetails(
        owner=module, record_label=f"{claim_id} knowledge", summary=args.claim, record_path=f"modules/{module}/domain/{args.topic}#{claim_id}", modules=[module],
        author=default_author(), attribution="", reason=reason_text(args.why), source=args.source,
    )
    return RecordWrite(claim_id, [FileChange(path, texts[path]) for path in changed_paths] + [FileChange(index_path, index_text)], commit, claim_id)


# ---------------------------------------------------------------- views

# The outbox notes that carry an answer a lead files in qa.md.
ANSWER_NOTE_SUFFIXES = (".answered.md", ".corrected.md")


def with_why(text: str, fields: dict) -> str:
    return f"{text} (why: {one_line(fields['why'])})" if fields.get("why") else text


def action_line(action: RecordFile) -> str:
    fields = action.fields
    outcome_note = f" (outcome of {fields['outcome_of']})" if fields.get("outcome_of") else ""
    return f"- {action.record_id} {fields.get('kind')} → {fields.get('target')}: **{fields.get('status')}**{outcome_note}"


def open_actions(memory: Memory, module: str, status: str) -> list[RecordFile]:
    """The module's actions in `status` with no outcome recorded yet."""
    actions = memory.module_records(module, "actions")
    closed_ids = outcomes_of(actions).keys()
    return [action for action in actions if action.record_id not in closed_ids and action.fields.get("status") == status]


def unfiled_answers(memory: Memory, module: str) -> list[Path]:
    """Answered and corrected outbox notes whose record has no block in the module's qa.md yet."""
    outbox = memory.outbox_dir(module)
    if not outbox.is_dir():
        return []
    filed = {record_id for record_id, _ in qa_blocks(memory, module)}
    return sorted(
        path for suffix in ANSWER_NOTE_SUFFIXES for path in outbox.glob(f"*{suffix}") if path.name.removesuffix(suffix) not in filed
    )


def live_decisions(memory: Memory, module: str) -> list[RecordFile]:
    return [decision for decision in memory.decisions() if module in (decision.fields.get("modules") or []) and decision.fields.get("status") in LIVE_DECISION_STATUSES]


def open_questions(memory: Memory, module: str) -> list[RecordFile]:
    questions = [question for question in memory.questions() if question.fields.get("from") == module and question.fields.get("status") in OPEN_QUESTION_STATUSES]
    return sorted(questions, key=lambda question: (str(question.fields.get("priority")), record_number(question.record_id)))


def awaiting_veto(memory: Memory, module: str) -> list[tuple[RecordFile, RecordFile]]:
    """Inferred answers whose decision is still pending-review: every team's in helm's view, else the module's own."""
    awaiting = []
    for note in inferred_notes(memory, None if module == HELM_MODULE else [module]):
        decision = memory.decision(str(note.fields.get("decision")))
        if decision and decision.fields.get("status") == "pending-review":
            awaiting.append((note, decision))
    return awaiting


def precedent_ok_note(memory: Memory, note: RecordFile) -> str:
    """The lead's precedent-ok tag lifted the word match for this answer, so the owner sees the tag and its reason beside it."""
    question = memory.question(str(note.fields.get("question")))
    if question is None or PRECEDENT_OK_TAG not in normalised_tags(question.fields):
        return ""
    return f"{PRECEDENT_OK_TAG}: {question.fields.get(PRECEDENT_OK_WHY_FIELD) or 'no reason recorded'}"


def veto_list_lines(memory: Memory, module: str) -> list[str]:
    awaiting = awaiting_veto(memory, module)
    rows = [
        table_row(
            note.fields.get("question"), question_team(note.fields.get("question")), decision.record_id,
            ", ".join(inferred_precedent_ids(str(note.fields.get("answered_by"))) or []), table_cell(note.body), table_cell(precedent_ok_note(memory, note)),
        )
        for note, decision in awaiting
    ]
    table = ["| Question | Team | Decision | Precedents | Answer | Lead tag |", "|---|---|---|---|---|---|", *rows] if rows else ["None."]
    return [f"## Inferred answers awaiting veto ({len(rows)})", "", f"{OWNER_NAME} vetoes one with their own decide --supersedes of its decision, which reopens the question.", "", *table, ""]


def lead_answer_lines(memory: Memory, module: str) -> list[str]:
    """Helm-phase questions that hold a lead answer and wait for the owner (STANDARD §10)."""
    waiting = [
        question for question in memory.questions()
        if question.fields.get(LEAD_ANSWER_FIELD) and not question.fields.get(HELD_UNTIL_FIELD)
        and question.fields.get("status") in OPEN_QUESTION_STATUSES and (module == HELM_MODULE or question.fields.get("from") == module)
    ]
    rows = [table_row(question.record_id, question.fields.get(LEAD_ANSWER_FIELD), table_cell(question.section("Question"))) for question in waiting]
    table = ["| Question | Lead answer | Question text |", "|---|---|---|", *rows] if rows else ["None."]
    explanation = f"A default, or a lead answer without STANDARD §8, never settles a question that blocks a Helm phase; {OWNER_NAME} answers it."
    return [f"## Lead answers awaiting {OWNER_NAME} (§10) ({len(rows)})", "", explanation, "", *table, ""]


def module_held_defaults(memory: Memory, module: str) -> list[RecordFile]:
    """The held defaults a module's view lists: helm's lists every team's."""
    return [question for question in held_defaults(memory) if module == HELM_MODULE or question.fields.get("from") == module]


def held_default_lines(memory: Memory, module: str) -> list[str]:
    """Fenced P2/P3 defaults the team must not act on until the owner's digest ok; helm's view shows every team's."""
    held = module_held_defaults(memory, module)
    rows = []
    for question in held:
        decision_id = str(question.fields.get(LEAD_ANSWER_FIELD))
        decision = memory.decision(decision_id)
        rows.append(table_row(
            question.record_id, question.fields.get("from"), question.fields.get("priority"), decision_id,
            decision.fields.get("status") if decision else "unknown", table_cell(question.section("Question")),
        ))
    table = ["| Question | Team | Priority | Decision | Decision status | Question text |", "|---|---|---|---|---|---|", *rows] if rows else ["None."]
    explanation = (
        f"The team does not act on these. {OWNER_NAME}'s digest `ok` releases each one as <Q>.answered.md; a `no` or `clarify` "
        "answers the question at once with the owner's new D-T."
    )
    return [f"## Held defaults awaiting {OWNER_NAME}'s ok ({len(rows)})", "", explanation, "", *table, ""]


def lead_settled_helm_phase_answers(memory: Memory) -> list[tuple[RecordFile, RecordFile]]:
    """A lead's answer that settled a Helm-phase question, while its decision is still pending-review, so the owner can veto it."""
    outbox = memory.outbox_dir(HELM_MODULE)
    settled = []
    for path in sorted(outbox.glob("*.answered.md")) if outbox.is_dir() else []:
        with suppress(ValueError, json.JSONDecodeError):
            note = read_record(path)
            answered_by = str(note.fields.get("answered_by") or "")
            if answered_by.startswith(OWNER_AUTHOR_PREFIX) or is_inferred_answer(answered_by) or is_default_author(answered_by):
                continue
            decision = memory.decision(str(note.fields.get("decision")))
            question = None
            with suppress(SystemExit):  # only a question file `Memory.question` refuses: a broken roadmap still stops the command
                question = memory.question(str(note.fields.get("question")))
            if decision and question and question.fields.get("status") == "answered" and decision.fields.get("status") == "pending-review" and blocks_helm_phase(memory, question):
                settled.append((note, decision))
    return settled


def lead_settled_lines(memory: Memory, module: str) -> list[str]:
    if module != HELM_MODULE:
        return []
    rows = [
        table_row(note.fields.get("question"), decision.record_id, note.fields.get("answered_by"), table_cell(note.body))
        for note, decision in lead_settled_helm_phase_answers(memory)
    ]
    table = ["| Question | Decision | Answered by | Answer |", "|---|---|---|---|", *rows] if rows else ["None."]
    explanation = (
        f"A lead's answer that meets STANDARD §8 settles a question that blocks a Helm phase. {OWNER_NAME} vetoes one with "
        f"harness decide helm --question <Q-id> --supersedes <decision> --decided-by {OWNER} …; the change reaches the team as <decision>.corrected.md."
    )
    return [f"## Lead-settled Helm-phase answers awaiting veto ({len(rows)})", "", explanation, "", *table, ""]


def render_status(memory: Memory, module: str, reminder: str | None = None) -> str:
    roadmap = memory.roadmap(module)
    evidence = memory.module_records(module, "evidence")
    requested = open_actions(memory, module, "requested")
    uncertain = open_actions(memory, module, "uncertain")
    questions = open_questions(memory, module)
    decisions = live_decisions(memory, module)
    outbox = sorted(memory.outbox_dir(module).glob("*.md")) if memory.outbox_dir(module).is_dir() else []
    lines = [
        f"# Module: {module}",
        "",
        *([reminder, ""] if reminder else []),
        f"Generated {utc_now()} from {MEMORY_FOLDER_NAME}/modules/{module}/. {memory.standard_label()}.",
        "",
        "## Where we are",
        "",
        roadmap.data.get("summary") or NONE_GIVEN,
        "",
        "## Iterations",
        "",
        "| Iteration | Done | Goal | Done when | artifact_rev |",
        "|---|---|---|---|---|",
        *[
            table_row(
                iteration.get("id"), iteration_done_cell(iteration_report(roadmap, iteration, evidence)),
                table_cell(iteration.get("goal") or ""), table_cell(iteration.get("done_when") or ""), iteration.get("artifact_rev") or "",
            )
            for iteration in roadmap.iterations
        ],
        "",
        "## Features",
        "",
        "| Feature | Iteration | Status | Priority | Severity | Labels | Review | Title |",
        "|---|---|---|---|---|---|---|---|",
        *[
            table_row(
                feature.get("id"), feature.get("iteration"), feature.get("status"), feature.get("priority"),
                table_cell(str(feature.get("severity") or "")), table_cell(", ".join(as_list(feature.get("labels")))),
                yaml_value(bool(feature.get("passes_review"))), table_cell(feature.get("title") or ""),
            )
            for feature in filter(on_board, roadmap.features)
        ],
        "",
        f"## Open questions ({len(questions)})",
        "",
        "| Id | Priority | Status | Feature | Question |",
        "|---|---|---|---|---|",
        *[
            table_row(
                question.record_id, question.fields.get("priority"), question.fields.get("status"),
                ", ".join(as_list(question.fields.get("feature"))), table_cell(question.section("Question")),
            )
            for question in questions
        ],
        "",
        f"## Outbox ({len(outbox)})",
        "",
        *([f"- {memory.relative(path)}" for path in outbox] or ["None."]),
        "",
        f"## Decisions in force ({len(decisions)})",
        "",
        "| Id | Status | Title | By |",
        "|---|---|---|---|",
        *[
            table_row(decision.record_id, decision.fields.get("status"), table_cell(short_title(decision)), decision.fields.get("decided_by"))
            for decision in decisions
        ],
        "",
        *veto_list_lines(memory, module),
        *lead_answer_lines(memory, module),
        *held_default_lines(memory, module),
        *lead_settled_lines(memory, module),
        "## Actions not settled",
        "",
        *([action_line(action) for action in requested] or ["None."]),
        "",
        "## Uncertain actions (find out whether each one happened before any retry)",
        "",
        *([action_line(action) for action in uncertain] or ["None."]),
        "",
    ]
    return "\n".join(lines)


def render_quiet_status(memory: Memory, module: str) -> str:
    """Counts of what is open in the module, so a tick reads a few lines; the question, held-default and action counts are the full view's own lists."""
    statuses = [feature.get("status") for feature in memory.roadmap(module).features]
    lines = [
        f"# Module: {module} (quiet)",
        "Open features: " + ", ".join(f"{statuses.count(status)} {status}" for status in OPEN_FEATURE_STATUSES),
        f"Open questions: {len(open_questions(memory, module))}",
        f"Outbox answers not filed in qa.md: {len(unfiled_answers(memory, module))}",
        f"Held defaults awaiting {OWNER_NAME}'s ok: {len(module_held_defaults(memory, module))}",
        f"Actions not settled (requested): {len(open_actions(memory, module, 'requested'))}",
        f"Uncertain actions: {len(open_actions(memory, module, 'uncertain'))}",
        f"Full view: harness status {module}",
    ]
    return "\n".join(lines)


def matches_topic(text: str, topic_words: list[str]) -> bool:
    lowered = text.lower()
    return not topic_words or any(word in lowered for word in topic_words)


def has_bottom_line(value: object) -> bool:
    """Only non-blank text counts: an older record has no key, and a hand edit may leave anything."""
    return isinstance(value, str) and bool(value.strip())


def open_question_lines(question: RecordFile) -> list[str]:
    """A question's line in a brief, and its bottom line under it, so a sub-agent knows what it says without opening it."""
    lines = [f"- {question.record_id} [{question.fields.get('priority')}]: {one_line(question.section('Question'))}"]
    bottom_line = question.fields.get(BOTTOM_LINE_FIELD)
    if has_bottom_line(bottom_line):
        lines.append(f"{BRIEF_BOTTOM_LINE_PREFIX}{one_line(bottom_line)}")
    return lines


def render_brief(memory: Memory, module: str, topic_words: list[str]) -> str:
    """Context for a sub-agent: the module's decisions, claims and open questions that mention the topic."""
    roadmap = memory.roadmap(module)
    decisions = [decision for decision in live_decisions(memory, module) if matches_topic(decision.path.read_text(), topic_words)]
    claim_lines = [line.strip() for path in memory.domain_files(module) for line in path.read_text().splitlines() if CLAIM_ANCHOR_PATTERN.search(line)]
    claims = [line for line in claim_lines if "~~" not in line and matches_topic(line, topic_words)]
    questions = [question for question in open_questions(memory, module) if matches_topic(question.path.read_text(), topic_words)]
    lines = [
        f"# Context brief: module {module} (topic: {', '.join(topic_words) or 'all'})",
        "",
        f"Retrieved {utc_now()} from {MEMORY_FOLDER_NAME}/modules/{module}/ and decisions/. Ids are stable.",
        "",
        "## Where we are",
        "",
        roadmap.data.get("summary") or NONE_GIVEN,
        "",
        f"## Decisions in force matching the topic ({len(decisions)})",
        "",
        *[f"- {decision.record_id} ({decision.fields.get('decided_by')}): {with_why(one_line(decision.section('Decision')), decision.fields)}" for decision in decisions],
        "",
        f"## Verified domain knowledge matching the topic ({len(claims)})",
        "",
        *claims,
        "",
        f"## Open questions matching the topic ({len(questions)})",
        "",
        *[line for question in questions for line in open_question_lines(question)],
        "",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------- related questions


MAYBE_ANSWERED_TAG_PREFIX = "maybe-answered:"
RECORD_ID_TAG_PREFIXES = (MAYBE_ANSWERED_TAG_PREFIX, TARGET_TAG_PREFIX)
CLAIM_ID_PATTERN = re.compile(r"K-[0-9]+")
EVIDENCE_ID_PATTERN = re.compile(r"EV-([a-z0-9][a-z0-9-]*)-[0-9]+")
CLAIM_DATE_PATTERN = re.compile(r"; ([0-9]{4}-[0-9]{2}-[0-9]{2})\)\s*$")
CLAIM_PREFIX_PATTERN = re.compile(r'^-?\s*<a id="K-[0-9]+"></a>\*\*K-[0-9]+\*\*\s*')
RECORD_ID_TOKEN = re.compile(r"(?<![A-Za-z0-9-])(D-(?:T|P|CTO|CEO)-[0-9]+|Q-[a-z0-9][a-z0-9-]*-[0-9]+|EV-[a-z0-9][a-z0-9-]*-[0-9]+|A-[a-z0-9][a-z0-9-]*-[0-9]+|E-[0-9]{4,})(?![A-Za-z0-9-])")
CLAIM_REFERENCE_TOKEN = re.compile(r"(?<![A-Za-z0-9/-])(?:([a-z][a-z0-9-]*)/)?(K-[0-9]+)(?![A-Za-z0-9-])")
PULL_REQUEST_TOKEN = re.compile(r"\bPR\s*#?([0-9]+)|/pull/([0-9]+)")
REFERENCE_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*[A-Za-z0-9]")
DATE_PREFIX = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
WORD_TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9]*")
MIN_REFERENCE_LENGTH = 8
MIN_KEYWORD_LENGTH = 4
MIN_SHARED_KEYWORDS = 3
MAX_SHOWN_KEYWORDS = 6
HOOK_KEYWORD_SIMILARITY = 0.1
SWEEP_KEYWORD_SIMILARITY = 0.3
MAX_KEYWORD_ONLY_QUESTIONS = 3
MAX_SWEEP_RECORDS_PER_QUESTION = 5
COMMON_TOKEN_QUESTION_SHARE = 0.2
COMMON_TOKEN_MIN_QUESTIONS = 3
DEFAULT_RELATED_LIMIT = 10
MAX_SWEEP_DAYS = 3650
LINK_WEIGHT = 10
FEATURE_WEIGHT = 5
SHARED_ID_WEIGHT = 3
STOP_WORDS = frozenset("""
about above after again against also among answer answered answers around because been before being below between both
cannot could does doing done down during each either else even every from further have having here into just like made
make many might more most much must need needs none only other over same shall should since some still such than that
their them then there these they this those through under until upon very want wants were what when where whether which
while whom whose will with within without would your yours team lead helm question questions option options today
given true false null source observed
""".split()) | {name.casefold() for name in PERSON_NAMES}


@dataclass
class TextTokens:
    """What a text names: record ids, PR numbers and references, roadmap features, and its distinctive words."""

    ids: set[str]
    features: set[str]
    keywords: dict[str, str]


@dataclass
class RelatedRecord:
    """A claim, decision or evidence record, read as text for the related-questions filter."""

    record_id: str
    modules: list[str]
    text: str
    structured_features: set[str]
    named_questions: set[str]
    recorded_on: str | None

    @property
    def key(self) -> str:
        return claim_key(self.modules[0], self.record_id) if CLAIM_ID_PATTERN.fullmatch(self.record_id) else self.record_id

    def mark_tag(self, question_module: str) -> str:
        shown = self.record_id if self.key == self.record_id or question_module in self.modules else self.key
        return f"{MAYBE_ANSWERED_TAG_PREFIX}{shown}"


@dataclass
class RelatedQuestion:
    question: RecordFile
    reasons: list[str]
    weight: int
    keyword_only: bool


@dataclass
class QuestionIndex:
    """Every open question with its tokens, read once per command; ids shared by many questions say little about one."""

    questions: list[RecordFile]
    tokens: dict[str, TextTokens]
    common_ids: set[str]
    word_rarity: dict[str, float]
    feature_pattern: re.Pattern[str] | None

    def rarity(self, stem: str) -> float:
        return self.word_rarity.get(stem, math.log(len(self.questions) + 1) + 1)

    def similarity(self, record_words: set[str], question_words: set[str]) -> float:
        """Cosine of the two word sets, each word weighted by its rarity among open questions."""
        shared = sum(self.rarity(stem) ** 2 for stem in record_words & question_words)
        if not shared:
            return 0.0
        return shared / math.sqrt(sum(self.rarity(stem) ** 2 for stem in record_words) * sum(self.rarity(stem) ** 2 for stem in question_words))


def claim_key(module: str, claim_id: str) -> str:
    """K-ids repeat across modules, so a claim is compared as <module>/K-nnn."""
    return f"{module}/{claim_id}"


def feature_token_pattern(memory: Memory) -> re.Pattern[str] | None:
    prefixes = set()
    for module in memory.modules():
        with suppress(SystemExit):
            prefix = memory.roadmap(module).data.get("feature_prefix")
            if prefix:
                prefixes.add(re.escape(str(prefix)))
    return re.compile(rf"(?<![A-Za-z0-9-])(?:{'|'.join(sorted(prefixes))})-[0-9]+(?![A-Za-z0-9-])") if prefixes else None


def keyword_stem(word: str) -> str:
    lowered = word.lower()
    if lowered.endswith("ies") and len(lowered) > MIN_KEYWORD_LENGTH:
        return lowered[:-3] + "y"
    if lowered.endswith("s") and not lowered.endswith("ss") and len(lowered) > MIN_KEYWORD_LENGTH:
        return lowered[:-1]
    return lowered


def text_tokens(text: str, module: str, feature_pattern: re.Pattern[str] | None) -> TextTokens:
    features = set(feature_pattern.findall(text)) if feature_pattern else set()
    ids = set(RECORD_ID_TOKEN.findall(text)) | {claim_key(claim_module or module, claim_id) for claim_module, claim_id in CLAIM_REFERENCE_TOKEN.findall(text)}
    ids |= {f"PR {first or second}" for first, second in PULL_REQUEST_TOKEN.findall(text)}
    for token in REFERENCE_TOKEN.findall(text):
        if len(token) < MIN_REFERENCE_LENGTH or not any(character.isdigit() for character in token) or DATE_PREFIX.match(token):
            continue
        if RECORD_ID_TOKEN.fullmatch(token) or CLAIM_ID_PATTERN.fullmatch(token) or (feature_pattern and feature_pattern.fullmatch(token)):
            continue
        ids.add(token)
    keywords: dict[str, str] = {}
    for word in WORD_TOKEN.findall(text):
        stem = keyword_stem(word)
        if len(stem) >= MIN_KEYWORD_LENGTH and stem not in STOP_WORDS and not any(character.isdigit() for character in stem):
            keywords.setdefault(stem, word.lower())
    return TextTokens(ids, features, keywords)


def question_module(question: RecordFile) -> str:
    return str(question.fields.get("from") or question.fields.get("module"))


def question_text(question: RecordFile) -> str:
    """Body and provenance fields; never the tags, so a maybe-answered mark does not read as a citation."""
    return "\n".join([question.body, str(question.fields.get("source") or ""), str(question.fields.get("why") or "")])


@dataclass
class ClaimLine:
    module: str
    claim_id: str
    line: str

    @property
    def struck(self) -> bool:
        return "~~" in self.line


def claim_line_items(memory: Memory) -> Iterator[ClaimLine]:
    for module in memory.modules():
        for path in memory.domain_files(module):
            for line in path.read_text().splitlines():
                if anchor := CLAIM_ANCHOR_PATTERN.search(line):
                    yield ClaimLine(module, anchor.group(1), line)


def claim_lines(memory: Memory, claim_id: str) -> dict[str, ClaimLine]:
    found: dict[str, ClaimLine] = {}
    for claim in claim_line_items(memory):
        if claim.claim_id == claim_id:
            found.setdefault(claim.module, claim)
    return found


def claim_record(claim: ClaimLine) -> RelatedRecord:
    date_match = CLAIM_DATE_PATTERN.search(claim.line)
    return RelatedRecord(claim.claim_id, [claim.module], CLAIM_PREFIX_PATTERN.sub("", claim.line.strip()), set(), set(), date_match.group(1) if date_match else None)


def decision_record(decision: RecordFile) -> RelatedRecord:
    fields = decision.fields
    text = "\n".join([decision.body, str(fields.get("source") or ""), str(fields.get("why") or "")])
    named = {str(fields["question"])} if fields.get("question") else set()
    return RelatedRecord(decision.record_id, as_list(fields.get("modules")), text, set(), named, fields.get("recorded_at"))


def evidence_record(module: str, evidence: RecordFile) -> RelatedRecord:
    fields = evidence.fields
    text = "\n".join(str(fields.get(name) or "") for name in ("criterion", "ref", "why", "source", "checker")) + "\n" + evidence.body
    return RelatedRecord(evidence.record_id, [module], text, set(as_list(fields.get("feature"))), set(), fields.get("recorded_at"))


def related_record(memory: Memory, record_id: str, module: str | None, live_only: bool = False) -> RelatedRecord | None:
    """The record a related-questions check starts from; None when no such record exists (or, with live_only, is replaced)."""
    if CLAIM_ID_PATTERN.fullmatch(record_id):
        lines = claim_lines(memory, record_id)
        if module is None and len(lines) > 1:
            raise refuse(f"{record_id} exists in modules {', '.join(sorted(lines))}; pass --module to say which claim")
        claim = lines.get(module) if module is not None else next(iter(lines.values()), None)
        return claim_record(claim) if claim and not (live_only and claim.struck) else None
    if DECISION_ID_PATTERN.fullmatch(record_id):
        decision = memory.decision(record_id)
        live = decision is not None and decision.fields.get("status") in LIVE_DECISION_STATUSES
        return decision_record(decision) if decision and (live or not live_only) else None
    if evidence_match := EVIDENCE_ID_PATTERN.fullmatch(record_id):
        path = memory.module_dir(evidence_match.group(1)) / "evidence" / f"{record_id}.md"
        return evidence_record(evidence_match.group(1), read_record(path)) if path.is_file() else None
    raise refuse(f"related-questions takes a claim (K-nnn), a decision (D-…) or an evidence id (EV-<m>-nnnn), not {record_id!r}")


def require_related_record(memory: Memory, record_id: str, module: str | None) -> RelatedRecord:
    record = related_record(memory, record_id, module)
    if record is None:
        where = f" in modules/{module}/domain/" if module and CLAIM_ID_PATTERN.fullmatch(record_id) else ""
        raise refuse(f"unknown record {record_id}{where}")
    return record


def maybe_answered_targets(tags: object) -> list[str]:
    return [str(tag).strip()[len(MAYBE_ANSWERED_TAG_PREFIX):] for tag in as_list(tags) if str(tag).strip().casefold().startswith(MAYBE_ANSWERED_TAG_PREFIX)]


def refuse_unknown_maybe_answered(memory: Memory, module: str, old_tags: object, new_tags: list[str]) -> None:
    """A maybe-answered mark is shown to the owner, so it must name a live record: K-nnn (this module), <module>/K-nnn, D-… or EV-…."""
    for target in set(maybe_answered_targets(new_tags)) - set(maybe_answered_targets(old_tags)):
        claim_module, _, record_id = target.rpartition("/")
        try:
            prefix_fits = not claim_module or (CLAIM_ID_PATTERN.fullmatch(record_id) and claim_module in memory.modules())
            record = related_record(memory, record_id, claim_module or module, live_only=True) if record_id and prefix_fits else None
        except SystemExit:
            record = None
        if record is None:
            raise refuse(f"{MAYBE_ANSWERED_TAG_PREFIX}{target} names no live record; use {MAYBE_ANSWERED_TAG_PREFIX}K-nnn (this module's claim), <module>/K-nnn, D-… or EV-<m>-nnnn")


def already_marked(record: RelatedRecord, question: RecordFile) -> bool:
    home = question_module(question)
    marked = {claim_key(home, target) if CLAIM_ID_PATTERN.fullmatch(target) else target for target in maybe_answered_targets(question.fields.get("tags"))}
    return record.key in marked


def question_index(memory: Memory) -> QuestionIndex:
    feature_pattern = feature_token_pattern(memory)
    questions = [question for question in memory.questions() if question.fields.get("status") in OPEN_QUESTION_STATUSES]
    tokens = {question.record_id: text_tokens(question_text(question), question_module(question), feature_pattern) for question in questions}
    id_counts: dict[str, int] = {}
    word_counts: dict[str, int] = {}
    for question_tokens in tokens.values():
        for token in question_tokens.ids:
            id_counts[token] = id_counts.get(token, 0) + 1
        for stem in question_tokens.keywords:
            word_counts[stem] = word_counts.get(stem, 0) + 1
    ceiling = max(COMMON_TOKEN_MIN_QUESTIONS, COMMON_TOKEN_QUESTION_SHARE * len(questions))
    common_ids = {token for token, count in id_counts.items() if count > ceiling}
    word_rarity = {stem: math.log((len(questions) + 1) / (count + 1)) + 1 for stem, count in word_counts.items()}
    return QuestionIndex(questions, tokens, common_ids, word_rarity, feature_pattern)


def relation(record: RelatedRecord, record_tokens: TextTokens, question: RecordFile, index: QuestionIndex, keyword_similarity: float) -> RelatedQuestion | None:
    if already_marked(record, question):
        return None
    question_tokens = index.tokens[question.record_id]
    reasons, weight = [], 0
    if record.key in question_tokens.ids:
        reasons.append(f"cites {record.record_id}")
        weight += LINK_WEIGHT
    if question.record_id in record.named_questions | record_tokens.ids:
        reasons.append(f"names {question.record_id}")
        weight += LINK_WEIGHT
    question_features = set(as_list(question.fields.get("feature"))) | question_tokens.features
    shared_features = sorted((record.structured_features | record_tokens.features) & question_features)
    if shared_features:
        reasons.append(f"same feature {', '.join(shared_features)}")
        weight += FEATURE_WEIGHT
    shared_ids = sorted((record_tokens.ids & question_tokens.ids) - {record.key, question.record_id} - index.common_ids)
    if shared_ids:
        reasons.append(f"shared ids {', '.join(shared_ids)}")
        weight += SHARED_ID_WEIGHT * len(shared_ids)
    keyword_only = not reasons
    if question_module(question) in record.modules:
        record_words, question_words = set(record_tokens.keywords), set(question_tokens.keywords)
        similarity = index.similarity(record_words, question_words)
        shared_words = sorted(record_words & question_words, key=lambda stem: (-index.rarity(stem), stem))
        if len(shared_words) >= MIN_SHARED_KEYWORDS and similarity >= keyword_similarity:
            shown = ", ".join(record_tokens.keywords[stem] for stem in shared_words[:MAX_SHOWN_KEYWORDS])
            more = f" +{len(shared_words) - MAX_SHOWN_KEYWORDS} more" if len(shared_words) > MAX_SHOWN_KEYWORDS else ""
            reasons.append(f"keywords {shown}{more} (similarity {similarity:.2f})")
            weight += round(similarity * LINK_WEIGHT)
    return RelatedQuestion(question, reasons, weight, keyword_only) if reasons else None


def related_questions(record: RelatedRecord, index: QuestionIndex, keyword_similarity: float) -> list[RelatedQuestion]:
    """Questions linked by an id, a feature or a citation, then at most a few that only share words."""
    record_tokens = text_tokens(record.text, record.modules[0], index.feature_pattern)
    record_tokens.ids.discard(record.key)
    found = [related for question in index.questions if (related := relation(record, record_tokens, question, index, keyword_similarity))]
    ranked = sorted(found, key=lambda related: (-related.weight, str(related.question.fields.get("priority")), related.question.record_id))
    linked = [related for related in ranked if not related.keyword_only]
    return linked + [related for related in ranked if related.keyword_only][:MAX_KEYWORD_ONLY_QUESTIONS]


def mark_arguments(record: RelatedRecord, question: RecordFile) -> str:
    """The --tags value that adds the mark and keeps the question's tags, which `ask` replaces as a whole."""
    tags = [str(tag) for tag in as_list(question.fields.get("tags")) if str(tag)]
    return f"harness ask {question_module(question)} {question.record_id} --tags {','.join([*tags, record.mark_tag(question_module(question))])}"


def question_heading(question: RecordFile) -> str:
    fields = question.fields
    return f"- {question.record_id} [{fields.get('priority')}, {fields.get('status')}, {fields.get('from')}] {body_title(question.body)}"


def render_related(memory: Memory, record_id: str, module: str | None, limit: int) -> str:
    record = require_related_record(memory, record_id, module)
    found = related_questions(record, question_index(memory), HOOK_KEYWORD_SIMILARITY)
    label = f"{record_id} ({', '.join(record.modules)})"
    if not found:
        return f"Related questions for {label}: no open question looks related."
    shown = found[:limit] if limit else found
    lines = [f"Related questions for {label}: {len(found)} open question(s) it may answer (a cheap word and id filter; judge each one)", ""]
    for related in shown:
        lines += [question_heading(related.question), f"  why: {'; '.join(related.reasons)}", f"  mark: {mark_arguments(record, related.question)}"]
    if len(found) > len(shown):
        lines.append(f"- … {len(found) - len(shown)} more: harness related-questions {record_id} --limit 0")
    lines += [
        "",
        f"Judge each one: does {record_id} answer it? Report each one it answers, with your reason, to your lead (Helm). Never answer or close a question for that.",
        "The lead marks it without closing it: the mark command above, plus --question \"<its text, unchanged>\" and --why \"<which record answers it, and how>\".",
    ]
    return "\n".join(lines)


def recent_records(memory: Memory, cutoff: datetime) -> list[RelatedRecord]:
    cutoff_time, cutoff_date = cutoff.strftime("%Y-%m-%dT%H:%M:%SZ"), cutoff.strftime("%Y-%m-%d")
    decisions = [decision_record(decision) for decision in memory.decisions() if decision.fields.get("status") in LIVE_DECISION_STATUSES and str(decision.fields.get("recorded_at") or "") >= cutoff_time]
    evidence = [
        evidence_record(module, record) for module in memory.modules() for record in memory.module_records(module, "evidence")
        if str(record.fields.get("recorded_at") or "") >= cutoff_time
    ]
    claims = [claim_record(claim) for claim in claim_line_items(memory) if not claim.struck]
    return decisions + evidence + [claim for claim in claims if claim.recorded_on and claim.recorded_on >= cutoff_date]


def render_related_sweep(memory: Memory, days: int) -> str:
    """The daily safety net: every open question against every claim, decision and evidence of the last N days."""
    cutoff = datetime.now(UTC) - timedelta(days=days)
    index = question_index(memory)
    records = recent_records(memory, cutoff)
    by_question: dict[str, list[tuple[RelatedRecord, RelatedQuestion]]] = {}
    for record in records:
        for related in related_questions(record, index, SWEEP_KEYWORD_SIMILARITY):
            by_question.setdefault(related.question.record_id, []).append((record, related))
    ranked = sorted(by_question.values(), key=lambda pairs: (-max(related.weight for _, related in pairs), pairs[0][1].question.record_id))
    window = f"since {cutoff.strftime('%Y-%m-%dT%H:%MZ')}; claims carry only a date, so claims from {cutoff.strftime('%Y-%m-%d')} on"
    lines = [f"Related questions sweep: {len(records)} claim(s), decision(s) and evidence from the last {days} day(s) ({window}); {len(ranked)} open question(s) listed", ""]
    for pairs in ranked:
        strongest = sorted(pairs, key=lambda pair: (-pair[1].weight, pair[0].record_id))
        lines.append(question_heading(strongest[0][1].question))
        lines += [f"  - {record.record_id} ({', '.join(record.modules)}): {'; '.join(related.reasons)} → mark {mark_arguments(record, related.question)}" for record, related in strongest[:MAX_SWEEP_RECORDS_PER_QUESTION]]
        if len(strongest) > MAX_SWEEP_RECORDS_PER_QUESTION:
            lines.append(f"  - … {len(strongest) - MAX_SWEEP_RECORDS_PER_QUESTION} weaker record(s) not shown")
    if ranked:
        lines += ["", "A lead judges each pair and marks a question it answers with the tag shown; nothing here closes a question."]
    return "\n".join(lines)


@dataclass
class SearchSection:
    """One kind of record in a search result: its heading and the matching lines."""

    heading: str
    lines: list[str] = field(default_factory=list)


def search_terms(text: str, module: str, feature_pattern: re.Pattern[str] | None) -> set[str]:
    """The related-questions tokens of a text, as one set: keyword stems, record ids and feature ids."""
    tokens = text_tokens(text, module, feature_pattern)
    return set(tokens.keywords) | tokens.ids | tokens.features


def qa_blocks(memory: Memory, module: str) -> list[tuple[str, str]]:
    """(record id, block text) for each block of the module's qa.md (STANDARD §6.4)."""
    qa_path = memory.module_dir(module) / "qa.md"
    if not qa_path.is_file():
        return []
    blocks = re.split(r"(?=^## )", qa_path.read_text(), flags=re.MULTILINE)
    return [(heading.group(1), block) for block in blocks if (heading := QA_BLOCK_PATTERN.match(block))]


def qa_line(block: str, label: str) -> str:
    match = re.search(rf"^- \*\*{label}:\*\* (.+)$", block, re.MULTILINE)
    return match.group(1).strip() if match else NONE_GIVEN


def decision_headline(decision: RecordFile) -> str:
    """Its title, then its statement when that says more: some statements are only "I agree with you"."""
    title, statement = one_line(body_title(decision.body)), one_line(decision.section("Decision"))
    return title if not statement or statement == title else f"{title} — {statement}"


SEARCH_SHARE = re.compile(r"^- \((\d+)/(\d+)\) ")


def search_line_share(line: str) -> float:
    """The share of the searched terms a `search --any` line holds, read from its prefix; a line without one sorts last."""
    share = SEARCH_SHARE.match(line)
    return int(share.group(1)) / int(share.group(2)) if share else 0.0


def render_search(memory: Memory, words: list[str], active_only: bool, module: str | None, any_terms: bool = False) -> str:
    """Every decision, qa.md block and question whose tokens hold every searched term; --active keeps active decisions (and qa blocks resting on one) and open questions.

    With `any_terms` a record matches when it holds at least half the terms, and each section lists the closest first,
    so a lead finds questions like its own, not only ones in the same words."""
    feature_pattern = feature_token_pattern(memory)
    ignored = [word for word in words if not search_terms(word, module or "", feature_pattern)]
    if len(ignored) == len(words):
        raise refuse(f"no word to search in {' '.join(words)!r}: a word needs {MIN_KEYWORD_LENGTH} or more letters and is not a stop word, or is a record or feature id")
    query_text = " ".join(word for word in words if word not in ignored)
    query_by_module: dict[str, set[str]] = {}

    def matches(text: str, text_module: str) -> str | None:
        """None when the text does not match; else the prefix its line carries: empty, or the share of terms it holds."""
        if text_module not in query_by_module:
            query_by_module[text_module] = search_terms(query_text, text_module, feature_pattern)
        query = query_by_module[text_module]
        held = len(query & search_terms(text, text_module, feature_pattern))
        if not any_terms:
            return "" if held == len(query) else None
        return f"({held}/{len(query)}) " if held and held * 2 >= len(query) else None

    decisions = SearchSection("Decisions")
    for decision in memory.decisions():
        modules = as_list(decision.fields.get("modules"))
        if (module and module not in modules) or (active_only and decision.fields.get("status") != "active"):
            continue
        linked_ids = [*as_list(decision.fields.get("question")), *(linked for name in ("precedents", "supersedes", "superseded_by") for linked in as_list(decision.fields.get(name)))]
        text = "\n".join([decision_record(decision).text, *linked_ids])
        if (share := matches(text, modules[0] if modules else "")) is not None:
            decisions.lines.append(f"- {share}{decision.record_id} [{decision.fields.get('status')}, {', '.join(modules)}, {decision.fields.get('category')}] {decision_headline(decision)}")
    answered = SearchSection("qa.md")
    active_ids = {decision.record_id for decision in memory.decisions() if decision.fields.get("status") == "active"} if active_only else set()
    for qa_module in [module] if module else memory.modules():
        for record_id, block in qa_blocks(memory, qa_module):
            if active_only and qa_line(block, "Decision") not in active_ids:
                continue
            if (share := matches(block, qa_module)) is not None:
                answered.lines.append(f"- {share}qa {qa_module} {record_id} · {qa_line(block, 'Decision')} · {one_line(qa_line(block, 'Answer'))}")
    questions = SearchSection("Questions")
    for question in memory.questions():
        if (module and question.fields.get("from") != module) or (active_only and question.fields.get("status") not in OPEN_QUESTION_STATUSES):
            continue
        if (share := matches(question_text(question), question_module(question))) is not None:
            questions.lines.append(f"- {share}{question_heading(question).removeprefix('- ')}")
    sections = [decisions, answered, questions]
    if any_terms:
        for section in sections:
            section.lines.sort(key=search_line_share, reverse=True)
    total = sum(len(section.lines) for section in sections)
    scope = ", ".join(filter(None, ["any half of the terms, closest first" if any_terms else "", "active only" if active_only else "", f"module {module}" if module else ""]))
    title = f"Search {query_text!r}" + (f" ({scope})" if scope else "")
    lines = [f"{title}: {total} match(es)" if total else f"{title}: no match."]
    if ignored:
        lines.append(f"ignored: {', '.join(ignored)} (shorter than {MIN_KEYWORD_LENGTH} letters, a stop word, or no letters)")
    for section in sections:
        if section.lines:
            lines += ["", f"## {section.heading} ({len(section.lines)})", *section.lines]
    return "\n".join(lines)


# ---------------------------------------------------------------- digest and verdicts (STANDARD §6.7, §7)


@dataclass
class DigestDecisionRow:
    """One row of the decisions table; cells hold the stored (escaped) text."""

    decision_id: str
    module: str
    question: str
    answer: str
    precedent: str
    verdict: str

    def cells(self) -> tuple[str, ...]:
        return (self.decision_id, self.module, self.question, self.answer, self.precedent, self.verdict)

    def is_gated(self) -> bool:
        """The gate counts verdicts on the architecture desk's decisions only."""
        return self.decision_id.startswith(GATED_DECISION_PREFIX)


@dataclass
class DigestEscalationRow:
    escalation_id: str
    module: str
    question: str
    reason: str
    waiting_teams: str

    def cells(self) -> tuple[str, ...]:
        return (self.escalation_id, self.module, self.question, self.reason, self.waiting_teams)


@dataclass(frozen=True)
class MalformedRow:
    """A table row whose cell count is wrong, usually an unescaped `|` typed by hand."""

    section: str
    cell_count: int
    expected_count: int

    def description(self) -> str:
        return f"{self.cell_count} cells, not {self.expected_count}, in {self.section}"


@dataclass
class OwnerRecordRow:
    """One record written as the owner, with the channel it came through."""

    record_id: str
    kind: str
    channel: str
    words: str
    commit: str

    def cells(self) -> tuple[str, ...]:
        return (self.record_id, self.kind, self.channel, self.words, self.commit)


@dataclass
class Digest:
    """A day's digest file: the verdict record and the tables the gate numbers are read from."""

    day: date
    decisions: list[DigestDecisionRow]
    escalations: list[DigestEscalationRow]
    malformed: list[MalformedRow] = field(default_factory=list)
    owner_records: list[OwnerRecordRow] = field(default_factory=list)
    summary: str | None = None


@dataclass
class DigestTable:
    rows: list[list[str]]
    malformed: list[MalformedRow]


@dataclass(frozen=True)
class VerdictKind:
    change: str
    needs: str
    placeholder: str


@dataclass(frozen=True)
class Verdict:
    word: str
    text: str | None = None

    @property
    def cell(self) -> str:
        return self.word if self.text is None else f"{self.word}: {self.text}"


@dataclass(frozen=True)
class OkShare:
    ok_count: int
    total: int

    def counts(self) -> str:
        return f"{self.ok_count} of {self.total}"

    def percent(self) -> str:
        if not self.total:
            return NO_VERDICTS
        return f"{round_half_up(self.ok_count * PERCENT_SCALE, self.total)}%"


def round_half_up(numerator: int, denominator: int) -> int:
    """Integer division rounded half up, as a person reads a share (round() rounds a half to even)."""
    return (2 * numerator + denominator) // (2 * denominator)


VERDICT_KINDS = {
    "no": VerdictKind("revoked", "the correct answer", "<correct answer>"),
    "clarify": VerdictKind("superseded", "the narrower rule", "<the narrower rule>"),
}


def digest_path(memory: Memory, day: date) -> Path:
    return memory.digest_dir / f"{day.isoformat()}.md"


def digest_day(raw_date: str | None) -> date:
    if raw_date is None:
        return date.today()
    day = iso_day(raw_date)
    if day is None:
        raise refuse(f"--date {raw_date} is not a date in the form YYYY-MM-DD")
    if day > date.today():
        raise refuse(f"--date {raw_date} is after today ({date.today().isoformat()}); a digest is built for today or a past day")
    return day


def digest_table(text: str, heading: str, width: int) -> DigestTable:
    """Data rows of one digest table without the `none` row of an empty table; rows of the wrong width come back as malformed."""
    table_lines = [line for line in section_text(text, heading).splitlines() if line.startswith("|")]
    rows = [[cell.strip() for cell in UNESCAPED_PIPE_PATTERN.split(line.strip())[1:-1]] for line in table_lines[DIGEST_TABLE_HEAD_LINES:]]
    well_formed = [row for row in rows if len(row) == width and row[0] != EMPTY_TABLE_CELL]
    return DigestTable(well_formed, [MalformedRow(heading, len(row), width) for row in rows if len(row) != width])


def parse_digest(day: date, text: str) -> Digest:
    decision_table = digest_table(text, DECISIONS_SECTION, len(DECISION_COLUMNS))
    escalation_table = digest_table(text, ESCALATIONS_SECTION, len(ESCALATION_COLUMNS))
    decisions = [DigestDecisionRow(*row) for row in decision_table.rows]
    escalations = [DigestEscalationRow(*row) for row in escalation_table.rows]
    owner_records = [OwnerRecordRow(*row) for row in digest_table(text, OWNER_RECORDS_SECTION, len(OWNER_RECORD_COLUMNS)).rows]
    malformed = [*decision_table.malformed, *escalation_table.malformed]
    return Digest(day, decisions, escalations, malformed, owner_records, section_text(text, SUMMARY_SECTION) or None)


def iso_day(text: str) -> date | None:
    """A real calendar day written exactly YYYY-MM-DD, else None."""
    if not ISO_DAY_PATTERN.fullmatch(text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def digest_file_day(path: Path) -> date | None:
    return iso_day(path.stem) if path.suffix == ".md" else None


def digest_files(memory: Memory) -> list[Path]:
    return sorted(memory.digest_dir.glob("*.md")) if memory.digest_dir.is_dir() else []


def read_digests(memory: Memory) -> list[Digest]:
    """Every digest file named by its date, oldest first."""
    return [parse_digest(day, path.read_text()) for path in digest_files(memory) if (day := digest_file_day(path))]


def markdown_table(columns: tuple[str, ...], rows: list[tuple[str, ...]]) -> list[str]:
    body = [table_row(*cells) for cells in rows] or [table_row(EMPTY_TABLE_CELL, *[""] * (len(columns) - 1))]
    return [table_row(*columns), "|" + "---|" * len(columns), *body]


def render_digest(digest: Digest, confirmed_lines: list[str]) -> str:
    # A day with no Summary gets no section, so its file keeps the bytes it had.
    summary_lines = [f"## {SUMMARY_SECTION}", digest.summary, ""] if digest.summary else []
    lines = [
        f"# Digest · {digest.day.isoformat()}", "", DIGEST_INTRO, "",
        *summary_lines,
        f"## {DECISIONS_SECTION}", *markdown_table(DECISION_COLUMNS, [row.cells() for row in digest.decisions]), "",
        f"## {ESCALATIONS_SECTION}", *markdown_table(ESCALATION_COLUMNS, [row.cells() for row in digest.escalations]), "",
        f"## {OWNER_RECORDS_SECTION}", *markdown_table(OWNER_RECORD_COLUMNS, [row.cells() for row in digest.owner_records]), "",
        f"## {WARNINGS_SECTION}", *markdown_table(WARNING_COLUMNS, []), "",
        f"## {CONFIRMED_SECTION}", *confirmed_lines,
    ]
    return "\n".join(lines) + "\n"


def escalation_wait_text(memory: Memory, row: DigestEscalationRow, day: date) -> str:
    path = memory.escalations_dir / f"{row.escalation_id}.md"
    try:
        escalated_on = date.fromisoformat(str(read_record(path).fields.get("recorded_at"))[:ISO_DATE_LENGTH])
    except (OSError, ValueError, json.JSONDecodeError):
        return f"{row.escalation_id} (wait unknown)"
    waited_days = max((day - escalated_on).days, 0)
    return f"{row.escalation_id} ({waited_days} day{'' if waited_days == 1 else 's'})"


def confirmed_unchanged_lines(memory: Memory, today: Digest) -> list[str]:
    """The gate numbers, read from the digest files of the window with today's digest as given."""
    window_start = today.day - timedelta(days=DIGEST_WINDOW_DAYS - 1)
    window = [digest for digest in read_digests(memory) if window_start <= digest.day < today.day] + [today]
    today_verdicts = [row for row in today.decisions if row.is_gated() and row.verdict]
    window_verdicts = [(digest.day, row) for digest in window for row in digest.decisions if row.is_gated() and row.verdict]
    corrections = [(day, row) for day, row in window_verdicts if row.verdict != OK_VERDICT]
    today_share = OkShare(sum(row.verdict == OK_VERDICT for row in today_verdicts), len(today_verdicts))
    window_share = OkShare(len(window_verdicts) - len(corrections), len(window_verdicts))
    pending_count = sum(row.is_gated() and not row.verdict for row in today.decisions)
    waits = ", ".join(escalation_wait_text(memory, row, today.day) for row in today.escalations) or NONE_GIVEN
    return [
        f"{today_share.counts()} verdicts today is `{OK_VERDICT}` ({today_share.percent()}). Last {DIGEST_WINDOW_DAYS} days: {window_share.counts()} ({window_share.percent()}).",
        f"- Pending without a verdict: {pending_count}.",
        f"- `no` and `clarify` in the last {DIGEST_WINDOW_DAYS} days: {len(corrections)}.",
        *(f"  - {day.isoformat()} · {row.decision_id} · {row.verdict}" for day, row in corrections),
        f"- Open escalations waiting: {waits}.",
    ]


def veto_markers(memory: Memory) -> dict[str, str]:
    """Answers the owner may still veto, marked in the Helm answer cell: inferred ones and lead-settled Helm-phase ones."""
    markers = {decision.record_id: f"[{note.fields.get('answered_by')}]" for note, decision in awaiting_veto(memory, HELM_MODULE)}
    markers.update({decision.record_id: LEAD_SETTLED_MARKER for _, decision in lead_settled_helm_phase_answers(memory)})
    return markers


def held_default_markers(memory: Memory) -> dict[str, str]:
    """A P2/P3 default whose question waits for the owner's ok, marked from its author and its question, answered or not."""
    markers = {}
    for decision in memory.decisions():
        author = str(decision.fields.get("decided_by") or "")
        question = memory.question(str(decision.fields.get("question"))) if is_p2p3_default_author(author) else None
        if decision.fields.get("status") == "pending-review" and held_default_reason(memory, question, author):
            markers[decision.record_id] = HELD_DEFAULT_MARKER
    return markers


def pending_decision_row(decision: RecordFile, markers: dict[str, str]) -> DigestDecisionRow:
    fields = decision.fields
    statement = one_line(decision.section("Decision"))
    marker = markers.get(decision.record_id)
    return DigestDecisionRow(
        decision.record_id,
        table_cell(", ".join(fields.get("modules") or [])),
        table_cell(str(fields.get("question") or NONE_GIVEN)),
        table_cell(f"{marker} {statement}" if marker else statement),
        table_cell(", ".join(fields.get("precedents") or []) or NONE_GIVEN),
        "",
    )


def merged_decision_rows(memory: Memory, existing: Digest | None) -> list[DigestDecisionRow]:
    """Rows already verdicted stay as written; every decision pending review now gets a row with an empty cell."""
    kept = {row.decision_id: row for row in existing.decisions if row.verdict} if existing else {}
    markers = {**veto_markers(memory), **held_default_markers(memory)}
    pending = [pending_decision_row(decision, markers) for decision in memory.decisions() if decision.fields.get("status") == "pending-review" and decision.record_id not in kept]
    return sorted([*kept.values(), *pending], key=lambda row: decision_sort_key(row.decision_id))


def open_escalation_rows(memory: Memory) -> list[DigestEscalationRow]:
    return [
        DigestEscalationRow(
            escalation.record_id,
            table_cell(", ".join(as_list(escalation.fields.get("modules")))),
            table_cell(str(escalation.fields.get("question") or NONE_GIVEN)),
            table_cell(str(escalation.fields.get("reason") or NONE_GIVEN)),
            table_cell(", ".join(as_list(escalation.fields.get("blocking")))),
        )
        for escalation in memory.records_in(memory.escalations_dir, "E-")
        if escalation.fields.get("status") == "open"
    ]


def owner_window_start(memory: Memory, day: date) -> date:
    """The day of the previous digest (records of that day are listed again rather than missed), else the gate window."""
    earlier_days = [digest_day_found for path in digest_files(memory) if (digest_day_found := digest_file_day(path)) and digest_day_found < day]
    return max(earlier_days) if earlier_days else day - timedelta(days=DIGEST_WINDOW_DAYS - 1)


def owner_channel_name(fields: dict, has_channel_trailer: bool) -> str:
    """helm-chat or relayed from the source; the control plane's channel only with all three pane marks; anything else is flagged."""
    source = str(fields.get("source") or "")
    pane_marks = (source.startswith(PANE_SOURCE_PREFIX), fields.get("recorded_by") == PANE_RECORDER)
    if all(pane_marks):
        return PANE_CHANNEL if has_channel_trailer else FLAGGED_PANE_CHANNEL
    if any(pane_marks):
        return FLAGGED_OTHER_CHANNEL
    if source.startswith(HELM_CHAT_SOURCE_PREFIX):
        return HELM_CHAT_CHANNEL
    if RELAYED_SOURCE_WORD in source.casefold():
        return RELAYED_CHANNEL
    return FLAGGED_OTHER_CHANNEL


@dataclass(frozen=True)
class AddingCommit:
    sha: str
    has_channel_trailer: bool


def adding_commit(repo_root: Path | None, path: Path) -> AddingCommit:
    """The commit that added the file, and whether it is a real pane write (channel trailer, valid tag, CLI subject)."""
    if repo_root is None:
        return AddingCommit("", False)
    try:
        trailer_fields = TRAILER_FIELD_SEPARATOR.join(f"%(trailers:key={key},valueonly,separator=%x2C)" for key in (CHANNEL_TRAILER_KEY, REC_TAG_TRAILER_KEY))
        output = run_git(repo_root, "log", "--diff-filter=A", "-1", f"--format=%H{TRAILER_FIELD_SEPARATOR}%s{TRAILER_FIELD_SEPARATOR}{trailer_fields}", "--", str(path.resolve()))
    except GitFailure:
        return AddingCommit("", False)
    cells = output.strip("\n").split(TRAILER_FIELD_SEPARATOR)
    if len(cells) != len(("sha", "subject", "channel", "rec_tag")):
        return AddingCommit(cells[0], False)
    sha, subject, channel, rec_tag = cells
    return AddingCommit(sha, PANE_CHANNEL in comma_list(channel) and is_pane_commit(subject, rec_tag))


@dataclass(frozen=True)
class OwnerWrittenRecord:
    """A decision or answered note written as the owner, the id the digest shows for it, and its words."""

    record: RecordFile
    kind: str
    shown_id: str
    words: str

    @property
    def recorded_at(self) -> str:
        return str(self.record.fields.get("recorded_at") or "")


def owner_records_in(memory: Memory) -> list[OwnerWrittenRecord]:
    found = [OwnerWrittenRecord(decision, "decision", decision.record_id, decision.section("Decision")) for decision in memory.decisions() if decision.fields.get("decided_by") == OWNER]
    outbox_root = memory.root / "outbox"
    for path in sorted(outbox_root.glob("*/*.answered.md")) if outbox_root.is_dir() else []:
        with suppress(ValueError, json.JSONDecodeError):
            note = read_record(path)
            if note.fields.get("answered_by") == OWNER:
                found.append(OwnerWrittenRecord(note, "answer", str(note.fields.get("question")), note.body))
    return sorted(found, key=lambda written: written.recorded_at)


def owner_record_rows(memory: Memory, day: date) -> list[OwnerRecordRow]:
    """Every record written as the owner since the last digest, with its channel: one row per record, then one per conversation per day, which come last."""
    start = owner_window_start(memory, day)
    try:
        repo_root: Path | None = memory_repo_root(memory.root)
    except (GitFailure, GitNotFound):
        repo_root = None
    rows = []
    listed_commits: set[str] = set()
    covered_ids: set[str] = set()
    for written in owner_records_in(memory):
        recorded_day = iso_day(written.recorded_at[:ISO_DATE_LENGTH])
        if recorded_day is None or not start <= recorded_day <= day:
            continue
        commit = adding_commit(repo_root, written.record.path)
        listed_commits.add(commit.sha)
        covered_ids.update(str(record_id) for record_id in (written.shown_id, written.record.fields.get("question")) if record_id)
        rows.append(OwnerRecordRow(
            table_cell(written.shown_id), written.kind, owner_channel_name(written.record.fields, commit.has_channel_trailer), owner_words_cell(written.words),
            commit.sha[:SHORT_SHA_LENGTH] or EMPTY_TABLE_CELL,
        ))
    pane_rows = pane_write_rows(memory, repo_root, start, day, listed_commits) if repo_root else []
    covered_ids.update(row.record_id for row in pane_rows if row.kind not in (PANE_STEP_KINDS["claim"], CONVERSATION_KIND, COMMENT_KIND) and row.channel == PANE_CHANNEL)
    return [*rows, *(row for row in pane_rows if not is_folded_claim(row, covered_ids))]


def is_folded_claim(row: OwnerRecordRow, covered_ids: set[str]) -> bool:
    """A real pane claim whose question another row already shows is part of that click; a flagged one always shows."""
    return row.kind == PANE_STEP_KINDS["claim"] and row.channel == PANE_CHANNEL and row.record_id in covered_ids


def owner_words_cell(words: str) -> str:
    words_cell = one_line(words)
    if len(words_cell) > OWNER_WORDS_CELL_LENGTH:
        words_cell = words_cell[: OWNER_WORDS_CELL_LENGTH - len(SUBJECT_ELLIPSIS)] + SUBJECT_ELLIPSIS
    return table_cell(words_cell)


def partial_words(memory: Memory, repo_root: Path, commit: PaneCommit) -> str:
    """The owner's words of a partial note: the last line of the question authored by the owner, as that commit left it."""
    for record_path in commit.records:
        with suppress(GitFailure, ValueError):
            repo_path = (memory.root / record_path).resolve().relative_to(repo_root)
            text = run_git(repo_root, "show", f"{commit.sha}:{repo_path}")
            lines = [match.group(2) for match in PARTIAL_LINE_PATTERN.finditer(section_text(text, "Partial answer")) if match.group(1) == OWNER]
            if lines:
                return lines[-1]
    return NONE_GIVEN


def pane_write_rows(memory: Memory, repo_root: Path, start: date, day: date, listed_commits: set[str]) -> list[OwnerRecordRow]:
    """A row for every control-plane commit in the window that wrote no owner decision or answer: partial notes, `ok` verdicts, lone claims,
    status writes and comments.
    The turns of one conversation on one day, which can be dozens, are one row: its turns counted, and its last commit."""
    window = (f"--since={start.isoformat()}T00:00:00Z", f"--until={(day + timedelta(days=1)).isoformat()}T00:00:00Z", "HEAD")
    rows = []
    turns_by_conversation: dict[tuple[str, str], list[PaneCommit]] = {}  # (conversation file, UTC day) -> its turns, oldest first
    for commit in pane_commits(repo_root, *window):
        if commit.sha in listed_commits:
            continue
        label = PANE_COMMIT_LABEL.match(commit.subject)
        record_id, kind = (label.group(1), PANE_STEP_KINDS[label.group(2)]) if label else (commit.sha[:SHORT_SHA_LENGTH], UNKNOWN_PANE_KIND)
        if commit.is_pane_write and kind == CONVERSATION_KIND:
            conversation = (conversation_file_of(memory, repo_root, commit), datetime.fromisoformat(commit.committed_at).astimezone(UTC).date().isoformat())
            turns_by_conversation.setdefault(conversation, []).append(commit)
        elif commit.is_pane_write:
            rows.append(OwnerRecordRow(table_cell(record_id), kind, PANE_CHANNEL, owner_words_cell(pane_write_words(memory, repo_root, commit, kind)), commit.sha[:SHORT_SHA_LENGTH]))
        else:
            rows.append(OwnerRecordRow(table_cell(record_id), kind, FLAGGED_OTHER_CHANNEL, owner_words_cell(commit.subject), commit.sha[:SHORT_SHA_LENGTH]))
    return [*rows, *(conversation_row(repo_root, conversation[0], turns) for conversation, turns in turns_by_conversation.items())]


def conversation_row(repo_root: Path, conversation_file: str, turns: list[PaneCommit]) -> OwnerRecordRow:
    """One conversation's row for one day: its turns counted, its title as the file holds it (a commit subject cuts a long one), its last commit."""
    last_turn = turns[-1]
    record_id = PANE_COMMIT_LABEL.match(last_turn.subject).group(1)  # the pane wrote this subject, and the caller matched it
    title = record_id
    with suppress(GitFailure, ValueError):
        committed = run_git(repo_root, "show", f"{last_turn.sha}:{conversation_file}")
        title = str(parse_record_text(Path(conversation_file), committed).fields.get("title") or record_id)
    words = owner_words_cell(CONVERSATION_ROW_WORDS.format(turns=len(turns), title=title))
    return OwnerRecordRow(table_cell(record_id), CONVERSATION_KIND, PANE_CHANNEL, words, last_turn.sha[:SHORT_SHA_LENGTH])


def conversation_file_of(memory: Memory, repo_root: Path, commit: PaneCommit) -> str:
    """The conversation file a turn's commit wrote, which names its conversation: the commit's `Record:` trailer holds the
    record's id, and a record can hold two conversations on one day."""
    folder = (memory.root / CONVERSATIONS_FOLDER).resolve().relative_to(repo_root)
    written = run_git(repo_root, "diff-tree", "--no-commit-id", "--name-only", "-r", "-z", commit.sha, "--", f"{folder}/").split("\0")[0]
    return written or commit.sha


def pane_write_words(memory: Memory, repo_root: Path, commit: PaneCommit, kind: str) -> str:
    if kind == PANE_STEP_KINDS["answer"]:
        return partial_words(memory, repo_root, commit)
    if kind == PANE_STEP_KINDS["verdict"]:
        return OK_VERDICT
    if kind == PANE_STEP_KINDS["claim"]:
        return CLAIM_WORDS
    return commit.subject


def build_digest(memory: Memory, day: date, args: argparse.Namespace) -> RecordWrite:
    path = digest_path(memory, day)
    existing = parse_digest(day, path.read_text()) if path.exists() else None
    relative = memory.relative(path)
    if existing and existing.malformed:
        raise refuse(
            f"{relative} has a malformed table row ({existing.malformed[0].description()}); a rebuild would drop it. "
            f"Run harness doctor, restore the row from git (git -C {memory.root} log -p -- {relative}), then build again"
        )
    summary = args.bottom_line or (existing.summary if existing else None)
    digest = Digest(day, merged_decision_rows(memory, existing), open_escalation_rows(memory), owner_records=owner_record_rows(memory, day), summary=summary)
    pending_count = sum(not row.verdict for row in digest.decisions)
    commit = CommitDetails(
        owner=HELM_MODULE, record_label=f"digest {day.isoformat()}", summary=f"{pending_count} pending, {len(digest.escalations)} open escalations", record_path=relative,
        modules=[HELM_MODULE], author=default_author(), attribution=attribution_text(DEFAULT_PROVENANCE), reason=reason_text(args.why, DIGEST_REASON),
    )
    return RecordWrite(relative, [FileChange(path, render_digest(digest, confirmed_unchanged_lines(memory, digest)))], commit, relative)


def parse_verdict(decision_id: str, words: list[str]) -> Verdict:
    raw_verdict = " ".join(words).strip()
    if raw_verdict == OK_VERDICT:
        return Verdict(OK_VERDICT)
    word, colon, text = raw_verdict.partition(":")
    kind = VERDICT_KINDS.get(word.strip()) if colon else None
    if kind is None:
        raise refuse(f"a verdict is {VERDICT_FORMS} (STANDARD §6.7); a question for Helm is not a verdict, so ask it in chat. Use: harness verdict {decision_id} {OK_VERDICT}")
    if not text.strip():
        raise refuse(f'{word.strip()}: needs {kind.needs}, which becomes the new D-T: harness verdict {decision_id} "{word.strip()}: {kind.placeholder}"')
    return Verdict(word.strip(), one_line(text))


def require_pending_decision(memory: Memory, decision_id: str) -> RecordFile:
    decision = memory.decision(decision_id)
    if decision is None:
        raise refuse(f"unknown decision {decision_id}; the decisions that wait for a verdict are listed in digest/<date>.md by harness digest build")
    status = decision.fields.get("status")
    if status != "pending-review":
        module = (decision.fields.get("modules") or ["<module>"])[0]
        raise refuse(
            f"{decision_id} is {status}, not pending-review; a verdict applies only to a pending-review decision (STANDARD §7). "
            f"To replace it, {OWNER_NAME} runs harness decide {module} --supersedes {decision_id} --decided-by {OWNER} --statement …"
        )
    return decision


@dataclass
class OpenDigestRow:
    """The newest digest that lists a decision with an empty Verdict cell, and that row."""

    digest: Digest
    row: DigestDecisionRow


def newest_open_row(memory: Memory, decision_id: str) -> OpenDigestRow:
    for digest in reversed(read_digests(memory)):
        for row in digest.decisions:
            if row.decision_id == decision_id and not row.verdict:
                return OpenDigestRow(digest, row)
    raise refuse(f"no digest file lists {decision_id} with an empty Verdict cell; run harness digest build first")


def confirmed_decision_write(memory: Memory, decision: RecordFile, args: argparse.Namespace) -> RecordWrite:
    """`ok`: pending-review → active, in the decision file and its INDEX row (STANDARD §7)."""
    decision.fields["status"] = "active"
    decisions = {record.record_id: record for record in memory.decisions()}
    decisions[decision.record_id] = decision
    modules = decision.fields.get("modules") or [HELM_MODULE]
    changes = [FileChange(decision.path, decision.render()), FileChange(memory.decisions_dir / "INDEX.md", render_decisions_index(list(decisions.values())))]
    commit = CommitDetails(
        owner=modules[0], record_label=f"{decision.record_id} verdict", summary=f"{OK_VERDICT}: {one_line(decision.section('Decision'))}", record_path=memory.relative(decision.path),
        modules=modules, author=default_author(), attribution=attribution_text(answer_provenance(OWNER), decided_by=OWNER), reason=reason_text(args.why, VERDICT_REASON), source=args.source,
    )
    return RecordWrite(decision.record_id, changes, commit, f"{decision.record_id}: {OK_VERDICT}")


@dataclass
class Release:
    """The files a verdict writes to settle the questions held on a decision, and those questions."""

    changes: list[FileChange]
    question_ids: list[str]


@dataclass(frozen=True)
class HeldAnswer:
    """How a verdict answers one held question: the decision it rests on, who answered, and the note text."""

    decision_id: str
    answered_by: str
    text: str
    question_provenance: str


def answered_hold_changes(memory: Memory, question: RecordFile, held_answer: HeldAnswer, args: argparse.Namespace) -> list[FileChange]:
    """`<Q>.answered.md` for the team, and the question archived without its hold fields."""
    team = str(question.fields.get("from"))
    fields = revised_fields(question.fields, held_answer.question_provenance, args.why)
    for hold_field in (LEAD_ANSWER_FIELD, HELD_UNTIL_FIELD):
        fields.pop(hold_field, None)
    fields["status"] = "answered"
    note_fields = envelope(None, answer_provenance(held_answer.answered_by), args.why, args.source)
    note_fields.update({
        "question": question.record_id, "decision": held_answer.decision_id, "status": "answered", "answered_by": held_answer.answered_by, "answered_at": fields["recorded_at"],
    })
    refuse_invalid("answered", note_fields, f"{question.record_id}.answered.md")
    return [
        FileChange(memory.outbox_dir(team) / f"{question.record_id}.answered.md", render_record(note_fields, f"{held_answer.text}\n"), new_record=True),
        FileChange(memory.archive_dir / f"{question.record_id}.md", render_record(fields, question.body), new_record=True),
        FileChange(question.path, None),
    ]


def released_holds(memory: Memory, decision: RecordFile, digest_file: str, args: argparse.Namespace) -> Release:
    """The owner's ok answers each question held on the decision; `<Q>.answered.md` is the release note the team acts on."""
    changes: list[FileChange] = []
    released_ids: list[str] = []
    for question in held_defaults(memory, decision.record_id):
        team = str(question.fields.get("from"))
        held_path = memory.outbox_dir(team) / f"{question.record_id}.{HELD_STATUS}.md"
        held_note = read_record(held_path) if held_path.exists() else None
        answer = held_note.body.replace(HELD_NOTE_LINE, "").strip() if held_note else one_line(decision.section("Decision"))
        answered_by = str(held_note.fields.get("answered_by") if held_note else decision.fields.get("decided_by"))
        release_line = f"Released by {OWNER_NAME}'s digest ok on {decision.record_id} ({digest_file}): act on it now."
        changes.extend(answered_hold_changes(memory, question, HeldAnswer(decision.record_id, answered_by, f"{answer}\n\n{release_line}", DEFAULT_PROVENANCE), args))
        released_ids.append(question.record_id)
    return Release(changes, released_ids)


def corrected_holds(memory: Memory, old: RecordFile, new_decision_id: str, verdict: Verdict, args: argparse.Namespace) -> Release:
    """A `no` or `clarify` on a held default answers each question held on it with the owner's new D-T, in the owner's words (STANDARD §6.7)."""
    changes: list[FileChange] = []
    answered_ids: list[str] = []
    owner_provenance = answer_provenance(OWNER)
    for question in held_defaults(memory, old.record_id):
        changes.extend(answered_hold_changes(memory, question, HeldAnswer(new_decision_id, OWNER, str(verdict.text), owner_provenance), args))
        answered_ids.append(question.record_id)
    return Release(changes, answered_ids)


@dataclass(frozen=True)
class CorrectionFields:
    """The category and revisit_when of the owner's new D-T: the old decision's, or the flag that fills a missing one."""

    category: str
    revisit_when: str | None


def ok_takes_no(flags: list[str]) -> str:
    """`verdict ok` writes no new decision, so a flag meant for one is refused and not silently dropped."""
    return f"`{OK_VERDICT}` writes no new decision, so it takes no {' or '.join(flags)}"


def refuse_flags_on_ok(decision_id: str, args: argparse.Namespace) -> None:
    if args.category or args.revisit_when:
        raise refuse(f"{ok_takes_no(['--category', '--revisit-when'])}; a category changes only with harness recategorise {decision_id} --category <c>")


def corrected_category(old: RecordFile, form: str, args: argparse.Namespace) -> str:
    """A verdict fills a missing category and never changes one (a recategorisation has its own approvals)."""
    decision_id, old_category = old.record_id, old.fields.get("category")
    if old_category and args.category:
        raise refuse(f"{decision_id} already has category {old_category}; a verdict is not a recategorisation: drop --category, or use harness recategorise {decision_id} --category {args.category}")
    category = old_category or args.category
    if not category:
        raise refuse(f"{decision_id} has no category, so the new D-T needs one: {form} --category <c> (one of {', '.join(CATEGORIES)})")
    return category


def corrected_revisit_when(old: RecordFile, category: str, form: str, args: argparse.Namespace) -> str | None:
    """A risk-accepted D-T needs revisit_when (STANDARD §6.1); a verdict fills a missing one and never changes one."""
    decision_id, old_revisit = old.record_id, old.fields.get("revisit_when")
    if category != RISK_ACCEPTED_CATEGORY:
        if args.revisit_when:
            raise refuse(f"--revisit-when fills a missing revisit_when of a risk-accepted decision only; {decision_id} is {category}: drop --revisit-when")
        return old_revisit
    if old_revisit and args.revisit_when:
        raise refuse(f"{decision_id} already has revisit_when; the new D-T keeps it: drop --revisit-when")
    if not (old_revisit or args.revisit_when):
        raise refuse(f"{decision_id} is {RISK_ACCEPTED_CATEGORY} and has no revisit_when, so the new D-T needs one: {form} --revisit-when <condition>")
    return old_revisit or args.revisit_when


def correction_fields(old: RecordFile, verdict: Verdict, args: argparse.Namespace) -> CorrectionFields:
    form = f'harness verdict {old.record_id} "{verdict.word}: …"'
    category = corrected_category(old, form, args)
    return CorrectionFields(category, corrected_revisit_when(old, category, form, args))


def correction_arguments(old: RecordFile, verdict: Verdict, digest_file: str, args: argparse.Namespace) -> argparse.Namespace:
    """The `decide` call a `no` or `clarify` stands for, parsed by decide's own parser: the owner's D-T that revokes or supersedes the old decision."""
    fields = old.fields
    corrected = correction_fields(old, verdict, args)
    relation = "--revokes" if VERDICT_KINDS[verdict.word].change == "revoked" else "--supersedes"
    zone_tags = [tag for tag in normalised_tag_list(fields.get("tags")) if tag.startswith(ZONE_TAG_PREFIX)]
    optional_values = {
        "--question": fields.get("question"),
        "--scope": fields.get("scope"),
        "--tags": ",".join(zone_tags),
        "--revisit-when": corrected.revisit_when,
        "--why": args.why,
        "--bottom-line": args.bottom_line,
    }
    decide_argv = [
        "decide", ",".join(fields.get("modules") or [HELM_MODULE]), f"--statement={verdict.text}", f"--decided-by={OWNER}", f"--category={corrected.category}",
        f"{relation}={old.record_id}", f"--context={OWNER_NAME}'s digest verdict `{verdict.word}` on {old.record_id} ({digest_file}).", f"--source={args.source}",
        *(f"{flag}={value}" for flag, value in optional_values.items() if value),
    ]
    return build_parser().parse_args(decide_argv)


def build_verdict(memory: Memory, decision_id: str, words: list[str], args: argparse.Namespace) -> RecordWrite:
    verdict = parse_verdict(decision_id, words)
    decision = require_pending_decision(memory, decision_id)
    open_row = newest_open_row(memory, decision_id)
    open_row.row.verdict = table_cell(verdict.cell)
    digest = open_row.digest
    path = digest_path(memory, digest.day)
    if verdict.word == OK_VERDICT:
        refuse_flags_on_ok(decision_id, args)
        record_write = confirmed_decision_write(memory, decision, args)
        release = released_holds(memory, decision, memory.relative(path), args)
        if release.question_ids:
            record_write.changes.extend(release.changes)
            record_write.printed += f"; released {', '.join(release.question_ids)}"
            record_write.commit.extra_trailers.append(f"Released: {', '.join(release.question_ids)}")
    else:
        record_write = build_decision(memory, decision.fields.get("modules") or [HELM_MODULE], correction_arguments(decision, verdict, memory.relative(path), args))
        record_write.printed = f"{decision_id}: {VERDICT_KINDS[verdict.word].change} by {record_write.record_id}"
        answered = corrected_holds(memory, decision, record_write.record_id, verdict, args)
        if answered.question_ids:
            record_write.changes.extend(answered.changes)
            record_write.printed += f"; answered {', '.join(answered.question_ids)} with {record_write.record_id}"
            record_write.commit.extra_trailers.append(f"Answered: {', '.join(answered.question_ids)}")
    record_write.changes.append(FileChange(path, render_digest(digest, confirmed_unchanged_lines(memory, digest))))
    record_write.commit.extra_trailers.append(f"Verdict: {decision_id} {verdict.word} ({memory.relative(path)})")
    return record_write


def run_digest_show(memory: Memory, args: argparse.Namespace) -> str:
    """The view as the Control Plane reads it, or, without --json, the lines a person reads first. Writes nothing."""
    # The view's models need pydantic, which the CLI starts without, so it is imported only here.
    from harness_core.digest_day import digest_day_view

    day = digest_day(args.date)
    try:
        view = digest_day_view(memory, day)
    except (GitFailure, GitNotFound, OSError, ValueError) as failure:
        raise refuse(f"the digest of {day} cannot be shown ({one_line(str(failure))}); try again, and run harness doctor if it stays") from None
    if args.json:
        return json.dumps(view.model_dump(mode="json"), ensure_ascii=False)
    waiting = [f"waits for you: {decision.id} · {decision.line}" for decision in view.waiting]
    return "\n".join(filter(None, [view.title, view.summary, *waiting]))


# ---------------------------------------------------------------- recommendation tags (rec-tag-v1)


@dataclass(frozen=True)
class GoverningTag:
    """The record and section an owner write binds to, and that section's tag."""

    bound_id: str
    section_name: str
    section: str
    tag: str

    def named_with(self, question_id: str) -> str:
        """`E-nnnn / Q-…` when an escalation binds the question, else the question id alone."""
        return question_id if self.bound_id == question_id else f"{self.bound_id} / {question_id}"


def without_frontmatter(text: str) -> str:
    if not text.startswith(FRONTMATTER_FENCE):
        return text
    _, separator, body = text[len(FRONTMATTER_FENCE):].partition(f"\n{FRONTMATTER_FENCE}")
    return body if separator else text


def section_of(text: str, name: str) -> str:
    """The raw text under `## <name>` up to the next `## ` heading, front matter ignored; empty when there is none."""
    match = re.search(rf"^## {re.escape(name)}[^\n]*\n(.*?)(?=^## |\Z)", without_frontmatter(text), re.DOTALL | re.MULTILINE)
    return match.group(1) if match else ""


def tagged_text(section: str) -> str:
    """Exactly the text the tag covers; an owner statement quotes this."""
    normalised = HTML_COMMENT.sub("", section.replace("\r\n", "\n"))
    return ASCII_WHITESPACE_RUN.sub(" ", unicodedata.normalize("NFC", normalised)).strip()


def rec_tag_of(section: str) -> str:
    normalised = tagged_text(section)
    if not normalised:
        return REC_TAG_NONE
    return REC_TAG_PREFIX + hashlib.sha256(normalised.encode("utf-8")).hexdigest()[:REC_TAG_HEX_LENGTH]


def own_section_name(record_id: str) -> str:
    if record_id.startswith("E-"):
        return ESCALATION_TAG_SECTION
    if record_id.startswith("D-"):
        return DECISION_TAG_SECTION
    return QUESTION_TAG_SECTION


def tag_of_record(record: RecordFile) -> GoverningTag:
    """The tag of a record's own section, read from the raw file (the scrubbed copy a page shows would differ)."""
    name = own_section_name(record.record_id)
    section = section_of(record.path.read_text(encoding="utf-8"), name)
    return GoverningTag(record.record_id, name, tagged_text(section), rec_tag_of(section))


def open_escalation(memory: Memory, question_id: str) -> RecordFile | None:
    return next(
        (escalation for escalation in memory.records_in(memory.escalations_dir, "E-") if escalation.fields.get("question") == question_id and escalation.fields.get("status") == "open"),
        None,
    )


def governing_tag(memory: Memory, record: RecordFile) -> GoverningTag:
    """An escalated question binds to its open escalation's Recommendation; anything else to its own section."""
    if QUESTION_ID_PATTERN.fullmatch(record.record_id):
        escalation = open_escalation(memory, record.record_id)
        if escalation is not None:
            return tag_of_record(escalation)
    return tag_of_record(record)


def find_tagged_record(memory: Memory, record_id: str) -> RecordFile | None:
    """A question (wherever it sits), escalation or decision by its exact id, or None."""
    finders = (memory.question, memory.escalation, memory.decision)
    for id_pattern, find in zip(TAGGED_RECORD_ID_PATTERNS, finders, strict=True):
        if id_pattern.fullmatch(record_id):
            return find(record_id)
    return None


def tagged_record(memory: Memory, record_id: str) -> RecordFile:
    """A question, escalation or decision by its exact id."""
    record = find_tagged_record(memory, record_id)
    if record is None:
        raise refuse(f"unknown record {record_id!r}; rectag takes an existing Q-…, E-… or D-… id")
    return record


# ---------------------------------------------------------------- the owner key and proof


def env_file_value(text: str, name: str) -> str | None:
    """The value of `name` in a .env text: optional `export`, optional matching quotes (no escapes, no interpolation); the last line wins."""
    value: str | None = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        line = ENV_EXPORT_PREFIX.sub("", line, count=1) if ENV_EXPORT_PREFIX.match(line) else line
        key, separator, raw_value = line.partition("=")
        if separator and key.strip() == name:
            value = env_file_text(raw_value.strip())
    return value


def env_file_text(raw_value: str) -> str:
    if raw_value[:1] in ENV_QUOTES:
        closing = raw_value.find(raw_value[0], 1)
        if closing > 0:
            return raw_value[1:closing]
    return raw_value.split(ENV_INLINE_COMMENT, 1)[0].rstrip()


def owner_key(environ: Mapping[str, str], env_path: Path) -> bytes | None:
    """The key from the OS environment (even when empty), else from the .env file; under OWNER_KEY_MIN_BYTES means no key."""
    if OWNER_KEY_NAME in environ:
        value: str | None = environ[OWNER_KEY_NAME]
    else:
        try:
            value = env_file_value(env_path.read_text(encoding="utf-8"), OWNER_KEY_NAME)
        except (OSError, UnicodeDecodeError):
            value = None
    key = value.encode("utf-8") if value is not None else b""
    return key if len(key) >= OWNER_KEY_MIN_BYTES else None


def signed_owner_tokens(tokens: list[str]) -> list[str]:
    return [token for token in tokens if token not in UNSIGNED_OWNER_FLAGS]


@dataclass(frozen=True)
class OwnerProofCheck:
    """HARNESS_OWNER_PROOF for one owner call: made with the key, for these arguments, within the time window."""

    key: bytes | None
    now: int

    def expected_mac(self, stamp: int, tokens: list[str]) -> str:
        cli_key = hmac.new(self.key or b"", CLI_PROOF_LABEL, hashlib.sha256).digest()
        canonical = json.dumps([stamp, signed_owner_tokens(tokens)], ensure_ascii=True, separators=(",", ":")).encode("ascii")
        return hmac.new(cli_key, canonical, hashlib.sha256).hexdigest()

    def problem(self, proof: str | None, tokens: list[str]) -> str | None:
        if not proof:
            return f"owner proof missing: {OWNER_PROOF_ENV} is not set; only the control plane, holding the key, runs harness owner"
        if self.key is None:
            return f"owner key missing or shorter than {OWNER_KEY_MIN_BYTES} bytes ({OWNER_KEY_NAME}); owner writes are off"
        match = OWNER_PROOF_PATTERN.fullmatch(proof)
        if match is None:
            return "owner proof malformed"
        stamp = int(match.group(1))
        if not self.now - PROOF_MAX_AGE_SECONDS <= stamp <= self.now + PROOF_MAX_AHEAD_SECONDS:
            return "owner proof expired or from the future"
        if not hmac.compare_digest(self.expected_mac(stamp, tokens), match.group(2)):
            return "owner proof does not match this call"
        return None


# ---------------------------------------------------------------- the control-plane channel


@dataclass(frozen=True)
class OwnerChannel:
    """While set, every record says `recorded_by: control-pane` and every commit carries the channel and tag trailers."""

    rec_tag: str

    def trailers(self) -> list[str]:
        return [f"{CHANNEL_TRAILER_KEY}: {PANE_CHANNEL}", f"{REC_TAG_TRAILER_KEY}: {self.rec_tag}"]


OWNER_CHANNEL: ContextVar[OwnerChannel | None] = ContextVar("owner_channel", default=None)


def owner_channel_trailers() -> list[str]:
    channel = OWNER_CHANNEL.get()
    return channel.trailers() if channel else []


@contextmanager
def owner_channel(channel: OwnerChannel) -> Iterator[None]:
    token = OWNER_CHANNEL.set(channel)
    try:
        yield
    finally:
        OWNER_CHANNEL.reset(token)


# ---------------------------------------------------------------- harness owner answer | verdict


class TagChanged(SystemExit):
    """A refusal because the bound text changed after the page showed it; it carries the current tag for the page."""

    def __init__(self, bound: GoverningTag, seen_tag: str) -> None:
        super().__init__(f"refused: {bound.bound_id} changed after the page showed it: you saw {seen_tag}; it is now {bound.tag}. Reload and read it again")
        self.current_tag = bound.tag


class OwnerStopped(Exception):
    """A step's commit failed; its files are restored, so git holds exactly the earlier steps (`CommitMayHaveLanded` is the exception)."""


class CommitMayHaveLanded(OwnerStopped):
    """A step's commit failed after the memory's HEAD moved, so the write may stand and its files are kept."""


class PlannedFileChanged(OwnerStopped):
    """A guarded write found a file changed since it was planned: another writer was in it, and nothing was written."""


@dataclass(frozen=True)
class OwnerRequest:
    """One validated `harness owner` call."""

    kind: str
    record_id: str
    choice: str
    rec_tag: str
    words: str
    dry_run: bool


@dataclass(frozen=True)
class OwnerStep:
    """One write of an owner call; `files` is None when the build itself can list them in a dry run."""

    label: str
    build: Callable[[], RecordWrite]
    files: list[str] | None = None
    planned_from: dict[Path, str | None] | None = None  # a guarded write: the text each file had when it was planned, None for a file not there yet


@dataclass(frozen=True)
class OwnerRecord:
    step: str
    record_id: str
    commit: str


@dataclass(frozen=True)
class OwnerPreview:
    statement: str
    answer: str
    files: list[str]
    source: str


@dataclass
class OwnerPlan:
    """What a preflight decided: the steps in order, the text the owner will see, and the questions a verdict settles."""

    steps: list[OwnerStep]
    statement: str
    answer: str
    source: str
    echo_subject: str
    decision_id: str | None = None
    released: list[str] = field(default_factory=list)
    answered: list[str] = field(default_factory=list)


@dataclass
class OwnerResult:
    """What one owner call did, printed as one JSON object for the control plane."""

    status: str
    rec_tag: str = ""
    records: list[OwnerRecord] = field(default_factory=list)
    released: list[str] = field(default_factory=list)
    answered: list[str] = field(default_factory=list)
    echo: str = ""
    reason: str = ""
    current_rec_tag: str = ""
    preview: OwnerPreview | None = None
    current_status: str = ""
    refusal: str = ""

    @property
    def exit_code(self) -> int:
        return OWNER_EXIT_CODES[self.status]

    def as_json(self) -> str:
        return json.dumps({
            "status": self.status,
            "records": [{"step": record.step, "id": record.record_id, "commit": record.commit} for record in self.records],
            "commits": [record.commit for record in self.records if record.commit],
            "released": self.released,
            "answered": self.answered,
            "echo": self.echo,
            "reason": self.reason,
            "rec_tag": self.rec_tag,
            "current_rec_tag": self.current_rec_tag,
            "current_status": self.current_status,
            "refusal": self.refusal,
            "preview": None if self.preview is None else {"statement": self.preview.statement, "answer": self.preview.answer, "files": self.preview.files, "source": self.preview.source},
        }, ensure_ascii=False)


def owner_request(args: argparse.Namespace) -> OwnerRequest:
    """Everything that needs no record: the id form, the tag form and the word rules."""
    kind = args.owner_action
    choice = args.mode if kind == "answer" else args.verdict
    record_id = args.question if kind == "answer" else args.decision
    id_pattern, id_form = (QUESTION_ID_PATTERN, "Q-<team>-nnnn") if kind == "answer" else (DECISION_ID_PATTERN, "D-…")
    if not id_pattern.fullmatch(record_id):
        raise refuse(f"owner {kind} takes a {id_form} id, not {record_id!r}")
    if not REC_TAG_PATTERN.fullmatch(args.rec_tag):
        raise refuse(f"--rec-tag {args.rec_tag!r} is not rec:<{REC_TAG_HEX_LENGTH} hex>" + ("; rec:none binds nothing" if args.rec_tag == REC_TAG_NONE else ""))
    words = args.words.strip()
    if choice in WORDLESS_CHOICES and words:
        raise refuse(f"{choice} takes no words; use the answer or partial mode, or no:/clarify:, to say something")
    if choice not in WORDLESS_CHOICES and not words:
        raise refuse(f"{choice} needs words: --words=<{OWNER_NAME}'s text>")
    if len(words) > MAX_OWNER_WORDS:
        raise refuse(f"the words are {len(words)} characters; at most {MAX_OWNER_WORDS}")
    return OwnerRequest(kind, record_id, choice, args.rec_tag, words, args.dry_run)


def owner_arguments(*argv: str) -> argparse.Namespace:
    """An existing command's arguments, parsed by its own parser, so every guard of that command still runs."""
    return build_parser().parse_args(list(argv))


def refuse_changed_tag(bound: GoverningTag, seen_tag: str) -> None:
    if bound.tag != seen_tag:
        raise TagChanged(bound, seen_tag)


def pane_decision_for(memory: Memory, question: RecordFile, rec_tag: str) -> RecordFile | None:
    """A D-T this channel already wrote for the question when an earlier run stopped before its answer."""
    if answered_note(memory, question.record_id) is not None:
        return None
    return next((
        decision for decision in memory.decisions()
        if decision.fields.get("question") == question.record_id and decision.fields.get("decided_by") == OWNER and decision.fields.get("status") == "active"
        and decision.fields.get("recorded_by") == PANE_RECORDER and str(decision.fields.get("source") or "").endswith(f"; {rec_tag}")
    ), None)


def resumed_bound_tag(memory: Memory, question: RecordFile, decision: RecordFile) -> GoverningTag:
    """The text the stopped run bound to: the escalation its D-T closed, or the question itself."""
    closed = next((escalation for escalation in memory.records_in(memory.escalations_dir, "E-") if escalation.fields.get("decision") == decision.record_id), None)
    return tag_of_record(closed or question)


def lettered_options(record: RecordFile) -> dict[str, str]:
    """A question's or escalation's lettered options by letter, each on one line with its label, as a decision carries them."""
    section_name = OPTION_SECTIONS.get(record.record_id[0])
    if section_name is None:
        return {}
    section = HTML_COMMENT.sub("", record.section(section_name))  # a commented-out option is no option
    return {bullet.group(1): unmarked_option(bullet.group(0)) for bullet in OPTION_BULLET.finditer(section)}


class LabelledOption(NamedTuple):
    """A choice's option letter, when it starts with one, and its own words."""

    letter: str | None
    words: str


def unmarked_option(text: str) -> str:
    """An option on one line, without its bullet or the bold around its label, as a decision carries it."""
    unmarked = text.strip().removeprefix("- ")
    if unmarked.startswith(BOLD_MARKER):
        unmarked = unmarked.removeprefix(BOLD_MARKER).replace(BOLD_MARKER, "", 1)
    return one_line(unmarked)


def labelled_option(text: str) -> LabelledOption:
    unmarked = unmarked_option(text)
    label = OPTION_LABEL.match(unmarked)
    return LabelledOption(label.group(1), unmarked[label.end():]) if label else LabelledOption(None, unmarked)


NO_OPTION = LabelledOption(None, "")


def owner_bottom_line(request: OwnerRequest, chosen: LabelledOption = NO_OPTION) -> str:
    """The pane sends no bottom line, so the owner's D-T gets one made from what he chose: his choice is the verdict.
    `chosen` is what he approved or picked by letter; the letter goes into the lead, so fitting never leaves a bare "chose A." behind."""
    if request.choice == "approve":
        lead, words = APPROVED_OPTION_LEAD if chosen.letter else APPROVED_LEAD, chosen.words
    elif chosen.letter:
        lead, words = CHOSEN_OPTION_LEAD, chosen.words
    else:
        lead, words = OWN_WORDS_LEADS[request.choice], request.words
    return fitted_short_text(lead.format(owner=OWNER_NAME, letter=chosen.letter), words, BOTTOM_LINE_RULE)


def chosen_option(memory: Memory, request: OwnerRequest, question_id: str, bound: GoverningTag) -> str:
    """The option a lone-letter answer names, from the record the answer binds to; "" for any other answer. Besides the tagged text, it is all an owner statement carries into a D-T."""
    if request.choice != "answer" or len(request.words) != 1 or not request.words.isalpha():
        return ""
    option_key = request.words.upper()
    options = lettered_options(tagged_record(memory, bound.bound_id))
    if option_key in options:
        return options[option_key]
    offered = f"it offers {', '.join(options)}: answer with one of those letters, or in words" if options else "it offers no lettered option: answer in words"
    raise refuse(f"the letter {request.words} names no option of {bound.named_with(question_id)}; {offered}")


def approved_choice(memory: Memory, bound: GoverningTag) -> LabelledOption:
    """What `approve` approved. A recommendation that opens with an option's letter often gives only a reason, so that
    option's own text goes before it; any other opening names no option, and the recommendation stands whole."""
    recommendation = labelled_option(bound.section)
    options = lettered_options(tagged_record(memory, bound.bound_id))
    if recommendation.letter not in options:
        return LabelledOption(None, unmarked_option(bound.section))
    option_words = labelled_option(options[recommendation.letter]).words
    return LabelledOption(recommendation.letter, f"{with_sentence_end(option_words)} {recommendation.words}")


def owner_statement(request: OwnerRequest, question_id: str, bound: GoverningTag, option: str = "") -> str:
    named = bound.named_with(question_id)
    if request.choice == "approve":
        return f"ok → answers {named} ({request.rec_tag}): {bound.section}"
    return f"{request.words} → answers {named} ({request.rec_tag})" + (f": {option}" if option else "")


def refuse_held_question(question: RecordFile) -> None:
    if question.fields.get(HELD_UNTIL_FIELD):
        held_by = question.fields.get(LEAD_ANSWER_FIELD)
        raise refuse(f"{question.record_id} holds the default {held_by} until {OWNER_NAME}'s ok; it takes a verdict on {held_by}, not an answer: owner verdict {held_by}")


def require_open_question(memory: Memory, question_id: str) -> RecordFile:
    question = memory.question(question_id)
    if question is None:
        raise refuse(f"unknown question {question_id}")
    if question.path.parent == memory.archive_dir or question.fields.get("status") not in OPEN_QUESTION_STATUSES:
        raise refuse(f"{question_id} is already answered")
    return question


def claim_step(memory: Memory, question: RecordFile) -> list[OwnerStep]:
    if question.path.parent != memory.inbox_dir:
        return []
    claimed = memory.processing_dir / question.path.name
    return [OwnerStep("claim", lambda: build_question_claim(memory, question.record_id, owner_arguments("claim", question.record_id, f"--why={PANE_WHY}")), [memory.relative(question.path), memory.relative(claimed)])]


def plan_owner_partial(memory: Memory, request: OwnerRequest, question: RecordFile, source: str) -> list[OwnerStep]:
    stays = is_escalated(memory, question) or question.fields.get(LEAD_ANSWER_FIELD)
    claimed = memory.relative(memory.processing_dir / question.path.name)
    files = [claimed] if stays else [claimed, memory.relative(memory.inbox_dir / question.path.name)]
    partial = owner_arguments("answer", question.record_id, f"--answer={request.words}", f"--answered-by={OWNER}", "--partial", f"--source={source}", f"--why={PANE_WHY}")
    return [*claim_step(memory, question), OwnerStep("partial", lambda: build_answer(memory, partial), files)]


def plan_owner_answer(memory: Memory, request: OwnerRequest, source: str) -> OwnerPlan:
    """Every check before the first write: refuse, or return the claim, decide and answer steps still to write."""
    question = require_open_question(memory, request.record_id)
    refuse_held_question(question)
    team = memory.require_module(str(question.fields.get("from")))
    refuse_unauthorised_answer(memory, question, OWNER, team)
    resumed = pane_decision_for(memory, question, request.rec_tag) if request.choice != "partial" else None
    bound = resumed_bound_tag(memory, question, resumed) if resumed else governing_tag(memory, question)
    refuse_changed_tag(bound, request.rec_tag)
    if bound.bound_id != question.record_id and question.path.parent != memory.processing_dir:
        raise refuse(f"{question.record_id} is escalated ({bound.bound_id}) but not in {memory.relative(memory.processing_dir)}/; tell Helm")
    echo_subject = bound.named_with(question.record_id)
    if request.choice == "partial":
        return OwnerPlan(plan_owner_partial(memory, request, question, source), "", request.words, source, echo_subject)
    waiting = waiting_items(memory, question)
    if waiting and waiting.feature.get("status") in OPEN_FEATURE_STATUSES:
        raise refuse(f"{question.record_id} proposes {', '.join(acceptance_ids(waiting.items))}; approve or reject each on the page of {waiting.feature['id']}, and the last one answers the question")
    category = question.fields.get("category")
    if not category:
        raise refuse(f"{question.record_id} has no category, so {OWNER_NAME}'s D-T cannot name one; answer it in Helm's chat")
    option = chosen_option(memory, request, question.record_id, bound)
    statement = owner_statement(request, question.record_id, bound, option)
    if resumed:
        held_statement = one_line(resumed.section("Decision"))
        if held_statement not in {one_line(statement), one_line(owner_statement(request, question.record_id, bound))}:
            raise refuse(f"{resumed.record_id} was written from the control plane for {question.record_id} with other words; tell Helm before answering again")
        statement = held_statement  # the stopped run's statement, as its D-T holds it on one line
    chosen = approved_choice(memory, bound) if request.choice == "approve" else labelled_option(option)
    bottom_line = owner_bottom_line(request, chosen)
    plan = OwnerPlan([], statement, request.words or OK_VERDICT, source, echo_subject, decision_id=resumed.record_id if resumed else None)
    decide = owner_arguments(
        "decide", team, f"--statement={statement}", f"--decided-by={OWNER}", f"--category={category}", f"--question={question.record_id}",
        f"--context={OWNER_NAME}'s own answer in the control plane on {bound.bound_id} ({request.rec_tag}).", f"--source={source}", f"--why={PANE_WHY}",
        f"--bottom-line={bottom_line}",
    )
    first_steps = [] if resumed else [*claim_step(memory, question), OwnerStep("decide", lambda: build_decision(memory, [team], decide))]
    plan.steps = [*first_steps, answer_step(memory, question, team, plan, waiting)]
    return plan


def answer_step(memory: Memory, question: RecordFile, team: str, plan: OwnerPlan, waiting: WaitingItems | None) -> OwnerStep:
    """The last step; it reads the D-T id from the plan, which the decide step (or a stopped earlier run) sets."""

    def answer_write() -> RecordWrite:
        answer = owner_arguments(
            "answer", question.record_id, f"--answer={plan.answer}", f"--answered-by={OWNER}", f"--decision={plan.decision_id}", f"--source={plan.source}", f"--why={PANE_WHY}",
            *(["--approve-items=none"] if waiting else []),  # they still wait only on a done or retired feature, whose page has no buttons
        )
        return build_answer(memory, answer)

    answered_paths = [memory.outbox_dir(team) / f"{question.record_id}.answered.md", memory.archive_dir / question.path.name, memory.processing_dir / question.path.name]
    if waiting:
        answered_paths.append(waiting.roadmap.path)
    return OwnerStep("answer", answer_write, [memory.relative(path) for path in answered_paths])


def plan_owner_verdict(memory: Memory, request: OwnerRequest, source: str) -> OwnerPlan:
    """Every check before a verdict: pending-review, an open digest row, the Decision tag, and a category for no or clarify."""
    decision = require_pending_decision(memory, request.record_id)
    newest_open_row(memory, request.record_id)
    refuse_changed_tag(tag_of_record(decision), request.rec_tag)
    if request.choice != OK_VERDICT and not decision.fields.get("category"):
        raise refuse(f"{request.record_id} has no category; give this verdict in Helm's chat; it needs a category")
    verdict_words = OK_VERDICT if request.choice == OK_VERDICT else f"{request.choice}: {request.words}"
    bottom_line_flags = [] if request.choice == OK_VERDICT else [f"--bottom-line={owner_bottom_line(request)}"]  # `ok` writes no D-T
    verdict = owner_arguments("verdict", request.record_id, verdict_words, f"--source={source}", f"--why={PANE_WHY}", *bottom_line_flags)
    held_ids = [question.record_id for question in held_defaults(memory, request.record_id)]
    plan = OwnerPlan([OwnerStep("verdict", lambda: build_verdict(memory, request.record_id, verdict.words, verdict))], verdict_words if request.choice == OK_VERDICT else request.words, "", source, request.record_id)
    if request.choice == OK_VERDICT:
        plan.released = held_ids
    else:
        plan.answered = held_ids
    return plan


def memory_head(memory: Memory) -> str:
    return run_git(memory_repo_root(memory.root), "rev-parse", "HEAD").strip()


def restore_files(originals: dict[Path, str | None]) -> None:
    for path, text in originals.items():
        if text is None:
            path.unlink(missing_ok=True)
        else:
            replace_file_text(path, text)


def disk_text(path: Path) -> str | None:
    """The file as it is on disk right now, every byte of it, or None when there is none."""
    return read_exact_text(path) if path.exists() else None


def restore_unchanged_files(originals: dict[Path, str | None], applied: dict[Path, str | None]) -> None:
    """Puts back each file a stopped step wrote, unless its text is no longer what the step wrote: another writer changed it since, and that change is theirs."""
    restore_files({path: text for path, text in originals.items() if disk_text(path) == applied[path]})


def memory_head_moved(memory: Memory, head_before: str) -> bool:
    """Whether a commit landed since `head_before`. Git that cannot say counts as moved, so nothing is put back over a commit that may have landed."""
    try:
        return memory_head(memory) != head_before
    except (GitFailure, GitNotFound):
        return True


def last_output_line(output: str) -> str | None:
    """The last line with text in what a git command printed, or None when it printed none."""
    return next((line for line in reversed(output.splitlines()) if line.strip()), None)


def commit_stopped_text(step: OwnerStep, failure: Exception, head_moved: bool) -> str:
    """Why a step's commit failed; a guarded write (a conversation turn, a status) says what git said and that nothing was written,
    or, when the memory's HEAD moved, that it may be written and what to do about it (`HEAD_MOVED_ADVICE`).

    A pre-commit hook ends with its advice, after the findings that come first, so its reason is the hook's last line."""
    if step.planned_from is None:
        return f"the {step.label} commit failed: {failure}"
    if isinstance(failure, CommitOutOfTime):
        return str(failure)
    if isinstance(failure, CommitRefused) and failure.hook_rejected:
        return f"the memory's pre-commit check refused the commit: {last_output_line(failure.output) or failure}; nothing was written"
    if head_moved:
        return f"the {step.label} commit failed: {failure}; the memory's head moved, so {HEAD_MOVED_ADVICE.get(step.label, TURN_HEAD_MOVED_ADVICE)}"
    return f"the {step.label} commit failed: {failure}; nothing was written"


def write_owner_step(memory: Memory, step: OwnerStep) -> OwnerRecord:
    """One step, one commit; a refused commit puts the files back, so a rerun finds git and disk at the last good step.

    A commit that landed after all (git timed out on its way out) owns its files, and a file another writer changed since is theirs: neither is put back."""
    record_write = step.build()
    refuse_hand_edited_roadmap(memory, record_write.changes)
    originals: dict[Path, str | None] = {}
    for change in record_write.changes:
        originals.setdefault(change.path, disk_text(change.path))
    applied = {change.path: change.text for change in record_write.changes}
    head_before = memory_head(memory)
    if step.planned_from is not None and any(disk_text(path) != text for path, text in step.planned_from.items()):
        raise PlannedFileChanged(f"{record_write.record_id} changed while the turn was being written; send it again")
    apply_changes(record_write.changes)
    try:
        commit_files([change.path for change in record_write.changes], record_write.commit.message())
        head_after = memory_head(memory)
    except (GitFailure, GitNotFound) as failure:
        head_moved = memory_head_moved(memory, head_before)
        if not head_moved:
            restore_unchanged_files(originals, applied)
        raise (CommitMayHaveLanded if head_moved else OwnerStopped)(commit_stopped_text(step, failure, head_moved)) from None
    if head_after == head_before:
        restore_unchanged_files(originals, applied)
        raise OwnerStopped(f"the {step.label} step committed nothing")
    return OwnerRecord(step.label, record_write.record_id, head_after)


def owner_preview(memory: Memory, plan: OwnerPlan) -> OwnerPreview:
    files: list[str] = []
    for step in plan.steps:
        step_files = step.files if step.files is not None else [memory.relative(change.path) for change in step.build().changes]
        files.extend(path for path in step_files if path not in files)
    return OwnerPreview(plan.statement, plan.answer, files, plan.source)


def owner_echo(request: OwnerRequest, plan: OwnerPlan, records: list[OwnerRecord]) -> str:
    said = OK_VERDICT if request.choice in WORDLESS_CHOICES else one_line(request.words)
    if request.kind == "verdict" and request.choice != OK_VERDICT:
        said = f"{request.choice}: {said}"
    prefix = f"Recorded via control plane: {plan.echo_subject} ({request.rec_tag}) = '{said}' → "
    if request.choice == "partial":
        return prefix + f"partial note; {request.record_id} stays open"
    if request.kind == "answer":
        return prefix + f"answered by {plan.decision_id}"
    if request.choice == OK_VERDICT:
        return prefix + "active" + (f"; released {', '.join(plan.released)}" if plan.released else "")
    meaning = f"{VERDICT_KINDS[request.choice].change} by {records[-1].record_id}" if records else VERDICT_KINDS[request.choice].change
    return prefix + meaning + (f"; answered {', '.join(plan.answered)}" if plan.answered else "")


def refusal_text(failure: BaseException) -> str:
    return str(failure).removeprefix(REFUSED_PREFIX)


def run_owner(memory: Memory, request: OwnerRequest) -> OwnerResult:
    """Preflight and every write under one memory lock; a failure after the first commit stops with what is in git.

    A preview takes no lock: it writes nothing, so it never waits behind a write, and the write that follows re-plans under the lock."""
    source = f"{PANE_SOURCE_PREFIX}; {utc_now()}; {request.rec_tag}"
    with nullcontext() if request.dry_run else memory.lock(), owner_channel(OwnerChannel(request.rec_tag)):
        plan = plan_owner_answer(memory, request, source) if request.kind == "answer" else plan_owner_verdict(memory, request, source)
        result = OwnerResult("preview", request.rec_tag, released=plan.released, answered=plan.answered)
        if request.dry_run:
            result.preview = owner_preview(memory, plan)
            return result
        for step in plan.steps:
            try:
                written = write_owner_step(memory, step)
            except (OwnerStopped, SystemExit) as failure:
                if not result.records:
                    raise refuse(refusal_text(failure)) from None
                result.status, result.reason = "stopped", f"{refusal_text(failure)}; committed: {', '.join(record.commit for record in result.records)}; run the same call again to finish"
                return result
            result.records.append(written)
            if step.label == "decide":
                plan.decision_id = written.record_id
        result.status, result.echo = "written", owner_echo(request, plan, result.records)
        return result


def refused_owner_result(refusal: SystemExit, rec_tag: str = "", refusal_kind: str = "") -> OwnerResult:
    """A refusal as the page reads it; a status write's own kind and status, when it named them, win over `refusal_kind`."""
    return OwnerResult(
        "refused", rec_tag, reason=refusal_text(refusal), current_rec_tag=getattr(refusal, "current_tag", ""),
        current_status=getattr(refusal, "current_status", ""), refusal=getattr(refusal, "refusal_kind", refusal_kind),
    )


def print_owner_result(result: OwnerResult, as_json: bool) -> int:
    if as_json:
        print(result.as_json())
    elif result.status == "written":
        print(result.echo)
    elif result.status == "preview" and result.preview is not None:
        print(f"preview: {result.preview.statement or result.preview.answer}\nfiles: {', '.join(result.preview.files)}\nsource: {result.preview.source}")
    else:
        print(f"{'refused' if result.status == 'refused' else 'stopped'}: {result.reason}", file=sys.stderr)
    return result.exit_code


def run_owner_command(argv: list[str]) -> int:
    """The proof is checked before the arguments are parsed and before any record is read."""
    as_json = "--json" in argv[1:]
    refusal_kind = OTHER_REFUSAL if argv[1:2] in ([STATUS_ACTION], [COMMENT_KIND], [CHECKLIST_ACTION]) else ""  # answer, verdict and converse carry no kind
    if PROJECT.problem:
        return print_owner_result(OwnerResult("refused", reason=PROJECT.problem, refusal=refusal_kind), as_json)
    check = OwnerProofCheck(owner_key(os.environ, WORKSPACE_ROOT / ENV_FILE_NAME), int(time.time()))
    problem = check.problem(os.environ.get(OWNER_PROOF_ENV), argv[1:])
    for owner_variable in OWNER_VARIABLES:
        os.environ.pop(owner_variable, None)
    if problem:
        return print_owner_result(OwnerResult("refused", reason=problem, refusal=refusal_kind), as_json)
    args = build_parser().parse_args(argv)
    try:
        if args.owner_action == CONVERSE_ACTION:
            converse = converse_request(args)
            return print_owner_result(run_converse(Memory.current(), converse, read_turn_block(converse)), as_json)
        if args.owner_action == STATUS_ACTION:
            return print_owner_result(run_owner_status(Memory.current(), args), as_json)
        if args.owner_action == COMMENT_KIND:
            return print_owner_result(run_owner_comment(Memory.current(), args), as_json)
        if args.owner_action == CHECKLIST_ACTION:
            return print_owner_result(run_owner_checklist(Memory.current(), args), as_json)
        request = owner_request(args)
        return print_owner_result(run_owner(Memory.current(), request), as_json)
    except SystemExit as refusal:
        if not isinstance(refusal.code, str):
            raise
        return print_owner_result(refused_owner_result(refusal, getattr(args, "rec_tag", ""), refusal_kind), as_json)


# ---------------------------------------------------------------- harness owner status


class GuardedWriteRefused(SystemExit):
    """A status, a comment or a checklist click refused with the kind the page chooses its sentence by, and the status or the item's tag the CLI read under its lock."""

    def __init__(self, reason: str, kind: str, current_status: str = "", current_tag: str = "") -> None:
        super().__init__(f"{REFUSED_PREFIX}{reason}")
        self.refusal_kind = kind
        self.current_status = current_status
        self.current_tag = current_tag


def refuse_unknown_status(args: argparse.Namespace) -> None:
    """Both status words are checked before any record is read."""
    for flag, word in (("--to", args.to_status), ("--from", args.from_status)):
        if word not in FEATURE_STATUSES:
            raise refuse(f"{flag} {word!r} is not a feature status; use one of {', '.join(FEATURE_STATUSES)}")


def write_guarded_step(memory: Memory, step: OwnerStep, current_status: str = "") -> OwnerRecord:
    """The write of a status, a comment or a checklist click, with every way it stops told as one refusal: `busy` when another writer was in a file
    it planned (a retry may succeed), `other` for the rest, each with the status the CLI read under its lock, when it read one."""
    try:
        return write_owner_step(memory, step)
    except PlannedFileChanged:
        raise GuardedWriteRefused(BUSY_WRITE.format(paths=", ".join(step.files or []), label=step.label), BUSY_REFUSAL, current_status) from None
    except CommitMayHaveLanded as failure:
        raise GuardedWriteRefused(refusal_text(failure), OTHER_REFUSAL, "") from None  # the status read before the write may be stale now
    except OwnerStopped as failure:
        raise GuardedWriteRefused(refusal_text(failure), OTHER_REFUSAL, current_status) from None
    except (GitFailure, GitNotFound) as failure:
        raise GuardedWriteRefused(GIT_FAILED_WRITE.format(label=step.label, failure=failure), OTHER_REFUSAL, current_status) from None
    except SystemExit as refusal:
        raise GuardedWriteRefused(refusal_text(refusal), OTHER_REFUSAL, current_status) from None


class ShownFeature(NamedTuple):
    """The feature an owner's write names, and its roadmap's text as it was read, which the guarded write compares."""

    module: str
    roadmap: Roadmap
    feature: dict
    planned_text: str | None


def shown_feature(memory: Memory, args: argparse.Namespace) -> ShownFeature:
    module = memory.require_module(args.module)
    roadmap_file = memory.module_dir(module) / ROADMAP_FILE_NAME
    try:
        planned_text = disk_text(roadmap_file)  # read before it is parsed, so a change between the two reads trips the guard
        roadmap = memory.roadmap(module)
    except UnicodeDecodeError as failure:  # a ValueError, not an OSError
        raise GuardedWriteRefused(NOT_TEXT_ROADMAP.format(path=memory.relative(roadmap_file), problem=failure.reason), OTHER_REFUSAL) from None
    except OSError as failure:
        raise GuardedWriteRefused(UNREADABLE_ROADMAP.format(path=memory.relative(roadmap_file), problem=failure.strerror or failure), OTHER_REFUSAL) from None
    feature = roadmap.feature(args.feature_id)
    if feature is None:
        raise refuse(f"unknown feature {args.feature_id} in modules/{module}/roadmap.json")
    return ShownFeature(module, roadmap, feature, planned_text)


def run_owner_status(memory: Memory, args: argparse.Namespace) -> OwnerResult:
    """The owner's status write (STANDARD §6.10): any status to any status, one commit, with no review, evidence or decision.

    A preview takes no lock, as `run_owner`'s: it writes nothing."""
    refuse_unknown_status(args)
    with nullcontext() if args.dry_run else memory.lock(), owner_channel(OwnerChannel(REC_TAG_NONE)):
        module, roadmap, feature, planned_text = shown_feature(memory, args)
        current = str(feature.get("status"))
        if current != args.from_status:
            raise GuardedWriteRefused(STALE_STATUS.format(feature_id=args.feature_id, current=current, shown=args.from_status), STALE_REFUSAL, current)
        if args.to_status == current:
            raise GuardedWriteRefused(UNCHANGED_STATUS.format(feature_id=args.feature_id, current=current), OTHER_REFUSAL, current)
        move = STATUS_MOVE.format(from_status=current, to_status=args.to_status)
        feature["status"] = args.to_status
        source = f"{PANE_SOURCE_PREFIX}; {utc_now()}"
        commit = CommitDetails(
            owner=module, record_label=STATUS_RECORD_LABEL.format(feature_id=args.feature_id), summary=move, record_path=f"modules/{module}/roadmap.json#{args.feature_id}",
            modules=[module], author=PANE_RECORDER, attribution=attribution_text(DEFAULT_PROVENANCE), reason=STATUS_REASON.format(owner=OWNER_NAME), source=source,
            extra_trailers=status_trailers(current, args.to_status),
        )
        [line] = status_history(memory, args.feature_id, current, args.to_status)
        changes = [FileChange(roadmap.path, roadmap.text()), line.change]
        write = RecordWrite(args.feature_id, changes, commit, move)
        step = OwnerStep(STATUS_ACTION, lambda: write, [memory.relative(change.path) for change in changes], {roadmap.path: planned_text, line.change.path: line.on_disk})
        if args.dry_run:
            return OwnerResult("preview", preview=OwnerPreview(f"{args.feature_id} {move}", "", step.files, source), current_status=current)
        written = write_guarded_step(memory, step, current)
        return OwnerResult("written", records=[written], echo=STATUS_ECHO.format(feature_id=args.feature_id, move=move), current_status=args.to_status)


# ---------------------------------------------------------------- harness owner checklist


class Click(NamedTuple):
    """One click on a checklist: the item, what the owner did with it, the question that proposed it, and whether no other item of that question waits."""

    item: str
    outcome: str
    question_id: str | None = None
    is_last: bool = False

    @property
    def item_id(self) -> str:
        return acceptance_ids([self.item])[0]


def owner_click(memory: Memory, shown: ShownFeature, args: argparse.Namespace) -> Click:
    """The click the words ask for, judged against the item as the memory holds it now."""
    feature = shown.feature
    refuse_closed_checklist(feature)
    if args.add is not None:
        return Click(new_items(memory, shown.roadmap, feature, [args.add])[0], "added")
    clicked_id = args.approve or args.reject or ""
    if not CLICKED_ITEM_ID.fullmatch(clicked_id) or not ITEM_TAG_PATTERN.fullmatch(args.seen or ""):
        raise refuse(f"--approve and --reject take an AC-<id>, and --seen the t<8 hex> tag the page showed, not {clicked_id!r} and {args.seen!r}")
    asking = {entry["item"]: entry["question"] for entry in feature.get(PROPOSED_FIELD) or []}
    listed = [*asking, *(as_list(feature.get("acceptance")) if args.reject else [])]
    held = next((item for item in listed if acceptance_ids([item]) == [clicked_id]), None)
    if held is None:
        raise GuardedWriteRefused(f"{clicked_id} was settled after the page showed it; reload the page", STALE_REFUSAL)
    if item_tag(held) != args.seen:
        raise GuardedWriteRefused(f"{clicked_id} changed after the page showed it; reload the page", STALE_REFUSAL, current_tag=item_tag(held))
    question_id = asking.get(held)
    return Click(held, "approved" if args.approve else "rejected", question_id, is_last=question_id is not None and proposed_items(feature, question_id) == [held])


def refuse_unfinished_click(memory: Memory, roadmap: Roadmap) -> None:
    """A click is judged only when the roadmap and every click's decision are committed: what a killed click left settles nothing, and with only its roadmap undone the next click would write a second decision."""
    leftovers = uncommitted_states(memory, [roadmap.path, *(decision.path for decision in memory.decisions() if is_click(decision))])
    if leftovers:
        raise refuse(
            f"uncommitted in the memory: {', '.join(map(memory.relative, leftovers))}, left by a stopped click or a hand edit; commit or undo them together with the rest a click writes, "
            f"decisions/INDEX.md and an answered question's files (git -C {memory.root} status lists them), then click again"
        )


def click_results(memory: Memory, last: Click) -> str:
    """What the owner's clicks came to for the items of one question, each item by its latest click that still stands: an approved one may be rejected before the question's last item is settled."""
    outcomes: dict[str, str] = {}
    for decision in memory.decisions():
        if is_click(decision) and decision.fields.get("status") == "active" and (title := CLICK_TITLE.fullmatch(body_title(decision.body))):
            item_id, outcome, question_id = title.groups()
            if question_id == last.question_id or item_id in outcomes:
                outcomes[item_id] = outcome
    outcomes[last.item_id] = last.outcome
    listed = {word: [item_id for item_id, outcome in outcomes.items() if outcome == word] for word in ("approved", "rejected")}
    return "; ".join(f"{word}: {', '.join(item_ids)}" for word, item_ids in listed.items() if item_ids)


def checklist_write(memory: Memory, shown: ShownFeature, click: Click, source: str) -> RecordWrite:
    """The click's one commit: the feature's change, the owner's decision and, on a question's last item, the answer."""
    module, roadmap, feature, _ = shown
    feature_id, text = feature["id"], click.item.partition(": ")[2]
    title = f"{feature_id}: {click.item_id} {click.outcome}"
    statement = f"{click.outcome} → {click.item_id} {'leaves' if click.outcome == 'rejected' else 'joins'} {feature_id}'s checklist"
    category, zone_tags, answer, last_flags = "product", [], "", []
    question = require_open_question(memory, click.question_id) if click.question_id else None
    if question:
        category = question.fields.get("category")
        if category == RISK_ACCEPTED_CATEGORY:  # a revision made it so after its items were proposed
            raise refuse(f"{click.question_id} is {RISK_ACCEPTED_CATEGORY} now, and its decision needs a revisit date, which a click cannot give; answer it in Helm's chat")
        zone_tags = [tag for tag in normalised_tag_list(question.fields.get("tags")) if tag.startswith(ZONE_TAG_PREFIX)]
        title += f" ({click.question_id})"
        statement += f"; {click.question_id} proposed it"
    if click.is_last:
        answer = click_results(memory, click)
        statement += f" and is now answered: {answer}"
        last_flags = [f"--question={click.question_id}"]  # an owner's decision on a question closes its escalation, so an earlier click names it only in its text
    if click.outcome == "added":
        statement += f": {text}"
    bottom_line = fitted_short_text(f"{OWNER_NAME} {click.outcome} this on {feature_id}'s checklist: ", text, BOTTOM_LINE_RULE)
    write = build_decision(memory, [module], owner_arguments(
        "decide", module, f"--title={title}", f"--statement={statement}", f"--decided-by={OWNER}", f"--category={category}", f"--tags={','.join(zone_tags)}",
        f"--context=The item: {click.item}", f"--source={source}", f"--why={PANE_WHY}",
        f"--bottom-line={bottom_line}", *last_flags,
    ))
    if click.is_last:
        write.changes.extend(last_click_answer(memory, question, write, answer, source))
    feature["acceptance"] = [item for item in as_list(feature.get("acceptance")) if item != click.item]
    settle_items(feature, [click.item], [] if click.outcome == "rejected" else [click.item])
    write.changes.insert(0, FileChange(roadmap.path, roadmap.text()))  # first, so a write killed part-way shows as an uncommitted roadmap
    write.commit.record_label = f"{feature_id} {CHECKLIST_ACTION}"
    write.commit.summary = f"{click.item_id} {click.outcome}, {write.record_id}"
    return write


def last_click_answer(memory: Memory, question: RecordFile, decision_write: RecordWrite, answer: str, source: str) -> list[FileChange]:
    """The claim, when nobody made it, and the answer `harness answer` writes, on the question and the decision of this same write."""
    claim: list[FileChange] = []
    if question.path.parent == memory.inbox_dir:
        claim = build_question_claim(memory, question.record_id, owner_arguments("claim", question.record_id)).changes
        question = parse_record_text(claim[0].path, claim[0].text)
    decision_file = decision_write.changes[0]
    arguments = owner_arguments(
        "answer", question.record_id, f"--answer={answer}", f"--answered-by={OWNER}", f"--decision={decision_write.record_id}", f"--source={source}", f"--why={PANE_WHY}",
    )
    return [*claim, *build_answer(memory, arguments, question, parse_record_text(decision_file.path, decision_file.text)).changes]


def run_owner_checklist(memory: Memory, args: argparse.Namespace) -> OwnerResult:
    """The owner's Approve, Reject or Add on a feature's checklist (STANDARD §6.10): one decision and the change, one commit."""
    with memory.lock(), owner_channel(OwnerChannel(REC_TAG_NONE)):
        shown = shown_feature(memory, args)
        refuse_unfinished_click(memory, shown.roadmap)
        click = owner_click(memory, shown, args)
        write = checklist_write(memory, shown, click, f"{PANE_SOURCE_PREFIX}; {utc_now()}{CLICK_SOURCE_END}")
        step = OwnerStep(CHECKLIST_ACTION, lambda: write, [memory.relative(shown.roadmap.path)], {shown.roadmap.path: shown.planned_text})
        written = write_guarded_step(memory, step)
        echo = f"Recorded via control plane: {click.item_id} of {args.feature_id} {click.outcome} by {written.record_id}"
        return OwnerResult("written", records=[written], answered=[click.question_id] if click.is_last else [], echo=echo)


# ---------------------------------------------------------------- record thread
# What `conversations/<record id>/` holds of one record: the owner's chats, one file each, and `thread.jsonl`, its comments and a feature's status changes.
# It says which records may have a history, builds the change that adds an entry and reads a page of all of it; who commits is the caller's.

CONVERSATION_FILE_NAME = re.compile(r"(([0-9]{4})([0-9]{2})([0-9]{2})T([0-9]{2})([0-9]{2})([0-9]{2})Z)\.md")  # a chat, named by the second it started in
CHAT_ID_FORM = r"chat:\1"
CHAT_START_FORM = r"\2-\3-\4T\5:\6:\7Z"
THREAD_FILE_NAME = "thread.jsonl"
MODULE_RECORD_ID = re.compile(r"(EV|A)-([a-z0-9][a-z0-9-]*)-[0-9]+")
MODULE_RECORD_FOLDERS = {"EV": "evidence", "A": "actions"}
CHAT_KIND = "chat"
STATUS_KIND = "status"
OWNER_AUTHOR = "owner"
SESSION_AUTHOR = "session"
ENTRY_ID_BYTES = 16
MAX_COMMENT_CHARACTERS = 2000
PAGE_SIZE = 20
NO_RECORD = "no record {record_id} in the memory; a history belongs to a question, escalation, decision, feature, evidence record or action"
UNREADABLE_RECORD = "{record_id} cannot be read ({failure}); fix it by hand first"
UNREADABLE_HISTORY_ROADMAP = "{path} cannot be read ({problem}); make it readable by the user the harness runs as"
EMPTY_COMMENT = "the comment is empty; give its words in --text"
LONG_COMMENT = "the comment is {length} characters; at most {limit}: shorten it or split it into two comments"
NO_PAGE = "{record_id}'s history has {pages} page(s); --page {number} is not one of them"
NO_ENTRY = "no entry {before} in {record_id}'s history; read it again from its newest page"
GIT_CANNOT_READ = "git could not read {record_id}'s history: {failure}; try again once git answers"
UNREADABLE_THREAD = "{path} cannot be read ({problem}); make it readable, or restore the file from git history"
DAMAGED_THREAD = "{path} holds a line that is not an entry; restore the file from git history"
NO_HISTORY = "{record_id} has no history yet"


class Author(TypedDict):
    """`kind` alone tells the owner from a session; `label` is only the name a reader sees."""

    kind: str
    label: str


class Entry(TypedDict):
    """One line of a thread file."""

    id: str
    at: str
    author: Author
    entry_kind: str
    text: str


class ShownEntry(Entry):
    """An entry as a page gives it, with the memory path of the file that holds it."""

    source: str


class ThreadPage(TypedDict):
    """Entries oldest first; `older` is what `before` takes for the page before this one, None on the oldest."""

    record_id: str
    total: int
    entries: list[ShownEntry]
    older: str | None


class PlannedLine(NamedTuple):
    """The change that adds a line, and the thread as the disk held it before `HEAD` was read: a guarded write plans from it."""

    change: FileChange
    on_disk: str | None


def new_entry(entry_kind: str, text: str, author: Author, entry_id: str | None = None) -> Entry:
    return Entry(id=entry_id or os.urandom(ENTRY_ID_BYTES).hex(), at=utc_now(), author=author, entry_kind=entry_kind, text=text)


def comment_text(words: str) -> str:
    """The words as they are kept: only the blank space around them is dropped."""
    text = words.strip()
    if not text:
        raise refuse(EMPTY_COMMENT)
    if len(text) > MAX_COMMENT_CHARACTERS:
        raise refuse(LONG_COMMENT.format(length=len(text), limit=MAX_COMMENT_CHARACTERS))
    return text


def record_modules(record: RecordFile) -> list[str]:
    """The modules a question, escalation or decision belongs to: a question names its own in `from`."""
    return as_list(record.fields.get("modules")) or [str(record.fields.get("from") or HELM_MODULE)]


def require_record(memory: Memory, record_id: str) -> list[str]:
    """The modules of a record that may have a history, or a refusal. Its id is matched before any path is made of it."""
    if match := MODULE_RECORD_ID.fullmatch(record_id):
        prefix, module = match.groups()
        if (memory.module_dir(module) / MODULE_RECORD_FOLDERS[prefix] / f"{record_id}.md").is_file():
            return [module]
    for id_pattern, find in ((QUESTION_ID_PATTERN, memory.question), (ESCALATION_ID_PATTERN, memory.escalation), (DECISION_ID_PATTERN, memory.decision)):
        if id_pattern.fullmatch(record_id):
            try:
                record = find(record_id)
            except (OSError, ValueError) as failure:
                raise refuse(UNREADABLE_RECORD.format(record_id=record_id, failure=failure)) from None
            if record is not None:
                return record_modules(record)
    for module in memory.modules():
        roadmap_file = memory.module_dir(module) / ROADMAP_FILE_NAME
        try:
            if roadmap_file.exists() and memory.roadmap(module).feature(record_id) is not None:
                return [module]
        except OSError as failure:
            raise refuse(UNREADABLE_HISTORY_ROADMAP.format(path=memory.relative(roadmap_file), problem=failure.strerror or failure)) from None
    raise refuse(NO_RECORD.format(record_id=record_id))


def thread_file(memory: Memory, record_id: str) -> Path:
    return conversation_folder(memory, record_id) / THREAD_FILE_NAME


def record_files_in_head(memory: Memory, repo_root: Path, record_id: str) -> list[Path]:
    listed = run_git(repo_root, "ls-tree", "-z", "--name-only", "HEAD", f"{conversation_folder_in_repo(memory, repo_root, record_id)}/").split("\0")
    return sorted(conversation_folder(memory, record_id) / Path(name).name for name in listed if name)


@contextmanager
def read_failures_refused(memory: Memory, record_id: str) -> Iterator[None]:
    """Every way a read of the history fails, on disk or in `HEAD`, told as a refusal and never as a traceback."""
    try:
        yield
    except (GitFailure, GitNotFound) as failure:
        raise refuse(GIT_CANNOT_READ.format(record_id=record_id, failure=failure)) from None
    except (OSError, UnicodeDecodeError) as failure:
        problem = f"not UTF-8 text, {failure.reason}" if isinstance(failure, UnicodeDecodeError) else failure.strerror or failure
        raise refuse(UNREADABLE_THREAD.format(path=memory.relative(thread_file(memory, record_id)), problem=problem)) from None


def text_in_head(repo_root: Path, path: Path) -> str:
    return run_git(repo_root, "show", f"HEAD:{path.resolve().relative_to(repo_root)}")


def with_entry(memory: Memory, record_id: str, entry: Entry) -> PlannedLine:
    """The thread as `HEAD` holds it plus one line: a line only the disk holds never reached its commit, and is dropped. The caller
    holds the memory lock, so no other CLI write lands between this read and its own. The disk is read first, so a writer that does
    not share the lock and lands between the two reads trips the guarded write, and its line is not written over."""
    path = thread_file(memory, record_id)
    with read_failures_refused(memory, record_id):
        on_disk = disk_text(path)
        repo_root = memory_repo_root(memory.root)
        committed = text_in_head(repo_root, path) if path in record_files_in_head(memory, repo_root, record_id) else ""
    return PlannedLine(FileChange(path, f"{committed}{json.dumps(entry, ensure_ascii=False)}\n"), on_disk)


def entries_of(text: str, source: str) -> list[ShownEntry]:
    """The entries of a thread's text. It is split at LF alone: `splitlines` would also break a line at U+2028, which JSON keeps as it is."""
    try:
        return [ShownEntry(**{name: line[name] for name in Entry.__annotations__}, source=source) for line in map(json.loads, filter(None, text.split("\n")))]
    except (ValueError, TypeError, KeyError):
        raise refuse(DAMAGED_THREAD.format(path=source)) from None


def history(memory: Memory, repo_root: Path, record_id: str) -> list[ShownEntry]:
    """Every entry `HEAD` holds, oldest first. A chat is one entry with no text yet: its title is read only for a page that shows it."""
    files = record_files_in_head(memory, repo_root, record_id)
    thread = thread_file(memory, record_id)
    chats = [
        ShownEntry(id=stamp.expand(CHAT_ID_FORM), at=stamp.expand(CHAT_START_FORM), author=Author(kind=OWNER_AUTHOR, label=OWNER_NAME), entry_kind=CHAT_KIND, text="", source=memory.relative(file))
        for file in files if (stamp := CONVERSATION_FILE_NAME.fullmatch(file.name))
    ]
    thread_entries = entries_of(text_in_head(repo_root, thread), memory.relative(thread)) if thread in files else []
    return sorted([*chats, *thread_entries], key=lambda entry: entry["at"])


def entry_is_in_head(memory: Memory, record_id: str, entry_id: str) -> bool:
    """Only `HEAD` counts: an entry on disk and not committed was never written."""
    with read_failures_refused(memory, record_id):
        return any(entry["id"] == entry_id for entry in history(memory, memory_repo_root(memory.root), record_id))


def with_title(memory: Memory, repo_root: Path, record_id: str, chat: ShownEntry) -> ShownEntry:
    path = memory.root / chat["source"]
    try:
        title = parse_record_text(path, text_in_head(repo_root, path)).fields.get("title")
    except ValueError:  # a chat nobody can parse is still one entry, under its record's name
        title = None
    return {**chat, "text": str(title or record_id)}


def thread_page(memory: Memory, record_id: str, before: str | None = None, limit: int = PAGE_SIZE, number: int = 1) -> ThreadPage:
    """The newest `limit` entries of a record's history, or those before the entry `before` names; `number` counts pages back from
    there. The control plane calls it in process. It refuses with `SystemExit`, as every command does."""
    require_record(memory, record_id)
    with read_failures_refused(memory, record_id):
        repo_root = memory_repo_root(memory.root)
        entries = history(memory, repo_root, record_id)
        end = len(entries) if before is None else next((index for index, entry in enumerate(entries) if entry["id"] == before), None)
        if end is None:
            raise refuse(NO_ENTRY.format(before=before, record_id=record_id))
        pages = page_count(end, limit)
        if not 1 <= number <= pages:
            raise refuse(NO_PAGE.format(record_id=record_id, pages=pages, number=number))
        end -= (number - 1) * limit
        start = max(end - limit, 0)
        shown = [with_title(memory, repo_root, record_id, entry) if entry["entry_kind"] == CHAT_KIND else entry for entry in entries[start:end]]
    return ThreadPage(record_id=record_id, total=len(entries), entries=shown, older=shown[0]["id"] if start else None)


def page_count(entry_count: int, limit: int) -> int:
    """How many pages hold this many entries; no entries still make one, empty, page."""
    return max(1, math.ceil(entry_count / limit))


def render_entry(entry: ShownEntry) -> str:
    """An entry's own line, the author's kind before the label, which is only a name; a comment's words come under it, every line of
    them indented, so none can pass for an entry."""
    entry_line = f"{entry['at']} · {entry['author']['kind']} {entry['author']['label']} · {entry['entry_kind']}"
    if entry["entry_kind"] == COMMENT_KIND:
        return "\n".join([entry_line, *(f"    {line}" for line in entry["text"].splitlines())])
    return f"{entry_line} · {entry['text']}" + (f" ({entry['source']})" if entry["entry_kind"] == CHAT_KIND else "")


def render_thread(page: ThreadPage, number: int) -> str:
    record_id, total = page["record_id"], page["total"]
    if not total:
        return NO_HISTORY.format(record_id=record_id)
    heading = f"{record_id} · {total} {'entry' if total == 1 else 'entries'} · page {number} of {page_count(total, PAGE_SIZE)}, oldest first"
    older = [f"older entries: harness thread show {record_id} --page {number + 1}"] if page["older"] else []
    return "\n".join([heading, *map(render_entry, page["entries"]), *older])


# ---------------------------------------------------------------- harness thread


def comment_step(memory: Memory, record_id: str, entry: Entry, source: str | None = None) -> OwnerStep:
    """The one commit of a comment, planned from the thread as the disk held it."""
    modules = require_record(memory, record_id)
    line = with_entry(memory, record_id, entry)
    commit = CommitDetails(
        owner=modules[0], record_label=COMMENT_RECORD_LABEL.format(record_id=record_id), summary=entry["text"], record_path=record_id, modules=modules,
        author=default_author(), attribution="", reason=COMMENT_REASON, source=source,
    )
    write = RecordWrite(record_id, [line.change], commit, COMMENT_ADDED.format(record_id=record_id))
    return OwnerStep(COMMENT_KIND, lambda: write, [memory.relative(line.change.path)], {line.change.path: line.on_disk})


def run_thread(memory: Memory, args: argparse.Namespace) -> str:
    """`harness thread add` and `harness thread show`, open to every session."""
    if args.thread_action == THREAD_SHOW:
        page = thread_page(memory, args.record, number=args.page)
        return json.dumps(page, ensure_ascii=False) if args.json else render_thread(page, args.page)
    text = comment_text(args.text)
    with memory.lock():
        write_guarded_step(memory, comment_step(memory, args.record, new_entry(COMMENT_KIND, text, writing_author())))
    return COMMENT_ADDED.format(record_id=args.record)


def run_owner_comment(memory: Memory, args: argparse.Namespace) -> OwnerResult:
    """The owner's comment from the control plane: `harness thread add` inside the owner channel, written once for one turn id."""
    refuse_unfit_turn_id(args.turn_id)
    text = comment_text(args.text)
    with memory.lock(), owner_channel(OwnerChannel(REC_TAG_NONE)):
        entry = new_entry(COMMENT_KIND, text, writing_author(), args.turn_id)
        step = comment_step(memory, args.record, entry, f"{PANE_SOURCE_PREFIX}; {utc_now()}")  # refuses an unknown id before any path is made of it
        if entry_is_in_head(memory, args.record, args.turn_id):
            return OwnerResult("written", echo=OWNER_COMMENT_ALREADY_WRITTEN.format(record_id=args.record))
        return OwnerResult("written", records=[write_guarded_step(memory, step)], echo=OWNER_COMMENT_ECHO.format(record_id=args.record))


# ---------------------------------------------------------------- harness owner converse


@dataclass(frozen=True)
class ConverseRequest:
    """One `harness owner converse` call as its command line states it; the turn block itself comes on stdin."""

    record_id: str
    turn_id: str
    body_sha256: str
    deadline: int
    new: bool
    title: str
    dry_run: bool


def refuse_unfit_title(new: bool, title: str | None) -> None:
    """A title lands in the front matter, the record's line and the commit subject: one non-blank line of bounded length, and only a new conversation has one."""
    if title is not None and not new:
        raise refuse("--title goes with --new only")
    if not new:
        return
    if title is None or not title.strip():
        raise refuse(f"--new needs --title=<one line, at most {MAX_CONVERSATION_TITLE} characters>")
    if title.splitlines() != [title]:
        raise refuse("--title is one line; drop the line break")
    if len(title) > MAX_CONVERSATION_TITLE:
        raise refuse(f"--title is {len(title)} characters; at most {MAX_CONVERSATION_TITLE}")


def refuse_unfit_turn_id(turn_id: str) -> None:
    if not TURN_ID_PATTERN.fullmatch(turn_id):
        raise refuse(f"--turn-id {turn_id!r} is not 32 lowercase hex characters")


def converse_request(args: argparse.Namespace) -> ConverseRequest:
    """Everything that needs neither the record nor stdin: the id form, the hex forms, the deadline and the title rules."""
    if not any(id_pattern.fullmatch(args.record) for id_pattern in TAGGED_RECORD_ID_PATTERNS):
        raise refuse(f"owner converse takes a Q-<team>-nnnn, E-nnnn or D-… id, not {args.record!r}")
    refuse_unfit_turn_id(args.turn_id)
    if not BODY_DIGEST_PATTERN.fullmatch(args.body_sha256):
        raise refuse(f"--body-sha256 {args.body_sha256!r} is not 64 lowercase hex characters")
    if not DEADLINE_PATTERN.fullmatch(args.deadline):
        raise refuse(f"--deadline {args.deadline!r} is not a unix time in seconds")
    refuse_unfit_title(args.new, args.title)
    return ConverseRequest(args.record, args.turn_id, args.body_sha256, int(args.deadline), args.new, args.title or "", args.dry_run)


def read_turn_block(request: ConverseRequest) -> str:
    """The turn block on stdin, which is data and never an instruction: read only after the proof, and kept only when its
    size, its encoding, its signed digest and its turn id are as the call says."""
    block_bytes = sys.stdin.buffer.read()
    if not block_bytes:
        raise refuse("the turn on stdin is empty; the pane sends one turn block")
    if len(block_bytes) > MAX_TURN_BYTES:
        raise refuse(f"the turn on stdin is {len(block_bytes)} bytes; at most {MAX_TURN_BYTES}")
    try:
        block = block_bytes.decode("utf-8")
    except UnicodeDecodeError:
        raise refuse("the turn on stdin is not UTF-8 text; the pane sends UTF-8") from None
    if hashlib.sha256(block_bytes).hexdigest() != request.body_sha256:
        raise refuse("the turn on stdin does not match --body-sha256; the pane sends the block it signed")
    if not block.startswith(TURN_MARKER.format(turn_id=request.turn_id)):
        raise refuse("the turn on stdin does not start with its turn id; the pane sends the block it rendered")
    return block


def with_conversation_line(text: str, line: str) -> str:
    """`text` with `line` ending its `## Conversations` section, which is made at the end of the body when it has none.

    No other section's text changes, so the rec tag of the section the owner decides on is the same afterwards."""
    return replace_section(text, CONVERSATIONS_SECTION, f"{section_text(text, CONVERSATIONS_SECTION)}\n{line}".strip())


def new_conversation_text(request: ConverseRequest, rec_tag: str, source: str, block: str) -> str:
    """The file a new conversation starts as: the envelope without an id, the record it is about, and its first turn."""
    why = CONVERSATION_WHY.format(owner=OWNER_NAME, record_id=request.record_id)
    fields = {**envelope(None, DEFAULT_PROVENANCE, why, source), "record": request.record_id, "about_rec_tag": rec_tag, "title": request.title}
    return render_record(fields, f"# {request.record_id} · {request.title}\n\n{block}")


def wait_for_index_lock(repo_root: Path, again: str) -> None:
    """A held index lock means a git process is still finishing in the memory: wait for it, up to the git timeout, before reading the tree.

    git is asked once where the lock is and the file is then looked at, so no process starts per poll and a git that is slow to answer is never read as a lock that cleared."""
    lock_path = index_lock_path(repo_root)
    give_up_at = time.monotonic() + git_timeout_seconds()
    while lock_path.exists():
        if time.monotonic() >= give_up_at:
            raise refuse(INDEX_LOCKED.format(again=again))
        time.sleep(INDEX_LOCK_POLL_SECONDS)


def conversation_commit(record: RecordFile, title: str, source: str) -> CommitDetails:
    """The commit of one turn: `control-pane: <id> conversation turn — <title>`, the pane's trailers from the channel and `Record: <id>`."""
    return CommitDetails(
        owner=PANE_RECORDER, record_label=CONVERSATION_RECORD_LABEL.format(record_id=record.record_id), summary=title, record_path=record.record_id, modules=record_modules(record),
        author=PANE_RECORDER, attribution=attribution_text(DEFAULT_PROVENANCE), reason=reason_text(None, CONVERSATION_REASON.format(owner=OWNER_NAME)), source=source,
    )


def conversation_folder(memory: Memory, record_id: str) -> Path:
    """Where a record's conversation files are on disk."""
    return memory.root / CONVERSATIONS_FOLDER / record_id


def conversation_folder_in_repo(memory: Memory, repo_root: Path, record_id: str) -> Path:
    """The same folder as git names it, relative to the repo root: what `HEAD` and `git status` are asked about."""
    return conversation_folder(memory, record_id).resolve().relative_to(repo_root)


def new_conversation_step(memory: Memory, record: RecordFile, record_on_disk: str, request: ConverseRequest, block: str, rec_tag: str, source: str) -> OwnerStep:
    """A conversation's first turn: its file, and its line in the record, in one commit. `record_on_disk` is the record as it was read, line ends and all."""
    record_text = universal_newlines(record_on_disk)
    moment = datetime.now(UTC)
    conversation = conversation_folder(memory, request.record_id) / f"{moment.strftime(CONVERSATION_STAMP_FORMAT)}.md"
    relative = memory.relative(conversation)
    line = CONVERSATION_LINE.format(day=moment.date().isoformat(), path=relative, title=request.title)
    changes = [
        FileChange(conversation, new_conversation_text(request, rec_tag, source, block), new_record=True),
        FileChange(record.path, with_conversation_line(record_text, line)),
    ]
    write = RecordWrite(request.record_id, changes, conversation_commit(record, request.title, source), relative)
    return OwnerStep(CONVERSATION_STEP, lambda: write, [relative, memory.relative(record.path)], {conversation: None, record.path: record_on_disk})


def appended_conversation_step(memory: Memory, record: RecordFile, request: ConverseRequest, block: str, source: str, conversation: Path) -> OwnerStep:
    """A later turn: one block at the end of the newest conversation. The record is never part of this write."""
    relative = memory.relative(conversation)
    existing = read_exact_text(conversation)
    text = existing + ("" if existing.endswith("\n") else "\n") + block
    if len(text.encode("utf-8")) > MAX_CONVERSATION_BYTES:
        raise refuse(f"{relative} would pass {MAX_CONVERSATION_BYTES} bytes; start a new conversation with --new")
    title = str(memory.record(conversation).fields.get("title") or request.record_id)
    write = RecordWrite(request.record_id, [FileChange(conversation, text)], conversation_commit(record, title, source), relative)
    return OwnerStep(CONVERSATION_STEP, lambda: write, [relative], {conversation: existing})


def conversation_files_in_head(memory: Memory, repo_root: Path, record_id: str) -> list[Path]:
    """The record's chats as `HEAD` holds them, oldest first (their names are UTC stamps); the thread file beside them is none."""
    return [file for file in record_files_in_head(memory, repo_root, record_id) if CONVERSATION_FILE_NAME.fullmatch(file.name)]


def committed_text(repo_root: Path, path: Path) -> str | None:
    """`path` as `HEAD` holds it, or None when `HEAD` has no such file."""
    try:
        return run_git(repo_root, "show", f"HEAD:{path.resolve().relative_to(repo_root)}")
    except GitTimeout:
        raise
    except GitFailure:
        return None


@dataclass(frozen=True)
class ConversationState:
    """What a record's conversations hold that `HEAD` does not: the leftover of a write killed before its commit; and what `HEAD`
    names that it does not hold, a residual, which never blocks a turn."""

    files: list[Path]  # every path git status lists under conversations/<id>/, except a residual's file and the thread's, which its next write rebuilds
    own_lines: dict[str, str]  # the file each names -> lines of the record's Conversations section, uncommitted, naming a file HEAD does not hold
    residuals: list[str]  # files a line already in HEAD names and HEAD does not hold

    @property
    def unfinished(self) -> bool:
        return bool(self.files or self.own_lines)


def conversation_lines(text: str, record_id: str) -> dict[str, str]:
    """The record's Conversations lines that name one of its conversation files, each under the path it names. The section is found
    as `with_conversation_line` finds it, so a heading the writer does not take for the section is not read as one here either."""
    prefix = f"{CONVERSATIONS_FOLDER}/{record_id}/"
    named = (CONVERSATION_LINE_PATTERN.match(line) for line in section_text(text, CONVERSATIONS_SECTION).splitlines())
    return {found.group(1): found.string for found in named if found and found.group(1).startswith(prefix)}


def conversation_state(memory: Memory, repo_root: Path, record: RecordFile, record_text: str, files_in_head: list[Path]) -> ConversationState:
    """The one reading of a record's conversations against `HEAD`, so converse, converse-clear and doctor agree on what is a leftover."""
    record_id = record.record_id
    held = {memory.relative(file) for file in files_in_head}
    committed = conversation_lines(committed_text(repo_root, record.path) or "", record_id)
    own_lines = {path: line for path, line in conversation_lines(record_text, record_id).items() if line not in committed.values() and path not in held}
    residuals = sorted(path for path in committed if path not in held)
    folder = conversation_folder(memory, record_id)
    in_repo = conversation_folder_in_repo(memory, repo_root, record_id)
    changed = (folder / Path(path).relative_to(in_repo) for path in uncommitted_paths(repo_root, str(in_repo), every_untracked_file=True))
    leftovers = [file for file in changed if memory.relative(file) not in residuals and THREAD_FILE_NAME not in file.name]
    return ConversationState(leftovers, own_lines, residuals)


def turn_is_in_head(memory: Memory, repo_root: Path, record_id: str, turn_id: str) -> bool:
    """Only `HEAD` counts: a turn on disk and not committed is a leftover, never a turn written. `git grep -q` exits 1 and prints
    nothing for no match; anything it prints is an error."""
    folder = conversation_folder_in_repo(memory, repo_root, record_id)
    try:
        run_git(repo_root, "grep", "-F", "-q", "-e", TURN_MARKER.format(turn_id=turn_id), "HEAD", "--", f"{folder}/")
    except GitTimeout:
        raise
    except GitFailure as failure:
        if failure.output:
            raise
        return False
    return True


def run_converse(memory: Memory, request: ConverseRequest, block: str) -> OwnerResult:
    """Every check, then the one write of the turn, under the memory lock; a preview takes none, as `run_owner`'s."""
    with nullcontext() if request.dry_run else memory.lock():
        repo_root = memory_repo_root(memory.root)
        wait_for_index_lock(repo_root, "send the turn again")
        record = find_tagged_record(memory, request.record_id)
        if record is None:
            raise refuse(f"no record {request.record_id} in the memory; open it in the pane again")
        rec_tag = tag_of_record(record).tag
        source = f"{PANE_SOURCE_PREFIX}; {utc_now()}; {rec_tag}"
        record_on_disk = read_exact_text(record.path)
        record_text = universal_newlines(record_on_disk)
        with owner_channel(OwnerChannel(rec_tag)), commit_deadline(request.deadline):
            files_in_head = conversation_files_in_head(memory, repo_root, request.record_id)
            if conversation_state(memory, repo_root, record, record_text, files_in_head).unfinished:
                raise refuse(UNFINISHED_WRITE.format(record_id=request.record_id))
            if turn_is_in_head(memory, repo_root, request.record_id, request.turn_id):
                return OwnerResult("written", rec_tag, echo=CONVERSATION_ALREADY_WRITTEN.format(record_id=request.record_id))
            if request.new:
                if record_text != committed_text(repo_root, record.path):
                    raise refuse(OTHER_WRITERS_CHANGE.format(record_id=request.record_id, again="send the turn again"))
                step = new_conversation_step(memory, record, record_on_disk, request, block, rec_tag, source)
            else:
                if not files_in_head:
                    raise refuse(f"{request.record_id} has no conversation yet; start one with --new")
                step = appended_conversation_step(memory, record, request, block, source, files_in_head[-1])
            assert step.files is not None  # both conversation steps name their files
            if request.dry_run:
                return OwnerResult("preview", rec_tag, preview=OwnerPreview(CONVERSATION_PREVIEW.format(record_id=request.record_id), answer="", files=step.files, source=source))
            try:
                written = write_owner_step(memory, step)
            except (OwnerStopped, SystemExit) as failure:
                raise refuse(refusal_text(failure)) from None
            return OwnerResult("written", rec_tag, records=[written], echo=CONVERSATION_ECHO.format(record_id=request.record_id, rec_tag=rec_tag, path=step.files[0]))


def record_with_lines(committed: str | None, lines: list[str]) -> str | None:
    """What the record would read like with only these Conversations lines added to what `HEAD` holds."""
    text = committed
    for line in lines:
        text = None if text is None else with_conversation_line(text, line)
    return text


def run_converse_clear(memory: Memory, record_id: str) -> int:
    """Takes a killed write's bytes out of the working tree and commits nothing: a file `HEAD` never held is removed, a file it
    holds goes back to it, and the record goes back to `HEAD` only when a killed run's own line is its one difference, as the
    command found it a moment before."""
    again = f"run harness {CLEAR_COMMAND} {record_id} again"
    with memory.lock():
        repo_root = memory_repo_root(memory.root)
        wait_for_index_lock(repo_root, again)
        record = find_tagged_record(memory, record_id)
        if record is None:
            raise refuse(f"no record {record_id} in the memory; use the id harness doctor names")
        record_text = record.path.read_text()
        state = conversation_state(memory, repo_root, record, record_text, conversation_files_in_head(memory, repo_root, record_id))
        if not state.unfinished:
            print(NOTHING_TO_CLEAR.format(record_id=record_id))
            return 0
        committed = committed_text(repo_root, record.path)
        if record_text not in (committed, record_with_lines(committed, list(state.own_lines.values()))):
            raise refuse(OTHER_WRITERS_CHANGE.format(record_id=record_id, again=again))
        leftovers = {file: str(file.resolve().relative_to(repo_root)) for file in state.files}
        paths = [*leftovers.values(), *([str(record.path.resolve().relative_to(repo_root))] if record_text != committed else [])]
        in_head = set(run_git(repo_root, "ls-tree", "-r", "-z", "--name-only", "HEAD", "--", *paths).split("\0")) - {""}
        if record.path.read_text() != record_text:  # the last look, with no git call between it and the first discard
            raise refuse(f"{record_id} changed while its leftovers were being cleared; {again}")
        if in_head:
            run_git(repo_root, "checkout", "--quiet", "HEAD", "--", *sorted(in_head))
        run_git(repo_root, "reset", "--quiet", "--", *paths)  # what a write killed after its git add left staged
        for file, path in leftovers.items():
            if path not in in_head:  # a file HEAD holds was put back above, and must stay
                file.unlink(missing_ok=True)
        for file in state.files:
            print(CLEARED_FILE.format(path=memory.relative(file)))
        for line in state.own_lines.values():
            print(CLEARED_LINE.format(path=memory.relative(record.path), line=line))
        print(CLEARED_SUMMARY.format(count=len(state.files) + len(state.own_lines), record_id=record_id))
        return 0


# ---------------------------------------------------------------- harness pane-log


@dataclass(frozen=True)
class PaneCommit:
    """A commit `git log` selected, and whether its trailer block names the control plane's channel `control-pane`; a real pane write
    names it and also has a valid tag and a CLI subject."""

    sha: str
    committed_at: str
    subject: str
    rec_tag: str
    records: list[str]
    names_pane_channel: bool
    status_move: str  # the `Status` trailer, `<from> → <to>`, of a commit that moved a feature's status; empty for any other

    @property
    def is_pane_write(self) -> bool:
        return self.names_pane_channel and is_pane_commit(self.subject, self.rec_tag)


def is_pane_commit(subject: str, rec_tag: str) -> bool:
    """A CLI subject and a valid tag. `rec:none`, the tag of a record with no tagged section, is valid for a conversation turn and
    for a status write, a comment or a checklist click (which bind no text): an answer or a verdict refuses it, so any other subject
    that carries it is still flagged, and those three carry no other tag."""
    label = PANE_COMMIT_LABEL.match(subject)
    if label is None:
        return False
    tag = rec_tag.strip()
    if label.group(2) in (STATUS_ACTION, COMMENT_KIND, CHECKLIST_ACTION):
        return tag == REC_TAG_NONE
    return bool(REC_TAG_PATTERN.fullmatch(tag)) or (tag == REC_TAG_NONE and label.group(2) == CONVERSATION_KIND)


def memory_commit(repo_root: Path, revision: str) -> str:
    """The full sha of the commit `revision` names in the memory repo."""
    try:
        return run_git(repo_root, "rev-parse", "--verify", "--quiet", f"{revision}^{{commit}}").strip()
    except GitFailure:
        raise refuse(f"unknown revision {revision!r} in the memory repo") from None


def advance_pane_cursor(memory: Memory, echoed_to: str, read_at: str) -> str:
    """Save how far Helm has echoed the pane's writes. Helm passes the commit and the time it noted before it read the
    log, so a write that landed while it was echoing is listed next time."""
    if PROJECT.state_dir is None:
        raise refuse("this copy of the harness is in no project, so it has no state folder for Helm's cursor")
    try:
        datetime.strptime(read_at, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        raise refuse(f"{read_at!r} is not a UTC time like 2026-01-31T08:30:00Z; pass the time noted before the log was read") from None
    cursor = f"{memory_commit(memory_repo_root(memory.root), echoed_to)}\n{read_at}\n"
    replace_file_text(PROJECT.state_dir / PANE_CURSOR_FILE_NAME, cursor)
    return cursor.rstrip()


def pane_log(memory: Memory, since: str) -> list[PaneCommit]:
    """Commits after `since` whose trailer block (git's own parsing, so not a line in the why) names the control plane's channel `control-pane`."""
    repo_root = memory_repo_root(memory.root)
    return pane_commits(repo_root, f"{memory_commit(repo_root, since)}..HEAD")


def pane_commits(repo_root: Path, *log_arguments: str, every_channel: bool = False) -> list[PaneCommit]:
    """The commits `git log` selects with these arguments, oldest first, whose trailer block names the control plane's channel `control-pane`;
    with `every_channel`, every commit it selects, each saying whether it names that channel."""
    trailer_fields = TRAILER_FIELD_SEPARATOR.join(f"%(trailers:key={key},valueonly,separator=%x2C)" for key in (CHANNEL_TRAILER_KEY, REC_TAG_TRAILER_KEY, RECORD_TRAILER_KEY, STATUS_TRAILER_KEY))
    log_format = TRAILER_FIELD_SEPARATOR.join(("%H", "%cI", "%s", trailer_fields)) + LOG_RECORD_SEPARATOR
    output = run_git(repo_root, "log", "--reverse", f"--format={log_format}", *log_arguments)
    commits = []
    for entry in output.split(LOG_RECORD_SEPARATOR):
        cells = entry.strip("\n").split(TRAILER_FIELD_SEPARATOR)
        if len(cells) != len(PANE_LOG_FIELDS):
            continue
        sha, committed_at, subject, channel, tag, records, status_move = cells
        names_pane_channel = PANE_CHANNEL in comma_list(channel)
        if every_channel or names_pane_channel:
            commits.append(PaneCommit(sha, committed_at, subject, tag.strip(), comma_list(records), names_pane_channel, status_move.strip()))
    return commits


def pane_commit_json(commit: PaneCommit) -> dict:
    return {"sha": commit.sha, "committed_at": commit.committed_at, "subject": commit.subject, "rec_tag": commit.rec_tag, "records": commit.records}


def render_pane_log(since: str, commits: list[PaneCommit], as_json: bool) -> str:
    """Real pane writes, then `flagged`: commits that claim the channel without a valid tag or a CLI subject."""
    written = [commit for commit in commits if commit.is_pane_write]
    flagged = [commit for commit in commits if not commit.is_pane_write]
    if as_json:
        return json.dumps({"since": since, "commits": [pane_commit_json(commit) for commit in written], "flagged": [pane_commit_json(commit) for commit in flagged]}, ensure_ascii=False)
    lines = [f"{commit.sha[:SHORT_SHA_LENGTH]} {commit.committed_at} {commit.rec_tag} {commit.subject}" for commit in written]
    return "\n".join([*lines, *(f"FLAGGED {commit.sha[:SHORT_SHA_LENGTH]} {commit.committed_at} {commit.subject}" for commit in flagged)])


# ---------------------------------------------------------------- adapters (kept from v0)


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


ADAPTER_COPIES = {WORKSPACE_ROOT / "AGENTS.md": HARNESS_ROOT / "ENTRY.md"}
CLAUDE_SKILL_LINK_DIR = WORKSPACE_ROOT / ".claude" / "skills"
CODEX_SKILL_LINK_DIR = WORKSPACE_ROOT / ".agents" / "skills"
SKILL_LINK_DIRS = (CLAUDE_SKILL_LINK_DIR, CODEX_SKILL_LINK_DIR)


def skill_link_dirs(codex_only: bool) -> tuple[Path, ...]:
    """A project wired in settings.local.json gets its .claude/skills links from helm-kit, so only the Codex links are made and checked here."""
    return (CODEX_SKILL_LINK_DIR,) if codex_only or not PROJECT.shared_wiring else SKILL_LINK_DIRS


def harness_skill_dirs() -> list[Path]:
    return sorted(path.parent for path in HARNESS_ROOT.glob("*/skills/*/SKILL.md")) + sorted(path.parent for path in HARNESS_ROOT.glob("domains/*/skills/*/SKILL.md"))


def generated_copy(source_path: Path) -> str:
    header = f"{GENERATED_MARKER} sync-adapters from harness/{source_path.name} sha256={sha256_of(source_path)}; edit the source, then run harness sync-adapters -->\n\n"
    return header + source_path.read_text()


def sync_adapters(codex_only: bool = False) -> list[str]:
    changes = []
    for copy_path, source_path in ADAPTER_COPIES.items():
        copy_path.write_text(generated_copy(source_path))
        changes.append(f"wrote {copy_path}")
    for link_dir in skill_link_dirs(codex_only):
        link_dir.mkdir(parents=True, exist_ok=True)
        for skill_dir in harness_skill_dirs():
            link_path = link_dir / skill_dir.name
            if link_path.is_symlink() and link_path.resolve() == skill_dir:
                continue
            if link_path.exists() or link_path.is_symlink():
                changes.append(f"skipped {link_path}: a different entry already exists")
                continue
            link_path.symlink_to(skill_dir)
            changes.append(f"linked {link_path} → {skill_dir}")
    return changes


# ---------------------------------------------------------------- doctor


# An index row's cells before its last: id, date, modules, category and status, none of which holds " | ".
INDEX_KEY_COLUMNS = 5
INDEX_OLDER_WORDING = "decisions/INDEX.md shows an older wording of its last column; the next decide, recategorise or verdict rewrites it"


def index_key_cells(index_text: str) -> list[str]:
    """The index with each table row cut to its first INDEX_KEY_COLUMNS cells; every other line whole."""
    return [
        " | ".join(line.split(" | ", INDEX_KEY_COLUMNS)[:INDEX_KEY_COLUMNS]) if line.startswith("| ") else line
        for line in index_text.splitlines()
    ]


@dataclass
class DoctorReport:
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass
class CorrectableFinding:
    """A record fault that becomes a note once a later record names the faulty id as corrected."""

    message: str
    corrected_by: list[str]


def correctors_by_id(actions: list[RecordFile]) -> dict[str, list[str]]:
    """Ids the records name as corrected: in a record's supersedes, or the target of a correction action."""
    correctors: dict[str, list[str]] = {}
    for action in actions:
        for corrected_id in as_list(action.fields.get("supersedes")):
            correctors.setdefault(corrected_id, []).append(action.record_id)
        if action.fields.get("kind") == CORRECTION_ACTION_KIND:
            for corrected_id in comma_list(action.fields.get("target")):
                correctors.setdefault(corrected_id, []).append(action.record_id)
    return correctors


def outcome_link_findings(actions: list[RecordFile], correctors: dict[str, list[str]]) -> list[CorrectableFinding]:
    actions_by_id = {action.record_id: action.fields for action in actions}
    findings: list[CorrectableFinding] = []
    for outcome in actions:
        target_id = outcome.fields.get("outcome_of")
        if not target_id:
            continue
        target = actions_by_id.get(target_id)
        if target is None:
            findings.append(CorrectableFinding(f"{outcome.record_id} is an outcome of unknown action {target_id}", correctors.get(outcome.record_id, [])))
        elif target.get("status") in SETTLED_ACTION_STATUSES:
            settled_how = f"is itself a {target['status']} outcome of {target['outcome_of']}" if target.get("outcome_of") else f"was recorded as {target['status']}"
            findings.append(CorrectableFinding(f"{outcome.record_id} is an outcome of {target_id}, which {settled_how}", correctors.get(outcome.record_id, [])))
    for action_id, outcomes in outcomes_of(actions).items():
        if len(outcomes) < 2:
            continue
        corrected_outcomes = [outcome for outcome in outcomes if outcome.record_id in correctors]
        if action_id in correctors:
            corrected_by = correctors[action_id]
        elif len(outcomes) - len(corrected_outcomes) <= 1:
            corrected_by = [corrector for outcome in corrected_outcomes for corrector in correctors[outcome.record_id]]
        else:
            corrected_by = []
        findings.append(CorrectableFinding(f"{action_id} has {len(outcomes)} outcomes: {', '.join(outcome.record_id for outcome in outcomes)}", corrected_by))
    return findings


def same_pre_standard_item(original: dict, revision: dict, kind: str) -> bool:
    """The migrated item, unchanged where it counts: its identity fields, and its status (feature) or missing artifact_rev (iteration)."""
    if any(original.get(name) != revision.get(name) for name in PRE_STANDARD_IDENTITY_FIELDS[kind]):
        return False
    return original.get("status") == revision.get("status") if kind == "feature" else not revision.get("artifact_rev")


def claim_time(path: Path) -> datetime:
    """When the question entered processing/: the commit that added it there, or the file time when it is not committed."""
    with suppress(GitFailure, GitNotFound, ValueError):
        repo_root = memory_repo_root(path.parent)
        committed = run_git(repo_root, "log", "-1", "--diff-filter=A", "--format=%ct", "--", str(path.resolve().relative_to(repo_root))).strip()
        if committed:
            return datetime.fromtimestamp(int(committed), UTC)
    return datetime.fromtimestamp(path.stat().st_mtime, UTC)


class DoctorRun:
    """One doctor pass over the memory repo; findings go into report."""

    def __init__(self, memory: Memory, report: DoctorReport) -> None:
        self.memory = memory
        self.report = report
        self.module_actions: dict[str, list[RecordFile]] = {}
        self.module_evidence: dict[str, list[RecordFile]] = {}
        self.migration_sha: str | None = None
        self.migrated_roadmaps: dict[str, Roadmap | None] = {}
        self.later_roadmaps: dict[str, list[Roadmap]] = {}
        self.answered_notes: list[RecordFile] = []
        self.decisions: list[RecordFile] = []

    def problem(self, message: str, module: str | None = None) -> None:
        self.report.problems.append(f"module {module}: {message}" if module else message)

    def load(self, folder: Path, prefix: str, kind: str, module: str | None = None) -> list[RecordFile]:
        """Every record file in a folder, each checked against its schema; an unreadable file is a problem, not a crash."""
        records = []
        for path in sorted(folder.glob(f"{prefix}*.md")) if folder.is_dir() else []:
            relative = self.memory.relative(path)
            try:
                record = read_record(path)
            except (ValueError, json.JSONDecodeError) as failure:
                self.problem(f"{relative}: {failure}", module)
                continue
            for record_problem in record_problems(kind, record.fields):
                self.problem(f"{relative}: {record_problem}", module)
            if RECORD_SCHEMAS[kind].has_id and record.fields.get("id") and record.fields["id"] != path.stem:
                self.problem(f"{relative}: id {record.fields['id']} does not match the file name", module)
            owner = module or record.fields.get("from")
            if FIXTURE_TAG in normalised_tags(record.fields):
                self.problem(f"{relative} is tagged {FIXTURE_TAG}: fixture records never live in this memory (remove it, or point {MEMORY_DIR_ENV} at the clone)", owner)
            if record_number(path.stem) in FIXTURE_NUMBERS:
                self.problem(f"{relative} has an id in the reserved fixture range {FIXTURE_RANGE_TEXT}: fixture records never live in this memory", owner)
            records.append(record)
        return records

    def check_tag_form(self, record: RecordFile, module: str | None = None) -> None:
        """Every CLI write stores tags in one form; filters match it exactly, so a hand-written variant is a problem."""
        tags = record.fields.get("tags")
        stored_form = normalised_tag_list(tags)
        if tags is not None and tags != stored_form:
            self.problem(
                f"{self.memory.relative(record.path)}: tags {yaml_value(tags)} are not in the form the CLI writes ({yaml_value(stored_form)}): "
                f"a trimmed, lower-case list without duplicates",
                module,
            )

    def check_decision_sequences(self, decisions: list[RecordFile]) -> None:
        """Each prefix is one global sequence of 4-digit ids from 0001; a gap means a decision was deleted (STANDARD §4, §6.1)."""
        numbers_by_prefix: dict[str, list[int]] = {}
        for decision in decisions:
            match = DECISION_ID_PATTERN.fullmatch(decision.path.stem)
            if not match:
                continue
            if match.group(2) != f"{int(match.group(2)):0{RECORD_NUMBER_WIDTH}d}":
                self.problem(f"{self.memory.relative(decision.path)}: {decision.path.stem} is not a {RECORD_NUMBER_WIDTH}-digit id (STANDARD §4)")
            numbers_by_prefix.setdefault(match.group(1), []).append(int(match.group(2)))
        for prefix in DECISION_PREFIX_ORDER:
            numbers = set(numbers_by_prefix.get(prefix, []))
            for missing in sorted(set(range(1, max(numbers, default=0) + 1)) - numbers - set(FIXTURE_NUMBERS)):
                self.problem(f"decisions: the {prefix} sequence skips {prefix}-{missing:0{RECORD_NUMBER_WIDTH}d} (decisions are never deleted)")

    def check_decision_authority(self, decision: RecordFile) -> None:
        """A D-P is a product decider's product decision, and a product decider's decision is a D-P."""
        relative = self.memory.relative(decision.path)
        fields = decision.fields
        decided_by, category, desk = fields.get("decided_by"), fields.get("category"), fields.get("desk")
        if decision.record_id.startswith(f"{PRODUCT_PREFIX}-"):
            if decided_by not in PRODUCT_DECIDERS:
                self.problem(f"{relative}: a {PRODUCT_PREFIX} decision is decided by {PRODUCT_DECIDERS_PHRASE}, not {decided_by}")
            if category not in PRODUCT_CATEGORIES:
                self.problem(f"{relative}: a {PRODUCT_PREFIX} decision has category {' or '.join(PRODUCT_CATEGORIES)}, not {category}")
            if desk != PRODUCT_DESK:
                self.problem(f"{relative}: a {PRODUCT_PREFIX} decision has desk {PRODUCT_DESK}, not {desk}")
        elif decided_by in PRODUCT_DECIDERS:
            self.problem(f"{relative}: a decision by {decided_by} is a {PRODUCT_PREFIX} decision")
        if decision.record_id.startswith(f"{OWNER_PREFIX}-") and decided_by != OWNER:
            self.problem(f"{relative}: a {OWNER_PREFIX} decision is decided by {OWNER}, not {decided_by}")
        if str(decided_by or "").casefold().startswith(OWNER_AUTHOR_PREFIX) and decided_by not in DECIDING_PEOPLE:
            self.problem(f"{relative}: decided_by {decided_by} is not a person who decides: {WHO_DECIDES}")
        if decided_by and not str(decided_by).startswith(OWNER_AUTHOR_PREFIX) and BARE_PERSON_NAME.match(str(decided_by)):
            self.problem(f"{relative}: decided_by {decided_by!r} names a person without human:")

    def check_product_overrides(self, decisions: list[RecordFile]) -> None:
        """A D-P replaces only its own person's D-P: a conflict between product deciders, or one with the owner, goes to the owner. An agent replaces no person's decision."""
        by_id = {decision.record_id: decision for decision in decisions}
        for decision in decisions:
            decided_by = str(decision.fields.get("decided_by") or "")
            if decided_by not in DECIDING_PEOPLE:
                author = f"an agent decision by {decided_by}" if not decided_by.startswith(OWNER_AUTHOR_PREFIX) else f"a decision by {decided_by}"
                for old_id in as_list(decision.fields.get("supersedes")):
                    if old_id.startswith((f"{OWNER_PREFIX}-", f"{PRODUCT_PREFIX}-")):
                        old = by_id.get(old_id)
                        self.problem(
                            f"{self.memory.relative(decision.path)}: {author} supersedes or revokes {old_id} by {old.fields.get('decided_by') if old else None}; "
                            f"only {OWNER_NAME} replaces a D-T, and a D-P only by its person or {OWNER_NAME}"
                        )
            if not decision.record_id.startswith(f"{PRODUCT_PREFIX}-"):
                continue
            zone = zone_of({"tags": decision.fields.get("tags")})
            if zone:
                self.problem(f"{self.memory.relative(decision.path)}: a {PRODUCT_PREFIX} decision carries {ZONE_TAG_PREFIX}{zone}; a forbidden-zone item goes to {OWNER_NAME}")
            decided_by = decision.fields.get("decided_by")
            for old_id in as_list(decision.fields.get("supersedes")):
                old = by_id.get(old_id)
                old_by = old.fields.get("decided_by") if old else None
                if old_id.startswith(f"{OWNER_PREFIX}-") or (old_id.startswith(f"{PRODUCT_PREFIX}-") and old_by != decided_by):
                    self.problem(
                        f"{self.memory.relative(decision.path)}: a {PRODUCT_PREFIX} decision by {decided_by} supersedes or revokes {old_id} by {old_by}; "
                        f"that conflict goes to {OWNER_NAME}"
                    )

    def check_recategorisations(self, decisions: list[RecordFile]) -> None:
        """A D-T or D-P that supersedes one with the same Decision text and another category is a recategorisation, and needs its approval."""
        by_id = {decision.record_id: decision for decision in decisions}
        for decision in decisions:
            if not is_persons_decision(decision.record_id):
                continue
            for old_id in as_list(decision.fields.get("supersedes")):
                old = by_id.get(old_id)
                if old is None or old.fields.get("category") == decision.fields.get("category") or comparable_text(old.section("Decision")) != comparable_text(decision.section("Decision")):
                    continue
                change = f"{old_id} ({old.fields.get('category') or 'none'} → {decision.fields.get('category') or 'none'})"
                relative = self.memory.relative(decision.path)
                approval_ids = as_list(decision.fields.get("approved_by"))
                if not approval_ids:
                    self.problem(f"{relative}: recategorises {change} without an approval: approved_by must name {OWNER_NAME}'s decision (for a D-P, also the person's own) that authorises it")
                    continue
                problem = recategorisation_approvals_problem(self.memory, old_id, old.fields.get("decided_by"), approval_ids, require_active=False)
                if problem:
                    self.problem(f"{relative}: recategorises {change}, but its approval {problem}")

    def check_decisions(self) -> set[str]:
        decisions = self.decisions = self.load(self.memory.decisions_dir, "D-", "decision")
        decision_ids = {decision.record_id for decision in decisions}
        self.check_decision_sequences(decisions)
        for decision in decisions:
            self.check_decision_authority(decision)
            self.check_tag_form(decision)
        self.check_product_overrides(decisions)
        self.check_recategorisations(decisions)
        for decision in decisions:
            for linked_id in [*as_list(decision.fields.get("supersedes")), *as_list(decision.fields.get("superseded_by"))]:
                if linked_id not in decision_ids:
                    verb = "supersedes" if linked_id in as_list(decision.fields.get("supersedes")) else "is superseded by"
                    self.problem(f"{decision.record_id} {verb} unknown {linked_id}")
        index_path = self.memory.decisions_dir / "INDEX.md"
        if decisions or index_path.exists():
            self.check_decisions_index(index_path, render_decisions_index(decisions))
        return decision_ids

    def check_decisions_index(self, index_path: Path, expected: str) -> None:
        """Its first five columns are facts the decision files hold; its last is wording, so an older wording only warns."""
        actual = index_path.read_text() if index_path.exists() else None
        if actual is None or index_key_cells(actual) != index_key_cells(expected):
            self.problem("decisions/INDEX.md is out of step with the decision files (run any decide, or fix by hand)")
        elif actual != expected:
            self.report.warnings.append(INDEX_OLDER_WORDING)

    def check_questions(self, modules: list[str]) -> list[RecordFile]:
        roadmaps = {module: self.roadmap_or_none(module) for module in modules}
        open_by_text: dict[tuple[str, str], list[RecordFile]] = {}
        questions = [question for folder in self.memory.question_dirs for question in self.load(folder, "Q-", "question", None)]
        for question in questions:
            team = question.fields.get("from")
            roadmap = roadmaps.get(team)
            if BRIEF_FIELD in question.fields:
                self.check_brief(str(question.fields.get("module")), question.record_id, question.fields[BRIEF_FIELD], answered=question.fields.get("status") == "answered")
            for item_id in as_list(question.fields.get("feature")):
                if roadmap and item_id not in roadmap.item_ids():
                    self.problem(f"{question.record_id} names unknown feature or iteration {item_id}", team)
            if question.fields.get("status") in OPEN_QUESTION_STATUSES:
                open_by_text.setdefault((team, one_line(question.section("Question")).casefold()), []).append(question)
        for question in questions:
            self.note_untagged_owner_only_subject(question)
            self.check_tag_form(question, question.fields.get("from"))
            self.note_old_claim(question)
        for (team, _), same_questions in open_by_text.items():
            if len(same_questions) > 1:
                ids = " and ".join(question.record_id for question in same_questions)
                self.report.notes.append(f"module {team}: {ids} are open with the same question: {one_line(same_questions[0].section('Question'))}")
        return questions

    def check_brief(self, module: str, record_id: str, pointer: object, answered: bool = False) -> None:
        """A pointer leads to exactly one heading that holds the record's anchor, the section the Control Plane renders (STANDARD §6.9)."""
        problem = brief_problem(self.memory, module, record_id, pointer)
        if problem:
            if answered:
                self.problem(f"{record_id} {problem}; an answered question keeps its brief, so restore the file or the anchor <a id=\"{record_id}\"></a> in it", module)
                return
            command = f"ask {module} {record_id} --question …" if QUESTION_ID_PATTERN.fullmatch(record_id) else f"feature {module} {record_id}"
            self.problem(f"{record_id} {problem}; point it again with harness {command} --brief <file>.md, or clear it with --brief none", module)
            return
        file_name = BRIEF_POINTER_PATTERN.fullmatch(str(pointer)).group(2)
        anchor = f'<a id="{record_id}"></a>'
        domain_text = (self.memory.module_dir(module) / "domain" / file_name).read_text()
        anchored = [line for line in unfenced_lines(domain_text) if record_id in BRIEF_ANCHOR_PATTERN.findall(line)]
        if not anchored:
            self.problem(f"{record_id} brief {pointer}: {file_name} has no {anchor}; write it into the brief's heading", module)
        elif len(anchored) > 1:
            self.problem(f"{record_id} brief {pointer}: {file_name} gives {anchor} {len(anchored)} times; keep it once, in the brief's heading", module)
        elif not BRIEF_HEADING_PATTERN.match(anchored[0]):
            self.problem(f"{record_id} brief {pointer}: {file_name} holds {anchor} on a line that is no heading; move it into the brief's heading", module)

    def note_old_claim(self, question: RecordFile) -> None:
        """A claim older than CLAIM_AGE_LIMIT may belong to a session that ended; escalated questions and held answers wait in processing/ on purpose."""
        if question.path.parent != self.memory.processing_dir or question.fields.get("status") not in OPEN_QUESTION_STATUSES:
            return
        if question.fields.get(LEAD_ANSWER_FIELD) or is_escalated(self.memory, question):
            return
        claimed_at = claim_time(question.path)
        if datetime.now(UTC) - claimed_at > CLAIM_AGE_LIMIT:
            self.report.notes.append(
                f"module {question.fields.get('from')}: {question.record_id} was claimed more than {CLAIM_AGE_LIMIT // timedelta(hours=1)} hours ago ({claimed_at:%Y-%m-%dT%H:%MZ}) and is not answered; "
                f"answer it, or hand it back with harness claim --release {question.record_id}"
            )

    def note_untagged_owner_only_subject(self, question: RecordFile) -> None:
        """A question that names an owner-only subject and has neither tag gets a note until the owner answers it or the lead tags it."""
        tags = normalised_tags(question.fields)
        if tags & {OWNER_ONLY_TAG, PRECEDENT_OK_TAG} or question.fields.get("kind") == AUTHORIZATION_KIND or zone_of(question.fields):
            return
        if any(decision.fields.get("question") == question.record_id and decision.fields.get("decided_by") == OWNER for decision in self.decisions):
            return
        if question.fields.get("status") == "answered":
            note = answered_note(self.memory, question.record_id)
            if note is None or note.fields.get("answered_by") == OWNER:
                return
        subject = owner_only_subject(question)
        if subject:
            self.report.notes.append(
                f"module {question.fields.get('from')}: {question.record_id} names {subject} and has no {OWNER_ONLY_TAG} or {PRECEDENT_OK_TAG} tag; "
                f"until {OWNER_NAME} answers it or the lead tags it, no precedent or lead answer settles it"
            )

    def check_outbox(self) -> None:
        """Each outbox note against its §6.3 schema; answered notes are kept for the provenance check."""
        outbox_root = self.memory.root / "outbox"
        for kind in ("answered", "corrected", "escalated", HELD_STATUS):
            for team_dir in sorted(outbox_root.iterdir()) if outbox_root.is_dir() else []:
                for path in sorted(team_dir.glob(f"*.{kind}.md")):
                    try:
                        note = read_record(path)
                    except (ValueError, json.JSONDecodeError) as failure:
                        self.problem(f"{self.memory.relative(path)}: {failure}", team_dir.name)
                        continue
                    for record_problem in record_problems(kind, note.fields):
                        self.problem(f"{self.memory.relative(path)}: {record_problem}", team_dir.name)
                    if kind == "answered":
                        self.answered_notes.append(note)

    def roadmap_or_none(self, module: str) -> Roadmap | None:
        path = self.memory.module_dir(module) / "roadmap.json"
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text())
        except ValueError:
            return None
        return Roadmap(path, data) if isinstance(data, dict) else None

    def check_roadmap(self, module: str) -> None:
        path = self.memory.module_dir(module) / "roadmap.json"
        if not path.exists():
            return
        try:
            data = json.loads(path.read_text())
        except ValueError as failure:
            self.problem(f"roadmap.json is not valid JSON ({failure})", module)
            return
        if not isinstance(data, dict):
            self.problem(f"{self.memory.relative(path)} is not a JSON object; fix it by hand first", module)
            return
        roadmap = Roadmap(path, data)
        prefix = data.get("feature_prefix")
        for key in ("schema_version", "module", "feature_prefix", "iterations", "features"):
            if key not in data:
                self.problem(f"roadmap.json: missing {key}", module)
        for iteration in roadmap.iterations:
            if iteration.get("acceptance") and not iteration.get("artifact_rev"):
                migrated_from = self.pre_standard_source(module, iteration, "iteration")
                if migrated_from:
                    note = f"iteration {iteration.get('id')} is pre-standard (migrated from {migrated_from}): it has acceptance but no artifact_rev until evidence is written"
                    self.report.notes.append(f"module {module}: {note}")
                else:
                    self.problem(f"iteration {iteration.get('id')} has acceptance but no artifact_rev", module)
        for cycle in dependency_cycles(roadmap.features):
            self.problem(f"features form a dependency cycle: {' → '.join(cycle)}", module)
        for feature in roadmap.features:
            for linked_id in as_list(feature.get("parallel_with")):
                if linked_id == feature.get("id"):
                    self.problem(f"feature {feature.get('id')} runs parallel with itself", module)
                elif roadmap.feature(linked_id) is None:
                    self.problem(f"feature {feature.get('id')} runs parallel with unknown feature {linked_id}", module)
        for feature in roadmap.features:
            if prefix and not str(feature.get("id", "")).startswith(f"{prefix}-"):
                self.problem(f"feature {feature.get('id')} does not start with the prefix {prefix}-", module)
            if feature.get("status") not in FEATURE_STATUSES:
                self.problem(f"feature {feature.get('id')} status {feature.get('status')!r} not in {FEATURE_STATUSES}", module)
            if BRIEF_FIELD in feature:
                self.check_brief(module, str(feature.get("id")), feature[BRIEF_FIELD])
            if roadmap.iteration(feature.get("iteration")) is None:
                self.problem(f"feature {feature.get('id')} names unknown iteration {feature.get('iteration')}", module)
            for linked_id in as_list(feature.get("depends_on")):
                if roadmap.feature(linked_id) is None:
                    self.problem(f"feature {feature.get('id')} depends on unknown feature {linked_id}", module)
            iteration_items = (roadmap.iteration(feature.get("iteration")) or {}).get("acceptance") or []
            # An item whose id the iteration does not hold is the feature's own (STANDARD §6.10), so it repeats nothing.
            held_ids = {str(held).split(":")[0] for held in iteration_items}
            for item in feature.get("acceptance") or []:
                item_id = str(item).split(":")[0]
                if item_id in held_ids and item not in iteration_items:
                    self.report.warnings.append(f"module {module}: feature {feature.get('id')} acceptance {item_id} is not repeated verbatim from its iteration")

    def all_correctors(self) -> dict[str, list[str]]:
        return correctors_by_id([action for actions in self.module_actions.values() for action in actions])

    def report_finding(self, finding: CorrectableFinding, module: str | None) -> None:
        if finding.corrected_by:
            note = f"{finding.message} (corrected by {', '.join(finding.corrected_by)})"
            self.report.notes.append(f"module {module}: {note}" if module else note)
        else:
            self.problem(finding.message, module)

    def check_record_file_names(self, modules: list[str]) -> None:
        """A record file whose name is not its id pattern is invisible to the CLI, so doctor names it."""
        folders = [
            (self.memory.decisions_dir, DECISION_ID_PATTERN.pattern, None),
            *[(folder, QUESTION_ID_PATTERN.pattern, None) for folder in self.memory.question_dirs],
            (self.memory.escalations_dir, r"E-[0-9]+", None),
            *[(self.memory.module_dir(module) / "actions", rf"A-{re.escape(module)}-[0-9]+", module) for module in modules],
            *[(self.memory.module_dir(module) / "evidence", rf"EV-{re.escape(module)}-[0-9]+", module) for module in modules],
        ]
        for folder, id_pattern, module in folders:
            for path in sorted(folder.glob("*.md")) if folder.is_dir() else []:
                if path.name != "INDEX.md" and not re.fullmatch(id_pattern, path.stem):
                    self.problem(f"{self.memory.relative(path)} is not named as a record file ({id_pattern}.md)", module)

    def migration_commit(self) -> str | None:
        """The commit that added archive/.migrated, the migration itself; None before a migration."""
        if self.migration_sha is None:
            self.migration_sha = ""
            with suppress(GitFailure, GitNotFound, ValueError):
                repo_root = memory_repo_root(self.memory.root)
                marker = self.memory.root.resolve().relative_to(repo_root) / MIGRATION_MARKER
                added_by = run_git(repo_root, "log", "--diff-filter=A", "--format=%H", "--", str(marker)).split()
                self.migration_sha = added_by[-1] if added_by else ""
        return self.migration_sha or None

    def check_migration_marker(self) -> None:
        """Once a commit added archive/.migrated, the file stays: without it nothing anchors the pre-standard notes."""
        migration_sha = self.migration_commit()
        if migration_sha and not (self.memory.root / MIGRATION_MARKER).exists():
            short_sha = migration_sha[:SHORT_SHA_LENGTH]
            self.problem(f"{MIGRATION_MARKER} is missing, but commit {short_sha} added it as the migration marker; restore it: git checkout {short_sha} -- {MIGRATION_MARKER}")

    def committed_roadmap(self, repo_root: Path, commit_sha: str, roadmap_path: Path) -> Roadmap:
        """A revision that is not a JSON object raises ValueError, so every reader skips it as it skips invalid JSON."""
        data = json.loads(run_git(repo_root, "show", f"{commit_sha}:{roadmap_path}"))
        if not isinstance(data, dict):
            raise ValueError(f"{roadmap_path} at {commit_sha} is not a JSON object")
        return Roadmap(roadmap_path, data)

    def roadmap_in_repo(self, module: str) -> tuple[Path, Path] | None:
        """The memory repo root and the module's roadmap.json relative to it, once there is a migration commit."""
        if not self.migration_commit():
            return None
        with suppress(GitFailure, GitNotFound, ValueError):
            repo_root = memory_repo_root(self.memory.root)
            return repo_root, self.memory.module_dir(module).resolve().relative_to(repo_root) / "roadmap.json"
        return None

    def migrated_roadmap(self, module: str) -> Roadmap | None:
        """The module's roadmap.json exactly as the migration commit wrote it."""
        if module not in self.migrated_roadmaps:
            self.migrated_roadmaps[module] = None
            located = self.roadmap_in_repo(module)
            if located:
                repo_root, roadmap_path = located
                with suppress(GitFailure, GitNotFound, ValueError):
                    self.migrated_roadmaps[module] = self.committed_roadmap(repo_root, self.migration_commit(), roadmap_path)
        return self.migrated_roadmaps[module]

    def roadmaps_after_migration(self, module: str) -> list[Roadmap]:
        """Every committed revision of the module's roadmap.json after the migration commit; an unreadable revision is skipped."""
        if module not in self.later_roadmaps:
            self.later_roadmaps[module] = []
            located = self.roadmap_in_repo(module)
            if located:
                repo_root, roadmap_path = located
                with suppress(GitFailure, GitNotFound):
                    for commit_sha in run_git(repo_root, "log", "--format=%H", f"{self.migration_commit()}..HEAD", "--", str(roadmap_path)).split():
                        with suppress(GitFailure, ValueError):
                            self.later_roadmaps[module].append(self.committed_roadmap(repo_root, commit_sha, roadmap_path))
        return self.later_roadmaps[module]

    def pre_standard_source(self, module: str, item: dict, kind: str) -> str | None:
        """The migrated item's first legacy id when the same item, in the same state, stood in the migration commit and in every revision since.

        So a reopened item set back by hand, or a new item written under a migrated id, is judged by the current rules.
        """
        migrated = self.migrated_roadmap(module)
        original = migrated.item(kind, item.get("id")) if migrated else None
        if original is None or (kind == "iteration" and (original.get("artifact_rev") or not original.get("acceptance"))):
            return None
        revisions = [later.item(kind, item.get("id")) for later in self.roadmaps_after_migration(module)] + [item]
        if any(revision is None or not same_pre_standard_item(original, revision, kind) for revision in revisions):
            return None
        return next(iter(as_list(original.get("legacy_ids"))), "the migration")

    def check_done_features(self, module: str) -> None:
        """A feature marked done whose evidence or review no longer holds is a problem (STANDARD §6.10)."""
        roadmap = self.roadmap_or_none(module)
        correctors = self.all_correctors()
        evidence = self.module_evidence.get(module, [])
        for feature in roadmap.features if roadmap else []:
            if feature.get("status") == "done" and not feature_done(roadmap, feature, evidence):
                report = feature_report(feature, evidence)
                migrated_step = self.pre_standard_source(module, feature, "feature")
                if migrated_step and not feature.get("acceptance"):
                    note = f"feature {feature.get('id')} is pre-standard (migrated from {migrated_step} as done, before reviews were recorded): {'; '.join(report.problems())}"
                    self.report.notes.append(f"module {module}: {note}")
                else:
                    message = f"feature {feature.get('id')} is done but STANDARD §6.10 no longer holds: {'; '.join(report.problems())}"
                    self.report_finding(CorrectableFinding(message, correctors.get(str(feature.get("id")), [])), module)

    def check_domain_index(self, module: str) -> None:
        """Each claim is listed in its file's INDEX row, and an INDEX claim range reaches the highest claim (STANDARD §6.9)."""
        anchors = claim_anchors(self.memory, module)
        if not anchors:
            return
        index_path = self.memory.module_dir(module) / "domain" / "INDEX.md"
        if not index_path.is_file():
            self.problem("domain/ holds claims but has no INDEX.md", module)
            return
        index_text = index_path.read_text()
        index_lines = index_text.splitlines()
        for claim_id in sorted(anchors, key=record_number):
            for topic_path in anchors[claim_id]:
                row = find_index_row(index_lines, topic_path.name)
                if row is None or record_number(claim_id) not in row_claim_numbers(row.cells[DOMAIN_INDEX_HOLDS_CELL]):
                    self.problem(f"domain/INDEX.md does not list {claim_id} in the row of {topic_path.name}", module)
        highest = max(record_number(claim_id) for claim_id in anchors)
        for claim_range in CLAIM_RANGE_LINE_PATTERN.finditer(index_text[: index_scope_end(index_text)]):
            if int(claim_range.group(2)) < highest:
                last_listed = f"K-{claim_range.group(2)}"
                self.problem(f"domain/INDEX.md gives the claim range {claim_range.group(1)} to {last_listed}, but the highest claim is K-{highest:0{CLAIM_NUMBER_WIDTH}d}", module)

    def check_module_records(self, module: str, decision_ids: set[str], known_ids: set[str]) -> None:
        module_dir = self.memory.module_dir(module)
        actions = self.module_actions[module]
        action_ids = {action.record_id for action in actions}
        for correction in actions:
            if correction.fields.get("kind") == CORRECTION_ACTION_KIND:
                for corrected_id in comma_list(correction.fields.get("target")):
                    if corrected_id not in action_ids and corrected_id not in known_ids:
                        self.problem(f"{correction.record_id} corrects unknown {corrected_id}", module)
        for finding in outcome_link_findings(actions, correctors_by_id(actions)):
            self.report_finding(finding, module)
        qa_path = module_dir / "qa.md"
        if qa_path.exists():
            for block in re.split(r"(?=^## )", qa_path.read_text(), flags=re.MULTILINE):
                heading, decision_match = QA_BLOCK_PATTERN.match(block), QA_DECISION_PATTERN.search(block)
                if heading and decision_match and decision_match.group(1).strip() != PRE_STANDARD_DECISION and decision_match.group(1).strip() not in decision_ids:
                    self.problem(f"qa.md block {heading.group(1)} names unknown decision {decision_match.group(1).strip()}", module)
        for claim_id, paths in claim_anchors(self.memory, module).items():
            if len(paths) > 1:
                self.problem(f"knowledge anchor {claim_id} appears {len(paths)} times", module)
            if record_number(claim_id) in FIXTURE_NUMBERS:
                self.problem(f"knowledge anchor {claim_id} has an id in the reserved fixture range {FIXTURE_RANGE_TEXT}: fixture records never live in this memory", module)

    def check_author_provenance(self, questions: list[RecordFile], decisions: list[RecordFile]) -> None:
        """Only a human:* answer or decision is user-confirmed; a lead's or a default's says observed."""
        correctors = self.all_correctors()
        answers = [(note.fields.get("question"), note) for note in self.answered_notes] + [(question.record_id, question) for question in questions if question.fields.get("answered_by")]
        for question_id, answer in answers:
            answered_by = str(answer.fields.get("answered_by") or "")
            if answered_by and answer.fields.get("provenance") == "user-confirmed" and answer_provenance(answered_by) != "user-confirmed":
                message = f"{self.memory.relative(answer.path)}: answer by {answered_by} is user-confirmed, but only a human:* answer is"
                self.report_finding(CorrectableFinding(message, correctors.get(str(question_id), [])), question_team(question_id))
        for decision in decisions:
            decided_by = str(decision.fields.get("decided_by") or "")
            if decided_by and decision.fields.get("provenance") == "user-confirmed" and answer_provenance(decided_by) != "user-confirmed":
                message = f"{self.memory.relative(decision.path)}: decision by {decided_by} is user-confirmed, but only a human:* decision is"
                self.report_finding(CorrectableFinding(message, correctors.get(decision.record_id, [])), None)

    def check_inferred_answers(self) -> None:
        """An inferred answer cites D-Ts and rests on an agent decision with all four criteria; while it awaits a veto its D-Ts are active and no part 3 limit applies."""
        for note in self.answered_notes:
            answered_by = str(note.fields.get("answered_by") or "")
            if not is_inferred_answer(answered_by):
                continue
            question_id = str(note.fields.get("question"))
            relative, team = self.memory.relative(note.path), question_team(question_id)
            decision = self.memory.decision(str(note.fields.get("decision")))
            if decision is None:
                self.problem(f"{relative}: inferred answer rests on unknown decision {note.fields.get('decision')}", team)
                continue
            awaiting = decision.fields.get("status") == "pending-review"
            question = self.memory.question(question_id)
            for answer_problem in inferred_answer_problems(self.memory, answered_by, decision, require_active=awaiting, stale_hint=f"re-answer {question_id} or ask {OWNER_NAME}", question=question):
                self.problem(f"{relative}: inferred answer {answer_problem}", team)
            if not str(note.fields.get("differences") or "").strip():
                self.problem(f"{relative}: inferred answer records no differences (no_material_difference needs --differences)", team)
            bar = owner_only_bar(self.memory, question) if question and awaiting else None
            if bar:
                self.problem(f"{relative}: inferred answer settles {question_id}, which {bar}", team)

    def check_marker_history(self, record: RecordFile, commit_sha: str, last_markers: dict[str, set[str]]) -> None:
        """A committed revision that drops a protective marker names the owner's decision on the question in markers_lifted_by."""
        markers = protective_markers(record.fields)
        removed = sorted(last_markers.get(record.record_id, set()) - markers)
        approval_id = str(record.fields.get(MARKERS_LIFTED_FIELD) or "")
        if removed and (not approval_id or marker_lift_problem(self.memory, record.record_id, approval_id, require_active=False)):
            self.problem(f"{record.record_id} drops {', '.join(removed)} at {commit_sha[:SHORT_SHA_LENGTH]} without {OWNER_NAME}'s decision ({MARKERS_LIFTED_FIELD})", record.fields.get("from"))
        last_markers[record.record_id] = markers

    def check_digests(self) -> None:
        """Every digest file is named by its day, its rows are well formed, and each decision has at most one filled Verdict cell across digest/."""
        decisions = {decision.record_id: decision for decision in self.decisions}
        filled_in: dict[str, list[str]] = {}
        for path in digest_files(self.memory):
            relative = self.memory.relative(path)
            day = digest_file_day(path)
            if day is None:
                self.problem(f"{relative}: a digest file is named digest/YYYY-MM-DD.md (harness digest build --date YYYY-MM-DD)")
                continue
            digest = parse_digest(day, path.read_text())
            for malformed in digest.malformed:
                self.problem(f"{relative} has a malformed table row ({malformed.description()}); restore it from git, as harness digest build will not rebuild the file")
            for row in digest.decisions:
                if row.verdict:
                    filled_in.setdefault(row.decision_id, []).append(relative)
                self.check_digest_row(relative, row, decisions.get(row.decision_id))
        for decision_id, files in filled_in.items():
            if len(files) > 1:
                self.problem(f"{decision_id} has a filled Verdict cell in more than one digest file: {', '.join(files)}")

    def check_digest_row(self, relative: str, row: DigestDecisionRow, decision: RecordFile | None) -> None:
        """A cell is empty or a CLI form; `no` leaves the decision revoked and `clarify` superseded; `ok` left pending-review (a later correction may move it on, §7)."""
        if row.verdict and not VERDICT_CELL_PATTERN.fullmatch(row.verdict):
            self.problem(f"{relative}: {row.decision_id} has the verdict cell {row.verdict!r}; only harness verdict writes it, as {VERDICT_FORMS}")
        if decision is None:
            self.problem(f"{relative}: {row.decision_id} is not a known decision")
            return
        status, word = decision.fields.get("status"), row.verdict.partition(":")[0]
        if row.verdict and status == "pending-review":
            self.problem(f"{relative}: {row.decision_id} has the verdict {row.verdict} but is still pending-review; only harness verdict {row.decision_id} … writes the cell (STANDARD §6.7)")
        elif word in VERDICT_KINDS and status != VERDICT_KINDS[word].change:
            self.problem(f"{relative}: {row.decision_id} has the verdict {word} but is {status} ({word} leaves it {VERDICT_KINDS[word].change})")

    def check_text_history(self) -> None:
        """A question's or decision's text changes between committed revisions only with a reword marker."""
        try:
            repo_root = memory_repo_root(self.memory.root)
            record_folders = [self.memory.relative(folder) for folder in [*self.memory.question_dirs, self.memory.decisions_dir]]
            log = run_git(repo_root, "log", "--reverse", "--format=%x1e%H", "--name-only", "--no-renames", "--", *record_folders)
        except (GitFailure, GitNotFound):
            return
        last_text: dict[str, str] = {}
        last_wording: dict[str, tuple[str, str]] = {}
        last_markers: dict[str, set[str]] = {}
        correctors = self.all_correctors()
        for commit_entry in log.split(LOG_RECORD_SEPARATOR):
            commit_lines = [line for line in commit_entry.splitlines() if line.strip()]
            if not commit_lines:
                continue
            commit_sha, paths = commit_lines[0], commit_lines[1:]
            for path in paths:
                record_name = Path(path).name
                if not record_name.endswith(".md") or record_name == "INDEX.md":
                    continue
                with suppress(GitFailure, ValueError, json.JSONDecodeError):
                    record = parse_record_text(Path(path), run_git(repo_root, "show", f"{commit_sha}:{path}"))
                    kind, heading = ("question", "Question") if record_name.startswith("Q-") else ("decision", "Decision")
                    record_text = one_line(f"{body_title(record.body)} | {record.section(heading)}")
                    record_id = record.record_id
                    reworded_from = one_line(str(record.fields.get(REWORDED_FROM_FIELD) or ""))
                    marked = bool(reworded_from) and reworded_from in last_wording.get(record_id, ())
                    if record_id in last_text and last_text[record_id] != record_text and not marked:
                        message = f"{record_id} {kind} text changes at {commit_sha[:SHORT_SHA_LENGTH]} without --reword"
                        self.report_finding(CorrectableFinding(message, correctors.get(record_id, [])), record.fields.get("from") if kind == "question" else None)
                    last_text[record_id] = record_text
                    last_wording[record_id] = (one_line(record.section(heading)), one_line(body_title(record.body)))
                    if kind == "question":
                        self.check_marker_history(record, commit_sha, last_markers)

    def check_progress_headings(self, module: str) -> None:
        """The Desk matches a progress block only on the FULL session id, so a heading that names a session by a short prefix is a NOTE (old blocks have them)."""
        progress_path = self.memory.module_dir(module) / "progress.md"
        if not progress_path.is_file():
            return
        prefixes = [match.group(1) for heading in PROGRESS_HEADING_PATTERN.finditer(progress_path.read_text()) if (match := SESSION_PREFIX_PATTERN.search(heading.group(0)))]
        if prefixes:
            self.report.notes.append(
                f"module {module}: progress.md has {len(prefixes)} heading(s) that name a session by a short session prefix ({', '.join(dict.fromkeys(prefixes))}); "
                "write the full session id, (session <full id>), from the SessionStart line"
            )

    def recent_texts(self, cutoff: datetime) -> list[str]:
        """Every record recorded since the cutoff, and every progress block dated since then, as text."""
        folders = [self.memory.decisions_dir, *self.memory.question_dirs, self.memory.escalations_dir]
        outbox_root = self.memory.root / "outbox"
        folders += sorted(path for path in outbox_root.iterdir() if path.is_dir()) if outbox_root.is_dir() else []
        folders += [self.memory.module_dir(module) / kind for module in self.memory.modules() for kind in ("evidence", "actions")]
        cutoff_time, cutoff_date = cutoff.strftime("%Y-%m-%dT%H:%M:%SZ"), cutoff.strftime("%Y-%m-%d")
        texts = []
        for path in (path for folder in folders if folder.is_dir() for path in sorted(folder.glob("*.md"))):
            with suppress(ValueError, json.JSONDecodeError):
                if str(read_record(path).fields.get("recorded_at") or "") >= cutoff_time:
                    texts.append(path.read_text())
        for module in self.memory.modules():
            progress_path = self.memory.module_dir(module) / "progress.md"
            if progress_path.is_file():
                blocks = re.split(r"(?=^## )", progress_path.read_text(), flags=re.MULTILINE)
                texts += [block for block in blocks if (heading := PROGRESS_HEADING_PATTERN.match(block)) and heading.group(1) >= cutoff_date]
        return texts

    def long_in_progress(self, module: str, cutoff: datetime) -> list[str]:
        """Features in_progress in the working roadmap and in every committed revision back to the first one older than the cutoff."""
        roadmap = self.roadmap_or_none(module)
        unbroken = {str(feature.get("id")) for feature in roadmap.features if feature.get("status") == "in_progress"} if roadmap else set()
        if not unbroken:
            return []
        try:
            repo_root = memory_repo_root(self.memory.root)
            roadmap_path = self.memory.module_dir(module).resolve().relative_to(repo_root) / "roadmap.json"
            revisions = [entry.split("\x1f") for entry in run_git(repo_root, "log", "--format=%H%x1f%cI", "--", str(roadmap_path)).splitlines() if entry]
            for commit_sha, committed_at in revisions:
                revision = self.committed_roadmap(repo_root, commit_sha, roadmap_path)
                unbroken = {feature_id for feature_id in unbroken if (revision.feature(feature_id) or {}).get("status") == "in_progress"}
                if not unbroken:
                    return []
                if datetime.fromisoformat(committed_at) < cutoff:
                    return sorted(unbroken)
        except (GitFailure, GitNotFound, ValueError, json.JSONDecodeError):
            return []
        return []

    def check_stale_in_progress(self, modules: list[str]) -> None:
        """A feature in_progress for more than STALE_IN_PROGRESS_DAYS that no recent record or progress block names is a NOTE; memory only, no network."""
        cutoff = datetime.now(UTC) - timedelta(days=STALE_IN_PROGRESS_DAYS)
        stale = {module: features for module in modules if (features := self.long_in_progress(module, cutoff))}
        if not stale:
            return
        texts = self.recent_texts(cutoff)
        for module, features in stale.items():
            for feature_id in features:
                naming = re.compile(rf"(?<![A-Za-z0-9]){re.escape(feature_id)}(?![0-9])")
                if not any(naming.search(text) for text in texts):
                    self.report.notes.append(
                        f"module {module}: feature {feature_id} has been in_progress for more than {STALE_IN_PROGRESS_DAYS} days, and no record or progress block "
                        f"from the last {STALE_IN_PROGRESS_DAYS} days names it; move it on, or set it blocked or pending"
                    )

    def check_conversations(self, records: list[RecordFile], modules: list[str]) -> None:
        """A conversation folder belongs to a record, of any kind that has a history; a killed write's leftover names the command that clears it; a line of the
        record that names a file HEAD does not hold is a warning, not a problem: install needs no problem, and slice 1 has no
        repair for it."""
        root = self.memory.root / CONVERSATIONS_FOLDER
        folders = sorted(path.name for path in root.iterdir() if path.is_dir()) if root.is_dir() else []
        module_folders = [self.memory.module_dir(module) / kind for module in modules for kind in ("evidence", "actions")]
        record_folders = [*self.memory.question_dirs, self.memory.escalations_dir, self.memory.decisions_dir, *module_folders]
        record_ids = {path.stem for folder in record_folders if folder.is_dir() for path in folder.glob("*.md")}  # by file name, unparsed: an unreadable record is reported by load, and is still in the memory
        roadmaps = [self.roadmap_or_none(module) for module in modules if (self.memory.module_dir(module) / ROADMAP_FILE_NAME).exists()]
        record_ids.update(str(feature.get("id")) for roadmap in roadmaps if roadmap for feature in roadmap.features)
        for record_id in folders:
            may_be_a_feature = None in roadmaps and not any(id_pattern.fullmatch(record_id) for id_pattern in (*TAGGED_RECORD_ID_PATTERNS, MODULE_RECORD_ID))
            if record_id not in record_ids and not may_be_a_feature:  # a roadmap nobody can read may hold this very feature
                self.problem(f"{CONVERSATIONS_FOLDER}/{record_id}/ holds conversations of {record_id}, which is not in the memory; restore the record from git history, or move the folder out of the memory")
        try:
            repo_root = memory_repo_root(self.memory.root)
        except (GitFailure, GitNotFound):
            return  # the memory repo's own findings say so
        for record in records:
            if record.record_id in folders or record.section(CONVERSATIONS_SECTION).strip():
                try:
                    self.check_conversation_state(repo_root, record)
                except GitFailure as failure:  # a timeout too: nothing above doctor catches it, and the later records still need checking
                    self.problem(f"git could not read the conversations of {record.record_id}: {failure}; run harness doctor again once git answers, so a leftover is not missed")

    def check_conversation_state(self, repo_root: Path, record: RecordFile) -> None:
        state = conversation_state(self.memory, repo_root, record, record.path.read_text(), conversation_files_in_head(self.memory, repo_root, record.record_id))
        clear = f"run harness {CLEAR_COMMAND} {record.record_id}"
        for file in state.files:
            self.problem(f"{self.memory.relative(file)} is left from a killed conversation write; {clear}")
        for named in state.own_lines:
            self.problem(f"{self.memory.relative(record.path)} holds the uncommitted line of a killed conversation write, which names {named}; {clear}")
        for path in state.residuals:
            self.report.warnings.append(f"{record.record_id}'s Conversations line names {path}, which is not in the memory; it is not repaired in slice 1, and a turn found lost reopens D-T-0190")

    def check_bottom_lines(self, questions: list[RecordFile], escalations: list[RecordFile], modules: list[str]) -> None:
        """Every open record gets its bottom line once: a missing one is a warning, never a problem, so an upgrade's doctor gate still passes."""
        lacking_questions = [
            question for question in questions
            if question.fields.get("status") in OPEN_QUESTION_STATUSES and not has_bottom_line(question.fields.get(BOTTOM_LINE_FIELD))
        ]
        for team in sorted({str(question.fields.get("from")) for question in lacking_questions}):
            team_questions = [question for question in lacking_questions if str(question.fields.get("from")) == team]
            self.warn_missing(team, NO_BOTTOM_LINE_ASKED, [question.record_id for question in team_questions if not question.fields.get(LEAD_ANSWER_FIELD)])
            self.warn_missing(team, NO_BOTTOM_LINE_HELD, [question.record_id for question in team_questions if question.fields.get(LEAD_ANSWER_FIELD)])
        for module in modules:
            roadmap = self.roadmap_or_none(module)
            features = [feature for feature in (roadmap.features if roadmap else []) if isinstance(feature, dict)]
            self.warn_missing(module, NO_BOTTOM_LINE_FEATURES, [
                str(feature.get("id")) for feature in features
                if feature.get("status") in OPEN_FEATURE_STATUSES and not has_bottom_line(feature.get(BOTTOM_LINE_FIELD))
            ])
        self.warn_missing(None, NO_BOTTOM_LINE_ESCALATIONS, [
            escalation.record_id for escalation in escalations
            if escalation.fields.get("status") == OPEN_ESCALATION_STATUS and not has_bottom_line(escalation.fields.get(BOTTOM_LINE_FIELD))
        ])

    def warn_missing(self, module: str | None, template: str, record_ids: list[str]) -> None:
        if record_ids:
            line = template.format(ids=", ".join(sorted(record_ids, key=record_number)), module=module, owner=OWNER_NAME)
            self.report.warnings.append(f"module {module}: {line}" if module else line)

    def run(self) -> None:
        modules = self.memory.modules()
        decision_ids = self.check_decisions()
        questions = self.check_questions(modules)
        escalations = self.load(self.memory.escalations_dir, "E-", "escalation")
        self.check_outbox()
        self.module_actions = {module: self.load(self.memory.module_dir(module) / "actions", f"A-{module}-", "action", module) for module in modules}
        self.module_evidence = {module: self.load(self.memory.module_dir(module) / "evidence", f"EV-{module}-", "evidence", module) for module in modules}
        evidence = [record for records in self.module_evidence.values() for record in records]
        roadmap_item_ids = {str(item.get("id")) for module in modules if (roadmap := self.roadmap_or_none(module)) for item in [*roadmap.iterations, *roadmap.features]}
        answered_question_ids = {str(note.fields.get("question")) for note in self.answered_notes}
        known_ids = decision_ids | {record.record_id for record in [*questions, *escalations, *evidence]} | answered_question_ids | roadmap_item_ids
        self.check_record_file_names(modules)
        self.check_migration_marker()
        for module in modules:
            self.check_roadmap(module)
            self.check_module_records(module, decision_ids, known_ids)
            self.check_done_features(module)
            self.check_domain_index(module)
            self.check_progress_headings(module)
        self.check_stale_in_progress(modules)
        self.check_author_provenance(questions, self.decisions)
        self.check_inferred_answers()
        self.check_digests()
        self.check_text_history()
        self.check_conversations([*questions, *escalations, *self.decisions], modules)
        self.check_bottom_lines(questions, escalations, modules)


def git_config_value(repo_root: Path, key: str) -> str | None:
    try:
        return run_git(repo_root, "config", "--get", key).strip() or None
    except GitTimeout:
        raise
    except GitFailure:
        return None


def uncommitted_paths(repo_root: Path, pathspec: str | None = None, *, every_untracked_file: bool = False) -> list[str]:
    """What `git status` lists, relative to the repo root: everything, or what lies under `pathspec`. An untracked folder is listed
    as the folder, or with `every_untracked_file` as each file in it."""
    options = ["--untracked-files=all"] if every_untracked_file else []
    entries = iter(run_git(repo_root, "status", "--porcelain", "-z", *options, *(["--", pathspec] if pathspec else [])).split("\0"))
    paths: list[str] = []
    for entry in entries:
        if not entry:
            continue
        paths.append(entry[PORCELAIN_STATUS_WIDTH:])
        if entry[0] in "RC":
            next(entries, None)  # a rename or copy is followed by its original path
    return paths


def commits_without_reason(repo_root: Path) -> int:
    try:
        bodies = run_git(repo_root, "log", "--format=%x1e%b").split(LOG_RECORD_SEPARATOR)
    except GitTimeout:
        raise
    except GitFailure:
        return 0
    return sum(1 for body in bodies if body.strip().split("\n\n")[0].strip() == NO_REASON)


def index_lock_path(repo_root: Path) -> Path:
    """Where git keeps this repo's index lock; git names it, because a worktree or a GIT_DIR moves it."""
    lock_path = Path(run_git(repo_root, "rev-parse", "--git-path", "index.lock").strip())
    return lock_path if lock_path.is_absolute() else repo_root / lock_path


def stale_index_lock(repo_root: Path) -> Path | None:
    with suppress(GitFailure, GitNotFound):
        lock_path = index_lock_path(repo_root)
        return lock_path if lock_path.exists() else None
    return None


def memory_repo_findings(memory: Memory, report: DoctorReport) -> None:
    """Checks only the memory repo, and that no knowledge ledger is left under the harness."""
    try:
        repo_root = memory_repo_root(memory.root)
    except (GitFailure, GitNotFound) as failure:
        report.problems.append(f"memory not committed: {failure}")
        return
    for knowledge_path in sorted(HARNESS_ROOT.glob("domains/*/knowledge.jsonl")):
        if not knowledge_path.resolve().is_relative_to(repo_root):
            report.problems.append(f"knowledge ledger {knowledge_path} is outside the memory repo {repo_root}, so it is not committed")
        else:
            report.problems.append(f"knowledge ledger link {knowledge_path} is left from v0; claims live in modules/<module>/domain/ (remove the link)")
    try:
        missing_identity = [key for key in GIT_IDENTITY_KEYS if not git_config_value(repo_root, key)]
        uncommitted = uncommitted_paths(repo_root)
        unexplained_count = commits_without_reason(repo_root)
    except (GitFailure, GitNotFound) as failure:
        report.problems.append(f"memory repo {repo_root}: {failure}")
        return
    report.problems.extend(f"memory repo {repo_root}: {key} is not set, so commits will fail" for key in missing_identity)
    stale_lock = stale_index_lock(repo_root)
    if stale_lock:
        report.problems.append(f"stale git lock {stale_lock}: a git command stopped mid-run; if no git process is running, remove it, then commit what doctor lists as uncommitted")
    if uncommitted:
        listed = ", ".join(uncommitted[:MAX_LISTED_UNCOMMITTED]) + (f" and {len(uncommitted) - MAX_LISTED_UNCOMMITTED} more" if len(uncommitted) > MAX_LISTED_UNCOMMITTED else "")
        report.problems.append(f"memory repo {repo_root} has uncommitted changes: {listed}")
    if unexplained_count:
        report.warnings.append(f"{unexplained_count} commit(s) in {repo_root} have the body \"{NO_REASON}\" (pass --why on writes)")


def active_shell_text(command: str) -> str:
    """The parts of a shell command that run: each line up to a `#` that starts a comment."""
    return "\n".join(SHELL_COMMENT.split(line, maxsplit=1)[0] for line in command.splitlines())


def tools_running_hook(settings: object, hook_reference: str) -> set[str]:
    """The tool names whose PreToolUse entries run a command naming the hook; an empty or `*` matcher covers every tool."""
    hooks = settings.get("hooks") if isinstance(settings, dict) else None
    entries = hooks.get("PreToolUse") if isinstance(hooks, dict) else None
    covered: set[str] = set()
    for entry in entries if isinstance(entries, list) else []:
        entry_hooks = entry.get("hooks") if isinstance(entry, dict) else None
        commands = [str(hook.get("command") or "") for hook in entry_hooks if isinstance(hook, dict)] if isinstance(entry_hooks, list) else []
        if any(hook_reference in active_shell_text(command) for command in commands):
            matcher = str(entry.get("matcher") or "").strip()
            covered.update(ENV_BLOCKER_TOOLS if matcher in ("", ALL_TOOLS_MATCHER) else (tool.strip() for tool in matcher.split("|")))
    return covered


def read_json_or_none(path: Path) -> object:
    try:
        return json.loads(path.read_text()) if path.is_file() else None
    except json.JSONDecodeError:
        return None


def project_claude_dir() -> Path:
    """The folder of the settings files the project is wired in; HARNESS_CLAUDE_DIR names another for a test or a trial."""
    return Path(os.environ.get(CLAUDE_DIR_ENV) or WORKSPACE_ROOT / ".claude")


def env_blocker_findings(report: DoctorReport) -> None:
    """The .env blocker fails closed, so a missing file blocks every Read, Write and Edit, and a missing settings entry drops the protection."""
    claude_dir = project_claude_dir()
    hook_path = HARNESS_ROOT / "hooks" / ENV_BLOCKER_HOOK
    if not hook_path.is_file():
        report.problems.append(f".env blocker missing: {hook_path} (it fails closed, so every Read, Write and Edit is blocked until it is restored)")
    settings_path, local_path = claude_dir / "settings.json", claude_dir / LOCAL_SETTINGS_FILE
    candidate_paths = env_blocker_wiring_paths()
    wiring_paths = [path for path in candidate_paths if path.is_file()]
    if not wiring_paths:
        report.problems.append(f".env blocker not checked: {' and '.join(str(path) for path in candidate_paths)} {'is' if len(candidate_paths) == 1 else 'are'} missing")
        return
    wiring_settings: dict[Path, object] = {}
    for path in wiring_paths:
        try:
            wiring_settings[path] = json.loads(path.read_text())
        except json.JSONDecodeError as failure:
            report.problems.append(f".env blocker not checked: {path} is not valid JSON ({failure})")
            return
    for path, values in ((settings_path, wiring_settings.get(settings_path)), (local_path, read_json_or_none(local_path))):
        if isinstance(values, dict) and values.get(DISABLE_ALL_HOOKS) is True:
            report.problems.append(f".env blocker off: {path} sets {DISABLE_ALL_HOOKS}")
    covered = set().union(*(tools_running_hook(settings, ENV_BLOCKER_HOOK_REFERENCE) for settings in wiring_settings.values()))
    uncovered = [tool for tool in ENV_BLOCKER_TOOLS if tool not in covered]
    if uncovered:
        files = " and ".join(str(path) for path in wiring_paths)
        report.problems.append(f".env blocker not run: {files} {'has' if len(wiring_paths) == 1 else 'have'} no PreToolUse hook running {ENV_BLOCKER_HOOK} before {', '.join(uncovered)}")


def env_blocker_wiring_paths() -> tuple[Path, ...]:
    """The settings files whose hook entries count: settings.json alone when the project is wired there."""
    claude_dir = project_claude_dir()
    if PROJECT.shared_wiring:
        return (claude_dir / "settings.json",)
    return (claude_dir / "settings.json", claude_dir / LOCAL_SETTINGS_FILE)


@dataclass(frozen=True)
class WiredUnit:
    """What the wired settings file holds of the auto-compact unit: its gate group, and the window it sets."""

    gate: bool
    window: int | None

    @property
    def in_effect(self) -> bool:
        return self.gate and self.window is not None


def wired_unit() -> WiredUnit:
    """The unit as the settings file the project is wired in holds it; a missing or unreadable file holds none."""
    claude_dir = project_claude_dir()
    settings = read_json_or_none(claude_dir / (SHARED_WIRING_FILE if PROJECT.shared_wiring else LOCAL_SETTINGS_FILE))
    if not isinstance(settings, dict):
        return WiredUnit(gate=False, window=None)
    hooks = settings.get("hooks")
    groups = hooks.get("PreCompact") if isinstance(hooks, dict) else None
    gate = any(
        isinstance(group, dict) and group.get("matcher") == "auto"
        and any(AUTO_COMPACT_GATE_HOOK_REFERENCE in active_shell_text(str(hook.get("command") or "")) for hook in group.get("hooks") or [] if isinstance(hook, dict))
        for group in (groups if isinstance(groups, list) else [])
    )
    window = settings.get(AUTO_COMPACT_WINDOW_KEY)
    return WiredUnit(gate=gate, window=window if is_whole_number(window) else None)


def installed_tag() -> str:
    record = read_json_or_none(WORKSPACE_ROOT.joinpath(*INSTALL_RECORD_PARTS))
    tag = record.get("installed_tag") if isinstance(record, dict) else None
    return tag if isinstance(tag, str) and tag else "<the installed_tag in .harness/install.json>"


def state_folder_problem(state_dir: Path) -> str | None:
    """The gate creates missing folders, so only what stands in its way counts: a non-folder on the path, or the nearest
    folder that exists not being writable."""
    target = state_dir / AUTO_COMPACT_STATE_FOLDER
    nearest = next(path for path in (target, *target.parents) if os.path.lexists(path))
    if nearest.is_dir() and os.access(nearest, os.W_OK | os.X_OK):
        return None
    if nearest.is_dir():
        cause, fix = "is not writable", f"make it writable with chmod u+w {nearest}"
    else:
        cause, fix = "is not a folder", f"remove {nearest}, which stands where the folder goes"
    return f"auto-compact state folder cannot be written: {nearest} {cause}, so the gate lets every compaction through without waiting for a handoff; {fix}"


def forced_reason_texts(state_module: object) -> dict[str, str]:
    """How doctor words each reason a line of the forced log may carry; the names are the state module's own."""
    return {
        state_module.CEILING_REASON: "compacted without a handoff at {tokens:,} tokens, the {ceiling:,} ceiling",
        state_module.NO_NEW_USAGE_REASON: "compacted without a handoff at {tokens:,} tokens, after a second attempt found no new usage point",
        state_module.NEAR_LIMIT_REASON: "compacted at {tokens:,} tokens, within {band:,} below the soft limit, so Claude Code may compact earlier than the kit expects",
    }


def is_whole_number(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def forced_compaction_warnings(state_dir: Path) -> list[str]:
    """One warning for each compaction the gate logged in the last FORCED_COMPACTION_DAYS days."""
    since = datetime.now(UTC) - timedelta(days=FORCED_COMPACTION_DAYS)
    try:
        state_module = load_hook_module(AUTO_COMPACT_STATE_FILE, AUTO_COMPACT_STATE_MODULE_NAME)
        if state_module is None:  # the missing file is reported as a problem of its own
            return []
        lines = state_module.forced_since(state_dir, since)
    except Exception as error:  # noqa: BLE001 - a log doctor cannot read is a warning, never a crash
        return [f"auto-compact: the forced-compaction log could not be read: {type(error).__name__}: {error}"]
    reason_texts = forced_reason_texts(state_module)
    warnings = []
    for line in lines:
        reason = reason_texts.get(str(line.get("reason")))
        session_id = line.get("session_id")
        # A log line is data the gate wrote, never trusted into doctor's output: the kit reads its first `N problem(s)` line.
        readable = isinstance(session_id, str) and state_module.SESSION_ID_PATTERN.fullmatch(session_id)
        if reason is not None and readable and all(is_whole_number(line.get(name)) for name in ("tokens", "ceiling")):
            facts = {"tokens": line["tokens"], "ceiling": line["ceiling"], "band": state_module.NEAR_LIMIT_BAND_TOKENS}
            warnings.append(f"auto-compact: session {session_id} at {line.get('at')} {reason.format(**facts)}")
    return warnings


def auto_compact_findings(report: DoctorReport) -> None:
    """What auto-compact does in this project: what is in effect, whether the project file agrees, a gate that cannot
    run, and every compaction that went through without a handoff in the last FORCED_COMPACTION_DAYS days."""
    limits = PROJECT.auto_compact
    if limits is None or PROJECT.state_dir is None:
        return
    state_module_file = HARNESS_ROOT / "hooks" / AUTO_COMPACT_STATE_FILE
    if not state_module_file.is_file():  # three hooks import it, with the unit off as well
        report.problems.append(
            f"auto-compact state module missing: {state_module_file} is not a file, and three hooks import it, "
            f"{AUTO_COMPACT_GATE_HOOK}, helm_session_start.py and handoff_stop.py, so they fail to start; restore it with: git -C {HARNESS_ROOT} checkout -f {installed_tag()}"
        )
    wired = wired_unit()
    if not wired.in_effect:
        report.notes.append("auto-compact off")
    else:
        report.notes.append(
            f"auto-compact on: handoff asked at {limits.soft_limit_tokens:,}, compaction at {limits.compaction_point_tokens:,} "
            f"(window {limits.window_tokens:,}), ceiling {limits.ceiling_tokens:,} tokens, precomputed summaries off "
            "(.harness/project.json, or defaults when it holds no auto_compact block)"
        )
        gate_file = HARNESS_ROOT / "hooks" / AUTO_COMPACT_GATE_HOOK
        if not gate_file.is_file():
            report.problems.append(
                f"auto-compact gate missing: {gate_file} is not a file, so sessions compact at the compaction point with no handoff gate; "
                f"restore it with: git -C {HARNESS_ROOT} checkout -f {installed_tag()}"
            )
        state_problem = state_folder_problem(PROJECT.state_dir)
        if state_problem:
            report.problems.append(state_problem)
        if os.environ.get(AUTO_COMPACT_WINDOW_ENV):
            report.warnings.append(f"{AUTO_COMPACT_WINDOW_ENV} is set, so it overrides the window for sessions started from this shell; unset it where your shell sets it")
    apply_fix = "run helm-kit upgrade, which applies .harness/project.json at the installed release"
    if limits.enabled != wired.in_effect:
        report.warnings.append(
            f"the project file says auto-compact is {'on' if limits.enabled else 'off'}, but the wired settings file "
            f"{'lacks' if limits.enabled else 'still holds'} the unit; {apply_fix}"
        )
    elif wired.in_effect and wired.window != limits.window_tokens:
        report.warnings.append(
            f"the wired settings file sets {AUTO_COMPACT_WINDOW_KEY} {wired.window:,}, but the project file's compaction point "
            f"{limits.compaction_point_tokens:,} asks for {limits.window_tokens:,}; {apply_fix}"
        )
    report.warnings.extend(forced_compaction_warnings(PROJECT.state_dir))


def codex_adapter_checked() -> bool:
    """AGENTS.md and the Codex skill links are checked only when the project file asks for Codex."""
    return PROJECT.codex


def doctor() -> DoctorReport:
    report = DoctorReport()
    memory = Memory.current()
    if not memory.root.is_dir():
        report.problems.append(f"memory repo {memory.root} not found (set {MEMORY_DIR_ENV} to use another)")
        return report
    DoctorRun(memory, report).run()
    if codex_adapter_checked():
        for copy_path, source_path in ADAPTER_COPIES.items():
            if not copy_path.exists():
                report.problems.append(f"adapter copy missing: {copy_path} (run harness sync-adapters)")
            elif copy_path.read_text() != generated_copy(source_path):
                report.problems.append(f"adapter drift: {copy_path} differs from {source_path.name} (edited by hand, or the source changed; run harness sync-adapters)")
        for link_dir in skill_link_dirs(codex_only=False):
            for skill_dir in harness_skill_dirs():
                link_path = link_dir / skill_dir.name
                if not (link_path.is_symlink() and link_path.resolve() == skill_dir):
                    report.problems.append(f"skill not linked: {link_path} → {skill_dir} (run harness sync-adapters)")
    memory_repo_findings(memory, report)
    env_blocker_findings(report)
    auto_compact_findings(report)
    return report


# ---------------------------------------------------------------- old command forms


def refuse_old_answer_form(memory: Memory, first: str, second: str | None) -> None:
    hint = "Use: harness answer Q-<team>-nnnn --decision D-… --answer … --answered-by …"
    legacy_key = f"{first}/{second}" if second else None
    new_id = next((question.record_id for question in memory.questions() if legacy_key and legacy_key in as_list(question.fields.get("legacy_ids"))), None)
    found = f" ({legacy_key} is now {new_id})" if new_id else " (the old id is in the question's legacy_ids)"
    raise refuse(f"{first!r} is not a question id; questions have team ids since STANDARD v{MIGRATION_STANDARD_VERSION}{found}. {hint}")


def refuse_step(memory: Memory, task_name: str, step_id: str) -> None:
    home = memory.legacy_home(task_name)
    feature_id = memory.legacy_feature(home.module, f"{task_name}/{step_id}") if home else None
    if home and feature_id:
        raise refuse(f"steps became features in v{MIGRATION_STANDARD_VERSION}: {task_name}/{step_id} is {feature_id}. Use: harness feature {home.module} {feature_id} --status …")
    raise refuse(f"steps became features in modules/<module>/roadmap.json in v{MIGRATION_STANDARD_VERSION}. Use: harness feature <module> <feature-id> --status …")


def refuse_task_command() -> None:
    raise refuse(
        f"tasks are gone since STANDARD v{MIGRATION_STANDARD_VERSION}: an iteration lives in modules/<module>/roadmap.json; add a new iteration or feature directly (STANDARD §3), "
        "and harness evidence sets artifact_rev"
    )


# ---------------------------------------------------------------- command line


def parse_bool(raw_value: str) -> bool:
    if raw_value not in ("true", "false"):
        raise argparse.ArgumentTypeError("use true or false")
    return raw_value == "true"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="harness", description=f"Shared agent harness for the {WORKSPACE_ROOT.name} workspace (records in {MEMORY_FOLDER_NAME}; {Memory.current().standard_label()})")
    commands = parser.add_subparsers(dest="command", required=True)
    why_option = argparse.ArgumentParser(add_help=False)
    why_option.add_argument("--why", help="1-2 sentences: why this record, and in what scope; stored as `why` and used as the memory commit message body")
    record_options = argparse.ArgumentParser(add_help=False, parents=[why_option])
    record_options.add_argument("--source", help="where it came from: chat and date, meeting timestamp, file, PR")
    record_options.add_argument("--provenance", choices=PROVENANCES)
    record_options.add_argument("--meeting", help=f"optional: the meeting moment this record comes from, {MEETING_FORMAT}")
    bottom_line_option = argparse.ArgumentParser(add_help=False)
    bottom_line_option.add_argument("--bottom-line", help=BOTTOM_LINE_HELP)

    status_cmd = commands.add_parser("status", help="print a module's view: roadmap, open questions, outbox, decisions, actions")
    status_cmd.add_argument("module")
    status_cmd.add_argument(
        "--quiet", action="store_true",
        help="print counts only: open features by status, open questions, unfiled outbox answers, held defaults, requested and uncertain actions",
    )

    labels_cmd = commands.add_parser("labels", help="print every feature label and every question and decision tag in use, with how many records carry it; writes nothing")
    labels_cmd.add_argument("module", nargs="?", help="only this module's features, questions and decisions")

    handoff_cmd = commands.add_parser("handoff", help="print the module view and the progress-block reminder; writes nothing")
    handoff_cmd.add_argument("module")

    decide_cmd = commands.add_parser("decide", parents=[record_options, bottom_line_option], help="write decisions/D-….md and its INDEX row")
    decide_cmd.add_argument("modules", help="module, or comma-separated modules")
    decide_cmd.add_argument("--statement", required=True, help="the Decision section, 1-2 sentences")
    decide_cmd.add_argument("--decided-by", required=True, help=DECIDED_BY_HELP)
    decide_cmd.add_argument("--category", help=f"required: one of {', '.join(CATEGORIES)}")
    decide_cmd.add_argument("--title")
    decide_cmd.add_argument("--question", help="the Q-… id this decision answers, or the E-… id of its open escalation")
    decide_cmd.add_argument("--context")
    decide_cmd.add_argument("--rationale", help="the Why section")
    decide_cmd.add_argument("--differences", help="the Differences from precedents section")
    decide_cmd.add_argument("--consequence", action="append", default=[], help="repeatable")
    decide_cmd.add_argument("--scope", help=f"one of {', '.join(SCOPES)}; default module, or cross-module for several modules")
    decide_cmd.add_argument("--tags", help="comma-separated; zone:<slug> marks a forbidden zone")
    decide_cmd.add_argument("--precedents", help="comma-separated decision ids")
    decide_cmd.add_argument("--criteria", help="precedent_same_scope=true,no_material_difference=true,outside_forbidden_zones=true,precedent_active=true")
    decide_cmd.add_argument("--supersedes", help="comma-separated decision ids this one supersedes")
    decide_cmd.add_argument("--revokes", help="comma-separated decision ids this one revokes")
    decide_cmd.add_argument("--revisit-when", help="required with --category risk-accepted")

    recategorise_cmd = commands.add_parser("recategorise", parents=[why_option, bottom_line_option], help="set a decision's category: a new decision by the same author, same text, superseding the old one")
    recategorise_cmd.add_argument("decision", help="the D-… whose category changes")
    recategorise_cmd.add_argument("--category", required=True, help=f"the new category: one of {', '.join(CATEGORIES)}")
    recategorise_cmd.add_argument(
        "--approved-by",
        help=f"required for a D-T or D-P, and for a move into or out of security: the owner's active D-T tagged {AUTHORISES_RECATEGORISE_TAG} and {TARGET_TAG_PREFIX}<this decision>; "
        "for a D-P, comma-separated, both that D-T and the person's own D-P so tagged",
    )

    ask_cmd = commands.add_parser("ask", parents=[record_options, bottom_line_option], help="write inbox/helm/Q-<team>-nnnn.md; the CLI assigns the id")
    ask_cmd.add_argument("module")
    ask_cmd.add_argument(
        "question_id",
        nargs="?",
        help="an existing question of this team; with the same --question text: revise priority, category, links, tags, the recommendation, the brief or the bottom line; "
        "new text or title needs --reword, an answered question --reopen",
    )
    ask_cmd.add_argument("--question", required=True)
    ask_cmd.add_argument("--priority", choices=PRIORITIES, help="required for a new question")
    ask_cmd.add_argument("--category", help=f"required for a new question: one of {', '.join(CATEGORIES)}")
    ask_cmd.add_argument("--to", choices=QUESTION_DESTINATIONS, help="default architecture")
    ask_cmd.add_argument("--kind", choices=QUESTION_KINDS, help=f"default decision; {AUTHORIZATION_KIND} (permission for an external action, a live cutover) is never answered from the owner's precedent")
    ask_cmd.add_argument("--scope", help=f"one of {', '.join(SCOPES)}; default module")
    ask_cmd.add_argument("--tags", help=f"comma-separated; zone:<slug> marks a forbidden zone; {OWNER_ONLY_TAG} (a STANDARD, settings.json or CLAUDE.md change, a live cutover) marks a subject the owner settles and holds a default; {TASTE_TAG} keeps the question for the owner; {PRECEDENT_OK_TAG} (with --why) marks a question that only cites such a subject")
    ask_cmd.add_argument("--title")
    ask_cmd.add_argument("--blocks", help="comma-separated features or iterations this question blocks (blocking: true)")
    ask_cmd.add_argument("--feature", help="comma-separated related features or iterations it does not block")
    ask_cmd.add_argument("--context")
    ask_cmd.add_argument("--option", action="append", default=[], help="repeatable: an option the team sees, with pros and cons")
    ask_cmd.add_argument("--would-do", "--recommendation", dest="would_do", help="what the team would do, and why")
    ask_cmd.add_argument("--checked", action="append", default=[], help="repeatable: a decision or principle already read")
    ask_cmd.add_argument("--propose", action="append", default=[], help="repeatable, with a new question and one --feature: one line of text for that feature's checklist; the CLI gives the item its id, and it waits there for the answer")
    ask_cmd.add_argument("--reword", action="store_true", help="with a question id: change that question's text (stores reworded_from)")
    ask_cmd.add_argument("--reopen", action="store_true", help="with a question id: reopen an answered question (stores reopened_from)")
    ask_cmd.add_argument("--brief", help=BRIEF_HELP)
    ask_cmd.add_argument("--approved-by", help="with a question id: the owner's active D-T on this question, needed to remove owner-only, taste, a zone tag, category security or kind authorization (stored as markers_lifted_by)")

    answer_cmd = commands.add_parser("answer", parents=[record_options], help="write outbox/<team>/<Q>.answered.md and archive the question; claim it first")
    answer_cmd.add_argument("question")
    answer_cmd.add_argument("legacy_question", nargs="?", help=argparse.SUPPRESS)
    answer_cmd.add_argument("--answer", required=True)
    answer_cmd.add_argument("--answered-by", required=True)
    answer_cmd.add_argument("--decision", help="the D-… the answer rests on")
    answer_cmd.add_argument("--partial", action="store_true", help="a partial answer: the question goes back to inbox/helm/ (an escalated one stays in processing/)")
    answer_cmd.add_argument("--approve-items", help="required when the question proposes checklist items: the AC ids the answer approves, comma-separated, or all or none; the rest leave the list")
    answer_cmd.add_argument("--differences", help="required with an inferred answer: what differs from the precedent, or none (no_material_difference)")

    claim_cmd = commands.add_parser("claim", parents=[why_option], help="move a question from inbox/helm/ to inbox/helm/processing/ before answering it; a second claim is refused")
    claim_cmd.add_argument("question", help="the Q-<team>-nnnn to claim")
    claim_cmd.add_argument("--release", action="store_true", help="move a claimed question back to inbox/helm/; refused for an escalated question or a held answer, which wait for the owner")

    no_envelope_options = argparse.ArgumentParser(add_help=False)
    no_envelope_options.add_argument("--meeting", help=argparse.SUPPRESS)

    qa_cmd = commands.add_parser("qa", parents=[why_option, no_envelope_options], help="append the team's qa.md block for an answered or corrected outbox file")
    qa_cmd.add_argument("module")
    qa_cmd.add_argument("record_id", help="Q-… for an answered file, the old D-… for a corrected one")

    escalate_cmd = commands.add_parser("escalate", parents=[record_options, bottom_line_option], help="write escalations/E-nnnn.md and the team's escalated note")
    escalate_cmd.add_argument("modules")
    escalate_cmd.add_argument("--question", required=True)
    escalate_cmd.add_argument("--reason", required=True, help="forbidden-zone:<slug>, criterion:<flag> or adviser-conflict")
    escalate_cmd.add_argument("--title", required=True)
    escalate_cmd.add_argument("--recommendation", required=True)
    escalate_cmd.add_argument("--context")
    escalate_cmd.add_argument("--option", action="append", default=[], help="repeatable")
    escalate_cmd.add_argument("--desk", choices=("architecture", "product"), default="architecture")
    escalate_cmd.add_argument("--blocking", help="comma-separated waiting teams; default the modules")

    act_cmd = commands.add_parser("act", parents=[record_options, bottom_line_option], help="write modules/<m>/actions/A-….md; an outcome is a new record with outcome_of")
    act_cmd.add_argument("module")
    act_cmd.add_argument("--id", help="the action this record is the outcome of")
    act_cmd.add_argument("--kind")
    act_cmd.add_argument("--target")
    act_cmd.add_argument("--status", choices=ACTION_STATUSES, required=True)
    act_cmd.add_argument("--receipt")

    evidence_cmd = commands.add_parser("evidence", parents=[record_options, bottom_line_option], help="write modules/<m>/evidence/EV-….md and set artifact_rev on matching items")
    evidence_cmd.add_argument("module")
    evidence_cmd.add_argument("--criterion", required=True)
    evidence_cmd.add_argument("--checker", required=True)
    evidence_cmd.add_argument("--artifact-rev", required=True)
    evidence_cmd.add_argument("--result", choices=EVIDENCE_RESULTS, required=True)
    evidence_cmd.add_argument("--ref")
    evidence_cmd.add_argument("--feature", help="comma-separated feature ids")

    feature_cmd = commands.add_parser("feature", parents=[why_option, no_envelope_options, bottom_line_option], help="change a feature's status, priority, passes_review, labels, severity, brief or bottom line in roadmap.json, or add a new feature (--add)")
    feature_cmd.add_argument("module")
    feature_cmd.add_argument("feature_id", help=f"the feature; with --add, a new <PREFIX>-nnn or {NEXT_FEATURE} for the module's next one")
    feature_cmd.add_argument("--status", choices=FEATURE_STATUSES)
    feature_cmd.add_argument("--priority", type=int, help="1 runs first; with --add, default one after the module's highest")
    feature_cmd.add_argument("--passes-review", type=parse_bool, help="true or false, from the reviewer's result")
    feature_cmd.add_argument("--add", action="store_true", help=f"add a new feature: it starts {NEW_FEATURE_STATUS}, passes_review false, no artifact_rev; needs --iteration, --title and --why")
    feature_cmd.add_argument("--iteration", help="with --add: the iteration it belongs to; on an existing feature, with --decision, the existing iteration it moves to")
    feature_cmd.add_argument("--title", help="the feature title; on an existing feature it needs --decision")
    feature_cmd.add_argument("--depends-on", help="comma-separated feature ids that exist in the module, closing no cycle; on an existing feature it replaces the list (\"\" clears it) and needs --decision")
    feature_cmd.add_argument("--parallel-with", help="comma-separated feature ids that exist in the module; on an existing feature it replaces the list (\"\" clears it) and needs --decision")
    feature_cmd.add_argument("--decision", help="on an existing feature, with --depends-on, --parallel-with, --title, --iteration, --acceptance, --remove-acceptance or --status, or alone to add the ref: the live decision that names the change: its title or Decision section holds the feature id as a whole id, in upper case, or in the slash shorthand PROJ-002/004 (STANDARD §6.10); it joins decision_refs. --status needs an active D-T decided by the owner; --acceptance and --remove-acceptance take that, or a live decision by Helm that names each id and cites the owner's agreement in --precedents")
    feature_cmd.add_argument("--remove-acceptance", action="append", default=[], help="repeatable: an AC id of this existing feature; needs --decision, the owner's D-T or Helm's on a feature the owner has agreed; its iteration's copy and its evidence stay")
    feature_cmd.add_argument("--acceptance", action="append", default=[], help=f"repeatable: {ACCEPTANCE_ITEM_FORM}; with --add, repeated word for word from its iteration; on an existing feature, with --decision, an item of that feature only")
    feature_cmd.add_argument("--decision-refs", help="with --add: comma-separated decision ids")
    feature_cmd.add_argument("--legacy-ids", help="with --add: comma-separated other names, for example the plan name <plan>/<step>")
    feature_cmd.add_argument("--label", action="append", default=[], help="repeatable: add a label, one lower-case word or kebab-case words such as control-plane; harness labels lists those in use; needs no decision")
    feature_cmd.add_argument("--remove-label", action="append", default=[], help="repeatable: take a label off an existing feature; needs no decision")
    feature_cmd.add_argument("--brief", help=BRIEF_HELP)
    feature_cmd.add_argument("--severity", choices=(*SEVERITIES, NO_SEVERITY), help="the technical impact of a defect on the system's functionality and stability, kept apart from --priority, the business urgency: neither changes the other; none clears it; needs no decision")

    iteration_cmd = commands.add_parser("iteration", parents=[why_option, no_envelope_options], help="add or remove acceptance items of an iteration in roadmap.json")
    iteration_cmd.add_argument("module")
    iteration_cmd.add_argument("iteration_id")
    iteration_cmd.add_argument("--add-acceptance", action="append", default=[], help=f"repeatable: {ACCEPTANCE_ITEM_FORM}; refused for an id used in the module or one with evidence at the iteration's artifact_rev (the one it has, or the one --artifact-rev sets)")
    iteration_cmd.add_argument("--remove-acceptance", action="append", default=[], help="repeatable: an AC id; refused once it has evidence or a feature repeats it, unless --decision")
    iteration_cmd.add_argument("--decision", help=f"an active D-T decided by {OWNER} whose title or Decision section names every removed id (slash shorthand AC-<x>-1/2 too): an item with evidence may then go; one a feature of this iteration repeats leaves with that feature's move (STANDARD §6.10)")
    iteration_cmd.add_argument("--artifact-rev", help="needed with the first acceptance of an iteration that has no artifact_rev: the sha of the repo it changes; evidence moves it later")

    learn_cmd = commands.add_parser("learn", parents=[why_option, no_envelope_options], help="append a K-anchored claim to modules/<m>/domain/<topic>")
    learn_cmd.add_argument("module")
    learn_cmd.add_argument("--topic", help="required: an existing topic file in modules/<m>/domain/")
    learn_cmd.add_argument("--claim", required=True)
    learn_cmd.add_argument("--source", required=True)
    learn_cmd.add_argument("--observed-rev")
    learn_cmd.add_argument("--supersedes", help="the K-… this claim replaces")

    complete_cmd = commands.add_parser("complete", help="check STANDARD §6.10 for an iteration or a feature")
    complete_cmd.add_argument("module")
    complete_cmd.add_argument("item", nargs="?", help="an iteration id or a feature id")

    brief_cmd = commands.add_parser("brief", help="print a context brief for a sub-agent")
    brief_cmd.add_argument("module")
    brief_cmd.add_argument("--topic", help="comma-separated words; only matching records are included")

    for retired in ("step", "task"):
        retired_cmd = commands.add_parser(retired, help=f"retired in v{MIGRATION_STANDARD_VERSION}; prints the new command")
        retired_cmd.add_argument("rest", nargs=argparse.REMAINDER)

    related_cmd = commands.add_parser("related-questions", help="list open questions a claim, decision or evidence may answer, or sweep the last N days; writes nothing")
    related_cmd.add_argument("record", nargs="?", help="K-nnn, D-… or EV-<m>-nnnn")
    related_cmd.add_argument("--module", help="the module of a K-nnn claim; needed only when two modules hold that K-id")
    related_cmd.add_argument("--days", type=int, help="instead of a record: check every claim, decision and evidence from the last N days (the daily sweep)")
    related_cmd.add_argument("--limit", type=int, help=f"with a record: list at most this many questions, 0 for all; default {DEFAULT_RELATED_LIMIT}")

    search_cmd = commands.add_parser("search", help="find decisions, qa.md blocks and questions that hold every word or id (with --any, at least half of them); writes nothing")
    search_cmd.add_argument("words", nargs="+", help="words (4 or more letters, word forms fold) and record or feature ids; every one must match, unless --any")
    search_cmd.add_argument("--any", dest="any_terms", action="store_true", help="find similar records: those holding at least half the words or ids, each line led by the share it holds, closest first")
    search_cmd.add_argument("--active", action="store_true", help="only active decisions, qa blocks resting on one, and open or partial questions")
    search_cmd.add_argument("--module", help="only this module's decisions, qa.md and questions")

    digest_cmd = commands.add_parser("digest", help="Helm's daily digest of decisions pending review and open escalations (STANDARD §6.7)")
    digest_actions = digest_cmd.add_subparsers(dest="digest_action", required=True)
    digest_build_cmd = digest_actions.add_parser("build", parents=[why_option], help="write digest/<date>.md from the records; verdicts already written stay")
    digest_build_cmd.add_argument(
        "--date",
        help="the digest day, YYYY-MM-DD, today or earlier; default today (local date). A rebuild of a past day refreshes it to the current records and keeps its verdicts",
    )
    digest_build_cmd.add_argument("--bottom-line", help=f"the day's Summary, {BOTTOM_LINE_RULE.form}; a rebuild without it keeps the one the file holds")
    digest_show_cmd = digest_actions.add_parser("show", help="print one day's digest as the Control Plane shows it; writes nothing")
    digest_show_cmd.add_argument("--date", help="the digest day, YYYY-MM-DD, today or earlier; default today (local date)")
    digest_show_cmd.add_argument("--json", action="store_true", help="print the whole day view as one JSON object")

    verdict_cmd = commands.add_parser("verdict", parents=[why_option, bottom_line_option], help="write the owner's verdict on a pending-review decision into its digest row and apply it (STANDARD §7)")
    verdict_cmd.add_argument("decision", help="the pending-review D-… a digest lists with an empty Verdict cell")
    verdict_cmd.add_argument("words", nargs="+", metavar="verdict", help=f"{VERDICT_FORMS}; the text of no or clarify becomes the owner's new D-T, and --bottom-line is required for it; ok writes no new decision and refuses --bottom-line")
    verdict_cmd.add_argument("--source", required=True, help="where the owner gave the verdict: chat and date; it reaches the new D-T and the commit")
    verdict_cmd.add_argument("--category", choices=CATEGORIES, help="no or clarify on a decision without a category only: the new D-T's category")
    verdict_cmd.add_argument("--revisit-when", help="no or clarify on a risk-accepted decision without revisit_when only: the new D-T's revisit_when")

    owner_cmd = commands.add_parser("owner", help="the owner's own answer, verdict, chat turn, status change or comment from the control plane; refused without HARNESS_OWNER_PROOF made with the key")
    owner_actions = owner_cmd.add_subparsers(dest="owner_action", required=True)
    owner_json = argparse.ArgumentParser(add_help=False)
    owner_json.add_argument("--json", action="store_true", help="print one JSON object (status, records, commits, released, answered, echo, reason, preview, current_status, refusal)")
    owner_flags = argparse.ArgumentParser(add_help=False, parents=[owner_json])  # a parent is copied when its child is made: fill it first
    owner_flags.add_argument("--dry-run", action="store_true", help="check everything and print what would be written; writes nothing")
    owner_options = argparse.ArgumentParser(add_help=False, parents=[owner_flags])
    owner_options.add_argument("--rec-tag", required=True, help="the rec:<8 hex> tag the page showed; refused when the bound text changed since")
    owner_options.add_argument("--words", default="", help=f"the owner's own words, at most {MAX_OWNER_WORDS} characters; none for approve and ok")
    owner_answer_cmd = owner_actions.add_parser("answer", parents=[owner_options], help="answer one question as the owner: claim, decide and answer under one lock")
    owner_answer_cmd.add_argument("question", help="the Q-<team>-nnnn the page showed")
    owner_answer_cmd.add_argument("--mode", required=True, choices=OWNER_ANSWER_MODES, help="approve the recommendation, answer in the owner's own words, or add a partial note")
    owner_verdict_cmd = owner_actions.add_parser("verdict", parents=[owner_options], help="the owner's digest verdict on one pending-review decision")
    owner_verdict_cmd.add_argument("decision", help="the pending-review D-… the page showed")
    owner_verdict_cmd.add_argument("--verdict", required=True, choices=OWNER_VERDICTS, help="ok, or no / clarify with --words")
    owner_converse_cmd = owner_actions.add_parser(CONVERSE_ACTION, parents=[owner_flags], help="write one turn of the owner's chat into a record's conversation, one commit; the turn block comes on stdin")
    owner_converse_cmd.add_argument("record", help="the Q-<team>-nnnn, E-nnnn or D-… the chat is bound to")
    owner_converse_cmd.add_argument("--turn-id", required=True, help="32 lowercase hex characters; a turn id already in the record's conversations in HEAD is reported written, with no new commit")
    owner_converse_cmd.add_argument("--body-sha256", required=True, help="64 lowercase hex characters: the sha256 of the turn block on stdin, which the proof signs")
    owner_converse_cmd.add_argument("--deadline", required=True, help="the unix second the caller will kill this call; no commit is started that could end after it")
    owner_converse_cmd.add_argument("--new", action="store_true", help="start a new conversation: a new file, and one line in the record's Conversations section")
    owner_converse_cmd.add_argument("--title", help="with --new: the conversation's title, one line of at most 120 characters")
    owner_status_cmd = owner_actions.add_parser(STATUS_ACTION, parents=[owner_flags], help="move one feature to any status as the owner, one commit, with no review, evidence or decision")
    owner_status_cmd.add_argument("module")
    owner_status_cmd.add_argument("feature_id", help="the feature the page showed")
    owner_status_cmd.add_argument("--to", dest="to_status", required=True, help=f"the new status: {', '.join(FEATURE_STATUSES)}")
    owner_status_cmd.add_argument("--from", dest="from_status", required=True, help="the status the page showed; refused when the feature's status is no longer this one")

    owner_checklist_cmd = owner_actions.add_parser(CHECKLIST_ACTION, parents=[owner_json], help="the owner approves or rejects one item of a feature's checklist, or adds one: one decision and the change, one commit")
    owner_checklist_cmd.add_argument("module")
    owner_checklist_cmd.add_argument("feature_id", help="the feature the page showed")
    checklist_click = owner_checklist_cmd.add_mutually_exclusive_group(required=True)
    checklist_click.add_argument("--approve", help="the AC id of an item that waits for the owner")
    checklist_click.add_argument("--reject", help="the AC id of an item that waits, or of one on the checklist")
    checklist_click.add_argument("--add", help="the text of a new item, one line; the CLI gives its id")
    owner_checklist_cmd.add_argument("--seen", help="with --approve or --reject: the t<8 hex> tag the page showed; refused when the item changed since")

    owner_comment_cmd = owner_actions.add_parser(COMMENT_KIND, parents=[owner_json], help="add the owner's comment to a record's history, one commit; it decides nothing")
    owner_comment_cmd.add_argument("record", help="a question, escalation, decision, feature, evidence or action id")
    owner_comment_cmd.add_argument("--turn-id", required=True, help="32 lowercase hex characters, the entry's id; one already in the history in HEAD is reported written, with no new commit")
    owner_comment_cmd.add_argument("--text", required=True, help=f"the owner's own words, at most {MAX_COMMENT_CHARACTERS} characters; line breaks are kept")

    converse_clear_cmd = commands.add_parser(CLEAR_COMMAND, help="clear what a killed owner converse left of a conversation write in the working tree of the memory, as harness doctor names it; commits nothing")
    converse_clear_cmd.add_argument("record", help="the Q-<team>-nnnn, E-nnnn or D-… whose conversation write was killed")

    thread_cmd = commands.add_parser(THREAD_COMMAND, help="a record's history: its comments, a feature's status changes and the owner's chats with it")
    thread_actions = thread_cmd.add_subparsers(dest="thread_action", required=True)
    thread_add_cmd = thread_actions.add_parser(THREAD_ADD, help="add one comment to a record's history, one commit; a comment decides nothing")
    thread_add_cmd.add_argument("record", help="a question, escalation, decision, feature, evidence or action id")
    thread_add_cmd.add_argument("--text", required=True, help=f"the comment, at most {MAX_COMMENT_CHARACTERS} characters; line breaks are kept")
    thread_show_cmd = thread_actions.add_parser(THREAD_SHOW, help=f"print a record's history, the newest {PAGE_SIZE} entries, oldest first; writes nothing")
    thread_show_cmd.add_argument("record", help="a question, escalation, decision, feature, evidence or action id")
    thread_show_cmd.add_argument("--page", type=int, default=1, help=f"2 for the {PAGE_SIZE} entries before the newest page, and so on")
    thread_show_cmd.add_argument("--json", action="store_true", help="print the page as one JSON object (record_id, total, entries, older)")

    pane_log_cmd = commands.add_parser("pane-log", help="list the control-plane commits after a revision of the memory repo, or save how far Helm has echoed them")
    pane_log_action = pane_log_cmd.add_mutually_exclusive_group(required=True)
    pane_log_action.add_argument("--since", help="a git revision of the memory repo; commits after it are listed; writes nothing")
    pane_log_action.add_argument("--advance-cursor", nargs=2, metavar=("COMMIT", "UTC_TIME"), help="Helm's, after the echo: save the commit and UTC time noted before the log was read")
    pane_log_cmd.add_argument("--json", action="store_true")

    rectag_cmd = commands.add_parser("rectag", help="print the rec-tag-v1 tag of a record's own section (Q: What the team would do, E: Recommendation, D: Decision); writes nothing")
    rectag_cmd.add_argument("record", help="a Q-…, E-… or D-… id")

    commands.add_parser("doctor", help="check records, references, adapters and the memory repo")
    sync_cmd = commands.add_parser("sync-adapters", help="regenerate adapter copies and skill links")
    sync_cmd.add_argument("--codex-only", action="store_true", help="write AGENTS.md and .agents/skills links only; leave .claude/skills alone")
    return parser


ADD_ONLY_FEATURE_OPTIONS = {"--decision-refs": "decision_refs", "--legacy-ids": "legacy_ids"}


def decided_change_request(args: argparse.Namespace, cli_change: FeatureChange) -> DecidedChange | None:
    """What an existing feature's decided change names, or None when it names nothing and no decision; such a change travels alone with its decision."""
    depends_on = comma_list(args.depends_on) if args.depends_on is not None else None
    parallel_with = comma_list(args.parallel_with) if args.parallel_with is not None else None
    requested = DecidedChange(depends_on, parallel_with, args.title, args.decision, args.iteration, args.acceptance, status=args.status if args.decision else None, removed_acceptance=args.remove_acceptance)
    if not (requested.names_a_change() or args.decision):
        return None
    if cli_change.names_a_change():
        raise refuse(
            "one change at a time: --decision goes with --depends-on, --parallel-with or --title, with --iteration, --acceptance, --remove-acceptance or --status, or alone to add the decision ref; "
            "change priority, passes_review, labels, severity, brief or bottom line in a separate call"
        )
    refuse_repeated_ids("--depends-on", depends_on or [])
    refuse_repeated_ids("--parallel-with", parallel_with or [])
    refuse_repeated_ids("--remove-acceptance", args.remove_acceptance)
    return requested


def refuse_add_only_options(args: argparse.Namespace) -> None:
    given = [flag for flag, name in ADD_ONLY_FEATURE_OPTIONS.items() if getattr(args, name)]
    if given:
        raise refuse(f"{', '.join(given)} works only with --add; an existing feature's other fields change only with a decision that names the change (STANDARD §6.10)")


def new_feature_request(args: argparse.Namespace) -> NewFeature:
    if args.decision:
        raise refuse("--decision names the decision behind a change to an existing feature; a new feature lists its decisions in --decision-refs")
    if args.status is not None or args.passes_review is not None or args.remove_label or args.remove_acceptance:
        raise refuse(
            f"a new feature starts {NEW_FEATURE_STATUS} with passes_review false and no labels or acceptance to remove (STANDARD §6.10); "
            f"change them afterwards with harness feature {args.module} <id> --status … / --remove-label … / --remove-acceptance … --decision …"
        )
    depends_on, parallel_with = comma_list(args.depends_on), comma_list(args.parallel_with)
    refuse_repeated_ids("--depends-on", depends_on)
    refuse_repeated_ids("--parallel-with", parallel_with)
    refuse_repeated_ids("--acceptance", [acceptance_item_id(item) for item in args.acceptance])
    return NewFeature(
        iteration=args.iteration, title=args.title, priority=args.priority, depends_on=depends_on, parallel_with=parallel_with, acceptance=args.acceptance,
        decision_refs=comma_list(args.decision_refs), legacy_ids=comma_list(args.legacy_ids), labels=args.label, severity=args.severity, brief=args.brief,
        bottom_line=args.bottom_line,
    )


def run_complete(memory: Memory, module: str, item_id: str | None) -> int:
    roadmap = memory.roadmap(module)
    if not item_id:
        iterations = ", ".join(iteration.get("id") for iteration in roadmap.iterations)
        raise refuse(f"name an iteration ({iterations}) or a feature. Use: harness complete {module} <iteration>")
    evidence = memory.module_records(module, "evidence")
    iteration, feature = roadmap.iteration(item_id), roadmap.feature(item_id)
    if iteration is not None:
        report = iteration_report(roadmap, iteration, evidence)
        print(f"passed: {report.passed}\nmissing: {report.missing}\nfailing: {report.failing}\nfeatures not done: {report.features_not_done}")
        if report.not_started:
            print(f"not started: {item_id} has no features and no acceptance")
    elif feature is not None and not on_board(feature):
        raise refuse(f"{item_id} is retired, so it counts toward nothing and has nothing to complete; bring it back with harness feature {module} {item_id} --status <status> --decision <D-T> --why …")
    elif feature is not None:
        report = feature_report(feature, evidence)
        if not report.complete and feature_done(roadmap, feature, evidence):
            print(f"status: done\n{OWNER_DONE_NOTE}")
            return 0
        print(f"passed: {report.passed}\nmissing: {report.missing}\nfailing: {report.failing}\npasses_review: {yaml_value(not report.review_missing)}\nstatus: {feature.get('status')}")
    else:
        raise refuse(f"unknown iteration or feature {item_id} in modules/{module}/roadmap.json")
    return 0 if report.complete else 1


def run_related_questions(memory: Memory, args: argparse.Namespace) -> str:
    if (args.record is None) == (args.days is None):
        raise refuse("name one record (K-nnn, D-…, EV-<m>-nnnn), or pass --days N for the sweep; not both")
    if args.days is not None:
        if not 1 <= args.days <= MAX_SWEEP_DAYS or args.module or args.limit is not None:
            raise refuse(f"the sweep takes --days N (1 to {MAX_SWEEP_DAYS}) and no --module or --limit")
        return render_related_sweep(memory, args.days)
    limit = DEFAULT_RELATED_LIMIT if args.limit is None else args.limit
    if limit < 0:
        raise refuse("--limit is 0 (all) or more")
    return render_related(memory, args.record, args.module and memory.require_module(args.module), limit)


def run_doctor() -> int:
    report = doctor()
    for problem in report.problems:
        print(f"PROBLEM {problem}")
    for warning in report.warnings:
        print(f"WARNING {warning}")
    for note in report.notes:
        print(f"NOTE {note}")
    print(f"{len(report.problems)} problem(s)")
    return 1 if report.problems else 0


def main(argv: list[str]) -> int:
    if argv[:1] == [OWNER_COMMAND]:
        return run_owner_command(argv)
    if PROJECT.problem:
        raise refuse(PROJECT.problem)
    args = build_parser().parse_args(argv)
    memory = Memory.current()
    command = args.command
    if command in NO_ENVELOPE_COMMANDS and args.meeting is not None:
        raise refuse(f"{command} writes no record envelope, so it takes no --meeting (STANDARD §5); name the meeting in --source or --why instead")
    require_meeting(getattr(args, "meeting", None))
    refuse_or_fold_bottom_line(args)
    if command == "step":
        refuse_step(memory, *[*args.rest, "", ""][:2])
    elif command == "task":
        refuse_task_command()
    elif command == "status":
        module = memory.require_module(args.module)
        print(render_quiet_status(memory, module) if args.quiet else render_status(memory, module))
    elif command == "handoff":
        module = memory.require_module(args.module)
        print(render_status(memory, module, reminder=f"Append this session's progress block to modules/{module}/progress.md (STANDARD §6.11); the Stop hook checks it."))
    elif command == "labels":
        print(render_labels(memory, args.module))
    elif command == "brief":
        print(render_brief(memory, memory.require_module(args.module), [word.lower() for word in comma_list(args.topic)]))
    elif command == "complete":
        return run_complete(memory, memory.require_module(args.module), args.item)
    elif command == "decide":
        modules = [memory.require_module(module) for module in comma_list(args.modules)]
        print(write_record(memory, lambda: build_decision(memory, modules, args)).printed)
    elif command == "recategorise":
        print(write_record(memory, lambda: build_recategorisation(memory, args)).printed)
    elif command == "ask":
        module = memory.require_module(args.module)
        build = (lambda: build_question_revision(memory, module, args.question_id, args)) if args.question_id else (lambda: build_question(memory, module, args))
        print(write_record(memory, build, module if args.propose else None).printed)
    elif command == "answer":
        if not QUESTION_ID_PATTERN.fullmatch(args.question) or args.legacy_question:
            refuse_old_answer_form(memory, args.question, args.legacy_question)
        print(write_record(memory, lambda: build_answer(memory, args)).printed)
    elif command == "claim":
        build_claim_write = build_claim_release if args.release else build_question_claim
        print(write_record(memory, lambda: build_claim_write(memory, args.question, args)).printed)
    elif command == "search":
        print(render_search(memory, args.words, args.active, args.module and memory.require_module(args.module), args.any_terms))
    elif command == "qa":
        module = memory.require_module(args.module)
        print(write_record(memory, lambda: build_qa_block(memory, module, args.record_id, args)).printed)
    elif command == "escalate":
        modules = [memory.require_module(module) for module in comma_list(args.modules)]
        print(write_record(memory, lambda: build_escalation(memory, modules, args)).printed)
    elif command == "act":
        module = memory.require_module(args.module)
        print(write_record(memory, lambda: build_action(memory, module, args)).printed)
    elif command == "evidence":
        module = memory.require_module(args.module)
        print(write_record(memory, lambda: build_evidence(memory, module, args), module).printed)
    elif command == "feature":
        module = memory.require_module(args.module)
        refuse_bad_label_request(args)
        close_labels = label_warnings(memory, module, args)
        if args.add:
            new_feature = new_feature_request(args)
            written = write_record(memory, lambda: build_feature_addition(memory, module, args.feature_id, new_feature, args.why), module)
        else:
            refuse_add_only_options(args)
            cli_change = FeatureChange(
                status=None if args.decision else args.status, priority=args.priority, passes_review=args.passes_review, add_labels=args.label, remove_labels=args.remove_label, severity=args.severity, brief=args.brief, bottom_line=args.bottom_line,
            )
            decided = decided_change_request(args, cli_change)
            if decided:
                written = write_record(memory, lambda: build_decided_change(memory, module, args.feature_id, decided, args.why), module)
            else:
                written = write_record(memory, lambda: build_feature_change(memory, module, args.feature_id, cli_change, args.why), module)
        print(written.printed)
        warn_near_duplicates(close_labels, module, written.record_id)
    elif command == "iteration":
        module = memory.require_module(args.module)
        requested_acceptance = AcceptanceChange(args.add_acceptance, args.remove_acceptance, args.artifact_rev, args.decision)
        print(write_record(memory, lambda: build_acceptance_change(memory, module, args.iteration_id, requested_acceptance, args.why), module).printed)
    elif command == "learn":
        module = memory.require_module(args.module)
        print(write_record(memory, lambda: build_claim(memory, module, args)).printed)
    elif command == "related-questions":
        print(run_related_questions(memory, args))
    elif command == "digest" and args.digest_action == "show":
        print(run_digest_show(memory, args))
    elif command == "digest":
        day = digest_day(args.date)
        print(write_record(memory, lambda: build_digest(memory, day, args)).printed)
    elif command == "verdict":
        print(write_record(memory, lambda: build_verdict(memory, args.decision, args.words, args)).printed)
    elif command == CLEAR_COMMAND:
        return run_converse_clear(memory, args.record)
    elif command == THREAD_COMMAND:
        print(run_thread(memory, args))
    elif command == "pane-log":
        print(advance_pane_cursor(memory, *args.advance_cursor) if args.advance_cursor else render_pane_log(args.since, pane_log(memory, args.since), args.json))
    elif command == "rectag":
        print(tag_of_record(tagged_record(memory, args.record)).tag)
    elif command == "doctor":
        return run_doctor()
    elif command == "sync-adapters":
        for change in sync_adapters(args.codex_only):
            print(change)
    for refusal in memory.commit_refusals:
        print(refusal, file=sys.stderr)
    return COMMIT_REFUSED_EXIT_CODE if memory.commit_refusals else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
