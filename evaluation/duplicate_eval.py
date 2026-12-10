"""Duplicate detection check around the title-similarity threshold.

Candidate article pairs whose title trigram Jaccard similarity lies between 0.85 and 0.98 are
labeled by hand, and the 0.92 decision is compared with the labels.

    python -m evaluation.duplicate_eval pairs [--items FILE] [--out DIR]
    python -m evaluation.duplicate_eval score --labels FILE [--out DIR]

pairs  writes duplicate_pairs.csv with an empty label_duplicate column to fill in.
score  reads the labeled file and writes duplicate_evaluation.csv.
"""

import argparse
from pathlib import Path

from common.config import data_dir, load_config, output_dir
from common.io import read_csv, read_jsonl, write_csv
from evaluation.screening_eval import as_bool, binary_scores
from retrieve.deduplicate import candidate_pairs


def main() -> None:
    parser = argparse.ArgumentParser(description="Duplicate detection evaluation")
    commands = parser.add_subparsers(dest="command", required=True)
    pairs = commands.add_parser("pairs", help="list candidate pairs in the evaluation band")
    pairs.add_argument("--items", type=Path, default=None)
    pairs.add_argument("--out", type=Path, default=None)
    scoring = commands.add_parser("score", help="score the 0.92 decision on labeled pairs")
    scoring.add_argument("--labels", type=Path, required=True)
    scoring.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    config = load_config()
    out = args.out or output_dir("evaluation")
    if args.command == "pairs":
        low, high = config["evaluation"]["duplicate_band"]
        items = read_jsonl(args.items or data_dir("retrieve", "zotero_items.jsonl"))
        rows = candidate_pairs(items, low, high)
        write_csv(out / "duplicate_pairs.csv", rows)
        print(f"{len(rows)} pairs with title similarity {low} to {high} -> {out / 'duplicate_pairs.csv'}")
    else:
        threshold = config["retrieve"]["title_jaccard_threshold"]
        rows = [r for r in read_csv(args.labels) if str(r.get("label_duplicate", "")).strip()]
        result = binary_scores([(as_bool(r["label_duplicate"]), float(r["similarity"]) >= threshold)
                                for r in rows])
        write_csv(out / "duplicate_evaluation.csv", [{"threshold": threshold, **result}])
        print(f"threshold {threshold}: {result}")


if __name__ == "__main__":
    main()
