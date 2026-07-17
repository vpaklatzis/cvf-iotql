"""Leakage-safe paired case derivation from compiled reviewed feedback."""

from __future__ import annotations

from collections import defaultdict

from cvf_iotql.baselines.models import BaselineCase
from cvf_iotql.compiler import CompiledDataset, CompiledRecord, CompiledRecordType


class BaselineCaseError(ValueError):
    """Raised when compiled records cannot form one safe paired case per seed."""


def build_baseline_cases(dataset: CompiledDataset) -> tuple[BaselineCase, ...]:
    """Select exactly one public SFT prompt for every approved source episode."""
    records_by_episode: dict[str, list[CompiledRecord]] = defaultdict(list)
    for record in dataset.records:
        records_by_episode[record.source_feedback_episode_id].append(record)

    cases: list[BaselineCase] = []
    for episode_id in sorted(records_by_episode):
        episode_records = records_by_episode[episode_id]
        splits = {record.split for record in episode_records}
        protected_groups = {record.protected_group_ids for record in episode_records}
        source_identities = {
            (
                record.dataset_id,
                record.dataset_version,
                record.source_scenario_family,
                record.mutation_code,
            )
            for record in episode_records
        }
        if (
            len(splits) != 1
            or len(protected_groups) != 1
            or len(source_identities) != 1
        ):
            raise BaselineCaseError(
                f"source episode crosses protected baseline boundaries: {episode_id}"
            )
        sft_records = [
            record
            for record in episode_records
            if record.record_type is CompiledRecordType.SFT
        ]
        if len(sft_records) != 1:
            raise BaselineCaseError(
                f"source episode requires exactly one SFT baseline prompt: {episode_id}"
            )
        source = sft_records[0]
        cases.append(
            BaselineCase(
                schema_version=1,
                case_id=f"baseline-{episode_id}-v1",
                source_record_id=source.record_id,
                source_feedback_episode_id=episode_id,
                dataset_id=source.dataset_id,
                dataset_version=source.dataset_version,
                dataset_records_sha256=dataset.manifest.records_sha256,
                split=source.split,
                source_scenario_family=source.source_scenario_family,
                mutation_code=source.mutation_code,
                protected_group_ids=source.protected_group_ids,
                prompt=source.prompt,
            )
        )
    if not cases:
        raise BaselineCaseError("compiled dataset contains no baseline SFT cases")
    if len({case.case_id for case in cases}) != len(cases):
        raise BaselineCaseError("baseline case identifiers must be unique")
    return tuple(cases)
