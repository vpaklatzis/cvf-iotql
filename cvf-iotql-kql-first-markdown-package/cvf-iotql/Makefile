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

.PHONY: format format-check lint typecheck test test-integration validate-data validate-feedback compile-feedback validate-baselines generate-pilot kusto-health kusto-up kusto-down kusto-initialize smoke-kusto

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
