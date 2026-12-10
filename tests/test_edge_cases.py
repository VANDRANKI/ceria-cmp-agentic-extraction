"""Edge cases of value reading, source expressions, corrections, joins and matching."""

import unittest

from analysis.common import RawRecords, synthesis_temperature
from common.config import load_config
from common.record_views import route_temperature
from evaluation.matching import values_match
from structure import expert_corrections as expert
from structure.dataset_format import source_expressions
from structure.expressions import read_value
from structure.key_mapping import map_record
from structure.normalize import Normalizer

FIELDS = load_config()["evaluation"]["fields"]


class ReadingTest(unittest.TestCase):
    def test_null_is_empty_and_leaves_no_entry(self):
        self.assertEqual(read_value(None).rule, "empty")
        _, notes, _ = Normalizer(25.0)({"particle_size": {"value": None, "unit": ""},
                                        "process_steps": [{"process": "calcination",
                                                           "temperature": {"value": None, "unit": ""}}]})
        self.assertEqual(notes, [])

    def test_powers_of_ten_and_dimensions(self):
        self.assertEqual(read_value("2 × 10^5").number, 2e5)
        self.assertEqual(read_value("2 × 10⁵").number, 2e5)
        self.assertEqual(read_value("3 x 10^-2 M").number, 0.03)
        self.assertEqual(read_value("10 × 100 nm").rule, "qualitative")
        self.assertEqual(read_value("20 × 105 nm").rule, "qualitative")

    def test_room_temperature_is_never_converted(self):
        record, notes, _ = Normalizer(25.0)({"process_steps": [{"process": "precipitation",
                                                                "temperature": {"value": "RT", "unit": "K"}}]})
        self.assertEqual(record["process_steps"][0]["temperature"], {"value": 25.0, "unit": "°C"})
        self.assertEqual(notes[0]["kind"], "assumed")


class ExpressionTest(unittest.TestCase):
    def test_method_and_additional_do_not_replace_the_value_wording(self):
        raw = {"characterization": {"morphology": {"particle_size": [
            {"value": "20-40", "unit": "nm", "method": "TEM"},
            {"value": "0.12", "unit": "um", "method": "DLS"}]}}}
        mapped, sidecar, _ = map_record(raw)
        record, notes, _ = Normalizer(25.0)(mapped)
        entry = source_expressions(sidecar + notes)["particle_size"]
        self.assertEqual(record["particle_size"], {"value": 30.0, "unit": "nm"})
        self.assertEqual(entry["original"], "20-40 nm")
        self.assertEqual(entry["kind"], "midpoint+method_as_reported+additional")
        self.assertIn("method as reported: TEM", entry["note"])
        self.assertIn("0.12", entry["note"])


class CorrectionReadingTest(unittest.TestCase):
    def correct(self, path, value, unit=""):
        record = {"process_steps": [{"process": "calcination"}]}
        sidecar = []
        expert.apply(record, [{"record_id": "r", "path": path, "value": value, "unit": unit,
                               "note": "checked"}], sidecar)
        return record, sidecar[0]

    def test_room_temperature_correction_is_assumed(self):
        record, entry = self.correct("process_steps[0].temperature", "RT")
        self.assertEqual(record["process_steps"][0]["temperature"], {"value": 25.0, "unit": "°C"})
        self.assertEqual(entry["kind"], "assumed+annotated")
        stored = {**record, "synthesis_method": "calcination",
                  "source_expressions": source_expressions([entry])}
        self.assertIsNone(route_temperature(stored, "calcination"))

    def test_range_and_bound_corrections(self):
        record, entry = self.correct("particle_size", "20-40", "nm")
        self.assertEqual((record["particle_size"], entry["kind"]),
                         ({"value": 30.0, "unit": "nm"}, "midpoint+annotated"))
        _, entry = self.correct("particle_size", "<5", "nm")
        self.assertEqual(entry["kind"], "bound+annotated")


class JoinTest(unittest.TestCase):
    def test_sample_id_shared_by_two_papers_is_not_joined(self):
        loose = [{"sample_id": "S1", "abrasive_synthesis": {"synthesis_temperature": "100 °C"}}]
        samples = [{"paper_id": "A", "sample_id": "S1"}, {"paper_id": "B", "sample_id": "S1"}]
        self.assertIsNone(RawRecords(loose, samples).find(samples[1]))
        self.assertIsNotNone(RawRecords(loose, samples[:1]).find(samples[0]))

    def test_corrected_temperature_comes_from_the_sample(self):
        sample = {"paper_id": "p", "sample_id": "a", "synthesis_method": "precipitation",
                  "process_steps": [{"process": "precipitation", "temperature": {"value": 80.0, "unit": "°C"}}],
                  "source_expressions": {"process_steps[0].temperature": {"original": "60 °C",
                                                                          "kind": "annotated"}}}
        raw = {"abrasive_synthesis": {"synthesis_temperature": "60 °C"}}
        self.assertEqual(synthesis_temperature(sample, raw), 80.0)


class UnitMatchTest(unittest.TestCase):
    def test_blank_reference_unit(self):
        spec = FIELDS["downforce"]
        self.assertTrue(values_match("downforce", spec, {"value": 3.0, "unit": "psi"}, "3", ""))
        self.assertTrue(values_match("downforce", spec, {"value": 3.0, "unit": "psi"}, "20.7", "kPa"))


if __name__ == "__main__":
    unittest.main()
