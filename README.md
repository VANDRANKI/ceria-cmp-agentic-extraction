# A structured ceria synthesis database from chemical mechanical planarization literature using language model agents

This repository holds our code for the article of the same title. The pipeline retrieves ceria
CMP articles and converts them to text and figure images. Language model agents then extract
one structured record per synthesized sample. The records are cleaned and validated against a
fixed schema of 97 scientific field paths.

## Pipeline

| Stage | What it does | Folder |
|---|---|---|
| Retrieve | Screens candidates, reads the curated Zotero library, resolves DOIs through Crossref and Unpaywall, checks PDFs, removes duplicate versions (DOI, then title trigram Jaccard 0.92) | `retrieve/` |
| Parse | Converts each PDF to Markdown and caption-linked figure images with Mistral OCR | `parse/` |
| Extract | Text agent `master_extractor` and figure agent `image_details_extractor`, regeneration after a schema violation, targeted recovery, check against the source text. Values read only from figures go to review against the image and caption | `extract/` |
| Structure | Maps keys, canonicalizes chemical names, normalizes units, applies expert corrections, runs field, record and batch checks, applies completeness filtering | `structure/` |

## Repository structure

```
run_pipeline.py   runs the stages in order, or the constructed example
Makefile          shortcuts for the common commands
config/           models, thresholds, tolerances and Figure 5 categories
prompts/          screening, extraction, regeneration, recovery and checking prompts, word for word as in the paper
schema/           field inventory, Pydantic models, the extraction schema, and the
                  dataset schemas with their checker (schema/dataset/)
rules/            canonical chemical forms, chemical classes, units, key aliases and vocabularies
common/           configuration, service calls, model clients, run manifests and shared record views
retrieve/  parse/  extract/  structure/   the four stages
evaluation/       annotation support (Table 2), development matching, and the screening,
                  duplicate and sample count checks
analysis/         Figures 2 to 5
examples/         a constructed article that runs without any published article, and input templates
notebooks/        a walkthrough of the constructed example
tests/            unit tests and the constructed example
```

## Requirements

Python 3.13.

```
pip install -r requirements.txt
```

## Configuration

Copy `.env.example` to `.env` and fill in your own keys for the Zotero Web API (library ID and
key), Mistral, Google Gemini and OpenAI. Add a contact email for Crossref, Unpaywall and
PubChem. Never commit `.env`. Settings are in `config/pipeline.yaml`.

## Models

| Role | Model in the paper | Setting | Status |
|---|---|---|---|
| Parse | Mistral OCR 2503 (`mistral-ocr-2503`) | `parse.model` | Deprecated by Mistral and listed among its retired models. Mistral names OCR 4.1 as the alternative |
| Text and figure extraction | Gemini 2.5 Pro (`gemini-2.5-pro`) | `extract.text_model`, `extract.figure_model` | Available. Google limits Gemini 2.5 models to existing users |
| Check against the source | GPT-4o (`gpt-4o`) | `extract.check_model` | Available. OpenAI has announced the retirement of the GPT-4o snapshots |

We keep the model identifiers used in this work. A model that its provider has withdrawn can no
longer be called, and the pipeline then stops with a message naming the setting to change. To
run a stage again, set a current model. For Parse, use the identifier of OCR 4.1 given in
[Mistral's model documentation](https://docs.mistral.ai/getting-started/models/models_overview/).
Records produced with a different model can differ from those in the paper. The providers list
their model changes for
[Mistral](https://docs.mistral.ai/getting-started/models/models_overview/),
[Gemini](https://ai.google.dev/gemini-api/docs/deprecations) and
[OpenAI](https://developers.openai.com/api/docs/deprecations).

## How to run

1. Search the publisher interfaces with the Boolean query in `config/pipeline.yaml`. Export the
   candidates as in `examples/templates/candidates.csv`, screen them, and curate the corpus in
   Zotero.

   `python -m retrieve.run screen --candidates candidates.csv`

2. Run the four stages, then the evaluation and the figures.

   `python run_pipeline.py`, or one stage at a time with `--stages retrieve parse extract structure evaluate analysis`

3. Review `outputs/structure/review.csv`. Record expert corrections in
   `data/annotations/corrections.csv` (format in `examples/templates/corrections.csv`) and run
   `--stages structure evaluate analysis` again.

4. Check screening and duplicate detection against labeled sets.

   `python -m evaluation.screening_eval --labels FILE` and `python -m evaluation.duplicate_eval pairs`

Records are written to `outputs/structure/` as `samples.json`, `papers.json` and
`raw/raw_records.json`, in the same format as the dataset (`schema/dataset/`). Every field of
every sample is present. The `source_expressions` of a sample keep the original wording behind
each assumed, derived, converted, mapped or corrected value, and `structure/dataset_format.py`
lists their kinds. Every stage writes a run manifest with the configuration, the models,
fingerprints of the prompts, schema and rules, and the package versions.

The evaluate stage writes the annotation support of Table 2, the number of reference instances
per field, to `outputs/evaluation/table2_annotation_support.csv`.
`evaluation/development_matching.py` compares extracted records with expert annotations field
by field and writes every scoring decision to `development_matching.csv`.

For a copy of the dataset, Figure 2 reads the synthesis temperature and reaction time from the
nested raw records (`abrasive_synthesis`) in `raw/raw_records.json`, with room temperature taken
as 25 °C. For records written by the Structure stage, and for values changed by an expert
correction, it uses the reaction temperature and time of the sample record. Figure 5 reports
coverage over the records linked to a CMP polishing experiment (`contains_polish_step` true).
Figure 3 is written as HTML. For PNG and PDF, install kaleido (`pip install kaleido`) and add
`--static` to `python -m analysis.fig3_sankey_precursor_route_size`.

To try the pipeline without any service or published article, run

```
python run_pipeline.py --example
python -m unittest discover -s tests -t .
```

or `make example` and `make test`. `notebooks/walkthrough.ipynb` goes through the same example
step by step, showing a structured record, its source expressions, the review items and two of
the figures (`pip install notebook` to open it).

The example replays stored agent replies for a small constructed article. One of its samples
stores the same 18 nm value as particle size and crystallite size. The source check flags it
and an expert correction removes the particle size. The result is checked against
`examples/constructed/expected_samples.json`.

## Data

This repository contains code only. It does not contain the articles, their text or figures,
or the extracted dataset, because the articles were accessed under publisher text and data
mining and institutional licensing conditions. The dataset is available from the corresponding
author on reasonable request. A copy of the dataset can be checked and plotted directly.

```
python -m schema.dataset_check --samples samples.json --papers papers.json
python -m analysis.fig2_precursor_distributions --samples samples.json --raw raw/raw_records.json --out figures
python -m analysis.fig4_temperature_size --samples samples.json --out figures
```

With make, `make check figures SAMPLES=samples.json PAPERS=papers.json RAW=raw/raw_records.json`
checks the copy and draws Figures 2 to 5.

## Citation

Citation details will be added on publication.

## License

MIT, see `LICENSE`.
