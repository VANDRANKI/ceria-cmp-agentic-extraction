"""Targeted recovery of a missing high-importance field.

When a sample lacks its synthesis method, primary precursor or particle size, the agent
searches the article again for that one field and that one sample. Only the named field is
read from the reply, and a null reply leaves the field empty: the pass recovers values that
are present and were missed, and does not supply values the article does not report.
"""

import json
from functools import lru_cache

from common.llm import ModelClient, parse_json
from common.prompts import render
from common.record_views import reaction_temperature
from extract.master_extractor import SCHEMA_FILE
from schema.models import SampleRecord, validation_errors
from schema.paths import populated


@lru_cache(maxsize=None)
def _schema() -> dict:
    return json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))


def field_definition(field: str) -> str:
    """Return the schema definition of a top-level field, with a referenced object expanded."""
    schema = _schema()
    definition = dict(schema["properties"][field])
    for option in definition.get("anyOf", []):
        if "$ref" in option:
            definition["object"] = schema["$defs"][option["$ref"].rsplit("/", 1)[-1]]
    return json.dumps(definition, ensure_ascii=False)


def sample_context(record: dict) -> str:
    """Return the conditions that identify a sample, as given to the recovery agent."""
    temperature = reaction_temperature(record) or {}
    parts = [("precursor", record.get("precursor_chemical")),
             ("molar ratio", record.get("molar_ratio")),
             ("synthesis temperature", " ".join(str(temperature.get(k) or "") for k in ("value", "unit")).strip()),
             ("synthesis method", record.get("synthesis_method"))]
    return "; ".join(f"{name} {value}" for name, value in parts if value)


def missing_fields(record: dict, fields: list[str]) -> list[str]:
    """Return the recovery fields that are not populated in a record."""
    return [field for field in fields if not populated(record, field)]


def recover(client: ModelClient, record: dict, field: str, markdown: str):
    """Return the recovered value of one field, or None when the article does not state it."""
    prompt = render("targeted_recovery",
                    FIELD_NAME=field,
                    FIELD_DEFINITION_FROM_SCHEMA=field_definition(field),
                    SAMPLE_ID=record.get("sample_id", ""),
                    SAMPLE_CONTEXT=sample_context(record),
                    PAPER_MARKDOWN=markdown)
    try:
        reply = parse_json(client.generate(prompt))
    except json.JSONDecodeError:
        return None
    value = reply.get(field) if isinstance(reply, dict) else None
    if value is None or not populated({field: value}, field):
        return None
    probe = {"sample_id": record.get("sample_id", ""), field: value}
    return None if validation_errors(SampleRecord, probe, "extract") else value
