"""Curated Zotero library.

The Python Pyzotero client reads the curated library through the Zotero Web API v3, and the
PDFs attached to each item are downloaded for parsing. The article comes first; attachments
whose title names supporting or supplementary material follow it.
"""

import re
from pathlib import Path

from pyzotero import zotero

from common.config import secret
from common.services import with_retries

DOI_IN_EXTRA = re.compile(r"^DOI:\s*(\S+)", re.IGNORECASE | re.MULTILINE)
SUPPLEMENT_TITLE = re.compile(r"supplement|supporting|\bESI\b|\bSI\b", re.IGNORECASE)


def connect(library_type: str) -> zotero.Zotero:
    """Open the library named by ZOTERO_LIBRARY_ID with ZOTERO_API_KEY."""
    return zotero.Zotero(secret("ZOTERO_LIBRARY_ID"), library_type, secret("ZOTERO_API_KEY"))


def item_record(raw: dict) -> dict:
    """Return the bibliographic fields of a Zotero item used by the Retrieve stage."""
    data = raw["data"]
    doi = data.get("DOI") or ""
    if not doi:
        found = DOI_IN_EXTRA.search(data.get("extra", ""))
        doi = found.group(1) if found else ""
    year = re.search(r"\b(19|20)\d{2}\b", data.get("date", ""))
    creators = [c for c in data.get("creators", []) if c.get("creatorType") == "author"]
    authors = [{"family": c.get("lastName") or c.get("name", ""), "given": c.get("firstName", "")}
               for c in creators]
    return {
        "zotero_key": raw["key"],
        "item_type": data.get("itemType", ""),
        "title": data.get("title", ""),
        "doi": doi,
        "year": int(year.group(0)) if year else None,
        "journal": data.get("publicationTitle", ""),
        "abstract": data.get("abstractNote", ""),
        "authors": authors,
        "first_author": authors[0]["family"] if authors else "",
    }


def curated_items(client: zotero.Zotero, collection: str | None = None) -> list[dict]:
    """Return every top-level item of the curated collection, or of the whole library."""
    query = client.collection_items_top(collection) if collection else client.top()
    raw_items = with_retries(lambda: client.everything(query))
    return [item_record(raw) for raw in raw_items if raw["data"].get("itemType") != "attachment"]


def download_pdfs(client: zotero.Zotero, item_key: str, folder: Path) -> list[Path]:
    """Save the PDF attachments of an item: the article as <item_key>.pdf, then supplementary
    files as <item_key>_s1.pdf, <item_key>_s2.pdf and so on."""
    children = with_retries(lambda: client.children(item_key))
    attachments = [c for c in children if c["data"].get("contentType") == "application/pdf"]
    attachments.sort(key=lambda c: bool(SUPPLEMENT_TITLE.search(c["data"].get("title", ""))))
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for number, child in enumerate(attachments):
        content = with_retries(lambda: client.file(child["key"]))
        path = folder / (f"{item_key}.pdf" if number == 0 else f"{item_key}_s{number}.pdf")
        path.write_bytes(content)
        paths.append(path)
    return paths
