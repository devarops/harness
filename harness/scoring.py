"""Score a commit against the quality practices."""

import itertools
import re
from pathlib import Path
from statistics import median
from typing import Optional

from harness import prompts

_SCORE_PATTERN = r"<score>(\d+)</score>"
_RUNS = 3


def score(
    commit: str, files: list, count_file, prompt: Path, model=None
) -> Optional[float]:
    """Run the score prompt three times and return the median of the valid counts.

    Args:
        commit: The commit to score.
        files: The paths to score at that commit.
        count_file: The file that receives the valid counts, one per line,
            or None to write none.
        prompt: The score prompt file.
        model: The model to name for pi, or None for pi's own.

    Returns:
        The median of the valid counts, or None when none is valid.
    """
    counts = _valid_counts(_score_text(prompt, commit, files), model)
    _record_counts(counts, count_file)
    medians = {
        False: lambda: None,
        True: lambda: float(median(counts)),
    }
    return medians[bool(counts)]()


def _score_text(prompt: Path, commit: str, files: list) -> str:
    """Return the score prompt with the commit and files appended."""
    return (
        prompt.read_text()
        + f"\n\nCommit: {commit}\nFiles:\n"
        + "\n".join(files)
    )


def _record_counts(counts: list, count_file) -> None:
    """Append the valid counts to the count file, unless there are none."""
    writers = {
        False: lambda: None,
        True: lambda: _append_counts(counts, count_file),
    }
    writers[all((counts, count_file is not None))]()


def _append_counts(counts: list, count_file) -> None:
    """Append each valid count to the count file on its own line."""
    with count_file.open("a") as handle:
        handle.write("".join(map("{}\n".format, counts)))


def _valid_counts(text: str, model) -> list:
    """Run the score prompt and return the valid counts it prints."""
    outputs = map(lambda _: prompts.run_text(text, model).output, range(_RUNS))
    matches = map(re.search, itertools.repeat(_SCORE_PATTERN), outputs)
    return list(map(lambda match: int(match.group(1)), filter(None, matches)))

