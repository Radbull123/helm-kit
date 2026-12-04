"""What one release tree asks a project to wire, and what it must carry for install to use it: the settings template,
the plugin manifest, its Python project with its own uv workspace, its lock and the file that answers the control plane.

A release carries its own `.claude-plugin/plugin.json`, so the harness folder a project checks out *is* the
plugin Claude Code loads. A release without it would install a project that silently has no skills and no agents,
which is why both install and upgrade read the manifest out of the tree before they write anything. `read_release` is
the one full reading of a release a project is moved to, from a tag's tree or from the folder that was checked out;
`read_wiring` is its first part, which is all that wiring a release back needs.
"""

from __future__ import annotations

import json
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from helm_kit.claude_settings import HOOKS_KEY, HookEntries
from helm_kit.node_range import FRONT_END_MANIFEST_PATH
from helm_kit.outcome import StepFailed
from helm_kit.plugin import MARKETPLACE_MANIFEST_PATH, PLUGIN_MANIFEST_PATH, PLUGIN_NAME
from helm_kit.project_tools import ENVIRONMENT_PROJECT_FILE, declared_groups

WIRING_TEMPLATE_PATH = "kit/wiring.template.json"
LOCK_FILE = "uv.lock"
# The file that answers `harness web check`; a release without it cannot be asked.
PANE_QUESTION_PATH = "control_plane/src/harness_control_plane/serve_check.py"
# What a release ships when the Control Plane runs in Docker; a release without it starts its front end on the host.
COMPOSE_FILE_PATH = "control_plane/compose.yaml"
WORKSPACE_TABLE_PATH = ("tool", "uv", "workspace")

NOT_JSON = "{origin}: {release_path} is not valid JSON ({error})"
WRONG_PLUGIN = "{origin}: {release_path} names the plugin {name!r}, not {plugin!r}"
NO_OWN_WORKSPACE = (
    "{path} declares no [tool.uv.workspace] table, so a uv workspace in a folder above a project could take "
    "harness/ as its member and install the harness into that workspace; the release must declare the table, even "
    "an empty one"
)
RELEASE_UV_SETTINGS_FILE = "uv.toml"
CARRIES_UV_SETTINGS_FILE = (
    "{origin} carries a uv.toml, which uv reads in place of [tool.uv] in pyproject.toml, so helm-kit cannot tell "
    "which uv versions and groups the release accepts; the release must keep its uv settings in pyproject.toml"
)
FRONT_END_MANIFEST_SHAPE = (
    '{origin}: {release_path} holds no text at "engines"."node", so helm-kit cannot tell which Node '
    "the release's front end needs; choose another release"
)
AUTO_COMPACT_KEY = "auto_compact"
TEMPLATE_SHAPE = (
    '{origin}: {release_path} must be one object with "{hooks_key}": event → list of objects, and optionally '
    '"{unit_key}": an object holding "{hooks_key}": event → list of objects'
)


class PluginManifest(BaseModel):
    """The one key of a release's plugin manifest the kit reads; every other key is Claude Code's and is ignored."""

    name: Literal[PLUGIN_NAME]


class AutoCompactWiring(BaseModel):
    """The release's auto-compact unit: the hook groups that gate an automatic compaction. The kit writes them only
    together with the two settings values that put the compaction point where the project file says, and only while
    the project's switch is on."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    hooks: HookEntries


class WiringTemplate(BaseModel):
    """Hook entries, and the optional auto-compact unit; the project file alone tells the harness where the memory is.

    A release cut before the unit has none, and wires no gate. The hooks are typed as the settings file holds them, so
    a group that is not an object is refused here, in the template-shape sentence, and not later as a pydantic error."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    hooks: HookEntries
    auto_compact: AutoCompactWiring | None = None


class NodeEngines(BaseModel):
    """The `engines` table of a front end's package.json, of which the kit reads the node range alone."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    node: str


class FrontEndManifest(BaseModel):
    """The one key of the front end's `package.json` the kit reads; every other key is npm's and is ignored."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    engines: NodeEngines


class ReleaseProject(BaseModel):
    """The release's Python project, which the kit asks uv about before writing and syncs after."""

    model_config = ConfigDict(frozen=True)

    origin: str
    text: str
    groups: tuple[str, ...]


class WiringTree(BaseModel):
    """What wiring a release into a project needs of it, and nothing of its Python project.

    It is all the undo of a move asks of the release it returns to: that release may predate what a move forward now
    requires (a workspace table, a lock, the pane question), and it still has to be wired back exactly as it was.
    """

    model_config = ConfigDict(frozen=True)

    wiring_template: WiringTemplate


class KitTree(WiringTree):
    """What one release asks a project to wire, the Python project it brings, the Node range of its front end (None for
    a release that has no front end) and whether it ships the compose file the Control Plane runs from."""

    release_project: ReleaseProject
    front_end_engines: str | None = None
    has_compose_file: bool = False


def json_document(text: str, origin: str, release_path: str) -> object:
    """Both release files are refused the same way when they are not JSON at all."""
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        raise StepFailed(NOT_JSON.format(origin=origin, release_path=release_path, error=error)) from error


def parse_wiring_template(template_text: str, origin: str) -> WiringTemplate:
    """A release's wiring template, refused in one sentence unless it is one object holding hook events, each a list
    of objects, and at most the auto-compact unit."""
    document = json_document(template_text, origin, WIRING_TEMPLATE_PATH)
    try:
        return WiringTemplate.model_validate(document)
    except ValidationError as error:
        raise StepFailed(
            TEMPLATE_SHAPE.format(
                origin=origin, release_path=WIRING_TEMPLATE_PATH, hooks_key=HOOKS_KEY, unit_key=AUTO_COMPACT_KEY
            )
        ) from error


def check_plugin_manifest(manifest_text: str, origin: str) -> None:
    """The manifest must name the plugin the settings file enables, or nothing a session sees comes from it."""
    document = json_document(manifest_text, origin, PLUGIN_MANIFEST_PATH)
    try:
        PluginManifest.model_validate(document)
    except ValidationError as error:
        name = document.get("name") if isinstance(document, dict) else None
        raise StepFailed(
            WRONG_PLUGIN.format(origin=origin, release_path=PLUGIN_MANIFEST_PATH, name=name, plugin=PLUGIN_NAME)
        ) from error


def front_end_engines(manifest_text: str, origin: str) -> str:
    """The Node range the release's front end states, refused in one sentence when it states none as text."""
    document = json_document(manifest_text, origin, FRONT_END_MANIFEST_PATH)
    try:
        return FrontEndManifest.model_validate(document).engines.node
    except ValidationError as error:
        raise StepFailed(
            FRONT_END_MANIFEST_SHAPE.format(origin=origin, release_path=FRONT_END_MANIFEST_PATH)
        ) from error


def require_own_workspace(project_text: str, path: str) -> None:
    """A release that is its own uv workspace root can never be taken as a member by a workspace above the project.

    The text has already parsed in `declared_groups`, so only the table is looked for here.
    """
    table = tomllib.loads(project_text)
    for key in WORKSPACE_TABLE_PATH:
        table = table.get(key) if isinstance(table, dict) else None
    if not isinstance(table, dict):
        raise StepFailed(NO_OWN_WORKSPACE.format(path=path))


def read_wiring(read_file: Callable[[str], str], require_file: Callable[[str], None], origin: str) -> WiringTree:
    """The plugin manifest, the marketplace manifest and the wiring template: what `reconcile` needs of a release.

    `read_file(path)` returns a release file's text, and `require_file(path)` returns when the file is there, without
    decoding it; either raises `StepFailed` naming the file when it is not a file of the release.
    """
    check_plugin_manifest(read_file(PLUGIN_MANIFEST_PATH), origin)
    require_file(MARKETPLACE_MANIFEST_PATH)
    return WiringTree(wiring_template=parse_wiring_template(read_file(WIRING_TEMPLATE_PATH), origin))


def read_release(
    read_file: Callable[[str], str],
    require_file: Callable[[str], None],
    has_file: Callable[[str], bool],
    origin: str,
) -> KitTree:
    """The one full reading of a release the kit is about to move a project to, so the tag's tree and the checked-out
    folder are refused for the same faults.

    After the wiring part it needs the release's Python project with its own uv workspace, its lock and the pane
    question: a release without them cannot be installed, whatever it wires. It must also carry no `uv.toml` at its
    root: uv reads that file in place of the `[tool.uv]` table, so the range and the groups the kit read from
    `pyproject.toml` would not be the ones uv uses, and the check before writing would disagree with the sync. A
    release with a front end must state its Node range as text, so a rollback to it can judge the node on PATH, and
    `has_compose_file` says whether it runs the Control Plane in Docker instead.

    `has_file(path)` says whether a file of that name is in the release, as `require_file` asks it without raising.
    """
    wiring = read_wiring(read_file, require_file, origin)
    project_text = read_file(ENVIRONMENT_PROJECT_FILE)
    project_path = f"{origin}: {ENVIRONMENT_PROJECT_FILE}"
    groups = declared_groups(project_text, project_path)
    require_own_workspace(project_text, project_path)
    require_file(LOCK_FILE)
    require_file(PANE_QUESTION_PATH)
    if has_file(RELEASE_UV_SETTINGS_FILE):
        raise StepFailed(CARRIES_UV_SETTINGS_FILE.format(origin=origin))
    engines = (
        front_end_engines(read_file(FRONT_END_MANIFEST_PATH), origin) if has_file(FRONT_END_MANIFEST_PATH) else None
    )
    return KitTree(
        wiring_template=wiring.wiring_template,
        release_project=ReleaseProject(origin=origin, text=project_text, groups=groups),
        front_end_engines=engines,
        has_compose_file=has_file(COMPOSE_FILE_PATH),
    )


def folder_readers(
    harness_dir: Path,
) -> tuple[Callable[[str], str], Callable[[str], None], Callable[[str], bool]]:
    """The three doors onto a release as it is on disk in a project's harness folder."""

    def has_file(path: str) -> bool:
        return (harness_dir / path).is_file()

    def require_file(path: str) -> None:
        if not has_file(path):
            raise StepFailed(f"{harness_dir}: this release has no {path}")

    def read_file(path: str) -> str:
        require_file(path)
        return (harness_dir / path).read_text()

    return read_file, require_file, has_file


def checked_out_tree(harness_dir: Path) -> KitTree:
    """The full reading of the release a move has just checked out."""
    return read_release(*folder_readers(harness_dir), str(harness_dir))


def checked_out_wiring(harness_dir: Path) -> WiringTree:
    """The wiring part alone of the release the project stands on, for an undo that returns to it."""
    read_file, require_file, _ = folder_readers(harness_dir)
    return read_wiring(read_file, require_file, str(harness_dir))
