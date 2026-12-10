"""Screening check against the curator's labels.

The verifier decisions on candidate articles stratified by publisher are compared with the
curator's labels for the three screening criteria: is_ceria, has_synthesis and in_scope.

    python -m evaluation.screening_eval --labels FILE [--out DIR]

The label file has the columns doi, publisher, label_is_ceria, label_has_synthesis,
label_in_scope, pred_is_ceria, pred_has_synthesis and pred_in_scope (true or false), as in
examples/templates/screening_labels.csv. The pred_* columns are those of screening.csv.
"""

import argparse
from pathlib import Path

from common.config import output_dir
from common.io import read_csv, write_csv

CRITERIA = ("is_ceria", "has_synthesis", "in_scope")
TRUE = {"true", "yes", "1", "y"}


def as_bool(text) -> bool:
    """Read true, yes, y or 1 as True."""
    return str(text).strip().casefold() in TRUE


def binary_scores(pairs: list[tuple[bool, bool]]) -> dict:
    """Confusion counts, precision, recall, F1 and accuracy of (label, prediction) pairs."""
    tp = sum(1 for label, pred in pairs if label and pred)
    fp = sum(1 for label, pred in pairs if not label and pred)
    fn = sum(1 for label, pred in pairs if label and not pred)
    tn = sum(1 for label, pred in pairs if not label and not pred)
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None
    return {"n": len(pairs), "TP": tp, "FP": fp, "FN": fn, "TN": tn,
            "precision": None if precision is None else round(precision, 3),
            "recall": None if recall is None else round(recall, 3),
            "f1": None if f1 is None else round(f1, 3),
            "accuracy": round((tp + tn) / len(pairs), 3) if pairs else None}


def evaluate(rows: list[dict]) -> list[dict]:
    """Return one row per criterion for all articles and for each publisher stratum."""
    strata = {"all": rows}
    for row in rows:
        strata.setdefault(row.get("publisher") or "unknown", []).append(row)
    table = []
    for stratum, members in strata.items():
        for criterion in CRITERIA:
            pairs = [(as_bool(r[f"label_{criterion}"]), as_bool(r[f"pred_{criterion}"])) for r in members]
            table.append({"stratum": stratum, "criterion": criterion, **binary_scores(pairs)})
    return table


def main() -> None:
    parser = argparse.ArgumentParser(description="Screening evaluation")
    parser.add_argument("--labels", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    table = evaluate(read_csv(args.labels))
    write_csv((args.out or output_dir("evaluation")) / "screening_evaluation.csv", table)
    for row in table:
        if row["stratum"] == "all":
            print(f"{row['criterion']:<14} n={row['n']} precision={row['precision']} "
                  f"recall={row['recall']} f1={row['f1']}")


if __name__ == "__main__":
    main()
