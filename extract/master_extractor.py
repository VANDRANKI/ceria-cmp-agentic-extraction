"""Text agent, master_extractor.

The agent receives the article Markdown and the target JSON Schema
(schema/sample_record.schema.json) and returns one record per sample, where a sample is one
combination of precursor, molar ratio and synthesis temperature. Unreported values stay
empty.
"""

import json
from functools import lru_cache

from common.config import REPO_ROOT
from common.llm import ModelClient, parse_json
from common.prompts import render

SCHEMA_FILE = REPO_ROOT / "schema" / "sample_record.schema.json"


@lru_cache(maxsize=None)
def schema_for_prompt() -> str:
    """Return the sample record schema as compact JSON for the {{SCHEMA}} placeholder."""
    schema = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
    return json.dumps(schema, ensure_ascii=False, separators=(",", ":"))


def as_sample_list(reply) -> list[dict]:
    """Return the sample objects of a reply that is an array, one object, or {"samples": [...]}."""
    if isinstance(reply, dict):
        reply = reply.get("samples", [reply])
    return [sample for sample in reply if isinstance(sample, dict)] if isinstance(reply, list) else []


def master_extractor(client: ModelClient, markdown: str) -> list[dict]:
    """Run the text pass over one article and return its raw sample records."""
    prompt = render("master_extractor", SCHEMA=schema_for_prompt(), PAPER_MARKDOWN=markdown)
    return as_sample_list(parse_json(client.generate(prompt)))
