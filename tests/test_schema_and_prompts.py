"""The schema and the prompts must match the paper."""

import datetime
import hashlib
import json
import unittest

from common.prompts import PROMPT_DIR, placeholders, render
from schema.export import SCHEMA_DIR, SCHEMA_FILES, schema_text
from schema.models import PaperMetadata, SampleRecord, load_inventory, validation_errors
from schema.paths import block_counts, quantity_paths, scientific_paths

# SHA-256 of each prompt template as printed in the paper, with LF line endings.
PROMPT_SHA256 = {
    "screening_verifier": "41336cf46a41f356a38148203bb0d61a758fa1b9a668e7e243b1451a23000b85",
    "master_extractor": "b5e4c9a9b6949f232ffc15551172af90f6a03963b732be6a3f8c9944ea76b733",
    "image_details_extractor": "d044a7b1d8466b4817032cf71c1dbc7ba68b10abf2f9d4e7f55bf51accf74ae1",
    "regeneration": "c5b916ddd3b49b4afd61e689fb8202e3077b6b93511a8e020ae36b174cc1e5b1",
    "targeted_recovery": "a670b1c5dd0204ddfccbafe260d76248a0592a417664bb56d74d6630201971db",
    "source_check": "946afbdb17f46e0daca89fa845ef88331d1fbeadcc1c02b0114957ed5638f160",
}

PROMPT_PLACEHOLDERS = {
    "screening_verifier": {"BIBLIOGRAPHIC_RECORD"},
    "master_extractor": {"SCHEMA", "PAPER_MARKDOWN"},
    "image_details_extractor": {"FIGURE_CAPTION"},
    "regeneration": {"VALIDATOR_ERRORS", "REJECTED_JSON", "SCHEMA", "PAPER_MARKDOWN"},
    "targeted_recovery": {"FIELD_NAME", "FIELD_DEFINITION_FROM_SCHEMA", "SAMPLE_ID", "SAMPLE_CONTEXT",
                          "PAPER_MARKDOWN"},
    "source_check": {"EXTRACTED_RECORD", "PAPER_TEXT_OR_SAMPLE_EXCERPT"},
}


def _model_leaf_paths(model, prefix: str = "") -> list[str]:
    """Walk a Pydantic model and return its leaf paths, counting additives[] once."""
    paths = []
    for name, field in model.model_fields.items():
        if name == "sample_id":
            continue
        path = prefix + name
        annotation = field.annotation
        inner = [a for a in getattr(annotation, "__args__", ()) if a is not type(None)]
        target = inner[0] if inner else annotation
        if getattr(target, "__origin__", None) is list:
            member = target.__args__[0]
            if hasattr(member, "model_fields") and path != "additives":
                paths += _model_leaf_paths(member, path + "[].")
            else:
                paths.append(path + "[]" if hasattr(member, "model_fields") else path)
        elif hasattr(target, "model_fields"):
            paths += _model_leaf_paths(target, path + ".")
        else:
            paths.append(path)
    return paths


class SchemaTest(unittest.TestCase):
    def test_ninety_seven_scientific_paths(self):
        self.assertEqual(len(scientific_paths()), 97)
        self.assertEqual(len(set(scientific_paths())), 97)
        self.assertEqual(block_counts(),
                         {"synthesis": 39, "characterization": 13, "slurry": 18, "cmp": 27})

    def test_eight_metadata_fields(self):
        self.assertEqual([spec["path"] for spec in load_inventory()["metadata"]],
                         ["paper_id", "doi", "title", "year", "authors", "zotero_id", "open_access",
                          "modalities_present"])
        self.assertEqual(list(PaperMetadata.model_fields), [s["path"] for s in load_inventory()["metadata"]])

    def test_publication_year_guard(self):
        first = next(s for s in load_inventory()["metadata"] if s["path"] == "year")["min"]
        next_year = datetime.date.today().year + 1

        def errors(year):
            return validation_errors(PaperMetadata, {"paper_id": "sha1:" + "0" * 20, "year": year}, "structure")
        self.assertFalse(errors(first))
        self.assertFalse(errors(next_year))
        self.assertTrue(errors(first - 1))
        self.assertTrue(errors(next_year + 1))
        self.assertIn(f"{first} to current year + 1", PaperMetadata.model_fields["year"].description)

    def test_cmp_split_and_stored_spelling(self):
        cmp = [p for p in scientific_paths() if p.startswith("cmp.")]
        self.assertEqual(sum(p.startswith("cmp.process.") for p in cmp), 15)
        self.assertEqual(sum(p.startswith("cmp.performance.") for p in cmp), 12)
        self.assertIn("cmp.performance.wiwnu", cmp)

    def test_model_matches_inventory(self):
        self.assertEqual(sorted(_model_leaf_paths(SampleRecord)), sorted(scientific_paths()))

    def test_every_value_has_a_unit(self):
        for path in quantity_paths():
            self.assertIn(path + ".unit", scientific_paths())

    def test_exported_json_schema_is_current(self):
        for name, model in SCHEMA_FILES.items():
            self.assertEqual((SCHEMA_DIR / name).read_text(encoding="utf-8").replace("\r\n", "\n"),
                             schema_text(model), f"run python -m schema.export ({name})")

    def test_validation_modes(self):
        raw = {"sample_id": "Ce3+_1:1_RT",
               "process_steps": [{"temperature": {"value": "RT", "unit": ""}}],
               "particle_size": {"value": "20–40", "unit": "nm"},
               "synthesis_method": "co-precipitation"}
        self.assertEqual(validation_errors(SampleRecord, raw, "extract"), [])
        self.assertTrue(validation_errors(SampleRecord, raw, "structure"))

    def test_guards(self):
        def errors(record):
            return validation_errors(SampleRecord, {"sample_id": "s", **record}, "structure")
        self.assertTrue(errors({"process_steps": [{"temperature": {"value": 1250, "unit": "°C"}}]}))
        self.assertFalse(errors({"process_steps": [{"temperature": {"value": 1200, "unit": "°C"}}]}))
        self.assertTrue(errors({"final_ph": 14.5}))
        self.assertFalse(errors({"zeta_potential": {"value": -28, "unit": "mV"}}))
        self.assertTrue(errors({"particle_size": {"value": 30, "unit": ""}}))
        self.assertTrue(errors({"molar_ratio": "Ce:OH 1:1"}))
        self.assertFalse(errors({"molar_ratio": "1:1"}))
        self.assertFalse(errors({"unknown_key": 1}))


class PromptTest(unittest.TestCase):
    def test_templates_are_the_si_text(self):
        for name, digest in PROMPT_SHA256.items():
            text = (PROMPT_DIR / f"{name}.txt").read_text(encoding="utf-8").replace("\r\n", "\n")
            self.assertEqual(hashlib.sha256(text.encode("utf-8")).hexdigest(), digest, name)

    def test_placeholders(self):
        for name, expected in PROMPT_PLACEHOLDERS.items():
            self.assertEqual(placeholders((PROMPT_DIR / f"{name}.txt").read_text(encoding="utf-8")),
                             expected, name)

    def test_render(self):
        text = render("targeted_recovery", FIELD_NAME="particle_size", FIELD_DEFINITION_FROM_SCHEMA="{}",
                      SAMPLE_ID="Ce3+_1:1_RT", SAMPLE_CONTEXT="precursor Ce(NO3)3·6H2O",
                      PAPER_MARKDOWN="text")
        self.assertIn('Return only {"particle_size": <value or null>}', text)
        self.assertNotIn("{{", text)
        with self.assertRaises(ValueError):
            render("image_details_extractor")

    def test_schema_placeholder_is_valid_json(self):
        from extract.master_extractor import schema_for_prompt
        self.assertEqual(json.loads(schema_for_prompt())["title"], "SampleRecord")


if __name__ == "__main__":
    unittest.main()
