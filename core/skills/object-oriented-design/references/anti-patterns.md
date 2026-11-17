# Design anti-patterns — the smells, one phase earlier

Used in **step 6 (Anti-pattern check)**. These are the classic *design-time* failures. Each is the same
defect as a `helm:refactor-with-guru` code smell — but catching it on the diagram, before code exists, is far
cheaper than refactoring it out of a shipped system. When you spot one, the fix is usually to redistribute
responsibilities (step 2) or change a relationship type (step 3) *now*.

The pop names ("this is a God Object") are useful because people reach for them in conversation — this
table lets the design router recognize them and point at the real catalog entry in the guru skill's
`references/index.md`.

| Design anti-pattern | What it looks like on the model | Guru code smell | Design-time fix |
|---------------------|----------------------------------|-----------------|-----------------|
| **God Object** | one class holding most of the responsibilities and knowing about everything | **Large Class** (+ Divergent Change) | split by responsibility (step 2); each object gets one reason to change (SRP) |
| **Object Orgy** | objects reaching into each other's internals; no clear ownership boundaries | **Inappropriate Intimacy** (+ Feature Envy) | tighten the relationships (step 3): narrow the interface, make one object own the data and expose behavior, not fields |
| **Lava Flow** | speculative classes/interfaces kept "in case we need them"; abstraction with no current user | **Speculative Generality** (+ Dead Code) | delete it from the design — YAGNI. An abstraction needs a *concrete* current need, not a hypothetical one |
| **Spaghetti** | no discernible collaboration flow; the sequence diagram can't be drawn cleanly | tangled control flow (**Long Method** / Switch Statements once coded) | if you can't draw the sequence diagram, the responsibilities are wrong — go back to step 2 |

## The two design-time cautions (same honesty rules as the guru skill)

1. **A checklist is a detector, not a quota.** You're not trying to eliminate every theoretical
   anti-pattern — you're naming a *concrete* structural pain in *this* model. If the model is clean, ship
   it; inventing structure to look "designed" is itself the Lava Flow / Speculative Generality failure.
2. **Over-engineering and under-foresight are both failures.** The article names both: too much
   abstraction for imagined futures *and* too little structure to absorb likely change. The balance point
   is "structure the change the requirements actually imply, nothing more". When unsure, under-abstract —
   `helm:refactor-with-guru` can add structure later against real code; removing speculative structure is harder.

## Why catch these at design time

Every row above is something the `helm:refactor-with-guru` skill can fix in code — but only after it's shipped,
been depended on, and grown a test suite you must preserve. A God Object spotted as a too-busy box on a
class diagram costs one conversation to split. The same God Object spotted after six months costs a
test-gated, incremental Extract Class campaign. The whole point of the design phase is to move these
catches left.
