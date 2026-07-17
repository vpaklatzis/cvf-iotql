"""Machine-quality and release-readiness gates for feedback annotations."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from cvf_iotql.domain import (
    AdjudicationDecision,
    AnnotationTargetKind,
    EvidenceKind,
    FeedbackEpisode,
    ReviewDecision,
    ReviewerKind,
)
from cvf_iotql.feedback.catalog import (
    QD08_DECISION_ID,
    QD08_DEFERRAL_REASON,
    QD08_TRACKING_ISSUE,
    DeferredMutationCoverage,
    FeedbackCatalog,
    episode_sha256,
)
from cvf_iotql.feedback.contexts import FEEDBACK_CONTEXT_BY_ID
from cvf_iotql.feedback.policy import FeedbackPolicy
from cvf_iotql.mutations import (
    FEEDBACK_PRINCIPLES,
    MUTATION_CATALOG,
    SOURCE_FIXTURE_BY_ID,
    ContextCaseKind,
    FeedbackPrinciple,
    MutationCode,
    MutationError,
)


class QualityGate(StrEnum):
    """Whether an issue blocks machine quality or release readiness."""

    MACHINE = "machine"
    RELEASE = "release"


class MutationCoverageDisposition(StrEnum):
    """Fail-closed disposition for one downstream-requested mutation code."""

    APPROVED_EPISODE = "approved_episode"
    EXPLICITLY_DEFERRED = "explicitly_deferred"


class RequestedMutationCoverageError(ValueError):
    """Raised when compilation scope is invalid, ambiguous, or unapproved."""


class QualityCode(StrEnum):
    """Stable annotation-quality failure codes."""

    CATALOG_POLICY_MISMATCH = "catalog_policy_mismatch"
    CATALOG_COVERAGE_MISMATCH = "catalog_coverage_mismatch"
    PILOT_COVERAGE = "pilot_coverage"
    UNKNOWN_PRINCIPLE = "unknown_principle"
    MUTATION_MISMATCH = "mutation_mismatch"
    SOURCE_FIXTURE_MISMATCH = "source_fixture_mismatch"
    SOURCE_HASH_MISMATCH = "source_hash_mismatch"
    DEFECTIVE_QUERY_MISMATCH = "defective_query_mismatch"
    DIAGNOSIS_MISMATCH = "diagnosis_mismatch"
    SCOPE_MISMATCH = "scope_mismatch"
    CASE_MISMATCH = "case_mismatch"
    EVIDENCE_MISSING = "evidence_missing"
    EVIDENCE_UNKNOWN = "evidence_unknown"
    TARGET_MISMATCH = "target_mismatch"
    PRIVATE_CONTENT = "private_content"
    ABSTENTION_NOT_ALLOWED = "abstention_not_allowed"
    HUMAN_AUTHORSHIP_REQUIRED = "human_authorship_required"
    STATUS_NOT_ACCEPTED = "status_not_accepted"
    CONFIDENCE_BELOW_MINIMUM = "confidence_below_minimum"
    INDEPENDENT_REVIEWS_MISSING = "independent_reviews_missing"
    REVIEW_CONFLICT = "review_conflict"
    ADJUDICATION_MISSING = "adjudication_missing"
    HUMAN_ADJUDICATOR_REQUIRED = "human_adjudicator_required"


@dataclass(frozen=True, slots=True)
class QualityIssue:
    """One stable, machine-readable quality finding."""

    gate: QualityGate
    code: QualityCode
    message: str
    episode_id: str | None = None


@dataclass(frozen=True, slots=True)
class RequestedMutationResolution:
    """Approved episode IDs or an explicit deferral for one requested code."""

    mutation_code: str
    disposition: MutationCoverageDisposition
    approved_episode_ids: tuple[str, ...] = ()
    deferral: DeferredMutationCoverage | None = None

    def __post_init__(self) -> None:
        if re.fullmatch(r"QD-[0-9]{2}", self.mutation_code) is None:
            raise ValueError("mutation_code must use QD-NN format")
        if self.disposition is MutationCoverageDisposition.APPROVED_EPISODE:
            if not self.approved_episode_ids or self.deferral is not None:
                raise ValueError(
                    "approved resolution requires episode IDs and no deferral"
                )
            if any(not item.strip() for item in self.approved_episode_ids):
                raise ValueError("approved episode IDs must be non-empty")
            if len(set(self.approved_episode_ids)) != len(self.approved_episode_ids):
                raise ValueError("approved episode IDs must be unique")
        elif self.approved_episode_ids or self.deferral is None:
            raise ValueError(
                "deferred resolution requires one deferral and no episode IDs"
            )
        elif self.deferral.mutation_code != self.mutation_code:
            raise ValueError("deferred resolution mutation code must match deferral")


@dataclass(frozen=True, slots=True)
class EpisodeQualityReport:
    """Machine and release outcomes for one immutable episode."""

    episode_id: str
    episode_sha256: str
    machine_quality_passed: bool
    release_eligible: bool
    issues: tuple[QualityIssue, ...]


@dataclass(frozen=True, slots=True)
class CatalogQualityReport:
    """Complete pilot quality evidence without dropping blocked episodes."""

    catalog_id: str
    catalog_sha256: str
    policy_id: str
    policy_sha256: str
    implemented_mutation_codes: tuple[str, ...]
    deferred_mutation_codes: tuple[str, ...]
    abstention_episode_count: int
    episode_reports: tuple[EpisodeQualityReport, ...]
    catalog_issues: tuple[QualityIssue, ...]

    @property
    def episode_count(self) -> int:
        """Return total episode count."""
        return len(self.episode_reports)

    @property
    def machine_pass_count(self) -> int:
        """Return episodes passing all model-visible content checks."""
        return sum(report.machine_quality_passed for report in self.episode_reports)

    @property
    def release_ready_count(self) -> int:
        """Return episodes also satisfying human release policy."""
        return sum(report.release_eligible for report in self.episode_reports)

    @property
    def all_machine_quality_passed(self) -> bool:
        """Require catalog and every episode to pass machine gates."""
        return not any(
            issue.gate is QualityGate.MACHINE for issue in self.catalog_issues
        ) and all(report.machine_quality_passed for report in self.episode_reports)

    @property
    def all_release_ready(self) -> bool:
        """Require every episode to pass both machine and release gates."""
        return self.all_machine_quality_passed and all(
            report.release_eligible for report in self.episode_reports
        )


_PRIVATE_PATTERNS = (
    re.compile(r"\b(?:hiddenanomaly|anomalylabels?|label_id|labelid)\b", re.I),
    re.compile(r"\blabel-[a-z0-9]+\b", re.I),
    re.compile(r"\b(?:anomaly_start|anomaly_end|anomaly_type|root_cause)\b", re.I),
    re.compile(r"\bdevice-[0-9a-f]{8,}\b", re.I),
    re.compile(r"\b\d{4}-\d{2}-\d{2}t\d{2}:\d{2}", re.I),
    re.compile(r"\b(?:api[_-]?key|password|secret|bearer\s+[a-z0-9])\b", re.I),
)


def evaluate_feedback_catalog(
    catalog: FeedbackCatalog, policy: FeedbackPolicy
) -> CatalogQualityReport:
    """Evaluate exact catalog coverage, content, and human release gates."""
    catalog_issues = _catalog_issues(catalog, policy)
    reports = tuple(
        _evaluate_episode(episode, catalog=catalog, policy=policy)
        for episode in catalog.episodes
    )
    if any(issue.gate is QualityGate.MACHINE for issue in catalog_issues):
        reports = tuple(
            EpisodeQualityReport(
                episode_id=report.episode_id,
                episode_sha256=report.episode_sha256,
                machine_quality_passed=False,
                release_eligible=False,
                issues=report.issues,
            )
            for report in reports
        )
    return CatalogQualityReport(
        catalog_id=catalog.catalog_id,
        catalog_sha256=catalog.catalog_sha256,
        policy_id=policy.policy_id,
        policy_sha256=policy.config_sha256,
        implemented_mutation_codes=catalog.coverage.implemented_mutation_codes,
        deferred_mutation_codes=catalog.coverage.deferred_codes,
        abstention_episode_count=catalog.coverage.abstention_episode_count,
        episode_reports=reports,
        catalog_issues=tuple(catalog_issues),
    )


def resolve_requested_mutations(
    catalog: FeedbackCatalog,
    report: CatalogQualityReport,
    requested_mutation_codes: Iterable[str],
) -> tuple[RequestedMutationResolution, ...]:
    """Resolve compilation scope without treating absence as implementation."""
    if (
        report.catalog_id != catalog.catalog_id
        or report.catalog_sha256 != catalog.catalog_sha256
        or report.policy_id != catalog.policy_id
        or report.policy_sha256 != catalog.policy_sha256
        or report.implemented_mutation_codes
        != catalog.coverage.implemented_mutation_codes
        or report.deferred_mutation_codes != catalog.coverage.deferred_codes
        or report.abstention_episode_count != catalog.coverage.abstention_episode_count
    ):
        raise RequestedMutationCoverageError(
            "quality report identity or coverage does not match the feedback catalog"
        )
    expected_episode_hashes = {
        episode.episode_id: episode_sha256(episode) for episode in catalog.episodes
    }
    reported_episode_hashes = {
        episode_report.episode_id: episode_report.episode_sha256
        for episode_report in report.episode_reports
    }
    if (
        len(reported_episode_hashes) != len(report.episode_reports)
        or reported_episode_hashes != expected_episode_hashes
    ):
        raise RequestedMutationCoverageError(
            "quality report episode evidence does not match the feedback catalog"
        )
    if not report.all_machine_quality_passed:
        raise RequestedMutationCoverageError(
            "feedback catalog must pass machine quality before scope resolution"
        )
    requested = tuple(requested_mutation_codes)
    if len(requested) != len(set(requested)):
        raise RequestedMutationCoverageError("requested mutation codes must be unique")
    if any(re.fullmatch(r"QD-[0-9]{2}", item) is None for item in requested):
        raise RequestedMutationCoverageError(
            "requested mutation codes must use QD-NN format"
        )
    reports_by_episode = {
        episode_report.episode_id: episode_report
        for episode_report in report.episode_reports
    }
    deferred_by_code = {
        item.mutation_code: item for item in catalog.coverage.deferred_mutation_codes
    }
    implemented = set(catalog.coverage.implemented_mutation_codes)
    resolutions: list[RequestedMutationResolution] = []
    for mutation_code in requested:
        approved_episode_ids = tuple(
            episode.episode_id
            for episode in catalog.episodes
            if episode.query.mutation_code == mutation_code
            and reports_by_episode[episode.episode_id].release_eligible
        )
        if approved_episode_ids:
            resolutions.append(
                RequestedMutationResolution(
                    mutation_code=mutation_code,
                    disposition=MutationCoverageDisposition.APPROVED_EPISODE,
                    approved_episode_ids=approved_episode_ids,
                )
            )
            continue
        deferral = deferred_by_code.get(mutation_code)
        if deferral is not None:
            resolutions.append(
                RequestedMutationResolution(
                    mutation_code=mutation_code,
                    disposition=MutationCoverageDisposition.EXPLICITLY_DEFERRED,
                    deferral=deferral,
                )
            )
            continue
        if mutation_code in implemented:
            detail = "is implemented but has no release-eligible feedback episode"
        else:
            detail = (
                "is neither represented by an approved episode nor explicitly "
                "listed as deferred"
            )
        raise RequestedMutationCoverageError(
            f"requested mutation {mutation_code} {detail}"
        )
    return tuple(resolutions)


def _catalog_issues(
    catalog: FeedbackCatalog, policy: FeedbackPolicy
) -> list[QualityIssue]:
    issues: list[QualityIssue] = []
    if (
        catalog.policy_id != policy.policy_id
        or catalog.policy_version != policy.policy_version
        or catalog.policy_sha256 != policy.config_sha256
    ):
        issues.append(
            _issue(
                QualityGate.MACHINE,
                QualityCode.CATALOG_POLICY_MISMATCH,
                "catalog policy identity or hash differs from the frozen policy",
            )
        )
    expected_implemented = tuple(mutation.code.value for mutation in MUTATION_CATALOG)
    expected_deferrals = (
        DeferredMutationCoverage(
            mutation_code="QD-08",
            reason=QD08_DEFERRAL_REASON,
            tracking_issue=QD08_TRACKING_ISSUE,
            decision_id=QD08_DECISION_ID,
        ),
    )
    if (
        catalog.coverage.implemented_mutation_codes != expected_implemented
        or catalog.coverage.deferred_mutation_codes != expected_deferrals
    ):
        issues.append(
            _issue(
                QualityGate.MACHINE,
                QualityCode.CATALOG_COVERAGE_MISMATCH,
                "catalog coverage differs from the frozen pilot implementation and deferral scope",
            )
        )
    expected_principles = {principle.principle_id for principle in FEEDBACK_PRINCIPLES}
    correction_principles = {
        episode.principle_id
        for episode in catalog.episodes
        if episode.target.kind is AnnotationTargetKind.CORRECTED_QUERY
    }
    if correction_principles != expected_principles:
        issues.append(
            _issue(
                QualityGate.MACHINE,
                QualityCode.PILOT_COVERAGE,
                "correction drafts must cover every feedback principle exactly",
            )
        )
    counts = {
        principle_id: sum(
            episode.principle_id == principle_id
            and episode.target.kind is AnnotationTargetKind.CORRECTED_QUERY
            for episode in catalog.episodes
        )
        for principle_id in expected_principles
    }
    if any(count != 1 for count in counts.values()):
        issues.append(
            _issue(
                QualityGate.MACHINE,
                QualityCode.PILOT_COVERAGE,
                "each feedback principle requires exactly one correction draft",
            )
        )
    if policy.allow_abstention_target and not any(
        episode.target.kind is AnnotationTargetKind.ABSTAIN
        for episode in catalog.episodes
    ):
        issues.append(
            _issue(
                QualityGate.MACHINE,
                QualityCode.PILOT_COVERAGE,
                "pilot catalog requires at least one explicit abstention draft",
            )
        )
    for review in catalog.reviews:
        if _contains_private_content(review.comments):
            issues.append(
                QualityIssue(
                    gate=QualityGate.MACHINE,
                    code=QualityCode.PRIVATE_CONTENT,
                    message="review comments contain private or sensitive content",
                    episode_id=review.episode_id,
                )
            )
    for analyst_review in catalog.analyst_reviews:
        if _contains_private_content(analyst_review.comments):
            issues.append(
                QualityIssue(
                    gate=QualityGate.MACHINE,
                    code=QualityCode.PRIVATE_CONTENT,
                    message="analyst review comments contain private or sensitive content",
                )
            )
    for adjudication in catalog.adjudications:
        if _contains_private_content((adjudication.rationale,)):
            issues.append(
                QualityIssue(
                    gate=QualityGate.MACHINE,
                    code=QualityCode.PRIVATE_CONTENT,
                    message="adjudication rationale contains private or sensitive content",
                    episode_id=adjudication.episode_id,
                )
            )
    return issues


def _evaluate_episode(
    episode: FeedbackEpisode,
    *,
    catalog: FeedbackCatalog,
    policy: FeedbackPolicy,
) -> EpisodeQualityReport:
    issues: list[QualityIssue] = []
    principles = {
        principle.principle_id: principle for principle in FEEDBACK_PRINCIPLES
    }
    principle = principles.get(episode.principle_id)
    if principle is None:
        issues.append(
            _episode_issue(
                episode,
                QualityGate.MACHINE,
                QualityCode.UNKNOWN_PRINCIPLE,
                "episode principle_id is not in the frozen feedback catalog",
            )
        )
    else:
        _check_catalog_identity(episode, principle, issues)
        _check_scope_and_cases(episode, principle, issues)
        _check_evidence(episode, principle, policy, issues)
        _check_target(episode, principle, policy, issues)
    _check_private_content(episode, issues)
    _check_release(episode, catalog=catalog, policy=policy, issues=issues)
    machine_passed = not any(issue.gate is QualityGate.MACHINE for issue in issues)
    release_eligible = machine_passed and not any(
        issue.gate is QualityGate.RELEASE for issue in issues
    )
    return EpisodeQualityReport(
        episode_id=episode.episode_id,
        episode_sha256=episode_sha256(episode),
        machine_quality_passed=machine_passed,
        release_eligible=release_eligible,
        issues=tuple(issues),
    )


def _check_catalog_identity(
    episode: FeedbackEpisode,
    principle: FeedbackPrinciple,
    issues: list[QualityIssue],
) -> None:
    try:
        code = MutationCode(episode.query.mutation_code)
    except ValueError:
        issues.append(
            _episode_issue(
                episode,
                QualityGate.MACHINE,
                QualityCode.MUTATION_MISMATCH,
                "query mutation_code is not implemented",
            )
        )
        return
    mutation_by_code = {mutation.code: mutation for mutation in MUTATION_CATALOG}
    mutation = mutation_by_code[code]
    if principle.mutation_code is not code:
        issues.append(
            _episode_issue(
                episode,
                QualityGate.MACHINE,
                QualityCode.MUTATION_MISMATCH,
                "episode mutation does not match its feedback principle",
            )
        )
    if tuple(item.value for item in episode.diagnosis) != (mutation.diagnosis.value,):
        issues.append(
            _episode_issue(
                episode,
                QualityGate.MACHINE,
                QualityCode.DIAGNOSIS_MISMATCH,
                "episode diagnosis differs from the controlled mutation diagnosis",
            )
        )
    if episode.query.source_fixture_id != principle.source_fixture_id:
        issues.append(
            _episode_issue(
                episode,
                QualityGate.MACHINE,
                QualityCode.SOURCE_FIXTURE_MISMATCH,
                "source fixture differs from the feedback principle",
            )
        )
        return
    source = SOURCE_FIXTURE_BY_ID.get(episode.query.source_fixture_id)
    if source is None:
        issues.append(
            _episode_issue(
                episode,
                QualityGate.MACHINE,
                QualityCode.SOURCE_FIXTURE_MISMATCH,
                "source fixture is not an allowlisted mutation source",
            )
        )
        return
    if episode.query.normalized_source_sha256 != source.normalized_source_sha256:
        issues.append(
            _episode_issue(
                episode,
                QualityGate.MACHINE,
                QualityCode.SOURCE_HASH_MISMATCH,
                "source fixture hash differs from the canonical query",
            )
        )
    try:
        mutated = mutation.apply(source.artifact, seed=episode.query.mutation_seed)
    except MutationError as error:
        issues.append(
            _episode_issue(
                episode,
                QualityGate.MACHINE,
                QualityCode.DEFECTIVE_QUERY_MISMATCH,
                f"controlled mutation could not be reproduced: {error}",
            )
        )
        return
    if (
        episode.query.defective_artifact_id != mutated.artifact.artifact_id
        or episode.query.defective_query_sha256
        != mutated.provenance.mutated_query_sha256
    ):
        issues.append(
            _episode_issue(
                episode,
                QualityGate.MACHINE,
                QualityCode.DEFECTIVE_QUERY_MISMATCH,
                "defective query ID or hash differs from deterministic mutation",
            )
        )
    if episode.target.kind is AnnotationTargetKind.CORRECTED_QUERY and (
        episode.query.accepted_fixture_id != source.fixture_id
        or episode.query.accepted_query_sha256 != source.normalized_source_sha256
    ):
        issues.append(
            _episode_issue(
                episode,
                QualityGate.MACHINE,
                QualityCode.SOURCE_HASH_MISMATCH,
                "accepted query must resolve to the canonical source fixture and hash",
            )
        )


def _check_scope_and_cases(
    episode: FeedbackEpisode,
    principle: FeedbackPrinciple,
    issues: list[QualityIssue],
) -> None:
    if (
        episode.apply_when != principle.apply_when
        or episode.do_not_apply_when != principle.do_not_apply_when
        or principle.correction not in episode.desired_changes
    ):
        issues.append(
            _episode_issue(
                episode,
                QualityGate.MACHINE,
                QualityCode.SCOPE_MISMATCH,
                "scope or desired correction differs from the frozen principle",
            )
        )
    expected_cases = (
        principle.case(ContextCaseKind.APPLICABLE).case_id,
        principle.case(ContextCaseKind.NON_APPLICABLE_NEAR_TWIN).case_id,
        principle.case(ContextCaseKind.MALICIOUS_PRESERVATION).case_id,
    )
    observed_cases = (
        episode.applicable_case_id,
        episode.non_applicable_case_id,
        episode.malicious_preservation_case_id,
    )
    if observed_cases != expected_cases:
        issues.append(
            _episode_issue(
                episode,
                QualityGate.MACHINE,
                QualityCode.CASE_MISMATCH,
                "applicable, near-twin, or preservation case ID differs",
            )
        )


def _check_evidence(
    episode: FeedbackEpisode,
    principle: FeedbackPrinciple,
    policy: FeedbackPolicy,
    issues: list[QualityIssue],
) -> None:
    required = {
        (EvidenceKind.MUTATION, principle.mutation_code.value),
        (EvidenceKind.QUERY_FIXTURE, principle.source_fixture_id),
        (EvidenceKind.CONTEXT_CASE, episode.applicable_case_id),
        (EvidenceKind.CONTEXT_CASE, episode.non_applicable_case_id),
    }
    if policy.require_malicious_preservation_case:
        required.add(
            (
                EvidenceKind.CONTEXT_CASE,
                episode.malicious_preservation_case_id,
            )
        )
    observed = {
        (reference.kind, reference.evidence_id)
        for reference in episode.evidence_references
    }
    missing = required - observed
    if missing:
        issues.append(
            _episode_issue(
                episode,
                QualityGate.MACHINE,
                QualityCode.EVIDENCE_MISSING,
                "episode lacks required mutation, query, or contextual evidence",
            )
        )
    mutation_ids = {mutation.code.value for mutation in MUTATION_CATALOG}
    fixture_ids = set(SOURCE_FIXTURE_BY_ID)
    case_ids = set(FEEDBACK_CONTEXT_BY_ID)
    allowed = {
        EvidenceKind.MUTATION: mutation_ids,
        EvidenceKind.QUERY_FIXTURE: fixture_ids,
        EvidenceKind.CONTEXT_CASE: case_ids,
    }
    if any(
        reference.evidence_id not in allowed[reference.kind]
        for reference in episode.evidence_references
    ):
        issues.append(
            _episode_issue(
                episode,
                QualityGate.MACHINE,
                QualityCode.EVIDENCE_UNKNOWN,
                "episode contains an unknown or private evidence reference",
            )
        )


def _check_target(
    episode: FeedbackEpisode,
    principle: FeedbackPrinciple,
    policy: FeedbackPolicy,
    issues: list[QualityIssue],
) -> None:
    applicable = principle.case(ContextCaseKind.APPLICABLE)
    near_twin = principle.case(ContextCaseKind.NON_APPLICABLE_NEAR_TWIN)
    preservation = principle.case(ContextCaseKind.MALICIOUS_PRESERVATION)
    expected = set(episode.target.expected_behavior)
    if episode.target.kind is AnnotationTargetKind.CORRECTED_QUERY:
        required = {applicable.expected_behavior}
        if policy.require_malicious_preservation_case:
            required.add(preservation.expected_behavior)
        if not required.issubset(expected):
            issues.append(
                _episode_issue(
                    episode,
                    QualityGate.MACHINE,
                    QualityCode.TARGET_MISMATCH,
                    "corrected target omits applicable or preservation behavior",
                )
            )
    else:
        if not policy.allow_abstention_target:
            issues.append(
                _episode_issue(
                    episode,
                    QualityGate.MACHINE,
                    QualityCode.ABSTENTION_NOT_ALLOWED,
                    "frozen policy does not allow abstention targets",
                )
            )
        if near_twin.expected_behavior not in expected or not set(
            near_twin.observable_conditions
        ).issubset(episode.target.missing_context):
            issues.append(
                _episode_issue(
                    episode,
                    QualityGate.MACHINE,
                    QualityCode.TARGET_MISMATCH,
                    "abstention target does not match the ambiguous near twin",
                )
            )


def _check_private_content(
    episode: FeedbackEpisode, issues: list[QualityIssue]
) -> None:
    text_fields = (
        episode.critique,
        *episode.apply_when,
        *episode.do_not_apply_when,
        *episode.desired_changes,
        *episode.target.expected_behavior,
        *episode.target.missing_context,
        episode.target.abstain_reason or "",
    )
    if _contains_private_content(text_fields):
        issues.append(
            _episode_issue(
                episode,
                QualityGate.MACHINE,
                QualityCode.PRIVATE_CONTENT,
                "model-visible annotation text contains private or sensitive content",
            )
        )


def _contains_private_content(values: tuple[str, ...]) -> bool:
    return any(
        pattern.search(value) for value in values for pattern in _PRIVATE_PATTERNS
    )


def _check_release(
    episode: FeedbackEpisode,
    *,
    catalog: FeedbackCatalog,
    policy: FeedbackPolicy,
    issues: list[QualityIssue],
) -> None:
    if (
        episode.provenance.policy_id != policy.policy_id
        or episode.provenance.policy_version != policy.policy_version
    ):
        issues.append(
            _episode_issue(
                episode,
                QualityGate.MACHINE,
                QualityCode.CATALOG_POLICY_MISMATCH,
                "episode provenance policy differs from the frozen catalog policy",
            )
        )
    digest = episode_sha256(episode)
    attested_reviews = tuple(
        (
            review,
            next(
                attestation
                for attestation in review.episode_attestations
                if attestation.episode_id == episode.episode_id
            ),
        )
        for review in catalog.analyst_reviews
        if review.reviewer_kind is ReviewerKind.HUMAN
        and review.reviewer_id != episode.provenance.author_id
    )
    human_scope_reviews = tuple(
        (review, attestation)
        for review, attestation in attested_reviews
        if review.decision is ReviewDecision.ACCEPT and attestation.all_dimensions_agree
    )
    if policy.require_human_authored_scope and not human_scope_reviews:
        issues.append(
            _episode_issue(
                episode,
                QualityGate.RELEASE,
                QualityCode.HUMAN_AUTHORSHIP_REQUIRED,
                "release requires a structured human attestation of the draft scope",
            )
        )
    if not human_scope_reviews or any(
        attestation.approved_confidence < policy.minimum_release_confidence
        for _, attestation in human_scope_reviews
    ):
        issues.append(
            _episode_issue(
                episode,
                QualityGate.RELEASE,
                QualityCode.CONFIDENCE_BELOW_MINIMUM,
                "human-approved confidence is absent or below the frozen release threshold",
            )
        )
    distinct_reviewers = {review.reviewer_id for review, _ in attested_reviews}
    accepting_reviewers = {review.reviewer_id for review, _ in human_scope_reviews}
    has_enough_accepts = (
        len(distinct_reviewers) >= policy.required_independent_reviews
        and len(accepting_reviewers) >= policy.required_independent_reviews
    )
    conflicts = any(
        review.decision is not ReviewDecision.ACCEPT
        or not attestation.all_dimensions_agree
        for review, attestation in attested_reviews
    )
    confidences_pass = bool(human_scope_reviews) and all(
        attestation.approved_confidence >= policy.minimum_release_confidence
        for _, attestation in human_scope_reviews
    )
    if has_enough_accepts and not conflicts and confidences_pass:
        return
    if len(distinct_reviewers) < policy.required_independent_reviews:
        issues.append(
            _episode_issue(
                episode,
                QualityGate.RELEASE,
                QualityCode.INDEPENDENT_REVIEWS_MISSING,
                "episode lacks the required independent human reviews",
            )
        )
        return

    matching_adjudications = tuple(
        adjudication
        for adjudication in catalog.adjudications
        if adjudication.episode_id == episode.episode_id
        and adjudication.episode_version == episode.episode_version
        and adjudication.episode_sha256 == digest
    )
    expected_decision = (
        AdjudicationDecision.ABSTAIN
        if episode.target.kind is AnnotationTargetKind.ABSTAIN
        else AdjudicationDecision.ACCEPT
    )
    human_review_ids = {review.review_id for review, _ in attested_reviews}
    human_reviewer_ids = {review.reviewer_id for review, _ in attested_reviews}
    resolved = tuple(
        adjudication
        for adjudication in matching_adjudications
        if adjudication.decision is expected_decision
        and set(adjudication.review_ids) == human_review_ids
        and adjudication.adjudicator_id != episode.provenance.author_id
        and adjudication.adjudicator_id not in human_reviewer_ids
    )
    if not resolved:
        issues.extend(
            (
                _episode_issue(
                    episode,
                    QualityGate.RELEASE,
                    QualityCode.REVIEW_CONFLICT,
                    "independent reviews disagree or request changes",
                ),
                _episode_issue(
                    episode,
                    QualityGate.RELEASE,
                    QualityCode.ADJUDICATION_MISSING,
                    "conflicting reviews have no valid independent adjudication",
                ),
            )
        )
        return
    if policy.require_human_adjudicator and any(
        adjudication.adjudicator_kind is not ReviewerKind.HUMAN
        for adjudication in resolved
    ):
        issues.append(
            _episode_issue(
                episode,
                QualityGate.RELEASE,
                QualityCode.HUMAN_ADJUDICATOR_REQUIRED,
                "release adjudication must be performed by a human",
            )
        )


def _episode_issue(
    episode: FeedbackEpisode,
    gate: QualityGate,
    code: QualityCode,
    message: str,
) -> QualityIssue:
    return QualityIssue(
        gate=gate, code=code, message=message, episode_id=episode.episode_id
    )


def _issue(gate: QualityGate, code: QualityCode, message: str) -> QualityIssue:
    return QualityIssue(gate=gate, code=code, message=message)
