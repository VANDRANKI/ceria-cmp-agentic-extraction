"""Checking populated fields against the source text.

GPT-4o classifies each populated field as supported, unsupported or conflicting and quotes
the source span behind each verdict. The check never changes the record and never fills a
null; unsupported and conflicting findings are referred for expert review.
"""

import json

from common.llm import ModelClient, parse_json
from common.prompts import render

REVIEW_VERDICTS = {"unsupported", "conflicting", "unchecked"}


def source_check(client: ModelClient, record: dict, source: str) -> list[dict]:
    """Return the findings of the check for one record. A reply that cannot be read is
    returned as a single finding so that the record still reaches review."""
    prompt = render("source_check",
                    EXTRACTED_RECORD=json.dumps(record, ensure_ascii=False, indent=2),
                    PAPER_TEXT_OR_SAMPLE_EXCERPT=source)
    try:
        reply = parse_json(client.generate(prompt))
    except json.JSONDecodeError:
        return [{"field": "", "verdict": "unchecked", "evidence": "",
                 "note": "unparseable source check reply"}]
    findings = reply.get("findings", []) if isinstance(reply, dict) else []
    return [f for f in findings if isinstance(f, dict)]


def for_review(findings: list[dict]) -> list[dict]:
    """Return the findings that need expert review."""
    return [f for f in findings if f.get("verdict") in REVIEW_VERDICTS]
