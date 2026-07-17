"""Controlled operating-state and threshold-context mutations."""

from cvf_iotql.mutations.engine import (
    LiteralKqlMutation,
    Replacement,
    ReplacementVariant,
)
from cvf_iotql.mutations.fixtures import (
    STATE_THRESHOLD_FRAGMENT,
    TEMPERATURE_STATE_FIXTURE,
    TEMPERATURE_STATE_FRAGMENT,
    TEMPERATURE_THRESHOLD_FIXTURE,
)
from cvf_iotql.mutations.models import (
    CanonicalSourceIdentity,
    MutationCode,
    MutationDiagnosis,
    SourcePreconditions,
)

MISSING_OPERATING_STATE_CONTEXT = LiteralKqlMutation(
    code=MutationCode.MISSING_OPERATING_STATE_CONTEXT,
    diagnosis=MutationDiagnosis.MISSING_OPERATING_STATE_CONTEXT,
    operator_id="remove-cooling-state-predicate",
    source_preconditions=SourcePreconditions(
        canonical_source=CanonicalSourceIdentity(
            fixture_id=TEMPERATURE_STATE_FIXTURE.fixture_id,
            normalized_source_sha256=(
                TEMPERATURE_STATE_FIXTURE.normalized_source_sha256
            ),
        ),
        required_fragments=(TEMPERATURE_STATE_FRAGMENT,),
        requirements=(
            "query is scoped to Celsius sterilizer temperature",
            "query requires cooling state satisfying "
            "operating-mode-freshness-pilot-v1 before applying the threshold",
        ),
    ),
    expected_behavioral_failure=(
        "normal high temperature during heating and sterilizing is returned as "
        "suspicious alongside elevated cooling temperature"
    ),
    variants=(
        ReplacementVariant(
            variant_id="value-only-threshold",
            replacements=(
                Replacement(
                    source=TEMPERATURE_STATE_FRAGMENT,
                    replacement="| where Value > 110.0",
                ),
            ),
        ),
    ),
)

GLOBAL_THRESHOLD = LiteralKqlMutation(
    code=MutationCode.GLOBAL_THRESHOLD,
    diagnosis=MutationDiagnosis.GLOBAL_THRESHOLD,
    operator_id="replace-state-thresholds-with-global-bound",
    source_preconditions=SourcePreconditions(
        canonical_source=CanonicalSourceIdentity(
            fixture_id=TEMPERATURE_THRESHOLD_FIXTURE.fixture_id,
            normalized_source_sha256=(
                TEMPERATURE_THRESHOLD_FIXTURE.normalized_source_sha256
            ),
        ),
        required_fragments=(STATE_THRESHOLD_FRAGMENT,),
        requirements=(
            "query computes an upper temperature bound from OperatingMode",
            "OperatingMode remains query-visible after the mutation",
            "temperature unit and asset family are controlled by the source fixture",
        ),
    ),
    expected_behavioral_failure=(
        "one global upper bound flags normal heating and sterilizing values that "
        "the source handles with state-conditioned thresholds"
    ),
    variants=(
        ReplacementVariant(
            variant_id="global-105c",
            replacements=(
                Replacement(
                    source=STATE_THRESHOLD_FRAGMENT,
                    replacement="| extend ExpectedUpper = 105.0",
                ),
            ),
        ),
        ReplacementVariant(
            variant_id="global-110c",
            replacements=(
                Replacement(
                    source=STATE_THRESHOLD_FRAGMENT,
                    replacement="| extend ExpectedUpper = 110.0",
                ),
            ),
        ),
    ),
)
