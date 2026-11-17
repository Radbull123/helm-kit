"""The one plugin a project loads, and the two places its name has to be written.

Claude Code loads skills and agents from a settings file: `extraKnownMarketplaces` says where the marketplace is,
`enabledPlugins` says which of its plugins is on. Everything the harness ships then reaches a session under the
plugin's name, `helm:team-start`, and no link under `.claude/` is needed.

A marketplace the Claude profile has never seen is only registered *during* a session and takes effect in the one
after it, so an install that wrote the settings file alone would leave the first session with no Helm and no error.
Install therefore also writes the profile's own `plugins/known_marketplaces.json`, which is a cache Claude Code
rewrites from the settings file on every session.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from helm_kit.project_layout import HARNESS_FOLDER

MARKETPLACE_NAME = "helm"
PLUGIN_NAME = "helm"
PLUGIN_ID = f"{PLUGIN_NAME}@{MARKETPLACE_NAME}"
# Three shipped agents ask for skills of the superpowers plugin, so the project enables it in the same file. It
# comes from the plugin directory, which is a source Claude Code fetches, and a settings entry never fetches: the
# owner installs it once per project. SUPERPOWERS_INSTALL names that step in the install result.
SUPERPOWERS_ID = "superpowers@anthropic-plugin-directory"
PLUGIN_IDS = (PLUGIN_ID, SUPERPOWERS_ID)
KNOWN_MARKETPLACES_KEY = "extraKnownMarketplaces"
ENABLED_PLUGINS_KEY = "enabledPlugins"
PLUGIN_MANIFEST_PATH = ".claude-plugin/plugin.json"
MARKETPLACE_MANIFEST_PATH = ".claude-plugin/marketplace.json"
# Claude Code resolves a relative marketplace path against the project folder, so a project that moves still
# loads; `${CLAUDE_PROJECT_DIR}` is not expanded here and registers nothing.
MARKETPLACE_PATH = HARNESS_FOLDER
PROFILE_MARKETPLACES_PATH = "plugins/known_marketplaces.json"
PROFILE_INDENT = 2
DIRECTORY_SOURCE = "directory"


def marketplace_entry() -> dict[str, object]:
    """What the settings file says about where this project's marketplace is."""
    return {"source": {"source": DIRECTORY_SOURCE, "path": MARKETPLACE_PATH}}


def superpowers_install_line(settings_path: str, scope: str) -> str:
    return (
        f"{SUPERPOWERS_ID} is enabled in {settings_path}, but a settings entry never fetches a plugin; run it once "
        f"in the project: claude plugin install {SUPERPOWERS_ID} --scope {scope}"
    )


class ProfileMarketplaces:
    """The Claude profiles this project starts under, and the marketplace entry the kit writes into each."""

    def __init__(self, project: Path, profile_folders: tuple[Path, ...]) -> None:
        self.harness = project / HARNESS_FOLDER
        self.profile_folders = profile_folders

    def register(self) -> list[str]:
        """Writes this project's marketplace into every profile and returns the folders that now hold it."""
        written = []
        for profile_folder in self.profile_folders:
            document = _read_marketplaces(profile_folder)
            document[MARKETPLACE_NAME] = {
                "source": {"source": DIRECTORY_SOURCE, "path": str(self.harness)},
                "installLocation": str(self.harness),
                "lastUpdated": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            }
            _write_marketplaces(profile_folder, document)
            written.append(str(profile_folder))
        return written

    def forget(self, recorded_folders: list[str]) -> None:
        """Takes the entry out of every recorded profile, but only while it still points at this project."""
        for recorded_folder in recorded_folders:
            profile_folder = Path(recorded_folder)
            document = _read_marketplaces(profile_folder)
            entry = document.get(MARKETPLACE_NAME)
            points_here = isinstance(entry, dict) and entry.get("installLocation") == str(self.harness)
            if points_here:
                del document[MARKETPLACE_NAME]
                _write_marketplaces(profile_folder, document)


def _read_marketplaces(profile_folder: Path) -> dict[str, object]:
    """The profile's marketplace cache; anything that is not a readable object is treated as empty, as it is a cache."""
    cache_file = profile_folder / PROFILE_MARKETPLACES_PATH
    if not cache_file.is_file():
        return {}
    try:
        document = json.loads(cache_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return document if isinstance(document, dict) else {}


def _write_marketplaces(profile_folder: Path, document: dict[str, object]) -> None:
    cache_file = profile_folder / PROFILE_MARKETPLACES_PATH
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(document, indent=PROFILE_INDENT) + "\n", encoding="utf-8")
