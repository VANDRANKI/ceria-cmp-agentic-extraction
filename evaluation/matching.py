"""Sample alignment and value matching against expert annotations.

Extracted and reference samples are aligned within a paper by the precursor–ratio–temperature
key. Categorical values match exactly after canonicalization. Numerical values match within a
relative tolerance of the reference value, after conversion to a common unit; temperature is
compared in °C. Pressure units (psi, kPa, MPa), removal-rate units (nm/min, Å/min, µm/min) and
flow units (mL/min, L/min) are compared after conversion, which needs no contact area. Force
and pressure are not converted into each other.
"""

import re

from common.record_views import VIEWS
from common.rules import plain_text, term_key
from schema.paths import is_populated, values_at
from structure.chemicals import canonicalize, formula_key
from structure.expressions import read_value
from structure.units import canonical_unit, convert
from structure.vocabulary import canonical_term

RATIO = re.compile(r"\d+(?:\.\d+)?(?:\s*:\s*\d+(?:\.\d+)?)+")
FIELD_KINDS = {"reaction_temperature": "temperature", "process_time": "time",
               "particle_size": "size", "crystallite_size": "size"}
# Unit conversions that need no contact area: unit -> (common unit, factor).
COMMON_UNITS = {"psi": ("kPa", 6.894757), "kPa": ("kPa", 1.0), "MPa": ("kPa", 1000.0),
                "nm/min": ("nm/min", 1.0), "Å/min": ("nm/min", 0.1), "µm/min": ("nm/min", 1000.0),
                "mL/min": ("mL/min", 1.0), "L/min": ("mL/min", 1000.0)}


def canonical_chemical(text) -> str:
    """Canonical form of a chemical name or formula, used for exact comparison."""
    if not text:
        return ""
    row = canonicalize(str(text))
    return term_key(row["canonical"] if row else formula_key(str(text)))


def canonical_ratio(text) -> str:
    """The ratio part of a molar ratio expression, such as 1:3."""
    found = RATIO.search(plain_text(str(text or "")))
    return re.sub(r"\s+", "", found.group(0)) if found else ""


def temperature_c(value, unit: str = "", room_temperature_c: float = 25.0) -> float | None:
    """A temperature in °C from a value and unit, room temperature read as 25 °C."""
    reading = read_value(value, temperature=True, room_temperature_c=room_temperature_c)
    if reading.number is None:
        return None
    spelled = canonical_unit(unit or reading.unit_text) or "°C"
    return convert("temperature", reading.number, spelled)


def sample_key(precursor, ratio, temperature: float | None) -> tuple:
    """The precursor–ratio–temperature key used to align samples."""
    return (canonical_chemical(precursor), canonical_ratio(ratio),
            None if temperature is None else round(temperature, 1))


def record_key(record: dict) -> tuple:
    """Alignment key of an extracted record."""
    temperature = VIEWS["reaction_temperature"](record)
    value = temperature_c(temperature["value"], temperature.get("unit", "")) if temperature else None
    return sample_key(record.get("precursor_chemical"), record.get("molar_ratio"), value)


def extracted_value(record: dict, spec: dict):
    """The value of a scored field in an extracted record, or None."""
    if "view" in spec:
        return VIEWS[spec["view"]](record)
    found = [v for v in values_at(record, spec["path"]) if is_populated(v)]
    return found[0] if found else None


def _number(value, unit: str, field: str) -> tuple[float | None, str]:
    reading = read_value(value, temperature=FIELD_KINDS.get(field) == "temperature")
    if reading.number is None:
        return None, ""
    spelled = canonical_unit(unit or reading.unit_text) or (unit or reading.unit_text)
    if spelled == "%":
        spelled = ""
    if reading.rule == "room_temperature":
        spelled = "°C"
    kind = FIELD_KINDS.get(field)
    if kind and spelled:
        converted = convert(kind, reading.number, spelled)
        if converted is not None:
            return converted, {"temperature": "°C", "time": "h", "size": "nm"}[kind]
    return reading.number, spelled


def values_match(field: str, spec: dict, extracted, reference_value: str, reference_unit: str) -> bool:
    """Return True when an extracted value matches the reference value for a field.

    exact      categorical fields after canonicalization, and counts compared as numbers
    relative   |extracted − reference| ≤ tolerance × |reference|, in a common unit. Values in
               units that cannot be converted to each other do not match. A reference of 0
               requires an extracted 0, since a relative tolerance of 0 is empty. For a
               negative reference the tolerance is taken on its magnitude.
    """
    if extracted is None:
        return False
    if spec["match"] == "exact":
        if field == "precursor_identity":
            return canonical_chemical(extracted) == canonical_chemical(reference_value)
        if field == "synthesis_method":
            return (canonical_term("synthesis_method", str(extracted)) or term_key(str(extracted))) == \
                   (canonical_term("synthesis_method", reference_value) or term_key(reference_value))
        first, second = read_value(extracted).number, read_value(reference_value).number
        if first is not None and second is not None:
            return first == second
        return term_key(str(extracted)) == term_key(reference_value)

    if isinstance(extracted, dict):
        got, got_unit = _number(extracted.get("value"), extracted.get("unit") or "", field)
    else:
        got, got_unit = _number(extracted, "", field)
    want, want_unit = _number(reference_value, reference_unit, field)
    if got is None or want is None:
        return False
    # Units that need no contact area are converted when both values carry one.
    if got_unit in COMMON_UNITS and want_unit in COMMON_UNITS:
        (got_unit, got_factor), (want_unit, want_factor) = COMMON_UNITS[got_unit], COMMON_UNITS[want_unit]
        got, want = got * got_factor, want * want_factor
    if got_unit and want_unit and got_unit != want_unit:
        return False
    if want == 0:
        return got == 0
    return abs(got - want) <= spec["tolerance"] * abs(want)
