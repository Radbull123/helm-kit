# Mediator

- **Family:** Behavioral
- **Canonical reference:** <https://refactoring.guru/design-patterns/mediator>  (fetch live for full detail)

## Intent

Replace a chaotic web of many-to-many dependencies by routing all communication through a central
mediator. Components stop referencing each other directly and know only the mediator; when something
happens, a component tells the mediator, and the mediator decides who else needs to react. It turns an
N×N tangle into N components each pointing at one hub.

## When to apply

A cluster of objects each hold direct references to several siblings and call into them to coordinate —
a form where a dropdown enables a field which enables a submit button, a set of UI widgets that must
stay in sync, or services that ping each other on every state change. The smell is **inappropriate
intimacy / a dependency web**: adding one component means wiring it into every other, and the coupling
makes any piece impossible to test or reuse alone. Mediator centralizes the coordination logic (SRP —
the "who reacts to what" rules live in one place) and lets you add or swap a component without touching
its peers (OCP).

## When NOT to apply (YAGNI)

- **Few components / one-directional flow.** Two or three objects that barely interact don't need a hub
  — a direct call or a plain emitter is clearer. The pattern earns its keep only once the cross-talk is
  genuinely many-to-many.
- **The mediator becomes a God Object.** All the coordination logic funnels into one class, so it grows
  unbounded and turns into the exact tangle you were trying to remove — now hidden inside one file.
  Watch for a `notify`/`switch` that keeps sprouting cases; if the rules cluster into independent
  groups, split into several focused mediators (or step back to an event bus) rather than one omniscient
  hub.

## Idiom note (TS-first)

The GoF `Mediator` interface + `ConcreteMediator` class is often heavier than TS wants. Reach first for
what the platform already gives you: an **`EventEmitter` / event bus**, an **RxJS `Subject`** (when you
want composition, completion, and teardown), or just a **plain coordinating object / closure** that
holds the participants and the rules. Type the traffic with a **string-literal union event type** so a
single `switch` over `event.type` is exhaustively checked (`assertNever` in the default flags an
unhandled case). Structural typing means participants only need to expose the right shape — no shared
base class. Keep the explicit mediator *class* when the coordination carries its own state or lifecycle.

*Python note:* the same shape — a coordinating object plus a `Protocol` for the
participants, or a plain callback registry; the string-union `switch` becomes a `match`/`if` over an
event dataclass.

## Example (invented, before → after)

```typescript
// This example is invented. It is not drawn from any real codebase.
// before — the signup form: each widget references its siblings
//          directly, so the wiring is a mutual web and no widget stands alone.
class CountrySelect {
  constructor(
    private readonly phone: PhoneField,
    private readonly submit: SubmitButton,
  ) {}
  onChange(country: string): void {
    this.phone.setEnabled(country !== "none"); // reaches into a sibling
    this.submit.setEnabled(false);             // ...and another
  }
}

class PhoneField {
  constructor(private readonly submit: SubmitButton) {} // yet another back-reference
  onInput(value: string): void {
    this.submit.setEnabled(value.trim().length > 0);
  }
}

// after — one mediator owns the coordination; widgets only notify it and never
//         each other. Adding a widget touches the mediator, not every sibling.
type SignupFormEvent =
  | { type: "countryChanged"; country: string }
  | { type: "phoneChanged"; value: string };

class SignupFormMediator {
  constructor(
    private readonly phone: PhoneField,
    private readonly submit: SubmitButton,
  ) {}

  notify(event: SignupFormEvent): void {
    switch (event.type) {
      case "countryChanged":
        this.phone.setEnabled(event.country !== "none");
        this.submit.setEnabled(false);
        break;
      case "phoneChanged":
        this.submit.setEnabled(event.value.trim().length > 0);
        break;
    }
  }
}

// each widget now holds only a back-reference to the mediator:
//   onChange(country) { this.mediator.notify({ type: "countryChanged", country }); }
```

## Confused with

- **Observer** — one-way publish/subscribe: the subject fans a change out to listeners and doesn't care
  who they are. Mediator is bidirectional and holds the *coordination logic* — it decides how one
  component's event should change the others, eliminating their mutual references rather than just
  broadcasting.
- **Facade** — offers a single simplified entry point over a subsystem but adds no logic and no two-way
  flow; callers still drive the subsystem. Mediator's participants talk *through* it and it actively
  orchestrates them.
