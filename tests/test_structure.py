"""Structure stage: units, chemicals, checks, corrections and the dataset format."""

import unittest

from common.config import REPO_ROOT, load_config
from common.io import read_json
from common.record_views import doping_status, reaction_temperature, route_temperature
from schema.dataset_check import check_file
from schema.models import load_inventory
from schema.paths import scientific_paths
from structure.dataset_format import (SAMPLE_KEYS, join_kinds, paper_entry, sample_entry,
                                      source_expressions)
from extract.replay import ReplayClient
from extract.run import extract_paper
from structure import expert_corrections as expert
from structure.chemicals import canonicalize, implausible_cerium, molar_mass
from structure.completeness_filter import apply
from structure.expressions import read_value
from structure.key_mapping import map_record
from structure.normalize import Normalizer
from structure.run import structure_documents
from structure.units import canonical_unit, convert
from structure.validation import batch_checks, field_checks, record_checks

SETTINGS = load_config()["structure"]
EXAMPLE = REPO_ROOT / "examples" / "constructed"

# A stored record from the dataset, sample Ce3+_1:1_RT, before correction.
STORED_RECORD = {
    "sample_id": "Ce3+_1:1_RT",
    "abrasive_synthesis": {
        "synthesis_route": "precipitation",
        "precursor_chemical": "Ce(NO₃)₃·6H₂O",
        "precursor_concentration": {"value": "0.1", "unit": "M"},
        "precipitant_type": "NH₄OH",
        "molar_ratio": "Ce:OH⁻ 1:1",
        "synthesis_temperature": {"value": "RT", "unit": ""},
        "reaction_time": {"value": "12", "unit": "h"},
    },
    "characterization": {
        "morphology": {"particle_size": [{"method": "TEM", "value": "6.8", "unit": "nm"}],
                       "shape": "single crystals"},
        "crystallite_size": {"value": "6.8", "unit": "nm"},
    },
}


class UnitTest(unittest.TestCase):
    def test_table_s7(self):
        self.assertAlmostEqual(convert("temperature", 333.15, "K"), 60.0)
        self.assertAlmostEqual(convert("temperature", 212, "°F"), 100.0)
        self.assertAlmostEqual(convert("time", 90, "min"), 1.5)
        self.assertAlmostEqual(convert("time", 7200, "s"), 2.0)
        self.assertAlmostEqual(convert("time", 2, "day"), 48.0)
        self.assertAlmostEqual(convert("concentration", 500, "mM"), 0.5)
        self.assertAlmostEqual(convert("concentration", 2e5, "µM"), 0.2)
        self.assertAlmostEqual(convert("concentration", 43.4222, "g/L", 434.222), 0.1)
        self.assertIsNone(convert("concentration", 10, "g/L", None))
        self.assertIsNone(convert("concentration", 5, "wt%"))
        self.assertAlmostEqual(convert("size", 0.25, "µm"), 250.0)
        self.assertAlmostEqual(convert("size", 68, "Å"), 6.8)
        self.assertAlmostEqual(convert("size", 1e-3, "mm"), 1000.0)

    def test_unit_spellings(self):
        self.assertEqual(canonical_unit("℃"), "°C")
        self.assertEqual(canonical_unit("mS cm⁻¹"), "mS/cm")
        self.assertEqual(canonical_unit("μm"), "µm")
        self.assertEqual(canonical_unit("mM"), "mM")
        self.assertEqual(canonical_unit("mm"), "mm")
        self.assertIsNone(canonical_unit("furlong"))

    def test_expressions(self):
        self.assertEqual((read_value("RT", temperature=True).number, read_value("RT", True).rule),
                         (25.0, "room_temperature"))
        self.assertEqual(read_value("20–40").number, 30.0)
        self.assertEqual(read_value("−28").number, -28.0)
        self.assertEqual((read_value("<1.5").number, read_value("<1.5").rule), (1.5, "inequality"))
        self.assertEqual(read_value("overnight").rule, "qualitative")
        self.assertIsNone(read_value("RT").number)


class ChemicalTest(unittest.TestCase):
    def test_table_s6(self):
        self.assertEqual(canonicalize("Ce(NO₃)₃·6H₂O")["canonical"], "Ce(NO₃)₃·6H₂O")
        self.assertEqual(canonicalize("Ce(NO3)3.6H2O")["canonical"], "Ce(NO₃)₃·6H₂O")
        self.assertEqual(canonicalize("Ce(NO3)3")["canonical"], "Ce(NO₃)₃")
        self.assertEqual(canonicalize("trivalent cerium nitrate")["canonical"],
                         "Cerium(III) nitrate, hydration unspecified")
        self.assertEqual(canonicalize("Ce2(CO3)3")["canonical"], "Ce₂(CO₃)₃")
        self.assertEqual(canonicalize("ceric ammonium nitrate")["canonical"], "(NH₄)₂Ce(NO₃)₆")
        self.assertEqual(canonicalize("cerium salt")["canonical"], "cerium salt, unspecified")

    def test_oxidation_state(self):
        for formula in ("Ce(NO3)5·6H2O", "Ce(NO3)2·6H2O", "CeCl2·7H2O"):
            self.assertIsNotNone(implausible_cerium(formula))
        for formula in ("Ce(NO3)3·6H2O", "(NH4)2Ce(NO3)6", "Ce2(CO3)3", "CeO₂₋δ"):
            self.assertIsNone(implausible_cerium(formula))

    def test_molar_mass(self):
        self.assertAlmostEqual(molar_mass("Ce(NO3)3·6H2O"), 434.22, places=2)
        self.assertIsNone(molar_mass("Ce2(CO3)3·xH2O"))


class StoredRecordTest(unittest.TestCase):
    """The stored record of sample Ce3+_1:1_RT."""

    def setUp(self):
        mapped, self.mapping_notes, self.unmapped = map_record(STORED_RECORD)
        self.record, self.notes, _ = Normalizer(25.0)(mapped)

    def test_table_s9_mapping(self):
        self.assertEqual(self.unmapped, {})
        self.assertEqual(self.record["molar_ratio"], "1:1")
        self.assertEqual(self.record["precipitant"], "NH₄OH")
        self.assertEqual(self.record["synthesis_method"], "precipitation")
        self.assertEqual(self.record["measurement_method"], "TEM")
        step = self.record["process_steps"][0]
        self.assertEqual(step["process"], "precipitation")
        self.assertEqual(step["time"], {"value": 12.0, "unit": "h"})

    def test_room_temperature_is_marked_as_assumed(self):
        self.assertEqual(self.record["process_steps"][0]["temperature"], {"value": 25.0, "unit": "°C"})
        self.assertIn(("process_steps[0].temperature", "assumed"), [(n["path"], n["kind"]) for n in self.notes])

    def test_single_crystals_is_not_a_shape(self):
        self.assertEqual(self.record["morphology"], "single crystals")


class CheckTest(unittest.TestCase):
    def test_record_checks(self):
        record = {"sample_id": "s", "doping_concentration": {"value": 2.0, "unit": "mol%"},
                  "shell_thickness": {"value": 9.0, "unit": "nm"},
                  "synthesis_method": "hydrothermal",
                  "process_steps": [{"process": "hydrothermal", "temperature": {"value": 350.0, "unit": "°C"}}],
                  "particle_size": {"value": 6.0, "unit": "nm"},
                  "crystallite_size": {"value": 6.8, "unit": "nm"},
                  "precursor_concentration": {"value": 12.0, "unit": "M"}}
        sidecar = []
        flags = record_checks(record, sidecar, SETTINGS)
        self.assertNotIn("doping_concentration", record)
        self.assertNotIn("precursor_concentration", record)
        self.assertEqual(len(flags), 5)
        self.assertEqual({f["action"] for f in flags}, {"rejected", "flagged", "moved to sidecar"})

    def test_field_checks_move_failures_to_sidecar(self):
        record = {"sample_id": "s", "final_ph": 15.0, "particle_size": {"value": 30.0, "unit": "nm"}}
        sidecar = []
        flags = field_checks(record, sidecar)
        self.assertNotIn("final_ph", record)
        self.assertEqual(sidecar[0]["original"], 15.0)
        self.assertEqual(len(flags), 1)

    def test_batch_checks(self):
        records = [{"record_id": f"p/{i}", "paper_id": "p", "synthesis_method": "calcination",
                    "precursor_chemical": "Ce2(CO3)3·8H2O",
                    "particle_size": {"value": 100.0 + i, "unit": "nm"}} for i in range(20)]
        records[0]["particle_size"]["value"] = 10000.0
        flags = batch_checks(records, SETTINGS)
        outliers = [f for f in flags if "standard deviations" in f["message"]]
        self.assertEqual([f["record_id"] for f in outliers], ["p/0"])
        self.assertEqual(sum("duplicate" in f["message"] for f in flags), 20)

    def test_doping_status(self):
        self.assertEqual(doping_status({"dopant_element": "Sm"}), "doped")
        self.assertIsNone(doping_status({"dopant_element": None}))
        stated = {"source_expressions": {"dopant_element": {"original": "undoped", "kind": "reported"}}}
        self.assertEqual(doping_status(stated), "undoped")
        self.assertEqual(doping_status({"morphology": "pure CeO₂ spheres"}), "undoped")
        self.assertEqual(doping_status({"sample_id": "bare ceria"}), "undoped")
        self.assertIsNone(doping_status({"doping_concentration": {"value": 2.0, "unit": "mol%"}}))
        self.assertIsNone(doping_status({"morphology": "pure phase"}))

    def test_step_name_outside_the_vocabulary(self):
        record, notes, _ = Normalizer(25.0)({"process_steps": [{"process": "sonication"},
                                                               {"process": "hydrothermal"}]})
        self.assertIsNone(record["process_steps"][0]["process"])
        self.assertEqual(record["process_steps"][1]["process"], "hydrothermal")
        self.assertEqual([(n["path"], n["original"], n["kind"]) for n in notes],
                         [("process_steps[0].process", "sonication", "reported")])

    def test_kinds_applied_in_turn_are_joined(self):
        self.assertEqual(join_kinds("bound", "converted"), "bound+converted")
        self.assertEqual(join_kinds("", "annotated"), "annotated")
        self.assertEqual(join_kinds("bound+converted", "converted"), "bound+converted")
        entries = [{"path": "final_conductivity", "original": "<1.5 mS/cm", "kind": "bound"},
                   {"path": "final_conductivity", "original": 1.5, "kind": "converted", "note": "to µS/cm"}]
        self.assertEqual(source_expressions(entries)["final_conductivity"],
                         {"original": "<1.5 mS/cm", "kind": "bound+converted", "note": "to µS/cm"})

    def test_inequality_keeps_its_bound(self):
        record, notes, _ = Normalizer(25.0)({"final_conductivity": {"value": "<1.5", "unit": "µS/cm"}})
        self.assertEqual(record["final_conductivity"], {"value": 1.5, "unit": "µS/cm"})
        self.assertEqual([(n["path"], n["kind"]) for n in notes], [("final_conductivity", "bound")])

    def test_completeness_filter(self):
        core = SETTINGS["completeness_filter"]["core_fields"]
        full = {"record_id": "a", "precursor_chemical": "CeCl3·7H2O", "synthesis_method": "hydrothermal",
                "particle_size": {"value": 20.0, "unit": "nm"}}
        sparse = {"record_id": "b", "precursor_chemical": "CeCl3·7H2O"}
        kept, set_aside = apply([full, sparse], core, 3)
        self.assertEqual([r["record_id"] for r in kept], ["a"])
        self.assertEqual(set_aside[0]["core_fields_populated"], 1)


class CorrectionTest(unittest.TestCase):
    """The stored record Ce3+_1:1_RT after expert correction."""

    def setUp(self):
        mapped, _, _ = map_record(STORED_RECORD)
        self.record, _, _ = Normalizer(25.0)(mapped)

    def correct(self, *rows):
        sidecar = []
        columns = ("record_id", "path", "value", "unit", "note")
        flags = expert.apply(self.record, [dict(zip(columns, row)) for row in rows], sidecar)
        return flags, sidecar

    def test_table_4_correction(self):
        flags, sidecar = self.correct(("r", "particle_size", "", "", "XRD crystallite size only"))
        self.assertNotIn("particle_size", self.record)
        self.assertEqual(self.record["crystallite_size"], {"value": 6.8, "unit": "nm"})
        self.assertEqual(sidecar, [{"path": "particle_size", "original": {"value": 6.8, "unit": "nm"},
                                    "kind": "annotated", "note": "XRD crystallite size only"}])
        self.assertEqual(flags[0]["action"], "removed")

    def test_values_are_stored_in_canonical_units(self):
        self.correct(("r", "process_steps[0].temperature", "353.15", "K", ""),
                     ("r", "wash_solvents", "ethanol; DI water", "", ""),
                     ("r", "final_ph", "9.5", "", ""))
        self.assertEqual(self.record["process_steps"][0]["temperature"], {"value": 80.0, "unit": "°C"})
        self.assertEqual(self.record["wash_solvents"], ["ethanol", "DI water"])
        self.assertEqual(self.record["final_ph"], 9.5)

    def test_invalid_corrections_are_reported(self):
        flags, sidecar = self.correct(("r", "particle_diameter", "5", "nm", ""),
                                      ("r", "process_steps[4].time", "2", "h", ""),
                                      ("r", "particle_size", "small", "nm", ""))
        self.assertEqual([f["action"] for f in flags], ["not applied"] * 3)
        self.assertEqual(sidecar, [])


class ConstructedExampleTest(unittest.TestCase):
    def test_structured_records_match_expected(self):
        client = ReplayClient.from_folder(EXAMPLE / "replies")
        document = extract_paper(EXAMPLE, {"text": client, "figure": client, "check": client},
                                 load_config()["extract"])
        result = structure_documents([document], SETTINGS, expert.load(EXAMPLE / "corrections.csv"))
        self.assertEqual(result["samples"], read_json(EXAMPLE / "expected_samples.json"))
        self.assertEqual(result["counts"]["expert corrections applied"], 1)
        raw = {r["sample_id"]: r for r in result["raw_records"]}
        self.assertEqual(raw["Ce3+_1:3_RT"]["field_sources"], {"cmp.performance.mrr": "figure"})


class DatasetFormatTest(unittest.TestCase):
    """samples.json and papers.json follow the dataset schemas of schema/dataset/."""

    def test_example_output_matches_the_dataset_schema(self):
        samples = read_json(EXAMPLE / "expected_samples.json")
        self.assertEqual(check_file(samples, "samples.schema.json", "sample_id"), [])
        for sample in samples:
            self.assertEqual(tuple(sample), SAMPLE_KEYS)
            for step in sample["process_steps"]:
                self.assertEqual(list(step), ["process", "temperature", "time", "speed", "cycles", "ph",
                                              "atmosphere", "solvent"])

    def test_paper_entry_matches_the_dataset_schema(self):
        # The constructed article has no publication year, which papers.schema.json requires.
        paper = paper_entry(read_json(EXAMPLE / "manifest.json"))
        self.assertEqual(check_file([paper], "papers.schema.json", "paper_id"),
                         ["sha1:2c0cb5762033865d1f81.year: expected integer, found NoneType"])
        paper["year"] = next(s for s in load_inventory()["metadata"] if s["path"] == "year")["min"]
        self.assertEqual(check_file([paper], "papers.schema.json", "paper_id"), [])

    def test_every_inventory_field_is_written(self):
        top = {path.split(".")[0].removesuffix("[]") for path in scientific_paths()}
        self.assertEqual(set(SAMPLE_KEYS) - {"sample_id", "paper_id", "source_expressions"}, top)
        empty = sample_entry({}, [])
        self.assertEqual(empty["particle_size"], {"value": None, "unit": ""})
        self.assertEqual(empty["additives"], [])
        self.assertIsNone(empty["wash_solvents"])
        self.assertEqual(empty["cmp"]["performance"]["mrr"], {"value": None, "unit": ""})


class RecordViewTest(unittest.TestCase):
    """Figure 4 temperatures and the reaction temperature on records in the dataset format."""

    def step(self, process, value, unit="°C"):
        return {"process": process, "temperature": {"value": value, "unit": unit}}

    def test_hydrothermal_step_named_in_the_sidecar(self):
        record = {"synthesis_method": "hydrothermal",
                  "process_steps": [self.step(None, 210), self.step("washing", 60)],
                  "source_expressions": {"process_steps[0].process": {"original": "hydrothermal",
                                                                      "kind": "reported"}}}
        self.assertEqual(route_temperature(record, "hydrothermal"), 210.0)
        self.assertEqual(reaction_temperature(record), {"value": 210, "unit": "°C"})

    def test_assumed_room_temperature_and_recovery_steps_are_not_used(self):
        record = {"synthesis_method": "calcination",
                  "process_steps": [self.step("drying", 80), self.step("calcination", 25)],
                  "source_expressions": {"process_steps[1].temperature": {"original": "RT", "kind": "assumed"}}}
        self.assertIsNone(route_temperature(record, "calcination"))
        record = {"synthesis_method": "precipitation", "process_steps": [self.step("drying", 80)]}
        self.assertIsNone(reaction_temperature(record))


if __name__ == "__main__":
    unittest.main()
