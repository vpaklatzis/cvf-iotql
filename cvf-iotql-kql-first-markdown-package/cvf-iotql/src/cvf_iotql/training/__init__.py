"""Reversible completion-only adaptation for reviewed CVF-IoTQL records."""

from cvf_iotql.training.adapters import (
    AdapterVerificationOutcome,
    AdapterVerificationStatus,
    verify_adapter,
)
from cvf_iotql.training.config import (
    DEFAULT_12B_SFT_CONFIG,
    DEFAULT_E4B_SFT_CONFIG,
    LoRAConfig,
    SFTConfigurationError,
    SFTTrainingConfig,
    load_sft_training_config,
    parse_sft_training_config,
    resolved_sft_run_sha256,
)
from cvf_iotql.training.datasets import (
    SFTDatasetError,
    build_sft_dataset,
    conversation_payload,
    conversations_for_framework,
)
from cvf_iotql.training.formatting import (
    CompletionMaskError,
    completion_only_labels,
    find_unique_subsequence,
    gemma_assistant_header_ids,
)
from cvf_iotql.training.manifests import (
    FailureRecord,
    ManifestError,
    ModelInspection,
    PreflightManifest,
    RunStatus,
    SFTManifest,
    WrittenRecord,
    hash_directory,
    verify_manifest_bytes,
)
from cvf_iotql.training.models import (
    SFTConversation,
    SFTDataset,
    TrainingMessage,
    TrainingRole,
)
from cvf_iotql.training.preflight import run_gemma4_preflight
from cvf_iotql.training.sft import run_sft_smoke

__all__ = [
    "DEFAULT_12B_SFT_CONFIG",
    "DEFAULT_E4B_SFT_CONFIG",
    "AdapterVerificationOutcome",
    "AdapterVerificationStatus",
    "CompletionMaskError",
    "FailureRecord",
    "LoRAConfig",
    "ManifestError",
    "ModelInspection",
    "PreflightManifest",
    "RunStatus",
    "SFTConfigurationError",
    "SFTConversation",
    "SFTDataset",
    "SFTDatasetError",
    "SFTManifest",
    "SFTTrainingConfig",
    "TrainingMessage",
    "TrainingRole",
    "WrittenRecord",
    "build_sft_dataset",
    "completion_only_labels",
    "conversation_payload",
    "conversations_for_framework",
    "find_unique_subsequence",
    "gemma_assistant_header_ids",
    "hash_directory",
    "load_sft_training_config",
    "parse_sft_training_config",
    "resolved_sft_run_sha256",
    "run_gemma4_preflight",
    "run_sft_smoke",
    "verify_adapter",
    "verify_manifest_bytes",
]
