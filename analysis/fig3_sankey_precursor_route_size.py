"""Figure 3. Host precursor and synthesis route with particle size and crystallite size.

Sankey diagrams of the records assigned to calcination or hydrothermal synthesis with a
carbonate, nitrate or chloride host precursor. Band width is the count along each
precursor–route–size path, so the links from a route to a size interval keep the colour of
their precursor. Particle size uses 80 nm intervals (a) and crystallite size 10 nm intervals
(b). The two panels use separate subsets and are not paired measurements.

    python -m analysis.fig3_sankey_precursor_route_size [--samples FILE] [--out DIR] [--static]

The diagram is written as HTML. With --static it is also written as PNG and PDF, which needs
the kaleido package (pip install kaleido).
"""

import argparse
from pathlib import Path

import plotly.graph_objects as go

from analysis.common import (HOST_GROUP_LABELS, closed_interval_labels, count_row, host_group,
                             interval, load_records, quantity_value)
from common.config import output_dir
from common.io import write_csv

PRECURSORS = {"carbonate": "#56B4E9", "nitrate": "#009E73", "chloride": "#E69F00"}
ROUTES = {"calcination": ("Calcination", "#F47C7C"), "hydrothermal": ("Hydrothermal", "#F5A6F0")}
SIZE_NODE = "#A9A9A9"
LINK_ALPHA = 0.55
PANELS = [("a", "particle_size", [80, 160, 240, 320, 400], "Particle size"),
          ("b", "crystallite_size", [10, 20, 30, 40, 50], "Crystallite size")]


def _rgba(hex_color: str, alpha: float) -> str:
    red, green, blue = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return f"rgba({red},{green},{blue},{alpha})"


def paths(records: list[dict], field: str, edges: list[float]) -> dict[tuple, list[dict]]:
    """Return the records on each (precursor, route, size interval) path."""
    labels = closed_interval_labels(edges, "nm")
    result: dict[tuple, list[dict]] = {}
    for record in records:
        group, route = host_group(record), record.get("synthesis_method")
        size = quantity_value(record.get(field), "nm")
        if group in PRECURSORS and route in ROUTES and size is not None:
            result.setdefault((group, route, labels[interval(size, edges)]), []).append(record)
    return result


def _column_positions(totals: list[int], gap: float = 0.03) -> list[float]:
    """Vertical node centres for one column, stacked top to bottom in the given order."""
    room = 1 - gap * (len(totals) - 1)
    whole = sum(totals) or 1
    centres, top = [], 0.0
    for total in totals:
        height = room * total / whole
        centres.append(min(max(top + height / 2, 0.001), 0.999))
        top += height + gap
    return centres


def sankey(flows: dict[tuple, list[dict]], edges: list[float], domain_y: list[float]) -> go.Sankey:
    """Build one Sankey trace from precursor–route–size flows."""
    sizes = closed_interval_labels(edges, "nm")
    groups = [g for g in PRECURSORS if any(k[0] == g for k in flows)]
    routes = [r for r in ROUTES if any(k[1] == r for k in flows)]
    used_sizes = [s for s in sizes if any(k[2] == s for k in flows)]
    nodes = ([HOST_GROUP_LABELS[g] for g in groups] + [ROUTES[r][0] for r in routes] + used_sizes)
    colors = [PRECURSORS[g] for g in groups] + [ROUTES[r][1] for r in routes] + [SIZE_NODE] * len(used_sizes)
    index = {name: i for i, name in enumerate([*groups, *routes, *used_sizes])}

    source, target, value, color = [], [], [], []
    for group in groups:
        for route in routes:
            total = sum(len(v) for (g, r, _), v in flows.items() if g == group and r == route)
            if total:
                source.append(index[group]); target.append(index[route])
                value.append(total); color.append(_rgba(PRECURSORS[group], LINK_ALPHA))
    for (group, route, size), members in flows.items():
        source.append(index[route]); target.append(index[size])
        value.append(len(members)); color.append(_rgba(PRECURSORS[group], LINK_ALPHA))

    # Fixed positions keep the published order: precursors, routes and size intervals top down.
    columns = [(groups, 0, 0.001), (routes, 1, 0.5), (used_sizes, 2, 0.999)]
    x, y = [0.0] * len(nodes), [0.0] * len(nodes)
    for members, position, column_x in columns:
        totals = [sum(len(v) for k, v in flows.items() if k[position] == m) for m in members]
        for member, centre in zip(members, _column_positions(totals)):
            x[index[member]], y[index[member]] = column_x, centre

    return go.Sankey(
        domain={"x": [0.0, 0.94], "y": domain_y}, arrangement="fixed",
        node={"label": [f"<b>{n}</b>" for n in nodes], "color": colors, "pad": 18, "thickness": 14,
              "line": {"color": "#333333", "width": 0.6}, "x": x, "y": y},
        link={"source": source, "target": target, "value": value, "color": color})


def draw(records: list[dict], out_dir: Path, static: bool = False) -> None:
    """Draw Figure 3 as HTML, and also as PNG and PDF when static is True."""
    figure = go.Figure()
    rows = []
    domains = {"a": [0.53, 1.0], "b": [0.0, 0.47]}
    for letter, field, edges, title in PANELS:
        flows = paths(records, field, edges)
        for (group, route, size), members in sorted(flows.items()):
            rows.append(count_row({"panel": letter, "precursor": HOST_GROUP_LABELS[group],
                                   "route": route, "size_interval": size}, members))
        if flows:
            figure.add_trace(sankey(flows, edges, domains[letter]))
        middle = sum(domains[letter]) / 2
        figure.add_annotation(text=f"<b>{letter}</b>", x=-0.02, y=domains[letter][1] + 0.02,
                              xref="paper", yref="paper", showarrow=False,
                              font={"size": 34, "family": "Arial"})
        figure.add_annotation(text=f"<b>{title}</b>", x=0.985, y=middle, xref="paper", yref="paper",
                              textangle=-90, showarrow=False, font={"size": 30})
    figure.update_layout(width=1200, height=1400, margin={"l": 40, "r": 20, "t": 40, "b": 20},
                         font={"family": "Times New Roman", "size": 20, "color": "black"},
                         paper_bgcolor="white")

    out_dir.mkdir(parents=True, exist_ok=True)
    write_csv(out_dir / "figure3_counts.csv", rows)
    figure.write_html(out_dir / "figure3_sankey_precursor_route_size.html", include_plotlyjs="cdn")
    if static:
        figure.write_image(out_dir / "figure3_sankey_precursor_route_size.png", scale=2)
        figure.write_image(out_dir / "figure3_sankey_precursor_route_size.pdf")


def main() -> None:
    parser = argparse.ArgumentParser(description="Figure 3")
    parser.add_argument("--samples", type=Path, default=None, help="samples.json")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--static", action="store_true", help="also write PNG and PDF (needs kaleido)")
    args = parser.parse_args()
    draw(load_records(args.samples or output_dir("structure", "samples.json")),
         args.out or output_dir("figures"), args.static)


if __name__ == "__main__":
    main()
