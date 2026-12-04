"""Read the acceptance specifications."""

import re
from collections import deque
from dataclasses import dataclass, field
from itertools import repeat
from pathlib import Path
from typing import Optional

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10 and earlier
    import tomli as tomllib


@dataclass(frozen=True)
class Criterion:
    """A criterion declared in a specification."""

    description: str
    verify: str
    skip: Optional[str] = None


@dataclass(frozen=True)
class Spec:
    """A specification file and its declared name."""

    path: Path
    name: str
    criteria: list = field(default_factory=list)


_SPECS_DIR = "specs"
_SPEC_GLOB = "*.spec.toml"
_NAME = "name"
_CRITERIA = "criteria"
_DESCRIPTION = "description"
_VERIFY = "verify"
_RUN = "run"
_SKIP = "skip"
_CRITERION_FIELDS = (_DESCRIPTION, _VERIFY)
_SENTENCE_PATTERN = r"(.+?[.!?])(?:\s|$)"


def first_sentence(text: str) -> str:
    """Return the first sentence of text on one line."""
    normalized = " ".join(text.split())
    match = re.match(_SENTENCE_PATTERN, normalized)
    return match.group(1) if match else normalized


def import_specs(root):
    """Return the specs under the repository root."""
    seen_names = set()
    return list(map(_import_spec, _spec_paths(root), repeat(seen_names)))


def is_spec_present(root):
    """Return whether the repository has a top-level spec."""
    return any(_spec_paths(root))


def _record_unique_name(name, seen_names):
    """Record a spec name, rejecting a repeat."""
    if name in seen_names:
        raise ValueError(f"duplicate spec name: {name}")
    seen_names.add(name)


def _spec_paths(root):
    """Return the top-level spec paths under the repository root in order."""
    return sorted((root / _SPECS_DIR).glob(_SPEC_GLOB))


def _import_spec(path, seen_names):
    """Return the spec declared in a TOML file, recording its unique name."""
    data = tomllib.loads(path.read_text())
    criteria = data.get(_CRITERIA, [])
    _check_required_fields(criteria, path)
    parsed_criteria = list(map(_parse_criterion, criteria))
    spec = Spec(path, data[_NAME], parsed_criteria)
    _record_unique_name(spec.name, seen_names)
    return spec


def _parse_criterion(item):
    """Return the criterion declared in a TOML table."""
    command = item[_VERIFY][_RUN]
    return Criterion(item[_DESCRIPTION], command, item.get(_SKIP))


def _check_required_fields(criteria, path):
    """Reject a criterion that lacks a required field."""
    deque(
        map(lambda criterion: _check_criterion_fields(criterion, path), criteria),
        maxlen=0,
    )


def _check_criterion_fields(criterion, path):
    """Reject a criterion table that lacks a required field."""
    missing = next(
        filter(lambda field: field not in criterion, _CRITERION_FIELDS), None
    )
    if missing is not None:
        messages = {
            _DESCRIPTION: f"criterion without a description in {path}",
            _VERIFY: f"criterion without a verify block in {path}",
        }
        raise ValueError(messages[missing])
    _check_run_command(criterion[_VERIFY], path)


def _check_run_command(verify, path):
    """Reject a verify block that declares no run command."""
    if _RUN not in verify:
        raise ValueError(f"criterion without a run command in {path}")
