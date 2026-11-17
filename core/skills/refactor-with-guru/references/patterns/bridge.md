# Bridge

- **Family:** Structural
- **Canonical reference:** <https://refactoring.guru/design-patterns/bridge>  (fetch live for full detail)

## Intent

Split a class that varies along two independent axes into an *abstraction* hierarchy and an
*implementation* hierarchy that evolve separately, connected by composition. Instead of one subclass
per (axis-A × axis-B) pairing — a combinatorial explosion — the abstraction holds a reference to an
implementor and delegates to it, so N abstractions + M implementations cost N + M classes, not N × M.

## When to apply

A class hierarchy is growing *multiplicatively* because it mixes two orthogonal reasons to change. The
canonical case (invented, for illustration) is a **notification** that varies both by *what it says* (a
welcome notice vs a receipt) and by *how it goes out* (email vs SMS vs push) — every new channel
forces a new subclass for every notice type, and vice versa. SRP: the two axes of change stop sharing one
class. OCP: add a notice *or* a channel without touching the other axis.

## When NOT to apply (YAGNI)

- **Only one axis of variation** → the extra implementor interface and the delegation hop are pure cost.
  Keep the single hierarchy (or a plain function) until a genuine *second* independent axis appears.
- If the two axes aren't actually independent — every pairing needs bespoke glue so nothing composes
  cleanly — Bridge doesn't collapse the explosion and just adds indirection.

## Idiom note (TS-first)

The "bridge" is nothing more than a **constructor-injected field typed to a structural `interface`** that
the abstraction delegates to. The implementor need not `implements` the interface — any object of the
right shape satisfies it structurally, and swapping implementations at runtime is a plain field
reassignment. TypeScript has no multiple inheritance, so **composition is the only natural expression** —
there's no class-based alternative to resist here. Python note: identical shape with a
`typing.Protocol` in place of the structural interface (duck-typed, no explicit base).

## Example (invented, before → after)

```typescript
// This example is invented. It is not drawn from any real codebase.
// before — one class per (notice x channel) pair: N notices x M channels = N*M classes.
//          Adding a channel means adding a subclass under EVERY notice, and vice versa.
class WelcomeNoticeToEmail  { async run() { /* build welcome text + send as email */ } }
class WelcomeNoticeToSms    { async run() { /* build welcome text + send as SMS   */ } }
class ReceiptNoticeToEmail  { async run() { /* build receipt lines + send email   */ } }
class ReceiptNoticeToPush   { async run() { /* build receipt lines + push         */ } }
// WelcomeNoticeToPush, ReceiptNoticeToSms, ... — the grid keeps filling in.

// after — two independent axes. Notice = abstraction, DeliveryChannel = implementation.
interface DeliveryChannel {
  deliver(title: string, lines: string[]): Promise<void>;
}

abstract class Notice {
  // the bridge: constructor-injected implementor, typed to a structural interface.
  constructor(protected readonly channel: DeliveryChannel) {}
  protected abstract build(): { title: string; lines: string[] };
  async publish(): Promise<void> {
    const { title, lines } = this.build();
    await this.channel.deliver(title, lines);
  }
}

class WelcomeNotice extends Notice {
  protected build() { return { title: "Welcome", lines: /* ... */ [] }; }
}
class ReceiptNotice extends Notice {
  protected build() { return { title: "Your receipt", lines: /* ... */ [] }; }
}

// channels — plain objects satisfy the structural interface; no `implements` needed.
const emailChannel: DeliveryChannel = { async deliver(title, lines) { /* send email */ } };
const smsChannel:   DeliveryChannel = { async deliver(title, lines) { /* send SMS   */ } };

// any notice x any channel, composed at the call site — N + M pieces, not N * M.
await new WelcomeNotice(emailChannel).publish();
await new ReceiptNotice(smsChannel).publish();
```

## Confused with

- **Adapter** — retrofits an *existing* incompatible interface after the fact; Bridge is designed up
  front to keep two hierarchies decoupled from the start.
- **Strategy** — identical composition-delegation shape, but Strategy swaps one interchangeable
  *algorithm* along a single axis; Bridge decouples a whole *abstraction hierarchy* from a whole
  *implementation hierarchy* (two dimensions, not one plug-in).
- **State** — same shape again; State's swappable object is the host's *current mode* and transitions
  between sibling states at runtime, whereas Bridge's implementor is a stable platform choice, not a
  self-changing mode.
