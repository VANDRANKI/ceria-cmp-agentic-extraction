"""Field, record and batch checks.

Field checks   Pydantic validation in structure mode: types, units, formats and the numerical
               guards. A field that fails is moved to the sidecar with the validator message.
Record checks  a dopant concentration without a dopant element is rejected; coating thickness
               without coating material, hydrothermal temperatures above 300 °C, crystallite
               sizes larger than particle sizes and concentrations outside 0 to 10 M are flagged
               or rejected as stated below.
Batch checks   values beyond three standard deviations of the batch, and candidate duplicate
               groups sharing paper, synthesis method and primary precursor.

A flag asks for source inspection. A valid unusual observation is not deleted because it lies
outside a software guard or shares a group key; it stays in the sidecar or in the record.
"""

import numpy as np
from scipy.stats import zscore

from common.record_views import reaction_temperature
from schema.models import SampleRecord, validation_errors
from schema.paths import iter_pointers, owner_pointer, pop_pointer, populated, quantity_paths
from structure.normalize import clear_blanks, numeric_leaf_paths, pointer_text

CONCENTRATION_FIELDS = ("precursor_concentration", "precipitant_concentration",
                        "abrasive_concentration")


def field_checks(record: dict, sidecar: list[dict]) -> list[dict]:
    """Validate a normalized record and move each failing field to the sidecar."""
    flags = []
    for _ in range(5):
        errors = validation_errors(SampleRecord, record, "structure")
        if not errors:
            break
        for error in errors:
            pointer = owner_pointer(record, error["loc"])
            if not pointer or pointer == ("sample_id",):
                flags.append({"check": "field", "path": ".".join(map(str, error["loc"])),
                              "message": error["msg"], "action": "flagged"})
                continue
            original = pop_pointer(record, pointer)
            if original is None:
                continue
            sidecar.append({"path": pointer_text(pointer), "original": original,
                            "kind": failure_kind(error["msg"]), "note": error["msg"]})
            flags.append({"check": "field", "path": pointer_text(pointer), "message": error["msg"],
                          "action": "moved to sidecar"})
        clear_blanks(record)
    return flags


def failure_kind(message: str) -> str:
    """Sidecar kind of a value removed by a field check."""
    if message.startswith("unit "):
        return "unit_not_allowed"
    if "outside the guard" in message:
        return "out_of_range"
    return "invalid"


def _value(record: dict, path: str) -> float | None:
    quantity = record.get(path)
    return quantity.get("value") if isinstance(quantity, dict) else None


def record_checks(record: dict, sidecar: list[dict], settings: dict) -> list[dict]:
    """Apply the record checks and the 0 to 10 M concentration guard."""
    flags = []

    def flag(path: str, message: str, action: str = "flagged") -> None:
        flags.append({"check": "record", "path": path, "message": message, "action": action})

    # This check rejects the value; the checks below only flag it for source inspection.
    if populated(record, "doping_concentration.value") and not populated(record, "dopant_element"):
        sidecar.append({"path": "doping_concentration", "original": record.pop("doping_concentration"),
                        "kind": "rejected", "note": "dopant concentration without dopant element"})
        flag("doping_concentration", "dopant concentration without dopant element", "rejected")

    if populated(record, "shell_thickness.value") and not populated(record, "coating_material"):
        flag("shell_thickness", "coating thickness without coating material")

    temperature = reaction_temperature(record)
    limit = settings["hydrothermal_max_temperature_c"]
    if record.get("synthesis_method") == "hydrothermal" and temperature \
            and temperature.get("unit") == "°C" and temperature["value"] > limit:
        flag("process_steps[].temperature", f"hydrothermal temperature {temperature['value']:g} °C "
                                            f"is above {limit} °C")

    crystallite, particle = _value(record, "crystallite_size"), _value(record, "particle_size")
    if crystallite is not None and particle is not None and crystallite > particle:
        flag("crystallite_size", f"crystallite size {crystallite:g} nm exceeds particle size {particle:g} nm")

    # Global guard, applied once a concentration has been converted to M.
    low, high = settings["guards"]["concentration_m"]
    for field in CONCENTRATION_FIELDS:
        quantity = record.get(field)
        if isinstance(quantity, dict) and quantity.get("unit") == "M" and \
                not low <= quantity["value"] <= high:
            sidecar.append({"path": field, "original": record.pop(field),
                            "kind": "out_of_range", "note": f"outside {low} to {high} M"})
            flag(field, f"{quantity['value']:g} M is outside {low} to {high} M", "moved to sidecar")
    return flags


def batch_checks(records: list[dict], settings: dict) -> list[dict]:
    """Flag values beyond the configured number of standard deviations and candidate duplicates."""
    flags = []
    series: dict[tuple, list] = {}
    for record in records:
        for path in quantity_paths():
            for pointer, quantity in iter_pointers(record, path):
                if isinstance(quantity, dict) and isinstance(quantity.get("value"), (int, float)):
                    series.setdefault((path, quantity.get("unit")), []).append(
                        (record["record_id"], pointer, quantity["value"]))
        for path in numeric_leaf_paths():
            for pointer, value in iter_pointers(record, path):
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    series.setdefault((path, ""), []).append((record["record_id"], pointer, value))

    limit = settings["outlier_sd"]
    for (path, unit), values in series.items():
        if len(values) < 3:
            continue
        numbers = np.array([v for _, _, v in values], dtype=float)
        if numbers.std(ddof=1) == 0:
            continue
        scores = zscore(numbers, ddof=1)
        mean = numbers.mean()
        unit_text = f" {unit}" if unit else ""
        for (record_id, pointer, value), score in zip(values, scores):
            if abs(score) > limit:
                flags.append({"record_id": record_id, "check": "batch", "path": pointer_text(pointer),
                              "message": f"{value:g}{unit_text} is beyond {limit} standard deviations "
                                         f"of the batch mean {mean:.4g}{unit_text}",
                              "action": "flagged"})

    key_fields = settings["duplicate_group_key"]
    groups: dict[tuple, list[str]] = {}
    for record in records:
        key = tuple(record.get(field) for field in key_fields)
        if all(key):
            groups.setdefault(key, []).append(record["record_id"])
    for key, members in groups.items():
        if len(members) > 1:
            for record_id in members:
                flags.append({"record_id": record_id, "check": "batch", "path": "",
                              "message": f"candidate duplicate group of {len(members)} records sharing "
                                         f"{', '.join(key_fields)}",
                              "action": "flagged"})
    return flags
