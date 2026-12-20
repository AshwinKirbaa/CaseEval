import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import docx
import fitz
import openpyxl
from PIL import Image

from dsia_product.multimodal import extract_file


class MultimodalExtractionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_extract_all_supported_formats(self):
        # 1. CSV
        (self.root / "orders.csv").write_text("id,amount\no1,10\no2,20\n", encoding="utf-8")
        c = extract_file(self.root, "orders.csv")
        self.assertEqual(c["status"], "extracted")
        self.assertEqual(len(c["tables"][0]["rows"]), 2)

        # 2. JSON
        (self.root / "audit.json").write_text(json.dumps([{"id": "a1", "ok": True}]), encoding="utf-8")
        j = extract_file(self.root, "audit.json")
        self.assertEqual(j["status"], "extracted")
        self.assertEqual(j["tables"][0]["rows"][0]["id"], "a1")

        # 3. SQLite
        with closing(sqlite3.connect(str(self.root / "ledger.db"))) as db:
            db.execute("CREATE TABLE entries (id TEXT, val INTEGER)")
            db.execute("INSERT INTO entries VALUES ('e1', 42)")
            db.commit()
        s = extract_file(self.root, "ledger.db")
        self.assertEqual(s["status"], "extracted")
        self.assertEqual(s["tables"][0]["rows"][0]["val"], 42)

        # 4. XLSX
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Hubs"
        ws.append(["hub_id", "capacity"])
        ws.append(["H1", 50])
        wb.save(self.root / "hubs.xlsx")
        x = extract_file(self.root, "hubs.xlsx")
        self.assertEqual(x["status"], "extracted")
        self.assertEqual(x["tables"][0]["rows"][0]["capacity"], "50")

        # 5. PDF
        pdf = fitz.open()
        page = pdf.new_page()
        page.insert_text((72, 72), "Contractual SLA: 24 hours max.")
        pdf.save(self.root / "sla.pdf")
        pdf.close()
        p = extract_file(self.root, "sla.pdf")
        self.assertEqual(p["status"], "extracted")
        self.assertIn("24 hours", p["text"])

        # 6. DOCX
        d = docx.Document()
        d.add_paragraph("Operational Policy v6.0")
        t = d.add_table(rows=2, cols=2)
        t.cell(0, 0).text = "zone"
        t.cell(0, 1).text = "limit"
        t.cell(1, 0).text = "north"
        t.cell(1, 1).text = "100"
        d.save(self.root / "policy.docx")
        dx = extract_file(self.root, "policy.docx")
        self.assertEqual(dx["status"], "extracted")
        self.assertIn("Operational Policy", dx["text"])
        self.assertEqual(dx["tables"][0]["rows"][0]["limit"], "100")

        # 7. PNG
        img = Image.new("RGB", (64, 32), color=(10, 20, 30))
        img.save(self.root / "chart.png")
        im = extract_file(self.root, "chart.png")
        self.assertEqual(im["status"], "extracted")
        self.assertEqual(im["metadata"]["width"], 64)

        # 8. Corrupted file handling
        (self.root / "corrupt.xlsx").write_bytes(b"not-a-valid-xlsx")
        err = extract_file(self.root, "corrupt.xlsx")
        self.assertEqual(err["status"], "error")


if __name__ == "__main__":
    unittest.main()
