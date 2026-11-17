# Facade

- **Family:** Structural
- **Canonical reference:** <https://refactoring.guru/design-patterns/facade>  (fetch live for full detail)

## Intent

Put one simplified interface in front of a complex subsystem. The Facade exposes a few coarse
operations that orchestrate the subsystem's fine-grained parts — hiding init order, dependency wiring,
and lifecycle — so clients depend only on the facade, not on every moving piece. It **adds no new
behavior**: it delegates, it doesn't compute.

## When to apply

A consumer has to know too much about a subsystem to use it: it constructs several collaborators in a
specific order, threads them together, and calls them in the right sequence. That knowledge leaking into
every call site is a coupling smell (the client depends on internals it shouldn't) and a Law-of-Demeter
violation. A facade gives the subsystem a single entry point: the orchestration lives in one place, and
call sites shrink to one call. SRP win — wiring/sequencing is separated from the caller's own logic.

## When NOT to apply (YAGNI)

- **The subsystem is one small class.** If clients already talk to a single object with a clean
  interface, a facade over it is a pointless pass-through layer — use the class directly.
- **God-object leak.** If the facade ends up re-exporting *every* subsystem method one-to-one, it has
  simplified nothing — it's a god-object shell, not a facade. A real facade offers a *narrower* surface
  than the subsystem it fronts.

## Idiom note (TS-first)

In TS the facade is usually **a module, not a class**: an `index.ts` that `export`s a few functions and
re-exports a deliberately narrow surface (a barrel, or an SDK-wrapper module) while keeping the
subsystem's internals unexported. Publish the slim surface with an `interface` / type alias so callers
can't reach past it. Reach for the **facade class** only when the subsystem is stateful or injectable —
you need to hold subsystem instances as fields (and default-inject them in the constructor for testing).
In Python: same split — a module of functions for the stateless case, a class holding subsystem
objects when there's shared state to carry.

## Example (invented, before → after)

```typescript
// This example is invented. It is not drawn from any real codebase.
// before — both commands of a static-site generator know the whole rendering subsystem: load the
//          theme, build the template engine, hash the assets, render every page, write the output,
//          copy the assets last. The two copies have already drifted: only `build` renders strictly.
function buildCommand(srcDir: string, outDir: string): void {
  const theme = loadTheme(path.join(srcDir, "theme"));
  const engine = new TemplateEngine(theme.templates, { strict: true });
  const assets = new AssetHasher(theme.assetDir);
  const writer = new OutputWriter(outDir);
  for (const file of listMarkdown(srcDir)) {
    const page = parseMarkdown(readFileSync(file, "utf8"));
    writer.write(`${page.slug}.html`, engine.render(page.layout, { ...page, asset: assets.urlFor }));
  }
  writer.copyAll(assets.hashedFiles());
}

function previewCommand(srcDir: string, outDir: string): void {
  watch(srcDir, () => {
    // the same body again, copied by hand, without `strict: true`
  });
}

// after — a facade module fronts the subsystem behind one coarse operation; both commands call it,
//         and the strictness difference becomes a visible option instead of a silent drift.
// site/index.ts  (only buildSite and BuildOptions are exported; the engine, hasher and writer are not)
export interface BuildOptions {
  srcDir: string;
  outDir: string;
  strict?: boolean;
}

export function buildSite({ srcDir, outDir, strict = true }: BuildOptions): void {
  const theme = loadTheme(path.join(srcDir, "theme"));
  const engine = new TemplateEngine(theme.templates, { strict });
  const assets = new AssetHasher(theme.assetDir);
  const writer = new OutputWriter(outDir);
  for (const file of listMarkdown(srcDir)) {
    const page = parseMarkdown(readFileSync(file, "utf8"));
    writer.write(`${page.slug}.html`, engine.render(page.layout, { ...page, asset: assets.urlFor }));
  }
  writer.copyAll(assets.hashedFiles());
}

// each command collapses to one call
const buildCommand = (srcDir: string, outDir: string) => buildSite({ srcDir, outDir });
const previewCommand = (srcDir: string, outDir: string) =>
  watch(srcDir, () => buildSite({ srcDir, outDir, strict: false }));
```

The facade is a plain function here because the subsystem holds no state between builds. If preview
mode later needs to keep the parsed theme warm across rebuilds, that is when it becomes a closure or a
class holding the engine — not before.

## Confused with

- **Adapter** — wraps *one* existing object to make its interface usable in a different shape; Facade
  fronts a *whole subsystem* with a brand-new, simpler interface.
- **Mediator** — centralizes *bidirectional* communication between peers and adds coordination logic;
  Facade is one-directional and behaviorless — it only delegates downward into the subsystem.
- **Proxy** — keeps the *same* interface as its subject and controls access to it; Facade deliberately
  changes the interface to a simpler one.
