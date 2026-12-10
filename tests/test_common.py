"""Shared helpers: field pointers, retired-model errors and the run manifest."""

import json
import tempfile
import unittest
from pathlib import Path

from common.manifest import prompt_fingerprints, write_manifest
from common.services import call_model, unavailable_model
from schema.paths import owner_pointer, parse_pointer, set_pointer
from tests.test_schema_and_prompts import PROMPT_SHA256


class ProviderError(Exception):
    """An error carrying an HTTP status, as raised by the provider SDKs."""

    def __init__(self, message: str, status_code: int):
        super().__init__(message)
        self.status_code = status_code


class PointerTest(unittest.TestCase):
    def test_parse_and_set(self):
        self.assertEqual(parse_pointer("process_steps[0].temperature"), ("process_steps", 0, "temperature"))
        record = {"process_steps": [{"process": "calcination"}]}
        self.assertTrue(set_pointer(record, ("process_steps", 0, "time"), {"value": 2.0, "unit": "h"}))
        self.assertTrue(set_pointer(record, ("cmp", "performance", "wiwnu"), 3.5))
        self.assertFalse(set_pointer(record, ("process_steps", 3, "time"), 1))
        self.assertEqual(record, {"process_steps": [{"process": "calcination",
                                                     "time": {"value": 2.0, "unit": "h"}}],
                                  "cmp": {"performance": {"wiwnu": 3.5}}})

    def test_owner_pointer(self):
        record = {"particle_size": {"value": "x", "unit": "nm"}, "final_ph": [1]}
        self.assertEqual(owner_pointer(record, ("particle_size", "value")), ("particle_size",))
        self.assertEqual(owner_pointer(record, ("final_ph", "float")), ("final_ph",))


class RetiredModelTest(unittest.TestCase):
    def test_retired_model_is_explained(self):
        error = ProviderError("model mistral-ocr-2503 not found", 404)
        explained = unavailable_model(error, "mistral-ocr-2503", "parse.model")
        self.assertIn("parse.model", str(explained))
        self.assertIsNone(unavailable_model(ProviderError("bad request", 400), "m", "parse.model"))

    def test_call_model_raises_the_explanation(self):
        def retired():
            raise ProviderError("This model is no longer available to new users", 404)

        with self.assertRaises(RuntimeError) as caught:
            call_model(retired, "gemini-2.5-pro", "extract.text_model")
        self.assertIn("extract.text_model", str(caught.exception))


class ManifestTest(unittest.TestCase):
    def test_manifest_records_the_run(self):
        self.assertEqual(prompt_fingerprints(), PROMPT_SHA256)
        with tempfile.TemporaryDirectory() as folder:
            path = write_manifest(Path(folder), "structure", extract_files=2)
            manifest = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(manifest["stage"], "structure")
        self.assertEqual(manifest["prompts_sha256"], PROMPT_SHA256)
        self.assertEqual(manifest["config"]["parse"]["model"], "mistral-ocr-2503")
        self.assertIn("pydantic", manifest["packages"])
        self.assertEqual(manifest["extract_files"], 2)


if __name__ == "__main__":
    unittest.main()
