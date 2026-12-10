"""Completeness filtering.

Selection is based on populated fields, not on reported outcomes: a record is retained when at
least min_populated of the configured core fields are populated. Both settings are under
structure.completeness_filter in config/pipeline.yaml. Records that are set aside are written
out with their count, not deleted.
"""

from schema.paths import populated


def populated_core_fields(record: dict, core_fields: list[str]) -> int:
    """Return the number of core fields populated in a record."""
    return sum(1 for path in core_fields if populated(record, path))


def apply(records: list[dict], core_fields: list[str], min_populated: int) -> tuple[list, list]:
    """Return the retained records and the set-aside records with their core field count."""
    kept, set_aside = [], []
    for record in records:
        count = populated_core_fields(record, core_fields)
        if count >= min_populated:
            kept.append(record)
        else:
            set_aside.append({"record_id": record["record_id"], "core_fields_populated": count,
                              "record": record})
    return kept, set_aside
