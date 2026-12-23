# Targets assume an activated virtual environment (or set PYTHON=path/to/python).
PYTHON ?= python
DEMO_CONFIG = configs/demo.yaml
FULL_CONFIG = configs/default.yaml

.PHONY: install install-all test lint format demo demo-claude full synth-full scale sample app docs clean

install:  ## install the package with dev tools
	$(PYTHON) -m pip install -e ".[dev]"

install-all:  ## install with every optional extra (app, docs, anthropic)
	$(PYTHON) -m pip install -e ".[dev,app,docs,anthropic]"

test:  ## run the test suite with coverage
	$(PYTHON) -m pytest --cov --cov-report=term-missing

lint:  ## check style and formatting
	$(PYTHON) -m ruff check src tests app scripts
	$(PYTHON) -m ruff format --check src tests app scripts

format:
	$(PYTHON) -m ruff format src tests app scripts
	$(PYTHON) -m ruff check --fix src tests app scripts

demo:  ## small end-to-end run (about 8,000 records) with report
	$(PYTHON) -m linkage synth --out data/synthetic/demo --population 3000 --scale 0.1
	$(PYTHON) -m linkage run --config $(DEMO_CONFIG)
	$(PYTHON) -m linkage evaluate --config $(DEMO_CONFIG)
	$(PYTHON) -m linkage report --config $(DEMO_CONFIG)

demo-claude:  ## the demo with the Claude extraction backend, capped at 5 US dollars (run make demo first)
	$(PYTHON) -m linkage run --config configs/demo-claude.yaml
	$(PYTHON) -m linkage evaluate --config configs/demo-claude.yaml

synth-full:  ## generate the full synthetic data (80,000 records)
	$(PYTHON) -m linkage synth --out data/synthetic/full --population 30000 --scale 1.0

full: synth-full  ## full-size run that produces the README results
	$(PYTHON) -m linkage run --config $(FULL_CONFIG)
	$(PYTHON) -m linkage evaluate --config $(FULL_CONFIG)
	$(PYTHON) -m linkage report --config $(FULL_CONFIG)

scale:  ## scale test at twice the full size (160,000 records), see docs/performance.md
	$(PYTHON) -m linkage synth --out data/synthetic/scale --population 60000 --scale 2.0
	$(PYTHON) -m linkage run --config configs/scale.yaml
	$(PYTHON) -m linkage evaluate --config configs/scale.yaml

sample:  ## regenerate the small committed sample in data/sample
	$(PYTHON) scripts/make_sample.py

app:  ## run the upload-two-CSVs demo app locally
	streamlit run app/streamlit_app.py

docs:  ## build the documentation site
	mkdocs build --strict

clean:
	rm -rf outputs reports site data/synthetic .pytest_cache .ruff_cache .coverage
