"""Orders the steps of install, upgrade, rollback, uninstall and status, and undoes a command that fails."""

from __future__ import annotations

import functools
import shlex
import shutil
import signal
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from helm_kit.commands import InstallCommand, UpgradeCommand
from helm_kit.commit_scan import CommitScan
from helm_kit.harness_clone import HarnessClone, LocalChanges
from helm_kit.install_record import InstallRecord, InstallRecordError
from helm_kit.kit_repo import KitRepo, Tag
from helm_kit.kit_tree import KitTree, WiringTree, checked_out_tree, checked_out_wiring
from helm_kit.claude_settings import WINDOW_KEY, SettingsFileError
from helm_kit.memory_seed import SEED_FOLDER, MemorySeed
from helm_kit.module_skeleton import ModuleSeed, parse_module_option
from helm_kit.outcome import (
    Refusal,
    Refused,
    Result,
    StepFailed,
    completed,
    failed,
    refuse_if_any,
    refused,
    refused_because,
    refusing,
)
from helm_kit.plugin import ProfileMarketplaces, superpowers_install_line
from helm_kit.preflight import NODE_TOOLS, READ_ONLY_TOOLS, SECRET_SCAN_TOOL, TOOL_FIXES, Preflight
from helm_kit.project_layout import (
    CODEX_SKILLS_FOLDER,
    CONTROL_FOLDER,
    HARNESS_FOLDER,
    INSTALL_RECORD_PATH,
    PROJECT_FILE_PATH,
)
from helm_kit.node_range import NPM_CI_COMMAND
from helm_kit.project_settings_file import (
    ProjectFileError,
    ProjectSettingsFile,
    profile_folder,
    stored_profile,
)
from helm_kit.project_tools import (
    FRONT_END_FOLDER,
    UV_SYNC_COMMAND,
    FrontEndPackages,
    HarnessCli,
    HarnessEnvironment,
    failure_on_one_line,
)
from helm_kit.report import UNDO_LABEL, Caution, Report
from helm_kit.runner import NotOwnRepository, Runner
from helm_kit.wiring import OFF_SWITCH, ProjectWiring

ALL_TOOLS = tuple(TOOL_FIXES)
# node and npm are asked for only by a release with a front end, which `node_refusals` judges from the release itself.
TOOLS_ANY_RELEASE_NEEDS = tuple(tool for tool in ALL_TOOLS if tool not in NODE_TOOLS)
NOTHING_LISTED = "none"
UPGRADE_VERB = "upgrade"
STEP_CANCELLED = "cancelled"
TOOLS_LABEL = "tools"
RELEASE_LABEL = "release"
PROJECT_FILE_LABEL = "project file"
MEMORY_LABEL = "memory"
HOOKS_LABEL = "hooks"
SKILLS_LABEL = "skills"
PACKAGES_LABEL = "packages"
FRONT_END_LABEL = "front end"
CODEX_LABEL = "codex"
PANE_LABEL = "control plane"
DOCTOR_LABEL = "doctor"
RECORD_LABEL = "record"
# The undo's two memory steps are told apart in a note, which says which part could not be put back.
UNDO_STANDARD_LABEL = "memory STANDARD files"
UNDO_SCAN_LABEL = "memory secret scan"
# Each is filled from what its step did, never from a constant: a line that could not be false says nothing.
RELEASE_CLONED = "{tag} cloned into harness/"
RELEASE_CHECKED_OUT = "{tag} checked out in harness/"
PROJECT_FILE_WRITTEN = "{path}: owner {owner}, profile {profiles}"
MEMORY_CREATED = "{folder}/ created"
MEMORY_CREATED_WITH_MODULES = "{folder}/ created with modules {names}"
MEMORY_KEPT = "{folder}/ kept as it was"
STANDARD_AS_RELEASE = "STANDARD files as in {tag}"
HOOKS_WRITTEN = "{groups} hook group(s) and the Helm plugin in {settings}"
AUTO_COMPACT_ON = (
    "; auto-compact is on: a session compacts itself at {point:,} tokens (window {window:,}) once its handoff exists, "
    "and at {ceiling:,} without one; precomputed summaries are off; to turn it off {off_switch} and run helm-kit upgrade"
)
AUTO_COMPACT_OFF = "; auto-compact is off"
ALREADY_AT = "{root} is already at {tag} ({commit})"
CLOSING_FACT_JOINER = "; "
PROJECT_FILE_APPLIED = ".harness/project.json applied: auto-compact {state}"
FRONT_END_REPAIRED = "{folder} was missing and is now installed"
ENVIRONMENT_REBUILT = "harness/.venv was unusable and is rebuilt"
ENVIRONMENT_NOT_REBUILT = (
    "harness/.venv is still unusable; the install record, the settings file and the release are as they were"
)
ENVIRONMENT_REBUILT_ONLY = "harness/.venv was rebuilt at the installed release; nothing else was written"
APPLY_UNDONE = "the settings file and the install record are as they were"
FRONT_END_ABSENT_AGAIN = "{folder} is absent again, as before the upgrade"
FRONT_END_NOT_REMOVED = (
    "{folder} could not be removed after the failed install: {error}; remove it with: rm -rf {folder_in_command}"
)
# `remove` already says everything in its StepFailed, so the note passes it on as it is.
UNDO_NOTE_AS_RAISED = "{error}"
SETTINGS_NOT_PUT_BACK = "could not put the settings file back: {error}"
RECORD_NOT_PUT_BACK = "could not put the install record back: {error}"
SKILLS_REGISTERED = "use them as helm:<name>; registered in {profiles}"
CODEX_WRITTEN = "AGENTS.md and {links} skill link(s)"
PANE_READY = "ready; start it in the project with: harness web"
PANE_STILL_DOWN = "cannot serve, as before the {verb}: {reason}"
DOCTOR_COUNT = "{count} problem(s)"
DOCTOR_COUNT_AFTER_MOVE = "{after} problem(s), {before} before"
RECORD_WRITTEN = "{path} records {tag}"
INSTALL_UNDONE = "everything install wrote is removed"
MOVE_UNDONE = "harness/ is back at {tag}"
UNDO_NOTES = "{count} part(s) could not be put back; they are listed below"
UNDO_FELL_SHORT = "the undo could not put everything back:"
WIRING_NOT_REMOVED = "could not remove the wiring: {error}"
MARKETPLACE_NOT_FORGOTTEN = "could not take the marketplace entry out of the profiles: {error}"
CLONE_IT_BACK = (
    "{problem}; move what is left of it out of the project, then put the installed release back with: "
    "git clone --branch {tag} {kit} {harness}"
)
PANE_CANNOT_SERVE = "the control plane cannot serve this project: {reason}"
PANE_STOPPED = "the control plane served before the {verb} and cannot serve now: {reason}"
UNDO_SYNC_FAILED = (
    "uv could not rebuild the Python environment of {harness} for {tag} while undoing ({failure}); the harness "
    "command, the hooks, the control plane and intake all run on that environment, which still holds what it held "
    "before the undo; rebuild it once the cause above is fixed: "
    f"cd {{harness_in_command}} && {shlex.join(UV_SYNC_COMMAND)}"
)
UNDO_FRONT_END_FAILED = (
    "npm could not reinstall the Control Plane's front end of {harness} for {tag} while undoing ({failure}); the "
    "harness command, the hooks and intake do not use it; rebuild it once the cause is fixed: "
    f"cd {{front_end_in_command}} && {shlex.join(NPM_CI_COMMAND)}"
)


class Step(BaseModel):
    """One line of the report: its short label, and an action that returns the fact it established as text."""

    model_config = ConfigDict(frozen=True)

    label: str
    action: Callable[[], object]

    def __init__(self, label: str, action: Callable[[], object]) -> None:
        super().__init__(label=label, action=action)


class ProjectParts(BaseModel):
    """One project and the objects that act on it."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    root: Path
    kit: KitRepo
    settings: ProjectSettingsFile
    record: InstallRecord
    clone: HarnessClone
    wiring: ProjectWiring
    memory: MemorySeed
    commit_scan: CommitScan
    environment: HarnessEnvironment
    front_end: FrontEndPackages
    harness_cli: HarnessCli
    profile_marketplaces: ProfileMarketplaces

    @property
    def memory_root(self) -> Path:
        return self.root / self.settings.memory_dir


class InstallPlan(BaseModel):
    """An install that passed every check: the release to clone and the project to put it in."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    target: Tag
    project: ProjectParts


class UndoneRun(BaseModel):
    """A command that failed and was undone: what went wrong, and what the undo could not put back."""

    model_config = ConfigDict(frozen=True)

    failure: str
    undo_notes: list[str]

    def closing(self, restored: str) -> list[str]:
        """`restored` says all is back, so it is said only when the undo left no note; the notes say what is not."""
        return [UNDO_FELL_SHORT, *self.undo_notes] if self.undo_notes else [restored]


def undo_each_part(undo_parts: Iterable[tuple[Callable[[], object], str]]) -> list[str]:
    """Runs every part of an undo, whatever failed before it; each failure becomes its note, filled with the error."""
    undo_notes = []
    for undo_part, note in undo_parts:
        try:
            undo_part()
        except Exception as error:  # noqa: BLE001 - each part, and what follows, is undone whatever failed
            undo_notes.append(note.format(error=error))
    return undo_notes


class Cancelled(KeyboardInterrupt):
    """A command was cancelled and undone; `undo_notes` is what the undo could not put back, for `main` to print."""

    def __init__(self, undo_notes: list[str]) -> None:
        super().__init__()
        self.undo_notes = undo_notes


def refusal_is_the_result(command: Callable[..., Result]) -> Callable[..., Result]:
    """A check that refuses before the first write ends the command with the refusals as its result."""

    @functools.wraps(command)
    def run_command(*arguments: object, **options: object) -> Result:
        try:
            return command(*arguments, **options)
        except Refused as stop:
            return refused(stop.refusals)

    return run_command


class Installer:
    def __init__(
        self,
        kit: KitRepo,
        runner: Runner,
        environ: Mapping[str, str],
        today: Callable[[], date] = date.today,
        report: Report | None = None,
    ) -> None:
        self.kit = kit
        self.runner = runner
        self.today = today
        self.report = report if report is not None else Report()
        self.environ = environ
        self.home = Path(environ["HOME"]) if environ.get("HOME") else Path.home()
        self.preflight = Preflight(runner, self.home, kit.root)

    @refusal_is_the_result
    def install(self, command: InstallCommand) -> Result:
        modules = tuple(parse_module_option(option) for option in command.module)
        plan = self._checked_install(command, modules)
        project, target = plan.project, plan.target
        memory_existed = project.memory.exists()
        settings_before = project.wiring.settings_bytes()
        scan_notes: list[str] = []
        steps = [
            Step(RELEASE_LABEL, lambda: self._clone(project, target)),
            Step(PROJECT_FILE_LABEL, lambda: self._write_project_file(project)),
            Step(MEMORY_LABEL, lambda: self._make_memory(project, modules, command.owner, memory_existed, scan_notes)),
            Step(HOOKS_LABEL, lambda: self._wire(project)),
            Step(SKILLS_LABEL, lambda: self._register_marketplace(project)),
            Step(PACKAGES_LABEL, lambda: self._sync_packages(project)),
            Step(FRONT_END_LABEL, project.front_end.sync),
            *([Step(CODEX_LABEL, lambda: self._sync_codex(project))] if command.codex else []),
            Step(PANE_LABEL, lambda: self._require_pane_serves(project)),
            Step(DOCTOR_LABEL, lambda: self._require_no_problems(project)),
            Step(RECORD_LABEL, lambda: self._record_release(project, target)),
        ]
        # Read before the first write: a Ctrl-C after the last step would find nothing left to undo.
        existing_memory_notes = self._existing_memory_scan_notes(project) if memory_existed else []
        host_notes = project.wiring.host_repo_notes()
        self._report_tools()
        undone = run_steps_or_undo(
            steps,
            undo=lambda: self._undo_install(project, memory_existed, settings_before),
            undone_fact=INSTALL_UNDONE,
            report=self.report,
        )
        if undone:
            return failed(
                f"install failed: {undone.failure}",
                *undone.closing(f"{project.root} is as it was before the install"),
            )
        return completed(
            f"installed {target.name} ({target.commit}) into {project.root}",
            *(existing_memory_notes if memory_existed else scan_notes),
            superpowers_install_line(project.settings.settings_path, project.settings.scope),
            "start Helm under the profile: "
            f"cd {project.root} && CLAUDE_CONFIG_DIR={project.settings.profiles[0]} claude",
            *host_notes,
            *project.wiring.cannot_load_notes(project.record),
        )

    @refusal_is_the_result
    def upgrade(self, command: UpgradeCommand) -> Result:
        project = self._unchanged_installed(command.project, TOOLS_ANY_RELEASE_NEEDS)
        target = self._target(project.kit, command.to, command.expect)
        if project.kit.is_older(target.commit, than=project.record.installed_commit):
            raise refusing(
                f"{target.name} is older than the installed {project.record.installed_tag}; "
                "helm-kit rollback is the way back"
            )
        if target.commit == project.record.installed_commit:
            return self._apply_project_file(project, target)
        self._refuse_before_moving(project, target)
        return self._move(project, target, fetch_first=True, verb=UPGRADE_VERB)

    @refusal_is_the_result
    def rollback(self, project_path: Path) -> Result:
        project = self._unchanged_installed(project_path, TOOLS_ANY_RELEASE_NEEDS)
        if not project.record.previous_commit:
            raise refusing(f"{project.root} has no earlier release recorded; rollback follows an upgrade")
        earlier = Tag(name=project.record.previous_tag, commit=project.record.previous_commit)
        self._refuse_before_moving(project, earlier)
        return self._move(project, earlier, fetch_first=False, verb="rollback")

    @refusal_is_the_result
    def uninstall(self, project_path: Path) -> Result:
        project = self._unchanged_installed(project_path, READ_ONLY_TOOLS)
        memory_line = f"the memory stays: {project.memory_root}"
        if project.wiring.is_in_host_repo():
            memory_line += "; its exclude line is gone, so it now shows in the host repo's git status"
        try:
            project.wiring.remove_all(project.record)
            project.profile_marketplaces.forget(project.record.profile_folders)
            shutil.rmtree(project.clone.path)
            shutil.rmtree(project.root / CONTROL_FOLDER)
        except (SettingsFileError, OSError) as error:
            return failed(f"uninstall stopped: {error}", "fix that file, then run helm-kit uninstall again")
        return completed(f"uninstalled helm-kit from {project.root}", memory_line)

    @refusal_is_the_result
    def status(self, project_path: Path) -> Result:
        project = self._installed(project_path, READ_ONLY_TOOLS)
        changes = self._local_changes(project)
        record = project.record
        newest = project.kit.newest_tag()
        previous = f"{record.previous_tag} ({record.previous_commit})" if record.previous_commit else NOTHING_LISTED
        return completed(
            f"project: {project.root}",
            f"installed: {record.installed_tag} ({record.installed_commit})",
            f"previous: {previous}",
            f"newest release: {f'{newest.name} ({newest.commit})' if newest else NOTHING_LISTED}",
            f"profile: {', '.join(project.settings.profiles)}",
            f"memory: {project.memory_root}",
            f"edited files: {', '.join(changes.edited) or NOTHING_LISTED}",
            f"untracked files: {', '.join(changes.untracked) or NOTHING_LISTED}",
            f"plugin registered in: {project.root / project.wiring.settings_file}",
            *(project.wiring.cannot_load_notes(record) or ["the project loads Helm"]),
        )

    def _checked_install(self, command: InstallCommand, modules: tuple[ModuleSeed, ...]) -> InstallPlan:
        refuse_if_any(self.preflight.missing_tools(TOOLS_ANY_RELEASE_NEEDS))
        target = self._target(self.kit, command.to, command.expect)
        try:
            tree = self.kit.tree_of(target)
        except StepFailed as error:
            raise refusing(str(error)) from error
        profiles = [stored_profile(profile, self.home) for profile in command.profile]
        project_path = command.project if command.project is not None else Path.cwd()
        root = project_path.resolve() if project_path.is_dir() else project_path
        try:
            settings = ProjectSettingsFile.for_install(
                owner=command.owner,
                memory_dir=command.memory_dir,
                profiles=profiles,
                codex=command.codex,
                scope=command.scope,
                compaction_point_tokens=command.compaction_point_tokens,
            )
        except ProjectFileError as error:
            raise Refused(
                [
                    *self.preflight.project_root_refusals(root, profiles),
                    *(Refusal(reason) for reason in error.reasons),
                ]
            ) from error
        project = self._parts(root, settings, InstallRecord(project=root))
        refuse_if_any(
            self.preflight.check_install(root, settings, project.wiring, project.memory, modules, tree, target.name)
        )
        return InstallPlan(target=target, project=project)

    def _installed(self, project_path: Path, tools: Sequence[str]) -> ProjectParts:
        root = project_path.resolve()
        try:
            record = InstallRecord.load(root)
        except InstallRecordError as error:
            raise refusing(str(error)) from error
        if record is None:
            raise refusing(f"{root} has no install record ({INSTALL_RECORD_PATH}); helm-kit install creates one")
        refuse_if_any(self.preflight.missing_tools(tools))
        try:
            settings = ProjectSettingsFile.read(root)
        except ProjectFileError as error:
            raise refusing(str(error)) from error
        return self._parts(root, settings, record)

    def _unchanged_installed(self, project_path: Path, tools: Sequence[str]) -> ProjectParts:
        """An installed project whose harness folder equals its release; a changed one is refused and named."""
        project = self._installed(project_path, tools)
        changes = self._local_changes(project)
        refusals = []
        if changes.edited:
            refusals.append(
                Refusal(
                    f"{project.clone.path} has edited files: {', '.join(changes.edited)}. Bring them back to the "
                    f"release with: git -C {project.clone.path} checkout -f {project.record.installed_tag}"
                )
            )
        if changes.untracked:
            refusals.append(
                Refusal(
                    f"{project.clone.path} has untracked files: {', '.join(changes.untracked)}. They are not the "
                    f"kit's, so move them out of {HARNESS_FOLDER}/ or delete them"
                )
            )
        refuse_if_any(refusals)
        return project

    def _local_changes(self, project: ProjectParts) -> LocalChanges:
        """Files the release's own .gitignore ignores are no local change.

        Every installed-project command asks this before any other git call in the copy and before it writes, so a
        copy that is not a repository of its own is refused here, and the `checkout -f` advice is never printed for it.
        """
        try:
            return project.clone.local_changes()
        except NotOwnRepository as error:
            raise refusing(
                CLONE_IT_BACK.format(
                    problem=error,
                    tag=project.record.installed_tag,
                    kit=shlex.quote(str(project.kit.root)),
                    harness=shlex.quote(str(project.clone.path)),
                )
            ) from error
        except StepFailed as error:
            raise refusing(str(error)) from error

    def _release_tree(self, project: ProjectParts, target: Tag) -> KitTree:
        """The target's tree from the kit's object store, so a kit that lost its objects refuses before any write."""
        try:
            return project.kit.tree_of(target)
        except StepFailed as error:
            raise refusing(str(error)) from error

    def _refuse_before_moving(self, project: ProjectParts, target: Tag) -> None:
        """Reads the target's tree from the kit's object store, so a clash, or a uv or a node it refuses, stops the move
        before any write."""
        target_tree = self._release_tree(project, target)
        conflicts = project.wiring.conflicts(target_tree, project.record, project.settings.codex)
        refuse_if_any(
            [
                *(Refusal(conflict) for conflict in conflicts),
                *self.preflight.uv_refusals(target_tree.release_project, target.name),
                *self.preflight.node_refusals(target_tree.front_end_engines, target.name),
            ]
        )

    def _parts(self, root: Path, settings: ProjectSettingsFile, record: InstallRecord) -> ProjectParts:
        clone = HarnessClone(root, self.runner)
        memory_root = root / settings.memory_dir
        # An installed project is unwired through the file its record names, which is the file the install wrote;
        # a project being installed has no record yet, so --scope decides.
        settings_path = record.settings_file if record.installed_tag else settings.settings_path
        return ProjectParts(
            root=root,
            kit=self.kit,
            settings=settings,
            record=record,
            clone=clone,
            wiring=ProjectWiring(root, settings.memory_dir, settings_path, self.runner, settings.auto_compact),
            memory=MemorySeed(memory_root, clone.path, self.runner),
            commit_scan=CommitScan(memory_root, clone.path / SEED_FOLDER, self.runner),
            environment=HarnessEnvironment(clone.path, self.runner),
            front_end=FrontEndPackages(clone.path, self.runner, self.environ),
            harness_cli=HarnessCli(root, clone.path, memory_root, self.runner, self.environ),
            profile_marketplaces=ProfileMarketplaces(
                root, tuple(profile_folder(profile, self.home) for profile in settings.profiles)
            ),
        )

    def _target(self, kit: KitRepo, to: str | None, expect: str | None) -> Tag:
        """The release to move to: the named tag or the newest; --expect must equal its commit."""
        tag = kit.tag_named(to) if to else kit.newest_tag()
        if tag is None:
            missing = f"no release tag {to}" if to else "no release yet; helm-kit release makes one"
            raise refusing(f"the kit {kit.root} has {missing}")
        if expect and expect != tag.commit:
            raise refusing(f"--expect {expect} is not the commit of {tag.name}, which is {tag.commit}")
        return tag

    def _report_tools(self) -> None:
        """Said once every check has passed, so a refused command never claims tools it then did not use."""
        self.report.established(TOOLS_LABEL, self.preflight.found_tools((*ALL_TOOLS, SECRET_SCAN_TOOL)))

    def _clone(self, project: ProjectParts, target: Tag) -> str:
        project.clone.clone(project.kit, target)
        return RELEASE_CLONED.format(tag=target.name)

    def _write_project_file(self, project: ProjectParts) -> str:
        project.settings.write(project.root)
        return PROJECT_FILE_WRITTEN.format(
            path=PROJECT_FILE_PATH, owner=project.settings.owner, profiles=", ".join(project.settings.profiles)
        )

    def _make_memory(
        self,
        project: ProjectParts,
        modules: tuple[ModuleSeed, ...],
        owner: str,
        memory_existed: bool,
        scan_notes: list[str],
    ) -> str:
        """One step for the three things that can be true of the memory: made, made with modules, or already there."""
        folder = project.settings.memory_dir
        if memory_existed:
            return MEMORY_KEPT.format(folder=folder)
        project.memory.create(modules, owner, self.today())
        scan_notes.extend(project.commit_scan.add())
        if modules:
            return MEMORY_CREATED_WITH_MODULES.format(folder=folder, names=", ".join(module.name for module in modules))
        return MEMORY_CREATED.format(folder=folder)

    def _update_memory(self, project: ProjectParts, release: Tag) -> str:
        project.memory.update_standard()
        project.commit_scan.refresh()
        return STANDARD_AS_RELEASE.format(tag=release.name)

    def _sync_packages(self, project: ProjectParts) -> str:
        return ", ".join(project.environment.sync()) or NOTHING_LISTED

    def _rebuild_packages(self, project: ProjectParts) -> str:
        return ", ".join(project.environment.rebuild()) or NOTHING_LISTED

    def _apply_project_file(self, project: ProjectParts, target: Tag) -> Result:
        """Upgrade at the release a project stands on: nothing moves, but `.harness/project.json` may ask for what the
        wiring does not hold yet (the auto-compact switch), the front end's packages may be missing, and `harness/.venv`
        may be unusable; a kit run is
        the only thing that writes a settings file or runs npm."""
        wiring = checked_out_wiring(project.clone.path)
        wiring_applied = project.wiring.is_applied(wiring, project.record)
        front_end_missing = project.front_end.is_missing()
        environment_unusable = project.environment.is_unusable()
        already_at = ALREADY_AT.format(root=project.root, tag=target.name, commit=target.commit)
        if wiring_applied and not front_end_missing and not environment_unusable:
            return completed(already_at)
        refusals: list[Refusal] = []
        if not wiring_applied:
            conflicts = project.wiring.conflicts(wiring, project.record, project.settings.codex)
            refusals.extend(Refusal(conflict) for conflict in conflicts)
        if front_end_missing:
            engines = self._release_tree(project, target).front_end_engines
            refusals.extend(self.preflight.node_refusals(engines, target.name))
        refuse_if_any(refusals)
        settings_before, record_before = project.wiring.settings_bytes(), project.record.path.read_bytes()
        steps: list[Step] = []
        undone_facts: list[str] = []
        pane_served_before = False  # it cannot serve without its packages, so after the repair it may only caution
        if not wiring_applied:
            undone_facts.append(APPLY_UNDONE)
            steps.append(Step(HOOKS_LABEL, lambda: self._wire_with(project, wiring)))
        if environment_unusable:
            steps.append(Step(PACKAGES_LABEL, lambda: self._rebuild_packages(project)))
        if front_end_missing:
            undone_facts.append(FRONT_END_ABSENT_AGAIN.format(folder=project.front_end.node_modules))
            steps.append(Step(FRONT_END_LABEL, project.front_end.sync))
            steps.append(
                Step(PANE_LABEL, lambda: self._require_pane_still_serves(project, pane_served_before, UPGRADE_VERB))
            )
        undone_fact = CLOSING_FACT_JOINER.join(undone_facts) or APPLY_UNDONE
        self._report_tools()
        undone = run_steps_or_undo(
            steps,
            undo=lambda: self._undo_apply(
                project,
                settings_before,
                record_before,
                wiring_applied_by_run=not wiring_applied,
                front_end_was_missing=front_end_missing,
            ),
            undone_fact=undone_fact,
            report=self.report,
        )
        if undone:
            return failed(f"upgrade failed: {undone.failure}", *undone.closing(undone_fact))
        facts = [already_at]
        if not wiring_applied:
            facts.append(PROJECT_FILE_APPLIED.format(state="on" if project.record.settings_values else "off"))
        if environment_unusable:
            facts.append(ENVIRONMENT_REBUILT)
        if front_end_missing:
            facts.append(FRONT_END_REPAIRED.format(folder=project.front_end.node_modules))
        return completed(CLOSING_FACT_JOINER.join(facts))

    def _undo_apply(
        self,
        project: ProjectParts,
        settings_before: bytes | None,
        record_before: bytes,
        *,
        wiring_applied_by_run: bool,
        front_end_was_missing: bool,
    ) -> list[str]:
        """Takes back what this run wrote: the settings file and the record only when it wired, the packages only when it
        installed them, so an edit the owner makes during a long `npm ci` is never written over."""
        parts = []
        if front_end_was_missing:
            parts.append((lambda: project.front_end.remove(FRONT_END_NOT_REMOVED), UNDO_NOTE_AS_RAISED))
        if wiring_applied_by_run:
            parts.append((lambda: project.wiring.undo_settings_write(settings_before), SETTINGS_NOT_PUT_BACK))
            parts.append((lambda: project.record.path.write_bytes(record_before), RECORD_NOT_PUT_BACK))
        return undo_each_part(parts)

    def _wire(self, project: ProjectParts) -> str:
        return self._wire_with(project, checked_out_tree(project.clone.path))

    def _wire_with(self, project: ProjectParts, tree: WiringTree) -> str:
        """The hooks line; the run that first writes the auto-compact unit says so as a caution, with its numbers."""
        had_unit = bool(project.record.settings_values)
        project.wiring.reconcile(tree, project.record)
        hook_groups = sum(len(groups) for groups in project.record.kit_hooks.entries.values())
        line = HOOKS_WRITTEN.format(groups=hook_groups, settings=project.record.settings_file)
        window = project.record.settings_values.get(WINDOW_KEY)
        if window is None:
            return line + AUTO_COMPACT_OFF if had_unit else line
        limits = project.settings.auto_compact
        unit_line = line + AUTO_COMPACT_ON.format(
            point=limits.compaction_point_tokens, window=window, ceiling=limits.ceiling_tokens, off_switch=OFF_SWITCH
        )
        return unit_line if had_unit else Caution(unit_line)

    def _wire_installed(self, project: ProjectParts) -> None:
        """The undo's wiring: the release it returns to needs to be wired, not to be installable today."""
        project.wiring.reconcile(checked_out_wiring(project.clone.path), project.record)

    def _register_marketplace(self, project: ProjectParts) -> str:
        """A marketplace a profile has never seen loads only in the session after the one that registers it."""
        project.record.profile_folders = project.profile_marketplaces.register()
        project.record.save()
        return SKILLS_REGISTERED.format(profiles=", ".join(project.settings.profiles))

    def _sync_codex(self, project: ProjectParts) -> str:
        """Lets the harness write AGENTS.md and the Codex skill links; what it wrote is recorded even when it fails."""
        project.wiring.prepare_codex_adapter(project.record)
        try:
            project.harness_cli.sync_codex_adapter()
        finally:
            project.wiring.adopt_codex_adapter(project.record)
        return CODEX_WRITTEN.format(
            links=sum(path.startswith(f"{CODEX_SKILLS_FOLDER}/") for path in project.record.codex_paths)
        )

    def _require_no_problems(self, project: ProjectParts) -> str:
        problem_count = project.harness_cli.doctor_problem_count()
        if problem_count:
            raise StepFailed(f"harness doctor reports {problem_count} problem(s)")
        return DOCTOR_COUNT.format(count=problem_count)

    def _require_pane_serves(self, project: ProjectParts) -> str:
        problem = project.harness_cli.pane_problem()
        if problem is not None:
            raise StepFailed(PANE_CANNOT_SERVE.format(reason=problem))
        return PANE_READY

    def _require_pane_still_serves(self, project: ProjectParts, pane_served_before: bool, verb: str) -> str:
        """A pane that could not serve before may not serve after, the rule doctor's count follows too."""
        problem = project.harness_cli.pane_problem()
        if pane_served_before and problem is not None:
            raise StepFailed(PANE_STOPPED.format(verb=verb, reason=problem))
        if problem is not None:
            return Caution(PANE_STILL_DOWN.format(verb=verb, reason=problem))
        return PANE_READY

    def _record_release(self, project: ProjectParts, release: Tag) -> str:
        project.record.installed_commit = release.commit
        project.record.installed_tag = release.name
        project.record.save()
        return RECORD_WRITTEN.format(path=INSTALL_RECORD_PATH, tag=project.record.installed_tag)

    def _undo_install(self, project: ProjectParts, memory_existed: bool, settings_before: bytes | None) -> list[str]:
        undo_notes = undo_each_part(
            (
                (lambda: project.profile_marketplaces.forget(project.record.profile_folders), MARKETPLACE_NOT_FORGOTTEN),
                (lambda: project.wiring.remove_all(project.record), WIRING_NOT_REMOVED),
                (lambda: project.wiring.restore_settings(settings_before), WIRING_NOT_REMOVED),
            )
        )
        shutil.rmtree(project.clone.path, ignore_errors=True)
        shutil.rmtree(project.root / CONTROL_FOLDER, ignore_errors=True)
        if not memory_existed:
            shutil.rmtree(project.memory_root, ignore_errors=True)
        return undo_notes

    def _move(self, project: ProjectParts, target: Tag, fetch_first: bool, verb: str) -> Result:
        """Upgrade and rollback: check out the target, make the wiring follow, return to the old commit on failure."""
        record = project.record
        installed = Tag(name=record.installed_tag, commit=record.installed_commit)
        environment_was_unusable = project.environment.is_unusable()
        if environment_was_unusable:
            # The launcher refuses without a usable environment, so it is rebuilt at the installed release before the
            # baseline: the only write before the move, and the repair the launcher's own message names.
            repaired = run_steps_or_undo(
                [Step(PACKAGES_LABEL, lambda: self._rebuild_packages(project))],
                undo=lambda: [],
                undone_fact=ENVIRONMENT_NOT_REBUILT,
                report=self.report,
            )
            if repaired:
                return failed(f"{verb} failed: {repaired.failure}", ENVIRONMENT_NOT_REBUILT)
        try:
            problems_before = project.harness_cli.doctor_problem_count()
        except StepFailed as error:
            if environment_was_unusable:
                return failed(f"{verb} failed: {error}", ENVIRONMENT_REBUILT_ONLY)
            return refused_because(f"harness doctor does not run in {project.root}, so there is no baseline: {error}")
        pane_served_before = project.harness_cli.pane_problem() is None
        with_codex = project.settings.codex or bool(record.codex_paths)
        steps = [
            Step(RELEASE_LABEL, lambda: self._check_out(project, target, fetch_first)),
            Step(HOOKS_LABEL, lambda: self._wire(project)),
            Step(SKILLS_LABEL, lambda: self._register_marketplace(project)),
            Step(MEMORY_LABEL, lambda: self._update_memory(project, target)),
            Step(PACKAGES_LABEL, lambda: self._sync_packages(project)),
            Step(FRONT_END_LABEL, project.front_end.sync),
            *([Step(CODEX_LABEL, lambda: self._sync_codex(project))] if with_codex else []),
            Step(PANE_LABEL, lambda: self._require_pane_still_serves(project, pane_served_before, verb)),
            Step(DOCTOR_LABEL, lambda: self._require_not_worse(project, problems_before)),
        ]
        host_notes = project.wiring.host_repo_notes()  # before the release's first write, as in install
        self._report_tools()
        undone = run_steps_or_undo(
            steps,
            undo=lambda: self._return_to(project, installed),
            undone_fact=MOVE_UNDONE.format(tag=installed.name),
            report=self.report,
        )
        if undone:
            return failed(
                f"{verb} undone: {undone.failure}",
                *undone.closing(f"{project.clone.path} is back at {installed.name} ({installed.commit})"),
            )
        record.previous_commit, record.previous_tag = installed.commit, installed.name
        self._record_release(project, target)
        return completed(
            f"{verb} done: {installed.name} → {target.name}",
            f"{project.clone.path} is at {target.commit}",
            *host_notes,
            *project.wiring.cannot_load_notes(record),
            *self.preflight.secret_scan_warnings(),
        )

    def _existing_memory_scan_notes(self, project: ProjectParts) -> list[str]:
        return [*project.commit_scan.existing_memory_notes(), *self.preflight.secret_scan_warnings()]

    def _check_out(self, project: ProjectParts, target: Tag, fetch_first: bool) -> str:
        """Fetching and checking out are one step: the person asked for the release, not for its transport."""
        if fetch_first:
            project.clone.fetch_tags(project.kit)
        project.clone.checkout(target.commit)
        return RELEASE_CHECKED_OUT.format(tag=target.name)

    def _require_not_worse(self, project: ProjectParts, problems_before: int) -> str:
        problems_after = project.harness_cli.doctor_problem_count()
        if problems_after > problems_before:
            raise StepFailed(f"harness doctor reports {problems_after} problem(s), {problems_before} before")
        return DOCTOR_COUNT_AFTER_MOVE.format(after=problems_after, before=problems_before)

    def _return_to(self, project: ProjectParts, installed: Tag) -> list[str]:
        """Back to the installed commit with its wiring; a step that cannot be undone is named, not hidden.

        The environment and then the front end are rebuilt last, each failure with its own note, because the old
        commit is back by then; the harness command and the hooks need a `.venv` that starts, which a failed rebuild may
        not leave, so the note names the fix.
        """
        undo_steps = [
            Step(RELEASE_LABEL, lambda: project.clone.checkout(installed.commit)),
            Step(HOOKS_LABEL, lambda: self._wire_installed(project)),
            Step(UNDO_STANDARD_LABEL, project.memory.update_standard),
            Step(UNDO_SCAN_LABEL, project.commit_scan.refresh),
        ]
        undo_notes = []
        for undo_step in undo_steps:
            failure = run_steps([undo_step])
            if failure:
                undo_notes.append(f"while undoing: {failure}")
        rebuilds = (
            (Step(PACKAGES_LABEL, project.environment.sync), UNDO_SYNC_FAILED),
            (Step(FRONT_END_LABEL, project.front_end.sync), UNDO_FRONT_END_FAILED),
        )
        for rebuild, note in rebuilds:
            failure = run_steps([rebuild])
            if failure:
                undo_notes.append(
                    note.format(
                        harness=project.clone.path,
                        harness_in_command=shlex.quote(str(project.clone.path)),
                        front_end_in_command=shlex.quote(str(project.clone.path / FRONT_END_FOLDER)),
                        tag=installed.name,
                        failure=failure_on_one_line(failure),
                    )
                )
        return undo_notes


def run_steps(steps: Sequence[Step], report: Report | None = None) -> str | None:
    """Runs the steps in order; returns what went wrong at the first one that fails, or None.

    Each step's line says what the step established, because a person who is told only that a step ran has to take
    the result on trust; one that fails says why on the same line, and the caller says what the undo did next.
    """
    reporting = report if report is not None else Report()
    for step in steps:
        reporting.started(step.label)
        try:
            fact = step.action()
        except Exception as error:  # noqa: BLE001 - any failed step must reach the undo, whatever it raised
            reason = str(error) or type(error).__name__
            reporting.failed(step.label, reason)
            return f"step '{step.label}' failed: {reason}"
        except KeyboardInterrupt:
            reporting.failed(step.label, STEP_CANCELLED)
            raise
        if isinstance(fact, Caution):
            reporting.cautioned(step.label, str(fact))
        else:
            reporting.established(step.label, str(fact))
    return None


def run_steps_or_undo(
    steps: Sequence[Step], undo: Callable[[], list[str]], undone_fact: str, report: Report
) -> UndoneRun | None:
    """Runs the steps; a failed step or a cancel (Ctrl-C) undoes the command and says so on an `undo` line.

    A cancel then ends as `Cancelled`, carrying what the undo could not put back, because a command that was cut short
    must not claim it left nothing behind when its undo said otherwise.
    """
    try:
        failure = run_steps(steps, report)
    except BaseException as stop:
        undo_notes = _undo_uninterrupted(undo, undone_fact, report)
        if isinstance(stop, KeyboardInterrupt):
            raise Cancelled(undo_notes) from None
        raise
    if not failure:
        return None
    return UndoneRun(failure=failure, undo_notes=_undo_uninterrupted(undo, undone_fact, report))


def _undo_uninterrupted(undo: Callable[[], list[str]], undone_fact: str, reporting: Report) -> list[str]:
    """Runs the undo with Ctrl-C ignored, its label showing, then reports it.

    A second Ctrl-C would cut the undo short and leave what the command wrote; tools the undo starts inherit the
    ignore. The label shows because an undo that Ctrl-C cannot stop and that says nothing invites closing the terminal,
    which does stop it. Nothing runs the installer off the main thread, which is the only place `signal.signal` refuses.
    """
    reporting.started(UNDO_LABEL)
    handler = signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        undo_notes = undo()
    finally:
        signal.signal(signal.SIGINT, handler)
    reporting.undone(UNDO_NOTES.format(count=len(undo_notes)) if undo_notes else undone_fact)
    return undo_notes
