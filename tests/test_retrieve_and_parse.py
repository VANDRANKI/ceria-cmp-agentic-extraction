"""Retrieve and Parse behaviour that does not need a service."""

import base64
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from extract.replay import ReplayClient
from parse.captions import link_captions, modalities
from parse.mistral_ocr import save_document
from retrieve.deduplicate import consolidate, normalize_doi, title_similarity
from retrieve.metadata import format_author, paper_id
from retrieve.pdf_checks import check_pdf
from retrieve.screening import lexicon_scores, verify
from retrieve.zotero_library import download_pdfs
from schema.models import load_inventory

PREPRINTS = ["10.48550", "10.26434"]


class DuplicateTest(unittest.TestCase):
    def test_title_similarity(self):
        title = "Effect of calcination temperature on the crystallite growth of cerium oxide nano-powders"
        self.assertEqual(title_similarity(title, title.upper() + "."), 1.0)
        self.assertLess(title_similarity(title, "Hydrothermal synthesis of ceria nanocubes"), 0.5)

    def test_doi_then_title(self):
        items = [
            {"zotero_key": "AAAAAAAA", "doi": "10.1000/ceria.1", "title": "Ceria abrasive synthesis",
             "item_type": "journalArticle"},
            {"zotero_key": "BBBBBBBB", "doi": "https://doi.org/10.1000/CERIA.1", "title": "Other title",
             "item_type": "journalArticle"},
            {"zotero_key": "CCCCCCCC", "doi": "10.26434/chemrxiv-1",
             "title": "Ceria abrasive synthesis.", "item_type": "preprint"},
            {"zotero_key": "DDDDDDDD", "doi": "10.48550/arXiv.1", "title": "A standalone preprint on ceria",
             "item_type": "preprint"},
        ]
        kept, report = consolidate(items, 0.92, PREPRINTS)
        self.assertEqual([i["zotero_key"] for i in kept], ["AAAAAAAA"])
        decisions = {row["zotero_key"]: row["decision"] for row in report}
        self.assertEqual(decisions["CCCCCCCC"], "merged")
        self.assertEqual(decisions["DDDDDDDD"], "excluded_preprint")

    def test_threshold(self):
        a = "Chemical mechanical polishing of silicon dioxide with ceria abrasives prepared by precipitation"
        b = a.replace("precipitation", "co-precipitation")
        similarity = title_similarity(a, b)
        kept, _ = consolidate([{"title": a}, {"title": b}], similarity + 0.001, PREPRINTS)
        self.assertEqual(len(kept), 2)
        kept, _ = consolidate([{"title": a}, {"title": b}], similarity, PREPRINTS)
        self.assertEqual(len(kept), 1)

    def test_normalize_doi(self):
        self.assertEqual(normalize_doi("doi: 10.1000/CERIA.ABC"), "10.1000/ceria.abc")


class MetadataTest(unittest.TestCase):
    def test_paper_id_format(self):
        pattern = re.compile(load_inventory()["metadata"][0]["pattern"])
        self.assertRegex(paper_id("10.1000/ceria.abc"), pattern)
        self.assertRegex(paper_id(None, "ABCD1234"), pattern)
        self.assertRegex(paper_id(), pattern)
        self.assertEqual(paper_id("10.1016/X"), paper_id("https://doi.org/10.1016/x"))

    def test_author_format(self):
        self.assertEqual(format_author("Curie", "Marie Salomea"), "Curie, Marie S.")
        self.assertEqual(format_author("Bohr", "Niels", "0000-0002-1825-0097"),
                         "Bohr, Niels *ORCID: 0000-0002-1825-0097")


class PdfCheckTest(unittest.TestCase):
    def test_checks(self):
        with tempfile.TemporaryDirectory() as folder:
            good, cut, fake = Path(folder, "a.pdf"), Path(folder, "b.pdf"), Path(folder, "c.pdf")
            good.write_bytes(b"%PDF-1.7\n" + b"0" * 20000 + b"\n%%EOF\n")
            cut.write_bytes(b"%PDF-1.7\n" + b"0" * 20000)
            fake.write_bytes(b"<html>" + b"0" * 20000 + b"%%EOF")
            self.assertTrue(check_pdf(good, 10240)["ok"])
            self.assertIn("truncated", check_pdf(cut, 10240)["problem"])
            self.assertEqual(check_pdf(fake, 10240)["problem"], "no PDF header")
            self.assertEqual(check_pdf(good, 10 ** 6)["problem"], "too small")
            self.assertEqual(check_pdf(Path(folder, "none.pdf"), 1)["problem"], "missing")


class ScreeningTest(unittest.TestCase):
    def test_query_groups(self):
        groups = {"ceria": ["ceria", "CeO2"], "application": ["chemical mechanical polishing", "CMP"],
                  "synthesis": ["co-precipitation", "calcination"]}
        records = [{"title": "CeO₂ abrasives by co-precipitation for chemical mechanical polishing"},
                   {"title": "Hydrothermal synthesis of ceria nanocubes for catalysis"}]
        first, second = lexicon_scores(records, groups)
        self.assertTrue(first["query_match"])
        self.assertFalse(second["query_match"])
        self.assertGreater(first["lexicon_score"], second["lexicon_score"])

    def test_verifier_columns_feed_the_screening_evaluation(self):
        reply = '{"is_ceria": true, "has_synthesis": true, "in_scope": false, "note": "no CMP context"}'
        decision = verify(ReplayClient({"screening_verifier": reply}), {"title": "Ceria nanocubes"})
        self.assertEqual(decision, {"pred_is_ceria": True, "pred_has_synthesis": True,
                                    "pred_in_scope": False, "verifier_note": "no CMP context"})


class FakeZotero:
    """Two PDF attachments, the supplementary one listed first."""

    def children(self, key):
        return [{"key": "S", "data": {"contentType": "application/pdf", "title": "Supplementary Information"}},
                {"key": "M", "data": {"contentType": "application/pdf", "title": "Full Text PDF"}},
                {"key": "N", "data": {"contentType": "text/html", "title": "Snapshot"}}]

    def file(self, key):
        return f"%PDF-{key}".encode()


class SupplementTest(unittest.TestCase):
    def test_article_first_then_supplements(self):
        with tempfile.TemporaryDirectory() as folder:
            paths = download_pdfs(FakeZotero(), "ABCD1234", Path(folder))
            self.assertEqual([p.name for p in paths], ["ABCD1234.pdf", "ABCD1234_s1.pdf"])
            self.assertEqual(paths[0].read_bytes(), b"%PDF-M")

    def test_supplement_images_are_kept_apart(self):
        image = SimpleNamespace(id="img-0.jpeg", image_base64="data:image/jpeg;base64," +
                                base64.b64encode(b"jpeg").decode())
        response = SimpleNamespace(pages=[SimpleNamespace(markdown="![img-0.jpeg](img-0.jpeg)\n\nFig. S1. XRD.",
                                                          images=[image], tables=[])])
        with tempfile.TemporaryDirectory() as folder:
            markdown = save_document(response, Path(folder), prefix="s1-")
            self.assertTrue(Path(folder, "images", "s1-img-0.jpeg").is_file())
        self.assertIn("](images/s1-img-0.jpeg)", markdown)
        self.assertIn("supplement", modalities("# Supplementary information 1\n\n" + markdown,
                                               link_captions(markdown)))


class CaptionTest(unittest.TestCase):
    def test_caption_below_and_above(self):
        markdown = ("## Results\n\nText.\n\n![img-0.jpeg](images/img-0.jpeg)\n\n"
                    "Fig. 2. TEM images of the calcined ceria.\n\n"
                    "Figure 3. XRD patterns.\n\n![img-1.jpeg](images/img-1.jpeg)\n\n"
                    "| a | b |\n|---|---|\n| 1 | 2 |\n")
        figures = link_captions(markdown)
        self.assertEqual([f["image"] for f in figures], ["images/img-0.jpeg", "images/img-1.jpeg"])
        self.assertEqual(figures[0]["caption"], "Fig. 2. TEM images of the calcined ceria.")
        self.assertEqual(figures[1]["caption"], "Figure 3. XRD patterns.")
        self.assertEqual(modalities(markdown, figures), ["text", "table", "figure"])


if __name__ == "__main__":
    unittest.main()
