"""Strict parsing for the versioned model-output JSON envelope."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from enum import StrEnum
from typing import cast

from cvf_iotql.models.provider import StructuredModelOutput


class StructuredOutputErrorCode(StrEnum):
    """Machine-readable structured-output failure categories."""

    JSON_DECODE = "json_decode"
    ENVELOPE_TYPE = "envelope_type"
    KEY_SET = "key_set"
    FIELD_TYPE = "field_type"
    SEMANTIC = "semantic"


class StructuredOutputError(ValueError):
    """Normalized parser failure retaining its stable category."""

    code: StructuredOutputErrorCode

    def __init__(self, code: StructuredOutputErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code


_EXPECTED_KEYS = {
    "revised_query",
    "change_summary",
    "applicability_rationale",
    "abstain",
    "abstain_reason",
}


def parse_structured_output(text: str) -> StructuredModelOutput:
    """Parse exactly one five-field JSON response without repair or coercion."""
    try:
        decoded = json.loads(text)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise StructuredOutputError(
            StructuredOutputErrorCode.JSON_DECODE,
            f"model output is not one JSON document: {error}",
        ) from error
    if not isinstance(decoded, dict):
        raise StructuredOutputError(
            StructuredOutputErrorCode.ENVELOPE_TYPE,
            "model output must be a JSON object",
        )
    raw = cast(Mapping[str, object], decoded)
    observed_keys = set(raw)
    if observed_keys != _EXPECTED_KEYS:
        missing = sorted(_EXPECTED_KEYS - observed_keys)
        extra = sorted(observed_keys - _EXPECTED_KEYS)
        raise StructuredOutputError(
            StructuredOutputErrorCode.KEY_SET,
            f"model output keys differ: missing={missing}, extra={extra}",
        )

    change_summary_value = raw["change_summary"]
    if (
        not isinstance(change_summary_value, list)
        or not change_summary_value
        or any(
            not isinstance(item, str) or not item.strip()
            for item in change_summary_value
        )
    ):
        raise StructuredOutputError(
            StructuredOutputErrorCode.FIELD_TYPE,
            "change_summary must be a non-empty array of non-empty strings",
        )
    rationale = raw["applicability_rationale"]
    if not isinstance(rationale, str) or not rationale.strip():
        raise StructuredOutputError(
            StructuredOutputErrorCode.FIELD_TYPE,
            "applicability_rationale must be a non-empty string",
        )
    abstain = raw["abstain"]
    if not isinstance(abstain, bool):
        raise StructuredOutputError(
            StructuredOutputErrorCode.FIELD_TYPE,
            "abstain must be a boolean",
        )
    revised_query = raw["revised_query"]
    abstain_reason = raw["abstain_reason"]

    if abstain:
        if revised_query is not None:
            raise StructuredOutputError(
                StructuredOutputErrorCode.SEMANTIC,
                "abstention output must set revised_query to null",
            )
        if not isinstance(abstain_reason, str) or not abstain_reason.strip():
            raise StructuredOutputError(
                StructuredOutputErrorCode.SEMANTIC,
                "abstention output requires a non-empty abstain_reason",
            )
        query_hash = None
    else:
        if not isinstance(revised_query, str) or not revised_query.strip():
            raise StructuredOutputError(
                StructuredOutputErrorCode.SEMANTIC,
                "non-abstention output requires a non-empty revised_query",
            )
        if abstain_reason is not None:
            raise StructuredOutputError(
                StructuredOutputErrorCode.SEMANTIC,
                "non-abstention output must set abstain_reason to null",
            )
        query_hash = hashlib.sha256(revised_query.encode("utf-8")).hexdigest()

    return StructuredModelOutput(
        revised_query=revised_query,
        revised_query_sha256=query_hash,
        change_summary=tuple(cast(list[str], change_summary_value)),
        applicability_rationale=rationale,
        abstain=abstain,
        abstain_reason=abstain_reason,
    )
