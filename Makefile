# Shortcuts for the common commands. Each target runs one Python command, so the same
# commands also work without make (see the README).

PYTHON ?= python
SAMPLES ?= samples.json
PAPERS ?= papers.json
RAW ?= raw/raw_records.json
OUT ?= figures

.PHONY: install example test pipeline check figures clean

install:
	$(PYTHON) -m pip install -r requirements.txt

example:
	$(PYTHON) run_pipeline.py --example

test:
	$(PYTHON) -m unittest discover -s tests -t .

pipeline:
	$(PYTHON) run_pipeline.py

# Check and plot a copy of the dataset: make check figures SAMPLES=... PAPERS=... RAW=...
check:
	$(PYTHON) -m schema.dataset_check --samples $(SAMPLES) --papers $(PAPERS)

figures:
	$(PYTHON) -m analysis.fig2_precursor_distributions --samples $(SAMPLES) --raw $(RAW) --out $(OUT)
	$(PYTHON) -m analysis.fig3_sankey_precursor_route_size --samples $(SAMPLES) --out $(OUT)
	$(PYTHON) -m analysis.fig4_temperature_size --samples $(SAMPLES) --out $(OUT)
	$(PYTHON) -m analysis.fig5_field_coverage --samples $(SAMPLES) --out $(OUT)

clean:
	$(PYTHON) -c "import shutil; [shutil.rmtree(p, ignore_errors=True) for p in ('outputs/example', 'outputs/notebook')]"
