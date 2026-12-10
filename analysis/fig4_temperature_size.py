"""Figure 4. Recorded process temperature and size by synthesis route.

Temperature against (a) hydrothermal particle size, (b) calcination particle size,
(c) hydrothermal crystallite size and (d) calcination crystallite size, in °C and nm. Each
point is one temperature–size combination; its marker size shows whether fewer than 5,
5 to 14, or at least 15 records share it. The temperature is that of the route's own step:
hydrothermal, solvothermal or autoclave treatment, or calcination, never a washing or drying
step and never the 25 °C assumed for room temperature (common/record_views.py).

    python -m analysis.fig4_temperature_size [--samples FILE] [--out DIR]
"""

import argparse
from pathlib import Path

import pandas as pd

from analysis.common import SERIF, count_row, load_records, quantity_value, save_figure
from common.config import output_dir
from common.record_views import route_temperature
from common.io import write_csv

import matplotlib.pyplot as plt
from matplotlib.ticker import MultipleLocator

ROUTES = {"hydrothermal": ("Hydrothermal Synthesis", "#2271B4", "#1B4F8A", 400, 100),
          "calcination": ("Calcination Synthesis", "#E5560E", "#9C3D0F", 1000, 200)}
SIZES = {"particle_size": ("Particle Size (nm)", 500), "crystallite_size": ("Crystallite Size (nm)", 50)}
MARKERS = [(5, "n < 5", 70), (15, "5 ≤ n < 15", 260), (None, "n ≥ 15", 560)]
PANELS = [("a", "hydrothermal", "particle_size"), ("b", "calcination", "particle_size"),
          ("c", "hydrothermal", "crystallite_size"), ("d", "calcination", "crystallite_size")]


def marker_size(count: int) -> float:
    """Marker area for the number of records sharing a combination."""
    for limit, _, area in MARKERS:
        if limit is None or count < limit:
            return area
    return MARKERS[-1][2]


def combinations(records: list[dict], route: str, field: str) -> dict[tuple, list[dict]]:
    """Return the records behind each (temperature, size) combination of a route."""
    rows = [{"temperature": route_temperature(r, route), "size": quantity_value(r.get(field), "nm"),
             "record": r} for r in records if r.get("synthesis_method") == route]
    table = pd.DataFrame(rows, columns=["temperature", "size", "record"]).dropna()
    return {key: list(group["record"]) for key, group in table.groupby(["temperature", "size"], sort=True)}


def draw(records: list[dict], out_dir: Path) -> None:
    """Draw Figure 4 and write its combination counts."""
    figure, axes = plt.subplots(2, 2, figsize=(20, 16.5))
    rows = []
    for axis, (letter, route, field) in zip(axes.flat, PANELS):
        title, face, edge, x_limit, x_step = ROUTES[route]
        label, y_limit = SIZES[field]
        points = combinations(records, route, field)
        for (temperature, size), members in sorted(points.items()):
            rows.append(count_row({"panel": letter, "route": route, "field": field,
                                   "temperature_c": temperature, "size_nm": size}, members))
        if points:
            xs, ys = zip(*points)
            axis.scatter(xs, ys, s=[marker_size(len(m)) for m in points.values()], c=face, alpha=0.65,
                         edgecolors=edge, linewidths=1.2, zorder=3)
        for limit, text, area in MARKERS:
            axis.scatter([], [], s=area, c=face, alpha=0.65, edgecolors=edge, label=text)
        legend = axis.legend(title="records", loc="upper right" if route == "hydrothermal" else "upper left",
                             fontsize=15, title_fontsize=15, labelspacing=1.1, borderpad=1.0,
                             prop={"weight": "bold", "size": 15})
        legend.get_title().set_fontweight("bold")
        axis.set_xlim(0, max(x_limit, max((t for t, _ in points), default=0) * 1.05))
        axis.set_ylim(0, max(y_limit, max((s for _, s in points), default=0) * 1.05))
        axis.xaxis.set_major_locator(MultipleLocator(x_step))
        axis.set_xlabel("Temperature (°C)", fontsize=30, fontweight="bold", family=SERIF)
        axis.set_ylabel(label, fontsize=30, fontweight="bold", family=SERIF)
        axis.tick_params(labelsize=18, width=1.5)
        for tick in axis.get_xticklabels() + axis.get_yticklabels():
            tick.set_fontweight("bold")
        if field == "particle_size":
            axis.set_title(title, fontsize=32, fontweight="bold", family=SERIF)
        axis.text(-0.12, 1.02, letter, transform=axis.transAxes, fontsize=22, fontweight="bold")
    figure.tight_layout(h_pad=3)
    save_figure(figure, out_dir, "figure4_temperature_size")
    plt.close(figure)
    write_csv(out_dir / "figure4_counts.csv", rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Figure 4")
    parser.add_argument("--samples", type=Path, default=None, help="samples.json")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    draw(load_records(args.samples or output_dir("structure", "samples.json")),
         args.out or output_dir("figures"))


if __name__ == "__main__":
    main()
