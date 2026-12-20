import tempfile
import unittest
from pathlib import Path

import docx
import openpyxl
import pymupdf
from PIL import Image, ImageDraw

from dsia_product.multimodal_reasoner import EvidenceRepository, evaluate_cross_format


class CrossFormatReasoningTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.repo = EvidenceRepository()

    def tearDown(self):
        self.tmp.cleanup()

    def _build_supply_chain(self, qty=200, rate=25, discount="10%"):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["item_id", "quantity"])
        ws.append(["P1", qty])
        wb.save(self.root / "inventory.xlsx")

        pdf = pymupdf.open()
        page = pdf.new_page()
        page.insert_text((72, 72), f"rate: {rate}\n")
        pdf.save(self.root / "contract.pdf")
        pdf.close()

        d = docx.Document()
        d.add_paragraph(f"discount: {discount}")
        d.save(self.root / "approvals.docx")

        img = Image.new("RGB", (260, 80), color=(255, 255, 255))
        ImageDraw.Draw(img).text((15, 25), "INVOICE 101", fill=(0, 0, 0))
        img.save(self.root / "invoice.png")

    def test_supply_chain_cross_format_and_counterfactuals(self):
        self._build_supply_chain(qty=200, rate=25, discount="10%")
        res1 = evaluate_cross_format(self.repo, self.root, "Calculate authorized payment from quantity, rate, and discount.")
        self.assertEqual(res1["status"], "PASS")
        self.assertEqual(res1["value"], "4500.00")
        self.assertEqual(self.repo.extractions, 4)

        # Cache reuse on unchanged files
        res2 = evaluate_cross_format(self.repo, self.root, "Calculate authorized payment from quantity, rate, and discount.")
        self.assertEqual(res2["value"], "4500.00")
        self.assertEqual(self.repo.cache_hits, 4)

        # Counterfactual: modify XLSX quantity -> only 1 file re-extracted
        self._build_supply_chain(qty=300, rate=25, discount="10%")
        res3 = evaluate_cross_format(self.repo, self.root, "Calculate authorized payment from quantity, rate, and discount.")
        self.assertEqual(res3["status"], "PASS")
        self.assertEqual(res3["value"], "6750.00")

        # Corrupted file -> REVIEW
        (self.root / "bad.xlsx").write_bytes(b"corrupt")
        res_bad = evaluate_cross_format(self.repo, self.root, "Calculate authorized payment from quantity, rate, and discount.")
        self.assertEqual(res_bad["status"], "REVIEW")

    def test_manufacturing_qa_threshold_cross_format(self):
        (self.root / "measurements.csv").write_text("part_id,measurement\nM1,9.5\nM2,12.4\nM3,15.1\n", encoding="utf-8")
        pdf = pymupdf.open()
        pdf.new_page().insert_text((72, 72), "max_threshold: 10.0\n")
        pdf.save(self.root / "specification.pdf")
        pdf.close()

        res = evaluate_cross_format(self.repo, self.root, "Determine rejected items exceeding threshold.")
        self.assertEqual(res["status"], "PASS")
        self.assertEqual(res["value"], "2")
        self.assertEqual(res["rejected_ids"], ["M2", "M3"])

        # Missing threshold -> REVIEW
        (self.root / "specification.pdf").unlink()
        res_missing = evaluate_cross_format(self.repo, self.root, "Determine rejected items exceeding threshold.")
        self.assertEqual(res_missing["status"], "REVIEW")


if __name__ == "__main__":
    unittest.main()
