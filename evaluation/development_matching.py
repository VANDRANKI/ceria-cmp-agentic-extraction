"""Matching extracted records against expert annotations.

Extracted records are compared with expert annotations field by field. Table 2 (annotation
support) is written by evaluation/annotation_support.py.

    python -m evaluation.development_matching --annotations FILE [--samples FILE] [--out DIR]

The annotation file has one row per annotated paper–sample–field instance, with the columns
paper_id, reference_sample, precursor_chemical, molar_ratio, synthesis_temperature, field,
value and unit. Field names are the keys of evaluation.fields in config/pipeline.yaml.

Samples are aligned within a paper by the precursor–ratio–temperature key. Scoring,
per field:
  F1 = 2TP / (2TP + FP + FN)
  reference value, extracted value matches          TP
  reference value, extracted value missing          FN
  reference value, extracted value does not match   FP and FN
  no reference value, extracted value present       FP
  unmatched reference sample                        FN for each reference value
  unmatched extracted sample                        FP for each populated scored field
A reference of 0 °C is handled in evaluation/matching.py. The annotations are taken to be
complete for the scored fields of every annotated sample. Every scoring decision is written to
development_outcomes.csv.
"""

import argparse
from collections import defaultdict
from pathlib import Path

from common.config import load_config, output_dir
from common.io import read_csv, read_records, write_csv
from common.record_views import record_id
from evaluation.annotation_support import support
from evaluation.matching import extracted_value, record_key, sample_key, temperature_c, values_match


def _shown(value) -> str:
    if isinstance(value, dict):
        return f"{value.get('value')} {value.get('unit') or ''}".strip()
    return "" if value is None else str(value)


def _align(records: list[dict], references: list[str], keys: dict[str, tuple]) -> tuple:
    """Pair each reference sample with the first unused record sharing its key."""
    pairs, used = [], set()
    for reference in references:
        match = next((r for r in records if id(r) not in used and record_key(r) == keys[reference]), None)
        if match is not None:
            used.add(id(match))
        pairs.append((reference, match))
    unmatched = [r for r in records if id(r) not in used]
    return pairs, unmatched


def score(records: list[dict], annotations: list[dict], settings: dict) -> tuple[list[dict], list[dict]]:
    """Return the development matching table and the list of scoring outcomes."""
    fields = settings["fields"]
    references: dict[str, dict[str, dict[str, dict]]] = defaultdict(dict)
    keys: dict[tuple, tuple] = {}
    for row in annotations:
        sample = references[row["paper_id"]].setdefault(row["reference_sample"], {})
        if row["field"] in fields and str(row.get("value", "")).strip():
            sample[row["field"]] = row
        keys[(row["paper_id"], row["reference_sample"])] = sample_key(
            row["precursor_chemical"], row["molar_ratio"],
            temperature_c(row["synthesis_temperature"]) if row["synthesis_temperature"] else None)

    by_paper = defaultdict(list)
    for record in records:
        by_paper[record["paper_id"]].append(record)

    outcomes = []

    def add(field, paper_id, reference_sample, identifier, outcome, extracted="", reference=""):
        outcomes.append({"field": field, "paper_id": paper_id, "reference_sample": reference_sample,
                         "record_id": identifier, "outcome": outcome,
                         "extracted": _shown(extracted), "reference": reference})

    for paper_id, samples in references.items():
        paper_keys = {name: keys[(paper_id, name)] for name in samples}
        pairs, unmatched = _align(by_paper.get(paper_id, []), list(samples), paper_keys)
        for reference_sample, record in pairs:
            annotated = samples[reference_sample]
            for field, spec in fields.items():
                row = annotated.get(field)
                got = extracted_value(record, spec) if record else None
                identifier = record_id(record) if record else ""
                reference_text = f"{row['value']} {row.get('unit', '')}".strip() if row else ""
                if row and got is None:
                    add(field, paper_id, reference_sample, identifier, "FN", "", reference_text)
                elif row and values_match(field, spec, got, row["value"], row.get("unit", "")):
                    add(field, paper_id, reference_sample, identifier, "TP", got, reference_text)
                elif row:
                    # A wrong value is both a spurious value and a missed one.
                    add(field, paper_id, reference_sample, identifier, "FP", got, reference_text)
                    add(field, paper_id, reference_sample, identifier, "FN", got, reference_text)
                elif got is not None:
                    add(field, paper_id, reference_sample, identifier, "FP", got, "")
        for record in unmatched:
            for field, spec in fields.items():
                got = extracted_value(record, spec)
                if got is not None:
                    add(field, paper_id, "", record_id(record), "FP", got, "")

    counts = defaultdict(lambda: {"TP": 0, "FP": 0, "FN": 0})
    for outcome in outcomes:
        counts[outcome["field"]][outcome["outcome"]] += 1

    table = []
    for row in support(annotations, fields):
        c = counts[row["field"]]
        denominator = 2 * c["TP"] + c["FP"] + c["FN"]
        table.append({**row, "TP": c["TP"], "FP": c["FP"], "FN": c["FN"],
                      "f1": round(2 * c["TP"] / denominator, 2) if denominator else "NA"})
    return table, outcomes


def main() -> None:
    parser = argparse.ArgumentParser(description="Development matching against expert annotations")
    parser.add_argument("--annotations", type=Path, required=True)
    parser.add_argument("--samples", type=Path, default=None, help="samples.json")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    records = read_records(args.samples or output_dir("structure", "samples.json"))
    table, outcomes = score(records, read_csv(args.annotations), load_config()["evaluation"])
    out = args.out or output_dir("evaluation")
    write_csv(out / "development_matching.csv", table)
    write_csv(out / "development_outcomes.csv", outcomes)
    for row in table:
        print(f"{row['label']:<34} {str(row['reference_instances']):>5}  {row['f1']}")


if __name__ == "__main__":
    main()
