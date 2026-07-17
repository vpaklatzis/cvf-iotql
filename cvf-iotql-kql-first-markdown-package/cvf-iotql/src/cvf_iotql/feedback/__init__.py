"""Versioned annotation loading and quality gates; compilation begins in issue 010."""

from cvf_iotql.feedback.catalog import (
    DEFAULT_FEEDBACK_CATALOG,
    FeedbackCatalog,
    FeedbackCatalogError,
    canonical_sha256,
    episode_sha256,
    load_feedback_catalog,
)
from cvf_iotql.feedback.policy import (
    DEFAULT_FEEDBACK_POLICY,
    FeedbackPolicy,
    FeedbackPolicyError,
    load_feedback_policy,
)
from cvf_iotql.feedback.quality import (
    CatalogQualityReport,
    EpisodeQualityReport,
    QualityCode,
    QualityGate,
    QualityIssue,
    evaluate_feedback_catalog,
)

__all__ = [
    "DEFAULT_FEEDBACK_CATALOG",
    "DEFAULT_FEEDBACK_POLICY",
    "CatalogQualityReport",
    "EpisodeQualityReport",
    "FeedbackCatalog",
    "FeedbackCatalogError",
    "FeedbackPolicy",
    "FeedbackPolicyError",
    "QualityCode",
    "QualityGate",
    "QualityIssue",
    "canonical_sha256",
    "episode_sha256",
    "evaluate_feedback_catalog",
    "load_feedback_catalog",
    "load_feedback_policy",
]
