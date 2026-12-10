"""Sample counts per paper: extracted against annotated.

For each annotated paper the number of sample records emitted by the Extract stage is
compared with the number of samples the expert annotated. Equal totals do not mean the same
samples were found.

    python -m evaluation.sample_counts --annotations FILE [--extract-dir DIR] [--out DIR]
"""

import argparse
from collections import defaultdict
from pathlib import Path

from common.config import data_dir, output_dir
from common.io import read_csv, read_json, write_csv


def compare(emitted: dict[str, int], annotations: list[dict]) -> list[dict]:
    """Return one row per annotated paper and a total row."""
    annotated = defaultdict(set)
    for row in annotations:
        annotated[row["paper_id"]].add(row["reference_sample"])
    rows = []
    for paper_id, samples in sorted(annotated.items()):
        found = emitted.get(paper_id, 0)
        difference = found - len(samples)
        rows.append({"paper_id": paper_id, "annotated": len(samples), "emitted": found,
                     "difference": difference,
                     "comparison": "equal" if difference == 0 else ("fewer" if difference < 0 else "more")})
    rows.append({"paper_id": "total", "annotated": sum(r["annotated"] for r in rows),
                 "emitted": sum(r["emitted"] for r in rows),
                 "difference": sum(r["difference"] for r in rows),
                 "comparison": f"{sum(r['comparison'] == 'equal' for r in rows)} equal, "
                               f"{sum(r['comparison'] == 'fewer' for r in rows)} fewer, "
                               f"{sum(r['comparison'] == 'more' for r in rows)} more"})
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description="Emitted and annotated sample counts")
    parser.add_argument("--annotations", type=Path, required=True)
    parser.add_argument("--extract-dir", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    emitted = {}
    for path in sorted((args.extract_dir or data_dir("extract")).glob("*.json")):
        document = read_json(path)
        emitted[document["paper_id"]] = len(document["samples"])
    rows = compare(emitted, read_csv(args.annotations))
    write_csv((args.out or output_dir("evaluation")) / "sample_counts.csv", rows)
    print(rows[-1])


if __name__ == "__main__":
    main()
