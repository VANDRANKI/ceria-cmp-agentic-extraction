"""Regeneration after a schema violation.

A record that fails validation is returned to the agent with the validator messages. Only
the fields named by the messages are taken from the reply; every other field keeps its
original value, so a structural correction cannot change a field that was not in violation.
The sample_id is never changed.
"""

import copy
import json

from common.llm import ModelClient, parse_json
from common.prompts import render
from extract.master_extractor import schema_for_prompt
from schema.paths import get_pointer, owner_pointer, pop_pointer, set_pointer


def format_errors(errors: list[dict]) -> str:
    """Write validator errors as one line per violated location."""
    return "\n".join(f"- {'.'.join(str(p) for p in e['loc']) or 'record'}: {e['msg']}"
                     for e in errors)


def apply_corrections(record: dict, corrected: dict, errors: list[dict]) -> dict:
    """Copy only the violated locations from the corrected record into a copy of the original."""
    result = copy.deepcopy(record)
    for error in errors:
        pointer = owner_pointer(record, error["loc"]) or tuple(error["loc"])
        if not pointer or pointer == ("sample_id",):
            continue
        value = get_pointer(corrected, pointer)
        if value is None:
            pop_pointer(result, pointer)
        else:
            set_pointer(result, pointer, copy.deepcopy(value))
    return result


def regenerate(client: ModelClient, record: dict, errors: list[dict], markdown: str) -> dict | None:
    """Ask the agent to correct the violations and return the corrected record, or None."""
    prompt = render("regeneration",
                    VALIDATOR_ERRORS=format_errors(errors),
                    REJECTED_JSON=json.dumps(record, ensure_ascii=False, indent=2),
                    SCHEMA=schema_for_prompt(),
                    PAPER_MARKDOWN=markdown)
    try:
        reply = parse_json(client.generate(prompt))
    except json.JSONDecodeError:
        return None
    if isinstance(reply, list) and len(reply) == 1:
        reply = reply[0]
    if not isinstance(reply, dict):
        return None
    return apply_corrections(record, reply, errors)
