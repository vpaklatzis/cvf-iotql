"""Deterministic controlled native-KQL mutation catalog."""

from cvf_iotql.mutations.catalog import (
    FEEDBACK_PRINCIPLES,
    MUTATION_CATALOG,
    PRINCIPLE_BY_MUTATION_CODE,
    get_mutation,
    render_mutation_catalog_markdown,
)
from cvf_iotql.mutations.engine import (
    LiteralKqlMutation,
    MutationError,
    Replacement,
    ReplacementVariant,
)
from cvf_iotql.mutations.fixtures import (
    MISSING_GAP_FIXTURE,
    RATE_DEVICE_FIXTURE,
    SOURCE_FIXTURE_BY_ID,
    SOURCE_FIXTURES,
    TEMPERATURE_STATE_FIXTURE,
    TEMPERATURE_THRESHOLD_FIXTURE,
)
from cvf_iotql.mutations.models import (
    CanonicalSourceIdentity,
    ContextCase,
    ContextCaseKind,
    FeedbackPrinciple,
    MutatedQuery,
    MutationCode,
    MutationDiagnosis,
    MutationProvenance,
    QueryMutation,
    SourcePreconditions,
)

__all__ = [
    "FEEDBACK_PRINCIPLES",
    "MISSING_GAP_FIXTURE",
    "MUTATION_CATALOG",
    "PRINCIPLE_BY_MUTATION_CODE",
    "RATE_DEVICE_FIXTURE",
    "SOURCE_FIXTURES",
    "SOURCE_FIXTURE_BY_ID",
    "TEMPERATURE_STATE_FIXTURE",
    "TEMPERATURE_THRESHOLD_FIXTURE",
    "CanonicalSourceIdentity",
    "ContextCase",
    "ContextCaseKind",
    "FeedbackPrinciple",
    "LiteralKqlMutation",
    "MutatedQuery",
    "MutationCode",
    "MutationDiagnosis",
    "MutationError",
    "MutationProvenance",
    "QueryMutation",
    "Replacement",
    "ReplacementVariant",
    "SourcePreconditions",
    "get_mutation",
    "render_mutation_catalog_markdown",
]
