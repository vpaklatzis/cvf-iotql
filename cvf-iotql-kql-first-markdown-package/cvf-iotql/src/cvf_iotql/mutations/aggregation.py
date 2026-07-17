"""Controlled grouping mutations."""

from cvf_iotql.mutations.engine import (
    LiteralKqlMutation,
    Replacement,
    ReplacementVariant,
)
from cvf_iotql.mutations.fixtures import RATE_DEVICE_FIXTURE, RATE_GROUPING_FRAGMENT
from cvf_iotql.mutations.models import (
    CanonicalSourceIdentity,
    MutationCode,
    MutationDiagnosis,
    SourcePreconditions,
)

WRONG_GROUPING = LiteralKqlMutation(
    code=MutationCode.WRONG_GROUPING,
    diagnosis=MutationDiagnosis.WRONG_GROUPING,
    operator_id="remove-device-grouping",
    source_preconditions=SourcePreconditions(
        canonical_source=CanonicalSourceIdentity(
            fixture_id=RATE_DEVICE_FIXTURE.fixture_id,
            normalized_source_sha256=(RATE_DEVICE_FIXTURE.normalized_source_sha256),
        ),
        required_fragments=(RATE_GROUPING_FRAGMENT,),
        requirements=(
            "query computes a device-partitioned average publication rate",
            "DeviceId occurs alongside TimeBin in the supported summarize grouping",
            "a correction may add DeviceId only while preserving the existing "
            "aggregation and required grouping dimensions",
        ),
    ),
    expected_behavioral_failure=(
        "the compromised publisher is diluted into a fleet mean and the bounded "
        "device-level burst is missed"
    ),
    variants=(
        ReplacementVariant(
            variant_id="fleet-average",
            replacements=(
                Replacement(
                    source=RATE_GROUPING_FRAGMENT,
                    replacement=(
                        "| summarize Rate = avg(Value) "
                        "by TimeBin = bin(EventTime, 1m)\n"
                        '| extend DeviceId = "fleet"'
                    ),
                ),
            ),
        ),
    ),
)
