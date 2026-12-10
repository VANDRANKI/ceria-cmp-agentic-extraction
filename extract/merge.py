"""Combination of the text and figure passes.

Figure values are mapped to canonical fields through the figure labels of
rules/key_aliases.yaml and attributed to a sample through their sample label. The outputs
are combined when they agree or when only one pass provides the field. When both passes
provide different values, the text value is kept and the field is referred for expert
review. A figure value that cannot be attributed to exactly one sample is also referred for
review instead of being assigned by guess.
"""

import copy
import math
import re
from dataclasses import dataclass

from common.rules import plain_text, term_key
from schema.paths import is_populated, quantity_paths, set_path, values_at
from structure.key_mapping import label_target
from structure.units import canonical_unit

SAMPLE_KEYS = {"sample", "sample_id", "sample_name", "sample_label", "label", "name", "series",
               "legend", "condition"}
VALUE_WITH_UNIT = re.compile(r"^\s*([+\-−]?\d+(?:\.\d+)?(?:\s*[–\-−~]\s*\d+(?:\.\d+)?)?)\s*(.*?)\s*$")


@dataclass
class FigureValue:
    """A figure value mapped to a canonical path, with the sample label it was found under."""

    path: str
    value: object
    sample_label: str
    key: str


def _as_field_value(path: str, raw, unit_hint: str):
    if path not in quantity_paths():
        return raw
    if isinstance(raw, dict):
        return {"value": raw.get("value"), "unit": raw.get("unit") or unit_hint}
    if isinstance(raw, str):
        match = VALUE_WITH_UNIT.match(raw)
        if match:
            return {"value": match.group(1), "unit": match.group(2) or unit_hint}
    return {"value": raw, "unit": unit_hint}


def figure_values(output) -> tuple[list[FigureValue], list[str]]:
    """Return the mapped values of one figure output and the keys that have no mapping."""
    values, unmapped = [], []

    def walk(node, sample_label: str) -> None:
        if isinstance(node, list):
            for item in node:
                walk(item, sample_label)
            return
        if not isinstance(node, dict):
            return
        own = next((str(node[k]) for k in node if k.casefold() in SAMPLE_KEYS
                    and isinstance(node[k], (str, int, float))), "")
        label = own or sample_label
        for key, child in node.items():
            if key.casefold() in SAMPLE_KEYS:
                continue
            target, unit = label_target(key)
            if target and not isinstance(child, list):
                values.append(FigureValue(target, _as_field_value(target, child, unit), label, key))
            elif isinstance(child, (dict, list)):
                walk(child, label)
            elif is_populated(child):
                unmapped.append(key)

    walk(output, "")
    return values, unmapped


def _label_tokens(text: str) -> set[str]:
    text = plain_text(str(text)).casefold().replace("°", "").replace("º", "")
    text = re.sub(r"(\d)\s+c\b", r"\1c", text)
    return {token for token in re.split(r"[\s_,;/]+", text) if token}


def attribute(label: str, samples: list[dict]) -> int | None:
    """Return the index of the one sample a figure label refers to, or None."""
    if len(samples) == 1:
        return 0
    tokens = _label_tokens(label) if label else set()
    if not tokens:
        return None
    matches = [i for i, s in enumerate(samples) if tokens <= _label_tokens(s.get("sample_id", ""))]
    return matches[0] if len(matches) == 1 else None


def _number(value) -> float | None:
    try:
        return float(plain_text(str(value)).strip())
    except ValueError:
        return None


def same_value(a, b) -> bool:
    """Return True when two field values agree, comparing numbers numerically."""
    if isinstance(a, dict) and isinstance(b, dict):
        unit_a, unit_b = canonical_unit(a.get("unit")), canonical_unit(b.get("unit"))
        if unit_a and unit_b and unit_a != unit_b:
            return False
        a, b = a.get("value"), b.get("value")
    first, second = _number(a), _number(b)
    if first is not None and second is not None:
        return math.isclose(first, second, rel_tol=1e-6)
    return term_key(str(a)) == term_key(str(b))


def merge(samples: list[dict], figures: list[dict]) -> tuple[list[dict], dict, list[dict], list[str]]:
    """Combine text samples with figure outputs.

    Returns the merged samples, the figure-derived field sources per sample, review items,
    and the figure keys without a mapping.
    """
    samples = copy.deepcopy(samples)
    sources: dict[str, dict[str, str]] = {}
    review, unmapped_keys = [], []
    for figure in figures:
        found, unmapped = figure_values(figure.get("output") or {})
        unmapped_keys.extend(unmapped)
        for item in found:
            index = attribute(item.sample_label, samples)
            base = {"figure": figure.get("image", ""), "field": item.path, "figure_value": item.value}
            if index is None:
                review.append({**base, "sample_id": "", "reason": "figure value not attributed to one sample",
                               "detail": f"label {item.sample_label!r}"})
                continue
            sample = samples[index]
            sample_id = sample.get("sample_id", "")
            current = next((v for v in values_at(sample, item.path) if is_populated(v)), None)
            if current is None:
                set_path(sample, item.path, item.value)
                sources.setdefault(sample_id, {})[item.path] = "figure"
            elif same_value(current, item.value):
                sources.setdefault(sample_id, {})[item.path] = "text+figure"
            else:
                review.append({**base, "sample_id": sample_id, "reason": "text and figure disagree",
                               "detail": f"text value {current!r} kept"})
    return samples, sources, review, sorted(set(unmapped_keys))
