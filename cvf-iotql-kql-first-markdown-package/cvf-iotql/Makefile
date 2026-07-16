PYTHON ?= python3
KUSTO_CONFIG ?= configs/backends/kusto.toml

.PHONY: format format-check lint typecheck test test-integration kusto-health kusto-up kusto-down kusto-initialize smoke-kusto

format:
	$(PYTHON) -m ruff format src tests

format-check:
	$(PYTHON) -m ruff format --check src tests

lint:
	$(PYTHON) -m ruff check src tests

typecheck:
	$(PYTHON) -m mypy

test:
	$(PYTHON) -m pytest

test-integration:
	$(PYTHON) -m pytest -m integration tests/kusto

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
