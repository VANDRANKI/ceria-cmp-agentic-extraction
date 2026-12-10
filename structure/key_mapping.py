"""Mapping of raw keys to the canonical field inventory.

Raw records can carry nested aliases (abrasive_synthesis.molar_ratio, washing_procedure,
drying_conditions, doping, surface_modification) and the figure pass uses open labels. Both
are mapped to canonical paths with rules/key_aliases.yaml. Keys without a mapping are not
discarded: they are returned separately and kept in the sidecar.
"""

import copy
import re

from common.record_views import ROUTE_OPERATION
from common.rules import key_aliases, plain_text
from schema.paths import is_populated, scientific_paths, set_path, values_at
from structure.vocabulary import canonical_term

UNIT_IN_LABEL = re.compile(r"\(([^()]*)\)\s*$")


def canonical_top_keys() -> set[str]:
    """Top-level keys of a canonical sample record."""
    return {path.split(".")[0].removesuffix("[]") for path in scientific_paths()} | {"sample_id"}


def normalize_label(key: str) -> tuple[str, str]:
    """Return a figure label in lower case with words joined by "_", and a unit in parentheses."""
    unit = ""
    match = UNIT_IN_LABEL.search(key)
    if match:
        unit, key = match.group(1).strip(), key[:match.start()]
    label = re.sub(r"[^a-z0-9]+", "_", plain_text(key).casefold()).strip("_")
    return label, unit


def label_target(key: str) -> tuple[str | None, str]:
    """Return the canonical path of a figure label, or None, and the unit written in the label."""
    label, unit = normalize_label(key)
    return key_aliases()["labels"].get(label), unit


def _flatten(prefix: str, value, out: list) -> None:
    aliases = key_aliases()["paths"]
    if prefix in aliases or (prefix + "[]" in aliases and isinstance(value, list)):
        out.append((prefix, value))
    elif isinstance(value, dict) and value:
        for key, child in value.items():
            _flatten(f"{prefix}.{key}", child, out)
    else:
        out.append((prefix, value))


def _reaction_step(record: dict) -> tuple[int, bool]:
    """Index of the step that takes the reaction conditions, and whether it was added for them."""
    method = record.get("synthesis_method")
    operation = ROUTE_OPERATION.get(canonical_term("synthesis_method", method) if method else "")
    steps = record.setdefault("process_steps", [])
    for index, step in enumerate(steps):
        if isinstance(step, dict) and operation and \
                canonical_term("process_steps[].process", step.get("process") or "") == operation:
            return index, False
    steps.insert(0, {"process": operation} if operation else {})
    return 0, bool(operation)


def map_record(raw: dict) -> tuple[dict, list[dict], dict]:
    """Map one raw sample record to canonical keys.

    Returns the mapped record, sidecar entries for the decisions made, and the unmapped keys.
    """
    aliases = key_aliases()["paths"]
    top = canonical_top_keys()
    record, sidecar, unmapped, step_values = {}, [], {}, []

    # Canonical keys first, so that an alias can fill a field but never overwrite it.
    ordered = sorted(raw.items(), key=lambda item: item[0] not in top)
    for key, value in ordered:
        if key in top:
            record[key] = copy.deepcopy(value)
            continue
        pairs: list = []
        _flatten(key, value, pairs)
        for path, item in pairs:
            if path + "[]" in aliases and isinstance(item, list):
                target = aliases[path + "[]"]
                measurements = [m for m in item if isinstance(m, dict)]
                if not measurements:
                    continue
                first = measurements[0]
                if not is_populated(record.get(target)):
                    record[target] = {"value": first.get("value"), "unit": first.get("unit", "")}
                    if first.get("method"):
                        sidecar.append({"path": target, "original": first["method"],
                                        "kind": "method_as_reported", "note": ""})
                        if not record.get("measurement_method"):
                            record["measurement_method"] = first["method"]
                for extra in measurements[1:]:
                    sidecar.append({"path": target, "original": extra, "kind": "additional",
                                    "note": "the inventory stores one value per field"})
            elif path in aliases:
                target = aliases[path]
                if target.startswith("process_steps[]."):
                    step_values.append((target.split(".", 1)[1], item, path))
                elif target == "doping_status":
                    sidecar.append({"path": "dopant_element", "original": item, "kind": "reported",
                                    "note": "doping status stated in the source"})
                elif any(is_populated(v) for v in values_at(record, target)):
                    sidecar.append({"path": target, "original": item, "kind": "superseded",
                                    "note": f"{path} not used; {target} already populated"})
                else:
                    set_path(record, target, copy.deepcopy(item))
            elif is_populated(item):
                unmapped[path] = item

    if step_values:
        index, from_route = _reaction_step(record)
        step = record["process_steps"][index]
        for field, value, source in step_values:
            if not is_populated(step.get(field)):
                step[field] = copy.deepcopy(value)
        if from_route:
            sidecar.append({"path": f"process_steps[{index}].process",
                            "original": record.get("synthesis_method"), "kind": "reported",
                            "note": "step operation taken from the synthesis method; conditions from "
                                    + ", ".join(source for _, _, source in step_values)})
    return record, sidecar, unmapped
