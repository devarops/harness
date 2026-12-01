# Plan: harness as an ATDD/TDD orchestrator for qed repositories

Status: agreed design for the Python implementation. The prompts in `~/.config/opencode/commands/` are fixed; harness adapts to them.

## What harness is

Harness develops application repositories that follow the qed acceptance standard. It is not an application repository:

- Harness does not carry `specs/*.spec.toml`.
- Harness does not follow the qed standard itself.
- The standard describes harness's input.
- Harness's own tests remain ordinary Python tests.

Harness runs on the host, invokes `pi` prompts in separate sessions, and commits the activation that `atdd-acceptance` leaves uncommitted. The specs and the git history are the state; harness keeps no task state.

## The input contract

A conforming target repository provides:

- One or more top-level `specs/*.spec.toml`, owned by humans.
- An `AGENTS.md` with a public-interface heading or label that declares one interface.
- Acceptance tests written through that interface.
- A running development container named `<repo>_dev` with qed and the test tools, where `make verify` runs the acceptance suite, `make tests` runs the unit suite, and `make mutants` runs the mutation tool and its results command. `make mutants` exits zero when the run completed, with or without survivors, and nonzero when the run could not start, including a red baseline. It honors an optional `EXCLUDE` make variable, a space-separated list of pytest nodes, by deselecting each node. The mutation baseline keeps the acceptance suite; the exclusion removes only the listed tests. The recipe expands the list with `$(foreach node,$(EXCLUDE),--deselect $(node))`.
- `make score COMMIT=<sha> FILES="<path> <path>"` runs the scoring tool in the container and prints `<score>N</score>`, the number of maintainability weaknesses in those files at that commit. The tool is a separate repository, installed in the development image as the target installs pytest, mutmut, and the formatters; harness neither ships it nor implements its language rules. A listed path absent at that commit is skipped. The command exits nonzero when it cannot score.
- The target's test command ignores the mutation tool's working copy, such as `pytest --ignore=mutants`.
- Every acceptance test is named by a criterion's verify command, and a skipped criterion has no failing test, so qed's failed criteria are the complete set of failing acceptance tests.
- The prompt files in `~/.config/opencode/commands/`, used unchanged.
- Tests under `tests/` (pytest or testthat) or `spec/` (ShellSpec), and fixtures under `tests/data/`; everything outside those paths is production, except `specs/` and `AGENTS.md`.
- A clean working tree, and a `.gitignore` that ignores `harness.log`.

Harness requires `pi` on the host and `qed` in the development container.

## Public interface

```text
harness tdd [--max-passes N] [--model MODEL]
```

`harness tdd` runs the loop against the repository in the current directory. A pass is one outer-loop iteration: one `atdd-acceptance` run plus its route. The default pass limit is 10; exhausting it prints a DONE line and exits nonzero.

The same input sizes the refactor loop and, across the run, the survivor streak. The streak counts consecutive unit cycles that the mutation suite rejected; a clean run resets it. The refactor loop resets its attempts for every cycle. `--model` is optional: when omitted, `pi` uses its configured model; when given, harness passes `--models` to `pi`.

Two later commands are planned, and neither is designed yet. Both follow the same CLI pattern and call one primary module.

- `harness mutate` hunts all the mutants, one by one, in an automated loop.
- `harness refactor` runs the scored refactor loop on the current tree.

## The two loops

Harness runs the ATDD outer loop and the TDD inner loop. The outer loop decides what to build; the inner loop builds it one failing unit test at a time.

Before the first pass, a startup gate runs `make verify` once. A failure aborts the run; a pass starts the outer loop. The static preflight runs before the gate. After that, the only full make verify runs at the start of each inner iteration; the mutation gate captures qed and runs the mutation suite with every failed criterion excluded.

### Outer loop

1. `atdd-acceptance` runs in a fresh `pi` session. It emits `<promise>COMPLETE</promise>` when no criterion remains skipped, and that marker ends the run successfully. Otherwise it removes one `skip` line from one `specs/*.spec.toml`, activating that criterion.
2. Harness captures qed, refuses more than one failing unskipped criterion, and commits the removed line. If the activated criterion passes, acceptance runs again. If it fails, harness runs `atdd-red` and refuses a red commit that adds production.
3. After `atdd-red`, the inner loop runs. It verifies before any unit prompt; a pass returns to acceptance, and a failure starts a unit cycle.

### Inner loop

One inner cycle runs three prompts, then the mutation gate, then, only after a clean gate, the scored refactor loop:

1. `afk-red` leaves one failing unit test uncommitted; harness refuses production changes.
2. `afk-fail` commits the test; harness refuses a commit that adds production.
3. `afk-green` commits the production change; harness refuses a commit that adds a test.

After `afk-green`, harness runs the mutation gate:

- It records HEAD before `afk-red` as the cycle base, so the reset restores the state the cycle started from.
- It captures qed. If the active criterion failed, it collects the pytest node of every failed criterion, deduplicates them, and passes them to `make mutants` as one space-separated `EXCLUDE` value. If the active criterion passed and any criterion failed, it aborts and names every failing criterion, because a green active criterion requires every criterion to be green. If every criterion passed, it passes no exclusion.
- Otherwise, it runs `make mutants` in the container. On a nonzero exit, harness logs the full output, distinguishes a red baseline, reported when the output contains `Failed to run clean test`, from a tool failure, and stops the run.
- It reads the `mutmut results` lines that `make mutants` prints and counts the mutants marked survived. Timeouts do not count.
- A clean run resets the streak to zero and starts the refactor loop.
- With survivors, harness announces the streak, runs a hard reset to the cycle base, and cleans the tree. The `afk-fail` and `afk-green` commits disappear; the activation and the acceptance test stay. The reset removes whatever those two steps committed, including when a step committed nothing.
- After the reset, harness recaptures qed and recomputes the exclusion set, because the reset restores the pre-cycle state and more criteria may be red. It runs `make mutants` with the new set. A nonzero exit or a surviving mutant aborts the run, because the undo did not restore a clean baseline.
- A clean recheck increments the streak. At the limit the run stops with an error. Otherwise the next cycle starts at `afk-red`, without a verify, because the reset restored a state where the criterion already failed.
- The exclusion is pytest-only. A failed criterion whose verify command has no pytest node aborts the run with an unsupported-exclusion error.

A clean gate starts the scored refactor loop:

- `afk-refactor` runs. A run that commits nothing ends the loop.
- The touched files are the paths from the pre-refactor commit to the new one.
- Harness scores each side once, running `make score COMMIT=<sha> FILES="<paths>"` in the container for the pre-refactor commit and again for the new commit. The scorer is deterministic: a second call on the same commit and files returns the same count, so no median is needed.
- Each call prints `<score>N</score>`, the number of maintainability weaknesses in those files at that commit, where fewer is better.
- A nonzero exit or an output without a score is a tool failure and aborts the run; a deterministic scorer that cannot score is not a measurement miss.
- A lower after score keeps the refactor and starts another attempt. An equal score keeps it and ends the loop. A higher score resets one commit, checks that the tree is clean, and ends the loop.
- The loop also ends at the pass limit, keeping the last improvement.

After the refactor loop, harness runs `make tests`; a failure aborts. The next iteration verifies: a pass returns to acceptance, and a failure runs another cycle.

The first verification follows `atdd-red`, so a criterion the red satisfied returns without a unit cycle. An inner cycle starts when the verification at the start of an inner iteration fails, and the loop ends when that verification passes, so acceptance never sees a failing active criterion. A rejected cycle restarts at `afk-red`, because its reset restores the state where the criterion failed.

## Routing

Harness captures `docker exec <repo>_dev qed verify specs --json` and maps the report onto the specs:

- qed names each spec and lists its criteria in TOML order. Harness maps specs by `name` and pairs criteria by index after checking that the counts and descriptions agree.
- Duplicate names, names qed reports without a top-level file, and criteria counts that disagree abort the run.
- More than one failing unskipped criterion aborts the run and names them, because `atdd-red` validates a single new failure.
- The activated criterion is the one whose skip left. Harness reads its result from the capture: a pass returns to acceptance, and a failure runs `atdd-red`.
- Exit code 1 is a verification result; exit code 2 aborts.

After each capture, a spec is open when any of its criteria is skipped or failed. Several specs may be open, and the acceptance prompt activates one skip from them by dependency and risk.

The mutation gate captures the same report. A failed criterion supplies the pytest node from its verify command, and every failed criterion joins the exclusion set.

## Commit responsibilities

| Phase | Durable effect | Harness check |
| --- | --- | --- |
| `atdd-acceptance` | one `skip` removal in one spec | one changed spec path with one removed skip line; harness commits it |
| `atdd-red` | zero or one commit: acceptance test and fixtures | the commit adds no production |
| `afk-red` | an uncommitted unit test and fixtures | the working tree changes no production |
| `afk-fail` | one commit: the unit test and fixtures | the commit adds no production |
| `afk-green` | one commit: production | the last commit adds no test |
| `afk-refactor` | zero or one commit: production and tests | the commit adds no fixture; a higher score resets it |

The mutation gate owns no prompt and no commit. On survivors it resets to the cycle base and cleans the tree, so the rejected cycle leaves no trace.

Tests are paths under `tests/` or `spec/`; fixtures are paths under `tests/data/`, which take precedence over the test path; everything else is production. `specs/` and `AGENTS.md` are always protected.

The harness commits the activation before it runs the acceptance red. It takes the criterion from the diff, not from the prose. The subject uses the criterion's first sentence, normalized to one line and kept under 72 characters; the body is the captured activation report.

## State and artifacts

- Harness keeps no task state.
- It captures qed JSON in memory for the capture; no transient file is written.
- The survivor streak lives in memory for the run; a new run starts it at zero.
- `harness.log` at the target root is the run log. The target `.gitignore` must ignore it, and preflight aborts otherwise. Harness appends to it.
- The mutation tool's caches stay out of the tree; the target's test command ignores its working copy, a `make mutants` run leaves the working tree clean, and the gate's clean leaves the ignored log.
- The specs' `skip` fields are the only durable scheduler state.
- Git history is the task history. The prompts write commit messages that carry context between sessions.

Every prompt appends one deterministic line and then its output to `harness.log`; the refactor loop adds the two weakness-count lines. Every line prints and is logged. The lines are `=== Acceptance cycle 4 of 10 ===`, `=== ATDD Red ===`, `--- TDD cycle 2 (ATDD 4/10) ---`, `--- TDD Red ---`, `--- TDD Fail ---`, `--- TDD Green ---`, `--- TDD Refactor 3 of 10 ---`, `--- TDD Mutants survived 2 of 10 ---`, `--- TDD Weakness count before 4 ---`, and `--- TDD Weakness count after 2 ---`. A counter line announces each change of its counter and also serves as that prompt's line. The style follows the loop: heavy for ATDD and light for TDD.

## Protected input

- Harness never edits the specs except the `skip` field that `atdd-acceptance` removes.
- Harness never edits `AGENTS.md`.
- Harness never edits acceptance tests; `atdd-red` owns their creation, and `afk-refactor` may refactor test code.
- After an activation, harness checks that one spec changed and that exactly one `skip` line left.

## Prompt contract

The prompts live in `~/.config/opencode/commands/` and are read at runtime:

- `atdd-acceptance.md`
- `atdd-red.md`
- `afk-red.md`
- `afk-fail.md`
- `afk-green.md`
- `afk-refactor.md`

The prompts are used unchanged. Harness invokes `pi [--models MODEL] --no-session --print` for each prompt. The prompts do not share a session. Commit messages carry the context. Harness aborts on an `<error>FAIL` marker or a non-zero `pi` exit, and detects the `<promise>COMPLETE</promise>` marker. The prompts' reports stay prose: harness uses them as log and commit bodies, never for routing.

## Python modules

`harness/cli.py` parses options and calls `harness/tdd.py`. The primary module imports the shared modules; `cli.py` does not.

- `tdd.py`: the loop, the gates, the path checks, preflight, the pass limit, the mutation gate, and the scored refactor loop.
- `prompts.py`: run a prompt, capture output, detect the failure and completion markers.
- `scoring.py`: run `make score` for a commit and a file list, extract the `<score>` marker, and return the count.
- `docker.py`: run commands in `<repo>_dev`.
- `qed.py`: run `qed verify specs --json`, parse it, and map specs by name and criteria by index.
- `spec.py`: read the top-level TOML specs and their criteria; reject duplicate names and malformed criteria.
- `git.py`: clean tree, status, working-tree and commit diffs, commits, reset, and HEAD.
- `commit.py`: build the activation message.
- `log.py`: append to `harness.log`.

## Preflight

Before the first pass, harness checks:

- At least one top-level `specs/*.spec.toml` exists.
- `AGENTS.md` declares the public interface.
- The target `.gitignore` names `harness.log`.
- `make --dry-run mutants` and `make --dry-run score` succeed in the container.
- Then `make mutants` exits zero and reports no surviving mutant in its results.
- The working tree is clean.

The container is inspected when a command first runs, and `pi` is required on the host.

## Why not `qed run`

qed's worker loop already runs a worker, verifies, and feeds failures back. Harness adds what qed does not:

- the ATDD outer loop and the TDD inner loop;
- the acceptance-test red that precedes the unit cycle;
- the mutation gate after the green commit;
- commit granularity per phase;
- context transfer through commit messages;
- the harness-owned activation commit;
- repository-level preflight and logging.

That structure is harness's reason to exist.

## Tests

`tests/test_cli.py` covers the public CLI, including `--max-passes` and `--model`. `tests/test_spec.py` covers spec discovery, duplicate names, criteria parsing, and the rejection of malformed criteria. The remaining unit tests cover:

- the capture: the single-failure limit;
- qed JSON parsing, name mapping, and criteria-count checks;
- prompt invocation and the failure and completion markers;
- git status, working-tree and commit diffs, commits, reset, and activation commits;
- the path checks for each phase;
- the startup gate, the post-activation criterion check, the first inner verification, the cycle's tests gate, and the repeat until verification passes;
- the score protocol: one `make score` call per side, `<score>` extraction, and a tool failure aborting the run;
- the scored refactor loop: the three score outcomes and the pass limit;
- the mutation gate: the qed capture, the exclusion of every failed criterion, the refusal when the active criterion is green and another fails, the non-pytest refusal, the results parsing, timeouts ignored, a red baseline and a tool failure, a clean run, a survivor reset, the recheck with a recomputed set, and the streak limit;
- the preflight for the mutants and score dry runs, the mutants real run, and the log lines.

Loop tests use a fake `pi` and a fake development container. They do not require Docker. Loop tests assert which prompts ran and in what order, and the scores only where the score is the behavior under test.
