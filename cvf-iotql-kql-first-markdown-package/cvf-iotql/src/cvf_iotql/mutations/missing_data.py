"""Controlled missing-observation mutations."""

from cvf_iotql.mutations.engine import (
    LiteralKqlMutation,
    Replacement,
    ReplacementVariant,
)
from cvf_iotql.mutations.fixtures import MISSING_GAP_FIXTURE, MISSING_NULL_FRAGMENT
from cvf_iotql.mutations.models import (
    CanonicalSourceIdentity,
    MutationCode,
    MutationDiagnosis,
    SourcePreconditions,
)

MISSING_AS_ZERO = LiteralKqlMutation(
    code=MutationCode.MISSING_AS_ZERO,
    diagnosis=MutationDiagnosis.MISSING_AS_ZERO,
    operator_id="coerce-absent-observation-to-zero",
    source_preconditions=SourcePreconditions(
        canonical_source=CanonicalSourceIdentity(
            fixture_id=MISSING_GAP_FIXTURE.fixture_id,
            normalized_source_sha256=(MISSING_GAP_FIXTURE.normalized_source_sha256),
        ),
        required_fragments=(MISSING_NULL_FRAGMENT,),
        requirements=(
            "query left-joins expected sequence positions to observed flow rows",
            "absent observations remain null before the gap predicate",
        ),
    ),
    expected_behavioral_failure=(
        "zero coercion erases null outage slots so the communication gap query "
        "returns no missing observations"
    ),
    variants=(
        ReplacementVariant(
            variant_id="coalesce-zero",
            replacements=(
                Replacement(
                    source=MISSING_NULL_FRAGMENT,
                    replacement=("| extend SeriesValue = coalesce(ObservedValue, 0.0)"),
                ),
            ),
        ),
    ),
)
