# Python rules — the Python-specific layer

The Python rules. Apply these on top of the common rules (`rules/common/`) whenever you write or edit Python. They are loaded through `helm:python-code-style`, the trigger skill that makes any Python task pick them up.

Two rules live here: modern generics, and imports at the top of the module. The formatter and linter own the mechanical layer, as for TypeScript — do not re-document what the project's format/lint check already catches.

> *Profile section **Stack** may state the Python version this project targets. The "Runtime requirement" below is what stands when it is silent.*

## Modern generics (PEP 585 + PEP 604)

Use the built-in generic forms and the `|` union syntax. Don't pull `List`, `Dict`, `Tuple`, `Set`, `Optional`, `Union`, `FrozenSet` from `typing`.

| Use | Not |
|-----|-----|
| `list[str]` | `List[str]` |
| `dict[str, int]` | `Dict[str, int]` |
| `tuple[int, ...]` | `Tuple[int, ...]` |
| `set[str]` | `Set[str]` |
| `frozenset[str]` | `FrozenSet[str]` |
| `str \| None` | `Optional[str]` |
| `int \| str` | `Union[int, str]` |
| `Foo \| None` | `Optional[Foo]` |

### Still import from `typing`

These don't have built-in equivalents — keep importing them:

`TypeVar`, `Generic`, `Protocol`, `Literal`, `Annotated`, `Callable`, `Iterable`, `Iterator`, `Sequence`, `Mapping`, `Awaitable`, `Coroutine`, `Final`, `cast`, `TYPE_CHECKING`, `overload`, `ParamSpec`, `TypeAlias`, `NamedTuple`, `TypedDict`.

### Runtime requirement

PEP 585 needs Python 3.9+; PEP 604 needs 3.10+. If the file targets 3.9 and has `from __future__ import annotations` at the top, both rules still apply because annotations are evaluated as strings. If the file is on 3.8 or earlier without the future import, leave the legacy form — match the file's existing style and call it out in your response.

### Don't sweep

When making a targeted edit to a file that consistently uses legacy `List`/`Optional`, modernize only the lines you're actually touching. Don't open a refactor side-quest unless the user asked.

### Migration of an existing project

Don't volunteer to migrate. If the user asks, do it per-module and run tests after each module.

## Imports live at the top of the module

All `import` and `from ... import ...` statements belong in the import block at the top of the file, immediately after the module docstring. Don't tuck imports inside function bodies, method bodies, conditional blocks, or test cases — even when the import is only used by that single function.

### Hard rules

- **No imports inside function/method bodies.** If a function uses `from foo import bar`, that import goes at module top.
- **No imports inside class bodies** for the same reason.
- **No imports inside `if`/`else`/`try` blocks** unless one of the narrow legitimate cases below applies (and even then, comment why).

### What's actually legitimate

Three narrow cases — everything else is misplacement.

1. **Breaking a real circular import** that can't be restructured. Leave a comment naming the cycle (`# avoids circular import via foo.bar → baz.qux → here`). If the cycle can be fixed by reshaping the modules, prefer that.
2. **Optional / heavy dependency** the rest of the module doesn't load. Pattern: `try: import pandas as pd; except ImportError: pd = None` at module top — gated, but still at top, not buried in a function.
3. **`if TYPE_CHECKING:` gated imports.** These are at module top (just inside the gate), and the rule already accommodates them.

If your reason is "this symbol is only used inside one function so I'll scope the import there" — that's not a legitimate reason. It hides the module's dependency graph, defeats static analysis (unused-import checks, import sorting), and reads as if you're hiding something. Move it to the top.

### What this catches in practice

- Tests that import a constant or helper from the module-under-test inside the test body when the file already imports other symbols from the same module at top. **Most common case.** Just add the symbol to the existing `from foo import ...` line.
- "Lazy" imports of debug or instrumentation modules tucked inside conditional branches.
- Test fixtures that pull `MagicMock` / `patch` inline instead of from the top import block.

### Worked example — the common test case

An invented example.

```python
# ❌ Before — imports tucked inside the test, even though the same modules are
# already imported at the top of the file.

from app.reports.exporter import build_header, export_report
from app.reports.storage import ReportStore
# ... more top imports ...


class TestReportExporter:
    async def test_export__when_cache_misses__then_reads_storage(self):
        from app.reports.exporter import CACHE_KEY_PREFIX
        from app.reports.storage import create_client
        # ... test body uses CACHE_KEY_PREFIX and create_client ...
```

```python
# ✅ After — add the symbols to the existing top imports.

from app.reports.exporter import (
    CACHE_KEY_PREFIX,
    build_header,
    export_report,
)
from app.reports.storage import ReportStore, create_client
# ... more top imports ...


class TestReportExporter:
    async def test_export__when_cache_misses__then_reads_storage(self):
        # ... test body uses CACHE_KEY_PREFIX and create_client ...
```

The "after" version makes the module's dependencies visible at a glance, lets the import sorter and the unused-import check work as designed, and reads as the convention any Python developer expects.

### Why this matters

A reader scanning the top of a file expects to see what the module depends on. Local imports hide dependencies behind whatever code happens to need them, which means:

- You can't tell at a glance if the module pulls in a heavy framework.
- The linter's unused-import and import-order checks don't run against local imports — drift is invisible.
- When the file gets refactored, no-longer-needed local imports linger because no tool flags them.
- Reviewers reading a diff see a small import line as a feature change, not as scaffolding — it adds noise to the review.

The cost of putting an import at the top is zero. The cost of letting them scatter is real but compounds slowly, so it's tempting to ignore. Don't.
