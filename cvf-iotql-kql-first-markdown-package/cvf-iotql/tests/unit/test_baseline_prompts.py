"""Paired baseline case and leakage-safe prompt tests."""

import json
from dataclasses import replace

import pytest

from cvf_iotql.baselines import (
    BaselineCase,
    BaselineCaseError,
    BaselineMethod,
    build_baseline_cases,
    build_generation_request,
    load_baseline_config,
    render_prompt_payload,
)
from cvf_iotql.compiler import (
    CompiledDataset,
    compile_feedback_dataset,
    load_compiler_config,
)
from cvf_iotql.models import (
    MODEL_OUTPUT_CONFORMANCE_POLICY_ID,
    MODEL_SYSTEM_MESSAGE,
    model_system_message_sha256,
)


def _cases() -> tuple[BaselineCase, ...]:
    return build_baseline_cases(compile_feedback_dataset(load_compiler_config()))


def test_case_builder_selects_one_sft_prompt_per_reviewed_episode() -> None:
    cases = _cases()

    assert len(cases) == 7
    assert len({case.source_feedback_episode_id for case in cases}) == 7
    assert {case.split.value for case in cases} == {"train", "validation", "test"}
    assert all(case.prompt.analyst_feedback is not None for case in cases)


def test_frozen_omits_feedback_and_prompt_only_includes_exact_reviewed_scope() -> None:
    case = _cases()[0]
    frozen = render_prompt_payload(case, BaselineMethod.FROZEN)
    prompt_only = render_prompt_payload(case, BaselineMethod.PROMPT_ONLY)

    assert "analyst_feedback" not in frozen
    assert set(prompt_only) == {*set(frozen), "analyst_feedback"}
    reviewed_feedback = case.prompt.analyst_feedback
    assert reviewed_feedback is not None
    feedback = prompt_only["analyst_feedback"]
    assert isinstance(feedback, dict)
    assert feedback == {
        "diagnosis": list(reviewed_feedback.diagnosis),
        "critique": reviewed_feedback.critique,
        "apply_when": list(reviewed_feedback.apply_when),
        "do_not_apply_when": list(reviewed_feedback.do_not_apply_when),
        "desired_changes": list(reviewed_feedback.desired_changes),
    }

    rendered = json.dumps(prompt_only, sort_keys=True)
    for forbidden in (
        "native_evidence",
        "label_id",
        "hidden_label",
        "chosen",
        "rejected",
        "expected_behavior",
        "malicious_preservation_case_id",
    ):
        assert forbidden not in rendered


def test_paired_requests_share_schema_seed_decoding_and_output_budget() -> None:
    case = _cases()[0]
    config = load_baseline_config()
    frozen = build_generation_request(
        run_id="run-011",
        method=BaselineMethod.FROZEN,
        case=case,
        candidate_number=0,
        retry_number=0,
        config=config,
    )
    prompt_only = build_generation_request(
        run_id="run-011",
        method=BaselineMethod.PROMPT_ONLY,
        case=case,
        candidate_number=0,
        retry_number=0,
        config=config,
    )

    assert frozen.response_schema_id == prompt_only.response_schema_id
    assert frozen.seed == prompt_only.seed == config.generation_seed
    assert frozen.decoding == prompt_only.decoding == config.decoding
    assert frozen.candidate_number == prompt_only.candidate_number == 0
    assert frozen.retry_number == prompt_only.retry_number == 0
    assert frozen.messages[0] == prompt_only.messages[0]
    assert frozen.messages[1] != prompt_only.messages[1]


def test_all_methods_share_frozen_unwrapped_json_instruction() -> None:
    case = _cases()[0]
    config = load_baseline_config()
    requests = tuple(
        build_generation_request(
            run_id="run-output-policy",
            method=method,
            case=case,
            candidate_number=0,
            retry_number=0,
            config=config,
        )
        for method in (BaselineMethod.FROZEN, BaselineMethod.PROMPT_ONLY)
    )

    assert MODEL_OUTPUT_CONFORMANCE_POLICY_ID == "strict-json-object-no-markdown-v2"
    assert len(model_system_message_sha256()) == 64
    assert all(
        request.messages[0].content == MODEL_SYSTEM_MESSAGE for request in requests
    )
    assert "first output character must be {" in MODEL_SYSTEM_MESSAGE
    assert "last output character must be }" in MODEL_SYSTEM_MESSAGE
    assert "Do not use Markdown, code fences" in MODEL_SYSTEM_MESSAGE


def test_case_builder_fails_closed_on_cross_split_seed_contamination() -> None:
    dataset = compile_feedback_dataset(load_compiler_config())
    episode_id = dataset.records[0].source_feedback_episode_id
    index = next(
        index
        for index, record in enumerate(dataset.records)
        if record.source_feedback_episode_id == episode_id
        and record.record_id != dataset.records[0].record_id
    )
    contaminated = list(dataset.records)
    replacement_split = (
        dataset.records[index].split.TEST
        if dataset.records[index].split.value != "test"
        else dataset.records[index].split.TRAIN
    )
    contaminated[index] = replace(dataset.records[index], split=replacement_split)
    contaminated_dataset = CompiledDataset(
        records=tuple(contaminated), manifest=dataset.manifest
    )

    with pytest.raises(BaselineCaseError, match="crosses protected"):
        build_baseline_cases(contaminated_dataset)
