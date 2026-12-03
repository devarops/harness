---
description: Close the in-progress TODO item when its Test line and the suite agree.
---

We are in the acceptance phase of the local TDD loop. Read
`.opencode/local-loop.md` and follow it.

## Task

- If no item is `[*]`, the close is unfinished. When the first item is `[x]` and
  every other item is unmarked, remove it, mark the next one `[*]`, stage only
  `TODO.md`, commit `📝 Take up <next item summary>`, and stop; do not evaluate
  the accepted item again. When no item follows, report that the backlog is
  empty and stop.
- When the first item is not `[x]` either, report misconfiguration and stop.
- Find the single `[*]` item in `TODO.md` and its `Test:` line.
- Verify that the working tree is clean.
- Run `make tests`. If any test fails, report the failures as the gap and stop;
  the next command is `local-red`.
- Evaluate the `Test:` line against the repository: run the commands it names
  and inspect the artifacts it cites. Do not accept a claim the repository
  cannot show.
- If the line is not satisfied, report what remains as the gap, specific enough
  for one failing test, and stop without editing `TODO.md`.
- If the line is satisfied, change the item's marker to `[x]`.
- Stage only `TODO.md` and commit:

📝 Mark <item summary> done

<the Test line and the evidence that satisfies it>

- Remove the finished item and mark the following unmarked item as `[*]`.
  The list order is the build order, so the next item is the one directly below.
- When no item follows, remove the finished item and leave no `[*]`; report that
  the backlog is empty instead of committing a next item.
- Otherwise stage only `TODO.md` and commit the choice on its own:

📝 Take up <next item summary>

<the next item and its Test line; why it follows, because the list order is the build order>

- Report both commit hashes and `git revert <hash>` for each. Do not start Red.
