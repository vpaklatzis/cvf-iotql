"""Strict normalization for native interval and point query outputs."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
from math import isfinite
from typing import Final

from cvf_iotql.backends.base import QueryResult
from cvf_iotql.domain._validation import require_non_empty, require_utc
from cvf_iotql.evaluation.models import PredictionInterval, ResultKind
from cvf_iotql.evaluation.policy import EvaluationPolicy

INTERVAL_RESULT_COLUMNS: Final = (
    "DeviceId",
    "AnomalyStart",
    "AnomalyEnd",
    "Score",
    "Reason",
)
POINT_RESULT_COLUMNS: Final = (
    "DeviceId",
    "AnomalyTime",
    "Score",
    "Reason",
)


class ResultSchemaError(ValueError):
    """Raised when a native result cannot satisfy the frozen output contract."""


def normalize_query_result(
    result: QueryResult,
    *,
    query_artifact_id: str,
    scenario_id: str,
    result_kind: ResultKind,
    policy: EvaluationPolicy,
) -> tuple[PredictionInterval, ...]:
    """Convert strict native rows into typed half-open prediction intervals."""
    require_non_empty(query_artifact_id, field_name="query_artifact_id")
    require_non_empty(scenario_id, field_name="scenario_id")
    expected_columns = (
        INTERVAL_RESULT_COLUMNS
        if result_kind is ResultKind.INTERVAL
        else POINT_RESULT_COLUMNS
    )
    if result.columns != expected_columns:
        raise ResultSchemaError(
            f"result columns must be {expected_columns}, observed {result.columns}"
        )
    predictions: list[PredictionInterval] = []
    for index, row in enumerate(result.rows):
        if set(row) != set(expected_columns):
            raise ResultSchemaError(
                f"row {index} keys differ from the required result schema"
            )
        device_id = _string(row, "DeviceId", row_index=index)
        score = _score(row["Score"], row_index=index)
        reason = _optional_string(row["Reason"], row_index=index)
        if result_kind is ResultKind.INTERVAL:
            start = _datetime(row["AnomalyStart"], field_name="AnomalyStart")
            end = _datetime(row["AnomalyEnd"], field_name="AnomalyEnd")
        else:
            start = _datetime(row["AnomalyTime"], field_name="AnomalyTime")
            end = start + timedelta(seconds=policy.point_bin_width_seconds)
        try:
            predictions.append(
                PredictionInterval(
                    prediction_id=(f"{query_artifact_id}-prediction-{index:06d}"),
                    scenario_id=scenario_id,
                    device_id=device_id,
                    start=start,
                    end=end,
                    score=score,
                    reason=reason,
                )
            )
        except ValueError as error:
            raise ResultSchemaError(f"invalid result row {index}: {error}") from error
    return tuple(predictions)


def _string(row: Mapping[str, object], key: str, *, row_index: int) -> str:
    value = row[key]
    if not isinstance(value, str) or not value.strip():
        raise ResultSchemaError(f"row {row_index} {key} must be a non-empty string")
    return value


def _optional_string(value: object, *, row_index: int) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ResultSchemaError(
            f"row {row_index} Reason must be a non-empty string or null"
        )
    return value


def _score(value: object, *, row_index: int) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ResultSchemaError(f"row {row_index} Score must be numeric or null")
    result = float(value)
    if not isfinite(result):
        raise ResultSchemaError(f"row {row_index} Score must be finite")
    return result


def _datetime(value: object, *, field_name: str) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as error:
            raise ResultSchemaError(
                f"{field_name} must be an ISO-8601 datetime"
            ) from error
    else:
        raise ResultSchemaError(f"{field_name} must be a datetime or string")
    try:
        require_utc(parsed, field_name=field_name)
    except ValueError as error:
        raise ResultSchemaError(str(error)) from error
    return parsed
