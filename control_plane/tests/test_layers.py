"""Each module of the Control Plane imports and touches only what its layer allows: read from the package's own source with ast,
as test_no_html.py reads it, so an import or a state access inside a branch no run takes is found too."""

# No `from __future__ import annotations` here: FastAPI reads a route's annotations against module globals, and N2's planted
# route must reach it as a dependency, not as a string it would take for a query parameter.

import ast
import fnmatch
import inspect
import shutil
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Annotated

import pytest
from fastapi import APIRouter, Depends
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute

from control_plane.tests.control_plane_runs import REPOSITORY_ROOT
from harness_control_plane.api.dependencies import Providers
from harness_control_plane.api.routers import api_routers
from harness_control_plane.models import FrozenModel

CONTROL_PLANE_PACKAGE = REPOSITORY_ROOT / "control_plane" / "src" / "harness_control_plane"
PACKAGE_PREFIX = "harness_control_plane."
WEB_FRAMEWORKS = ("fastapi", "starlette")
MODEL_MODULES = ("api/queries.py", "api/replies.py", "api/owner_replies.py")
MODEL_MODULE_NAMES = tuple(Path(module_path).with_suffix("").as_posix().replace("/", ".") for module_path in MODEL_MODULES)
PORTS = ("services.memory_port", "services.owner_port", "services.chat_port", "services.digest_port")
SHARED_MODULES = ("settings.py", "models.py", "layout.py", "origin.py", "offloop.py")


class Layer(FrozenModel):
    """One row of the spec's layer table: the modules it holds, and the imports it refuses, any under a forbidden prefix and
    under no allowed one."""

    members: tuple[str, ...]
    excluded: tuple[str, ...] = ()
    forbidden: tuple[str, ...]
    allowed: tuple[str, ...] = ()

    def holds(self, module_path: str) -> bool:
        return (any(fnmatch.fnmatch(module_path, member) for member in self.members)
                and not any(fnmatch.fnmatch(module_path, excluded) for excluded in self.excluded))

    def refuses(self, imported: str) -> bool:
        return (any(is_under(imported, prefix) for prefix in self.forbidden)
                and not any(is_under(imported, prefix) for prefix in self.allowed))


def is_under(imported: str, prefix: str) -> bool:
    return imported == prefix or imported.startswith(f"{prefix}.")


MODEL_LAYER = Layer(members=MODEL_MODULES, forbidden=(*WEB_FRAMEWORKS, "memory", "api", "services", "owner"),
                    allowed=(*MODEL_MODULE_NAMES, *PORTS))
DATA_LAYER = Layer(members=("memory/*", "owner/runner.py"), forbidden=(*WEB_FRAMEWORKS, "api", "services"), allowed=PORTS)
SHARED_LAYER = Layer(members=SHARED_MODULES, forbidden=(*WEB_FRAMEWORKS, "api", "services", "memory", "owner"), allowed=("owner.keys",))
SERVICE_LAYER = Layer(members=("services/*", "owner/*"), excluded=("owner/runner.py", "owner/mint.py"),
                      forbidden=(*WEB_FRAMEWORKS, "memory", "owner.runner", "api"), allowed=MODEL_MODULE_NAMES)
INTERFACE_LAYER = Layer(members=("api/*", "owner/mint.py"), excluded=MODEL_MODULES, forbidden=("memory", "owner.runner"),
                        allowed=("memory.redact", "memory.rectag"))
CHAT_LAYER = Layer(members=("chat/*",), forbidden=(*WEB_FRAMEWORKS, "api", "services", "memory", "owner.runner"),
                   allowed=(*PORTS, "memory.created", "memory.redact"))
COMPOSITION_ROOT = "main.py"
ADAPTER_LAYER = Layer(members=("*",), excluded=(COMPOSITION_ROOT,), forbidden=("memory.reader", "owner.runner"))
THREADING_LAYER = Layer(members=("*",), forbidden=("threading",))
LAYERS = (MODEL_LAYER, DATA_LAYER, SHARED_LAYER, SERVICE_LAYER, CHAT_LAYER, INTERFACE_LAYER, ADAPTER_LAYER, THREADING_LAYER)
MIDDLEWARE_MODULE = "api/middleware.py"
STATE_NAMES = frozenset({"state", "app"})
ATTRIBUTE_CALLS = frozenset({"getattr", "hasattr", "setattr"})


def imported_names(tree: ast.AST) -> list[str]:
    """`from a import b` is `a.b`, so a module and a name taken from it are judged alike; the package's own prefix is dropped."""
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            names += [f"{node.module}.{alias.name}" for alias in node.names]
    return [name.removeprefix(PACKAGE_PREFIX) for name in names]


def names_state(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and node.value in STATE_NAMES


def is_next_app(node: ast.Attribute, module_path: str) -> bool:
    """The middleware's own `self.app` is the next ASGI app in its chain, not the FastAPI app."""
    return module_path == MIDDLEWARE_MODULE and isinstance(node.value, ast.Name) and node.value.id == "self"


def names_state_by_call(call: ast.Call) -> bool:
    """getattr(x, "state") and its siblings, and any `.get("state")`; "app" likewise."""
    if isinstance(call.func, ast.Name) and call.func.id in ATTRIBUTE_CALLS:
        return len(call.args) > 1 and names_state(call.args[1])
    return isinstance(call.func, ast.Attribute) and call.func.attr == "get" and bool(call.args) and names_state(call.args[0])


def touches_state(tree: ast.AST, module_path: str) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and (node.attr == "state" or (node.attr == "app" and not is_next_app(node, module_path))):
            return True
        if (isinstance(node, ast.Subscript) and names_state(node.slice)) or (isinstance(node, ast.Call) and names_state_by_call(node)):
            return True
    return False


def breaches(package: Path) -> list[str]:
    found: set[str] = set()
    for module in package.rglob("*.py"):
        module_path = module.relative_to(package).as_posix()
        tree = ast.parse(module.read_text(encoding="utf-8"))
        for layer in LAYERS:
            if layer.holds(module_path):
                found.update(f"{module_path} imports {name}" for name in imported_names(tree) if layer.refuses(name))
        if module_path != COMPOSITION_ROOT and touches_state(tree, module_path):
            found.add(f"{module_path} touches app state")
    return sorted(found)


def planted(tmp_path: Path, module_path: str, source: str) -> Path:
    """A copy of the package with `source` appended to `module_path`, which is made when it does not exist."""
    package = tmp_path / CONTROL_PLANE_PACKAGE.name
    shutil.copytree(CONTROL_PLANE_PACKAGE, package, ignore=shutil.ignore_patterns("__pycache__"))
    target = package / module_path
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as module:
        module.write(source)
    return package


PLANTED = [
    pytest.param(None, None, [], id="the package as it is"),
    pytest.param("api/replies.py", "\nimport harness_control_plane.api.routes\n", ["api/replies.py imports api.routes"],
                 id="a reply model module that imports a router module"),
    pytest.param("services/planted.py", "import starlette\n", ["services/planted.py imports starlette"],
                 id="a service module that imports starlette"),
    pytest.param("services/planted.py", "from harness_control_plane.memory.graph import MemoryIndex\n",
                 ["services/planted.py imports memory.graph.MemoryIndex"], id="a service module that imports the index builder"),
    *(pytest.param("api/planted.py", source, ["api/planted.py touches app state"], id=case) for case, source in [
        ("request.state", "def read(request):\n    return request.state.parts\n"),
        ('scope["state"]', "def read(scope):\n    return scope['state']\n"),
        ("app.state", "def read(app):\n    return app.state.parts\n"),
        ('getattr(request.app, "state")', "def read(request):\n    return getattr(request.app, 'state')\n"),
        ('scope.get("state")', "def read(scope):\n    return scope.get('state')\n"),
        ("request.app.extra", "def read(request):\n    return request.app.extra\n"),
        ('scope["app"]', "def read(scope):\n    return scope['app']\n"),
        ('getattr(holder, "app")', "def read(holder):\n    return getattr(holder, 'app')\n"),
    ]),
    pytest.param("services/planted.py", "class Planted:\n    def read(self):\n        return self.app\n",
                 ["services/planted.py touches app state"], id="self.app in a service"),
    pytest.param("api/planted.py", "import harness_control_plane.memory.reader\n", ["api/planted.py imports memory.reader"],
                 id="a router module that imports the memory reader"),
    pytest.param("memory/planted.py", "from harness_control_plane.memory.reader import CachedIndexReader\n",
                 ["memory/planted.py imports memory.reader.CachedIndexReader"], id="a data module that imports the memory reader"),
    pytest.param("memory/planted.py", "import fastapi\n", ["memory/planted.py imports fastapi"], id="a data module that imports fastapi"),
    pytest.param("settings.py", "\nimport harness_control_plane.api.routes\n", ["settings.py imports api.routes"],
                 id="a shared module that imports a router module"),
    pytest.param("api/planted.py", "from harness_control_plane.memory.graph import MemoryIndex\n",
                 ["api/planted.py imports memory.graph.MemoryIndex"], id="a router module that imports the index builder"),
    pytest.param("chat/planted.py", "from harness_control_plane.memory.graph import MemoryIndex\n",
                 ["chat/planted.py imports memory.graph.MemoryIndex"], id="a chat module that imports the index builder"),
    pytest.param("owner/planted.py", "import threading\n", ["owner/planted.py imports threading"], id="a module that imports threading"),
]


@pytest.mark.parametrize(("module_path", "source", "found"), PLANTED)
def test_control_plane_modules__when_their_source_is_read__then_each_keeps_within_what_its_layer_allows(
    tmp_path, module_path, source, found
):
    package = CONTROL_PLANE_PACKAGE if source is None else planted(tmp_path, module_path, source)

    assert breaches(package) == found


def calls_of(dependant: Dependant) -> Iterator[Callable[..., object]]:
    yield dependant.call
    for dependency in dependant.dependencies:
        yield from calls_of(dependency)


def plain_functions(routers: Iterable[APIRouter]) -> list[str]:
    """Every handler and dependency a route runs that is a plain function, which FastAPI would run in its thread pool."""
    return sorted({call.__name__ for router in routers for route in router.routes if isinstance(route, APIRoute)
                   for call in calls_of(route.dependant) if not inspect.iscoroutinefunction(call)})


def planted_dependency() -> None:
    return None


async def planted_route(planted: Annotated[None, Depends(planted_dependency)]) -> None:
    return planted


def planted_router() -> APIRouter:
    """At module level, beside the module's own globals, so FastAPI resolves the dependency whatever this file imports."""
    router = APIRouter()
    router.add_api_route("/planted", planted_route)
    return router


@pytest.mark.parametrize(("extra", "found"), [((), []), ((planted_router(),), ["planted_dependency"])],
                         ids=["the API's routers", "a planted router with a plain dependency"])
def test_api_routes__when_their_handlers_and_dependencies_are_read__then_every_one_is_a_coroutine_function(extra, found):
    assert plain_functions((*api_routers(Providers.unbound()), *extra)) == found
