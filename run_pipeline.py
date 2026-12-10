"""Run the pipeline.

    python run_pipeline.py                              every stage, in order
    python run_pipeline.py --stages structure analysis  selected stages
    python run_pipeline.py --example                    the constructed example, offline

Stages:

  retrieve   curated Zotero library to verified article PDFs
  parse      PDFs to Markdown and figure images with Mistral OCR
  extract    text and figure agents, regeneration, recovery, check
  structure  key mapping, normalization, validation, filtering
  evaluate   annotation support (Table 2) and sample counts
  analysis   Figures 2 to 5

Candidate screening (python -m retrieve.run screen) comes before curation and is run on its
own, as are the screening and duplicate evaluations (evaluation/).
"""

import argparse
import sys

from analysis import (fig2_precursor_distributions, fig3_sankey_precursor_route_size,
                      fig4_temperature_size, fig5_field_coverage)
from common.config import REPO_ROOT, data_dir, load_config, output_dir, repo_path
from common.io import read_csv, read_json, read_records, write_csv, write_json
from common.manifest import shown_path, write_manifest
from evaluation import annotation_support, development_matching, sample_counts
from extract.replay import ReplayClient
from extract.run import extract_paper

STAGES = ["retrieve", "parse", "extract", "structure", "evaluate", "analysis"]
EXAMPLE = REPO_ROOT / "examples" / "constructed"


def draw_figures(records: list[dict], out, raw_records: list[dict] | None = None) -> None:
    """Draw Figures 2 to 5 from structured records. Figure 2 also reads the raw records."""
    fig2_precursor_distributions.draw(records, out, raw_records)
    fig3_sankey_precursor_route_size.draw(records, out)
    fig4_temperature_size.draw(records, out)
    fig5_field_coverage.draw(records, out)
    write_manifest(out, "analysis", records=len(records))


def evaluate(records_path, annotations, extract_dir, out) -> None:
    """Write the annotation support of Table 2, the development matching with its scoring
    outcomes, and the sample counts."""
    rows = read_csv(annotations)
    settings = load_config()["evaluation"]
    write_csv(out / "table2_annotation_support.csv", annotation_support.support(rows, settings["fields"]))
    table, outcomes = development_matching.score(read_records(records_path), rows, settings)
    write_csv(out / "development_matching.csv", table)
    write_csv(out / "development_outcomes.csv", outcomes)
    emitted = {}
    for path in sorted(extract_dir.glob("*.json")):
        document = read_json(path)
        emitted[document["paper_id"]] = len(document["samples"])
    write_csv(out / "sample_counts.csv", sample_counts.compare(emitted, rows))
    write_manifest(out, "evaluate", annotations=shown_path(annotations), records=shown_path(records_path))


def run_stages(stages: list[str]) -> None:
    """Run the named stages in pipeline order."""
    config = load_config()
    for stage in [s for s in STAGES if s in stages]:
        print(f"== {stage}")
        if stage == "retrieve":
            from retrieve.run import run_collect
            run_collect()
        elif stage == "parse":
            from parse.run import main as parse_main
            parse_main()
        elif stage == "extract":
            from extract.run import parsed_folders, run as extract_run
            extract_run(parsed_folders(data_dir("parse")), data_dir("extract"))
        elif stage == "structure":
            from structure.run import run as structure_run
            result = structure_run(data_dir("extract"), output_dir("structure"))
            for name, count in result["counts"].items():
                print(f"{name}: {count}")
        elif stage == "evaluate":
            annotations = repo_path(config["evaluation"]["annotations"])
            if not annotations.is_file():
                print(f"skipped: no annotation file at {annotations}")
                continue
            evaluate(output_dir("structure", "samples.json"), annotations, data_dir("extract"),
                     output_dir("evaluation"))
        elif stage == "analysis":
            raw = output_dir("structure", "raw", "raw_records.json")
            draw_figures(read_records(output_dir("structure", "samples.json")), output_dir("figures"),
                         read_records(raw) if raw.is_file() else None)


def run_example() -> bool:
    """Run Extract with stored replies, then Structure with the expert correction of
    examples/constructed/corrections.csv, the evaluation and the figures, offline.

    Returns True when the structured records equal examples/constructed/expected_samples.json.
    """
    from structure.run import run as structure_run

    config = load_config()
    out = output_dir("example")
    client = ReplayClient.from_folder(EXAMPLE / "replies")
    clients = {"text": client, "figure": client, "check": client}
    write_json(out / "extract" / "constructed.json", extract_paper(EXAMPLE, clients, config["extract"]))
    result = structure_run(out / "extract", out / "structure", offline=True,
                           corrections_file=EXAMPLE / "corrections.csv")

    annotations = read_csv(EXAMPLE / "reference_annotations.csv")
    write_csv(out / "evaluation" / "table2_annotation_support.csv",
              annotation_support.support(annotations, config["evaluation"]["fields"]))
    table, outcomes = development_matching.score(result["samples"], annotations, config["evaluation"])
    write_csv(out / "evaluation" / "development_matching.csv", table)
    write_csv(out / "evaluation" / "development_outcomes.csv", outcomes)
    draw_figures(result["samples"], out / "figures", result["raw_records"])

    expected = read_json(EXAMPLE / "expected_samples.json")
    matches = result["samples"] == expected
    for name, count in result["counts"].items():
        print(f"{name}: {count}")
    print(f"items for review: {len(result['review'])}")
    print("constructed example, not an article result: reference instances and development "
          "matching F1")
    for row in table:
        print(f"{row['label']:<34} {row['reference_instances']:>3}  {row['f1']}")
    print(f"structured records {'match' if matches else 'DIFFER FROM'} the expected records")
    print(f"outputs written to {out}")
    return matches


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--stages", nargs="+", choices=STAGES, default=STAGES)
    parser.add_argument("--example", action="store_true", help="run the constructed example offline")
    args = parser.parse_args()
    if args.example:
        sys.exit(0 if run_example() else 1)
    run_stages(args.stages)


if __name__ == "__main__":
    main()
