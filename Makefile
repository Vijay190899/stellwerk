# Stellwerk: every result in the README is reproduced by these targets.
# `make setup lint test` needs no data; `make data dataset eval figures` reproduces the results.

MONTHS ?= 2026-11
# Months of the week-level cross-validation (EXP-003/004), each built on its own.
CV_MONTHS ?= 2026-09 2026-10 2026-11
DURATION ?= 1800
RUN := uv run

.PHONY: help setup lint format test data dataset cv-data golden parity eval cv figures tables collect all clean-work

help:  ## list targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'

setup:  ## create the project venv (Python 3.12 via uv; LightGBM is built without OpenMP)
	uv python install 3.12
	uv sync --locked

lint:  ## ruff + strict mypy
	$(RUN) ruff check src tests
	$(RUN) ruff format --check src tests
	$(RUN) mypy

format:  ## apply ruff formatting and safe fixes
	$(RUN) ruff format src tests
	$(RUN) ruff check --fix src tests

test:  ## unit and integration tests on synthetic fixtures (coverage floor 85 %)
	$(RUN) pytest --cov --cov-report=term-missing

data:  ## download the pinned piebro months (~1.4 GB per month)
	$(RUN) stellwerk backfill --months $(MONTHS)

dataset:  ## check snapshot semantics, then build the leakage-safe dataset
	$(RUN) stellwerk inspect --months $(MONTHS)
	$(RUN) stellwerk build-dataset --months $(MONTHS)

cv-data:  ## download, inspect and build each month of CV_MONTHS on its own (~1.5 GB per month)
	$(RUN) stellwerk backfill --months $(CV_MONTHS)
	for m in $(CV_MONTHS); do \
		$(RUN) stellwerk inspect --months $$m && $(RUN) stellwerk build-dataset --months $$m || exit 1; \
	done

golden:  ## rebuild CV_MONTHS with the feature module, compare bit for bit with main's builds
	$(RUN) stellwerk golden --months $(CV_MONTHS) --reference data/work/golden-reference

parity:  ## replay the live archive through both feature adapters (piebro, GTFS-RT)
	$(RUN) stellwerk parity

eval:  ## EXP-001 (DB forecast) and EXP-002 (LightGBM), results/*.json + MLflow
	$(RUN) stellwerk exp001 --dataset data/work/snapshots-$(MONTHS).parquet
	$(RUN) stellwerk exp002 --dataset data/work/snapshots-$(MONTHS).parquet

cv:  ## EXP-003 (week-level blocked CV, Sep-Nov) then EXP-004 (without DB's forecast)
	$(RUN) stellwerk exp003 --datasets $(foreach m,$(CV_MONTHS),data/work/snapshots-$(m).parquet)
	$(RUN) stellwerk exp003-repro --dataset data/work/snapshots-2026-11.parquet
	$(RUN) stellwerk check-db-exact --datasets $(foreach m,$(CV_MONTHS),data/work/snapshots-$(m).parquet)
	$(RUN) stellwerk exp004 --datasets $(foreach m,$(CV_MONTHS),data/work/snapshots-$(m).parquet)

figures:  ## render assets/results-*.svg from the committed results JSON
	$(RUN) python -m stellwerk.reporting.figures --results results --out assets

tables:  ## print the Markdown tables used in README and EXP records, from results/*.json
	$(RUN) python -m stellwerk.reporting.tables --results results

collect:  ## run the live collector for DURATION seconds (metrics on :9108)
	$(RUN) stellwerk collect --duration $(DURATION)

all: setup lint test data dataset eval figures  ## everything, in order

clean-work:  ## remove intermediate DuckDB files (keeps raw downloads)
	rm -rf data/work/stellwerk.duckdb data/work/duckdb_tmp
