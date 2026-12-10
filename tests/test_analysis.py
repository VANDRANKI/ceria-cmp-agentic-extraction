"""Figure inputs: the raw synthesis conditions of Figure 2 and the eligible population of Figure 5."""

import unittest

import yaml

from analysis.common import RawRecords, synthesis_temperature, synthesis_time
from analysis.fig2_precursor_distributions import panel_counts
from analysis.fig5_field_coverage import CATEGORIES_FILE, coverage

NITRATE = "Ce(NO3)3·6H2O"


def sample(sample_id, paper_id="p", **fields):
    return {"record_id": f"{paper_id}/{sample_id}", "paper_id": paper_id, "sample_id": sample_id,
            "precursor_chemical": NITRATE, **fields}


def raw(sample_id, temperature, time, paper_id="p"):
    return {"paper_id": paper_id, "sample_id": sample_id,
            "record": {"abrasive_synthesis": {"synthesis_temperature": temperature,
                                              "reaction_time": time}}}


class Figure2Test(unittest.TestCase):
    """Panels b and c read the raw synthesis temperature and reaction time."""

    def test_room_temperature_is_25_c(self):
        entries = RawRecords([raw("a", {"value": "RT", "unit": ""}, {"value": "90", "unit": "min"})])
        record = sample("a")
        self.assertEqual(synthesis_temperature(record, entries.find(record)), 25.0)
        self.assertEqual(synthesis_time(record, entries.find(record)), 1.5)

    def test_units_are_converted(self):
        entries = RawRecords([raw("a", {"value": "353.15", "unit": "K"}, "2 h")])
        record = sample("a")
        self.assertAlmostEqual(synthesis_temperature(record, entries.find(record)), 80.0)
        self.assertEqual(synthesis_time(record, entries.find(record)), 2.0)

    def test_raw_values_take_precedence_over_steps(self):
        step = {"process": "precipitation", "temperature": {"value": 500.0, "unit": "°C"}}
        records = [sample("a", process_steps=[step])]
        counts = panel_counts(records, [raw("a", {"value": "RT", "unit": ""}, None)])
        self.assertEqual([key[1] for key in counts["b"]], ["≤ 200 °C"])
        self.assertEqual(counts["c"], {})
        self.assertEqual([key[1] for key in panel_counts(records)["b"]], ["400–600 °C"])

    def test_join_uses_the_paper_and_the_sample(self):
        entries = RawRecords([raw("a", "100 °C", None, "p"), raw("a", "700 °C", None, "q")])
        self.assertEqual(synthesis_temperature(sample("a", "q"), entries.find(sample("a", "q"))), 700.0)

    def test_sample_id_alone_must_be_unique(self):
        loose = [{"sample_id": "a", "abrasive_synthesis": {"synthesis_temperature": "100 °C"}},
                 {"sample_id": "a", "abrasive_synthesis": {"synthesis_temperature": "700 °C"}},
                 {"sample_id": "b", "abrasive_synthesis": {"synthesis_temperature": "300 °C"}}]
        entries = RawRecords(loose)
        self.assertIsNone(entries.find(sample("a")))
        self.assertEqual(synthesis_temperature(sample("b"), entries.find(sample("b"))), 300.0)


class Figure5Test(unittest.TestCase):
    """The denominator is the records linked to a CMP polishing experiment."""

    def test_eligible_population(self):
        panels = yaml.safe_load(CATEGORIES_FILE.read_text(encoding="utf-8"))
        records = [sample("a", contains_polish_step=True, dopant_element="Sm"),
                   sample("b", contains_polish_step=True, morphology="pure CeO2 spheres"),
                   sample("c", contains_polish_step=True),
                   sample("d", contains_polish_step=False, dopant_element="La")]
        table = coverage(records, panels).set_index("category")
        self.assertEqual(table.loc["Doping status", "eligible_records"], 3)
        self.assertEqual(table.loc["Doping status", "populated"], 2)
        self.assertEqual(table.loc["Dopant element", "populated"], 1)

    def test_drying_bar_counts_drying_steps(self):
        panels = yaml.safe_load(CATEGORIES_FILE.read_text(encoding="utf-8"))
        step = {"process": "drying", "temperature": {"value": 80.0, "unit": "°C"}}
        records = [sample("a", contains_polish_step=True, process_steps=[step]),
                   sample("b", contains_polish_step=True)]
        table = coverage(records, panels).set_index("category")
        self.assertEqual(table.loc["Drying temperature/time", "populated"], 1)
        self.assertEqual(table.loc["Drying method", "populated"], 0)


if __name__ == "__main__":
    unittest.main()
