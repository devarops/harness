"""The harness TDD entry point."""

import itertools
import re
import sys
import threading
from collections import deque
from contextlib import contextmanager, nullcontext
from operator import attrgetter, itemgetter
from pathlib import Path

from harness import commit, docker, git, log, prompts, qed, scoring
from harness.spec import import_specs, is_spec_present

_SPEC_DIR = "specs/"
_TEST_DIRS = ("tests/", "spec/")
_FIXTURE_DIR = "tests/data/"
_AGENTS_FILE = "AGENTS.md"
_GITIGNORE = ".gitignore"
_INTERFACE_PHRASE = "public interface"
_PROMPT_DIR = Path.home() / ".config" / "opencode" / "commands"
_CONTAINER_SUFFIX = "_dev"
_SHELL = ("sh", "-c")
_MAKE = "make"
_INITIAL_FRAME = "|"
_SPINNING_FRAMES = "/-\\"
_FRAME_INTERVAL = 0.2
_ACCEPTANCE_PROMPT = "atdd-acceptance.md"
_ACCEPTANCE_RED_PROMPT = "atdd-red.md"
_RED_PROMPT = "afk-red.md"
_FAIL_PROMPT = "afk-fail.md"
_GREEN_PROMPT = "afk-green.md"
_REFACTOR_PROMPT = "afk-refactor.md"
_SCORE_PROMPT = "afk-score.md"
_BEFORE_COUNTS = "score-before.txt"
_AFTER_COUNTS = "score-after.txt"
_SURVIVED = ": survived"
_CLEAN_TEST_MARKER = "Failed to run clean test"
_CRITERION_START = "[[criteria]]"
_SKIP_FIELD = "skip"
_HUNK_HEADER = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
_PYTEST_NODE = re.compile(r"\S*::\S*")
_REMOVED_LINE = re.compile("^-")


def tdd(max_passes: int = 10, model=None) -> None:
    """Run the ATDD/TDD loop against the current repository."""
    root = Path.cwd()
    _preflight(root)
    _startup_gate(root)
    _refuse_when(
        not any(
            map(
                lambda pass_number: _run_pass(
                    root, max_passes, pass_number, model
                ),
                range(1, max_passes + 1),
            )
        ),
        f"≡≡≡ DONE: {_count_with_noun(max_passes, 'acceptance cycle')} completed. ≡≡≡",
    )


def _preflight(root: Path) -> None:
    """Refuse a target that cannot run."""
    _check_target_inputs(root)
    _check_mutation_suite(root)
    _check_score_suite(root)
    _check_working_tree(root)


def _check_target_inputs(root: Path) -> None:
    """Refuse a target whose inputs cannot support the loop."""
    _check_spec_present(root)
    _check_interface(root)
    _check_gitignore(root)
    _check_score_prompt()


def _check_spec_present(root: Path) -> None:
    """Refuse a target without a top-level spec."""
    _refuse_when(
        not is_spec_present(root),
        "Error: no specs/*.spec.toml found at the repository root.",
    )


def _check_interface(root: Path) -> None:
    """Refuse a target whose AGENTS.md does not name its public interface."""
    _refuse_when(
        not _declares_interface(root),
        f"Error: {_AGENTS_FILE} must declare the {_INTERFACE_PHRASE}.",
    )


def _check_score_prompt() -> None:
    """Refuse a target without the score prompt."""
    _refuse_when(
        not _prompt_exists(_SCORE_PROMPT),
        "Error: the score prompt is missing.",
    )


def _check_gitignore(root: Path) -> None:
    """Refuse a gitignore that does not hide the loop's files."""
    gitignore = _gitignore(root)
    _refuse_when(
        not _contains_all(gitignore, log.LOG_NAME),
        f"Error: {_GITIGNORE} must ignore {log.LOG_NAME}.",
    )
    _refuse_when(
        not _contains_all(gitignore, _BEFORE_COUNTS, _AFTER_COUNTS),
        f"Error: {_GITIGNORE} must ignore the score count files.",
    )


def _check_mutation_suite(root: Path) -> None:
    """Refuse a target whose mutation suite cannot judge mutants."""
    container = _container(root)
    _refuse_when(
        not _make_passes(container, "--dry-run", "mutants"),
        "Error: the mutants target is missing.",
    )
    _refuse_when(
        not _mutation_clean(container),
        "Error: mutants survive before the first pass.",
    )


def _check_score_suite(root: Path) -> None:
    """Refuse a target whose score target cannot run."""
    _refuse_when(
        not _make_passes(_container(root), "--dry-run", "score"),
        "Error: the score target is missing.",
    )


def _check_working_tree(root: Path) -> None:
    """Refuse a target whose working tree is not clean."""
    _refuse_when(
        git.changed_paths(root),
        "Error: the working tree is not clean.",
    )


def _startup_gate(root: Path) -> None:
    """Refuse a run whose verification fails before the first pass."""
    _refuse_when(
        not _make_passes(_container(root), "verify"),
        "Error: make verify fails before the first pass.",
    )


def _run_pass(root: Path, max_passes: int, pass_number: int, model) -> bool:
    """Run acceptance once and refuse a double failure."""
    container = _container(root)
    result = _acceptance(root, max_passes, pass_number, model)
    criterion = {
        True: lambda: None,
        False: lambda: _activation(root, container, result.output),
    }[result.complete]()
    deque(
        map(
            lambda found: (
                _acceptance_red(root, model),
                _inner_loop(
                    root, container, max_passes, pass_number, model, found
                ),
            ),
            filter(lambda found: found is not None, [criterion]),
        ),
        maxlen=0,
    )
    return result.complete


def _acceptance(
    root: Path, max_passes: int, pass_number: int, model
) -> prompts.PromptResult:
    """Run the acceptance prompt and return its result."""
    return _run_prompt(
        root,
        f"=== Acceptance cycle {pass_number} of {max_passes} ===",
        _ACCEPTANCE_PROMPT,
        model,
    )


def _activation(root: Path, container: str, output: str):
    """Commit the activation and return the criterion, or None when it passes."""
    report = qed.verify(container, import_specs(root))
    _refuse_when(
        len(report.failed) > 1,
        "Error: more than one unskipped criterion fails.",
    )
    spec, criterion = _commit_activation(root, output)
    outcomes = {True: None, False: criterion}
    return outcomes[report.passed(spec, criterion)]


def _acceptance_red(root: Path, model) -> None:
    """Run the acceptance red and refuse a production commit."""
    _run_prompt_without_production(
        root,
        "=== ATDD Red ===",
        _ACCEPTANCE_RED_PROMPT,
        model,
        "Error: the acceptance red committed production.",
    )


def _run_prompt_without_production(
    root: Path, header: str, name: str, model, message: str
) -> None:
    """Run a prompt and refuse a commit of production."""
    head = git.head(root)
    _run_prompt(root, header, name, model)
    _refuse_when(_added_production(root, head), message)


def _run_make(container: str, target: str, *arguments):
    """Run a make target with arguments and return the completed process."""
    command = [_MAKE, target, *arguments]
    return docker.run(container, command, docker.WORKDIR)


def _make_passes(container: str, *arguments) -> bool:
    """Return whether a make invocation exits zero."""
    return _run_make(container, *arguments).returncode == 0


def _required_pytest_node(command: str):
    """Return the pytest node of a command, or abort when it has none."""
    node = _pytest_node(command)
    _refuse_when(
        node is None,
        "Error: unsupported acceptance runner for the mutation exclusion.",
    )
    return node


def _pytest_node(command: str):
    """Return the first pytest node in a command, or None when it has none."""
    return next(iter(_PYTEST_NODE.findall(command)), None)


def _command_fails(container: str, command: str) -> bool:
    """Return whether a shell command fails in the container."""
    return docker.run(container, [*_SHELL, command], docker.WORKDIR).returncode != 0


def _criterion_nodes(criteria) -> list:
    """Return the pytest node of each criterion, without repeats."""
    required_nodes = map(
        _required_pytest_node, map(attrgetter("verify"), criteria)
    )
    return list(dict.fromkeys(required_nodes))


def _failing_criterion_nodes(container: str, criterion) -> list:
    """Return the node of a criterion whose verify fails, or no nodes."""
    outcomes = {
        False: lambda: [],
        True: lambda: _criterion_nodes([criterion]),
    }
    return outcomes[_command_fails(container, criterion.verify)]()


def _excluded_nodes(report) -> list:
    """Return the node of every failed criterion, without repeats."""
    return _criterion_nodes(report.failed_criteria)


def _criterion_passed(report, criterion) -> bool:
    """Return whether the report shows the criterion as passed."""
    matching_specs = filter(
        lambda spec: criterion in spec.criteria, report.specs.values()
    )
    return any(map(lambda spec: report.passed(spec, criterion), matching_specs))


def _is_survivor_line(line: str) -> bool:
    """Return whether a result line reports a surviving mutant."""
    return line.rstrip().endswith(_SURVIVED)


def _survivor_count(output: str) -> int:
    """Return how many result lines report a surviving mutant."""
    return sum(map(_is_survivor_line, output.splitlines()))


def _excluded_mutation_variables(nodes) -> list:
    """Return the make variables that exclude the nodes from a mutation run."""
    return [f"EXCLUDE={' '.join(nodes)}"] * bool(nodes)


def _mutation_scope(excluded_nodes, active_nodes) -> list:
    """Return the make variables that exclude nodes and activate others."""
    return _excluded_mutation_variables(excluded_nodes) + list(
        map("ACTIVE={}".format, active_nodes)
    )


def _mutation_output(container: str, variables=()) -> str:
    """Return the mutation results, or abort when the suite cannot start."""
    completed = _run_make(container, "mutants", *variables)
    failed = completed.returncode != 0
    messages = {
        (True, True): "Error: red baseline: the mutation suite failed to run clean test.",
        (True, False): "Error: tool failure: the mutation suite could not start.",
    }
    _refuse_when(
        failed,
        messages.get((failed, _CLEAN_TEST_MARKER in completed.stdout), ""),
    )
    return completed.stdout


def _mutation_clean(container: str, variables=()) -> bool:
    """Return whether make mutants with the variables reports no survivor."""
    return _survivor_count(_mutation_output(container, variables)) == 0


def _inner_loop(
    root: Path, container: str, max_passes: int, pass_number: int, model, criterion
) -> None:
    """Run inner cycles until the tests and the verification pass."""
    gated = itertools.takewhile(
        lambda _: not _make_passes(container, "verify"),
        itertools.repeat(None),
    )
    cycles = itertools.accumulate(
        gated,
        lambda cycle, _: _run_until_kept(
            root, max_passes, pass_number, model, cycle, criterion
        ),
        initial=0,
    )
    deque(
        map(
            lambda _: _check_tests(container),
            itertools.islice(cycles, 1, None),
        ),
        maxlen=0,
    )


def _check_tests(container: str) -> None:
    """Abort when the tests fail after an inner cycle."""
    _refuse_when(
        not _make_passes(container, "tests"),
        "Error: make tests fails after the refactor.",
    )


def _run_until_kept(
    root: Path, max_passes: int, pass_number: int, model, cycle: int, criterion
) -> int:
    """Run cycles until the gate keeps one and return its number."""
    states = itertools.accumulate(
        itertools.count(cycle + 1),
        lambda state, current: (
            current,
            _run_cycle(
                root, max_passes, pass_number, model, current, state[1], criterion
            ),
        ),
        initial=(cycle, 0),
    )
    kept = next(
        itertools.dropwhile(
            lambda state: state[1],
            itertools.islice(states, 1, None),
        )
    )
    return kept[0]


def _run_cycle(
    root: Path,
    max_passes: int,
    pass_number: int,
    model,
    cycle: int,
    streak: int,
    criterion,
) -> int:
    """Run one inner cycle and return the streak, or zero when it is kept."""
    cycle_base = git.head(root)
    _announce(root, f"--- TDD cycle {cycle} (ATDD {pass_number}/{max_passes}) ---")
    _run_prompt(root, "--- TDD Red ---", _RED_PROMPT, model)
    _refuse_when(
        _has_path(git.changed_paths(root), _is_production),
        "Error: the unit red changed production.",
    )
    _run_prompt_without_production(
        root,
        "--- TDD Fail ---",
        _FAIL_PROMPT,
        model,
        "Error: the unit fail committed production.",
    )
    _run_prompt(root, "--- TDD Green ---", _GREEN_PROMPT, model)
    _refuse_when(
        _has_path(git.commit_paths(root), _is_test),
        "Error: the green phase changed a test.",
    )
    streak = _mutation_gate(root, max_passes, cycle_base, streak, criterion)
    outcomes = {
        0: lambda: _refactor(root, max_passes, model),
    }
    outcomes.get(streak, lambda: None)()
    return streak


def _mutation_nodes(container: str, report, criterion) -> list:
    """Return the nodes to exclude and activate for the mutation run."""
    outcomes = {
        True: lambda: _excluded_nodes(report),
        False: lambda: _failing_criterion_nodes(container, criterion),
    }
    return outcomes[len(report.failed) > 1]()


def _mutation_gate(
    root: Path, max_passes: int, cycle_base: str, streak: int, criterion
) -> int:
    """Reset the cycle and return the streak, or zero when it is kept."""
    container = _container(root)
    report = qed.verify(container, import_specs(root))
    nodes = _mutation_nodes(container, report, criterion)
    _refuse_when(
        all((_criterion_passed(report, criterion), report.failed)),
        "Error: the active criterion passed while "
        + ", ".join(map(": ".join, report.failed))
        + " failed.",
    )
    variables = _mutation_scope(nodes, nodes)
    outcomes = {
        True: lambda: 0,
        False: lambda: _reject_mutation_cycle(
            root, container, cycle_base, criterion, streak, max_passes
        ),
    }
    return outcomes[_mutation_clean(container, variables)]()


def _reject_mutation_cycle(
    root: Path,
    container: str,
    cycle_base: str,
    criterion,
    streak: int,
    max_passes: int,
) -> int:
    """Reset a rejected cycle and return the new streak, or abort."""
    streak += 1
    _announce(root, f"--- TDD Mutants survived {streak} of {max_passes} ---")
    _reset_cycle(root, cycle_base)
    report = qed.verify(container, import_specs(root))
    nodes = _mutation_nodes(container, report, criterion)
    _refuse_when(
        not _mutation_clean(container, _mutation_scope(nodes, nodes)),
        "Error: make mutants fails after the reset.",
    )
    _refuse_when(
        streak == max_passes,
        f"Error: mutants survived {_count_with_noun(streak, 'cycle')} in a row.",
    )
    return streak


def _reset_cycle(root: Path, base: str) -> None:
    """Return the tree to the cycle base and remove its scraps."""
    git.reset(root, base)
    git.clean(root)


def _refactor(root: Path, max_passes: int, model) -> None:
    """Repeat the refactor while a run adds a commit, up to the limit."""
    heads = itertools.accumulate(
        range(1, max_passes + 1),
        lambda head, attempt: _refactor_attempt(
            root, max_passes, attempt, head, model
        ),
        initial=git.head(root),
    )
    deque(itertools.takewhile(lambda head: head is not None, heads), maxlen=0)


def _refactor_attempt(root: Path, max_passes: int, attempt: int, head: str, model):
    """Run one refactor attempt and return its commit, or None when it stops."""
    _run_prompt(
        root,
        f"--- TDD Refactor {attempt} of {max_passes} ---",
        _REFACTOR_PROMPT,
        model,
    )
    _refuse_dirty_tree(root)
    moved = git.head(root)
    outcomes = {
        True: lambda: None,
        False: lambda: _judge_refactor(root, head, moved, model),
    }
    return outcomes[moved == head]()


def _judge_refactor(root: Path, head: str, moved: str, model):
    """Return the refactor commit when its score keeps it, or None."""
    files = git.commit_paths(root)
    _refuse_fixture_commit(files)
    before_median, after_median = _score_attempt(root, head, moved, files, model)
    change = _refactor_change(before_median, after_median)
    outcomes = {
        -1: lambda: moved,
        1: lambda: _undo_refactor(root),
    }
    return outcomes.get(change, lambda: None)()


def _refuse_dirty_tree(root: Path) -> None:
    """Abort when a prompt left the working tree dirty."""
    _refuse_when(
        git.changed_paths(root),
        "Error: a prompt left the working tree dirty.",
    )


def _refuse_fixture_commit(files: list) -> None:
    """Abort when the refactor committed a fixture."""
    _refuse_when(
        _has_path(files, _is_fixture),
        "Error: the refactor committed a fixture.",
    )


def _refuse_when(violated: bool, message: str) -> None:
    """Abort with the message when the phase violated its boundary."""
    outcomes = {
        True: lambda: _abort(message),
        False: lambda: None,
    }
    outcomes[bool(violated)]()


def _refactor_change(before, after) -> int:
    """Return the direction of the medians: 1 worse, -1 better, 0 otherwise."""
    outcomes = {
        True: lambda: 0,
        False: lambda: (after > before) - (after < before),
    }
    return outcomes[None in (before, after)]()


def _score_side(
    container: str, commit: str, files: list, counts, prompt: Path, model
):
    """Clear the count file, if any, and score the files at the commit."""
    clearing = {
        False: lambda: None,
        True: lambda: counts.unlink(missing_ok=True),
    }
    clearing[counts is not None]()
    made = {
        False: lambda: None,
        True: lambda: _make_score(container, commit, files),
    }[docker.exists(container)]()
    outcomes = {
        True: lambda: made,
        False: lambda: scoring.score(commit, files, counts, prompt, model),
    }
    return outcomes[made is not None]()


def _make_score(container: str, commit: str, files: list):
    """Return the score make prints for the commit, or None without a usable one."""
    completed = _run_make(
        container, "score", f"COMMIT={commit}", f"FILES={','.join(files)}"
    )
    _refuse_when(completed.returncode != 0, "Error: make score fails.")
    scores = re.findall(scoring._SCORE_PATTERN, completed.stdout)
    unscorable = all((completed.stdout, not scores))
    _refuse_when(unscorable, "Error: make score prints no score.")
    return next(map(float, scores), None)


def _score_attempt(root: Path, before: str, after: str, files: list, model) -> tuple:
    """Score the touched files at the pre-refactor and new commits."""
    prompt = _PROMPT_DIR / _SCORE_PROMPT
    container = _container(root)
    before_counts, after_counts = _count_paths(root)
    before_median = _score_side(
        container, before, files, before_counts, prompt, model
    )
    after_median = _score_side(
        container, after, files, after_counts, prompt, model
    )
    _record_median(root, "before", before_median)
    _record_median(root, "after", after_median)
    return before_median, after_median


def _count_paths(root: Path) -> tuple:
    """Return the count files the target ignores, or None for each it does not."""
    ignored = _contains_all(_gitignore(root), _BEFORE_COUNTS, _AFTER_COUNTS)
    return tuple(
        map(
            lambda name: root / name if ignored else None,
            (_BEFORE_COUNTS, _AFTER_COUNTS),
        )
    )


def _undo_refactor(root: Path) -> None:
    """Reset the refactor commit and refuse a dirty tree."""
    git.reset(root)
    _refuse_when(
        git.changed_paths(root),
        "Error: the reset left the working tree dirty.",
    )


def _record_median(root: Path, side: str, median) -> None:
    """Write the median of one side to the log unless it is missing."""
    outcomes = {
        True: lambda: None,
        False: lambda: _announce(
            root, f"--- TDD Median weakness count {side} {median:g} ---"
        ),
    }
    outcomes[median is None]()


def _changed_spec_path(root: Path) -> str:
    """Return the one changed spec path, refusing any other change."""
    changed_paths = git.changed_paths(root)
    path = next(iter(changed_paths), "")
    _refuse_when(
        not all((len(changed_paths) == 1, path.startswith(_SPEC_DIR))),
        "Error: acceptance must change exactly one spec.",
    )
    return path


def _removed_skip_line(diff_text: str) -> str:
    """Return the one skip line the diff removed, refusing any other diff."""
    removed_lines = _removed_lines(diff_text)
    refusal = "Error: acceptance must remove exactly one skip line."
    _refuse_when(len(removed_lines) != 1, refusal)
    _refuse_when(
        not removed_lines[0].lstrip("-").strip().startswith(_SKIP_FIELD),
        refusal,
    )
    return removed_lines[0]


def _pending_activation(root: Path) -> tuple:
    """Return the changed spec path, its spec, and the activated criterion.

    Args:
        root: The repository root.

    Returns:
        The changed spec path, its spec, and the criterion the removed skip names.

    Raises:
        SystemExit: If the working tree does not hold exactly one removed skip.
    """
    path = _changed_spec_path(root)
    diff_text = git.diff(root)
    removed_line = _removed_skip_line(diff_text)
    spec = _spec_by_path(root, path)
    criterion = _skip_owner(spec, diff_text, removed_line)
    return path, spec, criterion


def _commit_activation(root: Path, report: str) -> tuple:
    """Commit the activation acceptance left behind."""
    path, spec, criterion = _pending_activation(root)
    git.add(root, path)
    git.commit(root, commit.activation_message(criterion, report))
    return spec, criterion


def _line_start(line: str, line_number):
    """Return the new-file line a header starts, or the current line number."""
    return next(map(int, _HUNK_HEADER.findall(line)), line_number)


def _skips_diff_line(line_number, line: str) -> bool:
    """Return whether the line sits outside a hunk or is a diff header."""
    return any((line_number is None, line.startswith(("---", "+++", "@@"))))


def _advanced_line_number(line_number: int, line: str) -> int:
    """Return the next new-file line number after a reported line."""
    increment = not line.startswith("-")
    return line_number + increment


def _diff_lines(diff_text: str):
    """Yield the new-file line number and text of each diff line inside a hunk.

    Yields:
        The line number in the new file and the line text.
    """
    lines = diff_text.splitlines()
    steps = {
        True: lambda number, line: _line_start(line, number),
        False: lambda number, line: _advanced_line_number(
            _line_start(line, number), line
        ),
    }
    starts = itertools.accumulate(
        itertools.chain([None], lines),
        lambda number, line: steps[
            _skips_diff_line(_line_start(line, number), line)
        ](number, line),
    )
    pairs = zip(starts, lines)
    return filter(lambda pair: not _skips_diff_line(*pair), pairs)


def _removed_lines(diff_text: str) -> list:
    """Return the lines the diff removed."""
    texts = map(itemgetter(1), _diff_lines(diff_text))
    return list(filter(_REMOVED_LINE.match, texts))


def _spec_by_path(root: Path, path: str):
    """Return the spec the changed path names."""
    wanted = root / path
    return next(filter(lambda item: item.path == wanted, import_specs(root)))


def _criterion_number(lines: list, line_number: int) -> int:
    """Return the one-based criterion number before the line."""
    return list(map(str.strip, lines[: line_number - 1])).count(_CRITERION_START)


def _skip_owner(spec, diff_text: str, removed_line: str):
    """Return the criterion whose skip line the diff removed."""
    line_number = _removed_line_number(diff_text, removed_line)
    lines = spec.path.read_text().splitlines()
    return spec.criteria[_criterion_number(lines, line_number) - 1]


def _removed_line_number(diff_text: str, removed_line: str) -> int:
    """Return the new-file line number where the removed line sat."""
    lines = list(_diff_lines(diff_text))
    texts = list(map(itemgetter(1), lines))
    return lines[texts.index(removed_line)][0]


def _is_test(path: str) -> bool:
    """Return whether the path is a test."""
    return path.startswith(_TEST_DIRS)


def _is_fixture(path: str) -> bool:
    """Return whether the path is a fixture."""
    return path.startswith(_FIXTURE_DIR)


def _is_production(path: str) -> bool:
    """Return whether the path is production."""
    return not _is_test(path)


def _has_path(paths: list, predicate) -> bool:
    """Return whether any path satisfies the predicate."""
    return any(map(predicate, paths))


def _added_production(root: Path, head: str) -> bool:
    """Return whether the prompt added a commit of production."""
    checks = (
        lambda: git.head(root) != head,
        lambda: _has_path(git.commit_paths(root), _is_production),
    )
    return all(map(lambda check: check(), checks))


def _count_with_noun(count: int, noun: str) -> str:
    """Return the count with its noun, plural unless the count is one."""
    suffix = ("s", "")[count == 1]
    return f"{count} {noun}{suffix}"


def _announce(root: Path, line: str) -> None:
    """Write the line to the log and print it."""
    log.append(root, line)
    print(line, flush=True)


def _spin_frames(stop: threading.Event) -> None:
    """Print the waiting frames until the stop event is set."""
    frames = itertools.takewhile(
        lambda _: not stop.wait(_FRAME_INTERVAL),
        itertools.cycle(_SPINNING_FRAMES),
    )
    printed = map(lambda frame: print(f"\r{frame}", end="", flush=True), frames)
    deque(printed, maxlen=0)


@contextmanager
def _waiting():
    """Cycle frames on the terminal while the caller waits."""
    waiters = {
        True: _spinning,
        False: nullcontext,
    }
    with waiters[sys.stdout.isatty()]():
        yield


@contextmanager
def _spinning():
    """Start the frame thread and stop it when the caller's wait ends."""
    stop = threading.Event()
    print(f"\r{_INITIAL_FRAME}", end="", flush=True)
    thread = threading.Thread(target=_spin_frames, args=(stop,), daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join()
        print("\r \r", end="", flush=True)


def _run_prompt(root: Path, header: str, name: str, model) -> prompts.PromptResult:
    """Write the prompt's header, run it, and write its output."""
    _announce(root, header)
    with _waiting():
        result = prompts.run_prompt(_PROMPT_DIR / name, model)
    log.append(root, result.output)
    _refuse_when(result.failure, f"Error: {result.failure}")
    return result


def _abort(message: str) -> None:
    """Print the message and stop the run."""
    print(message)
    raise SystemExit(1)


def _declares_interface(root: Path) -> bool:
    """Return whether the target names its public interface."""
    agents = root / _AGENTS_FILE
    text = next(map(Path.read_text, filter(Path.is_file, [agents])), "")
    return _INTERFACE_PHRASE in text.lower()


def _contains_all(text: str, *names: str) -> bool:
    """Return whether the text contains every given name."""
    return all(map(text.__contains__, names))


def _prompt_exists(name: str) -> bool:
    """Return whether the named prompt exists."""
    return (_PROMPT_DIR / name).is_file()


def _container(root: Path) -> str:
    """Return the target's development container name."""
    return f"{root.name}{_CONTAINER_SUFFIX}"


def _gitignore(root: Path) -> str:
    """Return the target gitignore text, or an empty string without one."""
    return next(
        map(Path.read_text, filter(Path.is_file, [root / _GITIGNORE])),
        "",
    )
