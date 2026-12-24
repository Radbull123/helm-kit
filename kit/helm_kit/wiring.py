"""Make a project's settings entries and exclude lines equal to what the checked-out release asks for.

`reconcile` is the one routine behind install, upgrade and rollback: desired state from the tree, recorded state
from the install record, then remove and add the difference.

A project loads the harness as a Claude Code plugin, so there is nothing under `.claude/` to link: the settings
file names the marketplace in `harness/` and turns the plugin on, and the guard hooks stay what they always were,
command entries that name a file by its path. One file is copied, into `.claude/rules/`, because a plugin cannot
ship rules.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from helm_kit.claude_settings import (
    HOOKS_KEY,
    PRECOMPUTE_KEY,
    WINDOW_KEY,
    ClaudeSettings,
    HookEntries,
    JsonObject,
    RuleList,
    SettingsFileError,
)
from helm_kit.exclude_file import exclude_pattern, remove_block, write_block
from helm_kit.install_record import InstallRecord
from helm_kit.kit_tree import WIRING_TEMPLATE_PATH, WiringTree
from helm_kit.outcome import StepFailed
from helm_kit.plugin import (
    ENABLED_PLUGINS_KEY,
    KNOWN_MARKETPLACES_KEY,
    MARKETPLACE_NAME,
    PLUGIN_ID,
    PLUGIN_IDS,
    PLUGIN_MANIFEST_PATH,
    marketplace_entry,
)
from helm_kit.project_layout import (
    CODEX_AGENTS_FILE,
    CODEX_SKILLS_FOLDER,
    CONTROL_FOLDER,
    HARNESS_FOLDER,
    INSTALL_RECORD_PATH,
    MISSING_HOOK_NOTES_PATH,
    PROJECT_FILE_PATH,
    RULES_FILE_PATH,
)
from helm_kit.project_settings_file import AutoCompactSettings
from helm_kit.runner import Runner, git

REPO_ROOT_PREFIX = "/"
EXCLUDE_GIT_PATH = "info/exclude"
RULES_SOURCE_PATH = "core/rules/helm-kit.md"
NOT_A_RULES_FOLDER = (
    "{folder} is a link or a file, and helm-kit writes its rules only into a real folder there; make it a folder, with "
    "links inside it to any rules it shares, then run the command again"
)
NOT_THE_KITS_RULES = (
    "{rules_file} does not hold what helm-kit wrote there, and the kit never overwrites it; move what you want to keep "
    "to another file in that folder, delete this one, then run the command again"
)
# The one instruction that turns the unit off; every message that tells the owner how to do it carries this clause.
OFF_SWITCH = f'set "auto_compact": {{"enabled": false}} in {PROJECT_FILE_PATH}'
# What a refusal adds to "remove it" once a project exists to hold the switch; at install `.harness/` is not there yet.
OFF_SWITCH_ALTERNATIVE = f", or {OFF_SWITCH} so the kit writes none of the auto-compact unit"
STANDING_VALUE = "{settings_path} already has {key}, which the kit did not write; remove it{alternative}"
EDITED_VALUE = (
    "{settings_path} holds {key} {found} where the kit wrote {written}; put {written} back, or {off_switch} and run "
    "helm-kit upgrade, which then leaves {key} as it is"
)
# How `harness doctor` (src/harness_core/harness.py, which keeps its own copies of this and of the comment rule below)
# tells the unit's gate group; a test ties the reference to the release's template.
GATE_HOOK_REFERENCE = f"{HARNESS_FOLDER}/hooks/compaction_gate.py"
SHELL_COMMENT = re.compile(r"(?:^|(?<=\s))#")
EDITED_GROUP = (
    "{settings_path} holds a {event} hook group that runs {gate_hook} and is not the group the kit wrote, so applying the "
    "unit would stand a second gate beside it; the kit's group is in the settings entries of {record_file} and in "
    "{harness_folder}/{template_file}: put it back as written, or {off_switch} and run helm-kit upgrade, which then "
    "leaves that group as it is"
)
FOREIGN_GROUP = (
    "{settings_path} holds a {event} hook group that runs {gate_hook}, which the kit did not write; remove it{alternative}"
)


def _group_commands(group: object) -> set[str]:
    hooks = group.get("hooks") if isinstance(group, dict) else None
    return {str(hook["command"]) for hook in hooks if isinstance(hook, dict) and "command" in hook} if isinstance(hooks, list) else set()


def _runs_gate(group: object) -> bool:
    """Whether a hook group runs the gate; the words of a shell comment run nothing."""
    return any(
        GATE_HOOK_REFERENCE in "\n".join(SHELL_COMMENT.split(line, maxsplit=1)[0] for line in command.splitlines())
        for command in _group_commands(group)
    )


class DesiredWiring(BaseModel):
    """What one release wants in the project's settings file: the hook entries, the plugin entries, the top-level
    values and the permission rules. The auto-compact unit is in both the hook entries and the values, or in
    neither."""

    model_config = ConfigDict(frozen=True)

    hook_entries: HookEntries
    marketplaces: JsonObject
    plugins: JsonObject
    values: JsonObject
    permission_rules: dict[RuleList, list[str]]


@dataclass(frozen=True)
class ExcludeLocation:
    """The host repo's exclude file and the project's place inside that repo, as an anchored prefix."""

    exclude_file: Path
    project_prefix: str
    shared_by_worktrees: bool


class ProjectWiring:
    def __init__(
        self, project: Path, memory_dir: str, settings_path: str, runner: Runner, auto_compact: AutoCompactSettings
    ) -> None:
        self.project = project
        self.memory_dir = memory_dir
        self.settings_file = settings_path
        self.settings_path = project / settings_path
        self.rules_file = project / RULES_FILE_PATH
        self.runner = runner
        self.auto_compact = auto_compact

    def desired(self, tree: WiringTree) -> DesiredWiring:
        """The unit's hook groups join the template's, and its two values are wanted, only when the release ships the
        unit and the project's switch is on; otherwise neither, so a window never stands without its gate."""
        hook_entries = {event: [*groups] for event, groups in tree.wiring_template.hooks.items() if groups}
        values: JsonObject = {}
        unit = tree.wiring_template.auto_compact
        if unit is not None and self.auto_compact.enabled:
            for event, groups in unit.hooks.items():
                if groups:
                    hook_entries.setdefault(event, []).extend(groups)
            values = {WINDOW_KEY: self.auto_compact.window_tokens, PRECOMPUTE_KEY: False}
        return DesiredWiring(
            hook_entries=hook_entries,
            marketplaces={MARKETPLACE_NAME: marketplace_entry()},
            plugins={plugin_id: True for plugin_id in PLUGIN_IDS},
            values=values,
            permission_rules={
                RuleList.ASK: [*tree.wiring_template.ask_rules],
                RuleList.DENY: [*tree.wiring_template.deny_rules],
            },
        )

    def rules_stand(self, record: InstallRecord) -> bool:
        """Whether the rules file and the record's copy are as the release in `harness/` ships them; for a release that
        ships none, whether the record names none."""
        shipped = self._shipped_rules()
        return record.rules_text == shipped and (shipped is None or self._holds_kit_rules(record))

    def is_applied(self, tree: WiringTree, record: InstallRecord) -> bool:
        """Whether the record already holds what the project file asks of this release's unit, groups and values, the
        settings file still holds the values and the unit's gate groups the record says the kit wrote, and the rules file
        stands as the release ships it; a file the owner changed is for `conflicts`."""
        unit = tree.wiring_template.auto_compact
        values = self.desired(tree).values
        recorded_hooks = record.settings_entries.get(HOOKS_KEY, {})
        unit_groups = [(event, group) for event, groups in (unit.hooks.items() if unit else ()) for group in groups]
        groups_match = all((group in recorded_hooks.get(event, [])) is bool(values) for event, group in unit_groups)
        recorded_unit_groups = [(event, group) for event, group in unit_groups if group in recorded_hooks.get(event, [])]
        return (
            self.rules_stand(record)
            and groups_match
            and record.settings_values == values
            and self._holds_recorded_unit(record, recorded_unit_groups)
        )

    def _holds_recorded_unit(self, record: InstallRecord, recorded_groups: list[tuple[str, JsonObject]]) -> bool:
        if not record.settings_values and not recorded_groups:
            return True
        try:
            document = ClaudeSettings.load(self.settings_path).document
        except SettingsFileError:
            return False
        settings_hooks = document.get(HOOKS_KEY)
        settings_hooks = settings_hooks if isinstance(settings_hooks, dict) else {}
        holds_values = all(document.get(key) == written for key, written in record.settings_values.items())
        return holds_values and all(group in (settings_hooks.get(event) or []) for event, group in recorded_groups)

    def conflicts(
        self, tree: WiringTree, record: InstallRecord, with_codex: bool = False, at_install: bool = False
    ) -> list[str]:
        """What stands in the way of this tree's wiring; nothing is written while the list is not empty. At install the
        refusals do not offer the off switch, which lives in a project file that does not exist yet."""
        written_paths = [self.settings_file]
        if with_codex or record.codex_paths:
            written_paths.append(CODEX_SKILLS_FOLDER)
        found = [
            f"{written_path} is a link; the kit never writes through a link out of the project"
            for written_path in dict.fromkeys(written_paths)
            if self._passes_through_a_link(written_path)
        ]
        rules_folder = self.rules_file.parent
        if rules_folder.is_symlink() or rules_folder.is_file():
            found.append(NOT_A_RULES_FOLDER.format(folder=rules_folder))
        elif os.path.lexists(self.rules_file) and not self._holds_kit_rules(record):
            found.append(NOT_THE_KITS_RULES.format(rules_file=self.rules_file))
        try:
            settings = ClaudeSettings.load(self.settings_path)
        except SettingsFileError as error:
            return [*found, str(error)]
        alternative = "" if at_install else OFF_SWITCH_ALTERNATIVE
        return [
            *found,
            *self._standing_plugin_entries(settings, record),
            *self._standing_values(settings, self.desired(tree).values, record, alternative),
            *self._edited_unit_groups(settings, tree, record, alternative),
        ]

    def reconcile(self, tree: WiringTree, record: InstallRecord) -> InstallRecord:
        """The record follows each write, so a failure half-way leaves a record that matches the disk."""
        found = self.conflicts(tree, record)
        if found:
            raise StepFailed("; ".join(found))
        self._reconcile_settings(self.desired(tree), record)
        record.save()
        self.hide_from_host_repo(record)
        self._reconcile_rules(record)
        return record

    def hide_from_host_repo(self, record: InstallRecord) -> None:
        """Rewrites this project's block in the host repo's exclude file; a project outside any repo gets none."""
        location = self._exclude_location()
        if location is None:
            record.exclude_lines = []
        else:
            record.exclude_lines = [
                exclude_pattern(location.project_prefix + path) for path in self._hidden_paths(record)
            ]
            write_block(location.exclude_file, location.project_prefix, record.exclude_lines)
        record.save()

    def host_repo_notes(self) -> list[str]:
        """What the owner should know about the host repo after the kit's paths were hidden in it."""
        location = self._exclude_location()
        if location is None or not location.shared_by_worktrees:
            return []
        return [
            f"warning: {self.project} is a linked git worktree, so the kit's exclude lines are in the shared file "
            f"{location.exclude_file}; untracked paths with the same names are hidden in the repo's other "
            "worktrees too"
        ]

    def is_in_host_repo(self) -> bool:
        return self._exclude_location() is not None

    def remove_all(self, record: InstallRecord) -> None:
        """Takes out exactly what the record lists; entries the kit did not write stay."""
        for recorded_path in record.codex_paths:
            self._remove_codex_path(recorded_path)
        if self._holds_kit_rules(record):
            self.rules_file.unlink()
        if self.settings_path.exists():
            settings = ClaudeSettings.load(self.settings_path)
            settings.remove_hooks(record.kit_hooks)
            settings.remove_plugins(record.kit_plugins)
            settings.remove_values(record.kit_values)
            for rule_list, kit_rules in record.kit_permission_rules.items():
                settings.remove_rules(rule_list, kit_rules)
            if record.created_settings_file and not settings.document:
                self.settings_path.unlink()
            else:
                settings.save()
        # Saved right after the settings write: a rerun on the old record would remove the owner's equal copies too.
        record.keep_kit_entries(settings_hooks=None, settings_plugins=None, settings_values=None, settings_rules=None)
        record.created_settings_file = False
        # An install that failed early has no record on disk, and its undo must not try to create one.
        if record.path.is_file():
            record.save()
        location = self._exclude_location()
        if location is not None:
            remove_block(location.exclude_file, location.project_prefix)
        for folder in sorted(record.created_folders, key=lambda created: created.count("/"), reverse=True):
            created_folder = self.project / folder
            if created_folder.is_dir() and not os.listdir(created_folder):
                created_folder.rmdir()
        record.codex_paths, record.exclude_lines, record.created_folders = [], [], []

    def settings_bytes(self) -> bytes | None:
        """The settings file as it stands, or None when there is none."""
        return self.settings_path.read_bytes() if self.settings_path.is_file() else None

    def restore_settings(self, bytes_before: bytes | None) -> None:
        """Writes a settings file that stood before the install back byte for byte; its mode never changed."""
        if bytes_before is not None:
            self.settings_path.write_bytes(bytes_before)

    def undo_settings_write(self, bytes_before: bytes | None) -> None:
        """Puts the settings file as it stood before a write of the apply: the same bytes, or no file when none stood."""
        if bytes_before is None:
            self.settings_path.unlink(missing_ok=True)
        else:
            self.restore_settings(bytes_before)

    def prepare_codex_adapter(self, record: InstallRecord) -> None:
        """Before the harness writes its Codex adapter: its folder exists and links to skills that left are gone."""
        self.make_folder(self.project / CODEX_SKILLS_FOLDER, record)
        for recorded_path in record.codex_paths:
            recorded_link = self.project / recorded_path
            if recorded_link.is_symlink() and not recorded_link.exists():
                recorded_link.unlink()

    def adopt_codex_adapter(self, record: InstallRecord) -> None:
        """After the harness wrote its Codex adapter: record AGENTS.md and the skill links, and hide them."""
        harness_root = (self.project / HARNESS_FOLDER).resolve()
        skill_links = sorted(
            f"{CODEX_SKILLS_FOLDER}/{entry.name}"
            for entry in (self.project / CODEX_SKILLS_FOLDER).iterdir()
            if entry.is_symlink() and entry.resolve().is_relative_to(harness_root)
        )
        record.codex_paths = [CODEX_AGENTS_FILE, *skill_links]
        self.hide_from_host_repo(record)

    def cannot_load_notes(self, record: InstallRecord) -> list[str]:
        """Why a session in this project would come up without Helm; an empty list means it loads."""
        if not (self.project / HARNESS_FOLDER / PLUGIN_MANIFEST_PATH).is_file():
            return [
                f"warning: {self.project / HARNESS_FOLDER} has no {PLUGIN_MANIFEST_PATH}, so no session in this "
                "project loads Helm; run helm-kit upgrade to put a release there that carries one"
            ]
        try:
            settings = ClaudeSettings.load(self.settings_path)
        except SettingsFileError as error:
            return [f"warning: {error}, so no session in this project loads Helm"]
        missing = [
            f"{key} has no entry for {name}"
            for key, name in ((KNOWN_MARKETPLACES_KEY, MARKETPLACE_NAME), (ENABLED_PLUGINS_KEY, PLUGIN_ID))
            if settings.entry_of(key, name) is None
        ]
        if not missing:
            return []
        return [
            f"warning: {self.settings_path} {' and '.join(missing)}, so no session in this project loads Helm; "
            "run helm-kit upgrade to write them again"
        ]

    def make_folder(self, folder: Path, record: InstallRecord) -> None:
        """Creates the folder and notes each level that was not there, so uninstall can take them away again."""
        missing_levels = []
        level = folder
        while not level.exists():
            missing_levels.append(level)
            level = level.parent
        for missing_level in reversed(missing_levels):
            missing_level.mkdir()
            record.created_folders.append(missing_level.relative_to(self.project).as_posix())

    def _passes_through_a_link(self, written_path: str) -> bool:
        written = self.project / written_path
        levels_inside_project = [level for level in (written, *written.parents) if self.project in level.parents]
        return any(level.is_symlink() for level in levels_inside_project)

    def _standing_plugin_entries(self, settings: ClaudeSettings, record: InstallRecord) -> list[str]:
        """An entry of the owner's under the kit's own names is theirs; the kit says so rather than overwriting it."""
        recorded = record.kit_plugins
        found = []
        for key, name, already_the_kit_s in (
            (KNOWN_MARKETPLACES_KEY, MARKETPLACE_NAME, MARKETPLACE_NAME in recorded.marketplaces),
            (ENABLED_PLUGINS_KEY, PLUGIN_ID, PLUGIN_ID in recorded.plugins),
        ):
            standing = settings.entry_of(key, name)
            if standing is not None and not already_the_kit_s:
                found.append(
                    f"{self.settings_path} already has {key}.{name}, which the kit did not write; remove that "
                    "entry, or run helm-kit uninstall first if an older install left it"
                )
        return found

    def _standing_values(
        self, settings: ClaudeSettings, values: JsonObject, record: InstallRecord, alternative: str
    ) -> list[str]:
        """A key of the unit that the owner wrote is theirs, and so is one the kit wrote that the owner has since
        changed while the unit is still wanted; the kit says so rather than overwrite either, or drop the key from its
        record and leave the gate wired beside a window it no longer owns."""
        owners = [
            STANDING_VALUE.format(settings_path=self.settings_path, key=key, alternative=alternative)
            for key in values
            if key in settings.document and key not in record.settings_values
        ]
        edited = [
            EDITED_VALUE.format(
                settings_path=self.settings_path,
                key=key,
                found=json.dumps(settings.document[key]),
                written=json.dumps(written),
                off_switch=OFF_SWITCH,
            )
            for key, written in record.settings_values.items()
            if values and key in settings.document and settings.document[key] != written
        ]
        return [*owners, *edited]

    def _edited_unit_groups(
        self, settings: ClaudeSettings, tree: WiringTree, record: InstallRecord, alternative: str
    ) -> list[str]:
        """One gate: while the unit is wanted, a hook group that runs the gate and is not a copy the kit recorded (the
        owner edited the kit's, or wrote their own) is refused, because the kit removes only an exact copy and would
        leave it standing beside the group it adds."""
        if tree.wiring_template.auto_compact is None or not self.desired(tree).values:
            return []
        recorded_hooks = record.settings_entries.get(HOOKS_KEY, {})
        kit_wrote_a_gate = any(_runs_gate(group) for groups in recorded_hooks.values() for group in groups)
        wording = EDITED_GROUP if kit_wrote_a_gate else FOREIGN_GROUP
        settings_hooks = settings.document.get(HOOKS_KEY)
        settings_hooks = settings_hooks if isinstance(settings_hooks, dict) else {}
        return [
            wording.format(
                settings_path=self.settings_path,
                event=event,
                gate_hook=GATE_HOOK_REFERENCE,
                record_file=INSTALL_RECORD_PATH,
                harness_folder=HARNESS_FOLDER,
                template_file=WIRING_TEMPLATE_PATH,
                off_switch=OFF_SWITCH,
                alternative=alternative,
            )
            for event, standing_groups in settings_hooks.items()
            for group in (standing_groups if isinstance(standing_groups, list) else [])
            if group not in recorded_hooks.get(event, []) and _runs_gate(group)
        ]

    def _reconcile_settings(self, desired: DesiredWiring, record: InstallRecord) -> None:
        try:
            settings = ClaudeSettings.load(self.settings_path)
        except SettingsFileError as error:
            raise StepFailed(str(error)) from error
        settings.remove_hooks(record.kit_hooks)
        settings.remove_plugins(record.kit_plugins)
        settings.remove_values(record.kit_values)
        for rule_list, kit_rules in record.kit_permission_rules.items():
            settings.remove_rules(rule_list, kit_rules)
        self.make_folder(self.settings_path.parent, record)
        added_hooks = settings.add_hooks(desired.hook_entries)
        added_plugins = settings.add_plugins(desired.marketplaces, desired.plugins)
        added_values = settings.add_values(desired.values)
        added_rules = {
            rule_list: settings.add_rules(rule_list, rules) for rule_list, rules in desired.permission_rules.items()
        }
        record.created_settings_file = record.created_settings_file or not settings.existed
        record.settings_file = self.settings_file
        settings.save()
        # Only after the save: a record ahead of the file would forget entries the file still holds.
        record.keep_kit_entries(
            settings_hooks=added_hooks,
            settings_plugins=added_plugins,
            settings_values=added_values,
            settings_rules=added_rules,
        )

    def _shipped_rules(self) -> str | None:
        """The rules of the release in `harness/`, or None for one cut before they were a file."""
        source = self.project / HARNESS_FOLDER / RULES_SOURCE_PATH
        return source.read_text() if source.is_file() else None

    def _holds_kit_rules(self, record: InstallRecord) -> bool:
        """Whether the rules file, in place, is exactly the text the record names or the release in `harness/` ships:
        only then may the kit write over it or delete it."""
        if self.rules_file.parent.is_symlink() or self.rules_file.is_symlink() or not self.rules_file.is_file():
            return False
        kit_texts = [text.encode() for text in (record.rules_text, self._shipped_rules()) if text is not None]
        return self.rules_file.read_bytes() in kit_texts

    def _reconcile_rules(self, record: InstallRecord) -> None:
        """The last write of `reconcile`, so no other write can fail after it; `conflicts` has let the kit write here.

        The record names the text before the file holds it, so a cancel between the two still leaves it the kit's.
        """
        shipped = self._shipped_rules()
        record.rules_text = shipped
        if shipped is None:
            self.rules_file.unlink(missing_ok=True)
        else:
            self.make_folder(self.rules_file.parent, record)
            self.rules_file.write_bytes(shipped.encode())
        record.save()

    def _remove_codex_path(self, recorded_path: str) -> None:
        """The Codex skill links, and the AGENTS.md file the harness generated for this project."""
        path = self.project / recorded_path
        if path.is_symlink() or (recorded_path == CODEX_AGENTS_FILE and path.is_file()):
            path.unlink()

    def _hidden_paths(self, record: InstallRecord) -> list[str]:
        hidden = [f"{HARNESS_FOLDER}/", f"{CONTROL_FOLDER}/", f"{self.memory_dir}/", MISSING_HOOK_NOTES_PATH]
        if self._shipped_rules() is not None:
            hidden.append(RULES_FILE_PATH)
        if record.created_settings_file:
            hidden.append(self.settings_file)
        return [*hidden, *record.codex_paths]

    def _exclude_location(self) -> ExcludeLocation | None:
        top_level = git(self.runner, self.project, "rev-parse", "--show-toplevel")
        if not top_level.ok:
            return None
        host_root = Path(top_level.stdout.strip()).resolve()
        exclude_path = git(self.runner, host_root, "rev-parse", "--git-path", EXCLUDE_GIT_PATH).stdout.strip()
        own_git_folder = git(self.runner, host_root, "rev-parse", "--absolute-git-dir").stdout.strip()
        shared_git_folder = git(
            self.runner, host_root, "rev-parse", "--path-format=absolute", "--git-common-dir"
        ).stdout.strip()
        # Git names the project's place as it is spelled on disk, whatever letter case the path was typed in.
        place_in_host = git(self.runner, self.project, "rev-parse", "--show-prefix").stdout.rstrip("\n")
        return ExcludeLocation(
            exclude_file=(host_root / exclude_path).resolve(),
            project_prefix=REPO_ROOT_PREFIX + place_in_host,
            shared_by_worktrees=Path(own_git_folder).resolve() != Path(shared_git_folder).resolve(),
        )
