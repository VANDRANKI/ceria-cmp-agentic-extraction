"""Reading and writing JSON, JSON Lines and CSV files in UTF-8."""

import csv
import json
from pathlib import Path
from typing import Iterable


def read_json(path: Path):
    """Return the parsed content of a JSON file."""
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path: Path, data) -> None:
    """Write data as indented JSON, keeping non-ASCII characters such as ° and µ."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def read_jsonl(path: Path) -> list[dict]:
    """Return the records of a JSON Lines file."""
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def write_jsonl(path: Path, records: Iterable[dict]) -> None:
    """Write one JSON record per line."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def read_records(path: Path) -> list[dict]:
    """Return the records of a samples.json array, or of a JSON Lines file."""
    return read_jsonl(path) if Path(path).suffix == ".jsonl" else read_json(path)


def read_csv(path: Path) -> list[dict]:
    """Return the rows of a CSV file as dictionaries."""
    with open(path, encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict], fieldnames: list[str] | None = None) -> None:
    """Write dictionaries as CSV. Columns follow fieldnames, or first appearance in rows."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if fieldnames is None:
        fieldnames = list(dict.fromkeys(key for row in rows for key in row))
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
