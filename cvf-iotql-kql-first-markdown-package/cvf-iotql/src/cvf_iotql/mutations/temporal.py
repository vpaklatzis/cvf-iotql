"""Controlled time-bin and timestamp mutations."""

from cvf_iotql.mutations.engine import (
    LiteralKqlMutation,
    Replacement,
    ReplacementVariant,
)
from cvf_iotql.mutations.fixtures import RATE_DEVICE_FIXTURE, RATE_TIME_BIN_FRAGMENT
from cvf_iotql.mutations.models import (
    CanonicalSourceIdentity,
    MutationCode,
    MutationDiagnosis,
    SourcePreconditions,
)

WRONG_TIME_BIN = LiteralKqlMutation(
    code=MutationCode.WRONG_TIME_BIN,
    diagnosis=MutationDiagnosis.WRONG_TIME_BIN,
    operator_id="coarsen-event-time-bin",
    source_preconditions=SourcePreconditions(
        canonical_source=CanonicalSourceIdentity(
            fixture_id=RATE_DEVICE_FIXTURE.fixture_id,
            normalized_source_sha256=(RATE_DEVICE_FIXTURE.normalized_source_sha256),
        ),
        required_fragments=(RATE_TIME_BIN_FRAGMENT,),
        requirements=(
            "query uses one-minute bins for a bounded publication-rate burst",
            "the source groups on EventTime",
        ),
    ),
    expected_behavioral_failure=(
        "the short device-level publication burst is averaged into a coarse "
        "window and no longer crosses the source threshold"
    ),
    variants=(
        ReplacementVariant(
            variant_id="thirty-minute-bin",
            replacements=(
                Replacement(
                    source=RATE_TIME_BIN_FRAGMENT,
                    replacement="bin(EventTime, 30m)",
                ),
            ),
        ),
        ReplacementVariant(
            variant_id="one-hour-bin",
            replacements=(
                Replacement(
                    source=RATE_TIME_BIN_FRAGMENT,
                    replacement="bin(EventTime, 1h)",
                ),
            ),
        ),
    ),
)

WRONG_TIMESTAMP = LiteralKqlMutation(
    code=MutationCode.WRONG_TIMESTAMP,
    diagnosis=MutationDiagnosis.WRONG_TIMESTAMP,
    operator_id="substitute-ingestion-time",
    source_preconditions=SourcePreconditions(
        canonical_source=CanonicalSourceIdentity(
            fixture_id=RATE_DEVICE_FIXTURE.fixture_id,
            normalized_source_sha256=(RATE_DEVICE_FIXTURE.normalized_source_sha256),
        ),
        required_fragments=(RATE_TIME_BIN_FRAGMENT,),
        requirements=(
            "query analyzes device observations by EventTime",
            "EventTime and IngestionTime remain distinct schema fields",
            "IngestionTime is retained as the analysis_end availability cutoff",
        ),
    ),
    expected_behavioral_failure=(
        "late arrival shifts the malicious publication burst into later bins and "
        "misstates when device behavior occurred"
    ),
    variants=(
        ReplacementVariant(
            variant_id="ingestion-time-bin",
            replacements=(
                Replacement(
                    source=RATE_TIME_BIN_FRAGMENT,
                    replacement="bin(IngestionTime, 1m)",
                ),
            ),
        ),
    ),
)
