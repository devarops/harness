"""Run qed and read its verification report."""

import json
from dataclasses import dataclass
from itertools import chain, repeat
from operator import itemgetter

from harness import docker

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
_FAILURE_EXIT_CODE = 1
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
        return [criterion for _, criterion in self._criteria_with_result(_FAILED)]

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
        return [
            (name, criterion.description)
            for name, criterion in self._criteria_with_result(result)
        ]


def _parse_payload(output: str):
    """Return the report declared by a captured qed payload.

    Raises:
        ValueError: If the output is not JSON.
    """
    try:
        payload = json.loads(output)
    except json.JSONDecodeError as error:
        raise ValueError(f"unreadable qed payload: {output}") from error
    if not isinstance(payload.get(_SPECS), list):
        raise ValueError(f"payload without specs: {output}")
    return payload


def _check_reported_criterion(reported, criterion, spec_name: str) -> None:
    """Reject a reported criterion that does not match its TOML criterion."""
    if not isinstance(reported, dict):
        raise ValueError(f"criterion entry without fields in {spec_name}")
    _check_reported_description(reported, criterion, spec_name)
    _check_reported_result(reported, spec_name)


def _check_reported_description(reported, criterion, spec_name: str) -> None:
    """Reject a reported description that does not match its criterion."""
    if reported.get(_DESCRIPTION) != criterion.description:
        raise ValueError(f"criterion description mismatch in {spec_name}")


def _check_reported_result(reported, spec_name: str) -> None:
    """Reject a reported result that is missing or unknown."""
    result = reported.get(_RESULT)
    if result not in _RESULTS:
        messages = {None: f"criterion without a result in {spec_name}"}
        detail = messages.get(
            result, f"unknown criterion result in {spec_name}: {result}"
        )
        raise ValueError(detail)


def _check_result_count(criteria: list, spec) -> None:
    """Reject reported criteria whose count differs from the TOML spec."""
    if len(criteria) != len(spec.criteria):
        raise ValueError(f"criterion count mismatch for {spec.name}")


def _check_reported_criteria(criteria: list, spec) -> None:
    """Reject each reported criterion that does not match its TOML criterion."""
    for reported, criterion in zip(criteria, spec.criteria):
        _check_reported_criterion(reported, criterion, spec.name)


def _reported_results(criteria: list) -> list:
    """Return the reported result of each criterion, in criterion order."""
    return [reported[_RESULT] for reported in criteria]


def _checked_results(criteria: list, spec) -> list:
    """Reject reported criteria that do not match the TOML spec.

    Returns:
        The reported results, in criterion order.
    """
    _check_result_count(criteria, spec)
    _check_reported_criteria(criteria, spec)
    return _reported_results(criteria)


def _named_spec(entry: dict, specs_by_name: dict):
    """Return the spec an entry names, rejecting a missing or unknown name."""
    name = entry.get(_SPEC)
    if name not in specs_by_name:
        messages = {None: f"entry without a spec name: {entry}"}
        raise ValueError(messages.get(name, f"unknown spec name: {name}"))
    return specs_by_name[name]


def _resolve_entry(entry: dict, specs_by_name: dict) -> tuple:
    """Return the spec an entry reports and its results, rejecting a malformed entry."""
    spec = _named_spec(entry, specs_by_name)
    criteria = entry.get(_CRITERIA)
    if not isinstance(criteria, list):
        raise ValueError(f"entry without a criteria list: {entry}")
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
    if completed.returncode == _CONFIGURATION_EXIT_CODE:
        raise SystemExit(_FAILURE_EXIT_CODE)
    payload = _parse_payload(completed.stdout)
    specs_mapped, results = _map_specs(payload[_SPECS], specs)
    return Report(specs=specs_mapped, results=results)
