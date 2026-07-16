"""Unit tests for conservative native KQL policy checks."""

import pytest

from cvf_iotql.backends.kql.validation import validate_kql


def issue_codes(query: str) -> set[str]:
    return {issue.code for issue in validate_kql(query).issues}


def test_normal_read_only_query_passes_static_policy() -> None:
    result = validate_kql(
        "IoTTelemetry | where Metric == 'temperature' | summarize count()"
    )

    assert result.valid is True
    assert result.issues == ()


@pytest.mark.parametrize(
    "query, expected_code",
    [
        (".drop table IoTTelemetry", "management_command"),
        ("IoTTelemetry; .show tables", "management_command"),
        ("HiddenAnomalyIntervals | count", "hidden_label_reference"),
        ("externaldata(x:string)['https://example.invalid']", "external_access"),
        ("cluster('remote').database('db').T", "remote_access"),
        ("evaluate python(typeof(*), 'print(1)')", "sandbox_plugin"),
        ("declare query_parameters(x:long); print x", "parameter_declaration"),
        (
            "let IoTTelemetry = range x from 1 to 2 step 1; IoTTelemetry",
            "telemetry_rebind",
        ),
        ('table("IoTTelemetry") | count', "dynamic_table_reference"),
        ("IoTTelemetry | union *", "wildcard_entity_scan"),
        ("search *", "wildcard_entity_scan"),
    ],
)
def test_unsafe_query_construct_is_rejected(query: str, expected_code: str) -> None:
    assert expected_code in issue_codes(query)
