"""Definitions shared by the figure scripts.

Host precursor groups exclude dopant precursors and the CeO2 product. Each panel uses the
records that contain its own variables. Next to every figure the scripts write the plotted
counts with the record identifiers and the number of source papers behind each count.
"""

import re
from collections import Counter
from pathlib import Path

import matplotlib
from matplotlib import font_manager

matplotlib.use("Agg")

from common.config import load_config
from common.io import read_records
from common.record_views import reaction_temperature, reaction_time, record_id
from structure.chemicals import chemical_class
from structure.expressions import read_value
from structure.units import canonical_unit, convert

HOST_GROUP_LABELS = {
    "nitrate": "Ce(NO₃)₃·6H₂O",
    "carbonate": "Ce₂(CO₃)₃·8H₂O",
    "chloride": "CeCl₃·7H₂O",
    "ammonium_cerium_nitrate": "(NH₄)₂Ce(NO₃)₆",
}
SERIF_CHOICES = ["Times New Roman", "Times", "Liberation Serif", "DejaVu Serif"]
STEP_FIELD = re.compile(r"process_steps\[\d+\]\.(temperature|time)")


def first_installed(families: list[str]) -> str:
    """Return the first installed font family, so that no fallback warnings are printed."""
    installed = {font.name for font in font_manager.fontManager.ttflist}
    return next((family for family in families if family in installed), "serif")


SERIF = first_installed(SERIF_CHOICES)


def load_records(path: Path) -> list[dict]:
    """Return the sample records of a samples.json file."""
    return read_records(path)


def host_group(record: dict) -> str | None:
    """Return nitrate, carbonate, chloride or ammonium_cerium_nitrate, or None."""
    info = chemical_class(record.get("precursor_chemical") or "")
    if info.get("category") != "cerium_precursor":
        return None
    return info.get("host_group") or None


def quantity_value(quantity: dict | None, unit: str) -> float | None:
    """Return the value of a quantity stored in the given canonical unit, else None."""
    if isinstance(quantity, dict) and quantity.get("unit") == unit and \
            isinstance(quantity.get("value"), (int, float)):
        return float(quantity["value"])
    return None


def temperature_of(record: dict) -> float | None:
    """Reaction temperature in °C (common/record_views.py)."""
    return quantity_value(reaction_temperature(record), "°C")


def time_of(record: dict) -> float | None:
    """Reaction time in h (common/record_views.py)."""
    return quantity_value(reaction_time(record), "h")


class RawRecords:
    """Raw records joined to samples by paper_id and sample_id.

    Figure 2 reads the synthesis temperature and reaction time from the raw record
    (abrasive_synthesis.synthesis_temperature and abrasive_synthesis.reaction_time), as stored in
    raw/raw_records.json. A raw entry may hold the record itself or wrap it under "record". When
    a raw entry carries no paper_id it is joined by sample_id alone, and only if that sample_id
    occurs once among such entries and once among the samples.
    """

    def __init__(self, entries: list[dict] | None, samples: list[dict] | None = None):
        self.by_key: dict[tuple, dict] = {}
        loose: dict[str, list[dict]] = {}
        for entry in entries or []:
            record = entry.get("record") if isinstance(entry.get("record"), dict) else entry
            sample_id = entry.get("sample_id") or record.get("sample_id")
            if entry.get("paper_id"):
                self.by_key[(entry["paper_id"], sample_id)] = record
            else:
                loose.setdefault(sample_id, []).append(record)
        used = Counter(sample.get("sample_id") for sample in samples or [])
        self.loose = {sample_id: found[0] for sample_id, found in loose.items()
                      if len(found) == 1 and used[sample_id] <= 1}

    def find(self, sample: dict) -> dict | None:
        """Return the raw record of a sample, or None."""
        return self.by_key.get((sample.get("paper_id"), sample.get("sample_id"))) or \
            self.loose.get(sample.get("sample_id"))


def _raw_quantity(raw: dict, key: str, kind: str) -> float | None:
    quantity = (raw.get("abrasive_synthesis") or {}).get(key)
    if not isinstance(quantity, dict):
        quantity = {"value": quantity}
    if quantity.get("value") in (None, ""):
        return None
    room = load_config()["structure"]["room_temperature_c"]
    reading = read_value(quantity["value"], kind == "temperature", room)
    if reading.number is None:
        return None
    unit = "°C" if reading.rule == "room_temperature" else \
        canonical_unit(quantity.get("unit") or reading.unit_text)
    return convert(kind, reading.number, unit) if unit else None


def _corrected(sample: dict, field: str) -> bool:
    """True when an expert correction set or removed a step temperature or time."""
    for path, entry in (sample.get("source_expressions") or {}).items():
        if STEP_FIELD.fullmatch(path) and path.endswith(field) and \
                "annotated" in str((entry or {}).get("kind") or "").split("+"):
            return True
    return False


def synthesis_temperature(sample: dict, raw: dict | None) -> float | None:
    """Figure 2b temperature in °C: the raw synthesis temperature, with room temperature read as
    25 °C. The reaction temperature of the sample (common/record_views.py) is used
    instead when there is no raw record with abrasive_synthesis, as for records written by the
    Structure stage, or when an expert correction changed a step temperature."""
    if raw and isinstance(raw.get("abrasive_synthesis"), dict) and not _corrected(sample, "temperature"):
        return _raw_quantity(raw, "synthesis_temperature", "temperature")
    return temperature_of(sample)


def synthesis_time(sample: dict, raw: dict | None) -> float | None:
    """Figure 2c time in h: the raw reaction time, or the reaction time of the sample, with the
    same rule as synthesis_temperature."""
    if raw and isinstance(raw.get("abrasive_synthesis"), dict) and not _corrected(sample, "time"):
        return _raw_quantity(raw, "reaction_time", "time")
    return time_of(sample)


def interval(value: float, edges: list[float]) -> int:
    """Index of the interval holding value; intervals are closed on the right."""
    for index, edge in enumerate(edges):
        if value <= edge:
            return index
    return len(edges)


def open_interval_labels(edges: list[float], unit: str, decimals: int = 0) -> list[str]:
    """Labels ≤ a, a–b, ..., > z, as in Figure 2."""
    text = [f"{edge:.{decimals}f}" for edge in edges]
    return ([f"≤ {text[0]} {unit}"] + [f"{a}–{b} {unit}" for a, b in zip(text, text[1:])]
            + [f"> {text[-1]} {unit}"])


def closed_interval_labels(edges: list[float], unit: str) -> list[str]:
    """Labels 0–a, a–b, ..., > z, as in Figure 3."""
    bounds = [0, *edges]
    return [f"{a:g}–{b:g} {unit}" for a, b in zip(bounds, bounds[1:])] + [f"> {edges[-1]:g} {unit}"]


def count_row(keys: dict, members: list[dict]) -> dict:
    """A counts row: the plotted keys, the count, the source papers and the record identifiers."""
    return {**keys, "count": len(members),
            "source_papers": len({m["paper_id"] for m in members}),
            "record_ids": ";".join(record_id(m) for m in members)}


def save_figure(figure, out_dir: Path, name: str) -> None:
    """Save a Matplotlib figure as PNG (300 dpi) and PDF."""
    out_dir.mkdir(parents=True, exist_ok=True)
    figure.savefig(out_dir / f"{name}.png", dpi=300, bbox_inches="tight", metadata={"Software": None})
    figure.savefig(out_dir / f"{name}.pdf", bbox_inches="tight",
                   metadata={"Creator": None, "Producer": None, "CreationDate": None})
