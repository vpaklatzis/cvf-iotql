"""Post-Issue-016 preregistration custody and protocol-freeze tests."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from cvf_iotql.training.preregistration import (
    PreregistrationError,
    validate_preregistration_candidate,
)

PROTOCOL = Path(
    "experiments/preregistration/pilot-scientific-protocol-candidate-v3.json"
)


def test_v3_binds_approvals_and_label_blind_best_of_four() -> None:
    result = validate_preregistration_candidate(PROTOCOL)
    payload = json.loads(PROTOCOL.read_bytes())

    assert result.protocol_version == 3
    assert result.scientific_run_authorized is False
    assert result.final_test_opened is False
    assert result.protected_artifacts_opened_by_validator == ()
    assert payload["generation"]["candidate_count"] == 4
    assert payload["generation"]["candidate_seeds"] == [
        16001,
        16002,
        16003,
        16004,
    ]
    assert payload["candidate_selection"]["primary"]["mode"] == "label_blind"
    assert payload["candidate_selection"]["primary"]["final_test_labels_used"] is False
    assert payload["candidate_selection"]["behavior_aware_development"][
        "allowed_source_splits"
    ] == ["train", "validation"]
    assert payload["feedback_separation"]["projection_review_human_approved"] is True
    assert payload["feedback_separation"]["prompt_rendering_human_approved"] is True


@pytest.mark.parametrize(
    ("path", "value", "message"),
    [
        (
            ("generation", "candidate_count"),
            1,
            "generation budget differs",
        ),
        (
            (
                "candidate_selection",
                "behavior_aware_development",
                "final_test_eligible",
            ),
            True,
            "development candidate selector differs",
        ),
        (
            ("candidate_selection", "primary", "final_test_labels_used"),
            True,
            "label-blind candidate selector differs",
        ),
    ],
)
def test_v3_fails_closed_when_candidate_custody_changes(
    tmp_path: Path,
    path: tuple[str, ...],
    value: object,
    message: str,
) -> None:
    payload = json.loads(PROTOCOL.read_bytes())
    cursor = payload
    for part in path[:-1]:
        cursor = cursor[part]
    cursor[path[-1]] = value
    payload["protocol_payload_sha256"] = _payload_sha256(payload)
    contaminated = tmp_path / "contaminated-v3.json"
    contaminated.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    with pytest.raises(PreregistrationError, match=message):
        validate_preregistration_candidate(contaminated)


def _payload_sha256(value: dict[str, object]) -> str:
    payload = dict(value)
    payload.pop("protocol_payload_sha256", None)
    return hashlib.sha256(
        json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
    ).hexdigest()
