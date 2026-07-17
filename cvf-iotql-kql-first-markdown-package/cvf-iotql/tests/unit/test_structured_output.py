"""Strict first-pass JSON and KQL extraction tests."""

import hashlib

import pytest

from cvf_iotql.models import (
    StructuredOutputError,
    StructuredOutputErrorCode,
    parse_structured_output,
)
from tests.unit._baseline_fakes import ABSTENTION_OUTPUT, VALID_OUTPUT, VALID_QUERY


def test_parser_extracts_query_and_hash_without_repair() -> None:
    parsed = parse_structured_output(VALID_OUTPUT)

    assert parsed.revised_query == VALID_QUERY
    assert (
        parsed.revised_query_sha256
        == hashlib.sha256(VALID_QUERY.encode("utf-8")).hexdigest()
    )
    assert parsed.abstain is False
    assert parsed.abstain_reason is None


def test_parser_accepts_explicit_consistent_abstention() -> None:
    parsed = parse_structured_output(ABSTENTION_OUTPUT)

    assert parsed.abstain is True
    assert parsed.revised_query is None
    assert parsed.revised_query_sha256 is None
    assert parsed.abstain_reason == "OperatingMode is missing or stale."


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("not json", StructuredOutputErrorCode.JSON_DECODE),
        (f"```json\n{VALID_OUTPUT}\n```", StructuredOutputErrorCode.JSON_DECODE),
        ("[]", StructuredOutputErrorCode.ENVELOPE_TYPE),
        (
            VALID_OUTPUT.replace('"abstain_reason":null,', '"unexpected":null,'),
            StructuredOutputErrorCode.KEY_SET,
        ),
        (
            VALID_OUTPUT.replace('"abstain":false', '"abstain":0'),
            StructuredOutputErrorCode.FIELD_TYPE,
        ),
        (
            VALID_OUTPUT.replace('"change_summary":[', '"change_summary":[').replace(
                '"Preserved causal time bounds"', "7"
            ),
            StructuredOutputErrorCode.FIELD_TYPE,
        ),
        (
            VALID_OUTPUT.replace('"abstain":false', '"abstain":true'),
            StructuredOutputErrorCode.SEMANTIC,
        ),
        (
            VALID_OUTPUT.replace('"abstain_reason":null', '"abstain_reason":"no"'),
            StructuredOutputErrorCode.SEMANTIC,
        ),
    ],
)
def test_parser_rejects_wrappers_schema_drift_types_and_inconsistent_semantics(
    text: str, code: StructuredOutputErrorCode
) -> None:
    with pytest.raises(StructuredOutputError) as error_info:
        parse_structured_output(text)
    assert error_info.value.code is code
