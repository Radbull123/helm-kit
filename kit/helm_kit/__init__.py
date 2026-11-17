"""helm-kit: tag releases of the harness and install them into projects as a git clone.

The tool may import pydantic and pydantic-settings and no other third-party package, because the root project's
dependencies reach every installed project's environment. This file imports nothing, and neither do `outcome`,
`runner` and `project_layout` beyond the standard library, so a command that must start quickly can use them without
loading a library; `kit/tests/test_imports.py` holds them to it.
"""
