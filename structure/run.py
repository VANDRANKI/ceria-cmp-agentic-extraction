"""Structure stage.

    python -m structure.run [--extract-dir DIR] [--out DIR] [--corrections FILE] [--offline]

Reads the per-article extraction files, applies any expert corrections
(structure/expert_corrections.py), and writes to outputs/structure/ in the dataset format
(structure/dataset_format.py, schema/dataset/):

  samples.json               retained sample records with every field and their source_expressions
  papers.json                paper metadata
  raw/raw_records.json       every record as extracted, before filtering, with the source of
                             figure-derived and recovered values
  completeness_filter.csv    core fields populated in each record and whether it was retained
  review.csv                 every item referred for review, from Extract and Structure
  chemicals.csv              reported chemical names, canonical forms and PubChem identities
  report.json                record counts after each operation
  run_manifest_structure.json   software versions, configuration and fingerprints of the run

A sample_id that repeats within a paper receives a _2, _3 suffix. --offline skips the PubChem
lookup.
"""

import argparse
from collections import Counter
from pathlib import Path

from common.config import data_dir, load_config, output_dir, repo_path
from common.io import read_json, write_csv, write_json
from common.manifest import shown_path, write_manifest
from schema.models import PaperMetadata, validation_errors
from structure import completeness_filter, expert_corrections as expert
from structure.chemicals import chemical_class
from structure.dataset_format import paper_entry, sample_entry
from structure.key_mapping import map_record
from structure.normalize import Normalizer
from structure.pubchem import PubChemCache
from structure.validation import batch_checks, field_checks, record_checks

REVIEW_COLUMNS = ["stage", "paper_id", "record_id", "sample_id", "check", "path", "message",
                  "action", "detail"]


def _sample_id(paper_id: str, sample_id: str, seen: Counter) -> str:
    seen[(paper_id, sample_id)] += 1
    count = seen[(paper_id, sample_id)]
    return sample_id if count == 1 else f"{sample_id}_{count}"


def structure_documents(documents: list[dict], settings: dict, corrections: dict | None = None) -> dict:
    """Run key mapping, normalization, expert corrections, validation and completeness filtering."""
    corrections = corrections or {}
    normalize = Normalizer(settings["room_temperature_c"])
    records, raw_records, review, papers = [], [], [], []
    counts = Counter()
    seen: Counter = Counter()

    for document in documents:
        paper = document["paper"]
        paper_id = paper["paper_id"]
        papers.append(paper_entry(paper))
        for error in validation_errors(PaperMetadata, paper, "structure"):
            review.append({"stage": "structure", "paper_id": paper_id, "check": "paper metadata",
                           "path": ".".join(map(str, error["loc"])), "message": error["msg"],
                           "action": "flagged"})
        for item in document.get("review", []):
            review.append({"stage": "extract", "paper_id": paper_id,
                           "sample_id": item.get("sample_id", ""), "check": item.get("reason", ""),
                           "path": item.get("field", ""), "message": item.get("reason", ""),
                           "action": "review", "detail": item.get("detail", "")})

        for raw in document["samples"]:
            counts["raw records"] += 1
            extracted_id = str(raw.get("sample_id") or "NA")
            sample_id = _sample_id(paper_id, extracted_id, seen)
            record_id = f"{paper_id}/{sample_id}"
            mapped, sidecar, _ = map_record(raw)
            record, notes, flags = normalize(mapped)
            sidecar += notes
            flags += expert.apply(record, corrections.get(record_id, []), sidecar)
            flags += field_checks(record, sidecar)
            flags += record_checks(record, sidecar, settings)
            record.update({"record_id": record_id, "paper_id": paper_id, "sample_id": sample_id})
            records.append({"record": record, "sidecar": sidecar})
            raw_records.append({"sample_id": sample_id, "paper_id": paper_id, "record": raw,
                                "field_sources": document.get("field_sources", {}).get(extracted_id, {})})
            for flag in flags:
                review.append({"stage": "structure", "paper_id": paper_id, "record_id": record_id,
                               "sample_id": sample_id, **flag})
            counts["fields moved to sidecar by field checks"] += sum(
                1 for f in flags if f["check"] == "field" and f["action"] == "moved to sidecar")
            counts["record check flags"] += sum(1 for f in flags if f["check"] == "record")
            counts["expert corrections applied"] += sum(
                1 for f in flags if f["check"] == "expert" and f["action"] != "not applied")

    known = {item["record"]["record_id"] for item in records}
    for record_id in sorted(set(corrections) - known):
        review.append({"stage": "structure", "record_id": record_id, "check": "expert",
                       "action": "not applied", "message": "correction for a record that does not exist"})

    batch = batch_checks([item["record"] for item in records], settings)
    by_id = {item["record"]["record_id"]: item["record"] for item in records}
    for flag in batch:
        record = by_id[flag["record_id"]]
        review.append({"stage": "structure", "paper_id": record["paper_id"],
                       "sample_id": record["sample_id"], **flag})
    counts["batch check flags"] = len(batch)

    filtering = settings["completeness_filter"]
    kept, set_aside = completeness_filter.apply([item["record"] for item in records],
                                            filtering["core_fields"], filtering["min_populated"])
    kept_ids = {record["record_id"] for record in kept}
    samples = [sample_entry(item["record"], item["sidecar"]) for item in records
               if item["record"]["record_id"] in kept_ids]
    filter_rows = [{"paper_id": item["record"]["paper_id"], "sample_id": item["record"]["sample_id"],
                    "core_fields_populated": completeness_filter.populated_core_fields(
                        item["record"], filtering["core_fields"]),
                    "retained": item["record"]["record_id"] in kept_ids} for item in records]
    counts["records after validation"] = len(records)
    counts["records retained by completeness filtering"] = len(kept)
    counts["records set aside by completeness filtering"] = len(set_aside)
    return {"samples": samples, "papers": papers, "raw_records": raw_records,
            "completeness_filter": filter_rows, "review": review, "counts": dict(counts)}


def chemical_table(samples: list[dict], cache: PubChemCache | None) -> list[dict]:
    """Return one row per distinct precursor or precipitant, with the reported spellings."""
    reported: dict[tuple, set] = {}
    for sample in samples:
        for field in ("precursor_chemical", "precipitant"):
            if not sample.get(field):
                continue
            spellings = reported.setdefault((field, sample[field]), set())
            expression = sample["source_expressions"].get(field)
            if expression and expression.get("kind") == "reported":
                spellings.add(expression["original"])
    rows = []
    for (field, name), spellings in sorted(reported.items()):
        info = chemical_class(name)
        row = {"field": field, "canonical": name, "reported_forms": "; ".join(sorted(spellings)),
               "category": info.get("category", ""), "host_group": info.get("host_group", "")}
        if cache is not None:
            found = cache.lookup(info.get("pubchem_name") or name)
            row.update({"pubchem_cid": (found or {}).get("cid", ""),
                        "pubchem_formula": (found or {}).get("formula", ""),
                        "pubchem_status": "found" if found else "not found"})
        rows.append(row)
    return rows


def write_outputs(result: dict, out: Path, cache: PubChemCache | None) -> None:
    """Write the Structure stage files."""
    write_json(out / "samples.json", result["samples"])
    write_json(out / "papers.json", result["papers"])
    write_json(out / "raw" / "raw_records.json", result["raw_records"])
    write_csv(out / "completeness_filter.csv", result["completeness_filter"])
    write_csv(out / "review.csv", result["review"], REVIEW_COLUMNS)
    write_csv(out / "chemicals.csv", chemical_table(result["samples"], cache))
    write_json(out / "report.json", result["counts"])
    if cache is not None:
        cache.save()


def run(extract_dir: Path, out: Path, offline: bool = False, corrections_file: Path | None = None) -> dict:
    """Run the Structure stage on a folder of extraction files."""
    settings = load_config()["structure"]
    corrections_file = corrections_file or repo_path(settings["corrections"])
    documents = [read_json(path) for path in sorted(extract_dir.glob("*.json"))]
    result = structure_documents(documents, settings, expert.load(corrections_file))
    cache = None if offline or not settings["pubchem_lookup"] else PubChemCache(out / "pubchem_cache.json")
    write_outputs(result, out, cache)
    write_manifest(out, "structure", extract_files=len(documents),
                   corrections=shown_path(corrections_file) if corrections_file.is_file() else None)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Structure stage")
    parser.add_argument("--extract-dir", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--corrections", type=Path, default=None, help="expert corrections CSV")
    parser.add_argument("--offline", action="store_true", help="skip the PubChem lookup")
    args = parser.parse_args()
    result = run(args.extract_dir or data_dir("extract"), args.out or output_dir("structure"),
                 args.offline, args.corrections)
    for name, count in result["counts"].items():
        print(f"{name}: {count}")


if __name__ == "__main__":
    main()
