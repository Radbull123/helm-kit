"""`intake run` and `intake to-routing`. `--source all` only starts one child process per source and waits.

A run covers named days (`--from/--to`, no state) or a window since a time (`--since <ISO UTC | last>`): the
since-window advances a per-source cursor in the state dir, and only on a clean run.
"""

import argparse
import asyncio
import json
import os
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Protocol

from pydantic import ValidationError

from intake.attachments import DEFAULT_ARTIFACTS_DIR
from intake.config import (
    DEFAULT_COMPACT_AT,
    DEFAULT_EFFORT,
    DEFAULT_MODEL,
    PROFILE_ERROR,
    SKILL_DIR,
    SOURCES,
    forbidden_credentials_present,
)
from intake.dates import DateRangeError, parse_day_range
from intake.fetch_state import (
    DEFAULT_STATE_DIR,
    SINCE_LAST,
    FetchWindow,
    SeenIndex,
    SinceError,
    parse_since,
    record_successful_fetch,
    resolve_since,
    window_until,
    write_last_fetch_table,
)
from intake.items import write_routing
from intake.local_source import LocalPlan, LocalSourceRefused, plan_local_run
from intake.runner import (
    DEFAULT_CONNECT_TIMEOUT_SECONDS,
    ClientFactory,
    IntakeSession,
    RunSettings,
    create_sdk_client,
)
from intake.settings import IntakeEnvironment, load_environment

ALL_SOURCES = "all"
EFFORT_LEVELS = ("low", "medium", "high")
USAGE_ERROR_EXIT = 2
NO_SOURCES_MESSAGE = (
    "intake refuses to start: no source is configured. Intake ships no source of its own: copy the <source> blocks "
    f"you need from examples/profile.example.md into profile.md, both in the skill's folder ({SKILL_DIR}), and edit them."
)
CREDENTIAL_REFUSED_EXIT = 3


class ScopeFlagError(ValueError):
    pass


@dataclass(frozen=True)
class RunScope:
    days: list[date]
    window: FetchWindow | None


class ChildProcess(Protocol):
    def wait(self) -> int: ...


Spawner = Callable[[str, list[str], Path], ChildProcess]
Clock = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(UTC)


def spawn_child(source: str, child_argv: list[str], log_path: Path) -> ChildProcess:
    with log_path.open("w", encoding="utf-8") as child_log:
        return subprocess.Popen(child_argv, stdout=child_log, stderr=subprocess.STDOUT)


def positive_int(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError(f"must be at least 1, got {value}")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="intake", description="Read-only intake of the sources the skill's profile.md declares, day by day."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    run_parser = commands.add_parser("run", help="fetch and parse one source, or every configured source in parallel")
    run_parser.add_argument(
        "--source",
        required=True,
        # With none configured the choices stay open, so that main() can refuse with the fix instead of argparse.
        choices=[*SOURCES, ALL_SOURCES] if SOURCES else None,
        help="a source from the skill's profile.md, or 'all'; a source's own scope limits what it reads",
    )
    run_parser.add_argument("--from", dest="from_day", help="first day, YYYY-MM-DD (UTC)")
    run_parser.add_argument("--to", dest="to_day", help="last day, YYYY-MM-DD (UTC), inclusive")
    run_parser.add_argument(
        "--since",
        help=f"window start, ISO UTC, or {SINCE_LAST!r} for the source's last fetch; replaces --from/--to",
    )
    run_parser.add_argument(
        "--state-dir", default=str(DEFAULT_STATE_DIR), help="where --since keeps last-fetch and seen files"
    )
    run_parser.add_argument(
        "--artifacts-dir",
        default=str(DEFAULT_ARTIFACTS_DIR),
        help="root of the topic folders that attachments marked store=artifacts are copied to",
    )
    scope = run_parser.add_mutually_exclusive_group()
    scope.add_argument("--brief", help="what to look for; default is everything")
    scope.add_argument("--all", dest="take_all", action="store_true", help="take everything (the default)")
    run_parser.add_argument("--module", help="module of the invoking lead, used as a hint")
    run_parser.add_argument("--out", required=True, help="run root; each source writes <out>/<source>/")
    run_parser.add_argument("--compact-at", type=int, default=DEFAULT_COMPACT_AT)
    run_parser.add_argument("--model", default=DEFAULT_MODEL)
    run_parser.add_argument("--effort", choices=EFFORT_LEVELS, default=DEFAULT_EFFORT)
    run_parser.add_argument("--no-tool-search", action="store_true", help="load the source tools up front")
    run_parser.add_argument("--connect-timeout", type=float, default=DEFAULT_CONNECT_TIMEOUT_SECONDS)
    run_parser.add_argument(
        "--max-continuations", type=positive_int, help="continuations per day; default is the source's own cap"
    )
    routing_parser = commands.add_parser("to-routing", help="convert a source run's items.jsonl to a routing table")
    routing_parser.add_argument("source_dir")
    return parser


def check_scope_flags(arguments: argparse.Namespace) -> None:
    has_days = arguments.from_day is not None or arguments.to_day is not None
    if arguments.since is not None:
        if has_days:
            raise ScopeFlagError("--since replaces --from/--to; pass one or the other")
        if arguments.brief:
            raise ScopeFlagError(
                "--since moves the cursor past everything up to now, so a --brief run would lose the rest; "
                "use --from/--to with --brief"
            )
        return
    if arguments.from_day is None or arguments.to_day is None:
        raise ScopeFlagError(f"pass --since <ISO UTC | {SINCE_LAST}>, or both --from and --to")


def run_scope(
    arguments: argparse.Namespace, state_dir: Path, run_start: datetime, max_window: timedelta | None
) -> RunScope:
    if arguments.since is None:
        return RunScope(days=parse_day_range(arguments.from_day, arguments.to_day), window=None)
    window = resolve_since(arguments.since, arguments.source, state_dir, run_start, max_window)
    return RunScope(days=window.days(), window=window)


def check_fanout_scope(arguments: argparse.Namespace, run_start: datetime, max_window: timedelta | None) -> None:
    """Each child resolves its own `last` cursor; the parent refuses only a bad day range or explicit time."""
    if arguments.since is None:
        parse_day_range(arguments.from_day, arguments.to_day)
    elif arguments.since != SINCE_LAST:
        window_until(parse_since(arguments.since), run_start, max_window)


def scope_argv(arguments: argparse.Namespace, state_dir: Path) -> list[str]:
    if arguments.since is not None:
        return ["--since", arguments.since, "--state-dir", str(state_dir)]
    return ["--from", arguments.from_day, "--to", arguments.to_day]


def child_argv(arguments: argparse.Namespace, source: str, out_dir: Path, state_dir: Path) -> list[str]:
    command = [
        sys.executable, "-P", "-m", "intake", "run",
        "--source", source,
        *scope_argv(arguments, state_dir),
        "--out", str(out_dir),
        "--artifacts-dir", str(Path(arguments.artifacts_dir).expanduser().resolve()),
        "--compact-at", str(arguments.compact_at),
        "--model", arguments.model,
        "--effort", arguments.effort,
        "--connect-timeout", str(arguments.connect_timeout),
    ]
    if arguments.brief:
        command += ["--brief", arguments.brief]
    if arguments.module:
        command += ["--module", arguments.module]
    if arguments.no_tool_search:
        command.append("--no-tool-search")
    if arguments.max_continuations is not None:
        command += ["--max-continuations", str(arguments.max_continuations)]
    return command


def run_all_sources(arguments: argparse.Namespace, out_dir: Path, state_dir: Path, spawn: Spawner) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    children = {
        source: spawn(source, child_argv(arguments, source, out_dir, state_dir), out_dir / f"{source}-child.log")
        for source in SOURCES
    }
    exit_codes = {source: child.wait() for source, child in children.items()}
    (out_dir / "fanout.json").write_text(json.dumps({"exit_codes": exit_codes}, indent=2) + "\n", encoding="utf-8")
    for source, exit_code in exit_codes.items():
        print(f"{source}: exit {exit_code}, folder {out_dir / source}")
    if arguments.since is not None:
        # The children rendered the table in parallel; this render sees every child's final cursor.
        print(write_last_fetch_table(state_dir))
    return 0 if all(exit_code == 0 for exit_code in exit_codes.values()) else 1


def finish_without_files(arguments: argparse.Namespace, window: FetchWindow | None, state_dir: Path, clock: Clock) -> int:
    """A local folder with nothing modified in the window is a clean, empty run: the cursor still moves."""
    print(f"intake {arguments.source}: no file in the folder was modified in the window; nothing to read.")
    if window:
        seen_index = SeenIndex.load(state_dir, arguments.source, window.end)
        record_successful_fetch(state_dir, window, Path(arguments.out) / arguments.source, 0, seen_index, clock())
    return 0


def run_one_source(
    arguments: argparse.Namespace,
    scope: RunScope,
    out_dir: Path,
    state_dir: Path,
    client_factory: ClientFactory,
    clock: Clock,
) -> int:
    window = scope.window
    profile = SOURCES[arguments.source]
    plan = LocalPlan(files=(), days=tuple(scope.days))
    if profile.is_local:
        try:
            plan = plan_local_run(profile, arguments.source, scope.days, window)
        except LocalSourceRefused as error:
            print(f"intake refuses to run: {error}", file=sys.stderr)
            return USAGE_ERROR_EXIT
        if not plan.files:
            return finish_without_files(arguments, window, state_dir, clock)
    settings = RunSettings(
        source=arguments.source,
        days=list(plan.days),
        request=arguments.brief,
        module=arguments.module,
        source_dir=out_dir / arguments.source,
        compact_at=arguments.compact_at,
        model=arguments.model,
        effort=arguments.effort,
        tool_search=not arguments.no_tool_search,
        connect_timeout_seconds=arguments.connect_timeout,
        max_continuations=arguments.max_continuations,
        since=arguments.since,
        window=window,
        artifacts_dir=Path(arguments.artifacts_dir).expanduser().resolve(),
        local_files=plan.files,
    )
    seen_index = SeenIndex.load(state_dir, arguments.source, window.end) if window else None
    session = IntakeSession(settings, client_factory, seen_index)
    exit_code = asyncio.run(session.run())
    for error in session.log["errors"]:
        print(f"intake {arguments.source}: {error}", file=sys.stderr)
    if window and exit_code == 0 and session.every_chunk_complete:
        record_successful_fetch(
            state_dir, window, settings.source_dir, session.state.items_written, session.seen_index, clock()
        )
    return exit_code


def main(
    argv: list[str] | None = None,
    environ: Mapping[str, str] | None = None,
    client_factory: ClientFactory = create_sdk_client,
    spawn: Spawner = spawn_child,
    clock: Clock = utc_now,
) -> int:
    if PROFILE_ERROR:
        print(f"intake refuses to start: the skill's profile.md is unusable: {PROFILE_ERROR}.", file=sys.stderr)
        return USAGE_ERROR_EXIT
    arguments = build_parser().parse_args(argv)
    if arguments.command == "run" and not SOURCES:
        print(NO_SOURCES_MESSAGE, file=sys.stderr)
        return USAGE_ERROR_EXIT
    credentials = forbidden_credentials_present(os.environ if environ is None else environ)
    if credentials:
        print(
            f"intake refuses to start: {', '.join(credentials)} set. Runs use the claude.ai /login credential only; "
            "unset these and retry.",
            file=sys.stderr,
        )
        return CREDENTIAL_REFUSED_EXIT
    if arguments.command == "to-routing":
        print(write_routing(Path(arguments.source_dir).expanduser().resolve()))
        return 0
    out_dir = Path(arguments.out).expanduser().resolve()
    state_dir = Path(arguments.state_dir).expanduser().resolve()
    run_start = clock()
    try:
        environment = IntakeEnvironment() if environ is None else load_environment(environ)
        check_scope_flags(arguments)
        if arguments.source == ALL_SOURCES:
            check_fanout_scope(arguments, run_start, environment.max_since_window)
        else:
            scope = run_scope(arguments, state_dir, run_start, environment.max_since_window)
    except (ScopeFlagError, DateRangeError, SinceError, ValidationError) as error:
        print(f"intake: {error}", file=sys.stderr)
        return USAGE_ERROR_EXIT
    if arguments.source == ALL_SOURCES:
        return run_all_sources(arguments, out_dir, state_dir, spawn)
    return run_one_source(arguments, scope, out_dir, state_dir, client_factory, clock)


def console_main() -> None:
    sys.exit(main())
