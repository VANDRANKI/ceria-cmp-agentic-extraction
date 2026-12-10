"""Bibliographic duplicate screening.

Duplicates are found first by exact DOI and then by the Jaccard
similarity of the character trigrams of the normalized titles, with a threshold of 0.92.
First author and year are reported next to each match as context for the curator; they do
not decide a match. Within a group of matching versions the journal article is kept, and a
preprint without a journal version is excluded from the corpus.
"""

import html
import re
import unicodedata
from itertools import combinations


def normalize_doi(doi: str | None) -> str:
    """Return a DOI in lower case without resolver prefixes."""
    if not doi:
        return ""
    doi = doi.strip().lower()
    return re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", doi)


def normalize_title(title: str | None) -> str:
    """Lower-case a title, drop markup and punctuation, and collapse spaces."""
    text = unicodedata.normalize("NFKC", html.unescape(title or ""))
    text = re.sub(r"<[^>]+>", " ", text).casefold()
    text = re.sub(r"[^\w]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def trigrams(title: str | None) -> set[str]:
    """Return the set of character trigrams of the normalized title."""
    text = normalize_title(title)
    if len(text) < 3:
        return {text} if text else set()
    return {text[i:i + 3] for i in range(len(text) - 2)}


def title_similarity(a: str | None, b: str | None) -> float:
    """Jaccard similarity of the title trigram sets."""
    first, second = trigrams(a), trigrams(b)
    if not first or not second:
        return 0.0
    return len(first & second) / len(first | second)


def is_preprint(item: dict, preprint_prefixes: list[str]) -> bool:
    """Return True for a preprint, by Zotero item type, Crossref type or DOI prefix."""
    if item.get("item_type") == "preprint" or item.get("crossref_type") == "posted-content":
        return True
    doi = normalize_doi(item.get("doi"))
    return any(doi.startswith(prefix.lower()) for prefix in preprint_prefixes)


def _groups(items: list[dict], threshold: float) -> tuple[list[int], dict]:
    parent = list(range(len(items)))
    evidence: dict[tuple[int, int], tuple[str, float]] = {}

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, j in combinations(range(len(items)), 2):
        # Exact DOI first, then the title trigram similarity.
        doi_i, doi_j = normalize_doi(items[i].get("doi")), normalize_doi(items[j].get("doi"))
        if doi_i and doi_i == doi_j:
            evidence[(i, j)] = ("doi", 1.0)
        else:
            similarity = title_similarity(items[i].get("title"), items[j].get("title"))
            if similarity < threshold:
                continue
            evidence[(i, j)] = ("title", similarity)
        parent[find(i)] = find(j)
    return [find(i) for i in range(len(items))], evidence


def _keep_order(item: dict, preprint_prefixes: list[str]) -> tuple:
    return (not is_preprint(item, preprint_prefixes), bool(item.get("doi")),
            bool(item.get("pdf_ok")), len(item.get("title") or ""))


def consolidate(items: list[dict], threshold: float,
                preprint_prefixes: list[str]) -> tuple[list[dict], list[dict]]:
    """Group matching versions and keep one journal article per group.

    Returns the kept items and one report row per item in a group of two or more, or per
    standalone preprint.
    """
    roots, evidence = _groups(items, threshold)
    members: dict[int, list[int]] = {}
    for index, root in enumerate(roots):
        members.setdefault(root, []).append(index)

    kept, report = [], []
    for group_number, indices in enumerate(members.values(), start=1):
        best = max(indices, key=lambda i: _keep_order(items[i], preprint_prefixes))
        standalone_preprint = all(is_preprint(items[i], preprint_prefixes) for i in indices)
        if not standalone_preprint:
            kept.append(items[best])
        if len(indices) == 1 and not standalone_preprint:
            continue
        for i in indices:
            match, score = evidence.get((min(i, best), max(i, best)), ("", 1.0 if i == best else 0.0))
            if standalone_preprint:
                decision = "excluded_preprint"
            else:
                decision = "kept" if i == best else "merged"
            report.append({
                "group": group_number,
                "zotero_key": items[i].get("zotero_key", ""),
                "doi": items[i].get("doi", ""),
                "title": items[i].get("title", ""),
                "first_author": items[i].get("first_author", ""),
                "year": items[i].get("year", ""),
                "match": match,
                "title_similarity": round(title_similarity(items[i].get("title"),
                                                           items[best].get("title")), 4),
                "decision": decision,
            })
    return kept, report


def candidate_pairs(items: list[dict], low: float, high: float) -> list[dict]:
    """Return the title pairs whose similarity lies in [low, high], for manual labeling."""
    rows = []
    for a, b in combinations(items, 2):
        similarity = title_similarity(a.get("title"), b.get("title"))
        if low <= similarity <= high:
            rows.append({
                "key_a": a.get("zotero_key", ""), "key_b": b.get("zotero_key", ""),
                "title_a": a.get("title", ""), "title_b": b.get("title", ""),
                "first_author_a": a.get("first_author", ""), "first_author_b": b.get("first_author", ""),
                "year_a": a.get("year", ""), "year_b": b.get("year", ""),
                "similarity": round(similarity, 4), "label_duplicate": "",
            })
    return sorted(rows, key=lambda row: -row["similarity"])
