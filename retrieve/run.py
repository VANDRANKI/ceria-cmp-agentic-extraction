"""Retrieve stage.

    python -m retrieve.run screen --candidates <file.csv|file.jsonl>
    python -m retrieve.run collect

screen   scores and verifies candidate bibliographic records and writes
         data/retrieve/screening.csv for manual curation.
collect  reads the curated Zotero library, resolves DOIs and open access status, removes
         duplicate versions, downloads and checks the PDFs, and writes the manifest
         data/retrieve/papers.jsonl that the Parse stage reads.
"""

import argparse
from pathlib import Path

from common.config import data_dir, load_config, secret
from common.io import read_csv, read_jsonl, write_csv, write_jsonl
from common.llm import make_client
from retrieve.deduplicate import consolidate
from retrieve.metadata import paper_id
from retrieve.pdf_checks import check_pdf
from retrieve.resolve import resolve
from retrieve.screening import screen
from retrieve.zotero_library import connect, curated_items, download_pdfs


def run_screen(candidates: Path) -> Path:
    """Write the screening table for a file of candidate records."""
    settings = load_config()["retrieve"]
    records = read_jsonl(candidates) if candidates.suffix == ".jsonl" else read_csv(candidates)
    rows = screen(records, make_client(settings["screening_model"], "retrieve.screening_model"),
                  settings["query_groups"])
    out = data_dir("retrieve", "screening.csv")
    write_csv(out, rows)
    print(f"{len(rows)} candidates screened -> {out}")
    return out


def run_collect() -> Path:
    """Build the manifest of verified article PDFs from the curated library."""
    settings = load_config()["retrieve"]
    email = secret("CONTACT_EMAIL")
    folder = data_dir("retrieve")
    client = connect(settings["zotero"]["library_type"])

    items = curated_items(client, settings["zotero"]["collection"])
    write_jsonl(folder / "zotero_items.jsonl", items)
    items = [resolve(item, email, settings["title_jaccard_threshold"]) for item in items]

    kept, duplicates = consolidate(items, settings["title_jaccard_threshold"],
                                   settings["preprint_doi_prefixes"])
    write_csv(folder / "duplicates.csv", duplicates)

    checks, manifest = [], []
    for item in kept:
        pdfs = download_pdfs(client, item["zotero_key"], folder / "pdfs")
        pdfs = pdfs or [folder / "pdfs" / f"{item['zotero_key']}.pdf"]
        results = [check_pdf(pdf, settings["pdf_min_bytes"]) for pdf in pdfs]
        for result in results:
            checks.append({"zotero_key": item["zotero_key"], "doi": item.get("doi", ""), **result})
        if results[0]["ok"]:
            supplements = [r for r in results[1:] if r["ok"]]
            manifest.append({**item, "paper_id": paper_id(item.get("doi"), item["zotero_key"]),
                             "pdf_path": results[0]["path"], "pdf_sha256": results[0]["sha256"],
                             "supplement_paths": [r["path"] for r in supplements],
                             "supplement_sha256": [r["sha256"] for r in supplements]})
    write_csv(folder / "pdf_checks.csv", checks)
    write_jsonl(folder / "papers.jsonl", manifest)

    failed = len(checks) - len(manifest)
    print(f"{len(items)} items, {len(kept)} after duplicate screening, "
          f"{len(manifest)} verified PDFs, {failed} to fix by hand (pdf_checks.csv)")
    return folder / "papers.jsonl"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    screen_parser = commands.add_parser("screen", help="screen candidate records")
    screen_parser.add_argument("--candidates", type=Path, required=True)
    commands.add_parser("collect", help="build the manifest from the curated library")
    args = parser.parse_args()
    if args.command == "screen":
        run_screen(args.candidates)
    else:
        run_collect()


if __name__ == "__main__":
    main()
