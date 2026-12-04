"""Run qed and read its verification report."""

import json
from collections import deque
from dataclasses import dataclass
from itertools import chain, filterfalse, repeat, starmap
from operator import itemgetter

from harness import docker, guards

_QED_COMMAND = ("qed", "verify", "specs", "--json")
_SPECS = "specs"
_SPEC = "spec"
_CRITERIA = "criteria"
_DESCRIPTION = "description"
_RESULT = "result"
_PASSED = "passed"
_FAILED = "failed"
_SKIPPED = "skipped"
_RESULTS = (_PASSED, _FAILED, _SKIPPED)
_CONFIGURATION_EXIT_CODE = 2


@dataclass(frozen=True)
class Report:
    """The verification report qed printed."""

    specs: dict
    results: dict

    @property
    def failed(self) -> list:
        """Return the spec name and description of each failed criterion."""
        return self._named_descriptions(_FAILED)

    @property
    def failed_criteria(self) -> list:
        """Return the criteria qed reports as failed."""
        return list(map(itemgetter(1), self._criteria_with_result(_FAILED)))

    @property
    def skipped(self) -> list:
        """Return the spec name and description of each skipped criterion."""
        return self._named_descriptions(_SKIPPED)

    def passed(self, spec, criterion) -> bool:
        """Return whether the criterion passed."""
        spec_results = self.results[spec.name]
        return spec_results[spec.criteria.index(criterion)] == _PASSED

    def _criteria_with_result(self, result: str) -> list:
        """Return the spec name and criterion for each criterion with this result."""
        rows = chain.from_iterable(
            map(
                lambda item: zip(
                    repeat(item[0]),
                    self.specs[item[0]].criteria,
                    item[1],
                ),
                self.results.items(),
            )
        )
        matched = filter(lambda row: row[2] == result, rows)
        return list(map(itemgetter(0, 1), matched))

    def _named_descriptions(self, result: str) -> list:
        """Return the spec name and description of each criterion with this result."""
        return list(
            starmap(
                lambda name, criterion: (name, criterion.description),
                self._criteria_with_result(result),
            )
        )


class _PayloadError:
    """Translate a malformed payload into a ValueError."""

    def __init__(self, output: str) -> None:
        self.output = output

    def __enter__(self):
        return self

    def __exit__(self, kind, error, traceback):
        messages = {
            json.JSONDecodeError: f"unreadable qed payload: {self.output}",
            TypeError: f"payload without specs: {self.output}",
        }
        translations = {
            type(None): lambda: False,
            json.JSONDecodeError: lambda: _raise_payload_error(messages[kind], error),
            TypeError: lambda: _raise_payload_error(messages[kind], error),
        }
        return translations.get(kind, lambda: False)()


def _raise_payload_error(message: str, error: Exception) -> None:
    """Raise a ValueError with the message, chained from the error."""
    raise ValueError(message) from error


def _parse_payload(output: str):
    """Return the report declared by a captured qed payload.

    Raises:
        ValueError: If the output is not JSON or declares no specs list.
    """
    with _PayloadError(output):
        payload = json.loads(output)
        payload.get(_SPECS) + []
    return payload


def _check_reported_criterion(reported, criterion, spec_name: str) -> None:
    """Reject a reported criterion that does not match its TOML criterion."""
    field = getattr(reported, "get", {}.get)
    result = field(_RESULT)
    checks = (
        (isinstance(reported, dict), f"criterion entry without fields in {spec_name}"),
        (
            field(_DESCRIPTION) == criterion.description,
            f"criterion description mismatch in {spec_name}",
        ),
        (result is not None, f"criterion without a result in {spec_name}"),
        (
            result in _RESULTS,
            f"unknown criterion result in {spec_name}: {result}",
        ),
    )
    failed = next(
        map(itemgetter(1), filterfalse(itemgetter(0), checks)), None
    )
    guards.reject_when(failed is not None, failed)


def _check_result_count(criteria: list, spec) -> None:
    """Reject reported criteria whose count differs from the TOML spec."""
    guards.reject_when(
        len(criteria) != len(spec.criteria),
        f"criterion count mismatch for {spec.name}",
    )


def _checked_results(criteria: list, spec) -> list:
    """Reject reported criteria that do not match the TOML spec.

    Returns:
        The reported results, in criterion order.
    """
    _check_result_count(criteria, spec)
    deque(
        starmap(
            lambda reported, criterion: _check_reported_criterion(
                reported, criterion, spec.name
            ),
            zip(criteria, spec.criteria),
        ),
        maxlen=0,
    )
    return list(map(itemgetter(_RESULT), criteria))


def _named_spec(entry: dict, specs_by_name: dict):
    """Return the spec an entry names, rejecting a missing or unknown name."""
    name = entry.get(_SPEC)
    messages = {None: f"entry without a spec name: {entry}"}
    guards.reject_when(
        name not in specs_by_name,
        messages.get(name, f"unknown spec name: {name}"),
    )
    return specs_by_name[name]


def _resolve_entry(entry: dict, specs_by_name: dict) -> tuple:
    """Return the spec an entry reports and its results, rejecting a malformed entry."""
    spec = _named_spec(entry, specs_by_name)
    criteria = entry.get(_CRITERIA)
    guards.reject_when(
        not isinstance(criteria, list),
        f"entry without a criteria list: {entry}",
    )
    return spec, _checked_results(criteria, spec)


def _map_specs(entries: list, specs: list) -> tuple:
    """Return the spec mapping and the reported results by spec name."""
    specs_by_name = dict(map(lambda spec: (spec.name, spec), specs))
    resolved = map(lambda entry: _resolve_entry(entry, specs_by_name), entries)
    rows = list(map(lambda pair: (pair[0].name, pair[0], pair[1]), resolved))
    return (
        dict(map(itemgetter(0, 1), rows)),
        dict(map(itemgetter(0, 2), rows)),
    )


def verify(container: str, specs: list) -> Report:
    """Run qed in the container and read its report.

    Args:
        container: The development container name.
        specs: The TOML specs to map onto the report.

    Returns:
        The report qed printed, with its specs mapped by name.

    Raises:
        SystemExit: If qed reports a configuration or usage error.
        ValueError: If the payload cannot be read.
    """
    completed = docker.run(container, list(_QED_COMMAND), docker.WORKDIR)
    guards.stop_when(completed.returncode == _CONFIGURATION_EXIT_CODE)
    payload = _parse_payload(completed.stdout)
    specs_mapped, results = _map_specs(payload[_SPECS], specs)
    return Report(specs=specs_mapped, results=results)
