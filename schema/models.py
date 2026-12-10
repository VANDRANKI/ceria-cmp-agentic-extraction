"""Pydantic models of the paper metadata and the sample record.

The models are built from schema/field_inventory.yaml, which holds the 8 metadata fields and
the 97 scientific field paths, so the inventory, the validation and the exported JSON Schema
cannot drift apart.

Validation runs in one of two modes, passed as the Pydantic validation context:

  extract    raw agent output. A numerical value may still be the expression printed in the
             source, such as "20–40" or "RT", a unit may be written as printed, and an
             enumerated value may be a recognized synonym. Types, value objects and units are
             checked, and a violation triggers regeneration.
  structure  normalized records. Values must be numbers, units and terms canonical, and the
             numerical guards apply.

Unrecognized keys are ignored in both modes.
"""

import datetime
import re
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, create_model, field_validator
from pydantic import model_validator

from structure.units import canonical_unit, convert, convert_to, quantity_kind
from structure.vocabulary import canonical_term

INVENTORY_PATH = Path(__file__).with_name("field_inventory.yaml")
BLOCKS = ("synthesis", "characterization", "slurry", "cmp")


@lru_cache(maxsize=None)
def load_inventory() -> dict[str, list[dict]]:
    """Return the field inventory with the open upper bound of year resolved."""
    with open(INVENTORY_PATH, encoding="utf-8") as handle:
        inventory = yaml.safe_load(handle)
    for spec in inventory["metadata"]:
        if spec.get("max") == "current_year+1":
            spec["max"] = datetime.date.today().year + 1
            spec["max_label"] = "current year + 1"
    return inventory


def _mode(info) -> str:
    return (info.context or {}).get("mode", "structure")


def _guard_text(spec: dict) -> str:
    low, high = spec.get("min"), spec.get("max")
    if low is None and high is None:
        return ""
    unit = f" {spec['guard_unit']}" if spec.get("guard_unit") else ""
    if high is None:
        return f" Guard: ≥ {low:g}{unit}."
    return f" Guard: {low:g} to {spec.get('max_label') or format(high, 'g')}{unit}."


def _check_range(spec: dict, value: float, unit: str | None = None) -> None:
    """Apply the numerical guard of a field, converting to the guard unit where defined."""
    target = spec.get("guard_unit")
    if target and unit:
        value = convert_to(value, unit, target)
        if value is None:
            return
    low, high = spec.get("min"), spec.get("max")
    if (low is not None and value < low) or (high is not None and value > high):
        bound = f"{low:g} to {high:g}" if high is not None else f"at least {low:g}"
        raise ValueError(f"{value:g}{' ' + target if target else ''} is outside the guard {bound}")


def _closed_set(spec: dict) -> list | None:
    return spec.get("values") if spec["type"] in ("enum", "list[str]") else None


def _leaf_validator(spec: dict, path: str):
    """Field validator for one leaf that is not part of a value and unit pair."""
    kind = spec["type"]
    allowed = _closed_set(spec)
    pattern = re.compile(spec["pattern"]) if spec.get("pattern") else None

    def check_term(value: str, strict: bool) -> None:
        term = value if strict else (value if value in allowed else canonical_term(path, value))
        if term not in allowed:
            raise ValueError(f"{value!r} is not one of {allowed}")

    def check(cls, value, info):
        if value is None:
            return value
        strict = _mode(info) == "structure"
        if kind in ("number", "integer"):
            if isinstance(value, str):
                if strict:
                    raise ValueError("expected a number; the reported expression is not normalized")
                return value
            _check_range(spec, value)
        elif kind == "enum":
            check_term(value, strict)
        elif kind == "list[str]":
            for item in value:
                if allowed:
                    check_term(item, strict)
                if strict and pattern and not pattern.match(item):
                    raise ValueError(f"{item!r} does not match {spec['pattern']}")
        if kind == "string":
            if strict and pattern and not pattern.match(value):
                raise ValueError(f"{value!r} does not match {spec['pattern']}")
            if not spec.get("min_length", 0) <= len(value) <= spec.get("max_length", len(value)):
                raise ValueError(f"length {len(value)} is outside "
                                 f"{spec['min_length']} to {spec['max_length']}")
        return value

    return check


def _quantity_validator(value_spec: dict, unit_spec: dict, path: str):
    """Model validator for a value and unit pair such as particle_size."""
    allowed = unit_spec.get("values")
    kind = quantity_kind(path)

    def unit_accepted(unit: str, strict: bool) -> bool:
        if not allowed or unit in allowed:
            return True
        if strict:
            return False
        spelled = canonical_unit(unit)
        if spelled in allowed:
            return True
        return bool(kind and spelled and convert(kind, 1.0, spelled) is not None)

    def check(self, info):
        strict = _mode(info) == "structure"
        value, unit = self.value, self.unit
        if value is None:
            return self
        if isinstance(value, str):
            if strict:
                raise ValueError("expected a number; the reported expression is not normalized")
            if unit and not unit_accepted(unit, strict):
                raise ValueError(f"unit {unit!r} is not one of {allowed}")
            return self
        if not unit:
            if strict:
                raise ValueError("a reported value needs its unit")
            return self
        if not unit_accepted(unit, strict):
            raise ValueError(f"unit {unit!r} is not one of {allowed}")
        _check_range(value_spec, value, canonical_unit(unit) or unit)
        return self

    return check


class _Leaf:
    def __init__(self, spec: dict):
        self.spec = spec


def _tree(entries: list[dict]) -> dict:
    root: dict = {}
    for spec in entries:
        *parents, last = spec["path"].split(".")
        node = root
        for part in parents:
            node = node.setdefault(part, {})
        node[last] = _Leaf(spec)
    return root


def _camel(segment: str, singular: bool = False) -> str:
    name = segment.removesuffix("[]")
    if singular and name.endswith("s"):
        name = name[:-1]
    return "".join(part.capitalize() for part in name.split("_"))


def _is_quantity(node: dict) -> bool:
    return set(node) == {"value", "unit"} and all(isinstance(c, _Leaf) for c in node.values())


def _annotation(spec: dict, name: str, path: str):
    kind = spec["type"]
    if kind in ("string", "enum"):
        return str | None
    if kind == "number":
        return float | str | None
    if kind == "integer":
        return int | str | None
    if kind == "boolean":
        return bool | None
    if kind == "list[str]":
        return list[str] | None
    if kind == "list[obj]":
        member = _model(name, _tree(spec["members"]), path + ".")
        return list[member] | None
    raise ValueError(f"Unknown type {kind!r} for {spec['path']}")


def _schema_extra(spec: dict) -> dict | None:
    extra = {}
    if spec["type"] == "enum":
        extra["enum"] = [*spec["values"], None]
    elif spec.get("values"):
        extra["examples"] = [spec["values"]] if spec["type"] == "list[str]" else spec["values"]
    if spec.get("vocabulary"):
        extra["examples"] = spec["vocabulary"]
    if spec.get("pattern"):
        extra["pattern"] = spec["pattern"]
    return extra or None


def _model(name: str, node: dict, prefix: str = "", leading: dict | None = None,
           required: tuple = ()) -> type[BaseModel]:
    fields, validators = dict(leading or {}), {}
    quantity = _is_quantity(node)
    for segment, child in node.items():
        key = segment.removesuffix("[]")
        path = prefix + segment
        if isinstance(child, _Leaf):
            spec = child.spec
            description = spec.get("meaning", "") + ("" if quantity else _guard_text(spec))
            annotation = _annotation(spec, name + _camel(segment, singular=True), path)
            if key in required:
                annotation = str
            fields[key] = (annotation,
                           Field(default=... if key in required else None,
                                 description=description.strip(),
                                 json_schema_extra=_schema_extra(spec)))
            if not quantity:
                validators[f"check_{key}"] = field_validator(key)(_leaf_validator(spec, path))
        else:
            sub = _model(name + _camel(segment, singular=segment.endswith("[]")), child, path + ".")
            annotation = list[sub] | None if segment.endswith("[]") else sub | None
            description = None
            if _is_quantity(child):
                value_spec = child["value"].spec
                description = value_spec.get("meaning", "") + _guard_text(value_spec)
            fields[key] = (annotation, Field(default=None, description=description))
    if quantity:
        validators["check_quantity"] = model_validator(mode="after")(
            _quantity_validator(node["value"].spec, node["unit"].spec, prefix.rstrip(".")))
    return create_model(name, __config__=ConfigDict(extra="ignore"),
                        __validators__=validators, **fields)


def _build_sample_record() -> type[BaseModel]:
    inventory = load_inventory()
    entries = [spec for block in BLOCKS for spec in inventory[block]]
    sample_id = (str, Field(description="UniqueSampleID built from the distinguishing conditions, "
                                        "e.g. Ce3+_1:1_RT or Ce3+_1:1_80C."))
    return _model("SampleRecord", _tree(entries), leading={"sample_id": sample_id})


def _build_paper_metadata() -> type[BaseModel]:
    return _model("PaperMetadata", _tree(load_inventory()["metadata"]), required=("paper_id",))


SampleRecord = _build_sample_record()
PaperMetadata = _build_paper_metadata()


def validation_errors(model: type[BaseModel], data: dict, mode: str) -> list[dict]:
    """Return the validation errors of data as dicts with loc and msg, empty when valid."""
    try:
        model.model_validate(data, context={"mode": mode})
    except ValidationError as error:
        return [{"loc": tuple(e["loc"]), "msg": e["msg"].removeprefix("Value error, ")}
                for e in error.errors()]
    return []
