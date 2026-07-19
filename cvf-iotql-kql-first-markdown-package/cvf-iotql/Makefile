PYTHON ?= python3
KUSTO_CONFIG ?= configs/backends/kusto.toml
GENERATOR_CONFIG ?= configs/scenarios/pilot.toml
GENERATED_ROOT ?= data/generated
HIDDEN_LABEL_ROOT ?= data/labels
FEEDBACK_POLICY ?= configs/feedback/pilot.toml
FEEDBACK_CATALOG ?= data/annotations/pilot-feedback-review-state-v2-r2.json
COMPILER_CONFIG ?= configs/feedback/compiler-pilot.toml
COMPILED_ROOT ?= data/compiled
BASELINE_CONFIG ?= configs/baselines/pilot.toml
RETRIEVAL_CONFIG ?= configs/baselines/rag-pilot.toml
E4B_SFT_CONFIG ?= configs/training/gemma4_e4b_sft_smoke.toml
GEMMA4_12B_SFT_CONFIG ?= configs/training/gemma4_12b_sft.toml
REMEDIATION_SFT_CONFIG ?= configs/training/gemma4_12b_sft_remediation.toml
REMEDIATION_FROZEN_SFT_CONFIG ?= configs/training/gemma4_12b_sft_remediation_frozen.toml
REMEDIATION_DPO_CONFIG ?= configs/training/gemma4_12b_dpo_remediation_seed_14001.toml
REMEDIATION_CONTEXTUAL_DPO_CONFIG ?= configs/training/gemma4_12b_contextual_dpo_remediation_seed_14001.toml
SFT_GATE_CONFIG ?= configs/evaluation/gemma4_12b_sft_gate.toml
FROZEN_SFT_CONFIG ?= configs/training/gemma4_12b_sft_frozen.toml
DPO_CONFIG ?= configs/training/gemma4_12b_dpo_seed_14001.toml
DPO_CONFIG_SEED_14002 ?= configs/training/gemma4_12b_dpo_seed_14002.toml
DPO_CONFIG_SEED_14003 ?= configs/training/gemma4_12b_dpo_seed_14003.toml
CONTEXTUAL_DPO_CONFIG ?= configs/training/gemma4_12b_contextual_dpo_seed_14001.toml
CONTEXTUAL_DPO_CONFIG_SEED_14002 ?= configs/training/gemma4_12b_contextual_dpo_seed_14002.toml
CONTEXTUAL_DPO_CONFIG_SEED_14003 ?= configs/training/gemma4_12b_contextual_dpo_seed_14003.toml
SFT_MAX_STEPS ?= 1
DPO_MAX_STEPS ?= 1
CONTEXTUAL_DPO_MAX_STEPS ?= 1
E4B_PREFLIGHT_RUN_ID ?= issue-013-e4b-preflight
GEMMA4_12B_PREFLIGHT_RUN_ID ?= issue-013-12b-preflight
E4B_SFT_RUN_ID ?= issue-013-e4b-sft-smoke
GEMMA4_12B_SFT_RUN_ID ?= issue-013-12b-sft-smoke
REMEDIATION_SFT_RUN_ID ?= issue-015r-12b-operational-sft-smoke-seed-13001
REMEDIATION_CONTEXTUAL_DPO_RUN_ID ?= issue-015r-12b-contextual-dpo-smoke-seed-14001-v1
REMEDIATION_CONTEXTUAL_DPO_VERIFY_RUN_ID ?= issue-015r-12b-contextual-dpo-smoke-seed-14001-v1-raw
REMEDIATION_CONTEXTUAL_DPO_ADAPTER ?=
ADAPTER_VERIFY_RUN_ID ?= issue-013-adapter-verification
ADAPTER_VERIFY_NATIVE_ARGS ?=
GATE_RAW_OUTPUT ?=
SFT_GATE_RUN_ID ?= issue-013-12b-sft-development-gate
DPO_RUN_ID ?= issue-014-12b-dpo-smoke-seed-14001
DPO_VERIFY_RUN_ID ?= issue-014-12b-dpo-smoke-seed-14001-raw
DPO_ADAPTER ?=
CONTEXTUAL_DPO_RUN_ID ?= issue-015-12b-contextual-dpo-smoke-seed-14001
CONTEXTUAL_DPO_VERIFY_RUN_ID ?= issue-015-12b-contextual-dpo-smoke-seed-14001-raw
CONTEXTUAL_DPO_ADAPTER ?=
CONTEXTUAL_DPO_VERIFY_NATIVE_ARGS ?=
ISSUE_015_GATE_PREFERENCE_CONFIG ?= configs/training/issue_015_gate_preference_diagnostics.json
ISSUE_015_GATE_PREFERENCE_DIAGNOSTIC_ID ?= qd02-one-step-margin-v1
ISSUE_015_GATE_PREFERENCE_RUN_ID ?= issue-015g-qd02-one-step-margin-seed-14001-v1
ISSUE_015_PREREGISTRATION ?= experiments/preregistration/pilot-scientific-protocol-candidate-v1.json
ISSUE_015_ORDINARY_DPO_ADAPTER ?= experiments/outputs/training/remediation/ordinary/issue-015g-12b-ordinary-dpo-one-step-seed-14001-v1/adapter
ISSUE_015_ORDINARY_DPO_VERIFY_RUN_ID ?= issue-015g-ordinary-dpo-native-verify-seed-14001-v1
ISSUE_015_PRESERVATION_CONFIG ?= configs/evaluation/issue_015_gate_preservation_diagnostic.json
ISSUE_015_PRESERVATION_METHOD ?=
ISSUE_015_PRESERVATION_RUN_ID ?=
ISSUE_015_PRESERVATION_NATIVE_ARGS ?= --kusto-config $(KUSTO_CONFIG) --initialize-pilot-fixture
ISSUE_016_PREREGISTRATION ?= experiments/preregistration/pilot-scientific-protocol-candidate-v5.json
ISSUE_016_PREREGISTRATION_V4 ?= experiments/preregistration/pilot-scientific-protocol-candidate-v4.json
ISSUE_016_PREREGISTRATION_V3 ?= experiments/preregistration/pilot-scientific-protocol-candidate-v3.json
ISSUE_016_TERMINAL_PREFLIGHT_CONFIG ?= configs/evaluation/issue_016_gemma_terminal_preflight_v1.json
ISSUE_016_TERMINAL_PREFLIGHT_RUN_ID ?= issue-016-v4-gemma-terminal-preflight-v1

.PHONY: format format-check lint typecheck test test-integration validate-data validate-feedback compile-feedback validate-baselines validate-sft-configs validate-dpo-configs validate-contextual-dpo-configs validate-sft-gate validate-frozen-sft generate-pilot kusto-health kusto-up kusto-down kusto-initialize smoke-kusto preflight-gemma4-e4b preflight-gemma4-12b smoke-sft-gemma4-e4b smoke-sft-gemma4-12b smoke-dpo-gemma4-12b smoke-contextual-dpo-gemma4-12b verify-gemma4-adapter verify-gemma4-12b-adapter verify-dpo-adapter verify-contextual-dpo-adapter verify-sft-gate
.PHONY: materialize-issue-015-remediation audit-issue-015-remediation validate-remediation-sft validate-remediation-contextual smoke-remediation-sft smoke-remediation-contextual-dpo verify-remediation-contextual-dpo
.PHONY: build-issue-015-gate-packet check-issue-015-gate-packet validate-issue-015-preregistration run-issue-015-preference-diagnostic smoke-issue-015-ordinary-dpo run-issue-015-preservation-diagnostic
.PHONY: build-issue-016-preregistration check-issue-016-preregistration validate-issue-016-preregistration check-issue-016-preregistration-v4 validate-issue-016-preregistration-v4 check-issue-016-preregistration-v3 validate-issue-016-preregistration-v3 build-issue-016-preflight-statistics check-issue-016-preflight-statistics validate-issue-016-preflight-statistics run-issue-016-terminal-preflight

run-issue-016-terminal-preflight:
	$(PYTHON) scripts/run_issue_016_terminal_gemma_preflight.py --config $(ISSUE_016_TERMINAL_PREFLIGHT_CONFIG) --kusto-config $(KUSTO_CONFIG) --run-id $(ISSUE_016_TERMINAL_PREFLIGHT_RUN_ID)

build-issue-016-preregistration:
	$(PYTHON) scripts/build_issue_016_preregistration_v5.py --write

check-issue-016-preregistration:
	$(PYTHON) scripts/build_issue_016_preregistration_v5.py --check

validate-issue-016-preregistration:
	$(PYTHON) scripts/validate_issue_016_preregistration_v5.py --protocol $(ISSUE_016_PREREGISTRATION)

check-issue-016-preregistration-v4:
	$(PYTHON) scripts/build_issue_016_preregistration_v4.py --check

validate-issue-016-preregistration-v4:
	$(PYTHON) scripts/validate_issue_016_preregistration_v4.py --protocol $(ISSUE_016_PREREGISTRATION_V4)

build-issue-016-preflight-statistics:
	$(PYTHON) scripts/build_issue_016_preflight_statistics.py --write

check-issue-016-preflight-statistics:
	$(PYTHON) scripts/build_issue_016_preflight_statistics.py --check

validate-issue-016-preflight-statistics:
	$(PYTHON) scripts/validate_issue_016_preflight_statistics.py

check-issue-016-preregistration-v3:
	$(PYTHON) scripts/build_issue_016_preregistration.py --check

validate-issue-016-preregistration-v3:
	$(PYTHON) scripts/validate_issue_016_preregistration.py --protocol $(ISSUE_016_PREREGISTRATION_V3)

build-issue-015-gate-packet:
	$(PYTHON) scripts/build_issue_015_gate_packet.py --write

check-issue-015-gate-packet:
	$(PYTHON) scripts/build_issue_015_gate_packet.py --check

validate-issue-015-preregistration:
	$(PYTHON) scripts/validate_issue_015_preregistration.py --protocol $(ISSUE_015_PREREGISTRATION)

run-issue-015-preference-diagnostic:
	$(PYTHON) scripts/run_issue_015_preference_diagnostic.py --config $(ISSUE_015_GATE_PREFERENCE_CONFIG) --diagnostic-id $(ISSUE_015_GATE_PREFERENCE_DIAGNOSTIC_ID) --run-id $(ISSUE_015_GATE_PREFERENCE_RUN_ID)

smoke-issue-015-ordinary-dpo:
	$(PYTHON) scripts/run_issue_015_ordinary_dpo_smoke.py --config $(REMEDIATION_DPO_CONFIG) --adapter $(ISSUE_015_ORDINARY_DPO_ADAPTER) --run-id $(ISSUE_015_ORDINARY_DPO_VERIFY_RUN_ID) --kusto-config $(KUSTO_CONFIG)

run-issue-015-preservation-diagnostic:
	test -n "$(ISSUE_015_PRESERVATION_CONFIG)" || { echo "ISSUE_015_PRESERVATION_CONFIG=<binding file> is required" >&2; exit 2; }
	test -n "$(ISSUE_015_PRESERVATION_METHOD)" || { echo "ISSUE_015_PRESERVATION_METHOD=<method ID> is required" >&2; exit 2; }
	test -n "$(ISSUE_015_PRESERVATION_RUN_ID)" || { echo "ISSUE_015_PRESERVATION_RUN_ID=<run ID> is required" >&2; exit 2; }
	$(PYTHON) scripts/run_issue_015_preservation_diagnostic.py --config $(ISSUE_015_PRESERVATION_CONFIG) --method-id $(ISSUE_015_PRESERVATION_METHOD) --run-id $(ISSUE_015_PRESERVATION_RUN_ID) $(ISSUE_015_PRESERVATION_NATIVE_ARGS)

format:
	$(PYTHON) -m ruff format src tests scripts

format-check:
	$(PYTHON) -m ruff format --check src tests scripts

lint:
	$(PYTHON) -m ruff check src tests scripts

typecheck:
	$(PYTHON) -m mypy

test:
	$(PYTHON) -m pytest

test-integration:
	$(PYTHON) -m pytest -m integration tests/kusto

validate-data:
	$(PYTHON) -m cvf_iotql validate-data --config $(GENERATOR_CONFIG)

validate-feedback:
	$(PYTHON) -m cvf_iotql validate-feedback --policy $(FEEDBACK_POLICY) --catalog $(FEEDBACK_CATALOG)

compile-feedback:
	$(PYTHON) -m cvf_iotql compile-feedback --config $(COMPILER_CONFIG) --output-root $(COMPILED_ROOT)

validate-baselines:
	$(PYTHON) -m cvf_iotql validate-baselines --config $(BASELINE_CONFIG) --retrieval-config $(RETRIEVAL_CONFIG) --compiler-config $(COMPILER_CONFIG)

validate-sft-configs:
	$(PYTHON) -m cvf_iotql validate-sft-configs --config $(E4B_SFT_CONFIG) --config $(GEMMA4_12B_SFT_CONFIG)

materialize-issue-015-remediation:
	$(PYTHON) scripts/materialize_issue_015_remediation.py

audit-issue-015-remediation:
	$(PYTHON) scripts/audit_issue_013_015_model_inputs.py

validate-remediation-sft:
	$(PYTHON) -m cvf_iotql validate-sft-configs --config $(REMEDIATION_SFT_CONFIG)

validate-remediation-contextual:
	$(PYTHON) -m cvf_iotql validate-frozen-sft --config $(REMEDIATION_FROZEN_SFT_CONFIG)
	$(PYTHON) -m cvf_iotql validate-dpo-configs --config $(REMEDIATION_DPO_CONFIG)
	$(PYTHON) -m cvf_iotql validate-contextual-dpo-configs --config $(REMEDIATION_CONTEXTUAL_DPO_CONFIG)

validate-dpo-configs:
	$(PYTHON) -m cvf_iotql validate-dpo-configs --config $(DPO_CONFIG) --config $(DPO_CONFIG_SEED_14002) --config $(DPO_CONFIG_SEED_14003)

validate-contextual-dpo-configs:
	$(PYTHON) -m cvf_iotql validate-contextual-dpo-configs --config $(CONTEXTUAL_DPO_CONFIG) --config $(CONTEXTUAL_DPO_CONFIG_SEED_14002) --config $(CONTEXTUAL_DPO_CONFIG_SEED_14003)

validate-sft-gate:
	$(PYTHON) -m cvf_iotql validate-sft-gate --config $(SFT_GATE_CONFIG)

validate-frozen-sft:
	$(PYTHON) -m cvf_iotql validate-frozen-sft --config $(FROZEN_SFT_CONFIG)

preflight-gemma4-e4b:
	$(PYTHON) -m cvf_iotql model preflight --config $(E4B_SFT_CONFIG) --run-id $(E4B_PREFLIGHT_RUN_ID)

preflight-gemma4-12b:
	$(PYTHON) -m cvf_iotql model preflight --config $(GEMMA4_12B_SFT_CONFIG) --run-id $(GEMMA4_12B_PREFLIGHT_RUN_ID)

smoke-sft-gemma4-e4b:
	$(PYTHON) -m cvf_iotql train sft --config $(E4B_SFT_CONFIG) --run-id $(E4B_SFT_RUN_ID) --max-steps $(SFT_MAX_STEPS)

smoke-sft-gemma4-12b:
	$(PYTHON) -m cvf_iotql train sft --config $(GEMMA4_12B_SFT_CONFIG) --run-id $(GEMMA4_12B_SFT_RUN_ID) --max-steps $(SFT_MAX_STEPS)

smoke-remediation-sft:
	$(PYTHON) -m cvf_iotql train sft --config $(REMEDIATION_SFT_CONFIG) --run-id $(REMEDIATION_SFT_RUN_ID) --max-steps $(SFT_MAX_STEPS)

smoke-remediation-contextual-dpo:
	$(PYTHON) -m cvf_iotql train contextual-dpo --config $(REMEDIATION_CONTEXTUAL_DPO_CONFIG) --run-id $(REMEDIATION_CONTEXTUAL_DPO_RUN_ID) --max-steps $(CONTEXTUAL_DPO_MAX_STEPS)

smoke-dpo-gemma4-12b:
	$(PYTHON) -m cvf_iotql train dpo --config $(DPO_CONFIG) --run-id $(DPO_RUN_ID) --max-steps $(DPO_MAX_STEPS)

smoke-contextual-dpo-gemma4-12b:
	$(PYTHON) -m cvf_iotql train contextual-dpo --config $(CONTEXTUAL_DPO_CONFIG) --run-id $(CONTEXTUAL_DPO_RUN_ID) --max-steps $(CONTEXTUAL_DPO_MAX_STEPS)

verify-gemma4-adapter:
	test -n "$(ADAPTER)" || { echo "ADAPTER=<local adapter path> is required" >&2; exit 2; }
	$(PYTHON) -m cvf_iotql model verify-adapter --config $(E4B_SFT_CONFIG) --adapter $(ADAPTER) --run-id $(ADAPTER_VERIFY_RUN_ID) $(ADAPTER_VERIFY_NATIVE_ARGS)

verify-gemma4-12b-adapter:
	test -n "$(ADAPTER)" || { echo "ADAPTER=<local adapter path> is required" >&2; exit 2; }
	$(PYTHON) -m cvf_iotql model verify-adapter --config $(GEMMA4_12B_SFT_CONFIG) --adapter $(ADAPTER) --run-id $(ADAPTER_VERIFY_RUN_ID)

verify-dpo-adapter:
	test -n "$(DPO_ADAPTER)" || { echo "DPO_ADAPTER=<local adapter path> is required" >&2; exit 2; }
	$(PYTHON) -m cvf_iotql model verify-dpo-adapter --config $(DPO_CONFIG) --adapter $(DPO_ADAPTER) --run-id $(DPO_VERIFY_RUN_ID)

verify-contextual-dpo-adapter:
	test -n "$(CONTEXTUAL_DPO_ADAPTER)" || { echo "CONTEXTUAL_DPO_ADAPTER=<local adapter path> is required" >&2; exit 2; }
	$(PYTHON) -m cvf_iotql model verify-contextual-dpo-adapter --config $(CONTEXTUAL_DPO_CONFIG) --adapter $(CONTEXTUAL_DPO_ADAPTER) --run-id $(CONTEXTUAL_DPO_VERIFY_RUN_ID) $(CONTEXTUAL_DPO_VERIFY_NATIVE_ARGS)

verify-remediation-contextual-dpo:
	test -n "$(REMEDIATION_CONTEXTUAL_DPO_ADAPTER)" || { echo "REMEDIATION_CONTEXTUAL_DPO_ADAPTER=<local adapter path> is required" >&2; exit 2; }
	$(PYTHON) -m cvf_iotql model verify-contextual-dpo-adapter --config $(REMEDIATION_CONTEXTUAL_DPO_CONFIG) --adapter $(REMEDIATION_CONTEXTUAL_DPO_ADAPTER) --run-id $(REMEDIATION_CONTEXTUAL_DPO_VERIFY_RUN_ID) $(CONTEXTUAL_DPO_VERIFY_NATIVE_ARGS)

verify-sft-gate:
	test -n "$(GATE_RAW_OUTPUT)" || { echo "GATE_RAW_OUTPUT=<raw output path> is required" >&2; exit 2; }
	$(PYTHON) -m cvf_iotql model evaluate-sft-gate --gate-config $(SFT_GATE_CONFIG) --raw-output $(GATE_RAW_OUTPUT) --run-id $(SFT_GATE_RUN_ID) --kusto-config $(KUSTO_CONFIG)

generate-pilot:
	$(PYTHON) -m cvf_iotql generate-pilot --config $(GENERATOR_CONFIG) --generated-root $(GENERATED_ROOT) --hidden-label-root $(HIDDEN_LABEL_ROOT)

kusto-health:
	$(PYTHON) -m cvf_iotql kusto health --config $(KUSTO_CONFIG)

kusto-up:
	$(PYTHON) -m cvf_iotql kusto up --config $(KUSTO_CONFIG)

kusto-down:
	$(PYTHON) -m cvf_iotql kusto down --config $(KUSTO_CONFIG)

kusto-initialize:
	$(PYTHON) -m cvf_iotql kusto initialize --config $(KUSTO_CONFIG)

smoke-kusto:
	$(PYTHON) -m cvf_iotql kusto smoke --config $(KUSTO_CONFIG)
