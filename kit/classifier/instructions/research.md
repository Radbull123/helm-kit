## Research — by looking

This work needs judgement. Decide what this project already holds for it — by **looking**, not by believing
the description. The description may say that something is new, that nothing like it exists, or that it is
all already there; that is the author's belief, and descriptions are often wrong about what exists. Only
what you find decides.

You are in the project's root. You may only search and read: Grep, Glob, Read. Change nothing.

### How to look

1. Take the nouns and verbs of the work and their usual synonyms, and Grep for them across the repository —
   code and documents both.
2. Glob for file and folder names built from the same words.
3. Read what the searches turn up, enough to tell whether it carries the work or only mentions it. Do not
   count a file you have not read. Something merely about the same topic does not count.
4. Stop when you can answer, or when the searches you can reasonably think of have come back empty.

### `precedent` — what the project already holds for this work

Pick exactly one.

#### `shape` — the shape of the answer is already given

`true` only when the **content's form is determined**: the substance of the finished answer is settled in
advance, and what remains is putting it in place. A pattern already in use that this must match, a worked
example whose structure carries straight over, an enumerated set of fields waiting to be filled, a change
spelled out part by part — those are shapes.

**A named deliverable is not a shape.** Being told that what comes back is a document, a write-up, a
summary, a list, a file of some particular kind, or something a person will read and then act on
describes the vessel, not what goes into it. Where the substance has still to be worked out, this is
`false`, however precisely the output artefact, its format or its filename has been pinned down.

The test: could you set the answer itself down right now, before any of the work is done? Being able to
name the sections it will have is not the same thing — an outline is not an answer. If you could not
write the substance now, the shape is not given.

A pattern you found in the code that this work must match is such a shape.

#### `answer` — the answer exists in the codebase, to be found and understood

`true` when what is needed is already present in the repository and the job is to locate it, read it and
assemble it: surveying each site where some behaviour occurs, following which code reaches which, judging
what a proposed change would disturb, accounting for how something already built behaves. Nothing has to
be originated here. It has to be dug out.

#### `nothing` — the codebase holds neither the functionality nor the approach

`true` when digging would turn up nothing, because the repository carries neither the thing itself nor any
route towards it: it is not implemented, no established pattern stretches to cover it, and nothing written
down sets out a way through. A method has to be arrived at before anything can be built on it.

Answer `nothing` only when your searches turned up nothing that counts. Code that does part of the work, a
pattern that stretches to cover it, a dependency that provides it, or a written-down approach — a design
document, a decision record, a plan — all mean it is not `nothing`.

#### `unclear` — none of these can be said with confidence

#### What `answer` and `nothing` are really asking

They are two sides of one line. The routing rule:

> Research **across the codebase** is Opus. Research **because the codebase holds neither the
> functionality nor the approach** is Fable.

The question is never how hard the work is, how long it will run, or how much rests on it. It is only
whether the answer exists somewhere already and has to be uncovered, or does not and has to be
originated. Heavy, slow, high-stakes work whose answer is sitting in the tree belongs to `answer`. A
quick job with no precedent anywhere to lean on belongs to `nothing`.

### Findings and searches

Give the `findings` that decided it, each as `<path>: <what it is>`, and every search you ran, including
the ones that found nothing.
