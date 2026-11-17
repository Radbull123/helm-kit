# Return a named result, not a bare positional tuple

A function returning a bare positional pair — `tuple[X, Y]` in Python, `[X, Y]` in TypeScript — makes every caller decode its slots by position, and invites the ambiguity where a slot is meaningful on one path and noise on another (e.g. `return params, None` on success / `return params, error` on failure, where the caller ignores `params` whenever there's an error). Return one named result so each field is addressed by name and the success/failure shape is explicit. The smell — *role-distinct slots* — is language-neutral; the realization differs.

## Hard rules

- **Don't return a bare positional pair whose elements play distinct roles.** Return a named result type instead.
- **A tuple/array of the *same* kind is fine** — `min_max: tuple[int, int]`, coordinates, `Object.entries` pairs, a fixed homogeneous pair. The smell is *role-distinct* slots, not arity.
- **Values that always travel together are a type.** Name them once at the definition; that beats every callsite unpacking by position and re-explaining which slot is which.

## Per-language form

- **Python:** a `pydantic.BaseModel`, a `@dataclass`, or a `typing.NamedTuple` — match the module's convention (a pydantic service uses `BaseModel`).
- **TypeScript:** a named object type/`interface`, or — when the result is success-or-failure — a **discriminated union** (`{ ok: true; value: T } | { ok: false; error: E }`), which makes callers handle both arms. This is the idiomatic TS `Result`; the design-phase rationale is in `helm:refactor-with-guru`'s `references/typescript-idioms.md`.

## Worked examples

```python
# ❌ Python: tuple with role-distinct slots; the first slot is noise on the error path
def resolve_slug(...) -> tuple[CreateWidgetParams, dict | None]:
    return params, {"error": ...}          # caller ignores params here

# ✅ one named result; each field addressed by name, success/error shape explicit
class SlugResolution(BaseModel):
    slug: str | None = None
    error: dict | None = None

def resolve_slug(...) -> SlugResolution: ...
```

```typescript
// ❌ TypeScript: positional pair, caller decodes [0]/[1] and one slot is noise on failure
function resolveSlug(...): [Slug | null, SlugError | null] { ... }

// ✅ discriminated union — the compiler forces the caller to check `ok` before reading value/error
type SlugResolution =
  | { ok: true; slug: string }
  | { ok: false; error: SlugError };

function resolveSlug(...): SlugResolution { ... }
```

This is the always-on flag, caught at write time. The deeper diagnosis — fields that clump together → *Introduce Parameter Object* / *Replace Return Value with Result Object* (refactoring.guru's Data Clumps family) — lives in the `helm:refactor-with-guru` catalog for when you're reshaping existing signatures across a module.
