# Pythonic idioms — the GoF-in-Python guardrail

> This is the **Python peer** of `typescript-idioms.md`. Use it for Python
> code. For TypeScript work, `typescript-idioms.md` is the primary check.

Use this in **step 3 (Route)**, right after a design pattern becomes a candidate. The GoF catalog was
written for languages where the class is the only unit of composition. Python has first-class
functions, closures, decorators, `Protocol`s, dataclasses, generators, and context managers — so many
patterns **collapse into a smaller idiom**. Translating the Java class hierarchy literally adds
ceremony with no benefit, which *is itself a smell* (Speculative Generality / Lazy Class).

The question to answer before applying a pattern: **does this code actually want the class-based form,
or the language idiom?** Reach for the full class-based pattern only when you genuinely need the things
classes give you — shared mutable state, runtime polymorphism across several implementations, or a
stable interface multiple consumers depend on.

## Common collapses

| GoF pattern | Usual Python idiom | Keep the class form when… |
|------|------|------|
| **Strategy** | Pass a function/callable; pick from a `dict[str, Callable]` | strategies carry state or there are many with shared structure |
| **Factory Method** | A module-level function; `dict` dispatch; `classmethod` constructor | creation is genuinely polymorphic across a hierarchy |
| **Singleton** | A module (imported once) or `@lru_cache` on a factory | almost never — prefer dependency injection |
| **Command** | A closure or `functools.partial` | you need undo/serialize/queue of requests |
| **Decorator (GoF)** | A function `@decorator` or wrapping closure | wrapping stateful objects while preserving a rich interface |
| **Template Method** | A function taking hook callables | subclasses share substantial state + structure |
| **Iterator** | A generator (`yield`) — built into the language | custom traversal objects need to be passed around |
| **Observer** | A list of callbacks; or an existing event/signal bus | decoupled many-to-many fan-out is a core concern |
| **Adapter** | A module of pure mapper functions (see `patterns/adapter.md`) | several consumers must share one Target interface |
| **State** | `dict`-dispatch or an `Enum` + transition table | each state has rich behavior + its own data |

## Worked example (invented) — Strategy collapses to a callable

```python
# over-engineered — GoF Strategy imported literally into Python:
# three classes + an ABC to choose how a discount is computed.
class DiscountStrategy(ABC):
    @abstractmethod
    def compute(self, price_cents: int) -> int: ...

class FlatDiscount(DiscountStrategy):
    def compute(self, price_cents: int) -> int:
        return 250

class PercentDiscount(DiscountStrategy):
    def compute(self, price_cents: int) -> int:
        return price_cents * 2 // 100

# pythonic — strategies are just functions, selected from a dict.
def flat_discount(price_cents: int) -> int:
    return 250

def percent_discount(price_cents: int) -> int:
    return price_cents * 2 // 100

DISCOUNT_STRATEGIES: dict[str, Callable[[int], int]] = {
    "flat": flat_discount,
    "percent": percent_discount,
}

def discount_for(plan: str, price_cents: int) -> int:
    return DISCOUNT_STRATEGIES[plan](price_cents)
```

Same Open/Closed win (add a new discount by adding a function + dict entry — no existing code edited), a
fraction of the code, and far easier to test. The ABC + three classes would only earn their place if a
strategy needed its own state or the set grew large enough to want shared structure.

## TypeScript targets → use the TS guardrail

For any TypeScript target, use **`typescript-idioms.md`** instead — it carries the full
TS collapse table, the discriminated-union-over-inheritance move, the `Result` and schema-library idioms,
and the function-first codebase context. Don't apply Python idioms to TS code.

> When in doubt, fetch the pattern's refactoring.guru page and read its *Relations / Applicability*
> sections — they often say outright when a lighter approach suffices.
