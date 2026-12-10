"""Figure 5. Displayed field coverage.

Percentage of the records linked to a CMP polishing experiment (contains_polish_step true)
in which each category is populated, for (a) precursor and
doping, (b) synthesis conditions, (c) postprocessing and surface modification,
(d) characterization, (e) slurry composition, (f) slurry properties, (g) CMP conditions and
(h) CMP outcomes. Categories are defined in config/coverage_categories.yaml and include
direct fields and derived or combined categories. Numerators and denominators are written next
to the figure.

    python -m analysis.fig5_field_coverage [--samples FILE] [--out DIR]
"""

import argparse
from pathlib import Path

import pandas as pd
import seaborn as sns
import yaml

from analysis.common import load_records, save_figure
from common.config import REPO_ROOT, output_dir
from common.record_views import doping_status, step_operation
from schema.paths import is_populated, populated

import matplotlib.pyplot as plt

CATEGORIES_FILE = REPO_ROOT / "config" / "coverage_categories.yaml"


def condition_holds(record: dict, condition) -> bool:
    """Evaluate one category condition: a field path, a process step, an additive type, or a
    derived category."""
    if isinstance(condition, str):
        return populated(record, condition)
    if condition.get("derived") == "doping_status":
        return doping_status(record) is not None
    if "step" in condition:
        for index, step in enumerate(record.get("process_steps") or []):
            if isinstance(step, dict) and step_operation(record, index) == condition["step"]:
                field = condition.get("field")
                if field is None or populated(step, field):
                    return True
        return False
    if "additive" in condition:
        return any(isinstance(a, dict) and a.get("type") == condition["additive"] and is_populated(a)
                   for a in record.get("additives") or [])
    raise ValueError(f"Unknown coverage condition {condition!r}")


def eligible(records: list[dict]) -> list[dict]:
    """Records linked to a CMP polishing experiment, the denominator of every bar."""
    return [record for record in records if record.get("contains_polish_step") is True]


def coverage(records: list[dict], panels: dict) -> pd.DataFrame:
    """Return one row per category with its numerator, the eligible records and the percentage."""
    records = eligible(records)
    rows = []
    for letter, panel in panels.items():
        for label, conditions in panel["categories"].items():
            hits = sum(1 for r in records if any(condition_holds(r, c) for c in conditions))
            rows.append({"panel": letter, "category": label, "populated": hits,
                         "eligible_records": len(records)})
    table = pd.DataFrame(rows)
    table["percent"] = (100 * table["populated"] / table["eligible_records"]).fillna(0.0).round(2)
    return table


def percent_label(value: float) -> str:
    """85%, or <1% for a small nonzero share."""
    return "<1%" if 0 < value < 1 else f"{value:.0f}%"


def draw(records: list[dict], out_dir: Path) -> None:
    """Draw Figure 5 and write its coverage table."""
    panels = yaml.safe_load(CATEGORIES_FILE.read_text(encoding="utf-8"))
    table = coverage(records, panels)
    figure, axes = plt.subplots(4, 2, figsize=(17, 20))
    for axis, (letter, panel) in zip(axes.flat, panels.items()):
        values = table[table["panel"] == letter].sort_values("percent", ascending=False, kind="stable")
        labels, percents = list(values["category"]), list(values["percent"])
        axis.barh(range(len(values)), percents, color=panel["color"], height=0.62)
        for y, value in enumerate(percents):
            axis.text(value + 1.5, y, percent_label(value), va="center", fontsize=17)
        axis.set_yticks(range(len(values)), labels, fontsize=17)
        axis.invert_yaxis()
        axis.set_xlim(0, 100)
        axis.set_xticks([0, 50, 100])
        axis.tick_params(axis="x", labelsize=17)
        axis.tick_params(axis="y", length=0)
        sns.despine(ax=axis, left=True)
        axis.set_title(f"{letter}   {panel['title']}", loc="left", fontsize=21, fontweight="bold", x=-0.42)
    figure.supxlabel("Displayed coverage (%)", fontsize=19)
    figure.tight_layout(h_pad=2.5, w_pad=4)
    save_figure(figure, out_dir, "figure5_field_coverage")
    plt.close(figure)
    table.to_csv(out_dir / "figure5_coverage.csv", index=False)


def main() -> None:
    parser = argparse.ArgumentParser(description="Figure 5")
    parser.add_argument("--samples", type=Path, default=None, help="samples.json")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    draw(load_records(args.samples or output_dir("structure", "samples.json")),
         args.out or output_dir("figures"))


if __name__ == "__main__":
    main()
