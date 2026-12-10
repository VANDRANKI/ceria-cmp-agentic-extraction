"""Candidate screening.

Each candidate bibliographic record is scored with a TF-IDF lexicon built from the terms of
the Boolean query, checked for the three query groups, and judged by a language model
verifier with the screening prompt (is_ceria, has_synthesis, in_scope). The
verifier sees the bibliographic record only, not the full article. The output is a table for
the curator: final inclusion is a manual decision. The verifier columns are named
pred_is_ceria, pred_has_synthesis and pred_in_scope, so that labeled rows can be passed to
evaluation/screening_eval.py once label_* columns are added.
"""

import json
import math
import re
import unicodedata
from collections import Counter

from common.llm import ModelClient, parse_json
from common.prompts import render
from common.rules import plain_text

TOKEN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def tokenize(text: str) -> list[str]:
    """Lower-case word tokens. Subscripts are flattened, so CeO₂ and CeO2 match."""
    text = unicodedata.normalize("NFKC", plain_text(text or "")).casefold()
    return TOKEN.findall(text)


def _count_phrase(tokens: list[str], phrase: list[str]) -> int:
    n = len(phrase)
    return sum(1 for i in range(len(tokens) - n + 1) if tokens[i:i + n] == phrase)


def lexicon_scores(records: list[dict], query_groups: dict[str, list[str]]) -> list[dict]:
    """Return the TF-IDF lexicon score and the matched query groups of each record."""
    terms = {term: tokenize(term) for group in query_groups.values() for term in group}
    documents = [tokenize(f"{r.get('title', '')} {r.get('abstract', '')}") for r in records]
    counts = [{term: _count_phrase(doc, phrase) for term, phrase in terms.items()}
              for doc in documents]
    document_frequency = Counter(term for c in counts for term, n in c.items() if n)
    total = len(records)
    results = []
    for doc, count in zip(documents, counts):
        score = 0.0
        for term, n in count.items():
            if n and doc:
                idf = math.log((1 + total) / (1 + document_frequency[term])) + 1
                score += n / len(doc) * idf
        groups = [g for g, group_terms in query_groups.items() if any(count[t] for t in group_terms)]
        results.append({"lexicon_score": round(score, 6),
                        "query_groups": ";".join(groups),
                        "query_match": len(groups) == len(query_groups)})
    return results


def bibliographic_record(record: dict) -> str:
    """Return the text of a bibliographic record as shown to the verifier."""
    fields = [("Title", record.get("title")), ("Journal", record.get("journal")),
              ("Year", record.get("year")), ("Keywords", record.get("keywords")),
              ("Abstract", record.get("abstract"))]
    return "\n".join(f"{label}: {value}" for label, value in fields if value)


def verify(client: ModelClient, record: dict) -> dict:
    """Return the verifier decisions for one bibliographic record."""
    prompt = render("screening_verifier", BIBLIOGRAPHIC_RECORD=bibliographic_record(record))
    reply = client.generate(prompt)
    try:
        decision = parse_json(reply)
    except json.JSONDecodeError:
        return {"pred_is_ceria": None, "pred_has_synthesis": None, "pred_in_scope": None,
                "verifier_note": "unparseable verifier reply"}
    return {"pred_is_ceria": decision.get("is_ceria"), "pred_has_synthesis": decision.get("has_synthesis"),
            "pred_in_scope": decision.get("in_scope"), "verifier_note": decision.get("note")}


def screen(records: list[dict], client: ModelClient, query_groups: dict) -> list[dict]:
    """Return one screening row per candidate, with an empty column for the curator."""
    rows = []
    for record, lexicon in zip(records, lexicon_scores(records, query_groups)):
        rows.append({**{k: record.get(k, "") for k in ("doi", "title", "journal", "year", "publisher")},
                     **lexicon, **verify(client, record), "curator_include": ""})
    return sorted(rows, key=lambda row: -row["lexicon_score"])
