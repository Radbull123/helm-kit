"""Six modules must need nothing outside the standard library, and four of them start on every `harness` call.

`harness_command` is the `harness` console script; it, `helm_kit/__init__.py`, `outcome` and `project_layout` load
before the project's own tool starts, so a library they pulled in would be paid for on every call. `runner` is held to
the same rule though `harness_command` does not load it, and `node_range`, which `harness web` imported when it ran on
the host and which only the kit's rollback check reads now; it stays free of any library. Two tests hold that from two
sides: one runs them in a fresh interpreter and sees what loads, the other reads their source and every helm_kit module
they reach, so an import inside a function that no run touches is found too.
"""

from __future__ import annotations

import ast
import importlib.util
import os
import sys
from pathlib import Path

import helm_kit
from helm_kit.runner import ToolRunner

STDLIB_ONLY_MODULES = (
    "helm_kit",
    "helm_kit.outcome",
    "helm_kit.runner",
    "helm_kit.project_layout",
    "helm_kit.harness_command",
    "helm_kit.node_range",
)
OWN_PACKAGE = "helm_kit"
COMPUTED_IMPORT_CALLS = ("__import__", "import_module")
# Run by a fresh interpreter in isolated mode, which ignores PYTHONPATH: the folder holding the package arrives as an
# argument, taken by the test from the helm_kit it imported itself, so both find the same one.
EXERCISE = """
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
before = set(sys.modules)
from helm_kit import harness_command, node_range, outcome, project_layout, runner

assert outcome.refused_because("x").lines == ("refused:", "- x")
assert outcome.completed("x").text == "x"
assert runner.fresh_environment({"PATH": "/bin"}) == {"PATH": "/bin"}
assert runner.ToolRunner({"PATH": "/usr/bin:/bin"}).run([sys.executable, "-c", "pass"]).ok
layout = [project_layout.INSTALL_RECORD_PATH, project_layout.PROJECT_FILE_PATH, project_layout.HARNESS_FOLDER]
assert all(layout)
assert harness_command.project_containing(Path(sys.argv[2])) is None
assert node_range.allows(">=22.12.0", node_range.version_of("v22.12.0"))
loaded = sorted(
    name
    for name in set(sys.modules) - before
    if name.split(".")[0] not in sys.stdlib_module_names and name.split(".")[0] != "helm_kit"
)
print(loaded)
"""


def test_stdlib_modules__when_used__then_no_third_party_module_loads(tmp_path):
    package_folder = Path(helm_kit.__file__).resolve().parent.parent
    runner = ToolRunner({"PATH": os.environ["PATH"], "HOME": str(tmp_path)})
    ran = runner.run([sys.executable, "-I", "-c", EXERCISE, str(package_folder), str(tmp_path.resolve())])
    assert ran.ok, ran.stderr
    assert ran.stdout.strip() == "[]"


def test_stdlib_modules__when_their_source_is_read__then_no_import_at_any_depth_names_a_library():
    to_read = list(STDLIB_ONLY_MODULES)
    read: set[str] = set()
    found: list[str] = []
    while to_read:
        name = to_read.pop()
        if name in read:
            continue
        read.add(name)
        try:
            spec = importlib.util.find_spec(name)
        except ModuleNotFoundError:
            continue  # a name `from m import X` collected, and X is no module
        if spec is None or spec.origin is None:
            continue
        tree = ast.parse(Path(spec.origin).read_text())
        package = name if spec.submodule_search_locations is not None else name.rpartition(".")[0]
        found += [f"{name} defines __getattr__" for node in tree.body if is_module_getattr(node)]
        found += [f"{name} imports by a computed name" for node in ast.walk(tree) if is_computed_import(node)]
        for imported in imported_names(tree, package):
            top_level = imported.split(".")[0]
            if top_level == OWN_PACKAGE:
                parts = imported.split(".")  # importing a.b runs a's own `__init__` first
                to_read += [".".join(parts[:depth]) for depth in range(1, len(parts) + 1)]
            elif top_level not in sys.stdlib_module_names and top_level != "__future__":
                found.append(f"{name} imports {imported}")
    assert found == []


def is_computed_import(node: ast.AST) -> bool:
    """`__import__(...)` or `import_module(...)`, by any spelling: a module named at runtime cannot be judged here."""
    called = node.func if isinstance(node, ast.Call) else None
    name = called.id if isinstance(called, ast.Name) else called.attr if isinstance(called, ast.Attribute) else None
    return name in COMPUTED_IMPORT_CALLS


def is_module_getattr(node: ast.stmt) -> bool:
    return isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "__getattr__"


def imported_names(tree: ast.AST, package: str) -> list[str]:
    """Every module an import in `tree` may name, at any depth: a `from m import X` names `m.X` too, which may be a
    submodule, and a relative import is resolved against `package`."""
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            module = importlib.util.resolve_name("." * node.level + (node.module or ""), package)
            names += [module, *(f"{module}.{alias.name}" for alias in node.names)]
    return names
