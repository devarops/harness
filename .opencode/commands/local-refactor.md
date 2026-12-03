---
description: Apply one behavior-preserving refactoring and commit it.
---

We are in the Refactor phase of the local TDD loop. Read
`.opencode/local-loop.md` and every reference in
`~/.config/opencode/refactor-references.md`.

## Task

- Verify that the working tree is clean.
- Run `make tests` and confirm that all tests pass. Any failure: report and
  stop.
- Read the full text of the last few commit messages.
- Identify safe, behavior-preserving refactorings. Name each with a name from
  Fowler's catalog; state its motivation, improvement, and trade-offs.
- Apply only the single most important one.
- Run `make tests`. If any test fails, undo with `git restore .` and stop; do
  not patch the refactoring.
- Stage only the refactored files, and commit:

♻️🧪 <catalog name>

<rationale; improvement; how behavior is preserved; trade-offs; the lesson>

- Show `git diff HEAD~1` and offer to undo the commit.

## Change Risk Anti-Patterns (CRAP)

CRAP scores how risky a function is to change:

    complexity ^ 2 * (1 - coverage) ^ 2 + complexity

Branches without coverage dominate it, so a long, thinly tested function scores
high even when the suite passes, and a short, fully covered function scores
barely above its complexity.

Try to lower the score. Splitting a large, partly covered function is the usual
way down; a rename or a move leaves the score unchanged, so choose it only when
nothing larger is available. Raising either the largest score or the mean over
the package is worse than no refactoring at all, so a candidate that does is
not the most important one. A function above 8 is the first target.
