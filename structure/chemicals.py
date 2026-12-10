"""Chemical identity, canonical forms and molar mass.

Names and formulas are consolidated only when they identify the same compound and hydration
state; a formula without waters of hydration is never given waters the source does not state.
A formula that implies an unusual cerium oxidation state, such as Ce(NO3)5·6H2O, is not
corrected here: it is flagged for comparison with the source.
"""

import re
from collections import Counter
from functools import lru_cache

from common.rules import atomic_weights, canonical_forms, entity_roles, plain_text, term_key

HYDRATE_SPACE = re.compile(r"\s+(?=(\d+|x|n)\s*H2O\b)")
HYDRATE_DOT = re.compile(r"\s*[·•∙⋅*.]\s*(?=(\d+|x|n)?\s*H2O\b)")
GROUP_CHARGES = {"NO3": -1, "CO3": -2, "SO4": -2, "OH": -1, "NH4": 1, "C2O4": -2, "CH3COO": -1,
                 "C2H3O2": -1, "PO4": -3, "ClO4": -1, "HCO3": -1}
ELEMENT_CHARGES = {"O": -2, "F": -1, "Cl": -1, "Br": -1, "I": -1, "Na": 1, "K": 1, "H": 1}
UNIT = re.compile(r"\(([A-Za-z0-9]+)\)(\d*)|([A-Z][a-z]?)(\d*)")


def formula_key(text: str) -> str:
    """Formula spelling key: ASCII digits, one hydrate dot, no spaces."""
    text = plain_text(str(text)).strip()
    text = HYDRATE_SPACE.sub("·", text)
    text = HYDRATE_DOT.sub("·", text)
    return re.sub(r"\s+", "", text)


@lru_cache(maxsize=None)
def _lookup() -> tuple[dict, dict]:
    by_formula, by_name = {}, {}
    for row in canonical_forms():
        by_formula[formula_key(row["reported_form"])] = row
        by_name[term_key(row["reported_form"])] = row
    return by_formula, by_name


def canonicalize(reported: str) -> dict | None:
    """Return the canonical-forms row of a reported name or formula, or None when it is not listed."""
    by_formula, by_name = _lookup()
    return by_formula.get(formula_key(reported)) or by_name.get(term_key(reported))


@lru_cache(maxsize=None)
def _role_keys() -> tuple[dict, dict]:
    roles = entity_roles()
    return ({formula_key(name): row for name, row in roles.items()},
            {term_key(name): row for name, row in roles.items()})


def chemical_class(canonical: str) -> dict:
    """Return the class, host precursor group and PubChem name of a canonical form, whether it
    is written with subscript digits (Ce(NO₃)₃·6H₂O) or plain digits (Ce(NO3)3·6H2O)."""
    if not canonical:
        return {}
    by_formula, by_name = _role_keys()
    return entity_roles().get(canonical) or by_formula.get(formula_key(canonical)) or \
        by_name.get(term_key(canonical)) or {}


def _units(formula: str) -> list[tuple[str, int]] | None:
    """Split a formula into elements and parenthesized groups with their counts."""
    units, position = [], 0
    for match in UNIT.finditer(formula):
        if match.start() != position:
            return None
        position = match.end()
        group, group_count, element, element_count = match.groups()
        units.append((group, int(group_count or 1)) if group else (element, int(element_count or 1)))
    return units if position == len(formula) else None


def cerium_oxidation_state(formula: str) -> float | None:
    """Return the cerium oxidation state implied by a simple salt formula, or None when the
    formula contains a group whose charge is not known or is non-stoichiometric."""
    main = formula_key(formula).split("·")[0]
    if "Ce" not in main or re.search(r"[δx]", main):
        return None
    units = _units(main)
    if not units:
        return None
    cerium, charge = 0, 0
    for unit, count in units:
        if unit == "Ce":
            cerium += count
        elif unit in GROUP_CHARGES:
            charge += GROUP_CHARGES[unit] * count
        elif unit in ELEMENT_CHARGES:
            charge += ELEMENT_CHARGES[unit] * count
        else:
            return None
    return -charge / cerium if cerium else None


def implausible_cerium(formula: str) -> str | None:
    """Return a review message when the formula implies cerium other than Ce(III) or Ce(IV)."""
    state = cerium_oxidation_state(formula)
    if state is None or state in (3, 4):
        return None
    return f"formula implies cerium oxidation state {state:+g}; compare with the source"


def element_counts(formula: str) -> Counter | None:
    """Return the element counts of a formula with an optional hydrate, e.g. Ce(NO3)3·6H2O."""
    total = Counter()
    for part in formula_key(formula).split("·"):
        multiplier = 1
        lead = re.match(r"^(\d+)(?=[A-Z(])", part)
        if lead:
            multiplier, part = int(lead.group(1)), part[lead.end():]
        if re.match(r"^[xn]", part) or re.search(r"[^A-Za-z0-9()]", part):
            return None
        stack = [Counter()]
        for token in re.finditer(r"\(|\)(\d*)|([A-Z][a-z]?)(\d*)", part):
            text = token.group(0)
            if text == "(":
                stack.append(Counter())
            elif text.startswith(")"):
                group = stack.pop()
                factor = int(token.group(1) or 1)
                for element, n in group.items():
                    stack[-1][element] += n * factor
            else:
                stack[-1][token.group(2)] += int(token.group(3) or 1)
        if len(stack) != 1:
            return None
        for element, n in stack[0].items():
            total[element] += n * multiplier
    return total


def molar_mass(formula: str) -> float | None:
    """Return the molar mass in g/mol from standard atomic weights, or None."""
    counts = element_counts(formula) if formula else None
    weights = atomic_weights()
    if not counts or any(element not in weights for element in counts):
        return None
    return round(sum(weights[element] * n for element, n in counts.items()), 3)


def molar_mass_of(canonical: str | None) -> float | None:
    """Return the molar mass of a canonical form whose hydration is stated, else None."""
    if not canonical:
        return None
    return molar_mass(chemical_class(canonical).get("mass_formula", ""))
