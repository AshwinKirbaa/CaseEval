import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from decimal import Decimal
from pathlib import Path

import docx
import openpyxl
import pymupdf
from PIL import Image, ImageDraw

from dsia_product.multimodal_reasoner import EvidenceRepository, evaluate_cross_format


class Multimodal24RequirementsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.repo = EvidenceRepository()

    def tearDown(self):
        self.tmp.cleanup()

    def _make_domain(self, name, qty, rate, discount, thresh, meas_vals):
        d = self.root / name
        d.mkdir(parents=True, exist_ok=True)
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["entity_id", "quantity"])
        ws.append(["E1", qty])
        wb.save(d / "quantities.xlsx")

        pdf = pymupdf.open()
        pdf.new_page().insert_text((72, 72), f"rate: {rate}\nmax_threshold: {thresh}\n")
        pdf.save(d / "terms.pdf")
        pdf.close()

        doc = docx.Document()
        doc.add_paragraph(f"discount: {discount}")
        doc.save(d / "approval.docx")

        img = Image.new("RGB", (260, 80), color=(255, 255, 255))
        ImageDraw.Draw(img).text((15, 25), f"REF {qty}", fill=(0, 0, 0))
        img.save(d / "scan.png")

        with (d / "readings.csv").open("w", encoding="utf-8", newline="") as f:
            f.write("item_id,measurement\n")
            for idx, v in enumerate(meas_vals, 1):
                f.write(f"I{idx},{v}\n")
        return d

    def test_24_requirements_across_4_domains(self):
        domains = [
            ("construction_billing", 100, 50, "10%", "10.0", [8.0, 12.0, 15.0]),
            ("renewable_maintenance", 200, 30, "5%", "20.0", [18.0, 25.0]),
            ("lab_calibration", 50, 80, "20%", "5.0", [3.0, 6.0, 7.0, 8.0]),
            ("university_procurement", 400, 15, "15%", "100.0", [90.0, 110.0]),
        ]
        pass_count = 0
        review_count = 0
        for name, qty, rate, disc, thresh, vals in domains:
            d = self._make_domain(name, qty, rate, disc, thresh, vals)
            # Independent oracle calculations (no production imports)
            disc_d = Decimal(disc.rstrip("%")) / Decimal(100)
            oracle_pay = str((Decimal(qty) * Decimal(rate) * (Decimal(1) - disc_d)).quantize(Decimal("0.01")))
            oracle_rej = str(sum(1 for v in vals if Decimal(str(v)) > Decimal(thresh)))

            # 5 solvable cross-format requirements per domain (20 total)
            for req in [
                "Calculate authorized payment from quantity, rate, and discount.",
                "Compute authorized payment combining quantity, rate, and discount.",
                "Determine rejected items exceeding threshold.",
                "Count rejected items above threshold.",
                "Reconcile authorized payment using quantity, rate, and discount.",
            ]:
                res = evaluate_cross_format(self.repo, d, req)
                self.assertEqual(res["status"], "PASS", f"{name}: {req} -> {res}")
                expected = oracle_rej if "threshold" in req else oracle_pay
                self.assertEqual(res["value"], expected)
                pass_count += 1

            # 1 missing-evidence / unsupported requirement per domain (4 total)
            res_rev = evaluate_cross_format(self.repo, d, "Calculate penalty using missing contractual SLA schedule.")
            self.assertEqual(res_rev["status"], "REVIEW")
            review_count += 1

        self.assertEqual(pass_count, 20)
        self.assertEqual(review_count, 4)


if __name__ == "__main__":
    unittest.main()
