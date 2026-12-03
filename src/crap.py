"""Measure per-function CRAP for the harness package.

CRAP(m) = complexity(m)^2 * (1 - coverage(m))^2 + complexity(m)

Complexity comes from the AST, coverage from the unit suite. Both are
computed per function so a refactoring can be compared before and after.

Usage:
    python crap.py measure --out before.json
    python crap.py compare before.json after.json
"""

import argparse
import ast
import json
import sys
from pathlib import Path

FUNCTIONS = getattr(ast, "match_case", None)


def _walk(node):
    """Yield the descendants of a node without entering nested definitions."""
    for child in ast.iter_child_nodes(node):
        if isinstance(
            child,
            (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda),
        ):
            continue
        yield child
        yield from _walk(child)


def _complexity(node):
    """Return the cyclomatic complexity of a function node."""
    total = 1
    for child in _walk(node):
        if isinstance(
            child,
            (
                ast.If,
                ast.IfExp,
                ast.For,
                ast.AsyncFor,
                ast.While,
                ast.ExceptHandler,
                ast.Assert,
            ),
        ):
            total += 1
        elif isinstance(child, ast.BoolOp):
            total += len(child.values) - 1
        elif isinstance(child, ast.comprehension):
            total += 1 + len(child.ifs)
        elif FUNCTIONS is not None and isinstance(child, FUNCTIONS):
            total += 1
    return total


def _functions(tree, prefix=""):
    """Yield the qualified name and node of every function definition."""
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            name = f"{prefix}{node.name}"
            yield name, node
            yield from _functions(node, f"{name}.")
        elif isinstance(node, ast.ClassDef):
            yield from _functions(node, f"{prefix}{node.name}.")


def _start(node):
    """Return the first line of a definition, including its decorators."""
    lines = [node.lineno, *(decorator.lineno for decorator in node.decorator_list)]
    return min(lines)


def _nested_lines(node):
    """Return the line numbers inside nested definitions of a function."""
    lines = set()
    for child in ast.walk(node):
        if child is node:
            continue
        if isinstance(
            child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)
        ):
            for inner in ast.walk(child):
                if hasattr(inner, "lineno"):
                    lines.add(inner.lineno)
    return lines


def _crap(complexity, coverage):
    """Return the CRAP score for a complexity and a coverage fraction."""
    return round(complexity**2 * (1 - coverage) ** 2 + complexity, 2)


def _measure_file(path, statements, missing):
    """Return the CRAP entry of every function in one file."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    entries = {}
    for name, node in _functions(tree):
        start, end = _start(node), node.end_lineno or node.lineno
        nested = _nested_lines(node)
        owned = [line for line in statements if start <= line <= end and line not in nested]
        executed = [line for line in owned if line not in missing]
        coverage = len(executed) / len(owned) if owned else 1.0
        entries[name] = {
            "file": str(path),
            "line": start,
            "complexity": _complexity(node),
            "statements": len(owned),
            "uncovered": len(owned) - len(executed),
            "coverage": round(coverage, 3),
            "crap": _crap(_complexity(node), coverage),
        }
    return entries


def measure(root, data_file, out):
    """Run the unit suite under coverage and write the CRAP table."""
    sys.path.insert(0, str(root))
    import coverage
    import pytest

    cov = coverage.Coverage(
        source=[str(Path(root) / "harness")],
        data_file=str(data_file),
        branch=False,
    )
    cov.start()
    try:
        exit_code = pytest.main(["-q", "--no-header", "-p", "no:cacheprovider"])
    finally:
        cov.stop()
        cov.save()
    if exit_code != 0:
        raise SystemExit(f"pytest exited {exit_code}; no CRAP measured")

    data = cov.get_data()
    result = {}
    for name in data.measured_files():
        path = Path(name)
        if path.parent.name != "harness" or path.suffix != ".py":
            continue
        _, statements, _, missing, _ = cov.analysis2(str(path))
        for function, entry in _measure_file(path, statements, missing).items():
            result[f"{path.stem}.{function}"] = entry

    Path(out).write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(f"CRAP {len(result)} functions, total {sum(e['crap'] for e in result.values()):.2f}")


def compare(before_path, after_path, increase, threshold=8.0, total_increase=None):
    """Print how the CRAP table changed between two measurements."""
    before = json.loads(Path(before_path).read_text())
    after = json.loads(Path(after_path).read_text())
    added = sorted(set(after) - set(before))
    removed = sorted(set(before) - set(after))
    shared = sorted(set(after) & set(before))

    before_total = sum(entry["crap"] for entry in before.values())
    after_total = sum(entry["crap"] for entry in after.values())
    difference = after_total - before_total
    print(f"total CRAP {before_total:.2f} -> {after_total:.2f} ({difference:+.2f})")
    total_worse = total_increase is not None and difference > total_increase
    if total_worse:
        print(f"TOTAL WORSE  {difference:+.2f} > {total_increase:+.2f}")

    worst = sorted(after.items(), key=lambda item: item[1]["crap"], reverse=True)[:4]
    for name, entry in worst:
        print(
            f"  {entry['crap']:6.2f}  {name:36s} "
            f"complexity {entry['complexity']}  coverage {entry['coverage']:.0%}"
        )

    breached = [(name, e) for name, e in after.items() if e["crap"] > threshold]
    for name, entry in breached:
        print(f"BREACH {name} {entry['crap']:.2f} > {threshold}")

    regressed = [
        (name, before[name]["crap"], after[name]["crap"])
        for name in shared
        if after[name]["crap"] - before[name]["crap"] > increase
    ]
    for name, old, new in regressed:
        print(f"WORSE  {name} {old:.2f} -> {new:.2f}")

    for name in added:
        print(f"ADDED  {name} {after[name]['crap']:.2f}")
    for name in removed:
        print(f"GONE   {name}")

    return 1 if breached or regressed or total_worse else 0


def _summary(table):
    """Return the total, maximum, and mean CRAP of a measurement."""
    values = [entry["crap"] for entry in table.values()]
    return {
        "total": sum(values),
        "max": max(values),
        "mean": sum(values) / len(values),
        "count": len(values),
    }


def trend(before_path, after_path, epsilon, threshold):
    """Print the comparison and return 0 down, 1 same, or 2 up.

    A rise in the maximum or in the mean is up; otherwise a fall in the mean
    is down; everything else is same.
    """
    compare(before_path, after_path, 0.5, threshold)
    before = _summary(json.loads(Path(before_path).read_text()))
    after = _summary(json.loads(Path(after_path).read_text()))

    max_change = after["max"] - before["max"]
    mean_change = after["mean"] - before["mean"]
    print(f"max CRAP  {before['max']:.2f} -> {after['max']:.2f} ({max_change:+.2f})")
    print(
        f"mean CRAP {before['mean']:.2f} -> {after['mean']:.2f} ({mean_change:+.2f}) "
        f"over {after['count']} functions"
    )

    if max_change > epsilon or mean_change > epsilon:
        verdict, code = "up", 2
    elif mean_change < -epsilon:
        verdict, code = "down", 0
    else:
        verdict, code = "same", 1
    print(f"verdict: {verdict}")
    return code


def main():
    """Parse the command line and run the requested action."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    measure_parser = commands.add_parser("measure")
    measure_parser.add_argument("--root", default=".")
    measure_parser.add_argument("--data-file", default="/tmp/opencode/crap/.coverage")
    measure_parser.add_argument("--out", required=True)

    compare_parser = commands.add_parser("compare")
    compare_parser.add_argument("before")
    compare_parser.add_argument("after")
    compare_parser.add_argument("--increase", type=float, default=0.5)
    compare_parser.add_argument("--threshold", type=float, default=8.0)
    compare_parser.add_argument("--total-increase", type=float, default=None)

    trend_parser = commands.add_parser("trend")
    trend_parser.add_argument("before")
    trend_parser.add_argument("after")
    trend_parser.add_argument("--epsilon", type=float, default=0.000001)
    trend_parser.add_argument("--threshold", type=float, default=8.0)

    arguments = parser.parse_args()
    if arguments.command == "measure":
        measure(Path(arguments.root).resolve(), arguments.data_file, arguments.out)
    elif arguments.command == "trend":
        return trend(
            arguments.before, arguments.after, arguments.epsilon, arguments.threshold
        )
    else:
        return compare(
            arguments.before,
            arguments.after,
            arguments.increase,
            arguments.threshold,
            arguments.total_increase,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
