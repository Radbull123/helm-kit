"""The permission ask and deny rules as the owner meets them: what install, upgrade, rollback and uninstall write
into the settings file and the install record, and which commands the shipped rules cover.

Nothing here drives Claude Code: whether it prompts is checked in a live session, not by this suite.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from fnmatch import fnmatchcase
from pathlib import Path
from typing import NamedTuple

import pytest

from kit.tests.helm_kit_runs import (
    INSTALL_OPTIONS,
    NEXT_RELEASE,
    THIRD_RELEASE,
    install,
    project_files,
    release_files,
    run_helm_kit,
    tag_release,
)
from kit.tests.hook_runs import release_wiring_template

SETTINGS_FILE = Path(".claude") / "settings.local.json"
SHIPPED_RULES = [
    "Bash(sh)",
    "Bash(sh -*)",
    "Bash(bash)",
    "Bash(bash -*)",
    "Bash(zsh)",
    "Bash(zsh -*)",
    "Bash(eval *)",
    "Bash(env -S*)",
    "Bash(*claude plugin*)",
    "Edit(//**/helm-session-id)",
]
SHIPPED_DENY_RULES = ["Bash(*harness*web*unlock*)", "Bash(*harness_control_plane.owner.mint*)"]
# Each row: the command, and whether a shipped deny rule must cover it.
DENY_CASES = [
    ("harness web unlock", True),
    ("bin/harness-web unlock", True),
    ("./harness/bin/harness web unlock", True),
    ("docker compose exec -T api python -m harness_control_plane.owner.mint", True),
    ("harness web", False),
    ("uv run pytest control_plane/tests/test_harness_web.py", False),
]
# The next release drops one shipped rule and adds one, so a list left as it was would show.
NEXT_RULES = [*(rule for rule in SHIPPED_RULES if rule != "Bash(zsh -*)"), "Bash(dash -*)"]
EDITED_RULE = "Bash(env -S *)"  # the owner's edit of the kit's `env -S` rule

# Each row: the command, the part of it Claude Code matches (written by hand from its permission docs; the heredoc's
# as observed), and whether a rule must cover that part.
COMMAND_CASES = [
    ("cd /memory/decisions && sh -c $'echo x > D-T-9001.md'", "sh -c $'echo x > D-T-9001.md'", True),
    ("sh -c 'rg --pre cat x .'", "sh -c 'rg --pre cat x .'", True),
    ("bash -c 'echo x'", "bash -c 'echo x'", True),
    ("zsh -c 'echo x'", "zsh -c 'echo x'", True),
    ("eval 'echo x'", "eval 'echo x'", True),
    ("env -S 'echo x'", "env -S 'echo x'", True),
    ("echo 'echo x' | sh", "sh", True),
    ("echo 'echo x' | zsh", "zsh", True),
    ("echo 'echo x' | bash -s", "bash -s", True),
    ("bash <<'EOF'\necho x\nEOF", "bash", True),
    ("cd /work && claude plugin list", "claude plugin list", True),
    ("bash build.sh", "bash build.sh", False),
    ("env FOO=1 make", "env FOO=1 make", False),
]


# Red when a shipped rule is narrowed or mistyped.
def test_shipped_ask_rules__when_read_against_the_forms_the_owner_named__then_only_commands_handed_over_as_text_are_covered():
    """The rule text the kit ships against the forms the owner named. It says nothing about what Claude Code does."""
    ask_rules = release_wiring_template().ask_rules
    patterns = [rule.removeprefix("Bash(").removesuffix(")") for rule in ask_rules if rule.startswith("Bash(")]
    covered = {command: any(fnmatchcase(part, pattern) for pattern in patterns) for command, part, _ in COMMAND_CASES}
    assert covered == {command: expected for command, _, expected in COMMAND_CASES}


# Red when a shipped deny rule is narrowed or mistyped.
def test_shipped_deny_rules__when_read_against_the_unlock_commands_forms__then_they_and_no_other_command_are_covered():
    """The rule text the kit ships; test_deny_rules_live.py shows Claude Code refusing a covered command."""
    patterns = [rule.removeprefix("Bash(").removesuffix(")") for rule in release_wiring_template().deny_rules]
    covered = {command: any(fnmatchcase(command, pattern) for pattern in patterns) for command, _ in DENY_CASES}
    assert covered == dict(DENY_CASES)


class RulesState(NamedTuple):
    """The settings file's `permissions` object, None when there is none, and the rules the record lists."""

    permissions: object
    recorded_ask: list[str]
    recorded_deny: list[str]


NO_RULES = RulesState(None, [], [])


def wired(rules: list[str], deny_rules: list[str] = SHIPPED_DENY_RULES) -> RulesState:
    return RulesState({"ask": rules, "deny": deny_rules}, rules, deny_rules)


def rules_state(project: Path) -> RulesState:
    settings_file = project / SETTINGS_FILE
    record_file = project / ".harness" / "install.json"
    settings = json.loads(settings_file.read_text()) if settings_file.is_file() else {}
    record = json.loads(record_file.read_text()) if record_file.is_file() else {}
    return RulesState(settings.get("permissions"), record.get("ask_rules", []), record.get("deny_rules", []))


def a_shipped_release(kit: Path, environ: dict[str, str], tag: str = NEXT_RELEASE) -> None:
    """A release wiring the lists this repository's own template ships."""
    template = release_wiring_template()
    files = release_files(ask_rules=template.ask_rules, deny_rules=template.deny_rules, standard="# STANDARD 3\n")
    tag_release(kit, environ, files, tag)


def edit_asked(project: Path, edit: Callable[[list[str]], None]) -> None:
    settings_file = project / SETTINGS_FILE
    settings = json.loads(settings_file.read_text())
    edit(settings["permissions"]["ask"])
    settings_file.write_text(json.dumps(settings, indent=2) + "\n")


def moved(command: str, project: Path, kit: Path, environ: dict[str, str]) -> RulesState:
    outcome = run_helm_kit([command, "--project", str(project)], environ, kit)
    assert outcome.exit_code == 0, outcome.text
    return rules_state(project)


def installed_with_the_shipped_list(project: Path, kit: Path, environ: dict[str, str]) -> RulesState:
    a_shipped_release(kit, environ)
    assert install(project, environ, kit, *INSTALL_OPTIONS).exit_code == 0
    return rules_state(project)


def uninstalled(project: Path, kit: Path, environ: dict[str, str]) -> RulesState:
    assert installed_with_the_shipped_list(project, kit, environ) == wired(SHIPPED_RULES)
    return moved("uninstall", project, kit, environ)


def upgraded_from_a_release_without_rules(project: Path, kit: Path, environ: dict[str, str]) -> RulesState:
    """The installed record lacks the field, as one written by an older helm-kit does."""
    tag_release(kit, environ, release_files(ask_rules=(), deny_rules=(), standard="# STANDARD 2\n"), NEXT_RELEASE)
    assert install(project, environ, kit, *INSTALL_OPTIONS).exit_code == 0
    assert rules_state(project) == NO_RULES
    record_file = project / ".harness" / "install.json"
    record = json.loads(record_file.read_text())
    record.pop("ask_rules", None)
    record.pop("deny_rules", None)
    record_file.write_text(json.dumps(record, indent=2) + "\n")
    a_shipped_release(kit, environ, THIRD_RELEASE)
    return moved("upgrade", project, kit, environ)


def upgraded_after_the_owner_removed_one_rule_and_edited_another(
    project: Path, kit: Path, environ: dict[str, str]
) -> RulesState:
    assert installed_with_the_shipped_list(project, kit, environ) == wired(SHIPPED_RULES)

    def remove_one_and_edit_another(asked: list[str]) -> None:
        asked.remove("Bash(eval *)")
        asked[asked.index("Bash(env -S*)")] = EDITED_RULE

    edit_asked(project, remove_one_and_edit_another)
    files = release_files(ask_rules=NEXT_RULES, deny_rules=SHIPPED_DENY_RULES, standard="# STANDARD 4\n")
    tag_release(kit, environ, files, THIRD_RELEASE)
    return moved("upgrade", project, kit, environ)


def rolled_back_to_a_release_without_rules(project: Path, kit: Path, environ: dict[str, str]) -> RulesState:
    assert upgraded_from_a_release_without_rules(project, kit, environ) == wired(SHIPPED_RULES)
    return moved("rollback", project, kit, environ)


def uninstalled_after_the_owner_copied_a_rule_of_the_kits(
    project: Path, kit: Path, environ: dict[str, str]
) -> RulesState:
    assert installed_with_the_shipped_list(project, kit, environ) == wired(SHIPPED_RULES)
    edit_asked(project, lambda asked: asked.append("Bash(sh)"))
    return moved("uninstall", project, kit, environ)


# Install, and the upgrade from a release without rules, are asserted inside the scenarios that start from them.
RULES_CASES: list[tuple[Callable[[Path, Path, dict[str, str]], RulesState], RulesState]] = [
    (uninstalled, NO_RULES),
    (
        upgraded_after_the_owner_removed_one_rule_and_edited_another,
        RulesState({"ask": [EDITED_RULE, *NEXT_RULES], "deny": SHIPPED_DENY_RULES}, NEXT_RULES, SHIPPED_DENY_RULES),
    ),
    (rolled_back_to_a_release_without_rules, NO_RULES),
    (uninstalled_after_the_owner_copied_a_rule_of_the_kits, RulesState({"ask": ["Bash(sh)"]}, [], [])),
]


# Red when the template loses a shipped rule, when `_reconcile_settings` stops taking the recorded rules out or putting
# the release's in, or when `remove_all` forgets them.
@pytest.mark.parametrize(
    ("scenario", "expected"), RULES_CASES, ids=[scenario.__name__.replace("_", " ") for scenario, _ in RULES_CASES]
)
def test_permission_rules__when_the_project_moves_between_releases__then_the_settings_file_and_the_record_follow_its_release(
    host_project, released_kit, install_environ, scenario, expected
):
    assert scenario(host_project, released_kit, install_environ) == expected


# Red when `ClaudeSettings.load` stops checking the shape of `permissions`.
@pytest.mark.parametrize(
    ("permissions", "named_list"),
    [({"ask": "Bash(ls)"}, "ask"), ({"deny": "Bash(ls)"}, "deny"), (None, "ask")],
    ids=["ask is text", "deny is text", "permissions is null"],
)
def test_install__when_the_kit_cannot_merge_into_permissions__then_refused_before_writing(
    host_project, released_kit, install_environ, permissions, named_list
):
    settings_file = host_project / SETTINGS_FILE
    settings_file.parent.mkdir()
    settings_file.write_text(json.dumps({"permissions": permissions}) + "\n")
    before = project_files(host_project)
    outcome = install(host_project, install_environ, released_kit, *INSTALL_OPTIONS)
    assert outcome.exit_code == 2, outcome.text
    for fragment in (str(settings_file), "permissions must be an object", f"{named_list} a list"):
        assert fragment in outcome.text, outcome.text
    assert project_files(host_project) == before
