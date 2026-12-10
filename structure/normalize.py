"""Normalization of a mapped sample record.

In order:

1. the precursor and precipitant names are canonicalized, and a formula implying
   an unusual cerium oxidation state is flagged,
2. reported expressions are read as numbers (structure/expressions.py): 25 °C for room
   temperature, midpoints for ranges, the bound of an inequality, nothing for qualitative terms,
3. temperature, time, size and concentration are converted to °C, h, nm and M,
4. enumerated and controlled-vocabulary values are mapped to their canonical terms,
5. the molar ratio is reduced to its ratio, such as 1:3.

Every assumed, derived, converted or mapped value keeps its original expression as a sidecar
entry, so that it remains distinguishable from a value printed in the source. The entry kinds
are listed in structure/dataset_format.py.
"""

import copy
import re
from functools import lru_cache

from common.rules import plain_text
from schema.models import BLOCKS, load_inventory
from schema.paths import get_pointer, iter_pointers, pop_pointer, quantity_paths
from structure.chemicals import canonicalize, chemical_class, implausible_cerium, molar_mass_of
from structure.expressions import read_value
from structure.units import canonical_unit, canonical_unit_of, convert, quantity_kind
from structure.vocabulary import canonical_term, has_vocabulary

RATIO = re.compile(r"\d+(?:\.\d+)?(?:\s*:\s*\d+(?:\.\d+)?)+")
LIST_SEPARATOR = re.compile(r"\s*(?:,|;|/|&|\band\b)\s*", re.IGNORECASE)
HOST_PRECURSOR_CLASSES = {"cerium_precursor", ""}
STEP_PROCESS = "process_steps[].process"
# Kind and note of the sidecar entry written for each way of reading a reported value.
READING_KINDS = {
    "room_temperature": ("assumed", "room temperature taken as 25 °C"),
    "range_midpoint": ("midpoint", ""),
    "approximate+range_midpoint": ("midpoint", "approximate range"),
    "inequality": ("bound", ""),
    "approximate": ("reported", "approximate value"),
    "uncertainty": ("reported", "central value; the uncertainty is not retained"),
    "approximate+uncertainty": ("reported", "approximate central value"),
}


def pointer_text(pointer: tuple) -> str:
    """Write a pointer as process_steps[0].temperature."""
    text = ""
    for item in pointer:
        text += f"[{item}]" if isinstance(item, int) else (f".{item}" if text else str(item))
    return text


def _set(record: dict, pointer: tuple, value) -> None:
    parent = get_pointer(record, pointer[:-1]) if len(pointer) > 1 else record
    parent[pointer[-1]] = value


@lru_cache(maxsize=None)
def _specs() -> dict[str, dict]:
    inventory = load_inventory()
    return {spec["path"]: spec for block in BLOCKS for spec in inventory[block]}


@lru_cache(maxsize=None)
def numeric_leaf_paths() -> tuple[str, ...]:
    """Unitless numerical fields such as final_ph, cmp.performance.wiwnu and wash_cycles."""
    return tuple(path for path, spec in _specs().items()
                 if spec["type"] in ("number", "integer") and not path.endswith(".value"))


@lru_cache(maxsize=None)
def term_paths() -> tuple[str, ...]:
    """Fields whose values are mapped to canonical terms."""
    paths = [path for path, spec in _specs().items()
             if not path.endswith(".unit") and has_vocabulary(path)]
    return tuple([*paths, "additives[].type"])


class Normalizer:
    """Normalizes one record and collects sidecar entries and flags."""

    def __init__(self, room_temperature_c: float):
        self.room_temperature_c = room_temperature_c

    def __call__(self, record: dict) -> tuple[dict, list[dict], list[dict]]:
        self.record = copy.deepcopy(record)
        self.sidecar: list[dict] = []
        self.flags: list[dict] = []
        self._chemicals()
        self._quantities()
        self._numeric_leaves()
        self._terms()
        self._molar_ratio()
        clear_blanks(self.record)
        return self.record, self.sidecar, self.flags

    def _note(self, pointer: tuple, original, kind: str, note: str = "") -> None:
        self.sidecar.append({"path": pointer_text(pointer), "original": original, "kind": kind, "note": note})

    def _flag(self, path: str, message: str) -> None:
        self.flags.append({"check": "record", "path": path, "message": message, "action": "flagged"})

    def _chemicals(self) -> None:
        for field in ("precursor_chemical", "precipitant"):
            reported = self.record.get(field)
            if not isinstance(reported, str) or not reported.strip():
                continue
            message = implausible_cerium(reported)
            if message:
                self._flag(field, message)
            row = canonicalize(reported)
            if row and row["canonical"] != reported:
                self.record[field] = row["canonical"]
                self._note((field,), reported, "reported", row["note"])
        agents = self.record.get("ph_control_agent")
        if isinstance(agents, list):
            self.record["ph_control_agent"] = "; ".join(str(a) for a in agents if a)
        category = chemical_class(self.record.get("precursor_chemical") or "").get("category", "")
        if category not in HOST_PRECURSOR_CLASSES:
            self._flag("precursor_chemical", f"{self.record['precursor_chemical']} is a {category}, "
                                             "not a cerium host precursor")

    def _molar_mass(self, path: str) -> float | None:
        if path == "precursor_concentration":
            return molar_mass_of(self.record.get("precursor_chemical"))
        if path == "precipitant_concentration":
            return molar_mass_of(self.record.get("precipitant"))
        return None

    def _quantity(self, path: str, pointer: tuple, quantity) -> dict | None:
        if not isinstance(quantity, dict):
            quantity = {"value": quantity, "unit": ""}
        kind = quantity_kind(path)
        reading = read_value(quantity.get("value"), kind == "temperature", self.room_temperature_c)
        if reading.number is None:
            if reading.rule != "empty":
                self._note(pointer, quantity, "qualitative", "no numerical value stored")
            return None
        # A unit printed inside the value ("245 nm/min") is used when the unit slot is empty.
        unit = str(quantity.get("unit") or "").strip() or reading.unit_text
        if reading.rule == "room_temperature":
            unit = "°C"
        spelled = canonical_unit(unit) or unit
        number, converted_from = reading.number, ""
        if kind and spelled:
            converted = convert(kind, number, spelled, self._molar_mass(path))
            if converted is not None:
                target = canonical_unit_of(kind)
                if spelled != target:
                    converted_from = spelled
                number, spelled = converted, target
        entry_kind, note = READING_KINDS.get(reading.rule, ("", ""))
        if converted_from:
            note = "; ".join(filter(None, [note, f"converted from {converted_from}"]))
            # "reported" adds nothing to "converted"; bound, midpoint and assumed are kept.
            entry_kind = "+".join(filter(None, [entry_kind if entry_kind != "reported" else "",
                                                "converted"]))
        if entry_kind:
            self._note(pointer, quantity, entry_kind, note)
        return {"value": number, "unit": spelled}

    def _quantities(self) -> None:
        for path in [*quantity_paths(), "additives[].concentration"]:
            for pointer, quantity in iter_pointers(self.record, path):
                if path == "additives[].concentration":
                    reading = read_value(quantity.get("value") if isinstance(quantity, dict) else quantity)
                    unit = quantity.get("unit", "") if isinstance(quantity, dict) else ""
                    value = {"value": reading.number, "unit": unit or reading.unit_text}
                    if reading.rule in READING_KINDS:
                        self._note(pointer, quantity, *READING_KINDS[reading.rule])
                else:
                    value = self._quantity(path, pointer, quantity)
                if value is None or value.get("value") is None:
                    pop_pointer(self.record, pointer)
                else:
                    _set(self.record, pointer, value)

    def _numeric_leaves(self) -> None:
        for path in numeric_leaf_paths():
            integer = _specs()[path]["type"] == "integer"
            for pointer, value in iter_pointers(self.record, path):
                reading = read_value(value)
                if reading.number is None:
                    pop_pointer(self.record, pointer)
                    self._note(pointer, value, "qualitative", "no numerical value stored")
                    continue
                number = reading.number
                if integer and float(number).is_integer():
                    number = int(number)
                _set(self.record, pointer, number)
                if reading.rule in READING_KINDS:
                    self._note(pointer, value, *READING_KINDS[reading.rule])

    def _terms(self) -> None:
        solvents = self.record.get("wash_solvents")
        if isinstance(solvents, str):
            self.record["wash_solvents"] = [s for s in LIST_SEPARATOR.split(solvents) if s]
        for path in term_paths():
            for pointer, value in iter_pointers(self.record, path):
                if isinstance(value, list):
                    mapped = list(dict.fromkeys(canonical_term(path, v) or v for v in value if isinstance(v, str)))
                    if mapped != value:
                        self._note(pointer, value, "vocab_mapped")
                    _set(self.record, pointer, mapped)
                elif isinstance(value, str):
                    term = canonical_term(path, value)
                    if term and term != value:
                        _set(self.record, pointer, term)
                        self._note(pointer, value, "vocab_mapped")
                    # synthesis_method is the only enumeration with an "other" term.
                    elif not term and path == "synthesis_method":
                        _set(self.record, pointer, "other")
                        self._note(pointer, value, "vocab_mapped", "recorded as other")
                    # A step name outside the step vocabulary is not stored; the word is kept.
                    elif not term and path == STEP_PROCESS:
                        _set(self.record, pointer, None)
                        self._note(pointer, value, "reported", "step name not in the step vocabulary")

    def _molar_ratio(self) -> None:
        ratio = self.record.get("molar_ratio")
        if not isinstance(ratio, str):
            return
        found = RATIO.search(plain_text(ratio))
        if not found:
            self.record.pop("molar_ratio")
            self._note(("molar_ratio",), ratio, "qualitative", "no ratio stored")
            return
        value = re.sub(r"\s+", "", found.group(0))
        if value != ratio:
            self.record["molar_ratio"] = value
            self._note(("molar_ratio",), ratio, "reported")


def clear_blanks(node):
    """Turn empty text and empty objects into null, and drop null items from lists, in place.
    Zero and false are values. Process steps keep their positions, so sidecar paths stay valid."""
    if isinstance(node, dict):
        for key, value in node.items():
            clear_blanks(value)
            if (value == "" and key != "unit") or value == {}:
                node[key] = None
    elif isinstance(node, list):
        for item in node:
            clear_blanks(item)
        node[:] = [item for item in node if item is not None and item != ""]
    return node
