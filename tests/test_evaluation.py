"""Annotation support (Table 2), development matching and the other evaluations."""

import unittest

from common.config import REPO_ROOT, load_config
from common.io import read_csv, read_json
from evaluation.annotation_support import support
from evaluation.development_matching import score
from evaluation.matching import values_match
from evaluation.sample_counts import compare
from evaluation.screening_eval import binary_scores

SETTINGS = load_config()["evaluation"]
FIELDS = SETTINGS["fields"]
EXAMPLE = REPO_ROOT / "examples" / "constructed"


def annotation(sample, field, value, unit="", temperature="60 °C"):
    return {"paper_id": "p", "reference_sample": sample, "precursor_chemical": "Ce(NO3)3·6H2O",
            "molar_ratio": "1:3", "synthesis_temperature": temperature, "field": field,
            "value": value, "unit": unit}


def record(record_id, size, temperature=60.0):
    return {"record_id": record_id, "paper_id": "p", "precursor_chemical": "Ce(NO3)3·6H2O",
            "molar_ratio": "1:3", "synthesis_method": "precipitation",
            "process_steps": [{"process": "precipitation", "temperature": {"value": temperature, "unit": "°C"}}],
            "particle_size": size}


class MatchTest(unittest.TestCase):
    def test_tolerances(self):
        spec = FIELDS["particle_size"]
        self.assertTrue(values_match("particle_size", spec, {"value": 110.0, "unit": "nm"}, "100", "nm"))
        self.assertFalse(values_match("particle_size", spec, {"value": 110.5, "unit": "nm"}, "100", "nm"))
        self.assertTrue(values_match("particle_size", spec, {"value": 250.0, "unit": "nm"}, "0.25", "µm"))
        spec = FIELDS["reaction_temperature"]
        self.assertTrue(values_match("reaction_temperature", spec, {"value": 60.0, "unit": "°C"}, "333.15", "K"))
        self.assertTrue(values_match("reaction_temperature", spec, {"value": 63.0, "unit": "°C"}, "60", "°C"))
        self.assertFalse(values_match("reaction_temperature", spec, {"value": 63.1, "unit": "°C"}, "60", "°C"))
        self.assertTrue(values_match("reaction_temperature", spec, {"value": 0.0, "unit": "°C"}, "0", "°C"))
        self.assertFalse(values_match("reaction_temperature", spec, {"value": 0.1, "unit": "°C"}, "0", "°C"))
        self.assertFalse(values_match("downforce", FIELDS["downforce"], {"value": 4.0, "unit": "psi"}, "4", "kPa"))
        self.assertTrue(values_match("downforce", FIELDS["downforce"], {"value": 4.0, "unit": "psi"}, "27.6", "kPa"))
        self.assertFalse(values_match("downforce", FIELDS["downforce"], {"value": 4.0, "unit": "N"}, "4", "kPa"))
        self.assertTrue(values_match("material_removal_rate", FIELDS["material_removal_rate"],
                                     {"value": 300.0, "unit": "nm/min"}, "3000", "Å/min"))
        self.assertTrue(values_match("reaction_temperature", spec, {"value": -10.4, "unit": "°C"}, "-10", "°C"))

    def test_exact_fields(self):
        self.assertTrue(values_match("precursor_identity", FIELDS["precursor_identity"],
                                     "Ce(NO3)3·6H2O", "cerium(III) nitrate hexahydrate", ""))
        self.assertFalse(values_match("precursor_identity", FIELDS["precursor_identity"],
                                      "Ce(NO3)3", "Ce(NO3)3·6H2O", ""))
        self.assertTrue(values_match("synthesis_method", FIELDS["synthesis_method"],
                                     "coprecipitation", "co-precipitation", ""))
        self.assertFalse(values_match("defect_count", FIELDS["defect_count"], 11, "12", ""))


class AnnotationSupportTest(unittest.TestCase):
    def test_table_2_counts(self):
        rows = [annotation("A", "particle_size", "105", "nm"), annotation("B", "particle_size", "", ""),
                annotation("A", "crystallite_size", "8", "nm"), annotation("A", "not_a_field", "1", "")]
        table = {row["field"]: row["reference_instances"] for row in support(rows, FIELDS)}
        self.assertEqual(list(table), list(FIELDS))
        self.assertEqual((table["particle_size"], table["crystallite_size"], table["defect_count"]), (1, 1, 0))


class DevelopmentMatchingTest(unittest.TestCase):
    def test_counting_rules(self):
        settings = SETTINGS
        records = [record("r1", {"value": 100.0, "unit": "nm"}),
                   record("r2", {"value": 300.0, "unit": "nm"}, temperature=80.0),
                   record("r3", None, temperature=25.0),
                   record("r4", {"value": 50.0, "unit": "nm"}, temperature=200.0)]
        rows = [annotation("A", "particle_size", "105", "nm"),
                annotation("B", "particle_size", "200", "nm", "80 °C"),
                annotation("C", "particle_size", "40", "nm", "RT"),
                annotation("D", "particle_size", "70", "nm", "150 °C")]
        table, outcomes = score(records, rows, settings)
        size = next(row for row in table if row["field"] == "particle_size")
        # A: TP. B: FP and FN. C: FN (missing). D: unmatched reference, FN. r4: unmatched record, FP.
        self.assertEqual((size["TP"], size["FP"], size["FN"]), (1, 2, 3))
        self.assertEqual(size["f1"], round(2 / (2 + 2 + 3), 2))
        self.assertEqual(size["reference_instances"], 4)

    def test_no_mean_over_fields(self):
        table, _ = score([record("r1", {"value": 100.0, "unit": "nm"})],
                         [annotation("A", "particle_size", "100", "nm")], SETTINGS)
        self.assertEqual([row["field"] for row in table], list(FIELDS))
        self.assertEqual(next(row for row in table if row["field"] == "defect_count")["f1"], "NA")

    def test_constructed_example(self):
        table, outcomes = score(read_json(EXAMPLE / "expected_samples.json"),
                                read_csv(EXAMPLE / "reference_annotations.csv"), SETTINGS)
        self.assertEqual({o["outcome"] for o in outcomes}, {"TP"})
        self.assertEqual({row["f1"] for row in table if row["reference_instances"]}, {1.0})


class OtherEvaluationTest(unittest.TestCase):
    def test_binary_scores(self):
        result = binary_scores([(True, True), (True, False), (False, True), (False, False)])
        self.assertEqual((result["TP"], result["FP"], result["FN"], result["TN"]), (1, 1, 1, 1))
        self.assertEqual(result["f1"], 0.5)

    def test_sample_counts(self):
        rows = compare({"p": 3, "q": 2}, [{"paper_id": "p", "reference_sample": "a"},
                                          {"paper_id": "p", "reference_sample": "b"},
                                          {"paper_id": "q", "reference_sample": "c"},
                                          {"paper_id": "q", "reference_sample": "d"}])
        self.assertEqual([r["comparison"] for r in rows[:-1]], ["more", "equal"])
        self.assertEqual(rows[-1]["difference"], 1)


if __name__ == "__main__":
    unittest.main()
