"""The project's Claude settings file: add and remove the kit's entries, leave every other entry alone.

Two files can hold them — `.claude/settings.local.json`, which git does not track, and `.claude/settings.json`,
which the project commits — and the owner chooses between them at install. Both also hold the user's own
permissions, hooks and plugins, so neither is ever rewritten from a template: the kit adds what it needs, records
exactly that, and takes exactly that out again.
"""

from __future__ import annotations

import copy
import json
import os
import re
import shutil
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from helm_kit.plugin import ENABLED_PLUGINS_KEY, KNOWN_MARKETPLACES_KEY

JsonObject = dict[str, object]
# Hook event name → the matcher groups listed for it, in the shape of the settings file's "hooks" object.
HookEntries = dict[str, list[JsonObject]]

DEFAULT_INDENT = "  "
FIRST_INDENTED_LINE = re.compile(r"^([ \t]+)\S", re.MULTILINE)
HOOKS_KEY = "hooks"
# The two settings keys of the auto-compact unit: where Claude Code compacts, and the switch that keeps a precomputed
# summary from carrying a compaction past the gate. Besides the hooks, the plugin entries and the permission rules,
# these are the only keys the kit writes, so they are the only ones a record's `settings_values` may ask it to remove.
WINDOW_KEY = "autoCompactWindow"
PRECOMPUTE_KEY = "precomputeCompactionEnabled"
KIT_VALUE_KEYS = (WINDOW_KEY, PRECOMPUTE_KEY)
# Where Claude Code reads its permission rules.
PERMISSIONS_KEY = "permissions"
TEMPORARY_SUFFIX = ".helm-kit-new"


class SettingsFileError(Exception):
    """The file is not the JSON object the kit can merge into."""


def created_event_key(event: str) -> str:
    return f"{HOOKS_KEY}/{event}"


class RuleList(StrEnum):
    """The lists of `permissions` the kit adds rules to: a command waits for the user, or is refused."""

    ASK = "ask"
    DENY = "deny"


def created_list_key(rule_list: RuleList) -> str:
    return f"{PERMISSIONS_KEY}/{rule_list}"


class KitHooks(BaseModel):
    """What the kit put into the file: its hook entries, and the keys that were not there before it came."""

    model_config = ConfigDict(frozen=True)

    entries: HookEntries = Field(default_factory=dict)
    created_keys: list[str] = Field(default_factory=list)


class KitPlugins(BaseModel):
    """What the kit put into the file to make the plugin load: the marketplaces, the plugin ids, the new keys."""

    model_config = ConfigDict(frozen=True)

    marketplaces: JsonObject = Field(default_factory=dict)
    plugins: JsonObject = Field(default_factory=dict)
    created_keys: list[str] = Field(default_factory=list)


class KitValues(BaseModel):
    """The top-level settings keys the kit put into the file, each with the value it wrote."""

    model_config = ConfigDict(frozen=True)

    values: JsonObject = Field(default_factory=dict)


class KitRules(BaseModel):
    """What the kit put into one list of `permissions`, and the keys that were not there before it came."""

    model_config = ConfigDict(frozen=True)

    rules: list[str] = Field(default_factory=list)
    created_keys: list[str] = Field(default_factory=list)


class ClaudeSettings(BaseModel):
    """The file as loaded: mutable, because the kit adds and removes its entries in place and then saves."""

    path: Path
    document: JsonObject
    indent: str
    existed: bool

    @classmethod
    def load(cls, path: Path) -> ClaudeSettings:
        if not path.exists():
            return cls(path=path, document={}, indent=DEFAULT_INDENT, existed=False)
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError as error:
            raise SettingsFileError(f"{path} is not UTF-8 text ({error.reason} at byte {error.start})") from error
        try:
            document = json.loads(text)
        except json.JSONDecodeError as error:
            raise SettingsFileError(f"{path} is not valid JSON ({error})") from error
        if not isinstance(document, dict):
            raise SettingsFileError(f"{path} must hold one JSON object")
        hooks = document.get(HOOKS_KEY, {})
        if not isinstance(hooks, dict) or not all(isinstance(groups, list) for groups in hooks.values()):
            raise SettingsFileError(f"{path}: {HOOKS_KEY} must be an object of lists")
        for plugin_key in (KNOWN_MARKETPLACES_KEY, ENABLED_PLUGINS_KEY):
            if not isinstance(document.get(plugin_key, {}), dict):
                raise SettingsFileError(f"{path}: {plugin_key} must be an object")
        permissions = document.get(PERMISSIONS_KEY, {})
        for rule_list in RuleList:
            if not isinstance(permissions, dict) or not isinstance(permissions.get(rule_list, []), list):
                raise SettingsFileError(f"{path}: {PERMISSIONS_KEY} must be an object, and its {rule_list} a list")
        indented_line = FIRST_INDENTED_LINE.search(text)
        indent = indented_line.group(1) if indented_line else DEFAULT_INDENT
        return cls(path=path, document=document, indent=indent, existed=True)

    def entry_of(self, key: str, name: str) -> object | None:
        """What the file already says under one of the plugin keys, or None when it says nothing."""
        section = self.document.get(key)
        return section.get(name) if isinstance(section, dict) else None

    def add_hooks(self, entries: HookEntries) -> KitHooks:
        """Appends the kit's groups after the user's own and returns what the install record must keep."""
        created_keys = []
        if HOOKS_KEY not in self.document:
            self.document[HOOKS_KEY] = {}
            created_keys.append(HOOKS_KEY)
        current_hooks = self.document[HOOKS_KEY]
        added: HookEntries = {}
        for event, groups in entries.items():
            if not groups:
                continue
            if event not in current_hooks:
                current_hooks[event] = []
                created_keys.append(created_event_key(event))
            current_hooks[event].extend(copy.deepcopy(groups))
            added[event] = copy.deepcopy(groups)
        return KitHooks(entries=added, created_keys=created_keys)

    def remove_hooks(self, kit_hooks: KitHooks) -> None:
        """Removes one copy of each recorded group; a key goes only when the kit created it and it is empty again."""
        current_hooks = self.document.get(HOOKS_KEY, {})
        for event, groups in kit_hooks.entries.items():
            current_groups = current_hooks.get(event, [])
            for group in groups:
                if group in current_groups:
                    current_groups.remove(group)
            if created_event_key(event) in kit_hooks.created_keys and current_hooks.get(event) == []:
                del current_hooks[event]
        if HOOKS_KEY in kit_hooks.created_keys and self.document.get(HOOKS_KEY) == {}:
            del self.document[HOOKS_KEY]

    def add_plugins(self, marketplaces: JsonObject, plugins: JsonObject) -> KitPlugins:
        """Writes only the names the file does not already carry; an entry of the owner's is theirs and stays."""
        created_keys = []
        added_marketplaces: JsonObject = {}
        added_plugins: JsonObject = {}
        for key, wanted, added in (
            (KNOWN_MARKETPLACES_KEY, marketplaces, added_marketplaces),
            (ENABLED_PLUGINS_KEY, plugins, added_plugins),
        ):
            if key not in self.document:
                self.document[key] = {}
                created_keys.append(key)
            section = self.document[key]
            for name, value in wanted.items():
                if name not in section:
                    section[name] = copy.deepcopy(value)
                    added[name] = copy.deepcopy(value)
        return KitPlugins(marketplaces=added_marketplaces, plugins=added_plugins, created_keys=created_keys)

    def remove_plugins(self, kit_plugins: KitPlugins) -> None:
        """Removes a recorded entry only while it still holds what the kit wrote; an edited one is the owner's."""
        for key, recorded in (
            (KNOWN_MARKETPLACES_KEY, kit_plugins.marketplaces),
            (ENABLED_PLUGINS_KEY, kit_plugins.plugins),
        ):
            section = self.document.get(key)
            if not isinstance(section, dict):
                continue
            for name, value in recorded.items():
                if section.get(name) == value:
                    del section[name]
            if key in kit_plugins.created_keys and section == {}:
                del self.document[key]

    def add_values(self, values: JsonObject) -> KitValues:
        """Writes only the keys the file does not already carry; a key of the owner's is theirs and stays."""
        added = {key: copy.deepcopy(value) for key, value in values.items() if key not in self.document}
        self.document.update(copy.deepcopy(added))
        return KitValues(values=added)

    def remove_values(self, kit_values: KitValues) -> None:
        """Removes a recorded key only while it still holds what the kit wrote; an edited one is the owner's."""
        for key, value in kit_values.values.items():
            if key in self.document and self.document[key] == value:
                del self.document[key]

    def add_rules(self, rule_list: RuleList, rules: list[str]) -> KitRules:
        """Appends the rules the list does not hold yet; one the owner wrote stays theirs and is not recorded."""
        if not rules:
            return KitRules()
        created_keys = []
        if PERMISSIONS_KEY not in self.document:
            self.document[PERMISSIONS_KEY] = {}
            created_keys.append(PERMISSIONS_KEY)
        permissions = self.document[PERMISSIONS_KEY]
        if rule_list not in permissions:
            permissions[rule_list] = []
            created_keys.append(created_list_key(rule_list))
        added = [rule for rule in rules if rule not in permissions[rule_list]]
        permissions[rule_list].extend(added)
        return KitRules(rules=added, created_keys=created_keys)

    def remove_rules(self, rule_list: RuleList, kit_rules: KitRules) -> None:
        """Removes one copy of each recorded rule; a key goes only when the kit created it and it is empty again."""
        permissions = self.document.get(PERMISSIONS_KEY, {})
        standing_rules = permissions.get(rule_list, [])
        for rule in kit_rules.rules:
            if rule in standing_rules:
                standing_rules.remove(rule)
        if created_list_key(rule_list) in kit_rules.created_keys and permissions.get(rule_list) == []:
            del permissions[rule_list]
        if PERMISSIONS_KEY in kit_rules.created_keys and self.document.get(PERMISSIONS_KEY) == {}:
            del self.document[PERMISSIONS_KEY]

    def save(self) -> None:
        """Replaces the file in one step and keeps its mode, because it can hold the user's tokens."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary_file = self.path.with_name(self.path.name + TEMPORARY_SUFFIX)
        text = json.dumps(self.document, indent=self.indent, ensure_ascii=False) + "\n"
        # A link at that name, which a repository can commit, is removed and never written through: "x" creates the file
        # and fails on anything that stands there again.
        temporary_file.unlink(missing_ok=True)
        with temporary_file.open("x", encoding="utf-8") as written:
            written.write(text)
        if self.path.exists():
            shutil.copymode(self.path, temporary_file)
        os.replace(temporary_file, self.path)
