"""The kit's own record of what it wrote into a project: .harness/install.json, outside the memory.

Uninstall and upgrade remove only what this file lists, so anything a command writes and does not record here
stays behind for ever. That now covers three kinds of thing: paths inside the project, entries inside the
project's Claude settings file, and the marketplace entry install writes into each Claude profile.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable
from pathlib import Path, PurePosixPath
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from helm_kit.claude_settings import (
    HOOKS_KEY,
    KIT_VALUE_KEYS,
    HookEntries,
    JsonObject,
    KitHooks,
    KitPlugins,
    KitRules,
    KitValues,
    RuleList,
)
from helm_kit.plugin import ENABLED_PLUGINS_KEY, KNOWN_MARKETPLACES_KEY
from helm_kit.project_layout import INSTALL_RECORD_PATH, LOCAL_SETTINGS_PATH, SETTINGS_PATH_BY_SCOPE
from helm_kit.validation_reasons import KitRule, reasons_from

RECORD_SCHEMA_VERSION = 1
RECORD_INDENT = 2
PARENT_SEGMENT = ".."
# Recorded lists of paths the kit later removes; each one must stay inside the project.
REMOVABLE_PATH_LISTS = ("codex_paths", "created_folders")
SETTINGS_FILE_FIELD = "settings_file"

NOT_JSON = "{record_file} is not valid JSON ({error})"
NOT_THIS_KIT = (
    "{record_file} was not written by this helm-kit (it reads schema_version {schema_version}); "
    "use the helm-kit that wrote it"
)
OUTSIDE_THE_PROJECT = (
    "{record_file} lists {recorded_path!r} under {list_name}, which is not a path inside the project; the kit "
    "removes nothing through this record until that entry is corrected"
)
NOT_A_SETTINGS_FILE = (
    "{record_file} names {settings_file!r} as its settings file, which is not one the kit writes ({known}); the kit "
    "removes nothing through this record until that entry is corrected"
)
NOT_A_KIT_VALUE = (
    "{record_file} lists {key!r} under settings_values, which is not a settings key the kit writes ({known}); the kit "
    "removes nothing through this record until that entry is corrected"
)
LEADS_OUT = (
    "{record_file} lists {recorded_path!r} under {list_name}, whose folder resolves through a link to {folder}, "
    "outside the project; the kit removes nothing through this record until that entry or that link is corrected"
)


class InstallRecordError(Exception):
    """The record on disk is not one this version of the kit wrote, or it points out of the project."""


def empty_settings_entries() -> dict[str, HookEntries]:
    return {HOOKS_KEY: {}}


def empty_plugin_entries() -> dict[str, JsonObject]:
    return {KNOWN_MARKETPLACES_KEY: {}, ENABLED_PLUGINS_KEY: {}}


class InstallRecord(BaseModel):
    """Strict, so a value of the wrong type is refused on load rather than acted on by uninstall; mutable, because
    the installer fills it in step by step and saves it after each write."""

    model_config = ConfigDict(extra="forbid", strict=True)

    project: Path = Field(exclude=True)
    installed_commit: str = ""
    installed_tag: str = ""
    previous_commit: str = ""
    previous_tag: str = ""
    # Which of the two settings files this project is wired in; wiring sets it.
    settings_file: str = LOCAL_SETTINGS_PATH
    settings_entries: dict[str, HookEntries] = Field(default_factory=empty_settings_entries)
    plugin_entries: dict[str, JsonObject] = Field(default_factory=empty_plugin_entries)
    # The top-level settings keys the kit wrote, each with its value: the auto-compact window and the precompute switch.
    settings_values: JsonObject = Field(default_factory=dict)
    # The permission rules the kit added to `permissions.ask` and `.deny`; one the owner already had is not among them.
    ask_rules: list[str] = Field(default_factory=list)
    deny_rules: list[str] = Field(default_factory=list)
    # What the kit wrote into RULES_FILE_PATH; None while the installed release ships no such file.
    rules_text: str | None = None
    created_settings_keys: list[str] = Field(default_factory=list)
    created_plugin_keys: list[str] = Field(default_factory=list)
    # The Claude profile folders whose marketplace cache install wrote, so the first session after it loads Helm.
    profile_folders: list[str] = Field(default_factory=list)
    exclude_lines: list[str] = Field(default_factory=list)
    created_folders: list[str] = Field(default_factory=list)
    created_settings_file: bool = False
    codex_paths: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def recorded_paths_stay_inside(cls, data: Any) -> Any:
        """Refuses a settings file the kit never writes, then any recorded path whose text leaves the project or whose
        folder, with every link resolved, lies outside it. Before the types are checked, so such a path is named even
        beside a value of the wrong type; it walks whatever a list holds, as the kit always has: a list's items, a
        string's letters, an object's keys."""
        project = Path(data["project"])
        record_file = project / INSTALL_RECORD_PATH
        settings_file = data.get(SETTINGS_FILE_FIELD)
        # Not text, the type check refuses it as a record this kit did not write; load always gives one, so only a
        # fresh record lacks it.
        settings_file_is_text = isinstance(settings_file, str)
        if settings_file_is_text and settings_file not in SETTINGS_PATH_BY_SCOPE.values():
            known = ", ".join(SETTINGS_PATH_BY_SCOPE.values())
            raise KitRule(NOT_A_SETTINGS_FILE.format(record_file=record_file, settings_file=settings_file, known=known))
        recorded_lists = {name: data.get(name, []) for name in REMOVABLE_PATH_LISTS}
        recorded_lists[SETTINGS_FILE_FIELD] = [settings_file] if settings_file_is_text else []
        for list_name, recorded_paths in recorded_lists.items():
            if not isinstance(recorded_paths, Iterable):
                continue
            for recorded_path in recorded_paths:
                facts = {"record_file": record_file, "recorded_path": recorded_path, "list_name": list_name}
                if leaves_the_project(recorded_path):
                    raise KitRule(OUTSIDE_THE_PROJECT.format(**facts))
                folder = folder_outside(project, recorded_path)
                if folder is not None:
                    raise KitRule(LEADS_OUT.format(**facts, folder=folder))
        return data

    @model_validator(mode="before")
    @classmethod
    def settings_values_are_the_kits(cls, data: Any) -> Any:
        """Uninstall deletes every key listed here from the settings file, so only the two the kit writes may be."""
        recorded = data.get("settings_values")
        if isinstance(recorded, dict):
            for key in recorded:
                if key not in KIT_VALUE_KEYS:
                    record_file = Path(data["project"]) / INSTALL_RECORD_PATH
                    raise KitRule(NOT_A_KIT_VALUE.format(record_file=record_file, key=key, known=", ".join(KIT_VALUE_KEYS)))
        return data

    @property
    def path(self) -> Path:
        return self.project / INSTALL_RECORD_PATH

    @property
    def kit_hooks(self) -> KitHooks:
        return KitHooks(entries=self.settings_entries.get(HOOKS_KEY, {}), created_keys=self.created_settings_keys)

    @property
    def kit_plugins(self) -> KitPlugins:
        return KitPlugins(
            marketplaces=self.plugin_entries.get(KNOWN_MARKETPLACES_KEY, {}),
            plugins=self.plugin_entries.get(ENABLED_PLUGINS_KEY, {}),
            created_keys=self.created_plugin_keys,
        )

    @property
    def kit_values(self) -> KitValues:
        return KitValues(values=self.settings_values)

    @property
    def kit_permission_rules(self) -> dict[RuleList, KitRules]:
        recorded = {RuleList.ASK: self.ask_rules, RuleList.DENY: self.deny_rules}
        return {
            rule_list: KitRules(rules=rules, created_keys=self.created_settings_keys)
            for rule_list, rules in recorded.items()
        }

    def keep_kit_entries(
        self,
        settings_hooks: KitHooks | None,
        settings_plugins: KitPlugins | None,
        settings_values: KitValues | None,
        settings_rules: dict[RuleList, KitRules] | None,
    ) -> None:
        """What the kit now holds in the settings file; None for any kind means it holds none of that kind."""
        hooks = settings_hooks if settings_hooks is not None else KitHooks()
        plugins = settings_plugins if settings_plugins is not None else KitPlugins()
        values = settings_values if settings_values is not None else KitValues()
        rules = settings_rules or {}
        self.settings_values = values.values
        self.ask_rules = rules.get(RuleList.ASK, KitRules()).rules
        self.deny_rules = rules.get(RuleList.DENY, KitRules()).rules
        self.settings_entries = {HOOKS_KEY: hooks.entries}
        rule_keys = [key for kit_rules in rules.values() for key in kit_rules.created_keys]
        self.created_settings_keys = [*hooks.created_keys, *rule_keys]
        self.plugin_entries = {
            KNOWN_MARKETPLACES_KEY: plugins.marketplaces,
            ENABLED_PLUGINS_KEY: plugins.plugins,
        }
        self.created_plugin_keys = plugins.created_keys

    @classmethod
    def load(cls, project: Path) -> InstallRecord | None:
        """The project's record, or None when the kit never installed into this folder."""
        record_file = project / INSTALL_RECORD_PATH
        if not record_file.is_file():
            return None
        try:
            document = json.loads(record_file.read_text())
        except json.JSONDecodeError as error:
            raise InstallRecordError(NOT_JSON.format(record_file=record_file, error=error)) from error
        not_this_kit = NOT_THIS_KIT.format(record_file=record_file, schema_version=RECORD_SCHEMA_VERSION)
        is_this_version = isinstance(document, dict) and document.pop("schema_version", None) == RECORD_SCHEMA_VERSION
        if not is_this_version or set(document) - RECORDED_FIELDS:
            raise InstallRecordError(not_this_kit)
        try:
            # A record without the key is unwired through the default, so the default is checked like a stated one.
            return cls.model_validate({SETTINGS_FILE_FIELD: LOCAL_SETTINGS_PATH, **document, "project": project})
        except ValidationError as error:
            raise InstallRecordError(reasons_from(error, when_malformed=not_this_kit)[0]) from error

    def save(self) -> None:
        document = {"schema_version": RECORD_SCHEMA_VERSION, **self.model_dump(mode="json")}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(document, indent=RECORD_INDENT) + "\n")


# What the file may hold besides its schema version; `project` is where it lives, never what it says.
RECORDED_FIELDS = frozenset(InstallRecord.model_fields) - {"project"}


def leaves_the_project(recorded_path: object) -> bool:
    if not isinstance(recorded_path, str) or not recorded_path:
        return True
    path = PurePosixPath(recorded_path)
    return path.is_absolute() or PARENT_SEGMENT in path.parts


def folder_outside(project: Path, recorded_path: str) -> Path | None:
    """The folder and not the entry: removal follows every folder but unlinks a link entry without following it,
    so a skill link left dangling by a moved project still loads; the text's own parent, so "." is the project.
    os.path.realpath rather than Path.resolve, which raises on a loop of links on Python 3.12 only."""
    folder = Path(os.path.realpath(project / PurePosixPath(recorded_path).parent))
    return None if folder.is_relative_to(os.path.realpath(project)) else folder
