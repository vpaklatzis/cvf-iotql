"""Strict retrieval-policy configuration tests."""

from pathlib import Path

import pytest

from cvf_iotql.compiler import CompiledRecordType, DatasetSplit
from cvf_iotql.retrieval import (
    RetrievalConfigurationError,
    load_retrieval_policy,
    parse_retrieval_policy,
)


def test_committed_retrieval_policy_freezes_train_only_top_two() -> None:
    first = load_retrieval_policy()
    second = load_retrieval_policy()

    assert first == second
    assert first.policy_id == "pilot-feedback-retrieval-v1"
    assert first.corpus_record_type is CompiledRecordType.SFT
    assert first.corpus_split is DatasetSplit.TRAIN
    assert first.scorer_id == "lowercase-token-set-jaccard-v1"
    assert first.top_k == 2
    assert first.minimum_score == 0.0
    assert first.exclude_current_episode is True
    assert first.tie_break_order == ("score_desc", "episode_id_asc")
    assert first.config_sha256 == (
        "28e225610af6868d9fb70625f885d776858ca3300c40307b8f7fb38805e848b1"
    )


def test_missing_retrieval_configuration_is_explained(tmp_path: Path) -> None:
    with pytest.raises(RetrievalConfigurationError, match="does not exist"):
        load_retrieval_policy(tmp_path / "missing.toml")


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        (b'corpus_split = "train"', b'corpus_split = "test"', "frozen by D-024"),
        (b"top_k = 2", b"top_k = 3", "frozen by D-024"),
        (
            b"exclude_current_episode = true",
            b"exclude_current_episode = false",
            "frozen by D-024",
        ),
        (
            b'tie_break_order = ["score_desc", "episode_id_asc"]',
            b'tie_break_order = ["episode_id_asc", "score_desc"]',
            "frozen by D-024",
        ),
    ],
)
def test_pilot_policy_rejects_unversioned_retrieval_changes(
    old: bytes, new: bytes, message: str
) -> None:
    data = Path("configs/baselines/rag-pilot.toml").read_bytes().replace(old, new)

    with pytest.raises(RetrievalConfigurationError, match=message):
        parse_retrieval_policy(data)


def test_retrieval_policy_rejects_unknown_fields() -> None:
    data = Path("configs/baselines/rag-pilot.toml").read_bytes() + b"unknown = true\n"

    with pytest.raises(RetrievalConfigurationError, match=r"extra=\['unknown'\]"):
        parse_retrieval_policy(data)
