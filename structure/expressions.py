"""Numerical reading of reported expressions.

A reported value is read as a number with the rule that produced it, so that assumed and
derived numbers stay distinguishable from source measurements:

  number             "60", "−28", "+35"            the number itself
  room_temperature   "RT", "room temperature"      25 °C, an assumed value (temperatures only)
  range_midpoint     "20–40", "8 to 10"            the midpoint, a derived value
  approximate        "~5", "ca. 5"                 the number, marker removed; combined with
                                                   the range rule for "approximately 8–10"
  uncertainty        "6.8 ± 0.5"                   the central value
  inequality         "<1.5", "≥ 300"               the bound; its direction stays in the sidecar
  qualitative        "overnight", "gentle"         no number; also a pair of dimensions such
                                                   as "10 × 100 nm"
  empty              null or ""                    nothing reported

A power of ten is read only when it is written with "^" or superscript digits ("2 × 10^5",
"2 × 10⁵"), so that "20 × 105 nm" is not taken for 2 × 10⁵.
"""

import re
from dataclasses import dataclass

from common.rules import plain_text

NUMBER = r"[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?"
ROOM_TEMPERATURE = re.compile(r"^(rt|r\.t\.?|room[\s-]?temp(erature)?|ambient(\s+temperature)?)$",
                              re.IGNORECASE)
APPROXIMATE = re.compile(r"^(approximately|approx\.?|ca\.?|about|around|nearly|~|≈|∼)\s*",
                         re.IGNORECASE)
INEQUALITY = re.compile(rf"^(<=|>=|<|>|≤|≥|⩽|⩾|below|above|under|over|less than|more than|"
                        rf"up to|at least|at most)\s*({NUMBER})\s*(.*)$", re.IGNORECASE)
UNCERTAINTY = re.compile(rf"^({NUMBER})\s*(±|\+/-|\+-)\s*({NUMBER})\s*(.*)$")
RANGE = re.compile(rf"^({NUMBER})\s*(?:-|to|~|and)\s*({NUMBER})\s*(.*)$", re.IGNORECASE)
SINGLE = re.compile(rf"^({NUMBER})\s*(.*)$")
POWER_OF_TEN = re.compile(r"\s*[×xX]\s*10(?:\^\s*([+\-\u2212]?\d+)|([⁺⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+))")
DIMENSIONS = re.compile(r"\d\s*[×xX*]\s*\d")


@dataclass
class Reading:
    """A number read from a reported expression, the rule used, and any unit written after it."""

    number: float | None
    rule: str
    unit_text: str = ""


def read_value(value, temperature: bool = False, room_temperature_c: float = 25.0) -> Reading:
    """Read a reported value. unit_text is any unit written after the number."""
    if value is None:
        return Reading(None, "empty")
    if isinstance(value, bool):
        return Reading(None, "qualitative")
    if isinstance(value, (int, float)):
        return Reading(float(value), "number")
    text = POWER_OF_TEN.sub(lambda match: "e" + plain_text(match.group(1) or match.group(2)),
                            str(value))
    text = plain_text(text).strip()
    if not text:
        return Reading(None, "empty")
    if DIMENSIONS.search(text):
        return Reading(None, "qualitative")
    if temperature and ROOM_TEMPERATURE.match(text):
        return Reading(room_temperature_c, "room_temperature", "°C")

    approximate = APPROXIMATE.match(text)
    prefix = "approximate+" if approximate else ""
    if approximate:
        text = text[approximate.end():]
    inequality = INEQUALITY.match(text)
    if inequality:
        return Reading(float(inequality.group(2)), "inequality", inequality.group(3).strip())
    uncertain = UNCERTAINTY.match(text)
    if uncertain:
        return Reading(float(uncertain.group(1)), prefix + "uncertainty", uncertain.group(4).strip())
    span = RANGE.match(text)
    if span:
        low, high = float(span.group(1)), float(span.group(2))
        return Reading((low + high) / 2, prefix + "range_midpoint", span.group(3).strip())
    single = SINGLE.match(text)
    if single:
        return Reading(float(single.group(1)), "approximate" if approximate else "number",
                       single.group(2).strip())
    return Reading(None, "qualitative")
