"""Paper metadata.

Eight fields are shared by every sample of an article: paper_id, doi, title, year, authors,
zotero_id, open_access and modalities_present. The paper_id is derived from the DOI, so the
same article keeps the same identifier in every run.
"""

import hashlib
import uuid

from retrieve.deduplicate import normalize_doi


def paper_id(doi: str | None = None, zotero_key: str | None = None) -> str:
    """Return sha1:<20 hex> from the DOI, or from the Zotero key when there is no DOI."""
    source = normalize_doi(doi) or (f"zotero:{zotero_key}" if zotero_key else "")
    if not source:
        return f"uuid:{uuid.uuid4()}"
    return "sha1:" + hashlib.sha1(source.encode("utf-8")).hexdigest()[:20]


def format_author(family: str, given: str, orcid: str = "") -> str:
    """Return "Last, First M." with an optional "*ORCID: ..." suffix."""
    parts = given.replace(".", ". ").split()
    if parts:
        initials = [next(c for c in p if c.isalpha()) + "." for p in parts[1:]
                    if any(c.isalpha() for c in p)]
        name = f"{family}, {' '.join([parts[0], *initials])}"
    else:
        name = family
    return f"{name} *ORCID: {orcid}" if orcid else name


def paper_metadata(item: dict, modalities: list[str] | None = None) -> dict:
    """Return the paper metadata record of a retrieved item."""
    return {
        "paper_id": item.get("paper_id") or paper_id(item.get("doi"), item.get("zotero_key")),
        "doi": normalize_doi(item.get("doi")) or None,
        "title": item.get("title"),
        "year": item.get("year"),
        "authors": [format_author(a["family"], a.get("given", ""), a.get("orcid", ""))
                    for a in item.get("authors", [])],
        "zotero_id": item.get("zotero_key"),
        "open_access": item.get("open_access"),
        "modalities_present": modalities or [],
    }
