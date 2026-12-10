"""Expert corrections.

The curator records each correction in a CSV file with the columns record_id, path, value,
unit and note (examples/templates/corrections.csv). The path names one field of one record,
for example particle_size, morphology or process_steps[0].temperature. An empty value removes
the field, for example a particle size that the source does not support; otherwise the value
replaces the stored one. Corrections are applied before validation, so a corrected value
passes the same checks as an extracted one, and the value it replaces is kept in the sidecar
with the note. A corrected quantity is read as an extracted one: "RT" is 25 °C with kind
assumed+annotated, a range is stored as its midpoint and an inequality as its bound, with
those kinds.
"""

from collections import defaultdict
from pathlib import Path

from common.io import read_csv
from schema.models import BLOCKS, load_inventory
from schema.paths import get_pointer, parse_pointer, pointer_path, pop_pointer, quantity_paths, \
    scientific_paths, set_pointer
from structure.dataset_format import join_kinds
from structure.expressions import read_value
from structure.units import canonical_unit, canonical_unit_of, convert, quantity_kind

LIST_SEPARATOR = ";"


def load(path: Path | None) -> dict[str, list[dict]]:
    """Return the corrections of a CSV file grouped by record_id, or none when it is absent."""
    if path is None or not Path(path).is_file():
        return {}
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in read_csv(Path(path)):
        grouped[row["record_id"].strip()].append(row)
    return dict(grouped)


def _field_type(field: str) -> str:
    inventory = load_inventory()
    for block in BLOCKS:
        for spec in inventory[block]:
            if spec["path"] == field:
                return spec["type"]
    return "quantity" if field in quantity_paths() else ""


def reading_kind(field: str, value: str) -> tuple[str, str]:
    """The source_expressions kind and note of a corrected quantity read by rule."""
    from structure.normalize import READING_KINDS
    if _field_type(field) != "quantity":
        return "", ""
    reading = read_value(value, temperature=quantity_kind(field) == "temperature")
    return READING_KINDS.get(reading.rule, ("", ""))


def corrected_value(field: str, value: str, unit: str):
    """Return the stored form of a corrected value, in the canonical unit of its field."""
    kind = _field_type(field)
    if kind == "quantity":
        reading = read_value(value, temperature=quantity_kind(field) == "temperature")
        if reading.number is None:
            raise ValueError(f"{value!r} is not a number")
        unit = "°C" if reading.rule == "room_temperature" else unit or reading.unit_text
        spelled = canonical_unit(unit) or unit
        number = reading.number
        if quantity_kind(field) and spelled:
            converted = convert(quantity_kind(field), number, spelled)
            if converted is not None:
                number, spelled = converted, canonical_unit_of(quantity_kind(field))
        return {"value": number, "unit": spelled}
    if kind in ("number", "integer"):
        number = read_value(value).number
        if number is None:
            raise ValueError(f"{value!r} is not a number")
        return int(number) if kind == "integer" and number.is_integer() else number
    if kind == "boolean":
        return value.strip().casefold() in {"true", "yes", "1"}
    if kind == "list[str]":
        return [item.strip() for item in value.split(LIST_SEPARATOR) if item.strip()]
    return value.strip()


def apply(record: dict, corrections: list[dict], sidecar: list[dict]) -> list[dict]:
    """Apply the corrections of one record and return one review flag per correction."""
    valid_fields = set(scientific_paths()) | set(quantity_paths())
    flags = []
    for row in corrections:
        pointer = parse_pointer(row["path"].strip())
        field = pointer_path(pointer)
        note = (row.get("note") or "").strip()
        if not pointer or field not in valid_fields:
            flags.append({"check": "expert", "path": row["path"], "action": "not applied",
                          "message": f"{row['path']} is not a field of the inventory"})
            continue
        previous = get_pointer(record, pointer)
        value = (row.get("value") or "").strip()
        value_kind, value_note = "", ""
        if not value:
            pop_pointer(record, pointer)
            action = "removed"
        else:
            value_kind, value_note = reading_kind(field, value)
            try:
                new = corrected_value(field, value, (row.get("unit") or "").strip())
            except ValueError as error:
                flags.append({"check": "expert", "path": row["path"], "action": "not applied",
                              "message": str(error)})
                continue
            if not set_pointer(record, pointer, new):
                flags.append({"check": "expert", "path": row["path"], "action": "not applied",
                              "message": "the record has no such process step"})
                continue
            action = "corrected"
        sidecar.append({"path": row["path"].strip(), "original": previous,
                        "kind": join_kinds(value_kind, "annotated"),
                        "note": "; ".join(filter(None, [value_note, note]))})
        flags.append({"check": "expert", "path": row["path"].strip(), "action": action,
                      "message": note or f"expert {action} the field"})
    return flags
