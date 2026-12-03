---
description: Pin a thorn that already holds so the gate can pass the gold test.
---

We are in the Pin phase of the local TDD loop. Read `.opencode/local-loop.md`
and follow it.

Run this phase only straight after `local-fail` rejected a gold test because an
uncovered thorn remains whose behavior already holds. That thorn cannot be made
red, so no Red test can show it.

## Task

- Find the single `[*]` item and its `Test:` line.
- Do not trust the caller or the pin marker. Re-derive the thorn from the
  `Test:` line and probe the behavior yourself; a marker says only that a claim
  was made, never that it holds.
- If the tree holds the rejected, uncommitted test, discard it with
  `git restore .`. If anything else is modified, list it and stop.
- Run `make tests` and confirm that all tests pass. Any failure: report and
  stop.
- Name the thorn the rejection cited and the clause of the `Test:` line it
  belongs to. When the line names no such thorn, report and stop; this phase
  does not invent scope.
- Probe the behavior before writing anything, and show that the code already
  does what the thorn describes. If the probe fails, the thorn is falsifiable:
  leave the tree untouched and report that it belongs to `local-red`.
- Write exactly one test that pins the thorn: one assertion, minimal setup, no
  extra structure. Put it under `tests/`.
- Do not modify production code, an existing test, `TODO.md`, or `.opencode/`.
- Run `make tests` and confirm that every test passes, the new one included. A
  failure: undo with `git restore .` and stop.
- Stage only the new test, and commit:

📌🧪 <the thorn in one phrase>

<the item and its Test line; the thorn and why it cannot be red; the evidence that the behavior already holds; what the gold test still owes; confirmation that every test passes>

- Report the commit hash and `git revert <hash>`. Do not start Red; the next
  command is `local-red` for the gold test.
