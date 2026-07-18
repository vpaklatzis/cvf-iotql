from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest

from cvf_iotql.feedback.operational import (
    load_operational_projection,
    operational_feedback_payload,
)
from cvf_iotql.training.models import PromptContract
from cvf_iotql.training.preregistration import validate_preregistration_candidate
from cvf_iotql.training.prompt_review import (
    OLD_PACKET_SHA256,
    OLD_REVIEW_PACKET_PATH,
    PROJECTION_FILE_SHA256,
    PROJECTION_PATH,
    PROMPT_REVIEW_PATH,
    SUCCESSOR_PREREGISTRATION_PATH,
    build_framework_input_manifest,
    build_principle_coverage_matrix,
)
from cvf_iotql.training.split_artifacts import (
    SplitArtifactError,
    SplitTrainingArtifact,
    SplitTrainingRecord,
    audit_split_model_visible_rows,
    build_successor_train_artifact,
    load_split_training_artifact,
    operational_training_prompt_payload,
    split_model_visible_findings,
    write_split_training_artifact,
)

SOURCE_TRAIN = Path("data/model_inputs/pilot-operational-v1/train/artifact.json")


class _FakeProcessor:
    def apply_chat_template(
        self,
        messages: list[dict[str, str]],
        *,
        tokenize: bool,
        add_generation_prompt: bool,
        enable_thinking: bool,
    ) -> str:
        assert tokenize is False
        assert add_generation_prompt is True
        assert enable_thinking is False
        turns = "\n".join(f"<{item['role']}>\n{item['content']}" for item in messages)
        return turns + "\n<|channel>thought\n<channel|>"


@pytest.fixture
def successor() -> SplitTrainingArtifact:
    source_bytes = SOURCE_TRAIN.read_bytes()
    return build_successor_train_artifact(
        load_split_training_artifact(SOURCE_TRAIN),
        source_file_sha256=hashlib.sha256(source_bytes).hexdigest(),
        projection=load_operational_projection(PROJECTION_PATH),
    )


def test_historical_packet_and_projection_remain_byte_identical() -> None:
    assert hashlib.sha256(OLD_REVIEW_PACKET_PATH.read_bytes()).hexdigest() == (
        OLD_PACKET_SHA256
    )
    assert hashlib.sha256(PROJECTION_PATH.read_bytes()).hexdigest() == (
        PROJECTION_FILE_SHA256
    )


def test_successor_contracts_render_six_conditioned_and_three_feedback_free(
    successor: SplitTrainingArtifact,
) -> None:
    projection = load_operational_projection(PROJECTION_PATH)
    selected = [
        successor.records_by_id[record_id]
        for record_id in successor.contextual_selected_record_ids
    ]
    conditioned = [
        item
        for item in selected
        if item.prompt_contract is PromptContract.FEEDBACK_CONDITIONED
    ]
    transfers = [
        item
        for item in selected
        if item.prompt_contract is PromptContract.FEEDBACK_FREE_TRANSFER
    ]
    assert len(conditioned) == 6
    assert len(transfers) == 3

    for record in selected:
        payload = operational_training_prompt_payload(record.prompt)
        serialized = json.dumps(payload, sort_keys=True)
        context = payload["operational_context"]
        assert isinstance(context, dict)
        assert context["operational_task"]
        assert "scenario_family" not in context
        assert "prompt_contract" not in serialized
        assert "near_twin" not in serialized
        assert "near twin" not in serialized
        if record.prompt_contract is PromptContract.FEEDBACK_FREE_TRANSFER:
            assert "analyst_feedback" not in payload
        else:
            projected = projection.records_by_source_episode[
                record.source_feedback_episode_id
            ]
            assert payload["analyst_feedback"] == operational_feedback_payload(
                projected.model_visible
            )
    hourly = successor.records_by_id["compiled-preservation-5937c3ed009a45dbeae7"]
    hourly_payload = operational_training_prompt_payload(hourly.prompt)
    hourly_context = hourly_payload["operational_context"]
    assert isinstance(hourly_context, dict)
    assert "hourly batch report" in hourly_context["operational_task"]
    hourly_query = hourly_payload["query_before"]
    assert isinstance(hourly_query, str)
    assert "bin(EventTime, 1h)" in hourly_query
    audit_split_model_visible_rows(successor, projection=projection)


def test_feedback_conditioned_prompt_fails_when_feedback_is_missing(
    successor: SplitTrainingArtifact,
) -> None:
    record = next(
        item
        for item in successor.records
        if item.prompt_contract is PromptContract.FEEDBACK_CONDITIONED
    )
    contaminated = replace(record, prompt=replace(record.prompt, analyst_feedback=None))
    artifact = _replace_record(successor, contaminated)
    with pytest.raises(SplitArtifactError, match="lacks approved feedback"):
        audit_split_model_visible_rows(artifact)


def test_transfer_prompt_fails_when_feedback_is_present(
    successor: SplitTrainingArtifact,
) -> None:
    transfer = next(
        item
        for item in successor.records
        if item.prompt_contract is PromptContract.FEEDBACK_FREE_TRANSFER
    )
    projected = load_operational_projection(PROJECTION_PATH).records_by_source_episode[
        transfer.source_feedback_episode_id
    ]
    contaminated = replace(
        transfer,
        prompt=replace(transfer.prompt, analyst_feedback=projected.model_visible),
    )
    artifact = _replace_record(successor, contaminated)
    with pytest.raises(SplitArtifactError, match="contains analyst feedback"):
        audit_split_model_visible_rows(artifact)


def test_role_bearing_task_fails_but_neutral_operational_tasks_pass(
    successor: SplitTrainingArtifact,
) -> None:
    transfer = next(
        item
        for item in successor.records
        if item.prompt_contract is PromptContract.FEEDBACK_FREE_TRANSFER
    )
    contaminated = replace(
        transfer,
        prompt=replace(
            transfer.prompt,
            operational_task="Render the hourly_batch_reporting_near_twin case.",
        ),
    )
    artifact = _replace_record(successor, contaminated)
    with pytest.raises(SplitArtifactError, match="construction role"):
        audit_split_model_visible_rows(artifact)
    audit_split_model_visible_rows(
        successor, projection=load_operational_projection(PROJECTION_PATH)
    )


def test_identical_prompts_cannot_have_incompatible_targets(
    successor: SplitTrainingArtifact,
) -> None:
    transfers = [
        item
        for item in successor.records
        if item.prompt_contract is PromptContract.FEEDBACK_FREE_TRANSFER
    ]
    contaminated = replace(transfers[1], prompt=transfers[0].prompt)
    artifact = _replace_record(successor, contaminated)
    findings = split_model_visible_findings(artifact)
    assert any("incompatible targets" in item for item in findings)


def test_coverage_matches_frozen_manifest_without_rebalancing(
    successor: SplitTrainingArtifact,
) -> None:
    matrix = build_principle_coverage_matrix(successor)
    assert matrix["coverage_exactly_matches_frozen_split_manifest"] is True
    assert matrix["split_membership_modified"] is False
    split_coverage = cast(list[dict[str, object]], matrix["split_coverage"])
    coverage = {cast(str, item["split"]): item for item in split_coverage}
    assert coverage["train"]["mutation_codes"] == ["QD-01", "QD-02", "QD-10"]
    assert coverage["validation"]["mutation_codes"] == ["QD-07", "QD-09"]
    assert coverage["test"]["mutation_codes"] == ["QD-05"]
    scope = cast(dict[str, object], matrix["protocol_measurement_scope"])
    assert scope["measures"] == ["cross_principle_generalization"]


def test_successor_round_trips_and_framework_hashes_are_deterministic(
    successor: SplitTrainingArtifact,
    tmp_path: Path,
) -> None:
    path = tmp_path / "train" / "artifact.json"
    file_hash = write_split_training_artifact(path, successor)
    assert file_hash == hashlib.sha256(path.read_bytes()).hexdigest()
    assert load_split_training_artifact(path) == successor
    first, prompts = build_framework_input_manifest(path, processor=_FakeProcessor())
    second, second_prompts = build_framework_input_manifest(
        path, processor=_FakeProcessor()
    )
    assert first == second
    assert prompts == second_prompts
    assert first["framework_record_count"] == 9
    assert first["prompt_contract_counts"] == {
        "feedback_conditioned": 6,
        "feedback_free_transfer": 3,
    }


def test_committed_prompt_packet_has_exact_contract_counts_and_zero_findings() -> None:
    packet = json.loads(PROMPT_REVIEW_PATH.read_bytes())
    assert packet["review_status"] == "pending_human_review"
    assert packet["scientific_training_authorized"] is False
    assert packet["semantic_lint_report"]["finding_count"] == 0
    prompts = packet["rendered_train_prompts"]
    assert len(prompts["feedback_conditioned_record_ids"]) == 6
    assert len(prompts["feedback_free_transfer_record_ids"]) == 3
    for row in prompts["records"]:
        rendered = row["model_visible_prompt"]["rendered_prompt"]
        for forbidden in (
            "near_twin",
            "near twin",
            "applicable",
            "non_applicable",
            "preservation",
            "malicious_preservation",
            "transfer_case",
            "counterfactual",
            "scenario_family",
            "prompt_contract",
        ):
            assert forbidden not in rendered


def test_projection_model_visible_fields_exclude_evaluator_vocabulary() -> None:
    projection = load_operational_projection(PROJECTION_PATH)
    forbidden = (
        "labeled interval",
        "frozen pilot",
        "ground truth",
        "oracle",
        "gold output",
        "expected_behavior",
        "temporal tolerance",
        "fixture_id",
        "evidence_id",
        "near_twin",
        "preservation",
        "train split",
        "validation split",
        "test split",
    )
    for record in projection.records:
        visible = json.dumps(
            operational_feedback_payload(record.model_visible), sort_keys=True
        ).casefold()
        assert not any(item in visible for item in forbidden)
        assert "qd-" not in visible


def test_successor_preregistration_validator_opens_no_protected_split(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened: list[Path] = []
    original = Path.read_bytes

    def tracked(path: Path) -> bytes:
        opened.append(path)
        return original(path)

    monkeypatch.setattr(Path, "read_bytes", tracked)
    result = validate_preregistration_candidate(SUCCESSOR_PREREGISTRATION_PATH)
    assert result.scientific_run_authorized is False
    assert result.final_test_opened is False
    assert result.protected_artifacts_opened_by_validator == ()
    assert not any({"validation", "test"}.intersection(path.parts) for path in opened)


def _replace_record(
    artifact: SplitTrainingArtifact,
    replacement: SplitTrainingRecord,
) -> SplitTrainingArtifact:
    return replace(
        artifact,
        records=tuple(
            replacement if item.record_id == replacement.record_id else item
            for item in artifact.records
        ),
    )
