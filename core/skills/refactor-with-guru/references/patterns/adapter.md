# Adapter

- **Family:** Structural
- **Canonical reference:** <https://refactoring.guru/design-patterns/adapter>  (fetch live for full detail)

## Intent

Let objects with incompatible interfaces collaborate. Convert the interface of one object (the
*Adaptee* — usually fixed third-party / legacy / SDK code you can't change) into the interface a
*Client* expects. Client → Target → Adapter → Adaptee; the Adapter implements the Target and wraps the
Adaptee, translating calls. The Adaptee never knows the Adapter exists.

## When to apply

You're integrating a class whose shape doesn't match what the consumer wants. A canonical case (invented,
for illustration) is **mapping a vendor DTO into a display-facing view-model** — e.g. a `Product` DTO into a
`ListRow` for a catalogue list view. SRP win: the interface-conversion lives apart
from business logic. OCP win: add a new adapter/mapper without touching the client.

## When NOT to apply (YAGNI)

- If you can simply change the service/DTO to the shape you want, do that — an adapter is an extra
  layer you then maintain forever.
- Don't reach for Strategy/Visitor/Builder for plain DTO→dict mapping — that's over-engineering unless
  you genuinely need interchangeable algorithms, type-polymorphic dispatch over a hierarchy, or
  stepwise construction.

## Idiom note (TS-first)

Prefer the **object-adapter** (composition) variant. For a **single consumer with no runtime
interface-swapping, the adapter is a module of pure mapper functions** (`formatRow` + small per-field
helpers), **not** a stateless `*Formatter` / `*Adapter` class — a class with no state is its own
anti-pattern (in TS, a class used only as a namespace for functions). Only introduce a Target *type* when
there are several interchangeable consumers that must share one interface — and in TS that Target is a
**structural type** (`type RowFormatter = (product: Product) => ListRow`), not a base class.
The Python form is the same shape with a `Protocol` in place of the structural type.

## Example (invented, TypeScript, before → after)

```typescript
// This example is invented. It is not drawn from any real codebase.
// before — the request handler reaches into vendor DTO internals and shapes the row inline,
//          mixing interface-conversion with the handler's own logic (low cohesion).
function buildProductTable(products: Product[]): ListRow[] {
  return products.map((product) => ({
    name: product.title ?? "(untitled)",
    group: product.category?.displayName ?? "—",
    price: `$${(product.priceCents / 100).toFixed(2)}`,
  }));
}

// after — Adapter as a module of pure mapper functions: vendor shape -> view-model,
//         isolated from the handler. The handler just calls formatRow.
const formatPrice = (priceCents: number): string => `$${(priceCents / 100).toFixed(2)}`;

const formatRow = (product: Product): ListRow => ({
  name: product.title ?? "(untitled)",
  group: product.category?.displayName ?? "—",
  price: formatPrice(product.priceCents),
});

const buildProductTable = (products: Product[]): ListRow[] => products.map(formatRow);
```

## Example (invented, Python)

```python
# This example is invented. It is not drawn from any real codebase.
# before — the caller reaches into vendor DTO internals and shapes the row inline,
#          mixing interface-conversion with the caller's own logic (low cohesion).
def build_product_table(products: list[Product]) -> list[dict]:
    rows = []
    for product in products:
        rows.append({
            "Name": product.title or "(untitled)",
            "Group": product.category.display_name if product.category else "—",
            "Price": f"${product.price_cents / 100:,.2f}",
        })
    return rows

# after — Adapter as a module of pure mapper functions: vendor shape -> view-model,
#         isolated from the caller. The caller just calls format_row.
def _format_price(price_cents: int) -> str:
    return f"${price_cents / 100:,.2f}"

def format_row(product: Product) -> ListRow:
    return ListRow(
        name=product.title or "(untitled)",
        group=product.category.display_name if product.category else "—",
        price=_format_price(product.price_cents),
    )

def build_product_table(products: list[Product]) -> list[ListRow]:
    return [format_row(product) for product in products]
```

## Confused with

- **Facade** — defines a *new* simplified interface over a whole subsystem; Adapter makes *one
  existing* interface usable in a different shape.
- **Decorator** — keeps/extends the same interface and composes recursively; Adapter changes the
  interface, no recursion.
- **Proxy** — same interface, controls access; Adapter changes the interface.
- **Bridge** — designed up front to split abstraction/impl; Adapter retrofits existing code.
