"""Extract stage.

    python -m extract.run [--parse-dir DIR | --paper DIR] [--out DIR]

For each parsed article the stage runs, in order:

1. the text pass (master_extractor) over the article Markdown,
2. validation of each sample record, and regeneration of the violated fields,
3. the figure pass (image_details_extractor) over each figure and its caption,
4. the combination of text and figure values (extract/merge.py),
5. targeted recovery of a missing synthesis method, precursor or particle size,
6. the check of populated fields against the source text.

A text check cannot confirm a value that appears only in a figure, so every value supplied by
a figure alone is referred for review against its image and caption, with any verdict of the
source check kept in the detail.

One JSON file is written per article with the samples, the figure outputs, the provenance
of figure-derived and recovered fields, and every item referred for expert review.
"""

import argparse
import json
from pathlib import Path

from common.config import data_dir, load_config
from common.io import read_json, write_json
from common.llm import make_client
from common.manifest import prompt_fingerprints, write_manifest
from extract.image_details_extractor import image_details_extractor
from extract.master_extractor import master_extractor
from extract.merge import merge
from extract.recover import missing_fields, recover
from extract.regenerate import regenerate
from extract.source_check import for_review, source_check
from schema.models import SampleRecord, validation_errors


def _validate_and_regenerate(client, sample: dict, markdown: str, attempts: int, log: dict) -> list:
    errors = validation_errors(SampleRecord, sample, "extract")
    for _ in range(attempts):
        if not errors:
            break
        corrected = regenerate(client, sample, errors, markdown)
        if corrected is None:
            break
        log["regenerated"].append({"sample_id": sample.get("sample_id", ""),
                                   "violations": [".".join(map(str, e["loc"])) for e in errors]})
        sample.clear()
        sample.update(corrected)
        errors = validation_errors(SampleRecord, sample, "extract")
    return errors


def extract_paper(folder: Path, clients: dict, settings: dict) -> dict:
    """Run the Extract stage on one parsed article folder and return its output document."""
    manifest = read_json(folder / "manifest.json")
    markdown = (folder / manifest.get("markdown", "paper.md")).read_text(encoding="utf-8")
    figure_list = read_json(folder / manifest.get("figures", "figures.json"))
    paper_id = manifest["paper_id"]
    review, log = [], {"regenerated": [], "recovered": [], "text_pass_samples": 0}

    try:
        samples = master_extractor(clients["text"], markdown)
    except json.JSONDecodeError:
        samples = []
        review.append({"sample_id": "", "field": "", "reason": "text pass reply is not JSON"})
    log["text_pass_samples"] = len(samples)

    for sample in samples:
        errors = _validate_and_regenerate(clients["text"], sample, markdown,
                                          settings["max_regeneration_attempts"], log)
        for error in errors:
            review.append({"sample_id": sample.get("sample_id", ""),
                           "field": ".".join(map(str, error["loc"])),
                           "reason": "schema violation not resolved by regeneration",
                           "detail": error["msg"]})

    figures = []
    for figure in figure_list:
        image = folder / figure["image"]
        if not image.is_file():
            continue
        try:
            output = image_details_extractor(clients["figure"], image, figure.get("caption", ""))
        except json.JSONDecodeError:
            output = {}
            review.append({"sample_id": "", "field": "", "figure": figure["image"],
                           "reason": "figure pass reply is not JSON"})
        figures.append({**figure, "output": output})

    samples, sources, merge_review, unmapped = merge(samples, figures)
    review.extend(merge_review)

    # Recovery runs after the merge, so a value supplied by a figure is not searched for again.
    for sample in samples:
        for field in missing_fields(sample, settings["recovery_fields"]):
            value = recover(clients["text"], sample, field, markdown)
            if value is not None:
                sample[field] = value
                sources.setdefault(sample.get("sample_id", ""), {})[field] = "recovery"
                log["recovered"].append({"sample_id": sample.get("sample_id", ""), "field": field})

    for sample in samples:
        sample_id = sample.get("sample_id", "")
        figure_only = sorted(f for f, s in sources.get(sample_id, {}).items() if s == "figure")
        verdicts = {}
        for finding in for_review(source_check(clients["check"], sample, markdown)):
            field = finding.get("field") or ""
            if field in figure_only:
                verdicts[field] = f"source check: {finding.get('verdict')}"
                continue
            review.append({"sample_id": sample_id, "field": field,
                           "reason": f"source check: {finding.get('verdict')}",
                           "detail": finding.get("note") or "",
                           "evidence": finding.get("evidence") or "",
                           "field_source": sources.get(sample_id, {}).get(field, "text")})
        for field in figure_only:
            review.append({"sample_id": sample_id, "field": field,
                           "reason": "figure value: review against the image and caption",
                           "detail": verdicts.get(field, ""), "evidence": "", "field_source": "figure"})

    return {"paper": {k: v for k, v in manifest.items() if k not in ("markdown", "figures", "ocr_model")},
            "paper_id": paper_id, "samples": samples, "field_sources": sources,
            "figures": figures, "unmapped_figure_keys": unmapped,
            "review": review, "log": log,
            "run": {"ocr_model": manifest.get("ocr_model"),
                    "models": {role: getattr(client, "model", "") for role, client in clients.items()},
                    "prompts_sha256": prompt_fingerprints()}}


def make_clients(settings: dict) -> dict:
    """Return the text, figure and check clients named in config/pipeline.yaml."""
    return {"text": make_client(settings["text_model"], "extract.text_model"),
            "figure": make_client(settings["figure_model"], "extract.figure_model"),
            "check": make_client(settings["check_model"], "extract.check_model")}


def run(folders: list[Path], out: Path) -> None:
    """Extract every parsed article folder that has no output file yet."""
    settings = load_config()["extract"]
    clients = make_clients(settings)
    write_manifest(out, "extract", articles=len(folders))
    for folder in folders:
        target = out / f"{folder.name}.json"
        if target.exists():
            continue
        document = extract_paper(folder, clients, settings)
        write_json(target, document)
        print(f"{folder.name}: {len(document['samples'])} samples, {len(document['review'])} for review")


def parsed_folders(parse_dir: Path) -> list[Path]:
    """Return the article folders written by the Parse stage."""
    return sorted(path.parent for path in parse_dir.glob("*/manifest.json"))


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract stage")
    parser.add_argument("--parse-dir", type=Path, default=None, help="folder of parsed articles")
    parser.add_argument("--paper", type=Path, default=None, help="one parsed article folder")
    parser.add_argument("--out", type=Path, default=None, help="output folder")
    args = parser.parse_args()
    folders = [args.paper] if args.paper else parsed_folders(args.parse_dir or data_dir("parse"))
    run(folders, args.out or data_dir("extract"))


if __name__ == "__main__":
    main()
