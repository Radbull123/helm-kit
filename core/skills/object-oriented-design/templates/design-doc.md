<!--
  Object-oriented design doc template (object-oriented-design).
  Copy this, fill every section, and write it to:
    <RUN_DIR>/<work_id | slug>/architecture/design-<short>.md
  HARD GATES:
   - <RUN_DIR> only (Gate 1). By default that is a local working artifact outside any tracked repo (or a
     worktree of one); it is in-repo only where this project's profile names an in-repo <RUN_DIR>, or
     where the project's own instructions name a git-ignored folder for working documents.
   - Every diagram slot below is mandatory where it applies — no prose-only architecture doc.
  Delete the parenthetical guidance as you fill each section.
-->

# Object design — <short title>

- **Designing:** <feature / subsystem / cross-service flow — name the boundary>
- **Target:** <greenfield | redesign of existing code>
- **Work id / slug:** <Helm feature id, ticket id, or kebab-slug>
- **Date:** <YYYY-MM-DD>
- **Upstream inputs:** <what's already decided — brainstorm outcome, CONTEXT.md terms relied on>
- **Behavior invariants (redesign only):** <the current behavior the migration must preserve — the
  contract `helm:refactor-with-guru` will hold green during the test-gated migration. Omit for greenfield.>

## 1. Objects & responsibilities

(One row per candidate object. The responsibility must contain no "and" — if it does, split the object.)

| Object | Responsibility (one job) | Knows / holds | Collaborates with |
|--------|--------------------------|---------------|-------------------|
| <Name> | <the single thing it's responsible for> | <key state> | <other objects> |

## 2. Structure — class diagram

(Mandatory. Relationship arrows: `-->` association, `o--` aggregation, `*--` composition, `<|--`
inheritance, `..|>` realizes-interface. Justify any inheritance arrow in the notes below.)

```mermaid
classDiagram
    class ExampleObject {
        +attribute type
        +operation() ReturnType
    }
    %% replace with your objects; relationship edges: --> o-- *-- <|-- ..|>
```

- **Relationship notes:** <why each non-trivial edge is that type; why any inheritance is behavior-honest>

## 3. Behavior — sequence diagram(s)

(Mandatory, one per key flow. If a flow can't be drawn cleanly, the responsibilities in §1 are wrong.)

```mermaid
sequenceDiagram
    participant A as ObjectA
    participant B as ObjectB
    A->>B: message()
    B-->>A: result
    %% replace with the ordered messages for one real flow
```

## 4. Lifecycle — state diagram(s)

(Include for each object with a non-trivial lifecycle; omit the section only if nothing is stateful.)

```mermaid
stateDiagram-v2
    [*] --> Initial
    Initial --> Final: event
    Final --> [*]
    %% replace with this object's real states and transitions
```

## 5. Catalog check (design intent)

- **SOLID walk:** <SRP/OCP/LSP/ISP/DIP against the model — what holds, what's at risk. Cite the guru
  solid.md tell for any concern.>
- **Patterns chosen:** <pattern → the design-intent need that justifies it. None is a valid answer.>
- **Rejected alternatives:** <pattern/structure considered → one-line why rejected (YAGNI / idiom).>
- **Idiom check:** <where the model implies code, does it want a class or a lighter idiom in the
  target's language? For example, TypeScript: function / `Record` / discriminated union / structural
  type; Python: function / `Protocol` / dict. See `typescript-idioms.md` / `pythonic-idioms.md`.>

## 6. Anti-pattern check

(God Object / Object Orgy / Lava Flow / Spaghetti — see references/anti-patterns.md.)

- [ ] No God Object (no box owns most responsibilities)
- [ ] No Object Orgy (ownership boundaries are clear)
- [ ] No Lava Flow / Speculative Generality (every abstraction has a current user)
- [ ] Each key flow's sequence diagram draws cleanly
- **Notes:** <any hit and how it was resolved, or why it's explicitly accepted>

## 7. Handoff

- **Implementation plan →** <the planning skill / `superpowers:writing-plans` — link the plan once created>
- **Structure upkeep →** `helm:refactor-with-guru` (once code exists; shares this skill's catalog)
- **Decisions/terms →** <`domain-modeling` if an ADR or new ubiquitous term came out of this — that one
  may write in-repo; this doc goes only where Gate 1 says>
