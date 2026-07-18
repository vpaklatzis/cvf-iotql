"""Strict canonical serialization for feedback indexes and retrieval traces."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import cast

from cvf_iotql.compiler import DatasetSplit, PromptFeedback
from cvf_iotql.feedback.operational import OperationalFeedback
from cvf_iotql.retrieval.index import feedback_index_payload
from cvf_iotql.retrieval.models import (
    FeedbackIndex,
    FeedbackIndexDocument,
    RetrievalHit,
    RetrievalTrace,
)


class RetrievalSerializationError(ValueError):
    """Raised when a retrieval artifact differs from its strict schema."""


def feedback_index_json_bytes(index: FeedbackIndex) -> bytes:
    """Serialize one feedback index canonically with a trailing newline."""
    return _canonical_json_bytes(feedback_index_payload(index)) + b"\n"


def feedback_index_from_payload(value: object) -> FeedbackIndex:
    """Parse and hash-verify one strict machine-readable feedback index."""
    raw = _mapping(value, location="feedback_index")
    _keys(
        raw,
        {
            "schema_version",
            "index_id",
            "index_version",
            "index_sha256",
            "policy_id",
            "policy_version",
            "policy_config_sha256",
            "scorer_id",
            "corpus_split",
            "dataset_id",
            "dataset_version",
            "dataset_records_sha256",
            "documents",
        },
        location="feedback_index",
    )
    documents = tuple(
        _document(item, location=f"feedback_index.documents[{index}]")
        for index, item in enumerate(
            _list(raw["documents"], location="feedback_index.documents")
        )
    )
    try:
        result = FeedbackIndex(
            schema_version=_integer(raw, "schema_version", location="feedback_index"),
            index_id=_string(raw, "index_id", location="feedback_index"),
            index_version=_integer(raw, "index_version", location="feedback_index"),
            index_sha256=_string(raw, "index_sha256", location="feedback_index"),
            policy_id=_string(raw, "policy_id", location="feedback_index"),
            policy_version=_integer(raw, "policy_version", location="feedback_index"),
            policy_config_sha256=_string(
                raw, "policy_config_sha256", location="feedback_index"
            ),
            scorer_id=_string(raw, "scorer_id", location="feedback_index"),
            corpus_split=DatasetSplit(
                _string(raw, "corpus_split", location="feedback_index")
            ),
            dataset_id=_string(raw, "dataset_id", location="feedback_index"),
            dataset_version=_integer(raw, "dataset_version", location="feedback_index"),
            dataset_records_sha256=_string(
                raw, "dataset_records_sha256", location="feedback_index"
            ),
            documents=documents,
        )
    except ValueError as error:
        raise RetrievalSerializationError(f"invalid feedback index: {error}") from error
    hash_payload = dict(raw)
    del hash_payload["index_sha256"]
    observed = hashlib.sha256(_canonical_json_bytes(hash_payload)).hexdigest()
    if observed != result.index_sha256:
        raise RetrievalSerializationError("feedback index SHA-256 is inconsistent")
    return result


def load_feedback_index_json(data: bytes) -> FeedbackIndex:
    """Decode one strict feedback-index JSON document."""
    return feedback_index_from_payload(_json(data, location="feedback_index"))


def retrieval_trace_from_payload(value: object) -> RetrievalTrace:
    """Parse one complete retrieval or no-retrieval disposition."""
    raw = _mapping(value, location="retrieval")
    _keys(
        raw,
        {
            "schema_version",
            "enabled",
            "policy_id",
            "policy_version",
            "policy_config_sha256",
            "index_id",
            "index_version",
            "index_sha256",
            "scorer_id",
            "corpus_split",
            "query_id",
            "query_sha256",
            "top_k",
            "excluded_episode_ids",
            "hits",
        },
        location="retrieval",
    )
    hits: list[RetrievalHit] = []
    for index, item in enumerate(_list(raw["hits"], location="retrieval.hits")):
        location = f"retrieval.hits[{index}]"
        hit = _mapping(item, location=location)
        _keys(hit, {"rank", "score", "document"}, location=location)
        try:
            hits.append(
                RetrievalHit(
                    rank=_integer(hit, "rank", location=location),
                    score=_number(hit, "score", location=location),
                    document=_document(
                        hit["document"], location=f"{location}.document"
                    ),
                )
            )
        except ValueError as error:
            raise RetrievalSerializationError(f"invalid {location}: {error}") from error
    corpus_split = _nullable_string(raw, "corpus_split", location="retrieval")
    try:
        return RetrievalTrace(
            schema_version=_integer(raw, "schema_version", location="retrieval"),
            enabled=_boolean(raw, "enabled", location="retrieval"),
            policy_id=_nullable_string(raw, "policy_id", location="retrieval"),
            policy_version=_nullable_integer(
                raw, "policy_version", location="retrieval"
            ),
            policy_config_sha256=_nullable_string(
                raw, "policy_config_sha256", location="retrieval"
            ),
            index_id=_nullable_string(raw, "index_id", location="retrieval"),
            index_version=_nullable_integer(raw, "index_version", location="retrieval"),
            index_sha256=_nullable_string(raw, "index_sha256", location="retrieval"),
            scorer_id=_nullable_string(raw, "scorer_id", location="retrieval"),
            corpus_split=(None if corpus_split is None else DatasetSplit(corpus_split)),
            query_id=_nullable_string(raw, "query_id", location="retrieval"),
            query_sha256=_nullable_string(raw, "query_sha256", location="retrieval"),
            top_k=_nullable_integer(raw, "top_k", location="retrieval"),
            excluded_episode_ids=_strings(
                raw["excluded_episode_ids"],
                location="retrieval.excluded_episode_ids",
            ),
            hits=tuple(hits),
        )
    except ValueError as error:
        raise RetrievalSerializationError(
            f"invalid retrieval trace: {error}"
        ) from error


def _document(value: object, *, location: str) -> FeedbackIndexDocument:
    raw = _mapping(value, location=location)
    _keys(
        raw,
        {
            "schema_version",
            "episode_id",
            "episode_sha256",
            "source_record_id",
            "source_fixture_id",
            "source_fixture_version",
            "split",
            "source_scenario_family",
            "mutation_code",
            "task",
            "schema_profile",
            "context_title",
            "context_scenario_family",
            "observable_conditions",
            "context_policy_ids",
            "causal_time_contract",
            "source_query",
            "feedback",
            "retrieval_text_sha256",
        },
        location=location,
    )
    try:
        document = FeedbackIndexDocument(
            schema_version=_integer(raw, "schema_version", location=location),
            episode_id=_string(raw, "episode_id", location=location),
            episode_sha256=_string(raw, "episode_sha256", location=location),
            source_record_id=_string(raw, "source_record_id", location=location),
            source_fixture_id=_string(raw, "source_fixture_id", location=location),
            source_fixture_version=_integer(
                raw, "source_fixture_version", location=location
            ),
            split=DatasetSplit(_string(raw, "split", location=location)),
            source_scenario_family=_string(
                raw, "source_scenario_family", location=location
            ),
            mutation_code=_string(raw, "mutation_code", location=location),
            task=_string(raw, "task", location=location),
            schema_profile=_string(raw, "schema_profile", location=location),
            context_title=_string(raw, "context_title", location=location),
            context_scenario_family=_string(
                raw, "context_scenario_family", location=location
            ),
            observable_conditions=_strings(
                raw["observable_conditions"],
                location=f"{location}.observable_conditions",
            ),
            context_policy_ids=_strings(
                raw["context_policy_ids"],
                location=f"{location}.context_policy_ids",
            ),
            causal_time_contract=_strings(
                raw["causal_time_contract"],
                location=f"{location}.causal_time_contract",
            ),
            source_query=_string(raw, "source_query", location=location),
            feedback=_feedback(raw["feedback"], location=f"{location}.feedback"),
            retrieval_text_sha256=_string(
                raw, "retrieval_text_sha256", location=location
            ),
        )
    except ValueError as error:
        raise RetrievalSerializationError(f"invalid {location}: {error}") from error
    text_payload = {
        "task": document.task,
        "schema_profile": document.schema_profile,
        "context_title": document.context_title,
        "context_scenario_family": document.context_scenario_family,
        "observable_conditions": list(document.observable_conditions),
        "context_policy_ids": list(document.context_policy_ids),
        "causal_time_contract": list(document.causal_time_contract),
        "source_query": document.source_query,
    }
    observed = hashlib.sha256(_canonical_json_bytes(text_payload)).hexdigest()
    if observed != document.retrieval_text_sha256:
        raise RetrievalSerializationError(
            f"{location}.retrieval_text_sha256 is inconsistent"
        )
    return document


def _feedback(value: object, *, location: str) -> PromptFeedback | OperationalFeedback:
    raw = _mapping(value, location=location)
    if "operational_critique" in raw:
        _keys(
            raw,
            {
                "diagnosis",
                "operational_critique",
                "apply_when",
                "do_not_apply_when",
                "desired_changes",
            },
            location=location,
        )
        return OperationalFeedback(
            diagnosis=_strings(raw["diagnosis"], location=f"{location}.diagnosis"),
            operational_critique=_string(
                raw, "operational_critique", location=location
            ),
            apply_when=_strings(raw["apply_when"], location=f"{location}.apply_when"),
            do_not_apply_when=_strings(
                raw["do_not_apply_when"],
                location=f"{location}.do_not_apply_when",
            ),
            desired_changes=_strings(
                raw["desired_changes"], location=f"{location}.desired_changes"
            ),
        )
    _keys(
        raw,
        {"diagnosis", "critique", "apply_when", "do_not_apply_when", "desired_changes"},
        location=location,
    )
    return PromptFeedback(
        diagnosis=_strings(raw["diagnosis"], location=f"{location}.diagnosis"),
        critique=_string(raw, "critique", location=location),
        apply_when=_strings(raw["apply_when"], location=f"{location}.apply_when"),
        do_not_apply_when=_strings(
            raw["do_not_apply_when"], location=f"{location}.do_not_apply_when"
        ),
        desired_changes=_strings(
            raw["desired_changes"], location=f"{location}.desired_changes"
        ),
    )


def _json(data: bytes, *, location: str) -> object:
    try:
        text = data.decode("utf-8")
        value = json.loads(text)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise RetrievalSerializationError(
            f"invalid {location} JSON: {error}"
        ) from error
    return value


def _mapping(value: object, *, location: str) -> Mapping[str, object]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise RetrievalSerializationError(f"{location} must be an object")
    return cast(Mapping[str, object], value)


def _keys(raw: Mapping[str, object], expected: set[str], *, location: str) -> None:
    observed = set(raw)
    if observed != expected:
        missing = sorted(expected - observed)
        extra = sorted(observed - expected)
        raise RetrievalSerializationError(
            f"{location} keys differ: missing={missing}, extra={extra}"
        )


def _list(value: object, *, location: str) -> list[object]:
    if not isinstance(value, list):
        raise RetrievalSerializationError(f"{location} must be an array")
    return cast(list[object], value)


def _string(raw: Mapping[str, object], key: str, *, location: str) -> str:
    value = raw[key]
    if not isinstance(value, str) or not value.strip():
        raise RetrievalSerializationError(
            f"{location}.{key} must be a non-empty string"
        )
    return value


def _nullable_string(
    raw: Mapping[str, object], key: str, *, location: str
) -> str | None:
    value = raw[key]
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise RetrievalSerializationError(
            f"{location}.{key} must be null or a non-empty string"
        )
    return value


def _integer(raw: Mapping[str, object], key: str, *, location: str) -> int:
    value = raw[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise RetrievalSerializationError(f"{location}.{key} must be an integer")
    return value


def _nullable_integer(
    raw: Mapping[str, object], key: str, *, location: str
) -> int | None:
    value = raw[key]
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise RetrievalSerializationError(
            f"{location}.{key} must be null or an integer"
        )
    return value


def _number(raw: Mapping[str, object], key: str, *, location: str) -> float:
    value = raw[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RetrievalSerializationError(f"{location}.{key} must be numeric")
    return float(value)


def _boolean(raw: Mapping[str, object], key: str, *, location: str) -> bool:
    value = raw[key]
    if not isinstance(value, bool):
        raise RetrievalSerializationError(f"{location}.{key} must be a boolean")
    return value


def _strings(value: object, *, location: str) -> tuple[str, ...]:
    values = _list(value, location=location)
    if any(not isinstance(item, str) or not item.strip() for item in values):
        raise RetrievalSerializationError(f"{location} must contain non-empty strings")
    return tuple(cast(list[str], values))


def _canonical_json_bytes(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
