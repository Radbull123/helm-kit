"""No Control Plane module makes HTML: every page is the Vue app's, so a module that imports a way to build one, or names its
media type, is a server page coming back. Read from the package's own source with ast, as kit/tests/test_imports.py reads the
kit's, so a page behind any route, gate or branch is found."""

from __future__ import annotations

import ast
import shutil
from pathlib import Path

import pytest

from control_plane.tests.control_plane_runs import REPOSITORY_ROOT

# The rule's one scope: the Control Plane's package. bin/render_roadmap.py writes a static file, serves nothing, and is not in it.
CONTROL_PLANE_PACKAGE = REPOSITORY_ROOT / "control_plane" / "src" / "harness_control_plane"
HTML_MODULES = ("html", "jinja2", "markupsafe", "starlette.templating", "fastapi.templating")
# A file reply or a static folder is how a built page comes back without the server building it; the API sends JSON only.
HTML_NAMES = frozenset({"HTMLResponse", "Jinja2Templates", "FileResponse", "StaticFiles"})
HTML_MEDIA_TYPE = "text/html"
PLANTED_FILE = "planted_page.py"
PLANTED_IN_SUBFOLDER = "design/planted_page.py"
DIRECT_IMPORT = "from starlette.responses import HTMLResponse\n\n\ndef page() -> HTMLResponse:\n    return HTMLResponse('<p>x</p>')\n"
MODULE_ALIAS = "import starlette.responses as replies\n\n\ndef page():\n    return replies.HTMLResponse('<p>x</p>')\n"
HTML_MODULE_IMPORT = "import html\n\n\ndef page() -> str:\n    return html.escape('<p>x</p>')\n"
MEDIA_TYPE_ONLY = ("from starlette.responses import Response\n\n\ndef page() -> Response:\n"
                   "    return Response(content='<p>x</p>', media_type='TEXT/HTML')\n")


def is_html_module(module: str) -> bool:
    return any(module == html_module or module.startswith(f"{html_module}.") for html_module in HTML_MODULES)


def imported_modules(node: ast.AST) -> list[str]:
    """`from a import b` names both a and a.b, so `from starlette import templating` is found too."""
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if isinstance(node, ast.ImportFrom) and node.module is not None:
        return [node.module, *(f"{node.module}.{alias.name}" for alias in node.names)]
    return []


def identifier_of(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.alias):
        return node.name.rpartition(".")[2]
    return None


def makes_html(source: str) -> bool:
    """A docstring may name the media type; a string the code uses may not."""
    tree = ast.parse(source)
    bare_strings = {id(statement.value) for statement in ast.walk(tree) if isinstance(statement, ast.Expr)}
    for node in ast.walk(tree):
        if any(is_html_module(module) for module in imported_modules(node)) or identifier_of(node) in HTML_NAMES:
            return True
        if (isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in bare_strings
                and HTML_MEDIA_TYPE in node.value.lower()):
            return True
    return False


def html_makers(package: Path) -> list[str]:
    return sorted(module.relative_to(package).as_posix() for module in package.rglob("*.py")
                  if makes_html(module.read_text(encoding="utf-8")))


@pytest.mark.parametrize(("planted_path", "planted", "found"), [
    pytest.param(None, None, [], id="the package as it is"),
    pytest.param(PLANTED_FILE, DIRECT_IMPORT, [PLANTED_FILE], id="a page by direct import"),
    pytest.param(PLANTED_FILE, MODULE_ALIAS, [PLANTED_FILE], id="a page through a module alias"),
    pytest.param(PLANTED_FILE, MEDIA_TYPE_ONLY, [PLANTED_FILE], id="a page by its media type alone, in capitals"),
    pytest.param(PLANTED_IN_SUBFOLDER, HTML_MODULE_IMPORT, [PLANTED_IN_SUBFOLDER], id="a subfolder module that imports an HTML module"),
])
def test_control_plane_modules__when_their_source_is_read__then_only_a_module_that_makes_html_is_found(tmp_path, planted_path, planted, found):
    package = CONTROL_PLANE_PACKAGE
    if planted is not None:
        package = tmp_path / CONTROL_PLANE_PACKAGE.name
        shutil.copytree(CONTROL_PLANE_PACKAGE, package, ignore=shutil.ignore_patterns("__pycache__"))
        planted_module = package / planted_path
        planted_module.parent.mkdir(parents=True, exist_ok=True)
        planted_module.write_text(planted, encoding="utf-8")

    assert html_makers(package) == found
