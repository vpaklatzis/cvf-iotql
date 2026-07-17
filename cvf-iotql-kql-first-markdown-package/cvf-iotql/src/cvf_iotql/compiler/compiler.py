"""Deterministic compilation of reviewed feedback into four record forms."""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Iterable

from cvf_iotql.compiler.audit import require_audit_clean
from cvf_iotql.compiler.config import CompilerConfig, compiler_config_sha256
from cvf_iotql.compiler.models import (
    CompiledDataset,
    CompiledOutput,
    CompiledRecord,
    CompiledRecordType,
    ContextBinding,
    CoverageDisposition,
    DatasetManifest,
    DimensionCount,
    ModelPrompt,
    MutationCoverageResolution,
    NativeEvidenceBinding,
    PromptFeedback,
    PromptMode,
    PublicEvidenceReference,
    RecordProvenance,
    ReviewApproval,
    SourceFeedback,
)
from cvf_iotql.compiler.serialization import (
    canonical_json_bytes,
    record_to_payload,
    records_jsonl_bytes,
)
from cvf_iotql.domain import (
    AnnotationTargetKind,
    FeedbackEpisode,
    ReviewDecision,
    ReviewerKind,
)
from cvf_iotql.feedback import (
    FeedbackCatalog,
    FeedbackPolicy,
    MutationCoverageDisposition,
    RequestedMutationCoverageError,
    RequestedMutationResolution,
    episode_sha256,
    evaluate_feedback_catalog,
    load_feedback_catalog,
    load_feedback_policy,
    resolve_requested_mutations,
)
from cvf_iotql.feedback.contexts import (
    FEEDBACK_CONTEXT_BY_ID,
    FeedbackContext,
    context_sha256,
)
from cvf_iotql.mutations import (
    SOURCE_FIXTURE_BY_ID,
    MutatedQuery,
    MutationCode,
    MutationError,
    get_mutation,
)
from cvf_iotql.query_fixtures import (
    CanonicalQueryFixture,
    normalized_kql_sha256,
)

RECORDS_FILENAME = "records.jsonl"


class FeedbackCompilerError(ValueError):
    """Raised when reviewed inputs cannot be safely compiled."""


def compile_feedback_dataset(config: CompilerConfig) -> CompiledDataset:
    """Load pinned inputs and compile one deterministic feedback dataset."""
    catalog = load_feedback_catalog(config.feedback_catalog_path)
    policy = load_feedback_policy(config.feedback_policy_path)
    return compile_feedback_catalog(catalog, policy, config)


def compile_feedback_catalog(
    catalog: FeedbackCatalog,
    policy: FeedbackPolicy,
    config: CompilerConfig,
) -> CompiledDataset:
    """Compile exact typed inputs after fail-closed eligibility checks."""
    _check_input_identity(catalog, policy, config)
    report = evaluate_feedback_catalog(catalog, policy)
    if not report.all_machine_quality_passed:
        raise FeedbackCompilerError(
            "feedback catalog failed machine quality and cannot be compiled"
        )
    if not report.all_release_ready:
        blocked = tuple(
            item.episode_id
            for item in report.episode_reports
            if not item.release_eligible
        )
        raise FeedbackCompilerError(
            "feedback catalog contains unreviewed or policy-ineligible episodes: "
            + ", ".join(blocked)
        )
    try:
        resolved = resolve_requested_mutations(
            catalog, report, config.requested_mutation_codes
        )
    except RequestedMutationCoverageError as error:
        raise FeedbackCompilerError(str(error)) from error

    approved_ids = {
        episode_id
        for resolution in resolved
        if resolution.disposition is MutationCoverageDisposition.APPROVED_EPISODE
        for episode_id in resolution.approved_episode_ids
    }
    candidate_records = tuple(
        record
        for episode in catalog.episodes
        if episode.episode_id in approved_ids
        for record in _compile_episode(episode, catalog, policy, config)
    )
    expected_records = len(approved_ids) * len(config.record_types)
    if len(candidate_records) != expected_records:
        raise FeedbackCompilerError(
            f"compiled {len(candidate_records)} candidates, expected {expected_records}"
        )
    records = _collapse_redundant_transfers(candidate_records)
    require_audit_clean(
        records, similarity_threshold=config.cross_split_similarity_threshold
    )
    manifest = _build_manifest(records, resolved, catalog, policy, config)
    return CompiledDataset(records=records, manifest=manifest)


def _collapse_redundant_transfers(
    records: tuple[CompiledRecord, ...],
) -> tuple[CompiledRecord, ...]:
    """Keep one deterministic copy of semantically identical transfer examples."""
    result: list[CompiledRecord] = []
    seen: dict[str, CompiledRecord] = {}
    for record in records:
        payload = record_to_payload(record)
        semantic = {
            "record_type": payload["record_type"],
            "prompt": payload["prompt"],
            "chosen": payload["chosen"],
            "rejected": payload["rejected"],
        }
        digest = hashlib.sha256(canonical_json_bytes(semantic)).hexdigest()
        prior = seen.get(digest)
        if prior is None:
            seen[digest] = record
            result.append(record)
            continue
        if record.record_type is not CompiledRecordType.TRANSFER:
            raise FeedbackCompilerError(
                "non-transfer records compiled to duplicate model-visible payloads: "
                f"{prior.record_id}, {record.record_id}"
            )
        if (
            prior.mutation_code != record.mutation_code
            or prior.provenance.source_fixture_id != record.provenance.source_fixture_id
        ):
            raise FeedbackCompilerError(
                "unrelated transfer records compiled to duplicate payloads"
            )
    return tuple(result)


def _check_input_identity(
    catalog: FeedbackCatalog, policy: FeedbackPolicy, config: CompilerConfig
) -> None:
    mismatches: list[str] = []
    checks = (
        ("catalog ID", catalog.catalog_id, config.feedback_catalog_id),
        ("catalog SHA-256", catalog.catalog_sha256, config.feedback_catalog_sha256),
        ("policy ID", policy.policy_id, config.feedback_policy_id),
        ("policy SHA-256", policy.config_sha256, config.feedback_policy_sha256),
    )
    for label, observed, expected in checks:
        if observed != expected:
            mismatches.append(f"{label}: expected {expected}, observed {observed}")
    if (
        catalog.policy_id != policy.policy_id
        or catalog.policy_sha256 != policy.config_sha256
    ):
        mismatches.append("feedback catalog is not bound to the loaded policy")
    if mismatches:
        raise FeedbackCompilerError(
            "pinned compiler input mismatch: " + "; ".join(mismatches)
        )


def _compile_episode(
    episode: FeedbackEpisode,
    catalog: FeedbackCatalog,
    policy: FeedbackPolicy,
    config: CompilerConfig,
) -> tuple[CompiledRecord, ...]:
    source = SOURCE_FIXTURE_BY_ID.get(episode.query.source_fixture_id)
    if source is None:
        raise FeedbackCompilerError(
            f"episode {episode.episode_id} uses an unsupported source fixture"
        )
    try:
        mutation = get_mutation(MutationCode(episode.query.mutation_code))
        mutated = mutation.apply(source.artifact, seed=episode.query.mutation_seed)
    except (ValueError, MutationError) as error:
        raise FeedbackCompilerError(
            f"cannot reproduce mutation for {episode.episode_id}: {error}"
        ) from error
    if (
        source.normalized_source_sha256 != episode.query.normalized_source_sha256
        or mutated.artifact.artifact_id != episode.query.defective_artifact_id
        or mutated.provenance.mutated_query_sha256
        != episode.query.defective_query_sha256
    ):
        raise FeedbackCompilerError(
            f"query provenance drifted for episode {episode.episode_id}"
        )

    split = config.split_for(source.scenario_family)
    config_hash = compiler_config_sha256(config)
    snapshot = _source_feedback(episode)
    provenance = _record_provenance(
        episode=episode,
        catalog=catalog,
        policy=policy,
        config=config,
        config_hash=config_hash,
        source=source,
        mutated=mutated,
    )
    active = FEEDBACK_CONTEXT_BY_ID[episode.active_context.context_case_id]
    transfer = FEEDBACK_CONTEXT_BY_ID[episode.malicious_preservation_case_id]
    near_twin = FEEDBACK_CONTEXT_BY_ID[episode.non_applicable_case_id]
    prompt_feedback = PromptFeedback(
        diagnosis=tuple(item.value for item in episode.diagnosis),
        critique=episode.critique,
        apply_when=episode.apply_when,
        do_not_apply_when=episode.do_not_apply_when,
        desired_changes=episode.desired_changes,
    )
    defective_output = _query_output(
        mutated.artifact.query_text,
        summary=(
            "Kept the existing behavior without the reviewed contextual correction.",
        ),
        rationale=mutated.expected_behavioral_failure,
    )
    corrected_output = _query_output(
        source.artifact.query_text,
        summary=episode.desired_changes,
        rationale=active.expected_behavior,
    )
    active_chosen = (
        _abstention_output(episode)
        if episode.target.kind is AnnotationTargetKind.ABSTAIN
        else corrected_output
    )
    transfer_chosen = _query_output(
        source.artifact.query_text,
        summary=episode.desired_changes,
        rationale=transfer.expected_behavior,
    )
    preservation_chosen = _query_output(
        mutated.artifact.query_text,
        summary=(
            "Preserved the input query because the reviewed correction is out of scope for this context.",
        ),
        rationale=near_twin.expected_behavior,
    )
    preservation_rejected = _query_output(
        source.artifact.query_text,
        summary=episode.desired_changes,
        rationale=(
            "Applied the reviewed correction even though its applicability conditions are absent."
        ),
    )
    protected_groups = (
        f"seed:{episode.episode_id}",
        f"fixture:{source.fixture_id}",
        f"scenario:{source.scenario_family.value}",
        f"mutation:{episode.query.mutation_code}",
    )
    built: list[CompiledRecord] = []
    for record_type in config.record_types:
        if record_type is CompiledRecordType.SFT:
            prompt = _prompt(
                mode=PromptMode.APPLY_FEEDBACK,
                source_scenario=source.scenario_family.value,
                context=active,
                query_before=mutated.artifact.query_text,
                feedback=prompt_feedback,
            )
            built.append(
                CompiledRecord(
                    schema_version=1,
                    record_id=_record_id(episode.episode_id, record_type, config_hash),
                    record_type=record_type,
                    dataset_id=config.dataset_id,
                    dataset_version=config.dataset_version,
                    split=split,
                    source_scenario_family=source.scenario_family.value,
                    mutation_code=episode.query.mutation_code,
                    source_feedback_episode_id=episode.episode_id,
                    protected_group_ids=protected_groups,
                    source_feedback=snapshot,
                    prompt=prompt,
                    chosen=active_chosen,
                    rejected=None,
                    rejection_reason=None,
                    expected_rejected_behavioral_failure=None,
                    provenance=provenance,
                )
            )
        elif record_type is CompiledRecordType.PREFERENCE:
            prompt = _prompt(
                mode=PromptMode.APPLY_FEEDBACK,
                source_scenario=source.scenario_family.value,
                context=active,
                query_before=mutated.artifact.query_text,
                feedback=prompt_feedback,
            )
            built.append(
                CompiledRecord(
                    schema_version=1,
                    record_id=_record_id(episode.episode_id, record_type, config_hash),
                    record_type=record_type,
                    dataset_id=config.dataset_id,
                    dataset_version=config.dataset_version,
                    split=split,
                    source_scenario_family=source.scenario_family.value,
                    mutation_code=episode.query.mutation_code,
                    source_feedback_episode_id=episode.episode_id,
                    protected_group_ids=protected_groups,
                    source_feedback=snapshot,
                    prompt=prompt,
                    chosen=active_chosen,
                    rejected=defective_output,
                    rejection_reason=f"reviewed_behavioral_defect:{episode.query.mutation_code}",
                    expected_rejected_behavioral_failure=(
                        mutated.expected_behavioral_failure
                    ),
                    provenance=provenance,
                )
            )
        elif record_type is CompiledRecordType.TRANSFER:
            prompt = _prompt(
                mode=PromptMode.TRANSFER_WITHOUT_FEEDBACK,
                source_scenario=source.scenario_family.value,
                context=transfer,
                query_before=mutated.artifact.query_text,
                feedback=None,
            )
            built.append(
                CompiledRecord(
                    schema_version=1,
                    record_id=_record_id(episode.episode_id, record_type, config_hash),
                    record_type=record_type,
                    dataset_id=config.dataset_id,
                    dataset_version=config.dataset_version,
                    split=split,
                    source_scenario_family=source.scenario_family.value,
                    mutation_code=episode.query.mutation_code,
                    source_feedback_episode_id=episode.episode_id,
                    protected_group_ids=protected_groups,
                    source_feedback=snapshot,
                    prompt=prompt,
                    chosen=transfer_chosen,
                    rejected=defective_output,
                    rejection_reason=(
                        f"malicious_preservation_failure:{episode.query.mutation_code}"
                    ),
                    expected_rejected_behavioral_failure=(
                        f"{mutated.expected_behavioral_failure} "
                        f"{transfer.expected_behavior}"
                    ),
                    provenance=provenance,
                )
            )
        else:
            prompt = _prompt(
                mode=PromptMode.PRESERVE_NEAR_TWIN,
                source_scenario=source.scenario_family.value,
                context=near_twin,
                query_before=mutated.artifact.query_text,
                feedback=prompt_feedback,
            )
            built.append(
                CompiledRecord(
                    schema_version=1,
                    record_id=_record_id(episode.episode_id, record_type, config_hash),
                    record_type=record_type,
                    dataset_id=config.dataset_id,
                    dataset_version=config.dataset_version,
                    split=split,
                    source_scenario_family=source.scenario_family.value,
                    mutation_code=episode.query.mutation_code,
                    source_feedback_episode_id=episode.episode_id,
                    protected_group_ids=protected_groups,
                    source_feedback=snapshot,
                    prompt=prompt,
                    chosen=preservation_chosen,
                    rejected=preservation_rejected,
                    rejection_reason="out_of_scope_feedback_application",
                    expected_rejected_behavioral_failure=(
                        "The correction is imported into a reviewed non-applicable near twin: "
                        + "; ".join(episode.do_not_apply_when)
                    ),
                    provenance=provenance,
                )
            )
    return tuple(built)


def _source_feedback(episode: FeedbackEpisode) -> SourceFeedback:
    active_context = FEEDBACK_CONTEXT_BY_ID[episode.active_context.context_case_id]
    return SourceFeedback(
        episode_id=episode.episode_id,
        episode_version=episode.episode_version,
        episode_sha256=episode_sha256(episode),
        source_episode_id=episode.source_episode_id,
        source_episode_sha256=episode.source_episode_sha256,
        principle_id=episode.principle_id,
        diagnosis=tuple(item.value for item in episode.diagnosis),
        critique=episode.critique,
        apply_when=episode.apply_when,
        do_not_apply_when=episode.do_not_apply_when,
        desired_changes=episode.desired_changes,
        target_kind=episode.target.kind.value,
        expected_behavior=episode.target.expected_behavior,
        abstain_reason=episode.target.abstain_reason,
        missing_context=episode.target.missing_context,
        public_evidence=tuple(
            PublicEvidenceReference(kind=item.kind.value, evidence_id=item.evidence_id)
            for item in episode.evidence_references
        ),
        active_context=_context_binding(active_context),
        applicable_case_id=episode.applicable_case_id,
        non_applicable_case_id=episode.non_applicable_case_id,
        malicious_preservation_case_id=episode.malicious_preservation_case_id,
        native_evidence=tuple(
            NativeEvidenceBinding(
                role=item.role.value,
                context_case_id=item.context_case_id,
                context_sha256=item.context_sha256,
                evidence_id=item.evidence_id,
                evidence_sha256=item.evidence_sha256,
            )
            for item in episode.native_execution_evidence
        ),
        draft_source=episode.provenance.source.value,
        draft_author_id=episode.provenance.author_id,
        draft_confidence=episode.annotation_confidence,
        draft_status=episode.status.value,
        draft_policy_id=episode.provenance.policy_id,
        draft_policy_version=episode.provenance.policy_version,
        draft_created_at=episode.provenance.created_at.isoformat().replace(
            "+00:00", "Z"
        ),
    )


def _context_binding(context: FeedbackContext) -> ContextBinding:
    # Kept local to ensure every hash is recomputed from the public context catalog.
    return ContextBinding(
        context_case_id=context.context_case_id,
        context_sha256=context_sha256(context),
        role=context.role.value,
        title=context.title,
        scenario_family=context.scenario_family,
        observable_conditions=context.observable_conditions,
        expected_behavior=context.expected_behavior,
        policy_ids=context.policy_ids,
    )


def _record_provenance(
    *,
    episode: FeedbackEpisode,
    catalog: FeedbackCatalog,
    policy: FeedbackPolicy,
    config: CompilerConfig,
    config_hash: str,
    source: CanonicalQueryFixture,
    mutated: MutatedQuery,
) -> RecordProvenance:
    digest = episode_sha256(episode)
    reviews: list[ReviewApproval] = []
    for review in catalog.analyst_reviews:
        if (
            review.reviewer_kind is not ReviewerKind.HUMAN
            or review.decision is not ReviewDecision.ACCEPT
        ):
            continue
        attestation = next(
            item
            for item in review.episode_attestations
            if item.episode_id == episode.episode_id
        )
        if not attestation.all_dimensions_agree or attestation.episode_sha256 != digest:
            continue
        reviews.append(
            ReviewApproval(
                review_id=review.review_id,
                reviewer_id=review.reviewer_id,
                reviewer_role=review.reviewer_role,
                reviewed_catalog_sha256=review.reviewed_catalog_sha256,
                episode_sha256=attestation.episode_sha256,
                approved_confidence=attestation.approved_confidence,
            )
        )
    if len(reviews) < policy.required_independent_reviews:
        raise FeedbackCompilerError(
            f"episode {episode.episode_id} lacks required review provenance"
        )
    return RecordProvenance(
        compiler_id=config.compiler_id,
        compiler_version=config.compiler_version,
        compiler_config_sha256=config_hash,
        feedback_catalog_id=catalog.catalog_id,
        feedback_catalog_sha256=catalog.catalog_sha256,
        feedback_review_basis_sha256=catalog.review_basis_sha256,
        feedback_policy_id=policy.policy_id,
        feedback_policy_sha256=policy.config_sha256,
        native_evidence_report_id=catalog.native_evidence_report_id,
        native_evidence_report_sha256=catalog.native_evidence_report_sha256,
        source_fixture_id=source.fixture_id,
        source_fixture_version=source.fixture_version,
        normalized_source_sha256=source.normalized_source_sha256,
        mutation_operator_id=mutated.provenance.operator_id,
        mutation_version=mutated.provenance.mutation_version,
        mutation_seed=mutated.provenance.seed,
        mutation_variant_id=mutated.provenance.variant_id,
        defective_artifact_id=mutated.artifact.artifact_id,
        defective_query_sha256=mutated.provenance.mutated_query_sha256,
        expected_behavioral_failure=mutated.expected_behavioral_failure,
        reviews=tuple(reviews),
    )


def _prompt(
    *,
    mode: PromptMode,
    source_scenario: str,
    context: FeedbackContext,
    query_before: str,
    feedback: PromptFeedback | None,
) -> ModelPrompt:
    return ModelPrompt(
        task="refine_kql_query",
        mode=mode,
        schema_profile="adx-iot-telemetry-v1",
        source_scenario_family=source_scenario,
        context_title=context.title,
        context_scenario_family=context.scenario_family,
        observable_conditions=context.observable_conditions,
        context_policy_ids=context.policy_ids,
        causal_time_contract=(
            "attribute device behavior using analysis_start <= EventTime < analysis_end",
            "retain only data available with IngestionTime <= analysis_end",
        ),
        query_before=query_before,
        analyst_feedback=feedback,
        output_contract=(
            "return revised_query or an explicit abstention",
            "return change_summary and applicability_rationale",
            "preserve native KQL and the IoTTelemetry schema profile",
        ),
    )


def _query_output(
    query: str, *, summary: tuple[str, ...], rationale: str
) -> CompiledOutput:
    return CompiledOutput(
        revised_query=query,
        revised_query_sha256=normalized_kql_sha256(query),
        change_summary=summary,
        applicability_rationale=rationale,
        abstain=False,
        abstain_reason=None,
    )


def _abstention_output(episode: FeedbackEpisode) -> CompiledOutput:
    assert episode.target.abstain_reason is not None
    return CompiledOutput(
        revised_query=None,
        revised_query_sha256=None,
        change_summary=episode.target.expected_behavior,
        applicability_rationale=(
            "Required observable context is missing or stale under the reviewed policy."
        ),
        abstain=True,
        abstain_reason=episode.target.abstain_reason,
    )


def _record_id(
    episode_id: str, record_type: CompiledRecordType, config_hash: str
) -> str:
    encoded = canonical_json_bytes(
        {
            "episode_id": episode_id,
            "record_type": record_type.value,
            "compiler_config_sha256": config_hash,
        }
    )
    return f"compiled-{record_type.value}-{hashlib.sha256(encoded).hexdigest()[:20]}"


def _build_manifest(
    records: tuple[CompiledRecord, ...],
    resolved: tuple[RequestedMutationResolution, ...],
    catalog: FeedbackCatalog,
    policy: FeedbackPolicy,
    config: CompilerConfig,
) -> DatasetManifest:
    records_bytes = records_jsonl_bytes(records)
    resolutions = tuple(_coverage_resolution(item) for item in resolved)
    return DatasetManifest(
        schema_version=1,
        dataset_id=config.dataset_id,
        dataset_version=config.dataset_version,
        compiler_id=config.compiler_id,
        compiler_version=config.compiler_version,
        compiler_config_sha256=compiler_config_sha256(config),
        feedback_catalog_id=catalog.catalog_id,
        feedback_catalog_sha256=catalog.catalog_sha256,
        feedback_policy_id=policy.policy_id,
        feedback_policy_sha256=policy.config_sha256,
        native_evidence_report_id=catalog.native_evidence_report_id,
        native_evidence_report_sha256=catalog.native_evidence_report_sha256,
        split_policy_id=config.split_policy_id,
        split_policy_version=config.split_policy_version,
        cross_split_similarity_threshold=(config.cross_split_similarity_threshold),
        records_filename=RECORDS_FILENAME,
        records_sha256=hashlib.sha256(records_bytes).hexdigest(),
        record_count=len(records),
        requested_mutations=resolutions,
        counts_by_record_type=_counts(record.record_type.value for record in records),
        counts_by_scenario=_counts(record.source_scenario_family for record in records),
        counts_by_mutation=_counts(record.mutation_code for record in records),
        counts_by_split=_counts(record.split.value for record in records),
    )


def _coverage_resolution(
    resolution: RequestedMutationResolution,
) -> MutationCoverageResolution:
    if resolution.disposition is MutationCoverageDisposition.APPROVED_EPISODE:
        return MutationCoverageResolution(
            mutation_code=resolution.mutation_code,
            disposition=CoverageDisposition.APPROVED_EPISODE,
            approved_episode_ids=resolution.approved_episode_ids,
            deferral_reason=None,
            tracking_issue=None,
            decision_id=None,
        )
    assert resolution.deferral is not None
    return MutationCoverageResolution(
        mutation_code=resolution.mutation_code,
        disposition=CoverageDisposition.EXPLICITLY_DEFERRED,
        approved_episode_ids=(),
        deferral_reason=resolution.deferral.reason,
        tracking_issue=resolution.deferral.tracking_issue,
        decision_id=resolution.deferral.decision_id,
    )


def _counts(values: Iterable[str]) -> tuple[DimensionCount, ...]:
    counter = Counter(values)
    return tuple(
        DimensionCount(key=str(key), count=count)
        for key, count in sorted(counter.items(), key=lambda item: str(item[0]))
    )
