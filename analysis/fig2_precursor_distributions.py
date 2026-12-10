"""Figure 2. Precursor distributions.

Host precursor counts for (a) synthesis route, (b) recorded process temperature, (c) process
time, (d) particle size, (e) crystallite size and (f) process operation. Panels a to e count
sample records that contain a listed host precursor and the panel's variable; panel f counts
process operations, several of which can belong to one preparation. Panels b and c read the
synthesis temperature and reaction time of the raw record (analysis/common.py).

    python -m analysis.fig2_precursor_distributions [--samples FILE] [--raw FILE] [--out DIR]
"""

import argparse
from pathlib import Path

from analysis.common import (HOST_GROUP_LABELS, RawRecords, count_row, host_group, interval,
                             load_records, open_interval_labels, quantity_value, save_figure,
                             synthesis_temperature, synthesis_time)
from common.config import output_dir
from common.record_views import step_operation
from common.io import write_csv

import matplotlib.pyplot as plt
import seaborn as sns
from matplotlib.patches import FancyBboxPatch

COLORS = ["#D55E00", "#56B4E9", "#009E73", "#E6C229"]
FRAME = "#1A2A3A"
GROUPS = list(HOST_GROUP_LABELS)


def _route(record: dict, raw: dict | None) -> int | None:
    method = record.get("synthesis_method")
    if not method:
        return None
    return {"calcination": 0, "hydrothermal": 1}.get(method, 2)


def _binned(getter, edges):
    def category(record, raw):
        value = getter(record, raw)
        return None if value is None else interval(value, edges)
    return category


def _operations(record: dict) -> list[int]:
    order = {"calcination": 0, "hydrothermal": 1, "precipitation": 2}
    operations = [step_operation(record, i) for i in range(len(record.get("process_steps") or []))]
    return [order.get(operation, 3) for operation in operations if operation]


PANELS = [
    ("a", "Synthesis Method", ["calcination", "hydrothermal", "Other"], _route),
    ("b", "Process Temperature Range", open_interval_labels([200, 400, 600], "°C"),
     _binned(synthesis_temperature, [200, 400, 600])),
    ("c", "Process Time Value Range", open_interval_labels([2, 3, 6], "h", 1),
     _binned(synthesis_time, [2, 3, 6])),
    ("d", "Particle Size Value Range", ["≤ 40.0 nm", "40–80 nm", "80–120 nm", "> 120 nm"],
     _binned(lambda r, _: quantity_value(r.get("particle_size"), "nm"), [40, 80, 120])),
    ("e", "Crystallite Size Value Range", open_interval_labels([10, 20, 30], "nm"),
     _binned(lambda r, _: quantity_value(r.get("crystallite_size"), "nm"), [10, 20, 30])),
    ("f", "Process Step", ["calcination", "hydrothermal", "precipitation", "Other"], None),
]


def panel_counts(records: list[dict], raw_records: list[dict] | None = None) -> dict[str, dict[tuple, list[dict]]]:
    """Return, per panel, the records behind each (host group, category) bar segment."""
    raw = RawRecords(raw_records, records)
    result = {}
    for letter, _, labels, category in PANELS:
        cells: dict[tuple, list[dict]] = {}
        for record in records:
            group = host_group(record)
            if group is None:
                continue
            found = _operations(record) if letter == "f" else [category(record, raw.find(record))]
            for index in found:
                if index is not None:
                    cells.setdefault((group, labels[index]), []).append(record)
        result[letter] = cells
    return result


def draw(records: list[dict], out_dir: Path, raw_records: list[dict] | None = None) -> None:
    """Draw Figure 2 and write its counts."""
    counts = panel_counts(records, raw_records)
    figure = plt.figure(figsize=(20, 10.5))
    positions = {"a": (0.06, 0.58), "b": (0.38, 0.58), "c": (0.70, 0.58),
                 "d": (0.06, 0.11), "e": (0.38, 0.11), "f": (0.70, 0.11)}
    longest = max([1] + [sum(len(v) for (g, _), v in cells.items() if g == group)
                         for cells in counts.values() for group in GROUPS])
    limit = max(1000, -(-longest // 200) * 200)
    rows = []
    for letter, title, labels, _ in PANELS:
        x, y = positions[letter]
        axis = figure.add_axes([x + 0.045, y, 0.215, 0.32])
        left = [0] * len(GROUPS)
        for index, label in enumerate(labels):
            widths = [len(counts[letter].get((group, label), [])) for group in GROUPS]
            axis.barh(range(len(GROUPS)), widths, left=left, color=COLORS[index], height=0.6, label=label)
            left = [a + b for a, b in zip(left, widths)]
            for group in GROUPS:
                members = counts[letter].get((group, label), [])
                if members:
                    rows.append(count_row({"panel": letter, "precursor": HOST_GROUP_LABELS[group],
                                           "category": label}, members))
        axis.set_yticks(range(len(GROUPS)), [HOST_GROUP_LABELS[g] for g in GROUPS], fontweight="bold",
                        fontsize=13)
        axis.invert_yaxis()
        axis.set_xlim(0, limit)
        axis.set_xlabel("Number of Samples", fontsize=14)
        axis.set_title(title, fontsize=15, fontweight="bold")
        axis.tick_params(labelsize=12)
        sns.despine(ax=axis)
        axis.legend(loc="lower right", fontsize=13, frameon=True)
        figure.text(x + 0.005, y + 0.325, letter, fontsize=17, fontweight="bold")

    frames = [((0.01, 0.53), 0.975, 0.42, "Synthesis Parameters"),
              ((0.01, 0.06), 0.645, 0.42, "Physical Properties"),
              ((0.675, 0.06), 0.31, 0.42, "Process Workflow")]
    for (x, y), width, height, label in frames:
        figure.patches.append(FancyBboxPatch((x, y), width, height, boxstyle="round,pad=0,rounding_size=0.012",
                                             transform=figure.transFigure, fill=False,
                                             edgecolor=FRAME, linewidth=2))
        top = y + height + 0.03 if label == "Synthesis Parameters" else y - 0.035
        figure.text(x + width / 2, top, label, ha="center", va="center", fontsize=22, fontweight="bold",
                    bbox={"facecolor": "white", "edgecolor": "none", "pad": 4})
        figure.add_artist(plt.Line2D([x, x + width], [top, top], color="black", linewidth=1.5, zorder=0))
        for end, marker in ((x, "<"), (x + width, ">")):
            figure.add_artist(plt.Line2D([end], [top], marker=marker, color="black", markersize=9))

    save_figure(figure, out_dir, "figure2_precursor_distributions")
    plt.close(figure)
    write_csv(out_dir / "figure2_counts.csv", rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Figure 2")
    parser.add_argument("--samples", type=Path, default=None, help="samples.json")
    parser.add_argument("--raw", type=Path, default=None, help="raw/raw_records.json")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    raw = args.raw or output_dir("structure", "raw", "raw_records.json")
    draw(load_records(args.samples or output_dir("structure", "samples.json")),
         args.out or output_dir("figures"), load_records(raw) if raw.is_file() else None)


if __name__ == "__main__":
    main()
