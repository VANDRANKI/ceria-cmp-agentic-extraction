"""Annotation support, Table 2.

Counts the reference instances per scientific field: the annotated paper–sample–field
combinations with a recorded value.

    python -m evaluation.annotation_support --annotations FILE [--out DIR]

The annotation file is described in evaluation/development_matching.py.
"""

import argparse
from pathlib import Path

from common.config import load_config, output_dir
from common.io import read_csv, write_csv


def support(annotations: list[dict], fields: dict) -> list[dict]:
    """Return one row per field of Table 2 with its number of reference instances."""
    instances = {(row["paper_id"], row["reference_sample"], row["field"]) for row in annotations
                 if row["field"] in fields and str(row.get("value", "")).strip()}
    return [{"field": field, "label": spec["label"],
             "reference_instances": sum(1 for _, _, name in instances if name == field)}
            for field, spec in fields.items()]


def main() -> None:
    parser = argparse.ArgumentParser(description="Annotation support, Table 2")
    parser.add_argument("--annotations", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    table = support(read_csv(args.annotations), load_config()["evaluation"]["fields"])
    write_csv((args.out or output_dir("evaluation")) / "table2_annotation_support.csv", table)
    for row in table:
        print(f"{row['label']:<34} {row['reference_instances']:>5}")


if __name__ == "__main__":
    main()
