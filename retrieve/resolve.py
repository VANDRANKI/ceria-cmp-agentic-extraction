"""DOI resolution and open access status.

DOIs are resolved through Crossref and open access status is checked
through Unpaywall. An item without a DOI is matched to Crossref by title, and the match is
accepted only when the titles reach the duplicate threshold of 0.92.
"""

from urllib.parse import quote

from common.services import get_json
from retrieve.deduplicate import normalize_doi, title_similarity

CROSSREF = "https://api.crossref.org/works"
UNPAYWALL = "https://api.unpaywall.org/v2"


def crossref_work(doi: str, email: str) -> dict | None:
    """Return the Crossref record of a DOI, or None."""
    reply = get_json(f"{CROSSREF}/{quote(doi, safe='/')}", params={"mailto": email})
    return reply["message"] if reply else None


def crossref_by_title(title: str, email: str, threshold: float) -> dict | None:
    """Return the best Crossref match for a title when its similarity reaches the threshold."""
    reply = get_json(CROSSREF, params={"query.bibliographic": title, "rows": 3, "mailto": email})
    for work in (reply or {}).get("message", {}).get("items", []):
        candidate = (work.get("title") or [""])[0]
        if title_similarity(title, candidate) >= threshold:
            return work
    return None


def unpaywall(doi: str, email: str) -> dict | None:
    """Return the Unpaywall record of a DOI, or None."""
    return get_json(f"{UNPAYWALL}/{quote(doi, safe='/')}", params={"email": email})


def _year(work: dict) -> int | None:
    for key in ("published-print", "published-online", "issued"):
        parts = (work.get(key) or {}).get("date-parts") or [[None]]
        if parts[0] and parts[0][0]:
            return int(parts[0][0])
    return None


def resolve(item: dict, email: str, threshold: float) -> dict:
    """Return the item completed with Crossref bibliographic data and Unpaywall status."""
    item = dict(item)
    work = None
    if item.get("doi"):
        work = crossref_work(normalize_doi(item["doi"]), email)
    elif item.get("title"):
        work = crossref_by_title(item["title"], email, threshold)
    if work:
        item["doi"] = normalize_doi(work.get("DOI")) or item.get("doi")
        item["title"] = (work.get("title") or [item.get("title")])[0]
        item["year"] = _year(work) or item.get("year")
        item["journal"] = (work.get("container-title") or [item.get("journal", "")])[0]
        item["crossref_type"] = work.get("type", "")
        authors = [{"family": a.get("family", ""), "given": a.get("given", ""),
                    "orcid": (a.get("ORCID") or "").rsplit("/", 1)[-1]}
                   for a in work.get("author", []) if a.get("family")]
        if authors:
            item["authors"] = authors
            item["first_author"] = authors[0]["family"]
    item["resolved"] = work is not None
    if item.get("doi"):
        status = unpaywall(normalize_doi(item["doi"]), email)
        if status:
            item["open_access"] = bool(status.get("is_oa"))
            item["oa_status"] = status.get("oa_status", "")
    return item
