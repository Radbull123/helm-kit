"""Where the kit's parts live inside a project (design: "a project after install")."""

from __future__ import annotations

HARNESS_FOLDER = "harness"
# The project's own harness command, relative to its HARNESS_FOLDER.
HARNESS_COMMAND_PATH = "bin/harness"
# Where a release from before the Control Plane ran in Docker has its front end and its packages, relative to its
# HARNESS_FOLDER; a rollback to one checks them.
FRONT_END_FOLDER = "control_plane/web"
NODE_MODULES = "node_modules"
CONTROL_FOLDER = ".harness"
PROJECT_FILE_PATH = f"{CONTROL_FOLDER}/project.json"
INSTALL_RECORD_PATH = f"{CONTROL_FOLDER}/install.json"
CLAUDE_FOLDER = ".claude"
LOCAL_SETTINGS_PATH = f"{CLAUDE_FOLDER}/settings.local.json"
SHARED_SETTINGS_PATH = f"{CLAUDE_FOLDER}/settings.json"
# The two scopes a project may register the plugin in, by the name the owner types after --scope.
SETTINGS_PATH_BY_SCOPE = {"local": LOCAL_SETTINGS_PATH, "project": SHARED_SETTINGS_PATH}
# The kit's hook commands note a missing hook file here, once per session.
MISSING_HOOK_NOTES_PATH = f"{CLAUDE_FOLDER}/state/missing-hooks/"
CODEX_AGENTS_FILE = "AGENTS.md"
CODEX_SKILLS_FOLDER = ".agents/skills"
