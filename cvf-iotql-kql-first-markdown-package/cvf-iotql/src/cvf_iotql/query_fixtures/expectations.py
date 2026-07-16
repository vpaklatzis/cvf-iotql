"""Strict loading for evaluation-only canonical native-output expectations."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import cast

from cvf_iotql.domain._validation import (
    require_half_open_interval,
    require_non_empty,
    require_utc,
)
from cvf_iotql.generation import GeneratedPilot, ScenarioFamily
from cvf_iotql.query_fixtures.catalog import CANONICAL_QUERY_BY_ID
from cvf_iotql.query_fixtures.models import FixtureRole

EXPECTED_OUTPUT_COLUMNS = (
    "DeviceId",
    "AnomalyStart",
    "AnomalyEnd",
    "Score",
    "Reason",
)


class ExpectationError(ValueError):
    """Raised when the machine-readable issue-006 oracle is malformed."""


class BehaviorCaseKind(StrEnum):
    """Private behavioral roles checked after native query execution."""

    INTENDED_ANOMALY = "intended_anomaly"
    NORMAL = "normal"
    MALICIOUS_PRESERVATION = "malicious_preservation"


@dataclass(frozen=True, slots=True)
class HiddenBehaviorCase:
    """Evaluation-only expected alert state over one private interval."""

    case_id: str
    kind: BehaviorCaseKind
    scenario_family: ScenarioFamily
    device_id: str
    start: datetime
    end: datetime
    expected_alert: bool
    label_id: str | None

    def __post_init__(self) -> None:
        for field_name in ("case_id", "device_id"):
            require_non_empty(getattr(self, field_name), field_name=field_name)
        require_half_open_interval(
            self.start, self.end, start_name="start", end_name="end"
        )
        if self.kind is BehaviorCaseKind.NORMAL:
            if self.expected_alert or self.label_id is not None:
                raise ValueError(
                    "normal behavior case must be unlabelled and non-alerting"
                )
        else:
            if not self.expected_alert or self.label_id is None:
                raise ValueError(
                    "anomaly and preservation cases require an alerting label association"
                )
            require_non_empty(self.label_id, field_name="label_id")


@dataclass(frozen=True, slots=True)
class ExpectedNativeRow:
    """One exact normalized row expected from native Kusto."""

    device_id: str
    anomaly_start: datetime
    anomaly_end: datetime
    score: float
    reason: str

    def __post_init__(self) -> None:
        require_non_empty(self.device_id, field_name="device_id")
        require_non_empty(self.reason, field_name="reason")
        require_half_open_interval(
            self.anomaly_start,
            self.anomaly_end,
            start_name="anomaly_start",
            end_name="anomaly_end",
        )

    def as_native_mapping(self) -> Mapping[str, object]:
        """Return the emulator response representation used for exact checks."""
        return {
            "DeviceId": self.device_id,
            "AnomalyStart": _datetime_text(self.anomaly_start),
            "AnomalyEnd": _datetime_text(self.anomaly_end),
            "Score": self.score,
            "Reason": self.reason,
        }


@dataclass(frozen=True, slots=True)
class FixtureExpectedOutput:
    """Exact rows and declared hidden-behavior failures for one query fixture."""

    fixture_id: str
    normalized_source_sha256: str
    rows: tuple[ExpectedNativeRow, ...]
    expected_mismatch_case_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        require_non_empty(self.fixture_id, field_name="fixture_id")
        if len(self.normalized_source_sha256) != 64:
            raise ValueError("normalized_source_sha256 must contain 64 characters")
        if len(set(self.expected_mismatch_case_ids)) != len(
            self.expected_mismatch_case_ids
        ):
            raise ValueError("expected_mismatch_case_ids must be unique")


@dataclass(frozen=True, slots=True)
class Issue006Expectations:
    """Complete frozen native and hidden-behavior oracle for the pilot."""

    dataset_id: str
    generator_config_sha256: str
    analysis_start: datetime
    analysis_end: datetime
    output_columns: tuple[str, ...]
    behavior_cases: tuple[HiddenBehaviorCase, ...]
    outputs: tuple[FixtureExpectedOutput, ...]

    def __post_init__(self) -> None:
        require_non_empty(self.dataset_id, field_name="dataset_id")
        if len(self.generator_config_sha256) != 64:
            raise ValueError("generator_config_sha256 must contain 64 characters")
        require_utc(self.analysis_start, field_name="analysis_start")
        require_utc(self.analysis_end, field_name="analysis_end")
        if self.analysis_start > self.analysis_end:
            raise ValueError("analysis_start must not be later than analysis_end")
        if self.output_columns != EXPECTED_OUTPUT_COLUMNS:
            raise ValueError("output_columns do not match the frozen pilot contract")

    @property
    def cases_by_id(self) -> Mapping[str, HiddenBehaviorCase]:
        """Return private behavior cases keyed by stable case ID."""
        return {case.case_id: case for case in self.behavior_cases}

    @property
    def outputs_by_fixture_id(self) -> Mapping[str, FixtureExpectedOutput]:
        """Return native expectations keyed by canonical fixture ID."""
        return {output.fixture_id: output for output in self.outputs}


def load_issue006_expectations(path: Path) -> Issue006Expectations:
    """Load and cross-check the committed issue-006 expectation fixture."""
    try:
        decoded = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise ExpectationError(f"expectation file does not exist: {path}") from error
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ExpectationError(
            f"cannot load expectation file {path}: {error}"
        ) from error
    root = _mapping(decoded, location="expectations")
    _require_keys(
        root,
        {
            "schema_version",
            "dataset_id",
            "generator_config_sha256",
            "analysis_start",
            "analysis_end",
            "output_columns",
            "behavior_cases",
            "outputs",
        },
        location="expectations",
    )
    if _integer(root, "schema_version", location="expectations") != 1:
        raise ExpectationError("expectations.schema_version must be 1")

    cases = _parse_behavior_cases(root["behavior_cases"])
    outputs = _parse_outputs(root["outputs"])
    try:
        expectations = Issue006Expectations(
            dataset_id=_string(root, "dataset_id", location="expectations"),
            generator_config_sha256=_digest(
                root, "generator_config_sha256", location="expectations"
            ),
            analysis_start=_utc_datetime(
                _string(root, "analysis_start", location="expectations"),
                field_name="analysis_start",
            ),
            analysis_end=_utc_datetime(
                _string(root, "analysis_end", location="expectations"),
                field_name="analysis_end",
            ),
            output_columns=tuple(
                _string_item(item, location="output_columns")
                for item in _list(root["output_columns"], location="output_columns")
            ),
            behavior_cases=cases,
            outputs=outputs,
        )
    except ValueError as error:
        raise ExpectationError(f"invalid issue-006 expectations: {error}") from error
    _cross_validate(expectations)
    return expectations


def validate_expectations_against_pilot(
    expectations: Issue006Expectations,
    pilot: GeneratedPilot,
) -> None:
    """Prove private case label associations against the generated pilot oracle."""
    if expectations.dataset_id != pilot.dataset_id:
        raise ExpectationError("expectation dataset_id does not match generated pilot")
    if expectations.generator_config_sha256 != pilot.config_sha256:
        raise ExpectationError(
            "expectation generator_config_sha256 does not match generated pilot"
        )
    labels = {label.label_id: label for label in pilot.hidden_labels}
    scenario_family_by_id = {
        scenario.scenario_id: scenario.family for scenario in pilot.scenarios
    }
    device_ids_by_family = {
        scenario.family: {device.device_id for device in scenario.devices}
        for scenario in pilot.scenarios
    }
    for case in expectations.behavior_cases:
        if case.device_id not in device_ids_by_family[case.scenario_family]:
            raise ExpectationError(
                f"behavior case {case.case_id} references an unknown family device"
            )
        if case.label_id is None:
            continue
        try:
            label = labels[case.label_id]
        except KeyError as error:
            raise ExpectationError(
                f"behavior case {case.case_id} references an unknown hidden label"
            ) from error
        if scenario_family_by_id[label.scenario_id] is not case.scenario_family:
            raise ExpectationError(
                f"behavior case {case.case_id} label belongs to another family"
            )
        if (
            case.device_id != label.device_id
            or case.start != label.anomaly_start
            or case.end != label.anomaly_end
        ):
            raise ExpectationError(
                f"behavior case {case.case_id} does not match its hidden label interval"
            )


def _parse_behavior_cases(value: object) -> tuple[HiddenBehaviorCase, ...]:
    parsed: list[HiddenBehaviorCase] = []
    for index, item in enumerate(_list(value, location="behavior_cases")):
        location = f"behavior_cases[{index}]"
        raw = _mapping(item, location=location)
        _require_keys(
            raw,
            {
                "case_id",
                "kind",
                "scenario_family",
                "device_id",
                "start",
                "end",
                "expected_alert",
                "label_id",
            },
            location=location,
        )
        label_id = raw["label_id"]
        if label_id is not None and not isinstance(label_id, str):
            raise ExpectationError(f"{location}.label_id must be a string or null")
        try:
            parsed.append(
                HiddenBehaviorCase(
                    case_id=_string(raw, "case_id", location=location),
                    kind=BehaviorCaseKind(_string(raw, "kind", location=location)),
                    scenario_family=ScenarioFamily(
                        _string(raw, "scenario_family", location=location)
                    ),
                    device_id=_string(raw, "device_id", location=location),
                    start=_utc_datetime(
                        _string(raw, "start", location=location),
                        field_name=f"{location}.start",
                    ),
                    end=_utc_datetime(
                        _string(raw, "end", location=location),
                        field_name=f"{location}.end",
                    ),
                    expected_alert=_boolean(raw, "expected_alert", location=location),
                    label_id=label_id,
                )
            )
        except ValueError as error:
            raise ExpectationError(f"invalid {location}: {error}") from error
    if not parsed:
        raise ExpectationError("behavior_cases must be non-empty")
    return tuple(parsed)


def _parse_outputs(value: object) -> tuple[FixtureExpectedOutput, ...]:
    parsed: list[FixtureExpectedOutput] = []
    for index, item in enumerate(_list(value, location="outputs")):
        location = f"outputs[{index}]"
        raw = _mapping(item, location=location)
        _require_keys(
            raw,
            {
                "fixture_id",
                "normalized_source_sha256",
                "rows",
                "expected_mismatch_case_ids",
            },
            location=location,
        )
        rows = tuple(
            _parse_native_row(row, location=f"{location}.rows[{row_index}]")
            for row_index, row in enumerate(
                _list(raw["rows"], location=f"{location}.rows")
            )
        )
        mismatch_ids = tuple(
            _string_item(case_id, location=f"{location}.expected_mismatch_case_ids")
            for case_id in _list(
                raw["expected_mismatch_case_ids"],
                location=f"{location}.expected_mismatch_case_ids",
            )
        )
        try:
            parsed.append(
                FixtureExpectedOutput(
                    fixture_id=_string(raw, "fixture_id", location=location),
                    normalized_source_sha256=_digest(
                        raw, "normalized_source_sha256", location=location
                    ),
                    rows=rows,
                    expected_mismatch_case_ids=mismatch_ids,
                )
            )
        except ValueError as error:
            raise ExpectationError(f"invalid {location}: {error}") from error
    if not parsed:
        raise ExpectationError("outputs must be non-empty")
    return tuple(parsed)


def _parse_native_row(value: object, *, location: str) -> ExpectedNativeRow:
    raw = _mapping(value, location=location)
    _require_keys(raw, set(EXPECTED_OUTPUT_COLUMNS), location=location)
    score = raw["Score"]
    if isinstance(score, bool) or not isinstance(score, (int, float)):
        raise ExpectationError(f"{location}.Score must be numeric")
    try:
        return ExpectedNativeRow(
            device_id=_string(raw, "DeviceId", location=location),
            anomaly_start=_utc_datetime(
                _string(raw, "AnomalyStart", location=location),
                field_name=f"{location}.AnomalyStart",
            ),
            anomaly_end=_utc_datetime(
                _string(raw, "AnomalyEnd", location=location),
                field_name=f"{location}.AnomalyEnd",
            ),
            score=float(score),
            reason=_string(raw, "Reason", location=location),
        )
    except ValueError as error:
        raise ExpectationError(f"invalid {location}: {error}") from error


def _cross_validate(expectations: Issue006Expectations) -> None:
    cases_by_id = expectations.cases_by_id
    if len(cases_by_id) != len(expectations.behavior_cases):
        raise ExpectationError("behavior case IDs must be unique")
    output_by_id = expectations.outputs_by_fixture_id
    if len(output_by_id) != len(expectations.outputs):
        raise ExpectationError("output fixture IDs must be unique")
    if set(output_by_id) != set(CANONICAL_QUERY_BY_ID):
        raise ExpectationError("outputs must cover every canonical issue-006 fixture")
    for family in ScenarioFamily:
        family_kinds = {
            case.kind
            for case in expectations.behavior_cases
            if case.scenario_family is family
        }
        if family_kinds != set(BehaviorCaseKind):
            raise ExpectationError(
                f"scenario family {family.value} lacks required behavior cases"
            )
    for output in expectations.outputs:
        fixture = CANONICAL_QUERY_BY_ID[output.fixture_id]
        if output.normalized_source_sha256 != fixture.normalized_source_sha256:
            raise ExpectationError(
                f"output hash is stale for canonical fixture {output.fixture_id}"
            )
        family_case_ids = {
            case.case_id
            for case in expectations.behavior_cases
            if case.scenario_family is fixture.scenario_family
        }
        mismatches = set(output.expected_mismatch_case_ids)
        if not mismatches.issubset(family_case_ids):
            raise ExpectationError(
                f"output {output.fixture_id} references an unknown family case"
            )
        if fixture.role is FixtureRole.KNOWN_GOOD and mismatches:
            raise ExpectationError(
                "known-good output cannot declare behavior mismatches"
            )
        if fixture.role is FixtureRole.KNOWN_DEFECTIVE and not mismatches:
            raise ExpectationError(
                "known-defective output must declare at least one behavior mismatch"
            )


def _mapping(value: object, *, location: str) -> Mapping[str, object]:
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise ExpectationError(f"{location} must be an object with string keys")
    return cast(Mapping[str, object], value)


def _list(value: object, *, location: str) -> list[object]:
    if not isinstance(value, list):
        raise ExpectationError(f"{location} must be a list")
    return cast(list[object], value)


def _require_keys(
    value: Mapping[str, object], required: set[str], *, location: str
) -> None:
    observed = set(value)
    if observed != required:
        raise ExpectationError(
            f"{location} keys differ; missing={sorted(required - observed)}, "
            f"extra={sorted(observed - required)}"
        )


def _string(value: Mapping[str, object], key: str, *, location: str) -> str:
    return _string_item(value[key], location=f"{location}.{key}")


def _string_item(value: object, *, location: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ExpectationError(f"{location} must be a non-empty string")
    return value


def _integer(value: Mapping[str, object], key: str, *, location: str) -> int:
    item = value[key]
    if isinstance(item, bool) or not isinstance(item, int):
        raise ExpectationError(f"{location}.{key} must be an integer")
    return item


def _boolean(value: Mapping[str, object], key: str, *, location: str) -> bool:
    item = value[key]
    if not isinstance(item, bool):
        raise ExpectationError(f"{location}.{key} must be a boolean")
    return item


def _digest(value: Mapping[str, object], key: str, *, location: str) -> str:
    digest = _string(value, key, location=location)
    if len(digest) != 64 or any(
        character not in "0123456789abcdef" for character in digest
    ):
        raise ExpectationError(f"{location}.{key} must be a lowercase SHA-256 digest")
    return digest


def _utc_datetime(value: str, *, field_name: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        require_utc(parsed, field_name=field_name)
    except ValueError as error:
        raise ExpectationError(f"{field_name} must be a UTC datetime") from error
    return parsed


def _datetime_text(value: datetime) -> str:
    return value.isoformat(timespec="seconds").replace("+00:00", "Z")
