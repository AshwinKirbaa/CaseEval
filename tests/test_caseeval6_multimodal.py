import json
import sqlite3
import tempfile
import unittest
import wave
from contextlib import closing
from pathlib import Path

import cv2
import docx
import numpy as np
import openpyxl
import pymupdf
from PIL import Image, ImageDraw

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

        # 5. Native PDF
        pdf = pymupdf.open()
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

        # 7. PNG with real Tesseract OCR
        img = Image.new("RGB", (320, 100), color=(255, 255, 255))
        draw = ImageDraw.Draw(img)
        draw.text((20, 35), "INVOICE 4250", fill=(0, 0, 0))
        img.save(self.root / "invoice.png")
        im = extract_file(self.root, "invoice.png")
        self.assertEqual(im["status"], "extracted")
        self.assertEqual(im["metadata"]["width"], 320)
        self.assertIn("4250", im["text"])

        # 8. WAV audio metadata
        with closing(wave.open(str(self.root / "clip.wav"), "wb")) as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(b"\x00\x00" * 16000)
        au = extract_file(self.root, "clip.wav")
        self.assertEqual(au["status"], "extracted")
        self.assertEqual(au["metadata"]["duration_sec"], 1.0)
        self.assertEqual(au["metadata"]["sample_rate"], 16000)

        # 9. MP4 video frame extraction
        vw = cv2.VideoWriter(str(self.root / "vid.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 10.0, (160, 120))
        frame = np.full((120, 160, 3), 255, dtype=np.uint8)
        for _ in range(10):
            vw.write(frame)
        vw.release()
        vd = extract_file(self.root, "vid.mp4")
        self.assertEqual(vd["status"], "extracted")
        self.assertEqual(vd["metadata"]["frames"], 10)

        # 10. Corrupted file handling
        (self.root / "corrupt.xlsx").write_bytes(b"not-a-valid-xlsx")
        err = extract_file(self.root, "corrupt.xlsx")
        self.assertEqual(err["status"], "error")


if __name__ == "__main__":
    unittest.main()
