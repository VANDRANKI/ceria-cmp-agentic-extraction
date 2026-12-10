"""Unit normalization.

Temperature is expressed in °C, time in h, size in nm, and concentration in M where the
conversion is possible. Conversion from g/L to M needs the molar mass of the identified
compound, including its hydration. wt%, mol% and vol% keep their basis, because converting
them needs a solution density or a composition the source rarely supplies. Pressure, force,
speed, flow and conductivity keep their reported units.
"""

import re
import unicodedata
from functools import lru_cache

from common.rules import plain_text, unit_rules


def unit_key(unit: str) -> str:
    """Spelling-insensitive key for a unit: compatibility forms, micro as u, products as spaces."""
    text = unicodedata.normalize("NFKC", plain_text(str(unit))).replace("μ", "u")
    text = re.sub(r"[·⋅∙]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


@lru_cache(maxsize=None)
def _alias_table() -> dict[str, str]:
    table = {}
    for canonical, variants in unit_rules()["aliases"].items():
        for spelling in [canonical, *variants]:
            table[unit_key(spelling)] = canonical
    return table


def canonical_unit(unit: str | None) -> str | None:
    """Return the canonical spelling of a unit, or None when the unit is not recognized."""
    if unit is None or not str(unit).strip():
        return None
    table = _alias_table()
    key = unit_key(unit)
    if key in table:
        return table[key]
    # Case matters for short symbols (M and m, K and k), so only longer spellings are folded.
    if len(key) <= 2:
        return None
    matches = {v for k, v in table.items() if k.casefold() == key.casefold()}
    return matches.pop() if len(matches) == 1 else None


@lru_cache(maxsize=None)
def _field_kinds() -> dict[str, str]:
    return {field: kind
            for kind, spec in unit_rules()["quantities"].items()
            for field in spec["fields"]}


def quantity_kind(path: str) -> str | None:
    """Return temperature, time, concentration or size for a converted field, else None."""
    return _field_kinds().get(path)


def canonical_unit_of(kind: str) -> str:
    """Return the canonical unit of a quantity kind."""
    return unit_rules()["quantities"][kind]["canonical"]


def to_celsius(value: float, unit: str) -> float | None:
    """Temperature in °C. K: x − 273.15. °F: (x − 32) × 5/9."""
    if unit == "°C":
        return value
    if unit == "K":
        return value - 273.15
    if unit == "°F":
        return (value - 32) * 5 / 9
    return None


def to_hours(value: float, unit: str) -> float | None:
    """Time in h. min: x/60. s: x/3600. day: x × 24."""
    factors = {"h": 1.0, "min": 1 / 60, "s": 1 / 3600, "day": 24.0}
    return value * factors[unit] if unit in factors else None


def to_molar(value: float, unit: str, molar_mass: float | None = None) -> float | None:
    """Concentration in M. mM: x/1000. µM: x/10^6. g/L: x divided by the molar mass."""
    if unit == "M":
        return value
    if unit == "mM":
        return value / 1000
    if unit == "µM":
        return value / 1e6
    if unit == "g/L" and molar_mass:
        return value / molar_mass
    return None


def to_nanometres(value: float, unit: str) -> float | None:
    """Size in nm. µm: x × 1000. Å: x/10. mm: x × 10^6."""
    factors = {"nm": 1.0, "µm": 1000.0, "Å": 0.1, "mm": 1e6}
    return value * factors[unit] if unit in factors else None


CONVERTERS = {
    "temperature": to_celsius,
    "time": to_hours,
    "concentration": to_molar,
    "size": to_nanometres,
}


def convert(kind: str, value: float, unit: str, molar_mass: float | None = None) -> float | None:
    """Convert a value in a canonical-spelled unit to the canonical unit of its kind."""
    if kind == "concentration":
        result = to_molar(value, unit, molar_mass)
    else:
        result = CONVERTERS[kind](value, unit)
    return None if result is None else round(result, 9)


def convert_to(value: float, unit: str, target: str) -> float | None:
    """Convert a value to the target unit when the target is a canonical unit."""
    unit = canonical_unit(unit) or unit
    if unit == target:
        return value
    for kind, spec in unit_rules()["quantities"].items():
        if spec["canonical"] == target and kind != "concentration":
            return convert(kind, value, unit)
    return None
