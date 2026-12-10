"""Extract stage: regeneration, recovery, merging and the source check, with stored replies."""

import json
import unittest

from common.config import REPO_ROOT, load_config
from extract.merge import attribute, merge
from extract.recover import recover
from extract.regenerate import regenerate
from extract.replay import ReplayClient
from extract.run import extract_paper
from extract.source_check import for_review, source_check

EXAMPLE = REPO_ROOT / "examples" / "constructed"


class RegenerationTest(unittest.TestCase):
    def test_type_error_location_is_widened_to_the_field(self):
        record = {"sample_id": "s", "final_ph": ["4", "5"], "morphology": "spherical"}
        errors = [{"loc": ("final_ph", "float"), "msg": "Input should be a valid number"},
                  {"loc": ("final_ph", "str"), "msg": "Input should be a valid string"}]
        client = ReplayClient({"regeneration": json.dumps({"sample_id": "s", "final_ph": "4–5",
                                                           "morphology": "cubic"})})
        self.assertEqual(regenerate(client, record, errors, "article"),
                         {"sample_id": "s", "final_ph": "4–5", "morphology": "spherical"})

    def test_only_violated_fields_change(self):
        record = {"sample_id": "Ce3+_1:1_RT", "particle_size": "6.8 nm", "precursor_chemical": "Ce(NO3)3"}
        errors = [{"loc": ("particle_size",), "msg": "Input should be a valid dictionary"}]
        reply = {"sample_id": "renamed", "particle_size": {"value": "6.8", "unit": "nm"},
                 "precursor_chemical": "Ce(NO3)3·6H2O", "crystallite_size": {"value": "6.8", "unit": "nm"}}
        client = ReplayClient({"regeneration": json.dumps(reply)})
        corrected = regenerate(client, record, errors, "article")
        self.assertEqual(corrected, {"sample_id": "Ce3+_1:1_RT",
                                     "particle_size": {"value": "6.8", "unit": "nm"},
                                     "precursor_chemical": "Ce(NO3)3"})


class RecoveryTest(unittest.TestCase):
    def test_null_is_kept_empty(self):
        client = ReplayClient({"targeted_recovery": '{"particle_size": null}'})
        self.assertIsNone(recover(client, {"sample_id": "s"}, "particle_size", "article"))

    def test_only_the_named_field_is_read(self):
        reply = '{"synthesis_method": "hydrothermal", "particle_size": {"value": "5", "unit": "nm"}}'
        client = ReplayClient({"targeted_recovery": reply})
        self.assertEqual(recover(client, {"sample_id": "s"}, "synthesis_method", "article"), "hydrothermal")

    def test_invalid_value_is_discarded(self):
        client = ReplayClient({"targeted_recovery": '{"synthesis_method": "magic"}'})
        self.assertIsNone(recover(client, {"sample_id": "s"}, "synthesis_method", "article"))


class MergeTest(unittest.TestCase):
    samples = [{"sample_id": "Ce3+_1:1_RT"}, {"sample_id": "Ce3+_1:1_80C"}]

    def test_attribution(self):
        self.assertEqual(attribute("80 °C", self.samples), 1)
        self.assertEqual(attribute("RT", self.samples), 0)
        self.assertIsNone(attribute("Sample A", self.samples))
        self.assertEqual(attribute("", [{"sample_id": "only"}]), 0)

    def test_fill_agree_disagree_unassigned(self):
        samples = [{"sample_id": "Ce3+_1:1_RT", "crystallite_size": {"value": "6.8", "unit": "nm"}},
                   {"sample_id": "Ce3+_1:1_80C", "crystallite_size": {"value": "9", "unit": "nm"}}]
        figure = {"image": "f.png", "output": {"points": [
            {"sample": "RT", "d_XRD (nm)": 6.8, "MRR (nm/min)": 120},
            {"sample": "80 °C", "d_XRD (nm)": 11},
            {"sample": "Sample C", "MRR": "90 nm/min"}]}}
        merged, sources, review, _ = merge(samples, [figure])
        self.assertEqual(merged[0]["cmp"]["performance"]["mrr"], {"value": 120, "unit": "nm/min"})
        self.assertEqual(sources["Ce3+_1:1_RT"], {"crystallite_size": "text+figure",
                                                  "cmp.performance.mrr": "figure"})
        self.assertEqual(merged[1]["crystallite_size"], {"value": "9", "unit": "nm"})
        reasons = sorted(item["reason"] for item in review)
        self.assertEqual(reasons, ["figure value not attributed to one sample", "text and figure disagree"])


class SourceCheckTest(unittest.TestCase):
    def test_findings_for_review(self):
        reply = {"findings": [{"field": "particle_size", "verdict": "unsupported", "evidence": ""},
                              {"field": "crystallite_size", "verdict": "supported", "evidence": "6.8 nm"}]}
        findings = source_check(ReplayClient({"source_check": json.dumps(reply)}), {"sample_id": "s"}, "text")
        self.assertEqual([f["field"] for f in for_review(findings)], ["particle_size"])


class ConstructedExampleTest(unittest.TestCase):
    def test_extract_stage(self):
        client = ReplayClient.from_folder(EXAMPLE / "replies")
        document = extract_paper(EXAMPLE, {"text": client, "figure": client, "check": client},
                                 load_config()["extract"])
        self.assertEqual(len(document["samples"]), 2)
        # The duplicated 18 nm size of sample A is referred for review, and the removal rates
        # read from the figure alone go to image and caption review.
        figure = "figure value: review against the image and caption"
        self.assertEqual([(r["sample_id"], r["field"], r["reason"]) for r in document["review"]],
                         [("Ce3+_1:3_60C", "particle_size", "source check: unsupported"),
                          ("Ce3+_1:3_60C", "cmp.performance.mrr", figure),
                          ("Ce3+_1:3_RT", "cmp.performance.mrr", figure)])
        self.assertEqual(document["field_sources"],
                         {"Ce3+_1:3_60C": {"cmp.performance.mrr": "figure"},
                          "Ce3+_1:3_RT": {"cmp.performance.mrr": "figure"}})
        called = [name for name, _ in client.prompts]
        self.assertEqual(called.count("targeted_recovery"), 0)
        self.assertEqual(called.count("source_check"), 2)
        self.assertEqual(document["run"]["models"], {"text": "replay", "figure": "replay", "check": "replay"})
        self.assertEqual(len(document["run"]["prompts_sha256"]), 6)


if __name__ == "__main__":
    unittest.main()
