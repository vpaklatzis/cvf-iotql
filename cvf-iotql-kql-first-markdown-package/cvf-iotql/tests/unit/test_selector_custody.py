"""Schema and runtime tests for behavior-aware selector prohibitions."""

from __future__ import annotations

from pathlib import Path

import pytest

from cvf_iotql.baselines.selector_custody import (
    BehaviorAwareSelectorUse,
    SelectorCustodyError,
    load_behavior_aware_selector_use_policy,
    require_behavior_aware_selector_use,
    require_complete_seed_reporting,
)
from cvf_iotql.compiler import DatasetSplit


def test_selector_custody_policy_is_fail_closed_and_train_validation_only() -> None:
    policy = load_behavior_aware_selector_use_policy()

    assert policy.allowed_source_splits == (
        DatasetSplit.TRAIN,
        DatasetSplit.VALIDATION,
    )
    assert policy.allowed_uses == (
        BehaviorAwareSelectorUse.ENGINEERING_TRAIN_VALIDATION_DIAGNOSTIC,
    )
    assert len(policy.prohibited_uses) == 9
    assert policy.all_preregistered_seeds_must_be_reported is True


@pytest.mark.parametrize(
    "prohibited_use",
    [
        BehaviorAwareSelectorUse.FINAL_TEST_CANDIDATE_SELECTION,
        BehaviorAwareSelectorUse.SCIENTIFIC_CHECKPOINT_SELECTION,
        BehaviorAwareSelectorUse.EARLY_STOPPING,
        BehaviorAwareSelectorUse.HYPERPARAMETER_SELECTION,
        BehaviorAwareSelectorUse.REPORTED_SEED_SELECTION,
        BehaviorAwareSelectorUse.PREREGISTERED_SEED_SUPPRESSION,
        BehaviorAwareSelectorUse.FINAL_TEST_RESPONSE_REPAIR,
        BehaviorAwareSelectorUse.FINAL_TEST_RESPONSE_REPLACEMENT,
        BehaviorAwareSelectorUse.POST_HOC_FINAL_TEST_CANDIDATE_SUBSTITUTION,
    ],
)
def test_every_behavior_aware_prohibited_use_fails_at_runtime(
    prohibited_use: BehaviorAwareSelectorUse,
) -> None:
    policy = load_behavior_aware_selector_use_policy()

    with pytest.raises(SelectorCustodyError, match="is prohibited"):
        require_behavior_aware_selector_use(
            policy,
            requested_use=prohibited_use,
            source_split=DatasetSplit.TRAIN,
        )


def test_engineering_diagnostic_is_allowed_only_on_train_or_validation() -> None:
    policy = load_behavior_aware_selector_use_policy()
    for split in (DatasetSplit.TRAIN, DatasetSplit.VALIDATION):
        require_behavior_aware_selector_use(
            policy,
            requested_use=(
                BehaviorAwareSelectorUse.ENGINEERING_TRAIN_VALIDATION_DIAGNOSTIC
            ),
            source_split=split,
        )

    with pytest.raises(SelectorCustodyError, match="train or validation"):
        require_behavior_aware_selector_use(
            policy,
            requested_use=(
                BehaviorAwareSelectorUse.ENGINEERING_TRAIN_VALIDATION_DIAGNOSTIC
            ),
            source_split=DatasetSplit.TEST,
        )


@pytest.mark.parametrize(
    "reported",
    [
        (13001, 13002),
        (13001,),
        (13002, 13001, 13003),
        (13001, 13002, 13002),
    ],
)
def test_seed_reporting_rejects_selection_suppression_reordering_and_duplicates(
    reported: tuple[int, ...],
) -> None:
    policy = load_behavior_aware_selector_use_policy()

    with pytest.raises(SelectorCustodyError):
        require_complete_seed_reporting(
            policy,
            preregistered_seeds=(13001, 13002, 13003),
            reported_seeds=reported,
        )


def test_seed_reporting_accepts_every_preregistered_seed_in_frozen_order() -> None:
    policy = load_behavior_aware_selector_use_policy()

    require_complete_seed_reporting(
        policy,
        preregistered_seeds=(13001, 13002, 13003),
        reported_seeds=(13001, 13002, 13003),
    )


def test_selector_policy_schema_rejects_unexpected_key(tmp_path: Path) -> None:
    source = Path(
        "configs/evaluation/behavior-aware-selector-use-custody-v1.toml"
    ).read_text(encoding="utf-8")
    changed = tmp_path / "changed.toml"
    changed.write_text(source + "unexpected = true\n", encoding="utf-8")

    with pytest.raises(SelectorCustodyError, match="keys differ"):
        load_behavior_aware_selector_use_policy(changed)
