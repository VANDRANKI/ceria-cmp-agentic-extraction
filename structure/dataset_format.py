"""Records in the dataset format (samples.json, papers.json).

The Structure stage writes samples.json and papers.json in the dataset format,
described by schema/dataset/samples.schema.json and papers.schema.json. Every scientific field
of a sample is present: an unreported quantity is {"value": null, "unit": ""}, another
unreported field is null, and every process step carries all eight step fields. The original
expression behind an assumed, derived, mapped or corrected value is kept in source_expressions,
keyed by the field it belongs to, with one of these kinds:

  reported            the source wording of a value stored in canonical form
  assumed             a representative value, such as 25 °C for room temperature
  bound               the bound of an inequality, stored as the value
  midpoint            the midpoint of a reported range
  converted           a value converted to the canonical unit of its field
  vocab_mapped        a term mapped to the controlled vocabulary
  method_as_reported  the measurement method reported with a size value
  unit_not_allowed    a value whose unit is not in the allowed list, not stored
  out_of_range        a value outside its numerical guard, not stored
  invalid             a value of the wrong type or format, not stored
  qualitative         a non-numerical expression, not stored
  rejected            a value removed by a record check
  additional          a further measurement of a field that stores one value
  superseded          a value not used because the field was already populated
  annotated           a value set or removed by expert correction

Kinds applied one after another are joined with "+", for example "midpoint+converted". Code
that reads a dataset accepts any kind string, including kinds not listed here. The original of an
entry is the wording behind the stored value; method_as_reported, additional and superseded
entries for the same field are added to its kind and their wording to its note.
"""

from functools import lru_cache

from schema.paths import quantity_paths, scientific_paths

SAMPLE_KEYS = (
    "sample_id", "paper_id", "section", "precursor_chemical", "precursor_concentration",
    "precipitant", "precipitant_concentration", "molar_ratio", "synthesis_method", "process_steps",
    "wash_cycles", "wash_solvents", "separation_method", "final_conductivity", "drying_method",
    "drying_temperature", "drying_time", "dopant_element", "doping_concentration", "doping_method",
    "coating_material", "coating_method", "shell_thickness", "particle_size", "measurement_method",
    "crystallite_size", "morphology", "zeta_potential", "surface_area", "conductivity",
    "surface_functional_groups", "solids_content", "abrasive_concentration", "ph_control_agent",
    "additives", "viscosity", "stability", "filtration_cutoff", "final_ph",
    "particle_size_distribution", "agglomeration", "density", "slurry_conductivity", "cmp",
    "contains_polish_step", "source_expressions",
)
PAPER_KEYS = ("paper_id", "doi", "title", "year", "authors", "zotero_id", "open_access",
              "modalities_present")


@lru_cache(maxsize=None)
def _members(prefix: str) -> tuple[str, ...]:
    """Member names under a path prefix, in inventory order: process_steps[] or cmp.process."""
    names = []
    for path in scientific_paths():
        if path.startswith(prefix + "."):
            name = path[len(prefix) + 1:].split(".")[0]
            if name not in names:
                names.append(name)
    return tuple(names)


def _quantity(value) -> dict:
    if isinstance(value, dict) and value.get("value") is not None:
        return {"value": value["value"], "unit": value.get("unit") or ""}
    return {"value": None, "unit": ""}


def _field(path: str, value):
    if path in quantity_paths():
        return _quantity(value)
    return None if value in ("", [], {}) else value


def _step(step: dict) -> dict:
    return {name: _field(f"process_steps[].{name}", step.get(name)) for name in _members("process_steps[]")}


def _additive(additive: dict) -> dict:
    return {"name": additive.get("name"), "type": additive.get("type"),
            "concentration": _quantity(additive.get("concentration"))}


def _cmp(cmp: dict | None) -> dict:
    cmp = cmp or {}
    return {part: {name: _field(f"cmp.{part}.{name}", (cmp.get(part) or {}).get(name))
                   for name in _members(f"cmp.{part}")}
            for part in ("process", "performance")}


def _text(original) -> str:
    if isinstance(original, dict) and "value" in original:
        return f"{original.get('value')} {original.get('unit') or ''}".strip()
    if isinstance(original, list):
        return "; ".join(_text(item) for item in original)
    if isinstance(original, dict):
        return "; ".join(f"{key}: {_text(value)}" for key, value in original.items())
    return "" if original is None else str(original)


def join_kinds(first: str, second: str) -> str:
    """Combine two kinds with "+", each named once, in the order they were applied."""
    kinds = [k for k in f"{first}+{second}".split("+") if k]
    return "+".join(dict.fromkeys(kinds))


SIDE_KINDS = ("method_as_reported", "additional", "superseded")


def add_expression(expressions: dict, entry: dict) -> None:
    """Add one sidecar entry to a record's source_expressions. When the field already has an
    entry, its original wording is kept and the kinds are combined with "+"; the wording of a
    method_as_reported, additional or superseded entry is added to the note."""
    current = expressions.get(entry["path"])
    if current is None:
        expressions[entry["path"]] = {"original": _text(entry["original"]), "kind": entry["kind"]}
        if entry.get("note"):
            expressions[entry["path"]]["note"] = entry["note"]
        return
    current["kind"] = join_kinds(current.get("kind", ""), entry["kind"])
    notes = [current.get("note"), entry.get("note")]
    if entry["kind"] in SIDE_KINDS:
        notes.append(f"{entry['kind'].replace('_', ' ')}: {_text(entry['original'])}")
    current["note"] = "; ".join(dict.fromkeys(filter(None, notes)))
    if not current["note"]:
        current.pop("note")


def source_expressions(entries: list[dict]) -> dict:
    """Collect sidecar entries by field into a record's source_expressions. Entries about the
    stored value come before method_as_reported, additional and superseded entries."""
    result: dict[str, dict] = {}
    for entry in sorted(entries, key=lambda e: e["kind"] in SIDE_KINDS):
        add_expression(result, entry)
    return result


def sample_entry(record: dict, entries: list[dict]) -> dict:
    """Return a sample record with every field, in the key order of samples.json."""
    entry = {}
    for key in SAMPLE_KEYS:
        if key == "source_expressions":
            entry[key] = source_expressions(entries)
        elif key == "process_steps":
            entry[key] = [_step(step) for step in record.get(key) or [] if isinstance(step, dict)]
        elif key == "additives":
            entry[key] = [_additive(a) for a in record.get(key) or [] if isinstance(a, dict)]
        elif key == "cmp":
            entry[key] = _cmp(record.get(key))
        else:
            entry[key] = _field(key, record.get(key))
    return entry


def paper_entry(paper: dict) -> dict:
    """Return the paper metadata in the key order of papers.json."""
    return {key: paper.get(key) for key in PAPER_KEYS}
