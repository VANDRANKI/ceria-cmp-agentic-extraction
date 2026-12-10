"""Parse stage.

    python -m parse.run

Reads data/retrieve/papers.jsonl and writes one folder per article under data/parse/:
paper.md (article Markdown, followed by any supplementary files under a "Supplementary
information" heading), images/ (figure images), figures.json (image and caption pairs) and
manifest.json (the paper metadata). Articles that already have a manifest are skipped, so an
interrupted run can be resumed.
"""

from pathlib import Path

from common.config import data_dir, load_config
from common.io import read_jsonl, write_json
from common.manifest import write_manifest
from parse.captions import link_captions, modalities
from parse.mistral_ocr import connect, ocr_pdf, save_document
from retrieve.metadata import paper_metadata


def paper_folder(paper_id: str) -> Path:
    """Return the parse folder of an article. The colon of the identifier is not used in paths."""
    return data_dir("parse", paper_id.replace(":", "_"))


def parse_paper(client, item: dict, model: str) -> Path:
    """Parse one article and return its folder."""
    folder = paper_folder(item["paper_id"])
    folder.mkdir(parents=True, exist_ok=True)
    markdown = save_document(ocr_pdf(client, Path(item["pdf_path"]), model), folder)
    for number, supplement in enumerate(item.get("supplement_paths") or [], start=1):
        text = save_document(ocr_pdf(client, Path(supplement), model), folder, prefix=f"s{number}-")
        markdown += f"\n\n# Supplementary information {number}\n\n{text}"
    (folder / "paper.md").write_text(markdown, encoding="utf-8", newline="\n")
    figures = link_captions(markdown)
    write_json(folder / "figures.json", figures)
    write_json(folder / "manifest.json", {**paper_metadata(item, modalities(markdown, figures)),
                                          "markdown": "paper.md", "figures": "figures.json",
                                          "ocr_model": model})
    return folder


def main() -> None:
    model = load_config()["parse"]["model"]
    papers = read_jsonl(data_dir("retrieve", "papers.jsonl"))
    client = connect()
    write_manifest(data_dir("parse"), "parse", articles=len(papers))
    done = 0
    for item in papers:
        if (paper_folder(item["paper_id"]) / "manifest.json").exists():
            continue
        parse_paper(client, item, model)
        done += 1
    print(f"{done} articles parsed, {len(papers) - done} already present")


if __name__ == "__main__":
    main()
